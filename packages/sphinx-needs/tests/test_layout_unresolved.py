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
    """The default is checked once every layout is known: a layout an extension adds
    when the builder starts is not reported."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        LATE_LAYOUT,
        {"index.rst": INDEX.format(layout="clean")},
    )
    assert warnings == []
    assert "needs_layout_late " in _table_classes(app, "REQ_02")


#: ``add_need_layout`` may be called "at a priority above 12, or later": here from an
#: ``env-before-read-docs`` handler, which the project connects after sphinx-needs'
LATER_LAYOUT = """
needs_default_layout = 'later'

def _later(app, env, docnames):
    from sphinx_needs.api import add_need_layout

    add_need_layout(
        app, 'later', {'grid': 'simple', 'layout': {'head': ['LATER <<meta_id()>>']}}
    )

def setup(app):
    app.connect('env-before-read-docs', _later)
"""


def test_a_default_layout_added_before_the_documents_are_read_resolves(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """A layout added as the documents are about to be read is known when the default
    is checked: no warning, and the needs are drawn with it."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        LATER_LAYOUT,
        {"index.rst": INDEX.format(layout="clean")},
    )
    assert warnings == []
    assert "needs_layout_later " in _table_classes(app, "REQ_02")
    assert "LATER" in Path(app.outdir, "index.html").read_text(encoding="utf-8")


# -- once per need, on every build ----------------------------------------------------


def _rebuild(
    make_app: Any, srcdir: Path, *, warningiserror: bool = False
) -> tuple[list[str], int]:
    """Build ``srcdir`` again, reading nothing: the warnings, and the status a
    ``sphinx-build`` would exit with."""
    app = make_app(
        srcdir=srcdir, buildername="html", freshenv=False, warningiserror=warningiserror
    )
    try:
        app.build()
    except Exception as exc:  # Sphinx 7 raises on the first warning under -W
        from sphinx.errors import SphinxWarning

        assert isinstance(exc, SphinxWarning)
        return [str(exc)], 1
    finally:
        app.cleanup()
    assert "0 source files that are out of date" in app._status.getvalue()
    return build_warnings(app), app.statuscode


