"""The ordinary checkouts the git-file reader's one rule must keep (rule 15 of the draft
needs.json "2a3"'s ``v2a3-draft.md``): the CONTROLS of ``test_git_files.py``'s pins.

Each row is made by the machine's ``git`` -- clones, linked work trees, submodules
(nested, recursive, moved, through a link, absorbed), separate git directories, shallow,
sparse and partial clones, a detached ``HEAD``, packed refs, a work tree and a ``.git``
reached through links, a bare repository's linked work tree -- and three shapes a CI
service writes, replayed from the ``git config`` calls the service makes
(``actions/checkout`` v6's credentials ``includeIf`` sections, v4's submodule ``insteadOf``
line, GitLab runner's ``[include]``). Every row keeps its repository: its commit (held to
``git rev-parse HEAD``), branch, shallow flag, ``repo_path`` (held to git's top level), and
a remote exactly where rule 16.9 says. The expected values are the contract's, stated per
row; none depends on the machine's git version (git 2.41 to 2.56 write each of these
shapes alike; the repo tool's shape, which no git writes, is ``test_git_files.py``'s
``test_a_repo_tool_git_directory_of_links_is_a_repository``). A row that needs a git newer
than the machine's skips, naming both versions.

Beside them, the linked work trees that plain git commands make and that rule 15.8 must NOT
read as their own work tree: under ``extensions.worktreeConfig`` git applies the COMMON
``core.worktree`` and ``core.bare`` in a linked work tree too.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from sphinx_needs._git import NoWorkTree, WorkTree, read_work_tree
from tests.test_git_files import (
    REMOTE,
    REMOTE_REDUCED,
    _git_runner,
    _needs_git,
    _repository,
    _symlink,
    _toplevel,
)
from ub_needs_exchange import _origins

#: ``git sparse-checkout set --cone`` / ``--no-cone``, and a sparse checkout that moves a
#: submodule's ``core.worktree`` into ``config.worktree``: git 2.35 and later.
SPARSE = ((2, 35), "sparse-checkout set --cone / --no-cone")

SUB_REMOTE = "https://github.com/example-org/sub.git"
SUB_REDUCED = {"host": "github.com", "path": "example-org/sub"}


@pytest.fixture
def git(tmp_path: Path):
    """``test_git_files.py``'s ``git``: no system or global configuration, ``HOME`` in
    the test's directory, an identity of its own; skipped without ``git`` on ``PATH``."""
    return _git_runner(tmp_path)


@dataclass(frozen=True)
class Row:
    """A checkout's start and what the reader must give for it."""

    start: Path
    branch: str | None = "main"
    remote: dict[str, str] | None = None
    dropped: str | None = None
    shallow: bool = False
    repo_path: str = "docs"


