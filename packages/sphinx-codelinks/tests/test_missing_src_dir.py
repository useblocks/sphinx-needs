"""A ``src_dir`` or ``:directory:`` that does not exist warns, and the build goes on.

A ``src-trace`` whose scope names no existing directory traced nothing and said
nothing, so every need of that scope was lost without a finding. It now warns once at
the directive, with the remote links on and off, and nothing about git: the repository
is there, only the directory is not. A ``:directory:`` naming no directory is
``codelinks.missing_directory``, a ``src_dir`` that does not exist is
``codelinks.src_dir``; each names the path as it is written. A project no directive
traces already warned when its references are scanned (``codelinks.need_id_ref``),
which the config-only tests pin with the remote links on and off. A ``src_dir`` that
exists but holds no source stays silent.

Every case builds a copy of ``doc_test/need_id_refs`` (see ``test_need_id_refs``).
"""

from pathlib import Path

import pytest
import sphinx
from sphinx.testing.util import SphinxTestApp

from sphinx_needs_testkit import build_warnings

from .test_need_id_refs import FIXTURE, _build, _json, _MakeApp, _project

#: Sphinx 8 renders a warning's ``[type.subtype]`` itself; 7.4 does not
_SHOWS_WARNING_TYPES = sphinx.version_info >= (8,)

INDEX = (FIXTURE / "docs" / "index.rst").read_text(encoding="utf-8")
DIRECTIVE = ".. src-trace::\n   :project: src\n"
assert DIRECTIVE in INDEX
#: the line of ``index``'s directive, where the warning is located
LINE = INDEX.splitlines().index(".. src-trace::") + 1

SOURCE = "// @traced need, IMPL_TRACED\n"
REMOTE_ON = "set_remote_url = true\n"
REMOTE_OFF = "set_remote_url = false\n"
MISSING_SRC_DIR = ('src_dir = "../src"', 'src_dir = "../nosuchdir"')


def _index(option: str = "") -> dict[str, str]:
    return {"docs/index.rst": INDEX.replace(DIRECTIVE, DIRECTIVE + option)}


def _setup(
    root: Path,
    *,
    remote: bool,
    files: dict[str, str],
    src_dir_missing: bool = False,
) -> None:
    _project(root, files=files)
    toml = root / "docs" / "ubproject.toml"
    text = toml.read_text(encoding="utf-8")
    assert REMOTE_ON in text
    assert MISSING_SRC_DIR[0] in text
    if not remote:
        text = text.replace(REMOTE_ON, REMOTE_OFF)
    if src_dir_missing:
        text = text.replace(*MISSING_SRC_DIR)
    toml.write_text(text, encoding="utf-8")


def _codelinks_warnings(app: SphinxTestApp) -> list[str]:
    """The build's warnings but the unknown-id one every fixture build has, and the
    node re-registration a second application in one test reports."""
    return [
        w
        for w in build_warnings(app)
        if "NOSUCH_ID" not in w and "already registered" not in w
    ]


def _warning(message: str, subtype: str = "missing_file") -> str:
    suffix = f" [codelinks.{subtype}]" if _SHOWS_WARNING_TYPES else ""
    return f"<srcdir>/index.rst:{LINE}: WARNING: src-trace: {message}{suffix}"


def _no_such_src_dir() -> str:
    return _warning(
        "project 'src': src_dir '../nosuchdir' (in ubproject.toml) does not exist",
        "src_dir",
    )


def _no_such_directory(target: str, problem: str = "does not exist") -> str:
    return _warning(
        f":directory: {target!r} {problem} below the src_dir of project 'src'",
        "missing_directory",
    )


@pytest.mark.parametrize("remote", [True, False], ids=["remote", "no-remote"])
def test_a_directory_scope_naming_no_directory_warns_at_the_directive(
    tmp_path: Path, make_app: _MakeApp, remote: bool
) -> None:
    """``:directory: nosuchdir/`` below an existing ``src_dir``: one warning naming the
    path, and nothing about git."""
    _setup(
        tmp_path,
        remote=remote,
        files={**_index("   :directory: nosuchdir/\n"), "src/core/app.cpp": SOURCE},
    )
    app = _build(tmp_path, make_app)

    assert _codelinks_warnings(app) == [_no_such_directory("nosuchdir/")]
    assert "IMPL_TRACED" not in _json(app)["needs"]


