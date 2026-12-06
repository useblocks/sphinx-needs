"""The ``[variants]`` table, with the ``[needs] variant_data*`` fallback.

``[variants]`` holds the project's variant data for every tool that reads it::

    [variants]
    data_file = "variants.json"   # ONE path, a string, anchored at this file's directory
    [variants.data]               # deep-merged over the file; the inline table wins
    edition = "pro"

Before it existed the same two values lived in the ``[needs]`` table, as
``variant_data_file`` and ``variant_data``, and every reader still accepts them there.
Which location is read is decided WHOLE: both keys come from one table, never one from
each.

========================================  =================================================
declared                                  read
========================================  =================================================
``[variants]`` only                       ``[variants]``
``[needs] variant_data*`` only            ``[needs]``, plus ``variant_data_legacy_location``
both                                      ``[variants]``, plus ``variant_data_location``
                                          for every ``[needs]`` key it ignores
neither                                   nothing: an empty map
========================================  =================================================

A location is DECLARED when it holds at least one of its two keys. A ``[variants]`` table
holding neither -- empty, or only keys this version does not know -- declares nothing, so
it cannot switch a project's ``[needs]`` data off.

Diagnostics are RETURNED, never logged, and the package takes no side on them: whether
the legacy location deserves a warning is the consumer's policy (sphinx-needs will warn,
to move users; ubCode will not, because it supports several sphinx-needs versions at
once). Hard failures raise :class:`~ub_project.project.ProjectConfigError`.

A consumer that nests its configuration under a prefix (``[tool.acme.needs]`` in a
``pyproject.toml``, where PEP 518 reserves the top level) passes both tables' paths, and
every diagnostic path and message names the table as the consumer placed it.

A consumer that takes a data file from outside the document -- a command-line override --
passes it as ``data_file_override`` (``NO_DATA_FILE`` for one that names no file). It
swaps the FILE, never the table: the location, the refusals and the findings are those of
the document as written, and the override only replaces the data file of the location
read, which is then never opened.
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ub_project.extend import KeyPath, ProjectChain, check_types
from ub_project.project import (
    ProjectConfigError,
    anchor,
    render_path,
    select_table,
    table_path,
)
from ub_project.variant_data import (
    deep_merge,
    load_variant_data_file,
    resolve_variant_data,
)

#: The default path of the table this module reads: the top level of the document.
VARIANTS_TABLE = "variants"

#: The keys of ``[variants]``, and their legacy spellings in ``[needs]``, in that order.
VARIANTS_KEYS = ("data", "data_file")
LEGACY_KEYS = ("variant_data", "variant_data_file")

#: Diagnostic codes. Fixed: consumers suppress and test against them. They are the BARE
#: subcodes; ubCode is to carry them under its own ``config.`` prefix
#: (``config.variant_data_location``), and the conformance corpus compares the bare form.
VARIANT_DATA_LOCATION = "variant_data_location"
VARIANT_DATA_LEGACY_LOCATION = "variant_data_legacy_location"
VARIANTS_UNKNOWN_KEY = "variants_unknown_key"


class NoDataFile(enum.Enum):
    """The type of :data:`NO_DATA_FILE`, a sentinel with one value."""

    NO_DATA_FILE = "NO_DATA_FILE"

    def __repr__(self) -> str:
        return "ub_project.NO_DATA_FILE"


#: The data-file override that names NO file (reading contract, section 6.8): the data
#: file of the location read is replaced by none -- not opened, not validated -- and the
#: location's inline table is the whole map. sphinx-needs passes it for
#: ``-D needs_variant_data_file=``, the command line's "no data file".
NO_DATA_FILE = NoDataFile.NO_DATA_FILE

Severity = Literal["warning", "info"]
Location = Literal["variants", "needs"]


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A non-fatal finding, returned for the consumer to report -- or not.

    ``code``, ``path`` and ``message`` are those of ubCode's ``ConfigResolutionDiagnostic``
    (whose ``code``, where it has one, carries a ``config.`` prefix), so that the conformance corpus can compare
    the two readers' findings by ``code`` and ``path``; ``severity`` is this package's.
    """

    code: str
    """One of the fixed codes above."""
    path: str
    """The dotted TOML path the finding is about, e.g. ``needs.variant_data_file``."""
    message: str
    """A sentence for a human; its wording is not part of any contract."""
    severity: Severity
    """``"warning"`` for something the file should change, ``"info"`` otherwise."""


@dataclass(frozen=True, slots=True)
class VariantsResult:
    """What :func:`read_variants` found."""

    data: dict[str, Any]
    """The merged variant map: the file, with the inline table deep-merged on top."""
    data_file: Path | None
    """The data file read: the override when there is one, as it was passed (``None``
    for :data:`NO_DATA_FILE`); otherwise the data file of the location read, anchored at
    the TOML's directory."""
    location: Location | None
    """The table the data came from, or ``None`` when neither declared any and there is
    no override (with an override and neither declared, ``"variants"``)."""
    diagnostics: tuple[Diagnostic, ...]
    """Every non-fatal finding, in a stable order."""


