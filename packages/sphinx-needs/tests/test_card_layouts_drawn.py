"""What a card of ``needs_card_layouts`` draws, built end to end.

Each case is a project built to HTML and read back from the need's table: the toggle a
card's ``collapse`` draws and the state it starts in, the regions of a card without a
header, which side a side region sits on. The built-in layouts and the classes on a card
are pinned beside them, as they are.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs_testkit import build_warnings, create_src_files_in_tmpdir


def _build(
    make_app: Any, tmp: Path, conf: str, index: str
) -> tuple[Any, list[str], str]:
    srcdir = create_src_files_in_tmpdir(
        [
            (Path("conf.py"), "extensions = ['sphinx_needs']\n" + conf),
            (Path("index.rst"), index),
        ],
        tmp,
    )
    app = make_app(srcdir=srcdir, buildername="html")
    app.build()
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    return app, build_warnings(app), html


def need_table(html: str, need_id: str) -> str:
    """The rendered table of one need."""
    end = html.index("</table>", html.index(f'id="{need_id}">'))
    start = html.rindex('<table class="', 0, end)
    return html[start : end + len("</table>")]


def table_classes(table: str) -> str:
    """The class attribute of a need's table."""
    return table[len('<table class="') : table.index('"', len('<table class="'))]


def toggle_state(table: str) -> str | None:
    """``"open"`` or ``"closed"`` for the meta toggle a card draws, ``None`` for none."""
    found = re.findall(r'id="target__(show|hide)__meta"', table)
    assert len(found) <= 1
    if not found:
        return None
    return {"show": "open", "hide": "closed"}[found[0]]


def need(need_id: str, layout: str, collapse: str | None = None) -> str:
    option = "" if collapse is None else f"   :collapse: {collapse}\n"
    return (
        f".. req:: {need_id}\n   :id: {need_id}\n   :layout: {layout}\n{option}\n"
        f"   Body of {need_id}.\n\n"
    )


# -- R3: collapse ---------------------------------------------------------------------

COLLAPSE_CARDS = {
    "pin_honour": {"collapse": "honour"},
    "pin_open": {"collapse": "open"},
    "pin_closed": {"collapse": "closed"},
}


@pytest.mark.parametrize(
    ("card", "collapse", "state"),
    [
        pytest.param("pin_honour", None, "open", id="honour"),
        pytest.param("pin_honour", "false", "open", id="honour-need-open"),
        pytest.param("pin_honour", "true", "closed", id="honour-need-closed"),
        pytest.param("pin_open", None, "open", id="open"),
        pytest.param("pin_open", "false", "open", id="open-need-open"),
        pytest.param("pin_open", "true", "open", id="open-beats-need-closed"),
        pytest.param("pin_closed", None, "closed", id="closed"),
        pytest.param("pin_closed", "false", "closed", id="closed-beats-need-open"),
        pytest.param("pin_closed", "true", "closed", id="closed-need-closed"),
    ],
)
def test_a_cards_collapse_draws_a_toggle(
    make_app: Any,
    sphinx_test_tempdir: Path,
    card: str,
    collapse: str | None,
    state: str,
) -> None:
    """``honour`` follows the need's ``collapse``; ``open`` and ``closed`` pin the
    toggle's first state whatever the need says. Each draws the toggle."""
    _, warnings, html = _build(
        make_app,
        sphinx_test_tempdir,
        f"needs_card_layouts = {COLLAPSE_CARDS!r}\n",
        "Cards\n=====\n\n" + need("REQ_001", card, collapse),
    )
    assert warnings == []
    table = need_table(html, "REQ_001")
    assert toggle_state(table) == state
    # the meta row is drawn whatever the toggle's first state: the toggle hides it
    assert '<tr class="need meta' in table


#: a card named ``card``, drawn ``open`` or ``honour``; the need collapsed, so the two
#: draw apart
_OPEN_CARD = "needs_card_layouts = {'card': {'collapse': 'open'}}\n"
_HONOUR_CARD = "needs_card_layouts = {'card': {'collapse': 'honour'}}\n"
_COLLAPSED = "Cards\n=====\n\n" + need("REQ_001", "card", "true")


