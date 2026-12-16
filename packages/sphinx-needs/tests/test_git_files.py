"""The files-only git reader of the draft needs.json "2a3" (``sphinx_needs._git``).

Every repository here is a real one, made in ``tmp_path`` by ``git`` (the TEST runs
``git``; the reader never does): a branch, a detached ``HEAD``, a shallow clone and a
linked work tree of it, a linked work tree, a submodule (a ``gitdir:`` file), a
``--separate-git-dir`` checkout (an absolute ``gitdir:``), packed refs, two remotes,
credentials in the remote, an unborn ``HEAD``, no repository at all, a ``config`` with an
inline comment and two ``url`` lines, an empty ``url`` that resets the list, a ``HEAD``
naming ``refs/heads/HEAD`` or ``refs/heads/``, a ``reftable`` repository, a symlinked
source directory, and ``GIT_DIR`` set. Where ``git`` itself answers the same question, the
reader's answer is held to it -- only where every git from 2.41 to 2.56 answers alike: the
reader's answer is fixed by the contract, never by the machine's git, and a git call that
fails says which git and why. Where git's answer changed between versions, it is stated
in the test's words and never asserted.

Inside an OUTER repository, an entry ``.git`` of any kind stops the walk, even where it
gives no git directory -- a ``gitdir:`` file naming nothing, a file without ``gitdir:``, a
linked work tree whose main repository moved, an empty ``.git`` directory, and a ``.git``
that is neither a directory nor a regular file (a dangling link, a link loop, a FIFO): no
repository, never the outer one. An unreadable path counts as absent, never an error
(rule 15): a ``gitdir:`` under a directory that cannot be searched, an unreadable
``refs/heads`` (mode 000: skipped on Windows and as root); but an unreadable loose ref
gives no commit, as git, though the ref is packed. A relative ``gitdir:`` that is a link loop or holds a NUL byte names no git
directory; a ``commondir`` that names no directory (a link loop, relative or absolute, a
NUL byte, relative or absolute, a missing directory, a path through a file, one under a
directory that cannot be searched) or that cannot be read names no common directory: no
repository, on every Python; so does a relative ``gitdir:`` or ``commondir`` through a
missing directory or a file followed by ``..`` (tested as joined, before any resolution).
A dangling ``commondir`` link is absent and a blank one names none: the git directory is
the common one. A loose ref is looked up by its name as written, so ``HEAD``
naming ``refs/heads/main/`` or ``refs/heads/main/.`` gives no commit. A branch name that
is not UTF-8 is no branch, and a ``repo_path`` that is not UTF-8 is none. A ``HEAD`` that
is a symbolic link gives no repository, on every platform. And the differences from git
(2.50.1) that rule 18 lists as the same in both tools are pinned one per row, so that
another reader ported from the words has the answers: a symref chain under
``refs/heads``, an empty or invalid ``.git`` directory,
one whose ``HEAD`` is not a ref, a directory or unreadable (or the directory itself
unreadable), a ``commondir`` naming no directory, a ``.git`` directory with a ``HEAD`` and
no ``objects/``, or no ``refs/``, ``core.bare = true`` in a work tree, a source directory
inside a ``.git`` directory, one inside a bare repository nested in a work tree, an
unreadable ``config`` or a common directory that itself cannot be searched, an unreadable
``refs/heads`` whose ref is packed.
"""

from __future__ import annotations

import ast
import contextlib
import functools
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from sphinx_needs import _git
from sphinx_needs._git import NoWorkTree, WorkTree, read_work_tree
from ub_needs_exchange import _origins

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

REMOTE = "https://github.com/example-org/example-firmware.git"


def _env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="probe",
        GIT_AUTHOR_EMAIL="probe@example.org",
        GIT_COMMITTER_NAME="probe",
        GIT_COMMITTER_EMAIL="probe@example.org",
        LC_ALL="C",
    )
    return env


@functools.cache
def _git_version() -> str:
    """What the machine's ``git --version`` prints (the ``git`` on ``PATH``)."""
    completed = subprocess.run(
        ["git", "--version"], capture_output=True, text=True, check=False
    )
    return (completed.stdout or completed.stderr).strip()


