"""A field or link type whose name ends in a reference marker, ``_`` or ``__``.

docutils parses the name of a reStructuredText directive option as inline markup, so an
option ``:a_:`` reaches the directive as ``a``: ``a_`` is a hyperlink reference (``a__``
an anonymous one) whose text is ``a``. A link type or field declared ``a_`` was therefore
unreachable from reStructuredText -- an ``Unknown option 'a'`` warning, the link never set,
no edge, no back link -- and silently became another name where that name was declared
too: ``:status_:`` set the core ``status``, ``:links_:`` the core ``links``, ``:a_:``
beside a link type ``a`` the link type ``a`` (sphinx-needs#2610).

The rule extends the one for case (``test_option_name_case.py``): names are compared by
the option docutils hands a directive for them -- lowercased, and without the trailing
marker exactly when docutils reads the name as a reference. So the option ``a`` docutils
hands over for ``:a_:`` sets the declared ``a_``, and two names a directive option
cannot tell apart (``a`` and ``a_``, ``status_`` and the core ``status``) are a
configuration error. MyST, which hands the name over as written, and an escaped
``:a\\_:``, which docutils hands over as ``a_``, keep matching exactly.

The need card, which parses a link type's label (by default its name) as
reStructuredText, wrote a dangling reference for a label holding such a word and the
HTML build died; the label is now written as text when it would be read as a reference.
"""

from __future__ import annotations

import io
import itertools
import json
import re
from pathlib import Path
from typing import Any

import pytest
from docutils.core import publish_doctree
from docutils.parsers.rst import Directive, directives

from sphinx_needs import utils
from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs.exceptions import NeedsConfigException
from sphinx_needs_testkit import build_warnings, plantuml_conf

# -- what docutils hands a directive ------------------------------------------------


class _Probe(Directive):
    """A directive that records, by its argument, the names of the options docutils
    hands it."""

    required_arguments = 1
    option_spec = type(
        "AnyOption",
        (dict,),
        {"__getitem__": lambda self, key: str, "__bool__": lambda self: True},
    )()
    seen: dict[int, list[str]] = {}

    def run(self) -> list[Any]:
        _Probe.seen[int(self.arguments[0])] = list(self.options)
        return []


def _handed(names: list[str]) -> list[str | None]:
    """The option name docutils hands a directive for each name, written as the one
    reStructuredText option of a probe directive of its own (``None`` where none
    arrives: the name is no field name, or no option)."""
    directives.register_directive("name-probe", _Probe)
    _Probe.seen = {}
    source = "".join(
        f".. name-probe:: {index}\n   :{name}: x\n\n"
        for index, name in enumerate(names)
    )
    publish_doctree(
        source, settings_overrides={"warning_stream": io.StringIO(), "report_level": 5}
    )
    return [
        seen[0] if (seen := _Probe.seen.get(index)) else None
        for index in range(len(names))
    ]


#: names spelt from characters that take part in a reference name or in where one may
#: start (docutils' ``simplename`` joins words with ``-._+:``; a reference may start
#: after an opening bracket or a delimiter such as ``-`` or ``/``), lower and upper
#: case, a digit and a non-ASCII letter; every name up to four characters long that a
#: field marker can hold (no ``:`` first or last)
_ALPHABET = "aA1ä_-+.:/("
SWEEP = [
    "".join(chars)
    for length in range(1, 5)
    for chars in itertools.product(_ALPHABET, repeat=length)
    if not ("".join(chars).startswith(":") or "".join(chars).endswith(":"))
]


def test_the_sweep_holds_the_names_the_issue_measured() -> None:
    """The sweep is not vacuous: it holds names docutils changes and names it keeps."""
    for name in ("a_", "a__", "A_", "ä_", "1_", "a.A_", "-a_", "+a_", "a___", "a._"):
        assert name in SWEEP
    # a reference before a punctuation mark: docutils hands ``a_-a`` over as ``a-a``
    for name in ("a_-a", "a_.a", "a_/a", "a_:a"):
        assert name in SWEEP


