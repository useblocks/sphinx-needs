"""The roots of the UNRELEASED needs.json draft "2a3", on real repositories.

With git facts on (``needs_json_origin``'s ``git = true``), the writer asks for the file of
each step of a need's source which work tree it is really in (``v2a3-draft.md`` rules 27 to
32): a step in the source directory's work tree is written as the build holds it, one in
another work tree whose remote is known under a root naming that repository
(``git:<host>/<path>``), any other as ``local``. What the choice is, given what was found,
is pinned by the draft's corpus (its layer ``root``); here are the finding of a file's work
tree, the writer that puts the two together, and that nothing moves where git facts are off.

The repositories are real ones, made by the machine's ``git`` with ``test_git_files.py``'s
environment. A submodule is added from an absolute local path and every network transport
is refused, so that no remote is ever contacted. The needs are written in included files
wherever a place allows it (an include reaches any relative path, on every platform); the
rows that need a symbolic link are skipped where none can be made, and what one platform
alone can build is driven through ``test_git_files.py``'s stand-in for the file system.

:func:`_check_the_invariant` is the rule the whole section is for: a step that composes to
a repository, a commit and a path names the repository and the commit ``git`` itself gives
for that file.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sphinx.cmd.build import build_main

from sphinx_needs import _git
from sphinx_needs._need_source import NeedSourceHop, NeedSourcePhysical
from sphinx_needs._needsfile_draft import NeedsFileDraft
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import NeedItemSource
from tests.test_git_files import (
    StandIn,
    _Aliased,
    _case_insensitive,
    _CaseFolding,
    _git_runner,
    _reftable,
    _symlink,
)
from tests.test_needs_json_2a3 import _build, _conf, _document, _warnings, _write
from tests.test_source_facets import _both_tiers
from tests.unreleased_draft import unreleased_draft
from ub_needs_exchange import _origins

GIT = {"git": True}

FW = "github.com/example-org/example-firmware"
GUIDE = "github.com/example-org/example-guide"
LIB = "github.com/example-org/example-lib"
DEEP = "github.com/example-org/example-deep"
CORE = "github.com/example-org/example-core"
NESTED = "github.com/example-org/example-nested"
TOOLS = "gitlab.example.com/example-group/example-tools"
LINKED = "gitlab.example.com/example-group/example-linked"
PAIR = "gitlab.example.com/example-group/example-pair"
SAME = "gitlab.example.com/example-group/example-same"

Git = Callable[..., Any]


@pytest.fixture(autouse=True)
def _switch() -> Iterator[None]:
    with unreleased_draft():
        yield


def _offline(run: Git) -> Git:
    """``run`` with every network transport refused."""
    refused = [
        part
        for transport in ("http", "https", "ssh", "git")
        for part in ("-c", f"protocol.{transport}.allow=never")
    ]
    return lambda cwd, *args, **kwargs: run(cwd, *refused, *args, **kwargs)


@pytest.fixture
def git(tmp_path: Path) -> Git:
    return _offline(_git_runner(tmp_path))


def _need(need_id: str, title: str = "T") -> str:
    return f".. req:: {title}\n   :id: {need_id}\n"


def _page(need_id: str) -> str:
    return f":orphan:\n\nPage {need_id}\n{'=' * 40}\n\n{_need(need_id)}"


def _repo(git: Git, root: Path, files: dict[str, str], remote: str | None) -> Path:
    """A repository at ``root`` of one commit holding ``files``, with the remote
    ``remote`` (``<host>/<path>``)."""
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "one")
    if remote is not None:
        git(root, "remote", "add", "origin", f"https://{remote}.git")
    return root


def _set_remote(git: Git, root: Path, remote: str) -> None:
    git(root, "remote", "set-url", "origin", f"https://{remote}.git")


def _head(git: Git, directory: Path) -> str:
    return git(directory, "rev-parse", "HEAD")


#: Every place of the project: the need's id, the file its text is in as ``index.rst``
#: includes it (``None``: no include, the page itself), and the root and the path the step
#: in that file is written with in ``needs.json`` when git facts are on. Those of the last
#: group are ``local`` for the reason given there. Two repositories hold an ``o.inc``, and
#: ``P_SUBPAGE``'s page is an ``index.rst`` beside the source directory's own: what is
#: remembered of a file is remembered of its path, never of its name.
PLACES: dict[str, tuple[str | None, str, str]] = {
    # the source directory's work tree
    "P_PAGE": (None, "srcdir", "index.rst"),
    "P_SRC": ("../src/s.inc", "srcdir", "../src/s.inc"),
    # a page in a submodule that is inside the source directory
    "P_SUBPAGE": (None, f"git:{GUIDE}", "index.rst"),
    # a submodule, and one three deep
    "P_SUB": ("../vendor/lib/docs/l.inc", f"git:{LIB}", "docs/l.inc"),
    "P_DEEP": ("../vendor/lib/deep/core/c/c.inc", f"git:{CORE}", "c/c.inc"),
    # a nested clone, a second repository, a linked work tree
    "P_NEST": ("../third_party/nested/o.inc", f"git:{NESTED}", "o.inc"),
    "P_OTHER": ("../../other/src/o.inc", f"git:{TOOLS}", "src/o.inc"),
    "P_LINKED": ("../../linked/w/w.inc", f"git:{LINKED}", "w/w.inc"),
    # two checkouts of one repository at one commit, one on a branch and one detached
    "P_SAME_A": ("../../same-a/m.inc", f"git:{SAME}", "m.inc"),
    "P_SAME_B": ("../../same-b/m2.inc", f"git:{SAME}", "m2.inc"),
    # a submodule with no remote; a directory with an unusual `.git`; no work tree
    "P_NOREMOTE": ("../vendor/nr/r.inc", "local", "../vendor/nr/r.inc"),
    "P_ODD": ("../vendor/odd/d.inc", "local", "../vendor/odd/d.inc"),
    "P_PLAIN": ("../../plain/p.inc", "local", "../../plain/p.inc"),
    # two checkouts of one repository at two commits; two further checkouts of the source
    # directory's own, one at another commit and one at its commit
    "P_PAIR_A": ("../../pair-a/a.inc", "local", "../../pair-a/a.inc"),
    "P_PAIR_B": ("../../pair-b/b.inc", "local", "../../pair-b/b.inc"),
    "P_AGAIN": ("../../fw2/src/again.inc", "local", "../../fw2/src/again.inc"),
    "P_TWIN": ("../../fw3/src/twin.inc", "local", "../../fw3/src/twin.inc"),
}

#: The page each need is placed on, whose hop follows the file's; ``P_SUBPAGE`` is a page
#: of its own.
INDEX_HOP = ("srcdir", "index.rst")

AMBIGUOUS = (
    "WARNING: needs_json_origin: the root 'git:{0}' is not written: that repository is "
    "found at more than one commit, a told one counted (json_origin_root_ambiguous); "
    "the steps that would have it are written as {1!r}; to have the root written, check "
    "it out at one commit [needs.config]"
)


def _make_places(git: Git, base: Path) -> Path:
    """The project of :data:`PLACES` under ``base``; its repository, ``fw``."""
    core = _repo(git, base / "up" / "core", {"c/c.inc": _need("P_DEEP")}, None)
    deep = _repo(git, base / "up" / "deep", {"d.txt": "x\n"}, None)
    git(deep, "submodule", "add", "-q", core.as_posix(), "core")
    git(deep, "commit", "-q", "-m", "core")
    lib = _repo(git, base / "up" / "lib", {"docs/l.inc": _need("P_SUB")}, None)
    git(lib, "submodule", "add", "-q", deep.as_posix(), "deep")
    git(lib, "commit", "-q", "-m", "deep")
    guide = _repo(git, base / "up" / "guide", {"index.rst": _page("P_SUBPAGE")}, None)
    no_remote = _repo(git, base / "up" / "nr", {"r.inc": _need("P_NOREMOTE")}, None)
    nested = _repo(git, base / "up" / "nested", {"o.inc": _need("P_NEST")}, None)
    git(nested, "commit", "-q", "--allow-empty", "-m", "two")
    main = _repo(git, base / "up" / "main", {"w/w.inc": _need("P_LINKED")}, LINKED)

    includes = "".join(
        f".. include:: {path}\n\n" for path, _, _ in PLACES.values() if path
    )
    fw = _repo(
        git,
        base / "fw",
        {
            "docs/conf.py": _conf("fw"),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}\n{includes}",
            "src/s.inc": _need("P_SRC"),
            "src/twin.inc": _need("P_TWIN"),
            ".gitignore": "/third_party/\n/vendor/odd/\n/docs/_build/\n",
        },
        FW,
    )
    for source, path in (
        (lib, "vendor/lib"),
        (no_remote, "vendor/nr"),
        (guide, "docs/guide"),
    ):
        git(fw, "submodule", "add", "-q", source.as_posix(), path)
    git(fw, "submodule", "update", "-q", "--init", "--recursive")
    git(fw, "commit", "-q", "-m", "submodules")
    _set_remote(git, fw / "vendor/lib", LIB)
    _set_remote(git, fw / "vendor/lib/deep", DEEP)
    _set_remote(git, fw / "vendor/lib/deep/core", CORE)
    _set_remote(git, fw / "docs/guide", GUIDE)
    git(fw / "vendor/nr", "remote", "remove", "origin")
    # a shallow clone: git makes none of a local PATH, so by its url
    git(fw, "clone", "-q", "--depth", "1", nested.as_uri(), "third_party/nested")
    _set_remote(git, fw / "third_party/nested", NESTED)
    (fw / "vendor/odd").mkdir()
    # no space after the colon: git refuses the file, rule 15.2 gives no repository
    (fw / "vendor/odd/.git").write_text("gitdir:../../.git\n", encoding="utf-8")
    (fw / "vendor/odd/d.inc").write_text(_need("P_ODD"), encoding="utf-8")

    _repo(git, base / "other", {"src/o.inc": _need("P_OTHER")}, TOOLS)
    git(main, "worktree", "add", "-q", "-b", "feat", str(base / "linked"))
    pair = _repo(git, base / "pair-a", {"a.inc": _need("P_PAIR_A")}, PAIR)
    git(base, "clone", "-q", pair.as_posix(), "pair-b")
    (base / "pair-b/b.inc").write_text(_need("P_PAIR_B"), encoding="utf-8")
    git(base / "pair-b", "add", ".")
    git(base / "pair-b", "commit", "-q", "-m", "two")
    _set_remote(git, base / "pair-b", PAIR)
    same = {"m.inc": _need("P_SAME_A"), "m2.inc": _need("P_SAME_B")}
    same_a = _repo(git, base / "same-a", same, SAME)
    git(base, "clone", "-q", same_a.as_posix(), "same-b")
    git(base / "same-b", "checkout", "-q", "--detach")
    _set_remote(git, base / "same-b", SAME)
    git(base, "clone", "-q", fw.as_posix(), "fw2")
    (base / "fw2/src/again.inc").write_text(_need("P_AGAIN"), encoding="utf-8")
    git(base / "fw2", "add", ".")
    git(base / "fw2", "commit", "-q", "-m", "two")
    _set_remote(git, base / "fw2", FW)
    # at the source directory's commit, on another branch and shallow
    git(base, "clone", "-q", "--depth", "1", fw.as_uri(), "fw3")
    git(base / "fw3", "checkout", "-q", "-b", "twin")
    _set_remote(git, base / "fw3", FW)
    (base / "plain").mkdir()
    (base / "plain/p.inc").write_text(_need("P_PLAIN"), encoding="utf-8")
    return fw


@pytest.fixture(scope="module")
def places(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Git]:
    """The project of :data:`PLACES`, made once: no test changes anything in it but
    its ``docs/_build``."""
    base = tmp_path_factory.mktemp("places")
    run = _offline(_git_runner(base))
    return _make_places(run, base), run


def _built(make_app: Any, srcdir: Path, builder: str = "needs", **conf: Any) -> Any:
    return _build(make_app, srcdir, builder, confoverrides=conf)


def _steps(document: dict[str, Any]) -> dict[str, list[tuple[str | None, str | None]]]:
    """Each record's hops as (root, path)."""
    return {
        record["id"]: [
            (hop.get("physical", {}).get("root"), hop.get("physical", {}).get("path"))
            for hop in record["source"]
        ]
        for record in document["needs"]
    }


