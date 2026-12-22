"""The source hops of a need: where its text came from (provisional, behaviour-neutral).

Every ``NeedItemSource*`` class carries ``hops``, innermost first, and computes the
legacy location keys from them plus a few stored legacy facts; the doctree-read walk
fills the placement hop's semantic location once. What every build of the suite must
hold is fenced in ``conftest.py`` (``_need_source_fence``). This module pins the rest:
the constructors, equality, pickling and the one write, on the classes; and on a project
that exercises each producer (includes, a nested include, ``list2need`` and a service in
an included file, ``rst_prolog``, MyST with an include, the py, c, cpp, js, rst and std
domains, an autodoc docstring), every need's hops, a parallel build and an incremental
one.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import pickle
import shutil
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.parallel import parallel_available
from syrupy.assertion import SnapshotAssertion

from sphinx_needs import need_item
from sphinx_needs._need_source import (
    NeedSourceHop,
    NeedSourcePhysical,
    NeedSourceSemantic,
    _include_chain,
    block_check,
    fence_check,
    project_legacy,
    with_external_sections,
    with_page_paths,
)
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import (
    NeedItem,
    NeedItemSourceDirective,
    NeedItemSourceExternal,
    NeedItemSourceImport,
    NeedItemSourceProtocol,
    NeedItemSourceService,
    NeedItemSourceUnknown,
    NeedsContent,
)
from sphinx_needs_testkit import assert_no_warnings, build_warnings
from tests.test_need_item_api import core

PROJECT = Path(__file__).parent / "doc_test" / "doc_need_source_hops"
"""The project; its source directory is ``docs``, and ``outside`` holds files outside it."""

PAGE_A = NeedSourceHop(
    kind="page",
    document="a",
    physical=NeedSourcePhysical(root="srcdir", path="a.rst"),
    language=".rst",
)


def _fragment(path: str, line: int) -> NeedSourceHop:
    return NeedSourceHop(
        kind="file",
        physical=NeedSourcePhysical(
            root="srcdir", path=path, start_line=line, end_line=line + 1
        ),
        language=".rst",
    )


def _sources() -> dict[str, NeedItemSourceProtocol]:
    """One source of each class, built with hops as the producers build them."""
    return {
        "directive": NeedItemSourceDirective(
            lineno_content=6,
            parser_lineno=20,
            hops=(_fragment("frag/a.rst", 4), PAGE_A),
        ),
        "service": NeedItemSourceService(
            lineno=25,
            hops=(
                NeedSourceHop(
                    kind="generated",
                    semantic=(NeedSourceSemantic(kind="service", name="probe"),),
                ),
                PAGE_A,
            ),
        ),
        "import": NeedItemSourceImport(
            lineno=12,
            path="imp.json",
            hops=(
                NeedSourceHop(
                    kind="file",
                    physical=NeedSourcePhysical(root="srcdir", path="imp.json"),
                    language=".json",
                ),
                PAGE_A,
            ),
        ),
        "external": NeedItemSourceExternal(url="http://example.org/a.html#X"),
        "unknown": NeedItemSourceUnknown(docname="a", lineno=3, hops=(PAGE_A,)),
    }


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            NeedItemSourceDirective(docname="a", lineno=3, lineno_content=4),
            "NeedItemSource(docname='a', lineno=3, lineno_content=4, external_url=None, "
            "is_import=False, is_external=False, parser_lineno=None)",
        ),
        (
            NeedItemSourceService(docname="a", lineno=3),
            "NeedItemSource(docname='a', lineno=3, lineno_content=None, "
            "external_url=None, is_import=False, is_external=False, parser_lineno=None)",
        ),
        (
            NeedItemSourceImport(docname="a", lineno=3, path="x.json"),
            "NeedItemSource(docname='a', lineno=3, lineno_content=None, "
            "external_url=None, is_import=True, is_external=False, parser_lineno=None)",
        ),
        (
            NeedItemSourceExternal(url="http://x"),
            "NeedItemSource(docname=None, lineno=None, lineno_content=None, "
            "external_url='http://x', is_import=False, is_external=True, "
            "parser_lineno=None)",
        ),
        (
            NeedItemSourceUnknown(docname="a", lineno=3),
            "NeedItemSource(docname='a', lineno=3, lineno_content=None, "
            "external_url=None, is_import=False, is_external=False, parser_lineno=None)",
        ),
    ],
)
def test_the_legacy_constructors_and_reprs_are_unchanged(
    source: NeedItemSourceProtocol, expected: str
):
    """Every name keeps its keywords, and builds the one class, whose repr is its legacy
    keys and its parser line: the hops are not in it, nor in the repr of a need."""
    assert repr(source) == expected
    assert str(source) == expected


def test_the_legacy_keys_come_from_the_hops():
    """``dict_repr`` is what it was, for sources built from hops alone."""
    sources = _sources()
    assert sources["directive"].dict_repr == {
        "docname": "a",
        "lineno": 4,
        "lineno_content": 6,
        "external_url": None,
        "is_import": False,
        "is_external": False,
    }
    assert sources["service"].dict_repr["docname"] == "a"
    assert sources["service"].dict_repr["lineno"] == 25
    assert sources["import"].dict_repr["is_import"] is True
    assert sources["import"].dict_repr["lineno"] == 12
    assert sources["external"].dict_repr == {
        "docname": None,
        "lineno": None,
        "lineno_content": None,
        "external_url": "http://example.org/a.html#X",
        "is_import": False,
        "is_external": True,
    }
    assert sources["unknown"].dict_repr["docname"] == "a"


def test_a_directive_without_a_true_line_stores_lineno():
    """Where the first hop has no line (autodoc, unmapped), ``lineno`` is stored."""
    hops = (
        NeedSourceHop(
            kind="code",
            physical=NeedSourcePhysical(root="srcdir", path="mod.py"),
            semantic=(NeedSourceSemantic(kind="function", name="f"),),
            language="python",
        ),
        PAGE_A,
    )
    source = NeedItemSourceDirective(lineno=5, lineno_content=7, hops=hops)
    assert source.lineno == 5
    assert source.dict_repr["lineno"] == 5
    # without one, the need has no lineno: nothing is refused (row 2 of the path)
    assert (
        NeedItemSourceDirective(lineno_content=7, hops=hops).dict_repr["lineno"] is None
    )


def test_a_missing_keyword_is_refused_without_hops():
    """A keyword a name's signature requires is still required, and a hop is a
    ``NeedSourceHop``; the keywords only the hops could have given are no longer
    required (row 2 of the path: no keyword is given twice)."""
    with pytest.raises(TypeError, match="'lineno'"):
        NeedItemSourceService(docname="a")
    with pytest.raises(TypeError, match="'path'"):
        NeedItemSourceImport(docname="a", lineno=1)
    with pytest.raises(TypeError, match="NeedSourceHop"):
        NeedItemSourceService(lineno=1, hops=("a",))


def _need(source: NeedItemSourceProtocol) -> NeedItem:
    """A need of ``source``, its core the need item API tests' (one core to update when
    a core field is added)."""
    return NeedItem(
        source=source,
        content=NeedsContent(doctype=".rst", content=""),
        core=core(),
        extras={},
        links={},
    )


def test_two_needs_differing_only_in_the_fragment_path_are_unequal():
    """``NeedItem.__eq__`` compares the source, and so its hops."""
    one = NeedItemSourceDirective(
        lineno_content=6, hops=(_fragment("frag/a.rst", 4), PAGE_A)
    )
    other = NeedItemSourceDirective(
        lineno_content=6, hops=(_fragment("frag/b.rst", 4), PAGE_A)
    )
    assert one.dict_repr == other.dict_repr
    assert one != other
    assert _need(one) != _need(other)
    assert _need(one) == _need(
        NeedItemSourceDirective(
            lineno_content=6, hops=(_fragment("frag/a.rst", 4), PAGE_A)
        )
    )


@pytest.mark.parametrize("name", list(_sources()))
def test_a_source_pickles_to_an_equal_value(name: str):
    """A source, its placement's semantic location set, survives the environment."""
    source = _sources()[name]
    need = _need(source)
    need._set_placement_semantic((NeedSourceSemantic(kind="section", name="S"),))
    restored = pickle.loads(pickle.dumps(need))
    assert restored == need
    assert restored.source == need.source
    assert restored.source.hops == need.source.hops
    assert repr(restored.source) == repr(need.source)