@pytest.mark.parametrize("chunk", range(8))
def test_the_key_is_the_option_docutils_hands_over(chunk: int) -> None:
    """:func:`option_name_key` is, for every name of the sweep, the name docutils hands
    a directive for an option written so -- computed apart, by parsing a real directive.
    It is the comparison both the matching and the refusal rest on, so a name it got
    wrong would either be lost or refused when it works."""
    names = SWEEP[chunk::8]
    handed = _handed(names)
    wrong = [
        (name, utils.option_name_key(name), got)
        for name, got in zip(names, handed, strict=True)
        if utils.option_name_key(name) != got
    ]
    assert wrong == []


#: names holding the characters of other inline markup (emphasis, interpreted text,
#: substitution references, escapes, footnote references), up to four long; a name
#: ending in a backslash would escape the field marker's colon
MARKUP_SWEEP = [
    "".join(chars)
    for length in range(1, 5)
    for chars in itertools.product("a_*`|\\[]1", repeat=length)
    if not "".join(chars).endswith("\\")
]


def test_the_key_is_the_option_docutils_hands_over_for_other_markup() -> None:
    """The same for names holding other inline markup, wherever docutils hands an
    option over at all (a name whose markup is unbalanced is no option: the directive
    is refused before any directive sees it)."""
    handed = _handed(MARKUP_SWEEP)
    arrived = [
        (name, got)
        for name, got in zip(MARKUP_SWEEP, handed, strict=True)
        if got is not None
    ]
    # not vacuous: names that change and names that do not both arrive
    assert ("*a*", "a") in arrived
    assert ("[1]_", "1") in arrived
    assert ("a_", "a") in arrived
    assert ("a1", "a1") in arrived
    wrong = [
        (name, utils.option_name_key(name), got)
        for name, got in arrived
        if utils.option_name_key(name) != got
    ]
    assert wrong == []


def test_the_names_the_documentation_quotes_arrive_as_it_says() -> None:
    """``docs/configuration.rst`` (option names and case) quotes what docutils hands a
    directive for these names; each is measured here."""
    quoted = {
        "a_": "a",
        "a__": "a",
        "-a_": "-a",
        "a_-b": "a-b",
        "_a": "_a",
        "a_b": "a_b",
        "a___": "a___",
        "a._": "a._",
        "+a_": "+a_",
        "a\\_": "a_",
    }
    assert dict(zip(quoted, _handed(list(quoted)), strict=True)) == quoted


@pytest.mark.parametrize(
    ("name", "key"),
    [
        # read as a reference: the marker goes
        ("a_", "a"),
        ("a__", "a"),
        ("A_", "a"),
        ("a_b_", "a_b"),
        ("ä_", "ä"),
        ("status_", "status"),
        ("links_", "links"),
        ("a.b_", "a.b"),
        ("a:b_", "a:b"),
        ("x-a_", "x-a"),
        # a reference before a punctuation mark
        ("a_-b", "a-b"),
        ("a_.b", "a.b"),
        ("a__/b", "a/b"),
        # other inline markup
        ("*a*", "a"),
        ("[1]_", "1"),
        # needextend's ``-`` prefix: the reference starts after it
        ("-a_", "-a"),
        ("-a__", "-a"),
        # not read as a reference: kept, lowercased
        ("+a_", "+a_"),
        ("+a__", "+a__"),
        ("a___", "a___"),
        ("a._", "a._"),
        ("a-_", "a-_"),
        ("_a_", "_a_"),
        ("_", "_"),
        ("__", "__"),
        ("_a", "_a"),
        ("a_b", "a_b"),
        ("a-", "a-"),
        ("Owner", "owner"),
    ],
)
def test_the_key_of_a_name(name: str, key: str) -> None:
    assert utils.option_name_key(name) == key


# -- matching an option to a declared name ------------------------------------------


