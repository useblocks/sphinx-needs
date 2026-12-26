"""The UNRELEASED needs.json draft "2a3", slice 1, end to end: the origins table.

Every test turns the draft on through its private switch (``tests/unreleased_draft.py``);
no released route reaches it. A chain of builds, all of sphinx-needs:

- A1 and A2, both named ``fw`` (two upstreams of one name, told different commits), each
  write a "2a3" file with their own entry;
- B, ``sys``, imports both (``I1_``, ``I2_``) and writes "2a3": the second ``fw`` is
  re-keyed ``fw~2``, and B adds its own entry;
- C, ``top``, imports B with a filter that leaves the ``I2_`` needs out: ``fw~2`` is named
  only by records C does not write, and is not copied.

Beside it: the file of B read through ``needs_external_needs`` (the same table and hop keys
as through ``needimport``), what a reader holds (one shared tuple per import and hop
pattern, at ``-j 2`` too, in a build's working copy as in the stored needs, and one text
per entry across hop patterns), one application built twice writing the same file, a
"2a2" import re-exported as "2a3" keeping every hop, the per-id builder's own table per
file and its findings warned once, the own entry read from a real work tree (read only
when the told table holds a valid ``git = true``), the told configuration and its
warnings, a dotted ``-D`` over ``[needs.json_origin]``, a told commit that reads nothing
again, the private surface (no released route imports ``_origins``), and
sphinx-codelinks' local-link field, which no "2a3" file carries.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sphinx.util.parallel import parallel_available

from sphinx_needs._need_source import UpstreamOrigins
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import NeedItemSource
from sphinx_needs_testkit import build_warnings
from tests.test_git_files import _env as _git_env
from tests.unreleased_draft import unreleased_draft
from ub_needs_exchange import _origins

BETA = "[needs.beta]"
COMMIT_A = "a" * 40
COMMIT_B = "b" * 40
COMMIT_TOLD = "0123456789abcdef0123456789abcdef01234567"

#: The told table that asks for the work tree's facts (rule 17: nothing else reads it).
GIT = {"git": True}


@pytest.fixture(autouse=True)
def _switch() -> Iterator[None]:
    with unreleased_draft():
        yield


def _conf(
    name: str | None, *, origin: dict[str, Any] | None = None, **extra: Any
) -> str:
    lines = [
        *([f"project = {name!r}"] if name else []),
        'version = "1.0"',
        'extensions = ["sphinx_needs"]',
        'exclude_patterns = ["_build"]',
        'needs_json_format_version = "2a3"',
    ]
    if origin is not None:
        lines.append(f"needs_json_origin = {origin!r}")
    lines += [f"{key} = {value!r}" for key, value in extra.items()]
    return "\n".join(lines) + "\n"


def _write(srcdir: Path, files: dict[str, str]) -> Path:
    srcdir.mkdir(parents=True)
    for name, text in files.items():
        (srcdir / name).parent.mkdir(parents=True, exist_ok=True)
        (srcdir / name).write_text(text, encoding="utf-8")
    return srcdir


def _build(
    make_app: Any, srcdir: Path, buildername: str = "needs", **kwargs: Any
) -> Any:
    kwargs.setdefault("freshenv", True)
    app = make_app(buildername, srcdir=srcdir, **kwargs)
    try:
        app.build()
    finally:
        app.cleanup()
    return app


def _document(app: Any, name: str = "needs.json") -> dict[str, Any]:
    return json.loads(Path(app.outdir, name).read_text(encoding="utf-8"))


def _hops(document: dict[str, Any]) -> dict[str, list[str | None]]:
    return {
        record["id"]: [hop.get("origin") for hop in record["source"]]
        for record in document["needs"]
    }


def _told(commit: str) -> dict[str, Any]:
    return {
        "git": False,
        "commit": commit,
        "remote": "https://github.com/example-org/example-firmware.git",
        "repo_path": "docs",
    }


def _fw_entry(commit: str) -> dict[str, Any]:
    return {
        "project": {"name": "fw", "version": "1.0"},
        "repositories": {
            "github.com/example-org/example-firmware": {
                "git": {
                    "commit": commit,
                    "remote": {
                        "host": "github.com",
                        "path": "example-org/example-firmware",
                    },
                }
            }
        },
        "roots": {
            "srcdir": {
                "repo": "github.com/example-org/example-firmware",
                "repo_path": "docs",
            }
        },
    }


A_INDEX = """\
A
=

.. req:: One
   :id: REQ_1

.. req:: Two
   :id: REQ_2
