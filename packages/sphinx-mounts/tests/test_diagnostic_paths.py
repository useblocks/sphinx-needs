"""Every path in a mount diagnostic is rendered relative to confdir (sphinx-needs#1854).

An absolute path in a warning is the build machine's directory layout: the same
project and the same defect printed a different message on every checkout, so CI
logs could not be compared across runners, a pasted warning leaked the local
layout, and nothing that fingerprints warnings could deduplicate them. The path a
mount records is unchanged; only how a message prints it is relative, in climbing
form (``../bundle``) where it lies outside confdir — as ubCode renders them.
"""

from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_mounts.config import MountConfig, mount_label, render_path
from sphinx_needs_testkit import build_warnings, warning_count


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


def _host(tmp_path: Path, toml: str, index: str = "Host\n====\n") -> Path:
    host = tmp_path / "host"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", index)
    (host / "ubproject.toml").write_text(textwrap.dedent(toml), encoding="utf-8")
    return host


def _build(make_app, host: Path):
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    return app


def _messages(app) -> str:
    """Every warning, with the location prefix Sphinx adds cut off.

    The location is Sphinx's (the document's absolute path), not the message's,
    and is what an editor jumps to; only the message text is under test.
    """
    return "\n".join(w.split("WARNING: ", 1)[-1] for w in build_warnings(app))


def test_render_path_climbs_out_of_confdir(tmp_path):
    confdir = tmp_path / "docs"
    assert render_path(tmp_path / "bundles" / "api", confdir) == os.path.join(
        "..", "bundles", "api"
    )
    assert render_path(confdir / "sub" / "x.rst", confdir) == os.path.join(
        "sub", "x.rst"
    )
    # No confdir known: the path as it is.
    assert render_path(tmp_path / "x", None) == str(tmp_path / "x")


def test_mount_label_renders_every_path_relative(tmp_path):
    confdir = tmp_path / "docs"
    by_dir = MountConfig(dir=tmp_path / "bundles" / "api", mount_at="api")
    by_files = MountConfig(
        files=(tmp_path / "rn" / "a.rst", tmp_path / "rn" / "b.rst"), mount_at="rn"
    )
    assert mount_label(by_dir, 0, confdir) == (
        f"mounts[0] (dir={os.path.join('..', 'bundles', 'api')})"
    )
    a = os.path.join("..", "rn", "a.rst")
    b = os.path.join("..", "rn", "b.rst")
    assert mount_label(by_files, 1, confdir) == f"mounts[1] (files={a}, {b})"


def test_mount_warnings_carry_no_absolute_path(make_app, tmp_path):
    """One project, every mount-level warning that names a path.

    An absent ``dir``, an absent listed file, a listed file with no registered
    suffix, a collision with the host and a collision inside one mount: each
    names its paths relative to confdir, and none names the machine's layout.
    """
    _write(tmp_path / "taken" / "index.rst", "Taken\n=====\n")
    _write(tmp_path / "dual" / "page.rst", "Dual\n====\n")
    _write(tmp_path / "dual" / "page.md", "# Dual\n")
    _write(tmp_path / "loose" / "notes.txt", "notes\n")
    host = _host(
        tmp_path,
        """
        [[source.mounts]]
        dir = "../absent"
        mount_at = "a"

        [[source.mounts]]
        files = ["../gone/x.rst"]
        mount_at = "b"

        [[source.mounts]]
        files = ["../loose/notes.txt"]
        mount_at = "c"

        [[source.mounts]]
        dir = "../taken"

        [[source.mounts]]
        dir = "../dual"
        mount_at = "d"
        """,
    )
    (host / "conf.py").write_text(
        'project = "host"\nextensions = ["sphinx_mounts", "myst_parser"]\n',
        encoding="utf-8",
    )
    app = _build(make_app, host)
    text = _messages(app)

    assert str(tmp_path) not in text, text
    assert "mount is skipped: ../absent" in text
    assert "mounts[0] (dir=../absent)" not in text  # the label is not repeated
    assert "mount is skipped: ../gone/x.rst" in text
    assert "file ../loose/notes.txt has no extension" in text
    assert "mounts[3] (dir=../taken) would supply ../taken/index.rst" in text
    assert "but index.rst already provides it" in text
    assert "../dual/page.md and ../dual/page.rst" in text
    assert warning_count(app, "mounts.missing_path") == 2, build_warnings(app)
    assert warning_count(app, "mounts.docname_conflict") == 2, build_warnings(app)