def _expected_steps(
    *, on: bool, places: dict[str, tuple[str | None, str, str]] = PLACES
) -> dict[str, list[tuple[str, str]]]:
    """What :data:`PLACES` says each need is written with; with ``on`` false, what the
    build holds: every root ``srcdir``."""
    steps = {}
    for need_id, (include, root, path) in sorted(places.items()):
        if include is None:
            held = "guide/index.rst" if need_id == "P_SUBPAGE" else path
            steps[need_id] = [(root, path) if on else ("srcdir", held)]
        else:
            steps[need_id] = [(root, path) if on else ("srcdir", include), INDEX_HOP]
    return steps


def _block(
    git: Git, directory: Path, name: str, *, branch: str | None = "main"
) -> dict[str, Any]:
    """The git block of a work tree as ``git`` gives its facts."""
    host, _, path = name.partition("/")
    return {
        "git": {
            "commit": _head(git, directory),
            **({"branch": branch} if branch else {}),
            "remote": {"host": host, "path": path},
            "shallow": git(directory, "rev-parse", "--is-shallow-repository") == "true",
        }
    }


# --------------------------------------------------------------------------- the invariant


def _check_the_invariant(
    git: Git, app: Any, document: dict[str, Any], *, copy_of: Path | None = None
) -> Counter[str]:
    """Every step of the writer's own build that COMPOSES -- its root's entry has a
    ``repo`` and a ``repo_path``, and the path joined to it stays in the repository
    (rule 32) -- names the commit ``git`` gives for the file's directory, and the
    repository its ``origin`` names; below a ``git:`` root the path composed is moreover
    that very file at that commit. The steps that compose, counted by the kind of their
    root (``srcdir``, ``git``). A source directory that is a copy, in no work tree, has
    its files looked for in ``copy_of``, the directory it is a copy of."""
    composed: Counter[str] = Counter()
    entry = document["origins"][document["project"]["name"]]
    needs = SphinxNeedsData(app.env).get_needs_view()
    for record in document["needs"]:
        source = needs[record["id"]].source
        written = record["source"][len(record["source"]) - len(source.hops) :]
        for held, hop in zip(source.hops, written, strict=True):
            physical = hop.get("physical", {})
            root = entry["roots"].get(physical.get("root"), {})
            if "path" not in physical or not {"repo", "repo_path"} <= set(root):
                continue
            path = os.path.normpath(os.path.join(root["repo_path"], physical["path"]))
            if path.startswith(".."):
                continue
            where = f"{record['id']}: {physical}"
            file = Path(app.srcdir, held.physical.path).resolve()
            if copy_of is not None and file.is_relative_to(app.srcdir):
                file = copy_of / file.relative_to(app.srcdir)
            facts = entry["repositories"][root["repo"]]["git"]
            assert facts["commit"] == _head(git, file.parent), where
            url = git(file.parent, "remote", "get-url", "origin", check=False)
            remote = None if url is None else _origins.reduce_remote(url)
            assert facts.get("remote") == remote, where
            kind = physical["root"].partition(":")[0]
            if kind == "git":
                at = f"{facts['commit']}:{path.replace(os.sep, '/')}"
                text = git(file.parent, "show", at)
                assert text == file.read_text(encoding="utf-8").strip(), where
            composed[kind] += 1
    return composed


def test_every_step_that_composes_names_its_file_s_repository(
    make_app: Any, places: tuple[Path, Git]
) -> None:
    """The invariant over every place, in ``needs.json`` and in every per-id file. The
    counts say that it looked: with every step under ``srcdir`` (what the writer wrote
    before) the steps in the submodules compose to the wrong repository."""
    fw, git = places
    app = _built(
        make_app,
        fw / "docs",
        "html",
        needs_json_origin=GIT,
        needs_build_json=True,
        needs_build_json_per_id=True,
    )
    named = sum(root.startswith("git:") for _, root, _ in PLACES.values())
    pages = sum(include is not None for include, _, _ in PLACES.values())
    assert _check_the_invariant(git, app, _document(app)) == {
        "srcdir": pages + 2,
        "git": named,
    }
    composed: Counter[str] = Counter()
    for file in sorted(Path(app.outdir, "needs_id").glob("*.json")):
        composed += _check_the_invariant(
            git, app, json.loads(file.read_text(encoding="utf-8"))
        )
    # judged by its own steps alone, a file of one of the two pair checkouts names it,
    # and so does the one of the source repository's checkout at its commit
    assert composed == {"srcdir": pages + 2, "git": named + 3}


# --------------------------------------------------------------------------- the writer