def _upstream(git, tmp: Path) -> Path:
    up = _repository(git, tmp / "up", remote=None)
    (up / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(up, "add", ".")
    git(up, "commit", "-q", "-m", "two")
    return up


def _clone(git, tmp: Path, *options: str, name: str = "clone") -> Path:
    clone = tmp / name
    git(tmp, "clone", "-q", *options, _upstream(git, tmp).as_uri(), str(clone))
    git(clone, "remote", "set-url", "origin", REMOTE)
    return clone


def f1_clone(git, tmp: Path) -> Row:
    return Row(_clone(git, tmp) / "docs", remote=REMOTE_REDUCED)


def f2_linked_work_tree(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    git(clone, "worktree", "add", "-q", "-b", "feat", str(tmp / "wt"))
    return Row(tmp / "wt" / "docs", branch="feat", remote=REMOTE_REDUCED)


def f2b_linked_work_tree_inside(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    inner = clone / ".worktrees" / "inner"
    git(clone, "worktree", "add", "-q", "-b", "inner", str(inner))
    return Row(inner / "docs", branch="inner", remote=REMOTE_REDUCED)


def _super(git, tmp: Path) -> Path:
    """``top``, with the submodule ``sub`` (a clone of ``sub-up``) at ``top/sub``, on
    the branch ``main`` that ``git submodule add`` checks out."""
    sub_up = _repository(git, tmp / "sub-up", remote=None)
    top = _repository(git, tmp / "top")
    git(top, "submodule", "add", "-q", sub_up.as_uri(), "sub")
    git(top, "commit", "-q", "-m", "sub")
    return top


def f3_submodule(git, tmp: Path) -> Row:
    return Row(_super(git, tmp) / "sub" / "docs")


def f3_nested_submodule(git, tmp: Path) -> Row:
    deep = _repository(git, tmp / "deep-up", remote=None)
    sub = _repository(git, tmp / "sub-up", remote=None)
    git(sub, "submodule", "add", "-q", deep.as_uri(), "deep")
    git(sub, "commit", "-q", "-m", "deep")
    top = _repository(git, tmp / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "sub")
    git(top, "submodule", "update", "-q", "--init", "--recursive")
    return Row(top / "sub" / "deep" / "docs", branch=None)


def f3c_recursive_clone(git, tmp: Path) -> Row:
    top = _super(git, tmp)
    clone = tmp / "clone"
    git(tmp, "clone", "-q", "--recurse-submodules", top.as_uri(), str(clone))
    return Row(clone / "sub" / "docs", branch=None)


def f3d_superproject_moved(git, tmp: Path) -> Row:
    top = _super(git, tmp)
    moved = tmp / "moved"
    top.rename(moved)
    return Row(moved / "sub" / "docs")


def f3e_superproject_through_a_link(git, tmp: Path) -> Row:
    top = _super(git, tmp)
    _symlink(tmp / "link", top, directory=True)
    return Row(tmp / "link" / "sub" / "docs")


def f4_separate_git_dir_clone(git, tmp: Path) -> Row:
    clone = _clone(git, tmp, "--separate-git-dir", str(tmp / "elsewhere.git"))
    return Row(clone / "docs", remote=REMOTE_REDUCED)


def f4_separate_git_dir_init(git, tmp: Path) -> Row:
    root = tmp / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "index.rst").write_text("x\n", encoding="utf-8")
    git(tmp, "init", "-q", "--separate-git-dir", str(tmp / "elsewhere.git"), str(root))
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "one")
    return Row(root / "docs")


def f5_shallow_clone(git, tmp: Path) -> Row:
    clone = _clone(git, tmp, "--depth", "1")
    return Row(clone / "docs", remote=REMOTE_REDUCED, shallow=True)


def _sparse(git, tmp: Path, *options: str) -> Row:
    _needs_git(*SPARSE)
    clone = _clone(git, tmp)
    git(clone, "sparse-checkout", "set", *options)
    config = (clone / ".git" / "config").read_text(encoding="utf-8").lower()
    assert "worktreeconfig = true" in config
    return Row(clone / "docs", remote=REMOTE_REDUCED)


def f6_sparse_cone(git, tmp: Path) -> Row:
    return _sparse(git, tmp, "--cone", "docs")


def f6_sparse_no_cone(git, tmp: Path) -> Row:
    return _sparse(git, tmp, "--no-cone", "/docs/")


def f6_sparse_in_a_submodule(git, tmp: Path) -> Row:
    """A sparse checkout INSIDE a submodule moves ``core.worktree`` into the module's
    ``config.worktree``: rule 15.8 reads it there."""
    _needs_git(*SPARSE)
    top = _super(git, tmp)
    git(top / "sub", "sparse-checkout", "set", "--cone", "docs")
    module = top / ".git" / "modules" / "sub"
    assert "worktree" in (module / "config.worktree").read_text(encoding="utf-8")
    return Row(top / "sub" / "docs")


def f7_partial_clone(git, tmp: Path) -> Row:
    clone = _clone(git, tmp, "--filter=blob:none")
    return Row(clone / "docs", remote=REMOTE_REDUCED)


def f8_detached(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    git(clone, "checkout", "-q", "--detach")
    return Row(clone / "docs", branch=None, remote=REMOTE_REDUCED)


def f9_packed_refs(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    git(clone, "pack-refs", "--all")
    return Row(clone / "docs", remote=REMOTE_REDUCED)


def f9b_packed_refs_beside_a_longer_branch_name(git, tmp: Path) -> Row:
    """``git branch main-old`` beside ``main``, then ``git pack-refs --all``: no loose
    ref is left, and ``main``'s line is the one line whose name is ``refs/heads/main``
    (rule 15.5; a reader that counted the lines CONTAINING it found two, and gave no
    repository)."""
    root = _repository(git, tmp / "repo")
    git(root, "branch", "main-old")
    git(root, "pack-refs", "--all")
    assert not (root / ".git" / "refs" / "heads" / "main").exists()
    packed = (root / ".git" / "packed-refs").read_text(encoding="utf-8")
    assert " refs/heads/main\n" in packed
    assert " refs/heads/main-old\n" in packed
    return Row(root / "docs", remote=REMOTE_REDUCED)


def f10_work_tree_through_a_link(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    _symlink(tmp / "link", clone, directory=True)
    return Row(tmp / "link" / "docs", remote=REMOTE_REDUCED)


def f11_bare_repository_s_linked_work_tree(git, tmp: Path) -> Row:
    """``git clone --bare`` then ``git worktree add``: the COMMON config says
    ``core.bare = true``, which git ignores in a linked work tree (a reader that applied
    it there gave no repository)."""
    bare = tmp / "bare.git"
    git(tmp, "clone", "-q", "--bare", _upstream(git, tmp).as_uri(), str(bare))
    git(bare, "remote", "set-url", "origin", REMOTE)
    assert git(bare, "config", "core.bare") == "true"
    git(bare, "worktree", "add", "-q", "-b", "bwt", str(tmp / "barewt"))
    return Row(tmp / "barewt" / "docs", branch="bwt", remote=REMOTE_REDUCED)


def f11b_bare_repository_s_linked_work_tree_sparse(git, tmp: Path) -> Row:
    """The row above after ``git sparse-checkout set docs`` in the linked work tree: git
    writes ``extensions.worktreeConfig = true`` into the common config and MOVES
    ``core.bare = true`` into the common directory's ``config.worktree``, the main
    (bare) work tree's; the linked one reads the common config and its OWN
    ``config.worktree``, neither of which says bare."""
    _needs_git(*SPARSE)
    row = f11_bare_repository_s_linked_work_tree(git, tmp)
    wt = row.start.parent
    git(wt, "sparse-checkout", "set", "docs")
    bare = tmp / "bare.git"
    assert "worktreeconfig = true" in (bare / "config").read_text("utf-8").lower()
    assert "bare = true" in (bare / "config.worktree").read_text("utf-8")
    assert "bare" not in (bare / "worktrees" / "barewt" / "config.worktree").read_text(
        "utf-8"
    )
    return row


def f12_git_a_link_to_a_directory(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    (tmp / "store").mkdir()
    (clone / ".git").rename(tmp / "store" / "real.git")
    _symlink(clone / ".git", tmp / "store" / "real.git", directory=True)
    return Row(clone / "docs", remote=REMOTE_REDUCED)


def f13_absorbed_git_dir(git, tmp: Path) -> Row:
    sub_up = _repository(git, tmp / "sub-up", remote=None)
    top = _repository(git, tmp / "top")
    git(tmp, "clone", "-q", sub_up.as_uri(), str(top / "sub"))
    assert (top / "sub" / ".git").is_dir()
    git(top, "submodule", "add", "-q", sub_up.as_uri(), "sub")
    git(top, "submodule", "absorbgitdirs")
    assert (top / "sub" / ".git").is_file()
    return Row(top / "sub" / "docs")


# --------------------------------------------------- CI shapes, replayed from their calls


def _includeif(git, clone: Path, workspace: str, credentials: Path) -> None:
    """What ``actions/checkout`` v6 and v7 write into the LOCAL config
    (``git-auth-helper.ts`` ``configureToken``): four ``includeIf`` sections naming a
    credentials file (the container pair names a path the host does not have)."""
    for condition, path in (
        (f"gitdir:{workspace}/.git", credentials),
        (f"gitdir:{workspace}/.git/worktrees/*", credentials),
        ("gitdir:/github/workspace/.git", "/github/runner_temp/creds.config"),
        (
            "gitdir:/github/workspace/.git/worktrees/*",
            "/github/runner_temp/creds.config",
        ),
    ):
        git(clone, "config", "--local", f"includeIf.{condition}.path", str(path))


def _credentials(tmp: Path) -> Path:
    credentials = tmp / "runner-temp" / "git-credentials-0001.config"
    credentials.parent.mkdir()
    credentials.write_text(
        '[http "https://github.com/"]\n\textraheader = AUTHORIZATION: basic eDpGQUtF\n',
        encoding="utf-8",
    )
    return credentials


def c2_actions_checkout_v6(git, tmp: Path) -> Row:
    clone = _clone(git, tmp)
    _includeif(git, clone, clone.as_posix(), _credentials(tmp))
    return Row(clone / "docs", dropped="include")


def c2_actions_checkout_v6_sparse(git, tmp: Path) -> Row:
    row = _sparse(git, tmp, "--cone", "docs")
    clone = row.start.parent
    _includeif(git, clone, clone.as_posix(), _credentials(tmp))
    return Row(clone / "docs", dropped="include")


def _submodule_auth(git, module: Path) -> None:
    """What ``actions/checkout`` v4 to v7 write into each submodule's config
    (``configureSubmoduleAuth``): the header, and ``insteadOf = git@github.com:``."""
    git(module, "remote", "set-url", "origin", SUB_REMOTE)
    git(
        module,
        "config",
        "--local",
        "http.https://github.com/.extraheader",
        "AUTHORIZATION: basic eDpGQUtF",
    )
    git(
        module,
        "config",
        "--local",
        "--add",
        "url.https://github.com/.insteadOf",
        "git@github.com:",
    )


def c2_actions_checkout_v4_submodule(git, tmp: Path) -> Row:
    top = _super(git, tmp)
    git(
        top,
        "config",
        "--local",
        "http.https://github.com/.extraheader",
        "AUTHORIZATION: basic eDpGQUtF",
    )
    _submodule_auth(git, top / "sub")
    return Row(top / "sub" / "docs", remote=SUB_REDUCED)


def c2_actions_checkout_v4_superproject(git, tmp: Path) -> Row:
    top = _super(git, tmp)
    git(
        top,
        "config",
        "--local",
        "http.https://github.com/.extraheader",
        "AUTHORIZATION: basic eDpGQUtF",
    )
    _submodule_auth(git, top / "sub")
    return Row(top / "docs", remote=REMOTE_REDUCED)


def c2_actions_checkout_v6_submodule(git, tmp: Path) -> Row:
    top = _super(git, tmp)
    _submodule_auth(git, top / "sub")
    module = top / ".git" / "modules" / "sub"
    for condition in (f"gitdir:{module.as_posix()}", "gitdir:/github/workspace/x"):
        git(
            top / "sub",
            "config",
            "--local",
            f"includeIf.{condition}.path",
            str(_credentials(tmp) if "workspace" not in condition else "/nowhere"),
        )
    return Row(top / "sub" / "docs", dropped="include")


def c2_gitlab_runner(git, tmp: Path) -> Row:
    """GitLab runner from 18.6.0: ``[include] path = <builds tmp>/.gitlab-runner.ext.conf``
    copied from its template; the file holds the url WITH the job token as an
    ``insteadOf`` of the url without it, which is ``origin``."""
    clone = _clone(git, tmp)
    git(clone, "remote", "set-url", "origin", "https://gitlab.example.org/grp/proj.git")
    ext = tmp / "builds.tmp" / ".gitlab-runner.ext.conf"
    ext.parent.mkdir()
    ext.write_text(
        '[url "https://gitlab-ci-token:FAKE@gitlab.example.org/"]\n'
        "\tinsteadOf = https://gitlab.example.org/\n",
        encoding="utf-8",
    )
    git(clone, "config", "--local", "include.path", str(ext))
    return Row(clone / "docs", dropped="include")


ROWS: list[Callable[..., Row]] = [
    f1_clone,
    f2_linked_work_tree,
    f2b_linked_work_tree_inside,
    f3_submodule,
    f3_nested_submodule,
    f3c_recursive_clone,
    f3d_superproject_moved,
    f3e_superproject_through_a_link,
    f4_separate_git_dir_clone,
    f4_separate_git_dir_init,
    f5_shallow_clone,
    f6_sparse_cone,
    f6_sparse_no_cone,
    f6_sparse_in_a_submodule,
    f7_partial_clone,
    f8_detached,
    f9_packed_refs,
    f9b_packed_refs_beside_a_longer_branch_name,
    f10_work_tree_through_a_link,
    f11_bare_repository_s_linked_work_tree,
    f11b_bare_repository_s_linked_work_tree_sparse,
    f12_git_a_link_to_a_directory,
    f13_absorbed_git_dir,
    c2_actions_checkout_v6,
    c2_actions_checkout_v6_sparse,
    c2_actions_checkout_v6_submodule,
    c2_actions_checkout_v4_submodule,
    c2_actions_checkout_v4_superproject,
    c2_gitlab_runner,
]


@pytest.mark.parametrize("make", ROWS, ids=[make.__name__ for make in ROWS])
def test_an_ordinary_checkout_keeps_its_repository(git, tmp_path: Path, make):
    row = make(git, tmp_path)
    found = read_work_tree(row.start)
    assert isinstance(found, WorkTree), found
    assert found.commit == git(row.start, "rev-parse", "HEAD")
    assert found.branch == row.branch
    assert found.shallow is row.shallow
    assert found.repo_path == row.repo_path
    assert _toplevel(git, row.start) / row.repo_path == row.start.resolve()
    url = found.origin_url
    assert (None if url is None else _origins.reduce_remote(url)) == row.remote
    assert found.origin_dropped == row.dropped


# --------------------- rule 15.8 in a linked work tree, under extensions.worktreeConfig


def _linked_under_the_extension(git, tmp: Path) -> tuple[Path, Path]:
    """``m`` with one commit and ``git sparse-checkout set docs`` (which writes
    ``extensions.worktreeConfig = true``), then ``git worktree add -b feat ../wt``: the
    main repository and the linked work tree, which reads."""
    _needs_git(*SPARSE)
    main = _repository(git, tmp / "m")
    git(main, "sparse-checkout", "set", "docs")
    config = (main / ".git" / "config").read_text(encoding="utf-8").lower()
    assert "worktreeconfig = true" in config
    git(main, "worktree", "add", "-q", "-b", "feat", str(tmp / "wt"))
    assert isinstance(read_work_tree(tmp / "wt" / "docs"), WorkTree)
    return main, tmp / "wt"


def test_a_linked_work_tree_takes_the_common_core_worktree_under_the_extension(
    git, tmp_path: Path
):
    """Rule 15.8: under ``extensions.worktreeConfig =
    true`` a linked work tree's configuration is the common ``config`` THEN its own
    ``config.worktree``; git applies the common ``core.worktree`` there. Made by plain
    commands -- ``sparse-checkout set``, ``worktree add``, then ``git config
    core.worktree <abs m>`` (the common config) -- git's work tree for ``wt/docs`` is
    ``m``, and ``wt/docs`` is outside it: no repository (the unfixed reader ignored the
    common value and named ``wt``, a WRONG work tree)."""
    main, wt = _linked_under_the_extension(git, tmp_path)
    git(main, "config", "core.worktree", str(main))
    assert _toplevel(git, wt / "docs") == main.resolve()
    assert read_work_tree(wt / "docs") == NoWorkTree()


def test_a_linked_work_tree_s_own_config_worktree_overrides_the_common_one(
    git, tmp_path: Path
):
    """Rule 15.8's control: the same, with the linked work tree's own
    ``config.worktree`` setting ``core.worktree`` to itself (``git config --worktree``):
    git's work tree is ``wt`` again, and so is the reader's."""
    main, wt = _linked_under_the_extension(git, tmp_path)
    git(main, "config", "core.worktree", str(main))
    git(wt, "config", "--worktree", "core.worktree", str(wt))
    assert _toplevel(git, wt / "docs") == wt.resolve()
    found = read_work_tree(wt / "docs")
    assert isinstance(found, WorkTree), found
    assert found.branch == "feat"
    assert found.repo_path == "docs"


def test_a_bare_repository_s_linked_work_tree_under_the_extension_gives_no_repository(
    git, tmp_path: Path
):
    """Rule 15.8 (the recipe git documented before 2.36): ``git clone
    --bare``, ``git worktree add``, then ``git config extensions.worktreeConfig true``:
    the common ``core.bare = true`` now applies to the linked work tree, which git
    refuses ("must be run in a work tree"): no repository (the unfixed reader read
    one). Its controls are the same row without the extension,
    ``f11_bare_repository_s_linked_work_tree``, among the ordinary checkouts, and
    ``f11b_bare_repository_s_linked_work_tree_sparse``, where ``sparse-checkout``
    moved ``core.bare``."""
    row = f11_bare_repository_s_linked_work_tree(git, tmp_path)
    git(tmp_path / "bare.git", "config", "extensions.worktreeConfig", "true")
    assert git(row.start, "rev-parse", "--show-toplevel", check=False) is None
    assert read_work_tree(row.start) == NoWorkTree()
