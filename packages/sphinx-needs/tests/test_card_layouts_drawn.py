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
