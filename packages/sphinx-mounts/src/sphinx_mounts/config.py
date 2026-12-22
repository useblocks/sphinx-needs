"""Configuration models for sphinx-mounts.

Validation is hand-rolled: a frozen :class:`dataclasses.dataclass` plus a
``from_dict`` classmethod is enough for the small surface area of this
extension, and avoids the runtime weight of a full schema library.
"""

from __future__ import annotations

import copy
import os
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path, PurePath
from types import ModuleType
from typing import Any

from sphinx.errors import ExtensionError
from sphinx.util import logging

from sphinx_mounts.logging import log_warning
from ub_project import MergedProject, ProjectChain, ProjectConfigError, load_project

logger = logging.getLogger(__name__)


class TomlConfigError(ExtensionError):
    """Raised when the TOML config file cannot be parsed or is malformed.

    Subclasses :class:`sphinx.errors.ExtensionError`, so Sphinx aborts the
    build rather than continuing with a configuration it cannot read. Config
    errors are deliberately *not* suppressible: sphinx-mounts cannot proceed
    at all when the configuration is unreadable.

    Passing ``modname`` is what makes the report's first line read
    ``Extension error (sphinx_mounts)!`` rather than a bare ``Extension
    error!``, which is the only part of the presentation this extension
    controls. How much surrounds that line is up to the running Sphinx: 7.x
    prints the message and nothing else, while from 8.2 on
    ``sphinx/_cli/util/errors.py`` prints Versions / Last Messages / Loaded
    Extensions / Traceback blocks and an invitation to open an issue against
    Sphinx for *every* ``SphinxError``. Naming the module is therefore the
    difference between a user filing the report in the right place and the
    wrong one.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, modname="sphinx_mounts")


class MountConfigError(ExtensionError):
    """Raised when a mount configuration entry is invalid.

    Subclasses :class:`sphinx.errors.ExtensionError` for the same reason as
    :class:`TomlConfigError` — a malformed entry means the build cannot
    proceed, and users must not be able to suppress it away. See that class
    for what ``modname`` does and does not control.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, modname="sphinx_mounts")


#: The key a mount entry uses to declare its variant condition.
#:
#: Spelled the same as a ``[[source.variant_sources]]`` rule's ``if`` and
#: evaluated by the same validator and the same interpreter — one grammar, both
#: keys. It is **not** a :class:`MountConfig` field, and could not be: ``if`` is
#: a Python keyword, so no dataclass field can carry that name. The reader at
#: ``config-inited`` priority 450 is what turns it into :attr:`MountConfig.
#: gated_by`; see :func:`~sphinx_mounts.extension._on_load_variants`.
MOUNT_CONDITION_KEY = "if"

#: :class:`MountConfig` fields that are **not** user-writable TOML keys.
#:
#: ``from_dict`` derives its allowed-key set from the dataclass fields, so a
#: field added for internal bookkeeping would otherwise become an accepted
#: mount key by accident. Subtracting it here keeps ``gated_by = true`` in a
#: user's TOML an unknown key (reported, ignored) rather than a hidden switch
#: that silently removes a bundle from the build.
#:
#: ``path_check_allow_folders`` is the other: the folder entries of
#: ``path_check_allow``, split off by their spelling (a trailing separator) when
#: the key is read, because a :class:`~pathlib.Path` cannot carry one. The user
#: writes one key; a :class:`MountConfig` built in Python names its folders here.
_INTERNAL_MOUNT_FIELDS = frozenset({"gated_by", "path_check_allow_folders"})


