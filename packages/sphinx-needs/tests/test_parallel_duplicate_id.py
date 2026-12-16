"""A need id created in two documents renders its card once, under ``-j N`` too (#2087).

Serially, the second directive with an id that exists is refused (``needs.create_need``)
and returns no node. Under ``-j N`` two documents read by different workers each create
the need in their own environment; the merge keeps the first one merged and warns
``needs.duplicate_id`` about the other, and the losing document's doctree still holds
its ``Need`` node. That node is rendered only on the document its need is recorded on,
so the card appears once, as in a serial build.

Docnames are read in sorted order, in ``len // 2``-sized chunks under ``-j 2``: with four
padding pages, ``index, pad_0, pad_1`` and ``pad_2, pad_3, page_b``. Sphinx 7 reads in
parallel only above five documents (Sphinx 9 at any count): every ``-j 2`` project here
has six.

That the two definitions are read by different workers is not enough on its own. Sphinx
forks the second worker only after it has handed out the first chunk, and it merges a
worker that has already finished before it forks the next one; a first chunk of three
tiny documents can finish in that gap on a loaded machine, and the second worker then
starts from the merged environment and refuses ``page_b``'s directive as a serial build
does. Which finished worker is merged first is likewise up to the machine. So the ``-j 2``
projects carry a barrier in their ``conf.py`` (see :func:`barrier_conf`): the first chunk
cannot finish before the second is being read, and the chunk that is to merge second
cannot finish before the other one has merged. The assertions still take the winner from
the warning, or check the order the barrier recorded.

A need an extension creates through ``add_need`` with no docname cannot say which worker
created it. The merge reports it when it is dropped unless it is the need already held,
inherited by a worker forked after its chunk was merged; its node names no document,
which is a document all the same, and is rendered only where that is the kept need's.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import pytest
from sphinx.application import Sphinx
from sphinx.util.parallel import parallel_available

from sphinx_needs.api import need as need_api
from sphinx_needs.nodes import Need
from sphinx_needs_testkit import build_warnings

CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
"""

INDEX = """\
Index
=====

.. toctree::

   page_b

.. req:: Title from index
   :id: REQ_DUP

   Content from index.
"""

PAGE_B = """\
Page B
======

.. req:: Title from page_b
   :id: REQ_DUP

   Content from page_b.

.. req:: Only on page_b
   :id: REQ_B

   Content only on page_b.
"""

PADDING = [(Path(f"pad_{n}.rst"), f":orphan:\n\nPad {n}\n=====\n") for n in range(4)]

BARRIER = """
import time
from pathlib import Path

# (first, last) document of each chunk, and the chunk whose merge is to come first
_CHUNKS = @CHUNKS@
_MERGED_FIRST = @MERGED_FIRST@
_TIMEOUT = 60.0


def _flag(app, name):
    # under the doctree directory, so the processes of one build share it and a
    # rebuild finds the flags of the first build (its documents need not wait again)
    path = Path(app.doctreedir, "barrier")
    path.mkdir(parents=True, exist_ok=True)
    return path / name


def _wait(app, name):
    flag = _flag(app, name)
    deadline = time.monotonic() + _TIMEOUT
    while not flag.exists():
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"test barrier: {flag.name!r} not reached in {_TIMEOUT:.0f} s"
            )
        time.sleep(0.005)


def _barrier_read(app, docname, source):
    if app.parallel < 2:
        return
    _flag(app, f"read-{docname}").touch()
    if docname == _CHUNKS[0][0]:
        # the first chunk cannot finish before the second worker has been forked
        _wait(app, f"read-{_CHUNKS[1][0]}")
    second = _CHUNKS[1 - _MERGED_FIRST]
    if docname == second[1]:
        # the chunk that is to merge second finishes only once the other has merged
        _wait(app, f"merged-{_CHUNKS[_MERGED_FIRST][0]}")


def _barrier_merged(app, env, docnames, other):
    for docname in docnames:
        _flag(app, f"merged-{docname}").touch()
    # the chunks in the order the main process merged them, each one sorted (its
    # documents come in no fixed order), for a test to check the barrier held
    with _flag(app, "merges").open("a", encoding="utf-8") as merges:
        merges.write(" ".join(sorted(docnames)) + "\\n")


def _barrier_setup(app):
    app.connect("source-read", _barrier_read)
    app.connect("env-merge-info", _barrier_merged)
"""


