"""One application built again, and the environment it pickles.

An editor integration, an auto-rebuilding server or a test builds one Sphinx
application more than once in a process, and Sphinx pickles the environment such a
build holds, so a later build in a new process starts from it. Each build must give
what a first build gives:

- the needs view, and the indexes its filters use, are the build's own, and nothing of
  it is pickled (needs.json and filtered views were missing needs added or changed
  since the first build);
- post-processing (``needextend``, dynamic functions, back links, constraints, the
  ``needs-before-*`` callbacks) is applied once to the needs as read, however many
  times the application builds: the stored needs, which Sphinx pickles, are never
  written by it (a ``:+tags:`` gave ``['added', 'added']`` on the second build, and the
  pickle carried it to the next process);
- a failed build leaves nothing behind that the next one trips on (the needs locked,
  a post-processing applied twice, ``needs_warnings`` skipped, the incremental stash or
  the schema of the failed build).

Every test here that builds more than once changes a document between two builds, so
each build reads and writes; Sphinx 7.4 writes nothing when nothing is out of date,
which no test relies on.
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.application import Sphinx
from sphinx.errors import ExtensionError
from sphinx.testing.util import SphinxTestApp
from sphinx.util.parallel import parallel_available

from sphinx_needs.api import (
    add_external_need,
    create_need,
    del_need,
    get_needs_view,
    resolve_need_option,
)
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import NeedItemSourceExternal
from sphinx_needs.views import NeedsView
from sphinx_needs_testkit import build_warnings

CONF = 'extensions = ["sphinx_needs"]\n'

#: ``index`` holds ``REQ_1`` and a ``needextend`` appending a tag to it; ``other``
#: holds ``REQ_2`` and is the page a test changes, so ``index`` is not read again
INDEX = """\
Index
=====

.. req:: A
   :id: REQ_1

.. needextend:: REQ_1
   :+tags: added

.. toctree::

   other
"""

OTHER = """\
Other
=====

.. req:: B
   :id: REQ_2
"""

MakeApp = Callable[..., SphinxTestApp]


def _write(srcdir: Path, files: dict[str, str]) -> Path:
    srcdir.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (srcdir / name).write_text(text, encoding="utf-8")
    return srcdir


def _touch(srcdir: Path, name: str = "other.rst", text: str = "Changed.") -> None:
    page = srcdir / name
    page.write_text(page.read_text(encoding="utf-8") + f"\n{text}\n", encoding="utf-8")


def _tags(app: Sphinx, need_id: str = "REQ_1") -> list[str]:
    return list(get_needs_view(app)[need_id]["tags"])


def _pickled_env(app: SphinxTestApp) -> Any:
    return pickle.loads(Path(app.doctreedir, "environment.pickle").read_bytes())


def _stored(app: Sphinx) -> dict[str, Any]:
    """The needs the environment stores: what Sphinx pickles."""
    return vars(app.env)["_needs_all_needs"]


def _needs_json_ids(app: SphinxTestApp) -> list[str]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return sorted(data["versions"][data["current_version"]]["needs"])


def _needs_warnings(app: SphinxTestApp, start: int = 0) -> list[str]:
    emitted = build_warnings(app._warning.getvalue()[start:], srcdir=app.srcdir)
    return [record for record in emitted if "[needs." in record]


# -- the view: each build's own, never pickled ------------------------------------------


def test_needs_json_lists_the_needs_added_since_the_first_build(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A need added between two builds of one application is in the second build's
    needs.json (its ``is_external`` index was the first build's), and in the next
    process's, which loads the environment the second build pickled."""

    def index(count: int) -> str:
        needs = "".join(
            f".. req:: R{i}\n   :id: REQ_{i}\n\n" for i in range(1, count + 1)
        )
        return f"Index\n=====\n\n{needs}"

    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": index(1)})
    app = make_app("needs", srcdir=srcdir, freshenv=True)
    app.build()
    first = _needs_json_ids(app)
    (srcdir / "index.rst").write_text(index(2), encoding="utf-8")
    app.build()
    second = _needs_json_ids(app)
    (srcdir / "index.rst").write_text(index(3), encoding="utf-8")
    later = make_app("needs", srcdir=srcdir, freshenv=False)
    later.build()
    assert (first, second, _needs_json_ids(later)) == (
        ["REQ_1"],
        ["REQ_1", "REQ_2"],
        ["REQ_1", "REQ_2", "REQ_3"],
    )


