"""The files-only git reader of the draft needs.json "2a3" (``sphinx_needs._git``).

Every repository here is a real one, made in ``tmp_path`` by ``git`` (the TEST runs
``git``; the reader never does): a branch, a detached ``HEAD``, a shallow clone and a
linked work tree of it, a linked work tree, a submodule (a ``gitdir:`` file), a
``--separate-git-dir`` checkout (an absolute ``gitdir:``), packed refs, two remotes,
credentials in the remote, an unborn ``HEAD``, no repository at all, a ``config`` with an
inline comment and two ``url`` lines, an empty ``url`` that resets the list, a ``HEAD``
naming ``refs/heads/HEAD`` or ``refs/heads/``, a ``reftable`` repository, a symlinked
source directory, and ``GIT_DIR`` set. Where ``git`` itself answers the same question, the
reader's answer is held to it.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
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


@pytest.fixture
def git(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()

    def run(cwd: Path, *args: str) -> str:
        return subprocess.run(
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
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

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
        (root / ".git" / "refs" / "heads" / "HEAD").write_text(sha + "\n")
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


def test_the_reader_runs_no_process():
    """S3: no ``subprocess``, no ``os.system``/``os.popen``/``os.exec*``/``os.spawn*``."""
    tree = ast.parse(Path(_git.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        (node.module or "").partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert imported <= {"__future__", "os", "dataclasses", "pathlib"}
    called = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    }
    assert not {
        name
        for name in called
        if name in {"system", "popen"} or name.startswith(("exec", "spawn"))
    }