@pytest.mark.parametrize(
    ("written", "declared", "matched"),
    [
        # reStructuredText hands ``a`` over for ``:a_:``: it reaches the declared name
        ("a", {"a_"}, "a_"),
        ("a", {"a__"}, "a__"),
        ("ä", {"ä_"}, "ä_"),
        ("a_b", {"a_b_"}, "a_b_"),
        # MyST and an escaped ``:a\_:`` hand ``a_`` over: matched exactly, as before
        ("a_", {"a_"}, "a_"),
        ("A_", {"a_"}, "a_"),
        # a name docutils keeps is matched as before, and is no alias
        ("a", {"a___"}, "a"),
        ("a", {"a._"}, "a"),
        ("a___", {"a___"}, "a___"),
        # MyST's ``:a_:`` against a declared ``a``: as before, unknown
        ("a_", {"a"}, "a_"),
        # needextend's prefixes, each with the name
        ("-a", {"a_", "-a_", "+a_"}, "-a_"),
        ("+a_", {"a_", "-a_", "+a_"}, "+a_"),
        ("a", {"a_", "-a_", "+a_"}, "a_"),
    ],
)
def test_an_option_matches_the_name_docutils_hands_over_for_it(
    written: str, declared: set[str], matched: str
) -> None:
    assert utils.match_option_names({written: "v"}, declared) == ({matched: "v"}, [])


def test_myst_writing_the_name_and_the_option_docutils_hands_over_keeps_the_exact() -> (
    None
):
    """MyST may write ``:a:`` and ``:a_:`` on one need (reStructuredText refuses it as a
    duplicate option ``a``): the exact spelling keeps its value, the other is reported."""
    options, repeated = utils.match_option_names({"a": "one", "a_": "two"}, {"a_"})
    assert options == {"a_": "two"}
    assert [(r.written, r.kept, r.name) for r in repeated] == [("a", "a_", "a_")]


# -- the projects --------------------------------------------------------------------

ROUTES = ("needs_links", "needs_extra_links", "toml", "needs_types")

#: names a link type of which is drawn, in every route and host
DRAWN = ("a_", "a__", "ä_", "_a", "a_b", "a-", "a___", "a._")

#: names declared together which no directive option can tell apart
REFUSED = {
    "a+a_": ("a", "a_"),
    "a_+a__": ("a_", "a__"),
    "status_": ("status_",),
    "links_": ("links_",),
}


def _escaped(name: str) -> str:
    """The option written with every ``_`` escaped, which docutils hands over as is."""
    return name.replace("_", "\\_")


def _conf(route: str, names: tuple[str, ...], extra: str = "") -> tuple[str, str]:
    """``conf.py`` and ``ubproject.toml`` declaring the link types ``names``."""
    conf = (
        'extensions = ["sphinx_needs", "myst_parser"]\n'
        'source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n'
        'needs_id_regex = ".*"\n'
        "needs_build_json = True\n"
        'graphviz_output_format = "svg"\n'
        f"needs_flow_link_types = {list(names)!r}\n"
    )
    toml = ""
    entries: dict[str, dict[str, str]] = {n: {} for n in names}
    if route == "needs_links":
        conf += f"needs_links = {entries!r}\n"
    elif route == "needs_extra_links":
        conf += f"needs_extra_links = {[{'option': n} for n in names]!r}\n"
    elif route == "toml":
        conf += 'needs_from_toml = "ubproject.toml"\n'
        toml = "".join(f'[needs.links."{n}"]\n' for n in names)
    else:
        conf += (
            'needs_types = [{"directive": "req", "title": "Req", "prefix": "R_", '
            f'"links": {entries!r}}}]\n'
        )
    return conf + extra, toml


INDEX = """\
Probe
=====

.. toctree::

   myst

.. req:: Target
   :id: T

.. req:: From reStructuredText
   :id: S_RST
   :{option}: T

.. req:: Escaped
   :id: S_ESC
   :{escaped}: T

.. needflow::
   :engine: graphviz

.. needtable::
   :columns: id;{name}
   :style: table
   :filter: id.startswith("S_")
"""

MYST = """\
# MyST

```{{req}} From MyST
:id: S_MD
:{name}: T
```
"""


