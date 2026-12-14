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
        # every class carrying a refusal refuses first: none that the hidden import
        # would take for generative runs code of its own before it
        carrying = {
            name
            for name, cls in registered.items()
            if callable(getattr(cls, "_sphinx_needs_imported_content_refusal", None))
        }
    finally:
        app.cleanup()
    assert carrying == marked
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


# ------------------------------------------------------------------------------------
# nothing is recorded: what the parsers themselves note (an equation's label, a
# glossary term, a target, a footnote) is the detached document's alone

RECORDS_NOTHING_CONF = """\
myst_enable_extensions = ["dollarmath", "amsmath", "deflist", "attrs_block", "colon_fence"]
"""

RICH_RST = """\
.. spec:: A kept child
   :id: P_KID

A target_, a reference to a label :ref:`rst-label`, a footnote [#f]_ and a
citation [CIT]_, a substitution |sub|, :math:`a^2` and :index:`an entry`.

.. _rst-label:

.. _target: https://example.com

.. [#f] A footnote.

.. [CIT] A citation.

.. |sub| replace:: substituted

.. math::
   :label: eq-one

   E = mc^2

.. glossary::

   hidden-term
      A term.

.. index:: single: hidden entry

.. py:function:: hidden_function()
"""

RICH_MYST = """\
```{spec} A kept child
:id: P_KID
```

(md-label)=
A paragraph with a footnote[^f] and {index}`an entry`.

[^f]: A footnote.

$$
E = mc^2
$$ (eq-one)

\\begin{equation}
a = b
\\label{eq-ams}
\\end{equation}

{.glossary}
hidden-term
: A term.

:::{note}
A colon fence.
:::
"""

#: the page's own equation, whose label the hidden text repeats
PAGE_EQUATION = {
    "rst": "\n\n.. math::\n   :label: eq-one\n\n   y = x\n",
    "myst": "\n\n$$\ny = x\n$$ (eq-one)\n",
}


def records_nothing_file(content: str, doctype: str, *, hidden: bool) -> str:
    kid = {"type": "spec", "content": "A kept child.", "doctype": doctype}
    host = {"content": content, "doctype": doctype, "hide": hidden}
    return inline_file({"P_HOST": host, "P_KID": {**kid, "parent_needs": ["P_HOST"]}})


def plain(value: Any) -> Any:
    """``value`` as comparable data: an object of a domain's own class (the C and C++
    domains' symbol trees) by its type's name."""
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(map(repr, map(plain, value)))
    if value is None or isinstance(value, (str, int, float)):
        return value
    return type(value).__name__


def recorded(app: SphinxTestApp) -> dict[str, Any]:
    """What a build records apart from its needs: every domain's data, the documents'
    metadata, titles and dependencies, and every warning."""
    env = app.env
    srcdir = Path(app.srcdir)
    return {
        "domaindata": plain(
            {name: data for name, data in env.domaindata.items() if name != "need"}
        ),
        "metadata": plain(dict(env.metadata)),
        "titles": {doc: title.astext() for doc, title in env.titles.items()},
        "dependencies": {
            doc: sorted(str(Path(dep).relative_to(srcdir)) for dep in deps)
            for doc, deps in env.dependencies.items()
        },
        "warnings": build_warnings(app),
    }