"""


def _recording(reads: list[str]) -> Any:
    """An ``env-before-read-docs`` handler recording the documents a build reads."""

    def record(_app: Any, _env: Any, docnames: list[str]) -> None:
        reads.extend(docnames)

    return record


def _warnings(app: Any) -> list[str]:
    return [w for w in build_warnings(app) if BETA not in w]


@pytest.fixture
def chain(make_app: Any, tmp_path: Path) -> dict[str, Any]:
    a1 = _build(
        make_app,
        _write(
            tmp_path / "a1",
            {"conf.py": _conf("fw", origin=_told(COMMIT_A)), "index.rst": A_INDEX},
        ),
    )
    a2 = _build(
        make_app,
        _write(
            tmp_path / "a2",
            {"conf.py": _conf("fw", origin=_told(COMMIT_B)), "index.rst": A_INDEX},
        ),
    )
    b_src = _write(
        tmp_path / "b",
        {
            "conf.py": _conf("sys", origin={"git": False}),
            "index.rst": (
                "B\n=\n\n.. needimport:: a1.json\n   :id_prefix: I1_\n\n"
                ".. needimport:: a2.json\n   :id_prefix: I2_\n\n"
                ".. req:: Own\n   :id: SYS_1\n"
            ),
        },
    )
    shutil.copy(Path(a1.outdir, "needs.json"), b_src / "a1.json")
    shutil.copy(Path(a2.outdir, "needs.json"), b_src / "a2.json")
    b = _build(make_app, b_src)
    b_id = _build(make_app, b_src, "needs_id")
    c_src = _write(
        tmp_path / "c",
        {
            "conf.py": _conf("top", origin={"git": False}),
            "index.rst": (
                "C\n=\n\n.. needimport:: b.json\n   :id_prefix: C_\n"
                '   :filter: "I2_" not in id\n'
            ),
        },
    )
    shutil.copy(Path(b.outdir, "needs.json"), c_src / "b.json")
    c = _build(make_app, c_src)
    return {"a1": a1, "a2": a2, "b": b, "b_id": b_id, "c": c}


def test_the_chain_builds_without_warnings(chain: dict[str, Any]) -> None:
    for name, app in chain.items():
        assert _warnings(app) == [], name


def test_each_writer_writes_its_own_entry(chain: dict[str, Any]) -> None:
    a1 = _document(chain["a1"])
    assert a1["format_version"] == "2a3"
    assert [key for key in a1 if key != "created"] == [
        "format_version",
        "project",
        "creator",
        "origins",
        "needs",
    ]
    assert json.dumps(a1["origins"]) == json.dumps({"fw": _fw_entry(COMMIT_A)})
    # a hop of the writer's own build names its own entry by having no origin
    assert _hops(a1) == {"REQ_1": [None], "REQ_2": [None]}


def test_a_collision_is_re_keyed_and_the_own_entry_joins(chain: dict[str, Any]) -> None:
    b = _document(chain["b"])
    assert json.dumps(b["origins"]) == json.dumps(
        {
            "fw": _fw_entry(COMMIT_A),
            "fw~2": _fw_entry(COMMIT_B),
            "sys": {
                "project": {"name": "sys", "version": "1.0"},
                "roots": {"srcdir": {}},
            },
        }
    )
    assert _hops(b) == {
        "I1_REQ_1": ["fw", None, None],
        "I1_REQ_2": ["fw", None, None],
        "I2_REQ_1": ["fw~2", None, None],
        "I2_REQ_2": ["fw~2", None, None],
        "SYS_1": [None],
    }


def test_an_entry_only_filtered_records_name_is_not_copied(
    chain: dict[str, Any],
) -> None:
    c = _document(chain["c"])
    assert list(c["origins"]) == ["fw", "sys", "top"]
    assert c["origins"]["fw"] == _fw_entry(COMMIT_A)
    assert _hops(c) == {
        "C_I1_REQ_1": ["fw", "sys", "sys", None, None],
        "C_I1_REQ_2": ["fw", "sys", "sys", None, None],
        "C_SYS_1": ["sys", None, None],
    }


def test_an_entry_only_builder_filtered_records_name_is_not_copied(
    make_app: Any, chain: dict[str, Any], tmp_path: Path
) -> None:
    """Rule 20 on the writer's own filter: with ``needs_builder_filter`` leaving out the
    ``I2_`` needs, B writes no ``fw~2`` (its records hold it, and are not written), and
    the ``fw`` of A1 keeps its key."""
    src = Path(chain["b"].srcdir)
    conf = (src / "conf.py").read_text(encoding="utf-8")
    filtered = _write(
        tmp_path / "b_filtered",
        {
            "conf.py": conf + "needs_builder_filter = '\"I2_\" not in id'\n",
            "index.rst": (src / "index.rst").read_text(encoding="utf-8"),
        },
    )
    for name in ("a1.json", "a2.json"):
        shutil.copy(src / name, filtered / name)
    app = _build(make_app, filtered)
    assert _warnings(app) == []
    document = _document(app)
    assert list(document["origins"]) == ["fw", "sys"]
    assert document["origins"]["fw"] == _fw_entry(COMMIT_A)
    assert _hops(document) == {
        "I1_REQ_1": ["fw", None, None],
        "I1_REQ_2": ["fw", None, None],
        "SYS_1": [None],
    }


def _upstream_keys(document: dict[str, Any]) -> dict[str, list[str]]:
    """Each record's upstream hops' written origins (a hop of the writer's own build has
    none)."""
    return {
        record_id: [origin for origin in hops if origin is not None]
        for record_id, hops in _hops(document).items()
    }


def test_needs_external_needs_reads_the_table_as_needimport_does(
    make_app: Any, chain: dict[str, Any], tmp_path: Path
) -> None:
    """The "2a3" file of B read through ``needs_external_needs`` (under the switch, as
    ``needimport`` reads it): each need holds the entries its hops name, and the file
    written carries the same table and upstream hop keys as the ``needimport`` route."""
    b_json = Path(chain["b"].outdir, "needs.json")
    b_origins = _document(chain["b"])["origins"]
    imported = _write(
        tmp_path / "c_import",
        {
            "conf.py": _conf("top", origin={"git": False}),
            "index.rst": "C\n=\n\n.. needimport:: b.json\n   :id_prefix: C_\n",
        },
    )
    external = _write(
        tmp_path / "c_external",
        {
            "conf.py": _conf(
                "top",
                origin={"git": False},
                needs_builder_filter="",
                needs_external_needs=[
                    {
                        "base_url": "http://x.example",
                        "json_path": "b.json",
                        "id_prefix": "C_",
                    }
                ],
            ),
            "index.rst": "C\n=\n",
        },
    )
    for src in (imported, external):
        shutil.copy(b_json, src / "b.json")
    by_import, by_external = _build(make_app, imported), _build(make_app, external)
    assert _warnings(by_import) == _warnings(by_external) == []
    needs = SphinxNeedsData(by_external.env).get_needs_view()
    imported_needs = SphinxNeedsData(by_import.env).get_needs_view()
    held = {
        need_id: needs[need_id].source.upstream_origins
        for need_id in ("C_I1_REQ_1", "C_I2_REQ_1", "C_SYS_1")
    }
    fw, fw2, sys_ = (
        json.dumps(b_origins[key], ensure_ascii=False) for key in ("fw", "fw~2", "sys")
    )
    assert held == {
        "C_I1_REQ_1": (fw, sys_, sys_),
        "C_I2_REQ_1": (fw2, sys_, sys_),
        "C_SYS_1": (sys_,),
    }
    assert held["C_I1_REQ_1"][1] is held["C_SYS_1"][0]
    for need_id, tuple_ in held.items():
        assert imported_needs[need_id].source.upstream_origins == tuple_
    import_document, external_document = _document(by_import), _document(by_external)
    assert list(external_document["origins"]) == ["fw", "fw~2", "sys", "top"]
    assert json.dumps(external_document["origins"]) == json.dumps(
        import_document["origins"]
    )
    assert (
        _upstream_keys(external_document)
        == _upstream_keys(import_document)
        == {
            "C_I1_REQ_1": ["fw", "sys", "sys"],
            "C_I1_REQ_2": ["fw", "sys", "sys"],
            "C_I2_REQ_1": ["fw~2", "sys", "sys"],
            "C_I2_REQ_2": ["fw~2", "sys", "sys"],
            "C_SYS_1": ["sys"],
        }
    )


def test_a_per_id_file_carries_its_own_table_and_keys(chain: dict[str, Any]) -> None:
    """Rule 3: the same need's hop is ``fw~2`` in needs.json and ``fw`` in its own file."""
    one = _document(chain["b_id"], "needs_id/I2_REQ_1.json")
    assert list(one["origins"]) == ["fw", "sys"]
    assert one["origins"]["fw"] == _fw_entry(COMMIT_B)
    assert _hops(one) == {"I2_REQ_1": ["fw", None, None]}


def test_the_per_id_builder_warns_the_told_table_s_findings_once(
    make_app: Any, tmp_path: Path
) -> None:
    """The own entry is read, and its told table checked, once per writer: the per-id
    builder writes a file per need and warns a finding once."""
    app = _build(
        make_app,
        _write(
            tmp_path / "p",
            {
                "conf.py": _conf("fw", origin={"git": False, "commit": "NOT-A-SHA"}),
                "index.rst": A_INDEX,
            },
        ),
        "needs_id",
    )
    for need_id in ("REQ_1", "REQ_2"):
        assert list(_document(app, f"needs_id/{need_id}.json")["origins"]) == ["fw"]
    assert _warnings(app) == [
        "WARNING: needs_json_origin: the value of 'commit' is not valid "
        "(json_origin_invalid); it is not told [needs.config]"
    ]


def test_the_needs_of_one_import_share_what_they_hold(chain: dict[str, Any]) -> None:
    """What a reader holds (rule 13), shared: one tuple per import and hop pattern,
    one text per entry; the text is the
    entry's JSON in the file's key order."""
    needs = SphinxNeedsData(chain["b"].env).get_needs_view()
    sources = {need_id: needs[need_id].source for need_id in needs}
    for source in sources.values():
        assert isinstance(source, NeedItemSource)
    one, two = sources["I1_REQ_1"], sources["I1_REQ_2"]
    assert one.upstream_origins is two.upstream_origins
    assert len(one.upstream_origins) == len(one.upstream) == 1
    other = sources["I2_REQ_1"].upstream_origins
    assert other is sources["I2_REQ_2"].upstream_origins
    assert other is not one.upstream_origins
    text = one.upstream_origins[0]
    assert text == json.dumps(_fw_entry(COMMIT_A), ensure_ascii=False)
    assert sources["SYS_1"].upstream_origins == ()


def test_a_build_s_working_copy_shares_what_its_stored_need_holds(
    chain: dict[str, Any],
) -> None:
    """What a reader holds (rule 13), shared over a build's working copy (#2702): each need of the view is the build's
    own copy of a stored need, and holds the stored need's very source, so the tuple an
    import shares is not copied per need nor per build; the sharing holds on the stored
    needs as on the view."""
    data = SphinxNeedsData(chain["b"].env)
    stored, view = data._stored_needs, data.get_needs_view()
    assert sorted(stored) == sorted(view)
    for need_id in view:
        assert view[need_id] is not stored[need_id]
        assert view[need_id].source is stored[need_id].source
    for needs in (stored, view):
        one, two = needs["I1_REQ_1"].source, needs["I1_REQ_2"].source
        assert isinstance(one, NeedItemSource) and isinstance(two, NeedItemSource)
        assert one.upstream_origins is two.upstream_origins
        assert one.upstream_origins[0] is not None


@pytest.mark.parametrize("edit", [False, True], ids=["unchanged", "page_edited"])
def test_one_application_built_twice_writes_the_same_file(
    make_app: Any, chain: dict[str, Any], tmp_path: Path, edit: bool
) -> None:
    """Each stage of the chain built twice by one application (#2702's case), with the
    importing page read again or not, writes the same "2a3" file, ``created`` aside."""
    for stage in ("a1", "b", "c"):
        src = tmp_path / f"{stage}_twice"
        shutil.copytree(
            chain[stage].srcdir, src, ignore=shutil.ignore_patterns("_build")
        )
        # the copy keeps the source's mtime; an hour old pins the slow case, where the
        # page is read long after it was written
        old = time.time_ns() - 3_600_000_000_000
        os.utime(src / "index.rst", ns=(old, old))
        reads: list[str] = []
        app = make_app("needs", srcdir=src, freshenv=True)
        app.connect("env-before-read-docs", _recording(reads))
        try:
            app.build()
            first = _document(app)
            if edit:
                index = src / "index.rst"
                # Sphinx re-reads a page whose mtime is later than the time it was READ,
                # so stamp past both the file's mtime and the present, whatever the
                # file system's resolution
                stamp = max(index.stat().st_mtime_ns, time.time_ns()) + 2_000_000_000
                index.write_text(
                    index.read_text(encoding="utf-8") + "\nMore prose.\n",
                    encoding="utf-8",
                )
                os.utime(index, ns=(stamp, stamp))
            app.build()
            second = _document(app)
        finally:
            app.cleanup()
        assert reads == (["index", "index"] if edit else ["index"]), stage
        assert _warnings(app) == [], stage
        first.pop("created")
        second.pop("created")
        assert json.dumps(second) == json.dumps(first), stage
        assert json.dumps(first) == json.dumps(
            {k: v for k, v in _document(chain[stage]).items() if k != "created"}
        ), stage


