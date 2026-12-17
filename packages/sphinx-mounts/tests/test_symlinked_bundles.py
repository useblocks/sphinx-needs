"""Bundles whose files are symlinks into another tree (sphinx-needs#1852).

A build system that stages a bundle — Bazel's sandbox and runfiles trees, its
external repositories, its generated ``bazel-out`` data — makes the mount root a
real directory of per-file symlinks into a cache or an execroot with a different
spelling. Sphinx resolves the target of an image or a ``literalinclude`` before it
records the dependency (8.2 on; 7.4, 8.0 and 8.1 record it lexically and the check
resolves it), so the dependency lands in the OTHER tree, and the confinement check
reported every bundle-local reference as an escape.

A dependency is now accepted when it is under the resolved root OR is the resolved
target of a file under that root. No Bazel is needed to reproduce either: the
shapes below are plain file symlinks.

What has to stay true, and is fenced here:

* a genuine escape — a dependency no file of the bundle points at — is still
  reported, at both ``warn`` and ``error``;
* a file reached through a DIRECTORY symlink inside the bundle that points out is
  still an escape: the identity set is the files the mount's walk visited, and it
  follows no directory link unless the walk does;
* the identity set is built lazily: a bundle with no candidate escape never
  resolves it.

What is deliberately given up: a FILE symlink inside the bundle that points out of
it is no longer reported. It is structurally identical to a staged file.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_mounts import mounter
from sphinx_mounts.config import render_path
from sphinx_needs_testkit import build_warnings, warning_count
from tests.conftest import write_ubproject_toml
from tests.test_path_directives import _replace_index_toctree, _tiny_png

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="symlink creation needs elevated rights on Windows"
)

INDEX = """\
Bundle
======

.. image:: img.png

.. literalinclude:: sub/inc.txt

.. include:: sub/inc.txt
   :literal:

.. literalinclude:: model.mmd
"""


def _write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")


def _real_tree(root: Path) -> None:
    """The bundle's real bytes, in the tree the links point into."""
    _write(root / "index.rst", INDEX)
    _write(root / "img.png", _tiny_png())
    _write(root / "sub/inc.txt", "INCLUDED_FROM_THE_CACHE\n")
    _write(root / "model.mmd", "graph TD; A-->B\n")
    # Present in the cache, never staged: a fix that walked the target tree
    # instead of the staged one would mount it.
    _write(root / "undeclared.rst", "Undeclared\n==========\n")


def _staged(tmp_path: Path, shape: str) -> Path:
    """Return the mount ``dir`` for one reporter shape.

    * ``staged`` — the root is a real directory whose files are individual
      symlinks into ``cache/`` (Bazel's sandbox, runfiles and external-repository
      staging);
    * ``via-dir-link`` — the same staged tree, with the root itself reached
      through a directory symlink;
    * ``generated`` — the reporter's second shape: the index is a real generated
      file in the sandbox spelling of ``bazel-out``, and only its data files are
      links into the execroot spelling of the same path.
    """
    cache = tmp_path / "cache" / "docs"
    _real_tree(cache)
    staged = tmp_path / "sandbox" / "docs"
    staged.mkdir(parents=True)
    names = ["index.rst", "img.png", "sub/inc.txt", "model.mmd"]
    if shape == "generated":
        _write(staged / "index.rst", INDEX)
        names.remove("index.rst")
    for name in names:
        link = staged / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(cache / name)
    if shape == "via-dir-link":
        (tmp_path / "linkroot").symlink_to(
            tmp_path / "sandbox", target_is_directory=True
        )
        return tmp_path / "linkroot" / "docs"
    return staged


def _host(make_host_project, mount_dir: Path, path_check: str) -> Path:
    host = make_host_project()
    write_ubproject_toml(
        host, [{"dir": str(mount_dir), "mount_at": "b", "path_check": path_check}]
    )
    _replace_index_toctree(host, "b/index")
    return host


def _build(make_app, host: Path):
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    return app