@pytest.mark.parametrize("name", list(_sources()))
def test_dataclasses_replace_never_silently_breaks(name: str):
    """``dataclasses.replace`` on a source either refuses or rebuilds the same value."""
    source = _sources()[name]
    try:
        replaced = dataclasses.replace(source)
    except TypeError:
        return
    assert replaced == source
    assert replaced.dict_repr == source.dict_repr


def test_the_placement_semantic_is_written_once():
    """The walk's one write: a second raises, a source without hops or placement is
    skipped, and a copy taken before shares the unwalked source."""
    need = _need(_sources()["directive"])
    before = need.copy()
    assert before.source is need.source
    semantic = (NeedSourceSemantic(kind="section", name="S"),)
    need._set_placement_semantic(semantic)
    hops = need.source.hops
    assert hops[0].semantic is None
    assert hops[1].semantic == semantic
    assert before.source.hops[1].semantic is None
    with pytest.raises(ValueError, match="already set"):
        need._set_placement_semantic(semantic)

    external = _need(_sources()["external"])
    external._set_placement_semantic(semantic)
    assert external.source == _sources()["external"]

    class ThirdParty:
        """A source that obeys only ``NeedItemSourceProtocol``."""

        @property
        def dict_repr(self):
            return NeedItemSourceUnknown(docname="a").dict_repr

    third = _need(ThirdParty())
    third._set_placement_semantic(semantic)
    assert isinstance(third.source, ThirdParty)


def test_the_protocol_is_unchanged():
    """``NeedItemSourceProtocol`` is runtime checkable: a member added to it would make
    every third-party source fail ``isinstance``."""
    members = {
        name
        for name in vars(NeedItemSourceProtocol)
        if not name.startswith("_") and name not in {"dict_repr"}
    }
    assert members == set()
    assert "hops" not in vars(NeedItemSourceProtocol)


def test_the_source_of_a_need_is_assigned_in_two_places():
    """``self._source`` is assigned in ``NeedItem.__init__`` and in the one method that
    replaces it: everything else reads it, and every hop is immutable."""
    tree = ast.parse(inspect.getsource(need_item))
    assigning: list[str] = []
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(function):
            targets: list[ast.expr] = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AugAssign | ast.AnnAssign):
                targets = [node.target]
            assigning.extend(
                function.name
                for target in targets
                if isinstance(target, ast.Attribute)
                and target.attr == "_source"
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            )
            if (
                isinstance(node, ast.Call)
                and node.args[1:2]
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value == "_source"
            ):
                assigning.append(f"{function.name} (setattr)")
    assert sorted(assigning) == ["__init__", "_set_placement_semantic"]


