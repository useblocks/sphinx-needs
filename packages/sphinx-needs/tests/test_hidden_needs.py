"""``needs_hidden_needs``: how a need with ``hide`` set is read and drawn.

Unset, a need hidden when it is created is not read (no parts, no stored node, nothing
written inside it is created) and is drawn nowhere: that is every release so far, and the
first test pins it as an equation, a snapshot of the whole project's data and warnings.
``"collapsed"`` reads such a need as a visible one is read, whichever way ``hide`` was
decided, and draws it at write time from its resolved ``hide``: a closed disclosure in an
HTML-format builder, its header line in every other one.

The projects are built inline, so each case's input sits next to what it asserts.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from syrupy.extensions.json import JSONSnapshotExtension

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit import build_warnings, create_src_files_in_tmpdir

# --- the project ------------------------------------------------------------------

EXT = '''\
"""A service returning a hidden need, and a directive creating one through the API."""

from sphinx.util.docutils import SphinxDirective

from sphinx_needs.api import NeedItemSource, create_need
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.services.base import BaseService


class HiddenService(BaseService):
    options = []

    def __init__(self, app, name, config, **kwargs):
        super().__init__()

    def request(self, options):
        return [
            {
                "id": "SVC_H",
                "title": "A hidden service need",
                "type": "req",
                "content": "Holds :np:`(sp) service part`.",
                "hide": True,
            }
        ]

    def debug(self, options):
        return {}


def _register(app, env, docnames):
    services = SphinxNeedsData(env).get_or_create_services()
    if "hidden" not in services.services:
        services.register("hidden", HiddenService)


class ApiHidden(SphinxDirective):
    def run(self):
        _, need_nodes = create_need(
            self.env.app,
            self.state,
            NeedItemSource.from_directive(self),
            "req",
            "A hidden API need",
            id="API_H",
            fields={"hide": True},
            content="Holds :np:`(ap) api part`.",
        )
        return need_nodes


def setup(app):
    app.connect("env-before-read-docs", _register)
    app.add_directive("api-hidden", ApiHidden)
    return {"parallel_read_safe": True}
'''

CONF = """\
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.modules.pop("hidden_needs_ext", None)
extensions = ["sphinx_needs", "hidden_needs_ext"]
needs_build_json = True
needs_json_exclude_fields = []
needs_id_regex = r".*"
needs_fields = {"hide": {"predicates": [("status == 'secret'", True)]}}
needs_links = {
    "mentions": {"derive": {"kind": "content_links"}},
    "relates": {},
}
"""

INDEX = """\
Hidden needs
============

.. req:: Visible target
   :id: VIS_T

   Target.

.. req:: Visible reader
   :id: VIS_RD
   :relates: [[links_from_content('HID_1')]]

   Reads the hidden need's content.

.. req:: The hidden need
   :id: HID_1
   :hide:

   Holds :np:`(p1) part one` inline and mentions :need:`VIS_T`.

   .. spec:: Nested in hidden
      :id: HID_KID

      Nested content.

   .. needimport:: imp_inner.json

   .. _hid-label:

   A labelled paragraph.

.. req:: Hidden by a predicate
   :id: PRED_1
   :status: secret

   Holds :np:`(pp) predicate part`.

.. needimport:: imp_hidden.json
   :hide:

.. needimport:: imp_record.json

.. req:: Hidden by a needextend
   :id: EXT_1

   Holds :np:`(ep) extend part`.

.. needextend:: EXT_1
   :hide: true

.. list2need::
   :types: req, spec, req

   * (L_AAA) Item A

     * (L_BBB) Item B ((hide="true"))

       * (L_CCC) Item C

.. needservice:: hidden

.. api-hidden::

.. toctree::

   other
"""

OTHER = """\
Other page
==========

References: :need:`HID_1`, :need:`HID_1.p1`, :need:`HID_KID`, :ref:`the label <hid-label>`,
:need:`IMPH_1.cp`.

List:

.. needlist::
   :filter: id in ["VIS_T", "HID_1", "EXT_1"]

Extract:

.. needextract::
   :filter: id == "HID_1"