def test_a_filtered_table_lists_a_need_whose_tags_changed(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A ``needtable`` filtering by tag, and ``filter_has_tag``, find a need whose tags
    changed since the first build, in the same application and in the next process."""

    def files(tag: str) -> dict[str, str]:
        return {
            "index.rst": (
                f"Index\n=====\n\n.. needtable::\n   :tags: {tag}\n   :columns: id\n\n"
                ".. toctree::\n\n   other\n"
            ),
            "other.rst": f"Other\n=====\n\n.. req:: B\n   :id: REQ_2\n   :tags: {tag}\n",
        }

    def listed(app: SphinxTestApp) -> bool:
        return "REQ_2" in Path(app.outdir, "index.html").read_text(encoding="utf-8")

    srcdir = _write(tmp_path, {"conf.py": CONF, **files("old")})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    first = listed(app)
    _write(srcdir, files("new"))
    app.build()
    second = (
        list(get_needs_view(app).filter_has_tag(["new"])),
        listed(app),
    )
    _write(srcdir, files("newer"))
    later = make_app("html", srcdir=srcdir, freshenv=False)
    later.build()
    assert (first, second, listed(later)) == (True, (["REQ_2"], True), True)


#: what a build of the needs holds beside them, and which no pickle may carry
_BUILD_STATE_NAMES = (
    "_needs_view",
    "_needs_is_post_processed",
    "_needs_warnings_executed",
)


def _build_state_pickled(env: Any) -> list[str]:
    return sorted(
        name
        for name, value in vars(env).items()
        if name in _BUILD_STATE_NAMES
        or isinstance(value, NeedsView)
        or type(value).__name__ == "_NeedsBuildState"
    )


@pytest.mark.parametrize(
    "read_phase_view", [False, True], ids=["write-phase", "view-while-reading"]
)
def test_no_build_state_is_pickled(
    make_app: MakeApp, tmp_path: Path, read_phase_view: bool
) -> None:
    """The environment pickled by the second build of an application holds the needs,
    and nothing a build makes of them: no view, no lock, no "``needs_warnings`` ran"
    mark -- also where something asked for the view while the build was reading
    (``env-updated``), before Sphinx pickles."""
    conf = CONF + 'needs_warnings = {"no_status": "status is None"}\n'
    srcdir = _write(tmp_path, {"conf.py": conf, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    if read_phase_view:
        app.connect("env-updated", lambda app, env: get_needs_view(app) and None)
    app.build()
    first = _build_state_pickled(_pickled_env(app))
    _touch(srcdir)
    app.build()
    assert (first, _build_state_pickled(_pickled_env(app))) == ([], [])


# -- post-processing: once per build, on a copy of the needs as read ----------------------


def test_a_needextend_is_applied_once_per_build_and_never_pickled(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A ``:+tags:`` is applied once by each build, of one application or of a new one
    over the environment it pickled; the pickle holds the need as read."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    tags = [_tags(app)]
    _touch(srcdir)
    app.build()
    tags.append(_tags(app))
    pickled = list(_pickled_env(app)._needs_all_needs["REQ_1"]["tags"])
    _touch(srcdir, text="Changed again.")
    later = make_app("html", srcdir=srcdir, freshenv=False)
    later.build()
    tags.append(_tags(later))
    assert (tags, pickled) == ([["added"]] * 3, [])


def test_a_needextend_in_a_page_read_again_on_a_need_of_a_page_not_read(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """It is the extended need's page that counts: the ``needextend`` in the page read
    again, its need in a page not read, is applied once per build."""
    other = OTHER + "\n.. needextend:: REQ_1\n   :+tags: added\n"
    index = INDEX.replace(".. needextend:: REQ_1\n   :+tags: added\n\n", "")
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": index, "other.rst": other})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    tags = []
    for build in range(3):
        if build:
            _touch(srcdir, text=f"Changed {build}.")
        app.build()
        tags.append(_tags(app))
    assert tags == [["added"]] * 3


STEPS_CONF = CONF + (
    'needs_fields = {"note": {"nullable": True}}\n'
    'needs_constraints = {"crit": {"check_0": "False", "severity": "CRITICAL"}}\n'
    "needs_constraint_failed_options = "
    '{"CRITICAL": {"on_fail": [], "style": ["red_bar"], "force_style": False}}\n'
)

#: every step of the post-processing that is not idempotent on a stored need: a ``+``
#: on a list field and on a string field, the modification count, a failed
#: constraint's style, and a ``+`` of a dynamic function onto a field
STEPS_INDEX = """\
Index
=====

.. req:: A
   :id: REQ_1
   :note: first
   :constraints: crit

.. req:: B
   :id: REQ_2

.. req:: C
   :id: REQ_3
   :tags: t1

.. req:: D
   :id: REQ_4
   :links: REQ_2

.. needextend:: REQ_1
   :+tags: added
   :+note: more
   :+links: REQ_2

.. needextend:: REQ_3
   :+tags: [[copy('id')]]

.. toctree::

   other
"""

STEPS_FIELDS = {
    "REQ_1": ("tags", "note", "links", "modifications", "style", "constraints_passed"),
    "REQ_2": ("links_back",),
    "REQ_3": ("tags",),
}


def _fields(app: Sphinx, fields: dict[str, tuple[str, ...]]) -> dict[str, Any]:
    view = get_needs_view(app)
    return {
        f"{need_id}.{name}": view[need_id][name]
        for need_id, names in fields.items()
        for name in names
    }


def test_every_post_processing_step_is_applied_once_per_build(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """Builds 2 and 3 of one application give what build 1 gives, for every step that
    used to compound (and for links and back links, which never did)."""
    srcdir = _write(
        tmp_path, {"conf.py": STEPS_CONF, "index.rst": STEPS_INDEX, "other.rst": OTHER}
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    builds = []
    for build in range(3):
        if build:
            _touch(srcdir, text=f"Changed {build}.")
        app.build()
        builds.append(_fields(app, STEPS_FIELDS))
    assert builds[0] == {
        "REQ_1.tags": ["added"],
        "REQ_1.note": "first more",
        "REQ_1.links": ["REQ_2"],
        "REQ_1.modifications": 1,
        "REQ_1.style": "red_bar,",
        "REQ_1.constraints_passed": False,
        "REQ_2.links_back": ["REQ_1", "REQ_4"],
        "REQ_3.tags": ["t1", "REQ_3"],
    }
    assert builds[1:] == [builds[0]] * 2


def test_a_constraint_appended_by_a_needextend_builds_again(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A ``:+constraints:`` on a need of a page not read again: the second build of the
    application no longer fails ("Cannot modify 'constraints' if
    'constraints_results' has already been computed.")."""
    index = STEPS_INDEX.replace(
        ".. toctree::", ".. needextend:: REQ_2\n   :+constraints: crit\n\n.. toctree::"
    )
    srcdir = _write(
        tmp_path, {"conf.py": STEPS_CONF, "index.rst": index, "other.rst": OTHER}
    )
    fields = {"REQ_2": ("constraints", "modifications", "style")}
    app = make_app("html", srcdir=srcdir, freshenv=True)
    builds = []
    for build in range(3):
        if build:
            _touch(srcdir, text=f"Changed {build}.")
        app.build()
        builds.append(_fields(app, fields))
    assert builds[1:] == [builds[0]] * 2


@pytest.mark.skipif(not parallel_available, reason="Parallel execution not supported")
def test_a_parallel_build_applies_a_needextend_once_per_build(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """``-j 2``, three builds of one application: the readers and the writers are forked
    processes (both measured here, so the pin cannot pass serially), and the
    ``needextend`` is applied once per build."""
    pages = [f"p{i}" for i in range(7)]
    index = INDEX.replace("   other\n", "".join(f"   {page}\n" for page in pages))
    files = {"conf.py": CONF, "index.rst": index}
    files.update(
        {
            f"{page}.rst": f"{page}\n==\n\n.. req:: {page}\n   :id: R_{page}\n"
            for page in pages
        }
    )
    srcdir = _write(tmp_path, files)
    app = make_app("html", srcdir=srcdir, freshenv=True, parallel=2)
    forked: list[str] = []
    for name in ("_read_parallel", "_write_parallel"):
        method = getattr(app.builder, name)

        def spy(*args: Any, _name: str = name, _method: Any = method, **kw: Any) -> Any:
            forked.append(_name)
            return _method(*args, **kw)

        setattr(app.builder, name, spy)
    tags = []
    for build in range(3):
        if build:
            for page in pages:
                _touch(srcdir, f"{page}.rst", text=f"Changed {build}.")
        app.build()
        tags.append(_tags(app))
    assert tags == [["added"]] * 3
    assert forked.count("_read_parallel") == 3
    assert forked.count("_write_parallel") == 3


@pytest.mark.parametrize("value", ["list", "dict"])
def test_a_callback_appending_in_place_appends_once_per_build(
    make_app: MakeApp, tmp_path: Path, value: str
) -> None:
    """A ``needs-before-post-processing`` callback appending to a need's list, or to a
    string in a need's dictionary (``arch``), IN PLACE appends once per build, and the
    stored need keeps the value as read: the working copy reaches the list and dict
    values, not only the need's own dictionaries."""
    index = INDEX.replace("   :id: REQ_1\n", "   :id: REQ_1\n   :tags: t\n").replace(
        ".. needextend:: REQ_1\n   :+tags: added\n\n", ""
    )
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": index, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)

    def append(_app: Sphinx, needs: Any) -> None:
        if value == "list":
            needs["REQ_1"]["tags"].append("hook")
        else:
            arch = needs["REQ_1"]["arch"]
            arch["hook"] = arch.get("hook", "") + "+"

    def read(need: Any) -> Any:
        return list(need["tags"]) if value == "list" else dict(need["arch"])

    app.connect("needs-before-post-processing", append)
    seen = []
    for build in range(3):
        if build:
            _touch(srcdir, text=f"Changed {build}.")
        app.build()
        seen.append((read(get_needs_view(app)["REQ_1"]), read(_stored(app)["REQ_1"])))
    expected = {"list": (["t", "hook"], ["t"]), "dict": ({"hook": "+"}, {})}
    assert seen == [expected[value]] * 3


#: a need with a part, and a need linking to the part
PART_INDEX = """\
Index
=====

.. req:: A
   :id: REQ_1

   One :np:`(p1) part`.

.. req:: B
   :id: REQ_3
   :links: REQ_1.p1

.. toctree::

   other
"""


def _part_back_links(part: Any) -> dict[str, list[str]]:
    """The back links of a part, by link type, without the empty lists."""
    return {
        link_type: [link.id for link in links]
        for link_type, links in part.backlinks.items()
        if links
    }


def test_a_parts_back_links_are_never_stored(make_app: MakeApp, tmp_path: Path) -> None:
    """A part's back links are computed on the working copy: the stored part, which
    Sphinx pickles, keeps none, after the first build and the second."""
    srcdir = _write(
        tmp_path, {"conf.py": CONF, "index.rst": PART_INDEX, "other.rst": OTHER}
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    seen = []
    for build in range(2):
        if build:
            _touch(srcdir)
        app.build()
        view_part = get_needs_view(app)["REQ_1"].get_part("p1")
        stored_part = _stored(app)["REQ_1"].get_part("p1")
        pickled_part = _pickled_env(app)._needs_all_needs["REQ_1"].get_part("p1")
        assert view_part is not None and stored_part is not None
        seen.append(
            (
                _part_back_links(view_part),
                _part_back_links(stored_part),
                _part_back_links(pickled_part),
            )
        )
    assert seen == [({"links": ["REQ_3"]}, {}, {})] * 2


def _store_bytes(app: Sphinx) -> bytes:
    return pickle.dumps(_stored(app), pickle.HIGHEST_PROTOCOL)


@pytest.mark.parametrize(
    "test_app",
    [{"buildername": "html", "srcdir": "doc_test/doc_env_data_fingerprint"}],
    indirect=True,
)
def test_post_processing_leaves_the_stored_needs_as_read(
    test_app: SphinxTestApp,
) -> None:
    """On the representative project (parts, ``needimport``, external needs,
    ``list2need``, a service, the API, a derived field, variants, a ``needextend``,
    links and back links), two builds of one application: the stored needs are the
    same bytes before post-processing and once the build has finished, and the needs
    the callbacks are given are not the stored ones."""
    app = test_app
    seen: dict[str, Any] = {}

    def before(app: Sphinx, needs: Any) -> None:
        seen["before"] = _store_bytes(app)
        seen["is_store"] = needs is _stored(app)

    def after(app: Sphinx, _exc: Exception | None) -> None:
        seen["after"] = _store_bytes(app)

    app.connect("needs-before-post-processing", before)
    app.connect("build-finished", after, priority=10_001)
    results = []
    for build in range(2):
        if build:
            _touch(Path(app.srcdir), "index.rst")
        seen.clear()
        app.build()
        results.append((seen["is_store"], seen["before"] == seen["after"]))
    assert results == [(False, True)] * 2


# -- a failed build -----------------------------------------------------------------------


def _failing(event: str, armed: list[bool]) -> Callable[..., Any]:
    def handler(_app: Sphinx, *_args: Any) -> Any:
        if armed[0]:
            raise RuntimeError(f"fail in {event}")
        return [] if event == "env-get-outdated" else None

    return handler


def test_a_failing_build_finished_handler_leaves_the_application_buildable(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A ``build-finished`` handler raising, also when Sphinx emits the event again
    with the error, stops ``release_data_locks``; the next build of the application
    succeeds all the same ("Needs have already been post-processed and frozen.")."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [True]
    app.connect("build-finished", _failing("build-finished", armed))
    with pytest.raises(ExtensionError, match="fail in build-finished"):
        app.build()
    armed[0] = False
    _touch(srcdir)
    app.build()
    assert _tags(app) == ["added"]


def test_after_a_failing_build_finished_handler_the_next_build_removes_a_page(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """The same, with a page removed before the next build: Sphinx purges a removed
    page before ``env-before-read-docs``, so the needs must be unlocked by then."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [True]
    app.connect("build-finished", _failing("build-finished", armed))
    with pytest.raises(ExtensionError, match="fail in build-finished"):
        app.build()
    armed[0] = False
    (srcdir / "other.rst").unlink()
    (srcdir / "index.rst").write_text(
        INDEX.replace(".. toctree::\n\n   other\n", ""), encoding="utf-8"
    )
    app.build()
    assert sorted(get_needs_view(app)) == ["REQ_1"]


def test_after_a_build_failing_before_it_reads_the_view_applies_once(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A re-build failing in ``env-get-outdated``, before it reads: the view asked
    for after it applies the ``needextend`` once."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    tags = [_tags(app)]
    app.connect("env-get-outdated", _failing("env-get-outdated", [True]))
    _touch(srcdir, "index.rst")
    with pytest.raises(ExtensionError, match="fail in env-get-outdated"):
        app.build()
    tags.append(_tags(app))
    assert tags == [["added"], ["added"]]


@pytest.mark.parametrize(
    ("event", "priority"),
    [
        ("env-get-outdated", 500),
        ("env-before-read-docs", 500),
        ("doctree-read", 500),
        ("env-updated", 500),
        ("write-started", 900),
        ("doctree-resolved", 500),
        ("build-finished", 500),
        ("build-finished", 10_001),
    ],
)
def test_a_build_failing_in_any_event_leaves_the_next_build_right(
    make_app: MakeApp, tmp_path: Path, event: str, priority: int
) -> None:
    """Build 2 of an application fails in ``event``; the view after it and after build
    3 applies the ``needextend`` once, and build 3 succeeds."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [False]
    app.connect(event, _failing(event, armed), priority=priority)
    app.build()
    armed[0] = True
    _touch(srcdir)
    with pytest.raises(ExtensionError, match=f"fail in {event}"):
        app.build()
    after_failure = _tags(app)
    armed[0] = False
    _touch(srcdir, text="Changed again.")
    app.build()
    assert (after_failure, _tags(app)) == (["added"], ["added"])


def test_needs_warnings_run_in_the_build_after_a_failed_one(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """``needs_warnings`` ran in a build whose later ``build-finished`` handler
    raised; the next build of the application runs them again."""
    conf = (
        CONF
        + 'needs_warnings = {"no_status": "status is None"}\n'
        + "needs_warnings_always_warn = True\n"
    )
    srcdir = _write(tmp_path, {"conf.py": conf, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [True]
    app.connect("build-finished", _failing("build-finished", armed), priority=600)
    with pytest.raises(ExtensionError, match="fail in build-finished"):
        app.build()
    first = [w for w in _needs_warnings(app) if "[needs.warnings]" in w]
    armed[0] = False
    start = len(app._warning.getvalue())
    _touch(srcdir)
    app.build()
    second = [w for w in _needs_warnings(app, start) if "[needs.warnings]" in w]
    assert (len(first), len(second)) == (1, 1)


# -- a write while post-processing runs -----------------------------------------------------

CALLBACK_INDEX = """\
Index
=====

.. req:: A
   :id: REQ_1
   :links: EXT_1
"""


def test_a_callback_adding_a_need_adds_it_to_each_build(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A ``needs-before-post-processing`` callback adding an external need, over two
    builds of one application: each build has it (the second used to refuse it as a
    duplicate of the first build's), the need linking to it lists it, and the stored
    needs never hold it."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": CALLBACK_INDEX})
    app = make_app("html", srcdir=srcdir, freshenv=True)

    def add(app: Sphinx, _needs: Any) -> None:
        add_external_need(
            app, "req", "X", id="EXT_1", external_url="http://example.org"
        )

    app.connect("needs-before-post-processing", add)
    seen = []
    for build in range(2):
        if build:
            _touch(srcdir, "index.rst")
        app.build()
        view = get_needs_view(app)
        seen.append(
            ("EXT_1" in view, list(view["REQ_1"]["links"]), "EXT_1" in _stored(app))
        )
    assert seen == [(True, ["EXT_1"], False)] * 2


def test_a_write_after_a_failed_post_processing_goes_to_the_stored_needs(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A callback adds a need, then raises: the build fails while post-processing.
    A need added from code after that is stored (the routing of the callback's writes
    ended with the failed post-processing), and the view asked for then has both, the
    callback's once."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": CALLBACK_INDEX})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [True]

    def add(app: Sphinx, _needs: Any) -> None:
        add_external_need(
            app, "req", "X", id="EXT_1", external_url="http://example.org"
        )
        if armed[0]:
            raise RuntimeError("fail after adding")

    app.connect("needs-before-post-processing", add)
    with pytest.raises(ExtensionError, match="fail after adding"):
        app.build()
    armed[0] = False
    add_external_need(app, "req", "Y", id="EXT_2", external_url="http://example.org")
    stored = sorted(_stored(app))
    view = get_needs_view(app)
    assert (stored, sorted(view)) == (["EXT_2", "REQ_1"], ["EXT_1", "EXT_2", "REQ_1"])


@pytest.mark.parametrize("inner", ["ends", "fails"])
def test_a_view_asked_for_while_post_processing_keeps_the_writes_the_builds(
    make_app: MakeApp, tmp_path: Path, inner: str
) -> None:
    """After the build, a need is created, so the next ``get_needs_view()``
    post-processes again; its ``needs-before-post-processing`` callback asks for the
    view once more (a post-processing inside the post-processing), and a
    ``needs-before-sealing`` callback adds an external need. The outer post-processing
    still writes its own copy when the inner one has ended, also when the inner one
    failed (its sealing callback raises, and the outer callback catches it): the need
    is in the view, never in the stored needs, and the next build adds it again
    without a duplicate."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    reenter = [False]
    nested = [False]
    caught: list[str] = []

    def before(app: Sphinx, _needs: Any) -> None:
        if reenter[0]:
            reenter[0] = False
            nested[0] = True
            try:
                get_needs_view(app)
            except ExtensionError as exc:
                caught.append(str(exc.orig_exc))
            finally:
                nested[0] = False

    def sealing(app: Sphinx, _needs: Any) -> None:
        if nested[0] and inner == "fails":
            raise ValueError("the inner post-processing fails")
        add_external_need(
            app, "req", "S", id="EXT_S", external_url="http://example.org"
        )

    app.connect("needs-before-post-processing", before)
    app.connect("needs-before-sealing", sealing)
    app.build()
    create_need(
        app,
        None,
        NeedItemSourceExternal(url="http://example.org/new.html"),
        "req",
        "New",
        id="REQ_NEW",
    )
    reenter[0] = True
    after_build = (sorted(get_needs_view(app)), sorted(_stored(app)), caught)
    assert after_build == (
        ["EXT_S", "REQ_1", "REQ_2", "REQ_NEW"],
        ["REQ_1", "REQ_2", "REQ_NEW"],
        ["the inner post-processing fails"] if inner == "fails" else [],
    )
    _touch(srcdir)
    app.build()
    assert sorted(get_needs_view(app)) == ["EXT_S", "REQ_1", "REQ_2", "REQ_NEW"]


def test_a_need_a_callback_removes_is_back_without_its_content(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """Only the needs are this build's copy, not their content: a
    ``needs-before-post-processing`` callback replacing ``REQ_2`` (``del_need``, then
    ``add_external_need`` of its id) removes its node from the environment in memory.
    The next build of the same application, without the callback, has ``REQ_2`` again,
    and a ``needextract`` of it on a page read again finds no content; once ``REQ_2``'s
    page is read again, the content is back. This is the limit four sentences state:
    ``SphinxNeedsData.remove_need``'s docstring, ``post_process_needs_data``'s, the
    package ``AGENTS.md`` and the Events section of ``api.rst``; a fix of it updates
    them."""
    index = INDEX + "\n.. needextract::\n   :filter: id == 'REQ_2'\n"
    other = OTHER + "\n   The content of B.\n"
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": index, "other.rst": other})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [True]

    def replace(app: Sphinx, _needs: Any) -> None:
        if armed[0]:
            del_need(app, "REQ_2")
            add_external_need(
                app, "req", "B", id="REQ_2", external_url="http://example.org"
            )

    app.connect("needs-before-post-processing", replace)
    app.build()
    armed[0] = False
    seen = []
    for page in ("index.rst", "other.rst"):
        start = len(app._warning.getvalue())
        _touch(srcdir, page, text="Prose.")
        app.build()
        not_found = [
            w for w in _needs_warnings(app, start) if "[needs.needextract]" in w
        ]
        html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
        seen.append((not_found, "The content of B." in html))
    assert seen == [
        (
            [
                "<srcdir>/index.rst:14: WARNING: Content for requested need 'REQ_2' "
                "not found. [needs.needextract]"
            ],
            False,
        ),
        ([], True),
    ]


# -- the lock: the needs post-processed in a build refuse every write until it ends --------

FROZEN = "Needs have already been post-processed and frozen."

#: each write a lock refuses, through the API; ``REQ_2`` exists
_LOCKED_WRITES: dict[str, Callable[[Sphinx], Any]] = {
    "add-new": lambda app: add_external_need(
        app, "req", "X", id="EXT_W", external_url="http://example.org"
    ),
    "add-existing": lambda app: add_external_need(
        app, "req", "X", id="REQ_2", external_url="http://example.org"
    ),
    "create-existing": lambda app: create_need(
        app,
        None,
        NeedItemSourceExternal(url="http://example.org/x.html"),
        "req",
        "X",
        id="REQ_2",
    ),
    "del": lambda app: del_need(app, "REQ_2"),
}


@pytest.mark.parametrize("write", list(_LOCKED_WRITES))
@pytest.mark.parametrize(
    "phase", ["write-phase", "view-while-reading"], ids=lambda phase: phase
)
def test_a_write_once_the_build_has_its_view_is_refused(
    make_app: MakeApp, tmp_path: Path, phase: str, write: str
) -> None:
    """In a build, once the view is made, every write to the needs is refused as
    "frozen": in the write phase (a ``doctree-resolved`` handler), and in the read
    phase after something asked for the view (``env-updated``). An existing id is
    refused as frozen, as before, not as a duplicate. The stored needs are left as
    read."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    refused: list[Any] = []

    def attempt(app: Sphinx) -> None:
        try:
            _LOCKED_WRITES[write](app)
        except Exception as exc:
            refused.append((type(exc).__name__, str(exc)))
        else:
            refused.append(None)

    if phase == "write-phase":
        app.connect(
            "doctree-resolved",
            lambda app, _doctree, docname: attempt(app) if docname == "index" else None,
        )
    else:
        app.connect("env-updated", lambda app, _env: get_needs_view(app) and None)
        app.connect("env-updated", lambda app, _env: attempt(app), priority=600)
    app.build()
    assert (refused, sorted(_stored(app))) == (
        [("RuntimeError", FROZEN)],
        ["REQ_1", "REQ_2"],
    )


# -- what a build keeps on the application ------------------------------------------------


def test_the_incremental_comparison_of_a_failed_build_is_not_kept(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """Build 2 reads ``other`` again (an included file changed) and fails after the
    read; build 3 changes the need ``other`` shows. ``other`` is not out of date for
    Sphinx (its own source is older than its page), so only Sphinx-Needs' comparison
    re-writes it: it must not count ``other`` as read in build 3 because build 2 read
    it."""
    index = "Index\n=====\n\n.. toctree::\n\n   other\n   third\n"
    other = "Other\n=====\n\n.. include:: inc.txt\n\nSee :need:`REQ_3`.\n"
    third = "Third\n=====\n\n.. req:: T1\n   :id: REQ_3\n"
    srcdir = _write(
        tmp_path,
        {
            "conf.py": CONF + 'exclude_patterns = ["inc.txt"]\n',
            "index.rst": index,
            "other.rst": other,
            "third.rst": third,
            "inc.txt": "Included.\n",
        },
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    armed = [True]
    app.connect("env-updated", _failing("env-updated", armed))
    (srcdir / "inc.txt").write_text("Included, changed.\n", encoding="utf-8")
    with pytest.raises(ExtensionError, match="fail in env-updated"):
        app.build()
    armed[0] = False
    written: list[str] = []
    app.connect(
        "doctree-resolved", lambda _app, _doctree, docname: written.append(docname)
    )
    (srcdir / "third.rst").write_text(third.replace("T1", "T2"), encoding="utf-8")
    app.build()
    page = Path(app.outdir, "other.html").read_text(encoding="utf-8")
    assert ("other" in written, "T2" in page) == (True, True)


def test_the_schema_of_a_failed_build_is_not_answered_from_in_the_next(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A ``build-finished`` handler raising stops the schema of that build from being
    forgotten at the end of it; the next build of the application must not answer
    from it before it has built its own (``resolve_need_option`` raises there)."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    armed = [True]
    # after ``release_data_locks`` (9999, connected first), before the schema is
    # forgotten (10000): the needs are unlocked, the schema mark is kept
    app.connect("build-finished", _failing("build-finished", armed), priority=9999)
    with pytest.raises(ExtensionError, match="fail in build-finished"):
        app.build()
    armed[0] = False
    answers: list[str] = []

    def early(app: Sphinx, _env: Any, _docnames: Any) -> None:
        try:
            answers.append(str(resolve_need_option(app, "req", "status")))
        except RuntimeError:
            answers.append("refused")

    app.connect("env-before-read-docs", early, priority=100)
    _touch(srcdir)
    app.build()
    assert answers == ["refused"]


def test_a_refused_creation_after_the_build_keeps_the_view(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A need created after the build with the id of an existing one is refused, and
    changes nothing: the view asked for then is the build's, not a second
    post-processing (which would log every warning of it again)."""
    index = INDEX.replace("   :id: REQ_1\n", "   :id: REQ_1\n   :links: NOPE\n")
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": index, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    view = get_needs_view(app)
    start = len(app._warning.getvalue())
    with pytest.raises(Exception, match="already exists"):
        add_external_need(app, "req", "Dup", id="REQ_2", external_url="http://x.org")
    assert (get_needs_view(app) is view, _needs_warnings(app, start)) == (True, [])


@pytest.mark.parametrize("needextend", [True, False], ids=["needextend", "plain"])
def test_a_prose_edit_re_writes_only_its_own_page(
    make_app: MakeApp, tmp_path: Path, needextend: bool
) -> None:
    """A prose-only edit of a page holding a need, which a ``needextend`` extends or
    not: the second build of the application writes that page alone (and ``index``,
    whose toctree lists it, as Sphinx does), as the incremental comparison compares
    the needs as read on both sides (it compared the first build's post-processed
    needs, back links included, with the needs as read, so every need of the page
    "changed", and every page showing or linking to it was written again: ``two``
    links to it, ``three`` lists it in a table)."""
    extend = ".. needextend:: REQ_1\n   :+tags: added\n\n" if needextend else ""
    index = f"Index\n=====\n\n{extend}.. toctree::\n\n   one\n   two\n   three\n"
    one = "One\n===\n\n.. req:: A\n   :id: REQ_1\n"
    two = "Two\n===\n\n.. req:: B\n   :id: REQ_2\n   :links: REQ_1\n"
    three = "Three\n=====\n\n.. needtable::\n   :columns: id\n"
    srcdir = _write(
        tmp_path,
        {
            "conf.py": CONF,
            "index.rst": index,
            "one.rst": one,
            "two.rst": two,
            "three.rst": three,
        },
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    written: list[str] = []
    app.connect(
        "doctree-resolved", lambda _app, _doctree, docname: written.append(docname)
    )
    _touch(srcdir, "one.rst", text="Prose.")
    app.build()
    assert (sorted(written), _tags(app)) == (
        ["index", "one"],
        ["added"] if needextend else [],
    )


def test_a_need_created_after_the_build_is_post_processed_by_the_next_view(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A need created once the build has finished, linking to a need of the build: the
    next ``get_needs_view()`` post-processes once more, from the needs as read, the new
    need with the others. The need it links to lists its back link, and the
    ``needextend`` is applied once."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    create_need(
        app,
        None,
        NeedItemSourceExternal(url="http://example.org/new.html"),
        "req",
        "New",
        id="REQ_NEW",
        links={"links": ["REQ_1"]},
    )
    view = get_needs_view(app)
    assert (
        "REQ_NEW" in view,
        list(view["REQ_1"]["links_back"]),
        list(view["REQ_1"]["tags"]),
    ) == (True, ["REQ_NEW"], ["added"])


def test_a_need_removed_after_the_build_leaves_the_next_view(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A need removed once the build has finished (``del_need``): the next
    ``get_needs_view()`` post-processes once more, without it, so neither the need nor
    the back link to it is listed."""
    other = OTHER + "   :links: REQ_1\n"
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": other})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    before = list(get_needs_view(app)["REQ_1"]["links_back"])
    del_need(app, "REQ_2")
    view = get_needs_view(app)
    assert (before, sorted(view), list(view["REQ_1"]["links_back"])) == (
        ["REQ_2"],
        ["REQ_1"],
        [],
    )


def test_the_needs_handed_out_to_write_after_the_build_drop_the_view(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """``SphinxNeedsData.get_needs_mutable()`` after the build hands out the needs to
    write into, so the next ``get_needs_view()`` is a new view, post-processed again
    (both events emitted once more), from the needs as read."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    app = make_app("html", srcdir=srcdir, freshenv=True)
    emitted: list[str] = []
    app.connect("needs-before-post-processing", lambda _app, _n: emitted.append("pre"))
    app.connect("needs-before-sealing", lambda _app, _n: emitted.append("seal"))
    app.build()
    view = get_needs_view(app)
    SphinxNeedsData(app.env).get_needs_mutable()
    again = get_needs_view(app)
    assert (again is view, emitted, list(again["REQ_1"]["tags"])) == (
        False,
        ["pre", "seal", "pre", "seal"],
        ["added"],
    )


def test_a_view_before_the_first_build_over_a_pickle_leaves_the_needs_open(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A new application over the environment an earlier build pickled, before its
    own first build: ``get_needs_view()`` does not lock the needs, so a need created
    then is accepted (it was refused as "frozen"), the next view lists it with the
    back link of the need it links to, and the build succeeds (it failed "frozen")."""
    srcdir = _write(tmp_path, {"conf.py": CONF, "index.rst": INDEX, "other.rst": OTHER})
    make_app("html", srcdir=srcdir, freshenv=True).build()
    later = make_app("html", srcdir=srcdir, freshenv=False)
    get_needs_view(later)
    create_need(
        later,
        None,
        NeedItemSourceExternal(url="http://example.org/new.html"),
        "req",
        "New",
        id="NEW_1",
        links={"links": ["REQ_1"]},
    )
    view = get_needs_view(later)
    listed = (sorted(view), list(view["REQ_1"]["links_back"]))
    _touch(srcdir)
    later.build()
    assert listed == (["NEW_1", "REQ_1", "REQ_2"], ["NEW_1"])
