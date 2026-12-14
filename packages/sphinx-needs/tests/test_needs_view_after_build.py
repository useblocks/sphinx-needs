"""The needs view asked for after the build has finished (#2683).

``get_needs_view()`` post-processes the needs the first time it is called in a build,
and returns the view it made on every later call. ``release_data_locks``, a
``build-finished`` handler at priority 9999, unlocks the needs for the next build of the
application. A call after it -- a ``build-finished`` handler of a higher priority, or
code after ``app.build()`` returns -- must return the finished view of a build that
post-processed the needs, not post-process a second time: that logged every warning of
the post-processing again and applied a ``needextend``'s ``+`` option again. After a
build that post-processed nothing (it failed before, or Sphinx 7 wrote nothing), such a
call post-processes once. The next build in the same process still post-processes once:
a fresh application over the same environment, and the same application built again,
whether or not the view was asked for after its first build.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
import sphinx
from sphinx.application import Sphinx
from sphinx.errors import ExtensionError
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.api import get_needs_view
from sphinx_needs_testkit import build_warnings

CONF = """\
extensions = ["sphinx_needs"]
needs_types = [
    dict(directive="req", title="Req", prefix="R_", color="#BFD8D2", style="node"),
]
"""

#: one need with a dead link (one warning of the post-processing) and a needextend
#: adding a tag to it (applied by the post-processing)
INDEX = """\
Index
=====

.. req:: A
   :id: REQ_1
   :links: NOPE

.. needextend:: REQ_1
   :+tags: added

.. toctree::

   other
"""

#: a second document, changed between two builds so that it is read again
OTHER = """\
Other
=====

.. req:: B
   :id: REQ_2
   :links: NOPE_2
"""

DEAD_1 = (
    "<srcdir>/index.rst:4: WARNING: Need 'REQ_1' has unknown outgoing link 'NOPE'"
    " in field 'links' [needs.link_outgoing]"
)
DEAD_2 = (
    "<srcdir>/other.rst:4: WARNING: Need 'REQ_2' has unknown outgoing link 'NOPE_2'"
    " in field 'links' [needs.link_outgoing]"
)

BUILDERS = pytest.mark.parametrize("buildername", ["needs", "html"])


def _project(tmp_path: Path) -> Path:
    (tmp_path / "conf.py").write_text(CONF, encoding="utf-8")
    (tmp_path / "index.rst").write_text(INDEX, encoding="utf-8")
    (tmp_path / "other.rst").write_text(OTHER, encoding="utf-8")
    return tmp_path


def _needs_warnings(app: SphinxTestApp, start: int = 0) -> list[str]:
    """The warnings of sphinx-needs the application emitted after ``start`` characters
    of its stream: a second application set up in one test also reports the nodes and
    directives the first one registered (``already registered``), which are not this
    test's."""
    emitted = build_warnings(app._warning.getvalue()[start:], srcdir=app.srcdir)
    return [record for record in emitted if "[needs." in record]


@BUILDERS
def test_a_handler_after_the_lock_release_gets_the_finished_view(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, buildername: str
) -> None:
    """A ``build-finished`` handler of a priority above ``release_data_locks``' 9999
    gets the view the build finished with: the warnings are logged once and the
    ``needextend`` applied once, as a handler of the default priority sees them."""
    seen: dict[str, list[str]] = {}

    def handler(name: str) -> Callable[[Sphinx, Exception | None], None]:
        def record(app: Sphinx, _exc: Exception | None) -> None:
            seen[name] = list(get_needs_view(app)["REQ_1"]["tags"])

        return record

    app = make_app(buildername, srcdir=_project(tmp_path), freshenv=True)
    app.connect("build-finished", handler("default"))
    app.connect("build-finished", handler("late"), priority=10_001)
    app.build()
    assert (seen, build_warnings(app)) == (
        {"default": ["added"], "late": ["added"]},
        [DEAD_1, DEAD_2],
    )


@BUILDERS
def test_a_call_after_the_build_gets_the_finished_view(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, buildername: str
) -> None:
    """Code after ``app.build()`` returns gets the view the build finished with, and
    asking twice changes nothing."""
    app = make_app(buildername, srcdir=_project(tmp_path), freshenv=True)
    app.build()
    tags = [list(get_needs_view(app)["REQ_1"]["tags"]) for _ in range(2)]
    assert (tags, build_warnings(app)) == ([["added"], ["added"]], [DEAD_1, DEAD_2])


