"""A field or link type whose name ends in ``_`` is one warning at configuration time.

docutils parses the name of a reStructuredText directive option as inline markup, so an
option ``:a_:`` reaches the directive as the option ``a``: ``a_`` is a hyperlink reference
whose text is ``a`` (sphinx-needs#2610). Such a field or link type is declared and works
as before -- MyST hands the option over as written, and an escaped ``:a\\_:`` reaches the
directive as ``a_`` -- but each such name is one ``needs.option_name_underscore``
warning, without a location, so a project hears of it once and can silence it alone.
Not every name ending in ``_`` is read as a reference (``a___`` and ``a._`` are not), so
the warning says "may".
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from docutils.core import publish_doctree
from docutils.parsers.rst import Directive, directives

from sphinx_needs.logging import WarningSubTypeDescription
from sphinx_needs_testkit import build_warnings

SUBTYPE = "needs.option_name_underscore"


def _message(declared: str, kind: str, name: str) -> str:
    escaped = name.replace("_", "\\_")
    return (
        f"WARNING: {declared} declares a {kind} whose name ends in '_': "
        "reStructuredText may read such an option name as a reference (':x_:' "
        f"reaches a directive as the option 'x'); rename it (':{escaped}:' and MyST "
        "set it as written, but a need card showing it may then end the HTML build) "
        f"[{SUBTYPE}]"
    )


#: route -> (conf.py lines, ubproject.toml, what the warning names, field or link type)
ROUTES: dict[str, tuple[str, str, str, str]] = {
    "needs_fields": (
        'needs_fields = {"a_": {"nullable": True}}\n',
        "",
        "needs_fields['a_']",
        "field",
    ),
    "needs_extra_options": (
        'needs_extra_options = ["a_"]\n',
        "",
        "needs_extra_options['a_']",
        "field",
    ),
    "toml-fields": (
        'needs_from_toml = "ubproject.toml"\n',
        '[needs.fields."a_"]\nnullable = true\n',
        "needs_fields['a_']",
        "field",
    ),
    "needs_types-fields": (
        'needs_types = [dict(directive="req", title="Req", prefix="R_",'
        ' fields={"a_": {"schema": {"type": "string"}}})]\n',
        "",
        "needs_types['req'].fields['a_']",
        "field",
    ),
    "needs_links": (
        'needs_links = {"a_": {}}\n',
        "",
        "needs_links['a_']",
        "link type",
    ),
    "needs_extra_links": (
        'needs_extra_links = [{"option": "a_"}]\n',
        "",
        "needs_extra_links['a_']",
        "link type",
    ),
    "toml-links": (
        'needs_from_toml = "ubproject.toml"\n',
        '[needs.links."a_"]\n',
        "needs_links['a_']",
        "link type",
    ),
    "needs_types-links": (
        'needs_types = [dict(directive="req", title="Req", prefix="R_",'
        ' links={"a_": {}})]\n',
        "",
        "needs_types['req'].links['a_']",
        "link type",
    ),
    "toml-types-links": (
        'needs_from_toml = "ubproject.toml"\n',
        '[needs.types.req]\ntitle = "Req"\nprefix = "R_"\n[needs.types.req.links."a_"]\n',
        "needs_types['req'].links['a_']",
        "link type",
    ),
}


def _own(app: Any) -> list[str]:
    """The build's warnings, but the deprecation ``needs_extra_links`` and
    ``needs_extra_options`` always draw."""
    return [w for w in build_warnings(app) if "[needs.deprecated]" not in w]


def _build(make_app: Any, tmp_path: Path, conf: str, toml: str = "") -> Any:
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n' + conf, encoding="utf-8"
    )
    if toml:
        (tmp_path / "ubproject.toml").write_text(toml, encoding="utf-8")
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    return app


@pytest.mark.parametrize("route", ROUTES)
def test_a_name_ending_in_an_underscore_is_one_warning(
    make_app: Any, tmp_path: Path, route: str
) -> None:
    """Each route: one warning, of its own subtype, with no location. Before: none."""
    conf, toml, declared, kind = ROUTES[route]
    app = _build(make_app, tmp_path, conf, toml)
    assert _own(app) == [_message(declared, kind, "a_")]


def test_one_warning_per_name(make_app: Any, tmp_path: Path) -> None:
    """Several names, each once, whatever declares it again (a need type's link type
    narrowing a global one of its name, a field of every route)."""
    app = _build(
        make_app,
        tmp_path,
        'needs_fields = {"f_": {"nullable": True}, "g__": {"nullable": True}}\n'
        'needs_links = {"a_": {}, "b___": {}}\n'
        'needs_types = [dict(directive="req", title="Req", prefix="R_",'
        ' links={"a_": {}})]\n',
    )
    assert _own(app) == [
        _message("needs_fields['f_']", "field", "f_"),
        _message("needs_fields['g__']", "field", "g__"),
        _message("needs_links['a_']", "link type", "a_"),
        _message("needs_links['b___']", "link type", "b___"),
    ]


def test_a_narrowing_of_an_extension_type_is_one_warning(
    make_app: Any, tmp_path: Path
) -> None:
    """A bare ``needs_types`` entry narrowing the need type an extension adds names its
    fields and link types too: they are the project's to rename."""
    (tmp_path / "underscore_story_ext.py").write_text(
        "from sphinx_needs.api import add_need_type\n"
        "def _story(app, config):\n"
        '    add_need_type(app, "story", "Story", "S_")\n'
        "def setup(app):\n"
        '    app.connect("config-inited", _story, priority=600)\n'
        '    return {"parallel_read_safe": True}\n',
        encoding="utf-8",
    )
    (tmp_path / "conf.py").write_text(
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(__file__))\n"
        'extensions = ["sphinx_needs", "underscore_story_ext"]\n'
        'needs_types = [dict(directive="story", fields={"n_": {"schema": {"type": "string"}}},'
        ' links={"l_": {}})]\n',
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    assert _own(app) == [
        _message("needs_types['story'].fields['n_']", "field", "n_"),
        _message("needs_types['story'].links['l_']", "link type", "l_"),
    ]