"""


def _records(needs: dict[str, dict[str, Any]]) -> str:
    return json.dumps(
        {"current_version": "1.0", "versions": {"1.0": {"needs": needs}}}, indent=1
    )


IMP_INNER = _records(
    {
        "IMPIN_1": {
            "id": "IMPIN_1",
            "type": "req",
            "title": "Imported inside the hidden need",
            "content": "Inner imported.",
        }
    }
)
IMP_HIDDEN = _records(
    {
        "IMPH_1": {
            "id": "IMPH_1",
            "type": "req",
            "title": "Hidden import one",
            "content": "Has :np:`(cp) content part` and :need:`VIS_T`.",
            "parts": {"rp": {"id": "rp", "content": "record part"}},
        }
    }
)
IMP_RECORD = _records(
    {
        "IMPR_1": {
            "id": "IMPR_1",
            "type": "req",
            "title": "A record hidden by its own hide",
            "content": "Has :np:`(rcp) record content part`.",
            "hide": True,
        }
    }
)

COLLAPSED = 'needs_hidden_needs = "collapsed"\n'


#: references into the hidden body from the page holding it (the latex writer names a
#: ``:need:`` reference from another page by that page, wherever the need is)
SAME_PAGE_REFERENCES = """
Here: :need:`HID_1.p1`, :need:`HID_KID`, :ref:`the label <hid-label>`.
"""


def project(
    conf_extra: str = "", *, buildername: str = "html", index_extra: str = ""
) -> dict[str, Any]:
    """The ``test_app`` parameters of the shared project, ``conf_extra`` appended.

    A builder other than html gets the project without its ``needextract``: the
    extract draws the hidden need whole, with the need nested in it, and the text and
    man writers end on a table in a table, as they do for a visible need.
    """
    other = OTHER if buildername == "html" else OTHER.split("Extract:")[0]
    index = (
        INDEX.replace(".. toctree::", f"{index_extra}\n.. toctree::")
        if index_extra
        else INDEX
    )
    return {
        "buildername": buildername,
        "files": [
            (Path("conf.py"), CONF + conf_extra),
            (Path("hidden_needs_ext.py"), EXT),
            (Path("index.rst"), index),
            (Path("other.rst"), other),
            (Path("imp_inner.json"), IMP_INNER),
            (Path("imp_hidden.json"), IMP_HIDDEN),
            (Path("imp_record.json"), IMP_RECORD),
        ],
    }


def _needs(app: SphinxTestApp) -> dict[str, Any]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][""]["needs"]


def _page(app: SphinxTestApp, name: str) -> str:
    return Path(app.outdir, name).read_text(encoding="utf-8")


#: the hidden needs of the project, each with the part its content marks
HIDDEN_WITH_CONTENT_PART = {
    "HID_1": "p1",  # the option
    "PRED_1": "pp",  # a field predicate
    "IMPH_1": "cp",  # needimport :hide:
    "IMPR_1": "rcp",  # a record's own hide
    "SVC_H": "sp",  # a service record
    "API_H": "ap",  # another extension, through create_need
    "EXT_1": "ep",  # a needextend (read in full by every release)
}


# --- R2: unset is master -----------------------------------------------------------


@pytest.fixture
def snapshot_json(snapshot):
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.mark.parametrize("test_app", [project()], indirect=True)
def test_unset_keeps_every_release_s_reading(test_app: SphinxTestApp, snapshot_json):
    """The equation: unset, the project's data and its warnings are what they were
    before the setting existed (the snapshot was written by that code)."""
    test_app.build()
    assert {
        "needs": _needs(test_app),
        # Sphinx 7 names no type on its own warnings
        "warnings": [
            w if w.endswith("]") else f"{w} [ref.ref]" for w in build_warnings(test_app)
        ],
    } == snapshot_json


@pytest.mark.parametrize("test_app", [project()], indirect=True)
def test_unset_draws_no_hidden_need_and_loads_nothing_new(test_app: SphinxTestApp):
    test_app.build()
    index = _page(test_app, "index.html")
    assert "needs_hidden" not in index
    assert "<details" not in index
    for need_id in HIDDEN_WITH_CONTENT_PART:
        assert f'id="{need_id}"' not in index


# --- R1: the value ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("test_app", "value"),
    [
        (project(f"needs_hidden_needs = {value!r}\n"), value)
        # "Collapsed": the value is read as written, not folded to lower case
        for value in ("omit", "Collapsed")
    ],
    indirect=["test_app"],
    ids=["omit", "Collapsed"],
)
def test_an_unknown_value_is_reported_and_read_as_unset(
    test_app: SphinxTestApp, value: str
):
    test_app.build()
    warnings = build_warnings(test_app)
    config = [w for w in warnings if "needs_hidden_needs" in w]
    assert len(config) == 1, warnings
    assert repr(value) in config[0]
    assert "'collapsed'" in config[0]
    assert config[0].endswith("[needs.config]")
    # read as unset: the hidden need has no content part, nothing nested exists
    needs = _needs(test_app)
    assert needs["HID_1"]["parts"] == {}
    assert "HID_KID" not in needs


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (
                    Path("conf.py"),
                    'extensions = ["sphinx_needs"]\n'
                    'needs_from_toml = "ubproject.toml"\n',
                ),
                (Path("ubproject.toml"), '[needs]\nhidden_needs = "collapsed"\n'),
                (
                    Path("index.rst"),
                    "Toml\n====\n\n.. req:: Hidden\n   :id: REQ_ONE\n   :hide:\n\n"
                    "   Holds :np:`(p) a part`.\n",
                ),
            ],
        }
    ],
    indirect=True,
)
def test_the_toml_key_sets_it(test_app: SphinxTestApp):
    test_app.build()
    assert build_warnings(test_app) == []
    assert "p" in SphinxNeedsData(test_app.env).get_needs_view()["REQ_ONE"]["parts"]


# --- R3: the full read --------------------------------------------------------------


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_reads_a_hidden_need_in_full_however_hide_was_decided(
    test_app: SphinxTestApp,
):
    test_app.build()
    needs = _needs(test_app)
    data = SphinxNeedsData(test_app.env)
    for need_id, part in HIDDEN_WITH_CONTENT_PART.items():
        assert needs[need_id]["hide"] is True, need_id
        assert part in needs[need_id]["parts"], need_id
        assert data.get_need_node(need_id) is not None, need_id


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_creates_the_needs_written_inside_a_hidden_need(
    test_app: SphinxTestApp,
):
    test_app.build()
    needs = _needs(test_app)
    assert needs["HID_KID"]["parent_needs"] == ["HID_1"]
    assert needs["IMPIN_1"]["parent_needs"] == ["HID_1"]
    assert needs["HID_KID"]["hide"] is False


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_draws_from_the_resolved_hide(test_app: SphinxTestApp):
    """A need hidden by a needextend is drawn as one hidden when it is created."""
    test_app.build()
    tree = _tree(_page(test_app, "index.html"))
    for need_id in ("HID_1", "EXT_1"):
        anchor = tree.by_id(need_id)
        assert "needs_hidden" in anchor.classes, need_id


# --- R4: html ----------------------------------------------------------------------


#: the builders writing HTML, and the page each writes for ``index``
HTML_BUILDERS = {
    "html": "index.html",
    "dirhtml": "index.html",
    "singlehtml": "index.html",
    "epub": "index.xhtml",
}


@pytest.mark.parametrize(
    "test_app",
    [project(COLLAPSED, buildername=name) for name in HTML_BUILDERS],
    indirect=True,
    ids=list(HTML_BUILDERS),
)
def test_collapsed_html_is_a_closed_disclosure_with_the_anchor_outside(
    test_app: SphinxTestApp,
):
    test_app.build()
    html = _page(test_app, HTML_BUILDERS[test_app.builder.name])
    tree = _tree(html)
    for need_id in HIDDEN_WITH_CONTENT_PART:
        assert html.count(f'id="{need_id}"') == 1, need_id
        anchor = tree.by_id(need_id)
        assert "details" not in anchor.ancestor_tags(), need_id
        details = anchor.first("details")
        assert details is not None, need_id
        assert "open" not in details.attrs, need_id
        summary = details.first("summary")
        assert summary is not None, need_id
        assert need_id in summary.text(), need_id
        # the summary is the card's header: its type and its title too
        title = SphinxNeedsData(test_app.env).get_needs_view()[need_id]["title"]
        assert title in summary.text(), need_id
        assert "Requirement" in summary.text(), need_id
        # the card is inside the disclosure
        assert details.first("table") is not None, need_id
    # the targets in the body are inside the disclosure
    for target in ("HID_1.p1", "HID_KID", "hid-label", "IMPIN_1"):
        assert "details" in tree.by_id(target).ancestor_tags(), target
    # the stylesheet that draws it is on the page, and in the output
    assert "needs_hidden.css" in html
    assert Path(
        test_app.outdir, "_static", "sphinx-needs", "needs_hidden.css"
    ).is_file()


#: a title the summary, a hand-written piece of HTML, has to escape
ESCAPED_TITLE = 'A <b>bold</b> & "quoted" title'


def _escape_project() -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + COLLAPSED),
            (
                Path("index.rst"),
                "Escape\n======\n\n"
                f".. req:: {ESCAPED_TITLE}\n   :id: HID_ESC\n   :hide:\n\n   Body.\n",
            ),
        ],
    }


@pytest.mark.parametrize("test_app", [_escape_project()], indirect=True)
def test_collapsed_summary_escapes_its_texts(test_app: SphinxTestApp):
    test_app.build()
    summary = _tree(_page(test_app, "index.html")).by_id("HID_ESC").first("summary")
    assert summary is not None
    assert summary.first("b") is None
    assert ESCAPED_TITLE in summary.text()
    assert "HID_ESC" in summary.text()


def _restricted_import_project() -> dict[str, Any]:
    record = {
        "id": "IMP_RAW",
        "type": "req",
        "title": "A restricted hidden import",
        "content": "Holds :np:`(rp) a part`.\n\n.. raw:: html\n\n   <b>RAWHTML</b>\n",
    }
    return {
        "buildername": "html",
        "files": [
            (
                Path("conf.py"),
                'extensions = ["sphinx_needs"]\n'
                'needs_id_regex = r".*"\n'
                "needs_import_restrict_content = True\n" + COLLAPSED,
            ),
            (
                Path("index.rst"),
                "Restricted\n==========\n\n.. needimport:: raw.json\n   :hide:\n",
            ),
            (Path("raw.json"), _records({"IMP_RAW": record})),
        ],
    }


@pytest.mark.parametrize("test_app", [_restricted_import_project()], indirect=True)
def test_collapsed_restricts_a_hidden_import_s_content(test_app: SphinxTestApp):
    """A hidden import's content is now parsed, and parsed as any import's is."""
    test_app.build()
    assert "rp" in SphinxNeedsData(test_app.env).get_needs_view()["IMP_RAW"]["parts"]
    assert "RAWHTML" not in _page(test_app, "index.html")
    warnings = build_warnings(test_app)
    assert any('"raw" directive disabled' in w for w in warnings), warnings


def _arch_project() -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [
            (
                Path("conf.py"),
                'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n' + COLLAPSED,
            ),
            (
                Path("index.rst"),
                "Arch\n====\n\n"
                ".. req:: A hidden need with a diagram\n   :id: HID_ARCH\n   :hide:\n\n"
                "   .. needuml::\n\n      Alice -> Bob: Hi\n",
            ),
        ],
    }


@pytest.mark.parametrize("test_app", [_arch_project()], indirect=True)
def test_collapsed_fills_a_hidden_need_s_arch(test_app: SphinxTestApp):
    test_app.build()
    arch = SphinxNeedsData(test_app.env).get_needs_view()["HID_ARCH"]["arch"]
    assert "Alice -> Bob: Hi" in arch.get("diagram", ""), arch


# --- R5: every other builder ---------------------------------------------------------


def _nested_project(buildername: str) -> dict[str, Any]:
    """A hidden need holding a nested need, and nothing else that nests."""
    return {
        "buildername": buildername,
        "files": [
            (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + COLLAPSED),
            (
                Path("index.rst"),
                "Nested\n======\n\n"
                ".. req:: The hidden host\n   :id: HID_HOST\n   :hide:\n\n"
                "   Host body.\n\n"
                "   .. spec:: The nested need\n      :id: NESTED_KID\n\n"
                "      Nested body.\n",
            ),
        ],
    }


@pytest.mark.parametrize(
    "test_app",
    [_nested_project("text"), _nested_project("man")],
    indirect=True,
    ids=["text", "man"],
)
def test_collapsed_builds_a_hidden_need_holding_a_nested_need(
    test_app: SphinxTestApp,
):
    """Text and man end on a need's table nested in another's; the header line is no
    table, so a hidden need holding a nested need builds."""
    test_app.build()
    assert build_warnings(test_app) == []
    out = Path(test_app.outdir)
    written = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted(out.rglob("*"))
        if p.is_file() and p.suffix in (".txt", ".1")
    )
    assert "HID_HOST" in written
    assert "The hidden host" in written
    assert "Host body." not in written
    assert "Nested body." not in written
    assert "NESTED_KID" in SphinxNeedsData(test_app.env).get_needs_view()


@pytest.mark.parametrize(
    "test_app", [project(COLLAPSED, buildername="text")], indirect=True
)
def test_collapsed_text_writes_the_header_line_alone(test_app: SphinxTestApp):
    test_app.build()
    text = _page(test_app, "index.txt")
    assert "Requirement: **The hidden need** HID_1" in text
    assert "Requirement: **Hidden by a needextend** EXT_1" in text
    # nothing of a body: its text, its part, the need nested in it
    assert "inline and mentions" not in text
    assert "extend part" not in text
    assert "Nested content." not in text


@pytest.mark.parametrize(
    "test_app",
    [project(COLLAPSED, buildername="latex", index_extra=SAME_PAGE_REFERENCES)],
    indirect=True,
)
def test_collapsed_latex_keeps_the_body_s_targets_at_the_header_line(
    test_app: SphinxTestApp,
):
    test_app.build()
    tex = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted(Path(test_app.outdir).glob("*.tex"))
    )
    assert "Nested content." not in tex
    assert "inline and mentions" not in tex
    assert "A labelled paragraph." not in tex
    labels = set(re.findall(r"\\label\{\\detokenize\{([^}]*)\}\}", tex))
    for target in ("HID_1", "HID_1.p1", "HID_KID", "hid-label", "IMPIN_1", "IMPH_1.cp"):
        assert f"index:{target}" in labels, target
    # every reference into a hidden body lands on a label of the document
    refs = set(re.findall(r"\\hyperref\[\\detokenize\{([^}]*)\}\]", tex))
    for target in ("index:HID_1.p1", "index:HID_KID", "index:hid-label"):
        assert target in refs, target
    # the header line comes right after the labels: the type, the title, the id
    header = re.search(
        r"\\label\{\\detokenize\{index:HID_1\}\}.*?Requirement: .*?The hidden need.*?HID",
        tex,
        re.S,
    )
    assert header is not None


# --- every other builder: the whole card, an equation ----------------------------------

#: a hidden need whose body holds what Sphinx moves into or out of a need's body before
#: it is drawn: a part, a label, the page's footnote first referenced there, a citation
#: defined there and cited outside; for latex also a visible need nested in it and a
#: toctree, whose documents latex inlines. No template: a hidden need's are not rendered.
EQUATION_INDEX = """\
Equation
========