def barrier_conf(
    chunks: tuple[tuple[str, str], tuple[str, str]], merged_first: int = 0
) -> str:
    """``conf.py`` code that fixes how a ``-j 2`` read of the project overlaps and merges.

    ``chunks`` names the first and last document of each chunk; the chunk at index
    ``merged_first`` is merged first. A build that does not read in parallel is left
    alone. The code defines ``_barrier_setup(app)``, which the project's ``setup``
    calls; a wait that is not met within a minute fails the build rather than hanging
    the suite.
    """
    return BARRIER.replace("@CHUNKS@", repr(chunks)).replace(
        "@MERGED_FIRST@", repr(merged_first)
    )


# the chunks of every project with ``index``, ``page_b`` and four other documents
CHUNKS = (("index", "pad_1"), ("pad_2", "page_b"))


def merged_chunks(app: Sphinx) -> list[str]:
    """The first document of each chunk, in the order the ``-j 2`` build merged them."""
    merges = Path(app.doctreedir, "barrier", "merges").read_text(encoding="utf-8")
    return [line.split()[0] for line in merges.splitlines()]


def conf(
    chunks: tuple[tuple[str, str], tuple[str, str]] = CHUNKS,
    merged_first: int = 0,
    extra: str = "",
    setup: str = "",
) -> str:
    """The project ``conf.py``: ``CONF``, ``extra``, and the ``-j 2`` barrier."""
    return (
        CONF
        + extra
        + barrier_conf(chunks, merged_first)
        + "\n\ndef setup(app):\n    _barrier_setup(app)\n"
        + setup
    )


FILES = [
    (Path("conf.py"), conf()),
    (Path("index.rst"), INDEX),
    (Path("page_b.rst"), PAGE_B),
    *PADDING,
]

PARALLEL = pytest.mark.skipif(
    not parallel_available, reason="Parallel execution not supported"
)

DUPLICATE = re.compile(
    r"<srcdir>/(index|page_b)\.rst:\d+: WARNING: A need with ID REQ_DUP already "
    r"exists, title: 'Title from (index|page_b)'\. \[needs\.duplicate_id\]"
)
REFUSED = re.compile(
    r"<srcdir>/page_b\.rst:4: WARNING: Need could not be created: A need with ID "
    r"'REQ_DUP' already exists( \(defined at index:\d+\))?\. \[needs\.create_need\]"
)
"""The refusal names where the kept need is defined, when it has a document."""


def serial_and_parallel(
    files: list[tuple[Path, str]], buildername: str = "html"
) -> list[Any]:
    """``test_app`` parameters building ``files`` serially, and with ``-j 2``."""
    return [
        pytest.param(
            {"buildername": buildername, "files": files}, id=f"{buildername}-serial"
        ),
        pytest.param(
            {"buildername": buildername, "files": files, "parallel": 2},
            id=f"{buildername}-j2",
            marks=PARALLEL,
        ),
    ]


def winner_and_loser(warnings: list[str], parallel: bool) -> tuple[str, str]:
    """The document that kept ``REQ_DUP``, and the one that lost it, from the warning.

    Serially ``page_b`` is read second and refused; under ``-j 2`` the merge names the
    loser, which may be either document.
    """
    assert len(warnings) == 1, warnings
    if not parallel:
        assert REFUSED.fullmatch(warnings[0]), warnings[0]
        return "index", "page_b"
    match = DUPLICATE.fullmatch(warnings[0])
    assert match, warnings[0]
    loser, loser_title = match.groups()
    assert loser == loser_title, warnings[0]
    return ("page_b" if loser == "index" else "index"), loser


def needs_by_id(app: Sphinx) -> dict[str, dict[str, Any]]:
    """The needs of the build's ``needs.json``, by id."""
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"]


def page(app: Sphinx, docname: str) -> str:
    return Path(app.outdir, f"{docname}.html").read_text(encoding="utf-8")


def assert_one_card(app: Sphinx, winner: str, loser: str) -> None:
    """``REQ_DUP`` renders once, on the winner's page, from the winner's directive."""
    needs = needs_by_id(app)
    assert needs["REQ_DUP"]["docname"] == winner
    assert needs["REQ_DUP"]["title"] == f"Title from {winner}"
    pages = {docname: page(app, docname) for docname in ("index", "page_b")}
    assert {d: html.count('id="REQ_DUP"') for d, html in pages.items()} == {
        winner: 1,
        loser: 0,
    }
    assert pages[winner].count(f"Content from {winner}.") == 1
    assert f"Content from {loser}." not in pages[winner] + pages[loser]
    assert pages["page_b"].count('id="REQ_B"') == 1