def _project(tmp: Path, conf: str, index: str = _COLLAPSED) -> Path:
    return create_src_files_in_tmpdir(
        [
            (Path("conf.py"), "extensions = ['sphinx_needs']\n" + conf),
            (Path("index.rst"), index),
        ],
        tmp,
    )


def _drawn(app: Any, need_id: str = "REQ_001") -> str | None:
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    return toggle_state(need_table(html, need_id))


def test_open_and_honour_cards_of_one_name_built_in_turn(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """Two projects built one after the other in one process, each with a card
    ``card``: the first ``open``, the second ``honour``. Each draws as its own card
    says, whatever the other one built."""
    drawn = []
    for conf in (_OPEN_CARD, _HONOUR_CARD, _OPEN_CARD):
        app = make_app(srcdir=_project(sphinx_test_tempdir, conf), buildername="html")
        app.build()
        assert build_warnings(app) == []
        drawn.append(_drawn(app))
        app.cleanup()
    assert drawn == ["open", "closed", "open"]


def test_open_and_honour_cards_of_one_name_set_up_together(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """Two applications set up before either is built, in one process: each draws its
    own card."""
    opened = make_app(
        srcdir=_project(sphinx_test_tempdir, _OPEN_CARD), buildername="html"
    )
    honoured = make_app(
        srcdir=_project(sphinx_test_tempdir, _HONOUR_CARD), buildername="html"
    )
    opened.build()
    honoured.build()
    assert (_drawn(opened), _drawn(honoured)) == ("open", "closed")


#: an extension draws a second layout with the compiled entry of an ``open`` card
_COPIED = (
    _OPEN_CARD
    + """
def _copy(app):
    from sphinx_needs.config import NeedsSphinxConfig

    needs_config = NeedsSphinxConfig(app.config)
    needs_config._layouts = {
        **needs_config._layouts,
        'copied': dict(needs_config.layouts['card']),
    }

def setup(app):
    app.connect('builder-inited', _copy)
"""
)


def test_a_copy_of_an_open_cards_entry_draws_open(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The compiled entry says ``open`` itself: a copy of it under another name draws
    its toggle open, as the card does."""
    index = _COLLAPSED + need("REQ_002", "copied", "true")
    app = make_app(
        srcdir=_project(sphinx_test_tempdir, _COPIED, index), buildername="html"
    )
    app.build()
    assert build_warnings(app) == []
    assert (_drawn(app, "REQ_001"), _drawn(app, "REQ_002")) == ("open", "open")


#: hand-written layouts: ``fixed=True`` keeps the button's first state whatever the
#: need's ``collapse`` says
_FIXED = {
    name: {
        "grid": "simple",
        "layout": {
            "head": [f'<<meta_id()>> <<collapse_button("meta"{arguments})>>'],
            "meta": ["<<meta_all(no_links=True)>>"],
        },
    }
    for name, arguments in {
        "fixed_open": ", initial=False, fixed=True",
        "fixed_closed": ", initial=True, fixed=True",
        "unfixed": "",
    }.items()
}


@pytest.mark.parametrize(
    ("layout", "collapse", "state"),
    [
        pytest.param("fixed_open", "true", "open", id="fixed-open-need-closed"),
        pytest.param("fixed_open", "false", "open", id="fixed-open-need-open"),
        pytest.param("fixed_closed", "false", "closed", id="fixed-closed-need-open"),
        pytest.param("unfixed", "true", "closed", id="unfixed-need-closed"),
        pytest.param("unfixed", "false", "open", id="unfixed-need-open"),
    ],
)
def test_collapse_button_fixed_keeps_its_first_state(
    make_app: Any, sphinx_test_tempdir: Path, layout: str, collapse: str, state: str
) -> None:
    """``collapse_button(..., fixed=True)`` in a ``needs_layouts`` entry starts as
    ``initial`` says; without it the need's ``collapse`` still closes it."""
    app = make_app(
        srcdir=_project(
            sphinx_test_tempdir,
            f"needs_layouts = {_FIXED!r}\n",
            "Cards\n=====\n\n" + need("REQ_001", layout, collapse),
        ),
        buildername="html",
    )
    app.build()
    assert build_warnings(app) == []
    assert _drawn(app) == state


# -- R4: no header, a meta region -----------------------------------------------------


def test_a_headerless_card_with_a_meta_region_is_drawn(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The meta row, then the content; no head row and no toggle."""
    _, warnings, html = _build(
        make_app,
        sphinx_test_tempdir,
        "needs_card_layouts = {'nohead_meta': {'header': False}}\n",
        "Cards\n=====\n\n"
        + need("REQ_001", "nohead_meta").replace(
            "   :layout:", "   :status: open\n   :layout:"
        ),
    )
    assert warnings == []
    table = need_table(html, "REQ_001")
    assert "needs_grid_simple_headless needs_layout_nohead_meta " in table_classes(
        table
    )
    rows = re.findall(r'<tr class="([^"]*)"', table)
    assert [row.split()[:2] for row in rows] == [["need", "meta"], ["need", "content"]]
    assert '<span class="needs_data">open</span>' in table
    assert "Body of REQ_001." in table
    assert toggle_state(table) is None


# -- R5: which side a side region sits on ---------------------------------------------


@pytest.mark.parametrize(
    ("layout", "grid"),
    [
        pytest.param("side_nopos", "simple_side_right", id="card-no-position"),
        pytest.param("side_left", "simple_side_left", id="card-left"),
        pytest.param("clean_l", "simple_side_left", id="builtin-clean_l"),
        pytest.param("clean_r", "simple_side_right", id="builtin-clean_r"),
        pytest.param("focus_l", "content_side_left", id="builtin-focus_l"),
        pytest.param("focus_r", "content_side_right", id="builtin-focus_r"),
    ],
)
def test_a_side_region_without_a_position_is_drawn_right(
    make_app: Any, sphinx_test_tempdir: Path, layout: str, grid: str
) -> None:
    """A card naming no ``position`` draws its side region right; ``position = "left"``
    is the way back; the built-in layouts stay where they are."""
    cards = {
        "side_nopos": {"side": {"elements": ["id"]}},
        "side_left": {"side": {"elements": ["id"], "position": "left"}},
    }
    _, warnings, html = _build(
        make_app,
        sphinx_test_tempdir,
        f"needs_card_layouts = {cards!r}\n",
        "Cards\n=====\n\n" + need("REQ_001", layout),
    )
    assert warnings == []
    table = need_table(html, "REQ_001")
    assert f"needs_grid_{grid} needs_layout_{layout} " in table_classes(table)
    first_row = table[table.index("<tr") : table.index("</tr>")]
    cells = re.findall(r'<td class="([^"]*)"', first_row)
    side = next(i for i, c in enumerate(cells) if "side" in c.split())
    assert side == (0 if grid.endswith("left") else len(cells) - 1)


# -- R6: what does not change ---------------------------------------------------------

#: sha256 of ``json.dumps(LAYOUTS, sort_keys=True)``: sphinx-needs' own layouts, as
#: they were before cards could be drawn open or without a header
BUILTIN_LAYOUTS_SHA256 = (
    "f8340d7efee9aae20406052f93714dcfe012f9471b31bf2ea4442f35f4b1b3c4"
)


def test_the_builtin_layouts_do_not_change() -> None:
    import hashlib
    import json

    from sphinx_needs.defaults import LAYOUTS

    digest = hashlib.sha256(json.dumps(LAYOUTS, sort_keys=True).encode()).hexdigest()
    assert digest == BUILTIN_LAYOUTS_SHA256


#: per built-in layout: the grid, the toggle and its first state, and every class
#: token anywhere in the need's table
BUILTIN_DRAWN: dict[str, tuple[str, str | None, set[str]]] = {
    "clean": (
        "simple",
        "open",
        {
            "align-default",
            "collapse_is_hidden",
            "collapsed",
            "content",
            "docutils",
            "feather",
            "feather-arrow-down-circle",
            "feather-arrow-right-circle",
            "head",
            "internal",
            "line",
            "line-block",
            "meta",
            "need",
            "needs",
            "needs-id",
            "needs_collapse",
            "needs_data",
            "needs_grid_simple",
            "needs_head",
            "needs_label",
            "needs_layout",
            "needs_layout_clean",
            "needs_meta",
            "needs_style_none",
            "needs_title",
            "needs_type_name",
            "needs_type_req",
            "reference",
            "row-even",
            "row-odd",
            "visible",
        },
    ),
    "complete": (
        "complex",
        None,
        {
            "align-default",
            "content",
            "docutils",
            "footer",
            "footer_left",
            "footer_right",
            "head",
            "head_center",
            "head_left",
            "head_right",
            "internal",
            "line",
            "line-block",
            "meta",
            "need",
            "needs-id",
            "needs_data",
            "needs_footer_left",
            "needs_footer_right",
            "needs_grid_complex",
            "needs_head",
            "needs_head_left",
            "needs_head_right",
            "needs_layout",
            "needs_layout_complete",
            "needs_meta_left",
            "needs_meta_right",
            "needs_style_none",
            "needs_title",
            "needs_type_name",
            "needs_type_req",
            "reference",
            "row-even",
            "row-odd",
        },
    ),
    "debug": (
        "simple",
        "closed",
        {
            "align-default",
            "collapse_is_hidden",
            "collapsed",
            "container",
            "content",
            "debug_off_layout_btn",
            "debug_on_layout_btn",
            "docutils",
            "head",
            "internal",
            "line",
            "line-block",
            "meta",
            "need",
            "needs",
            "needs-id",
            "needs_arch",
            "needs_collapse",
            "needs_completion",
            "needs_constraints",
            "needs_constraints_error",
            "needs_constraints_passed",
            "needs_constraints_results",
            "needs_content",
            "needs_data",
            "needs_data_container",
            "needs_docname",
            "needs_doctype",
            "needs_duration",
            "needs_external_css",
            "needs_external_url",
            "needs_grid_simple",
            "needs_has_dead_links",
            "needs_has_forbidden_dead_links",
            "needs_head",
            "needs_hide",
            "needs_id",
            "needs_id_complete",
            "needs_id_parent",
            "needs_is_external",
            "needs_is_import",
            "needs_is_modified",
            "needs_is_need",
            "needs_is_part",
            "needs_jinja_content",
            "needs_label",
            "needs_layout",
            "needs_layout_debug",
            "needs_lineno",
            "needs_lineno_content",
            "needs_links",
            "needs_links_back",
            "needs_meta",
            "needs_modifications",
            "needs_parent_need",
            "needs_parent_needs",
            "needs_parent_needs_back",
            "needs_parts",
            "needs_post_content",
            "needs_post_template",
            "needs_pre_content",
            "needs_pre_template",
            "needs_section_name",
            "needs_sections",
            "needs_signature",
            "needs_status",
            "needs_style",
            "needs_style_none",
            "needs_tags",
            "needs_template",
            "needs_title",
            "needs_type",
            "needs_type_color",
            "needs_type_name",
            "needs_type_prefix",
            "needs_type_req",
            "needs_type_style",
            "reference",
            "row-even",
            "row-odd",
            "visible",
        },
    ),
    "focus": (
        "content",
        None,
        {
            "align-default",
            "content",
            "docutils",
            "need",
            "needs_grid_content",
            "needs_layout_focus",
            "needs_style_none",
            "needs_type_req",
            "row-odd",
        },
    ),
    "focus_f": (
        "content_footer",
        None,
        {
            "align-default",
            "content",
            "docutils",
            "footer",
            "internal",
            "line",
            "line-block",
            "need",
            "needs-id",
            "needs_footer",
            "needs_grid_content_footer",
            "needs_layout_focus_f",
            "needs_style_none",
            "needs_type_req",
            "reference",
            "row-even",
            "row-odd",
        },
    ),
    "clean_l": (
        "simple_side_left",
        "open",
        {
            "align-default",
            "collapse_is_hidden",
            "collapsed",
            "content",
            "docutils",
            "feather",
            "feather-arrow-down-circle",
            "feather-arrow-right-circle",
            "head",
            "internal",
            "line",
            "line-block",
            "meta",
            "need",
            "needs",
            "needs-id",
            "needs_collapse",
            "needs_data",
            "needs_grid_simple_side_left",
            "needs_head",
            "needs_label",
            "needs_layout",
            "needs_layout_clean_l",
            "needs_meta",
            "needs_side",
            "needs_style_none",
            "needs_title",
            "needs_type_name",
            "needs_type_req",
            "reference",
            "row-even",
            "row-odd",
            "side",
            "visible",
        },
    ),
    "focus_r": (
        "content_side_right",
        None,
        {
            "align-default",
            "content",
            "docutils",
            "internal",
            "line",
            "line-block",
            "need",
            "needs-id",
            "needs_grid_content_side_right",
            "needs_layout_focus_r",
            "needs_side",
            "needs_style_none",
            "needs_type_req",
            "reference",
            "right",
            "row-odd",
            "side",
        },
    ),
}


def test_the_builtin_layouts_draw_as_they_did(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """``complete`` draws no toggle, ``debug`` a closed one, ``focus`` the content
    alone; every class on each card is the one it was."""
    names = ["clean", "complete", "debug", "focus", "focus_f", "clean_l", "focus_r"]
    _, warnings, html = _build(
        make_app,
        sphinx_test_tempdir,
        "",
        "Built-ins\n=========\n\n"
        + "".join(need(f"REQ_{i:03}", name) for i, name in enumerate(names)),
    )
    assert warnings == []
    drawn = {}
    for i, name in enumerate(names):
        table = need_table(html, f"REQ_{i:03}")
        grid = next(
            c[len("needs_grid_") :]
            for c in table_classes(table).split()
            if c.startswith("needs_grid_")
        )
        tokens = {
            token
            for attribute in re.findall(r'class="([^"]*)"', table)
            for token in attribute.split()
        }
        drawn[name] = (grid, toggle_state(table), tokens)
    assert drawn == BUILTIN_DRAWN
    # and the container each card's table sits in
    assert html.count('<div class="need_container docutils container"') == len(names)


def test_the_layout_language_does_not_change(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The layout functions and their parameters are the ones they were; the grids are
    the thirteen they were and ``simple_headless``, which draws a card without a header
    and with a meta region."""
    import inspect

    from docutils import nodes

    from sphinx_needs.data import SphinxNeedsData
    from sphinx_needs.layout import LayoutHandler

    app, warnings, _ = _build(
        make_app, sphinx_test_tempdir, "", "Lang\n====\n\n" + need("REQ_001", "clean")
    )
    assert warnings == []
    handler = LayoutHandler(
        app,
        SphinxNeedsData(app.env).get_needs_view()["REQ_001"],
        nodes.container(),
    )
    assert set(handler.grids) == {
        "simple",
        "simple_footer",
        "simple_side_left",
        "simple_side_right",
        "simple_side_left_partial",
        "simple_side_right_partial",
        "complex",
        "content",
        "content_footer",
        "content_side_left",
        "content_side_right",
        "content_footer_side_left",
        "content_footer_side_right",
        "simple_headless",
    }
    assert {
        name: list(inspect.signature(function).parameters)
        for name, function in handler.functions.items()
    } == {
        "meta": ["name", "prefix", "show_empty"],
        "meta_all": [
            "prefix",
            "postfix",
            "exclude",
            "no_links",
            "defaults",
            "show_empty",
        ],
        "meta_links": ["name", "incoming"],
        "meta_links_all": ["prefix", "postfix", "exclude"],
        "meta_id": [],
        "image": [
            "url",
            "height",
            "width",
            "align",
            "no_link",
            "prefix",
            "is_external",
            "img_class",
        ],
        "link": [
            "url",
            "text",
            "image_url",
            "image_height",
            "image_width",
            "prefix",
            "is_dynamic",
        ],
        # ``fixed``: the one parameter added since, which a card's ``collapse = "open"``
        # compiles to
        "collapse_button": ["target", "collapsed", "visible", "initial", "fixed"],
        "permalink": ["image_url", "image_height", "image_width", "text", "prefix"],
    }