The page cites [HCIT]_ and refers to :need:`HID_EQ.p1`, :ref:`the label <eq-label>`{refs}.

.. req:: The hidden need
   :id: HID_EQ
   :hide:

   Holds :np:`(p1) part one` and the page's footnote [#pf]_, first.

   .. _eq-label:

   A labelled paragraph of the hidden body.

   .. [HCIT] A citation defined in the hidden body.
{body}
.. req:: Hidden by a needextend
   :id: EXT_EQ

   Holds :np:`(ep) extend part`.

.. needextend:: EXT_EQ
   :hide: true

.. req:: A visible need
   :id: VIS_EQ

   Visible body.

The page refers to its footnote [#pf]_ again.

.. [#pf] The page's own footnote.
"""

EQUATION_LATEX_BODY = """
   .. spec:: A visible need nested in it
      :id: EQ_NEST

      Nested body.

   .. toctree::

      sub
"""

EQUATION_SUB = """\
Sub document
============

.. _sub-label:

A sub document's body, inlined by latex.
"""


def equation_files(
    buildername: str, conf_extra: str = "", *, hidden: bool = True
) -> list[tuple[Path, str]]:
    """The equation project for ``buildername``; ``hidden=False`` takes every ``hide``
    off (the ``:hide:`` option and the needextend setting it)."""
    latex = buildername == "latex"
    index = EQUATION_INDEX.format(
        refs=", :need:`EQ_NEST`, :ref:`sub-label`" if latex else "",
        body=EQUATION_LATEX_BODY if latex else "",
    )
    if not hidden:
        index = index.replace("   :hide:\n", "").replace(
            ".. needextend:: EXT_EQ\n   :hide: true\n\n", ""
        )
        assert "hide" not in index
    files = [
        (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + conf_extra),
        (Path("index.rst"), index),
    ]
    if latex:
        files.append((Path("sub.rst"), EQUATION_SUB))
    return files


def _written(app: SphinxTestApp) -> dict[str, str]:
    """Every file the build wrote that is text, by its path in the output directory."""
    out = Path(app.outdir)
    written = {}
    for path in sorted(out.rglob("*")):
        if path.is_file() and path.suffix in (".tex", ".txt", ".1", ".texi"):
            written[path.relative_to(out).as_posix()] = path.read_text(encoding="utf-8")
    return written


def _build(
    make_app: Any, tempdir: Path, files: list[tuple[Path, str]], buildername: str
) -> SphinxTestApp:
    app = make_app(
        srcdir=create_src_files_in_tmpdir(files, tempdir), buildername=buildername
    )
    app.build()
    return app


@pytest.mark.parametrize("buildername", ["latex", "text"])
def test_collapsed_other_builders_draw_a_hidden_need_as_a_visible_one(
    buildername: str, make_app: Any, sphinx_test_tempdir: Path
):
    """The equation: under ``"collapsed"``, a builder writing no HTML writes for a
    project with hidden needs what it writes for the same project with the ``hide``
    taken off, so nothing Sphinx moved into or out of a hidden body is lost."""
    hidden = _build(
        make_app,
        sphinx_test_tempdir,
        equation_files(buildername, COLLAPSED),
        buildername,
    )
    shown = _build(
        make_app,
        sphinx_test_tempdir,
        equation_files(buildername, COLLAPSED, hidden=False),
        buildername,
    )
    written = _written(hidden)
    assert written, buildername
    assert written == _written(shown)
    assert build_warnings(hidden) == build_warnings(shown)
    # and the hidden body is there, not merely equally absent
    text = "\n".join(written.values())
    for body in (
        "A labelled paragraph of the hidden body.",
        "A citation defined in the hidden body.",
        "The page's own footnote.",
        "extend part",
    ):
        assert body in text, body
    if buildername == "latex":
        assert "Nested body." in text
        assert "inlined by latex." in text


def _gettext_project() -> dict[str, Any]:
    return {
        "buildername": "gettext",
        "files": [
            (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + COLLAPSED),
            (
                Path("index.rst"),
                "Catalog\n=======\n\n"
                ".. req:: The hidden need\n   :id: HID_GT\n   :hide:\n\n"
                "   A sentence only the hidden body holds.\n",
            ),
        ],
    }


@pytest.mark.parametrize("test_app", [_gettext_project()], indirect=True)
def test_collapsed_gettext_extracts_a_hidden_need_s_body(test_app: SphinxTestApp):
    """A hidden body is drawn, so it is extracted, and can be translated."""
    test_app.build()
    catalog = _page(test_app, "index.pot")
    assert 'msgid "A sentence only the hidden body holds."' in catalog


@pytest.mark.parametrize(
    "test_app",
    [{"buildername": "text", "files": equation_files("text")}],
    indirect=True,
)
def test_unset_text_is_master(test_app: SphinxTestApp, snapshot):
    """Unset, a builder writing no HTML writes what it wrote before the setting
    existed (the snapshot was written by that code)."""
    test_app.build()
    assert _written(test_app) == snapshot


# --- R6: what follows the full read ----------------------------------------------------


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_needlist_links_a_hidden_need(test_app: SphinxTestApp):
    test_app.build()
    other = _page(test_app, "other.html")
    assert re.search(
        r'<a [^>]*href="index.html#HID_1"[^>]*>[^<]*HID_1: The hidden', other
    )
    assert re.search(r'<a [^>]*href="index.html#EXT_1"', other)


@pytest.mark.parametrize("test_app", [project()], indirect=True)
def test_unset_needlist_writes_a_hidden_need_as_plain_text(test_app: SphinxTestApp):
    test_app.build()
    other = _page(test_app, "other.html")
    assert "HID_1: The hidden need" in other
    assert 'href="index.html#HID_1"' not in other.split("List:")[1].split("Extract")[0]


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_list2need_nests_under_a_hidden_item(test_app: SphinxTestApp):
    """The children of a hidden item are that item's children (#2416)."""
    test_app.build()
    needs = _needs(test_app)
    assert needs["L_BBB"]["hide"] is True
    assert needs["L_BBB"]["parent_needs"] == ["L_AAA"]
    assert needs["L_CCC"]["parent_needs"] == ["L_BBB"]


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_content_links_read_a_hidden_need(test_app: SphinxTestApp):
    """#2197, #2417: no ``no stored node`` warning, and the links exist."""
    test_app.build()
    warnings = build_warnings(test_app)
    assert not [w for w in warnings if "no stored node" in w], warnings
    needs = _needs(test_app)
    assert needs["HID_1"]["mentions"] == ["VIS_T"]
    assert "HID_1" in needs["VIS_T"]["mentions_back"]
    assert needs["VIS_RD"]["relates"] == ["VIS_T"]


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_needextract_draws_a_hidden_need_whole(test_app: SphinxTestApp):
    test_app.build()
    warnings = build_warnings(test_app)
    assert not [w for w in warnings if "needs.needextract" in w], warnings
    other = _page(test_app, "other.html").split("Extract:")[1]
    assert "part one" in other
    assert "Nested content." in other
    assert "<details" not in other


@pytest.mark.parametrize("test_app", [project(COLLAPSED)], indirect=True)
def test_collapsed_hidden_import_has_its_content_s_parts_and_its_record_s(
    test_app: SphinxTestApp,
):
    test_app.build()
    assert list(_needs(test_app)["IMPH_1"]["parts"]) == ["cp", "rp"]


def _markup_error_project(conf_extra: str) -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + conf_extra),
            (
                Path("index.rst"),
                "Markup\n======\n\n.. req:: Hidden\n   :id: REQ_ONE\n   :hide:\n\n"
                "   .. not-a-directive:: boom\n",
            ),
        ],
    }