@pytest.mark.parametrize("name", ["_a", "a_b", "a-", "a", "ä", "a_back"])
def test_a_name_not_ending_in_an_underscore_is_no_warning(
    make_app: Any, tmp_path: Path, name: str
) -> None:
    app = _build(
        make_app,
        tmp_path,
        f"needs_fields = {{{name + 'f'!r}: {{'nullable': True}}}}\n"
        f"needs_links = {{{name!r}: {{}}}}\n",
    )
    assert _own(app) == []


def test_the_subtype_silences_it_alone(make_app: Any, tmp_path: Path) -> None:
    """``suppress_warnings = ["needs.option_name_underscore"]`` silences these and
    nothing else: the deprecation of ``needs_extra_links`` is still said."""
    app = _build(
        make_app,
        tmp_path,
        'needs_fields = {"a_": {"nullable": True}}\n'
        'needs_extra_links = [{"option": "b_"}]\n'
        f"suppress_warnings = [{SUBTYPE!r}]\n",
    )
    warnings = build_warnings(app)
    assert [w for w in warnings if SUBTYPE in w] == []
    assert len(warnings) == 1
    assert "needs_extra_links" in warnings[0]


def test_the_subtype_is_listed() -> None:
    """The docs list every subtype from this table (``docs/conf.py``)."""
    assert WarningSubTypeDescription["option_name_underscore"] == (
        "A field or link type has a name ending in '_', which reStructuredText may read "
        "as a reference in an option name; it is declared all the same"
    )


# -- what the warning says, measured --------------------------------------------------


class _Probe(Directive):
    """Records the option names docutils hands it."""

    option_spec = type(
        "AnyOption",
        (dict,),
        {"__getitem__": lambda self, key: str, "__bool__": lambda self: True},
    )()
    seen: list[str] = []

    def run(self) -> list[Any]:
        _Probe.seen.extend(self.options)
        return []


def test_x_underscore_reaches_a_directive_as_x() -> None:
    """The warning's example: ``:x_:`` reaches a directive as the option ``x``."""
    directives.register_directive("underscore-probe", _Probe)
    _Probe.seen = []
    publish_doctree(
        ".. underscore-probe::\n   :x_: v\n",
        settings_overrides={"warning_stream": io.StringIO()},
    )
    assert _Probe.seen == ["x"]


INDEX = """\
Probe
=====

.. toctree::

   myst

.. req:: Escaped
   :id: R_ESC
   :{escaped}: esc

.. req:: Plain
   :id: R_RST
   :{name}: rst
"""

MYST = """\
# MyST

```{{req}} From MyST
:id: R_MD
:{name}: md
```
"""


def _project(tmp_path: Path, name: str) -> Path:
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs", "myst_parser"]\n'
        'source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n'
        'needs_id_regex = ".*"\n'
        "needs_build_json = True\n"
        f"needs_fields = {{{name!r}: {{'nullable': True}}}}\n",
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(
        INDEX.format(name=name, escaped=name.replace("_", "\\_")), encoding="utf-8"
    )
    (tmp_path / "myst.md").write_text(MYST.format(name=name), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("name", "plain"),
    [("a_", None), ("a__", None), ("a_b_", None), ("a___", "rst"), ("a._", "rst")],
)
def test_the_escaped_option_and_myst_set_the_field(
    make_app: Any, tmp_path: Path, name: str, plain: str | None
) -> None:
    """The escaped option the warning writes, and MyST, set the field, for every such
    name; the plain option sets it where docutils reads no reference (``a___``,
    ``a._``: so the warning says "may"), and is otherwise an unknown option. (The
    ``needs`` builder: it draws no need card.)"""
    app = make_app("needs", srcdir=_project(tmp_path, name), freshenv=True)
    app.build()
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    needs = data["versions"][data["current_version"]]["needs"]
    assert needs["R_ESC"][name] == "esc"
    assert needs["R_MD"][name] == "md"
    assert needs["R_RST"][name] == plain
    warnings = build_warnings(app)
    assert _message(f"needs_fields[{name!r}]", "field", name) in warnings
    unknown = [w for w in warnings if "Unknown option" in w]
    assert len(unknown) == (0 if plain else 1)


@pytest.mark.parametrize("name", ["a_", "a__"])
def test_a_need_card_shows_such_a_field_by_its_name(
    make_app: Any, tmp_path: Path, name: str
) -> None:
    """The need card parses the field's name as reStructuredText and reads ``a_:`` as a
    reference no card defines; it shows it as written, and the HTML build goes on
    (sphinx-needs#2613; it used to end the build, sphinx-needs#2610)."""
    app = make_app("html", srcdir=_project(tmp_path, name), freshenv=True)
    app.build()
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert f"{name}: </span>" in html
    assert [w for w in build_warnings(app) if "Unknown option" not in w] == [
        _message(f"needs_fields[{name!r}]", "field", name)
    ]
