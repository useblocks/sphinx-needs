"""The UNRELEASED needs.json draft "2a3", slice 1, end to end: the origins table.

Every test turns the draft on through its private switch (``tests/unreleased_draft.py``);
no released route reaches it. A chain of builds, all of sphinx-needs:

- A1 and A2, both named ``fw`` (two upstreams of one name, told different commits), each
  write a "2a3" file with their own entry;
- B, ``sys``, imports both (``I1_``, ``I2_``) and writes "2a3": the second ``fw`` is
  re-keyed ``fw~2``, and B's own entry joins them;
- C, ``top``, imports B with a filter that leaves the ``I2_`` needs out: ``fw~2`` is named
  only by records C does not write, and is not copied.

Beside it: what a reader holds (one shared tuple per import and hop pattern, at ``-j 2``
too), a "2a2" import re-exported as "2a3" keeping every hop, the per-id builder's own
table per file, the own entry read from a real work tree, the told configuration and
its warnings, a dotted ``-D`` over ``[needs.json_origin]``, a told commit that reads
nothing again, and the private surface (no released route imports ``_origins``).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sphinx.util.parallel import parallel_available

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import NeedItemSource
from sphinx_needs_testkit import build_warnings
from tests.unreleased_draft import unreleased_draft

BETA = "[needs.beta]"
COMMIT_A = "a" * 40
COMMIT_B = "b" * 40
COMMIT_TOLD = "0123456789abcdef0123456789abcdef01234567"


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


def test_a_per_id_file_carries_its_own_table_and_keys(chain: dict[str, Any]) -> None:
    """Rule 3: the same need's hop is ``fw~2`` in needs.json and ``fw`` in its own file."""
    one = _document(chain["b_id"], "needs_id/I2_REQ_1.json")
    assert list(one["origins"]) == ["fw", "sys"]
    assert one["origins"]["fw"] == _fw_entry(COMMIT_B)
    assert _hops(one) == {"I2_REQ_1": ["fw", None, None]}


def test_the_needs_of_one_import_share_what_they_hold(chain: dict[str, Any]) -> None:
    """R5-b: one tuple per import and hop pattern, one text per entry; the text is the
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


def test_a_2a2_import_is_re_exported_with_every_hop(
    make_app: Any, tmp_path: Path
) -> None:
    """V-5: a "2a2" import holds ``None`` per hop, aligned, never ``()``; re-exported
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


def test_the_own_entry_is_read_from_the_work_tree(
    make_app: Any, tmp_path: Path
) -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("needs git")
    root = tmp_path / "repo"
    src = _write(root / "docs", {"conf.py": _conf("fw"), "index.rst": A_INDEX})
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        HOME=str(tmp_path),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="probe",
        GIT_AUTHOR_EMAIL="probe@example.org",
        GIT_COMMITTER_NAME="probe",
        GIT_COMMITTER_EMAIL="probe@example.org",
    )

    def run(*args: str) -> str:
        return subprocess.run(
            [git, "-c", "init.defaultBranch=main", *args],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    run("init", "-q")
    run("add", ".")
    run("commit", "-q", "-m", "one")
    run("remote", "add", "origin", "git@gitlab.example.com:group/sub/fw.git")
    app = _build(make_app, src)
    assert _warnings(app) == []
    entry = _document(app)["origins"]["fw"]
    assert json.dumps(entry) == json.dumps(
        {
            "project": {"name": "fw", "version": "1.0"},
            "repositories": {
                "gitlab.example.com/group/sub/fw": {
                    "git": {
                        "commit": run("rev-parse", "HEAD"),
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
    """R7-c: ``needs_json_origin`` changes no cache: a new commit told re-reads no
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
written = json.loads((root / "_build" / "needs" / "needs.json").read_text())
assert written["format_version"] == "2a2", written["format_version"]
assert (root / "_build" / "needs_id" / "needs_id" / "I1_REQ_1.json").is_file()
assert (root / "_build" / "html" / "needs.json").is_file()
assert "ub_needs_exchange._origins" not in {
    name for name, module in sys.modules.items() if module is not None
}
print(json.dumps(sorted(n["id"] for n in written["needs"])))
"""


def test_no_released_route_reaches_the_private_surface(
    make_app: Any, tmp_path: Path
) -> None:
    """R2r-4 / V-1 / V-2: in a FRESH interpreter where ``ub_needs_exchange._origins``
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