@pytest.mark.parametrize("shape", ["staged", "via-dir-link", "generated"])
def test_a_staged_bundle_is_not_an_escape(make_app, make_host_project, tmp_path, shape):
    """Every reference resolves into the cache, and every one is bundle-local.

    ``path_check = "error"``, so a false positive fails the build outright.
    """
    host = _host(make_host_project, _staged(tmp_path, shape), "error")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    html = (Path(app.outdir) / "b" / "index.html").read_text(encoding="utf-8")
    assert "INCLUDED_FROM_THE_CACHE" in html
    assert (Path(app.outdir) / "_images" / "img.png").is_file()
    # The walk still runs over the STAGED tree, not the one it links into.
    assert "b/undeclared" not in app.env.found_docs


@pytest.mark.parametrize("path_check", ["warn", "error"])
def test_a_genuine_escape_is_still_reported(
    make_app, make_host_project, tmp_path, path_check
):
    """A dependency no file of the bundle points at escapes, links or not.

    The staged layout is there so the identity set is actually built for this
    mount — the escape has to be rejected by it, not merely never reach it.
    """
    mount_dir = _staged(tmp_path, "staged")
    _write(tmp_path / "sandbox" / "outside.txt", "OUTSIDE\n")
    (mount_dir / "index.rst").unlink()
    _write(mount_dir / "index.rst", INDEX + "\n.. literalinclude:: ../outside.txt\n")
    host = _host(make_host_project, mount_dir, path_check)

    if path_check == "error":
        with pytest.raises(ExtensionError, match="outside its bundle root"):
            _build(make_app, host)
        return
    app = _build(make_app, host)
    assert warning_count(app, "mounts.path_escape") == 1, build_warnings(app)
    assert "outside.txt" in app._warning.getvalue()


def test_a_directory_link_out_of_the_bundle_is_still_an_escape(
    make_app, make_host_project, tmp_path
):
    """The identity set is the walk's files, and the walk follows no directory link
    by default.

    A directory symlink inside the bundle can bring in a whole outside tree, and
    nothing staged looks like that; the file reached through it stays an escape.
    """
    outside = tmp_path / "outside_assets"
    _write(outside / "secret.txt", "OUTSIDE_VIA_DIR_LINK\n")
    bundle = tmp_path / "bundle"
    _write(
        bundle / "index.rst",
        "Bundle\n======\n\n.. literalinclude:: assets/secret.txt\n",
    )
    (bundle / "assets").symlink_to(outside, target_is_directory=True)
    host = _host(make_host_project, bundle, "warn")

    app = _build(make_app, host)
    assert warning_count(app, "mounts.path_escape") == 1, build_warnings(app)
    shown = render_path(outside / "secret.txt", host)
    assert shown in app._warning.getvalue()


def test_a_file_link_out_of_the_bundle_is_no_longer_an_escape(
    make_app, make_host_project, tmp_path
):
    """The detection given up, pinned so it is a decision and not an accident.

    A file symlink inside the bundle whose target is outside it is exactly what
    a staged bundle is made of, so the two cannot be told apart. ubCode never
    reported it either: its check is lexical.
    """
    bundle = tmp_path / "bundle"
    outside = tmp_path / "outside.txt"
    _write(outside, "OUTSIDE_VIA_LINK\n")
    _write(
        bundle / "index.rst", "Bundle\n======\n\n.. literalinclude:: looks_local.txt\n"
    )
    (bundle / "looks_local.txt").symlink_to(outside)
    host = _host(make_host_project, bundle, "error")

    app = _build(make_app, host)  # must not raise
    assert warning_count(app) == 0, build_warnings(app)