@dataclass(frozen=True, slots=True)
class MountConfig:
    """One mounted external source tree, in one of two modes.

    A mount is either a *directory* (``dir``) or an *explicit list of
    files* (``files``). The two are mutually exclusive: exactly one
    must be set. Both modes share the same ``mount_at`` semantics and
    the same toctree-integration knobs.

    Fields:
        mount_at: The docname prefix at which the mount appears in the
            host project. For example, ``_generated/api-foo`` makes a
            mounted file ``index.rst`` available as docname
            ``_generated/api-foo/index``. Stored without surrounding
            slashes. ``None`` (the default) mounts the bundle at the
            host project's root — a bundle file ``tutorial.rst``
            becomes docname ``tutorial``.
        dir: **Directory mode.** Absolute path (or path relative to
            confdir) of an external directory holding source files.
            Every file under it whose extension matches the project's
            ``source_suffix`` is mounted; the relative-to-``dir`` path
            (minus the suffix) becomes the docname tail. Mutually
            exclusive with ``files``.
        files: **File-list mode.** Tuple of absolute paths (or paths
            relative to confdir) to individual source files. Each file's
            *basename* (minus the matched ``source_suffix``) becomes the
            docname tail under ``mount_at``. Subdirectories in the file
            paths are ignored — the result is a flat namespace — unless
            ``files_root`` is set. May contain a single file. Mutually
            exclusive with ``dir``.
        files_root: File-list mode only. A directory every listed file
            lies under, LEXICALLY (anchored and ``..``-collapsed, symlinks
            not resolved). When set, a file's docname tail is its path
            relative to ``files_root`` minus the matched suffix, so an
            explicit subset of a structured tree keeps its structure; the
            list is still the exact allowlist, and nothing is walked. It is
            also a confinement root, beside the listed files' resolved
            parents. A listed file outside it, or
            ``files_root`` on a directory mount, is a
            :class:`MountConfigError`.
        include: Tuple of gitignore-style glob patterns evaluated
            relative to ``dir``. If non-empty, *only* files matching
            at least one pattern are walked; everything else is
            filtered out. If empty (the default), no allowlist is
            applied. Only meaningful in directory mode. Aligns with
            sphinx-codelinks' ``source_discover.include``.
        exclude: Tuple of gitignore-style glob patterns evaluated
            relative to ``dir``. Matching files are skipped after
            ``include`` allowlisting. Only meaningful in directory
            mode (in file-list mode the list itself is the filter).
            Aligns with sphinx-codelinks' ``source_discover.exclude``.
        gitignore: Whether to honour ``.gitignore`` / ``.ignore``
            files found *inside* the mounted tree during discovery.
            Defaults to ``True``. Set to ``False`` when mounting a
            sibling repository whose ``.gitignore`` excludes content
            you nevertheless want to publish, or when the bundle is
            served from a generated cache where ``.gitignore`` is not
            meaningful. Aligns with sphinx-codelinks'
            ``source_discover.gitignore``. Parent ``.gitignore``
            files are never consulted regardless of this setting —
            otherwise mounts inside host-gitignored directories like
            ``bazel-bin/`` would silently produce zero files.
        attach_to: Optional host docname whose toctree should receive the
            mount entry. If ``None`` (default), no automatic toctree
            wiring is performed and the host project is responsible for
            referencing the mount.
        toctree_index: 0-based index selecting *which* toctree inside the
            ``attach_to`` document to extend, in document order. Defaults
            to ``0`` (the first toctree). Ignored when ``attach_to`` is
            ``None``. If the document contains no toctree, a new one is
            created and the entry is appended; if the index exceeds the
            number of toctrees present, a ``mounts.toctree_index`` warning
            is emitted and the mount is left unwired.
        entry_doc: Mount-relative docname of the entry document to wire
            into the host toctree. Defaults to ``"index"``. The resulting
            docname is ``f"{mount_at}/{entry_doc}"`` — or just
            ``entry_doc`` when ``mount_at`` is ``None``. This is the
            *only* doc auto-attached; any other docs in the mount must
            be reachable from the entry doc via its own toctree / refs.
        attach_each: File-list mode only. When ``True``, ``attach_to``
            wires *every* listed file into the host toctree (in ``files``
            order) instead of only ``entry_doc`` — so a set of loose files
            can be mounted without an index doc to stitch them together.
            Requires ``attach_to``; mutually exclusive with a non-default
            ``entry_doc``; rejected in directory mode. Defaults to
            ``False``.
        strict_mount_at: When ``True``, emit a ``mounts.mount_at_occupied``
            warning (escalating to a failure under ``sphinx-build -W``) if
            the host project already has a directory at
            ``<srcdir>/<mount_at>/``.
            Defaults to ``False`` — the existing per-docname collision
            check is the only gate, which lets a mount slot under a
            host-owned staging directory that holds non-source siblings
            (assets, READMEs). Set to ``True`` to treat any host
            directory at ``mount_at`` as a misconfiguration, catching
            the mistake earlier than per-docname collisions would (the
            check fires even when no concrete docname collides).
            Incompatible with a root mount (``mount_at = None``), since
            the host srcdir always exists; that combination is rejected
            at config validation.
        path_check: How to react when a directive inside a mounted doc
            references a file outside the bundle root (in directory mode
            that is ``dir``; in file-list mode it is any listed file's
            parent directory). One of ``"warn"`` (the default — log a
            ``mounts.path_escape`` warning, which ``sphinx-build -W``
            escalates to a build failure), ``"error"`` (abort the build
            immediately), or ``"off"`` (disable the check).

            ``"warn"`` is the default because it is what the rest of
            this extension does: every mount-specific problem is a typed,
            suppressible warning that ``-W`` turns into a failure, and
            :mod:`sphinx_mounts.logging` states that as the doctrine. An
            escaping reference is a mount-specific problem like any
            other. It is also not something a hard default could
            actually guarantee: the check runs from
            ``env-check-consistency``, which Sphinx skips entirely on a
            build that reads no document, so ``"error"`` was never a
            standing invariant — only a reaction on the builds that
            happened to read something.

            Set ``"error"`` where a hard stop is wanted without ``-W``.
        path_check_allow: The FILES outside the bundle root that a mounted
            doc may nevertheless reference — a package's ``BUILD`` file shown
            beside its docs, say: the entries of the user's
            ``path_check_allow`` written WITHOUT a trailing separator.
            Anchored like ``files``; a dependency equal to one of them, both
            resolved, passes the confinement check. A glob, or an entry naming
            an existing directory, is a :class:`MountConfigError`; an entry
            that does not exist is silent (it may be generated later). Moot
            with ``path_check = "off"``.
        path_check_allow_folders: The FOLDERS outside the bundle root whose
            files a mounted doc may reference, at any depth: the entries of
            the user's ``path_check_allow`` written WITH a trailing separator
            (``/``, or ``\\`` on Windows), split off when the key is read
            (sphinx-needs#2700). Not a TOML key; a :class:`MountConfig` built
            in Python names its folders here. Anchored like ``files``; a
            dependency under one of them, both resolved, or the resolved
            target of one of its own file symlinks, passes the check. An entry
            naming an existing file is a :class:`MountConfigError`; one that
            does not exist is silent.
        gated_by: The ``if`` condition that gated this whole mount **off**
            for the current variant, exactly as written — or ``None``, the
            default, meaning the mount is live.

            Not a user key. A mount entry declares :data:`
            MOUNT_CONDITION_KEY`, and the reader at ``config-inited``
            priority 450 either strips it (the condition holds) or leaves it
            in place as the gate marker (it does not, or it could not be
            evaluated). By the time a :class:`MountConfig` exists, a
            surviving ``if`` therefore means *gated off* — which is also the
            fail-closed reading for the one route that reader cannot reach:
            a ``conf.py``-declared mapping in a project whose TOML reading is
            switched off with ``sources_from_toml = None``. A gating key that
            was never evaluated must not publish.

            A ``conf.py``-declared :class:`MountConfig` *instance* cannot
            carry a condition at all, for the reason :data:`
            MOUNT_CONDITION_KEY` gives. TOML is the primary config target.
    """

    mount_at: str | None = None
    dir: Path | None = None
    files: tuple[Path, ...] | None = None
    files_root: Path | None = None
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    gitignore: bool = True
    attach_to: str | None = None
    toctree_index: int = 0
    entry_doc: str = "index"
    attach_each: bool = False
    strict_mount_at: bool = False
    path_check: str = "warn"
    path_check_allow: tuple[Path, ...] = ()
    path_check_allow_folders: tuple[Path, ...] = ()
    gated_by: str | None = None

    def __post_init__(self) -> None:
        if self.mount_at is not None:
            _validate_relative_docname("mount_at", self.mount_at)
            normalized = _normalise_docname(self.mount_at)
            if normalized != self.mount_at:
                object.__setattr__(self, "mount_at", normalized)

        _validate_dir_or_files(self.dir, self.files)
        _validate_files_root(self.files_root, self.files)

        # ``bool`` is a subclass of ``int``; here we accept only a true
        # bool, not 1/0, to keep the config schema honest.
        if not isinstance(self.gitignore, bool):
            msg = f"gitignore must be a boolean; got {type(self.gitignore).__name__}."
            raise MountConfigError(msg)

        if self.attach_to is not None:
            _validate_relative_docname("attach_to", self.attach_to)
            normalized_attach = _normalise_docname(self.attach_to)
            if normalized_attach != self.attach_to:
                object.__setattr__(self, "attach_to", normalized_attach)

        # ``bool`` is a subclass of ``int`` — reject explicitly.
        if isinstance(self.toctree_index, bool) or not isinstance(
            self.toctree_index, int
        ):
            msg = (
                f"toctree_index must be a non-negative integer; "
                f"got {type(self.toctree_index).__name__}."
            )
            raise MountConfigError(msg)
        if self.toctree_index < 0:
            msg = f"toctree_index must be non-negative; got {self.toctree_index}."
            raise MountConfigError(msg)

        _validate_relative_docname("entry_doc", self.entry_doc)
        # Same normalisation as mount_at / attach_to above. Without it,
        # ``entry_doc = "index/"`` was accepted and then never matched: the
        # wired docname became ``"<mount_at>/index/"``, which is not among the
        # docnames the mount produced, so the entry-doc gate dropped it and
        # the mount was mounted-but-unwired. The only symptom was a
        # ``toc.not_included`` pointing at the bundle file rather than at the
        # configuration.
        normalized_entry = _normalise_docname(self.entry_doc)
        if normalized_entry != self.entry_doc:
            object.__setattr__(self, "entry_doc", normalized_entry)

        _validate_attach_each(
            self.attach_each, self.files, self.attach_to, self.entry_doc
        )

        if not isinstance(self.strict_mount_at, bool):
            msg = (
                f"strict_mount_at must be a boolean; "
                f"got {type(self.strict_mount_at).__name__}."
            )
            raise MountConfigError(msg)
        if self.strict_mount_at and self.mount_at is None:
            msg = (
                "strict_mount_at = true requires an explicit mount_at — "
                "a root mount has no host-side directory whose existence "
                "could meaningfully fail the check."
            )
            raise MountConfigError(msg)

        _validate_path_check(self.path_check)
        _validate_path_check_allow(self.path_check_allow)
        _validate_path_check_allow(self.path_check_allow_folders)

        if self.gated_by is not None and not isinstance(self.gated_by, str):
            msg = (
                f"gated_by must be a string or None; "
                f"got {type(self.gated_by).__name__}."
            )
            raise MountConfigError(msg)

    @classmethod
    def from_dict(
        cls, entry: Mapping[str, Any], confdir: Path | None = None
    ) -> MountConfig:
        """Construct a :class:`MountConfig` from a mapping (e.g. TOML table).

        Unknown keys are rejected. Exactly one of ``dir`` / ``files``
        must be present. ``mount_at`` is optional — when omitted, the
        bundle mounts at the host project root. String paths are
        coerced to :class:`pathlib.Path`; lists of patterns are
        coerced to tuples.

        A surviving :data:`MOUNT_CONDITION_KEY` is taken off the entry
        **before** the unknown-key check and read as :attr:`gated_by` — see
        that field for why a surviving ``if`` means *gated off* rather than
        *unevaluated*.

        :raises MountConfigError: If the mapping is malformed.
        """
        entry = dict(entry)
        gated_by = _gate_from_entry(entry)
        allowed = {f.name for f in fields(cls)} - _INTERNAL_MOUNT_FIELDS
        unknown = set(entry) - allowed
        if unknown:
            # Reported, never fatal. A `ubproject.toml` is shared with tools on
            # independent release cadences, so a key this reader does not model
            # is routine rather than a mistake — and aborting on it takes down
            # every build of the project on every older sphinx-mounts,
            # including builds of variants the key would not have changed.
            #
            # The posture is deliberately the same as ubCode's
            # `config.mount_unknown_key`, which is what makes a gating key such
            # as `if` safe to introduce later: a reader that mounts the bundle
            # but ignores the key would publish content the author gated, and
            # the way that window never opens is for the tolerant path to ship
            # no later than the release that makes `[[source.mounts]]`
            # readable. That release is this one.
            #
            # `mapping-contract.md` §4 records the change and the reasoning.
            # `MOUNT_CONDITION_KEY` is advertised but is NOT in `allowed`:
            # it is a Python keyword, so no dataclass field can carry its name,
            # and it is taken off the entry above rather than matched here.
            # Leaving it out of the DISPLAY list told a user who typed `iff` to
            # check their spelling against a list missing the key they meant.
            advertised = sorted({*allowed, MOUNT_CONDITION_KEY})
            msg = (
                f"sphinx-mounts: unknown mount key(s) {sorted(unknown)} on "
                f"{_entry_label(entry, confdir)}; they are ignored. Supported keys are "
                f"{advertised}. A key another tool reads is not an error "
                f"here — but a misspelling is, so check the spelling if you "
                f"expected this key to do something."
            )
            log_warning(logger, msg, "unknown_key")
            entry = {key: value for key, value in entry.items() if key in allowed}
        if "dir" not in entry and "files" not in entry:
            msg = (
                "Mount entry must declare either 'dir' (directory mode) "
                "or 'files' (file-list mode)."
            )
            raise MountConfigError(msg)
        if "dir" in entry and "files" in entry:
            msg = "Mount entry must declare either 'dir' or 'files', not both."
            raise MountConfigError(msg)

        mount_dir = _coerce_path(entry["dir"]) if "dir" in entry else None
        files = _coerce_files(entry["files"]) if "files" in entry else None
        files_root = (
            _coerce_path(entry["files_root"], "files_root")
            if "files_root" in entry
            else None
        )
        include = _coerce_pattern_list("include", entry.get("include", ()))
        exclude = _coerce_pattern_list("exclude", entry.get("exclude", ()))
        gitignore = entry.get("gitignore", True)
        path_check_allow, path_check_allow_folders = _coerce_allow_list(
            entry.get("path_check_allow", ())
        )

        return cls(
            mount_at=entry.get("mount_at"),
            dir=mount_dir,
            files=files,
            files_root=files_root,
            include=include,
            exclude=exclude,
            gitignore=gitignore,
            attach_to=entry.get("attach_to"),
            toctree_index=entry.get("toctree_index", 0),
            entry_doc=entry.get("entry_doc", "index"),
            attach_each=entry.get("attach_each", False),
            strict_mount_at=entry.get("strict_mount_at", False),
            path_check=entry.get("path_check", "warn"),
            path_check_allow=path_check_allow,
            path_check_allow_folders=path_check_allow_folders,
            gated_by=gated_by,
        )