@BUILDERS
def test_after_a_build_that_post_processed_nothing_a_call_post_processes_once(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, buildername: str
) -> None:
    """A build that failed after reading, before anything asked for the view, left
    nothing finished: a call after it post-processes the needs once, and they are
    resolved (the ``needextend`` applied, the warnings logged). That call leaves the
    needs finished, not locked: the application builds again, and that build reports
    its warnings once."""

    def fail(_app: Sphinx, _env: object) -> None:
        raise RuntimeError("failed after reading")

    srcdir = _project(tmp_path)
    app = make_app(buildername, srcdir=srcdir, freshenv=True)
    failing = app.connect("env-updated", fail)
    with pytest.raises(ExtensionError, match="failed after reading"):
        app.build()
    assert _needs_warnings(app) == []
    tags = [list(get_needs_view(app)["REQ_1"]["tags"]) for _ in range(2)]
    assert (tags, _needs_warnings(app)) == ([["added"], ["added"]], [DEAD_1, DEAD_2])
    app.disconnect(failing)
    start = len(app._warning.getvalue())
    (srcdir / "index.rst").write_text(INDEX + "\nChanged.\n", encoding="utf-8")
    app.build()
    tags = [list(get_needs_view(app)["REQ_1"]["tags"])]
    assert (tags, _needs_warnings(app, start)) == ([["added"]], [DEAD_1, DEAD_2])


@BUILDERS
@pytest.mark.parametrize("changed", [False, True], ids=["unchanged", "changed"])
def test_a_fresh_application_over_the_environment_post_processes_once(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    buildername: str,
    changed: bool,
) -> None:
    """A second application in the same process, over the environment the first one
    pickled, post-processes once: its warnings are logged once and the ``needextend``
    applied once, by the end of the build and of a call after it.

    Sphinx 7 does not write when no document is out of date ("no targets are out of
    date"), so for the unchanged build nothing has post-processed the needs when the lock
    is released: the handler after it post-processes them, once."""
    srcdir = _project(tmp_path)
    first = make_app(buildername, srcdir=srcdir, freshenv=True)
    first.build()
    assert _needs_warnings(first) == [DEAD_1, DEAD_2]
    if changed:
        (srcdir / "other.rst").write_text(OTHER + "\nChanged.\n", encoding="utf-8")
    second = make_app(buildername, srcdir=srcdir, freshenv=False)
    tags: list[list[str]] = []
    second.connect(
        "build-finished",
        lambda app, _exc: tags.append(list(get_needs_view(app)["REQ_1"]["tags"])),
        priority=10_001,
    )
    second.build()
    tags.append(list(get_needs_view(second)["REQ_1"]["tags"]))
    assert (tags, _needs_warnings(second)) == ([["added"], ["added"]], [DEAD_1, DEAD_2])


@BUILDERS
@pytest.mark.parametrize("asked", [False, True], ids=["not-asked", "asked-after"])
@pytest.mark.parametrize("changed", [False, True], ids=["unchanged", "changed"])
def test_an_application_built_again_post_processes_once(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    buildername: str,
    asked: bool,
    changed: bool,
) -> None:
    """The same application built again reports the warnings of its post-processing
    once, whether or not the view was asked for after its first build, and whether or
    not a document changed in between. Asking for the view after the first build used to
    post-process again, which left the needs locked, so that the next build refused to
    read: "Needs have already been post-processed and frozen.".

    Where the document holding the ``needextend`` and its need is read again, a call after
    the second build gets it applied once, and logs nothing. Where it is not, the second
    build post-processes that document's needs a second time, as it did before this
    test was written (the post-processing runs over every need of the environment), so
    their ``+`` option is not asserted there.

    Sphinx 7 does not write when no document is out of date ("no targets are out of
    date"), so nothing asks for the view and the unchanged build reports nothing; a call
    after it post-processes, and must leave the application buildable all the same: a
    third build, after a call, reports its warnings once (Sphinx 8 and later; none on
    Sphinx 7, which writes nothing again)."""
    srcdir = _project(tmp_path)
    app = make_app(buildername, srcdir=srcdir, freshenv=True)
    app.build()
    assert _needs_warnings(app) == [DEAD_1, DEAD_2]
    start = len(app._warning.getvalue())
    if asked:
        get_needs_view(app)
    if changed:
        (srcdir / "index.rst").write_text(INDEX + "\nChanged.\n", encoding="utf-8")
    app.build()
    written = changed or sphinx.version_info >= (8,)
    assert _needs_warnings(app, start) == ([DEAD_1, DEAD_2] if written else [])
    if changed:
        tags = list(get_needs_view(app)["REQ_1"]["tags"])
        assert (tags, _needs_warnings(app, start)) == (["added"], [DEAD_1, DEAD_2])
    get_needs_view(app)
    start = len(app._warning.getvalue())
    app.build()
    written_again = sphinx.version_info >= (8,)
    assert _needs_warnings(app, start) == ([DEAD_1, DEAD_2] if written_again else [])