def test_two_hop_patterns_holding_one_entry_share_its_text() -> None:
    """What a reader holds (rule 13), shared: one text per entry of an import, whatever hop pattern holds it -- not only
    one tuple per pattern (tuples equal by value would be shared anyway)."""
    fw = {"project": {"name": "fw", "version": "1"}, "roots": {"srcdir": {}}}
    other = {"project": {"name": "x", "version": "1"}, "roots": {"srcdir": {}}}
    held = UpstreamOrigins(
        lambda hops: _origins.hold({"fw": fw, "x": other}, "fw", hops)
    )
    one = held([{"kind": "page"}])
    two = held([{"kind": "page", "origin": "x"}, {"kind": "page"}])
    assert one == (json.dumps(fw),)
    assert two == (json.dumps(other), json.dumps(fw))
    assert one[0] is two[1]


def test_a_2a2_import_is_re_exported_with_every_hop(
    make_app: Any, tmp_path: Path
) -> None:
    """Rules 13 and 25: a "2a2" import holds ``None`` per hop, aligned, never ``()``; re-exported
    as "2a3" it keeps every hop, and its origin names no entry."""
    up = _build(
        make_app,
        _write(
            tmp_path / "up",
            {
                "conf.py": _conf("fw").replace('"2a3"', '"2a2"'),
                "index.rst": A_INDEX,
            },
        ),
    )
    up_document = _document(up)
    assert up_document["format_version"] == "2a2"
    src = _write(
        tmp_path / "down",
        {
            "conf.py": _conf("sys", origin={"git": False}),
            "index.rst": "B\n=\n\n.. needimport:: up.json\n   :id_prefix: U_\n",
        },
    )
    shutil.copy(Path(up.outdir, "needs.json"), src / "up.json")
    down = _build(make_app, src)
    assert _warnings(down) == []
    needs = SphinxNeedsData(down.env).get_needs_view()
    one, two = needs["U_REQ_1"].source, needs["U_REQ_2"].source
    assert isinstance(one, NeedItemSource) and isinstance(two, NeedItemSource)
    assert one.upstream_origins == (None,) * len(one.upstream) == (None,)
    assert one.upstream_origins is two.upstream_origins
    written = _document(down)
    assert list(written["origins"]) == ["sys"]
    up_records = {r["id"]: r for r in up_document["needs"]}
    for record in written["needs"]:
        upstream = up_records[record["id"][len("U_") :]]["source"]
        # every upstream hop kept, its origin filled on read and written as its key
        assert record["source"][: len(upstream)] == [
            {**hop, "origin": "fw"} for hop in upstream
        ]


@pytest.mark.skipif(not parallel_available, reason="Parallel execution not supported")
def test_the_sharing_holds_at_j2_and_through_the_pickled_environment(
    make_app: Any, tmp_path: Path
) -> None:
    up = _build(
        make_app,
        _write(
            tmp_path / "up",
            {"conf.py": _conf("fw", origin=_told(COMMIT_A)), "index.rst": A_INDEX},
        ),
    )
    pages = {f"page_{n}.rst": f"Page {n}\n======\n" for n in range(6)}
    pages["page_2.rst"] += "\n.. needimport:: up.json\n   :id_prefix: P_\n"
    index = "B\n=\n\n.. toctree::\n\n" + "".join(f"   page_{n}\n" for n in range(6))
    src = _write(
        tmp_path / "down",
        {"conf.py": _conf("sys", origin={"git": False}), "index.rst": index, **pages},
    )
    shutil.copy(Path(up.outdir, "needs.json"), src / "up.json")
    reads: list[str] = []
    app = make_app("needs", srcdir=src, freshenv=True, parallel=2)
    app.connect("env-before-read-docs", _recording(reads))
    try:
        app.build()
    finally:
        app.cleanup()
    assert len(reads) == 7
    assert app.parallel == 2
    needs = SphinxNeedsData(app.env).get_needs_view()
    assert (
        needs["P_REQ_1"].source.upstream_origins
        is needs["P_REQ_2"].source.upstream_origins
    )
    # the environment as the next build unpickles it
    again = make_app("needs", srcdir=src, freshenv=False)
    try:
        again.build()
    finally:
        again.cleanup()
    needs = SphinxNeedsData(again.env).get_needs_view()
    one, two = needs["P_REQ_1"].source, needs["P_REQ_2"].source
    assert one.upstream_origins is two.upstream_origins
    assert one.upstream_origins[0] is not None


def _work_tree(root: Path, home: Path, *, remote: bool = True) -> str:
    """Make ``root`` a git repository of one commit (on ``main``), whose ``origin`` is
    ``git@gitlab.example.com:group/sub/fw.git`` (none with ``remote=False``), in the git
    environment ``test_git_files.py`` uses (``HOME`` and ``XDG_CONFIG_HOME`` at ``home``,
    no system configuration); return the commit."""
    git = shutil.which("git")
    if git is None:
        pytest.skip("needs git")
    home.mkdir(exist_ok=True)

    def run(*args: str) -> str:
        return subprocess.run(
            [git, "-c", "init.defaultBranch=main", *args],
            cwd=root,
            env=_git_env(home),
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    run("init", "-q")
    run("add", ".")
    run("commit", "-q", "-m", "one")
    if remote:
        run("remote", "add", "origin", "git@gitlab.example.com:group/sub/fw.git")
    return run("rev-parse", "HEAD")


def test_the_own_entry_is_read_from_the_work_tree(
    make_app: Any, tmp_path: Path
) -> None:
    root = tmp_path / "repo"
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=GIT), "index.rst": A_INDEX}
    )
    commit = _work_tree(root, tmp_path / "home")
    app = _build(make_app, src)
    assert _warnings(app) == []
    entry = _document(app)["origins"]["fw"]
    assert json.dumps(entry) == json.dumps(
        {
            "project": {"name": "fw", "version": "1.0"},
            "repositories": {
                "gitlab.example.com/group/sub/fw": {
                    "git": {
                        "commit": commit,
                        "branch": "main",
                        "remote": {
                            "host": "gitlab.example.com",
                            "path": "group/sub/fw",
                        },
                        "shallow": False,
                    }
                }
            },
            "roots": {
                "srcdir": {
                    "repo": "gitlab.example.com/group/sub/fw",
                    "repo_path": "docs",
                }
            },
        }
    )