def normalise_condition(raw: Any) -> str:
    """Render a raw ``if`` value as the string every seam will compare.

    **One function, so that two seams cannot disagree.** The reader at
    ``config-inited`` priority 450 records the conditions it decided and the
    parser at 500 matches what it finds against them; if the two derived their
    strings separately, a value that is not a usable condition would be spelled
    one way by one and another way by the other, and a gate the reader had
    already reported would be reported a second time under a different label.

    A usable condition — a non-blank string — is returned verbatim, so the
    grammar sees exactly what the author wrote. Anything else is rendered
    through :func:`repr`, which keeps it printable and keeps ``""`` distinct
    from ``"   "`` and from ``3``. Such a value cannot arrive from a project
    the reader evaluated (a non-string ``if`` is one of the offenders it
    refuses the whole configuration over); it belongs to the routes nothing
    evaluates, where fail-closed is the only defensible reading.
    """
    if isinstance(raw, str) and raw.strip():
        return raw
    return repr(raw)


def _gate_from_entry(entry: dict[str, Any]) -> str | None:
    """Pop :data:`MOUNT_CONDITION_KEY` off a raw entry and read it as the gate.

    Mutates ``entry``. ``None`` when the key is absent, which is the state a
    live mount reaches this function in — the reader at priority 450 strips
    the key from every mount whose condition holds.

    A value that is not a usable condition string still gates the mount off;
    see :func:`normalise_condition` for how it is rendered and why that
    rendering is shared.
    """
    if MOUNT_CONDITION_KEY not in entry:
        return None
    return normalise_condition(entry.pop(MOUNT_CONDITION_KEY))


def _entry_label(entry: Mapping[str, Any], confdir: Path | None = None) -> str:
    """Name a raw mount entry by its source, for a message about that entry.

    ``from_dict`` does not know the entry's position in the array, so the
    source path is the only handle a user has on it. Falls back to the whole
    key set when the entry declares neither ``dir`` nor ``files`` — a shape
    that is about to be rejected anyway. An absolute path (a TOML entry's,
    anchored at load) is shown relative to ``confdir``, as every mount
    diagnostic shows a path; a relative one is shown as written.
    """

    def shown(raw: Any) -> Any:
        if isinstance(raw, str | Path) and Path(raw).is_absolute():
            return render_path(raw, confdir)
        return raw

    if "dir" in entry:
        return f"the mount with dir={shown(entry['dir'])!r}"
    if "files" in entry:
        files = entry["files"]
        if isinstance(files, list | tuple):
            files = [shown(f) for f in files]
        return f"the mount with files={files!r}"
    return f"the mount entry with keys {sorted(entry)}"


def render_path(path: str | os.PathLike[str], confdir: Path | None) -> str:
    """How a mount diagnostic prints a path: relative to ``confdir``.

    In climbing form where the path is outside it (``../bundles/api``), and
    absolute only where no relative form exists — another drive on Windows —
    or where no ``confdir`` is known. The path stays the one the mount records
    (lexical, ``design/mapping-contract.md`` §3); only its printed form is
    relative. An absolute path in a warning is the build machine's layout: the
    same project and the same defect print a different message on every
    checkout, which defeats comparing CI logs, deduplicating warnings and
    pasting one into an issue. ubCode avoids absolute paths too, against two
    bases: an escaping reference relative to the MOUNT ROOT it escapes
    (``display_relative`` in ``ubc_parser_ctrl/src/mount_escape.rs``, through
    ``to_climbing_relative_path``), and a contested docname's claimants
    relative to the folder holding ``ubproject.toml``. This reader renders both
    relative to ``confdir``.

    Two different paths always render differently, so nothing that told two
    mounts apart is lost. ``path`` must be absolute: a relative one would be
    taken relative to the working directory. The separator is ``/`` on every
    platform, so one defect prints one line on Windows too.
    """
    return _render_path(path, confdir, os.path)


def _render_path(
    path: str | os.PathLike[str], confdir: Path | None, pathmod: ModuleType
) -> str:
    """:func:`render_path` with the platform's path module passed in (``ntpath``
    or ``posixpath``), so the Windows rendering is testable anywhere."""
    if confdir is None:
        rendered = os.fspath(path)
    else:
        try:
            rendered = pathmod.relpath(path, confdir)
        except ValueError:  # another drive: no relative form exists
            rendered = os.fspath(path)
    return rendered.replace(pathmod.sep, "/") if pathmod.sep != "/" else rendered


def mount_label(mount: MountConfig, index: int, confdir: Path | None = None) -> str:
    """Human-readable identifier for a mount, used in warning messages.

    Names the mount's position in the ``mounts`` config list plus its
    source path, so a warning is actionable without counting config
    blocks: ``mounts[0] (dir=../bundles/api)`` in directory mode, or
    ``mounts[1] (files=../a.rst, ../b.rst)`` in file-list mode — each path
    rendered by :func:`render_path` against ``confdir``.
    """
    if mount.dir is not None:
        source = f"dir={render_path(mount.dir, confdir)}"
    else:
        rendered = (render_path(f, confdir) for f in mount.files or ())
        source = f"files={', '.join(rendered)}"
    return f"mounts[{index}] ({source})"


def _coerce_path(raw: Any, field_name: str = "dir") -> Path:
    """Accept Path or str; reject anything else."""
    if isinstance(raw, Path):
        return raw
    if isinstance(raw, str):
        return Path(raw)
    msg = f"{field_name} must be a string or Path; got {type(raw).__name__}."
    raise MountConfigError(msg)


def _coerce_files(raw: Any) -> tuple[Path, ...]:
    """Accept a non-empty list/tuple of strings/Paths and return a tuple of Paths."""
    if isinstance(raw, str) or not isinstance(raw, list | tuple):
        msg = (
            f"files must be a list or tuple of strings/Paths; got {type(raw).__name__}."
        )
        raise MountConfigError(msg)
    if not raw:
        msg = "files must contain at least one entry."
        raise MountConfigError(msg)
    collected: list[Path] = []
    for item in raw:
        if isinstance(item, Path):
            collected.append(item)
        elif isinstance(item, str):
            collected.append(Path(item))
        else:
            msg = (
                f"each entry in files must be a string or Path; "
                f"got {type(item).__name__} for {item!r}."
            )
            raise MountConfigError(msg)
    return tuple(collected)


def _coerce_pattern_list(field_name: str, raw: Any) -> tuple[str, ...]:
    """Accept a list/tuple of strings (possibly empty) and return a
    tuple. Used for both ``include`` and ``exclude`` glob lists; the
    ``field_name`` argument feeds the error messages."""
    # ``str`` is technically a sequence but never what we want here.
    if isinstance(raw, str) or not isinstance(raw, list | tuple):
        msg = (
            f"{field_name} must be a list or tuple of strings; "
            f"got {type(raw).__name__}."
        )
        raise MountConfigError(msg)
    for item in raw:
        if not isinstance(item, str):
            msg = (
                f"{field_name} entries must be strings; "
                f"got {type(item).__name__} for {item!r}."
            )
            raise MountConfigError(msg)
    return tuple(raw)


def _validate_dir_or_files(dir_: Path | None, files: tuple[Path, ...] | None) -> None:
    """Enforce ``dir`` / ``files`` mutual exclusion and the shape of a
    ``files`` list, raising :class:`MountConfigError` on violation.
    Extracted from ``MountConfig.__post_init__`` to keep that method's
    cyclomatic complexity inside ruff's threshold."""
    if dir_ is None and files is None:
        msg = (
            "Mount must declare either `dir` (directory mode) or "
            "`files` (file-list mode); got neither."
        )
        raise MountConfigError(msg)
    if dir_ is not None and files is not None:
        msg = (
            "Mount must declare either `dir` (directory mode) or "
            "`files` (file-list mode), not both."
        )
        raise MountConfigError(msg)
    if files is None:
        return
    if not isinstance(files, tuple):
        msg = f"files must be a tuple of paths; got {type(files).__name__}."
        raise MountConfigError(msg)
    if not files:
        msg = "files must contain at least one entry."
        raise MountConfigError(msg)
    for f in files:
        if not isinstance(f, Path):
            msg = (
                f"each entry in files must be a Path; got {type(f).__name__} for {f!r}."
            )
            raise MountConfigError(msg)