def test_an_api_need_is_placed_on_its_page():
    """The API's default source (``add_need`` without one: sphinx-codelinks',
    sphinx-test-reports') has one page hop, which the walk gives its semantic location."""
    assert NeedItemSourceUnknown(docname="a").hops == (
        NeedSourceHop(kind="page", document="a"),
    )
    assert NeedItemSourceUnknown().hops == ()


def test_the_placement_is_the_last_hop_with_a_document():
    """Placement is a role: of two hops with a document, the outer one (the last)."""
    page_b = dataclasses.replace(PAGE_A, document="b")
    source = NeedItemSourceUnknown(hops=(PAGE_A, page_b))
    assert source.placement == page_b
    assert source.dict_repr["docname"] == "b"


def test_a_block_check_strips_a_bullet_from_its_first_line_only():
    """A bullet before the directive opens a list item; before any later line of the
    block it is text the block does not have."""
    check = block_check(".. req:: a\n   :id: X\n")
    assert check(["- .. req:: a", "     :id: X"], 1, 2)
    assert check([".. req:: a", "   :id: X"], 1, 2)
    assert not check([".. req:: a", "- :id: X"], 1, 2)
    assert not check([".. req:: a", ":id: XY"], 1, 2)


def test_a_myst_fence_must_be_the_directives_with_its_title():
    """``fence_check`` takes the opening fence of this directive with this title only."""
    check = fence_check("req", "a title")
    assert check(["```{req} a title"], 1, None)
    assert check(["> ::::{req}   a   title  "], 1, None)
    assert not check([":::{note}"], 1, None)
    assert not check([":::{note} a title"], 1, None)
    assert not check(["```{req} a title too"], 1, None)
    assert not check(["```{req}"], 1, None)
    assert not check([":id: X"], 1, None)
    assert fence_check("req", "")(["```{req}"], 1, None)


def test_the_include_chain_reads_the_log_as_a_stack(tmp_path: Path):
    """The files between the document's own entry and the innermost entry of the
    source, innermost first; the entries after it are not in the chain. Nothing where
    the source is not logged, an entry is not ``(path, four options)``, or a file of
    the chain is not one."""
    a, b = str(tmp_path / "a.rst"), str(tmp_path / "b.rst")
    for path in (a, b):
        Path(path).write_text("", encoding="utf-8")
    plain, sliced = (None, None, "", ""), (2, None, "", "")
    log = [("host.rst", plain), (a, plain), (b, plain), (a, sliced), ("x.rst", plain)]
    document = SimpleNamespace(include_log=log)
    assert _include_chain(document, a) == (b, a)
    assert _include_chain(document, b) == (a,)
    assert _include_chain(document, "host.rst") == ()
    assert _include_chain(document, "nowhere.rst") == ()
    malformed = SimpleNamespace(
        include_log=[("host.rst", plain), (a, (2,)), (b, plain)]
    )
    assert _include_chain(malformed, b) == ()
    missing = str(tmp_path / "missing.rst")
    gone = SimpleNamespace(
        include_log=[("host.rst", plain), (missing, plain), (a, plain)]
    )
    assert _include_chain(gone, a) == ()
    assert _include_chain(object(), a) == ()


def test_a_page_hop_given_no_path_takes_its_page_s_file(tmp_path: Path):
    """``create_need``'s completion of a page hop with a document and no path: the
    document's file, no line, its suffix where the hop has no language. A document with
    no file, and a hop with a path or of another kind, are left as they are."""
    (tmp_path / "a.rst").write_text("", encoding="utf-8")

    def doc2path(docname: str) -> Path:
        return tmp_path / f"{docname}.rst"

    bare = NeedSourceHop(kind="page", document="a")
    assert with_page_paths((bare,), tmp_path, doc2path) == (
        dataclasses.replace(
            bare,
            physical=NeedSourcePhysical(root="srcdir", path="a.rst"),
            language=".rst",
        ),
    )
    spoken = dataclasses.replace(bare, language=".txt")
    assert with_page_paths((spoken,), tmp_path, doc2path)[0].language == ".txt"
    kept = (
        NeedSourceHop(kind="page", document="missing"),
        PAGE_A,
        NeedSourceHop(kind="file"),
    )
    assert with_page_paths(kept, tmp_path, doc2path) is kept


def test_an_external_hop_takes_a_list_of_section_names():
    """An external need's sections, innermost first, are its external hop's semantic
    location, outermost first: from a list or a tuple of names alone, onto an
    external hop with none."""
    external = NeedSourceHop(kind="external", physical=NeedSourcePhysical(url="u"))
    chain = (
        NeedSourceSemantic(kind="section", name="outer"),
        NeedSourceSemantic(kind="section", name="inner"),
    )
    for sections in (["inner", "outer"], ("inner", "outer")):
        (hop,) = with_external_sections((external,), sections)
        assert hop.semantic == chain, sections
    assert with_external_sections((external,), [])[0].semantic == ()
    for sections in (None, "a string", ["a", 1], {"a": "b"}):
        assert with_external_sections((external,), sections) == (external,)
    known = dataclasses.replace(
        external, semantic=(NeedSourceSemantic(kind="section", name="given"),)
    )
    assert with_external_sections((known,), ["other"]) == (known,)
    assert with_external_sections((PAGE_A,), ["other"]) == (PAGE_A,)


# --- the project ---------------------------------------------------------------------