def test_a_repo_path_that_is_not_utf8_is_not_written(
    make_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 15: a ``repo_path`` whose bytes are not UTF-8 is not written, so the
    ``srcdir`` root names its repository and no ``repo_path`` (rule 7: absent when not
    known). The files reader is handed the source directory's child ``a<FF>b`` as
    Python holds such a name (a surrogate escape), through ``test_git_files.py``'s
    stand-in that makes it an existing directory, since only some file systems can
    make it (``test_git_files.py`` pins the reader alone)."""
    from sphinx_needs import _git
    from tests.test_git_files import _Aliased

    def read_work_tree(directory: Any) -> Any:
        alias = os.path.join(os.fspath(directory), "a\udcffb")
        return _git._read_work_tree_where(alias, _Aliased(alias, Path(directory)))

    monkeypatch.setattr(_git, "read_work_tree", read_work_tree)
    root = tmp_path / "repo"
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=GIT), "index.rst": A_INDEX}
    )
    commit = _work_tree(root, tmp_path / "home")
    app = _build(make_app, src)
    assert _warnings(app) == []
    entry = _document(app)["origins"]["fw"]
    repository = "gitlab.example.com/group/sub/fw"
    assert entry["repositories"][repository]["git"]["commit"] == commit
    assert entry["roots"] == {"srcdir": {"repo": repository}}


#: How ``json_origin_remote_unsure`` names the way out: the key in both spellings.
TELL_REMOTE = (
    "to write one, tell it: the key 'remote' of needs_json_origin (conf.py) or of "
    "[needs.json_origin] (ubproject.toml) [needs.config]"
)

#: The warning of a remote rule 16.9 left out for an include.
REMOTE_UNSURE_INCLUDE = (
    "WARNING: needs_json_origin: the remote is not written: the repository's git "
    "configuration includes another file ([include] or [includeIf]) "
    f"(json_origin_remote_unsure); {TELL_REMOTE}"
)


@pytest.mark.parametrize(
    ("url", "lines", "warning"),
    [
        pytest.param(
            None,
            '[includeIf "gitdir:/nowhere/"]\n\tpath = /nowhere/creds.config\n',
            REMOTE_UNSURE_INCLUDE,
            id="include",
        ),
        pytest.param(
            "/srv/git/fw.git",
            "[include]\n\tpath = more.conf\n",
            REMOTE_UNSURE_INCLUDE,
            id="include-beside-a-url-that-does-not-reduce",
        ),
        pytest.param(
            None,
            '[url "https://mirror.example.org/"]\n\tinsteadOf = git@gitlab\n',
            "WARNING: needs_json_origin: the remote is not written: the repository's "
            "git configuration rewrites the origin url (an insteadOf value is a prefix "
            f"of it) (json_origin_remote_unsure); {TELL_REMOTE}",
            id="insteadOf",
        ),
    ],
)
def test_a_remote_left_out_is_one_warning(
    make_app: Any, tmp_path: Path, url: str | None, lines: str, warning: str
) -> None:
    """Rules 16.9 and 17: a work tree whose configuration includes a
    file, or rewrites the origin url by ``insteadOf``, writes its repository without a
    remote -- keyed by its root, ``srcdir`` -- and ONE warning naming the cause and the
    way out. A build run with ``-W`` fails on it, as on any configuration warning.

    An include beside a url says that the configuration includes another file, whether
    or not that url reduces by rule 6 (``/srv/git/fw.git`` does not): rule 16 gave a url,
    so the text is never the one of an include with no url
    (:func:`test_an_include_with_no_url_is_one_warning`)."""
    root = tmp_path / "repo"
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=GIT), "index.rst": A_INDEX}
    )
    commit = _work_tree(root, tmp_path / "home")
    config_file = root / ".git" / "config"
    if url is not None:
        text = config_file.read_text(encoding="utf-8")
        assert "git@gitlab.example.com:group/sub/fw.git" in text
        text = text.replace("git@gitlab.example.com:group/sub/fw.git", url)
        config_file.write_text(text, encoding="utf-8")
        assert _origins.reduce_remote(url) is None
    with config_file.open("a", encoding="utf-8") as config:
        config.write(lines)
    app = _build(make_app, src)
    assert _warnings(app) == [warning]
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "repositories": {
            "srcdir": {"git": {"commit": commit, "branch": "main", "shallow": False}}
        },
        "roots": {"srcdir": {"repo": "srcdir", "repo_path": "docs"}},
    }


def test_a_build_that_writes_two_files_warns_once(
    make_app: Any, tmp_path: Path
) -> None:
    """Rule 17: every ``json_origin_*`` finding is given ONCE per build,
    however many files the build writes: the html builder with ``needs_build_json`` AND
    ``needs_build_json_per_id`` makes a writer for each (each reads the work tree), and
    the warning is given once, not twice. Both files are written."""
    root = tmp_path / "repo"
    src = _write(
        root / "docs",
        {
            "conf.py": _conf(
                "fw", origin=GIT, needs_build_json=True, needs_build_json_per_id=True
            ),
            "index.rst": A_INDEX,
        },
    )
    _work_tree(root, tmp_path / "home")
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write("[include]\n\tpath = more.conf\n")
    app = _build(make_app, src, "html")
    assert _warnings(app) == [REMOTE_UNSURE_INCLUDE]
    assert "origins" in _document(app)
    assert list(Path(app.outdir, "needs_id").glob("*.json"))


def test_a_build_that_writes_two_files_gives_the_reftable_reason_once(
    make_app: Any, tmp_path: Path
) -> None:
    """Rule 15.10 with rule 17's once, for the reason, which is warned by a call of
    its own:
    a repository on the reftable ref backend, written by hand as git writes one, read
    by the html builder with ``needs_build_json`` AND ``needs_build_json_per_id`` (a
    writer for each): the reason is given once, not twice. Both files are written."""
    from tests.test_git_files import _reftable

    src = _reftable(tmp_path / "repo")
    conf = _conf("fw", origin=GIT, needs_build_json=True, needs_build_json_per_id=True)
    (src / "conf.py").write_text(conf, encoding="utf-8")
    (src / "index.rst").write_text(A_INDEX, encoding="utf-8")
    app = _build(make_app, src, "html")
    assert _warnings(app) == [
        "WARNING: needs_json_origin: the repository keeps its refs in the reftable "
        "format, which is not read: no commit, so no repository is written "
        "[needs.config]"
    ]
    assert "origins" in _document(app)
    assert list(Path(app.outdir, "needs_id").glob("*.json"))


def test_a_told_remote_silences_the_warning(make_app: Any, tmp_path: Path) -> None:
    """Rule 17: the way out the warning names -- a told ``remote`` -- writes that remote
    and silences it; nothing else is told but ``git = true``, so the rest is read."""
    root = tmp_path / "repo"
    told = {"git": True, "remote": "https://gitlab.example.com/group/sub/fw.git"}
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=told), "index.rst": A_INDEX}
    )
    commit = _work_tree(root, tmp_path / "home")
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write("[include]\n\tpath = more.conf\n")
    app = _build(make_app, src)
    assert _warnings(app) == []
    git = _document(app)["origins"]["fw"]["repositories"][
        "gitlab.example.com/group/sub/fw"
    ]["git"]
    assert git["commit"] == commit
    assert git["remote"] == {"host": "gitlab.example.com", "path": "group/sub/fw"}


def _calls_of_the_reader(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The directories the files reader is called with, recorded (it still reads)."""
    from sphinx_needs import _git

    calls: list[Any] = []
    read_work_tree = _git.read_work_tree
    monkeypatch.setattr(
        _git,
        "read_work_tree",
        lambda directory: calls.append(directory) or read_work_tree(directory),
    )
    return calls


@pytest.mark.parametrize("route", ["conf.py", "ubproject.toml"])
def test_a_told_git_that_is_not_a_boolean_reads_nothing(
    make_app: Any, tmp_path: Path, route: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 17: a told ``git = 0`` is not valid: a warning at the key ``git``, and it is
    not told -- so, as with nothing told, the work tree is not read: the files reader is
    never called, and no repository is written. Only a valid ``true`` (a boolean, or the
    text ``"true"``) reads it."""
    calls = _calls_of_the_reader(monkeypatch)
    files = {
        "conf.py": _conf("fw", origin={"git": 0} if route == "conf.py" else None),
        "index.rst": A_INDEX,
    }
    if route == "ubproject.toml":
        files["conf.py"] += 'needs_from_toml = "ubproject.toml"\n'
        files["ubproject.toml"] = "[needs.json_origin]\ngit = 0\n"
    root = tmp_path / "repo"
    src = _write(root / "docs", files)
    _work_tree(root, tmp_path / "home")
    app = _build(make_app, src)
    assert _warnings(app) == [
        "WARNING: needs_json_origin: the value of 'git' is not valid "
        "(json_origin_invalid); it is not told [needs.config]"
    ]
    assert calls == []
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "roots": {"srcdir": {}},
    }


#: A VALID told ``git`` by each route: conf.py's boolean, conf.py's text, and ``-D``.
VALID_GIT_ROUTES = ["conf.py-boolean", "conf.py-text", "-D"]


def _told_git(route: str, value: bool) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """The ``needs_json_origin`` and the ``-D`` overrides that tell ``git = value``."""
    if route == "-D":
        return None, {"needs_json_origin.git": str(value).lower()}
    return {"git": value if route == "conf.py-boolean" else str(value).lower()}, {}


@pytest.mark.parametrize("route", VALID_GIT_ROUTES)
def test_a_told_git_true_reads_the_work_tree(
    make_app: Any, tmp_path: Path, route: str
) -> None:
    """Rule 17: ``git = true`` (a boolean, or the text ``"true"``) is valid and reads
    the work tree, with no warning."""
    origin, overrides = _told_git(route, True)
    root = tmp_path / "repo"
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=origin), "index.rst": A_INDEX}
    )
    commit = _work_tree(root, tmp_path / "home")
    app = _build(make_app, src, confoverrides=overrides)
    assert _warnings(app) == []
    entry = _document(app)["origins"]["fw"]
    assert entry["repositories"]["gitlab.example.com/group/sub/fw"]["git"][
        "commit"
    ] == (commit)


@pytest.mark.parametrize("route", VALID_GIT_ROUTES)
def test_a_told_git_false_reads_nothing(
    make_app: Any, tmp_path: Path, route: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 17: ``git = false`` (a boolean, or the text ``"false"``) is valid and reads
    nothing: the files reader is never called, and no repository is written."""
    calls = _calls_of_the_reader(monkeypatch)
    origin, overrides = _told_git(route, False)
    root = tmp_path / "repo"
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=origin), "index.rst": A_INDEX}
    )
    _work_tree(root, tmp_path / "home")
    app = _build(make_app, src, confoverrides=overrides)
    assert _warnings(app) == []
    assert calls == []
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "roots": {"srcdir": {}},
    }


