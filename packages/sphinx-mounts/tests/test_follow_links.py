"""Following directory symlinks in a directory mount's walk (sphinx-needs#1975, symlink half).

The walker never descends into a directory symlink by default, so a bundle whose index
toctrees ``linked/page`` -- ``linked`` a link to a sibling directory -- loses the page
silently. ``[source] follow_links`` (the key ubCode's mount walks already inherit) turns
following on, and ``mounts_follow_links`` does the same for a project whose mounts come
from ``conf.py``. What has to hold, per ``design/mapping-contract.md`` §5.1, §7.1, §9:

* off by default, and unchanged when off;
* a document reached through a link is recorded at the path THROUGH the link (lexical);
* its references pass the confinement check, because the identity set is built with the
  same follow setting as the walk;
* a directory-symlink loop is a warning (``mounts.walk_error``) naming the mount and the
  path, the looped part is skipped and the rest still mounts -- never a crash;
* when the TOML governs, a ``mounts_follow_links`` set to something else is reported;
* repointing a followed link re-reads the documents behind it.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_needs_testkit import build_warnings, warning_count
from tests.conftest import patch_conf_py, write_ubproject_toml
from tests.test_path_directives import _replace_index_toctree, _tiny_png

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="symlink creation needs elevated rights on Windows"
)


def _of(app, warning_type: str) -> list[str]:
    return [w for w in build_warnings(app) if f"[{warning_type}]" in w]


def _write(path: Path, data: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def _bundle(tmp_path: Path, marker: str = "SIBLING_PAGE") -> Path:
    """``bundle/`` with ``linked -> ../sibling``, a directory OUTSIDE the bundle.

    The linked page references an image and a text file beside it, so a mounted
    copy of it has dependencies that resolve outside the bundle root.
    """
    bundle = tmp_path / "bundle"
    _write(
        bundle / "index.rst",
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n",
    )
    sibling = tmp_path / "sibling"
    _write(
        sibling / "page.rst",
        f"Page\n====\n\n{marker}\n\n.. image:: img.png\n\n.. literalinclude:: inc.txt\n",
    )
    _write(sibling / "img.png", _tiny_png())
    _write(sibling / "inc.txt", "BESIDE_THE_LINKED_PAGE\n")
    (bundle / "linked").symlink_to(sibling, target_is_directory=True)
    return bundle


def _toml(host: Path, mounts: list[dict], source: str = "") -> None:
    path = write_ubproject_toml(host, mounts)
    if source:
        path.write_text(
            f"[source]\n{source}\n\n" + path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )


def _build(make_app, host: Path, *, freshenv: bool = True):
    app = make_app(srcdir=host, freshenv=freshenv)
    app.build()
    return app


def _mounted(bundle: Path, **extra) -> list[dict]:
    return [{"dir": str(bundle), "mount_at": "ext", **extra}]


def test_off_by_default_the_link_is_not_followed(make_app, make_host_project, tmp_path):
    """Unchanged: the linked directory contributes nothing, and nothing is reported."""
    bundle = _bundle(tmp_path)
    (bundle / "index.rst").write_text("Bundle\n======\n", encoding="utf-8")
    host = make_host_project()
    _toml(host, _mounted(bundle))
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert "ext/linked/page" not in app.env.found_docs
    assert app.config.mounts_follow_links is False


def test_following_mounts_the_linked_tree_at_its_lexical_path(
    make_app, make_host_project, tmp_path
):
    """Mounted as ``ext/linked/page``, read through the link, and confined.

    ``path_check = "error"``: the page's image and include resolve into ``sibling/``,
    outside the bundle root, and pass only because the identity set followed the
    same link the walk did.
    """
    bundle = _bundle(tmp_path)
    host = make_host_project()
    _toml(host, _mounted(bundle, path_check="error"), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    assert "ext/linked/page" in app.env.found_docs
    assert Path(app.env.doc2path("ext/linked/page")) == bundle / "linked" / "page.rst"
    html = (Path(app.outdir) / "ext" / "linked" / "page.html").read_text(
        encoding="utf-8"
    )
    assert "SIBLING_PAGE" in html
    assert "BESIDE_THE_LINKED_PAGE" in html
    assert app.config.mounts_follow_links is True


def test_a_loop_is_reported_and_the_rest_still_mounts(
    make_app, make_host_project, tmp_path
):
    """``aaa/cycle -> ..`` points at the bundle itself: one warning, no crash."""
    bundle = _bundle(tmp_path)
    _write(bundle / "aaa" / "a.rst", "A\n=\n")
    _write(bundle / "zzz" / "z.rst", "Z\n=\n")
    (bundle / "aaa" / "cycle").symlink_to(bundle, target_is_directory=True)
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n   aaa/a\n   zzz/z\n",
        encoding="utf-8",
    )
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    walk_errors = _of(app, "mounts.walk_error")
    assert len(walk_errors) == 1, build_warnings(app)
    assert warning_count(app) == 1, build_warnings(app)
    assert "mounts[0] (dir=../bundle)" in walk_errors[0]
    assert "../bundle/aaa/cycle" in walk_errors[0]
    assert str(tmp_path) not in walk_errors[0]
    assert {"ext/index", "ext/linked/page", "ext/aaa/a", "ext/zzz/z"} <= set(
        app.env.found_docs
    )
    assert not any("cycle" in docname for docname in app.env.found_docs)


def test_a_loop_in_a_gated_mount_is_not_reported(make_app, make_host_project, tmp_path):
    """Gated off, its walk still runs for the attribution, and its problems are not
    reported -- as for every other problem of a gated mount."""
    bundle = _bundle(tmp_path)
    (bundle / "aaa").mkdir()
    (bundle / "aaa" / "cycle").symlink_to(bundle, target_is_directory=True)
    host = make_host_project()
    path = write_ubproject_toml(host, _mounted(bundle))
    path.write_text(
        "[source]\nfollow_links = true\n\n"
        + path.read_text(encoding="utf-8")
        + 'if = "var.edition == \'pro\'"\n\n[variants.data]\nedition = "basic"\n',
        encoding="utf-8",
    )
    _replace_index_toctree(host)
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert not _of(app, "mounts.walk_error")
    assert "ext/index" not in app.env.found_docs


def test_a_loop_in_a_rule_narrowed_mount_does_not_crash_the_attribution(
    make_app, make_host_project, tmp_path
):
    """A false variant rule narrows the mount, so its walk runs a second and third
    time for the attribution, which must survive the same loop silently."""
    bundle = _bundle(tmp_path)
    _write(bundle / "pro.rst", "Pro\n===\n")
    (bundle / "aaa").mkdir()
    (bundle / "aaa" / "cycle").symlink_to(bundle, target_is_directory=True)
    host = make_host_project()
    path = write_ubproject_toml(host, _mounted(bundle))
    path.write_text(
        "[source]\nfollow_links = true\n\n"
        + path.read_text(encoding="utf-8")
        + "\n[[source.variant_sources]]\nif = \"var.edition == 'pro'\"\n"
        'files = ["pro.rst"]\n\n[variants.data]\nedition = "basic"\n',
        encoding="utf-8",
    )
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert len(_of(app, "mounts.walk_error")) == 1, build_warnings(app)
    assert "ext/pro" not in app.env.found_docs
    assert "ext/linked/page" in app.env.found_docs


def test_conf_py_mounts_follow_with_the_confval(make_app, make_host_project, tmp_path):
    """No TOML: ``mounts_follow_links`` is the setting."""
    bundle = _bundle(tmp_path)
    host = make_host_project()
    patch_conf_py(host, repr(_mounted(bundle, path_check="error")))
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write("\nmounts_follow_links = True\n")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    assert "ext/linked/page" in app.env.found_docs


@pytest.mark.parametrize(
    ("source", "confval", "follows", "reported"),
    [
        pytest.param("follow_links = false", True, False, True, id="toml-false"),
        pytest.param("follow_links = true", False, True, True, id="toml-true"),
        # The TOML declares the mounts, so it describes the walk: its default holds.
        pytest.param("", True, False, True, id="toml-unset"),
        pytest.param("follow_links = true", True, True, False, id="agree"),
    ],
)
def test_the_toml_wins_and_a_different_confval_is_reported(
    make_app, make_host_project, tmp_path, source, confval, follows, reported
):
    bundle = _bundle(tmp_path)
    host = make_host_project()
    _toml(host, _mounted(bundle), source)
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write(f"\nmounts_follow_links = {confval}\n")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    conflicts = _of(app, "mounts.follow_links_conflict")
    assert len(conflicts) == (1 if reported else 0), build_warnings(app)
    assert ("ext/linked/page" in app.env.found_docs) is follows
    assert app.config.mounts_follow_links is follows
    if reported:
        assert "mounts_follow_links" in conflicts[0]
        assert "follow_links" in conflicts[0]
        # The file is named relative to confdir, as every mount path is.
        assert "ubproject.toml has" in conflicts[0]
        assert str(tmp_path) not in conflicts[0]


def test_a_toml_without_mounts_or_the_key_leaves_the_confval_in_charge(
    make_app, make_host_project, tmp_path
):
    """A ``ubproject.toml`` there only for other tools describes no walk."""
    bundle = _bundle(tmp_path)
    host = make_host_project()
    (host / "ubproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
    patch_conf_py(host, repr(_mounted(bundle)))
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write("\nmounts_follow_links = True\n")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert "ext/linked/page" in app.env.found_docs


def test_follow_links_must_be_a_boolean(make_app, make_host_project, tmp_path):
    bundle = _bundle(tmp_path)
    host = make_host_project()
    _toml(host, _mounted(bundle), 'follow_links = "yes"')
    with pytest.raises(ExtensionError, match="follow_links"):
        make_app(srcdir=host, freshenv=True)


def test_repointing_a_followed_link_rereads_its_documents(
    make_app, make_host_project, tmp_path
):
    """The other target's page is OLDER than the last build, so Sphinx's own mtime
    check would keep the first one; the resolved link is part of the mount's root
    signature, so the move is noticed."""
    bundle = _bundle(tmp_path, marker="FIRST_TARGET")
    other = tmp_path / "other"
    _write(
        other / "page.rst",
        "Page\n====\n\nSECOND_TARGET\n\n.. image:: img.png\n\n.. literalinclude:: inc.txt\n",
    )
    _write(other / "img.png", _tiny_png())
    _write(other / "inc.txt", "BESIDE_THE_LINKED_PAGE\n")
    past = time.time() - 3600
    for path in other.iterdir():
        os.utime(path, (past, past))
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    first = _build(make_app, host)
    assert warning_count(first) == 0, build_warnings(first)

    (bundle / "linked").unlink()
    (bundle / "linked").symlink_to(other, target_is_directory=True)
    second = _build(make_app, host, freshenv=False)

    # A second application in one process re-registers Sphinx's own nodes and
    # warns about it; only this extension's warnings are this test's business.
    assert not [w for w in build_warnings(second) if "[mounts." in w]
    html = (Path(second.outdir) / "ext" / "linked" / "page.html").read_text(
        encoding="utf-8"
    )
    assert "SECOND_TARGET" in html
