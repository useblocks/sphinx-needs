# @Test suite for repositories nested below a source directory, TEST_NESTED_1, test, [IMPL_LNK_1]
"""A traced file's link names the repository the file is in (#2735).

A submodule, a nested clone or a linked work tree below ``src_dir`` is a repository of its
own: its files used to be linked with the enclosing repository's commit and a path that
commit does not hold. Every case here is one tree of real repositories, traced through
every route a link takes: a build's one-line need, multi-line need, a reference of a
directive's project and of a project no directive traces, and the three kinds of record of
``codelinks analyse``, with the project's pattern and with the link derived from a remote.
"""

import json
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from typer.testing import CliRunner

from sphinx_codelinks import cmd
from sphinx_codelinks.logger import _CliBackend
from sphinx_needs_testkit import build_warnings

_MakeApp = Callable[..., SphinxTestApp]

#: the pattern of the outer repository, which it names (as every pattern of the docs does)
PATTERN = "https://github.com/acme/fw/blob/{commit}/{path}#L{line}"
OUTER_REMOTE = "https://github.com/acme/fw.git"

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
    toml += "".join(
        _PROJECT.format_map({**default, **project}) for project in projects
    )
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
            "remote_url_pattern names the project's own repository; "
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
            "; no remote links are written for the files of the repository at "
            f"{at} [codelinks.{subtype}]"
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


def _with_an_unreadable_head(fw: Path) -> _Tree:
    """``HEAD`` is a directory: unreadable for root, and on Windows, too."""
    nested = fw / "vendor" / "lib"
    _clone(nested, "lib")
    head = nested / ".git" / "HEAD"
    head.unlink()
    head.mkdir()
    return _without_a_commit(
        fw,
        lambda git: re.escape(f"{git / 'HEAD'} cannot be read (") + r".*\)",
        "git_head",
    )


def _unborn(fw: Path) -> _Tree:
    nested = fw / "vendor" / "lib"
    _write_source(nested, "lib")
    _git(nested, "init", "--quiet")
    _git(nested, "remote", "add", "origin", "https://github.com/acme/lib.git")
    return _without_a_commit(
        fw,
        lambda git: re.escape(f"{git / 'refs' / 'heads' / 'main'} does not exist"),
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
    nested = fw / "vendor" / "lib"
    _write_source(nested, "lib")
    (nested / ".git").mkdir()
    return _without_a_commit(
        fw, lambda git: re.escape(f"{git / 'HEAD'} does not exist"), "git_head"
    )


TREES: dict[str, Callable[[Path], _Tree]] = {
    "one-repository": _one_repository,
    "submodule": _with_submodule,
    "nested-clone": _with_clone,
    "submodule-in-a-submodule": _with_submodule_in_a_submodule,
    "linked-work-tree": _with_linked_work_tree,
    "no-remote": _without_a_remote,
    "unreadable-head": _with_an_unreadable_head,
    "unborn": _unborn,
    "dangling-gitfile": _with_a_dangling_gitfile,
    "empty-git-directory": _with_an_empty_git_directory,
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