def test_each_step_is_written_under_the_root_of_its_file_s_repository(
    make_app: Any, places: tuple[Path, Git]
) -> None:
    """Rules 28 to 31, over every place at once: each step's root and path, the own entry
    with exactly the roots and repositories the steps name, in code point order (rule 24;
    ``DEEP`` is on the way to a file and named by no step), and one warning per ambiguous
    name."""
    fw, git = places
    base = fw.parent
    app = _built(make_app, fw / "docs", needs_json_origin=GIT)
    document = _document(app)
    assert _steps(document) == _expected_steps(on=True)
    repositories = {
        CORE: _block(git, fw / "vendor/lib/deep/core", CORE, branch=None),
        FW: _block(git, fw, FW),
        GUIDE: _block(git, fw / "docs/guide", GUIDE),
        # what `submodule update` leaves of a submodule `submodule add` checked out
        LIB: _block(git, fw / "vendor/lib", LIB),
        NESTED: _block(git, fw / "third_party/nested", NESTED),
        LINKED: _block(git, base / "linked", LINKED, branch="feat"),
        # one checkout on `main`, one detached: not every one has a branch
        SAME: _block(git, base / "same-a", SAME, branch=None),
        TOOLS: _block(git, base / "other", TOOLS),
    }
    # the nested clone alone is shallow
    assert [
        name for name, block in repositories.items() if block["git"]["shallow"]
    ] == [NESTED]
    names = [name for name in repositories if name != FW]
    assert json.dumps(document["origins"]) == json.dumps(
        {
            "fw": {
                "project": {"name": "fw", "version": "1.0"},
                "repositories": repositories,
                "roots": {
                    **{
                        f"git:{name}": {"repo": name, "repo_path": "."}
                        for name in names
                    },
                    "local": {},
                    "srcdir": {"repo": FW, "repo_path": "docs"},
                },
            }
        }
    )
    assert _warnings(app) == [
        AMBIGUOUS.format(FW, "local"),
        AMBIGUOUS.format(PAIR, "local"),
    ]


def test_needs_build_json_and_the_per_id_files_are_judged_file_by_file(
    make_app: Any, places: tuple[Path, Git]
) -> None:
    """Rule 31, taken over ONE written file: the ``needs.json`` of ``needs_build_json``
    says what the ``needs`` builder's does, and each per-id file is judged by its own
    steps alone -- the two checkouts at two commits are ``local`` in ``needs.json`` and
    each names its own commit in its per-id file; of the source repository's two further
    checkouts the one at its commit is named in its per-id file, on the source
    directory's own git block -- while a warning is given ONCE per build and name, though
    the one at another commit is met in ``needs.json`` and again in its per-id file. A
    file's entry names no root its steps do not."""
    fw, git = places
    base = fw.parent
    app = _built(
        make_app,
        fw / "docs",
        "html",
        needs_json_origin=GIT,
        needs_build_json=True,
        needs_build_json_per_id=True,
    )
    assert _steps(_document(app)) == _expected_steps(on=True)
    assert sorted(_warnings(app)) == [
        AMBIGUOUS.format(FW, "local"),
        AMBIGUOUS.format(PAIR, "local"),
    ]
    alone = {
        **PLACES,
        "P_PAIR_A": (PLACES["P_PAIR_A"][0], f"git:{PAIR}", "a.inc"),
        "P_PAIR_B": (PLACES["P_PAIR_B"][0], f"git:{PAIR}", "b.inc"),
        "P_TWIN": (PLACES["P_TWIN"][0], f"git:{FW}", "src/twin.inc"),
    }
    own = _block(git, fw, FW)
    # the twin is on another branch and shallow, and gives the block neither
    assert own["git"] != _block(git, base / "fw3", FW, branch="twin")["git"]
    expected = _expected_steps(on=True, places=alone)
    commits = {}
    for need_id, steps in expected.items():
        document = _document(app, f"needs_id/{need_id}.json")
        assert _steps(document) == {need_id: steps}
        entry = document["origins"]["fw"]
        assert set(entry["roots"]) == {"srcdir", *(root for root, _ in steps)}
        assert set(entry["repositories"]) == {
            FW,
            *(root[4:] for root, _ in steps if root.startswith("git:")),
        }
        assert json.dumps(entry["repositories"][FW]) == json.dumps(own)
        if need_id.startswith("P_PAIR"):
            commits[need_id] = entry["repositories"][PAIR]["git"]["commit"]
        if need_id == "P_SAME_A":
            # alone in its file, the checkout on `main` says so
            assert entry["repositories"][SAME]["git"]["branch"] == "main"
    assert commits == {
        "P_PAIR_A": _head(git, base / "pair-a"),
        "P_PAIR_B": _head(git, base / "pair-b"),
    }


def test_the_sibling_extensions_steps_are_rooted_too(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """A page sphinx-mounts reads in place and a file sphinx-codelinks traces, each in a
    submodule: their steps are the build's own (rule 28), whoever recorded them."""
    lib = _repo(
        git,
        tmp_path / "up",
        {
            "docs/mounted.rst": _page("P_MOUNT"),
            "src/x.cpp": "// @ An implementation, P_CODE, impl\nvoid f() {}\n",
        },
        None,
    )
    fw = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf(
                "fw",
                origin=GIT,
                extensions=["sphinx_needs", "sphinx_codelinks", "sphinx_mounts"],
                src_trace_config_from_toml="ubproject.toml",
            ),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}\n"
            ".. src-trace::\n   :project: lib\n",
            "docs/ubproject.toml": "[[source.mounts]]\n"
            'dir = "../vendor/lib/docs"\nmount_at = "lib"\n\n'
            "[codelinks.projects.lib.source_discover]\n"
            'src_dir = "../vendor/lib/src"\ncomment_type = "cpp"\n',
        },
        FW,
    )
    git(fw, "submodule", "add", "-q", lib.as_posix(), "vendor/lib")
    git(fw, "commit", "-q", "-m", "lib")
    _set_remote(git, fw / "vendor/lib", LIB)
    app = _build(make_app, fw / "docs")
    assert _warnings(app) == []
    document = _document(app)
    assert _steps(document) == {
        "P_CODE": [(f"git:{LIB}", "src/x.cpp"), INDEX_HOP],
        "P_MOUNT": [(f"git:{LIB}", "docs/mounted.rst")],
        "P_PAGE": [INDEX_HOP],
    }
    assert _check_the_invariant(git, app, document) == {"git": 2, "srcdir": 2}


