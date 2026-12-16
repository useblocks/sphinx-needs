"""The files-only git reader of the draft needs.json "2a3" (``sphinx_needs._git``).

Rule 15 of ``v2a3-draft.md``, the reader's ONE rule: it does not mirror git's corner
cases; anything unusual gives no repository, the same on every platform and git version,
because a wrong repository is worse than none. Every file-system test is one of three
calls (``lstat``, ``stat``, ``read``); a failure is ABSENT (not found, not a directory) or
an ERROR (anything else: no repository). Its eight tests -- the start, the walk, every
other path, the files that must be files, ``HEAD``, the common directory, no git directory
on the way, the work-tree configuration -- and the remote (rule 16.9) are pinned here, each
construction beside its CONTROL (the nearest ordinary checkout, which keeps its
repository). The ordinary checkouts themselves, made by the machine's ``git``, are
``test_git_checkouts.py``.

Every repository here is a real one, made in ``tmp_path`` by ``git`` (the TEST runs
``git``; the reader never does), then changed by hand where the row needs it. Where a
platform cannot make a construction reliably -- a path that cannot be examined (Windows,
and Linux CI running as root, where modes do not bind), a symbolic link (Windows without
the privilege), a second file system, a case-insensitive directory -- the reader is driven
through :func:`sphinx_needs._git._read_work_tree_where` with a STAND-IN (:class:`StandIn`):
the real calls, except that a named path fails with a given error, ``lstat``\\ s as a link,
or reports another device. Such a row runs through the stand-in on every platform AND as a
real construction where the platform can make one, skipped elsewhere with the reason named.

Where ``git`` itself answers the same question, the reader's answer is held to it only
where every git from 2.41 to 2.56 answers alike: the reader's answer is fixed by the
contract, never by the machine's git, and a git call that fails says which git and why.
"""

from __future__ import annotations

import ast
import contextlib
import errno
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
REMOTE_REDUCED = {"host": "github.com", "path": "example-org/example-firmware"}


def _env(home: Path) -> dict[str, str]:
    """The environment of every ``git`` call here: no system configuration, a global one
    that does not exist (an empty file to git), ``HOME`` in the test's directory, and an
    identity of its own."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=str(home / "no-global-config"),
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
    return _git_runner(tmp_path)


def _git_runner(tmp_path: Path):
    """The ``git`` fixture's function: ``git`` run with :func:`_env`, ``HOME`` in
    ``tmp_path``."""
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


def _read(directory: Path | str) -> WorkTree:
    found = read_work_tree(directory)
    assert isinstance(found, WorkTree), found
    return found


def _remote(found: WorkTree) -> dict[str, str] | None:
    """The remote the entry writes: rule 16.9's url, reduced by rule 6."""
    url = found.origin_url
    return None if url is None else _origins.reduce_remote(url)


def _symlink(link: Path, target: Path | str, *, directory: bool = False) -> None:
    """``link`` -> ``target``, or skip: a symbolic link needs a privilege on Windows."""
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("no symbolic links here (Windows without the privilege)")


@contextlib.contextmanager
def _unreadable(path: Path, mode: int = 0) -> Iterator[None]:
    """``path`` at ``mode`` (000: nothing in it can be read or searched) for the block,
    its mode restored after (so that ``tmp_path`` can be removed). A mode binds neither
    Windows nor root: skipped there, and the row's stand-in runs instead."""
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("modes do not bind here (Windows, or running as root)")
    old = stat.S_IMODE(path.stat().st_mode)
    path.chmod(mode)
    try:
        yield
    finally:
        path.chmod(old)


# ------------------------------------------------------------------------------ stand-ins


def _key(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.normpath(os.fspath(path)))


def _changed(
    result: os.stat_result, *, mode: int | None = None, device: int | None = None
) -> os.stat_result:
    """``result`` with its mode or its device replaced (the ten fields a stat result is
    made of: mode, inode, device, ...)."""
    fields = list(tuple(result)[:10])
    if mode is not None:
        fields[0] = mode
    if device is not None:
        fields[2] = device
    return os.stat_result(fields)


def _error(code: int, path: str | os.PathLike[str]) -> OSError:
    """The ``OSError`` the platform raises for ``code`` (``PermissionError`` for
    ``EACCES``, ``FileNotFoundError`` for ``ENOENT``, ...)."""
    return OSError(code, os.strerror(code), os.fspath(path))


class StandIn(_git._Files):
    """The reader's own calls, except where a test names a path: a call on it fails with
    a given error (:meth:`fail`), its ``lstat`` answers a symbolic link (:meth:`link`;
    ``stat`` still follows the real entry, or fails as the test says), or its ``lstat``
    and ``stat`` answer another device (:meth:`device`). Every call is recorded."""

    def __init__(self) -> None:
        self.errors: dict[tuple[str, str], OSError] = {}
        self.links: set[str] = set()
        self.devices: dict[str, int] = {}
        self.calls: list[tuple[str, str]] = []

    def fail(self, call: str, path: Path | str, code: int) -> StandIn:
        self.errors[call, _key(path)] = _error(code, path)
        return self

    def link(self, path: Path | str) -> StandIn:
        self.links.add(_key(path))
        return self

    def device(self, path: Path | str, device: int) -> StandIn:
        self.devices[_key(path)] = device
        return self

    def _call(self, call: str, path: str) -> None:
        self.calls.append((call, path))
        if (error := self.errors.get((call, _key(path)))) is not None:
            raise error

    def realpath(self, path: str) -> str:
        self._call("realpath", path)
        return super().realpath(path)

    def lstat(self, path: str) -> os.stat_result:
        self._call("lstat", path)
        key = _key(path)
        if key in self.links:
            # the entry's own result where it exists, its directory's where it does not
            base = path if os.path.lexists(path) else os.path.dirname(path)
            return _changed(super().lstat(base), mode=stat.S_IFLNK | 0o777)
        return _changed(super().lstat(path), device=self.devices.get(key))

    def stat(self, path: str) -> os.stat_result:
        self._call("stat", path)
        return _changed(super().stat(path), device=self.devices.get(_key(path)))

    def read(self, path: str) -> bytes:
        self._call("read", path)
        return super().read(path)

    def listdir(self, path: str) -> list[str]:
        self._call("listdir", path)
        return super().listdir(path)


def _where(files: _git._Files, directory: Path | str) -> WorkTree | NoWorkTree:
    return _git._read_work_tree_where(directory, files)


def test_the_stand_in_reads_as_the_reader(git, tmp_path: Path):
    """The stand-in changes nothing it is not told to: a repository reads the same
    through it, and every call it saw is one of the reader's five."""
    root = _repository(git, tmp_path / "repo")
    files = StandIn()
    assert _where(files, root / "docs") == read_work_tree(root / "docs")
    assert {call for call, _ in files.calls} == {
        "realpath",
        "lstat",
        "stat",
        "read",
        "listdir",
    }


# ------------------------------------------------------------------- ordinary repositories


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
    assert _remote(found) == REMOTE_REDUCED
    assert found.origin_dropped is None
    assert found.config == (root / ".git" / "config").read_bytes()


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
    """Test 6's control (mutant m5): a linked work tree's git directory holds no
    ``objects/``; its COMMON directory does, so it is a repository."""
    root = _repository(git, tmp_path / "repo")
    linked = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "-b", "feature", str(linked))
    (linked / "docs" / "new.rst").write_text("z\n", encoding="utf-8")
    git(linked, "add", ".")
    git(linked, "commit", "-q", "-m", "feature")
    git_dir = root / ".git" / "worktrees" / "linked"
    assert git_dir.is_dir() and not (git_dir / "objects").exists()
    found = _read(linked / "docs")
    assert (linked / ".git").is_file()
    assert found.branch == "feature"
    assert found.commit == git(linked, "rev-parse", "HEAD")
    assert found.commit != git(root, "rev-parse", "HEAD")
    assert found.repo_path == "docs"
    assert _remote(found) == REMOTE_REDUCED


