"""A hidden imported need's content reports what the visible import reports (#2658).

A ``needimport`` with ``:hide:``, or a record that is hidden itself (``"hide": true``),
makes needs that are not drawn, so their content is never parsed. A need directive written
there whose ``:id:`` is no record of the file is lost all the same, and the visible import
reports it (``needs.import_nested``, :mod:`tests.test_needimport_nested`). Each row here
builds the same import twice, without and with ``:hide:``, and holds the two equal: the
same findings of the generative directives, in the same order, at the same locations.

Only those findings are compared: a hidden need's content is looked through for the
generative directives, not parsed, so docutils' complaints about its markup (or a MyST
warning) are a visible import's alone, before and after.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from docutils.parsers.rst import directives
from sphinx.testing.util import SphinxTestApp

import sphinx_needs
from sphinx_needs._imported_content import is_generative
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit import build_warnings
from tests.test_needimport_nested import (
    FIXTURES,
    PAGES,
    PARENT_IDS,
    TEMPLATE,
    inline_file,
    needimport,
    not_created,
    project,
    read,
)

#: the findings of the generative directives in imported content: the subtype a refused
#: directive is reported under, and a nested ``needimport``'s own refusal
SET_CODES = ("[needs.import_nested]", "[needs.needimport]")


def set_findings(app: SphinxTestApp) -> list[str]:
    """The build's findings of the generative directives, located, in order."""
    return [w for w in build_warnings(app) if w.endswith(SET_CODES)]


def build(
    make_app: Callable[..., SphinxTestApp], srcdir: Path, params: dict[str, Any]
) -> tuple[list[str], dict[str, Any]]:
    """Build the ``project(...)`` parameters ``params`` in ``srcdir``: the findings of
    the generative directives, and what each need stores (by id)."""
    srcdir.mkdir()
    for path, text in params["files"]:
        (srcdir / path).parent.mkdir(parents=True, exist_ok=True)
        (srcdir / path).write_text(text, encoding="utf-8")
    app = make_app(params["buildername"], srcdir=srcdir, freshenv=True)
    try:
        app.build()
        needs = {
            key: dict(need)
            for key, need in SphinxNeedsData(app.env).get_needs_view().items()
        }
        stored = {
            "needs": needs,
            "extends": dict(SphinxNeedsData(app.env).get_or_create_extends()),
            "dependencies": {
                doc: sorted(str(dep) for dep in deps)
                for doc, deps in app.env.dependencies.items()
            },
        }
        return set_findings(app), stored
    finally:
        app.cleanup()


def without(name: str, *keys: str) -> str:
    """The fixture file ``name`` with the records ``keys`` deleted."""
    data = json.loads(read(name))
    for key in keys:
        del data["versions"]["1.0"]["needs"][key]
    return json.dumps(data)


# ------------------------------------------------------------------------------------
# the equation: every file of the fixture directory, every page, every option

#: the fixture directory's needs.json files, each compared as it is
COVERED = ("needs.json", "needs_extended.json", "needs_child_removed.json")

FILES = {
    **{name: read(name) for name in COVERED},
    # the only nested child in MyST content (M5's records are ``.md``)
    "needs.json-M5_B_CHILD1": without("needs.json", "M5_B_CHILD1"),
    # a child and the grandchild written inside it: the child is reported, the
    # grandchild is lost with it
    "needs.json-S3_B_CHILD-S3_C_GRANDCHILD": without(
        "needs.json", "S3_B_CHILD", "S3_C_GRANDCHILD"
    ),
    # the grandchild alone, judged in its parent's (a child's) record content
    "needs.json-S3_C_GRANDCHILD": without("needs.json", "S3_C_GRANDCHILD"),
}

OPTIONS = {
    "none": ((), ""),
    "ids": ((f":ids: {PARENT_IDS}",), ""),
    "filter": ((':filter: type == "req"',), ""),
    "id_prefix": ((":id_prefix: X_",), ""),
    "namespace": ((":namespace: SUP",), "needs_namespaced_ids = True\n"),
}