@pytest.mark.parametrize("hide", ["option", "record"])
@pytest.mark.parametrize(
    ("page_file", "markup", "options"),
    [
        pytest.param("index.rst", "rst", [], id="rst"),
        pytest.param("index.md", "myst", [], id="myst"),
        pytest.param(
            "index.rst", "myst", [":parse_by_doctype: true"], id="myst-by-doctype"
        ),
    ],
)
def test_a_look_through_records_nothing(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    page_file: str,
    markup: str,
    options: list[str],
    hide: str,
):
    """A hidden need's text full of what the parsers note themselves -- a labelled
    equation (repeating a label of the page), a glossary term, a target, a label, a
    footnote, a citation, a substitution, an index entry, a domain object -- leaves
    every domain's data, the metadata and the warnings exactly as a hidden need with
    no text does: it is looked through, and nothing of it is kept."""
    rich, doctype = (RICH_RST, ".rst") if markup == "rst" else (RICH_MYST, ".md")
    page_markup = "rst" if page_file.endswith(".rst") else "myst"
    hide_option = [":hide:"] if hide == "option" else []

    def build_with(content: str, name: str) -> dict[str, Any]:
        params = project(
            needimport(page_file, [*options, *hide_option])
            + PAGE_EQUATION[page_markup],
            page=page_file,
            text=records_nothing_file(content, doctype, hidden=hide == "record"),
            conf=RECORDS_NOTHING_CONF,
        )
        srcdir = tmp_path / name
        srcdir.mkdir()
        for path, text in params["files"]:
            (srcdir / path).write_text(text, encoding="utf-8")
        app = make_app("html", srcdir=srcdir, freshenv=True)
        try:
            app.build()
            assert SphinxNeedsData(app.env).get_needs_view()["P_HOST"]["hide"]
            return recorded(app)
        finally:
            app.cleanup()

    assert build_with(rich, "rich") == build_with("No text to look through.", "plain")


# ------------------------------------------------------------------------------------
# a subclass of a generative directive that replaces its run


OVERRIDE_CONF = """
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

def setup(app):
    from override import OverrideSpec
    app.add_directive("override-spec", OverrideSpec)
"""

OVERRIDE_MODULE = '''
from pathlib import Path

from docutils import nodes

from sphinx_needs.directives.need import NeedDirective


class OverrideSpec(NeedDirective):
    """Replaces the need directive's run, never calling it."""

    def run(self):
        Path(self.env.srcdir, "override-ran").write_text("ran")
        return [nodes.paragraph(text="overridden")]
'''