def test_a_link_leads_to_the_work_tree_of_the_file_it_names(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Rule 29: links are followed, a page that is itself a link included, and rule 30:
    below another tree's root the path is the RESOLVED file's; a page that a link in
    another tree leads back to is in the source directory's work tree and keeps its path
    as held, though it passes through that tree."""
    other = _repo(
        git,
        tmp_path / "other",
        {
            "docs/there.rst": _page("P_INTO"),
            "docs/alias_target.rst": _page("P_ALIAS"),
            "real/inner.rst": _page("P_INNER"),
        },
        TOOLS,
    )
    fw = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf("fw", origin=GIT),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}",
            "pages/back.rst": _page("P_BACK"),
        },
        FW,
    )
    plain = _write(tmp_path / "plain", {"gen.rst": _page("P_GEN")})
    _symlink(other / "docs/inner", Path("../real"), directory=True)
    _symlink(other / "docs/back", fw / "pages", directory=True)
    _symlink(fw / "docs/into", Path("../../other/docs"), directory=True)
    _symlink(fw / "docs/gen", plain, directory=True)
    _symlink(fw / "docs/alias.rst", other / "docs/alias_target.rst")
    app = _build(make_app, fw / "docs")
    document = _document(app)
    # the page the alias names is read a second time below `into`: a duplicate id there
    steps = _steps(document)
    assert steps.pop("P_ALIAS") == [(f"git:{TOOLS}", "docs/alias_target.rst")]
    assert steps == {
        "P_BACK": [("srcdir", "into/back/back.rst")],
        "P_GEN": [("local", "gen/gen.rst")],
        "P_INNER": [(f"git:{TOOLS}", "real/inner.rst")],
        "P_INTO": [(f"git:{TOOLS}", "docs/there.rst")],
        "P_PAGE": [INDEX_HOP],
    }
    assert _check_the_invariant(git, app, document) == {"git": 3, "srcdir": 2}


def _exit_code(srcdir: Path) -> int:
    """What ``sphinx-build -W`` exits with (the beta notice of a draft aside)."""
    out = srcdir.parent / "strict"
    beta = "suppress_warnings=needs.beta"
    return build_main(
        ["-q", "-E", "-W", "-b", "needs", "-D", beta, str(srcdir), str(out)]
    )


@pytest.mark.parametrize("at_one_commit", [True, False])
def test_a_linked_work_tree_as_the_source_directory_s(
    make_app: Any, git: Git, tmp_path: Path, at_one_commit: bool
) -> None:
    """A project built in a linked work tree that includes a file of the main one: two
    work trees of one repository. At one commit the main one is that repository (rule 31):
    its step is under the repository's root, on the git block of the source directory's
    own work tree (its branch), with no warning. At two commits the name stands for both:
    ``local``, and the warning, which one commit silences."""
    main = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf("fw", origin=GIT),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}\n"
            ".. include:: ../../fw/src/m.inc\n\n.. include:: ../src/own.inc\n",
            "src/m.inc": _need("P_MAIN"),
            "src/own.inc": _need("P_OWN"),
        },
        FW,
    )
    linked = tmp_path / "fw-linked"
    git(main, "worktree", "add", "-q", "-b", "feat", str(linked))
    if not at_one_commit:
        git(linked, "commit", "-q", "--allow-empty", "-m", "two")
    app = _build(make_app, linked / "docs")
    document = _document(app)
    step = (
        (f"git:{FW}", "src/m.inc") if at_one_commit else ("local", "../../fw/src/m.inc")
    )
    assert _steps(document) == {
        "P_MAIN": [step, INDEX_HOP],
        "P_OWN": [("srcdir", "../src/own.inc"), INDEX_HOP],
        "P_PAGE": [INDEX_HOP],
    }
    assert _warnings(app) == ([] if at_one_commit else [AMBIGUOUS.format(FW, "local")])
    entry = document["origins"]["fw"]
    assert entry["repositories"] == {FW: _block(git, linked, FW, branch="feat")}
    assert entry["roots"] == {
        **(
            {step[0]: {"repo": FW, "repo_path": "."}}
            if at_one_commit
            else {"local": {}}
        ),
        "srcdir": {"repo": FW, "repo_path": "docs"},
    }
    composed = _check_the_invariant(git, app, document)
    assert composed == {"srcdir": 4, **({"git": 1} if at_one_commit else {})}
    assert (_exit_code(linked / "docs") == 0) is at_one_commit


@pytest.mark.parametrize("at_the_told_commit", [True, False])
def test_a_staged_docs_directory_beside_the_checkout_it_was_copied_from(
    make_app: Any, git: Git, tmp_path: Path, at_the_told_commit: bool
) -> None:
    """The docs copied out of their repository, the facts told, and the code traced from
    the checkout they describe: that checkout is at the told commit, so the traced file is
    under the repository's root, the told facts stay as told (a branch and a ``dirty`` the
    checkout does not give), and a build under ``-W`` passes. Where the checkout is at
    another commit than the told one the step is ``local``, with the warning."""
    codelinks = {
        "extensions": ["sphinx_needs", "sphinx_codelinks"],
        "src_trace_config_from_toml": "ubproject.toml",
    }
    fw = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf("fw", **codelinks),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}\n"
            ".. src-trace::\n   :project: fw\n",
            "docs/ubproject.toml": "[codelinks.projects.fw.source_discover]\n"
            'src_dir = "../../fw/src"\ncomment_type = "cpp"\n',
            "src/x.cpp": "// @ An implementation, P_CODE, impl\nvoid f() {}\n",
        },
        FW,
    )
    git(fw, "commit", "-q", "--allow-empty", "-m", "two")
    told = {
        "git": True,
        "commit": git(fw, "rev-parse", "HEAD" if at_the_told_commit else "HEAD~1"),
        "branch": "release",
        "remote": f"https://{FW}.git",
        "repo_path": "docs",
        "dirty": True,
    }
    docs = tmp_path / "staged/docs"
    shutil.copytree(fw / "docs", docs)
    (docs / "conf.py").write_text(
        _conf("fw", origin=told, **codelinks), encoding="utf-8"
    )
    app = _build(make_app, docs)
    document = _document(app)
    step = (
        (f"git:{FW}", "src/x.cpp")
        if at_the_told_commit
        else ("local", "../../fw/src/x.cpp")
    )
    assert _steps(document) == {"P_CODE": [step, INDEX_HOP], "P_PAGE": [INDEX_HOP]}
    assert _warnings(app) == (
        [] if at_the_told_commit else [AMBIGUOUS.format(FW, "local")]
    )
    host, _, path = FW.partition("/")
    assert json.dumps(document["origins"]["fw"]["repositories"]) == json.dumps(
        {
            FW: {
                "git": {
                    "commit": told["commit"],
                    "branch": "release",
                    "remote": {"host": host, "path": path},
                    "dirty": True,
                }
            }
        }
    )
    if at_the_told_commit:
        composed = _check_the_invariant(git, app, document, copy_of=fw / "docs")
        assert composed == {"srcdir": 2, "git": 1}
    assert (_exit_code(docs) == 0) is at_the_told_commit


def test_a_told_commit_is_the_one_a_second_checkout_is_compared_with(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Rule 31 takes the source directory's commit as the entry holds it: told, the
    told one, though the source directory's own work tree is at another. A checkout at the
    told commit has the root, one at the commit that work tree is at does not."""
    fw = _repo(
        git,
        tmp_path / "fw",
        {"docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}", "src/s.inc": "s\n"},
        FW,
    )
    git(tmp_path, "clone", "-q", fw.as_posix(), "old")
    (fw / "docs/conf.py").write_text(
        _conf("fw", origin={**GIT, "commit": _head(git, fw)}), encoding="utf-8"
    )
    git(fw, "add", ".")
    git(fw, "commit", "-q", "-m", "two")
    git(tmp_path, "clone", "-q", fw.as_posix(), "new")
    for name in ("old", "new"):
        _set_remote(git, tmp_path / name, FW)
    app = _build(make_app, fw / "docs")
    steps, entry = _written(app, _hop("../../old/src/s.inc"))
    assert steps == [(f"git:{FW}", "src/s.inc")]
    told = _head(git, tmp_path / "old")
    assert entry["repositories"][FW]["git"]["commit"] == told != _head(git, fw)
    path = "../../new/src/s.inc"
    assert _written(app, _hop(path))[0] == [("local", path)]


#: A project in no repository that includes a file below it, one beside it and one of a
#: repository, and in ``pair-a`` / ``pair-b`` (two commits) one each.
STAGED = {
    "index.rst": f"P\n=\n\n{_need('P_PAGE')}\n.. include:: sub/below.inc\n\n"
    ".. include:: ../beside.inc\n\n.. include:: ../../other/o.inc\n",
    "sub/below.inc": _need("P_BELOW"),
}


def _staged(git: Git, tmp_path: Path, origin: dict[str, Any]) -> Path:
    _repo(git, tmp_path / "other", {"o.inc": _need("P_OTHER")}, TOOLS)
    src = _write(
        tmp_path / "staged/docs", {"conf.py": _conf("fw", origin=origin), **STAGED}
    )
    (tmp_path / "staged/beside.inc").write_text(_need("P_BESIDE"), encoding="utf-8")
    return src


