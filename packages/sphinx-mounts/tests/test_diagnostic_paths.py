"""Every path in a mount diagnostic is rendered relative to confdir (sphinx-needs#1854).

An absolute path in a warning is the build machine's directory layout: the same
project and the same defect printed a different message on every checkout, so CI
logs could not be compared across runners, a pasted warning leaked the local
layout, and nothing that fingerprints warnings could deduplicate them. The path a
mount records is unchanged; only how a message prints it is relative, in climbing
form (``../bundle``) where it lies outside confdir — as ubCode renders them.
"""

from __future__ import annotations

import ntpath
import os
import textwrap
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_mounts.config import MountConfig, _render_path, mount_label, render_path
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
    assert render_path(tmp_path / "bundles" / "api", confdir) == "../bundles/api"
    assert render_path(confdir / "sub" / "x.rst", confdir) == "sub/x.rst"
    # No confdir known: the path as it is.
    assert render_path(tmp_path / "x", None) == (tmp_path / "x").as_posix()


@pytest.mark.parametrize(
    ("path", "confdir", "rendered"),
    [
        # climbing out of confdir, with the separator Windows writes
        (r"C:\work\bundles\api", r"C:\work\docs", "../bundles/api"),
        (r"C:\work\docs\sub\x.rst", r"C:\work\docs", "sub/x.rst"),
        # another drive has no relative form: absolute, and still with "/"
        (r"D:\a\bundle", r"C:\Users\me\docs", "D:/a/bundle"),
        # no confdir known
        (r"D:\a\bundle", None, "D:/a/bundle"),
    ],
)
def test_render_path_on_windows_uses_slashes_and_survives_another_drive(
    path, confdir, rendered
):
    """A diagnostic prints a path with ``/`` on every platform, so one defect is
    one line on Windows too (sphinx-needs#1854), and a path on another drive than
    confdir -- where ``ntpath.relpath`` raises ``ValueError`` -- is printed whole
    rather than crashing the build. Driven through ``ntpath`` on any platform."""
    assert _render_path(path, confdir and Path(confdir), ntpath) == rendered


def test_mount_label_renders_every_path_relative(tmp_path):
    confdir = tmp_path / "docs"
    by_dir = MountConfig(dir=tmp_path / "bundles" / "api", mount_at="api")
    by_files = MountConfig(
        files=(tmp_path / "rn" / "a.rst", tmp_path / "rn" / "b.rst"), mount_at="rn"
    )
    assert mount_label(by_dir, 0, confdir) == "mounts[0] (dir=../bundles/api)"
    assert mount_label(by_files, 1, confdir) == (
        "mounts[1] (files=../rn/a.rst, ../rn/b.rst)"
    )