@pytest.fixture
def git(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()

    def run(cwd: Path, *args: str, check: bool = True) -> str | None:
        """``git``'s output; with ``check=False``, ``None`` where it exits non-zero.
        With ``check=True`` a non-zero exit fails the test with git's version and its
        ``stderr``: git is a control here, and git's answers change between versions
        (rule 18), so the message must say which git answered and why."""
        completed = subprocess.run(
            [
                "git",
                "-c",
                "init.defaultBranch=main",
                "-c",
                "protocol.file.allow=always",
                *args,
            ],
            cwd=cwd,
            env=_env(home),
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode == 0:
            return completed.stdout.strip()
        if check:
            raise AssertionError(
                f"git {' '.join(args)!r} in {str(cwd)!r} exited "
                f"{completed.returncode} on {_git_version()!r}: "
                f"{completed.stderr.strip()!r}"
            )
        return None

    return run


def _repository(git, root: Path, *, remote: str | None = REMOTE) -> Path:
    """A repository at ``root`` with one commit, a ``docs`` directory and ``remote``."""
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "index.rst").write_text("x\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "one")
    if remote is not None:
        git(root, "remote", "add", "origin", remote)
    return root


def _read(directory: Path) -> WorkTree:
    found = read_work_tree(directory)
    assert isinstance(found, WorkTree), found
    return found


def _remote(found: WorkTree) -> dict[str, str] | None:
    assert found.config is not None
    url = _origins.config_remote_url(found.config)
    return None if url is None else _origins.reduce_remote(url)


def test_a_failing_git_call_says_which_git_and_why(git, tmp_path: Path):
    """The ``git`` fixture's own contract: a call that exits non-zero fails with git's
    version and its ``stderr`` (every git refuses to verify a revision that is not
    there), and with ``check=False`` answers ``None``."""
    root = _repository(git, tmp_path / "repo")
    with pytest.raises(
        AssertionError, match=r"exited 128 on 'git version .*Needed a single revision"
    ):
        git(root, "rev-parse", "--verify", "no-such-revision")
    assert git(root, "rev-parse", "--verify", "no-such-revision", check=False) is None


def test_a_branch(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    found = _read(root / "docs")
    assert found.commit == git(root, "rev-parse", "HEAD")
    assert found.branch == "main" == git(root, "symbolic-ref", "--short", "HEAD")
    assert found.shallow is False
    assert found.repo_path == "docs"
    assert _read(root).repo_path == "."
    assert _remote(found) == {
        "host": "github.com",
        "path": "example-org/example-firmware",
    }


def test_a_detached_head_has_no_branch(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    git(root, "checkout", "-q", "--detach")
    found = _read(root / "docs")
    assert found.branch is None
    assert found.commit == git(root, "rev-parse", "HEAD")


def test_a_shallow_clone_and_its_linked_work_tree_say_so(git, tmp_path: Path):
    origin = _repository(git, tmp_path / "origin")
    (origin / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "two")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--depth", "1", origin.as_uri(), str(clone))
    assert git(clone, "rev-parse", "--is-shallow-repository") == "true"
    found = _read(clone / "docs")
    assert found.shallow is True
    assert found.commit == git(clone, "rev-parse", "HEAD")
    linked = tmp_path / "linked"
    git(clone, "worktree", "add", "-q", "-b", "side", str(linked))
    found = _read(linked / "docs")
    assert found.shallow is True
    assert found.branch == "side"


def test_a_linked_work_tree_reads_its_own_head_and_the_common_config(
    git, tmp_path: Path
):
    root = _repository(git, tmp_path / "repo")
    linked = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "-b", "feature", str(linked))
    (linked / "docs" / "new.rst").write_text("z\n", encoding="utf-8")
    git(linked, "add", ".")
    git(linked, "commit", "-q", "-m", "feature")
    found = _read(linked / "docs")
    assert (linked / ".git").is_file()
    assert found.branch == "feature"
    assert found.commit == git(linked, "rev-parse", "HEAD")
    assert found.commit != git(root, "rev-parse", "HEAD")
    assert found.repo_path == "docs"
    assert _remote(found) == {
        "host": "github.com",
        "path": "example-org/example-firmware",
    }


def test_a_submodule_is_its_own_work_tree(git, tmp_path: Path):
    sub = _repository(
        git, tmp_path / "sub", remote="git@gitlab.example.com:group/sub.git"
    )
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "modules/sub")
    inside = top / "modules" / "sub"
    assert (inside / ".git").is_file()
    found = _read(inside / "docs")
    assert found.commit == git(inside, "rev-parse", "HEAD")
    assert found.repo_path == "docs"
    # a submodule's config names the url it was cloned from: a file URL, no remote
    assert _remote(found) is None


def test_an_absolute_gitdir(git, tmp_path: Path):
    origin = _repository(git, tmp_path / "origin")
    checkout = tmp_path / "checkout"
    git(
        tmp_path,
        "clone",
        "-q",
        "--separate-git-dir",
        str(tmp_path / "elsewhere.git"),
        origin.as_uri(),
        str(checkout),
    )
    text = (checkout / ".git").read_text(encoding="utf-8")
    assert text.startswith("gitdir: /") or text[8:10].endswith(":")
    found = _read(checkout / "docs")
    assert found.commit == git(checkout, "rev-parse", "HEAD")
    assert found.branch == "main"


def test_packed_refs(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    git(root, "pack-refs", "--all")
    assert not (root / ".git" / "refs" / "heads" / "main").exists()
    found = _read(root / "docs")
    assert found.commit == git(root, "rev-parse", "HEAD")
    assert found.branch == "main"


def test_two_remotes_and_credentials(git, tmp_path: Path):
    root = _repository(
        git,
        tmp_path / "repo",
        remote="https://probeuser:S3CRET@github.com:8443/example-org/example-top.git",
    )
    git(root, "remote", "add", "upstream", "https://gitlab.example.com/other/up.git")
    found = _read(root / "docs")
    assert _remote(found) == {"host": "github.com", "path": "example-org/example-top"}


def test_an_unborn_head_and_no_repository(git, tmp_path: Path):
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    git(unborn, "init", "-q")
    assert read_work_tree(unborn) == NoWorkTree()
    plain = tmp_path / "plain" / "docs"
    plain.mkdir(parents=True)
    assert read_work_tree(plain) == NoWorkTree()


def test_a_config_with_an_inline_comment_and_two_urls(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo", remote=None)
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(
            '[remote "origin"]\n'
            f"\turl = {REMOTE} ; the first\n"
            "\turl = https://gitlab.example.com/other/second.git\n"
        )
    found = _read(root / "docs")
    assert _origins.config_remote_url(found.config or b"") == REMOTE
    assert git(root, "remote", "get-url", "origin") == REMOTE


def test_an_empty_url_resets_the_list(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo", remote=None)
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(
            '[remote "origin"]\n'
            "\turl = https://gitlab.example.com/other/second.git\n"
            "\turl =\n"
            f"\turl = {REMOTE}\n"
        )
    found = _read(root / "docs")
    assert _origins.config_remote_url(found.config or b"") == REMOTE


@pytest.mark.parametrize("head", ["ref: refs/heads/HEAD", "ref: refs/heads/"])
def test_a_head_naming_no_branch_name_has_no_branch(git, tmp_path: Path, head: str):
    """``refs/heads/HEAD`` (a loose ref) and ``refs/heads/`` (a packed one) both resolve
    to a commit and give no branch (rule 15)."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    if head.endswith("HEAD"):
        (root / ".git" / "refs" / "heads" / "HEAD").write_text(
            sha + "\n", encoding="utf-8"
        )
    else:
        with (root / ".git" / "packed-refs").open("a", encoding="utf-8") as packed:
            packed.write(f"{sha} refs/heads/\n")
    (root / ".git" / "HEAD").write_text(head + "\n", encoding="utf-8")
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch is None


def test_a_reftable_repository_says_why_it_has_no_commit(tmp_path: Path):
    """No loose and no packed ref: no commit, and the reason (rule 18)."""
    root = tmp_path / "repo"
    (root / ".git" / "reftable").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/.invalid\n", encoding="utf-8")
    found = read_work_tree(root)
    assert isinstance(found, NoWorkTree)
    assert found.reason is not None and "reftable" in found.reason


def test_a_symlinked_source_directory_is_resolved(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    link = tmp_path / "link"
    try:
        link.symlink_to(root / "docs", target_is_directory=True)
    except OSError:
        pytest.skip("no symlinks here")
    found = _read(link)
    assert found.repo_path == "docs"
    assert found.commit == git(root, "rev-parse", "HEAD")


def test_the_environment_is_ignored(git, tmp_path: Path, monkeypatch):
    root = _repository(git, tmp_path / "repo")
    other = _repository(git, tmp_path / "other")
    (other / "docs" / "more.rst").write_text("w\n", encoding="utf-8")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "more")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    monkeypatch.setenv("GIT_COMMON_DIR", str(other / ".git"))
    assert _read(root / "docs").commit != _read(other / "docs").commit


#: The modules ``_git.py`` may import, each with the names it may import from them
#: (``None``: only ``import <module>``, unaliased).
ALLOWED_IMPORTS: dict[str, frozenset[str] | None] = {
    "__future__": frozenset({"annotations"}),
    "os": None,
    "dataclasses": frozenset({"dataclass"}),
    "pathlib": frozenset({"Path"}),
}

#: The ``os`` names ``_git.py`` uses, by attribute (``os.<name>``, ``os.path.<name>``),
#: each a whole attribute chain.
ALLOWED_OS = frozenset(
    {
        "os.PathLike",
        "os.curdir",
        "os.fsdecode",
        "os.path.exists",
        "os.path.isdir",
        "os.path.isfile",
        "os.path.islink",
        "os.path.join",
        "os.path.lexists",
        "os.path.relpath",
    }
)


def _dotted(node: ast.expr) -> str | None:
    """``a.b.c`` for an attribute chain rooted at a name, else ``None``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (base := _dotted(node.value)) is not None:
        return f"{base}.{node.attr}"
    return None


def test_the_reader_runs_no_process():
    """S3, by a static allow-list over ``_git.py``'s source: it imports only the modules
    of :data:`ALLOWED_IMPORTS` (``from <module> import`` only the names listed there, no
    alias), and of ``os`` it uses only the names of :data:`ALLOWED_OS`, each as a WHOLE
    attribute chain (``os.path.relpath``; only the longest chain is looked at, so a bare
    ``os.path`` bound to a name is refused) -- ``from os import`` is refused, and so is
    ``os`` used other than as the root of such a chain (``getattr(os, ...)``). Anything
    else is red, whether or not it could start a process; and every name of
    :data:`ALLOWED_OS` is used, so the list is the module's. What it cannot see: a process
    started through a module the allow-list admits, and code built at run time
    (``__import__``, ``eval``), neither of which ``_git.py`` names."""
    tree = ast.parse(Path(_git.__file__).read_text(encoding="utf-8"))
    refused: list[str] = []
    used: set[str] = set()
    os_roots: set[int] = set()
    inner = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS or alias.asname is not None:
                    refused.append(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            names = ALLOWED_IMPORTS.get(node.module or "")
            for alias in node.names:
                if names is None or alias.name not in names or alias.asname:
                    refused.append(f"from {node.module} import {alias.name}")
        elif isinstance(node, ast.Attribute) and id(node) not in inner:
            dotted = _dotted(node)
            if dotted is None or not dotted.startswith("os."):
                continue
            if dotted in ALLOWED_OS:
                used.add(dotted)
            else:
                refused.append(dotted)
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            os_roots.add(id(root))
    refused += [
        f"os used as {type(node).__name__}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id == "os" and id(node) not in os_roots
    ]
    assert refused == []
    assert used == ALLOWED_OS


# ----------------------------------------------------------------- a .git that names nothing


@pytest.fixture
def outer(git, tmp_path: Path) -> Path:
    """An OUTER repository, whose remote reduces: a reader that walks past an inner
    ``.git`` would report it."""
    return _repository(
        git, tmp_path / "outer", remote="https://github.com/example-org/OUTER.git"
    )


def _inner(outer: Path, dot_git: str | None) -> Path:
    """``outer/wt/docs``, with ``outer/wt/.git`` a FILE holding ``dot_git``."""
    docs = outer / "wt" / "docs"
    docs.mkdir(parents=True)
    if dot_git is not None:
        (outer / "wt" / ".git").write_text(dot_git, encoding="utf-8")
    return docs


@pytest.mark.parametrize(
    "dot_git",
    [
        pytest.param("gitdir: /nonexistent/x/.git\n", id="gitdir-naming-nothing"),
        pytest.param("not a gitdir line\n", id="no-gitdir"),
    ],
)
def test_a_git_file_that_gives_no_git_directory_stops_the_walk(
    git, outer: Path, dot_git: str
):
    """Rule 15: the first directory holding ``.git`` is the work tree; a ``.git`` file
    that names no git directory gives no commit, so no repository -- never the outer
    repository's. git refuses the directory too."""
    docs = _inner(outer, dot_git)
    assert read_work_tree(docs) == NoWorkTree()
    assert git(docs, "rev-parse", "HEAD", check=False) is None


def test_a_linked_work_tree_whose_main_repository_moved_stops_the_walk(
    git, outer: Path, tmp_path: Path
):
    main = _repository(git, tmp_path / "main")
    wt = outer / "wt"
    git(main, "worktree", "add", "-q", "-b", "side", str(wt))
    assert isinstance(read_work_tree(wt / "docs"), WorkTree)
    main.rename(tmp_path / "moved")
    assert read_work_tree(wt / "docs") == NoWorkTree()
    assert git(wt / "docs", "rev-parse", "HEAD", check=False) is None


def _toplevel(git, directory: Path) -> Path:
    """The work tree git finds for ``directory``, as a resolved path: git prints it with
    ``/`` on every platform, so it is compared as a path, never as text."""
    printed = git(directory, "rev-parse", "--show-toplevel")
    assert printed is not None
    return Path(printed).resolve()


def _dangling(dot_git: Path) -> None:
    dot_git.symlink_to(dot_git.parent / "nothing-here")


def _loop(dot_git: Path) -> None:
    dot_git.symlink_to(dot_git.name)


def _fifo(dot_git: Path) -> None:
    os.mkfifo(dot_git)


@pytest.mark.parametrize(
    "make", [_dangling, _loop, _fifo], ids=["dangling-link", "link-loop", "fifo"]
)
def test_a_git_that_is_neither_a_directory_nor_a_file_stops_the_walk(outer: Path, make):
    """Rule 15: the walk stops at the first directory holding an entry ``.git`` of any
    kind. One that is neither a directory nor a regular file, symbolic links followed --
    a dangling link, a link loop, a FIFO -- names no git directory: no repository, never
    the outer one's: unusual input gives no repository, on every platform and whatever
    git the machine has, so git is not asked here.

    What git does, observed and never asserted (rule 18): it walks past a dangling link,
    to the outer repository (``stat`` fails with ``ENOENT``: no ``.git`` there); it
    walked past a link loop and a FIFO too before 2.54.0 (measured on 2.41.0 and 2.50.1)
    and refuses both from 2.54.0 (git 1dd27bfbfd, "setup: improve error diagnosis for
    invalid .git files": ``error reading``, ``not a regular file``; CI's 2.56.1)."""
    docs = _inner(outer, None)
    try:
        make(outer / "wt" / ".git")
    except (OSError, AttributeError, NotImplementedError):
        pytest.skip("no symbolic links or FIFOs here")
    assert read_work_tree(docs) == NoWorkTree()


# ----------------------------------------------------- an unreadable path counts as absent


@contextlib.contextmanager
def _unreadable(path: Path) -> Iterator[None]:
    """``path`` at mode 000 for the block, its mode restored after (so that ``tmp_path``
    can be removed). Mode 000 binds neither Windows nor root: skipped there."""
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("mode 000 does not bind here")
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def test_a_gitdir_under_an_unreadable_directory_gives_no_repository(
    git, outer: Path, tmp_path: Path
):
    """Rule 15: an unreadable path counts as absent, never an error. A ``.git`` file
    whose ``gitdir:`` lies under a directory that cannot be searched names no git
    directory: the walk stops there, no repository, never the outer one's; git refuses
    the directory too."""
    locked = tmp_path / "locked"
    _repository(git, locked / "x")
    docs = _inner(outer, f"gitdir: {locked / 'x' / '.git'}\n")
    with _unreadable(locked):
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


def test_an_unreadable_refs_directory_gives_no_commit(git, tmp_path: Path):
    """Rule 15: an unreadable path counts as absent, never an error. With
    ``refs/heads`` unreadable, ``HEAD``'s ``ref: refs/heads/main`` resolves to no commit
    (no loose ref, no packed one): no repository. git finds the work tree and no
    commit."""
    root = _repository(git, tmp_path / "repo")
    assert not (root / ".git" / "packed-refs").exists()
    with _unreadable(root / ".git" / "refs" / "heads"):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("head", ["sha", "ref"])
def test_a_common_directory_that_cannot_be_searched(git, tmp_path: Path, head: str):
    """Rule 15: an unreadable path counts as absent, never an error. A work tree whose
    git directory is readable and whose ``commondir`` names a directory under one that
    cannot be searched names no common directory, so no repository, whatever ``HEAD``
    holds (a sha, or ``ref: refs/heads/main``); git refuses the repository too."""
    main = _repository(git, tmp_path / "main")
    sha = git(main, "rev-parse", "HEAD")
    shutil.copytree(main / ".git", tmp_path / "locked" / "common")
    git_dir = tmp_path / "gitdir"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text(
        (sha if head == "sha" else "ref: refs/heads/main") + "\n", encoding="utf-8"
    )
    (git_dir / "commondir").write_text("../locked/common\n", encoding="utf-8")
    docs = _inner(tmp_path, f"gitdir: {git_dir}\n")
    assert _read(docs).commit == sha
    with _unreadable(tmp_path / "locked"):
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize("head", ["sha", "ref"])
def test_a_common_directory_that_itself_cannot_be_searched(
    git, tmp_path: Path, head: str
):
    """Rule 18: a ``commondir`` naming a directory that is there but cannot itself be
    searched (its parent can) names a directory, so it is the common directory, and
    nothing in it is there (rule 15): with a ``HEAD`` that is a sha, a repository with
    no ``shallow`` and no ``config``; with ``ref: refs/heads/main``, no ref is found, so
    no commit and no repository (and no ``reftable`` either). git refuses both."""
    main = _repository(git, tmp_path / "main")
    sha = git(main, "rev-parse", "HEAD")
    shutil.copytree(main / ".git", tmp_path / "common")
    git_dir = tmp_path / "gitdir"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text(
        (sha if head == "sha" else "ref: refs/heads/main") + "\n", encoding="utf-8"
    )
    (git_dir / "commondir").write_text("../common\n", encoding="utf-8")
    docs = _inner(tmp_path, f"gitdir: {git_dir}\n")
    assert _read(docs).commit == sha
    with _unreadable(tmp_path / "common"):
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        found = read_work_tree(docs)
    if head == "sha":
        assert found == WorkTree(
            commit=sha, branch=None, shallow=False, repo_path="docs", config=None
        )
    else:
        assert found == NoWorkTree()


def _gitdir_link_loop(dot_git: Path, other: Path) -> None:
    (dot_git.parent / "loop").symlink_to("loop")
    dot_git.write_text("gitdir: loop\n", encoding="utf-8")


def _gitdir_nul(dot_git: Path, other: Path) -> None:
    dot_git.write_bytes(b"gitdir: x\0y\n")


def _commondir_nul(dot_git: Path, other: Path) -> None:
    shutil.copytree(other / ".git", dot_git)
    (dot_git / "commondir").write_bytes(b"../x\0y\n")


@pytest.mark.parametrize(
    ("make", "git_walks_on"),
    [
        pytest.param(_gitdir_link_loop, False, id="gitdir-link-loop"),
        pytest.param(_gitdir_nul, False, id="gitdir-nul"),
        pytest.param(_commondir_nul, True, id="commondir-nul"),
    ],
)
def test_a_git_path_that_cannot_be_resolved_gives_no_repository(
    git, outer: Path, tmp_path: Path, make, git_walks_on: bool
):
    """Rule 15: a path that cannot be resolved counts as absent, never an error. A
    relative ``gitdir:`` naming a symbolic link to itself, or holding a NUL byte, names
    no git directory (git refuses the directory); a ``commondir`` holding a NUL byte
    names no common directory, so the ``.git`` directory is unusable (rule 18: git takes
    it for no git directory and walks on, to the outer repository). Either way the walk
    stops there: no repository, never the outer one's."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    try:
        make(outer / "wt" / ".git", other)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here")
    if git_walks_on:
        assert _toplevel(git, docs) == outer.resolve()
    else:
        assert git(docs, "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(docs) == NoWorkTree()


def _commondir_link_loop(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "cl").symlink_to("cl")
    (dot_git / "commondir").write_text("cl\n", encoding="utf-8")


def _commondir_absolute_link_loop(dot_git: Path, tmp_path: Path) -> None:
    (tmp_path / "cl").symlink_to(tmp_path / "cl")
    (dot_git / "commondir").write_text(f"{tmp_path / 'cl'}\n", encoding="utf-8")


def _commondir_absolute_nul(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "commondir").write_bytes(os.fsencode(tmp_path / "x") + b"\0y\n")


def _commondir_missing(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "commondir").write_text("../missing\n", encoding="utf-8")


def _commondir_through_a_file(dot_git: Path, tmp_path: Path) -> None:
    (dot_git / "commondir").write_text("HEAD/x\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("make", "git_walks_on"),
    [
        pytest.param(_commondir_link_loop, False, id="commondir-link-loop"),
        pytest.param(
            _commondir_absolute_link_loop, False, id="commondir-absolute-link-loop"
        ),
        pytest.param(_commondir_absolute_nul, True, id="commondir-absolute-nul"),
        pytest.param(_commondir_missing, True, id="commondir-missing"),
        pytest.param(_commondir_through_a_file, False, id="commondir-through-a-file"),
        pytest.param(None, False, id="commondir-file-unreadable"),
    ],
)
def test_a_commondir_naming_no_directory_gives_no_repository(
    git, outer: Path, tmp_path: Path, make, git_walks_on: bool
):
    """Rule 15: a ``commondir`` that does not name a directory (it cannot be resolved,
    it is missing, it passes through a file) or that cannot be read names no common
    directory, so no repository -- the same answer on every Python, whether the path is
    relative or absolute. Each is a copy of a real repository's git directory inside
    OUTER; rule 18: git refuses the repository (a link loop, a path through a file, an
    unreadable ``commondir``) or walks on to OUTER (a missing directory, an absolute
    path holding a NUL byte)."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    assert _read(docs).commit == git(other, "rev-parse", "HEAD")
    if make is None:
        (dot_git / "commondir").write_text(".\n", encoding="utf-8")
        assert _read(docs).commit == git(other, "rev-parse", "HEAD")
        unreadable = _unreadable(dot_git / "commondir")
    else:
        try:
            make(dot_git, tmp_path)
        except (OSError, NotImplementedError):
            pytest.skip("no symbolic links here")
        unreadable = contextlib.nullcontext()
    with unreadable:
        if git_walks_on:
            assert _toplevel(git, docs) == outer.resolve()
        else:
            assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows resolves '..' lexically before the file system, so there a path "
    "through a missing directory or a file followed by '..' names the directory after it",
)
@pytest.mark.parametrize("x", ["missing", "file"])
@pytest.mark.parametrize("kind", ["gitdir", "commondir"])
def test_a_git_path_through_no_directory_then_up_gives_no_repository(
    git, outer: Path, tmp_path: Path, kind: str, x: str
):
    """Rule 15: a relative ``gitdir:`` or ``commondir`` must name a directory as
    joined, before any resolution: through ``x`` followed by ``..`` (``gitdir:
    ./x/../../../other/.git``, ``commondir`` ``./x/..``), with ``x`` missing or a
    regular file, it names no git directory / no common directory: no repository,
    never the outer one's. Each starts from a control: with ``x`` a directory, the same
    text gives OTHER's commit, to the reader and to git. git refuses the repository
    (``not a git repository``, ``Invalid path``), except a ``commondir`` through a
    file, which it reads (rule 18)."""
    other = _repository(git, tmp_path / "other")
    sha = git(other, "rev-parse", "HEAD")
    if kind == "gitdir":
        docs = _inner(outer, "gitdir: ./x/../../../other/.git\n")
        through = outer / "wt" / "x"
    else:
        docs = _inner(outer, None)
        shutil.copytree(other / ".git", outer / "wt" / ".git")
        (outer / "wt" / ".git" / "commondir").write_text("./x/..\n", encoding="utf-8")
        through = outer / "wt" / ".git" / "x"
    through.mkdir()
    assert git(docs, "rev-parse", "HEAD") == sha
    assert _read(docs).commit == sha
    through.rmdir()
    if x == "file":
        through.write_text("", encoding="utf-8")
    if kind == "commondir" and x == "file":
        assert git(docs, "rev-parse", "HEAD") == sha
    else:
        assert git(docs, "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize(
    "commondir",
    [
        pytest.param(
            None,
            id="dangling-link",
            marks=pytest.mark.skipif(
                sys.platform == "win32",
                reason="a symbolic link needs a privilege there",
            ),
        ),
        pytest.param("\n", id="blank"),
    ],
)
def test_a_commondir_that_is_absent_or_blank_names_the_git_directory(
    git, outer: Path, tmp_path: Path, commondir: str | None
):
    """Rule 15: the common directory is the one ``commondir`` names when that file is
    present and not blank, else the git directory. A ``commondir`` that is a dangling
    symbolic link is absent, and a blank one names none: either way the git directory
    is the common one, its commit and its ``config``'s remote. git reads the blank one
    the same; it refuses the dangling link (``failed to read .../commondir``, rule
    18)."""
    other = _repository(git, tmp_path / "other")
    sha = git(other, "rev-parse", "HEAD")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    if commondir is None:
        (dot_git / "commondir").symlink_to(dot_git / "nothing-here")
        assert git(docs, "rev-parse", "HEAD", check=False) is None
    else:
        (dot_git / "commondir").write_text(commondir, encoding="utf-8")
        assert git(docs, "rev-parse", "HEAD") == sha
    found = _read(docs)
    assert found.commit == sha
    assert _remote(found) == {
        "host": "github.com",
        "path": "example-org/example-firmware",
    }


@pytest.mark.parametrize(
    "ref",
    [
        pytest.param("refs/heads/main/", id="trailing-slash"),
        pytest.param(
            "refs/heads/main/.",
            id="trailing-dot",
            marks=pytest.mark.skipif(
                sys.platform == "win32",
                reason="Windows drops a trailing '.' component before the file system "
                "sees the path, so there it names the loose ref 'main', for every reader "
                "that looks the name up as written",
            ),
        ),
    ],
)
def test_a_loose_ref_is_looked_up_by_its_name_as_written(git, tmp_path: Path, ref: str):
    """Rule 15: ``ref: <ref>`` is resolved as a file by its name as written, never
    through a path normalisation that drops a trailing ``/`` or ``/.``: ``HEAD`` naming
    ``refs/heads/main/`` or ``refs/heads/main/.`` names no file (``main`` is a file, not
    a directory), and no line of ``packed-refs`` either, though ``main`` is both loose
    and packed: no commit, so no repository. git finds no commit either."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    (root / ".git" / "refs" / "heads" / "main").write_text(sha + "\n", encoding="utf-8")
    assert _read(root / "docs").commit == sha
    (root / ".git" / "HEAD").write_text(f"ref: {ref}\n", encoding="utf-8")
    assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(root / "docs") == NoWorkTree()


def test_an_unreadable_loose_ref_gives_no_commit_though_it_is_packed(
    git, tmp_path: Path
):
    """Rule 15: a file whose bytes cannot be read is no such file, except a loose ref
    that cannot be read, which gives no commit, as git: ``refs/heads/main`` at mode 000
    holding the same sha as its line in ``packed-refs`` gives no commit, never the
    packed one, so no repository."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    loose = root / ".git" / "refs" / "heads" / "main"
    assert not loose.exists()
    loose.write_text(sha + "\n", encoding="utf-8")
    assert _read(root / "docs").commit == sha
    with _unreadable(loose):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_ref_name_that_is_not_utf8_gives_no_branch(git, tmp_path: Path):
    """Rule 15: a branch whose name is not UTF-8 is no branch (rule 16 refuses such a
    url): ``HEAD`` naming ``refs/heads/a<FF>b``, packed (a file system may refuse the
    name as a file), gives its commit, as git does, and no branch."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    with (root / ".git" / "packed-refs").open("ab") as packed:
        packed.write(sha.encode("ascii") + b" refs/heads/a\xffb\n")
    (root / ".git" / "HEAD").write_bytes(b"ref: refs/heads/a\xffb\n")
    assert git(root, "rev-parse", "HEAD") == sha
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch is None


def test_a_source_directory_whose_path_is_not_utf8_has_no_repo_path(
    git, tmp_path: Path
):
    """Rule 15: a ``repo_path`` whose bytes are not UTF-8 is not written (a JSON string
    cannot hold the raw bytes, and a strict reader refuses a lone surrogate escape): a
    source directory ``docs/a<FF>b``, made from bytes, is in the repository, which git
    finds too, with its commit and no ``repo_path``. Only a file system that takes such a
    name can make it: Windows names are UTF-16, and APFS refuses the name (``EILSEQ``),
    so this runs on Linux; the reader's code path is pinned everywhere by
    :func:`test_a_repo_path_that_is_not_utf8_is_not_kept`."""
    if sys.platform == "win32":
        pytest.skip("Windows file names are UTF-16: no name that is not UTF-8")
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    raw = os.fsencode(root / "docs") + b"/a\xffb"
    try:
        os.mkdir(raw)
    except OSError:
        pytest.skip("this file system refuses a name that is not UTF-8 (APFS: EILSEQ)")
    directory = Path(os.fsdecode(raw))
    assert git(directory, "rev-parse", "HEAD") == sha
    found = _read(directory)
    assert found.commit == sha
    assert found.branch == "main"
    assert found.repo_path is None


def test_a_repo_path_that_is_not_utf8_is_not_kept(git, tmp_path: Path):
    """Rule 15, the code path of the test above on every platform: the source directory
    given as a string holding the surrogate escape of a byte that is not UTF-8
    (``docs/a\\udcffb``, which is not created: a missing source directory is walked up
    from as any other) is in the repository, with its commit and no ``repo_path``."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    found = _read(Path(str(root / "docs") + os.sep + "a\udcffb"))
    assert found.commit == sha
    assert found.repo_path is None
    assert _read(root / "docs").repo_path == "docs"


# ------------------------------------------- rule 18: the differences from git, one per row


def test_a_head_that_is_a_symlink_gives_no_repository(git, tmp_path: Path, monkeypatch):
    """Rule 18: a ``HEAD`` that is a symbolic link gives no repository, on every
    platform, whatever it points to (git reads it as the branch it names). The reader
    decides by ``os.path.islink`` on ``HEAD`` before reading it, so this test stands
    a regular ``HEAD`` in for a link through that one call: it runs where no symbolic
    link can be created. The links themselves are
    :func:`test_a_head_that_is_a_real_symlink_gives_no_repository`."""
    root = _repository(git, tmp_path / "repo")
    assert isinstance(read_work_tree(root / "docs"), WorkTree)
    islink = os.path.islink
    monkeypatch.setattr(
        _git.os.path, "islink", lambda path: Path(path).name == "HEAD" or islink(path)
    )
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize(
    "target",
    [
        pytest.param(lambda head: "refs/heads/main", id="relative-with-slashes"),
        pytest.param(
            lambda head: os.path.join("refs", "heads", "main"), id="relative-native"
        ),
        pytest.param(
            lambda head: str(head.parent / "refs" / "heads" / "main"), id="absolute"
        ),
    ],
)
def test_a_head_that_is_a_real_symlink_gives_no_repository(git, tmp_path: Path, target):
    """Rule 18: a ``HEAD`` that is a symbolic link to the branch's loose ref gives no
    repository, whichever way the link is spelt -- with ``/`` (which Windows does not
    follow in a link's target: there the link dangles), in the platform's form, or
    absolute. Skipped only where the link cannot be created. The failure message says
    what the reader saw."""
    root = _repository(git, tmp_path / "repo")
    head = root / ".git" / "HEAD"
    head.unlink()
    try:
        head.symlink_to(target(head))
    except OSError:
        pytest.skip("no symbolic links here")
    found = read_work_tree(root / "docs")
    seen = (
        f"HEAD -> {os.readlink(head)!r}, a file to the OS: {os.path.isfile(head)}; "
        f"the reader: {found!r}"
    )
    assert found == NoWorkTree(), seen


def test_a_symref_chain_under_refs_heads_gives_no_repository(git, tmp_path: Path):
    """Rule 18: ``HEAD`` -> ``refs/heads/a`` -> ``ref: refs/heads/main``: git follows the
    chain; this reader resolves one ref, which holds no sha: no repository."""
    root = _repository(git, tmp_path / "repo")
    (root / ".git" / "refs" / "heads" / "a").write_text(
        "ref: refs/heads/main\n", encoding="utf-8"
    )
    (root / ".git" / "HEAD").write_text("ref: refs/heads/a\n", encoding="utf-8")
    assert git(root, "rev-parse", "HEAD") is not None
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize(
    "files", [{}, {"config": "[core]\n"}], ids=["empty", "no-head"]
)
def test_an_empty_or_invalid_git_directory_stops_the_walk(
    git, outer: Path, files: dict[str, str]
):
    """Rule 18: git walks past a ``.git`` directory it cannot use, to the outer
    repository; this reader stops at it (rule 15): no repository."""
    docs = _inner(outer, None)
    (outer / "wt" / ".git").mkdir()
    for name, text in files.items():
        (outer / "wt" / ".git" / name).write_text(text, encoding="utf-8")
    assert _toplevel(git, docs) == outer.resolve()
    assert read_work_tree(docs) == NoWorkTree()


def test_a_git_directory_with_a_head_and_no_objects_is_a_repository(git, outer: Path):
    """Rule 18: git takes a ``.git`` directory with no ``objects/`` for no git
    directory and walks on, to the outer repository; this reader reads it as rule 15
    says: its ``HEAD``'s commit and its ``config``'s remote."""
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    (dot_git / "refs" / "heads").mkdir(parents=True)
    (dot_git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (dot_git / "refs" / "heads" / "main").write_text("c" * 40 + "\n", encoding="utf-8")
    (dot_git / "config").write_text(
        '[remote "origin"]\n\turl = https://github.com/example-org/INNER.git\n',
        encoding="utf-8",
    )
    assert _toplevel(git, docs) == outer.resolve()
    found = _read(docs)
    assert found.commit == "c" * 40
    assert found.repo_path == "docs"
    assert _remote(found) == {"host": "github.com", "path": "example-org/INNER"}


@pytest.mark.parametrize("inside", [".git", ".git/docs"])
def test_a_source_directory_inside_a_git_directory_is_in_its_repository(
    git, outer: Path, inside: str
):
    """Rule 18: git gives the commit of a directory inside ``<repo>/.git`` but refuses
    ``--show-toplevel``; this reader walks up to ``<repo>`` and gives the repository,
    with the ``repo_path`` the directory has there."""
    directory = outer / inside
    directory.mkdir(exist_ok=True)
    assert git(directory, "rev-parse", "--show-toplevel", check=False) is None
    found = _read(directory)
    assert found.commit == git(directory, "rev-parse", "HEAD")
    assert found.commit == git(outer, "rev-parse", "HEAD")
    assert found.repo_path == inside


def test_a_git_directory_with_no_refs_is_a_repository(git, outer: Path):
    """Rule 18: git takes a ``.git`` directory with no ``refs/`` for no git directory
    and walks on, to the outer repository; this reader reads it as rule 15 says: its
    ``HEAD``'s commit (a sha) and its ``config``'s remote."""
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    (dot_git / "objects").mkdir(parents=True)
    (dot_git / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    (dot_git / "config").write_text(
        '[remote "origin"]\n\turl = https://github.com/example-org/INNER.git\n',
        encoding="utf-8",
    )
    assert _toplevel(git, docs) == outer.resolve()
    found = _read(docs)
    assert found.commit == "c" * 40
    assert found.repo_path == "docs"
    assert _remote(found) == {"host": "github.com", "path": "example-org/INNER"}


def _head_not_a_ref(dot_git: Path) -> None:
    (dot_git / "HEAD").write_text("not a head\n", encoding="utf-8")


def _head_a_directory(dot_git: Path) -> None:
    (dot_git / "HEAD").unlink()
    (dot_git / "HEAD").mkdir()


@pytest.mark.parametrize(
    ("make", "locked"),
    [
        pytest.param(_head_not_a_ref, None, id="head-not-a-ref"),
        pytest.param(_head_a_directory, None, id="head-a-directory"),
        pytest.param(None, "HEAD", id="head-unreadable"),
        pytest.param(None, ".", id="git-directory-unreadable"),
    ],
)
def test_a_git_directory_with_no_usable_head_stops_the_walk(
    git, outer: Path, tmp_path: Path, make, locked: str | None
):
    """Rule 18: a ``.git`` directory whose ``HEAD`` is neither a sha nor ``ref: ...``,
    a directory, or unreadable (the ``.git`` directory itself unreadable included) is
    no repository to this reader, which stops there (rule 15); git walks on, to the
    outer repository. Each is a copy of a real repository's git directory."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    if make is not None:
        make(dot_git)
    with _unreadable(dot_git / locked) if locked else contextlib.nullcontext():
        assert _toplevel(git, docs) == outer.resolve()
        assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize("inside", ["bare.git/docs", "bare.git"])
def test_a_source_directory_in_a_bare_repository_is_in_the_enclosing_work_tree(
    git, outer: Path, tmp_path: Path, inside: str
):
    """Rule 18: inside a BARE repository nested in a work tree, git gives the bare
    repository's commit; this reader walks up for ``.git`` (rule 15) and gives the
    enclosing work tree's repository, with the ``repo_path`` through the bare
    directory. git is asked with ``safe.bareRepository=all``, so that its answer does
    not hang on the build's default (``explicit`` in a git built with its breaking
    changes, 3.0's: there it refuses an implicit bare repository)."""
    other = _repository(git, tmp_path / "other")
    (other / "docs" / "two.rst").write_text("y\n", encoding="utf-8")
    git(other, "add", ".")
    git(other, "commit", "-q", "-m", "two")
    git(tmp_path, "clone", "-q", "--bare", str(other), str(outer / "bare.git"))
    directory = outer / inside
    directory.mkdir(exist_ok=True)
    bare_commit = git(directory, "-c", "safe.bareRepository=all", "rev-parse", "HEAD")
    assert bare_commit == git(other, "rev-parse", "HEAD")
    assert bare_commit != git(outer, "rev-parse", "HEAD")
    found = _read(directory)
    assert found.commit == git(outer, "rev-parse", "HEAD")
    assert found.repo_path == inside
    assert _remote(found) == {"host": "github.com", "path": "example-org/OUTER"}


def test_an_unreadable_config_gives_a_repository_with_no_remote(git, tmp_path: Path):
    """Rule 18: git refuses a repository whose ``config`` it cannot read; this reader
    reads the repository, with no ``config`` (an unreadable file counts as absent,
    rule 15), so no remote."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    with _unreadable(root / ".git" / "config"):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch == "main"
    assert found.config is None


def test_an_unreadable_refs_directory_gives_the_packed_commit(git, tmp_path: Path):
    """Rule 18: with ``refs/heads`` unreadable and the ref in ``packed-refs``, git finds
    no commit; this reader finds no loose ref there (rule 15: a path whose ``stat``
    fails is not there) and takes the packed one: a commit, and the branch."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    assert not (root / ".git" / "refs" / "heads" / "main").exists()
    with _unreadable(root / ".git" / "refs" / "heads"):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch == "main"


def test_core_bare_in_a_work_tree_is_read_as_a_work_tree(git, tmp_path: Path):
    """Rule 18: with ``core.bare = true`` git refuses ``--show-toplevel``; this reader
    reads the work tree as any other."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "config", "core.bare", "true")
    assert git(root / "docs", "rev-parse", "--show-toplevel", check=False) is None
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.repo_path == "docs"