def test_a_source_directory_in_no_repository(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Rule 30.3: where the source directory's root names no repository nothing composes
    from it, so a file in no work tree is written ``srcdir``, as held, and no ``local``
    root is; rule 31: a file of a repository names it all the same, and the entry gains
    ``repositories``, in its place."""
    app = _build(make_app, _staged(git, tmp_path, GIT))
    document = _document(app)
    assert _warnings(app) == []
    assert _steps(document) == {
        "P_BELOW": [("srcdir", "sub/below.inc"), INDEX_HOP],
        "P_BESIDE": [("srcdir", "../beside.inc"), INDEX_HOP],
        "P_OTHER": [(f"git:{TOOLS}", "o.inc"), INDEX_HOP],
        "P_PAGE": [INDEX_HOP],
    }
    assert json.dumps(document["origins"]["fw"]) == json.dumps(
        {
            "project": {"name": "fw", "version": "1.0"},
            "repositories": {TOOLS: _block(git, tmp_path / "other", TOOLS)},
            "roots": {
                f"git:{TOOLS}": {"repo": TOOLS, "repo_path": "."},
                "srcdir": {},
            },
        }
    )
    assert _check_the_invariant(git, app, document) == {"git": 1}


def test_told_facts_with_no_git(make_app: Any, git: Git, tmp_path: Path) -> None:
    """Rules 17, 29 and 30: a source directory in no work tree whose facts are all told,
    ``git = true`` among them: a file below it keeps ``srcdir``, one beside it is
    ``local`` (its place in the told repository is not known), one of another repository
    names that one."""
    told = {
        "git": True,
        "commit": "a" * 40,
        "remote": f"https://{FW}.git",
        "repo_path": "docs",
    }
    app = _build(make_app, _staged(git, tmp_path, told))
    document = _document(app)
    assert _warnings(app) == []
    assert _steps(document) == {
        "P_BELOW": [("srcdir", "sub/below.inc"), INDEX_HOP],
        "P_BESIDE": [("local", "../beside.inc"), INDEX_HOP],
        "P_OTHER": [(f"git:{TOOLS}", "o.inc"), INDEX_HOP],
        "P_PAGE": [INDEX_HOP],
    }
    entry = document["origins"]["fw"]
    assert list(entry["repositories"]) == [FW, TOOLS]
    assert entry["repositories"][FW]["git"]["commit"] == "a" * 40
    assert entry["roots"] == {
        f"git:{TOOLS}": {"repo": TOOLS, "repo_path": "."},
        "local": {},
        "srcdir": {"repo": FW, "repo_path": "docs"},
    }


def test_told_facts_where_the_source_directory_s_work_tree_gives_no_repository(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Rule 29's first arm asks for the two ROOTS, not for a repository: in a work tree
    with no commit yet, whose facts are all told, a file beside the source directory is
    in its work tree and keeps ``srcdir``."""
    fw = _staged(git, tmp_path, {"git": True, "commit": "a" * 40}).parent
    git(fw, "init", "-q")
    app = _build(make_app, fw / "docs")
    document = _document(app)
    assert _warnings(app) == []
    assert _steps(document) == {
        "P_BELOW": [("srcdir", "sub/below.inc"), INDEX_HOP],
        "P_BESIDE": [("srcdir", "../beside.inc"), INDEX_HOP],
        "P_OTHER": [(f"git:{TOOLS}", "o.inc"), INDEX_HOP],
        "P_PAGE": [INDEX_HOP],
    }
    assert document["origins"]["fw"]["roots"]["srcdir"] == {"repo": "srcdir"}


def test_a_finding_of_another_work_tree_is_no_warning(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Rule 15: what is reported of the source directory's work tree -- a remote rule
    16.9 leaves out, refs in the reftable format -- is reported of no other: its steps
    are ``local``, though the url left out would reduce, and there is no warning."""
    fw = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf("fw", origin=GIT),
            "docs/index.rst": "P\n=\n\n.. include:: ../../inc/i.inc\n\n"
            ".. include:: ../../instead/s.inc\n\n.. include:: ../../reft/docs/r.inc\n",
        },
        FW,
    )
    for name, file, need_id, lines in (
        ("inc", "i.inc", "P_INCLUDE", "[include]\n\tpath = more.conf\n"),
        (
            "instead",
            "s.inc",
            "P_INSTEAD",
            '[url "https://mirror.example.org/"]\n\tinsteadOf = https://gitlab\n',
        ),
    ):
        _repo(git, tmp_path / name, {file: _need(need_id)}, TOOLS)
        with (tmp_path / name / ".git/config").open("a", encoding="utf-8") as config:
            config.write(lines)
    (_reftable(tmp_path / "reft") / "r.inc").write_text(
        _need("P_REFTABLE"), encoding="utf-8"
    )
    app = _build(make_app, fw / "docs")
    document = _document(app)
    assert _warnings(app) == []
    assert _steps(document) == {
        "P_INCLUDE": [("local", "../../inc/i.inc"), INDEX_HOP],
        "P_INSTEAD": [("local", "../../instead/s.inc"), INDEX_HOP],
        "P_REFTABLE": [("local", "../../reft/docs/r.inc"), INDEX_HOP],
    }
    assert set(document["origins"]["fw"]["roots"]) == {"local", "srcdir"}


def test_an_ambiguous_name_where_the_source_directory_has_no_repository(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Rules 30.3 and 31: the steps in two checkouts at two commits keep ``srcdir`` where
    that root names no repository, and the warning says so, though the entry names another
    repository."""
    _repo(git, tmp_path / "other", {"o.inc": _need("P_OTHER")}, TOOLS)
    pair = _repo(git, tmp_path / "a", {"a.inc": _need("P_ONE")}, PAIR)
    git(tmp_path, "clone", "-q", pair.as_posix(), "b")
    (tmp_path / "b/b.inc").write_text(_need("P_TWO"), encoding="utf-8")
    git(tmp_path / "b", "add", ".")
    git(tmp_path / "b", "commit", "-q", "-m", "two")
    _set_remote(git, tmp_path / "b", PAIR)
    index = "P\n=\n\n" + "".join(
        f".. include:: ../{path}\n\n" for path in ("a/a.inc", "b/b.inc", "other/o.inc")
    )
    src = _write(
        tmp_path / "docs", {"conf.py": _conf("fw", origin=GIT), "index.rst": index}
    )
    app = _build(make_app, src)
    document = _document(app)
    assert _steps(document) == {
        "P_ONE": [("srcdir", "../a/a.inc"), INDEX_HOP],
        "P_TWO": [("srcdir", "../b/b.inc"), INDEX_HOP],
        "P_OTHER": [(f"git:{TOOLS}", "o.inc"), INDEX_HOP],
    }
    assert document["origins"]["fw"]["roots"] == {
        f"git:{TOOLS}": {"repo": TOOLS, "repo_path": "."},
        "srcdir": {},
    }
    assert _warnings(app) == [AMBIGUOUS.format(PAIR, "srcdir")]


def test_the_warning_names_no_path() -> None:
    """What the text above says: the root, the reason and the way out, never a
    directory."""
    text = AMBIGUOUS.format(PAIR, "local")
    assert re.findall(r"\S*/\S*", text) == [f"'git:{PAIR}'"]


# --------------------------------------------------------------------------- what stays


def _forbidden(*_args: Any, **_kwargs: Any) -> Any:
    raise AssertionError("a file's work tree is looked for")


@pytest.mark.parametrize(
    "told",
    [
        None,
        {"git": False},
        {"commit": "a" * 40, "remote": f"https://{FW}.git", "repo_path": "docs"},
        {"git": "yes", "commit": "a" * 40},
    ],
    ids=["absent", "false", "told-without-git", "a-git-that-is-not-valid"],
)
def test_without_git_facts_nothing_moves(
    make_app: Any,
    places: tuple[Path, Git],
    monkeypatch: pytest.MonkeyPatch,
    told: dict[str, Any] | None,
) -> None:
    """Rule 28: without a valid told ``git = true`` every step is written as the build
    holds it, over every place, the entry is the one the told facts give, no warning
    names a root, and no file's work tree is looked for."""
    monkeypatch.setattr(_git, "FileTrees", _forbidden, raising=False)
    fw, _ = places
    conf = {} if told is None else {"needs_json_origin": told}
    app = _built(make_app, fw / "docs", **conf)
    document = _document(app)
    assert "origins" in document
    assert _steps(document) == _expected_steps(on=False)
    entry, _ = _origins.own_entry({"name": "fw", "version": "1.0"}, None, told or {})
    assert json.dumps(document["origins"]) == json.dumps({"fw": entry})
    assert set(entry["roots"]) == {"srcdir"}
    assert [w for w in _warnings(app) if "root" in w] == []


@pytest.mark.parametrize("written", [1, "2a2"])
def test_format_1_and_2a2_have_no_other_root(
    make_app: Any,
    places: tuple[Path, Git],
    monkeypatch: pytest.MonkeyPatch,
    written: Any,
) -> None:
    """Only a ``"2a3"`` file has roots: format 1 and ``"2a2"`` are the same file with git
    facts on and with none told, and no work tree is looked for."""
    monkeypatch.setattr(_git, "FileTrees", _forbidden, raising=False)
    monkeypatch.setattr(_git, "read_work_tree", _forbidden)
    fw, _ = places
    texts = []
    for told in ({}, {"needs_json_origin": GIT}):
        app = _built(
            make_app,
            fw / "docs",
            needs_json_format_version=written,
            needs_reproducible_json=True,
            **told,
        )
        texts.append(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
        assert _warnings(app) == []
    assert texts[0] == texts[1]
    assert "git:" not in texts[0]
    assert "json_origin" not in texts[0]


def test_a_project_in_one_work_tree_is_written_as_before(
    make_app: Any, git: Git, tmp_path: Path
) -> None:
    """Git facts on and every file in the source directory's work tree: the entry is the
    one of rules 14 to 17 and every step keeps its root and path; an ignored file among
    them (what a root says is the work tree, not that the file is in the commit)."""
    fw = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf("fw", origin=GIT),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}\n"
            ".. include:: ../src/s.inc\n\n.. include:: ../gen/g.inc\n",
            "src/s.inc": _need("P_SRC"),
            ".gitignore": "/gen/\n",
        },
        FW,
    )
    (fw / "gen").mkdir()
    (fw / "gen/g.inc").write_text(_need("P_GEN"), encoding="utf-8")
    app = _build(make_app, fw / "docs")
    document = _document(app)
    assert _warnings(app) == []
    assert _steps(document) == {
        "P_GEN": [("srcdir", "../gen/g.inc"), INDEX_HOP],
        "P_PAGE": [INDEX_HOP],
        "P_SRC": [("srcdir", "../src/s.inc"), INDEX_HOP],
    }
    assert json.dumps(document["origins"]) == json.dumps(
        {
            "fw": {
                "project": {"name": "fw", "version": "1.0"},
                "repositories": {FW: _block(git, fw, FW)},
                "roots": {"srcdir": {"repo": FW, "repo_path": "docs"}},
            }
        }
    )