def read_variants(
    root_table: Mapping[str, object],
    toml_path: Path,
    *,
    needs_table: str | Sequence[str] = "needs",
    variants_table: str | Sequence[str] = VARIANTS_TABLE,
    data_file_override: Path | NoDataFile | None = None,
) -> VariantsResult:
    """Read the project's variant data from ``[variants]``, or from the legacy location.

    :param root_table: The parsed TOML document.
    :param toml_path: The file *root_table* came from. Relative ``data_file`` values are
        anchored at its directory, and error messages name it.
    :param needs_table: Where the legacy keys live inside *root_table*, dotted or as a
        sequence of keys -- ``"tool.acme.needs"`` for a project that nests its sphinx-needs
        configuration under a prefix.
    :param variants_table: Where ``[variants]`` lives inside *root_table*, in the same
        forms -- ``"tool.acme.variants"`` beside a prefixed *needs_table*. A ``variants``
        table anywhere else is not read, and not reported.
    :param data_file_override: A data file from outside the document,
        :data:`NO_DATA_FILE` for an override that names no file, or ``None`` for no
        override. It replaces the data file of the location read without that file being
        opened, and the location's inline table is still merged over it; it never decides
        the location -- with neither declared, it is read as ``[variants]`` with no inline
        table. It is used as given: anchoring a relative override is the consumer's
        (its own route's rule), never the TOML's directory.
    :raises ProjectConfigError: If a table or key has the wrong type, if the inline data is
        malformed, or if the data file read -- the override, or else the location's -- is
        missing or malformed. An error in the override's file is the file's own message,
        not prefixed with the TOML file and table, which did not name it. Both locations
        are held to their key types -- the one read and the one ignored -- as ubCode's
        typed reading holds them.
    """
    needs_path = table_path(needs_table)
    variants_path = table_path(variants_table)
    _check_types(root_table, toml_path, needs_path, variants_path)
    return _read(
        root_table,
        lambda _key_path: toml_path,
        lambda _key_path: toml_path.parent,
        needs_table=needs_path,
        variants_table=variants_path,
        data_file_override=data_file_override,
    )


def read_project_variants(
    chain: ProjectChain,
    *,
    needs_table: str | Sequence[str] = "needs",
    variants_table: str | Sequence[str] = VARIANTS_TABLE,
    data_file_override: Path | NoDataFile | None = None,
    named_directory: Path | None = None,
) -> VariantsResult:
    """:func:`read_variants` over a project and every file it ``extend``\\ s.

    The rules of :func:`read_variants`, applied to the chain's merged document
    (:meth:`~ub_project.extend.ProjectChain.merge`) -- a chain of one file reads exactly as
    :func:`read_variants` reads that file: the location is chosen ONCE, on the
    merged document, so a key set in a base is a declaration like any other; the inline
    tables deep-merge across the chain, the nearest file's ``data_file`` wins; a relative
    ``data_file`` is anchored at the directory of the file that SET it, and a base's data
    file that a nearer one replaces is never opened. The fold comes before the data file
    and the inline table are resolved, so a base's inline value beats a nearer file's
    data-file value for the same key, as in ubCode.

    Each file of the chain is held to the types of the four keys on its own, in both
    locations -- a table, a path string -- as ubCode reads every file before it merges any
    and :func:`read_variants` holds its one file; a value a nearer file replaces, or one in
    the location not read, is still refused when it has the wrong type. Messages name the file that set
    the value they are about -- for a table merged from several, the nearest that sets it.

    :param chain: What :func:`~ub_project.extend.load_project` read.
    :param named_directory: Where a relative ``data_file`` the NAMED file sets is
        anchored, for a consumer that anchors the named file's paths somewhere of its own
        (:meth:`~ub_project.extend.MergedProject.directory`); a base's at the base's
        directory either way.
    :raises ProjectConfigError: As :func:`read_variants`.
    """
    needs_path = table_path(needs_table)
    variants_path = table_path(variants_table)
    for file in chain.files:
        _check_types(file.data, file.path, needs_path, variants_path)
    merged = chain.merge()
    return _read(
        merged.data,
        lambda key_path: (
            merged.origin(key_path) or chain.nearest(key_path) or chain.path
        ),
        lambda key_path: (
            merged.directory(key_path, named_directory=named_directory)
            or chain.path.parent
        ),
        needs_table=needs_path,
        variants_table=variants_path,
        data_file_override=data_file_override,
    )


def _check_types(
    root_table: Mapping[str, object],
    toml_path: Path,
    needs_path: KeyPath,
    variants_path: KeyPath,
) -> None:
    """Refuse a variant key of the wrong type in ONE file, in either location.

    ubCode reads each file against its typed schema, so a wrong-typed key is refused there
    whether or not its location is the one read (reading contract, section 6.4). Only the
    types: whether a data file is empty, or its data valid, is a question about the value
    the location read holds.
    """
    for table_at, (inline_key, file_key) in (
        (variants_path, VARIANTS_KEYS),
        (needs_path, LEGACY_KEYS),
    ):
        check_types(
            root_table,
            toml_path,
            table_at,
            {inline_key: dict, file_key: str},
            describe={file_key: "one non-empty path string"},
        )