@pytest.mark.parametrize("test_app", [_markup_error_project(COLLAPSED)], indirect=True)
def test_collapsed_reports_a_markup_error_inside_a_hidden_need(
    test_app: SphinxTestApp,
):
    test_app.build()
    warnings = build_warnings(test_app)
    assert any('Unknown directive type "not-a-directive"' in w for w in warnings), (
        warnings
    )


@pytest.mark.parametrize("test_app", [_markup_error_project("")], indirect=True)
def test_unset_reports_no_markup_error_inside_a_hidden_need(test_app: SphinxTestApp):
    test_app.build()
    assert build_warnings(test_app) == []


def _doctype_project(conf_extra: str) -> dict[str, Any]:
    """A hidden import whose record declares a doctype the project does not parse."""
    record = {
        "id": "IMP_MD",
        "type": "req",
        "title": "Hidden markdown",
        "content": "Some *text*.",
        "doctype": ".md",
    }
    return {
        "buildername": "html",
        "files": [
            (
                Path("conf.py"),
                'extensions = ["sphinx_needs"]\n'
                "needs_import_parse_by_doctype = True\n"
                'needs_id_regex = r".*"\n' + conf_extra,
            ),
            (
                Path("index.rst"),
                "Doctype\n=======\n\n.. needimport:: md.json\n   :hide:\n",
            ),
            (Path("md.json"), _records({"IMP_MD": record})),
        ],
    }