#: the pages that read reStructuredText content (no ``doctype``, or ``.rst``) as such,
#: and those that read MyST content (M5's) as such
RST_READ = frozenset({"rst-page", "rst-page-by-doctype", "md-page-by-doctype"})
MD_READ = frozenset({"rst-page-by-doctype", "md-page", "md-page-by-doctype"})

#: where the visible import reports a need lost: the file, the pages that read the
#: lost directive's markup, and the options that select the record it is written in
LOST: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "needs_child_removed.json": (RST_READ, frozenset(OPTIONS)),
    "needs.json-M5_B_CHILD1": (MD_READ, frozenset(OPTIONS)),
    "needs.json-S3_B_CHILD-S3_C_GRANDCHILD": (RST_READ, frozenset(OPTIONS)),
    # ``S3_B_CHILD`` is a spec: neither the parents' ids nor the req filter select it
    "needs.json-S3_C_GRANDCHILD": (
        RST_READ,
        frozenset({"none", "id_prefix", "namespace"}),
    ),
}


def test_every_fixture_file_is_covered():
    """The fixture directory holds exactly the files the equation covers (and the
    writing project): a needs.json added there cannot be left out of it."""
    assert {path.name for path in FIXTURES.iterdir()} == {
        *COVERED,
        "README.md",
        "writer",
    }
    assert set(COVERED) <= set(FILES)


@pytest.mark.parametrize("option", OPTIONS)
@pytest.mark.parametrize("markup", PAGES)
@pytest.mark.parametrize("file", FILES)
def test_a_hidden_import_reports_what_the_visible_one_does(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    file: str,
    markup: str,
    option: str,
):
    """The same import, without and with ``:hide:``: the same findings, located at the
    ``needimport``, in the same order. Where the file loses a need the visible import
    reports it, so neither side is empty there (the equation is not ``0 == 0``)."""
    page_file, page_options = PAGES[markup]
    options, conf = OPTIONS[option]

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport(page_file, [*page_options, *options, *hide]),
            page=page_file,
            text=FILES[file],
            conf=conf,
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    visible = findings()
    pages, selected = LOST.get(file, (frozenset(), frozenset()))
    assert bool(visible) == (markup in pages and option in selected), visible
    assert findings(":hide:") == visible


# ------------------------------------------------------------------------------------
# the text a template renders, hidden, and under ``needs_hidden_needs = "collapsed"``


@pytest.mark.parametrize("hidden_needs", ["", "collapsed"])
@pytest.mark.parametrize("option", ["pre_template", "template", "post_template"])
def test_the_text_a_template_renders_for_a_hidden_need(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    option: str,
    hidden_needs: str,
):
    """The text a ``template``, ``pre_template`` or ``post_template`` renders for a
    hidden imported need gives the visible import's finding: hidden (its need is not
    read), and under ``needs_hidden_needs = "collapsed"`` (which reads its content but
    never its pre and post templates' text)."""
    conf = f"needs_hidden_needs = {hidden_needs!r}\n" if hidden_needs else ""

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport("index.rst", [":ids: T0_TARGET", f":{option}: nest", *hide]),
            files=[TEMPLATE],
            conf=conf,
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    visible = findings()
    assert visible == [
        "<srcdir>/index.rst:4: WARNING: "
        + not_created("TPL_T0_TARGET", "spec", "T0_TARGET")
        + " [needs.import_nested]"
    ]
    assert findings(":hide:") == visible


# ------------------------------------------------------------------------------------
# a record that is hidden itself


def one_record(content: str, doctype: str, *, hide: bool) -> str:
    return inline_file(
        {"P_HID": {"content": content, "doctype": doctype, "hide": hide}}
    )