def _build(
    make_app: Callable[..., SphinxTestApp],
    srcdir: Path,
    titles: dict[str, str] | None = None,
    **kwargs: Any,
) -> dict[str, tuple[NeedSourceHop, ...]]:
    """Build the project, and return every need's hops (and fill ``titles``, if given)."""
    app = make_app("html", srcdir=srcdir, **kwargs)
    try:
        app.build()
        assert_no_warnings(app)
        if titles is not None:
            titles.update(
                (need_id, need["title"])
                for need_id, need in SphinxNeedsData(app.env).get_needs_view().items()
            )
        return {
            need_id: need.source.hops
            for need_id, need in SphinxNeedsData(app.env).get_needs_view().items()
        }
    finally:
        app.cleanup()


def _compact(hop: NeedSourceHop) -> str:
    """One hop on one line, for a snapshot that reads with the files.

    ``kind [document] root:path:start-end | url (language) :: semantic, ...``
    """
    parts = [hop.kind]
    if hop.document is not None:
        parts.append(f"[{hop.document}]")
    if (physical := hop.physical) is not None:
        if physical.url is not None:
            parts.append(physical.url)
        else:
            where = f"{physical.root}:{physical.path}"
            if physical.start_line is not None:
                where += f":{physical.start_line}-{physical.end_line}"
            parts.append(where)
    if hop.language is not None:
        parts.append(f"({hop.language})")
    if hop.origin is not None:
        parts.append(f"origin={hop.origin}")
    if hop.semantic is not None:
        parts.append(
            ":: "
            + " > ".join(
                f"{entry.kind} {entry.name!r}"
                + "".join(f" {key}={value!r}" for key, value in entry.extras)
                for entry in hop.semantic
            )
        )
    return " ".join(parts)


def _copy(tmp_path: Path) -> Path:
    """A copy of the project; return its source directory."""
    shutil.copytree(PROJECT, tmp_path / "project")
    return tmp_path / "project" / "docs"