def _project(tmp_path: Path, route: str, names: tuple[str, ...], name: str) -> Path:
    conf, toml = _conf(route, names)
    (tmp_path / "conf.py").write_text(conf, encoding="utf-8")
    if toml:
        (tmp_path / "ubproject.toml").write_text(toml, encoding="utf-8")
    (tmp_path / "index.rst").write_text(
        INDEX.format(option=name, escaped=_escaped(name), name=name), encoding="utf-8"
    )
    (tmp_path / "myst.md").write_text(MYST.format(name=name), encoding="utf-8")
    return tmp_path


def _needs(app: Any) -> dict[str, Any]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"]


def _own_warnings(app: Any, route: str) -> list[str]:
    """The build's warnings, but the deprecation ``needs_extra_links`` always draws."""
    return [
        w
        for w in build_warnings(app)
        if not (route == "needs_extra_links" and "needs_extra_links" in w)
    ]


SOURCES = ("S_ESC", "S_MD", "S_RST")


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("name", DRAWN)
def test_a_link_type_whose_name_ends_in_a_marker_is_drawn(
    make_app: Any, tmp_path: Path, route: str, name: str
) -> None:
    """Each name, in each route, from reStructuredText (``:a_:``), MyST and an escaped
    ``:a\\_:``: the link is set, ``needs.json`` and the back links hold it, the needflow
    draws an edge from each source, the needtable shows it, and the card renders it.
    Before: reStructuredText's ``:a_:`` was ``Unknown option 'a'``, and the two others
    killed the HTML build on the card's label ``a_``."""
    sources: list[str] = []

    def collect(_app: Any, doctree: Any, _docname: str) -> None:
        sources.extend(n["resolved_content"] for n in doctree.findall(NeedflowGraphiz))

    app = make_app(
        "html",
        srcdir=_project(tmp_path, route, (name,), name),
        freshenv=True,
    )
    app.connect("doctree-resolved", collect, priority=900)
    app.build()
    assert _own_warnings(app, route) == []
    needs = _needs(app)
    assert {s: needs[s][name] for s in SOURCES} == {s: ["T"] for s in SOURCES}
    assert sorted(needs["T"][f"{name}_back"]) == list(SOURCES)
    [dot] = sources
    for source in SOURCES:
        assert re.search(rf'"{source}"\s*->\s*"T"', dot), (source, dot)
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
    for source in ("S_ESC", "S_RST"):
        assert any(source in row and ">T<" in row for row in rows), source
    # the card: the default label is the name, as text
    assert f"{name}:" in html
    assert f"{name} incoming:" in html


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("clash", REFUSED)
def test_names_no_option_can_tell_apart_are_a_configuration_error(
    make_app: Any, tmp_path: Path, route: str, clash: str
) -> None:
    """``a`` and ``a_``, ``a_`` and ``a__``, ``status_`` and the core ``status``,
    ``links_`` and the core ``links``: reStructuredText hands each pair over as one
    option. Before: ``:a_:`` silently set the link type ``a``, ``:status_:`` the status,
    ``:links_:`` the core links -- no warning at all."""
    names = REFUSED[clash]
    conf, toml = _conf(route, names)
    (tmp_path / "conf.py").write_text(conf, encoding="utf-8")
    if toml:
        (tmp_path / "ubproject.toml").write_text(toml, encoding="utf-8")
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    with pytest.raises(NeedsConfigException) as exc_info:
        make_app("html", srcdir=tmp_path, freshenv=True).build()
    message = str(exc_info.value)
    key = utils.option_name_key(names[-1])
    for name in names:
        assert f"link type {name!r}" in message, message
    if clash == "status_":
        assert "core field 'status'" in message
    if clash == "links_":
        assert "core link type 'links'" in message
    assert f"reach a directive as the option {key!r}" in message
    assert "Rename all but one of each." in message


