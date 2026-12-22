"""The stylesheet of ``needs_styles``: what a style class means for a diagram node.

The reading and the resolution live in one module, :mod:`sphinx_needs._styles`; these
tests hold its rules -- the class list of a need's ``style``, the last class winning
property by property, what the load reports and what it keeps -- and the two routes a
stylesheet arrives by (``conf.py`` and ``ubproject.toml``). What the diagrams then draw
is held by ``test_needflow_styles.py``, on the real engines by
``test_styles_engines.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs._styles import (
    SHAPES,
    NodeLook,
    class_list,
    read_stylesheet,
    resolve_node_look,
)
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs_testkit import build_warnings

# --- the class list of a need's ``style`` --------------------------------------------


@pytest.mark.parametrize(
    "style,expected",
    [
        ("a", ["a"]),
        ("a,b", ["a", "b"]),
        (" a , b ", ["a", "b"]),
        ("a,,b", ["a", "b"]),
        (",a,", ["a"]),
        ("a,a", ["a"]),
        ("b,a,b", ["b", "a"]),
        ("a b", []),
        ("a b, c", ["c"]),
        ("9x, -x, café, a;b, ok", ["ok"]),
        ("a-b, a_b, Abc, _x", ["a-b", "a_b", "Abc", "_x"]),
        ("A, a", ["A", "a"]),
        ("", []),
        (None, []),
    ],
)
def test_the_class_list_of_a_style(style: str | None, expected: list[str]) -> None:
    """Split on commas, trimmed, empty tokens dropped, a token that is no class name
    ignored, the first occurrence of a repeated class kept."""
    assert class_list(style) == expected


def test_a_style_that_is_no_string_has_no_classes() -> None:
    assert class_list(3) == []
    assert class_list(["a"]) == []


# --- what a blank is -----------------------------------------------------------------

#: The six characters trimmed as blanks: space, tab, line feed, carriage return, form
#: feed, vertical tab.
BLANKS = (" ", "\t", "\n", "\r", "\f", "\v")

#: Characters that are no blank here: eight that Python's ``str.strip`` trims, and two
#: it does not (a byte-order mark, a zero-width space), so that no other trimming
#: routine passes either.
NOT_BLANKS = (
    "\u00a0",
    "\x1c",
    "\x1d",
    "\x1e",
    "\x1f",
    "\x85",
    "\u2003",
    "\u3000",
    "\ufeff",
    "\u200b",
)


@pytest.mark.parametrize("blank", BLANKS, ids=[f"U+{ord(c):04X}" for c in BLANKS])
def test_a_blank_is_trimmed_around_a_colour_a_shape_and_a_class(blank: str) -> None:
    looks, findings = read_stylesheet(
        {
            "a": {
                "node": {
                    "fill": f"{blank}#FFF{blank}",
                    "shape": f"{blank}Folder{blank}",
                }
            }
        }
    )
    assert findings == []
    assert looks["a"] == NodeLook(fill="#FFF", shape="folder")
    assert class_list(f"{blank}a{blank},{blank}b{blank}") == ["a", "b"]


@pytest.mark.parametrize(
    "char", NOT_BLANKS, ids=[f"U+{ord(c):04X}" for c in NOT_BLANKS]
)
def test_no_other_character_is_a_blank(char: str) -> None:
    """Beside a colour or a shape name it makes the value unusable; beside a class token
    it makes the token no class name, ignored as ``a b`` is."""
    looks, findings = read_stylesheet(
        {
            "a": {
                "node": {
                    "fill": f"{char}#FFF",
                    "text": f"#FFF{char}",
                    "border": "#000",
                    "shape": f"folder{char}",
                }
            }
        }
    )
    assert looks["a"] == NodeLook(border="#000")
    assert [(f.kind, f.property) for f in findings] == [
        ("value_unusable", "fill"),
        ("value_unusable", "text"),
        ("value_unusable", "shape"),
    ]
    assert class_list(f"a,{char}b") == ["a"]
    assert class_list(f"b{char}, a") == ["a"]


# --- the resolution ------------------------------------------------------------------

SHEET = {
    "fill": {"node": {"fill": "#FFDDDD"}},
    "fill2": {"node": {"fill": "#DDEEFF"}},
    "text": {"node": {"text": "#0000AA"}},
    "border": {"node": {"border": "#CC0000"}},
    "db": {"node": {"shape": "cylinder"}},
    "all": {
        "node": {
            "fill": "#111111",
            "text": "#222222",
            "border": "#333333",
            "shape": "hexagon",
        }
    },
}


def test_a_need_without_classes_has_no_look() -> None:
    assert resolve_node_look("", SHEET) == NodeLook()
    assert resolve_node_look(None, SHEET) == NodeLook()


def test_each_property_of_a_class() -> None:
    assert resolve_node_look("fill", SHEET) == NodeLook(fill="#FFDDDD")
    assert resolve_node_look("text", SHEET) == NodeLook(text="#0000AA")
    assert resolve_node_look("border", SHEET) == NodeLook(border="#CC0000")
    assert resolve_node_look("db", SHEET) == NodeLook(shape="cylinder")


def test_the_classes_combine_property_by_property() -> None:
    assert resolve_node_look("fill, text, border, db", SHEET) == NodeLook(
        fill="#FFDDDD", text="#0000AA", border="#CC0000", shape="cylinder"
    )


def test_the_last_class_setting_a_property_wins() -> None:
    assert resolve_node_look("fill, fill2", SHEET).fill == "#DDEEFF"
    assert resolve_node_look("fill2, fill", SHEET).fill == "#FFDDDD"
    # property by property: a later class wins only what it sets
    assert resolve_node_look("all, fill", SHEET) == NodeLook(
        fill="#FFDDDD", text="#222222", border="#333333", shape="hexagon"
    )
    assert resolve_node_look("fill, all", SHEET).fill == "#111111"


def test_a_repeated_class_counts_once_where_it_first_stands() -> None:
    """``fill, fill2, fill`` is the list ``fill, fill2``: ``fill2`` is last."""
    assert resolve_node_look("fill, fill2, fill", SHEET).fill == "#DDEEFF"


def test_a_class_without_an_entry_contributes_nothing() -> None:
    assert resolve_node_look("nothing, fill, other", SHEET) == NodeLook(fill="#FFDDDD")


def test_a_token_that_is_no_class_name_is_ignored() -> None:
    sheet = {"fill": SHEET["fill"]}
    assert resolve_node_look("fill b", sheet) == NodeLook()
    assert resolve_node_look("9x, fill", sheet) == NodeLook(fill="#FFDDDD")


def test_class_names_are_case_sensitive() -> None:
    assert resolve_node_look("FILL", SHEET) == NodeLook()


@pytest.mark.parametrize(
    "builtin",
    [
        "blue",
        "blue_bar",
        "blue_border",
        "clean",
        "discreet",
        "discreet_border",
        "gray",
        "green",
        "green_bar",
        "green_border",
        "implemented",
        "in_progress",
        "open",
        "orange_bar",
        "red",
        "red_bar",
        "red_border",
        "yellow",
        "yellow_bar",
        "yellow_border",
    ],
)
def test_a_builtin_class_has_no_look_without_an_entry(builtin: str) -> None:
    assert resolve_node_look(builtin, {}) == NodeLook()
    assert resolve_node_look(builtin, SHEET) == NodeLook()


def test_a_builtin_class_with_an_entry_applies_it() -> None:
    assert resolve_node_look("red", {"red": {"node": {"fill": "#FF0000"}}}) == (
        NodeLook(fill="#FF0000")
    )


def test_the_resolution_keeps_the_usable_properties_of_a_bad_entry() -> None:
    sheet = {"a": {"node": {"fill": "red", "text": "#0000AA", "width": 2}}}
    assert resolve_node_look("a", sheet) == NodeLook(text="#0000AA")


def test_the_resolution_of_an_unusable_stylesheet_is_empty() -> None:
    assert resolve_node_look("a", ["a"]) == NodeLook()
    assert resolve_node_look("a", {"a": "x"}) == NodeLook()
    assert resolve_node_look("a", {"a": {"node": "x"}}) == NodeLook()


# --- what the reading accepts --------------------------------------------------------


@pytest.mark.parametrize(
    "written,stored",
    [
        ("#fff", "#fff"),
        ("#FFF", "#FFF"),
        ("#a1B2c3", "#a1B2c3"),
        ("  #FFDDDD  ", "#FFDDDD"),
        ("\t#abc\n", "#abc"),
    ],
)
def test_an_accepted_colour_is_stored_as_written_after_trimming(
    written: str, stored: str
) -> None:
    looks, findings = read_stylesheet({"a": {"node": {"fill": written}}})
    assert findings == []
    assert looks["a"] == NodeLook(fill=stored)


@pytest.mark.parametrize("shape", SHAPES)
def test_every_shape_name_is_accepted(shape: str) -> None:
    looks, findings = read_stylesheet({"a": {"node": {"shape": shape}}})
    assert findings == []
    assert looks["a"] == NodeLook(shape=shape)


@pytest.mark.parametrize(
    "written,stored",
    [("Cylinder", "cylinder"), (" BOX3D ", "box3d"), ("rOuNdEd", "rounded")],
)
def test_a_shape_name_is_matched_ignoring_case_and_blanks(
    written: str, stored: str
) -> None:
    looks, findings = read_stylesheet({"a": {"node": {"shape": written}}})
    assert findings == []
    assert looks["a"] == NodeLook(shape=stored)


def test_the_shape_names_are_the_ten_neutral_ones() -> None:
    assert SHAPES == (
        "rectangle",
        "rounded",
        "circle",
        "ellipse",
        "diamond",
        "hexagon",
        "cylinder",
        "document",
        "folder",
        "box3d",
    )


# --- what the reading reports, and what it keeps -------------------------------------


def _kinds(styles: Any) -> list[tuple[str, str | None, str | None, str | None]]:
    _looks, findings = read_stylesheet(styles)
    return [(f.kind, f.class_name, f.target, f.property) for f in findings]


def test_a_stylesheet_that_is_no_mapping_is_read_as_empty() -> None:
    looks, findings = read_stylesheet(["a"])
    assert looks == {}
    assert [(f.kind, f.class_name) for f in findings] == [("styles_type", None)]


def test_an_empty_stylesheet_reports_nothing() -> None:
    assert read_stylesheet({}) == ({}, [])


@pytest.mark.parametrize("name", ["9x", "-x", "a b", "café", "a;b", "", 3])
def test_an_entry_under_no_class_name_is_reported_and_ignored(name: Any) -> None:
    looks, findings = read_stylesheet(
        {name: {"node": {"fill": "#FFF"}}, "ok": {"node": {"fill": "#000"}}}
    )
    assert list(looks) == ["ok"]
    assert [(f.kind, f.class_name) for f in findings] == [("class_name", str(name))]


def test_a_class_name_may_start_with_an_underscore() -> None:
    looks, findings = read_stylesheet({"_x": {"node": {"fill": "#FFF"}}})
    assert findings == []
    assert looks == {"_x": NodeLook(fill="#FFF")}
    assert resolve_node_look("_x", {"_x": {"node": {"fill": "#FFF"}}}) == NodeLook(
        fill="#FFF"
    )


def test_an_entry_that_is_no_mapping_is_reported_and_ignored() -> None:
    assert _kinds({"a": "x"}) == [("entry_type", "a", None, None)]


def test_an_unknown_target_is_reported_and_ignored_the_node_kept() -> None:
    looks, findings = read_stylesheet(
        {"a": {"card": {"fill": "#FFF"}, "node": {"fill": "#000"}, "edge": {}}}
    )
    assert looks["a"] == NodeLook(fill="#000")
    assert [(f.kind, f.class_name, f.target) for f in findings] == [
        ("target_unknown", "a", "card"),
        ("target_unknown", "a", "edge"),
    ]


def test_a_node_target_that_is_no_mapping_is_reported() -> None:
    assert _kinds({"a": {"node": "cylinder"}}) == [("target_type", "a", "node", None)]
    assert _kinds({"a": {"node": None}}) == [("target_type", "a", "node", None)]


def test_an_entry_without_a_node_target_gives_nothing_and_is_not_reported() -> None:
    assert read_stylesheet({"a": {}}) == ({"a": NodeLook()}, [])


def test_an_unknown_property_is_reported_the_others_kept() -> None:
    looks, findings = read_stylesheet(
        {"a": {"node": {"fill": "#FFF", "border_width": 2, "shape": "folder"}}}
    )
    assert looks["a"] == NodeLook(fill="#FFF", shape="folder")
    assert [(f.kind, f.property) for f in findings] == [
        ("property_unknown", "border_width")
    ]


@pytest.mark.parametrize(
    "prop,value",
    [
        ("fill", "FFDDDD"),  # bare hex
        ("fill", "red"),  # a name
        ("fill", "#F008"),  # four digits
        ("fill", "#FFDDDD80"),  # eight digits
        ("fill", "#FFDD"),
        ("text", "rgb(255,0,0)"),  # a function
        ("text", "#GGGGGG"),
        ("border", "##FFF"),
        ("border", "# FFF"),
        ("border", "#"),  # a hash alone
        ("border", ""),
        ("border", 0xFFFFFF),
        ("fill", None),
        ("shape", "database"),  # a PlantUML keyword is no shape name
        ("shape", "box"),
        ("shape", ""),
        ("shape", 3),
    ],
)
def test_an_unusable_value_is_reported_the_property_unset_the_others_kept(
    prop: str, value: Any
) -> None:
    others = {
        "fill": "#111",
        "text": "#222",
        "border": "#333",
        "shape": "hexagon",
    }
    node = {**others, prop: value}
    looks, findings = read_stylesheet({"a": {"node": node}})
    kept = {**others}
    del kept[prop]
    assert looks["a"] == NodeLook(**kept)
    assert [(f.kind, f.class_name, f.target, f.property) for f in findings] == [
        ("value_unusable", "a", "node", prop)
    ]


def test_every_problem_is_its_own_finding() -> None:
    findings = _kinds(
        {
            "1bad": {},
            "a": {"node": {"fill": "red", "text": "blue", "x": 1}, "row": {}},
            "b": 3,
        }
    )
    assert findings == [
        ("class_name", "1bad", None, None),
        ("target_unknown", "a", "row", None),
        ("value_unusable", "a", "node", "fill"),
        ("value_unusable", "a", "node", "text"),
        ("property_unknown", "a", "node", "x"),
        ("entry_type", "b", None, None),
    ]


@pytest.mark.parametrize(
    "styles,words",
    [
        (["a"], ["'needs_styles'", "list", "mapping"]),
        ({"9x": {}}, ["'9x'", "class name"]),
        ({"a": 3}, ["'a'", "int", "mapping"]),
        ({"a": {"card": {}}}, ["'a'", "'card'", "'node'"]),
        ({"a": {"node": 3}}, ["'a'", "'node'", "int", "mapping"]),
        ({"a": {"node": {"width": 2}}}, ["'a'", "'node'", "'width'", "fill"]),
        (
            {"a": {"node": {"fill": "red"}}},
            ["'a'", "'node'", "'fill'", "'red'", "three or six"],
        ),
        (
            {"a": {"node": {"shape": "database"}}},
            ["'a'", "'node'", "'shape'", "'database'", "cylinder"],
        ),
    ],
)
def test_a_findings_message_names_the_place_the_value_and_what_is_accepted(
    styles: Any, words: list[str]
) -> None:
    _looks, findings = read_stylesheet(styles)
    [finding] = findings
    for word in words:
        assert word in finding.message, (word, finding.message)


# --- the load, by build --------------------------------------------------------------


def _build(
    tmp_path: Path, conf: str, toml: str | None = None, index: str = ""
) -> SphinxTestApp:
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n' + conf, encoding="utf-8"
    )
    if toml is not None:
        (srcdir / "ubproject.toml").write_text(toml, encoding="utf-8")
    (srcdir / "index.rst").write_text("Title\n=====\n\n" + index, encoding="utf-8")
    app = SphinxTestApp("html", srcdir=srcdir, freshenv=True)
    app.build()
    return app


def test_the_load_reports_each_problem_once_without_a_location(tmp_path: Path) -> None:
    app = _build(
        tmp_path,
        "needs_styles = {"
        "'a': {'node': {'fill': 'red', 'text': '#00A'}, 'card': {}},"
        "'9x': {},"
        "}\n",
        index=".. req:: R\n   :id: REQ_001\n   :style: a\n",
    )
    try:
        warnings = build_warnings(app)
        mine = [w for w in warnings if "needs_styles" in w]
        assert len(mine) == 3, warnings
        for warning in mine:
            assert warning.startswith("WARNING: "), warning
            assert warning.endswith("[needs.config]"), warning
        assert any("'card'" in w for w in mine)
        assert any("'fill'" in w and "'red'" in w for w in mine)
        assert any("'9x'" in w for w in mine)
        assert NeedsSphinxConfig(app.config).styles["a"]["node"]["text"] == "#00A"
    finally:
        app.cleanup()


def test_two_problems_of_equal_text_are_two_warnings(tmp_path: Path) -> None:
    """An entry under the number ``3`` and one under the string ``"3"`` (``conf.py``
    alone can write both) are two problems with the same text: two warnings."""
    app = _build(tmp_path, "needs_styles = {3: {}, '3': {}}\n")
    try:
        mine = [w for w in build_warnings(app) if w.endswith("[needs.config]")]
        assert len(mine) == 2, mine
        assert mine[0] == mine[1]
    finally:
        app.cleanup()


def test_two_unknown_properties_of_equal_text_are_two_warnings(tmp_path: Path) -> None:
    """The same holds for a problem of any kind: a property under the number ``1`` and
    one under the string ``"1"`` are two unknown properties with the same text."""
    app = _build(tmp_path, "needs_styles = {'a': {'node': {1: '#fff', '1': '#fff'}}}\n")
    try:
        mine = [w for w in build_warnings(app) if w.endswith("[needs.config]")]
        assert len(mine) == 2, mine
        assert mine[0] == mine[1]
    finally:
        app.cleanup()


def test_a_stylesheet_that_is_no_mapping_is_reported_once(tmp_path: Path) -> None:
    app = _build(tmp_path, "needs_styles = ['a']\n")
    try:
        warnings = build_warnings(app)
        mine = [w for w in warnings if w.endswith("[needs.config]")]
        assert len(mine) == 1, warnings
        assert "'needs_styles'" in mine[0]
        # Sphinx's own check of a confval's type says it too, as for every dict value
        assert [w for w in warnings if w not in mine] == [
            "WARNING: The config value `needs_styles' has type `list', "
            "defaults to `dict'."
        ]
    finally:
        app.cleanup()


def test_a_project_without_a_stylesheet_hears_nothing(tmp_path: Path) -> None:
    app = _build(tmp_path, "", index=".. req:: R\n   :id: REQ_001\n   :style: red\n")
    try:
        assert build_warnings(app) == []
    finally:
        app.cleanup()


TOML = """\
[needs.styles.database]
node = { shape = "cylinder" }