@pytest.mark.parametrize(
    ("test_app", "kept"),
    [
        *[
            pytest.param(*param.values, "index", id=param.id, marks=param.marks)
            for param in serial_and_parallel(FILES)
        ],
        pytest.param(
            {
                "buildername": "html",
                "files": [(Path("conf.py"), conf(merged_first=1)), *FILES[1:]],
                "parallel": 2,
            },
            "page_b",
            id="html-j2-page_b-merged-first",
            marks=PARALLEL,
        ),
    ],
    indirect=["test_app"],
)
def test_a_duplicate_id_renders_once(test_app: Sphinx, kept: str):
    """One warning, one need, one card: on the page whose need the build kept.

    Under ``-j 2`` the barrier merges ``index``'s chunk first, or ``page_b``'s: either
    document can be the one that keeps the need.
    """
    app = test_app
    app.build()
    winner, loser = winner_and_loser(build_warnings(app), app.parallel > 1)
    assert winner == kept
    assert list(needs_by_id(app)) == ["REQ_B", "REQ_DUP"]
    assert_one_card(app, winner, loser)


ASSEMBLED = [
    *serial_and_parallel(FILES, "singlehtml"),
    *serial_and_parallel(FILES, "latex"),
]


@pytest.mark.parametrize("test_app", ASSEMBLED, indirect=True)
def test_a_duplicate_id_renders_once_in_an_assembled_document(test_app: Sphinx):
    """``singlehtml`` and ``latex`` resolve ONE tree, assembled from every document.

    ``doctree-resolved`` fires once for it, with the root document's name, so the
    document a need node was written in has to come from the node itself: a rule on
    the name the event passes would render both copies or neither, and would drop
    ``REQ_B``, which is not duplicated at all.
    """
    app = test_app
    app.build()
    winner, loser = winner_and_loser(build_warnings(app), app.parallel > 1)
    if app.builder.name == "singlehtml":
        output = Path(app.outdir, "index.html").read_text(encoding="utf-8")
        assert output.count('id="REQ_DUP"') == 1
        assert output.count('id="REQ_B"') == 1
    else:
        (tex,) = Path(app.outdir).glob("*.tex")
        # LaTeX escapes the underscore of ``page_b``
        output = tex.read_text(encoding="utf-8").replace(r"\_", "_")
    assert output.count(f"Title from {winner}") == 1
    assert output.count(f"Content from {winner}.") == 1
    assert f"Content from {loser}." not in output
    assert output.count("Content only on page_b.") == 1


ROOT_LOSER_CONF = conf(
    (("aa", "pad_1"), ("pad_2", "zz_root")),
    extra='root_doc = "zz_root"\n'
    'latex_documents = [("zz_root", "project.tex", "Project", "Author", "manual")]\n',
)

ROOT_LOSER_FILES = [
    (Path("conf.py"), ROOT_LOSER_CONF),
    (
        Path("zz_root.rst"),
        INDEX.replace("Index\n=====", "Root\n====")
        .replace("page_b", "aa")
        .replace("from index", "from zz_root"),
    ),
    (Path("aa.rst"), PAGE_B.split("\n.. req:: Only on")[0].replace("page_b", "aa")),
    *PADDING,
]


@pytest.mark.parametrize(
    "test_app",
    [
        *serial_and_parallel(ROOT_LOSER_FILES, "singlehtml"),
        *serial_and_parallel(ROOT_LOSER_FILES, "latex"),
    ],
    indirect=True,
)
def test_the_root_document_loses_in_an_assembled_document(test_app: Sphinx):
    """The root document's own copy is the one dropped, when its need was not kept.

    The root sorts last here, so it is read after ``aa`` serially, and refused; under
    ``-j 2`` it is in the second chunk (``aa, pad_0, pad_1`` and ``pad_2, pad_3,
    zz_root``), which the barrier merges second.
    """
    app = test_app
    app.build()
    winner, loser = "aa", "zz_root"
    if app.parallel > 1:
        expected = (
            "<srcdir>/zz_root.rst:8: WARNING: A need with ID REQ_DUP already exists, "
            "title: 'Title from zz_root'. [needs.duplicate_id]"
        )
    else:
        expected = (
            "<srcdir>/zz_root.rst:8: WARNING: Need could not be created: "
            "A need with ID 'REQ_DUP' already exists (defined at aa:4). "
            "[needs.create_need]"
        )
    assert build_warnings(app) == [expected]
    if app.builder.name == "singlehtml":
        output = Path(app.outdir, "zz_root.html").read_text(encoding="utf-8")
        assert output.count('id="REQ_DUP"') == 1
    else:
        output = Path(app.outdir, "project.tex").read_text(encoding="utf-8")
        output = output.replace(r"\_", "_")
    assert output.count(f"Title from {winner}") == 1
    assert output.count(f"Content from {winner}.") == 1
    assert f"Content from {loser}." not in output


