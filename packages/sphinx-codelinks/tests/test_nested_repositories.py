# @Test suite for repositories nested below a source directory, TEST_NESTED_1, test, [IMPL_LNK_1]
"""A traced file's link names the repository the file is in (#2735).

A submodule, a nested clone or a linked work tree below ``src_dir`` is a repository of its
own: its files used to be linked with the enclosing repository's commit and a path that
commit does not hold. Every case here is one tree of real repositories, traced through
every route a link takes: a build's one-line need, multi-line need, a reference of a
directive's project and of a project no directive traces, and the three kinds of record of
``codelinks analyse``, with the project's pattern and with the link derived from a remote.
"""

import errno
import json
import os
import pickle
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from typer.testing import CliRunner

from sphinx_codelinks import cmd
from sphinx_codelinks.analyse import utils
from sphinx_codelinks.logger import _CliBackend
from sphinx_needs_testkit import build_warnings

_MakeApp = Callable[..., SphinxTestApp]

#: the pattern of the outer repository, which it names (as every pattern of the docs does)
PATTERN = "https://github.com/acme/fw/blob/{commit}/{path}#L{line}"
OUTER_REMOTE = "https://github.com/acme/fw.git"

_SHA = "0123456789abcdef" * 2 + "01234567"

#: the lines of :func:`_source`'s markers
ONE_LINE, REFERENCE, MULTI_LINE = 1, 4, 7

_TOML = """\
[needs]
id_regex = ".*"

[[needs.types]]
directive = "req"
title = "Requirement"
prefix = "R_"

[[needs.types]]
directive = "impl"
title = "Implementation"
prefix = "I_"

[codelinks]
set_remote_url = {remote}
set_local_url = {local}
remote_url_field = "remote_url"
local_url_field = "local_url"
"""

_PROJECT = """
[codelinks.projects.{name}]
remote_url_pattern = '{pattern}'
{extra}
[codelinks.projects.{name}.source_discover]
src_dir = "{src_dir}"
comment_type = "cpp"
{discover}
[codelinks.projects.{name}.analyse]
get_oneline_needs = true
get_multiline_needs = true
get_need_id_refs = true
{analyse}
"""


