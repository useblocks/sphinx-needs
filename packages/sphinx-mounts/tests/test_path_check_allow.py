"""``path_check_allow``: named files and folders outside the bundle a mount may reference
(sphinx-needs#1858, sphinx-needs#2700).

A mounted page that ``literalinclude``\\ s its package's ``BUILD`` file from beside the docs
directory is an escape, and before this key the only remedies were a copy or
``path_check = "off"`` for the whole mount. The key lists files -- no globs -- anchored like
``files``, and a dependency equal to one of them passes the confinement check; an entry
written with a trailing separator names a folder instead, and a dependency below it passes.
Everything else is unchanged: an unlisted sibling of an allowed file, or a file beside an
allowed folder, still escapes.

``design/mapping-contract.md`` §4 and §9.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePath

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
    """An entry written WITHOUT a trailing separator names one file, so naming an
    existing directory is refused, and the message says how to allow the folder."""
    (tmp_path / "src").mkdir()
    with pytest.raises(MountConfigError, match="directory") as caught:
        parse_mounts([{"dir": "docs", "path_check_allow": ["src"]}], tmp_path)
    assert "trailing '/'" in str(caught.value)
    # A `Path` cannot keep the `/`, so the message names both ways to write a folder.
    assert "as a string" in str(caught.value)
    assert "path_check_allow_folders" in str(caught.value)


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


@pytest.mark.parametrize(
    "entry", ["../src/*.txt", "../repo/src/example/BUILD/", "../repo/src/example"]
)
def test_a_refused_toml_entry_is_named_as_written_not_absolute(
    make_app, make_host_project, tmp_path, entry
):
    """From the TOML too -- where entries are anchored to absolute paths before they
    are validated -- a glob, a folder entry naming a file and a file entry naming a
    directory are refused, and the message names no absolute path."""
    repo = _repo(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [{"dir": str(repo / "docs"), "mount_at": "guide", "path_check_allow": [entry]}],
    )
    with pytest.raises(MountConfigError, match="path_check_allow") as caught:
        make_app(srcdir=host, freshenv=True)
    assert str(tmp_path) not in str(caught.value)


# --- folder entries (sphinx-needs#2700) ------------------------------------------------
#
# An entry written with a trailing `/` (on Windows a `\` too) names a FOLDER, and every
# file at any depth below it passes the check; any other entry still names one file. The
# spelling decides, never the disk. A Bazel tree artifact -- a Doxygen output whose file
# names change from build to build -- is the case this is for: a real directory of file
# links into the execroot, which the folder's own identity set covers.


def _can_symlink() -> bool:
    """Whether this platform lets an unprivileged process create a symlink."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.symlink("target", Path(tmp) / "link")
        except OSError:
            return False
    return True


needs_symlinks = pytest.mark.skipif(
    not _can_symlink(), reason="this platform cannot create a symlink"
)