# A directive creating its need through the API with no docname, as ``add_need`` allows.
# Its argument is the need's title. A need ``add_need`` refuses is reported as an
# extension would report it, where the directive is written: serially, the second
# ``REQ_DUP`` is refused at creation.
NO_DOCNAME_DIRECTIVE = """
from docutils.parsers.rst import Directive
from sphinx.util import logging

from sphinx_needs.api import InvalidNeedException, add_need

_LOGGER = logging.getLogger("no_docname")


class NoDocname(Directive):
    has_content = True
    required_arguments = 1
    final_argument_whitespace = True

    def run(self):
        env = self.state.document.settings.env
        try:
            return add_need(
                env.app,
                self.state,
                None,
                self.lineno,
                "req",
                self.arguments[0],
                id="REQ_DUP",
                content="\\n".join(self.content),
            )
        except InvalidNeedException as err:
            _LOGGER.warning(
                f"Extension could not create the need: {err.message}",
                location=(env.docname, self.lineno),
            )
            return []
"""

NO_DOCNAME_SETUP = '    app.add_directive("no-docname", NoDocname)\n'


def no_docname_files(
    merged_first: int,
    *,
    index: str = "api",
    page_b: str = "req",
    pads: int = 4,
    chunks: tuple[tuple[str, str], tuple[str, str]] = CHUNKS,
) -> list[tuple[Path, str]]:
    """A project whose ``index`` and ``page_b`` each create ``REQ_DUP``.

    Each document creates it with a ``req`` directive, or through the API with no
    docname (``"api"``), at the same line.
    """

    def api(text: str, docname: str) -> str:
        return text.replace(
            f".. req:: Title from {docname}\n   :id: REQ_DUP\n",
            f".. no-docname:: Title from {docname}\n",
        )

    return [
        (
            Path("conf.py"),
            conf(
                chunks,
                merged_first,
                extra=NO_DOCNAME_DIRECTIVE,
                setup=NO_DOCNAME_SETUP,
            ),
        ),
        (Path("index.rst"), api(INDEX, "index") if index == "api" else INDEX),
        (Path("page_b.rst"), api(PAGE_B, "page_b") if page_b == "api" else PAGE_B),
        *[(Path(f"pad_{n}.rst"), f":orphan:\n\nPad {n}\n=====\n") for n in range(pads)],
    ]


def no_docname_params(cells: list[tuple[Any, ...]], **layout: str) -> list[Any]:
    """Parameters ``(test_app, merged_first, *cell)``: the layout built serially, then
    under ``-j 2`` with ``index``'s chunk merged first, then with ``page_b``'s.

    ``merged_first`` is the first document of the chunk the barrier merges first
    (``None`` serially); each of the three ``cells`` adds its own values.
    """
    builds = [
        ({"buildername": "html", "files": no_docname_files(0, **layout)}, None),
        *[
            (
                {
                    "buildername": "html",
                    "files": no_docname_files(merged_first, **layout),
                    "parallel": 2,
                },
                CHUNKS[merged_first][0],
            )
            for merged_first in (0, 1)
        ],
    ]
    ids = ["html-serial", "html-j2-index-merged-first", "html-j2-page_b-merged-first"]
    return [
        pytest.param(
            build, merged_first, *cell, id=id_, marks=PARALLEL if merged_first else ()
        )
        for (build, merged_first), cell, id_ in zip(builds, cells, ids, strict=True)
    ]


def cards(app: Sphinx) -> dict[str, int]:
    """How many cards of ``REQ_DUP`` each of ``index`` and ``page_b`` shows."""
    return {d: page(app, d).count('id="REQ_DUP"') for d in ("index", "page_b")}


def assert_merged_first(app: Sphinx, merged_first: str | None) -> None:
    """The build merged the chunk the barrier was to merge first, or read serially."""
    if merged_first is None:
        assert app.parallel < 2
    else:
        assert app.parallel == 2
        assert merged_chunks(app)[0] == merged_first, merged_chunks(app)


#: the duplicate the merge reports when the need it drops has no document
UNLOCATED = (
    "WARNING: A need with ID REQ_DUP already exists, title: 'Title from {}'. "
    "[needs.duplicate_id]"
)


