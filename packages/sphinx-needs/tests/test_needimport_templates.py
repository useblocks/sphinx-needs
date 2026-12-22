"""needimport and a record's template names: provenance, never instructions.

A needs.json record's ``content`` is already its templates' output, and its ``template``,
``pre_template``, ``post_template`` and ``jinja_content`` name files of the PRODUCING
project. ``needimport`` used to apply them again from the importing project's template
folder: the content was wrapped twice, Jinja in it was rendered twice, and every
templated record was lost where the importer had no such template. The conformance
corpus pins what is imported (``import-*`` cases); this pins sphinx-needs' deprecation
window for a record's pre and post templates, which are still applied where the
importer has the template (with one ``needs.deprecated`` per directive and template,
naming the directive's own option as the replacement) until 10.0.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.errors import SphinxWarning
from sphinx.testing.util import SphinxTestApp
from sphinx.util.parallel import parallel_available

from sphinx_needs_testkit import build_warnings
from tests.test_need_templates_incremental import _build, _edit, _write

CONF = 'extensions = ["sphinx_needs"]\nneeds_build_json = True\n'


def _needs_json(*records: dict[str, Any]) -> str:
    return json.dumps(
        {
            "current_version": "1.0",
            "versions": {"1.0": {"needs": {r["id"]: r for r in records}}},
        }
    )


def _record(need_id: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": need_id,
        "type": "spec",
        "title": need_id,
        "content": "Body.",
    } | fields


RECORDS = _needs_json(
    _record("A_1", pre_template="pre", pre_content="PRODUCER PRE"),
    _record("A_2", pre_template="pre", post_template="gone"),
    _record("A_3", template="wrap", content="PRODUCER WRAP Body."),
)

INDEX = """\
Index
=====

.. needimport:: a.json

.. needimport:: a.json
   :id_prefix: OWN_
   :pre_template: own
