"""The source tables of the ``needs_from_toml`` file that no loaded extension reads.

``[[source.variant_sources]]``, ``[[source.mounts]]`` and the deprecated top-level
``[[mounts]]`` decide which documents a project has. sphinx-needs does not read them:
sphinx-mounts does (``variant_sources`` from 0.2.0), and so does ubCode. A build that
loads no reader for them publishes a different document set from the one ubCode reads
from the same file, and nothing else says so; this module decides when to.

sphinx-mounts is never imported here (it is no dependency of sphinx-needs): whether it is
loaded is the application's ``extensions`` registry, and its version the installed
distribution's metadata.
"""

from __future__ import annotations

import importlib.metadata
import re
from collections.abc import Container, Mapping

from sphinx_needs._wording import joined

#: The Sphinx extension that reads the source tables, and its distribution.
READER_EXTENSION = "sphinx_mounts"
READER_DISTRIBUTION = "sphinx-mounts"

#: The first sphinx-mounts release that reads ``[[source.variant_sources]]``.
VARIANT_SOURCES_SINCE = (0, 2, 0)

VARIANT_SOURCES = "[[source.variant_sources]]"
SOURCE_MOUNTS = "[[source.mounts]]"
TOP_LEVEL_MOUNTS = "[[mounts]]"


def _declares(table: Mapping[str, object], key: str) -> bool:
    """Whether *table* declares *key*: present, and not an empty array (``[]`` says
    there is nothing to read, so nothing is lost when no one reads it)."""
    return key in table and table[key] != []


def declared_source_tables(doc: Mapping[str, object]) -> list[str]:
    """The source tables the TOML document *doc* declares, in a fixed order.

    They are read at the top level of the file, whatever ``needs_from_toml_table``
    says, as sphinx-mounts reads them.
    """
    found: list[str] = []
    source = doc.get("source")
    if isinstance(source, Mapping):
        if _declares(source, "variant_sources"):
            found.append(VARIANT_SOURCES)
        if _declares(source, "mounts"):
            found.append(SOURCE_MOUNTS)
    if _declares(doc, "mounts"):
        found.append(TOP_LEVEL_MOUNTS)
    return found


def installed_reader_version() -> str | None:
    """The installed sphinx-mounts version, or ``None`` when its metadata is absent."""
    try:
        return importlib.metadata.version(READER_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError:
        return None


def _release(version: str) -> tuple[int, ...] | None:
    """The release segment of *version*, padded to three parts (``0.2`` is
    ``(0, 2, 0)``, ``0.1.4rc1`` is ``(0, 1, 4)``), or ``None`` when it does not start
    with one."""
    match = re.match(r"\d+(?:\.\d+)*", version.strip())
    if match is None:
        return None
    parts = tuple(int(part) for part in match.group().split("."))
    return parts + (0,) * (3 - len(parts))


def unread_source_tables_message(
    doc: Mapping[str, object],
    toml_name: str,
    *,
    extensions: Container[str],
) -> str | None:
    """The warning to give for the source tables *doc* declares that no loaded
    extension reads, or ``None`` when every one is read (or none is declared).

    :param doc: The (merged) TOML document sphinx-needs reads.
    :param toml_name: How the file is named in the message (relative to the confdir).
    :param extensions: The names of the loaded Sphinx extensions.
    """
    tables = declared_source_tables(doc)
    if not tables:
        return None
    if READER_EXTENSION not in extensions:
        reader = "no loaded extension reads"
        remedy = f"Add '{READER_EXTENSION}' to extensions."
    else:
        if VARIANT_SOURCES not in tables:
            return None
        version = installed_reader_version()
        release = None if version is None else _release(version)
        # an unknown version is given the benefit of the doubt: the reader is loaded
        if release is None or release >= VARIANT_SOURCES_SINCE:
            return None
        tables = [VARIANT_SOURCES]
        reader = f"{READER_DISTRIBUTION} {version} does not read"
        since = ".".join(str(part) for part in VARIANT_SOURCES_SINCE)
        remedy = f"Upgrade {READER_DISTRIBUTION} to {since} or later."
    pronoun = "it" if len(tables) == 1 else "them"
    return (
        f"'needs_from_toml' file '{toml_name}' declares {joined(tables)}, which "
        f"{reader}: this build ignores {pronoun}, so its document set can differ from "
        f"the one ubCode reads from the same file. {remedy}"
    )