@pytest.mark.parametrize(
    ("page_file", "content", "doctype"),
    [
        pytest.param("index.rst", ".. spec:: Lost\n   :id: NOREC", ".rst", id="rst"),
        pytest.param("index.md", "```{spec} Lost\n:id: NOREC\n```", ".md", id="myst"),
    ],
)
def test_a_record_hidden_itself(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    page_file: str,
    content: str,
    doctype: str,
):
    """A record whose own ``hide`` is true, imported WITHOUT ``:hide:``, makes a hidden
    need: its content gives the finding the same record not hidden gives."""
    where = (
        "<srcdir>/index.rst:4" if page_file.endswith(".rst") else "<srcdir>/index.md:3"
    )

    def findings(*, hide: bool) -> list[str]:
        params = project(
            needimport(page_file),
            page=page_file,
            text=one_record(content, doctype, hide=hide),
        )
        found, stored = build(make_app, tmp_path / str(hide), params)
        assert stored["needs"]["P_HID"]["hide"] is hide
        return found

    shown = findings(hide=False)
    assert shown == [
        f"{where}: WARNING: "
        + not_created("NOREC", "spec", "P_HID")
        + " [needs.import_nested]"
    ]
    assert findings(hide=True) == shown


# ------------------------------------------------------------------------------------
# nothing but a finding: no other directive or role in hidden content does anything

SIDE_EFFECTS = inline_file(
    {
        "P_EXT": {"content": "A need others extend.", "doctype": ".rst"},
        "P_HOST": {
            "content": (
                ".. needextend:: P_EXT\n   :status: extended\n\n"
                ".. include:: inc.rst\n\n"
                "A part :np:`(1) the part`, a label :ref:`P_EXT` and a target_.\n\n"
                ".. _target: https://example.com\n\n"
                ".. |sub| replace:: substituted\n"
            ),
            "doctype": ".rst",
        },
    }
)
INCLUDED = (Path("inc.rst"), ".. needextend:: P_EXT\n   :tags: included\n")