@pytest.mark.parametrize(
    "test_app",
    [_doctype_project(""), _doctype_project(COLLAPSED)],
    indirect=True,
    ids=["unset", "collapsed"],
)
def test_a_hidden_import_s_doctype_is_noted_where_its_content_is_parsed(
    test_app: SphinxTestApp, request: pytest.FixtureRequest
):
    """The note that content was parsed as the page's markup is given for a hidden
    record only where its content is parsed: under ``"collapsed"``."""
    test_app.build()
    noted = [w for w in build_warnings(test_app) if "needs.import_doctype" in w]
    if request.node.callspec.id == "collapsed":
        assert len(noted) == 1, noted
        assert "'.md'" in noted[0]
    else:
        assert noted == []


def _duplicate_project(conf_extra: str) -> dict[str, Any]:
    """A need nested in a hidden need, with the id of a need written before it."""
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + conf_extra),
            (
                Path("index.rst"),
                "Duplicate\n=========\n\n"
                ".. req:: The visible one\n   :id: SAME_ONE\n\n   Visible.\n\n"
                ".. req:: A hidden host\n   :id: HOST_ONE\n   :hide:\n\n"
                "   .. req:: An old draft\n      :id: SAME_ONE\n\n      Draft.\n",
            ),
        ],
    }