def test_the_hops_of_every_need(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, snapshot: SnapshotAssertion
):
    """Every producer's hops, on a project with each case the walk and the lines meet.

    Read with the files: ``REQ_AX`` is written on line 4 of ``frag/a.rst``, which
    ``inc_host.rst`` includes, so its first hop is that file's, and the page hop has no
    line; ``REQ_BX`` is in ``frag/b.rst``, which ``frag/a.rst`` includes: its hops are
    ``frag/b.rst`` with the need's lines, then ``frag/a.rst`` with none, read from
    docutils' ``document.include_log``, then the page. The service and the import
    have their directive's true line, not the parser's (``rst_prolog`` shifts it by 4).
    ``REQ_CFX`` is in a C function, whose ``desc_name`` wraps a ``desc_sig_name``: the
    semantic location names it, and its ``signature`` extra is what the need's
    ``signature`` is projected from. ``REQ_DOCSTRINGX`` is in a docstring: a ``code`` hop of the module's file,
    with no line, which names the function in sphinx-codelinks' Python vocabulary
    (``test_need_source_autodoc.py`` pins each case). ``REQ_MDINCX`` is in a MyST
    include, whose lines myst-parser before 5.2 reports one late: no line.
    """
    titles: dict[str, str] = {}
    hops = _build(make_app, _copy(tmp_path), titles, freshenv=True)
    by_title = {title: need_id for need_id, title in titles.items()}
    assert {
        key: [_compact(h) for h in value] for key, value in hops.items()
    } == snapshot

    def lines(need_id: str) -> list[tuple[str | None, int | None, int | None]]:
        return [
            (h.physical.path, h.physical.start_line, h.physical.end_line)
            if h.physical
            else (None, None, None)
            for h in hops[need_id]
        ]

    assert lines("REQ_HOST1X") == [("inc_host.rst", 4, 7)]
    assert lines("REQ_AX") == [("frag/a.rst", 4, 7), ("inc_host.rst", None, None)]
    assert lines("REQ_BX") == [
        ("frag/b.rst", 1, 2),
        ("frag/a.rst", None, None),
        ("inc_host.rst", None, None),
    ]
    assert lines("REQ_L1X") == [
        ("frag/b.rst", 7, 8),
        ("frag/a.rst", None, None),
        ("inc_host.rst", None, None),
    ]
    assert lines("SVC_A") == [
        (None, None, None),
        ("frag/a.rst", 10, 10),
        ("inc_host.rst", None, None),
    ]
    assert lines("I1") == [("imp.json", None, None), ("imp.rst", 7, 7)]
    assert lines("REQ_MDX") == [("mdpage.md", 11, None)]
    assert lines("REQ_MDL1X") == [("mdpage.md", 29, 29)]
    assert lines("REQ_MDINCX") == [("frag/c.md", None, None), ("mdpage.md", None, None)]
    assert lines("REQ_DOCSTRINGX") == [
        ("../outside/source_hops_module.py", None, None),
        ("autodoc_page.rst", None, None),
    ]
    # an include's slice: the line is the file's, the slice's start in it recovered
    # from the include's options (#2428; it was no line)
    assert lines("REQ_STARTAFTERX") == [
        ("frag/after.rst", 5, 6),
        ("lines.rst", None, None),
    ]
    assert lines("REQ_STARTLINEX") == [
        ("frag/from_line.rst", 4, 5),
        ("lines.rst", None, None),
    ]
    # the text the parser numbered is not the file's: no line, never a guessed one
    assert lines("REQ_SRCREADX") == [("srcread.rst", None, None)]
    assert lines("REQ_COLON2X") == [("mdnest.md", None, None)]
    assert lines("REQ_COLON3X") == [("mdnest.md", None, None)]
    # ... and where the file holds the text, its line
    assert lines("REQ_GRIDX") == [("lines.rst", 13, 14)]
    assert lines("REQ_QUOTEX") == [("mdnest.md", 17, None)]
    # in a slice, the file's lines (#2428): ``.. req:: Alpha`` and ``:id: REQ_HIT_A``
    # on 4-5, where the slice's own count claimed lines 1-2 (``.. req:: Alpha beta``,
    # ``:id: REQ_HIT_AB``), which hold them only as part of a line
    assert lines("REQ_HIT_A") == [
        ("frag/hit.rst", 4, 5),
        ("lines.rst", None, None),
    ]
    # a source-read expansion inside a need's body and a list2need item: the first line
    # holds, a later one does not
    assert lines("REQ_EXPANDX") == [("srcread2.rst", None, None)]
    assert lines("REQ_EXPANDITEMX") == [("srcread3.rst", None, None)]
    # MyST: a need whose body opens another need's fence at once is not given the inner
    # fence's line (the title differs) ...
    assert lines(by_title["outer"]) == [("mdnest.md", None, None)]
    assert lines(by_title["outer three"]) == [("mdnest.md", None, None)]
    # ... except inside an identical twin (same name and title): a KNOWN GAP, the outer
    # takes the inner's fence line, 39, where it is written on 38
    (twin,) = (i for i, t in titles.items() if t == "twin" and i != "REQ_TWIN_INNERX")
    assert lines(twin) == [("mdnest.md", 39, None)]
    # ... while in rst, a slice after an example of the directive (a literal block, then
    # the slice after ``MARK``) gives the need its own lines, 8-9, where the slice's count
    # took the example's, 3-4 (#2428)
    assert lines("REQ_X_TWIN") == [("frag/twin.rst", 8, 9), ("lines.rst", None, None)]
    # lines as docutils numbers them: a form feed, tabs at the documents' tab_width 4
    # (an internal tab in the title, an indenting one), a BOM
    assert lines("REQ_FORMFEEDX") == [("formfeed.rst", 8, 11)]
    assert lines("REQ_TABX") == [("tabs.rst", 4, 7)]
    assert lines("REQ_BOMX") == [("bom.rst", 1, 2)]
    assert lines("REQ_BOMMDX") == [("bommd.md", 1, None)]
    # a line block in the body: its ``|`` is the text's, not a table cell's border
    assert lines("REQ_LINEBLOCKX") == [("p1.rst", 10, 14)]
    # a bullet, and a list table's bullets, before the directive
    assert lines("REQ_LISTITEMX") == [("lines.rst", 20, 21)]
    assert lines("REQ_LISTTABLEX") == [("lines.rst", 25, 26)]
    # outside the source directory, a ``..`` path
    assert lines("REQ_OUTSIDEX") == [
        ("../outside/readme.rst", 4, 5),
        ("lines.rst", None, None),
    ]
    assert lines("REQ_DOCSTRINGX")[0] == (
        "../outside/source_hops_module.py",
        None,
        None,
    )
    # a docstring's code hop speaks sphinx-codelinks' Python vocabulary: the language's
    # name and the in-file qualified name, no module prefix (it was ``.py`` and
    # ``py:docstring 'source_hops_module.documented'``)
    docstring = hops["REQ_DOCSTRINGX"][0]
    assert (docstring.language, docstring.semantic) == (
        "python",
        (
            NeedSourceSemantic(
                kind="function",
                name="documented",
                extras=(("qualified_name", "documented"),),
            ),
        ),
    )
    # through the API: the page's file, recorded by create_need with no line, walked
    assert hops["REQ_APIX"] == (
        NeedSourceHop(
            kind="page",
            document="p2",
            physical=NeedSourcePhysical(root="srcdir", path="p2.rst"),
            language=".rst",
            semantic=(
                NeedSourceSemantic(kind="section", name="Page 2"),
                NeedSourceSemantic(kind="section", name="Sec"),
            ),
        ),
    )
    # an external need: its page on the other site, and its sections there
    assert hops["EXT_X1"] == (
        NeedSourceHop(
            kind="external",
            physical=NeedSourcePhysical(url="http://example.org/remote/page.html#X1"),
            semantic=(
                NeedSourceSemantic(kind="section", name="Remote top"),
                NeedSourceSemantic(kind="section", name="Remote sec"),
            ),
        ),
    )

    def semantic(need_id: str) -> list[tuple[str, str]]:
        placement = hops[need_id][-1].semantic
        assert placement is not None
        return [(entry.kind, entry.name) for entry in placement]

    assert semantic("REQ_CFX") == [("section", "Domains"), ("c:function", "cfunc")]
    assert semantic("REQ_CPPMX") == [
        ("section", "Domains"),
        ("cpp:class", "Widget"),
        ("cpp:function", "run"),
    ]
    assert semantic("REQ_PYMX") == [
        ("section", "Domains"),
        ("py:class", "Klass"),
        ("py:method", "meth"),
    ]
    assert semantic("REQ_AX") == [("section", "Host"), ("section", "Frag A section")]
    # a hidden need first in its container: the semantic location holds where it is,
    # and the fence holds the legacy values to it (#2398)
    assert semantic("REQ_HIDONLYX") == [("section", "Hidden")]
    assert semantic("REQ_HIDFUNCX") == [
        ("section", "Hidden"),
        ("py:function", "hidden_f"),
    ]