def _validate_files_root(
    files_root: Path | None, files: tuple[Path, ...] | None
) -> None:
    """Enforce the type of ``files_root`` and that it is a file-list key.

    On a directory mount it is a hard error, the posture this extension takes
    for every cross-key misuse (``attach_each`` on a ``dir`` mount is the
    precedent): a walked tree's docnames are already its paths below ``dir``,
    so the key could only be a mistake. Whether every listed file is under it
    is checked once the paths are anchored, in :func:`parse_mounts`.
    """
    if files_root is None:
        return
    if not isinstance(files_root, Path):
        msg = f"files_root must be a Path; got {type(files_root).__name__}."
        raise MountConfigError(msg)
    if files is None:
        msg = (
            "files_root is only valid in file-list mode (files = [...]); a "
            "directory mount's docnames are already its files' paths below dir."
        )
        raise MountConfigError(msg)


def files_root_tail(files_root: Path, listed: Path) -> str | None:
    """``listed``'s path below ``files_root``, POSIX-separated, or ``None``.

    LEXICAL on both sides: neither path is resolved, so a listed file that is a
    symlink (Bazel stages every file as one) is named by the path it is LISTED
    under, wherever it points. ``None`` when ``listed`` is not strictly below
    the root -- outside it, or the root itself. Compared through
    :func:`os.path.normcase`, as the confinement check compares, so on Windows
    a difference in case alone does not put a file outside; the tail keeps the
    listed file's own spelling.
    """
    root_parts = PurePath(os.path.normcase(files_root)).parts
    listed_parts = PurePath(os.path.normcase(listed)).parts
    if len(listed_parts) <= len(root_parts):
        return None
    if listed_parts[: len(root_parts)] != root_parts:
        return None
    return PurePath(*listed.parts[len(root_parts) :]).as_posix()


def _check_files_under_root(mount: MountConfig, index: int, confdir: Path) -> None:
    """Refuse a mount listing a file that is not lexically below its ``files_root``.

    A hard :class:`MountConfigError` naming every such file at once, so one
    edit fixes the list: a file with no path below the root has no docname,
    and this reader does not guess one for a configuration it cannot interpret.
    Paths are compared once anchored (:func:`lexical_path`), never resolved.
    """
    if mount.files_root is None or mount.files is None:
        return
    outside = [f for f in mount.files if files_root_tail(mount.files_root, f) is None]
    if not outside:
        return
    listed = ", ".join(render_path(f, confdir) for f in outside)
    msg = (
        f"sphinx-mounts: mounts[{index}] lists file(s) not under its files_root "
        f"{render_path(mount.files_root, confdir)}: {listed}. A file's docname "
        f"is its path below files_root, so a file outside it has none. List "
        f"only files below files_root, or move files_root up to a directory "
        f"that holds them all. The comparison is on the paths as written "
        f"(anchored, '..' collapsed), never on where a symlink points."
    )
    raise MountConfigError(msg)


def _validate_attach_each(
    attach_each: bool,
    files: tuple[Path, ...] | None,
    attach_to: str | None,
    entry_doc: str,
) -> None:
    """Enforce the type and constraints on ``attach_each``.

    ``attach_each`` only makes sense for a file-list mount that wires every
    listed file into a host toctree. Extracted from
    ``MountConfig.__post_init__`` to keep its complexity within ruff's
    threshold.
    """
    if not isinstance(attach_each, bool):
        msg = f"attach_each must be a boolean; got {type(attach_each).__name__}."
        raise MountConfigError(msg)
    if not attach_each:
        return
    if files is None:
        msg = (
            "attach_each is only valid in file-list mode (files = [...]); a "
            "directory mount has a single entry doc that toctrees its tree."
        )
        raise MountConfigError(msg)
    if attach_to is None:
        msg = (
            "attach_each requires attach_to — it wires every listed file into "
            "that host doc's toctree."
        )
        raise MountConfigError(msg)
    if entry_doc != "index":
        msg = (
            "attach_each attaches every listed file, so entry_doc is "
            "meaningless; set attach_each or entry_doc, not both."
        )
        raise MountConfigError(msg)


def _validate_path_check(path_check: object) -> None:
    """Enforce the type and the accepted values of ``path_check``.

    Extracted from ``MountConfig.__post_init__`` to keep that method's branch
    count inside ruff's threshold, exactly as :func:`_validate_dir_or_files`
    and :func:`_validate_attach_each` already are.
    """
    if not isinstance(path_check, str):
        msg = f"path_check must be a string; got {type(path_check).__name__}."
        raise MountConfigError(msg)
    if path_check not in {"error", "warn", "off"}:
        msg = f"path_check must be one of 'error', 'warn', 'off'; got {path_check!r}."
        raise MountConfigError(msg)


#: The characters a ``path_check_allow`` entry may not hold: a glob in every
#: dialect a reader of the key uses. ``[`` and ``{`` are not among them — they are
#: ordinary file-name characters (``app/[slug]/BUILD``), taken literally.
_GLOB_CHARACTERS = frozenset("*?")


#: The endings that make a ``path_check_allow`` entry a FOLDER: ``/`` everywhere,
#: and the platform's own separator, so ``\`` on Windows (sphinx-needs#2700).
_FOLDER_ENDINGS = ("/", os.sep)


def _is_folder_spelling(item: str) -> bool:
    """Whether a ``path_check_allow`` entry, as written, names a folder.

    The intent is in the spelling, never inferred from the disk: a trailing
    separator names a folder, anything else exactly one file, whatever happens
    to exist at that path.
    """
    return item.endswith(_FOLDER_ENDINGS)


def _refuse_allow_spelling(item: str) -> None:
    """Refuse an entry AS WRITTEN: a glob.

    Judged on the authored spelling, before anchoring, so a checkout whose own
    path holds a glob character (``/src/proj[old]/``, or ``*`` on POSIX) never
    turns an entry into a refused pattern.
    """
    if _GLOB_CHARACTERS & set(item):
        msg = (
            f"path_check_allow entries are exact paths, not patterns: {item!r} "
            f"holds the glob characters `*` or `?`, which would let one entry widen "
            f"the check to whatever matches. Name each file the bundle references, "
            f"or the folder that holds them with a trailing '/' "
            f"(`[` and `{{` are taken literally)."
        )
        raise MountConfigError(msg)


class _AnchoredEntry(str):
    """A ``path_check_allow`` entry from a TOML file, already judged as written
    and anchored at its file (:func:`_anchor_toml_paths`), so it is not judged
    again: its anchored form holds the directories it was anchored under. A
    folder entry keeps its trailing separator across the anchoring."""

    __slots__ = ()


def _coerce_allow_list(raw: Any) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """Split a list/tuple of ``path_check_allow`` entries into its files and its
    folders, by spelling (:func:`_is_folder_spelling`).

    A string or a path is the spelling the user wrote in ``conf.py``: a glob is
    refused here (:func:`_refuse_allow_spelling`), and a trailing separator is
    read here, before :class:`~pathlib.Path` would drop it — so a ``Path``,
    which cannot carry one, always names a file. A TOML entry arrives as an
    :class:`_AnchoredEntry`, anchored at its file once its spelling was judged
    (:func:`_anchor_toml_paths`), its trailing separator kept.
    """
    if isinstance(raw, str) or not isinstance(raw, list | tuple):
        msg = f"path_check_allow must be a list of paths; got {type(raw).__name__}."
        raise MountConfigError(msg)
    files: list[Path] = []
    folders: list[Path] = []
    for item in raw:
        if not isinstance(item, str | os.PathLike):
            msg = (
                f"path_check_allow entries must be strings; "
                f"got {type(item).__name__} for {item!r}."
            )
            raise MountConfigError(msg)
        spelled = os.fspath(item)
        if not isinstance(item, _AnchoredEntry):
            _refuse_allow_spelling(spelled)
        (folders if _is_folder_spelling(spelled) else files).append(Path(spelled))
    return tuple(files), tuple(folders)


def _validate_path_check_allow(allow: object) -> None:
    """Enforce the type of ``path_check_allow`` (or of its folders): a tuple of
    paths.

    What each entry names on disk is judged once the entries are anchored, by
    :func:`_check_allow_entries`.
    """
    if not isinstance(allow, tuple):
        msg = f"path_check_allow must be a tuple of paths; got {type(allow).__name__}."
        raise MountConfigError(msg)
    for entry in allow:
        if not isinstance(entry, Path):
            msg = (
                f"path_check_allow entries must be Paths; "
                f"got {type(entry).__name__} for {entry!r}."
            )
            raise MountConfigError(msg)