def test_a_need_drawn_twice_is_reported_once(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The need's own name is the need's fact: drawn on its page and again by a
    needextract, it is reported once, at the need."""
    index = INDEX.format(layout="nosuch") + "\n.. needextract:: REQ_01\n"
    app, warnings = _build(make_app, sphinx_test_tempdir, "", {"index.rst": index})
    assert warnings == [_unknown("nosuch", "clean")]
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    # both drawings fall back to the default, the second as silently as the first
    assert html.count('<table class="need needs_grid_simple needs_layout_clean ') == 3


def test_a_rebuild_that_reads_nothing_reports_it_again(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """The name is reported where a dead link is, so on the same builds: on every
    build, also one that reads and writes nothing, where a ``-W`` rebuild fails as the
    first build does. So is an unresolvable default. (Sphinx 7 runs no post-processing
    on such a build, and reports neither the dead link nor these.)"""
    import sphinx

    index = INDEX.format(layout="nosuch").replace(
        "   :id: REQ_02\n", "   :id: REQ_02\n   :links: NOPE\n"
    )
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        "needs_default_layout = 'nosuch_default'\n",
        {"index.rst": index},
    )
    dead_link = [w for w in warnings if w.endswith("[needs.link_outgoing]")]
    assert len(dead_link) == 1
    expected = [
        *dead_link,
        "WARNING: needs_default_layout names the layout 'nosuch_default', which is "
        "not defined; the layout 'clean' is used instead. [needs.config]",
        _unknown("nosuch", "clean"),
    ]
    assert warnings == expected
    srcdir = Path(app.srcdir)
    app.cleanup()
    reported_again = sphinx.version_info >= (8,)
    assert _rebuild(make_app, srcdir) == (expected if reported_again else [], 0)
    assert _rebuild(make_app, srcdir, warningiserror=True)[1] == int(reported_again)


@pytest.mark.parametrize("parallel", [1, 2], ids=["serial", "parallel"])
def test_each_need_is_reported_once_whatever_the_build(
    make_app: Any, sphinx_test_tempdir: Path, parallel: int
) -> None:
    """Three needs on three pages, one of them drawn again by a needextract: three
    warnings, each at its need, in a parallel build as in a serial one."""
    page = "{title}\n=====\n\n.. req:: {title}\n   :id: {id}\n   :layout: nosuch\n"
    srcdir = create_src_files_in_tmpdir(
        [
            (Path("conf.py"), "extensions = ['sphinx_needs']\n"),
            (
                Path("index.rst"),
                "Index\n=====\n\n.. toctree::\n\n   a\n   b\n   c\n",
            ),
            (Path("a.rst"), page.format(title="Pagea", id="REQ_A")),
            (
                Path("b.rst"),
                page.format(title="Pageb", id="REQ_B") + "\n.. needextract:: REQ_A\n",
            ),
            (Path("c.rst"), page.format(title="Pagec", id="REQ_C")),
        ],
        sphinx_test_tempdir,
    )
    app = make_app(srcdir=srcdir, buildername="html", parallel=parallel)
    app.build()
    assert sorted(build_warnings(app)) == [
        f"<srcdir>/{doc}.rst:4: WARNING: Need 'REQ_{doc.upper()}' names the layout "
        "'nosuch', which is not defined; it is drawn with the layout 'clean'. "
        "[needs.layout_unknown]"
        for doc in ("a", "b", "c")
    ]


def test_a_hidden_need_naming_an_unknown_layout_is_not_reported(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """A need whose resolved ``hide`` is true is not drawn: its name is not checked,
    whether it hides itself or a needextend hides it."""
    index = (
        INDEX.format(layout="nosuch").replace(
            "   :layout: nosuch\n", "   :layout: nosuch\n   :hide:\n"
        )
        + "\n.. req:: Hidden later\n   :id: REQ_03\n   :layout: nosuch\n"
        + "\n.. needextend:: REQ_03\n   :hide: true\n"
    )
    app, warnings = _build(make_app, sphinx_test_tempdir, "", {"index.rst": index})
    assert warnings == []
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert 'id="REQ_01"' not in html
    assert 'id="REQ_03"' not in html


def test_no_need_is_checked_where_no_need_is_drawn(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """``needs_include_needs = False`` draws no need, so no need's name is checked."""
    _, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        "needs_include_needs = False\n",
        {"index.rst": INDEX.format(layout="nosuch")},
    )
    assert warnings == []


#: an extension removes ``clean`` from the layouts
NO_CLEAN = """
def _drop(app):
    app.config.needs_layouts = {
        name: layout for name, layout in app.config.needs_layouts.items()
        if name != 'clean'
    }

def setup(app):
    app.connect('builder-inited', _drop)
"""


def test_the_builtin_clean_is_named_as_such_when_no_layout_clean_is_left(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """Without a layout ``clean``, the warnings say sphinx-needs' own is drawn."""
    app, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        NO_CLEAN,
        {"index.rst": INDEX.format(layout="nosuch")},
    )
    assert warnings == [
        "WARNING: needs_default_layout names the layout 'clean', which is not "
        "defined; the built-in layout 'clean' is used instead. [needs.config]",
        "<srcdir>/index.rst:4: WARNING: Need 'REQ_01' names the layout 'nosuch', "
        "which is not defined; it is drawn with the built-in layout 'clean'. "
        "[needs.layout_unknown]",
    ]
    assert "needs_layout_clean " in _table_classes(app, "REQ_01")


def test_an_external_need_naming_an_unknown_layout_is_not_reported(
    make_app: Any, sphinx_test_tempdir: Path
) -> None:
    """An external need is drawn by its own project, not here."""
    external = json.loads(json.dumps(IMPORTED))
    external["versions"]["1.0"]["needs"]["IMP_01"]["layout"] = "nosuch"
    source = {"base_url": "http://example.org", "json_path": "ext.json"}
    _, warnings = _build(
        make_app,
        sphinx_test_tempdir,
        f"needs_external_needs = [{source!r}]\n",
        {
            "index.rst": INDEX.format(layout="clean"),
            "ext.json": json.dumps(external),
        },
    )
    assert warnings == []