@pytest.mark.parametrize(
    "test_app",
    [_duplicate_project(""), _duplicate_project(COLLAPSED)],
    indirect=True,
    ids=["unset", "collapsed"],
)
def test_a_duplicate_id_inside_a_hidden_need_is_refused_where_it_is_read(
    test_app: SphinxTestApp, request: pytest.FixtureRequest
):
    test_app.build()
    refused = [w for w in build_warnings(test_app) if "needs.create_need" in w]
    if request.node.callspec.id == "collapsed":
        assert len(refused) == 1, refused
        assert "'SAME_ONE' already exists" in refused[0]
    else:
        assert refused == []
    # the need kept is the visible one, either way
    need = SphinxNeedsData(test_app.env).get_needs_view()["SAME_ONE"]
    assert need["title"] == "The visible one"


# --- R7: left as today ------------------------------------------------------------------


def _template_project(conf_extra: str) -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + conf_extra),
            (Path("needs_templates/pre.need"), "PRE-TEMPLATE-OF {{ id }}\n"),
            (Path("needs_templates/post.need"), "POST-TEMPLATE-OF {{ id }}\n"),
            (
                Path("index.rst"),
                "Templates\n=========\n\n"
                ".. req:: Hidden\n   :id: REQ_HID\n   :hide:\n"
                "   :pre_template: pre\n   :post_template: post\n\n   Body.\n\n"
                ".. req:: Visible\n   :id: REQ_VIS\n"
                "   :pre_template: pre\n   :post_template: post\n\n   Body.\n\n"
                ".. req:: Deleted\n   :id: REQ_DEL\n   :delete: true\n\n"
                "   .. req:: Nested in a deleted need\n      :id: REQ_DELKID\n",
            ),
        ],
    }


