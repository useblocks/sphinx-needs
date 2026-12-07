"""Reading the tables from ``ubproject.toml``, and from ``conf.py`` (contract §2, §2.5).

The tables are read once, at ``config-inited``, into the confval
``ub_directives_resolved`` -- registered ``rebuild="env"``, so a change to any of them
changes a configuration value and Sphinx re-reads every document, exactly as
``needs_from_toml`` gets it. What is stored is plain, picklable data: the raw tables and
where each came from. Checking them is each mechanism's own business.

The project file is read through ub-project with its ``extend`` chain (§2.1): the file
and every file it inherits from, merged by ubCode's rule, under which each ``[parse]``
key is taken whole from the nearest file that sets it. Where each table came from is the
file that set it.

Four confvals mirror the tables (§2.5, Sphinx only). A key the project's ``[parse]``
table SETS replaces the confval's value whole (sphinx-needs' per-key rule), unless the
confval was given with ``-D``; a ``conf.py`` value must be one TOML could have written.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.errors import ConfigError

from ub_project import (
    ProjectChain,
    ProjectConfigError,
    find_project_config,
    load_project,
    read_project_variants,
    select_table,
)

#: The name of the confval holding what was read.
CONFVAL = "ub_directives_resolved"

#: The tables this package reads, under ``[parse]``.
TABLES = ("directive_presets", "directive_templates", "template_contexts")

#: The ``conf.py`` confval of each ``[parse]`` key (§2.5).
CONFVALS = {
    "directive_presets": "ub_directive_presets",
    "directive_templates": "ub_directive_templates",
    "template_contexts": "ub_template_contexts",
    "ub_template_enabled": "ub_template_enabled",
}

#: The signed 64-bit range, ``[_I64_MIN, _I64_END)``: what a TOML integer can be.
_I64_MIN = -(2**63)
_I64_END = 2**63


def empty() -> dict[str, Any]:
    """What a project without ``ubproject.toml`` (or without the tables) reads."""
    return {
        "file": None,
        "directive_presets": {},
        "directive_templates": {},
        "template_contexts": {},
        "ub_template_enabled": False,
        "variants": None,
        # where each table (and the switch) was read from: the TOML file that set it
        # (the named file or a file it extends), or conf.py
        "sources": dict.fromkeys(CONFVALS),
    }


def project_file(app: Sphinx) -> Path | None:
    """The one file the tables are read from: sphinx-needs' ``needs_from_toml`` when it
    is set, so both read the same file, else the one ub-project finds from the
    ``confdir``. It is never resolved: a symlinked file's ``extend`` is followed from the
    link's own directory, as ubCode follows it (ub-project's contract §11.1)."""
    confdir = Path(app.confdir)
    from_toml = getattr(app.config, "needs_from_toml", None)
    if isinstance(from_toml, str) and from_toml:
        return confdir / from_toml
    return find_project_config(confdir)


def _toml_value(value: Any, where: str) -> Any:
    """A ``conf.py`` value as the TOML that could have written it (§2.5), or a
    :class:`~sphinx.errors.ConfigError` naming the confval and the key path.

    Every value comes back as its EXACT base type, read through the base type's own
    method, so a subclass (an ``IntEnum``, a ``Markup``, a float with its own ``repr``)
    cannot change it: TOML has only the base types. Insertion order is file order; a tuple
    is a list."""
    if isinstance(value, dict):
        converted = {}
        for key, item in value.items():
            if not isinstance(key, str):
                msg = f"{where}: the key {key!r} is not a string, which every ubproject.toml key is"
                raise ConfigError(msg)
            converted[str.__str__(key)] = _toml_value(item, f"{where}[{key!r}]")
        return converted
    if isinstance(value, list | tuple):
        return [
            _toml_value(item, f"{where}[{index}]") for index, item in enumerate(value)
        ]
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        number = int.__int__(value)
        # by comparison: `in range(...)` scans an int subclass element by element
        if not _I64_MIN <= number < _I64_END:
            msg = f"{where}: {number} is outside the signed 64-bit range ubproject.toml integers have"
            raise ConfigError(msg)
        return number
    if isinstance(value, float):
        return float.__float__(value)
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, datetime.datetime):
        return datetime.datetime(
            value.year, value.month, value.day, value.hour, value.minute, value.second,
            value.microsecond, _offset(value), fold=value.fold,
        )  # fmt: skip
    if isinstance(value, datetime.date):
        return datetime.date(value.year, value.month, value.day)
    if isinstance(value, datetime.time):
        return datetime.time(
            value.hour, value.minute, value.second, value.microsecond, _offset(value),
            fold=value.fold,
        )  # fmt: skip
    if callable(value) or not isinstance(
        value, type(None) | set | frozenset | bytes | Path
    ):
        msg = (
            f"{where}: {value!r} is not a value ubproject.toml can hold -- contexts and the "
            "other tables are data only, never a function or a Python object (see the "
            "'Migrating from sphinx-jinja2' page)"
        )
        raise ConfigError(msg)
    msg = f"{where}: {value!r} is not a value ubproject.toml can hold"
    raise ConfigError(msg)


def _offset(value: datetime.datetime | datetime.time) -> datetime.timezone | None:
    """The fixed UTC offset of ``value``, all TOML can express (``None`` for none): a
    tzinfo class defined in ``conf.py`` would not survive the pickled environment."""
    offset = value.utcoffset() if value.tzinfo is not None else None
    return None if offset is None else datetime.timezone(offset)


def _from_confpy(config: Config) -> dict[str, Any]:
    """The four confvals, each checked and converted (§2.5), and each set to its
    converted value."""
    values: dict[str, Any] = {}
    for key, confval in CONFVALS.items():
        value = getattr(config, confval)
        if key == "ub_template_enabled":
            if not isinstance(value, bool):
                msg = f"{confval}: {value!r} must be True or False"
                raise ConfigError(msg)
            values[key] = value
            continue
        if not isinstance(value, dict):
            msg = f"{confval}: {value!r} must be a dict of entries, as [parse] {key} is a table"
            raise ConfigError(msg)
        try:
            values[key] = _toml_value(value, confval)
        except RecursionError:
            msg = f"{confval}: nested too deeply to be a value ubproject.toml can hold"
            raise ConfigError(msg) from None
        # the confval itself holds the converted data, so the pickled environment never
        # holds a conf.py class (an IntEnum member cannot be pickled) and a rebuild
        # compares data with data
        setattr(config, confval, values[key])
    return values


def read(app: Sphinx, config: Config) -> None:
    """``config-inited``: read the tables into :data:`CONFVAL` -- ``conf.py``'s four
    confvals first, then every key the project's ``[parse]`` sets, whole, except a
    confval given with ``-D`` (§2.5). The project is the file and its ``extend`` chain
    (§2.1); a chain that cannot be followed, a key of the wrong type in any of its files,
    and -- without sphinx-needs -- variant data ub-project refuses are each a
    configuration error, as a file that cannot be read is."""
    resolved = empty()
    confpy = str(Path(app.confdir) / "conf.py")
    for key, value in _from_confpy(config).items():
        resolved[key] = value
        resolved["sources"][key] = confpy
    overridden = set(getattr(config, "overrides", {}) or {})
    path = project_file(app)
    if path is not None and path.is_file():
        try:
            chain = load_project(path)
            # every file on its own, as ubCode reads each before it merges any: a value
            # of the wrong type is refused even where a nearer file replaces it, naming
            # the file that holds it
            chain.check_types("parse", _PARSE_TYPES, describe=_PARSE_TYPE_WORDS)
            merged = chain.merge()
            parse = select_table(merged.data, "parse") or {}
            for key in CONFVALS:
                if key not in parse or CONFVALS[key] in overridden:
                    continue
                resolved[key] = parse[key]
                # each [parse] key is taken whole from one file of the chain: a base's
                # is named as the chain reached it, the named file's as it was given
                origin = merged.origin(("parse", key))
                inherited = origin is not None and origin != chain.path
                resolved["sources"][key] = str(origin if inherited else path)
            resolved["file"] = str(path)
            if "sphinx_needs" not in app.extensions:
                # with sphinx-needs loaded, `var` is its variant data (§4.6), read and
                # reported by sphinx-needs; without it, a refusal is this reader's
                resolved["variants"] = _variants(chain, path)
        except ProjectConfigError as error:
            raise ConfigError(str(error)) from error
    setattr(config, CONFVAL, resolved)


#: The top-level type of each ``[parse]`` key this package reads, held in every file of
#: the chain (``ProjectChain.check_types``), and what each must be, in words.
_PARSE_TYPES: dict[str, type] = {
    **dict.fromkeys(TABLES, dict),
    "ub_template_enabled": bool,
}
_PARSE_TYPE_WORDS = {
    **dict.fromkeys(TABLES, "a table of entries"),
    "ub_template_enabled": "true or false",
}


def _variants(chain: ProjectChain, path: Path) -> dict[str, Any]:
    """The variant data for ``var`` when sphinx-needs is NOT loaded: ub-project's read of
    the project and its ``extend`` chain. A relative ``data_file`` the named file sets is
    anchored where it always was, beside *path* as given; a base's beside the base.

    :raises ProjectConfigError: If ub-project refuses the variant data, as sphinx-needs
        would refuse it were it loaded.
    """
    return dict(read_project_variants(chain, named_directory=path.parent).data)


def resolved(app: Sphinx) -> dict[str, Any]:
    """What :func:`read` stored, or an empty reading."""
    value = getattr(app.config, CONFVAL, None)
    return value if isinstance(value, dict) else empty()


def setup(app: Sphinx) -> None:
    """Register the confval and the reader."""
    app.add_config_value(CONFVAL, empty(), "env", types=(dict,))
    for key, confval in CONFVALS.items():
        if key == "ub_template_enabled":
            app.add_config_value(confval, False, "env", types=(bool,))
        else:
            app.add_config_value(confval, {}, "env", types=(dict,))
    # after sphinx-needs has read `needs_from_toml` (priority 10), so the same file is read
    app.connect("config-inited", read, priority=20)