def test_nothing_told_reads_nothing(
    make_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 17: git facts are written only on request: with no ``needs_json_origin``, a
    project in a work tree, whose configuration includes another file, reads nothing --
    the files reader is never called, no repository is written, and nothing is warned
    (no remote was left out, since none was read). Control: the same project told
    ``git = true`` writes its repository and warns."""
    calls = _calls_of_the_reader(monkeypatch)
    root = tmp_path / "repo"
    src = _write(root / "docs", {"conf.py": _conf("fw"), "index.rst": A_INDEX})
    commit = _work_tree(root, tmp_path / "home")
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write("[include]\n\tpath = more.conf\n")
    app = _build(make_app, src)
    assert _warnings(app) == []
    assert calls == []
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "roots": {"srcdir": {}},
    }
    (src / "conf.py").write_text(_conf("fw", origin=GIT), encoding="utf-8")
    app = _build(make_app, src)
    assert _warnings(app) == [REMOTE_UNSURE_INCLUDE]
    assert len(calls) == 1
    git = _document(app)["origins"]["fw"]["repositories"]["srcdir"]["git"]
    assert git["commit"] == commit


def test_a_told_commit_alone_reads_nothing(
    make_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 17: told keys imply nothing: a told ``commit`` alone, in a work tree on a
    branch with a remote, writes that commit and nothing read -- no branch, no remote,
    no ``shallow``, no ``repo_path`` -- and the files reader is never called."""
    calls = _calls_of_the_reader(monkeypatch)
    root = tmp_path / "repo"
    told = {"commit": COMMIT_TOLD}
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=told), "index.rst": A_INDEX}
    )
    _work_tree(root, tmp_path / "home")
    app = _build(make_app, src)
    assert _warnings(app) == []
    assert calls == []
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "repositories": {"srcdir": {"git": {"commit": COMMIT_TOLD}}},
        "roots": {"srcdir": {"repo": "srcdir"}},
    }


#: Projects whose file needs no own entry, each with ``git = true`` told, so that
#: reading nothing is the rule each names and not the request missing: a file that
#: writes no record (and so no hop), one written without ``source``, and a project
#: that names none.
NO_OWN_ENTRY = {
    "no-record": ({"project": "fw"}, "P\n=\n"),
    "without-source": (
        {"project": "fw", "needs_json_exclude_fields": ["source"]},
        A_INDEX,
    ),
    "an-unnamed-project": ({"project": None}, A_INDEX),
}


@pytest.mark.parametrize("row", list(NO_OWN_ENTRY))
def test_a_file_that_needs_no_own_entry_reads_no_work_tree(
    make_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: str
) -> None:
    """Rules 14 and 20: a file that writes no record, a file written without
    ``source``, and a project that names none write no own entry, so the work tree is
    not read even where ``git = true`` is told -- the files reader is never called, and
    the include in the configuration is warned of nowhere. Control: the first project
    with a record reads it (:func:`test_the_own_entry_is_read_from_the_work_tree`)."""
    calls = _calls_of_the_reader(monkeypatch)
    settings, index = NO_OWN_ENTRY[row]
    extra = {k: v for k, v in settings.items() if k != "project"}
    conf = _conf(settings["project"], origin=GIT, **extra)
    root = tmp_path / "repo"
    src = _write(root / "docs", {"conf.py": conf, "index.rst": index})
    _work_tree(root, tmp_path / "home")
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write("[include]\n\tpath = more.conf\n")
    app = _build(make_app, src)
    assert calls == []
    assert [w for w in _warnings(app) if "needs_json_origin" in w] == []
    document = _document(app)
    if row == "an-unnamed-project":
        assert "name" not in document["project"]
    assert "fw" not in document.get("origins", {})


@pytest.mark.parametrize("written", ["2a3", "2a2"])
def test_an_empty_project_name_is_no_name(
    make_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written: str
) -> None:
    """Rules 1 and 14: a key of the table is a non-empty string, so ``project = ""`` names
    no project: a ``"2a3"`` file's envelope has no name, the file no own entry (never one
    under the key ``""``), and the work tree is not read though ``git = true`` is told.
    A ``"2a2"`` file, which has no table, writes the empty name as before."""
    calls = _calls_of_the_reader(monkeypatch)
    conf = _conf(None, origin=GIT, project="").replace('"2a3"', f'"{written}"')
    root = tmp_path / "repo"
    src = _write(root / "docs", {"conf.py": conf, "index.rst": A_INDEX})
    _work_tree(root, tmp_path / "home")
    app = _build(make_app, src)
    document = _document(app)
    assert document["format_version"] == written
    assert calls == []
    assert "origins" not in document
    assert document["project"] == (
        {"version": "1.0"} if written == "2a3" else {"name": "", "version": "1.0"}
    )
    assert _hops(document) == {"REQ_1": [None], "REQ_2": [None]}


#: The warning of a remote rule 16.9 left out for an include where rule 16 gives no
#: url (none, or one that is not UTF-8): the included file may hold the remote.
REMOTE_UNSURE_INCLUDE_NO_URL = (
    "WARNING: needs_json_origin: the remote is not written: the repository's git "
    "configuration has no origin url that can be read and includes another file "
    "([include] or [includeIf]), which may hold it (json_origin_remote_unsure); "
    f"{TELL_REMOTE}"
)


@pytest.mark.parametrize(
    ("url", "lines"),
    [
        pytest.param(None, "[include]\n\tpath = more.conf\n", id="include"),
        pytest.param(
            None,
            '[includeIf "gitdir:/nowhere/"]\n\tpath = /nowhere/remote.config\n',
            id="includeIf",
        ),
        pytest.param(
            b"https://gitlab.example.com/group/\xff.git",
            "[include]\n\tpath = more.conf\n",
            id="a-url-that-is-not-utf8",
        ),
    ],
)
def test_an_include_with_no_url_is_one_warning(
    make_app: Any, tmp_path: Path, url: bytes | None, lines: str
) -> None:
    """Rules 16.9 and 17: a configuration that names no origin url rule 16 can read
    (none, or one that is not UTF-8) and includes another file may hold the remote in
    that file: ONE warning says so and names the way out, and the repository is written
    without a remote, keyed by its root. Its text is not the one of an include beside a
    url (:func:`test_a_remote_left_out_is_one_warning`)."""
    root = tmp_path / "repo"
    src = _write(
        root / "docs", {"conf.py": _conf("fw", origin=GIT), "index.rst": A_INDEX}
    )
    commit = _work_tree(root, tmp_path / "home", remote=False)
    with (root / ".git" / "config").open("ab") as config:
        if url is not None:
            config.write(b'[remote "origin"]\n\turl = ' + url + b"\n")
        config.write(lines.encode("utf-8"))
    app = _build(make_app, src)
    assert _warnings(app) == [REMOTE_UNSURE_INCLUDE_NO_URL]
    assert REMOTE_UNSURE_INCLUDE_NO_URL != REMOTE_UNSURE_INCLUDE
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "repositories": {
            "srcdir": {"git": {"commit": commit, "branch": "main", "shallow": False}}
        },
        "roots": {"srcdir": {"repo": "srcdir", "repo_path": "docs"}},
    }


def test_the_told_table_s_findings_name_the_key_never_the_value(
    make_app: Any, tmp_path: Path
) -> None:
    told = {
        "git": False,
        "commit": "NOT-A-SHA",
        "branch": "SECRETBRANCH",
        "tag": "v9.9",
    }
    app = _build(
        make_app,
        _write(
            tmp_path / "p", {"conf.py": _conf("fw", origin=told), "index.rst": A_INDEX}
        ),
    )
    warnings = _warnings(app)
    assert warnings == [
        "WARNING: needs_json_origin: the value of 'commit' is not valid "
        "(json_origin_invalid); it is not told [needs.config]",
        "WARNING: needs_json_origin: 'tag' is not a key it may set "
        "(json_origin_unknown_key); it is ignored [needs.config]",
        "WARNING: needs_json_origin: facts are told and no commit is read or told "
        "(json_origin_no_commit); no repository is written [needs.config]",
    ]
    assert not [w for w in warnings if "NOT-A-SHA" in w or "SECRET" in w or "9.9" in w]
    assert _document(app)["origins"]["fw"] == {
        "project": {"name": "fw", "version": "1.0"},
        "roots": {"srcdir": {}},
    }


TOML = """\
[needs.json_origin]
git = false
commit = "{commit}"
branch = "from-toml"
"""