"""


def _needs(app: Any) -> dict[str, dict[str, Any]]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"]


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "needs",
            "files": [
                (Path("conf.py"), CONF),
                (Path("index.rst"), INDEX),
                (Path("a.json"), RECORDS),
                (Path("needs_templates", "pre.need"), "IMPORTER PRE {{ id }}\n"),
                (Path("needs_templates", "own.need"), "OWN PRE {{ id }}\n"),
                (Path("needs_templates", "wrap.need"), "IMPORTER WRAP {{ content }}\n"),
            ],
        }
    ],
    indirect=True,
)
def test_a_records_decoration_is_deprecated_where_it_is_still_applied(
    test_app: Any,
) -> None:
    app = test_app
    app.build()
    needs = _needs(app)
    # the record's pre template, which the importer has: applied, from the importer
    assert needs["A_1"]["pre_content"] == "IMPORTER PRE A_1"
    assert needs["A_2"]["pre_content"] == "IMPORTER PRE A_2"
    # its post template, which the importer has not: dropped, nothing reported
    assert needs["A_2"]["post_template"] is None
    assert needs["A_2"]["post_content"] is None
    # its content template: never applied again
    assert needs["A_3"]["content"] == "PRODUCER WRAP Body."
    assert needs["A_3"]["template"] is None
    # the directive's own option replaces the record's, with no deprecation
    assert needs["OWN_A_1"]["pre_content"] == "OWN PRE OWN_A_1"
    assert needs["OWN_A_3"]["pre_content"] == "OWN PRE OWN_A_3"
    warnings = build_warnings(app)
    deprecated = [w for w in warnings if "[needs.deprecated]" in w]
    # once for the directive and template, though two records name it
    assert len(deprecated) == 1, warnings
    assert "pre_template 'pre'" in deprecated[0]
    assert ":pre_template: pre" in deprecated[0]
    assert "10.0" in deprecated[0]
    assert deprecated[0].startswith("<srcdir>/index.rst:4:")
    assert not any("[needs.template_" in w for w in warnings), warnings


PRODUCER_RECORD = _needs_json(_record("X_1", pre_template="producer_only"))
"""A record naming a template of the PRODUCER, which the importer has not: the normal
state of a cross-project import from a producer that decorates its needs."""

IMPORT_FILES = {
    "conf.py": CONF,
    "index.rst": "Index\n=====\n\n.. toctree::\n\n   imp\n   plain\n",
    "imp.rst": "Imp\n===\n\n.. needimport:: a.json\n",
    "plain.rst": "Plain\n=====\n\n.. req:: Plain\n   :id: REQ_PLAIN\n",
    "a.json": PRODUCER_RECORD,
}


@pytest.mark.parametrize("folder", [True, False], ids=["folder", "no-folder"])
def test_a_records_missing_decoration_re_reads_nothing(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, folder: bool
) -> None:
    """The existence probe for a record's pre/post template notes no missing file:
    builds with nothing changed read nothing, with the template folder present (other
    templates in it) or absent."""
    files = dict(IMPORT_FILES)
    if folder:
        files["needs_templates/other.need"] = "OTHER\n"
    srcdir = _write(tmp_path / "src", files)
    _, needs, _ = _build(make_app, srcdir, fresh=True)
    assert needs["X_1"]["pre_content"] is None
    reads = [_build(make_app, srcdir)[0] for _ in range(3)]
    assert reads == [[], [], []]
    if folder:
        # an editor that saves by writing a new file and renaming it over the old one
        # moves the folder's modification time: it is no dependency, so nothing is read
        other = srcdir / "needs_templates" / "other.need"
        saved = other.with_suffix(".tmp")
        saved.write_text("OTHER v2\n", encoding="utf-8")
        os.replace(saved, other)
        assert _build(make_app, srcdir)[0] == []


@pytest.mark.parametrize("parallel", [1, 2], ids=["serial", "parallel"])
def test_creating_and_deleting_a_records_decoration_re_reads_the_import_page(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, parallel: int
) -> None:
    """Creating the template a record names re-reads the import page (it is recorded as
    a probe of the page, merged from a parallel reader too) and applies it; deleting it
    re-reads the page again (the file is a dependency)."""
    if parallel > 1 and not parallel_available:
        pytest.skip("parallel reading is not available")
    # enough documents that a parallel build reads them in parallel
    extra = {f"p{i}.rst": f"P{i}\n==\n\ntext\n" for i in range(8)}
    index = IMPORT_FILES["index.rst"] + "".join(f"   p{i}\n" for i in range(8))
    srcdir = _write(
        tmp_path / "src",
        {
            **IMPORT_FILES,
            **extra,
            "index.rst": index,
            "needs_templates/other.need": "OTHER\n",
        },
    )
    _build(make_app, srcdir, fresh=True, parallel=parallel)
    _edit(srcdir / "needs_templates" / "producer_only.need", "LATER {{ id }}\n")
    read, needs, _ = _build(make_app, srcdir)
    assert read == ["imp"]
    assert needs["X_1"]["pre_content"] == "LATER X_1"
    assert _build(make_app, srcdir)[0] == []

    (srcdir / "needs_templates" / "producer_only.need").unlink()
    read, needs, _ = _build(make_app, srcdir)
    assert read == ["imp"]
    assert needs["X_1"]["pre_content"] is None


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "needs",
            "files": [
                (Path("conf.py"), CONF),
                (Path("index.rst"), "Index\n=====\n\n.. needimport:: a.json\n"),
                (
                    Path("a.json"),
                    _needs_json(_record("B_1", pre_template="x", post_template="x")),
                ),
                (Path("needs_templates", "x.need"), "X {{ id }}\n"),
            ],
        }
    ],
    indirect=True,
)
def test_one_template_as_pre_and_post_is_two_deprecations(test_app: Any) -> None:
    """The deprecation is once per directive, OPTION and template: a record naming one
    template as both its pre and its post template is two."""
    app = test_app
    app.build()
    needs = _needs(app)
    assert needs["B_1"]["pre_content"] == "X B_1"
    assert needs["B_1"]["post_content"] == "X B_1"
    deprecated = [w for w in build_warnings(app) if "[needs.deprecated]" in w]
    assert len(deprecated) == 2, deprecated
    assert sum("the pre_template 'x'" in w for w in deprecated) == 1
    assert sum("the post_template 'x'" in w for w in deprecated) == 1


def test_a_template_folder_change_re_reads_an_import_page_with_an_unfound_decoration(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A record's pre template the import page did not find in the template folder may
    be in another: changing the folder re-reads the page, which then applies it, as a
    fresh build does."""
    srcdir = _write(
        tmp_path / "src",
        {
            **IMPORT_FILES,
            "needs_templates/other.need": "OTHER\n",
            "B/producer_only.need": "B {{ id }}\n",
        },
    )
    _, needs, _ = _build(make_app, srcdir, fresh=True)
    assert needs["X_1"]["pre_content"] is None
    read, needs, _ = _build(make_app, srcdir, needs_template_folder="B")
    assert read == ["imp"]
    assert needs["X_1"]["pre_content"] == "B X_1"