def _git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd``: no configuration but its own, and no transport but the file
    one (a relative submodule url would make git contact the outer remote's host)."""
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    command += ["-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]
    command += ["-c", "protocol.file.allow=always"]
    for transport in ("http", "https", "ssh", "git"):
        command += ["-c", f"protocol.{transport}.allow=never"]
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    result = subprocess.run(
        [*command, *args], cwd=cwd, check=True, capture_output=True, text=True, env=env
    )
    return result.stdout.strip()


def _source(name: str) -> str:
    """One marker of each kind: ``IMPL_<NAME>``, a reference to ``REQ_<NAME>`` and the
    block ``MULTI_<NAME>``."""
    upper = name.upper()
    return (
        f"// @Call of {name}, IMPL_{upper}, impl\nvoid {name}();\n\n"
        f"// @need-ids: REQ_{upper}\nvoid {name}_ref();\n\n"
        f"// @need impl: Block of {name}\n// :id: MULTI_{upper}\n// @endneed\n"
        f"void {name}_block();\n"
    )


def _write_source(repository: Path, name: str) -> None:
    (repository / "src").mkdir(parents=True, exist_ok=True)
    (repository / "src" / f"{name}.c").write_text(_source(name), encoding="utf-8")


def _commit(repository: Path, remote: str | None = None) -> str:
    """Commit all of ``repository``, made one (with ``remote``) if it is none yet."""
    if not (repository / ".git").exists():
        _git(repository, "init", "--quiet")
        if remote is not None:
            _git(repository, "remote", "add", "origin", remote)
    _git(repository, "add", "-A")
    _git(repository, "commit", "--quiet", "-m", "one")
    return _git(repository, "rev-parse", "HEAD")


def _clone(path: Path, name: str, remote: bool = True) -> str:
    """A repository of its own at ``path``, whose ``origin`` is ``acme/<name>``."""
    _write_source(path, name)
    return _commit(path, f"https://github.com/acme/{name}.git" if remote else None)


def _submodule(outer: Path, where: str, library: Path, name: str) -> None:
    """Add ``library`` as the submodule ``where`` of ``outer``, with a hosted origin."""
    _git(outer, "submodule", "--quiet", "add", str(library), where)
    _set_origin(outer / where, name)


def _git_directory(path: Path, head: str = "ref: refs/heads/main") -> Path:
    """The least git takes for a git directory, at ``path``."""
    for name in ("objects", "refs"):
        (path / name).mkdir(parents=True)
    (path / "HEAD").write_text(f"{head}\n", encoding="utf-8")
    return path


def _set_origin(work_tree: Path, name: str) -> None:
    _git(
        work_tree, "remote", "set-url", "origin", f"https://github.com/acme/{name}.git"
    )


def _projects(
    root: Path,
    *projects: dict[str, str],
    names: tuple[str, ...] = ("top", "lib"),
    remote: bool = True,
    local: bool = False,
    conf_extra: str = "",
    directives: str = ".. src-trace::\n   :project: code\n",
) -> Path:
    """The documentation of ``root``, tracing the whole of it (its ``docs``), or the
    given ``projects``. Without any: ``code``, traced by a directive, and ``scan``, which
    no directive traces and whose references go to ``scan_url``."""
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    projects = projects or (
        {"name": "code"},
        {"name": "scan", "extra": 'ref_url_field = "scan_url"'},
    )
    default = {
        "pattern": PATTERN,
        "extra": "",
        "src_dir": "..",
        "discover": "",
        "analyse": "",
    }
    toml = _TOML.format(remote=str(remote).lower(), local=str(local).lower())
    toml += "".join(_PROJECT.format_map({**default, **project}) for project in projects)
    (docs / "ubproject.toml").write_text(toml, encoding="utf-8")
    (docs / "conf.py").write_text(
        "project = 'probe'\nextensions = ['sphinx_needs', 'sphinx_codelinks']\n"
        "needs_from_toml = 'ubproject.toml'\nexclude_patterns = ['_build']\n"
        "needs_build_json = True\n" + conf_extra,
        encoding="utf-8",
    )
    requirements = "".join(
        f".. req:: Requirement {name}\n   :id: REQ_{name.upper()}\n\n" for name in names
    )
    (docs / "index.rst").write_text(
        f"Probe\n=====\n\n{requirements}{directives}", encoding="utf-8"
    )
    return docs


def _build(make_app: _MakeApp, docs: Path, **kwargs: Any) -> SphinxTestApp:
    app = make_app(srcdir=docs, **{"freshenv": True, **kwargs})
    app.build()
    return app


def _needs(app: SphinxTestApp) -> dict[str, dict[str, Any]]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"]


def _analyse(
    docs: Path,
    out: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    derived: bool = False,
    projects: tuple[str, ...] = ("code",),
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """``codelinks analyse`` of ``projects``: its records and its git warnings, as a
    build renders them. ``derived``: with remote URLs off, so each link comes from a
    remote."""
    out.mkdir(exist_ok=True)
    config = docs / "ubproject.toml"
    if derived:
        text = config.read_text(encoding="utf-8")
        config = docs / "derived.toml"
        config.write_text(
            text.replace("set_remote_url = true", "set_remote_url = false"),
            encoding="utf-8",
        )
    warnings: list[str] = []

    def record(
        _self: _CliBackend, _name: str, msg: str, subtype: str, _location: Any, /
    ) -> None:
        warnings.append(f"WARNING: {msg} [codelinks.{subtype}]")

    with monkeypatch.context() as patched:
        patched.setattr(_CliBackend, "warning", record)
        options = ["analyse", str(config), "--outdir", str(out)]
        for project in projects:
            options += ["--project", project]
        result = CliRunner().invoke(cmd.app, options)
    assert result.exit_code == 0, result.output
    content = json.loads((out / "marked_content.json").read_text(encoding="utf-8"))
    return content, warnings


@dataclass(frozen=True)
class _File:
    """One traced file, and what its links hold."""

    name: str
    pattern: str | None
    """Its link from the project's pattern, with ``{line}`` to fill; or none."""
    derived: str | None
    """Its link derived from a remote, likewise."""
    source: tuple[str, str, str | None]
    """The ``path``, ``root`` and ``commit`` of its multi-line record."""


@dataclass
class _Tree:
    files: list[_File]
    pattern_warnings: list[str] = field(default_factory=list)
    """A regular expression per warning, ``{project}`` to fill, where links are formed
    from the pattern."""
    derived_warnings: list[str] = field(default_factory=list)
    """The same, where links are derived."""


def _file(
    name: str,
    commit: str | None,
    path: str,
    *,
    pattern: bool,
    repository: str | None,
) -> _File:
    """A file at ``path`` of the repository at ``commit``, linked by the ``pattern`` or
    not, whose own ``repository`` is hosted at ``acme/<repository>``, or is not."""
    tail = f"blob/{commit}/{path}#L{{line}}"
    return _File(
        name,
        f"https://github.com/acme/fw/{tail}" if pattern else None,
        f"https://github.com/acme/{repository}/{tail}" if repository else None,
        (path, "git", commit),
    )


def _another(root: Path) -> str:
    """The warning for a repository the pattern does not name, as a regular expression."""
    at = root.resolve().as_posix()
    return "^" + (
        re.escape("WARNING: project '{project}': ")
        + re.escape(
            f"no remote links are written for the files of the repository at {at}: "
            "it is another repository or clone than the project's own, whose commits "
            "remote_url_pattern links to; "
            f"trace {at} as a project of its own, with its own remote_url_pattern, "
            "and exclude it from this one [codelinks.nested_repository]"
        )
        + "$"
    )


def _failed(root: Path, reason: str, subtype: str) -> str:
    """The warning for a repository that gives no commit (or no remote URL)."""
    at = root.resolve().as_posix()
    return "^" + (
        re.escape("WARNING: project '{project}': ")
        + reason
        + re.escape(
            f"; no remote links are written for the files below {at} [codelinks.{subtype}]"
        )
        + "$"
    )


def _assert_warnings(found: list[str], expected: list[str], *projects: str) -> None:
    """``found`` is each of ``expected`` once per project, and nothing else."""
    wanted = [
        text.replace(re.escape("{project}"), project)
        for project in projects
        for text in expected
    ]
    unmatched = [w for w in wanted if sum(bool(re.search(w, f)) for f in found) != 1]
    assert (unmatched, len(found)) == ([], len(wanted)), "\n".join(found)


# --------------------------------------------------------------------------- #
# The trees. Each writes its repositories below ``fw`` (whose own file is
# ``src/top.c``) and says what each file's links hold.
# --------------------------------------------------------------------------- #


def _outer(fw: Path, commit: str) -> _File:
    return _file("top", commit, "src/top.c", pattern=True, repository="fw")


def _one_repository(fw: Path) -> _Tree:
    """No nested repository: ``vendor/lib`` is a directory of the outer one."""
    _write_source(fw, "top")
    _write_source(fw / "vendor" / "lib", "lib")
    commit = _commit(fw, OUTER_REMOTE)
    lib = _file("lib", commit, "vendor/lib/src/lib.c", pattern=True, repository="fw")
    return _Tree([_outer(fw, commit), lib])


def _with_submodule(fw: Path) -> _Tree:
    library = fw.parent / "library"
    commit = _clone(library, "lib")
    _write_source(fw, "top")
    _commit(fw, OUTER_REMOTE)
    _submodule(fw, "vendor/lib", library, "lib")
    outer = _commit(fw)
    lib = _file("lib", commit, "src/lib.c", pattern=False, repository="lib")
    return _Tree([_outer(fw, outer), lib], [_another(fw / "vendor" / "lib")])


def _with_clone(fw: Path) -> _Tree:
    _write_source(fw, "top")
    outer = _commit(fw, OUTER_REMOTE)
    commit = _clone(fw / "vendor" / "lib", "lib")
    lib = _file("lib", commit, "src/lib.c", pattern=False, repository="lib")
    return _Tree([_outer(fw, outer), lib], [_another(fw / "vendor" / "lib")])


def _with_submodule_in_a_submodule(fw: Path) -> _Tree:
    deep_library, library = fw.parent / "deep", fw.parent / "library"
    deep_commit = _clone(deep_library, "deep")
    _clone(library, "lib")
    _submodule(library, "sub/deep", deep_library, "deep")
    commit = _commit(library)
    _write_source(fw, "top")
    _commit(fw, OUTER_REMOTE)
    _submodule(fw, "vendor/lib", library, "lib")
    _git(fw / "vendor" / "lib", "submodule", "--quiet", "update", "--init")
    _set_origin(fw / "vendor" / "lib" / "sub" / "deep", "deep")
    outer = _commit(fw)
    lib = _file("lib", commit, "src/lib.c", pattern=False, repository="lib")
    deep = _file("deep", deep_commit, "src/deep.c", pattern=False, repository="deep")
    nested = fw / "vendor" / "lib"
    return _Tree(
        [_outer(fw, outer), lib, deep],
        [_another(nested), _another(nested / "sub" / "deep")],
    )


def _with_linked_work_tree(fw: Path) -> _Tree:
    """A work tree of the SAME repository, at a commit of its own: the pattern names its
    repository too, so its files keep their link, with that commit and their path."""
    _write_source(fw, "top")
    outer = _commit(fw, OUTER_REMOTE)
    work_tree = fw / "vendor" / "lib"
    _git(fw, "worktree", "add", "--quiet", "-b", "side", str(work_tree))
    _git(work_tree, "rm", "-r", "--quiet", ".")
    _write_source(work_tree, "lib")
    _git(work_tree, "add", "-A")
    _git(work_tree, "commit", "--quiet", "-m", "side")
    commit = _git(work_tree, "rev-parse", "HEAD")
    lib = _file("lib", commit, "src/lib.c", pattern=True, repository="fw")
    return _Tree([_outer(fw, outer), lib])


def _without_a_remote(fw: Path) -> _Tree:
    _write_source(fw, "top")
    outer = _commit(fw, OUTER_REMOTE)
    nested = fw / "vendor" / "lib"
    commit = _clone(nested, "lib", remote=False)
    lib = _file("lib", commit, "src/lib.c", pattern=False, repository=None)
    config = nested.resolve() / ".git" / "config"
    reason = re.escape(f"remote-url is not found in {config}")
    return _Tree(
        [_outer(fw, outer), lib],
        [_another(nested)],
        [_failed(nested, reason, "git_remote")],
    )


def _without_a_commit(fw: Path, reason: Callable[[Path], str], subtype: str) -> _Tree:
    """The tree of a nested repository that gives no commit, already written."""
    _write_source(fw, "top")
    outer = _commit_outer_only(fw)
    nested = fw / "vendor" / "lib"
    lib = _file("lib", None, "src/lib.c", pattern=False, repository=None)
    warning = _failed(nested, reason(nested.resolve() / ".git"), subtype)
    return _Tree([_outer(fw, outer), lib], [warning], [warning])


def _commit_outer_only(fw: Path) -> str:
    _git(fw, "init", "--quiet")
    _git(fw, "remote", "add", "origin", OUTER_REMOTE)
    _git(fw, "add", "src", "docs")
    _git(fw, "commit", "--quiet", "-m", "one")
    return _git(fw, "rev-parse", "HEAD")


def _with_an_unreadable_ref(fw: Path) -> _Tree:
    """The branch ``HEAD`` names is a directory: unreadable for root, and on Windows,
    too."""
    nested = fw / "vendor" / "lib"
    _clone(nested, "lib")
    ref = nested / ".git" / "refs" / "heads" / "main"
    ref.unlink()
    ref.mkdir()
    return _without_a_commit(
        fw,
        lambda git: (
            re.escape(f"{git / 'refs' / 'heads' / 'main'} cannot be read (") + r".*\)"
        ),
        "git_ref",
    )


def _unborn(fw: Path) -> _Tree:
    nested = fw / "vendor" / "lib"
    _write_source(nested, "lib")
    _git(nested, "init", "--quiet")
    _git(nested, "remote", "add", "origin", "https://github.com/acme/lib.git")
    return _without_a_commit(
        fw,
        lambda git: re.escape(f"{git}: no commit is found for the branch HEAD names"),
        "git_ref",
    )


def _with_a_dangling_gitfile(fw: Path) -> _Tree:
    """A submodule whose git directory is gone (a copy of the tree without it)."""
    nested = fw / "vendor" / "lib"
    _write_source(nested, "lib")
    (nested / ".git").write_text("gitdir: ../../.git/modules/gone\n", encoding="utf-8")
    return _without_a_commit(
        fw, lambda git: re.escape(f"{git} names no git directory"), "git_head"
    )


def _with_an_empty_git_directory(fw: Path) -> _Tree:
    """``vendor/lib/.git`` is a directory git does not take for a git directory: the
    outer repository tracks the files, and nothing nested is there."""
    tree = _one_repository(fw)
    (fw / "vendor" / "lib" / ".git").mkdir()
    return tree


def _with_an_empty_git_directory_in_a_submodule(fw: Path) -> _Tree:
    """The same inside a submodule, whose files they are."""
    library = fw.parent / "library"
    _write_source(library / "deep", "deep")
    commit = _clone(library, "lib")
    _write_source(fw, "top")
    _commit(fw, OUTER_REMOTE)
    _submodule(fw, "vendor/lib", library, "lib")
    outer = _commit(fw)
    nested = fw / "vendor" / "lib"
    (nested / "deep" / ".git").mkdir()
    lib = _file("lib", commit, "src/lib.c", pattern=False, repository="lib")
    deep = _file("deep", commit, "deep/src/deep.c", pattern=False, repository="lib")
    return _Tree([_outer(fw, outer), lib, deep], [_another(nested)])


TREES: dict[str, Callable[[Path], _Tree]] = {
    "one-repository": _one_repository,
    "submodule": _with_submodule,
    "nested-clone": _with_clone,
    "submodule-in-a-submodule": _with_submodule_in_a_submodule,
    "linked-work-tree": _with_linked_work_tree,
    "no-remote": _without_a_remote,
    "unreadable-ref": _with_an_unreadable_ref,
    "unborn": _unborn,
    "dangling-gitfile": _with_a_dangling_gitfile,
    "empty-git-directory": _with_an_empty_git_directory,
    "empty-git-directory-in-a-submodule": _with_an_empty_git_directory_in_a_submodule,
}


def _line(link: str | None, line: int) -> str | None:
    return None if link is None else link.format(line=line)


@pytest.mark.parametrize("tree", TREES.values(), ids=TREES)
def test_a_build_links_each_file_to_its_own_repository(
    tree: Callable[[Path], _Tree], tmp_path: Path, make_app: _MakeApp
) -> None:
    """The four routes of a build: a created one-line need and multi-line need, a
    reference in a directive's scope and one of a project no directive traces."""
    fw = tmp_path / "fw"
    names = ("top", "lib", "deep")
    docs = _projects(fw, names=names)
    expected = tree(fw)

    app = _build(make_app, docs)

    needs = _needs(app)
    found = {
        file.name: (
            needs[f"IMPL_{file.name.upper()}"]["remote_url"],
            needs[f"MULTI_{file.name.upper()}"]["remote_url"],
            needs[f"REQ_{file.name.upper()}"]["code_url"],
            needs[f"REQ_{file.name.upper()}"]["scan_url"],
        )
        for file in expected.files
    }
    assert found == {
        file.name: (
            _line(file.pattern, ONE_LINE),
            _line(file.pattern, MULTI_LINE),
            [_line(file.pattern, REFERENCE)] if file.pattern else None,
            [_line(file.pattern, REFERENCE)] if file.pattern else None,
        )
        for file in expected.files
    }
    _assert_warnings(build_warnings(app), expected.pattern_warnings, "code", "scan")


@pytest.mark.parametrize("derived", [False, True], ids=["pattern", "derived"])
@pytest.mark.parametrize("tree", TREES.values(), ids=TREES)
def test_analyse_links_each_file_to_its_own_repository(
    tree: Callable[[Path], _Tree],
    derived: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The three kinds of record of ``codelinks analyse``, both forms of the link, and
    what a multi-line record says about where its file is."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    expected = tree(fw)

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=derived)

    found: dict[str, dict[str, str | None]] = {}
    sources = {}
    for record in content["code"]:
        name = Path(record["filepath"]).stem
        found.setdefault(name, {})[record["type"]] = record["remote_url"]
        if "source" in record:
            source = record["source"]
            sources[name] = (source["path"], source["root"], source["commit"])
    links = {
        file.name: file.derived if derived else file.pattern for file in expected.files
    }
    assert found == {
        name: {
            "need": _line(link, ONE_LINE),
            "need-id-refs": _line(link, REFERENCE),
            "multiline-need": _line(link, MULTI_LINE),
        }
        for name, link in links.items()
    }
    assert sources == {file.name: file.source for file in expected.files}
    _assert_warnings(
        warnings,
        expected.derived_warnings if derived else expected.pattern_warnings,
        "code",
    )


# --------------------------------------------------------------------------- #
# The project's own repository: found as ever, and what a configured one means
# --------------------------------------------------------------------------- #


def _records(content: list[dict[str, Any]]) -> dict[str, str | None]:
    """The link of each file's one-line need, by the file's name."""
    return {
        Path(record["filepath"]).stem: record["remote_url"]
        for record in content
        if record["type"] == "need"
    }


@pytest.mark.parametrize("own", ["unborn", "none"])
def test_a_project_without_a_commit_of_its_own_above_a_nested_repository(
    own: str, tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The project's own repository has no commit, or there is none: its files get no
    link and its one message, as ever. A pattern names that repository, so it gives a
    nested one's files none either, which is said only where the project has a repository;
    a link derived from a remote needs the nested repository alone."""
    fw = tmp_path / "fw"
    docs = _projects(fw, {"name": "code"})
    _write_source(fw, "top")
    if own == "unborn":
        _git(fw, "init", "--quiet")
        _git(fw, "remote", "add", "origin", OUTER_REMOTE)
    nested = fw / "vendor" / "lib"
    commit = _clone(nested, "lib")
    if own == "unborn":
        ref = fw.resolve() / ".git" / "refs" / "heads" / "main"
        own_message = re.escape(f"WARNING: {ref} does not exist [codelinks.git_ref]")
    else:
        own_message = "git root is not found in the parent of "
    nested_messages = [_another(nested)] if own == "unborn" else []

    app = _build(make_app, docs)

    needs = _needs(app)
    assert needs["IMPL_TOP"]["remote_url"] is None
    assert needs["IMPL_LIB"]["remote_url"] is None
    assert needs["REQ_LIB"]["code_url"] is None
    _assert_warnings(build_warnings(app), [own_message, *nested_messages], "code")

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=True)
    link = f"https://github.com/acme/lib/blob/{commit}/src/lib.c#L{ONE_LINE}"
    assert _records(content["code"]) == {"top": None, "lib": link}
    sources = [r["source"] for r in content["code"] if r["type"] == "multiline-need"]
    where = [(source["path"], source["root"], source["commit"]) for source in sources]
    root = "git" if own == "unborn" else "src_dir"
    assert sorted(where) == [("src/lib.c", "git", commit), ("src/top.c", root, None)]
    assert len(warnings) == 1, warnings
    assert "nested_repository" not in warnings[0]


@pytest.mark.parametrize("git_root", ["", 'git_root = ".."'], ids=["unset", "outer"])
def test_a_configured_git_root_is_the_projects_own_repository(
    git_root: str, tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``git_root`` says which repository ``src_dir`` is in, and nothing about one
    nested below it: naming the outer root gives what leaving it unset does."""
    fw = tmp_path / "fw"
    docs = _projects(
        fw, {"name": "code", "analyse": git_root}, names=("top", "lib", "other")
    )
    expected = _with_linked_work_tree(fw)
    links = {file.name: _line(file.pattern, ONE_LINE) for file in expected.files}
    other = fw / "vendor" / "other"
    commit = _clone(other, "other")
    links["other"] = None

    app = _build(make_app, docs)

    needs = _needs(app)
    assert {
        name: needs[f"IMPL_{name.upper()}"]["remote_url"] for name in links
    } == links
    _assert_warnings(build_warnings(app), [_another(other)], "code")

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=True)
    links["other"] = f"https://github.com/acme/other/blob/{commit}/src/other.c#L1"
    assert _records(content["code"]) == links
    assert warnings == []


def test_a_git_root_above_a_src_dir_inside_the_nested_repository_wins(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """At and above ``src_dir`` nothing changed: a ``git_root`` naming the outer root
    still overrides the nearer work tree a ``src_dir`` inside the nested one is in."""
    fw = tmp_path / "fw"
    project = {"name": "code", "src_dir": "../vendor/lib/src"}
    docs = _projects(fw, {**project, "analyse": 'git_root = ".."'})
    outer = _with_clone(fw).files[0].source[2]

    app = _build(make_app, docs)

    assert build_warnings(app) == []
    assert _needs(app)["IMPL_LIB"]["remote_url"] == PATTERN.format(
        commit=outer, path="vendor/lib/src/lib.c", line=ONE_LINE
    )


# --------------------------------------------------------------------------- #
# Links in the file system
# --------------------------------------------------------------------------- #


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except OSError as error:  # Windows without the privilege
        pytest.skip(f"no symbolic links here: {error}")


def test_a_file_link_into_the_nested_repository_is_where_it_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A link in the outer repository to a file of the nested one is that file: traced
    once, and linked to the nested repository."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    lib = _with_clone(fw).files[1]
    _symlink(fw / "src" / "alias.c", Path("..", "vendor", "lib", "src", "lib.c"))

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=True)

    links = [r["remote_url"] for r in content["code"] if r["type"] == "need"]
    assert links.count(_line(lib.derived, ONE_LINE)) == 1
    assert len(links) == 2
    assert warnings == []


def test_a_link_to_a_repository_outside_the_source_directory_is_not_traced(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """As before: a file that resolves outside ``src_dir`` is not traced, whatever
    repository it is in, and its warning is discovery's."""
    fw = tmp_path / "fw"
    docs = _projects(fw, {"name": "code"})
    _write_source(fw, "top")
    _commit(fw, OUTER_REMOTE)
    _clone(tmp_path / "library", "lib")
    _symlink(fw / "src" / "alias.c", tmp_path / "library" / "src" / "lib.c")

    app = _build(make_app, docs)

    assert "IMPL_LIB" not in _needs(app)
    warnings = build_warnings(app)
    assert len(warnings) == 1, warnings
    assert "codelinks.outside_src_dir" in warnings[0]


# --------------------------------------------------------------------------- #
# Two projects over one tree
# --------------------------------------------------------------------------- #


_LIB_PATTERN = "https://github.com/acme/lib/blob/{commit}/{path}#L{line}"


@pytest.mark.parametrize("outer", ["aaa", "zzz"])
@pytest.mark.parametrize("local", [False, True], ids=["remote-only", "with-local"])
def test_a_local_link_gives_way_to_the_remote_one_of_another_project(
    outer: str, local: bool, tmp_path: Path, make_app: _MakeApp
) -> None:
    """A second project on the nested repository, not excluded from the first: they
    trace one file under two roots, and the project whose pattern names the repository
    is the one that gives its reference a remote link. The other's local link is what a
    file without one gets, so it is left out, whichever name sorts first."""
    fw = tmp_path / "fw"
    docs = _projects(
        fw,
        {"name": outer},
        {"name": "lib", "src_dir": "../vendor/lib", "pattern": _LIB_PATTERN},
        local=local,
        directives=f".. src-trace::\n   :project: {outer}\n",
    )
    lib = _with_clone(fw).files[1]

    app = _build(make_app, docs)

    assert _needs(app)["REQ_LIB"]["code_url"] == [_line(lib.derived, REFERENCE)]
    _assert_warnings(build_warnings(app), [_another(fw / "vendor" / "lib")], outer)


def test_two_projects_without_git_keep_their_two_local_links(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """As before: outside any repository, two projects whose ``src_dir`` is one below
    the other's trace one file, and each copies it to a place of its own, so the
    reference has two links."""
    fw = tmp_path / "fw"
    docs = _projects(
        fw,
        {"name": "aaa"},
        {"name": "zzz", "src_dir": "../src"},
        remote=False,
        local=True,
    )
    (docs / "index.rst").write_text(
        "Probe\n=====\n\n.. req:: Top\n   :id: REQ_TOP\n", encoding="utf-8"
    )
    _write_source(fw, "top")

    app = _build(make_app, docs)

    assert _needs(app)["REQ_TOP"]["code_url"] == [
        f"fw/src/top.c#L{REFERENCE}",
        f"src/top.c#L{REFERENCE}",
    ]


@pytest.mark.parametrize("outer", ["aaa", "zzz"])
def test_a_git_root_set_to_the_enclosing_repository_adds_its_link(
    outer: str, tmp_path: Path, make_app: _MakeApp
) -> None:
    """As before: two projects trace the nested repository itself, and one sets
    ``git_root`` to the enclosing one, which overrides its own look-up. Its link is a
    remote one of another text, so the reference has both, in the order of their paths,
    whichever project sorts first: the working one is never hidden."""
    fw = tmp_path / "fw"
    docs = _projects(
        fw,
        {"name": outer, "src_dir": "../vendor/lib", "analyse": 'git_root = ".."'},
        {"name": "lib", "src_dir": "../vendor/lib", "pattern": _LIB_PATTERN},
        directives="text\n",
    )
    top, lib = _with_clone(fw).files

    app = _build(make_app, docs)

    assert _needs(app)["REQ_LIB"]["code_url"] == [
        _line(lib.derived, REFERENCE),
        PATTERN.format(
            commit=top.source[2], path="vendor/lib/src/lib.c", line=REFERENCE
        ),
    ]


def test_the_documented_cure(
    tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recipe of the documentation (``nested_repositories``), taken from its page:
    a second project on the nested repository, excluded from the first. Every link is
    right, and nothing is warned about."""
    page = Path(__file__).parents[1] / "docs" / "components" / "configuration.rst"
    section = page.read_text(encoding="utf-8").split(".. _`nested_repositories`:")[1]
    recipe = section.split(".. code-block:: toml\n\n")[1]
    toml = re.split(r"\n(?=\S)", recipe, maxsplit=1)[0]
    toml = "\n".join(line.removeprefix("   ") for line in toml.splitlines())
    fw = tmp_path / "fw"
    docs = _projects(
        fw,
        directives=".. src-trace::\n   :project: firmware\n\n"
        ".. src-trace::\n   :project: lib\n",
    )
    config = docs / "ubproject.toml"
    needs_tables = config.read_text(encoding="utf-8").split("[codelinks]")[0]
    config.write_text(needs_tables + toml, encoding="utf-8")
    top, lib = _with_submodule(fw).files

    app = _build(make_app, docs)

    assert build_warnings(app) == []
    needs = _needs(app)
    found = [needs["IMPL_TOP"]["remote-url"], needs["IMPL_LIB"]["remote-url"]]
    assert found == [_line(top.derived, ONE_LINE), _line(lib.derived, ONE_LINE)]
    assert needs["REQ_LIB"]["code_url"] == [_line(lib.derived, REFERENCE)]

    content, warnings = _analyse(
        docs, tmp_path / "out", monkeypatch, projects=("firmware", "lib")
    )
    assert _records(content["firmware"]) == {"top": _line(top.derived, ONE_LINE)}
    assert _records(content["lib"]) == {"lib": _line(lib.derived, ONE_LINE)}
    assert warnings == []


# --------------------------------------------------------------------------- #
# What is left out, and what is said
# --------------------------------------------------------------------------- #


def test_a_nested_file_without_a_link_falls_back_to_its_local_url(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """With local URLs on, a reference in a nested file, which has no remote link, gets
    the local one, and the page it names is written; a file of the project's own
    repository keeps its remote link and has no page for its reference alone."""
    fw = tmp_path / "fw"
    docs = _projects(fw, {"name": "code"}, local=True, directives="text\n")
    top = _with_clone(fw).files[0]

    app = _build(make_app, docs)

    needs = _needs(app)
    assert needs["REQ_TOP"]["code_url"] == [_line(top.pattern, REFERENCE)]
    assert needs["REQ_LIB"]["code_url"] == [f"fw/vendor/lib/src/lib.c#L{REFERENCE}"]
    assert Path(app.outdir, "fw", "vendor", "lib", "src", "lib.html").is_file()
    assert not Path(app.outdir, "fw", "src", "top.html").exists()


def test_a_link_the_author_wrote_stays(tmp_path: Path, make_app: _MakeApp) -> None:
    """A reference that gives no link leaves the field as the author wrote it, whatever
    the value looks like, on a first build and on one that reads a document again; a
    need another file references keeps that link alone."""
    fw = tmp_path / "fw"
    docs = _projects(fw, {"name": "code"}, {"name": "other", "pattern": _LIB_PATTERN})
    typed = {
        "REQ_PLAIN": "https://example.invalid/notes",
        "REQ_LIB": PATTERN.format(commit=_SHA, path="typed.c", line=9),
        "REQ_OTHER": _LIB_PATTERN.format(commit=_SHA, path="typed.c", line=9),
        "REQ_TOP": None,
    }
    text = "Probe\n=====\n\n"
    for need_id, url in typed.items():
        option = f"   :code_url: {url}\n" if url else ""
        text += f".. req:: {need_id}\n   :id: {need_id}\n{option}\n"
    index = docs / "index.rst"
    index.write_text(f"{text}.. src-trace::\n   :project: code\n", encoding="utf-8")
    top = _with_clone(fw).files[0]
    lib = fw / "vendor" / "lib" / "src" / "lib.c"
    lib.write_text(f"// @need-ids: {', '.join(typed)}\n", encoding="utf-8")
    expected = {need_id: [url] for need_id, url in typed.items()}
    expected["REQ_TOP"] = [_line(top.pattern, REFERENCE)]

    def values(app: SphinxTestApp) -> dict[str, Any]:
        needs = _needs(app)
        return {need_id: needs[need_id]["code_url"] for need_id in typed}

    app = _build(make_app, docs)
    assert values(app) == expected
    _assert_warnings(
        build_warnings(app), [_another(fw / "vendor" / "lib")], "code", "other"
    )

    # nothing changed; a document read again; a source of the nested repository
    assert values(_build(make_app, docs, freshenv=False)) == expected
    index.write_text(index.read_text(encoding="utf-8") + "\nmore\n", encoding="utf-8")
    assert values(_build(make_app, docs, freshenv=False)) == expected
    lib.write_text(f"\n{lib.read_text(encoding='utf-8')}", encoding="utf-8")
    assert values(_build(make_app, docs, freshenv=False)) == expected


def _many(fw: Path) -> tuple[Path, Path]:
    """Two nested clones of three files in two directories each, beside the outer
    repository's own file."""
    _write_source(fw, "top")
    _commit(fw, OUTER_REMOTE)
    first, second = fw / "one", fw / "vendor" / "two"
    for root, names in ((first, ("a", "b")), (second, ("c", "d"))):
        for name in names:
            _write_source(root, name)
        # and a second directory beside src, with a reference
        (root / "more").mkdir()
        (root / "more" / "more.c").write_text(
            "// @need-ids: REQ_TOP\nvoid more();\n", encoding="utf-8"
        )
        _commit(root, f"https://github.com/acme/{root.name}.git")
    return first, second


_MANY = ("top", "a", "b", "c", "d")
_MANY_DIRECTIVES = "".join(
    f".. src-trace::\n   :project: code\n   :file: {path}\n\n"
    for path in (
        "src/top.c",
        "one/src/a.c",
        "vendor/two/src/c.c",
        "one/src/b.c",
        "vendor/two/src/d.c",
    )
)


def test_each_nested_repository_is_one_warning_per_project(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """Two nested repositories of several files, one directive per file, and a project
    no directive traces: two warnings for each project, not one per file or directive."""
    fw = tmp_path / "fw"
    docs = _projects(fw, names=_MANY, directives=_MANY_DIRECTIVES)
    first, second = _many(fw)

    app = _build(make_app, docs)

    _assert_warnings(
        build_warnings(app), [_another(first), _another(second)], "code", "scan"
    )


def _counted(monkeypatch: pytest.MonkeyPatch, *names: str) -> dict[str, list[Path]]:
    """The directory of each call of these readers from now on, by the reader's name."""
    calls: dict[str, list[Path]] = {name: [] for name in names}

    def counted(name: str) -> Callable[[Path], Any]:
        original = getattr(utils, name)

        def wrapper(path: Path) -> Any:
            calls[name].append(path)
            return original(path)

        return wrapper

    for name in names:
        monkeypatch.setattr(utils, name, counted(name))
    return calls


def test_a_nested_remote_is_read_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The derived link needs each nested repository's remote: read once, not per
    marker."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    nested = [root.resolve() for root in _many(fw)]
    calls = _counted(monkeypatch, "_read_nested_remote_url")

    _analyse(docs, tmp_path / "out", monkeypatch, derived=True)

    assert sorted(calls["_read_nested_remote_url"]) == nested


def test_each_directory_and_repository_is_looked_at_once_per_build(
    tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cost, in counts: one look per directory below ``src_dir`` and one reading per
    repository, over six analyses (five directives and a scan) of two projects."""
    fw = tmp_path / "fw"
    docs = _projects(fw, names=_MANY, directives=_MANY_DIRECTIVES)
    first, second = _many(fw)
    calls = _counted(
        monkeypatch,
        "_is_work_tree",
        "_is_git_directory",
        "_read_nested_repository",
        "_read_nested_remote_url",
        "_read_current_rev",
        "_read_common_dir",
    )
    _build(make_app, docs)

    root = fw.resolve()
    nested = [root / "one", root / "vendor" / "two"]
    assert [first.resolve(), second.resolve()] == nested
    assert sorted(calls["_is_work_tree"]) == sorted(
        [
            root / "src",
            *(path / "src" for path in nested),
            *(path / "more" for path in nested),
            *nested,
        ]
    )
    # what a `.git` directory holds is asked only where one is
    assert sorted(calls["_is_git_directory"]) == [path / ".git" for path in nested]
    assert sorted(calls["_read_nested_repository"]) == nested
    # a pattern needs no remote
    assert calls["_read_nested_remote_url"] == []
    # each project reads its own repository, as ever
    assert sorted(calls["_read_current_rev"]) == sorted([root, root, *nested])
    assert sorted(calls["_read_common_dir"]) == sorted([root, *nested])


def _refused(root: Path, reason: str) -> str:
    """The warning for a nested repository whose remote gives no link."""
    at = root.resolve().as_posix()
    return "^" + (
        re.escape("WARNING: project '{project}': ")
        + re.escape(
            f"{reason}; no remote links are written for the files below {at}: trace {at} as a project of its own, with its own "
            "remote_url_pattern and set_remote_url = true, and exclude it from this one "
            "[codelinks.git_host]"
        )
        + "$"
    )


def test_a_second_build_of_one_process_reads_the_repositories_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """What the repositories said is kept for one build: the next one of the same
    environment (``sphinx-autobuild`` within a process) links a file edited since to the
    commit of now, and warns again."""
    fw = tmp_path / "fw"
    docs = _projects(fw, {"name": "code"}, names=("top", "lib", "other"))
    _with_linked_work_tree(fw)
    other = fw / "vendor" / "other"
    _clone(other, "other")
    app = _build(make_app, docs)
    _assert_warnings(build_warnings(app), [_another(other)], "code")
    before = _needs(app)["IMPL_LIB"]["remote_url"]

    lib = fw / "vendor" / "lib"
    (lib / "src" / "lib.c").write_text("\n" + _source("lib"), encoding="utf-8")
    commit = _commit(lib)
    app._warning.truncate(0)
    app._warning.seek(0)
    app.build()

    after = PATTERN.format(commit=commit, path="src/lib.c", line=ONE_LINE + 1)
    assert _needs(app)["IMPL_LIB"]["remote_url"] == after != before
    _assert_warnings(build_warnings(app), [_another(other)], "code")


def test_an_unsupported_host_of_a_nested_remote_is_that_repositorys_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No link is derived for a nested repository's host: one warning per repository,
    two on one host included, which names it and never advises the project's own
    pattern (that would take the link of ``ok`` away). The project's own remote, on such
    a host too, keeps its one warning, though the files' repositories interleave."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    _write_source(fw, "top")
    _write_source(fw / "z", "last")
    _commit(fw, "https://own.example.org/acme/fw.git")
    for name, remote in (
        ("a", "https://one.example.org/acme/a.git"),
        ("b", "https://oauth2:secret@one.example.org/acme/b.git"),
        ("c", "http://github.com/acme/c.git"),
        ("ok", "https://github.com/acme/ok.git"),
    ):
        _write_source(fw / name, name)
        commit = _commit(fw / name, remote)

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=True)

    assert _records(content["code"]) == {
        **dict.fromkeys(("top", "last", "a", "b", "c")),
        "ok": f"https://github.com/acme/ok/blob/{commit}/src/ok.c#L{ONE_LINE}",
    }
    own = [warning for warning in warnings if "set the project's" in warning]
    assert len(own) == 1, warnings
    assert own[0].startswith("WARNING: Unsupported Git host: own.example.org;")
    warnings.remove(own[0])
    host = "Unsupported Git host: one.example.org"
    form = "The remote URL's form is not one a link is derived from (host github.com)"
    expected = [_refused(fw / "a", host), _refused(fw / "b", host)]
    _assert_warnings(warnings, [*expected, _refused(fw / "c", form)], "code")
    assert "secret" not in "".join(warnings)


@pytest.mark.parametrize(
    "case", ["remote-urls-off", "pattern-unfilled", "no-marker", "suppressed"]
)
def test_nothing_is_said_where_no_link_was_left_out(
    case: str, tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No warning about a nested repository with remote URLs off, for a pattern that
    cannot be filled (whose own one warning it is) or for one without a marker, though
    each multi-line record still reads its commit; and one code silences them."""
    fw = tmp_path / "fw"
    pattern = "https://h/{rev}/{path}" if case == "pattern-unfilled" else PATTERN
    docs = _projects(
        fw,
        {"name": "code", "pattern": pattern},
        remote=case != "remote-urls-off",
        conf_extra='suppress_warnings = ["codelinks.nested_repository"]\n'
        if case == "suppressed"
        else "",
    )
    tree = _with_clone(fw)
    if case == "no-marker":
        (fw / "vendor" / "lib" / "src" / "lib.c").write_text(
            "void lib();\n", encoding="utf-8"
        )

    app = _build(make_app, docs)

    expected = ["remote_url_pattern uses the unknown placeholder {rev}"]
    expected = expected if case == "pattern-unfilled" else []
    warnings = build_warnings(app)
    assert len(warnings) == len(expected), warnings
    assert all(text in w for text, w in zip(expected, warnings, strict=True))

    if case == "pattern-unfilled":
        content, warnings = _analyse(docs, tmp_path / "out", monkeypatch)
        assert len(warnings) == 1, warnings
        assert "codelinks.remote_url_pattern" in warnings[0]
        assert [
            record["source"]["commit"]
            for record in content["code"]
            if record["type"] == "multiline-need"
        ] == [file.source[2] for file in tree.files]


def _damage(git_dir: Path, damage: str) -> None:
    ref = git_dir / "refs" / "heads" / "main"
    if damage == "commondir-bytes":
        (git_dir / "commondir").write_bytes(b"\xff\xfe")
    elif damage == "commondir-directory":
        (git_dir / "commondir").mkdir()
    elif damage == "config":
        (git_dir / "config").write_text("token=secret\n", encoding="utf-8")
    elif damage == "no-url":
        (git_dir / "config").write_text('[remote "origin"]\nurl\n', encoding="utf-8")
    elif damage == "no-config":
        (git_dir / "config").unlink()
    elif damage == "empty-ref":
        ref.write_text("", encoding="utf-8")
    elif damage == "text-for-a-commit":
        # it starts as a commit does
        ref.write_text(f"{'a' * 40}\na secret\n", encoding="utf-8")
    elif damage == "head-names-a-file-outside":
        outside = git_dir.parents[3] / "outside"
        outside.write_text("a secret\nof 2 lines\n", encoding="utf-8")
        relative = Path(os.path.relpath(outside, git_dir)).as_posix()
        # git takes any name that starts so for a branch's
        (git_dir / "HEAD").write_text(f"ref: refs/../{relative}\n", encoding="utf-8")
    else:
        raise AssertionError(damage)


_CANNOT = ".git cannot be read ("
_NO_COMMIT = ".git names no commit"


@pytest.mark.parametrize(
    ("damage", "head", "form", "subtype", "says"),
    [
        ("commondir-bytes", "branch", "derived", "git_head", _CANNOT),
        # a detached HEAD, as a submodule's is, needs no commondir for its commit: a
        # later reading meets the damage, the remote's or the common directory's
        ("commondir-bytes", "detached", "derived", "git_config", _CANNOT),
        ("commondir-bytes", "detached", "pattern", "nested_repository", ""),
        ("commondir-directory", "detached", "derived", "git_head", "commondir cannot"),
        ("commondir-directory", "detached", "pattern", "nested_repository", ""),
        ("config", "branch", "derived", "git_config", _CANNOT + "its config"),
        ("no-config", "branch", "derived", "git_config", "config does not exist"),
        ("no-url", "branch", "derived", "git_remote", "remote-url is not found in "),
        ("empty-ref", "branch", "derived", "git_head", _NO_COMMIT),
        ("text-for-a-commit", "branch", "derived", "git_head", _NO_COMMIT),
        ("head-names-a-file-outside", "branch", "derived", "git_head", _NO_COMMIT),
        ("head-names-a-file-outside", "branch", "pattern", "git_head", _NO_COMMIT),
    ],
)
def test_a_damaged_nested_repository_stops_nothing(
    damage: str,
    head: str,
    form: str,
    subtype: str,
    says: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A nested git directory whose files hold no text, no configuration, no commit or
    nothing: it stops nothing and is one warning. What the files hold reaches neither
    the warning nor a record: they are somebody else's, and ``HEAD`` can name any."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    top, _lib = _with_clone(fw).files
    nested = fw / "vendor" / "lib"
    if head == "detached":
        _git(nested, "checkout", "--quiet", "--detach")
    _damage(nested / ".git", damage)

    derived = form == "derived"
    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=derived)

    link = top.derived if derived else top.pattern
    assert _records(content["code"]) == {"top": _line(link, ONE_LINE), "lib": None}
    assert len(warnings) == 1, warnings
    assert says in warnings[0]
    assert warnings[0].endswith(f"[codelinks.{subtype}]")
    assert "secret" not in warnings[0]
    assert "secret" not in json.dumps(content)


#: what an unpacked archive may write where git writes a path or a name: several lines,
#: a terminal's escape sequence, a line a CI log reads as a command
_FOREIGN = "a\x1b[31mb\nPASSWORD=hunter2\n::error::text"
#: and a name longer than a file system takes, which fails in another way than absence
_LONG = "PASSWORD" * 600


@pytest.mark.parametrize(
    ("file", "written", "subtype", "reason"),
    [
        (
            "HEAD",
            f"ref: refs/{_FOREIGN}",
            "git_ref",
            ": no commit is found for the branch HEAD names",
        ),
        (
            "HEAD",
            f"ref: refs/{_LONG}",
            "git_ref",
            ": no commit is found for the branch HEAD names",
        ),
        ("HEAD", "a" * 40 + _FOREIGN, "git_head", " names no commit"),
        (".git", f"gitdir: {_FOREIGN}", "git_head", " names no git directory"),
        (".git", f"gitdir: {_LONG}", "git_head", " names no git directory"),
        (".git", _FOREIGN, "git_head", " is not a git file"),
        ("config", _FOREIGN, "git_config", " cannot be read (its config is not valid)"),
        (
            "config",
            f'[remote "origin"]\n = {_FOREIGN}',
            "git_config",
            " cannot be read (its config is not valid)",
        ),
    ],
    ids=[
        "head-ref",
        "head-long-ref",
        "head",
        "gitfile-path",
        "gitfile-long-path",
        "gitfile",
        "config-no-section",
        "config-no-key",
    ],
)
def test_a_warning_never_repeats_what_a_nested_git_file_holds(
    file: str,
    written: str,
    subtype: str,
    reason: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The files of a nested repository are somebody else's text: the whole warning is
    the product's words, the reason and the directory."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    _with_clone(fw)
    nested = fw / "vendor" / "lib"
    git_dir = nested / ".git"
    _git(nested, "checkout", "--quiet", "--detach")
    if file == ".git":
        git_dir.rename(nested / "moved")
        git_dir.write_text(written, encoding="utf-8")
    else:
        (git_dir / file).write_text(written, encoding="utf-8")

    _content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=True)

    expected = re.escape(f"{git_dir.resolve()}{reason}")
    _assert_warnings(warnings, [_failed(nested, expected, subtype)], "code")


@pytest.mark.skipif(sys.platform == "win32", reason="no such names on Windows")
@pytest.mark.parametrize("file", ["gitfile", "ref"])
def test_a_named_file_that_cannot_be_read_is_shown_without_control_characters(
    file: str, tmp_path: Path
) -> None:
    """A path a nested git file leads to is named only where something is there that
    cannot be read, and a control character in it is no terminal's to run."""
    git_dir = tmp_path / ".git"
    name = "x\x1b[31m\ny"
    if file == "gitfile":
        (_git_directory(tmp_path / name) / "commondir").mkdir()
        git_dir.write_text(f"gitdir: {name}\n", encoding="utf-8")
        shown, subtype = tmp_path / "x\ufffd[31m\ufffdy" / "commondir", "git_head"
    else:
        (_git_directory(git_dir, f"ref: refs/{name}") / "refs" / name).mkdir()
        shown, subtype = git_dir / "refs" / "x\ufffd[31m\ufffdy", "git_ref"

    found = utils.GitStates().nested_repository(tmp_path, tmp_path.parent)

    assert found is not None
    assert found.problem is not None
    problem = utils.nested_failure(tmp_path, found.problem)
    assert problem.reason.startswith(f"{shown} cannot be read (")
    assert problem.reason.isprintable()
    assert problem.subtype == subtype


@pytest.mark.parametrize(
    ("name", "names_it"), [("HEAD", True), ("PASSWORD=hunter2", False)]
)
def test_a_denied_path_is_named_only_where_the_files_do_not_choose_it(
    name: str, names_it: bool, tmp_path: Path
) -> None:
    """Below a directory that may not be searched nobody can tell what exists: ``HEAD``
    is git's name and is shown, one a git file wrote is not."""
    git_dir = tmp_path / ".git"
    denied = utils.GitUnreadable(
        git_dir / name, PermissionError(13, "Permission denied"), "git_head"
    )
    problem = utils._nested_problem(tmp_path, denied, "")
    assert problem.subtype == "git_head"
    assert "Permission denied" in problem.reason
    assert problem.reason.startswith(
        f"{git_dir / name} cannot" if names_it else f"what {git_dir} leads to cannot"
    )
    assert "PASSWORD" not in problem.reason


@pytest.mark.parametrize("derived", [False, True], ids=["pattern", "derived"])
@pytest.mark.parametrize("entry", ["gitfile", "commondir", "absolute-commondir"])
def test_a_loop_of_links_in_a_nested_repository_stops_nothing(
    entry: str, derived: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A path through a link to itself leads nowhere: ``Path.resolve`` raises
    ``RuntimeError`` for it before Python 3.13, which no other damage does. A ``.git``
    file with such a path is one all the same: no link, one warning, which does not
    repeat the path. A ``.git`` directory whose common directory it is, is no git
    directory, and the files are the outer repository's."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    top, _lib = _with_clone(fw).files
    git_dir = fw / "vendor" / "lib" / ".git"
    _git(git_dir.parent, "checkout", "--quiet", "--detach")
    loop = (git_dir.parent if entry == "gitfile" else git_dir) / "loop"
    _symlink(loop, Path("loop"))
    if entry == "gitfile":
        git_dir.rename(git_dir.parent / "moved")
        git_dir.write_text("gitdir: loop/x\n", encoding="utf-8")
    else:
        path = loop / "x" if entry == "absolute-commondir" else Path("loop", "x")
        (git_dir / "commondir").write_text(f"{path}\n", encoding="utf-8")

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=derived)

    links = _records(content["code"])
    assert links["top"] == _line(top.pattern, ONE_LINE)
    if entry == "gitfile":
        assert links["lib"] is None
        assert len(warnings) == 1, warnings
        assert str(Path("loop", "x")) not in warnings[0]
    else:
        outer = {"commit": top.source[2], "line": ONE_LINE}
        assert links["lib"] == PATTERN.format(path="vendor/lib/src/lib.c", **outer)
        assert warnings == []


def test_a_common_directory_that_may_not_be_looked_at_is_not_named(
    tmp_path: Path,
) -> None:
    """The path is a git file's text, and nobody can tell what exists there."""
    config = tmp_path / "PASSWORD=hunter2" / "config"
    missing = utils.GitMissing(f"{config} cannot be read", "git_config", str(config))
    missing.__cause__ = PermissionError(13, "Permission denied", str(config))

    problem = utils._nested_problem(tmp_path, missing, "")

    git = tmp_path / ".git"
    assert problem == utils.GitProblem(
        f"what {git} leads to cannot be read (Permission denied)", "git_config"
    )


def test_the_texts_show_a_name_that_does_not_decode(tmp_path: Path) -> None:
    """A directory's name can hold bytes that are no text; a warning is written out, so
    each text shows them as U+FFFD, the reason and the root alike."""
    # and a space that is not ASCII's is no control character
    root = tmp_path / "m\udcff\u3000"
    problem = utils._nested_problem(
        root, utils.GitMissing(f"{root}/HEAD does not exist", "git_head", ""), ""
    )
    for shown in (
        utils.nested_failure(root, problem),
        utils.nested_failure(root, utils.GitProblem("host", "git_host")),
        utils.another_repository(root),
    ):
        assert "m\ufffd\u3000" in shown.reason
        shown.reason.encode("utf-8")


# --------------------------------------------------------------------------- #
# What keeps the project's root
# --------------------------------------------------------------------------- #


def test_messages_and_the_order_of_references_keep_the_projects_root(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The repository says what a link holds and nothing else: an unknown id in a nested
    file is still located by its path from the project's root, and the references of one
    need are still in that order (``a/z.c`` before ``src/top.c``, where the nested
    path, ``src/z.c``, would come after)."""
    fw = tmp_path / "fw"
    docs = _projects(
        fw, {"name": "code"}, names=("top",), local=True, directives="text\n"
    )
    _write_source(fw, "top")
    _write_source(fw / "a", "z")
    (fw / "a" / "src" / "z.c").write_text(
        "// @need-ids: REQ_TOP, NOWHERE\nvoid z();\n", encoding="utf-8"
    )
    outer = _commit_outer_only(fw)
    _commit(fw / "a", "https://github.com/acme/a.git")

    app = _build(make_app, docs)

    assert _needs(app)["REQ_TOP"]["code_url"] == [
        "fw/a/src/z.c#L1",
        PATTERN.format(commit=outer, path="src/top.c", line=REFERENCE),
    ]
    unknown = [w for w in build_warnings(app) if "NOWHERE" in w]
    assert len(unknown) == 1
    assert unknown[0].replace("\\", "/").startswith("a/src/z.c:1: WARNING: @need-ids")


def test_an_environment_pickled_at_env_version_28_is_read_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """An environment of ``env_version`` 28 holds links of the enclosing repository's
    commit for the files of a nested one. Nothing in the sources or the configuration
    changed, so ``env_version`` 29 is what has the build read every document again."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    _with_clone(fw)
    app = _build(make_app, docs)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 29
    env.version["sphinx_codelinks"] = 28
    stale = "https://github.com/acme/fw/blob/stale/vendor/lib/src/lib.c#L1"
    env._needs_all_needs["IMPL_LIB"]["remote_url"] = stale
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(make_app, docs, freshenv=False)

    assert "build environment version not current" in app._status.getvalue()
    assert _needs(app)["IMPL_LIB"]["remote_url"] is None


# --------------------------------------------------------------------------- #
# The parts
# --------------------------------------------------------------------------- #


def test_nested_work_tree_stops_at_the_nearest_one_below_the_source_directory(
    tmp_path: Path,
) -> None:
    """The look-up itself: the nearest directory with a git directory or a ``.git`` file,
    strictly below ``src_dir``; never ``src_dir`` or above, and never for a directory
    outside it. A ``.git`` directory that is no git directory is walked past, to the
    next one up."""
    src_dir = tmp_path / "work" / "src"
    for name in ("plain/deep", "clone/deep/sub", "clone/stray/sub", "file/deep"):
        (src_dir / name).mkdir(parents=True)
    for root in (tmp_path / "work", src_dir, src_dir / "clone"):
        _git_directory(root / ".git")
    (src_dir / "clone" / "deep" / ".git").write_text("no gitfile", encoding="utf-8")
    (src_dir / "file" / ".git").write_text("gitdir: nowhere", encoding="utf-8")
    (src_dir / "clone" / "stray" / ".git").mkdir()
    (src_dir / "plain" / ".git").mkdir()

    memo: dict[Path, Path | None] = {}
    asked = {
        src_dir: None,
        src_dir / "plain" / "deep": None,
        src_dir / "clone": src_dir / "clone",
        src_dir / "clone" / "stray" / "sub": src_dir / "clone",
        src_dir / "clone" / "deep" / "sub": src_dir / "clone" / "deep",
        src_dir / "file" / "deep": src_dir / "file",
        tmp_path / "work" / "other": None,
    }
    for _again in range(2):
        found = {
            directory: utils.nested_work_tree(directory, src_dir, memo)
            for directory in asked
        }
        assert found == asked


#: what a ``.git`` directory holds, beside ``objects`` and ``refs``: a file's text, a
#: directory (``None``), or a link's target; whether git takes it for a git directory
_GIT_DIRECTORIES: dict[str, tuple[dict[str, str | Path | None], bool]] = {
    "a-branch": ({"HEAD": "ref: refs/heads/main\n"}, True),
    "a-branch-without-a-space": ({"HEAD": "ref:refs/heads/main\n"}, True),
    "a-branch-after-a-tab": ({"HEAD": "ref:\trefs/heads/main\n"}, True),
    "a-branch-after-a-line-end": ({"HEAD": "ref:\r\n refs/heads/main\n"}, True),
    "a-branch-after-a-vertical-tab": ({"HEAD": "ref:\vrefs/heads/main\n"}, False),
    "a-branch-after-a-form-feed": ({"HEAD": "ref:\frefs/heads/main\n"}, False),
    "a-commit": ({"HEAD": f"{_SHA}\n"}, True),
    "a-sha-256-commit": ({"HEAD": f"{'0123456789abcdef' * 4}\n"}, True),
    "41-digits": ({"HEAD": f"{_SHA}0\n"}, True),
    "39-digits": ({"HEAD": f"{_SHA[1:]}\n"}, False),
    "a-space-before-a-commit": ({"HEAD": f" {_SHA}\n"}, False),
    "garbage": ({"HEAD": "garbage\n"}, False),
    "an-empty-head": ({"HEAD": ""}, False),
    "a-name-outside-refs": ({"HEAD": "ref: foo\n"}, False),
    "a-name-that-begins-as-refs": ({"HEAD": "ref: refsx\n"}, False),
    "no-head": ({}, False),
    "a-directory-for-a-head": ({"HEAD": None}, False),
    "a-link-to-an-unborn-branch": ({"HEAD": Path("refs", "heads", "main")}, True),
    "a-link-to-itself": ({"HEAD": Path("HEAD")}, False),
    "a-link-to-another-file": ({"HEAD": Path("x"), "x": f"{_SHA}\n"}, False),
    "a-commondir": ({"HEAD": _SHA, "commondir": "../common\n"}, True),
    "a-commondir-to-nothing": ({"HEAD": _SHA, "commondir": "../gone\n"}, False),
}


def _toplevel(directory: Path) -> Path:
    return Path(_git(directory, "rev-parse", "--show-toplevel")).resolve()


@pytest.mark.parametrize(
    ("holds", "taken"), _GIT_DIRECTORIES.values(), ids=_GIT_DIRECTORIES
)
def test_a_git_directory_is_one_where_git_takes_it_for_one(
    holds: dict[str, str | Path | None], taken: bool, tmp_path: Path
) -> None:
    """The rule is git's own test, so git is asked beside it: a ``.git`` directory it
    does not take is walked past, and its files are the enclosing repository's."""
    _git(tmp_path, "init", "--quiet")
    nested = tmp_path / "nested"
    git_dir = nested / ".git"
    _git_directory(git_dir)
    _git_directory(nested / "common")
    (git_dir / "HEAD").unlink()
    for name, what in holds.items():
        if what is None:
            (git_dir / name).mkdir()
        elif isinstance(what, Path):
            _symlink(git_dir / name, what)
        else:
            (git_dir / name).write_text(what, encoding="utf-8", newline="")

    found = utils.nested_work_tree(nested, tmp_path, {})

    assert found == (nested if taken else None)
    assert _toplevel(nested) == (nested if taken else tmp_path).resolve()


@pytest.mark.parametrize("left_out", ["objects", "refs", "both"])
@pytest.mark.parametrize("instead", ["nothing", "file"])
def test_a_git_directory_holds_objects_and_refs(
    left_out: str, instead: str, tmp_path: Path
) -> None:
    """The other half of git's test: ``HEAD`` alone, or with one of the two, is none."""
    _git(tmp_path, "init", "--quiet")
    nested = tmp_path / "nested"
    git_dir = _git_directory(nested / ".git")
    for name in ("objects", "refs") if left_out == "both" else (left_out,):
        (git_dir / name).rmdir()
        if instead == "file":
            (git_dir / name).write_text("", encoding="utf-8")

    assert utils.nested_work_tree(nested, tmp_path, {}) is None
    if instead == "nothing" or sys.platform != "win32":
        # git asks whether the two may be executed, which on Windows any file may
        assert _toplevel(nested) == tmp_path.resolve()


@pytest.mark.parametrize("path", [_LONG, "/" + _LONG, "x\0y", "/x\0y"])
def test_a_commondir_to_a_path_no_file_system_takes_leads_nowhere(
    path: str, tmp_path: Path
) -> None:
    """It fails in another way than absence, and there can be nothing at such a path."""
    git_dir = _git_directory(tmp_path / "nested" / ".git")
    (git_dir / "commondir").write_text(path, encoding="utf-8")

    assert utils.nested_work_tree(tmp_path / "nested", tmp_path, {}) is None


@pytest.mark.parametrize("denied", ["HEAD", "commondir"])
def test_a_part_of_a_git_directory_that_cannot_be_read_counts_as_there(
    denied: str, tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one exception to git's test: git run by a user who may read the part may take
    the directory, so its files are never the enclosing repository's. The read fails as
    a mode would make it fail, on every platform and as root."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    top = _with_clone(fw).files[0]
    nested = fw / "vendor" / "lib"
    path = nested.resolve() / ".git" / denied
    real = utils._read_git_text

    def refuse(asked: Path, errors: str = "surrogateescape") -> str:
        if asked == path:
            raise PermissionError(13, "Permission denied", str(asked))
        return real(asked, errors)

    monkeypatch.setattr(utils, "_read_git_text", refuse)

    app = _build(make_app, docs)

    assert _needs(app)["IMPL_TOP"]["remote_url"] == _line(top.pattern, ONE_LINE)
    assert _needs(app)["IMPL_LIB"]["remote_url"] is None
    reason = re.escape(f"{path} cannot be read (") + ".*Permission denied.*"
    _assert_warnings(
        build_warnings(app), [_failed(nested, reason, "git_head")], "code", "scan"
    )


@pytest.mark.parametrize("denied", ["HEAD", "objects", "refs"])
def test_a_part_of_a_git_directory_that_cannot_be_looked_at_counts_as_there(
    denied: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same where not even the kind of the part can be asked."""
    path = _git_directory(tmp_path / "nested" / ".git") / denied
    for name in ("stat", "lstat"):
        real = getattr(os, name)

        def refuse(asked: Any, *args: Any, _real: Any = real, **kwargs: Any) -> Any:
            if asked == path:
                raise PermissionError(13, "Permission denied", str(asked))
            return _real(asked, *args, **kwargs)

        monkeypatch.setattr(os, name, refuse)

    root = utils.nested_work_tree(tmp_path / "nested", tmp_path, {})

    assert root == tmp_path / "nested"


@pytest.mark.skipif(sys.platform == "win32", reason="no FIFO in the file system")
@pytest.mark.parametrize("file", ["HEAD", "refs/heads/main", "commondir", "config"])
def test_a_pipe_in_a_nested_repository_is_a_reason_and_never_opened(
    file: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A git file that is a pipe is there and cannot be read: opening it would wait for
    ever, for a writer."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    top = _with_clone(fw).files[0]
    nested = fw / "vendor" / "lib"
    path = nested.resolve() / ".git" / file
    path.unlink(missing_ok=True)
    os.mkfifo(path)

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch, derived=True)

    assert _records(content["code"]) == {
        "top": _line(top.derived, ONE_LINE),
        "lib": None,
    }
    subtype = {"refs/heads/main": "git_ref", "config": "git_config"}
    expected = _failed(nested, ".*", subtype.get(file, "git_head"))
    _assert_warnings(warnings, [expected], "code")
    assert f"{path} cannot be read" in warnings[0]
    assert "not a regular file" in warnings[0]


@pytest.mark.parametrize(
    ("written", "holds", "reason"),
    [
        ("", {}, " is not a git file"),
        ("garbage\n", {}, " is not a git file"),
        ("gitdir: gone\n", {}, " names no git directory"),
        ("gitdir: \n", {}, " names no git directory"),
        ("gitdir: elsewhere\n", {}, " names no git directory"),
        ("gitdir: elsewhere\n", {"HEAD": "garbage"}, " names no git directory"),
        (
            "gitdir: elsewhere\n",
            {"HEAD": _SHA, "commondir": "gone"},
            " names no git directory",
        ),
    ],
    ids=[
        "empty",
        "garbage",
        "to-nothing",
        "to-no-name",
        "to-an-empty-directory",
        "to-a-garbage-head",
        "to-a-commondir-to-nothing",
    ],
)
def test_a_git_file_ends_the_search_whatever_it_holds(
    written: str, holds: dict[str, str], reason: str, tmp_path: Path
) -> None:
    """git stops at a ``.git`` file with an error, so there is no enclosing repository
    to go on to; the reason says what is wrong with the file."""
    _git(tmp_path, "init", "--quiet")
    nested = tmp_path / "nested"
    (nested / "elsewhere").mkdir(parents=True)
    (nested / ".git").write_text(written, encoding="utf-8")
    if holds:
        _git_directory(nested / "elsewhere")
        for name, text in holds.items():
            (nested / "elsewhere" / name).write_text(text, encoding="utf-8")

    found = utils.GitStates().nested_repository(nested, tmp_path)

    assert found is not None
    assert found.root == nested
    assert found.problem == utils.GitProblem(f"{nested / '.git'}{reason}", "git_head")
    with pytest.raises(subprocess.CalledProcessError):
        _toplevel(nested)


def test_a_head_that_is_a_link_to_a_branch_without_a_commit(tmp_path: Path) -> None:
    """git's oldest form of ``HEAD``: the branch has no commit, so the link leads to
    nothing, and the reason is an unborn repository's."""
    nested = tmp_path / "nested"
    head = _git_directory(nested / ".git") / "HEAD"
    head.unlink()
    _symlink(head, Path("refs", "heads", "main"))

    found = utils.GitStates().nested_repository(nested, tmp_path)

    assert found is not None
    assert found.problem == utils.GitProblem(
        f"{nested / '.git'}: no commit is found for the branch HEAD names", "git_ref"
    )


def test_a_linked_git_entry_counts_by_what_it_points_at(tmp_path: Path) -> None:
    """``.git`` may be a link: to a git directory, the root of a work tree; to nothing,
    or to itself, no entry, as git reads it."""
    _git_directory(tmp_path / "gitdir")
    for name in ("linked", "nothing", "loop"):
        (tmp_path / name).mkdir()
    _symlink(tmp_path / "linked" / ".git", tmp_path / "gitdir")
    _symlink(tmp_path / "nothing" / ".git", tmp_path / "gone")
    _symlink(tmp_path / "loop" / ".git", tmp_path / "loop" / ".git")

    def root(name: str) -> Path | None:
        return utils.nested_work_tree(tmp_path / name, tmp_path, {})

    assert root("linked") == tmp_path / "linked"
    assert root("nothing") is None
    assert root("loop") is None


@pytest.mark.parametrize("name", ["objects", "refs"])
def test_a_part_of_a_git_directory_that_is_a_link_to_itself_is_not_there(
    name: str, tmp_path: Path
) -> None:
    """It leads nowhere whoever runs git, and git walks past the directory (but on
    Windows, where it asks only whether there is an entry of that name)."""
    _git(tmp_path, "init", "--quiet")
    nested = tmp_path / "nested"
    part = _git_directory(nested / ".git") / name
    part.rmdir()
    _symlink(part, Path(name))

    assert utils.nested_work_tree(nested, tmp_path, {}) is None
    if sys.platform != "win32":
        assert _toplevel(nested) == tmp_path.resolve()


def _windows_error(winerror: int, number: int) -> OSError:
    """What Windows raises: an ``errno`` that says little, and its own number."""
    error = OSError(number, "The system's words")
    error.winerror = winerror  # ty: ignore[unresolved-attribute]
    return error


@pytest.mark.parametrize("part", ["", "HEAD", "objects", "refs"])
@pytest.mark.parametrize(
    ("error", "there"),
    [
        (OSError(errno.ELOOP, "a loop"), False),
        (OSError(errno.ENAMETOOLONG, "a long name"), False),
        (_windows_error(1921, errno.EINVAL), False),
        (_windows_error(123, errno.EINVAL), False),
        (_windows_error(5, errno.EACCES), True),
        (OSError(errno.EINVAL, "something else"), True),
        (OSError(errno.EIO, "a broken disk"), True),
    ],
    ids=[
        "loop",
        "long-name",
        "windows-loop",
        "windows-name",
        "windows-denied",
        "invalid",
        "broken",
    ],
)
def test_what_cannot_be_looked_at_is_there_unless_nothing_can_be(
    error: OSError,
    there: bool,
    part: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A loop of links and a name no file system takes are nowhere, as absence is; any
    other failure leaves open what is there, and the search ends. The errors are
    Windows' too, on every platform."""
    nested = tmp_path / "nested"
    path = _git_directory(nested / ".git") / part
    for name in ("stat", "lstat"):
        real = getattr(os, name)

        def fail(asked: Any, *args: Any, _real: Any = real, **kwargs: Any) -> Any:
            if asked == path:
                raise error
            return _real(asked, *args, **kwargs)

        monkeypatch.setattr(os, name, fail)

    found = utils.nested_work_tree(nested, tmp_path, {})

    assert found == (nested if there else None)


@pytest.mark.parametrize(
    ("target", "in_refs"), [("refs\\heads\\main", True), ("refsx\\main", False)]
)
def test_a_head_that_is_a_link_is_read_with_windows_separators(
    target: str, in_refs: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows gives the target of a link with its own separators, whatever it was
    written with: read as ``refs/...`` all the same, so that the files of the nested
    repository are not taken for the outer one's."""
    head = tmp_path / "HEAD"
    _symlink(head, Path("refs", "heads", "main"))
    with monkeypatch.context() as windows:
        windows.setattr(os, "readlink", lambda _path: target)
        windows.setattr(os, "sep", "\\")
        found = utils._names_a_ref_or_a_commit(head)
    assert found is in_refs


@pytest.mark.skipif(sys.platform == "win32", reason="no FIFO in the file system")
def test_a_git_entry_that_is_no_directory_and_no_file_is_none(tmp_path: Path) -> None:
    """A ``.git`` that is a FIFO holds no repository, for git too: looked at, never
    opened (it would wait for ever)."""
    nested = tmp_path / "nested"
    nested.mkdir()
    os.mkfifo(nested / ".git")

    assert utils.nested_work_tree(nested, tmp_path, {}) is None


def test_two_repositories_that_cannot_be_told_are_not_the_same(tmp_path: Path) -> None:
    """The project's pattern is filled for a nested work tree of the SAME repository
    only: two whose common git directory is missing are not, though they name the same
    one, and nor are two that are no work trees."""
    for name in ("one", "two"):
        (tmp_path / name / ".git").mkdir(parents=True)
        (tmp_path / name / ".git" / "commondir").write_text(
            f"{tmp_path / 'gone'}\n", encoding="utf-8"
        )
        (tmp_path / "plain" / name).mkdir(parents=True)
    states = utils.GitStates()

    assert not states.same_repository(tmp_path / "one", tmp_path / "two")
    plain = tmp_path / "plain"
    assert not states.same_repository(plain / "one", plain / "two")
    (tmp_path / "gone").mkdir()
    assert utils.GitStates().same_repository(tmp_path / "one", tmp_path / "two")


def test_a_linked_work_tree_of_a_repository_whose_git_directory_is_a_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The common git directories are compared resolved: a main work tree whose ``.git``
    is a link is still the repository of its linked work tree."""
    fw = tmp_path / "fw"
    docs = _projects(fw)
    lib = _with_linked_work_tree(fw).files[1]
    (fw / ".git").rename(tmp_path / "elsewhere")
    _symlink(fw / ".git", tmp_path / "elsewhere")

    content, warnings = _analyse(docs, tmp_path / "out", monkeypatch)

    assert _records(content["code"])["lib"] == _line(lib.pattern, ONE_LINE)
    assert warnings == []


def test_the_repository_of_a_file_is_decided_in_one_place() -> None:
    """No code but ``SourceAnalyse`` and the git readers pairs a commit with a path: a
    second place would link a nested file to the project's repository again (#2735)."""
    package = Path(utils.__file__).parents[1]
    readers = {"analyse/analyse.py", "analyse/utils.py"}
    sources = {
        path.relative_to(package).as_posix(): path.read_text(encoding="utf-8")
        for path in package.rglob("*.py")
    }
    assert readers < set(sources)
    for word in ("git_commit_rev", "fill_remote_url(", "form_https_url("):
        users = {name for name, text in sources.items() if word in text}
        assert users <= readers, word
    analyse = sources["analyse/analyse.py"]
    assert analyse.count("fill_remote_url(") == analyse.count("form_https_url(") == 1
    # where it is set, and where it becomes the project's own repository's
    assert analyse.count("git_commit_rev") == 2


@pytest.mark.parametrize(
    ("written", "is_commit"),
    [
        ("0123456789abcdef" * 4, True),  # SHA-256
        ("0123456789ABCDEF" * 2 + "01234567", True),
        ("0123456789abcdef" * 2 + "012345678", False),
        ("0123456789abcdef" * 4 + "0", False),
    ],
    ids=["64-digits", "40-digits-upper-case", "41-digits", "65-digits"],
)
def test_a_commit_is_40_or_64_hex_digits(
    written: str, is_commit: bool, tmp_path: Path
) -> None:
    """A SHA-256 repository's commit is one too; needs no git that makes such a one."""
    _git_directory(tmp_path / ".git", written)
    found = utils.GitStates().nested_repository(tmp_path, tmp_path.parent)
    assert found is not None
    assert found.commit == (written if is_commit else None)
    assert (found.problem is None) is is_commit


def test_a_loop_of_links_is_a_reason_on_every_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Below 3.13 ``Path.resolve`` raises ``RuntimeError`` for a loop of links; CI's
    newest Python does not, so it is raised here: no reader of a nested repository
    lets it stop an analysis."""

    def loop(path: Path) -> Path:
        raise RuntimeError(f"Symlink loop from {str(path)!r}")

    _git_directory(tmp_path / ".git")
    monkeypatch.setattr(utils, "_git_dir", loop)
    states = utils.GitStates()
    found = states.nested_repository(tmp_path, tmp_path.parent)
    assert found is not None
    assert found.commit is None
    assert found.problem is not None
    assert found.problem.subtype == "git_head"
    remote = states.nested_remote_url(tmp_path)
    assert isinstance(remote, utils.GitProblem)
    assert not states.same_repository(tmp_path, tmp_path)