def _check_allow_entries(mount: MountConfig, index: int, confdir: Path) -> None:
    """Refuse a ``path_check_allow`` entry whose spelling and disk disagree.

    A file entry (no trailing separator) naming an existing directory, and a
    folder entry (a trailing separator) naming an existing file: the spelling
    is the intent (§4 of the mapping contract), and an entry never widens, or
    narrows, because of what happens to exist. The message says which spelling
    would do what the user meant. Judged through symlinks: a link to a
    directory is refused like the directory, a link to a file like the file. An
    entry that does not exist (a dangling link included) is silent: it may be
    generated after the configuration is read. Run once the entries are
    anchored, so each is named relative to ``confdir``; a glob was refused
    earlier, on the spelling the user wrote (:func:`_refuse_allow_spelling`).
    """
    directories = [entry for entry in mount.path_check_allow if entry.is_dir()]
    if directories:
        listed = ", ".join(render_path(entry, confdir) for entry in directories)
        msg = (
            f"sphinx-mounts: mounts[{index}] path_check_allow names a directory "
            f"without a trailing '/': {listed}. An entry without one names a single "
            f"file; to allow every file below the folder, write the entry as a "
            f"string with a trailing '/' (a pathlib.Path cannot keep one), or list "
            f"it in path_check_allow_folders on a MountConfig built in Python."
        )
        raise MountConfigError(msg)
    files = [
        entry
        for entry in mount.path_check_allow_folders
        if entry.exists() and not entry.is_dir()
    ]
    if files:
        listed = ", ".join(render_path(entry, confdir) for entry in files)
        msg = (
            f"sphinx-mounts: mounts[{index}] path_check_allow names a file with a "
            f"trailing '/': {listed}. A trailing '/' names a folder; write the entry "
            f"without the trailing '/' to allow just that file."
        )
        raise MountConfigError(msg)


def _normalise_docname(value: str) -> str:
    """Normalise a validated docname-shaped value: trailing ``/`` off, then NFC.

    The two normalisations the contract (§4.1 rule 6) applies to ``mount_at``,
    ``attach_to`` and ``entry_doc`` alike. A leading ``/`` is rejected before
    this runs, so stripping the right end is stripping both.

    NFC because Sphinx NFC-normalises every host docname (``path_stabilize``),
    so every ``:doc:`` role and toctree entry compares against NFC. A value kept
    in a decomposed form (NFD, which macOS and many editors write) produced
    docnames that render identically to, and never compare equal with, the
    spelling every reference uses (sphinx-needs#1855). ubCode normalises the same
    three keys, so this is also what makes both readers derive one docname from
    one file. For ASCII it is a no-op.
    """
    return unicodedata.normalize("NFC", value.rstrip("/"))


def _validate_relative_docname(field_name: str, value: object) -> None:
    """Validate a relative docname-shaped string field.

    Used by :class:`MountConfig` for ``mount_at``, ``attach_to``, and
    ``entry_doc``. The accepted shape is exactly:

    * a non-empty string;
    * no leading ``/`` — a docname is always relative;
    * no ``..`` component;
    * no *interior* empty segment (``a//b``) and no ``.`` segment
      (``a/./b``, or a bare ``.``);
    * no leading or trailing whitespace, in the value or in any segment.

    Everything outside that is a hard :class:`MountConfigError`, in line with
    the doctrine that a configuration this extension cannot interpret is not
    suppressible. Those shapes used to be accepted verbatim, and a docname is
    matched **literally** rather than resolved as a filesystem path, so each
    of them produced something no host document can ever be:

    * ``a//b`` and ``" a/b "`` gave a docname holding an empty segment or a
      space, leaving the mount silently unreferenceable;
    * ``.`` was worse than unreferenceable. Written to mean "the project
      root", it produced the docname ``./index`` alongside the host's own
      ``index``: two distinct docnames resolving to one output file, so the
      mounted page was overwritten with no diagnostic at all. Omitting
      ``mount_at`` is how a root mount is expressed.

    Being strict here also keeps the accepted shape describable in a few lines
    for a second implementation, which "accepted but never usable" is not.

    Trailing slashes are normalised rather than rejected (``a/b/`` -> ``a/b``),
    because a docname written with a trailing separator is a natural way to
    write it and means exactly one thing; so is the Unicode form (NFC). This
    function does not normalise; the caller does, uniformly for all three
    fields, through :func:`_normalise_docname`.
    """
    if not isinstance(value, str):
        msg = f"{field_name} must be a string; got {type(value).__name__}."
        raise MountConfigError(msg)
    if not value:
        msg = f"{field_name} must be a non-empty string."
        raise MountConfigError(msg)
    if value.startswith("/"):
        msg = (
            f"{field_name} must not start with '/'; got {value!r}. "
            "Use a relative docname such as 'index' or '_generated/api-foo'."
        )
        raise MountConfigError(msg)
    if ".." in Path(value).parts:
        msg = f"{field_name} must not contain '..' components; got {value!r}."
        raise MountConfigError(msg)
    if value != value.strip():
        msg = (
            f"{field_name} must not have leading or trailing whitespace; "
            f"got {value!r}. Docnames are matched exactly, so the surrounding "
            f"space would make it unreferenceable."
        )
        raise MountConfigError(msg)
    # Trailing slashes are stripped by the caller, so only interior empties
    # are a problem here. ``"a//b".strip("/").split("/")`` is ``['a', '', 'b']``.
    segments = value.strip("/").split("/")
    if any(segment in ("", ".") for segment in segments):
        msg = (
            f"{field_name} must not contain an empty or '.' path segment; got "
            f"{value!r}. Docnames are matched literally, not resolved as "
            f"filesystem paths, so 'a/./b' is a different docname from 'a/b' "
            f"and '.' is not a way to write the project root — omit "
            f"{field_name} instead."
        )
        raise MountConfigError(msg)
    if any(segment != segment.strip() for segment in segments):
        msg = (
            f"{field_name} must not have whitespace around a path segment; "
            f"got {value!r}."
        )
        raise MountConfigError(msg)


def parse_mounts(raw: Any, confdir: Path) -> tuple[MountConfig, ...]:
    """Validate and normalize the user-provided ``mounts`` config.

    :param raw: Whatever the user set ``mounts`` to in ``conf.py``, or the
        list extracted from the TOML config file. Expected to be a sequence
        of mappings or :class:`MountConfig` instances.
    :param confdir: Confdir path, used to resolve relative ``dir`` paths.
    :return: Tuple of validated mount configs with absolute ``dir`` paths.
    :raises MountConfigError: If ``raw`` is not a sequence of mappings, a
        mapping fails validation, or a ``dir``/``files`` path cannot be
        resolved. These are hard, non-suppressible errors — the build
        cannot proceed with an unreadable configuration. A path that
        resolves but does *not exist on disk* is not an error here: it is
        reported as a ``mounts.missing_path`` warning at mount time, so a
        build whose upstream bundle is absent (e.g. CI that has not run the
        Bazel build yet) can still proceed.
    """
    if raw is None:
        return ()
    if not isinstance(raw, list | tuple):
        msg = f"`mounts` must be a list of mappings; got {type(raw).__name__}."
        raise MountConfigError(msg)

    resolved: list[MountConfig] = []
    for index, entry in enumerate(raw):
        mount = _entry_to_mount_config(entry, index, confdir)
        resolved_dir = (
            _resolve_dir(mount.dir, confdir) if mount.dir is not None else None
        )
        resolved_files = (
            _resolve_files(mount.files, confdir) if mount.files is not None else None
        )
        anchored = replace(
            mount,
            dir=resolved_dir,
            files=resolved_files,
            files_root=(
                None
                if mount.files_root is None
                else lexical_path(mount.files_root, confdir)
            ),
            path_check_allow=tuple(
                lexical_path(entry, confdir) for entry in mount.path_check_allow
            ),
            path_check_allow_folders=tuple(
                lexical_path(entry, confdir) for entry in mount.path_check_allow_folders
            ),
        )
        _check_files_under_root(anchored, index, confdir)
        _check_allow_entries(anchored, index, confdir)
        resolved.append(anchored)
    return tuple(resolved)


def _entry_to_mount_config(
    entry: Any, index: int, confdir: Path | None = None
) -> MountConfig:
    if isinstance(entry, MountConfig):
        return entry
    if isinstance(entry, Mapping):
        return MountConfig.from_dict(entry, confdir)
    msg = (
        f"`mounts[{index}]` must be a mapping or MountConfig; "
        f"got {type(entry).__name__}."
    )
    raise MountConfigError(msg)


def lexical_path(path: Path, anchor: Path) -> Path:
    """``path`` made absolute against ``anchor``, ``..`` collapsed, symlinks KEPT.

    The path a mount records (``design/mapping-contract.md`` §3): what the user
    wrote, anchored, with ``.`` and ``..`` segments removed by
    :func:`os.path.normpath` — lexically, never by asking the filesystem, so a
    ``bazel-bin`` link in it stays ``bazel-bin``. That is what makes a mounted
    page's path the same on every machine, and what ubCode computes
    (``normalize_path_to``). The resolved form, which depends on where a link
    target sits, is computed where identity matters — the confinement root and
    the invalidation signature — and never recorded.

    Collapsing ``..`` lexically is not what the operating system does after a
    symlink (``link/..`` is the link target's parent there); both readers
    collapse it lexically, so one written path means one thing in both.
    """
    joined = path if path.is_absolute() else anchor / path
    return Path(os.path.normpath(joined))


