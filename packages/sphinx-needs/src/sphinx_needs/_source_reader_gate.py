"""The source tables of the ``needs_from_toml`` file that no loaded extension reads.

``[[source.variant_sources]]``, ``[[source.mounts]]`` and the deprecated top-level
``[[mounts]]`` decide which documents a project has. sphinx-needs does not read them:
sphinx-mounts does, and so does ubCode. sphinx-mounts reads ``[[mounts]]`` from 0.1.0, the
two ``[source]`` arrays from 0.2.0, and a table that reaches the file only through its
``extend`` chain from 0.5.0 (until then it read the named file alone). A build that loads
no reader for a table may publish a different document set from the one ubCode reads from
the same file, and nothing else says so; this module decides when to.

sphinx-mounts is never imported here (it is no dependency of sphinx-needs): whether it is
loaded is the application's ``extensions`` registry, and its version the installed
distribution's metadata.
"""

from __future__ import annotations

import importlib.metadata
import re
from collections.abc import Iterable, Mapping

from sphinx_needs._wording import joined
from ub_project import MergedProject, ProjectChain

#: The Sphinx extension that reads the source tables, and its distribution.
READER_EXTENSION = "sphinx_mounts"
READER_DISTRIBUTION = "sphinx-mounts"

Release = tuple[int, int, int]

VARIANT_SOURCES = "[[source.variant_sources]]"
SOURCE_MOUNTS = "[[source.mounts]]"
TOP_LEVEL_MOUNTS = "[[mounts]]"

#: Each table, its key path, and the first sphinx-mounts release that reads it in the
#: named file (its changelog, and the tags: 0.1.x reads ``data.get("mounts")`` alone).
TABLES: tuple[tuple[str, tuple[str, ...], Release], ...] = (
    (VARIANT_SOURCES, ("source", "variant_sources"), (0, 2, 0)),
    (SOURCE_MOUNTS, ("source", "mounts"), (0, 2, 0)),
    (TOP_LEVEL_MOUNTS, ("mounts",), (0, 1, 0)),
)

#: The first sphinx-mounts release that follows ``extend``, so reads a table a base
#: file declares.
EXTEND_SINCE: Release = (0, 5, 0)


def _declares(table: Mapping[str, object], key: str) -> bool:
    """Whether *table* declares *key*: present, and not an empty array (``[]`` says
    there is nothing to read, so nothing is lost when no one reads it)."""
    return key in table and table[key] != []


def _value_at(doc: Mapping[str, object], key_path: tuple[str, ...]) -> bool:
    """Whether *doc* declares the array at *key_path*, inside the tables it names."""
    current: object = doc
    for key in key_path[:-1]:
        if not isinstance(current, Mapping):
            return False
        current = current.get(key)
    return isinstance(current, Mapping) and _declares(current, key_path[-1])


def _has_key(doc: Mapping[str, object], key_path: tuple[str, ...]) -> bool:
    """Whether *doc* holds *key_path* at all, an empty array included."""
    current: object = doc
    for key in key_path:
        if not isinstance(current, Mapping) or key not in current:
            return False
        current = current[key]
    return True


def _mounts_setting(chain: ProjectChain) -> set[str]:
    """The mounts spellings sphinx-mounts reads: those of the nearest file of the chain
    that declares either (an empty array included).

    sphinx-mounts reads ``[[source.mounts]]`` and the deprecated ``[[mounts]]`` as ONE
    setting, taken whole from the nearest file declaring either spelling (its
    ``_extract_toml_mounts``), where ub-project merges them as two keys: a base's
    spelling the file shadows with the other is read by no release.
    """
    for file in chain.files:
        spellings = {
            table
            for table, key_path, _ in TABLES
            if table != VARIANT_SOURCES and _has_key(file.data, key_path)
        }
        if spellings:
            return spellings
    return set()


def declared_source_tables(
    chain: ProjectChain,
    merged: MergedProject,
) -> list[tuple[str, bool, Release]]:
    """The source tables the merged document declares, in a fixed order: each with
    whether it reaches the named file only through ``extend``, and the first
    sphinx-mounts release that reads it there.

    They are read at the top level of the file, whatever ``needs_from_toml_table``
    says, as sphinx-mounts reads them.

    :param chain: The file and the files it extends, nearest first.
    :param merged: *chain* merged.
    """
    mounts = _mounts_setting(chain)
    found: list[tuple[str, bool, Release]] = []
    for table, key_path, since in TABLES:
        if table != VARIANT_SOURCES and table not in mounts:
            continue
        if not _value_at(merged.data, key_path):
            continue
        origin = merged.origin(key_path)
        inherited = origin is not None and origin != merged.path
        found.append(
            (table, inherited, max(since, EXTEND_SINCE) if inherited else since)
        )
    return found


def installed_reader_version() -> str | None:
    """The installed sphinx-mounts version, or ``None`` when its metadata is absent."""
    try:
        return importlib.metadata.version(READER_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError:
        return None


def _release(version: str) -> Release | None:
    """The release segment of *version*, padded to three parts (``0.2`` is
    ``(0, 2, 0)``, ``0.1.4rc1`` is ``(0, 1, 4)``), or ``None`` when it does not start
    with one."""
    match = re.match(r"\d+(?:\.\d+)*", version.strip())
    if match is None:
        return None
    parts = [int(part) for part in match.group().split(".")] + [0, 0]
    return (parts[0], parts[1], parts[2])


def reader_loaded(extensions: Iterable[str]) -> bool:
    """Whether sphinx-mounts is among the registered extensions, under its package
    name or one of its modules (``sphinx_mounts.extension`` holds its ``setup``)."""
    return any(
        name == READER_EXTENSION or name.startswith(f"{READER_EXTENSION}.")
        for name in extensions
    )


def unread_source_tables_message(
    chain: ProjectChain,
    merged: MergedProject,
    toml_name: str,
    *,
    extensions: Iterable[str],
) -> str | None:
    """The warning to give for the source tables the merged document declares that no
    loaded extension reads, or ``None`` when every one is read (or none is declared).

    :param chain: The TOML file sphinx-needs reads and the files it extends.
    :param merged: *chain* merged.
    :param toml_name: How the file is named in the message (relative to the confdir).
    :param extensions: The names of the extensions Sphinx registered (not the
        ``extensions`` list: what another extension's ``setup`` loads counts).
    """
    declared = declared_source_tables(chain, merged)
    if not declared:
        return None
    if not reader_loaded(extensions):
        tables = [table for table, _, _ in declared]
        reader = "no loaded extension reads"
        remedy = f"Add '{READER_EXTENSION}' to extensions."
    else:
        version = installed_reader_version()
        release = None if version is None else _release(version)
        # an unknown version is given the benefit of the doubt: the reader is loaded
        if release is None:
            return None
        unread = [entry for entry in declared if release < entry[2]]
        if not unread:
            return None
        tables = [
            f"{table} (inherited through extend)" if inherited else table
            for table, inherited, _ in unread
        ]
        since = ".".join(str(part) for part in max(entry[2] for entry in unread))
        reader = f"{READER_DISTRIBUTION} {version} does not read"
        remedy = f"Upgrade {READER_DISTRIBUTION} to {since} or later."
    pronoun = "it" if len(tables) == 1 else "them"
    return (
        f"'needs_from_toml' file '{toml_name}' declares {joined(tables)}, which "
        f"{reader}: this build ignores {pronoun}, so its document set can differ from "
        f"the one ubCode reads from the same file. {remedy}"
    )
