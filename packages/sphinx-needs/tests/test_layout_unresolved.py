"""A need whose layout cannot be drawn is a warning, never the end of the build.

Three ways a need used to end the build by naming a layout no one defines: written on
the need, carried by an imported record, or naming a card of ``needs_card_layouts``
that was skipped when it was compiled. Each is now one ``needs.layout_unknown``
warning at the need's location, and the need is drawn with the project's default
layout (``clean`` when that one does not resolve either). An unresolvable
``needs_default_layout`` is one ``needs.config`` warning, and ``clean`` is used.

An error inside a layout's own lines is not a name that does not resolve, and still
ends the build.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs.layout import SphinxNeedLayoutException
from sphinx_needs_testkit import build_warnings, create_src_files_in_tmpdir


def _build(
    make_app: Any, tmp: Path, conf: str, files: dict[str, str]
) -> tuple[Any, list[str]]:
    srcdir = create_src_files_in_tmpdir(
        [
            (Path("conf.py"), "extensions = ['sphinx_needs']\n" + conf),
            *((Path(name), text) for name, text in files.items()),
        ],
        tmp,
    )
    app = make_app(srcdir=srcdir, buildername="html")
    app.build()
    return app, build_warnings(app)


def _table_classes(app: Any, need_id: str, page: str = "index.html") -> str:
    """The class attribute of the table drawing the need."""
    html = Path(app.outdir, page).read_text(encoding="utf-8")
    end = html.index(f'id="{need_id}">')
    start = html.rindex('<table class="', 0, end)
    return html[start + len('<table class="') : html.index('"', start + 14)]


INDEX = """\
Layouts
=======

.. req:: Asks for a layout
   :id: REQ_01
   :layout: {layout}

   Body.

.. req:: Asks for nothing
   :id: REQ_02

   Body.
"""


def _unknown(asked: str, got: str, lineno: int = 4, why: str = "") -> str:
    return (
        f"<srcdir>/index.rst:{lineno}: WARNING: Need 'REQ_01' names the layout "
        f"'{asked}', which is not defined{why}; it is drawn with the layout "
        f"'{got}'. [needs.layout_unknown]"
    )


# -- R1 (a): written on the need ----------------------------------------------------


@pytest.mark.parametrize(
    ("default", "got"),
    [
        pytest.param("", "clean", id="default-unset"),
        pytest.param("needs_default_layout = 'complete'\n", "complete", id="default"),
    ],
)
def test_an_unknown_layout_on_a_need_is_a_warning(
    make_app: Any, sphinx_test_tempdir: Path, default: str, got: str
) -> None:
    """The need is drawn with the project's default layout, the build goes on."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        default,
        {"index.rst": INDEX.format(layout="nosuch")},
    )
    assert warnings == [_unknown("nosuch", got)]
    assert f"needs_layout_{got} " in _table_classes(app, "REQ_01")
    assert f"needs_layout_{got} " in _table_classes(app, "REQ_02")


# -- R1 (b): carried by an imported record ------------------------------------------


IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "IMP_01": {
                    "id": "IMP_01",
                    "title": "Imported",
                    "type": "req",
                    "layout": "theirs",
                    "content": "",
                }
            }
        }
    },
}


def test_an_imported_record_naming_an_unknown_layout_is_a_warning(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The record keeps its layout name; the importing project draws its default."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        "needs_default_layout = 'complete'\n",
        {
            "index.rst": "Import\n======\n\n.. needimport:: needs.json\n",
            "needs.json": json.dumps(IMPORTED),
        },
    )
    assert warnings == [
        "<srcdir>/index.rst:4: WARNING: Need 'IMP_01' names the layout 'theirs', "
        "which is not defined; it is drawn with the layout 'complete'. "
        "[needs.layout_unknown]"
    ]
    assert "needs_layout_complete " in _table_classes(app, "IMP_01")
    # what is drawn changes, what is stored does not
    from sphinx_needs.data import SphinxNeedsData

    assert SphinxNeedsData(app.env).get_needs_view()["IMP_01"]["layout"] == "theirs"


# -- R1 (c): a card that was skipped ------------------------------------------------


@pytest.mark.parametrize(
    ("card", "card_warning"),
    [
        pytest.param(
            {"extends": "nosuch_base"},
            "WARNING: needs_card_layouts['skipped']: unknown 'extends' base "
            "'nosuch_base', skipping. [needs.card_layout]",
            id="extends-names-no-design",
        ),
        pytest.param(
            {"footer": ["id"], "side": {"elements": ["id"]}},
            "WARNING: needs_card_layouts['skipped']: a card with a header, a side "
            "region and a footer is not expressible by the needs_layouts grids, "
            "skipping. [needs.card_layout]",
            id="grids-cannot-express",
        ),
    ],
)
def test_a_need_naming_a_skipped_card_is_a_warning(
    make_app: Any,
    sphinx_test_tempdir: Path,
    card: dict[str, Any],
    card_warning: str,
) -> None:
    """The card is reported where it is compiled, and each need naming it where the
    need is; the warning says why the name does not resolve."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        f"needs_card_layouts = {{'skipped': {card!r}}}\n",
        {"index.rst": INDEX.format(layout="skipped")},
    )
    assert warnings == [
        card_warning,
        _unknown(
            "skipped",
            "clean",
            why=" (its needs_card_layouts specification was skipped)",
        ),
    ]
    assert "needs_layout_clean " in _table_classes(app, "REQ_01")


def test_a_needextract_naming_an_unknown_layout_is_a_warning(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """A view's ``:layout:`` that does not resolve is the same warning, at the need."""
    index = INDEX.format(layout="clean") + (
        "\n.. needextract:: REQ_01\n   :layout: nosuch\n"
    )
    _, warnings = _build(make_app, sphinx_test_tempdir, "", {"index.rst": index})
    assert warnings == [_unknown("nosuch", "clean")]