@pytest.mark.parametrize("test_app", [_template_project(COLLAPSED)], indirect=True)
def test_collapsed_leaves_templates_and_delete_as_they_are(test_app: SphinxTestApp):
    test_app.build()
    assert build_warnings(test_app) == []
    index = _page(test_app, "index.html")
    assert "PRE-TEMPLATE-OF REQ_VIS" in index
    assert "POST-TEMPLATE-OF REQ_VIS" in index
    assert "TEMPLATE-OF REQ_HID" not in index
    needs = SphinxNeedsData(test_app.env).get_needs_view()
    assert "REQ_DEL" not in needs
    assert "REQ_DELKID" not in needs


# --- an html tree, enough to ask where an element is ------------------------------------

_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


class _Element:
    def __init__(self, tag: str, attrs: dict[str, str], parent: _Element | None):
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[_Element | str] = []

    @property
    def classes(self) -> list[str]:
        return self.attrs.get("class", "").split()

    def ancestor_tags(self) -> list[str]:
        tags, node = [], self.parent
        while node is not None:
            tags.append(node.tag)
            node = node.parent
        return tags

    def iter(self):
        for child in self.children:
            if isinstance(child, _Element):
                yield child
                yield from child.iter()

    def first(self, tag: str) -> _Element | None:
        return next((e for e in self.iter() if e.tag == tag), None)

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.root = _Element("#root", {}, None)
        self._current = self.root

    def handle_starttag(self, tag, attrs):
        element = _Element(tag, {k: v or "" for k, v in attrs}, self._current)
        self._current.children.append(element)
        if tag not in _VOID:
            self._current = element

    def handle_endtag(self, tag):
        node = self._current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self._current = node.parent

    def handle_data(self, data):
        self._current.children.append(data)

    def by_id(self, element_id: str) -> _Element:
        found = [e for e in self.root.iter() if e.attrs.get("id") == element_id]
        assert len(found) == 1, (element_id, len(found))
        return found[0]


def _tree(html: str) -> _Tree:
    tree = _Tree()
    tree.feed(html)
    return tree