def _link(path: Path, target: str) -> None:
    """A relative link as the corpus runner makes one: the target with the platform's
    separator, and a link to a directory made as a directory link (Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(
        str(PurePath(target)), target_is_directory=(path.parent / target).is_dir()
    )


def _bundle(tmp_path: Path, *references: str) -> Path:
    """``repo/docs/index.rst`` literalincluding each reference; returns ``repo``."""
    repo = tmp_path / "repo"
    body = "".join(f".. literalinclude:: {ref}\n\n" for ref in references)
    _write(repo / "docs" / "index.rst", f"Bundle\n======\n\n{body}")
    return repo


def _mount(host: Path, repo: Path, allow: list[str], **extra: str) -> None:
    write_ubproject_toml(
        host,
        [
            {
                "dir": str(repo / "docs"),
                "mount_at": "guide",
                "path_check_allow": allow,
                **extra,
            }
        ],
    )
    _replace_index_toctree(host, "guide/index")


def _escaped(app) -> list[str]:
    """The RESOLVED dependency each ``mounts.path_escape`` names, ``/``-separated.

    Resolved, because what Sphinx records differs by version (7.4, 8.0 and 8.1 record
    the path as written, 8.2 on resolve an included file first), and the message prints
    the resolved form beside the recorded one only where the two differ."""
    recorded = (
        w.split("the recorded dependency ", 1)[1].split(", which is not", 1)[0]
        for w in _of(app, "mounts.path_escape")
    )
    return sorted(
        PurePath(os.path.normpath(r.rsplit(" resolves to ", 1)[-1])).as_posix()
        for r in recorded
    )


def test_a_folder_entry_allows_every_file_below_it(
    make_app, make_host_project, tmp_path
):
    """Depth 1 and depth 4, at ``path_check = "error"``: both are included."""
    repo = _bundle(tmp_path, "../gen/top.txt", "../gen/a/b/c/deep.txt")
    _write(repo / "gen" / "top.txt", "TOP_OF_FOLDER\n")
    _write(repo / "gen" / "a" / "b" / "c" / "deep.txt", "DEEP_IN_FOLDER\n")
    host = make_host_project()
    _mount(host, repo, [f"{repo / 'gen'}/"], path_check="error")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    html = (Path(app.outdir) / "guide" / "index.html").read_text(encoding="utf-8")
    assert "TOP_OF_FOLDER" in html
    assert "DEEP_IN_FOLDER" in html


def test_a_folder_entry_leaves_its_neighbours_escapes(
    make_app, make_host_project, tmp_path
):
    """A file beside the folder, a file in the folder's parent, and a sibling folder
    whose name starts with the entry's -- compared by component, never by string
    prefix -- all stay escapes; the file below the folder does not."""
    repo = _bundle(
        tmp_path,
        "../out/gen/x.txt",
        "../out/OTHER",
        "../top.txt",
        "../out/gen-old/x.txt",
    )
    _write(repo / "out" / "gen" / "x.txt", "below\n")
    _write(repo / "out" / "OTHER", "beside\n")
    _write(repo / "top.txt", "parent\n")
    _write(repo / "out" / "gen-old" / "x.txt", "prefix\n")
    host = make_host_project()
    _mount(host, repo, ["../repo/out/gen/"])
    app = _build(make_app, host)

    escaped = {p.rsplit("repo/", 1)[1] for p in _escaped(app)}
    assert escaped == {"out/OTHER", "top.txt", "out/gen-old/x.txt"}, build_warnings(app)


def test_folder_and_file_entries_mix(make_app, make_host_project, tmp_path):
    """Each entry is read by its own spelling: the file entry still exempts one file."""
    repo = _bundle(tmp_path, "../gen/x.txt", "../src/BUILD", "../src/OTHER")
    _write(repo / "gen" / "x.txt", "gen\n")
    _write(repo / "src" / "BUILD", "build\n")
    _write(repo / "src" / "OTHER", "other\n")
    host = make_host_project()
    _mount(host, repo, ["../repo/gen/", "../repo/src/BUILD"])
    app = _build(make_app, host)

    escaped = [p.rsplit("repo/", 1)[1] for p in _escaped(app)]
    assert escaped == ["src/OTHER"], build_warnings(app)


def test_a_conf_py_folder_entry_is_anchored_at_confdir(
    make_app, make_host_project, tmp_path
):
    repo = _bundle(tmp_path, "../gen/a/x.txt")
    _write(repo / "gen" / "a" / "x.txt", "gen\n")
    host = make_host_project()
    allow = os.path.relpath(repo / "gen", host) + "/"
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


def test_entries_are_split_by_their_spelling(tmp_path):
    """The trailing separator decides, and both kinds are anchored and collapsed
    lexically. A ``Path`` cannot carry a trailing separator, so it names a file."""
    (mount,) = parse_mounts(
        [
            {
                "dir": "docs",
                "path_check_allow": ["gen/../out/", "src/BUILD", Path("plain")],
            }
        ],
        tmp_path,
    )
    assert mount.path_check_allow == (tmp_path / "src" / "BUILD", tmp_path / "plain")
    assert mount.path_check_allow_folders == (tmp_path / "out",)


def test_a_toml_folder_entry_is_split_after_anchoring(tmp_path):
    """The TOML route anchors at the file and keeps the folder spelling across it."""
    from sphinx_mounts.config import _anchor_toml_paths

    raw = [{"dir": "docs", "path_check_allow": ["../gen/", "../src/BUILD"]}]
    _anchor_toml_paths(raw, tmp_path / "cfg")
    (mount,) = parse_mounts(raw, tmp_path)
    assert mount.path_check_allow == (tmp_path / "src" / "BUILD",)
    assert mount.path_check_allow_folders == (tmp_path / "gen",)


def test_a_mount_config_instance_names_folders_in_their_own_field(tmp_path):
    """``path_check_allow_folders`` is the Python spelling of a folder entry: it is
    anchored and judged like one, and it is not a TOML key."""
    (tmp_path / "gen").mkdir()
    (mount,) = parse_mounts(
        [MountConfig(dir=Path("docs"), path_check_allow_folders=(Path("gen"),))],
        tmp_path,
    )
    assert mount.path_check_allow_folders == (tmp_path / "gen",)
    (tmp_path / "BUILD").write_text("", encoding="utf-8")
    with pytest.raises(MountConfigError, match="names a file"):
        parse_mounts(
            [MountConfig(dir=Path("docs"), path_check_allow_folders=(Path("BUILD"),))],
            tmp_path,
        )
    with pytest.raises(MountConfigError, match="must be Paths"):
        MountConfig(dir=Path("/docs"), path_check_allow_folders=("gen/",))  # type: ignore[arg-type]


def test_path_check_allow_folders_is_not_a_toml_key(
    make_app, make_host_project, tmp_path
):
    """Written in TOML it is an unknown key, REPORTED and ignored, so the one key a
    user writes stays ``path_check_allow``. Were it a known field, ``from_dict`` would
    accept it silently and never read it: no folder, and no word about it."""
    repo = _bundle(tmp_path, "../gen/x.txt")
    _write(repo / "gen" / "x.txt", "gen\n")
    host = make_host_project()
    # By hand: `write_ubproject_toml` writes only the keys it knows.
    _write(
        host / "ubproject.toml",
        '[[source.mounts]]\ndir = "../repo/docs"\nmount_at = "guide"\n'
        'path_check_allow_folders = ["../repo/gen"]\n',
    )
    _replace_index_toctree(host, "guide/index")
    app = _build(make_app, host)

    (unknown,) = _of(app, "mounts.unknown_key")
    assert "path_check_allow_folders" in unknown
    assert [p.rsplit("repo/", 1)[1] for p in _escaped(app)] == ["gen/x.txt"]
    (mount,) = parse_mounts(
        [{"dir": "docs", "path_check_allow_folders": ["gen"]}], tmp_path
    )
    assert mount.path_check_allow_folders == ()


def test_a_folder_entry_naming_a_file_is_refused(tmp_path):
    """The spelling says folder, the disk says file: refused, and the message says
    how to allow just that file."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "BUILD").write_text("", encoding="utf-8")
    with pytest.raises(MountConfigError, match="names a file") as caught:
        parse_mounts([{"dir": "docs", "path_check_allow": ["src/BUILD/"]}], tmp_path)
    assert "src/BUILD" in str(caught.value).replace("\\", "/")
    assert "without the trailing" in str(caught.value)