@pytest.mark.parametrize(
    ("test_app", "merged_first", "kept"),
    no_docname_params([("index",), ("index",), ("page_b",)]),
    indirect=["test_app"],
)
def test_a_kept_need_without_a_docname_renders_once(
    test_app: Sphinx, merged_first: str | None, kept: str
):
    """``index`` creates ``REQ_DUP`` with no docname, ``page_b`` with a ``req``.

    When the docname-less need is kept, ``page_b``'s node names ``page_b``, which is
    not the kept need's document (``None``), so it is not rendered. When ``page_b``'s
    chunk is merged first, the docname-less need is the one dropped: the merge warns
    about it with no location (it has no document), and its node, whose document
    (``None``) is not the kept need's either, is not rendered (#2121).
    """
    app = test_app
    app.build()
    assert_merged_first(app, merged_first)
    warnings = build_warnings(app)
    needs = needs_by_id(app)
    pages = {docname: page(app, docname) for docname in ("index", "page_b")}
    assert pages["page_b"].count('id="REQ_B"') == 1
    if kept == "page_b":
        assert warnings == [UNLOCATED.format("index")]
        assert needs["REQ_DUP"]["docname"] == "page_b"
        assert cards(app) == {"index": 0, "page_b": 1}
        assert pages["page_b"].count("Content from page_b.") == 1
        assert "Content from index." not in pages["index"] + pages["page_b"]
        return
    assert winner_and_loser(warnings, app.parallel > 1) == ("index", "page_b")
    assert needs["REQ_DUP"]["docname"] is None
    assert cards(app) == {"index": 1, "page_b": 0}
    assert "Content from page_b." not in pages["index"] + pages["page_b"]


@pytest.mark.parametrize(
    ("test_app", "merged_first", "kept", "expected"),
    no_docname_params(
        [
            (
                "index",
                "<srcdir>/page_b.rst:4: WARNING: Extension could not create the need: "
                "A need with ID 'REQ_DUP' already exists (defined at index:8).",
            ),
            ("index", UNLOCATED.format("page_b")),
            (
                "page_b",
                "<srcdir>/index.rst:8: WARNING: A need with ID REQ_DUP already exists, "
                "title: 'Title from index'. [needs.duplicate_id]",
            ),
        ],
        index="req",
        page_b="api",
    ),
    indirect=["test_app"],
)
def test_a_lost_need_without_a_docname_is_dropped(
    test_app: Sphinx, merged_first: str | None, kept: str, expected: str
):
    """``index`` creates ``REQ_DUP`` with a ``req``, ``page_b`` with no docname.

    Serially ``add_need`` refuses ``page_b``'s need and the extension reports it. Under
    ``-j 2``, with ``index``'s chunk merged first, the merge drops the docname-less
    need: it is reported, without a location, and its card is not rendered (#2121),
    so the build shows one need, one card and one warning, as the serial build does.
    With ``page_b``'s chunk merged first, the docname-less need is kept and
    ``index``'s copy is reported where it is written.
    """
    app = test_app
    app.build()
    assert_merged_first(app, merged_first)
    assert build_warnings(app) == [expected]
    loser = "page_b" if kept == "index" else "index"
    needs = needs_by_id(app)
    assert needs["REQ_DUP"]["docname"] == (None if kept == "page_b" else "index")
    assert needs["REQ_DUP"]["title"] == f"Title from {kept}"
    assert cards(app) == {kept: 1, loser: 0}
    pages = {docname: page(app, docname) for docname in ("index", "page_b")}
    assert pages[kept].count(f"Content from {kept}.") == 1
    assert f"Content from {loser}." not in pages["index"] + pages["page_b"]
    assert pages["page_b"].count('id="REQ_B"') == 1


@pytest.mark.parametrize(
    ("test_app", "merged_first"),
    [
        pytest.param(
            {"buildername": "html", "files": no_docname_files(0, pads=5)},
            None,
            id="html-serial",
        ),
        pytest.param(
            {
                "buildername": "html",
                # seven documents: chunks ``index, pad_0, pad_1``, ``pad_2, pad_3,
                # pad_4`` and ``page_b``
                "files": no_docname_files(
                    0, pads=5, chunks=(("index", "pad_1"), ("pad_2", "pad_4"))
                ),
                "parallel": 2,
            },
            "index",
            id="html-j2",
            marks=PARALLEL,
        ),
    ],
    indirect=["test_app"],
)
def test_an_inherited_need_without_a_docname_is_not_reported(
    test_app: Sphinx, merged_first: str | None
):
    """A worker forked after the docname-less need was merged holds it too, and that
    copy is not a duplicate.

    Under ``-j 2`` seven documents make three chunks, and Sphinx starts the third
    worker (``page_b``) only once one of the first two has been merged; the barrier
    merges ``index``'s first, so that worker starts from an environment that holds the
    docname-less ``REQ_DUP``. Its ``req`` is refused at creation, exactly as serially,
    and at its merge it hands back the need it inherited, which is the need already
    held: the merge must not report it. A need with no document cannot say which
    worker created it; the inherited copy is equal to the held need, a worker's own
    duplicate is not, unless the two are equal in every field (see
    :func:`test_two_equal_needs_without_a_docname_in_two_workers`). That ``page_b``'s worker inherited the need is shown by the
    refusal itself, which it can only give if it did.
    """
    app = test_app
    app.build()
    assert_merged_first(app, merged_first)
    if merged_first:
        assert sorted(merged_chunks(app)[1:]) == ["pad_2", "page_b"]
    assert build_warnings(app) == [
        "<srcdir>/page_b.rst:4: WARNING: Need could not be created: A need with ID "
        "'REQ_DUP' already exists. [needs.create_need]"
    ]
    needs = needs_by_id(app)
    assert needs["REQ_DUP"]["docname"] is None
    assert needs["REQ_DUP"]["title"] == "Title from index"
    assert cards(app) == {"index": 1, "page_b": 0}