# -- an error inside a layout's own lines still ends the build ----------------------


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        pytest.param(
            {"grid": "simple", "layout": {"head": ["<<nosuch()>>"]}},
            "Used function nosuch unknown",
            id="unknown-function",
        ),
        pytest.param(
            {"grid": "nosuch_grid", "layout": {}},
            "Unknown layout-grid: nosuch_grid",
            id="unknown-grid",
        ),
    ],
)
def test_an_error_inside_a_layout_still_ends_the_build(
    make_app: Any, sphinx_test_tempdir: Path, layout: dict[str, Any], message: str
) -> None:
    """Only a layout NAME that does not resolve became a warning."""
    with pytest.raises(SphinxNeedLayoutException, match=message):
        _build(
            make_app,
            sphinx_test_tempdir,
            f"needs_layouts = {{'broken': {layout!r}}}\n",
            {"index.rst": INDEX.format(layout="broken")},
        )


# -- R2: needs_default_layout -------------------------------------------------------


@pytest.mark.parametrize(
    ("conf", "warning"),
    [
        pytest.param(
            "needs_default_layout = ''\n",
            "WARNING: needs_default_layout is empty; the layout 'clean' is used "
            "instead. [needs.config]",
            id="empty",
        ),
        pytest.param(
            "needs_default_layout = 'nosuch'\n",
            "WARNING: needs_default_layout names the layout 'nosuch', which is not "
            "defined; the layout 'clean' is used instead. [needs.config]",
            id="unknown",
        ),
        pytest.param(
            "needs_default_layout = 'skipped'\n"
            "needs_card_layouts = {'skipped': {'extends': 'nosuch_base'}}\n",
            "WARNING: needs_default_layout names the layout 'skipped', which is not "
            "defined (its needs_card_layouts specification was skipped); the layout "
            "'clean' is used instead. [needs.config]",
            id="skipped-card",
        ),
    ],
)
def test_an_unresolvable_default_layout_is_one_configuration_warning(
    make_app: Any, sphinx_test_tempdir: Path, conf: str, warning: str
) -> None:
    """One warning for the project, none per need, and every need is drawn ``clean``."""
    # two needs naming no layout: a warning per need would be two
    index = INDEX.format(layout="complete") + (
        "\n.. req:: Asks for nothing either\n   :id: REQ_03\n"
    )
    app, warnings = _build(make_app, sphinx_test_tempdir, conf, {"index.rst": index})
    assert [w for w in warnings if "[needs.card_layout]" not in w] == [warning]
    assert "needs_layout_complete " in _table_classes(app, "REQ_01")
    assert "needs_layout_clean " in _table_classes(app, "REQ_02")
    assert "needs_layout_clean " in _table_classes(app, "REQ_03")


def test_a_need_naming_an_unknown_layout_under_an_unresolvable_default(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """Neither name resolves: the project is told once, the need once, and ``clean``
    draws it."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        "needs_default_layout = 'nosuch_default'\n",
        {"index.rst": INDEX.format(layout="nosuch")},
    )
    assert warnings == [
        "WARNING: needs_default_layout names the layout 'nosuch_default', which is "
        "not defined; the layout 'clean' is used instead. [needs.config]",
        _unknown("nosuch", "clean"),
    ]
    assert "needs_layout_clean " in _table_classes(app, "REQ_01")


#: an old-style extension writes a layout into needs_layouts after every
#: ``config-inited`` handler, and the project names it as its default
LATE_LAYOUT = """
needs_default_layout = 'late'

def _late(app):
    app.config.needs_layouts = {
        **app.config.needs_layouts,
        'late': {'grid': 'simple', 'layout': {'head': ['LATE <<meta_id()>>']}},
    }

def setup(app):
    app.connect('builder-inited', _late)
"""


def test_a_default_layout_added_after_the_configuration_is_read_resolves(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The default is checked once every layout is known, before any document is
    read: a layout an extension adds when the builder starts is not reported."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        LATE_LAYOUT,
        {"index.rst": INDEX.format(layout="clean")},
    )
    assert warnings == []
    assert "needs_layout_late " in _table_classes(app, "REQ_02")
