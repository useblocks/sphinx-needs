"""A ``needextend`` applies its options in the order they are written (#2641).

Two or three of ``:x:``, ``:+x:`` and ``:-x:`` on one field in one ``needextend`` give a
value that depends on their order: ``:+tags: z`` then ``:-tags:`` leaves no tags,
``:-tags:`` then ``:+tags: z`` leaves ``z``. The directive used to take its options
last written first, so each such pair gave the value of the reverse spelling. Both
markups hand the options over in the order written, and each is pinned here.

The last test is the upgrade: the order is stored in the environment, so an environment
pickled by an earlier ``ENV_DATA_VERSION`` holds the options of an unchanged document
last first. It must be read again, not reused.
"""

from __future__ import annotations

import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.application import Sphinx
from sphinx.testing.util import SphinxTestApp

from sphinx_needs import data
from sphinx_needs_testkit import build_warnings
from tests.util import needs_by_id

#: The last ``ENV_DATA_VERSION`` that stored a needextend's options last first; every
#: version up to it did.
STORED_LAST_FIRST = 40

CONF = """\
extensions = [{myst}"sphinx_needs"]
needs_build_json = True
needs_id_regex = "^[A-Z0-9_]+$"
"""

#: Each need: its own options, and the options of the one ``needextend`` on it, in the
#: order written. ``T_1`` to ``T_3`` are only link targets.
CASES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # the issue's two needs: a reset and an append, both orders
    "N_1": ((":tags: a",), (":+tags: z", ":-tags:")),
    "N_2": ((":tags: a",), (":-tags:", ":+tags: z")),
    # an append and a replace, both orders: a list field, a string field, a link type
    "A_1": ((":tags: a",), (":+tags: z", ":tags: y")),
    "A_2": ((":tags: a",), (":tags: y", ":+tags: z")),
    "S_1": ((":status: open",), (":+status: now", ":status: closed")),
    "S_2": ((":status: open",), (":status: closed", ":+status: now")),
    "L_1": ((":links: T_1",), (":+links: T_2", ":links: T_3")),
    "L_2": ((":links: T_1",), (":links: T_3", ":+links: T_2")),
    # all three on one field, both orders
    "X_1": ((":tags: a",), (":tags: y", ":-tags:", ":+tags: z")),
    "X_2": ((":tags: a",), (":+tags: z", ":-tags:", ":tags: y")),
    # one option: no order to apply, and nothing changes
    "O_1": ((":tags: a",), (":+tags: z",)),
}

#: What each need holds once extended: ``(tags, status, links)``. A need's links are
#: sorted once every needextend is applied, so ``L_2`` holds both, in that order.
EXPECTED: dict[str, tuple[list[str], str | None, list[str]]] = {
    "N_1": ([], None, []),
    "N_2": (["z"], None, []),
    "A_1": (["y"], None, []),
    "A_2": (["y", "z"], None, []),
    "S_1": ([], "closed", []),
    "S_2": ([], "closed now", []),
    "L_1": ([], None, ["T_3"]),
    "L_2": ([], None, ["T_2", "T_3"]),
    "X_1": (["z"], None, []),
    "X_2": (["y"], None, []),
    "O_1": (["a", "z"], None, []),
}


def _rst() -> str:
    lines = ["Order", "=====", ""]
    for target in ("T_1", "T_2", "T_3"):
        lines += [f".. req:: {target}", f"   :id: {target}", ""]
    for need_id, (own, _) in CASES.items():
        lines += [f".. req:: {need_id}", f"   :id: {need_id}"]
        lines += [f"   {option}" for option in own] + [""]
    for need_id, (_, extend) in CASES.items():
        lines += [f".. needextend:: {need_id}"]
        lines += [f"   {option}" for option in extend] + [""]
    return "\n".join(lines)


def _md() -> str:
    lines = ["# Order", ""]
    for target in ("T_1", "T_2", "T_3"):
        lines += [f"```{{req}} {target}", f":id: {target}", "```", ""]
    for need_id, (own, _) in CASES.items():
        lines += [f"```{{req}} {need_id}", f":id: {need_id}", *own, "```", ""]
    for need_id, (_, extend) in CASES.items():
        lines += [f"```{{needextend}} {need_id}", *extend, "```", ""]
    return "\n".join(lines)


PROJECTS = {
    "rst": [
        (Path("conf.py"), CONF.format(myst="")),
        (Path("index.rst"), _rst()),
    ],
    "md": [
        (Path("conf.py"), CONF.format(myst='"myst_parser", ')),
        (Path("index.md"), _md()),
    ],
}


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param({"buildername": "needs", "files": files}, id=markup)
        for markup, files in PROJECTS.items()
    ],
    indirect=True,
)
def test_options_apply_in_written_order(test_app: Sphinx) -> None:
    """Each need holds what its ``needextend``'s options give read top to bottom, in
    reStructuredText and in MyST alike, and the build warns of nothing."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    needs = needs_by_id(app)
    got = {
        need_id: (
            needs[need_id]["tags"],
            needs[need_id]["status"],
            needs[need_id]["links"],
        )
        for need_id in CASES
    }
    assert got == EXPECTED


def test_an_environment_from_before_is_read_again(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """An environment pickled by an ``ENV_DATA_VERSION`` that stored a needextend's
    options last first is read again, so an unchanged document gives the written order.

    The first build pickles the environment; it is then rewritten as version
    ``STORED_LAST_FIRST`` left it -- its number, and each needextend's options last
    first -- and the second build, over the unchanged source, must not reuse it.
    """
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    for path, text in PROJECTS["rst"]:
        (srcdir / path).write_text(text, encoding="utf-8")

    def build(*, fresh: bool) -> tuple[dict[str, Any], Path]:
        app = make_app("needs", srcdir=srcdir, freshenv=fresh)
        try:
            app.build()
            assert build_warnings(app) == []
            return needs_by_id(app), Path(app.doctreedir)
        finally:
            app.cleanup()

    needs, doctreedir = build(fresh=True)
    assert {i: needs[i]["tags"] for i in ("N_1", "N_2")} == {"N_1": [], "N_2": ["z"]}

    pickled = doctreedir / "environment.pickle"
    with pickled.open("rb") as stream:
        env = pickle.load(stream)
    assert data.ENV_DATA_VERSION > STORED_LAST_FIRST
    env.version = {**env.version, "sphinx_needs": STORED_LAST_FIRST}
    for extend in env._need_all_needextend.values():
        extend["modifications"].reverse()
        extend["list_modifications"].reverse()
    with pickled.open("wb") as stream:
        pickle.dump(env, stream, pickle.HIGHEST_PROTOCOL)

    needs, _ = build(fresh=False)
    assert {i: needs[i]["tags"] for i in ("N_1", "N_2")} == {"N_1": [], "N_2": ["z"]}