@needs_symlinks
def test_a_folder_entry_naming_a_file_link_is_refused(tmp_path):
    (tmp_path / "BUILD").write_text("", encoding="utf-8")
    _link(tmp_path / "BUILD.link", "BUILD")
    with pytest.raises(MountConfigError, match="names a file"):
        parse_mounts([{"dir": "docs", "path_check_allow": ["BUILD.link/"]}], tmp_path)


@needs_symlinks
def test_a_folder_entry_naming_a_dangling_link_is_silent(tmp_path):
    """A link to nothing names nothing on disk, so it is silent like any such entry."""
    _link(tmp_path / "gone", "nowhere")
    (mount,) = parse_mounts([{"dir": "docs", "path_check_allow": ["gone/"]}], tmp_path)
    assert mount.path_check_allow_folders == (tmp_path / "gone",)


@pytest.mark.parametrize("entry", ["g*n/", "g?n/", "src/*/"])
def test_a_glob_folder_entry_is_refused(tmp_path, entry):
    with pytest.raises(MountConfigError, match=r"glob characters"):
        parse_mounts([{"dir": "docs", "path_check_allow": [entry]}], tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="a trailing backslash is Windows' spelling")
def test_a_trailing_backslash_names_a_folder_on_windows(tmp_path):
    (mount,) = parse_mounts([{"dir": "docs", "path_check_allow": ["gen\\"]}], tmp_path)
    assert mount.path_check_allow_folders == (tmp_path / "gen",)
    assert mount.path_check_allow == ()


@pytest.mark.skipif(os.name != "nt", reason="a trailing backslash is Windows' spelling")
def test_a_trailing_backslash_names_a_folder_through_the_toml_on_windows(tmp_path):
    """The TOML route anchors the entry first, and ``ntpath.normpath`` drops the
    trailing ``\\``: the folder spelling is put back, so the entry stays a folder."""
    from sphinx_mounts.config import _anchor_toml_paths

    raw = [{"dir": "docs", "path_check_allow": ["..\\gen\\", "..\\src\\BUILD"]}]
    _anchor_toml_paths(raw, tmp_path / "cfg")
    (mount,) = parse_mounts(raw, tmp_path)
    assert mount.path_check_allow_folders == (tmp_path / "gen",)
    assert mount.path_check_allow == (tmp_path / "src" / "BUILD",)


@pytest.mark.skipif(os.name == "nt", reason="a backslash is a separator on Windows")
def test_a_trailing_backslash_is_a_file_name_character_on_posix(tmp_path):
    (mount,) = parse_mounts([{"dir": "docs", "path_check_allow": ["gen\\"]}], tmp_path)
    assert mount.path_check_allow == (tmp_path / "gen\\",)
    assert mount.path_check_allow_folders == ()