def test_what_the_build_holds_is_the_same_with_git_facts_on(
    make_app: Any, places: tuple[Path, Git]
) -> None:
    """Rule 28: the choice is made when the file is written. After the file is written
    the build holds the steps it holds with git facts off, every root ``srcdir``, and a
    filter over ``c.source`` answers the same."""
    fw, _ = places
    held = []
    for told in ({"git": False}, GIT):
        app = _built(make_app, fw / "docs", needs_json_origin=told)
        needs = SphinxNeedsData(app.env).get_needs_view()
        held.append(
            (
                {need["id"]: need.source.hops for need in needs.values()},
                _both_tiers(app, 'c.source.path == "../vendor/lib/docs/l.inc"'),
                _both_tiers(app, 'c.source.kind == "file"'),
            )
        )
        roots = {hop.physical.root for hops in held[-1][0].values() for hop in hops}
        assert roots == {"srcdir"}
    assert held[0] == held[1]
    assert [need_id for need_id, found in held[1][1].items() if found] == ["P_SUB"]


def test_an_unnamed_project_writes_its_steps_as_held(
    make_app: Any, git: Git, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 28: a writer that writes no own entry (rule 14) has no table to look a root up
    in: its steps are as held, no warning is given, and no work tree is looked for."""
    monkeypatch.setattr(_git, "FileTrees", _forbidden, raising=False)
    src = _staged(git, tmp_path, GIT)
    (src / "conf.py").write_text(_conf(None, origin=GIT), encoding="utf-8")
    app = _build(make_app, src)
    document = _document(app)
    assert _warnings(app) == []
    assert "origins" not in document
    assert _steps(document) == {
        "P_BELOW": [("srcdir", "sub/below.inc"), INDEX_HOP],
        "P_BESIDE": [("srcdir", "../beside.inc"), INDEX_HOP],
        "P_OTHER": [("srcdir", "../../other/o.inc"), INDEX_HOP],
        "P_PAGE": [INDEX_HOP],
    }


def test_a_re_exported_step_is_written_as_the_upstream_wrote_it(
    make_app: Any, places: tuple[Path, Git], tmp_path: Path
) -> None:
    """Rules 24, 25 and 28: a project that imports the file of every place writes the
    upstream's steps under the upstream's roots, ``git:`` and ``local`` ones and the
    ``srcdir`` ones whose path exists here too, and its entry byte for byte, though its
    own git facts are on; its own steps are judged as ever."""
    fw, git = places
    upstream = _built(make_app, fw / "docs", needs_json_origin=GIT)
    top = tmp_path / "top"
    _repo(
        git,
        top,
        {
            "docs/conf.py": _conf("top", origin=GIT),
            "docs/index.rst": "T\n=\n\n.. needimport:: fw.json\n   :id_prefix: U_\n",
            "docs/fw.json": Path(upstream.outdir, "needs.json").read_text(
                encoding="utf-8"
            ),
        },
        TOOLS,
    )
    app = _build(make_app, top / "docs")
    assert _warnings(app) == []
    document = _document(app)
    expected = _expected_steps(on=True)
    assert {
        record["id"].removeprefix("U_"): [
            (hop["physical"]["root"], hop["physical"]["path"])
            for hop in record["source"]
            if hop.get("origin") == "fw"
        ]
        for record in document["needs"]
    } == expected
    own = {
        (hop["physical"]["root"], hop["physical"]["path"])
        for record in document["needs"]
        for hop in record["source"]
        if "origin" not in hop
    }
    assert own == {("srcdir", "fw.json"), INDEX_HOP}
    assert json.dumps(document["origins"]["fw"]) == json.dumps(
        _document(upstream)["origins"]["fw"]
    )
    assert set(document["origins"]["top"]["roots"]) == {"srcdir"}


# --------------------------------------------------------------------------- one writer


def _with_hops(app: Any, *hops: NeedSourceHop) -> Any:
    """A need of ``app`` holding ``hops`` as its source, whatever page it is on."""
    (need, *_) = SphinxNeedsData(app.env).get_needs_view().values()
    changed = need.copy()
    changed._source = NeedItemSource(hops=hops)
    return changed


def _hop(path: str, root: str | None = "srcdir", **fields: Any) -> NeedSourceHop:
    return NeedSourceHop(
        kind="file", physical=NeedSourcePhysical(root=root, path=path), **fields
    )


@pytest.fixture
def small(make_app: Any, git: Git, tmp_path: Path) -> Any:
    """``fw`` with a repository ``other`` beside it, built with git facts on."""
    _repo(git, tmp_path / "other", {"src/o.inc": "o\n", "src/p.inc": "p\n"}, TOOLS)
    fw = _repo(
        git,
        tmp_path / "fw",
        {
            "docs/conf.py": _conf("fw", origin=GIT),
            "docs/index.rst": f"P\n=\n\n{_need('P_PAGE')}",
            "src/s.inc": "s\n",
        },
        FW,
    )
    return _build(make_app, fw / "docs")


def _written(app: Any, *hops: NeedSourceHop) -> tuple[Any, dict[str, Any]]:
    """The steps and the own entry of a file of one need holding ``hops``."""
    document = NeedsFileDraft(app.env).document([_with_hops(app, *hops)])
    (steps,) = _steps(document).values()
    return steps, document["origins"]["fw"]


def test_a_file_that_no_longer_exists_is_local(small: Any, tmp_path: Path) -> None:
    """Rule 29: a file that does not resolve is in no work tree, though its directory is:
    ``local``, below the source directory, beside it and in another repository alike."""
    gone = [_hop("gone.rst"), _hop("../src/gone.c"), _hop("../../other/src/gone.c")]
    steps, entry = _written(small, _hop("../src/s.inc"), *gone)
    assert steps == [
        ("srcdir", "../src/s.inc"),
        ("local", "gone.rst"),
        ("local", "../src/gone.c"),
        ("local", "../../other/src/gone.c"),
    ]
    assert set(entry["roots"]) == {"local", "srcdir"}


def test_only_a_step_with_the_root_srcdir_and_a_path_is_rooted(small: Any) -> None:
    """Rule 28: a step with a path and no root (a test report's code hop), one with
    another root, one that states an ``origin``, one with a url and one with no physical
    place are written as held, though the path names a file of another repository."""
    path = "../../other/src/o.inc"
    url = NeedSourceHop(
        kind="external", physical=NeedSourcePhysical(url="https://h.example.org/x")
    )
    steps, entry = _written(
        small,
        _hop(path, root=None),
        _hop(path, root="elsewhere"),
        _hop(path, origin="up"),
        url,
        NeedSourceHop(kind="generated"),
    )
    assert steps == [
        (None, path),
        ("elsewhere", path),
        ("srcdir", path),
        (None, None),
        (None, None),
    ]
    assert set(entry["roots"]) == {"srcdir"}
    # the control: the same path in a step rule 28 names
    steps, _ = _written(small, _hop(path))
    assert steps == [(f"git:{TOOLS}", "src/o.inc")]


def test_the_lines_and_every_other_part_of_a_step_are_kept(small: Any) -> None:
    """Rule 28: the root and the path are what is chosen; the step's lines, its kind and
    its document stay, in the order a step is written in."""
    hop = NeedSourceHop(
        kind="code",
        physical=NeedSourcePhysical(
            root="srcdir", path="../../other/src/o.inc", start_line=3, end_line=4
        ),
        document="index",
        language="c",
    )
    document = NeedsFileDraft(small.env).document([_with_hops(small, hop)])
    assert json.dumps(document["needs"][0]["source"]) == json.dumps(
        [
            {
                "kind": "code",
                "physical": {
                    "root": f"git:{TOOLS}",
                    "path": "src/o.inc",
                    "start_line": 3,
                    "end_line": 4,
                },
                "document": "index",
                "language": "c",
            }
        ]
    )


def test_a_step_is_joined_to_the_source_directory_as_it_is_given(
    small: Any, tmp_path: Path
) -> None:
    """Rule 29: a step's path was made relative to the source directory as it is spelled,
    so it is joined to that spelling, never to the resolved one. Sphinx resolves its
    source directory, so no build of Sphinx-Needs shows the difference: here the
    environment is handed one that is a link (what another writer of the format may be
    given): ``fw/dl`` -> ``other/docs``, and ``../src/x.c`` is ``fw``'s, though ``other``
    has one too."""
    fw, other = tmp_path / "fw", tmp_path / "other"
    (other / "docs").mkdir()
    for repository in (fw, other):
        (repository / "src/x.c").write_text("x\n", encoding="utf-8")
    _symlink(fw / "dl", other / "docs", directory=True)
    small.env.srcdir = type(small.env.srcdir)(fw / "dl")
    steps, entry = _written(small, _hop("../src/x.c"))
    assert steps == [(f"git:{FW}", "src/x.c")]
    assert entry["roots"]["srcdir"] == {"repo": TOOLS, "repo_path": "docs"}


def test_a_writer_remembers_and_the_next_one_reads_again(
    small: Any, git: Git, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One writer reads a work tree once, however many files it writes (the per-id
    builder's); another writer of the same process reads again, so a commit made between
    two builds is seen."""
    other = tmp_path / "other"
    read: list[str] = []
    where = _git._read_work_tree_where
    monkeypatch.setattr(
        _git,
        "_read_work_tree_where",
        lambda directory, files: (
            read.append(Path(directory).name) or where(directory, files)
        ),
    )

    def commit(writer: NeedsFileDraft, path: str) -> str:
        entry = writer.document([_with_hops(small, _hop(path))])["origins"]["fw"]
        return entry["repositories"][TOOLS]["git"]["commit"]

    first = _head(git, other)
    writer = NeedsFileDraft(small.env)
    assert commit(writer, "../../other/src/o.inc") == first
    git(other, "commit", "-q", "--allow-empty", "-m", "two")
    assert commit(writer, "../../other/src/p.inc") == first
    # the source directory's, and the other tree's from its root: once each
    assert read == ["docs", "other"]
    second = _head(git, other)
    assert second != first
    assert commit(NeedsFileDraft(small.env), "../../other/src/o.inc") == second


def test_a_file_s_entry_leaves_nothing_in_the_next_file_s(small: Any) -> None:
    """Rule 31, over one written file: the entry a writer finishes for one file is not
    the entry of the next, whose steps name another tree or none."""
    writer = NeedsFileDraft(small.env)

    def roots(path: str) -> set[str]:
        entry = writer.document([_with_hops(small, _hop(path))])["origins"]["fw"]
        assert set(entry["repositories"]) == {
            FW,
            *(root[4:] for root in entry["roots"] if root.startswith("git:")),
        }
        return set(entry["roots"])

    assert roots("../../other/src/o.inc") == {f"git:{TOOLS}", "srcdir"}
    assert roots("../src/gone.c") == {"local", "srcdir"}
    assert roots("../src/s.inc") == {"srcdir"}


# --------------------------------------------------------------- rule 29, file by file


def _found(trees: _git.FileTrees, file: Path) -> tuple[Any, ...] | str | None:
    """What :class:`_git.FileTrees` finds for ``file``: ``"source"``, ``None``, or
    whether rule 15 gives a repository, and the path below its root."""
    found = trees.find(str(file))
    if isinstance(found, _git.FileTree):
        return (found.tree is not None, found.path)
    return found


@pytest.fixture
def beside(git: Git, tmp_path: Path) -> tuple[Path, Path]:
    """``fw/docs`` (a source directory) and ``Other``, a second repository."""
    fw = _repo(git, tmp_path / "fw", {"docs/i.rst": "i\n", "src/s.c": "s\n"}, FW)
    other = _repo(git, tmp_path / "Other", {f"Src/{n}.c": n for n in "abcde"}, TOOLS)
    return fw / "docs", other


def test_a_tree_is_read_once_and_a_directory_listed_once(
    beside: tuple[Path, Path],
) -> None:
    """What one writer's look-ups cost: five files of one directory of another work tree
    take one walk from that directory, one reading of the tree's facts and one listing of
    each directory from its root down; each file is resolved once, however often it is
    asked for."""
    docs, other = beside
    files = StandIn()
    trees = _git.FileTrees(str(docs), files)
    for _ in range(3):
        assert [_found(trees, other / "Src" / f"{n}.c") for n in "abcde"] == [
            (True, f"Src/{n}.c") for n in "abcde"
        ]
    calls = Counter(files.calls)
    assert calls["read", str(other / ".git" / "HEAD")] == 1
    assert calls["read", str(other / ".git" / "config")] == 1
    # looked for by the walk from `Src` alone
    assert calls["lstat", str(other / "Src" / ".git")] == 1
    assert [path for call, path in files.calls if call == "listdir"] == [
        str(other),
        str(other / "Src"),
    ]
    for name in "abcde":
        assert calls["realpath", str(other / "Src" / f"{name}.c")] == 1


def test_a_directory_in_another_case_is_compared_once(
    git: Git, beside: tuple[Path, Path], tmp_path: Path
) -> None:
    """What a directory given in another case costs: to spell it, every entry of its parent
    is examined, ONCE, however many files below it are asked for. One given alike in
    another parent, of the same name, is spelled as that parent lists it."""
    docs, other = beside
    third = _repo(git, tmp_path / "more" / other.name, {"src/t.c": "t\n"}, NESTED)
    entries = [other / f"entry{number}" for number in range(3)]
    for entry in entries:
        entry.write_text("e\n", encoding="utf-8")
    files = _CaseFolding(tmp_path)
    trees = _git.FileTrees(str(docs), files)
    for n in "abcde":
        assert _found(trees, other / "SRC" / f"{n}.c") == (True, f"Src/{n}.c")
    calls = Counter(files.calls)
    assert [calls["lstat", str(entry)] for entry in entries] == [1, 1, 1]
    assert _found(trees, third / "SRC/t.c") == (True, "src/t.c")


def test_a_source_tree_file_reads_no_facts(beside: tuple[Path, Path]) -> None:
    """A file in the source directory's work tree is told by the walk alone: nothing is
    read, nothing is listed."""
    docs, _ = beside
    files = StandIn()
    trees = _git.FileTrees(str(docs), files)
    assert _found(trees, docs / "i.rst") == "source"
    assert _found(trees, docs.parent / "src/s.c") == "source"
    assert {call for call, _ in files.calls} == {"realpath", "stat", "lstat"}


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_file_spelled_in_another_case(
    beside: tuple[Path, Path], tmp_path: Path, how: str
) -> None:
    """Rules 29 and 30.2 on a case-insensitive file system: a file of the source
    directory's work tree reached by another spelling of that tree's root is in it (the
    two roots are one file, though their texts differ); one of another tree is written as
    its directories list it, its own name included; and the two spellings of that tree
    are one work tree."""
    docs, other = beside
    if how == "stand-in":
        trees = _git.FileTrees(str(docs), _CaseFolding(tmp_path))
    else:
        if not _case_insensitive(other):
            pytest.skip("this file system is case-sensitive: OTHER is another name")
        trees = _git.FileTrees(str(docs))
    assert _found(trees, tmp_path / "FW/SRC/s.C") == "source"
    assert _found(trees, tmp_path / "OTHER/SRC/A.c") == (True, "Src/a.c")
    one = trees.find(str(tmp_path / "OTHER/SRC/A.c"))
    two = trees.find(str(other / "Src/b.c"))
    assert isinstance(one, _git.FileTree) and isinstance(two, _git.FileTree)
    assert one.identity == two.identity


def test_two_roots_of_one_file_number_on_two_devices_are_two_work_trees(
    git: Git, beside: tuple[Path, Path], tmp_path: Path
) -> None:
    """Rule 29 takes 15.8's identity, the device AND the file number: two file systems
    number their files alike. Neither another work tree of the source directory's number is
    the source directory's, nor two others of one number one tree, of one commit."""
    docs, other = beside
    third = _repo(git, tmp_path / "third", {"t.c": "t\n"}, NESTED)
    number = docs.parent.stat().st_ino
    devices = {str(other): 1, str(third): 2}

    class Numbered(StandIn):
        def stat(self, path: str) -> os.stat_result:
            fields = list(tuple(super().stat(path))[:10])
            if path in devices:
                fields[1:3] = [number, fields[2] + devices[path]]
            return os.stat_result(fields)

    trees = _git.FileTrees(str(docs), Numbered())
    assert _found(trees, docs.parent / "src/s.c") == "source"
    commits = []
    for file, path in ((other / "Src/a.c", "Src/a.c"), (third / "t.c", "t.c")):
        assert _found(trees, file) == (True, path)
        commits.append(trees.find(str(file)).tree.commit)
    assert commits == [_head(git, other), _head(git, third)]
    assert commits[0] != commits[1]


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_file_below_a_source_directory_in_no_work_tree(
    tmp_path: Path, how: str
) -> None:
    """Rule 29's second arm: where neither walk finds a root, a file is the source
    directory's when that directory is the file's or one above it, by identity (another
    spelling of it on a case-insensitive file system); one beside it is not."""
    docs = _write(tmp_path / "docs", {"i.rst": "i\n", "a/b/c.rst": "c\n"})
    (tmp_path / "x.rst").write_text("x\n", encoding="utf-8")
    trees = _git.FileTrees(str(docs), _CaseFolding(tmp_path))
    if how == "real":
        if not _case_insensitive(docs):
            pytest.skip("this file system is case-sensitive: DOCS is another name")
        trees = _git.FileTrees(str(docs))
    assert _found(trees, docs / "i.rst") == "source"
    assert _found(trees, docs / "a/b/c.rst") == "source"
    assert _found(trees, tmp_path / "DOCS/a/b/c.rst") == "source"
    assert _found(trees, tmp_path / "x.rst") is None


def test_a_file_below_a_source_directory_that_is_a_link_in_no_work_tree(
    tmp_path: Path,
) -> None:
    """Rule 29's second arm follows a link in the source directory's place: a file is told
    by the directory the link names. Sphinx resolves its source directory; another writer
    of the format need not."""
    real = _write(tmp_path / "real", {"i.rst": "i\n", "a/c.rst": "c\n"})
    (tmp_path / "x.rst").write_text("x\n", encoding="utf-8")
    link = tmp_path / "docs"
    _symlink(link, real, directory=True)
    trees = _git.FileTrees(str(link))
    assert _found(trees, link / "i.rst") == "source"
    assert _found(trees, link / "a/c.rst") == "source"
    assert _found(trees, tmp_path / "x.rst") is None


def test_a_file_is_not_the_source_directory_s_where_one_walk_finds_a_root(
    git: Git, beside: tuple[Path, Path], tmp_path: Path
) -> None:
    """Rule 29's two arms do not mix: below a source directory in no work tree, a file of
    a repository is in that repository; below one that is in a work tree, a file in none
    is in none."""
    docs = _write(tmp_path / "staged", {"i.rst": "i\n"})
    _repo(git, docs / "clone", {"n.c": "n\n"}, NESTED)
    assert _found(_git.FileTrees(str(docs)), docs / "clone/n.c") == (True, "n.c")
    source, _ = beside
    files = StandIn().fail("lstat", source / "sub/.git", errno.EACCES)
    (source / "sub").mkdir()
    (source / "sub/f.rst").write_text("f\n", encoding="utf-8")
    assert _found(_git.FileTrees(str(source), files), source / "sub/f.rst") is None


def test_a_path_that_names_a_directory_is_looked_for_from_the_one_that_holds_it(
    beside: tuple[Path, Path],
) -> None:
    """Rule 29 takes the DIRECTORY of what a path names, whatever that is: a directory
    below a work tree's root is in that tree, and the root itself is not."""
    docs, other = beside
    trees = _git.FileTrees(str(docs))
    assert _found(trees, docs) == "source"
    assert _found(trees, docs.parent) is None
    assert _found(trees, other / "Src") == (True, "Src")
    assert _found(trees, other) is None


@pytest.mark.parametrize(
    "dot_git", ["gitdir:../../.git\n", "", "gitdir: nowhere\n"], ids=repr
)
def test_an_unusual_git_is_the_file_s_root_and_gives_no_repository(
    git: Git, beside: tuple[Path, Path], dot_git: str
) -> None:
    """Rule 29: the root is the FIRST directory where a ``.git`` is found, whether or not
    rule 15 then gives a repository: a file below it is not the enclosing work tree's."""
    docs, _ = beside
    odd = docs.parent / "vendor/odd"
    (odd / "sub").mkdir(parents=True)
    (odd / ".git").write_text(dot_git, encoding="utf-8")
    (odd / "sub/f.c").write_text("f\n", encoding="utf-8")
    found = _git.FileTrees(str(docs)).find(str(odd / "sub/f.c"))
    assert isinstance(found, _git.FileTree)
    assert found.tree is None


def test_what_the_walk_stops_at_is_no_work_tree(
    git: Git, beside: tuple[Path, Path], tmp_path: Path
) -> None:
    """Rule 29 with 15.7 and 15.2: a file inside a git directory, one in a bare
    repository kept in the work tree and one on a file system of its own are in no work
    tree, though the source directory's is around them."""
    docs, _ = beside
    fw = docs.parent
    bare = fw / "fixtures/bare"
    for name in ("objects", "refs"):
        (bare / name).mkdir(parents=True)
    (bare / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (bare / "f.c").write_text("f\n", encoding="utf-8")
    (fw / "mounted").mkdir()
    (fw / "mounted/f.c").write_text("f\n", encoding="utf-8")
    files = StandIn().device(fw / "mounted", 1 << 20)
    trees = _git.FileTrees(str(docs), files)
    assert _found(trees, fw / ".git/config") is None
    assert _found(trees, bare / "f.c") is None
    assert _found(trees, fw / "mounted/f.c") is None
    assert _found(trees, fw / "src/s.c") == "source"


def test_a_file_whose_path_cannot_be_spelled(
    beside: tuple[Path, Path], tmp_path: Path
) -> None:
    """Rule 30.2: a directory on the way that cannot be listed, a name that two entries
    of its directory are (or none is), and a name that is not UTF-8 give no path; the
    work tree is found all the same, and counts (rule 31)."""
    docs, other = beside
    file = other / "Src/a.c"

    class Listing(StandIn):
        def __init__(self, names: list[str]) -> None:
            super().__init__()
            self.names = names

        def listdir(self, path: str) -> list[str]:
            if path == str(other / "Src"):
                return self.names
            return super().listdir(path)

    os.link(file, other / "Src/hard.c")
    os.link(file, other / "Src/hard2.c")
    unlisted = StandIn().fail("listdir", other / "Src", errno.EACCES)
    # rule 15 is asked from the root, where nothing is listed; asked from `Src`, it would
    # list the root and give no repository
    unlisted_root = StandIn().fail("listdir", other, errno.EACCES)
    for files, path in (
        (unlisted, None),
        (unlisted_root, None),
        (Listing(["b.c"]), None),
        (Listing(["b.c", "hard.c", "hard2.c"]), None),
        # one entry that is the same file
        (Listing(["b.c", "hard.c"]), "Src/hard.c"),
        (StandIn(), "Src/a.c"),
    ):
        assert _found(_git.FileTrees(str(docs), files), file) == (True, path)
    alias = os.path.join(str(other), "a\udcffb")
    trees = _git.FileTrees(str(docs), _Aliased(alias, other / "Src"))
    assert _found(trees, Path(alias, "a.c")) == (True, None)


def test_a_file_with_a_hard_link_beside_it_is_spelled_as_stored(
    beside: tuple[Path, Path],
) -> None:
    """Rule 30.2: a segment that is an entry of its directory's listing stands as it is,
    though another entry is the same file: identity is asked only for a segment that is no
    entry."""
    docs, other = beside
    os.link(other / "Src/a.c", other / "Src/hard.c")
    trees = _git.FileTrees(str(docs))
    assert _found(trees, other / "Src/a.c") == (True, "Src/a.c")
    assert _found(trees, other / "Src/hard.c") == (True, "Src/hard.c")


def test_a_path_that_cannot_be_examined_is_in_no_work_tree(
    beside: tuple[Path, Path], tmp_path: Path
) -> None:
    """Rule 29's strict resolution: a dangling link, a link loop, a path through a file
    and one holding a NUL are in no work tree."""
    docs, _ = beside
    trees = _git.FileTrees(str(docs))
    assert _found(trees, docs / "i.rst" / "x") is None
    assert trees.find(str(docs / "a\0b")) is None
    _symlink(docs / "dangling.rst", docs / "gone.rst")
    _symlink(docs / "loop.rst", Path("loop.rst"))
    assert _found(trees, docs / "dangling.rst") is None
    assert _found(trees, docs / "loop.rst") is None


def test_the_hop_a_need_holds_is_never_replaced(small: Any) -> None:
    """The step the writer re-roots is the file's alone: the very hop object the need
    holds is the one it held, equal to a copy taken before."""
    hop = _hop("../../other/src/o.inc")
    before = replace(hop)
    need = _with_hops(small, hop)
    document = NeedsFileDraft(small.env).document([need])
    assert _steps(document)[need["id"]] == [(f"git:{TOOLS}", "src/o.inc")]
    assert need.source.hops[0] is hop
    assert hop == before