@pytest.mark.parametrize(
    ("test_app", "merged_first", "kept"),
    no_docname_params([("index",), ("index",), ("page_b",)], page_b="api"),
    indirect=["test_app"],
)
def test_two_needs_without_a_docname_in_two_workers(
    test_app: Sphinx, merged_first: str | None, kept: str
):
    """A KNOWN LIMIT, pinned as it is: both documents create ``REQ_DUP`` with no
    docname.

    Serially the second ``add_need`` is refused and the extension reports it: one card.
    Under ``-j 2`` the merge keeps one need and reports the other (without a location),
    but BOTH cards are rendered: each node names the document ``None``, which is the
    kept need's, so neither can be told from the kept need's own. Telling them apart
    would need the document that created the kept need recorded beside it, which no
    need with no docname has. This is what the build does, not what it should do.
    """
    app = test_app
    app.build()
    assert_merged_first(app, merged_first)
    warnings = build_warnings(app)
    needs = needs_by_id(app)
    assert needs["REQ_DUP"]["docname"] is None
    assert needs["REQ_DUP"]["title"] == f"Title from {kept}"
    if app.parallel < 2:
        assert warnings == [
            "<srcdir>/page_b.rst:4: WARNING: Extension could not create the need: "
            "A need with ID 'REQ_DUP' already exists."
        ]
        assert cards(app) == {"index": 1, "page_b": 0}
        return
    loser = "page_b" if kept == "index" else "index"
    assert warnings == [UNLOCATED.format(loser)]
    assert cards(app) == {"index": 1, "page_b": 1}


#: a page creating ``REQ_DUP`` with no docname; ``index`` and ``page_b`` are both this
#: text, so their needs are equal in every field: line, section, title and content
SAME_PAGE = """:orphan:

Same
====

.. no-docname:: Same title

   Same content.
"""


def same_page_files(merged_first: int) -> list[tuple[Path, str]]:
    """``index`` and ``page_b`` are both :data:`SAME_PAGE`."""
    conf_py, _, _, *pads = no_docname_files(merged_first)
    return [
        conf_py,
        (Path("index.rst"), SAME_PAGE),
        (Path("page_b.rst"), SAME_PAGE),
        *pads,
    ]


@pytest.mark.parametrize(
    ("test_app", "merged_first"),
    [
        pytest.param(
            {"buildername": "html", "files": same_page_files(0)}, None, id="html-serial"
        ),
        *[
            pytest.param(
                {"buildername": "html", "files": same_page_files(order), "parallel": 2},
                CHUNKS[order][0],
                id=f"html-j2-{name}-merged-first",
                marks=PARALLEL,
            )
            for order, name in ((0, "index"), (1, "page_b"))
        ],
    ],
    indirect=["test_app"],
)
def test_two_equal_needs_without_a_docname_in_two_workers(
    test_app: Sphinx, merged_first: str | None
):
    """A KNOWN LIMIT, pinned as it is: two documents create ``REQ_DUP`` with no
    docname, and the two needs are equal in every field.

    Serially the second ``add_need`` is refused and the extension reports it: one card.
    Under ``-j 2`` the merge takes the dropped need for the copy a worker inherits when
    it is forked after the need's chunk was merged, which is equal to the held need in
    the same way: it is not reported, and, as for any two needs created without a
    docname, both cards are rendered. Telling the two apart would need the merge to
    know which worker created the need, which a need with no docname does not record.
    This is what the build does, not what it should do.
    """
    app = test_app
    app.build()
    assert_merged_first(app, merged_first)
    warnings = build_warnings(app)
    assert needs_by_id(app)["REQ_DUP"]["docname"] is None
    if app.parallel < 2:
        assert warnings == [
            "<srcdir>/page_b.rst:6: WARNING: Extension could not create the need: "
            "A need with ID 'REQ_DUP' already exists."
        ]
        assert cards(app) == {"index": 1, "page_b": 0}
        return
    assert warnings == []
    assert cards(app) == {"index": 1, "page_b": 1}