def _resolve_dir(mount_dir: Path, confdir: Path) -> Path:
    # Existence is checked at mount time (warn + skip), so a missing
    # directory does not fail the whole build here. Lexical: see
    # `lexical_path`.
    return lexical_path(mount_dir, confdir)


def _resolve_files(files: tuple[Path, ...], confdir: Path) -> tuple[Path, ...]:
    # Existence is checked per file at mount time (warn + skip). Lexical, so a
    # listed symlink keeps its own name: its docname tail is the LISTED
    # basename, and a relative reference is looked up beside the listed file.
    return tuple(lexical_path(raw_file, confdir) for raw_file in files)


#: Spelling recommended for new projects: ``[source]`` is the table that owns
#: source *discovery* in the shared ``ubproject.toml`` vocabulary, which is
#: where a mount belongs, and namespacing keeps the file's root from becoming
#: a flat bag of keys.
NAMESPACED_MOUNTS_LOCATION = "[[source.mounts]]"

#: The original spelling. Still fully supported — projects that use it do not
#: need to change anything — but new projects should prefer
#: :data:`NAMESPACED_MOUNTS_LOCATION`.
TOP_LEVEL_MOUNTS_LOCATION = "[[mounts]]"


def mount_gate_label(index: int, condition: str) -> str:
    """Identify a mount's ``if`` gate, in every message about that gate.

    Deliberately the same shape as :attr:`VariantRule.label` — the array's
    spelling, the entry's index, and the condition as written. The two keys
    are one grammar and one validator, so a message that names one of them
    must not read as a different kind of thing from a message that names the
    other. It is also what the toctree downgrade interpolates, where the two
    arrive side by side in one build's output.

    Not :func:`mount_label`: that one names the mount's *source* for a message
    about the bundle (``mounts[0] (dir=/abs/path)``), which is the wrong
    handle for a message about the condition the author wrote.
    """
    return f"{NAMESPACED_MOUNTS_LOCATION}[{index}] (if = {condition!r})"


def load_mounts_from_toml(
    toml_path: Path, confdir: Path | None = None
) -> list[dict[str, Any]] | None:
    """Load the raw ``mounts`` list from a TOML configuration file.

    The array of tables is declared under ``[source]``:

    .. code-block:: toml

       [[source.mounts]]
       dir = "../other/docs"
       mount_at = "guides/other"
       include = ["**/*.rst"]       # optional allowlist
       exclude = ["**/internal/**", "*.tmp"]
       gitignore = false            # don't honour the sibling repo's .gitignore
       attach_to = "index"          # extend a toctree in index.rst
       toctree_index = 0            # which toctree (0-based)
       entry_doc = "index"          # which file inside the mount

    ``[source]`` is the table that owns source *discovery* in the
    ``ubproject.toml`` vocabulary shared with sibling tooling, and namespacing
    keeps the file's root from becoming a flat bag of keys.

    The original top-level ``[[mounts]]`` spelling is **deprecated**. It is
    still read, with identical meaning in every respect, and reported as
    ``mounts.deprecated_location``. It is deliberately still honoured rather
    than ignored: sibling readers of this same file recognise only
    ``[[source.mounts]]``, so warning-while-honouring is what keeps both
    readers agreeing about the project during a migration.

    Declaring **both** in one file is a hard error rather than a precedence
    puzzle: which one wins is not something a reader should have to know. A
    deprecated declaration is still a declaration.

    The TOML file is the *primary* config target so that non-Python tooling
    (IDE extensions, language servers, build-system integrations) can read
    the same configuration without evaluating ``conf.py``.

    **Path anchoring.** Relative paths in ``dir`` and ``files`` are
    resolved to absolute paths against the **directory containing the
    file that declared the array**, not against the Sphinx ``confdir``.
    The TOML file is self-describing: moving it as a unit keeps its
    relative paths meaningful, and a TOML placed in a subdirectory of
    ``confdir`` does not silently re-anchor. Absolute paths are left
    untouched.

    **``extend``.** The file is read with every file its top-level
    ``extend`` names (:func:`load_toml_project`), by ubCode's rule for the
    array: it is taken WHOLE from the nearest file of the chain that declares
    it -- a child declaring one mount does not keep its base's three -- and is
    anchored at that file's directory. The two spellings are one setting: the
    nearest file declaring EITHER wins, so a child's ``[[source.mounts]]``
    replaces a base's deprecated ``[[mounts]]`` and the reverse; both in one
    file is the error above.

    :param toml_path: Absolute path to a TOML file, as named (a symlink is not
        resolved: ``extend`` is followed from where the link is). May or may
        not exist.
    :return: The raw list of mount tables (each a ``dict``), or ``None`` if
        ``toml_path`` does not exist or declares neither spelling. Returning
        ``None`` is not an error — callers fall back to the ``mounts`` value
        from ``conf.py``. Note that an explicitly declared *empty* array is
        not ``None``: it is a deliberate "this project has no mounts" and
        does override ``conf.py``.
    :raises TomlConfigError: If the file or a file it extends cannot be
        read, is not valid TOML, or the ``extend`` chain cannot be followed; if
        the project declares both spellings, or if the mounts array has the
        wrong shape. Those messages name the file relative to ``confdir``
        (:func:`render_path`), as every mount diagnostic names a path.
    """
    if not toml_path.is_file():
        return None
    chain = load_toml_project(toml_path)

    extracted = _extract_toml_mounts(chain, confdir)
    if extracted is None:
        return None
    raw_mounts, declared_in = extracted
    _anchor_toml_paths(
        raw_mounts,
        _named_directory(toml_path)
        if declared_in == chain.path
        else declared_in.parent,
    )
    return raw_mounts


def _named_directory(toml_path: Path) -> Path:
    """Where the named file's own relative paths are anchored: its resolved directory.

    ``extend`` is followed from the file as named, a symlink kept where it is, as
    ubCode follows it; the file's own paths are anchored at the directory of the
    file it resolves to, as they always were (ub-project's ``named_directory``).
    """
    return toml_path.resolve().parent


#: The ``[source]`` keys this extension reads, and the type each must have in EVERY
#: file of the chain (ubCode's typed per-file read): ``dir`` is ONE path, never an
#: array, and sibling tools refuse any other shape.
_SOURCE_TYPES: dict[str, type | tuple[type, ...]] = {
    "mounts": list,
    "variant_sources": list,
    "dir": str,
    "follow_links": bool,
}
_SOURCE_TYPE_WORDS = {
    "mounts": "an array of tables",
    "follow_links": "a boolean",
    "variant_sources": "an array of tables",
    "dir": (
        "a string: it names ONE source root, and sibling tools that read this "
        "same file reject any other shape (a project writing "
        '`dir = ["source"]` is unreadable to them; write `dir = "source"`)'
    ),
}
#: The ``[project]`` key this extension reads, held the same way.
_PROJECT_TYPES: dict[str, type | tuple[type, ...]] = {"srcdir": str}


def load_toml_project(toml_path: Path) -> ProjectChain:
    """Read *toml_path* and every file its top-level ``extend`` names.

    Both readers of the file go through this one call, so the mounts and the
    variant sources are read from one chain. The chain itself -- following
    ``extend``, refusing a cycle or a missing base -- is ub-project's
    (:func:`ub_project.load_project`); a refusal is a :class:`TomlConfigError`,
    exactly as a file that is not valid TOML is.

    Every file of the chain is then held, on its own, to the types of the keys
    this extension reads (``[source]`` and ``[project]`` tables, and their
    ``mounts``, ``variant_sources``, ``dir`` and ``srcdir``), as ubCode reads
    every file against its typed schema before it merges any: a value of the
    wrong type in a base is refused even where a nearer file replaces it.

    :param toml_path: The file as named: a symlink is not resolved, so
        ``extend`` is followed from the link's own directory, as ubCode does.
    :raises TomlConfigError: If a file of the chain cannot be read or parsed,
        the chain cannot be followed, or a key has the wrong type in any file
        (the message names that file).
    """
    try:
        chain = load_project(toml_path)
    except ProjectConfigError as e:
        # ub-project's message starts with the path: "<toml_path>: invalid TOML: ..."
        # (or, for a chain it cannot follow, names the files and the value)
        msg = f"sphinx-mounts: failed to parse TOML config {e}"
        raise TomlConfigError(msg) from e
    try:
        chain.check_types("source", _SOURCE_TYPES, describe=_SOURCE_TYPE_WORDS)
        chain.check_types("project", _PROJECT_TYPES)
    except ProjectConfigError as e:
        # ub-project's message names the file, the table and the key
        msg = f"sphinx-mounts: {e}"
        raise TomlConfigError(msg) from e
    return chain