@pytest.mark.parametrize("restricted", [False, True], ids=["off", "on"])
def test_the_importers_own_templates_are_part_of_the_restricted_import(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, restricted: bool
) -> None:
    """``needs_import_restrict_content`` covers what the importer's OWN templates render
    for an imported need too: a template renders the record's fields, so its output is the
    file's text as much as the content is. It is not lifted for a template the directive
    names; the text in needs.json is the rendered text either way."""
    record = _record("R_1", title="T", content="Body.\n\n.. raw:: html\n\n   <b>C</b>")
    decoration = ".. raw:: html\n\n   <b>{{ id }} OWN</b>\n"
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF + f"needs_import_restrict_content = {restricted}\n",
            "index.rst": (
                "Index\n=====\n\n.. needimport:: a.json\n"
                "   :pre_template: own\n   :post_template: own\n"
            ),
            "a.json": _needs_json(record),
            "needs_templates/own.need": decoration,
        },
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert html.count("<b>R_1 OWN</b>") == (0 if restricted else 2)
    assert html.count("<b>C</b>") == (0 if restricted else 1)
    disabled = [w for w in build_warnings(app) if '"raw" directive disabled' in w]
    assert len(disabled) == len(build_warnings(app)) == (3 if restricted else 0)
    needs = _needs(app)
    assert needs["R_1"]["pre_content"] == decoration.strip().replace("{{ id }}", "R_1")
    assert needs["R_1"]["post_content"] == needs["R_1"]["pre_content"]


@pytest.mark.parametrize("restricted", [False, True], ids=["off", "on"])
def test_html_under_a_heading_of_the_importers_template_is_restricted(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, restricted: bool
) -> None:
    """On a MyST page, HTML under a heading the importer's own template writes is removed
    from the imported need as any HTML in its output is: the heading's section opens in
    the output, where the restriction looks. It was moved to the page's own section
    first, and its HTML stayed."""
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF.replace('"sphinx_needs"', '"sphinx_needs", "myst_parser"')
            + f"needs_import_restrict_content = {restricted}\n",
            "index.md": (
                "# Index\n\n```{needimport} a.json\n"
                ":pre_template: head\n:post_template: head\n```\n"
            ),
            "a.json": _needs_json(_record("R_1")),
            "needs_templates/head.need": (
                "## Head {{ id }}\n\n<div>BLOCK</div>\n\nText <b>INLINE</b>.\n"
            ),
        },
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert html.count("<h2>Head R_1") == 2
    assert html.count("<div>BLOCK</div>") == (0 if restricted else 2)
    assert html.count("<b>INLINE") == (0 if restricted else 2)
    warnings = build_warnings(app)
    if restricted:
        # one block, and an opening and a closing tag, in each of the two outputs
        (warning,) = warnings
        assert "imported need 'R_1' (6 node(s))" in warning
        assert warning.endswith("[needs.import_restrict]")
    else:
        assert warnings == []