@pytest.mark.parametrize(
    ("conf_origin", "toml", "overrides", "expected"),
    [
        pytest.param(
            None,
            True,
            {
                "needs_json_origin.commit": COMMIT_TOLD,
                "needs_json_origin.dirty": "true",
            },
            {
                "git": False,
                "commit": COMMIT_TOLD,
                "branch": "from-toml",
                "dirty": "true",
            },
            id="toml-and-D",
        ),
        pytest.param(
            None,
            False,
            {"needs_json_origin.commit": COMMIT_TOLD},
            {"commit": COMMIT_TOLD},
            id="D-alone",
        ),
        pytest.param(
            None,
            True,
            {},
            {"git": False, "commit": COMMIT_A, "branch": "from-toml"},
            id="toml-alone",
        ),
        # the documented gap: conf.py's keys over the TOML's (rule 19)
        pytest.param(
            {"branch": "from-conf"},
            True,
            {},
            {"git": False, "commit": COMMIT_A, "branch": "from-conf"},
            id="conf-and-toml",
        ),
    ],
)
def test_a_dotted_override_wins_over_the_toml_table(
    make_app: Any,
    tmp_path: Path,
    conf_origin: dict[str, Any] | None,
    toml: bool,
    overrides: dict[str, str],
    expected: dict[str, Any],
) -> None:
    files = {"conf.py": _conf("fw", origin=conf_origin), "index.rst": A_INDEX}
    if toml:
        files["conf.py"] += 'needs_from_toml = "ubproject.toml"\n'
        files["ubproject.toml"] = TOML.format(commit=COMMIT_A)
    app = _build(make_app, _write(tmp_path / "p", files), confoverrides=overrides)
    assert app.config.needs_json_origin == expected
    git = _document(app)["origins"]["fw"]["repositories"]["srcdir"]["git"]
    assert git["commit"] == expected["commit"]
    if "dirty" in expected:
        assert git["dirty"] is True


def test_a_told_commit_reads_nothing_again(make_app: Any, tmp_path: Path) -> None:
    """Rule 19: ``needs_json_origin`` changes no cache: a new commit told re-reads no
    document, and the file written (at ``build-finished``) names it."""
    src = _write(
        tmp_path / "p",
        {
            "conf.py": _conf("fw", needs_build_json=True),
            "index.rst": A_INDEX,
        },
    )
    commits = []
    for commit, fresh in ((COMMIT_A, True), (COMMIT_B, False)):
        reads: list[str] = []
        app = make_app(
            "html",
            srcdir=src,
            freshenv=fresh,
            confoverrides={
                "needs_json_origin.git": "false",
                "needs_json_origin.commit": commit,
            },
        )
        app.connect("env-before-read-docs", _recording(reads))
        try:
            app.build()
        finally:
            app.cleanup()
        entry = _document(app)["origins"]["fw"]
        commits.append(
            (sorted(reads), entry["repositories"]["srcdir"]["git"]["commit"])
        )
    assert commits == [(["index"], COMMIT_A), ([], COMMIT_B)]


PRIVATE_SURFACE = """
import json, shutil, sys
from pathlib import Path

sys.modules["ub_needs_exchange._origins"] = None
from ub_needs_exchange import reader
del reader.Version._origins
import sphinx_needs  # noqa: F401
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace

root = Path(sys.argv[1])
for builder in ("needs", "needs_id", "html"):
    out = root / "_build" / builder
    with docutils_namespace():
        app = Sphinx(str(root), str(root), str(out), str(out / ".doctrees"), builder,
                     freshenv=True, status=None)
        app.build()
    assert app.statuscode == 0
written = json.loads(
    (root / "_build" / "needs" / "needs.json").read_text(encoding="utf-8")
)
assert written["format_version"] == "2a2", written["format_version"]
assert (root / "_build" / "needs_id" / "needs_id" / "I1_REQ_1.json").is_file()
assert (root / "_build" / "html" / "needs.json").is_file()
assert "ub_needs_exchange._origins" not in {
    name for name, module in sys.modules.items() if module is not None
}
print(json.dumps(sorted(n["id"] for n in written["needs"])))
"""


#: The private modules no module of sphinx-needs may import when it is itself imported:
#: a released ub-needs-exchange has no ``_origins``, and a release imports every module.
PRIVATE_MODULES = ("ub_needs_exchange._origins", "sphinx_needs._git")


def _module_level_imports(path: Path, package: str) -> list[str]:
    """The modules ``path`` (a module of ``package``) imports outside any function --
    at its top level, in a class body, under an ``if`` or a ``try`` -- each as the
    dotted name of every module it may load (``from a import b``: ``a`` and ``a.b``),
    relative imports resolved against ``package``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: list[str] = []
    pending: list[ast.AST] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[: len(package.split(".")) - node.level + 1]
                base = ".".join([*parts, *([base] if base else [])])
            imported.append(base)
            imported += [f"{base}.{alias.name}" for alias in node.names]
        pending.extend(ast.iter_child_nodes(node))
    return imported


def _private_imports_at_module_level(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root.parent).with_suffix("")
        parts = list(relative.parts)
        package = ".".join(parts if parts[-1] == "__init__" else parts[:-1])
        package = package.removesuffix(".__init__")
        for name in _module_level_imports(path, package):
            if name in PRIVATE_MODULES and ".".join(parts) != name:
                found.append(f"{'/'.join(relative.parts)}: {name}")
    return found


def test_no_module_imports_the_private_modules_at_module_level(tmp_path: Path) -> None:
    """The private surface: no module under ``packages/sphinx-needs/src`` imports
    ``ub_needs_exchange._origins`` or ``sphinx_needs._git`` when it is itself imported
    -- only inside a function, in a ``"2a3"`` branch. A release imports every module of
    the built wheel against the released packages (``uv run poe import-check-needs``,
    ``release.yaml``), and a released ub-needs-exchange has no ``_origins``. Read as
    source (an ``ast`` walk); the check is shown red on a planted package of three
    spellings."""
    import sphinx_needs

    root = Path(sphinx_needs.__file__).parent
    assert _private_imports_at_module_level(root) == []
    planted = tmp_path / "sphinx_needs"
    (planted / "sub").mkdir(parents=True)
    (planted / "__init__.py").write_text("", encoding="utf-8")
    (planted / "a.py").write_text(
        "from ub_needs_exchange import _origins\n", encoding="utf-8"
    )
    (planted / "sub" / "b.py").write_text(
        "try:\n    from .. import _git\nexcept ImportError:\n    pass\n"
        "def lazy():\n    from sphinx_needs._git import read_work_tree\n",
        encoding="utf-8",
    )
    (planted / "c.py").write_text(
        "class C:\n    import ub_needs_exchange._origins\n", encoding="utf-8"
    )
    assert _private_imports_at_module_level(planted) == [
        "sphinx_needs/a: ub_needs_exchange._origins",
        "sphinx_needs/c: ub_needs_exchange._origins",
        "sphinx_needs/sub/b: sphinx_needs._git",
    ]


def test_no_released_route_reaches_the_private_surface(
    make_app: Any, tmp_path: Path
) -> None:
    """The private surface: in a FRESH interpreter where ``ub_needs_exchange._origins``
    cannot be imported and ``Version._origins`` is gone, sphinx-needs imports, a
    ``needimport`` and a ``needs_external_needs`` source of a format-1 and of a "2a2"
    file are read, and "2a2" is written through ``-b needs``, the per-id builder and
    ``needs_build_json``: every released route works without the private surface."""
    v1 = _build(
        make_app,
        _write(
            tmp_path / "v1",
            {"conf.py": _conf("fw").replace('"2a3"', "1"), "index.rst": A_INDEX},
        ),
    )
    v2a2 = _build(
        make_app,
        _write(
            tmp_path / "v2a2",
            {"conf.py": _conf("fw").replace('"2a3"', '"2a2"'), "index.rst": A_INDEX},
        ),
    )
    root = tmp_path / "project"
    conf = _conf("sys").replace('"2a3"', '"2a2"') + textwrap.dedent(
        """\
        needs_build_json = True
        needs_external_needs = [
            {"base_url": "http://x.example", "json_path": "v1.json", "id_prefix": "X1_"},
            {"base_url": "http://x.example", "json_path": "v2a2.json", "id_prefix": "X2_"},
        ]
        """
    )
    _write(
        root,
        {
            "conf.py": conf,
            "index.rst": (
                "P\n=\n\n.. needimport:: v1.json\n   :id_prefix: I1_\n\n"
                ".. needimport:: v2a2.json\n   :id_prefix: I2_\n"
            ),
        },
    )
    shutil.copy(Path(v1.outdir, "needs.json"), root / "v1.json")
    shutil.copy(Path(v2a2.outdir, "needs.json"), root / "v2a2.json")
    completed = subprocess.run(
        [sys.executable, "-c", PRIVATE_SURFACE, str(root)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONWARNINGS": "ignore"},
    )
    assert completed.returncode == 0, completed.stderr[-3000:]
    assert json.loads(completed.stdout.splitlines()[-1]) == [
        "I1_REQ_1",
        "I1_REQ_2",
        "I2_REQ_1",
        "I2_REQ_2",
    ]


def test_upstream_origins_is_aligned_with_upstream() -> None:
    """The keyword is checked: one element per upstream hop, each a text or ``None``;
    a given tuple is kept as the very object (the sharing); absent, ``None`` per hop."""
    from sphinx_needs._need_source import NeedSourceHop

    hop = NeedSourceHop(kind="page", origin="fw", document="index")
    held = ('{"project": {}}',)
    assert (
        NeedItemSource(upstream=[hop], upstream_origins=held).upstream_origins is held
    )
    assert NeedItemSource(upstream=[hop, hop]).upstream_origins == (None, None)
    assert NeedItemSource().upstream_origins == ()
    with pytest.raises(ValueError, match="2 elements for 1 upstream hops"):
        NeedItemSource(upstream=[hop], upstream_origins=(None, None))
    with pytest.raises(TypeError, match="a text or None"):
        NeedItemSource(upstream=[hop], upstream_origins=[{"project": {}}])  # ty: ignore[invalid-argument-type]
    # a text is not a sequence of texts, even where its length matches
    with pytest.raises(TypeError, match="not a text"):
        NeedItemSource(upstream=[hop], upstream_origins="x")


# ------------------------------------------- sphinx-codelinks' local-link field (rule 26)

#: A traced source file: a one-line need (line 1) and an ``@need-ids`` marker naming
#: ``REQ_001`` (line 3).
CODE = (
    "// @ An implementation, IMPL_APPLY, impl\n"
    "void apply() {}\n"
    "// @need-ids: REQ_001\n"
    "void refs() {}\n"
)

#: The page that traces it, beside the requirement its marker names.
CODE_INDEX = (
    "P\n=\n\n.. req:: A requirement\n   :id: REQ_001\n\n"
    ".. src-trace::\n   :project: eng\n"
)

#: The ``[codelinks]`` table: the local link on, the remote link as told.
CODELINKS_TOML = """\
[codelinks]
set_local_url = true
set_remote_url = {remote}
{field}
[codelinks.projects.eng]
{pattern}
[codelinks.projects.eng.source_discover]
src_dir = "src"
comment_type = "cpp"
"""

REMOTE_PATTERN = (
    'remote_url_pattern = "https://gitlab.example.com/group/sub/fw/-/blob/'
    '{commit}/{path}#L{line}"'
)


def _codelinks_project(
    root: Path,
    home: Path,
    *,
    remote: bool = True,
    field: str | None = None,
    name: str = "fw",
    **conf: Any,
) -> Path:
    """A project at ``root/docs`` that loads sphinx-codelinks, traces ``src/x.cpp`` with
    the local link on (in the field ``field``, its default ``local-url`` where
    ``None``) and, with ``remote``, the remote link too; ``root`` is a git work tree
    (with an ``origin`` where ``remote``). The source directory."""
    toml = CODELINKS_TOML.format(
        remote="true" if remote else "false",
        field="" if field is None else f"local_url_field = {field!r}\n",
        pattern=REMOTE_PATTERN if remote else "",
    )
    files = {
        "conf.py": _conf(
            name,
            extensions=["sphinx_needs", "sphinx_codelinks"],
            src_trace_config_from_toml="ubproject.toml",
            **conf,
        ),
        "ubproject.toml": toml,
        "index.rst": CODE_INDEX,
        "src/x.cpp": CODE,
    }
    src = _write(root / "docs", files)
    _work_tree(root, home, remote=remote)
    return src


def _records(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {record["id"]: record for record in document["needs"]}


@pytest.mark.parametrize("route", ["-b needs", "needs_build_json", "per-id"])
def test_a_2a3_file_carries_no_local_link(
    make_app: Any, tmp_path: Path, route: str
) -> None:
    """Rule 26: a "2a3" file never carries sphinx-codelinks' local-link field (a path
    into the writing project's own html output), through every writer: the ``needs``
    builder, ``needs_build_json`` and the per-id files. The remote-link field is
    written as before, and the field's value in the build is unchanged."""
    src = _codelinks_project(
        tmp_path / "repo",
        tmp_path / "home",
        needs_build_json=route == "needs_build_json",
        needs_build_json_per_id=route == "per-id",
    )
    app = _build(make_app, src, "needs" if route == "-b needs" else "html")
    if route == "per-id":
        record = _document(app, "needs_id/IMPL_APPLY.json")["needs"][0]
    else:
        record = _records(_document(app))["IMPL_APPLY"]
    assert "local-url" not in record["fields"]
    assert record["fields"]["remote-url"].startswith(
        "https://gitlab.example.com/group/sub/fw/-/blob/"
    )
    held = SphinxNeedsData(app.env).get_needs_view()["IMPL_APPLY"]
    assert held["local-url"] == "src/x.cpp#L1"