@pytest.mark.parametrize(
    ("conf", "named"),
    [
        pytest.param(
            'needs_fields = {"x": {}, "x_": {}}\n',
            ("field 'x' (from needs_fields)", "field 'x_' (from needs_fields)"),
            id="field-field",
        ),
        pytest.param(
            'needs_fields = {"title_": {}}\n',
            ("field 'title_' (from needs_fields)", "core field 'title'"),
            id="field-core",
        ),
        pytest.param(
            'needs_fields = {"x_": {}}\nneeds_links = {"x": {}}\n',
            ("field 'x_' (from needs_fields)", "link type 'x'"),
            id="field-link",
        ),
        pytest.param(
            'needs_links = {"tests": {}, "tests_back_": {}}\n',
            (
                "link type 'tests_back_'",
                "'tests_back', the back links of link type 'tests'",
            ),
            id="link-back_links",
        ),
        pytest.param(
            'needs_fields = {"Strict_": {}}\n',
            ("field 'Strict_' (from needs_fields)", "needextend's option 'strict'"),
            id="field-directive_option",
        ),
        pytest.param(
            'needs_fields = {"x_": {}}\n'
            'needs_types = [dict(directive="req", title="Req", prefix="R_",'
            ' fields={"X": {"schema": {"type": "string"}}})]\n',
            ("field 'X' (from needs_types)", "field 'x_' (from needs_fields)"),
            id="type_field-field",
        ),
    ],
)
def test_a_field_no_option_can_tell_apart_is_a_configuration_error(
    make_app: Any, tmp_path: Path, conf: str, named: tuple[str, str]
) -> None:
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_types = [dict(directive="req", title="Req", prefix="R_")]\n' + conf,
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    with pytest.raises(NeedsConfigException) as exc_info:
        make_app("html", srcdir=tmp_path, freshenv=True).build()
    message = str(exc_info.value)
    for text in named:
        assert text in message, message
    assert "reach a directive as the option" in message


def test_a_case_clash_keeps_its_message(make_app: Any, tmp_path: Path) -> None:
    """Names equal ignoring case alone are named as before, beside a marker clash."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_fields = {"Owner": {}, "owner": {}, "x": {}, "x_": {}}\n',
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    with pytest.raises(NeedsConfigException) as exc_info:
        make_app("html", srcdir=tmp_path, freshenv=True).build()
    message = str(exc_info.value)
    assert (
        "field 'Owner' (from needs_fields) and field 'owner' (from needs_fields) "
        "are equal ignoring case"
    ) in message
    assert (
        "field 'x' (from needs_fields) and field 'x_' (from needs_fields) "
        "both reach a directive as the option 'x'"
    ) in message


# -- fields --------------------------------------------------------------------------

FIELD_INDEX = """\
Probe
=====

.. toctree::

   myst

.. req:: From reStructuredText
   :id: S_RST
   :{option}: rst

.. req:: Escaped
   :id: S_ESC
   :{escaped}: esc

.. req:: Extended
   :id: S_EXT

.. needextend:: S_EXT
   :{option}: extended

.. needtable::
   :columns: id;{name}
   :style: table
"""

FIELD_MYST = """\
# MyST