def test_a_templated_record_keeps_its_parts_and_its_content(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A record naming a template keeps the parts it states beside those its content
    marks (#2581), the content being the record's; an importer's own ``:template:`` marks
    its parts in what it renders, and the stated ones stay."""
    record = _record(
        "P_1",
        template="wrap",
        content="WRAP :np:`(c1) marked`.",
        parts={"r1": {"id": "r1", "content": "stated"}},
    )
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF,
            "index.rst": (
                "Index\n=====\n\n.. needimport:: a.json\n\n"
                ".. needimport:: a.json\n   :id_prefix: OWN_\n   :template: own\n"
            ),
            "a.json": _needs_json(record),
            "needs_templates/wrap.need": "AGAIN {{ content }}\n",
            "needs_templates/own.need": "{{ content }} :np:`(t1) template`\n",
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert warnings == []
    assert needs["P_1"]["content"] == "WRAP :np:`(c1) marked`."
    assert list(needs["P_1"]["parts"]) == ["c1", "r1"]
    assert needs["OWN_P_1"]["content"] == "WRAP :np:`(c1) marked`. :np:`(t1) template`"
    assert list(needs["OWN_P_1"]["parts"]) == ["c1", "r1", "t1"]


def test_a_draft_file_carries_the_rendered_content_and_no_template_name(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The draft ``"2a2"`` leaves the template names out where format 1 writes them as
    provenance: the content is the rendered text in both, so an import reads the same
    need from either, whatever templates the importer has."""
    imported: dict[str, dict[str, Any]] = {}
    for version, value in (("1", "1"), ("2a2", '"2a2"')):
        producer = _write(
            tmp_path / f"up{version}",
            {
                "conf.py": CONF + f"needs_json_format_version = {value}\n",
                "index.rst": (
                    "Up\n==\n\n.. spec:: Up\n   :id: UP_TPL\n   :template: wrap\n"
                    "   :pre_template: deco\n\n   Body.\n"
                ),
                "needs_templates/wrap.need": "WRAP {{ content }}\n",
                "needs_templates/deco.need": "UP DECO\n",
            },
        )
        app = make_app("needs", srcdir=producer, freshenv=True)
        app.build()
        app.cleanup()
        text = Path(app.outdir, "needs.json").read_text(encoding="utf-8")
        data = json.loads(text)
        if version == "1":
            record = data["versions"][data["current_version"]]["needs"]["UP_TPL"]
            assert (record["template"], record["pre_template"]) == ("wrap", "deco")
        else:
            (record,) = data["needs"]
            assert not [k for k in record["fields"] if "template" in k]
        importer = _write(
            tmp_path / f"down{version}",
            {
                "conf.py": CONF,
                "index.rst": "Down\n====\n\n.. needimport:: up.json\n",
                "up.json": text,
                "needs_templates/wrap.need": "DOWN {{ content }}\n",
            },
        )
        _, needs, warnings = _build(make_app, importer, fresh=True)
        assert warnings == []
        imported[version] = needs["UP_TPL"]
    keys = ("content", "template", "pre_template", "pre_content", "jinja_content")
    values = {v: {key: need[key] for key in keys} for v, need in imported.items()}
    assert values["1"] == values["2a2"]
    assert values["1"] == {
        "content": "WRAP Body.",
        "template": None,
        "pre_template": None,
        "pre_content": None,
        "jinja_content": False,
    }


def _fails_under_w(make_app: Callable[..., SphinxTestApp], srcdir: Path) -> bool:
    """Whether a build of the project with warnings as errors fails."""
    app = make_app("needs", srcdir=srcdir, freshenv=True, warningiserror=True)
    try:
        app.build()
        return bool(app.statuscode)
    except SphinxWarning:  # Sphinx 7 raises on the first warning
        return True
    finally:
        app.cleanup()


HDR_RECORDS = _needs_json(
    _record("H_1", pre_template="hdr", tags=["a"]),
    _record("H_2", pre_template="hdr", tags=["b"]),
    _record("H_3"),
)
"""Two records naming a pre template, and one naming none."""

DEFAULT = "needs_fields = {'pre_template': {'default': %r}}\n"
PREDICATES = "needs_fields = {'pre_template': {'predicates': [(%r, 'hdr')]}}\n"


@pytest.mark.parametrize(
    ("conf", "option", "deprecated", "decorated"),
    [
        pytest.param("", "", True, "H_1 H_2", id="none"),
        pytest.param(DEFAULT % "hdr", "", False, "H_1 H_2 H_3", id="default-equal"),
        # the record's name wins until 10.0, which gives the default's
        pytest.param(DEFAULT % "own", "", True, "H_1 H_2", id="default-different"),
        pytest.param(
            PREDICATES % "'a' in tags", "", True, "H_1 H_2", id="predicate-one-of-two"
        ),
        pytest.param(
            PREDICATES % "is_import and tags", "", False, "H_1 H_2", id="predicate-both"
        ),
        pytest.param(
            "",
            "   :pre_template: hdr\n",
            False,
            "H_1 H_2 H_3",
            id="directive-option",
        ),
        pytest.param(
            "suppress_warnings = ['needs.deprecated']\n",
            "",
            False,
            "H_1 H_2",
            id="suppressed",
        ),
    ],
)
def test_a_decoration_10_0_keeps_is_not_deprecated(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    conf: str,
    option: str,
    deprecated: bool,
    decorated: str,
) -> None:
    """The deprecation says that 10.0 changes the output, and fails a ``-W`` build: it is
    not given where the project's own default gives the need the template its record
    names, judged for each need. What names the template on this side decorates every
    need it holds for, one whose record names none too."""
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF + conf,
            "index.rst": f"Index\n=====\n\n.. needimport:: a.json\n{option}",
            "a.json": HDR_RECORDS,
            "needs_templates/hdr.need": "HDR {{ id }}\n",
            "needs_templates/own.need": "OWN {{ id }}\n",
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert [
        i for i, need in needs.items() if (need["pre_content"] or "")[:3] == "HDR"
    ] == decorated.split()
    assert len(warnings) == int(deprecated), warnings
    assert all("[needs.deprecated]" in w for w in warnings)

    assert _fails_under_w(make_app, srcdir) == deprecated


#: A predicate that fails on a need without a status, as an imported one can be.
NO_STATUS = "[(\"status.startswith('x')\", 'hdr')]"


@pytest.mark.parametrize(
    ("fields", "record", "options", "codes"),
    [
        pytest.param(
            ("pre_template", "post_template"),
            {"pre_template": "hdr", "post_template": "hdr"},
            ("pre_template", "post_template"),
            [],
            id="directive-names-both",
        ),
        # the record's pre template is applied; the directive names the post template
        pytest.param(
            ("post_template",),
            {"pre_template": "hdr", "post_template": "hdr"},
            ("post_template",),
            ["deprecated"],
            id="directive-names-the-other",
        ),
        pytest.param(
            ("pre_template",),
            {},
            ("pre_template",),
            [],
            id="record-names-none",
        ),
        # the record's own name: what the default gives says whether 10.0 changes it
        pytest.param(
            ("pre_template",),
            {"pre_template": "hdr"},
            (),
            ["config", "deprecated"],
            id="record-names-it",
        ),
    ],
)
def test_a_default_is_read_only_for_a_name_the_record_alone_gives(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    fields: tuple[str, ...],
    record: dict[str, str],
    options: tuple[str, ...],
    codes: list[str],
) -> None:
    """The predicates of an option the directive names were never evaluated, and are not
    to compare them: one that fails on an imported need would report, and fail a ``-W``
    build, for an output it has no part in."""
    needs_fields = ", ".join(f"'{f}': {{'predicates': {NO_STATUS}}}" for f in fields)
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF + f"needs_fields = {{{needs_fields}}}\n",
            "index.rst": "Index\n=====\n\n.. needimport:: a.json\n"
            + "".join(f"   :{option}: hdr\n" for option in options),
            "a.json": _needs_json(_record("S_1", **record)),
            "needs_templates/hdr.need": "HDR {{ id }}\n",
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    for option in {*record, *options}:
        assert needs["S_1"][option] == "hdr"
    found = sorted(w.rsplit("[needs.", 1)[1].rstrip("]") for w in warnings)
    assert found == codes, warnings
    assert _fails_under_w(make_app, srcdir) == bool(codes)


def test_a_default_for_one_option_does_not_speak_for_the_other(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The project's default pre template is the record's: 10.0 keeps that output, and
    drops the record's post template, which alone is deprecated."""
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF + DEFAULT % "hdr",
            "index.rst": "Index\n=====\n\n.. needimport:: a.json\n",
            "a.json": _needs_json(
                _record("O_1", pre_template="hdr", post_template="hdr")
            ),
            "needs_templates/hdr.need": "HDR {{ id }}\n",
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert needs["O_1"]["pre_content"] == needs["O_1"]["post_content"] == "HDR O_1"
    (warning,) = warnings
    assert "the post_template 'hdr'" in warning
    assert warning.endswith("[needs.deprecated]")


def test_a_refused_duplicate_is_not_deprecated(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A record refused because the page holds a need of its id has no output, so 10.0
    changes nothing: the refusal is the one warning."""
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF,
            "index.rst": (
                "Index\n=====\n\n.. spec:: Mine\n   :id: DUP_1\n\n"
                ".. needimport:: a.json\n"
            ),
            "a.json": _needs_json(_record("DUP_1", pre_template="hdr")),
            "needs_templates/hdr.need": "HDR {{ id }}\n",
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert needs["DUP_1"]["title"] == "Mine"
    (warning,) = warnings
    assert "'DUP_1' could not be imported" in warning
    assert warning.endswith("[needs.import_need]")