def test_a_directory_scope_naming_a_file_warns_at_the_directive(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A ``:directory:`` that names a file is no directory either, as a ``:file:`` that
    names a directory is no file."""
    _setup(
        tmp_path,
        remote=True,
        files={**_index("   :directory: core/app.cpp\n"), "src/core/app.cpp": SOURCE},
    )
    app = _build(tmp_path, make_app)

    assert _codelinks_warnings(app) == [
        _no_such_directory("core/app.cpp", "is not a directory")
    ]
    assert "IMPL_TRACED" not in _json(app)["needs"]


def test_a_created_directory_is_traced_by_the_next_build(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The scope is still recorded, so the directory created with a source in it reads
    the document again, without the warning."""
    _setup(tmp_path, remote=True, files=_index("   :directory: core/\n"))
    first = _build(tmp_path, make_app)
    assert _codelinks_warnings(first) == [_no_such_directory("core/")]

    (tmp_path / "src" / "core").mkdir()
    (tmp_path / "src" / "core" / "app.cpp").write_text(SOURCE, encoding="utf-8")
    second = _build(tmp_path, make_app, freshenv=False)

    assert _codelinks_warnings(second) == []
    assert "IMPL_TRACED" in _json(second)["needs"]


@pytest.mark.parametrize("remote", [True, False], ids=["remote", "no-remote"])
@pytest.mark.parametrize(
    "option",
    ["", "   :directory: core/\n", "   :file: core/app.cpp\n"],
    ids=["project", "directory", "file"],
)
def test_a_missing_src_dir_warns_once_at_the_directive(
    tmp_path: Path, make_app: _MakeApp, remote: bool, option: str
) -> None:
    """A ``src_dir`` that does not exist: one warning naming it, whatever the scope,
    and no git notice -- the repository is there, only the directory is not."""
    _setup(tmp_path, remote=remote, files=_index(option), src_dir_missing=True)
    app = _build(tmp_path, make_app)

    assert _codelinks_warnings(app) == [_no_such_src_dir()]
    assert not any("git" in w for w in build_warnings(app))


@pytest.mark.parametrize("remote", [True, False], ids=["remote", "no-remote"])
def test_a_missing_src_dir_of_a_project_no_directive_traces_warns_once(
    tmp_path: Path, make_app: _MakeApp, remote: bool
) -> None:
    """The reference scan of a project no directive traces says so already, once, and
    nothing about git; pinned here beside the directive's cases."""
    _setup(
        tmp_path,
        remote=remote,
        files={"docs/index.rst": INDEX.replace(DIRECTIVE, "")},
        src_dir_missing=True,
    )
    app = _build(tmp_path, make_app)

    suffix = " [codelinks.need_id_ref]" if _SHOWS_WARNING_TYPES else ""
    missing = (tmp_path / "nosuchdir").resolve().as_posix()
    assert _codelinks_warnings(app) == [
        "WARNING: codelinks [src]: cannot scan for @need-ids references: "
        f"ConfigOnlyError: source directory {missing} does not exist{suffix}"
    ]


@pytest.mark.parametrize("traced", [True, False], ids=["traced", "config-only"])
def test_an_existing_src_dir_with_no_source_stays_silent(
    tmp_path: Path, make_app: _MakeApp, traced: bool
) -> None:
    """A ``src_dir`` that exists but holds no source (every source deleted, a
    non-source file left) is no missing directory: nothing to warn about, traced or
    scanned."""
    index = INDEX if traced else INDEX.replace(DIRECTIVE, "")
    _setup(tmp_path, remote=True, files={"docs/index.rst": index})
    (tmp_path / "src" / "refs.cpp").unlink()
    (tmp_path / "src" / "README.txt").write_text("not a source\n", encoding="utf-8")
    app = _build(tmp_path, make_app)

    assert _codelinks_warnings(app) == []
