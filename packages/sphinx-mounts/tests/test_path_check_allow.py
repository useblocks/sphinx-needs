"""``path_check_allow``: named files outside the bundle a mount may reference (sphinx-needs#1858).

A mounted page that ``literalinclude``\\ s its package's ``BUILD`` file from beside the docs
directory is an escape, and before this key the only remedies were a copy or
``path_check = "off"`` for the whole mount. The key lists EXACT files -- no globs, no
directories -- anchored like ``files``, and a dependency equal to one of them passes the
confinement check. Everything else is unchanged: an unlisted sibling of an allowed file
still escapes.

``design/mapping-contract.md`` §4 and §9.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sphinx_mounts.config import MountConfig, MountConfigError, parse_mounts
from sphinx_needs_testkit import build_warnings, warning_count
from tests.conftest import patch_conf_py, write_ubproject_toml
from tests.test_path_directives import _replace_index_toctree


def _of(app, warning_type: str) -> list[str]:
    return [w for w in build_warnings(app) if f"[{warning_type}]" in w]


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _repo(tmp_path: Path, *references: str) -> Path:
    """``repo/docs`` (the bundle) beside ``repo/src/example/{BUILD,OTHER}``."""
    repo = tmp_path / "repo"
    body = "".join(f".. literalinclude:: {ref}\n\n" for ref in references)
    _write(repo / "docs" / "index.rst", f"Bundle\n======\n\n{body}")
    _write(repo / "src" / "example" / "BUILD", "ALLOWED_BUILD_FILE\n")
    _write(repo / "src" / "example" / "OTHER", "UNLISTED_SIBLING\n")
    return repo


def _build(make_app, host: Path):
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    return app


def test_an_allowed_file_passes_at_error(make_app, make_host_project, tmp_path):
    """The issue's example, at ``path_check = "error"``: the listed file is included."""
    repo = _repo(tmp_path, "../src/example/BUILD")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check": "error",
                "path_check_allow": [str(repo / "src" / "example" / "BUILD")],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    html = (Path(app.outdir) / "guide" / "index.html").read_text(encoding="utf-8")
    assert "ALLOWED_BUILD_FILE" in html


def test_an_unlisted_sibling_still_escapes(make_app, make_host_project, tmp_path):
    """Exact files: allowing ``BUILD`` admits nothing else in its directory."""
    repo = _repo(tmp_path, "../src/example/BUILD", "../src/example/OTHER")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check_allow": [str(repo / "src" / "example" / "BUILD")],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)

    escapes = _of(app, "mounts.path_escape")
    assert len(escapes) == 1, build_warnings(app)
    assert "OTHER" in escapes[0]
    assert "BUILD" not in escapes[0].split("Mounted bundles")[0]
    # The message names the new remedy.
    assert "path_check_allow" in escapes[0]