#: A url-shaped value of the local-link field, written into an upstream "2a2" file.
A_URL = "https://a.example.org/src/x.cpp#L1"

#: The rows of :func:`test_a_chain_copies_no_local_link`: A's format; whether A's value of
#: ``local-url`` is rewritten to :data:`A_URL` in its file; B's ``[codelinks]`` table;
#: whether B declares ``local-url`` itself (``needs_fields``); whether B's "2a3" file
#: holds A's value.
CHAIN_ROWS = {
    "2a3": ("2a3", False, "set_local_url = true\n", False, False),
    "2a2": ("2a2", False, "set_local_url = true\n", False, False),
    "2a2-a-url": ("2a2", True, "set_local_url = true\n", False, False),
    "gap-another-local-field": (
        "2a2",
        False,
        'set_local_url = true\nlocal_url_field = "lurl"\n',
        True,
        True,
    ),
    "gap-the-local-link-off": ("2a2", False, "set_local_url = false\n", True, True),
    "gap-a-field-an-extension-registers": (
        "2a2",
        False,
        'set_local_url = true\nlocal_url_field = "lurl"\n'
        'set_remote_url = true\nremote_url_field = "local-url"\n',
        False,
        True,
    ),
}


@pytest.mark.parametrize("row", list(CHAIN_ROWS))
def test_a_chain_copies_no_local_link(make_app: Any, tmp_path: Path, row: str) -> None:
    """Rule 26: A (sphinx-codelinks, its local link on in ``local-url``) writes a file;
    B imports it and writes "2a3". Where B's own local-link field is ``local-url``, no
    record of B's file carries it, A's included -- from a "2a3" upstream, which carries
    none, and from a "2a2" one, which does and whose value B's build holds, a value that
    is a url too (every value of the field is left out, whatever it looks like).

    The ``gap`` rows pin rule 26's gap as it is, so that a later slice flips them on
    purpose: Sphinx-Needs leaves out ONE field, the writing project's own local-link
    field, so a field of any other name is written as any other field is, whoever
    registers it. B declares a field ``local-url`` itself, and its own local-link field
    is ``lurl``, or it has none (the local link off); or B declares nothing, and its
    sphinx-codelinks registers ``local-url`` as its REMOTE-link field beside its own
    local-link field ``lurl``: B's "2a3" file holds A's local link."""
    upstream, a_url, table, declares, holds = CHAIN_ROWS[row]
    a_src = _codelinks_project(tmp_path / "a", tmp_path / "home", remote=False)
    if upstream == "2a2":
        conf = (a_src / "conf.py").read_text(encoding="utf-8")
        (a_src / "conf.py").write_text(
            conf.replace(
                'needs_json_format_version = "2a3"', 'needs_json_format_version = "2a2"'
            ),
            encoding="utf-8",
        )
    a = _build(make_app, a_src)
    a_file = _document(a)
    assert a_file["format_version"] == upstream
    a_value = None if upstream == "2a3" else "src/x.cpp#L1"
    if a_url:
        fields = _records(a_file)["IMPL_APPLY"]["fields"]
        assert fields["local-url"] == a_value
        fields["local-url"] = a_value = A_URL
    b_conf = {"needs_fields": {"local-url": {}}} if declares else {}
    b_src = _write(
        tmp_path / "b",
        {
            "conf.py": _conf(
                "sys",
                extensions=["sphinx_needs", "sphinx_codelinks"],
                src_trace_config_from_toml="ubproject.toml",
                **b_conf,
            ),
            "ubproject.toml": "[codelinks]\n" + table,
            "index.rst": "B\n=\n\n.. needimport:: a.json\n   :id_prefix: A_\n",
        },
    )
    (b_src / "a.json").write_text(json.dumps(a_file), encoding="utf-8")
    b = _build(make_app, b_src)
    records = _records(_document(b))
    assert set(records) == {"A_IMPL_APPLY", "A_REQ_001"}
    written = {
        r["id"]: r["fields"]["local-url"]
        for r in records.values()
        if "local-url" in r["fields"]
    }
    assert written == ({"A_IMPL_APPLY": a_value} if holds else {})
    held = SphinxNeedsData(b.env).get_needs_view()["A_IMPL_APPLY"]
    assert held["local-url"] == a_value