def test_a_subclass_replacing_run_is_refused_first(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A subclass of a generative directive is generative: its own ``run``, which
    replaces the base's without calling it, is refused first in imported content, drawn
    or hidden, so it never runs there, and both imports report it."""

    def build_once(*hide: str) -> tuple[list[str], bool]:
        params = project(
            needimport("index.rst", list(hide)),
            text=inline_file(
                {
                    "P_OV": {
                        "content": ".. override-spec:: Lost\n   :id: NOREC_OV",
                        "doctype": ".rst",
                    }
                }
            ),
            conf=OVERRIDE_CONF,
            files=[(Path("override.py"), OVERRIDE_MODULE)],
        )
        srcdir = tmp_path / ("hidden" if hide else "visible")
        found = build(make_app, srcdir, params)[0]
        return found, (srcdir / "override-ran").exists()

    visible = build_once()
    assert visible == (
        [
            "<srcdir>/index.rst:4: WARNING: "
            + not_created("NOREC_OV", "override-spec", "P_OV")
            + " [needs.import_nested]"
        ],
        False,
    )
    assert build_once(":hide:") == visible


def test_a_run_assigned_after_the_class_is_not_generative():
    """A ``run`` set on a subclass after it is made never passed the decorator: the
    class does not refuse first, so it is not generative, and a hidden import does not
    run it."""
    from sphinx_needs.directives.need import NeedDirective

    class Assigned(NeedDirective):
        pass

    def run(self: Any) -> list[Any]:
        return []

    Assigned.run = run  # ty: ignore[invalid-assignment]
    assert not is_generative(Assigned)
    assert is_generative(NeedDirective)


SUBCLASS_MODULE = """
from sphinx_needs.api import generative_directive
from sphinx_needs.directives.need import NeedDirective


class SubSpec(NeedDirective):
    pass


@generative_directive
class DecoratedSpec(NeedDirective):
    pass
"""

SUBCLASS_CONF = """
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

def setup(app):
    from subclass import DecoratedSpec, SubSpec
    app.add_directive("sub-spec", SubSpec)
    app.add_directive("decorated-spec", DecoratedSpec)
"""


@pytest.mark.parametrize("hide", ["", ":hide:"])
@pytest.mark.parametrize(
    ("directive", "expected"),
    [
        pytest.param(
            "sub-spec",
            [not_created("C_NOREC", "sub-spec", "P_SUB")],
            id="undecorated",
        ),
        pytest.param(
            "decorated-spec",
            [
                "Directive 'decorated-spec' in the content of imported need 'P_SUB' "
                "was not run: a generative directive is never run in imported content"
            ]
            * 3,
            id="decorated",
        ),
    ],
)
def test_a_need_directive_subclass_needs_no_decorator(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    hide: str,
    directive: str,
    expected: list[str],
):
    """A subclass of the need directive is generative without
    :func:`~sphinx_needs.api.generative_directive`, and refused as a need directive is:
    a nested need whose ``:id:`` is a record of the file is silent, as is one without
    ``:id:``, and one whose ``:id:`` is no record of the file is reported by its id.
    Decorated, the generic refusal comes first: all three are reported, by the
    directive's name, not the nested need's (#2680)."""
    params = project(
        needimport("index.rst", [hide] if hide else []),
        text=inline_file(
            {
                "P_SUB": {
                    "content": f".. {directive}:: Child\n   :id: C_REC\n\n"
                    f".. {directive}:: Lost\n   :id: C_NOREC\n\n"
                    f".. {directive}:: Anonymous",
                    "doctype": ".rst",
                },
                "C_REC": {"parent_needs": ["P_SUB"]},
            }
        ),
        conf=SUBCLASS_CONF,
        files=[(Path("subclass.py"), SUBCLASS_MODULE)],
    )
    found, stored = build(make_app, tmp_path / "project", params)
    assert found == [
        f"<srcdir>/index.rst:4: WARNING: {finding} [needs.import_nested]"
        for finding in expected
    ]
    assert sorted(stored["needs"]) == ["C_REC", "P_SUB"]


# ------------------------------------------------------------------------------------
# a record's lines, split as the visible import splits them


@pytest.mark.parametrize(
    "separator",
    [
        pytest.param("\n", id="LF"),
        pytest.param("\r", id="CR"),
        pytest.param("\x0c", id="FF"),
        pytest.param("\u2028", id="LS"),
    ],
)
def test_the_lines_are_split_as_the_visible_import_splits_them(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, separator: str
):
    """The page's parser reads a record's content in the lines ``str.splitlines``
    gives, so a need directive after any line break it knows is reported by a visible
    import, and by a hidden one."""
    s = separator
    content = f"Intro.{s}{s}.. spec:: Lost{s}   :id: LOST_SEP"

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport("index.rst", list(hide)),
            text=inline_file({"P_SEP": {"content": content, "doctype": ".rst"}}),
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    visible = findings()
    assert visible == [
        "<srcdir>/index.rst:4: WARNING: "
        + not_created("LOST_SEP", "spec", "P_SEP")
        + " [needs.import_nested]"
    ]
    assert findings(":hide:") == visible


MIXIN_MODULE = '''
from pathlib import Path

from sphinx_needs.directives.need import NeedDirective


class RunMixin:
    """A run of its own, before the need directive's."""

    def run(self):
        Path(self.env.srcdir, "mixin-ran").write_text("ran")
        return super().run()


class MixSpec(RunMixin, NeedDirective):
    pass
'''

MIXIN_CONF = """
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

def setup(app):
    from mixin import MixSpec
    app.add_directive("mix-spec", MixSpec)
"""


def test_a_run_from_a_mixin_is_refused_first(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A subclass of a generative directive whose ``run`` comes from a mixin before the
    base is generative too: the ``run`` it resolves to is refused first, drawn or
    hidden, so the mixin's code never runs in imported content, and both imports
    report it."""

    def build_once(*hide: str) -> tuple[list[str], bool]:
        params = project(
            needimport("index.rst", list(hide)),
            text=inline_file(
                {
                    "P_MIX": {
                        "content": ".. mix-spec:: Lost\n   :id: NOREC_MIX",
                        "doctype": ".rst",
                    }
                }
            ),
            conf=MIXIN_CONF,
            files=[(Path("mixin.py"), MIXIN_MODULE)],
        )
        srcdir = tmp_path / ("hidden" if hide else "visible")
        found = build(make_app, srcdir, params)[0]
        return found, (srcdir / "mixin-ran").exists()

    visible = build_once()
    assert visible == (
        [
            "<srcdir>/index.rst:4: WARNING: "
            + not_created("NOREC_MIX", "mix-spec", "P_MIX")
            + " [needs.import_nested]"
        ],
        False,
    )
    assert build_once(":hide:") == visible


ASSIGNED_MODULE = """
from sphinx_needs.directives.need import NeedDirective


class AssignSpec(NeedDirective):
    pass


def run(self):
    return NeedDirective.run(self)


AssignSpec.run = run
"""

ASSIGNED_CONF = MIXIN_CONF.replace(
    "from mixin import MixSpec", "from assigned import AssignSpec"
).replace(
    'app.add_directive("mix-spec", MixSpec)',
    'app.add_directive("assign-spec", AssignSpec)',
)


def test_a_run_assigned_after_the_class_is_not_supported(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The documented limit: a ``run`` set on a subclass after the class is made never
    passed the decorator, so the class is not generative to a hidden import, which runs
    nothing of it and reports nothing; a visible import reaches the base's refusal
    through it. (Define ``run`` in the class body, or mark it with
    ``calls_generative_run`` there.)"""

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport("index.rst", list(hide)),
            text=inline_file(
                {
                    "P_ASSIGN": {
                        "content": ".. assign-spec:: Lost\n   :id: NOREC_ASSIGN",
                        "doctype": ".rst",
                    }
                }
            ),
            conf=ASSIGNED_CONF,
            files=[(Path("assigned.py"), ASSIGNED_MODULE)],
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    assert findings() == [
        "<srcdir>/index.rst:4: WARNING: "
        + not_created("NOREC_ASSIGN", "assign-spec", "P_ASSIGN")
        + " [needs.import_nested]"
    ]
    assert findings(":hide:") == []


SUBSTITUTION_CONF = """\
myst_enable_extensions = ["substitution"]
myst_substitutions = {"gen": "```{spec} Lost\\n:id: NOREC_SUB\\n```"}
"""


#: the same with the project's own substitution delimiters
SUBSTITUTION_DELIMITERS_CONF = (
    SUBSTITUTION_CONF.replace("{{", "||") + 'myst_sub_delimiters = ["|", "|"]\n'
)


@pytest.mark.parametrize(
    ("conf", "content"),
    [
        pytest.param(SUBSTITUTION_CONF, "{{ gen }}", id="default"),
        pytest.param(SUBSTITUTION_DELIMITERS_CONF, "||gen||", id="configured"),
    ],
)
@pytest.mark.parametrize(
    ("page_file", "options"),
    [
        pytest.param("index.md", [], id="md-page"),
        pytest.param(
            "index.rst", [":parse_by_doctype: true"], id="rst-page-by-doctype"
        ),
    ],
)
def test_a_myst_substitution_holding_a_directive(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    page_file: str,
    options: list[str],
    conf: str,
    content: str,
):
    """A MyST block substitution whose value is a need directive is that directive
    where it stands, in a hidden need's text as in a drawn one's: a text holding no
    fence of its own is looked through too, with the project's substitution
    delimiters (``myst_sub_delimiters``)."""

    def findings(*hide: str) -> list[str]:
        params = project(
            needimport(page_file, [*options, *hide]),
            page=page_file,
            text=inline_file({"P_SUB": {"content": content, "doctype": ".md"}}),
            conf=conf,
        )
        return build(make_app, tmp_path / ("hidden" if hide else "visible"), params)[0]

    where = "index.md:3" if page_file.endswith(".md") else "index.rst:4"
    visible = findings()
    assert visible == [
        f"<srcdir>/{where}: WARNING: "
        + not_created("NOREC_SUB", "spec", "P_SUB")
        + " [needs.import_nested]"
    ]
    assert findings(":hide:") == visible