def _needs(
    make_app: Callable[..., SphinxTestApp], srcdir: Path, **kwargs: Any
) -> dict[str, NeedItem]:
    """Build the project at ``srcdir`` with no warning, and return every need."""
    app = make_app("html", srcdir=srcdir, freshenv=True, **kwargs)
    try:
        app.build()
        assert_no_warnings(app)
        return dict(SphinxNeedsData(app.env).get_needs_view().items())
    finally:
        app.cleanup()


#: a host, three reStructuredText includes deep (the innermost a slice, a ``list2need``
#: in it), and a MyST page: two MyST includes deep, and two reStructuredText ones in an
#: ``eval-rst`` block
NESTED_FILES = {
    "conf.py": (
        'extensions = ["sphinx_needs", "myst_parser"]\n'
        'source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n'
        'exclude_patterns = ["frag/**", "_build"]\n'
    ),
    "index.rst": (
        "Host\n====\n\n.. toctree::\n\n   mdpage\n\n.. include:: frag/a.rst\n\n"
        ".. req:: In the host after\n   :id: NEST_HOST\n"
    ),
    "frag/a.rst": (
        ".. req:: In A\n   :id: NEST_A\n\n.. include:: frag/b.rst\n\n"
        ".. req:: In A after B\n   :id: NEST_A_AFTER\n"
    ),
    "frag/b.rst": (
        ".. req:: In B\n   :id: NEST_B\n\n.. include:: frag/c.rst\n   :start-after: MARK\n"
    ),
    "frag/c.rst": (
        "Not kept.\n\nMARK\n\n.. req:: In C\n   :id: NEST_C\n\n.. list2need::\n"
        "   :types: req\n\n   * (NEST_L) A list need in C\n"
    ),
    "mdpage.md": (
        "# MD\n\n```{include} frag/m1.md\n```\n\n"
        "```{eval-rst}\n.. include:: frag/a2.rst\n```\n"
    ),
    "frag/m1.md": "```{include} frag/m2.md\n```\n",
    "frag/m2.md": "```{req} In M2\n:id: NEST_M2\n```\n",
    "frag/a2.rst": ".. include:: frag/b2.rst\n",
    "frag/b2.rst": ".. req:: In B2\n   :id: NEST_B2\n",
}