def load_follow_links_from_toml(toml_path: Path) -> bool | None:
    """Read ``[source] follow_links`` from a TOML file and the files it extends.

    The ONE ``[source]`` key a mount consults beyond the ones this reader owns
    (``mapping-contract.md`` §1 rule 5, §10): ubCode's directory-mount walks
    inherit it, so reading it here is what keeps one file describing one
    document set when it says to follow directory symlinks. Merged key by key
    across an ``extend`` chain, the nearest file winning, as ubCode merges
    ``[source]``; every file is held to its type (a boolean).

    :return: The value, or ``None`` when the file does not exist or no file of
        the chain sets the key.
    :raises TomlConfigError: As :func:`load_toml_project`.
    """
    if not toml_path.is_file():
        return None
    source = load_toml_project(toml_path).merge().data.get("source")
    if not isinstance(source, Mapping):
        return None
    value = source.get("follow_links")
    return value if isinstance(value, bool) else None


def _declared_in(
    chain: ProjectChain, merged: MergedProject, key_path: tuple[str, ...]
) -> Path:
    """The file of the chain a value at *key_path* came from.

    Its origin when one file set it whole; otherwise the nearest file that
    holds it (a table merged from several); the named file when none does.
    """
    return merged.origin(key_path) or chain.nearest(key_path) or chain.path