@needs_symlinks
def test_a_staged_folder_of_file_links_is_allowed(
    make_app, make_host_project, tmp_path
):
    """The Bazel case: the allowed folder is a real directory of file links into an
    execroot, so every reference through it resolves out of it. A link's target counts
    as below the folder, at any depth, spelled through the folder or straight to the
    target; a file in the execroot no link of the folder names still escapes."""
    repo = _bundle(
        tmp_path,
        "../sandbox/doxygen/index.txt",
        "../sandbox/doxygen/html/sub/page.txt",
        "../execroot/doxygen/index.txt",
        "../execroot/doxygen/unstaged.txt",
    )
    _write(repo / "execroot" / "doxygen" / "index.txt", "STAGED_INDEX\n")
    _write(repo / "execroot" / "doxygen" / "html" / "sub" / "page.txt", "DEEP\n")
    _write(repo / "execroot" / "doxygen" / "unstaged.txt", "unstaged\n")
    _link(
        repo / "sandbox" / "doxygen" / "index.txt", "../../execroot/doxygen/index.txt"
    )
    _link(
        repo / "sandbox" / "doxygen" / "html" / "sub" / "page.txt",
        "../../../../execroot/doxygen/html/sub/page.txt",
    )
    host = make_host_project()
    _mount(host, repo, ["../repo/sandbox/doxygen/"])
    app = _build(make_app, host)

    escaped = [p.rsplit("repo/", 1)[1] for p in _escaped(app)]
    assert escaped == ["execroot/doxygen/unstaged.txt"], build_warnings(app)


@needs_symlinks
def test_a_folders_directory_links_are_not_entered(
    make_app, make_host_project, tmp_path
):
    """A file reached through a directory link inside the folder resolves outside it,
    and the folder's identity set never enters a directory link: it escapes."""
    repo = _bundle(tmp_path, "../gen/linked/x.txt", "../gen/own.txt")
    _write(repo / "elsewhere" / "x.txt", "elsewhere\n")
    _write(repo / "gen" / "own.txt", "own\n")
    _link(repo / "gen" / "linked", "../elsewhere")
    host = make_host_project()
    _mount(host, repo, ["../repo/gen/"])
    app = _build(make_app, host)

    escaped = [p.rsplit("repo/", 1)[1] for p in _escaped(app)]
    assert escaped == ["elsewhere/x.txt"], build_warnings(app)


@needs_symlinks
def test_a_folder_entry_naming_a_directory_link_allows_its_target(
    make_app, make_host_project, tmp_path
):
    """``bazel-bin/doxygen/``, where the entry is itself a link to a directory: it is
    resolved like a root, so what is below the link's target is below the folder."""
    repo = _bundle(tmp_path, "../bazel-bin/doxygen/a.txt")
    _write(repo / "out" / "real" / "doxygen" / "a.txt", "a\n")
    _link(repo / "bazel-bin", "out/real")
    host = make_host_project()
    _mount(host, repo, ["../repo/bazel-bin/doxygen/"], path_check="error")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_a_folders_identity_set_is_built_only_for_an_escape(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """Lazily, as the mount's own identity set is: a reference below the folder never
    walks it, and only a reference that would otherwise escape does."""
    from sphinx_mounts import mounter

    walked: list[str] = []
    real = mounter._link_targets

    def recording(root: Path) -> frozenset[str]:
        walked.append(Path(root).name)
        return real(root)

    monkeypatch.setattr(mounter, "_link_targets", recording)
    repo = _bundle(tmp_path, "../gen/x.txt")
    _write(repo / "gen" / "x.txt", "gen\n")
    _write(repo / "other.txt", "other\n")
    host = make_host_project()
    _mount(host, repo, ["../repo/gen/"])
    _build(make_app, host)
    assert walked == []

    _write(repo / "docs" / "index.rst", "B\n=\n\n.. literalinclude:: ../other.txt\n")
    _build(make_app, host)
    assert "gen" in walked


def test_a_folder_entry_is_moot_with_path_check_off(
    make_app, make_host_project, tmp_path
):
    repo = _bundle(tmp_path, "../other.txt")
    _write(repo / "other.txt", "other\n")
    host = make_host_project()
    _mount(host, repo, ["../repo/gen/"], path_check="off")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)


def test_the_escape_message_names_the_folder_remedy(
    make_app, make_host_project, tmp_path
):
    repo = _bundle(tmp_path, "../other.txt")
    _write(repo / "other.txt", "other\n")
    host = make_host_project()
    _mount(host, repo, [])
    app = _build(make_app, host)

    (escape,) = _of(app, "mounts.path_escape")
    assert "trailing '/'" in escape