def test_an_entry_is_anchored_at_the_declaring_toml(
    make_app, make_host_project, tmp_path
):
    """``../src/...`` in a TOML in a subdirectory of confdir is relative to THAT file.

    Anchored at confdir instead, the same string names a file that does not exist,
    and the reference is reported.
    """
    repo = _repo(tmp_path, "../src/example/BUILD")
    host = make_host_project()
    cfg = repo / "cfg"
    cfg.mkdir()
    write_ubproject_toml(
        cfg,
        [
            {
                "dir": "../docs",
                "mount_at": "guide",
                "path_check": "error",
                "path_check_allow": ["../src/example/BUILD"],
            }
        ],
    )
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write(
            f"\nsources_from_toml = {os.path.relpath(cfg / 'ubproject.toml', host)!r}\n"
        )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_a_conf_py_entry_is_anchored_at_confdir(make_app, make_host_project, tmp_path):
    repo = _repo(tmp_path, "../src/example/BUILD")
    host = make_host_project()
    allow = os.path.relpath(repo / "src" / "example" / "BUILD", host)
    patch_conf_py(
        host,
        repr(
            [
                {
                    "dir": str(repo / "docs"),
                    "mount_at": "guide",
                    "path_check": "error",
                    "path_check_allow": [allow],
                }
            ]
        ),
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_a_file_list_mount_takes_it_too(make_app, make_host_project, tmp_path):
    repo = _repo(tmp_path, "../src/example/BUILD")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files": [str(repo / "docs" / "index.rst")],
                "mount_at": "guide",
                "path_check": "error",
                "path_check_allow": [str(repo / "src" / "example" / "BUILD")],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_with_path_check_off_it_is_moot(make_app, make_host_project, tmp_path):
    """No check, no finding -- whatever is listed."""
    repo = _repo(tmp_path, "../src/example/OTHER")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check": "off",
                "path_check_allow": [str(repo / "src" / "example" / "BUILD")],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
@pytest.mark.parametrize("listed", ["link", "target"])
def test_a_symlinked_entry_matches_by_identity(
    make_app, make_host_project, tmp_path, listed
):
    """The page references the file through a link; the entry names either the link
    or its target. Both name the same file, so both pass, as the main check compares
    resolved paths."""
    repo = _repo(tmp_path, "../src/example/BUILD.link")
    link = repo / "src" / "example" / "BUILD.link"
    link.symlink_to(repo / "src" / "example" / "BUILD")
    host = make_host_project()
    entry = link if listed == "link" else repo / "src" / "example" / "BUILD"
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check": "error",
                "path_check_allow": [str(entry)],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_an_entry_that_does_not_exist_is_silent(make_app, make_host_project, tmp_path):
    """It may be generated later; nothing reports an entry nobody references either."""
    repo = _repo(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check_allow": [str(repo / "generated" / "later.txt")],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)


@pytest.mark.parametrize("entry", ["src/*.txt", "src/?.txt", "src/**", "src/a*/BUILD"])
def test_a_glob_is_refused(tmp_path, entry):
    """``*`` and ``?`` are what a glob is made of in every dialect a reader uses, and
    no file name a build system writes needs them. The message says so."""
    with pytest.raises(MountConfigError, match=r"glob characters") as caught:
        parse_mounts([{"dir": "docs", "path_check_allow": [entry]}], tmp_path)
    assert repr(entry) in str(caught.value)


@pytest.mark.parametrize("entry", ["src/*.txt", "src/?.txt"])
def test_a_glob_written_as_a_path_is_refused(tmp_path, entry):
    """A ``pathlib.Path`` written in ``conf.py`` is a spelling the user wrote too, and
    is judged the same way (revB's carried NIT); only a TOML entry, judged before it
    was anchored, is not judged again."""
    with pytest.raises(MountConfigError, match=r"glob characters"):
        parse_mounts([{"dir": "docs", "path_check_allow": [Path(entry)]}], tmp_path)
    with pytest.raises(MountConfigError, match=r"glob characters"):
        MountConfig.from_dict({"dir": "/docs", "path_check_allow": [Path(entry)]})


@pytest.mark.parametrize("name", ["[slug]", "{{cookiecutter.name}}", "a{b,c}"])
def test_brackets_and_braces_are_literal(make_app, make_host_project, tmp_path, name):
    """``[`` and ``{`` are ordinary file-name characters (a framework's ``app/[slug]/``,
    a template's ``{{cookiecutter.name}}/``): the entry names that file, exactly, and
    ubCode compares it as written too."""
    repo = tmp_path / "repo"
    _write(repo / "src" / name / "BUILD", "LITERAL_NAME\n")
    _write(
        repo / "docs" / "index.rst",
        f"Bundle\n======\n\n.. literalinclude:: ../src/{name}/BUILD\n",
    )
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check": "error",
                "path_check_allow": [str(repo / "src" / name / "BUILD")],
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


@pytest.mark.parametrize("checkout", ["proj[old]", "a{1}", "x*y", "q?"])
def test_the_checkout_path_is_never_read_as_a_pattern(
    make_app, make_host_project, tmp_path, checkout
):
    """The refusal reads the entry as WRITTEN. A TOML entry is anchored at its file
    before it is used, and a checkout under ``proj[old]/`` (or any directory whose
    name holds a glob character) must not turn ``../src/BUILD`` into a refused
    pattern. The page includes the allowed file at ``path_check = "error"``."""
    if os.name == "nt" and any(c in checkout for c in "*?"):
        pytest.skip("Windows file names cannot hold * or ?")
    repo = _repo(tmp_path / checkout, "../src/example/BUILD")
    host = repo / "host"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   guide/index\n")
    _write(
        host / "ubproject.toml",
        '[[source.mounts]]\ndir = "../docs"\nmount_at = "guide"\n'
        'path_check = "error"\npath_check_allow = ["../src/example/BUILD"]\n',
    )
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_a_directory_is_refused(tmp_path):
    """An existing directory, or an entry spelled with a trailing separator."""
    (tmp_path / "src").mkdir()
    with pytest.raises(MountConfigError, match="directory"):
        parse_mounts([{"dir": "docs", "path_check_allow": ["src"]}], tmp_path)
    with pytest.raises(MountConfigError, match="directory"):
        parse_mounts([{"dir": "docs", "path_check_allow": ["gen/"]}], tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
def test_a_symlink_to_a_directory_is_refused(tmp_path):
    """Judged through the link: an entry naming a directory link would admit
    nothing, since a dependency is a file, and is refused like the directory."""
    (tmp_path / "real").mkdir()
    (tmp_path / "alias").symlink_to(tmp_path / "real", target_is_directory=True)
    with pytest.raises(MountConfigError, match="directory") as caught:
        parse_mounts([{"dir": "docs", "path_check_allow": ["alias"]}], tmp_path)
    assert "alias" in str(caught.value)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
def test_a_lexical_spelling_of_an_entry_does_not_pass(
    make_app, make_host_project, tmp_path
):
    """Equality is RESOLVED only. A dependency recorded as ``src/link/../BUILD``, where
    ``link`` is a directory link elsewhere, collapses lexically to the allowed
    ``src/BUILD`` but is, on disk, a different file -- and it is that file a reader
    opens. It stays an escape (revB P2: one escape, before and after the entry)."""
    root = tmp_path
    _write(root / "repo" / "src" / "BUILD", "ALLOWED\n")
    _write(root / "secret" / "BUILD", "SECRET\n")
    (root / "secret" / "inner").mkdir()
    (root / "repo" / "src" / "link").symlink_to(
        root / "secret" / "inner", target_is_directory=True
    )
    _write(root / "bundle" / "index.rst", "B\n=\n\n.. record-dep::\n")
    host = root / "host"
    recorded = f"{root}/repo/src/link/../BUILD"
    _write(
        host / "conf.py",
        'project = "host"\nextensions = ["sphinx_mounts"]\n'
        "from docutils.parsers.rst import Directive\n"
        "from docutils import nodes\n"
        f"P = {recorded!r}\n"
        "class D(Directive):\n"
        "    def run(self):\n"
        "        self.state.document.settings.env.note_dependency(P)\n"
        "        return [nodes.literal_block(text=open(P).read())]\n"
        "def setup(app):\n"
        "    app.add_directive('record-dep', D)\n",
    )
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   b/index\n")
    for allow in ("[]", '["../repo/src/BUILD"]'):
        _write(
            host / "ubproject.toml",
            '[[source.mounts]]\ndir = "../bundle"\nmount_at = "b"\n'
            f'path_check = "warn"\npath_check_allow = {allow}\n',
        )
        app = _build(make_app, host)
        assert len(_of(app, "mounts.path_escape")) == 1, (allow, build_warnings(app))


@pytest.mark.parametrize("value", ["src/BUILD", [3], 3])
def test_the_value_must_be_a_list_of_strings(value):
    with pytest.raises(MountConfigError, match="path_check_allow"):
        MountConfig.from_dict({"dir": "/docs", "path_check_allow": value})


def test_entries_are_recorded_lexically(tmp_path):
    mounts = parse_mounts(
        [{"dir": "docs", "path_check_allow": ["docs/../src/BUILD"]}], tmp_path
    )
    assert mounts[0].path_check_allow == (tmp_path / "src" / "BUILD",)


@pytest.mark.parametrize("entry", ["../src/*.txt", "gen/"])
def test_a_refused_toml_entry_is_named_as_written_not_absolute(
    make_app, make_host_project, tmp_path, entry
):
    """From the TOML too -- where entries are anchored to absolute paths before they
    are validated -- a glob and a directory spelled with a trailing separator are
    refused, and the message names no absolute path."""
    repo = _repo(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [{"dir": str(repo / "docs"), "mount_at": "guide", "path_check_allow": [entry]}],
    )
    with pytest.raises(MountConfigError, match="path_check_allow") as caught:
        make_app(srcdir=host, freshenv=True)
    assert str(tmp_path) not in str(caught.value)