def _declared_mounts(data: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """The mounts arrays one file declares, as ``(location, value)`` pairs."""
    declared: list[tuple[str, Any]] = []
    source = data.get("source")
    if isinstance(source, Mapping) and "mounts" in source:
        declared.append((NAMESPACED_MOUNTS_LOCATION, source["mounts"]))
    if "mounts" in data:
        declared.append((TOP_LEVEL_MOUNTS_LOCATION, data["mounts"]))
    return declared


def _extract_toml_mounts(
    chain: ProjectChain, confdir: Path | None = None
) -> tuple[list[dict[str, Any]], Path] | None:
    """Pick the mounts array out of the chain and validate its shape.

    The two spellings are ONE setting with two names, so the array is taken
    whole from the nearest file that declares EITHER: a child's
    ``[[source.mounts]]`` replaces a base's deprecated ``[[mounts]]``, and the
    reverse. That is ubCode's whole-list rule, with the two spellings counted
    as one key, as ubCode counts them; a merge of the two names as separate
    keys could never let a child migrate away from a base it cannot edit. Both
    spellings in ONE file of the chain is refused, whichever file the array is
    taken from, naming that file, as ubCode refuses it. Every other message
    names the file the array came from.

    :return: A copy of the raw list and the file it came from, or ``None`` when
        no file of the chain declares either spelling.
    :raises TomlConfigError: If one file declares both spellings, or the
        declared one is not an array of tables.
    """
    # Rule 1 holds per FILE: a file declaring both spellings is refused even
    # where a nearer file replaces its array, as ubCode refuses it at parse.
    nearest: tuple[Any, list[tuple[str, Any]]] | None = None
    for file in chain.files:
        declared = _declared_mounts(file.data)
        if len(declared) > 1:
            locations = " and ".join(location for location, _ in declared)
            msg = (
                f"sphinx-mounts: {render_path(file.path, confdir)} declares "
                f"mounts in two places: {locations}. Keep exactly one — merging "
                f"them silently, or picking a winner, would make the effective "
                f"mount list depend on a precedence rule nobody reading the file "
                f"can see. {NAMESPACED_MOUNTS_LOCATION} is the recommended "
                f"spelling."
            )
            raise TomlConfigError(msg)
        if declared and nearest is None:
            nearest = (file, declared)
    if nearest is None:
        return None
    file, declared = nearest
    toml_path = file.path
    shown = render_path(toml_path, confdir)

    location, raw_mounts = declared[0]
    # a copy: the paths are anchored in place, and the file's document is ub-project's
    raw_mounts = copy.deepcopy(raw_mounts)
    if location == TOP_LEVEL_MOUNTS_LOCATION:
        msg = (
            f"sphinx-mounts: `{TOP_LEVEL_MOUNTS_LOCATION}` in {shown} is "
            f"deprecated; rename the table header to "
            f"`{NAMESPACED_MOUNTS_LOCATION}`. Nothing else changes — the keys, "
            f"path anchoring and validation are identical. Suppress with "
            f'suppress_warnings = ["mounts.deprecated_location"] if you cannot '
            f"migrate yet."
        )
        log_warning(logger, msg, "deprecated_location")
    if not isinstance(raw_mounts, list):
        msg = (
            f"sphinx-mounts: `{location}` in {shown} must be an "
            f"array of tables; got {type(raw_mounts).__name__}."
        )
        raise TomlConfigError(msg)
    for index, entry in enumerate(raw_mounts):
        if not isinstance(entry, dict):
            msg = (
                f"sphinx-mounts: entry {index} of `{location}` in "
                f"{shown} must be a table; got {type(entry).__name__}."
            )
            raise TomlConfigError(msg)
    return raw_mounts, toml_path


def _anchor_toml_paths(raw_mounts: list[dict[str, Any]], base_dir: Path) -> None:
    """Make every relative ``dir`` / ``files`` / ``files_root`` /
    ``path_check_allow`` path absolute against
    ``base_dir``. Mutates ``raw_mounts`` in place. Non-string values and
    already-absolute paths are left untouched; semantic validation of
    types and shapes happens later in :meth:`MountConfig.from_dict`.

    A ``path_check_allow`` string is the one exception: its spelling is judged
    HERE, as written, and it leaves as an anchored :class:`_AnchoredEntry`,
    still ending with a separator when it was written with one."""
    for index, entry in enumerate(raw_mounts):
        if "dir" in entry:
            entry["dir"] = _anchor_one_path(entry["dir"], base_dir)
        if "files_root" in entry:
            entry["files_root"] = _anchor_one_path(entry["files_root"], base_dir)
        if "files" in entry and isinstance(entry["files"], list):
            entry["files"] = [_anchor_one_path(f, base_dir) for f in entry["files"]]
        if "path_check_allow" in entry and isinstance(entry["path_check_allow"], list):
            # A glob is refused as WRITTEN: anchoring prefixes the TOML's own
            # directory, whose name may hold a glob character. Anchoring also
            # collapses a trailing separator, which names a folder, so it is put
            # back. The anchored entry is marked, so it is not judged again.
            anchored: list[Any] = []
            for f in entry["path_check_allow"]:
                if isinstance(f, str):
                    try:
                        _refuse_allow_spelling(f)
                    except MountConfigError as err:
                        msg = f"sphinx-mounts: mounts[{index}] {err}"
                        raise MountConfigError(msg) from None
                    spelled = _anchor_one_path(f, base_dir)
                    if _is_folder_spelling(f) and not _is_folder_spelling(spelled):
                        spelled += "/"
                    f = _AnchoredEntry(spelled)
                anchored.append(f)
            entry["path_check_allow"] = anchored


def _anchor_one_path(value: Any, base_dir: Path) -> Any:
    """Return ``value`` unchanged unless it is a relative path string,
    in which case return its absolute, LEXICAL form anchored to ``base_dir``
    (:func:`lexical_path`: ``..`` collapsed, symlinks kept)."""
    if not isinstance(value, str):
        return value
    p = Path(value)
    if p.is_absolute():
        return value
    return str(lexical_path(p, base_dir))


# ---------------------------------------------------------------------------
# `[[source.variant_sources]]` — the variant rule reader
# ---------------------------------------------------------------------------


class VariantRuleError(ExtensionError):
    """Raised when a ``[[source.variant_sources]]`` rule cannot be honoured.

    Subclasses :class:`sphinx.errors.ExtensionError` for the same reason as
    :class:`TomlConfigError`, and for one more that is specific to this key:
    **report-and-drop fails OPEN.** Skipping a rule this reader cannot
    interpret leaves every file the rule named — including the files its
    perfectly valid patterns named — in the build, behind a diagnostic a
    project could suppress. For a key whose only purpose is keeping content out
    of a build, that is the one outcome that must not be possible, so the whole
    configuration is refused instead.

    Every message lists **every** offender at once. Fixing one refused pattern
    only to meet the next on the following build is the behaviour this avoids.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, modname="sphinx_mounts")


#: The key holding the rule array, nested under ``[source]``.
VARIANT_SOURCES_LOCATION = "[[source.variant_sources]]"

#: Keys a ``variant_sources`` entry may carry. Anything else is reported and
#: ignored, matching the mount-entry posture (see :meth:`MountConfig.from_dict`)
#: and ubCode's ``config.variant_source_unknown_key``.
VARIANT_RULE_KEYS = frozenset({"if", "files"})


@dataclass(frozen=True, slots=True)
class VariantRule:
    """One ``[[source.variant_sources]]`` entry, as authored.

    Fields:
        index: Position in the rule array, for messages that must name a rule.
        condition: The ``if`` expression, exactly as written.
        files: The rule's glob patterns, exactly as written. Kept authored
            rather than translated because a message has to be able to quote
            the spelling the user can edit, and because the two translations
            (:mod:`sphinx_mounts.dialect`) are per-target.
    """

    index: int
    condition: str
    files: tuple[str, ...]

    @property
    def label(self) -> str:
        """Human-readable identifier used in every message about this rule."""
        return f"{VARIANT_SOURCES_LOCATION}[{self.index}] (if = {self.condition!r})"


@dataclass(frozen=True, slots=True)
class VariantSourcesConfig:
    """Everything the variant reader takes out of one TOML file.

    Deliberately only the rule array and the source roots the rules anchor
    at, never a general ``[source]`` bridge — ``mapping-contract.md`` §1 rule
    5, nesting under ``[source]`` implies no inheritance, still holds — plus
    the files read themselves, for ``ub_project`` to read the variant data
    from. That read is deferred to the fold, past its "nothing gated" return:
    it opens the data file, and a project that gates nothing must not have a
    file it never uses opened, let alone refused.

    Fields:
        toml_path: The file named by ``sources_from_toml``, as named (a
            symlink is not resolved): the nearest file of :attr:`chain`.
        named_directory: Where :attr:`toml_path`'s own relative paths are
            anchored: the directory of the file it resolves to.
        rules_path: The file of the chain the rule array came from: the
            nearest one that declares it, or :attr:`toml_path` when none does.
            Messages about a rule name it.
        source_root: The resolved root a rule glob is anchored at. The layout
            guard compares it against Sphinx's ``srcdir``.
        rules: The declared rules, in array order.
        declared: Whether the ``variant_sources`` key was present at all. An
            empty array is a declaration ("this project has no rules") and is
            distinct from an absent key, exactly as ``mounts = []`` is.
        chain: The file and every file it ``extend``\\ s, each with its own
            parsed document. ``[variants]`` and the legacy ``[needs]
            variant_data*`` keys are read across it, from the top level, by
            ``ub_project.read_project_variants``.
    """

    toml_path: Path
    named_directory: Path
    rules_path: Path
    source_root: Path
    rules: tuple[VariantRule, ...]
    declared: bool
    chain: ProjectChain


def load_variant_sources_from_toml(toml_path: Path) -> VariantSourcesConfig | None:
    """Read ``[[source.variant_sources]]`` from a TOML file, keeping the document.

    .. code-block:: toml

       [source]
       dir = "source"                   # optional; the rules' anchor

       [[source.variant_sources]]
       if = "var.edition == 'pro'"
       files = ["reference/pro/**/*.rst"]

       [variants]                       # the variant data, read by ub_project
       data_file = "variants.json"

       [variants.data]
       edition = "basic"

    **Only these keys are read here.** This is not a general ``[source]``
    bridge: everything else under ``[source]`` belongs to whichever tool owns
    it. The variant data — ``[variants]``, or its legacy location ``[needs]
    variant_data*`` — is not read here at all: the chain is carried on the
    result, and ``ub_project`` reads it only where a variant map is needed.

    **``extend``.** The file is read with every file it extends
    (:func:`load_toml_project`), merged by ubCode's rule: the rule array is
    taken WHOLE from the nearest file that declares it, and ``[source] dir``
    and ``[project] srcdir`` key by key, each anchored at the directory of the
    file that set it.

    :param toml_path: Absolute path to a TOML file, as named (a symlink is not
        resolved: ``extend`` is followed from where the link is). May or may not
        exist.
    :return: The parsed values, or ``None`` when the file does not exist.
    :raises TomlConfigError: If a file of the chain is not valid TOML, the chain
        cannot be followed, a key has the wrong type in any file, or the rule
        array or an entry has the wrong shape.
    """
    if not toml_path.is_file():
        return None
    chain = load_toml_project(toml_path)
    merged = chain.merge()
    data = merged.data

    source = data.get("source")
    source = source if isinstance(source, Mapping) else {}
    project = data.get("project")
    project = project if isinstance(project, Mapping) else {}

    raw_rules = source.get("variant_sources")
    declared = "variant_sources" in source
    rules_path = _declared_in(chain, merged, ("source", "variant_sources"))
    rules = _extract_variant_rules(raw_rules, rules_path) if declared else ()
    named_directory = _named_directory(toml_path)

    return VariantSourcesConfig(
        toml_path=chain.path,
        named_directory=named_directory,
        rules_path=rules_path,
        source_root=_extract_source_root(
            source, project, chain, merged, named_directory
        ),
        rules=rules,
        declared=declared,
        chain=chain,
    )


def _extract_source_root(
    source: Mapping[str, Any],
    project: Mapping[str, Any],
    chain: ProjectChain,
    merged: MergedProject,
    named_directory: Path,
) -> Path:
    """Resolve the single root a rule glob is anchored at.

    ubCode's precedence, reproduced: ``[source] dir`` wins; the deprecated
    ``[project] srcdir`` stands when ``dir`` is unset; otherwise the root is
    the TOML file's own directory. Reading only the first of those was a
    fail-open hole — a project on the legacy key anchored its rules at the TOML
    directory here and at ``<toml dir>/<srcdir>`` in ubCode, and the layout
    guard passed on the wrong root with nothing said.

    **``dir`` is a STRING, not an array.** ubCode declares it as one
    (``Field<PathBuf>``, ``"type": "string"`` in its published schema), so an
    array is a hard deserialization failure there. Accepting one here would be
    a divergence of its own, and — worse — the layout refusal used to *advise*
    the array form, which would have left the project unreadable by the other
    tool. Every file of the chain is held to that type by
    :func:`load_toml_project`, so the value merged here is a string.

    An empty string means unset here. ubCode resolves it to the declaring
    file's own directory instead (``normalize_path_to("", base)``): a
    divergence older than ``extend``, documented rather than changed.

    Anchored at the directory of the file that set it and then resolved,
    exactly as a mount's IDENTITY root is (``mapping-contract.md`` §3: the
    path a mount records is lexical, the one it is compared by resolved), so
    the two cannot drift. Across an ``extend`` chain each key is taken from the
    nearest file that sets it, as ubCode merges ``[source]`` and ``[project]``,
    and with neither set the root is the directory of the file the rule array
    came from: ubCode anchors each file's rule globs at that file's own
    directory before it merges the chain.
    """
    raw = source.get("dir")
    key_path = ("source", "dir")
    if raw is None or raw == "":
        raw = project.get("srcdir")
        key_path = ("project", "srcdir")
    if raw is None or raw == "":
        return _anchor_directory(
            chain, merged, ("source", "variant_sources"), named_directory
        ).resolve()
    candidate = Path(str(raw))
    if candidate.is_absolute():
        return candidate.resolve()
    return (
        _anchor_directory(chain, merged, key_path, named_directory) / candidate
    ).resolve()


def _anchor_directory(
    chain: ProjectChain,
    merged: MergedProject,
    key_path: tuple[str, ...],
    named_directory: Path,
) -> Path:
    """The directory a relative path read at *key_path* is anchored at.

    The directory of the file of the chain that set it (:func:`_declared_in`),
    and *named_directory* when that is the named file -- the directory it
    resolves to, where its own paths were always anchored.
    """
    found = _declared_in(chain, merged, key_path)
    return named_directory if found == chain.path else found.parent


def _extract_variant_rules(raw: Any, toml_path: Path) -> tuple[VariantRule, ...]:
    """Validate the rule array's shape and turn it into :class:`VariantRule` s.

    Shape problems are hard :class:`TomlConfigError` s, matching
    :func:`_extract_toml_mounts`: a rule array this reader cannot even parse
    says nothing about which files the variant contains, and guessing is how a
    gating key fails open. Unknown *keys* are the exception — reported and
    ignored, per :data:`VARIANT_RULE_KEYS`.
    """
    if not isinstance(raw, list):
        msg = (
            f"sphinx-mounts: `{VARIANT_SOURCES_LOCATION}` in {toml_path} must "
            f"be an array of tables; got {type(raw).__name__}."
        )
        raise TomlConfigError(msg)
    rules: list[VariantRule] = []
    for index, entry in enumerate(raw):
        rules.append(_extract_variant_rule(entry, index, toml_path))
    return tuple(rules)


def _extract_variant_rule(entry: Any, index: int, toml_path: Path) -> VariantRule:
    """Validate one rule entry."""
    where = f"entry {index} of `{VARIANT_SOURCES_LOCATION}` in {toml_path}"
    if not isinstance(entry, Mapping):
        msg = f"sphinx-mounts: {where} must be a table; got {type(entry).__name__}."
        raise TomlConfigError(msg)
    unknown = sorted(set(entry) - VARIANT_RULE_KEYS)
    if unknown:
        msg = (
            f"sphinx-mounts: unknown `variant_sources` key(s) {unknown} on "
            f"{where}; they are ignored. Supported keys are "
            f"{sorted(VARIANT_RULE_KEYS)}."
        )
        log_warning(logger, msg, "unknown_key")
    condition = entry.get("if")
    if not isinstance(condition, str):
        msg = (
            f"sphinx-mounts: {where} must declare `if` as a string condition; "
            f"got {type(condition).__name__}."
        )
        raise TomlConfigError(msg)
    files = entry.get("files")
    if not isinstance(files, list) or not all(isinstance(item, str) for item in files):
        msg = (
            f"sphinx-mounts: {where} must declare `files` as an array of glob "
            f"strings; got {type(files).__name__}."
        )
        raise TomlConfigError(msg)
    return VariantRule(index=index, condition=condition, files=tuple(files))