def test_an_external_need_carries_no_local_link(make_app: Any, tmp_path: Path) -> None:
    """Rule 26: the local-link field is left out of every record a "2a3" writer writes,
    external needs' too. A writes "2a2" with its local link in ``local-url``; B, whose
    own local-link field is ``local-url``, reads A's file through
    ``needs_external_needs`` and writes its external needs (``needs_builder_filter``
    empty): no record of B's file carries ``local-url``, though B's build holds A's
    value."""
    a_src = _codelinks_project(tmp_path / "a", tmp_path / "home", remote=False)
    conf = (a_src / "conf.py").read_text(encoding="utf-8")
    (a_src / "conf.py").write_text(conf.replace('"2a3"', '"2a2"'), encoding="utf-8")
    a = _build(make_app, a_src)
    assert _records(_document(a))["IMPL_APPLY"]["fields"]["local-url"] == (
        "src/x.cpp#L1"
    )
    b_src = _write(
        tmp_path / "b",
        {
            "conf.py": _conf(
                "sys",
                extensions=["sphinx_needs", "sphinx_codelinks"],
                src_trace_config_from_toml="ubproject.toml",
                needs_builder_filter="",
                needs_external_needs=[
                    {
                        "json_path": "a.json",
                        "base_url": "http://a.example.org",
                        "id_prefix": "A_",
                    }
                ],
            ),
            "ubproject.toml": "[codelinks]\nset_local_url = true\n",
            "index.rst": "B\n=\n\n.. req:: Own\n   :id: OWN_1\n",
        },
    )
    shutil.copy(Path(a.outdir, "needs.json"), b_src / "a.json")
    b = _build(make_app, b_src)
    records = _records(_document(b))
    assert {"OWN_1", "A_IMPL_APPLY", "A_REQ_001"} <= set(records)
    held = SphinxNeedsData(b.env).get_needs_view()["A_IMPL_APPLY"]
    assert held["is_external"]
    assert held["local-url"] == "src/x.cpp#L1"
    assert {
        i: r["fields"]["local-url"]
        for i, r in records.items()
        if "local-url" in r["fields"]
    } == {}


def test_a_local_link_field_named_source_keeps_every_hop(
    make_app: Any, tmp_path: Path
) -> None:
    """Rule 26: the local-link field is left out of a record's ``fields`` alone, never
    through ``needs_json_exclude_fields``, whose name ``source`` also leaves out every
    record's hops and the ``origins`` table: with the field named ``source``, the field
    is left out and every hop and the table are kept."""
    src = _codelinks_project(
        tmp_path / "repo", tmp_path / "home", remote=False, field="source"
    )
    app = _build(make_app, src)
    document = _document(app)
    assert "fw" in document["origins"]
    for record in document["needs"]:
        assert "source" not in record["fields"], record["id"]
        assert record["source"], record["id"]
    assert _records(document)["IMPL_APPLY"]["source"][0]["kind"] == "code"


@pytest.mark.parametrize("version", ["1", "2a2"])
def test_format_1_and_2a2_keep_the_local_link(
    make_app: Any, tmp_path: Path, version: str
) -> None:
    """Rule 26: format 1 and "2a2" are unchanged: each still writes the local-link field."""
    src = _codelinks_project(tmp_path / "repo", tmp_path / "home", remote=False)
    conf = (src / "conf.py").read_text(encoding="utf-8")
    written = "1" if version == "1" else '"2a2"'
    (src / "conf.py").write_text(conf.replace('"2a3"', written), encoding="utf-8")
    document = _document(_build(make_app, src))
    if version == "1":
        needs = document["versions"]["1.0"]["needs"]
        assert needs["IMPL_APPLY"]["local-url"] == "src/x.cpp#L1"
    else:
        fields = _records(document)["IMPL_APPLY"]["fields"]
        assert fields["local-url"] == "src/x.cpp#L1"


def test_a_second_application_keeps_its_own_field_of_that_name(
    make_app: Any, tmp_path: Path
) -> None:
    """Rule 26: the name sphinx-codelinks gives is the application's, so a second
    application in the same process, without sphinx-codelinks, keeps a field of the
    same name that its project declares itself."""
    first = _build(
        make_app,
        _codelinks_project(tmp_path / "repo", tmp_path / "home", remote=False),
    )
    assert "local-url" not in _records(_document(first))["IMPL_APPLY"]["fields"]
    second = _build(
        make_app,
        _write(
            tmp_path / "own",
            {
                "conf.py": _conf("own", needs_extra_options=["local-url"]),
                "index.rst": (
                    "O\n=\n\n.. req:: Own\n   :id: OWN_1\n   :local-url: kept\n"
                ),
            },
        ),
    )
    assert _records(_document(second))["OWN_1"]["fields"]["local-url"] == "kept"


def test_a_reference_field_still_holds_a_local_link(
    make_app: Any, tmp_path: Path
) -> None:
    """Rule 26's documented gap, pinned as it is: a reference field (here the default
    ``code_url``, which an ``@need-ids`` marker attaches) holds the LOCAL link where
    the local link is on and no remote link is made (with it off, the field holds no
    value), and a "2a3" file still writes it. The slice that composes
    the local link on read closes the gap, and flips this test on purpose."""
    src = _codelinks_project(tmp_path / "repo", tmp_path / "home", remote=False)
    app = _build(make_app, src)
    record = _records(_document(app))["REQ_001"]
    assert record["fields"]["code_url"] == ["src/x.cpp#L3"]


def test_an_authored_local_link_is_left_out(make_app: Any, tmp_path: Path) -> None:
    """Rule 26: every value of the local-link field is left out, AUTHORED ones too, and
    one that looks like no path: a ``.. req::`` (a directive need, with no ``code`` hop)
    whose ``:local-url:`` is a url writes no ``local-url`` in a "2a3" file. Its build
    holds the value."""
    src = _codelinks_project(tmp_path / "repo", tmp_path / "home", remote=False)
    authored = "https://authored.example.org/x"
    (src / "index.rst").write_text(
        CODE_INDEX.replace(
            "   :id: REQ_001\n", f"   :id: REQ_001\n   :local-url: {authored}\n"
        ),
        encoding="utf-8",
    )
    app = _build(make_app, src)
    record = _records(_document(app))["REQ_001"]
    assert [hop.get("kind") for hop in record["source"]] != []
    assert "code" not in [hop.get("kind") for hop in record["source"]]
    assert "local-url" not in record["fields"]
    held = SphinxNeedsData(app.env).get_needs_view()["REQ_001"]
    assert held["local-url"] == authored


def test_one_field_for_both_links_holds_the_remote_link(
    make_app: Any, tmp_path: Path
) -> None:
    """Rule 26 where the two link fields are one (``remote_url_field`` set to the
    local-link field's name, ``local-url``): sphinx-codelinks warns once
    (``codelinks.config``), writes the REMOTE link to that field and the local link
    nowhere (#2709), and names no local-link field to Sphinx-Needs, so a "2a3" file
    writes the field, holding the remote link, the value the build holds."""
    src = _codelinks_project(tmp_path / "repo", tmp_path / "home")
    toml = (src / "ubproject.toml").read_text(encoding="utf-8")
    (src / "ubproject.toml").write_text(
        toml.replace(
            "set_remote_url = true\n",
            'set_remote_url = true\nremote_url_field = "local-url"\n',
        ),
        encoding="utf-8",
    )
    app = _build(make_app, src)
    assert [
        w
        for w in _warnings(app)
        if 'remote_url_field and local_url_field are both "local-url"' in w
    ], _warnings(app)
    record = _records(_document(app))["IMPL_APPLY"]
    assert record["fields"]["local-url"].startswith(
        "https://gitlab.example.com/group/sub/fw/-/blob/"
    )
    held = SphinxNeedsData(app.env).get_needs_view()["IMPL_APPLY"]
    assert held["local-url"] == record["fields"]["local-url"]


@pytest.mark.parametrize("upstream", ["2a3", "2a2"])
def test_a_project_without_the_field_is_not_told_of_a_2a3_local_link(
    make_app: Any, tmp_path: Path, upstream: str
) -> None:
    """Rule 26: a project that declares no field of the local-link field's name drops
    an upstream value of it on import, with the ``needs.unknown_import_keys`` warning
    naming the keys it dropped. A "2a3" upstream carries no local link, so that warning
    no longer names ``local-url``; a "2a2" upstream (the control) still does."""
    a_src = _codelinks_project(tmp_path / "a", tmp_path / "home", remote=False)
    conf = (a_src / "conf.py").read_text(encoding="utf-8")
    (a_src / "conf.py").write_text(
        conf.replace('"2a3"', f'"{upstream}"'), encoding="utf-8"
    )
    a = _build(make_app, a_src)
    b_src = _write(
        tmp_path / "b",
        {
            "conf.py": _conf("sys"),
            "index.rst": "B\n=\n\n.. needimport:: a.json\n   :id_prefix: A_\n",
        },
    )
    shutil.copy(Path(a.outdir, "needs.json"), b_src / "a.json")
    b = _build(make_app, b_src)
    unknown = [w for w in _warnings(b) if "unknown_import_keys" in w]
    assert len(unknown) == 1, _warnings(b)
    assert ("'local-url'" in unknown[0]) is (upstream == "2a2"), unknown[0]
    assert "'code_url'" in unknown[0]