def test_a_submodule_is_its_own_work_tree(git, tmp_path: Path):
    """Test 8's control: a submodule's ``config`` sets ``core.worktree`` (relative, to
    the submodule's directory), which is the root the walk found."""
    sub = _repository(
        git, tmp_path / "sub", remote="git@gitlab.example.com:group/sub.git"
    )
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "modules/sub")
    inside = top / "modules" / "sub"
    assert (inside / ".git").is_file()
    assert git(inside, "config", "core.worktree") is not None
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
    assert found.origin_url == REMOTE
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
    assert found.origin_url == REMOTE


def test_a_head_naming_the_branch_head_has_no_branch(git, tmp_path: Path):
    """Rule 15: ``ref: refs/heads/HEAD`` names a branch whose name is ``HEAD``: its
    commit, and no branch."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / ".git" / "refs" / "heads" / "HEAD").write_text(sha + "\n", encoding="utf-8")
    (root / ".git" / "HEAD").write_text("ref: refs/heads/HEAD\n", encoding="utf-8")
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch is None


def _reftable(root: Path) -> Path:
    """A repository on the reftable ref backend, written by hand as git writes one (so
    that no test depends on the machine's git knowing the backend): ``HEAD`` naming
    ``refs/heads/.invalid``, ``refs/heads`` a FILE, ``objects/`` and ``reftable/``."""
    dot_git = root / ".git"
    for name in ("objects", "refs", "reftable"):
        (dot_git / name).mkdir(parents=True)
    (dot_git / "refs" / "heads").write_text(
        "this repository uses the reftable format\n"
    )
    (dot_git / "HEAD").write_text("ref: refs/heads/.invalid\n", encoding="utf-8")
    (root / "docs").mkdir()
    return root / "docs"


def test_a_reftable_repository_says_why_it_has_no_commit(tmp_path: Path):
    """No loose and no packed ref: no commit, and the reason (rule 15)."""
    found = read_work_tree(_reftable(tmp_path / "repo"))
    assert isinstance(found, NoWorkTree)
    assert found.reason is not None and "reftable" in found.reason


def test_a_symlinked_source_directory_is_resolved(git, tmp_path: Path):
    root = _repository(git, tmp_path / "repo")
    link = tmp_path / "link"
    _symlink(link, root / "docs", directory=True)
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


# ------------------------------------------------------------------------- the module


#: The modules ``_git.py`` may import, each with the names it may import from them
#: (``None``: only ``import <module>``, unaliased).
ALLOWED_IMPORTS: dict[str, frozenset[str] | None] = {
    "__future__": frozenset({"annotations"}),
    "os": None,
    "stat": None,
    "collections.abc": frozenset({"Callable"}),
    "dataclasses": frozenset({"dataclass"}),
    "typing": frozenset({"TypeVar"}),
    "ub_needs_exchange": frozenset({"_origins"}),
}

#: The ``os`` names ``_git.py`` uses, by attribute (``os.<name>``, ``os.path.<name>``),
#: each a whole attribute chain.
ALLOWED_OS = frozenset(
    {
        "os.PathLike",
        "os.curdir",
        "os.fsdecode",
        "os.fspath",
        "os.listdir",
        "os.lstat",
        "os.path.dirname",
        "os.path.isabs",
        "os.path.join",
        "os.path.realpath",
        "os.path.relpath",
        "os.path.samestat",
        "os.sep",
        "os.stat",
        "os.stat_result",
    }
)


def _dotted(node: ast.expr) -> str | None:
    """``a.b.c`` for an attribute chain rooted at a name, else ``None``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (base := _dotted(node.value)) is not None:
        return f"{base}.{node.attr}"
    return None


def _module_tree() -> ast.Module:
    return ast.parse(Path(_git.__file__).read_text(encoding="utf-8"))


def test_the_reader_runs_no_process():
    """By a static allow-list over ``_git.py``'s source: it imports only the modules of
    :data:`ALLOWED_IMPORTS` (``from <module> import`` only the names listed there, no
    alias), and of ``os`` it uses only the names of :data:`ALLOWED_OS`, each as a WHOLE
    attribute chain (``os.path.relpath``; only the longest chain is looked at, so a bare
    ``os.path`` bound to a name is refused) -- ``from os import`` is refused, and so is
    ``os`` used other than as the root of such a chain (``getattr(os, ...)``). Anything
    else is red, whether or not it could start a process; and every name of
    :data:`ALLOWED_OS` is used, so the list is the module's. What it cannot see: a process
    started through a module the allow-list admits, and code built at run time
    (``__import__``, ``eval``), neither of which ``_git.py`` names."""
    tree = _module_tree()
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


#: The names of the calls that answer a boolean about a path, turning an error into
#: "not there": none of them may appear in ``_git.py``, as an attribute (``os.path.isdir``,
#: ``Path(...).is_dir``) or as a name.
BOOLEAN_CALLS = frozenset(
    {
        "isdir",
        "isfile",
        "exists",
        "lexists",
        "islink",
        "ismount",
        "isjunction",
        "isdevdrive",
        "samefile",
        "is_dir",
        "is_file",
        "is_symlink",
        "is_mount",
        "is_junction",
        "is_fifo",
        "is_socket",
        "is_block_device",
        "is_char_device",
    }
)


def _boolean_calls(tree: ast.Module) -> list[str]:
    return sorted(
        f"{type(node).__name__} {getattr(node, 'attr', getattr(node, 'id', ''))}"
        for node in ast.walk(tree)
        if (isinstance(node, ast.Attribute) and node.attr in BOOLEAN_CALLS)
        or (isinstance(node, ast.Name) and node.id in BOOLEAN_CALLS)
    )


def test_the_reader_makes_no_call_that_answers_a_boolean():
    """Rule 15 (R1): every file-system test is ``lstat``, ``stat`` or ``read`` with the
    two failure classes; no call that answers a boolean (``os.path.isdir`` / ``isfile``
    / ``exists`` / ``lexists`` / ``islink``, any ``pathlib.Path.is_*``) is in
    ``_git.py``'s source. The check itself is shown red on one re-introduced call."""
    assert _boolean_calls(_module_tree()) == []
    planted = ast.parse(
        Path(_git.__file__).read_text(encoding="utf-8")
        + "\n\ndef _planted(path):\n    return os.path.isdir(path)\n"
    )
    assert _boolean_calls(planted) == ["Attribute isdir"]


# ------------------------------------------------------------------- 1. the start


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_start_that_does_not_resolve_strictly_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Test 1 (S1a): the start ``a/L``, ``L`` a link to ``<b>/locked/sub`` where
    ``b/locked`` cannot be searched, does not resolve strictly: no repository, never
    ``b`` (the unfixed reader's non-strict resolution walked up from ``locked/sub`` to
    ``b``) nor ``a``. Control: the link to ``<b>/open/sub`` gives ``b`` with
    ``repo_path`` ``open/sub``. The stand-in fails the resolution of the start with
    ``EACCES``; the real construction needs a link and a mode that binds."""
    a = _repository(git, tmp_path / "a")
    b = _repository(git, tmp_path / "b", remote="https://github.com/example-org/b.git")
    for name in ("locked", "open"):
        (b / name / "sub").mkdir(parents=True)
    control = a / "C"
    _symlink(control, b / "open" / "sub", directory=True)
    found = _read(control)
    assert found.commit == git(b, "rev-parse", "HEAD")
    assert found.repo_path == "open/sub"
    start = a / "L"
    _symlink(start, b / "locked" / "sub", directory=True)
    if how == "stand-in":
        files = StandIn().fail("realpath", start, errno.EACCES)
        assert _where(files, start) == NoWorkTree()
    else:
        with _unreadable(b / "locked"):
            assert read_work_tree(start) == NoWorkTree()


def test_a_start_through_a_link_to_a_missing_directory_gives_no_repository(
    git, tmp_path: Path
):
    """Test 1 (S1b): ``a/L/missing``, ``L`` a link to ``b/sub``: the start does not
    exist, so it does not resolve: no repository (the unfixed reader gave ``b``, with
    ``repo_path`` ``sub/missing``). Control: ``a/L`` itself gives ``b``."""
    a = _repository(git, tmp_path / "a")
    b = _repository(git, tmp_path / "b")
    (b / "sub").mkdir()
    _symlink(a / "L", b / "sub", directory=True)
    assert _read(a / "L").repo_path == "sub"
    assert read_work_tree(a / "L" / "missing") == NoWorkTree()


@pytest.mark.parametrize("start", ["", "docs", os.path.join(".", "docs")])
def test_an_empty_or_relative_start_gives_no_repository(
    git, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: str
):
    """Test 1: the start must be a non-empty ABSOLUTE path; an empty or a relative one
    is no repository, never the working directory's (the unfixed reader read the
    working directory's repository). Control: the same directory, absolute."""
    root = _repository(git, tmp_path / "repo")
    monkeypatch.chdir(root)
    assert _read(root / "docs").repo_path == "docs"
    assert read_work_tree(start) == NoWorkTree()


def test_a_start_that_is_a_file_gives_no_repository(git, tmp_path: Path):
    """Test 1: the resolved start must stat as a DIRECTORY: a regular file inside a
    repository is no repository (the unfixed reader walked to the enclosing one).
    Control: its directory."""
    root = _repository(git, tmp_path / "repo")
    assert _read(root / "docs").repo_path == "docs"
    assert read_work_tree(root / "docs" / "index.rst") == NoWorkTree()


# ------------------------------------------------------------------------- 2. the walk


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


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_start_whose_git_cannot_be_examined_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Test 2 (S2, mutant m2): a start that holds its own ``.git`` and cannot be
    searched (mode 0600), inside an OUTER repository: ``lstat(<start>/.git)`` fails
    with ``EACCES``, an error, so no repository -- never OUTER (the unfixed reader's
    ``os.path.lexists`` answered "not there" and walked on to it). Control: the same
    start at mode 0755 gives the INNER repository. The stand-in fails that ``lstat``."""
    inner = _repository(
        git, outer / "inner", remote="https://github.com/example-org/INNER.git"
    )
    assert _remote(_read(inner)) == {"host": "github.com", "path": "example-org/INNER"}
    if how == "stand-in":
        files = StandIn().fail("lstat", inner / ".git", errno.EACCES)
        assert _where(files, inner) == NoWorkTree()
    else:
        with _unreadable(inner, 0o600):
            assert read_work_tree(inner) == NoWorkTree()


def _dangling(dot_git: Path) -> None:
    _symlink(dot_git, dot_git.parent / "nothing-here")


def _loop(dot_git: Path) -> None:
    _symlink(dot_git, dot_git.name)


def _fifo(dot_git: Path) -> None:
    if not hasattr(os, "mkfifo"):
        pytest.skip("no FIFOs here (Windows)")
    os.mkfifo(dot_git)


@pytest.mark.parametrize(
    "make", [_dangling, _loop, _fifo], ids=["dangling-link", "link-loop", "fifo"]
)
def test_a_git_that_is_neither_a_directory_nor_a_file_stops_the_walk(outer: Path, make):
    """Test 2 (G12, mutant m1): the walk stops at the first directory where ``lstat``
    finds an entry ``.git``; following it (``stat``) must give a directory or a regular
    file, and ANY failure, absent included, is no repository. A dangling link (whose
    ``stat`` fails with ``ENOENT``: a walk that tested ``.git`` with ``stat`` would read
    that as "not there" and name OUTER), a link loop, a FIFO: no repository, never the
    outer one's.

    What git does, observed and never asserted (rule 18): it walks past a dangling link,
    to the outer repository; it walked past a link loop and a FIFO too before 2.54.0
    (measured on 2.41.0 and 2.50.1) and refuses both from 2.54.0."""
    docs = _inner(outer, None)
    make(outer / "wt" / ".git")
    assert read_work_tree(docs) == NoWorkTree()


def test_a_dangling_git_through_the_stand_in_stops_the_walk(outer: Path):
    """Test 2 (G12, mutant m1) on every platform: ``.git`` ``lstat``\\ s as a link and its
    ``stat`` fails with ``ENOENT``, as a dangling link's does: no repository, never
    OUTER. Control: without the stand-in's ``.git`` the walk reaches OUTER."""
    docs = _inner(outer, None)
    assert _remote(_read(docs)) == {"host": "github.com", "path": "example-org/OUTER"}
    dot_git = outer / "wt" / ".git"
    files = StandIn().link(dot_git).fail("stat", dot_git, errno.ENOENT)
    assert _where(files, docs) == NoWorkTree()


def _deep(base: Path, length: int) -> str:
    """A chain of directories under ``base`` whose path is ``length`` characters long,
    made through directory descriptors (a path that long cannot be named whole by the
    call that makes its last part on every platform); its path."""
    path = str(base)
    fd = os.open(path, os.O_RDONLY)
    try:
        while len(path) < length:
            name = "d" * min(200, length - len(path) - 1)
            if not name:
                break
            os.mkdir(name, dir_fd=fd)
            nested = os.open(name, os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = nested
            path = os.path.join(path, name)
    finally:
        os.close(fd)
    return path


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_git_whose_path_is_too_long_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Test 2: a start whose ``<start>/.git`` cannot be ``lstat``\\ ed because the path
    is too long (``ENAMETOOLONG``), inside OUTER, whose own ``.git`` FILE names an
    INNER repository: no repository, never OUTER (the unfixed reader, and git 2.50.1,
    walked on to OUTER). Control: the same ``.git`` file in a short start gives INNER.
    The stand-in fails that ``lstat``; the real construction needs a path limit the
    start can stay under (macOS 1024, Linux 4096 bytes) and ``dir_fd``."""
    inner = _repository(git, tmp_path / "inner")
    dot_git = f"gitdir: {inner / '.git'}\n"
    short = _inner(outer, dot_git).parent
    assert _read(short).commit == git(inner, "rev-parse", "HEAD")
    if how == "stand-in":
        files = StandIn().fail("lstat", short / ".git", errno.ENAMETOOLONG)
        assert _where(files, short) == NoWorkTree()
        return
    if sys.platform == "win32" or not {os.open, os.mkdir} <= os.supports_dir_fd:
        pytest.skip("no path limit a start can stay under here, or no dir_fd")
    limit = os.pathconf(str(outer), "PC_PATH_MAX")
    (outer / "x").mkdir()
    start = _deep(outer / "x", limit - 3)
    os.close(os.open(start, os.O_RDONLY))  # the start itself can still be named
    with open(".git", "w", opener=lambda name, flags: _at(start, name, flags)) as file:
        file.write(dot_git)
    try:
        os.lstat(os.path.join(start, ".git"))
    except OSError as error:
        if error.errno != errno.ENAMETOOLONG:
            pytest.skip(f"the long path fails with {error!r}, not ENAMETOOLONG")
    else:
        pytest.skip("this file system names a path that long")
    assert read_work_tree(start) == NoWorkTree()


def _at(directory: str, name: str, flags: int) -> int:
    """``open`` of ``name`` inside ``directory``, through a descriptor of it."""
    fd = os.open(directory, os.O_RDONLY)
    try:
        return os.open(name, flags, 0o644, dir_fd=fd)
    finally:
        os.close(fd)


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
    """Test 2: a ``.git`` file that names no git directory gives no repository -- never
    the outer repository's. git refuses the directory too."""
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


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_the_walk_stops_at_a_file_system_boundary(
    git, outer: Path, tmp_path: Path, how: str
):
    """Test 2 (rulings R-6): an ancestor whose device differs from the resolved
    start's ends the walk with no repository, as git's discovery stops there: a source
    directory on a mounted volume with no ``.git`` of its own, under OUTER, is in no
    repository (the unfixed reader named OUTER). Control: the same directory on OUTER's
    own file system gives OUTER. The stand-in reports another device for the start's
    directories; the real construction mounts a disk image (macOS ``hdiutil``) and is
    skipped where none can be mounted without privileges."""
    mount = outer / "mnt"
    (mount / "docs").mkdir(parents=True)
    assert _read(mount / "docs").repo_path == "mnt/docs"
    if how == "stand-in":
        device = os.stat(mount).st_dev + 1
        files = StandIn().device(mount, device).device(mount / "docs", device)
        assert _where(files, mount / "docs") == NoWorkTree()
        return
    hdiutil = shutil.which("hdiutil")
    if sys.platform != "darwin" or hdiutil is None:
        pytest.skip("no file system can be mounted here without privileges")
    (mount / "docs").rmdir()
    image = tmp_path / "volume.dmg"
    made = subprocess.run(
        [hdiutil, "create", "-quiet", "-size", "2m", "-fs", "HFS+", str(image)],
        check=False,
        capture_output=True,
    )
    attach = [hdiutil, "attach", "-quiet", "-nobrowse", "-mountpoint", str(mount)]
    attached = made.returncode == 0 and (
        subprocess.run(
            [*attach, str(image)], check=False, capture_output=True
        ).returncode
        == 0
    )
    if not attached:
        pytest.skip(f"hdiutil could not make and mount a disk image: {made.stderr!r}")
    try:
        (mount / "docs").mkdir()
        assert os.stat(mount).st_dev != os.stat(outer).st_dev
        assert read_work_tree(mount / "docs") == NoWorkTree()
    finally:
        subprocess.run(
            [hdiutil, "detach", "-quiet", "-force", str(mount)],
            check=False,
            capture_output=True,
        )


# ------------------------------------------------ 3. every other path: an error is no repository


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_an_unreadable_config_gives_no_repository(git, tmp_path: Path, how: str):
    """Test 3 (18.23a): a ``config`` that is there and cannot be read is an error: no
    repository (the unfixed reader gave the repository with no remote). git refuses the
    repository too. Control: readable, the remote is read."""
    root = _repository(git, tmp_path / "repo")
    assert _remote(_read(root / "docs")) == REMOTE_REDUCED
    config = root / ".git" / "config"
    if how == "stand-in":
        files = StandIn().fail("read", config, errno.EACCES)
        assert _where(files, root / "docs") == NoWorkTree()
    else:
        with _unreadable(config):
            assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
            assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("head", ["sha", "ref"])
@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_common_directory_that_cannot_be_searched_gives_no_repository(
    git, tmp_path: Path, head: str, how: str
):
    """Test 3 (18.23b): a git directory apart whose ``commondir`` names a directory
    that is there and cannot itself be searched (mode 0600): its ``objects`` cannot be
    examined, an error, so no repository whatever ``HEAD`` holds (the unfixed reader
    gave a repository with no remote under a sha). git refuses it too. Control: the
    same files at mode 0755 give the commit. The stand-in fails ``stat`` of
    ``<common>/objects``."""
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
    if how == "stand-in":
        files = StandIn().fail("stat", tmp_path / "common" / "objects", errno.EACCES)
        assert _where(files, docs) == NoWorkTree()
    else:
        with _unreadable(tmp_path / "common", 0o600):
            assert git(docs, "rev-parse", "HEAD", check=False) is None
            assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_an_unsearchable_refs_directory_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Test 3 (18.24): with ``refs/heads`` unsearchable (mode 0600) and the ref also in
    ``packed-refs``, the loose ref cannot be read, an error: no repository (the unfixed
    reader gave the packed commit). git finds no commit. Control: at mode 0755 the
    packed commit. The stand-in fails the read of the loose ref with ``EACCES``."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    assert not (root / ".git" / "refs" / "heads" / "main").exists()
    assert _read(root / "docs").commit == sha
    if how == "stand-in":
        loose = root / ".git" / "refs" / "heads" / "main"
        files = StandIn().fail("read", loose, errno.EACCES)
        assert _where(files, root / "docs") == NoWorkTree()
    else:
        with _unreadable(root / ".git" / "refs" / "heads", 0o600):
            assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
            assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_gitdir_under_an_unreadable_directory_gives_no_repository(
    git, outer: Path, tmp_path: Path
):
    """Test 2: a ``.git`` file whose ``gitdir:`` lies under a directory that cannot be
    searched: its ``stat`` fails, no repository, never the outer one's; git refuses
    the directory too."""
    locked = tmp_path / "locked"
    _repository(git, locked / "x")
    docs = _inner(outer, f"gitdir: {locked / 'x' / '.git'}\n")
    with _unreadable(locked):
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


def test_an_unreadable_refs_directory_gives_no_commit(git, tmp_path: Path):
    """Test 3: with ``refs/heads`` unreadable and the ref not packed, ``HEAD``'s ref
    cannot be read: no repository. git finds the work tree and no commit."""
    root = _repository(git, tmp_path / "repo")
    assert not (root / ".git" / "packed-refs").exists()
    with _unreadable(root / ".git" / "refs" / "heads"):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("head", ["sha", "ref"])
def test_a_common_directory_under_an_unsearchable_one(git, tmp_path: Path, head: str):
    """Test 3: a ``commondir`` naming a directory under one that cannot be searched:
    its ``stat`` fails, no repository, whatever ``HEAD`` holds; git refuses it too."""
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


def _gitdir_link_loop(dot_git: Path, other: Path) -> None:
    _symlink(dot_git.parent / "loop", "loop")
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
def test_a_git_path_that_cannot_be_examined_gives_no_repository(
    git, outer: Path, tmp_path: Path, make, git_walks_on: bool
):
    """Tests 2 and 3: a ``gitdir:`` naming a link to itself (``ELOOP``) or holding a NUL
    byte, or a ``commondir`` holding a NUL byte, cannot be examined: no repository,
    never the outer one's (rule 18: git refuses the first two, and takes the third for
    no git directory and walks on)."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    make(outer / "wt" / ".git", other)
    if git_walks_on:
        assert _toplevel(git, docs) == outer.resolve()
    else:
        assert git(docs, "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(docs) == NoWorkTree()


def _commondir_link_loop(dot_git: Path, tmp_path: Path) -> None:
    _symlink(dot_git / "cl", "cl")
    (dot_git / "commondir").write_text("cl\n", encoding="utf-8")


def _commondir_absolute_link_loop(dot_git: Path, tmp_path: Path) -> None:
    _symlink(tmp_path / "cl", tmp_path / "cl")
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
    """Tests 3 and 4: a ``commondir`` that does not name a directory (it cannot be
    resolved, it is missing, it passes through a file) or that cannot be read gives no
    repository, relative or absolute. Each is a copy of a real repository's git
    directory inside OUTER; rule 18: git refuses the repository or walks on to OUTER."""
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
        make(dot_git, tmp_path)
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
    """Tests 2 and 3: a relative ``gitdir:`` or ``commondir`` is joined as written and
    stat'ed, never normalised: through ``x`` followed by ``..``, with ``x`` missing or a
    regular file, it names nothing (absent, or not a directory): no repository. Each
    starts from a control: with ``x`` a directory, the same text gives OTHER's commit,
    to the reader and to git (which reads a ``commondir`` through a file, rule 18)."""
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
    """Test 3: ``ref: <ref>`` is read as a file by its name as written, never through a
    normalisation that drops a trailing ``/`` or ``/.``: ``refs/heads/main/`` names no
    file (``main`` is a file: "not a directory", absent), and no line of ``packed-refs``
    either: no commit, so no repository. git finds no commit either."""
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
    """Test 3: a loose ref that is there and cannot be read is an error: no repository,
    never the packed commit; git agrees."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    git(root, "pack-refs", "--all")
    loose = root / ".git" / "refs" / "heads" / "main"
    loose.write_text(sha + "\n", encoding="utf-8")
    assert _read(root / "docs").commit == sha
    with _unreadable(loose):
        assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_ref_name_that_is_not_utf8_gives_no_branch(git, tmp_path: Path):
    """Rule 15: a branch whose name is not UTF-8 is no branch: ``HEAD`` naming
    ``refs/heads/a<FF>b``, packed (a file system may refuse the name as a file), gives
    its commit, as git does, and no branch."""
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
    """Rule 15: a ``repo_path`` whose bytes are not UTF-8 is not written: a source
    directory ``docs/a<FF>b``, made from bytes, is in the repository, with its commit
    and no ``repo_path``. Only a file system that takes such a name can make it
    (Windows names are UTF-16, APFS refuses it); the reader's code path is pinned
    everywhere by :func:`test_a_repo_path_that_is_not_utf8_is_not_kept`."""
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


class _Aliased(StandIn):
    """A stand-in on which ``alias`` names the real directory ``real``: every call on
    a path under ``alias`` is made on the same path under ``real``, and the listing of
    ``alias``'s parent shows its name. So a name the platform cannot make reads as if it
    existed."""

    def __init__(self, alias: str, real: Path) -> None:
        super().__init__()
        self.alias, self.real = alias, str(real)

    def _to(self, path: str) -> str:
        if path == self.alias or path.startswith(self.alias + os.sep):
            return self.real + path[len(self.alias) :]
        return path

    def realpath(self, path: str) -> str:
        return path if self._to(path) != path else super().realpath(path)

    def lstat(self, path: str) -> os.stat_result:
        return super().lstat(self._to(path))

    def stat(self, path: str) -> os.stat_result:
        return super().stat(self._to(path))

    def read(self, path: str) -> bytes:
        return super().read(self._to(path))

    def listdir(self, path: str) -> list[str]:
        names = super().listdir(self._to(path))
        if path == os.path.dirname(self.alias):
            names.append(os.path.basename(self.alias))
        return names


def test_a_repo_path_that_is_not_utf8_is_not_kept(git, tmp_path: Path):
    """Rule 15, the code path of the test above on every platform: the stand-in gives
    the source directory ``docs/a\\udcffb`` (the surrogate escape Python holds a byte
    that is not UTF-8 in) as an existing directory: it is in the repository, with its
    commit and no ``repo_path``."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    (root / "docs" / "real").mkdir()
    alias = os.path.join(str(root / "docs"), "a\udcffb")
    found = _where(_Aliased(alias, root / "docs" / "real"), alias)
    assert isinstance(found, WorkTree), found
    assert found.commit == sha
    assert found.repo_path is None
    assert _read(root / "docs").repo_path == "docs"


# ------------------------------------------------------- 4. files that must be files


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_commondir_that_is_a_dangling_link_gives_no_repository(
    git, outer: Path, tmp_path: Path, how: str
):
    """Test 4 (G18): ``commondir`` is ``lstat``\\ ed; anything but a regular file, a link
    included, gives no repository -- a dangling one too, with ``HEAD`` a sha (the
    unfixed reader took it for absent and the git directory for the common one). git
    refuses it. Control: a blank ``commondir`` names the git directory."""
    other = _repository(git, tmp_path / "other")
    sha = git(other, "rev-parse", "HEAD")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    (dot_git / "HEAD").write_text(sha + "\n", encoding="utf-8")
    (dot_git / "commondir").write_text("\n", encoding="utf-8")
    assert git(docs, "rev-parse", "HEAD") == sha
    found = _read(docs)
    assert found.commit == sha
    assert _remote(found) == REMOTE_REDUCED
    (dot_git / "commondir").unlink()
    if how == "stand-in":
        files = StandIn().link(dot_git / "commondir")
        assert _where(files, docs) == NoWorkTree()
    else:
        _symlink(dot_git / "commondir", dot_git / "nothing-here")
        assert git(docs, "rev-parse", "HEAD", check=False) is None
        assert read_work_tree(docs) == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_commondir_that_is_a_link_to_a_file_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Test 4: a linked work tree's ``commondir`` that is a symbolic link to a regular
    file holding ``../..`` gives no repository. Control: the same bytes as a regular
    ``commondir`` read the linked work tree."""
    main = _repository(git, tmp_path / "main")
    linked = tmp_path / "linked"
    git(main, "worktree", "add", "-q", "-b", "side", str(linked))
    commondir = main / ".git" / "worktrees" / "linked" / "commondir"
    assert _read(linked / "docs").branch == "side"
    if how == "stand-in":
        files = StandIn().link(commondir)
        assert _where(files, linked / "docs") == NoWorkTree()
    else:
        held = tmp_path / "held"
        held.write_bytes(commondir.read_bytes())
        commondir.unlink()
        _symlink(commondir, held)
        assert read_work_tree(linked / "docs") == NoWorkTree()


def _head_link(how: str, head: Path, files: StandIn) -> None:
    """``head`` a symbolic link to the branch's loose ref: through the stand-in (its
    ``lstat`` answers a link, the bytes stay), or a real link (skipped where none can be
    made)."""
    if how == "stand-in":
        files.link(head)
        return
    sha = head.read_text(encoding="utf-8").strip()
    target = head.parent / "HEAD-target"
    target.write_text(sha + "\n", encoding="utf-8")
    head.unlink()
    _symlink(head, target)


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_head_that_is_a_link_in_the_main_work_tree_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Test 4: ``HEAD`` is ``lstat``\\ ed and must be a regular file: a symbolic link
    gives no repository, whatever it names (git reads the branch it names). Control:
    the regular ``HEAD``."""
    root = _repository(git, tmp_path / "repo")
    assert isinstance(read_work_tree(root / "docs"), WorkTree)
    files = StandIn()
    _head_link(how, root / ".git" / "HEAD", files)
    assert _where(files, root / "docs") == NoWorkTree()


@pytest.fixture
def linked_pair(git, tmp_path: Path) -> tuple[Path, Path]:
    """A main work tree and a linked one (branch ``side``), each with a ``HEAD`` that
    is a sha (so that a link to it can name the same thing)."""
    main = _repository(git, tmp_path / "main")
    linked = tmp_path / "linked"
    git(main, "worktree", "add", "-q", "-b", "side", str(linked))
    return main, linked


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_the_main_head_a_link_leaves_a_linked_work_tree_read(
    git, linked_pair: tuple[Path, Path], how: str
):
    """Test 4, RA's c10 (a CONTROL; mutant m7, RA's f1, which tested the COMMON
    directory's ``HEAD``): the main work tree's ``HEAD`` a link is not the linked work
    tree's ``HEAD``: the linked work tree reads, its branch ``side``."""
    main, linked = linked_pair
    files = StandIn()
    git(main, "checkout", "-q", "--detach")
    _head_link(how, main / ".git" / "HEAD", files)
    found = _where(files, linked / "docs")
    assert isinstance(found, WorkTree), found
    assert found.branch == "side"
    assert found.commit == git(linked, "rev-parse", "HEAD")


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_linked_work_tree_s_own_head_a_link_gives_no_repository(
    git, linked_pair: tuple[Path, Path], how: str
):
    """Test 4, RA's c11 (mutants m7 and m8, RA's f1 and f5, which tested the common
    directory's ``HEAD`` or ``<root>/.git/HEAD``, neither of which this is): the linked
    work tree's OWN ``HEAD`` (in its git directory, under ``.git/worktrees``) a link:
    no repository. Control: it reads with its regular ``HEAD``."""
    main, linked = linked_pair
    assert _read(linked / "docs").branch == "side"
    git(linked, "checkout", "-q", "--detach")
    files = StandIn()
    _head_link(how, main / ".git" / "worktrees" / "linked" / "HEAD", files)
    assert _where(files, linked / "docs") == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_head_that_is_a_link_under_a_git_file_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Test 4, RA's c14 (mutant m8, RA's f5, which tested ``<root>/.git/HEAD``): a work
    tree whose ``.git`` is a FILE naming its git directory elsewhere, whose ``HEAD`` is a
    link: no repository (f5 gave the store's repository). Control: it reads."""
    store = _repository(git, tmp_path / "store")
    git(store, "checkout", "-q", "--detach")
    wt = tmp_path / "wt"
    (wt / "docs").mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {store / '.git'}\n", encoding="utf-8")
    assert _read(wt / "docs").commit == git(store, "rev-parse", "HEAD")
    files = StandIn()
    _head_link(how, store / ".git" / "HEAD", files)
    assert _where(files, wt / "docs") == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_a_head_link_in_a_reftable_repository_gives_no_reason(tmp_path: Path, how: str):
    """Test 4, RA's c16b (mutant m9, RA's f2, which tested ``HEAD`` after the
    commit/``reftable`` decision): a reftable repository whose ``HEAD`` is a link names
    no ref: no repository, and NO reason (the reason belongs to a repository that passed
    every other test). Control: with a regular ``HEAD``, the reason."""
    docs = _reftable(tmp_path / "repo")
    head = tmp_path / "repo" / ".git" / "HEAD"
    assert read_work_tree(docs).reason is not None
    files = StandIn()
    if how == "stand-in":
        files.link(head)
    else:
        target = head.parent / "HEAD-target"
        target.write_bytes(head.read_bytes())
        head.unlink()
        _symlink(head, target)
    assert _where(files, docs) == NoWorkTree()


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
    """Test 4: a ``HEAD`` that is a symbolic link to the branch's loose ref gives no
    repository, whichever way the link is spelt -- with ``/`` (which Windows does not
    follow in a link's target: there the link dangles), in the platform's form, or
    absolute. The failure message says what the reader saw."""
    root = _repository(git, tmp_path / "repo")
    head = root / ".git" / "HEAD"
    head.unlink()
    _symlink(head, target(head))
    found = read_work_tree(root / "docs")
    seen = f"HEAD -> {os.readlink(head)!r}; the reader: {found!r}"
    assert found == NoWorkTree(), seen


@pytest.mark.parametrize(
    ("files", "dot_git"),
    [
        pytest.param({}, "dir", id="empty"),
        pytest.param({"config": "[core]\n"}, "dir", id="no-head"),
    ],
)
def test_an_empty_or_invalid_git_directory_stops_the_walk(
    git, outer: Path, files: dict[str, str], dot_git: str
):
    """Test 4: a ``.git`` directory with no ``HEAD`` stops the walk: no repository (git
    walks past it to the outer repository, rule 18)."""
    docs = _inner(outer, None)
    (outer / "wt" / ".git").mkdir()
    for name, text in files.items():
        (outer / "wt" / ".git" / name).write_text(text, encoding="utf-8")
    assert _toplevel(git, docs) == outer.resolve()
    assert read_work_tree(docs) == NoWorkTree()


def _head_a_directory(dot_git: Path) -> None:
    (dot_git / "HEAD").unlink()
    (dot_git / "HEAD").mkdir()


@pytest.mark.parametrize(
    ("make", "locked"),
    [
        pytest.param(_head_a_directory, None, id="head-a-directory"),
        pytest.param(None, "HEAD", id="head-unreadable"),
        pytest.param(None, ".", id="git-directory-unreadable"),
    ],
)
def test_a_git_directory_with_no_usable_head_stops_the_walk(
    git, outer: Path, tmp_path: Path, make, locked: str | None
):
    """Tests 3 and 4: a ``.git`` directory whose ``HEAD`` is a directory or cannot be
    read (the ``.git`` directory itself unreadable included) gives no repository; git
    walks on, to the outer repository."""
    other = _repository(git, tmp_path / "other")
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    shutil.copytree(other / ".git", dot_git)
    if make is not None:
        make(dot_git)
    with _unreadable(dot_git / locked) if locked else contextlib.nullcontext():
        assert _toplevel(git, docs) == outer.resolve()
        assert read_work_tree(docs) == NoWorkTree()


# ------------------------------------------------------------- 5. HEAD names a branch or a commit


def _tag(git, root: Path) -> str:
    git(root, "tag", "-a", "v1", "-m", "an annotated tag")
    tag = git(root, "rev-parse", "refs/tags/v1")
    assert tag is not None and tag != git(root, "rev-parse", "HEAD")
    return tag


@pytest.mark.parametrize(
    "head",
    [
        pytest.param("ref: refs/tags/v1", id="annotated-tag"),
        pytest.param("ref: refs/remotes/origin/main", id="remote-tracking"),
        pytest.param("ref: refs/heads/", id="no-name"),
        pytest.param("ref: main", id="no-refs-heads"),
        pytest.param("not a head", id="neither"),
        pytest.param("A" * 40, id="uppercase-sha"),
    ],
)
def test_a_head_naming_no_branch_and_no_commit_gives_no_repository(
    git, tmp_path: Path, head: str
):
    """Test 5 (G7): ``HEAD``, stripped, must be 40 or 64 lowercase hex digits, or
    ``ref:``, optional spaces and tabs, ``refs/heads/`` and a non-empty name; anything
    else gives no repository -- a ``ref:`` to an annotated tag (the unfixed reader wrote
    the TAG object's id as the commit), to a remote-tracking ref, to ``refs/heads/``
    alone. Every ref the row names exists, loose. Controls: :func:`test_a_branch`,
    :func:`test_a_detached_head_has_no_branch`, and the spellings below."""
    root = _repository(git, tmp_path / "repo")
    sha = git(root, "rev-parse", "HEAD")
    _tag(git, root)
    refs = root / ".git" / "refs"
    (refs / "remotes" / "origin").mkdir(parents=True)
    (refs / "remotes" / "origin" / "main").write_text(sha + "\n", encoding="utf-8")
    with (root / ".git" / "packed-refs").open("a", encoding="utf-8") as packed:
        packed.write(f"{sha} refs/heads/\n")
    (root / ".git" / "HEAD").write_text(head + "\n", encoding="utf-8")
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize(
    "head",
    [
        pytest.param(b"ref: refs/heads/main\n", id="as-git-writes-it"),
        pytest.param(b"ref:refs/heads/main", id="no-space"),
        pytest.param(b"ref:\t refs/heads/main\r\n", id="tab-and-crlf"),
    ],
)
def test_a_head_naming_a_branch_is_read_however_spaced(
    git, tmp_path: Path, head: bytes
):
    """Test 5 (rulings R-7): ``ref:`` then optional spaces and tabs; the file stripped
    of space, tab, CR and LF at either end. ``ref:refs/heads/main``, which git accepts,
    names the branch too."""
    root = _repository(git, tmp_path / "repo")
    (root / ".git" / "HEAD").write_bytes(head)
    found = _read(root / "docs")
    assert found.branch == "main"
    assert found.commit == git(root, "rev-parse", "refs/heads/main")


def test_a_symref_chain_under_refs_heads_gives_no_repository(git, tmp_path: Path):
    """Test 3: ``HEAD`` -> ``refs/heads/a`` -> ``ref: refs/heads/main``: git follows the
    chain; this reader reads one ref, which holds no sha: no repository."""
    root = _repository(git, tmp_path / "repo")
    (root / ".git" / "refs" / "heads" / "a").write_text(
        "ref: refs/heads/main\n", encoding="utf-8"
    )
    (root / ".git" / "HEAD").write_text("ref: refs/heads/a\n", encoding="utf-8")
    assert git(root, "rev-parse", "HEAD") is not None
    assert read_work_tree(root / "docs") == NoWorkTree()


# ------------------------------------------------------ 6. the common directory is a repository's


@pytest.mark.parametrize("missing", ["objects", "refs"])
def test_a_git_directory_with_no_objects_or_no_refs_gives_no_repository(
    git, outer: Path, missing: str
):
    """Test 6 (G19): ``<common>/objects`` and ``<common>/refs`` must stat as
    directories: a ``.git`` with ``HEAD`` a sha and one of them missing, inside OUTER,
    is no repository (the unfixed reader read it as one; git walks on to OUTER).
    Control: OUTER read from its own ``docs``."""
    assert _remote(_read(outer / "docs")) == {
        "host": "github.com",
        "path": "example-org/OUTER",
    }
    docs = _inner(outer, None)
    dot_git = outer / "wt" / ".git"
    for name in ("objects", "refs"):
        if name != missing:
            (dot_git / name).mkdir(parents=True)
    (dot_git / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    assert _toplevel(git, docs) == outer.resolve()
    assert read_work_tree(docs) == NoWorkTree()


def test_a_repo_tool_git_directory_of_links_is_a_repository(git, tmp_path: Path):
    """Test 6's control (F12b, the repo tool's shape; the mutant that tests ``objects``
    and ``refs`` with ``lstat``): a ``.git`` directory whose ``config``, ``objects``,
    ``refs``, ``packed-refs``, ``hooks``, ``info`` and ``logs`` are links into a store,
    ``HEAD`` a regular file: a repository, its remote read through the link. Written by
    hand from a real repository, so no git version decides its shape."""
    root = _repository(git, tmp_path / "repo")
    git(root, "pack-refs", "--all")
    sha = git(root, "rev-parse", "HEAD")
    store = tmp_path / "store"
    shutil.move(str(root / ".git"), str(store))
    (root / ".git").mkdir()
    shutil.copy(store / "HEAD", root / ".git" / "HEAD")
    for name in ("config", "objects", "refs", "packed-refs", "hooks", "info", "logs"):
        if (store / name).exists():
            _symlink(
                root / ".git" / name, store / name, directory=(store / name).is_dir()
            )
    assert git(root, "rev-parse", "HEAD") == sha
    found = _read(root / "docs")
    assert found.commit == sha
    assert found.branch == "main"
    assert _remote(found) == REMOTE_REDUCED


# ------------------------------------------------------------- 7. no git directory on the way


@pytest.mark.parametrize("inside", [".git", ".git/docs"])
def test_a_source_directory_inside_a_git_directory_gives_no_repository(
    git, outer: Path, inside: str
):
    """Test 7 (G21): a directory between the start and the root (the start included)
    holding ``HEAD``, ``objects/`` and ``refs/`` gives no repository: a start inside
    ``<repo>/.git`` (the unfixed reader wrote ``repo_path`` ``.git/docs``). git gives
    the commit and refuses ``--show-toplevel``. Control: OUTER's ``docs``."""
    assert _read(outer / "docs").repo_path == "docs"
    directory = outer / inside
    directory.mkdir(exist_ok=True)
    assert git(directory, "rev-parse", "--show-toplevel", check=False) is None
    assert read_work_tree(directory) == NoWorkTree()


@pytest.mark.parametrize("inside", ["bare.git/docs", "bare.git"])
def test_a_source_directory_in_a_bare_repository_gives_no_repository(
    git, outer: Path, tmp_path: Path, inside: str
):
    """Test 7 (G22): inside a BARE repository nested in a work tree, no repository (the
    unfixed reader gave the enclosing work tree, ``repo_path`` through the bare
    directory; git gives the bare repository's commit). Control: the work tree's own
    ``docs``, the bare repository beside it, gives the work tree. git is asked with
    ``safe.bareRepository=all``, so that its answer does not hang on the build's
    default (``explicit`` in a git built with its 3.0 changes)."""
    other = _repository(git, tmp_path / "other")
    git(tmp_path, "clone", "-q", "--bare", str(other), str(outer / "bare.git"))
    directory = outer / inside
    directory.mkdir(exist_ok=True)
    bare_commit = git(directory, "-c", "safe.bareRepository=all", "rev-parse", "HEAD")
    assert bare_commit == git(other, "rev-parse", "HEAD")
    found = _read(outer / "docs")
    assert found.commit == git(outer, "rev-parse", "HEAD")
    assert _remote(found) == {"host": "github.com", "path": "example-org/OUTER"}
    assert read_work_tree(directory) == NoWorkTree()


# ------------------------------------------------------------- 8. the work tree is the root


@pytest.mark.parametrize("value", ["true", "maybe", "TRUE", "", None])
def test_core_bare_other_than_false_gives_no_repository(
    git, tmp_path: Path, value: str | None
):
    """Test 8 (G9, G20): the last ``core.bare`` of the main work tree's configuration
    must be ``false`` (ASCII-case-insensitive): ``true``, ``maybe``, an empty value and
    a key with no value (git reads that as true) give no repository (the unfixed
    reader read a work tree). Control: ``False``."""
    root = _repository(git, tmp_path / "repo")
    config = root / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    config.write_text(text + "[core]\n\tbare = False\n", encoding="utf-8")
    assert _read(root / "docs").commit == git(root, "rev-parse", "HEAD")
    line = "\tbare\n" if value is None else f"\tbare = {value}\n"
    config.write_text(text + "[core]\n" + line, encoding="utf-8")
    assert read_work_tree(root / "docs") == NoWorkTree()


def test_core_worktree_naming_another_directory_gives_no_repository(
    git, tmp_path: Path
):
    """Test 8 (G6): ``core.worktree`` in the main work tree's config naming a SIBLING
    gives no repository (git's work tree is the sibling; the unfixed reader took the
    directory holding ``.git``). Controls: the submodule (``test_a_submodule_is_its_own_
    work_tree``) and the value naming the root itself, relative and absolute."""
    root = _repository(git, tmp_path / "repo")
    (tmp_path / "sibling").mkdir()
    for value in ("..", str(root)):
        git(root, "config", "core.worktree", value)
        assert _read(root / "docs").repo_path == "docs"
    git(root, "config", "core.worktree", "../../sibling")
    assert _toplevel(git, root / ".git") == (tmp_path / "sibling").resolve()
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("spelling", ["the-gitdir", "core.worktree"])
def test_core_worktree_through_a_link_names_the_root(
    git, tmp_path: Path, spelling: str
):
    """Test 8's control (X1, X2; mutant m4, a comparison of path strings): "the root"
    is decided by identity (``os.path.samestat``), never by a path's text. A
    submodule whose ``.git`` names its git directory through a symbolic link to the
    superproject (X1), or whose ``core.worktree`` is absolute through that link (X2),
    is its own work tree: a string comparison would refuse both."""
    sub = _repository(git, tmp_path / "sub")
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "sub")
    link = tmp_path / "link"
    _symlink(link, top, directory=True)
    inside = top / "sub"
    modules = link / ".git" / "modules" / "sub"
    if spelling == "the-gitdir":
        (inside / ".git").write_text(f"gitdir: {modules}\n", encoding="utf-8")
    else:
        git(inside, "config", "core.worktree", str(link / "sub"))
    assert git(inside, "rev-parse", "HEAD") == git(sub, "rev-parse", "HEAD")
    found = _read(inside / "docs")
    assert found.commit == git(sub, "rev-parse", "HEAD")
    assert found.repo_path == "docs"


def _worktree_config(git, root: Path, value: str = "true") -> Path:
    git(root, "config", "extensions.worktreeConfig", value)
    return root / ".git" / "config.worktree"


def test_config_worktree_naming_another_work_tree_gives_no_repository(
    git, tmp_path: Path
):
    """Test 8 (rulings R-4, ``fx/c3/wtcfg2``): with ``extensions.worktreeConfig =
    true``, ``config.worktree`` is read after the common ``config``; a ``core.worktree``
    there naming another directory gives no repository (the unfixed reader never opened
    it and named a wrong work tree). Control: the same file naming the root itself."""
    root = _repository(git, tmp_path / "repo")
    (tmp_path / "elsewhere").mkdir()
    config_worktree = _worktree_config(git, root)
    config_worktree.write_text("[core]\n\tworktree = ..\n", encoding="utf-8")
    assert _read(root / "docs").repo_path == "docs"
    config_worktree.write_text("[core]\n\tworktree = ../../elsewhere\n", "utf-8")
    assert _toplevel(git, root / ".git") == (tmp_path / "elsewhere").resolve()
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("value", ["yes", "1", ""])
def test_worktree_config_neither_true_nor_false_gives_no_repository(
    git, tmp_path: Path, value: str
):
    """Test 8 (rulings R-7): ``extensions.worktreeConfig`` set to anything but
    ``true`` or ``false`` (ASCII-case-insensitive) gives no repository. Control:
    ``FALSE``, with a ``config.worktree`` whose contents would refuse: not read."""
    root = _repository(git, tmp_path / "repo")
    config_worktree = _worktree_config(git, root, "FALSE")
    config_worktree.write_text("[core]\n\tbare = true\n", encoding="utf-8")
    assert _read(root / "docs").repo_path == "docs"
    _worktree_config(git, root, value)
    assert read_work_tree(root / "docs") == NoWorkTree()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_an_unreadable_config_worktree_gives_no_repository(
    git, tmp_path: Path, how: str
):
    """Tests 3 and 8: ``config.worktree``, when selected, is read like any other file:
    one that cannot be read gives no repository. Control: absent, it is an empty
    file."""
    root = _repository(git, tmp_path / "repo")
    config_worktree = _worktree_config(git, root)
    assert not config_worktree.exists()
    assert _read(root / "docs").repo_path == "docs"
    config_worktree.write_text("[core]\n\tsparseCheckout = true\n", encoding="utf-8")
    if how == "stand-in":
        files = StandIn().fail("read", config_worktree, errno.EACCES)
        assert _where(files, root / "docs") == NoWorkTree()
    else:
        with _unreadable(config_worktree):
            assert read_work_tree(root / "docs") == NoWorkTree()


def test_a_config_that_breaks_the_grammar_gives_no_repository(git, tmp_path: Path):
    """Test 8: the work-tree configuration is read with rule 16's grammar; a file a
    line of which breaks it cannot say where the work tree is: no repository (git
    refuses the repository too: "bad config line"). Control: the line in a comment."""
    root = _repository(git, tmp_path / "repo")
    config = root / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    config.write_text(text + "# [core\n", encoding="utf-8")
    assert _read(root / "docs").repo_path == "docs"
    config.write_text(text + "[core\n", encoding="utf-8")
    assert git(root / "docs", "rev-parse", "HEAD", check=False) is None
    assert read_work_tree(root / "docs") == NoWorkTree()


# ------------------------------------------------------------------- 16.9 the remote


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param("[include]\n\tpath = more.conf\n", id="include"),
        pytest.param(
            '[includeIf "gitdir:/nowhere/"]\n\tpath = /nowhere/credentials.conf\n',
            id="includeIf",
        ),
    ],
)
def test_an_include_leaves_the_remote_out(git, tmp_path: Path, lines: str):
    """Rule 16.9 (rulings R-9; mutant m6): a file of the configuration that holds an
    ``[include]`` or ``[includeIf "..."]`` section with a ``path`` gives NO REMOTE,
    never no repository: the reader opens no file outside the git directory and
    evaluates no condition, and an included file can set the url. The cause is named
    for the writer's finding. Control: the same repository without it."""
    root = _repository(git, tmp_path / "repo")
    assert _remote(_read(root / "docs")) == REMOTE_REDUCED
    with (root / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(lines)
    found = _read(root / "docs")
    assert found.commit == git(root, "rev-parse", "HEAD")
    assert found.origin_url is None
    assert found.origin_dropped == "include"


@pytest.mark.parametrize(
    ("instead_of", "dropped"),
    [
        pytest.param("https://github.com/", "insteadOf", id="a-prefix"),
        pytest.param(REMOTE, "insteadOf", id="the-whole-url"),
        pytest.param("git@github.com:", None, id="not-a-prefix"),
        pytest.param("https://github.com/example-org/other", None, id="longer-path"),
    ],
)
def test_an_insteadof_prefix_of_the_url_leaves_the_remote_out(
    git, tmp_path: Path, instead_of: str, dropped: str | None
):
    """Rule 16.9: an ``insteadOf`` value of any ``url.<base>`` section that is a byte
    prefix of the url gives no remote (git rewrites the url to ``<base>``); one that is
    not a prefix changes nothing (GitHub's submodule line ``insteadOf =
    git@github.com:`` beside an https url: the remote is kept)."""
    root = _repository(git, tmp_path / "repo")
    git(root, "config", "url.https://mirror.example.org/.insteadOf", instead_of)
    found = _read(root / "docs")
    assert found.origin_dropped == dropped
    assert _remote(found) == (None if dropped else REMOTE_REDUCED)


@pytest.mark.parametrize("selected", ["true", "false"])
def test_the_url_is_read_from_config_worktree_when_it_is_selected(
    git, tmp_path: Path, selected: str
):
    """Rule 16.9: the url is read from the common ``config`` then ``config.worktree``
    as one sequence of items -- only when ``extensions.worktreeConfig`` is ``true``. An
    empty ``url`` there resets the list. Control: ``false``, the common url."""
    root = _repository(git, tmp_path / "repo")
    _worktree_config(git, root, selected).write_text(
        '[remote "origin"]\n\turl =\n\turl = https://gitlab.example.com/g/wt.git\n',
        encoding="utf-8",
    )
    found = _read(root / "docs")
    if selected == "true":
        # git before 2.46 reads the empty url as a url, not a reset: not asked
        assert _remote(found) == {"host": "gitlab.example.com", "path": "g/wt"}
    else:
        assert _remote(found) == REMOTE_REDUCED


# -------------------------------------------------------------- repo_path's spelling (R-8)


class _CaseFolding(StandIn):
    """A case-insensitive file system under ``base``, as Python sees APFS: a path
    spelled in any case reaches the stored entry, the strict resolution keeps the
    spelling given, and a listing shows the stored names."""

    def __init__(self, base: Path) -> None:
        super().__init__()
        self.base = str(base)

    def _fold(self, path: str) -> str:
        if not path.startswith(self.base + os.sep):
            return path
        folded = self.base
        for segment in path[len(self.base) + 1 :].split(os.sep):
            names = os.listdir(folded)
            if segment not in names:
                segment = next(
                    (n for n in names if n.lower() == segment.lower()), segment
                )
            folded = os.path.join(folded, segment)
        return folded

    def realpath(self, path: str) -> str:
        super().realpath(self._fold(path))
        return path

    def lstat(self, path: str) -> os.stat_result:
        return super().lstat(self._fold(path))

    def stat(self, path: str) -> os.stat_result:
        return super().stat(self._fold(path))

    def read(self, path: str) -> bytes:
        return super().read(self._fold(path))

    def listdir(self, path: str) -> list[str]:
        return super().listdir(self._fold(path))


def _case_insensitive(directory: Path) -> bool:
    return (directory.parent / directory.name.upper()).exists()


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_repo_path_is_spelled_as_the_file_system_stores_it(
    git, tmp_path: Path, how: str
):
    """Rulings R-8: on a case-insensitive file system, a start spelled in another case
    (``REPO/DOCS/Sub``) writes ``repo_path`` as stored (``docs/sub``), each segment
    re-spelled as its parent lists it (the unfixed reader wrote ``DOCS/Sub``, the given
    spelling, which another resolver does not keep). The stand-in folds case on every
    platform; the real construction needs a case-insensitive file system (macOS's APFS
    and Windows' NTFS by default; Linux's are case-sensitive)."""
    root = _repository(git, tmp_path / "repo")
    (root / "docs" / "sub").mkdir()
    start = tmp_path / "REPO" / "DOCS" / "Sub"
    if how == "stand-in":
        found = _where(_CaseFolding(tmp_path), start)
    else:
        if not _case_insensitive(root):
            pytest.skip("this file system is case-sensitive: REPO is another name")
        found = read_work_tree(start)
    assert isinstance(found, WorkTree), found
    assert found.repo_path == "docs/sub"
    assert found.commit == git(root, "rev-parse", "HEAD")


@pytest.mark.parametrize("how", ["stand-in", "real"])
def test_core_worktree_names_the_root_whatever_the_start_s_case(
    git, tmp_path: Path, how: str
):
    """Test 8's control (X5, X6; mutant m4b, a comparison of resolved path STRINGS): a
    submodule (``core.worktree = ../../../sub``) whose start is spelled in another case
    (``TOP/SUB/DOCS``) on a case-insensitive file system is its own work tree. Python's
    strict resolution keeps the spelling given, so the root's text and the resolved
    ``core.worktree``'s differ; their identity does not."""
    sub = _repository(git, tmp_path / "sub-up")
    top = _repository(git, tmp_path / "top")
    git(top, "submodule", "add", "-q", sub.as_uri(), "sub")
    start = tmp_path / "TOP" / "SUB" / "DOCS"
    if how == "stand-in":
        found = _where(_CaseFolding(tmp_path), start)
    else:
        if not _case_insensitive(top):
            pytest.skip("this file system is case-sensitive: TOP is another name")
        found = read_work_tree(start)
    assert isinstance(found, WorkTree), found
    assert found.commit == git(top / "sub", "rev-parse", "HEAD")
    assert found.repo_path == "docs"