@pytest.mark.parametrize("path_check", ["warn", "error"])
def test_a_path_escape_names_relative_paths(make_app, tmp_path, path_check):
    """The mount, the dependency and the root, all relative to confdir."""
    _write(tmp_path / "outside.txt", "OUTSIDE\n")
    _write(
        tmp_path / "bundle" / "index.rst",
        "Bundle\n======\n\n.. literalinclude:: ../outside.txt\n",
    )
    host = _host(
        tmp_path,
        f"""
        [[source.mounts]]
        dir = "../bundle"
        mount_at = "b"
        path_check = "{path_check}"
        """,
        "Host\n====\n\n.. toctree::\n\n   b/index\n",
    )
    expected = (
        "belongs to mounts[0] (dir=../bundle): the recorded dependency "
        "../outside.txt, which is not under ../bundle."
    )
    if path_check == "error":
        with pytest.raises(ExtensionError) as raised:
            _build(make_app, host)
        assert expected in str(raised.value)
        assert str(tmp_path) not in str(raised.value)
        return
    app = _build(make_app, host)
    assert expected in _messages(app)
    assert str(tmp_path) not in _messages(app)


# ---------------------------------------------------------------------------
# Missing versus the wrong kind (sphinx-needs#1853)
# ---------------------------------------------------------------------------


def _kind_host(tmp_path: Path, mount: str) -> Path:
    return _host(tmp_path, f'[[source.mounts]]\n{mount}\nmount_at = "m"\n')


@pytest.mark.parametrize(
    ("make_target", "mount", "expected"),
    [
        pytest.param(
            lambda t: None,
            'dir = "../target"',
            "mount directory does not exist and the whole mount is skipped: ../target",
            id="dir-missing",
        ),
        pytest.param(
            lambda t: t.write_text("an archive, not a tree\n", encoding="utf-8"),
            'dir = "../target"',
            "mount directory exists but is not a directory, and the whole mount is "
            "skipped: ../target",
            id="dir-is-a-file",
        ),
        pytest.param(
            lambda t: t.symlink_to(t.parent / "nowhere"),
            'dir = "../target"',
            "mount directory does not exist and the whole mount is skipped: ../target",
            id="dir-dangling-link",
        ),
        pytest.param(
            lambda t: None,
            'files = ["../target"]',
            "listed file does not exist and the whole mount is skipped: ../target",
            id="file-missing",
        ),
        pytest.param(
            lambda t: t.mkdir(),
            'files = ["../target"]',
            "listed file exists but is not a file, and the whole mount is skipped: "
            "../target",
            id="file-is-a-directory",
        ),
        pytest.param(
            lambda t: t.symlink_to(t.parent / "nowhere.rst"),
            'files = ["../target"]',
            "listed file does not exist and the whole mount is skipped: ../target",
            id="file-dangling-link",
        ),
    ],
)
def test_a_wrong_kind_is_not_reported_as_missing(
    make_app, tmp_path, make_target, mount, expected
):
    """Two remedies, one ``mounts.missing_path`` subtype, two messages.

    "Does not exist" says wait for the generator; "not a directory" says fix
    the configuration (or the generator changed what it emits).

    A symlink is judged by its target, so a dangling one does not exist.
    """
    try:
        make_target(tmp_path / "target")
    except OSError:  # pragma: no cover - Windows only
        if os.name == "nt":
            pytest.skip("symlink creation needs elevated rights on Windows")
        raise
    host = _kind_host(tmp_path, mount)
    app = _build(make_app, host)
    assert warning_count(app, "mounts.missing_path") == 1, build_warnings(app)
    assert expected in _messages(app), _messages(app)