def test_a_nested_include_records_each_file_it_passes_through(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """Between the innermost file and the page, one ``file`` hop per include the text
    passed through, innermost first: its path, no line, no semantic location, its
    suffix. They are read from docutils' ``document.include_log``, so a sliced include
    in the chain is one too, and so are reStructuredText includes in a MyST page's
    ``eval-rst``. myst-parser's own ``{include}`` logs nothing there: a MyST include
    chain records its innermost file alone (a known gap)."""
    srcdir = tmp_path / "project"
    for name, text in NESTED_FILES.items():
        (srcdir / name).parent.mkdir(parents=True, exist_ok=True)
        (srcdir / name).write_text(text, encoding="utf-8")
    needs = _needs(make_app, srcdir)
    a, b = "file srcdir:frag/a.rst (.rst)", "file srcdir:frag/b.rst (.rst)"
    host = "page [index] srcdir:index.rst (.rst) :: section 'Host'"
    assert {
        need_id: [_compact(hop) for hop in need.source.hops]
        for need_id, need in needs.items()
    } == {
        "NEST_HOST": ["page [index] srcdir:index.rst:10-11 (.rst) :: section 'Host'"],
        "NEST_A": ["file srcdir:frag/a.rst:1-2 (.rst)", host],
        "NEST_A_AFTER": ["file srcdir:frag/a.rst:6-7 (.rst)", host],
        "NEST_B": ["file srcdir:frag/b.rst:1-2 (.rst)", a, host],
        "NEST_C": ["file srcdir:frag/c.rst:5-6 (.rst)", b, a, host],
        "NEST_L": ["file srcdir:frag/c.rst:11-11 (.rst)", b, a, host],
        "NEST_M2": [
            "file srcdir:frag/m2.md (.md)",
            "page [mdpage] srcdir:mdpage.md (.md) :: section 'MD'",
        ],
        "NEST_B2": [
            "file srcdir:frag/b2.rst:1-2 (.rst)",
            "file srcdir:frag/a2.rst (.rst)",
            "page [mdpage] srcdir:mdpage.md (.md) :: section 'MD'",
        ],
    }
    # the legacy keys read the innermost hop and the page, as they did
    assert (needs["NEST_C"]["docname"], needs["NEST_C"]["lineno"]) == ("index", 5)


def test_a_need_created_on_its_page_records_the_page_s_path(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """``add_need``'s default source, ``NeedItemSource.on_page``, gives a page hop with
    no path; ``create_need`` records the page's path on it, and its suffix, with no
    line: the line the caller gives is a parser line, not one checked in the file. The
    need's ``lineno`` is the one given, as it was."""
    needs = _needs(make_app, _copy(tmp_path))
    (page,) = needs["REQ_APIX"].source.hops
    assert page == NeedSourceHop(
        kind="page",
        document="p2",
        physical=NeedSourcePhysical(root="srcdir", path="p2.rst"),
        language=".rst",
        semantic=(
            NeedSourceSemantic(kind="section", name="Page 2"),
            NeedSourceSemantic(kind="section", name="Sec"),
        ),
    )
    assert needs["REQ_APIX"]["lineno"] == 15


def test_an_external_need_s_hop_carries_its_upstream_sections(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The record's ``sections`` (innermost first) are the ``external`` hop's semantic
    location, outermost first; the legacy ``sections`` keeps the record's value and
    order, and ``signature`` stays a field, never a hop's."""
    needs = _needs(make_app, _copy(tmp_path))
    need = needs["EXT_X1"]
    assert need.source.hops == (
        NeedSourceHop(
            kind="external",
            physical=NeedSourcePhysical(url="http://example.org/remote/page.html#X1"),
            semantic=(
                NeedSourceSemantic(kind="section", name="Remote top"),
                NeedSourceSemantic(kind="section", name="Remote sec"),
            ),
        ),
    )
    assert need["sections"] == ("Remote sec", "Remote top")
    assert need["signature"] == "remote_sig"
    (hop,) = need.source.hops
    assert project_legacy(hop.semantic or ()) == (tuple(need["sections"]), None)


def test_a_sliced_include_gives_the_file_lines(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The needs of ``lines.rst``'s sliced includes record the lines they are written
    on in their files, and their file hops those lines (#2428)."""
    app = make_app("html", srcdir=_copy(tmp_path), freshenv=True)
    try:
        app.build()
        assert_no_warnings(app)
        needs = SphinxNeedsData(app.env).get_needs_view()

        def lines(need_id: str) -> tuple[int | None, list[tuple[Any, ...]]]:
            return needs[need_id]["lineno"], [
                (h.physical.path, h.physical.start_line, h.physical.end_line)
                for h in needs[need_id].source.hops
                if h.physical is not None
            ]

        assert lines("REQ_STARTAFTERX") == (
            5,
            [("frag/after.rst", 5, 6), ("lines.rst", None, None)],
        )
        assert lines("REQ_STARTLINEX") == (
            4,
            [("frag/from_line.rst", 4, 5), ("lines.rst", None, None)],
        )
        assert lines("REQ_HIT_A") == (
            4,
            [("frag/hit.rst", 4, 5), ("lines.rst", None, None)],
        )
        assert lines("REQ_X_TWIN") == (
            8,
            [("frag/twin.rst", 8, 9), ("lines.rst", None, None)],
        )
    finally:
        app.cleanup()


#: a needimport and a needservice behind ``rst_prolog`` on a plain page, below an
#: include, inside an include and inside a sliced include; the imported needs' content
#: and ``pre_template``, and the service's content, each carry an unknown role, so the
#: warnings read off where their text is parsed
IMPORT_SERVICE_FILES = {
    "conf.py": (
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
        'sys.modules.pop("lines_service", None)\n'
        'extensions = ["sphinx_needs", "lines_service"]\n'
        'needs_template_folder = "needs_templates"\n'
        'exclude_patterns = ["frag/**", "_build"]\n'
        'rst_prolog = """\n.. |p1| replace:: P1\n\n.. |p2| replace:: P2\n"""\n'
    ),
    "lines_service.py": (
        "from sphinx_needs.data import SphinxNeedsData\n"
        "from sphinx_needs.services.base import BaseService\n\n\n"
        "class LinesService(BaseService):\n"
        "    options = []\n\n"
        "    def __init__(self, app, name, config, **kwargs):\n"
        "        super().__init__()\n\n"
        "    def request_from_directive(self, directive):\n"
        "        page = directive.env.docname.upper()\n"
        '        return [{"id": f"SVC_{page}", "title": "service need", "type": "req",\n'
        '                 "content": "service body :unknown-svc:`x`"}]\n\n'
        "    def request(self, options):\n"
        "        return []\n\n"
        "    def debug(self, options):\n"
        "        return {}\n\n\n"
        "def _register(app, env, docnames):\n"
        "    services = SphinxNeedsData(env).get_or_create_services()\n"
        '    if "lines" not in services.services:\n'
        '        services.register("lines", LinesService)\n\n\n'
        "def setup(app):\n"
        '    app.connect("env-before-read-docs", _register)\n'
        '    return {"parallel_read_safe": True, "parallel_write_safe": True}\n'
    ),
    "imp.json": (
        '{"current_version": "1.0", "versions": {"1.0": {"needs": {'
        '"IMP_ONE": {"id": "IMP_ONE", "type": "req", "title": "imported one", '
        '"content": "imported body :unknown-imp:`x`"}, '
        '"IMP_TWO": {"id": "IMP_TWO", "type": "req", "title": "imported two", '
        '"content": "plain", "pre_template": "bad"}}}}}\n'
    ),
    "needs_templates/bad.need": ":unknown-tpl:`t` pre template of {{id}}\n",
    "index.rst": (
        "Lines\n=====\n\n.. toctree::\n\n   plain\n   below\n   inside\n   sliced\n"
    ),
    "plain.rst": (
        "Plain\n=====\n\n.. needimport:: /imp.json\n   :id_prefix: PL_\n\n"
        ".. needservice:: lines\n"
    ),
    "below.rst": (
        "Below\n=====\n\n.. include:: frag/above.rst\n\n"
        ".. needimport:: /imp.json\n   :id_prefix: BE_\n\n.. needservice:: lines\n"
    ),
    "frag/above.rst": "one\n\ntwo\n\nthree\n\nfour\n",
    "inside.rst": "Inside\n======\n\ntext\n\n.. include:: frag/inside.rst\n",
    "frag/inside.rst": (
        "Fragment\n--------\n\ntext\n\n.. needimport:: /imp.json\n   :id_prefix: IN_\n\n"
        ".. needservice:: lines\n"
    ),
    "sliced.rst": (
        "Sliced\n======\n\n.. include:: frag/sliced.rst\n   :start-line: 4\n"
    ),
    "frag/sliced.rst": (
        "skipped\n\nskipped\n\nkept\n\n.. needimport:: /imp.json\n   :id_prefix: SL_\n\n"
        ".. needservice:: lines\n"
    ),
}


def test_an_import_and_a_service_record_their_directive_s_line(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A need a ``needimport`` or a ``needservice`` creates records the line its
    directive is written on, in the file it is written in, as a need directive's does
    (#1349): ``rst_prolog``, an include above the directive and the (sliced) include it
    sits in no longer shift it by the lines they insert. It is its own hop's line, and
    it sets no ``lineno_content``. The parser's line still anchors the text parsed for
    the need: the warnings about the needs' content and ``pre_template`` are where they
    were (the parser's own count, which a sliced include offsets)."""
    srcdir = tmp_path / "project"
    for name, text in IMPORT_SERVICE_FILES.items():
        (srcdir / name).parent.mkdir(parents=True, exist_ok=True)
        (srcdir / name).write_text(text, encoding="utf-8")
    app = make_app("html", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        # sphinx 7 writes no ``[docutils]`` type after docutils' own messages
        warnings = [w.removesuffix(" [docutils]") for w in build_warnings(app)]
        # applying a record's pre_template is deprecated (it stops in 10.0): one
        # warning per needimport directive, at the line the directive is written on
        # (as its other warnings, #2463: in a sliced include, the file's own line)
        deprecated = {w for w in warnings if w.endswith("[needs.deprecated]")}
        # an included file's path has the platform's separator
        where = sorted(w.split(": ", 1)[0].replace("\\", "/") for w in deprecated)
        assert where == [
            "<srcdir>/below.rst:6",
            "<srcdir>/frag/inside.rst:6",
            "<srcdir>/frag/sliced.rst:7",
            "<srcdir>/plain.rst:4",
        ]
        warnings = [w for w in warnings if w not in deprecated]
        assert sorted(warnings) == [
            f'<srcdir>/{where}: ERROR: Unknown interpreted text role "{role}".'
            for where, roles in (
                ("below.rst:6", ("unknown-imp", "unknown-tpl")),
                ("below.rst:9", ("unknown-svc",)),
                ("frag/inside.rst:6", ("unknown-imp", "unknown-tpl")),
                ("frag/inside.rst:9", ("unknown-svc",)),
                # the parser counts a slice's lines from its start
                ("frag/sliced.rst:3", ("unknown-imp", "unknown-tpl")),
                ("frag/sliced.rst:6", ("unknown-svc",)),
                ("plain.rst:4", ("unknown-imp", "unknown-tpl")),
                ("plain.rst:7", ("unknown-svc",)),
            )
            for role in roles
        ]
        needs = SphinxNeedsData(app.env).get_needs_view()
        lines = {}
        for need_id, need in needs.items():
            own = need.source.hops[1].physical
            assert own is not None
            assert need["lineno_content"] is None, need_id
            lines[need_id] = (need["lineno"], own.path, own.start_line)
        assert lines == {
            "PL_IMP_ONE": (4, "plain.rst", 4),
            "PL_IMP_TWO": (4, "plain.rst", 4),
            "SVC_PLAIN": (7, "plain.rst", 7),
            "BE_IMP_ONE": (6, "below.rst", 6),
            "BE_IMP_TWO": (6, "below.rst", 6),
            "SVC_BELOW": (9, "below.rst", 9),
            "IN_IMP_ONE": (6, "frag/inside.rst", 6),
            "IN_IMP_TWO": (6, "frag/inside.rst", 6),
            "SVC_INSIDE": (9, "frag/inside.rst", 9),
            "SL_IMP_ONE": (7, "frag/sliced.rst", 7),
            "SL_IMP_TWO": (7, "frag/sliced.rst", 7),
            "SVC_SLICED": (10, "frag/sliced.rst", 10),
        }
    finally:
        app.cleanup()


@pytest.mark.skipif(not parallel_available, reason="Parallel execution not supported")
def test_a_parallel_build_gives_the_same_hops(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The walk runs in the worker that reads the document, and the merge moves whole
    needs: a ``-j 2`` build gives every need the hops a serial build gives it."""
    serial = _build(make_app, _copy(tmp_path / "serial"), freshenv=True)
    parallel = _build(make_app, _copy(tmp_path / "parallel"), freshenv=True, parallel=2)
    assert parallel == serial


def test_an_incremental_build_changes_only_the_edited_pages_hops(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The needs of the pages not read again keep their hops from the environment."""
    srcdir = _copy(tmp_path)
    before = _build(make_app, srcdir, freshenv=True)
    page = srcdir / "p3.rst"
    page.write_text(
        page.read_text(encoding="utf8").replace(
            "Sec\n---\n", "Sec\n---\n\nA paragraph.\n\nNew sub\n~~~~~~~\n"
        ),
        encoding="utf8",
    )
    after = _build(make_app, srcdir, freshenv=False)
    changed = {key for key in before if before[key] != after[key]}
    assert changed == {"REQ_P3X"}
    physical = after["REQ_P3X"][0].physical
    assert physical is not None
    assert (physical.start_line, physical.end_line) == (12, 13)
    placement = after["REQ_P3X"][0].semantic
    assert placement is not None
    assert [entry.name for entry in placement] == ["Page 3", "Sec", "New sub"]