```{{req}} From MyST
:id: S_MD
:{name}: md
```
"""


@pytest.mark.parametrize("name", ["x_", "x__", "ä_", "X_"])
def test_a_field_whose_name_ends_in_a_marker_is_set(
    make_app: Any, tmp_path: Path, name: str
) -> None:
    """A field is an option as a link type is: ``:x_:`` sets ``x_`` from
    reStructuredText (a need and a needextend), MyST and escaped, and the card renders
    its label. Before: ``Unknown option 'x'``, the field unset."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs", "myst_parser"]\n'
        'source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n'
        'needs_id_regex = ".*"\n'
        "needs_build_json = True\n"
        f"needs_fields = {{{name!r}: {{'nullable': True}}}}\n",
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(
        FIELD_INDEX.format(option=name, escaped=_escaped(name), name=name),
        encoding="utf-8",
    )
    (tmp_path / "myst.md").write_text(FIELD_MYST.format(name=name), encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    assert build_warnings(app) == []
    needs = _needs(app)
    assert {s: needs[s][name] for s in ("S_RST", "S_ESC", "S_MD", "S_EXT")} == {
        "S_RST": "rst",
        "S_ESC": "esc",
        "S_MD": "md",
        "S_EXT": "extended",
    }
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert f"{name}:" in html


# -- needextend's prefixes -----------------------------------------------------------

EXTEND_INDEX = """\
Probe
=====

.. req:: Zero
   :id: T0

.. req:: One
   :id: T1

.. req:: Added to
   :id: S_ADD
   :a_: T0

.. req:: Deleted from
   :id: S_DEL
   :a_: T0, T1

.. req:: Replaced
   :id: S_SET
   :a_: T0

.. needextend:: S_ADD
   :+a_: T1

.. needextend:: S_DEL
   :-a_:

.. needextend:: S_SET
   :a_: T1
"""


def test_needextend_reaches_the_link_type_with_each_prefix(
    make_app: Any, tmp_path: Path
) -> None:
    """``:+a_:`` (docutils keeps it) adds, ``:-a_:`` (handed over as ``-a``) deletes and
    ``:a_:`` (handed over as ``a``) replaces the links of the link type ``a_``."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_id_regex = ".*"\n'
        "needs_build_json = True\n"
        'needs_links = {"a_": {}}\n',
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(EXTEND_INDEX, encoding="utf-8")
    app = make_app("needs", srcdir=tmp_path, freshenv=True)
    app.build()
    assert build_warnings(app) == []
    needs = _needs(app)
    assert {s: needs[s]["a_"] for s in ("S_ADD", "S_DEL", "S_SET")} == {
        "S_ADD": ["T0", "T1"],
        "S_DEL": [],
        "S_SET": ["T1"],
    }


# -- the need card's labels ----------------------------------------------------------

LABEL_INDEX = """\
Probe
=====

.. req:: Target
   :id: T

.. req:: Source
   :id: S
   :blocks: T
"""


@pytest.mark.parametrize(
    ("outgoing", "incoming"),
    [
        ("a_", "a_ incoming"),
        ("see req_", "seen by `a b`_"),
        ("fix__", "[1]_ and [x]_"),
        ("*blocks", "|blocked by"),
        ("|sub| blocks", "[#]_ incoming"),
        (":index:`blocks`", ":pep:`8`"),
        (":rfc:`2324`", ":download:`f.txt`"),
    ],
    ids=[
        "default",
        "named-and-phrase",
        "anonymous-footnote-citation",
        "open",
        "sub",
        "env-roles-index-pep",
        "env-roles-rfc-download",
    ],
)
def test_a_card_label_read_as_a_reference_is_written_as_text(
    make_app: Any, tmp_path: Path, outgoing: str, incoming: str
) -> None:
    """A label holding a word docutils reads as a reference (the default label of a
    link type ``a_``), markup left open, or a Sphinx role that reads the build
    environment (``:index:``, ``:pep:``, ``:rfc:``, ``:download:``, which the card's
    own parse has not: ``'Values' object has no attribute 'env'``), is written as its
    text. Before: a dangling
    reference, and the HTML build died (``References must have "refuri" or "refid"
    attribute``); markup left open ended it with ``SphinxNeedLayoutException``."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_id_regex = ".*"\n'
        f"needs_links = {{'blocks': {{'outgoing': {outgoing!r}, "
        f"'incoming': {incoming!r}}}}}\n",
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(LABEL_INDEX, encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    assert build_warnings(app) == []
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert f"{outgoing}:" in html
    assert f"{incoming}:" in html


@pytest.mark.parametrize(
    ("outgoing", "incoming", "outgoing_html", "incoming_html"),
    [
        ("blocks", "is blocked by", "blocks:", "is blocked by:"),
        (
            "**blocks**",
            "*blocked* by ``x``",
            "<strong>blocks</strong>:",
            '<em>blocked</em> by <code class="docutils literal notranslate">'
            '<span class="pre">x</span></code>:',
        ),
        (
            "`docs <https://example.org>`_",
            "my_label",
            '<a class="reference external" href="https://example.org">docs</a>:',
            "my_label:",
        ),
        (
            "_`inl`",
            "see _`t1` and _`t2`",
            '<span class="target" id="inl">inl</span>:',
            'see <span class="target" id="t1">t1</span> and '
            '<span class="target" id="t2">t2</span>:',
        ),
    ],
    ids=["plain", "markup", "link-and-inner-underscore", "inline-target"],
)
def test_a_card_label_read_as_no_reference_is_written_as_before(
    make_app: Any,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    outgoing: str,
    incoming: str,
    outgoing_html: str,
    incoming_html: str,
) -> None:
    """A label holding no word read as a dangling reference is parsed as
    reStructuredText as before: its markup, an external link and an inline target
    render as they did, the target with its own id (``inl``, not ``inl-1``) and no
    ``Duplicate explicit target name`` printed: the parse that decides is a trial in a
    document of its own."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_id_regex = ".*"\n'
        f"needs_links = {{'blocks': {{'outgoing': {outgoing!r}, "
        f"'incoming': {incoming!r}}}}}\n",
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(LABEL_INDEX, encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    assert build_warnings(app) == []
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "Duplicate explicit target name" not in capfd.readouterr().err
    # each card line whole, as master wrote it
    assert (
        f'<div class="line">{outgoing_html} <span class="blocks"><span>'
        '<a class="reference internal" href="#T" title="S">T</a></span></span></div>'
    ) in html
    assert (
        f'<div class="line">{incoming_html} <span class="blocks"><span>'
        '<a class="reference internal" href="#S" title="T">S</a></span></span></div>'
    ) in html


# -- the API an extension asks -------------------------------------------------------


def test_resolve_need_option_answers_as_the_directive_matches(
    make_app: Any, tmp_path: Path
) -> None:
    """``resolve_need_option`` gives the declared ``a_`` for the ``a`` docutils hands
    a directive, as the need directive matches it."""
    from sphinx_needs.api import resolve_need_option

    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_types = [dict(directive="req", title="Req", prefix="R_")]\n'
        'needs_links = {"a_": {}}\nneeds_fields = {"x__": {}}\n',
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    answers: dict[str, str | None] = {}

    def ask(app: Any, *_args: Any) -> None:
        for name in ("a", "a_", "A_", "x", "x__", "a__"):
            answers[name] = resolve_need_option(app, "req", name)

    app.connect("env-before-read-docs", ask, priority=501)
    app.build()
    assert answers == {
        "a": "a_",
        "a_": "a_",
        "A_": "a_",
        "x": "x__",
        "x__": "x__",
        "a__": None,
    }


def test_both_engines_draw_the_link_type_a_(
    make_app: Any, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    """One row, ``a_`` in ``needs_links``, drawn by both needflow engines: each SVG holds
    an edge from each of the three sources (reStructuredText, escaped, MyST) to the
    target. Before: no edge from reStructuredText, and the HTML build died on the card
    before any SVG of the others was kept."""
    _project(tmp_path, "needs_links", ("a_",), "a_")
    conf = tmp_path / "conf.py"
    conf.write_text(
        conf.read_text(encoding="utf-8").replace(
            '"myst_parser"]', '"myst_parser", "sphinxcontrib.plantuml"]'
        )
        + 'plantuml_output_format = "svg"\n',
        encoding="utf-8",
    )
    index = tmp_path / "index.rst"
    index.write_text(
        index.read_text(encoding="utf-8").replace(
            ".. needtable::", ".. needflow::\n   :engine: plantuml\n\n.. needtable::"
        ),
        encoding="utf-8",
    )
    app = make_app(
        "html", srcdir=tmp_path, freshenv=True, confoverrides=plantuml_conf(request)
    )
    app.build()
    assert build_warnings(app) == []
    images = list(Path(app.outdir, "_images").glob("*.svg"))
    dot = "".join(
        p.read_text(encoding="utf-8") for p in images if "plantuml" not in p.name
    )
    jar = "".join(p.read_text(encoding="utf-8") for p in images if "plantuml" in p.name)
    assert dot
    assert jar
    for source in SOURCES:
        assert re.search(rf"<(?:ns0:)?title>{source}(?:-|&#45;)&gt;T</", dot), source
        assert re.search(rf"link (?:{source} to T|T to {source})", jar), source


# -- a name the throwaway parse cannot read -------------------------------------------


def test_a_name_in_backticks_under_a_default_role_keys_as_written(
    make_app: Any, tmp_path: Path
) -> None:
    """A field named ```q``` is interpreted text, and under a Sphinx ``default_role``
    keying it would call Sphinx's role, which needs a build environment the throwaway
    parse has not: every needextend ended with ``AttributeError``. The key falls back
    to the name lowercased, and the project builds, as before."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_id_regex = ".*"\n'
        "needs_build_json = True\n"
        'default_role = "any"\n'
        'needs_fields = {"`q`": {"nullable": True}}\n',
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(
        "Probe\n=====\n\n.. req:: A\n   :id: A\n\n"
        ".. needextend:: A\n   :status: done\n",
        encoding="utf-8",
    )
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    assert build_warnings(app) == []
    assert _needs(app)["A"]["status"] == "done"


# -- the refusal's message -----------------------------------------------------------


def _refusal(make_app: Any, tmp_path: Path, conf: str) -> str:
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n' + conf, encoding="utf-8"
    )
    (tmp_path / "index.rst").write_text("Probe\n=====\n", encoding="utf-8")
    with pytest.raises(NeedsConfigException) as exc_info:
        make_app("html", srcdir=tmp_path, freshenv=True).build()
    return str(exc_info.value)


def test_a_refusal_of_case_alone_reads_as_before(make_app: Any, tmp_path: Path) -> None:
    """Names that differ in case alone are refused in master's words, byte for byte."""
    assert _refusal(
        make_app, tmp_path, 'needs_fields = {"Owner": {}, "owner": {}}\n'
    ) == (
        "Names that differ only in case cannot be told apart by a directive option, "
        "which matches a declared name ignoring case (reStructuredText lowercases "
        "option names): field 'Owner' (from needs_fields) and field 'owner' (from "
        "needs_fields) are equal ignoring case. Rename all but one of each."
    )


def test_a_refusal_naming_markup_says_so(make_app: Any, tmp_path: Path) -> None:
    """Where a set differs in markup, the preamble names the markup, and a set that
    differs in case alone keeps its own words beside it."""
    assert _refusal(
        make_app,
        tmp_path,
        'needs_fields = {"Owner": {}, "owner": {}, "x": {}, "x_": {}}\n',
    ) == (
        "Names that differ only in case, or in markup reStructuredText reads in an "
        "option's name (such as a trailing '_' or '__'), cannot be told apart by a "
        "directive option, which matches a declared name ignoring case and that markup "
        "(reStructuredText lowercases option names, and hands 'a_' or 'a__' over as "
        "'a'): field 'Owner' (from needs_fields) and field 'owner' (from needs_fields) "
        "are equal ignoring case; field 'x' (from needs_fields) and field 'x_' (from "
        "needs_fields) both reach a directive as the option 'x'. Rename all but one of "
        "each."
    )


def test_a_citation_label_is_written_as_text_even_where_the_page_defines_it(
    make_app: Any, tmp_path: Path
) -> None:
    """A label ``[CIT]_`` is a citation reference, which the card's own parse cannot
    resolve: it is written as the text ``[CIT]_``, also on a page that defines
    ``.. [CIT]``, where master's HTML builder wrote a working citation link (and
    master's build ended on the same label without the citation, or in singlehtml and
    LaTeX). Kept deliberately: one rule for every builder."""
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        'needs_id_regex = ".*"\n'
        "needs_links = {'blocks': {'outgoing': '[CIT]_', 'incoming': 'cited by'}}\n",
        encoding="utf-8",
    )
    (tmp_path / "index.rst").write_text(
        LABEL_INDEX + "\nSee [CIT]_.\n\n.. [CIT] A citation.\n", encoding="utf-8"
    )
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    assert build_warnings(app) == []
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert (
        '<div class="line">[CIT]_: <span class="blocks"><span>'
        '<a class="reference internal" href="#T" title="S">T</a></span></span></div>'
    ) in html