def test_the_identity_set_is_only_built_for_a_candidate_escape(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """A bundle whose dependencies are all under its root never walks for it.

    Nothing of the identity set -- the walk of the root for file links, nor of
    the links the mount's walk followed -- runs at ``discover()`` or at the
    check for a mount with no dependency outside its root. Here the walk follows
    a directory link, and nothing is walked for the set all the same.
    """

    def _no_walk(_files: object) -> frozenset[str]:
        raise AssertionError("the identity set was built without a candidate escape")

    monkeypatch.setattr(mounter, "_link_targets", _no_walk)
    monkeypatch.setattr(mounter, "_followed_targets", _no_walk)
    bundle = tmp_path / "bundle"
    _real_tree(bundle)
    _write(tmp_path / "elsewhere" / "more.rst", "More\n====\n")
    (bundle / "linked").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    host = _host(make_host_project, bundle, "error")
    (host / "ubproject.toml").write_text(
        "[source]\nfollow_links = true\n\n"
        + (host / "ubproject.toml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    app = _build(make_app, host)
    assert warning_count(app, "mounts.path_escape") == 0, build_warnings(app)
    assert "b/linked/more" in app.env.found_docs


def test_the_identity_set_is_built_once_for_the_mount_that_needs_it(
    make_app, tmp_path, monkeypatch
):
    """Counted, not timed: of two mounts, only the staged one -- whose references
    resolve outside its root -- has its set built, once, however many references
    and documents it has; the real bundle beside it never walks for one."""
    calls: list[str] = []
    real_link_targets = mounter._link_targets

    def _counting(root: Path) -> frozenset[str]:
        calls.append(Path(root).name)
        return real_link_targets(root)

    monkeypatch.setattr(mounter, "_link_targets", _counting)
    _real_tree(tmp_path / "real")
    staged = _staged(tmp_path, "staged")
    host = tmp_path / "host"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   r/index\n   s/index\n")
    _write(
        host / "ubproject.toml",
        f'[[source.mounts]]\ndir = "../real"\nmount_at = "r"\npath_check = "error"\n\n'
        f'[[source.mounts]]\ndir = "{staged.as_posix()}"\nmount_at = "s"\n'
        'path_check = "error"\n',
    )
    app = _build(make_app, host)
    assert warning_count(app, "mounts.path_escape") == 0, build_warnings(app)
    assert calls == [staged.resolve().name]


# ---------------------------------------------------------------------------
# Recording: lexical paths (sphinx-needs#2450)
# ---------------------------------------------------------------------------

GENPAGE = """\
Generated page
==============

.. image:: img.png

.. literalinclude:: inc.txt
"""


def _bazel_layout(tmp_path: Path) -> tuple[Path, Path]:
    """The issue's probe repository: ``bazel-bin`` links to a cache outside it.

    Returns ``(host, cache)``. The host's ``ubproject.toml`` mounts
    ``../bazel-bin/gen`` at ``gen``, so the lexical path of the page is
    ``<repo>/bazel-bin/gen/genpage.rst`` and its resolved one
    ``<outside_repo>/cache/bin/gen/genpage.rst``.
    """
    cache = tmp_path / "outside_repo" / "cache" / "bin"
    _write(cache / "gen" / "genpage.rst", GENPAGE)
    _write(cache / "gen" / "img.png", _tiny_png())
    _write(cache / "gen" / "inc.txt", "GENERATED_INCLUDE\n")
    repo = tmp_path / "repo"
    host = repo / "docs"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   gen/genpage\n")
    (repo / "bazel-bin").symlink_to(cache, target_is_directory=True)
    _write(
        host / "ubproject.toml",
        '[[source.mounts]]\ndir = "../bazel-bin/gen"\nmount_at = "gen"\n'
        'path_check = "error"\n',
    )
    return host, cache


def test_a_page_through_a_symlink_records_its_lexical_path(make_app, tmp_path):
    """The path as configured, not the one the link resolves to.

    The resolved form depends on where the link target sits on this machine;
    the lexical one is what the user wrote and what ubCode computes
    (``../bazel-bin/gen/genpage.rst`` relative to the source directory). The
    physical consumers — an image, a ``literalinclude`` — still resolve.
    """
    host, _cache = _bazel_layout(tmp_path)
    app = _build(make_app, host)
    assert warning_count(app) == 0, build_warnings(app)

    recorded = Path(app.env.doc2path("gen/genpage", False))
    assert recorded == tmp_path / "repo" / "bazel-bin" / "gen" / "genpage.rst"
    relative = Path(os.path.relpath(recorded, host)).as_posix()
    assert relative == "../bazel-bin/gen/genpage.rst"
    html = (Path(app.outdir) / "gen" / "genpage.html").read_text(encoding="utf-8")
    assert "GENERATED_INCLUDE" in html
    assert (Path(app.outdir) / "_images" / "img.png").is_file()


def test_a_needs_source_path_is_the_lexical_one(make_app, tmp_path):
    """sphinx-needs' ``c.source.path`` for a need on such a page.

    It is computed from ``doc2path`` relative to the source directory, so it
    follows what this extension records — and now matches ubCode's.
    """
    pytest.importorskip("sphinx_needs")
    from sphinx_needs._source_facets import path_of
    from sphinx_needs.data import SphinxNeedsData

    host, cache = _bazel_layout(tmp_path)
    (host / "conf.py").write_text(
        'project = "host"\nextensions = ["sphinx_mounts", "sphinx_needs"]\n',
        encoding="utf-8",
    )
    (cache / "gen" / "genpage.rst").write_text(
        GENPAGE + "\n.. req:: A generated requirement\n   :id: REQ_GEN\n",
        encoding="utf-8",
    )
    app = _build(make_app, host)
    need = SphinxNeedsData(app.env).get_needs_view()["REQ_GEN"]
    assert path_of(need.source) == "../bazel-bin/gen/genpage.rst"


def test_a_listed_file_keeps_its_own_name_and_neighbours(make_app, tmp_path):
    """A ``files`` entry is recorded as listed, not as the file it links to.

    A build system names a staged file after its role and stores its bytes
    under another name: the docname comes from the LISTED name, and a
    relative reference is looked up beside the listed file — in the staged
    tree, where its staged neighbours are — not beside the link's target.
    """
    blobs = tmp_path / "blobs"
    _write(blobs / "0a1b.rst", "Notes\n=====\n\n.. literalinclude:: inc.txt\n")
    _write(blobs / "9f8e.txt", "STAGED_NEIGHBOUR\n")
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "notes.rst").symlink_to(blobs / "0a1b.rst")
    (staged / "inc.txt").symlink_to(blobs / "9f8e.txt")
    host = tmp_path / "host"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   rn/notes\n")
    _write(
        host / "ubproject.toml",
        '[[source.mounts]]\nfiles = ["../staged/notes.rst"]\nmount_at = "rn"\n'
        'path_check = "error"\n',
    )
    app = _build(make_app, host)
    assert warning_count(app) == 0, build_warnings(app)
    assert Path(app.env.doc2path("rn/notes", False)) == staged / "notes.rst"
    html = (Path(app.outdir) / "rn" / "notes.html").read_text(encoding="utf-8")
    assert "STAGED_NEIGHBOUR" in html


def _rebuild(make_app, host: Path, builddir: Path):
    app = make_app(srcdir=host, builddir=builddir, freshenv=False)
    app.build()
    return app


def test_an_edited_target_file_is_reread(make_app, tmp_path):
    """Sphinx's own mtime check follows the link from the lexical path."""
    host, cache = _bazel_layout(tmp_path)
    builddir = tmp_path / "build"
    make_app(srcdir=host, builddir=builddir, freshenv=True).build()
    page = cache / "gen" / "genpage.rst"
    page.write_text(
        GENPAGE.replace("Generated page", "Edited page!!"), encoding="utf-8"
    )
    later = page.stat().st_mtime + 5
    os.utime(page, (later, later))
    app = _rebuild(make_app, host, builddir)
    html = (Path(app.outdir) / "gen" / "genpage.html").read_text(encoding="utf-8")
    assert "Edited page!!" in html


def test_a_repointed_link_rereads_the_mount_even_with_older_files(make_app, tmp_path):
    """The resolved root still invalidates, though the recorded path does not move.

    Switching ``bazel-bin`` between two build configurations leaves the
    recorded, lexical paths unchanged, and the other configuration's outputs
    may well be OLDER than the last read, so Sphinx's mtime check alone would
    keep serving the first configuration's pages. While the paths were
    recorded resolved, the changed ``mounts`` value rebuilt the environment;
    now the mount's resolved root is compared across builds instead.
    """
    host, _cache = _bazel_layout(tmp_path)
    other = tmp_path / "outside_repo" / "cache" / "other"
    _write(
        other / "gen" / "genpage.rst", GENPAGE.replace("Generated page", "Other config")
    )
    _write(other / "gen" / "img.png", _tiny_png((0, 0, 0xFF)))
    _write(other / "gen" / "inc.txt", "OTHER_INCLUDE\n")
    for path in (other / "gen").iterdir():
        os.utime(path, (1_000_000_000, 1_000_000_000))
    builddir = tmp_path / "build"
    make_app(srcdir=host, builddir=builddir, freshenv=True).build()

    link = tmp_path / "repo" / "bazel-bin"
    link.unlink()
    link.symlink_to(other, target_is_directory=True)
    app = _rebuild(make_app, host, builddir)
    html = (Path(app.outdir) / "gen" / "genpage.html").read_text(encoding="utf-8")
    assert "Other config" in html
    assert "OTHER_INCLUDE" in html


def test_a_repointed_listed_file_is_reread_even_when_older(make_app, tmp_path):
    """The file-list twin: a LISTED file that is itself the link that moved.

    A ``files`` mount has no root directory to resolve, so each listed file's
    resolved path is compared across builds. Repointing the link at an older
    file leaves the lexical path and Sphinx's mtime check both unchanged; only
    that comparison re-reads the page.
    """
    first = tmp_path / "outside_repo" / "first.rst"
    second = tmp_path / "outside_repo" / "second.rst"
    _write(first, "Notes\n=====\n\nFIRST_TARGET\n")
    _write(second, "Notes\n=====\n\nSECOND_TARGET\n")
    os.utime(second, (1_000_000_000, 1_000_000_000))
    staged = tmp_path / "staged"
    staged.mkdir()
    link = staged / "notes.rst"
    link.symlink_to(first)
    host = tmp_path / "host"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   rn/notes\n")
    _write(
        host / "ubproject.toml",
        '[[source.mounts]]\nfiles = ["../staged/notes.rst"]\nmount_at = "rn"\n',
    )
    builddir = tmp_path / "build"
    make_app(srcdir=host, builddir=builddir, freshenv=True).build()

    link.unlink()
    link.symlink_to(second)
    app = _rebuild(make_app, host, builddir)
    html = (Path(app.outdir) / "rn" / "notes.html").read_text(encoding="utf-8")
    assert "SECOND_TARGET" in html
    assert "FIRST_TARGET" not in html


def test_the_identity_set_is_scoped_to_its_own_bundle(make_app, tmp_path):
    """One bundle's file links do not vouch for another bundle's references.

    Bundle A stages ``shared.txt`` as a file link, so a reference to that
    target is A's own. Bundle B reaches the same target with a ``..`` climb and
    holds no link to it: that is an escape of B, and exactly one is reported,
    naming ``mounts[1]``. Consulting every bundle's links at once would accept
    it.
    """
    outside = tmp_path / "cache" / "shared.txt"
    _write(outside, "SHARED\n")
    bundle_a = tmp_path / "a"
    _write(bundle_a / "index.rst", "A\n=\n\n.. literalinclude:: shared.txt\n")
    (bundle_a / "shared.txt").symlink_to(outside)
    bundle_b = tmp_path / "b"
    _write(bundle_b / "index.rst", "B\n=\n\n.. literalinclude:: ../cache/shared.txt\n")
    host = tmp_path / "host"
    _write(host / "conf.py", 'project = "host"\nextensions = ["sphinx_mounts"]\n')
    _write(host / "index.rst", "Host\n====\n\n.. toctree::\n\n   a/index\n   b/index\n")
    _write(
        host / "ubproject.toml",
        '[[source.mounts]]\ndir = "../a"\nmount_at = "a"\n\n'
        '[[source.mounts]]\ndir = "../b"\nmount_at = "b"\n',
    )
    app = _build(make_app, host)
    assert warning_count(app, "mounts.path_escape") == 1, build_warnings(app)
    (message,) = [w for w in build_warnings(app) if "path_escape" in w]
    assert "mounts[1]" in message, message