[needs.styles.open_req]
node = { fill = "#ffdddd", border = "#cc0000", text = "#660000" }

[needs.styles.bad]
node = { fill = "red", shape = "folder" }
"""


def test_the_ubproject_table_arrives_as_the_stylesheet(tmp_path: Path) -> None:
    """``[needs.styles.<class>]`` of ``ubproject.toml`` is ``needs_styles``, nested
    tables as dicts, and is read and reported as one from ``conf.py`` is."""
    app = _build(tmp_path, 'needs_from_toml = "ubproject.toml"\n', toml=TOML)
    try:
        styles = NeedsSphinxConfig(app.config).styles
        assert styles == {
            "database": {"node": {"shape": "cylinder"}},
            "open_req": {
                "node": {"fill": "#ffdddd", "border": "#cc0000", "text": "#660000"}
            },
            "bad": {"node": {"fill": "red", "shape": "folder"}},
        }
        assert resolve_node_look("open_req, database", styles) == NodeLook(
            fill="#ffdddd", text="#660000", border="#cc0000", shape="cylinder"
        )
        mine = [w for w in build_warnings(app) if "needs_styles" in w]
        assert len(mine) == 1, mine
        assert "'bad'" in mine[0] and "'fill'" in mine[0], mine
    finally:
        app.cleanup()