def _read(
    root_table: Mapping[str, object],
    origin: Callable[[KeyPath], Path],
    directory: Callable[[KeyPath], Path],
    *,
    needs_table: str | Sequence[str],
    variants_table: str | Sequence[str],
    data_file_override: Path | NoDataFile | None,
) -> VariantsResult:
    """The reader both entry points share; *origin* names the file of a key path, for
    messages, and *directory* the directory a relative path read there is anchored at."""
    needs_path = table_path(needs_table)
    needs_dotted = render_path(needs_path)
    variants_path = table_path(variants_table)
    variants_dotted = render_path(variants_path)

    diagnostics: list[Diagnostic] = []
    # an error, not something to skip, when `variants` is not a table: the name is this
    # contract's, and a `variants = "..."` read as "no variant data" would be the silent
    # vanishing the table exists to end
    variants = (
        select_table(root_table, variants_path, source=origin(variants_path)) or {}
    )
    for key in sorted(set(variants) - set(VARIANTS_KEYS)):
        diagnostics.append(
            Diagnostic(
                code=VARIANTS_UNKNOWN_KEY,
                path=render_path((*variants_path, key)),
                message=(
                    f"{origin((*variants_path, key))}: ignoring unknown key {key!r} "
                    f"in [{variants_dotted}]; this version reads "
                    f"{' and '.join(VARIANTS_KEYS)}"
                ),
                severity="warning",
            )
        )
    needs = select_table(root_table, needs_path, source=origin(needs_path)) or {}
    # "declared" is "set to a value": TOML has no null, and a Python caller's `None` means
    # absent everywhere else in this package (`select_table` included)
    declared_legacy = [key for key in LEGACY_KEYS if needs.get(key) is not None]

    if any(variants.get(key) is not None for key in VARIANTS_KEYS):
        location: Location = "variants"
        table_at, table, keys = variants_path, variants, VARIANTS_KEYS
        for key in declared_legacy:
            diagnostics.append(
                Diagnostic(
                    code=VARIANT_DATA_LOCATION,
                    path=f"{needs_dotted}.{key}",
                    message=(
                        f"{origin((*needs_path, key))}: [{needs_dotted}] {key} is "
                        f"ignored because [{variants_dotted}] is set, and only one "
                        f"location is read; remove the [{needs_dotted}] key"
                    ),
                    severity="warning",
                )
            )
    elif declared_legacy:
        location = "needs"
        table_at, table, keys = needs_path, needs, LEGACY_KEYS
        for key in declared_legacy:
            current = VARIANTS_KEYS[LEGACY_KEYS.index(key)]
            diagnostics.append(
                Diagnostic(
                    code=VARIANT_DATA_LEGACY_LOCATION,
                    path=f"{needs_dotted}.{key}",
                    message=(
                        f"{origin((*needs_path, key))}: variant data is read from its "
                        f"legacy location [{needs_dotted}] {key}; [{variants_dotted}] "
                        f"{current} is the current one"
                    ),
                    severity="info",
                )
            )
    elif data_file_override is not None:
        # neither declares: the override is read as [variants] with no inline table
        location = "variants"
        table_at, table, keys = variants_path, {}, VARIANTS_KEYS
    else:
        return VariantsResult(
            data={}, data_file=None, location=None, diagnostics=tuple(diagnostics)
        )

    where = f"[{render_path(table_at)}]"
    inline_key, file_key = keys
    inline_at, file_at = (*table_at, inline_key), (*table_at, file_key)
    inline = table.get(inline_key)
    if inline is not None and not isinstance(inline, dict):
        msg = (
            f"{origin(inline_at)}: {where} {inline_key} must be a table, "
            f"got {type(inline).__name__}"
        )
        raise ProjectConfigError(msg)
    file_value = table.get(file_key)
    data_file: Path | None = None
    if file_value is not None:
        if not isinstance(file_value, str) or not file_value:
            got = (
                repr(file_value)
                if isinstance(file_value, str)
                else type(file_value).__name__
            )
            msg = (
                f"{origin(file_at)}: {where} {file_key} must be one non-empty "
                f"path string, got {got}"
            )
            raise ProjectConfigError(msg)
        data_file = anchor(file_value, directory(file_at))
    base: dict[str, Any] = {}
    if data_file_override is NO_DATA_FILE:
        # replaced by none: the value was held to its type above, its file never opened
        data_file = None
    elif data_file_override is not None:
        # the value it replaces was held to its type above, and its file is never opened
        data_file = data_file_override
        base = load_variant_data_file(data_file_override)
    try:
        if data_file_override is None:
            data = resolve_variant_data(inline, data_file)
        else:
            data = deep_merge(base, resolve_variant_data(inline, None))
    except ProjectConfigError as error:
        # the data file's origin when one was read, else the inline table's
        source = origin(file_at if data_file is not None else inline_at)
        msg = f"{source}: {where}: {error}"
        raise ProjectConfigError(msg) from error
    return VariantsResult(
        data=data,
        data_file=data_file,
        location=location,
        diagnostics=tuple(diagnostics),
    )