def test_nothing_in_hidden_content_runs(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A ``needextend``, an ``include``, a role, a target and a substitution in hidden
    content change nothing stored: no extend is recorded, no need is extended, the
    included file is no dependency, and no part is made. There is no finding."""
    params = project(
        needimport("index.rst", [":hide:"]),
        text=SIDE_EFFECTS,
        files=[INCLUDED],
        conf='exclude_patterns = ["inc.rst"]\n',
    )
    found, stored = build(make_app, tmp_path / "src", params)
    assert found == []
    assert stored["extends"] == {}
    assert {key: need["status"] for key, need in stored["needs"].items()} == {
        "P_EXT": None,
        "P_HOST": None,
    }
    assert stored["needs"]["P_EXT"]["tags"] == []
    assert stored["needs"]["P_HOST"]["parts"] == {}
    assert all(
        "inc.rst" not in dep for deps in stored["dependencies"].values() for dep in deps
    )


# ------------------------------------------------------------------------------------
# the bound: what stands inside another directive's body, or in an included file

BOUND = {
    "rst": inline_file(
        {
            "P_NOTE": {
                "content": ".. note::\n\n   .. spec:: In a note\n      :id: NOREC_NOTE",
                "doctype": ".rst",
            },
            "P_ONLY": {
                "content": (
                    ".. only:: nonexistent_tag\n\n"
                    "   .. spec:: In only\n      :id: NOREC_ONLY"
                ),
                "doctype": ".rst",
            },
            "P_INC": {"content": ".. include:: inc.rst", "doctype": ".rst"},
        }
    ),
    "myst": inline_file(
        {
            "P_NOTE": {
                "content": "````{note}\n```{spec} In a note\n:id: NOREC_NOTE\n```\n````",
                "doctype": ".md",
            },
            "P_ONLY": {
                "content": (
                    "````{only} nonexistent_tag\n"
                    "```{spec} In only\n:id: NOREC_ONLY\n```\n````"
                ),
                "doctype": ".md",
            },
            "P_INC": {"content": "```{include} inc.md\n```", "doctype": ".md"},
        }
    ),
}
INCLUDED_SPEC = {
    "rst": (Path("inc.rst"), ".. spec:: Included\n   :id: NOREC_INC\n"),
    "myst": (Path("inc.md"), "```{spec} Included\n:id: NOREC_INC\n```\n"),
}


@pytest.mark.parametrize(
    ("page_file", "markup"), [("index.rst", "rst"), ("index.md", "myst")]
)
def test_a_directive_inside_another_or_included_is_not_judged_hidden(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, page_file: str, markup: str
):
    """The bound of a hidden import: a need directive inside the body of another
    directive (``note``, ``only``), or in a file the content includes, is reported by a
    visible import, which runs those directives, and not by a hidden one, which runs
    none of them."""
    where = "<srcdir>/index.rst:4" if markup == "rst" else "<srcdir>/index.md:3"

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport(page_file, list(hide)),
            page=page_file,
            text=BOUND[markup],
            files=[INCLUDED_SPEC[markup]],
            conf='exclude_patterns = ["inc.*"]\n',
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    assert findings() == [
        f"{where}: WARNING: "
        + not_created(need_id, "spec", parent)
        + " [needs.import_nested]"
        for need_id, parent in (
            ("NOREC_NOTE", "P_NOTE"),
            ("NOREC_ONLY", "P_ONLY"),
            ("NOREC_INC", "P_INC"),
        )
    ]
    assert findings(":hide:") == []


EVAL_RST = inline_file(
    {
        "P_EVAL": {
            "content": "```{eval-rst}\n.. spec:: In eval-rst\n   :id: NOREC_EVAL\n```",
            "doctype": ".md",
        }
    }
)


def test_myst_eval_rst_is_read_hidden_too(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """MyST's ``{eval-rst}`` is no directive that runs: myst-parser reads its body as
    reStructuredText where it stands, so a need directive there is judged hidden as it
    is visible."""

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport("index.md", list(hide)), page="index.md", text=EVAL_RST
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    visible = findings()
    assert visible == [
        "<srcdir>/index.md:3: WARNING: "
        + not_created("NOREC_EVAL", "spec", "P_EVAL")
        + " [needs.import_nested]"
    ]
    assert findings(":hide:") == visible


# ------------------------------------------------------------------------------------
# one set: the directives a visible import refuses are those a hidden one looks for

ONE_SET_CONF = """\
extensions = ["sphinx_needs", "myst_parser"]
needs_types = [
    {"directive": "req", "title": "Requirement", "prefix": "R_"},
    {"directive": "story", "title": "Story", "prefix": "US_"},
]
"""


def test_the_generative_directives_are_one_set(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """Every directive of a build is marked generative exactly when it is one of the
    set: each need type's, bare and ``need:``-qualified, ``list2need``, ``needimport``
    and ``needreport``. The mark is what a hidden import looks for, and the decorator
    that makes it is what refuses the directive in a visible import's content, so a
    directive cannot join one of the two alone."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(ONE_SET_CONF, encoding="utf-8")
    (srcdir / "index.rst").write_text("Page\n====\n", encoding="utf-8")
    app = make_app("html", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        registered: dict[str, Any] = {
            name: cls
            for name, cls in directives._directives.items()  # ty: ignore[unresolved-attribute]
            if isinstance(cls, type)
        }
        for domain in app.env.domains.values():
            for name in [
                *domain.directives,
                *(("req", "story") if domain.name == "need" else ()),
            ]:
                registered[f"{domain.name}:{name}"] = domain.directive(name)
        marked = {name for name, cls in registered.items() if is_generative(cls)}
    finally:
        app.cleanup()
    assert marked == {
        "req",
        "story",
        "need:req",
        "need:story",
        "list2need",
        "needimport",
        "needreport",
    }


def test_only_the_mark_refuses():
    """No module of sphinx-needs asks whether a directive is in imported content but the
    one whose decorator marks the class it refuses: a directive refused in a visible
    import's content is one a hidden import looks for."""
    package = Path(sphinx_needs.__file__).parent
    asking = sorted(
        str(path.relative_to(package))
        for path in package.rglob("*.py")
        if re.search(r"\bin_imported_content\(", path.read_text("utf-8"))
    )
    assert asking == ["_imported_content.py"]
