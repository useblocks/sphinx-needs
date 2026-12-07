"""Bundles whose files are symlinks into another tree (sphinx-needs#1852).

A build system that stages a bundle — Bazel's sandbox and runfiles trees, its
external repositories, its generated ``bazel-out`` data — makes the mount root a
real directory of per-file symlinks into a cache or an execroot with a different
spelling. Sphinx resolves the target of an image or a ``literalinclude`` before it
records the dependency (8.1 on; 7.4 and 8.0 record it lexically and the check
resolves it), so the dependency lands in the OTHER tree, and the confinement check
reported every bundle-local reference as an escape.

A dependency is now accepted when it is under the resolved root OR is the resolved
target of a file under that root. No Bazel is needed to reproduce either: the
shapes below are plain file symlinks.

What has to stay true, and is fenced here:

* a genuine escape — a dependency no file of the bundle points at — is still
  reported, at both ``warn`` and ``error``;
* a file reached through a DIRECTORY symlink inside the bundle that points out is
  still an escape: the identity set is walked without following directory links;
* the identity set is built lazily: a bundle with no candidate escape never walks.

What is deliberately given up: a FILE symlink inside the bundle that points out of
it is no longer reported. It is structurally identical to a staged file.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_mounts import mounter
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
    """The identity set is walked without following directory links.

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
    assert str((outside / "secret.txt").resolve()) in app._warning.getvalue()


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
    """A bundle whose dependencies are all under its root never walks.

    The walk is one ``realpath`` per link in the bundle, so it is paid only by
    a mount that has a dependency outside its root.
    """

    def _no_walk(_root: Path) -> frozenset[str]:
        raise AssertionError("the identity set was built without a candidate escape")

    monkeypatch.setattr(mounter, "_link_targets", _no_walk)
    bundle = tmp_path / "bundle"
    _real_tree(bundle)
    host = _host(make_host_project, bundle, "error")
    app = _build(make_app, host)
    assert warning_count(app, "mounts.path_escape") == 0, build_warnings(app)