def test_mount_warnings_carry_no_absolute_path(make_app, tmp_path):
    """One project, every mount-level warning that names a path.

    An absent ``dir``, an absent listed file, a listed file with no registered
    suffix, a collision with the host, a collision inside one mount, an
    occupied ``mount_at``, an out-of-range ``toctree_index``, a missing
    ``attach_to``, a dead filter on a file-list mount and an unknown key: each
    names its paths
    relative to confdir, and none names the machine's layout.
    """
    _write(tmp_path / "taken" / "index.rst", "Taken\n=====\n")
    _write(tmp_path / "ok" / "index.rst", "Ok\n==\n")
    _write(tmp_path / "ok2" / "index.rst", "Ok\n==\n")
    _write(tmp_path / "ok3" / "index.rst", "Ok\n==\n")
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
        unmodelled = 1

        [[source.mounts]]
        files = ["../loose/notes.txt"]
        mount_at = "c"

        [[source.mounts]]
        dir = "../taken"

        [[source.mounts]]
        dir = "../dual"
        mount_at = "d"
        unmodelled = 1

        [[source.mounts]]
        dir = "../ok"
        mount_at = "occ"
        strict_mount_at = true

        [[source.mounts]]
        dir = "../ok"
        mount_at = "e"
        attach_to = "index"
        toctree_index = 3

        [[source.mounts]]
        dir = "../ok2"
        mount_at = "f"
        attach_to = "nope"

        [[source.mounts]]
        files = ["../ok3/index.rst"]
        mount_at = "g"
        include = ["*.rst"]
        """,
        "Host\n====\n\n.. toctree::\n",
    )
    _write(host / "occ" / "page.rst", "Occupied\n========\n")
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
    assert "already has a directory at occ, but mounts[5] (dir=../ok)" in text
    assert "mounts[6] (dir=../ok) requested toctree_index=3" in text
    assert "mounts[7] (dir=../ok2) has attach_to='nope'" in text
    assert "mounts[8] (files=../ok3/index.rst) sets include" in text
    assert "on the mount with dir='../dual'; they are ignored" in text
    assert "on the mount with files=['../gone/x.rst']; they are ignored" in text
    assert warning_count(app, "mounts.missing_path") == 2, build_warnings(app)
    assert warning_count(app, "mounts.docname_conflict") == 2, build_warnings(app)
    assert warning_count(app, "mounts.mount_at_occupied") == 1, build_warnings(app)
    assert warning_count(app, "mounts.toctree_index") == 1, build_warnings(app)
    assert warning_count(app, "mounts.attach_to_missing") == 1, build_warnings(app)
    assert warning_count(app, "mounts.ignored_option") == 1, build_warnings(app)
    assert warning_count(app, "mounts.unknown_key") == 2, build_warnings(app)


#: TOML documents whose mounts array is rejected, and how the message names the
#: file. The file is named relative to confdir, as every mount path is.
BAD_MOUNT_ARRAYS = [
    pytest.param(
        '[[mounts]]\ndir = "x"\n\n[[source.mounts]]\ndir = "y"\n',
        "ubproject.toml declares mounts in two places",
        id="two-places",
    ),
    pytest.param(
        'mounts = "x"\n',
        "`[[mounts]]` in ubproject.toml must be an array",
        id="not-an-array",
    ),
    pytest.param(
        "[source]\nmounts = [1]\n",
        "`[[source.mounts]]` in ubproject.toml must be a table",
        id="entry-not-a-table",
    ),
]


@pytest.mark.parametrize(("toml", "expected"), BAD_MOUNT_ARRAYS)
def test_a_rejected_mount_array_names_its_file_relatively(
    make_app, tmp_path, toml, expected
):
    """The TOML file a mounts-array error names is relative to confdir too."""
    host = _host(tmp_path, toml)
    with pytest.raises(ExtensionError) as raised:
        _build(make_app, host)
    message = str(raised.value).replace("entry 0 of ", "")
    assert str(tmp_path) not in message, message
    assert expected in message, message


def test_the_deprecated_location_warning_names_its_file_relatively(make_app, tmp_path):
    """``[[mounts]]`` at the top level is reported naming the file relatively."""
    _write(tmp_path / "bundle" / "index.rst", "Bundle\n======\n")
    host = _host(tmp_path, '[[mounts]]\ndir = "../bundle"\nmount_at = "b"\n')
    app = _build(make_app, host)
    text = _messages(app)
    assert str(tmp_path) not in text, text
    assert "`[[mounts]]` in ubproject.toml is deprecated" in text, text


def test_an_unevaluable_gate_names_the_missing_toml_relatively(make_app, tmp_path):
    """The TOML file a gated ``conf.py`` mount cannot be evaluated against."""
    _write(tmp_path / "bundle" / "index.rst", "Bundle\n======\n")
    host = _host(tmp_path, "")
    (host / "ubproject.toml").unlink()
    (host / "conf.py").write_text(
        'project = "host"\nextensions = ["sphinx_mounts"]\n'
        'sources_from_toml = "missing.toml"\n'
        "mounts = [{'dir': '../bundle', 'mount_at': 'b', "
        "'if': \"var.edition == 'pro'\"}]\n",
        encoding="utf-8",
    )
    app = _build(make_app, host)
    text = _messages(app)
    assert str(tmp_path) not in text, text
    assert "(missing.toml) does not exist" in text, text
    assert warning_count(app, "mounts.mount_gate_unevaluable") == 1, text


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