EXTERNAL_INDEX = """\
Index
=====

.. toctree::

   page_b

.. req:: Title from index
   :id: REQ_EXT

   Content from index.
"""

EXTERNAL_NEEDS = json.dumps(
    {
        "current_version": "1.0",
        "versions": {
            "1.0": {
                "needs": {
                    "REQ_EXT": {
                        "id": "REQ_EXT",
                        "type": "req",
                        "title": "Title from elsewhere",
                        "docname": "index",
                    }
                }
            }
        },
    }
)


def external_files(merged_first: int) -> list[tuple[Path, str]]:
    """``index`` defines ``REQ_EXT``, which an external source also gives."""
    return [
        (
            Path("conf.py"),
            conf(
                merged_first=merged_first,
                extra='needs_external_needs = [{"json_path": "ext.json", '
                '"base_url": "http://ext.example"}]\n',
            ),
        ),
        (Path("ext.json"), EXTERNAL_NEEDS),
        (Path("index.rst"), EXTERNAL_INDEX),
        (Path("page_b.rst"), PAGE_B.split("\n.. req:: Title from")[0]),
        *PADDING,
    ]


@pytest.mark.parametrize(
    ("test_app", "merged_first"),
    [
        pytest.param(
            {"buildername": "html", "files": external_files(0)}, None, id="html-serial"
        ),
        *[
            pytest.param(
                {"buildername": "html", "files": external_files(order), "parallel": 2},
                CHUNKS[order][0],
                id=f"html-j2-{name}-merged-first",
                marks=PARALLEL,
            )
            for order, name in ((0, "index"), (1, "page_b"))
        ],
    ],
    indirect=["test_app"],
)
def test_an_inherited_external_need_is_not_reported(
    test_app: Sphinx, merged_first: str | None
):
    """A need of the project replacing an external need is reported once, in every
    merge order.

    Every worker starts with the external ``REQ_EXT``, which has no document. The
    worker reading ``index`` replaces it with the project's need (and warns); the
    other worker still holds the external one. Merged after ``index``'s chunk, that
    copy differs from the need now held and has no document, but it is not a duplicate
    a worker created: the merge must not report it.
    """
    app = test_app
    app.build()
    assert_merged_first(app, merged_first)
    assert build_warnings(app) == [
        "<srcdir>/index.rst:8: WARNING: Need 'REQ_EXT' replaces the external need of "
        "the same id from http://ext.example/index.html#REQ_EXT [needs.create_need]"
    ]
    need = needs_by_id(app)["REQ_EXT"]
    assert (need["docname"], need["title"], need["is_external"]) == (
        "index",
        "Title from index",
        False,
    )
    assert page(app, "index").count('id="REQ_EXT"') == 1


EXTRACT_FILES = [
    (Path("conf.py"), conf()),
    (Path("index.rst"), INDEX.replace("   page_b\n", "   page_a\n   page_b\n")),
    (
        Path("page_a.rst"),
        "Page A\n======\n\n.. needextract::\n   :filter: id == 'REQ_DUP'\n",
    ),
    (Path("page_b.rst"), PAGE_B),
    *PADDING[:3],
]


@pytest.mark.parametrize("test_app", serial_and_parallel(EXTRACT_FILES), indirect=True)
def test_needextract_shows_the_need_the_build_kept(test_app: Sphinx):
    """``needextract`` copies the content of the directive whose need was kept.

    The extract copies the need's node from a registry each worker fills; under
    ``-j 2`` (chunks ``index, pad_0, pad_1`` and ``pad_2, page_a, page_b``) the merge
    must not let the losing worker's copy replace the winner's, or the extract shows
    the winner's title over the loser's content.
    """
    app = test_app
    app.build()
    winner, loser = winner_and_loser(build_warnings(app), app.parallel > 1)
    assert_one_card(app, winner, loser)
    extract = page(app, "page_a")
    assert extract.count(f"Title from {winner}") == 1
    assert extract.count(f"Content from {winner}.") == 1
    assert f"Content from {loser}." not in extract


def touch(app: Sphinx, docname: str) -> None:
    """Make ``docname`` newer than the build that read it, whatever the clock resolution."""
    later = time.time_ns() + 60_000_000_000
    os.utime(Path(app.srcdir, f"{docname}.rst"), ns=(later, later))


@pytest.mark.parametrize(
    "test_app",
    [pytest.param({"buildername": "html", "files": FILES, "parallel": 2}, id="j2")],
    indirect=True,
)
@PARALLEL
@pytest.mark.parametrize("touched", ["winner", "loser"])
def test_an_incremental_build_keeps_one_card(test_app: Sphinx, touched: str):
    """Rebuilding either document leaves one card in total.

    Re-reading the winner's document purges its need and creates it again, while the
    loser's doctree, which is not re-read, still holds its node. Sphinx would not
    rewrite the loser's page either, so its output is deleted to make the build
    write it from that pickled doctree. Re-reading the loser's document runs its
    directive against the environment that kept the winner's need, which refuses it as
    a serial build does.
    """
    app = test_app
    app.build()
    first = build_warnings(app)
    winner, loser = winner_and_loser(first, parallel=True)
    assert_one_card(app, winner, loser)

    if touched == "winner":
        touch(app, winner)
        Path(app.outdir, f"{loser}.html").unlink()
    else:
        touch(app, loser)
    app.build()
    second = build_warnings(app)[len(first) :]
    if touched == "winner":
        assert second == []
    else:
        lineno = 4 if loser == "page_b" else 8
        winner_lineno = 4 if winner == "page_b" else 8
        assert second == [
            f"<srcdir>/{loser}.rst:{lineno}: WARNING: Need could not be created: "
            f"A need with ID 'REQ_DUP' already exists (defined at {winner}:"
            f"{winner_lineno}). [needs.create_need]"
        ]
    assert_one_card(app, winner, loser)


INCLUDE_FILES = [
    (
        Path("conf.py"),
        conf(
            (("index", "pad_1"), ("pad_2", "pad_4")),
            extra='exclude_patterns = ["_fragment.rst"]\n',
        ),
    ),
    (Path("index.rst"), "Index\n=====\n\n.. include:: _fragment.rst\n"),
    (
        Path("_fragment.rst"),
        ".. req:: Included need\n   :id: REQ_INC\n\n   Content of the fragment.\n",
    ),
    *[(Path(f"pad_{n}.rst"), f":orphan:\n\nPad {n}\n=====\n") for n in range(5)],
]


@pytest.mark.parametrize("test_app", serial_and_parallel(INCLUDE_FILES), indirect=True)
def test_a_need_in_an_included_file_renders(test_app: Sphinx):
    """A need written in an ``include``-d fragment renders on the including page.

    The fragment is not a document, so the need is recorded on the page that includes
    it; the source of the lines it was written on is the fragment.
    """
    app = test_app
    app.build()
    assert build_warnings(app) == []
    assert needs_by_id(app)["REQ_INC"]["docname"] == "index"
    html = page(app, "index")
    assert html.count('id="REQ_INC"') == 1
    assert html.count("Content of the fragment.") == 1


@pytest.mark.parametrize("test_app", serial_and_parallel(FILES), indirect=True)
def test_a_doctree_pickled_before_the_document_tag_still_renders(
    test_app: Sphinx, monkeypatch: pytest.MonkeyPatch
):
    """Need nodes in a doctree pickled before they carried their document still render.

    The first build writes need nodes without the tag (as every earlier release did);
    the second, with the tag back, re-reads nothing and writes the deleted pages from
    those pickled doctrees. A node without the tag is rendered as before -- including,
    under ``-j 2``, the loser's stale copy, which is what an upgrade without a fresh
    environment keeps until the loser's document is read again.
    """
    app = test_app
    original = need_api._create_need_node

    def untagged(*args: Any, **kwargs: Any) -> list[Any]:
        created = original(*args, **kwargs)
        for node in created:
            if isinstance(node, Need):
                node.attributes.pop("docname", None)
        return created

    with monkeypatch.context() as patch:
        patch.setattr(need_api, "_create_need_node", untagged)
        app.build()
    first = build_warnings(app)
    winner, loser = winner_and_loser(first, app.parallel > 1)
    for docname in ("index", "page_b"):
        Path(app.outdir, f"{docname}.html").unlink()

    app.build()
    assert build_warnings(app)[len(first) :] == []
    pages = {docname: page(app, docname) for docname in ("index", "page_b")}
    assert pages[winner].count(f"Content from {winner}.") == 1
    assert pages["page_b"].count('id="REQ_B"') == 1
    stale = 1 if app.parallel > 1 else 0
    assert pages[loser].count('id="REQ_DUP"') == stale
