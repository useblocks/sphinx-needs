"""Following directory symlinks in a directory mount's walk (sphinx-needs#1975, symlink half).

The walker never descends into a directory symlink by default, so a bundle whose index
toctrees ``linked/page`` -- ``linked`` a link to a sibling directory -- loses the page
silently. ``[source] follow_links`` (the key ubCode's mount walks already inherit) turns
following on, and ``mounts_follow_links`` does the same for a project whose mounts come
from ``conf.py``. What has to hold, per ``design/mapping-contract.md`` §5.1, §7.1, §9:

* off by default, and unchanged when off;
* a document reached through a link is recorded at the path THROUGH the link (lexical);
* its references pass the confinement check, because the identity set reaches behind
  exactly the directory links the walk followed (and takes every file link under the
  root, unfiltered): a directory link the walk skips legitimises nothing;
* only a link the walk would enter is followed; one back to the host's source directory,
  the mount root or an ancestor of either is not, and is a warning (``mounts.walk_error``),
  as is a loop, naming the mount and the path relative to confdir; the skipped part is
  skipped and the rest still mounts -- never a crash; a dangling link is silent;
* when the TOML governs, a ``mounts_follow_links`` set to something else is reported;
* repointing a followed link re-reads the documents behind it.
"""

from __future__ import annotations

import contextlib
import os
import signal
import tempfile
import time
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_mounts import mounter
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


# ---------------------------------------------------------------------------
# The walk decides: identity set, dangling links, loops, links back into the host
# (design/mapping-contract.md §5.1, §9)
# ---------------------------------------------------------------------------


def _escaping_bundle(tmp_path: Path) -> tuple[Path, Path]:
    """A bundle whose page includes ``../outside/secret.txt`` -- a genuine ``..``
    escape -- beside a directory ``outside/`` that a link inside the bundle names."""
    outside = tmp_path / "outside"
    _write(outside / "secret.txt", "OUTSIDE_SECRET\n")
    bundle = tmp_path / "bundle"
    _write(
        bundle / "index.rst",
        "Bundle\n======\n\n.. literalinclude:: ../outside/secret.txt\n",
    )
    return bundle, outside


@pytest.mark.parametrize(
    "shape",
    ["hidden", "gitignored", "excluded", "excluded-with-include", "host-excluded"],
)
def test_a_link_the_walk_skips_legitimises_nothing(
    make_app, make_host_project, tmp_path, shape
):
    """The identity set reaches behind only the links the walk FOLLOWED (revA k3b: a hidden
    ``.cache -> /usr`` accepted any escape into ``/usr``, after walking all of it).

    The link points at the directory the escape lands in; the walk never enters it
    -- hidden, gitignored, excluded by the mount, excluded by the host -- so the
    escape stays an escape, at ``path_check = "error"``. ``exclude`` keeps the
    walk out of the link with ``include`` set too.
    """
    bundle, outside = _escaping_bundle(tmp_path)
    name = ".cache" if shape == "hidden" else "cache"
    (bundle / name).symlink_to(outside, target_is_directory=True)
    extra: dict = {"path_check": "error"}
    if shape == "gitignored":
        (bundle / ".git").mkdir()
        _write(bundle / ".gitignore", "cache\n")
    if shape.startswith("excluded"):
        extra["exclude"] = ["cache"]
    if shape == "excluded-with-include":
        extra["include"] = ["*.rst"]
    host = make_host_project()
    _toml(host, _mounted(bundle, **extra), "follow_links = true")
    if shape == "host-excluded":
        with (host / "conf.py").open("a", encoding="utf-8") as conf:
            conf.write('\nexclude_patterns = ["cache"]\n')
    _replace_index_toctree(host, "ext/index")

    with pytest.raises(ExtensionError, match="outside its bundle root"):
        _build(make_app, host)


@pytest.mark.parametrize("follow", [False, True])
def test_include_narrows_the_documents_not_the_bundle(
    make_app, make_host_project, tmp_path, follow
):
    """``include`` chooses which files are DOCUMENTS; it does not shrink the bundle.

    A Bazel bundle narrows ``include`` to ``*.rst`` while its images are staged file
    links into a cache: the image is still the bundle's own and passes at
    ``path_check = "error"``. With following on, so is a text file behind a followed
    link. Every file link under the root counts, and every file behind a followed
    link: ``include`` filters neither.
    """
    cache = tmp_path / "cache"
    _write(cache / "img.png", _tiny_png())
    _write(cache / "assets" / "inc.txt", "BEHIND_A_FOLLOWED_LINK\n")
    bundle = tmp_path / "bundle"
    body = ".. image:: img.png\n"
    if follow:
        body += "\n.. literalinclude:: assets/inc.txt\n"
        (bundle / "assets").parent.mkdir(parents=True, exist_ok=True)
        (bundle / "assets").symlink_to(cache / "assets", target_is_directory=True)
    _write(bundle / "index.rst", f"Bundle\n======\n\n{body}")
    (bundle / "img.png").symlink_to(cache / "img.png")
    host = make_host_project()
    _toml(
        host,
        _mounted(bundle, path_check="error", include=["*.rst"]),
        f"follow_links = {str(follow).lower()}",
    )
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_a_non_document_file_the_walk_visits_is_the_bundles_own(
    make_app, make_host_project, tmp_path
):
    """The other direction: a ``.txt`` behind a followed link is a file the walk
    visited, though no document, so a reference to it resolves to one of the
    bundle's own files and passes at ``error``."""
    bundle, outside = _escaping_bundle(tmp_path)
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. literalinclude:: cache/secret.txt\n", encoding="utf-8"
    )
    (bundle / "cache").symlink_to(outside, target_is_directory=True)
    host = make_host_project()
    _toml(host, _mounted(bundle, path_check="error"), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_dangling_links_are_skipped_in_silence(make_app, make_host_project, tmp_path):
    """A link whose target is gone -- a Bazel convenience link after ``bazel clean``
    -- is an ordinary shape: no warning, so ``-W`` does not fail, and the rest mounts.
    Both kinds: a directory link and a file link with a document suffix."""
    bundle = _bundle(tmp_path)
    (bundle / "bazel-bin").symlink_to(tmp_path / "gone", target_is_directory=True)
    (bundle / "stale.rst").symlink_to(tmp_path / "gone.rst")
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert {"ext/index", "ext/linked/page"} <= set(app.env.found_docs)
    assert "ext/stale" not in app.env.found_docs


def _looping_bundle(tmp_path: Path, name: str) -> Path:
    """``aaa/bbb/<name> -> aaa``: a loop below the mount root, not to it."""
    bundle = _bundle(tmp_path)
    _write(bundle / "aaa" / "a.rst", "A\n=\n")
    _write(bundle / "aaa" / "bbb" / "b.rst", "B\n=\n")
    (bundle / "aaa" / "bbb" / name).symlink_to(bundle / "aaa", target_is_directory=True)
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n   aaa/a\n   aaa/bbb/b\n",
        encoding="utf-8",
    )
    return bundle


@pytest.mark.parametrize("shape", ["hidden", "gitignored", "excluded", "host-excluded"])
def test_a_loop_on_a_link_the_walk_skips_is_silent(
    make_app, make_host_project, tmp_path, shape
):
    """Only a loop the walk would actually ENTER is a problem; one on a link it
    skips anyway is nobody's business (ubCode reports the same set)."""
    name = ".cycle" if shape == "hidden" else "cycle"
    bundle = _looping_bundle(tmp_path, name)
    extra: dict = {}
    if shape == "gitignored":
        (bundle / ".git").mkdir()
        _write(bundle / "aaa" / "bbb" / ".gitignore", "cycle\n")
    if shape == "excluded":
        extra["exclude"] = ["aaa/bbb/cycle"]
    host = make_host_project()
    _toml(host, _mounted(bundle, **extra), "follow_links = true")
    if shape == "host-excluded":
        with (host / "conf.py").open("a", encoding="utf-8") as conf:
            conf.write('\nexclude_patterns = ["aaa/bbb/cycle"]\n')
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert {"ext/aaa/a", "ext/aaa/bbb/b"} <= set(app.env.found_docs)


def test_a_loop_on_a_walked_link_is_reported_once(
    make_app, make_host_project, tmp_path
):
    """One warning, naming both paths relative to confdir; every real directory is
    descended once, so each page is mounted once, never again through the loop."""
    bundle = _looping_bundle(tmp_path, "cycle")
    host = make_host_project()
    _toml(host, _mounted(bundle, path_check="error"), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    (walk_error,) = _of(app, "mounts.walk_error")
    assert warning_count(app) == 1, build_warnings(app)
    assert "../bundle/aaa/bbb/cycle" in walk_error
    assert "its own ancestor ../bundle/aaa" in walk_error
    assert str(tmp_path) not in walk_error
    mounted = {d for d in app.env.found_docs if d.startswith("ext/")}
    assert mounted == {"ext/index", "ext/linked/page", "ext/aaa/a", "ext/aaa/bbb/b"}


@pytest.mark.parametrize(
    ("target", "reason"),
    [
        ("srcdir", "would publish the host's pages"),
        ("srcdir-parent", "would publish the host's pages"),
        ("mount-root", "would re-enter the mount"),
        ("mount-root-parent", "would re-enter the mount"),
    ],
)
def test_a_link_back_into_the_host_or_the_mount_is_not_followed(
    make_app, make_host_project, tmp_path, target, reason
):
    """A followed link to the host's source directory, to the mount root, or to an
    ancestor of either would mount the host (or the bundle) a second time under the
    prefix (revA k3a, revB P3). It is not descended -- nothing behind it is walked or
    mounted -- and is reported once, relative to confdir, saying why."""
    bundle = _bundle(tmp_path / "x")
    host = make_host_project()
    resolved = {
        "srcdir": host,
        "srcdir-parent": tmp_path,
        "mount-root": bundle,
        "mount-root-parent": tmp_path / "x",
    }[target]
    (bundle / "back").symlink_to(resolved, target_is_directory=True)
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    (walk_error,) = _of(app, "mounts.walk_error")
    assert warning_count(app) == 1, build_warnings(app)
    assert "../x/bundle/back" in walk_error
    assert reason in walk_error
    assert str(tmp_path) not in walk_error
    assert not any("back" in docname for docname in app.env.found_docs)
    assert "ext/linked/page" in app.env.found_docs


def test_a_page_a_rule_removes_behind_a_followed_link_stays_attributed(
    make_app, make_host_project, tmp_path
):
    """The attribution walks as ``discover()`` walks, links followed: a page a false
    variant rule removes from behind a followed link is credited to the rule, so the
    bundle's toctree entry for it is downgraded to INFO rather than a warning."""
    bundle = _bundle(tmp_path)
    _write(tmp_path / "sibling" / "pro.rst", "Pro\n===\n")
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n   linked/pro\n",
        encoding="utf-8",
    )
    host = make_host_project()
    path = write_ubproject_toml(host, _mounted(bundle))
    path.write_text(
        "[source]\nfollow_links = true\n\n"
        + path.read_text(encoding="utf-8")
        + "\n[[source.variant_sources]]\nif = \"var.edition == 'pro'\"\n"
        'files = ["linked/pro.rst"]\n\n[variants.data]\nedition = "basic"\n',
        encoding="utf-8",
    )
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert "ext/linked/pro" not in app.env.found_docs
    assert "ext/linked/page" in app.env.found_docs
    assert warning_count(app) == 0, build_warnings(app)
    assert "mounts.variant_excluded_reference" in app._status.getvalue()


# ---------------------------------------------------------------------------
# Round 4: the identity set mirrors the root check; the walk always ends; a loop
# an ancestor's ignore file hides is silent (design/mapping-contract.md §5.1, §9)
# ---------------------------------------------------------------------------


class _DeadlineExpired(BaseException):
    """Not an ``Exception``, let alone an ``OSError`` (which ``TimeoutError`` is):
    ``Path.is_dir()`` and every ``except Exception`` on the way would swallow one
    raised inside them and let the hang go on."""


@contextlib.contextmanager
def _deadline(seconds: int):
    """Fail, rather than hang, a test of something that must terminate."""

    def _expired(_signum, _frame):
        raise _DeadlineExpired(f"did not finish within {seconds} s")

    previous = signal.signal(signal.SIGALRM, _expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


@pytest.mark.parametrize("follow", [False, True])
def test_a_staged_bundles_hidden_and_excluded_assets_are_its_own(
    make_app, make_host_project, tmp_path, follow
):
    """Every file link under the root counts, unfiltered, as every real file under
    the root does (revA v2h). The staged twin of a real bundle includes a snippet
    from a host-excluded ``internals/`` and an asset from a hidden ``.assets/``:
    the real bundle passes the root check with both, and so must the staged one."""
    cache = tmp_path / "cache"
    _write(
        cache / "index.rst",
        "Staged\n======\n\n"
        ".. literalinclude:: internals/snippet.txt\n\n"
        ".. literalinclude:: .assets/logo.txt\n",
    )
    _write(cache / "internals" / "snippet.txt", "INTERNAL_SNIPPET\n")
    _write(cache / ".assets" / "logo.txt", "HIDDEN_ASSET\n")
    staged = tmp_path / "staged"
    for name in ("index.rst", "internals/snippet.txt", ".assets/logo.txt"):
        (staged / name).parent.mkdir(parents=True, exist_ok=True)
        (staged / name).symlink_to(cache / name)
    host = make_host_project()
    _toml(
        host,
        _mounted(staged, path_check="error", exclude=["internals"]),
        f"follow_links = {str(follow).lower()}",
    )
    with (host / "conf.py").open("a", encoding="utf-8") as conf:
        conf.write('\nexclude_patterns = ["_build", "**/internals/**"]\n')
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    html = (Path(app.outdir) / "ext" / "index.html").read_text(encoding="utf-8")
    assert "INTERNAL_SNIPPET" in html
    assert "HIDDEN_ASSET" in html


@pytest.mark.parametrize(
    "name",
    [
        "trail ",
        "tab\t",
        "#hash",
        "!bang",
        "a*b",
        "q?",
        "[x]",
        "h[1]",
        "{b,c}",
        "back\\s",
    ],
    ids=repr,
)
def test_a_link_back_into_the_host_with_any_name_ends_the_walk(
    make_app, make_host_project, tmp_path, name
):
    """The not-followed link is excluded by a pattern the walk restarts with, and the
    pattern names it exactly whatever its name: a trailing space or tab, which a
    gitignore line drops, and every glob character (revA v2b, revB X03). It used to
    restart for ever."""
    bundle = _bundle(tmp_path)
    host = make_host_project()
    (bundle / name).symlink_to(host, target_is_directory=True)
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    with _deadline(60):
        app = _build(make_app, host)

    (walk_error,) = _of(app, "mounts.walk_error")
    assert "would publish the host's pages" in walk_error
    # Named, not shown as a bare `.`: confdir is the source directory here.
    assert "points to the host's source directory (.)" in walk_error
    assert warning_count(app) == 1, build_warnings(app)
    assert set(app.env.found_docs) - {"index"} == {"ext/index", "ext/linked/page"}


def test_a_link_whose_exclusion_does_not_take_stops_following(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """The structural guard: a blocked link that comes up again -- its exclusion
    failed, whatever the reason -- never restarts the walk a second time. The mount
    is walked once more without following, and that is reported as an error."""
    monkeypatch.setattr(mounter, "_glob_literal", lambda _relative: "never-matches")
    bundle = _bundle(tmp_path)
    host = make_host_project()
    (bundle / "back").symlink_to(host, target_is_directory=True)
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    with _deadline(60):
        app = _build(make_app, host)

    (walk_error,) = _of(app, "mounts.walk_error")
    assert "../bundle/back" in walk_error
    assert "no directory symlink of this mount is followed" in walk_error
    assert "ERROR" in app._warning.getvalue()
    assert set(app.env.found_docs) - {"index"} == {"ext/index"}


@pytest.mark.parametrize("ignored_in", ["root", "middle"])
def test_a_loop_an_ancestors_ignore_file_hides_is_silent(
    make_app, make_host_project, tmp_path, ignored_in
):
    """``.gitignore`` names ``cache`` in the bundle root, or in a directory between
    the root and the link: the walk never enters ``sub/cache`` or
    ``sub/deep/cache``, so their loops are nobody's business (revA v2a, a link one
    and two levels down)."""
    bundle = _bundle(tmp_path)
    (bundle / ".git").mkdir()
    _write(bundle / "sub" / "deep" / "d.rst", "D\n=\n")
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n   sub/deep/d\n",
        encoding="utf-8",
    )
    (bundle / "sub" / "cache").symlink_to(bundle, target_is_directory=True)
    (bundle / "sub" / "deep" / "cache").symlink_to(
        bundle / "sub", target_is_directory=True
    )
    _write(bundle / ("." if ignored_in == "root" else "sub") / ".gitignore", "cache\n")
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert "ext/sub/deep/d" in app.env.found_docs


@pytest.mark.parametrize("target", ["srcdir", "elsewhere"])
def test_a_host_excluded_link_is_not_followed_and_not_reported(
    make_app, make_host_project, tmp_path, target
):
    """A link the host's ``exclude_patterns`` drop (``bazel-*``) is never followed:
    nothing below it would be kept, and an output base behind it would be walked on
    every build (revA v2c). Pointing back into the host, it is not reported either
    (revB X02): the host excludes it anyway."""
    bundle = _bundle(tmp_path)
    host = make_host_project()
    _write(tmp_path / "elsewhere" / "page.rst", "E\n=\n")
    (bundle / "bazel-out").symlink_to(
        host if target == "srcdir" else tmp_path / "elsewhere",
        target_is_directory=True,
    )
    _toml(host, _mounted(bundle), "follow_links = true")
    with (host / "conf.py").open("a", encoding="utf-8") as conf:
        conf.write('\nexclude_patterns = ["_build", "bazel-*"]\n')
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    followed = [path for path, _ in app.env.project._followed_links[0]]
    assert followed == [str(bundle / "linked")]


# ---------------------------------------------------------------------------
# Fix round 5: the loop check reads the ignore files the WALK reads, on the path
# the walk takes; the identity set's three edges (design/mapping-contract.md §5.1, §9)
# ---------------------------------------------------------------------------


def test_a_loop_only_an_ignore_file_above_the_mount_root_names_is_reported(
    make_app, make_host_project, tmp_path
):
    """The walk reads no ignore file above the mount root, so it enters a link only
    such a file names: a loop there is reported, as any loop the walk enters
    (revA v3j3). A repository's own ``.gitignore`` holds the pattern; the bundle is
    a directory inside that repository."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    _write(repo / ".gitignore", "cache\n")
    bundle = _bundle(repo)
    _write(bundle / "inside" / "cache" / "c.rst", "C\n=\n")
    (bundle / "sub" / "deep").mkdir(parents=True)
    (bundle / "sub" / "deep" / "cache").symlink_to(
        bundle / "sub", target_is_directory=True
    )
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n   inside/cache/c\n",
        encoding="utf-8",
    )
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert "ext/inside/cache/c" in app.env.found_docs  # the walk ignored nothing
    (walk_error,) = _of(app, "mounts.walk_error")
    assert "../repo/bundle/sub/deep/cache" in walk_error
    assert warning_count(app) == 1, build_warnings(app)


# Whether the walk enters ``cache`` in each shape of :func:`_cache_loop`.
_ENTERS_CACHE = {
    # a repository above the mount root: the mount's own .gitignore counts
    "git-above": False,
    "git-two-above": False,
    "jj-above": False,
    "nested": False,
    "linked-root": False,
    "git-file-above": False,
    # the other ignore rules the walk reads
    "jj-at-root": False,
    "dir-only": False,
    "dot-ignore": False,
    "dot-ignore-nested": False,
    "exclude-dir-only": False,
    # and the ones it does not
    "no-repository": True,
    "info-exclude": True,
    "nested-repository": True,
    "gitignore-off": True,
    "tmpdir-in-repository": True,
    "linked-root-out-of-repository": True,
    # a .gitignore above a nested repository, with none above the mount root
    "nested-repository-root-names-sub": True,
    "nested-repository-root-names-sub-tmpdir-in-repository": True,
}


def _cache_loop(tmp_path: Path, shape: str, monkeypatch) -> tuple[Path, dict]:
    """A real ``twin/cache`` and a loop ``sub/cache`` (to the mount root), at paths
    every ignore rule here judges alike (revA's ``v4shapes``, revB's ``probe_v7``):
    the walk enters the loop exactly when it mounts the twin's page.

    Returns the directory to mount and the mount's keys. For ``linked-root`` the
    directory is a link to the bundle from outside its repository, and for
    ``linked-root-out-of-repository`` a link from inside a repository to a bundle
    outside one: the walk canonicalizes either."""
    repo = tmp_path / "repo"
    bundle = repo / "mid" / "bundle" if shape == "git-two-above" else repo / "bundle"
    if shape == "linked-root-out-of-repository":
        bundle = tmp_path / "outside" / "bundle"
    _write(bundle / "index.rst", "Bundle\n======\n")
    names_sub = shape.startswith("nested-repository-root-names-sub")
    nested = names_sub or shape in {"nested", "nested-repository", "dot-ignore-nested"}
    below = bundle / "sub" if nested else bundle
    extra: dict = {}
    if shape in {
        "git-above",
        "git-two-above",
        "nested",
        "linked-root",
        "linked-root-out-of-repository",
    }:
        (repo / ".git").mkdir(parents=True)
    if shape == "git-file-above":  # a worktree's or a submodule's
        _write(repo / ".git", "gitdir: ../main/.git/worktrees/repo\n")
    if shape == "jj-above":
        (repo / ".jj").mkdir(parents=True)
    if shape == "jj-at-root":
        (bundle / ".jj").mkdir()
    if shape in {"dir-only", "gitignore-off"}:
        (bundle / ".git").mkdir()
    if shape == "nested-repository":
        (repo / ".git").mkdir(parents=True)
        (bundle / "sub" / ".git").mkdir(parents=True)
        below = bundle
    if shape == "gitignore-off":
        extra["gitignore"] = False
    if names_sub:
        (bundle / "sub" / ".git").mkdir(parents=True)
    if shape.endswith("tmpdir-in-repository"):
        temporary = tmp_path / "other" / "tmp"
        temporary.mkdir(parents=True)
        (tmp_path / "other" / ".git").mkdir()
        monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    if shape == "info-exclude":
        _write(repo / ".git" / "info" / "exclude", "cache\n")
    elif shape in {"dot-ignore", "dot-ignore-nested"}:
        _write(below / ".ignore", "cache\n")
    elif shape == "dir-only":
        _write(below / ".gitignore", "cache/\n")
    elif shape == "exclude-dir-only":
        extra["exclude"] = ["cache/"]
    elif names_sub:
        _write(bundle / ".gitignore", "sub\n")
    else:
        _write(below / ".gitignore", "cache\n")
    twin = bundle / "sub" if nested else bundle
    _write(twin / "twin" / "cache" / "p.rst", ":orphan:\n\nP\n=\n")
    link = bundle / "sub" / "deep" / "cache" if nested else bundle / "sub" / "cache"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(bundle, target_is_directory=True)
    if shape == "linked-root":
        (tmp_path / "bundle").symlink_to(bundle, target_is_directory=True)
        return tmp_path / "bundle", extra
    if shape == "linked-root-out-of-repository":
        (repo / "bundle").symlink_to(bundle, target_is_directory=True)
        return repo / "bundle", extra
    return bundle, extra


@pytest.mark.parametrize("shape", list(_ENTERS_CACHE))
def test_a_loop_is_reported_exactly_when_the_walk_enters_it(
    make_app, make_host_project, tmp_path, monkeypatch, shape
):
    """The loop check asks of a copy of the link's path what the walk's filters
    would say, so it must see what the walk sees -- the ``.gitignore``, the
    ``.ignore``, a directory-only pattern, the mount's ``exclude`` and
    ``gitignore`` -- and nothing it does not: a repository is one when the walk
    finds one (a ``.git`` or ``.jj`` above the mount root makes the mount's own
    ``.gitignore`` count, revA MUST-V4-1), never because of where the system's
    temporary directory is (revB N1), and ``.git/info/exclude`` the walk never
    reads. The twin is the oracle: the loop is reported iff it is mounted."""
    if shape == "no-repository":
        ancestors = [tmp_path, *tmp_path.parents]
        assert not any((p / m).exists() for p in ancestors for m in (".git", ".jj"))
    mount_dir, extra = _cache_loop(tmp_path, shape, monkeypatch)
    host = make_host_project()
    _toml(host, _mounted(mount_dir, **extra), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    entered = _ENTERS_CACHE[shape]
    twins = {d for d in app.env.found_docs if d.endswith("cache/p")}
    assert bool(twins) is entered, twins  # what the walk did
    walk_errors = _of(app, "mounts.walk_error")
    assert len(walk_errors) == int(entered), walk_errors  # what the check said
    assert warning_count(app) == int(entered), build_warnings(app)


def _unreadable_ignore_file_bundle(tmp_path: Path) -> Path:
    """``sub/deep/cache -> sub`` in a repository whose root ``.gitignore`` names
    ``cache``, so the walk does not enter the loop, and a ``sub/.gitignore`` that
    names nothing here."""
    bundle = tmp_path / "bundle"
    _write(bundle / "index.rst", "Bundle\n======\n")
    (bundle / ".git").mkdir()
    _write(bundle / ".gitignore", "cache\n")
    _write(bundle / "sub" / ".gitignore", "other\n")
    (bundle / "sub" / "deep").mkdir(parents=True)
    (bundle / "sub" / "deep" / "cache").symlink_to(
        bundle / "sub", target_is_directory=True
    )
    return bundle


def test_an_ignore_file_the_check_cannot_read_is_disregarded(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """The walk disregards an ignore file it cannot read, in silence, so the loop
    check must neither crash on one (revB N2: a ``.gitignore`` of mode 000, as a
    user who is not root) nor give up its judgement: it judges by the files it can
    read. Simulated, because root reads any file: copying ``sub/.gitignore`` raises
    ``PermissionError``. That file names nothing here, and the root's ``.gitignore``
    still keeps the walk out of the loop, so the loop is silent."""
    bundle = _unreadable_ignore_file_bundle(tmp_path)
    copyfile = mounter.shutil.copyfile

    def unreadable(source, target, *args, **kwargs):
        if Path(source) == bundle / "sub" / ".gitignore":
            raise PermissionError(13, "Permission denied", str(source))
        return copyfile(source, target, *args, **kwargs)

    monkeypatch.setattr(mounter.shutil, "copyfile", unreadable)
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)


def test_a_loop_check_that_cannot_be_made_reports_the_loop(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """With no temporary directory for its copy the check cannot judge the loop, so
    it is reported, as one the walk entered -- the build goes on either way."""
    bundle = _unreadable_ignore_file_bundle(tmp_path)

    def no_space(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(mounter.tempfile, "TemporaryDirectory", no_space)
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    (walk_error,) = _of(app, "mounts.walk_error")
    assert "../bundle/sub/deep/cache" in walk_error
    assert warning_count(app) == 1, build_warnings(app)


def test_a_loop_below_a_followed_link_is_judged_on_the_path_the_walk_takes(
    make_app, make_host_project, tmp_path
):
    """The ignore files that count are the ones on the walk's LEXICAL path through a
    followed link -- the mount root's ``.gitignore`` names ``linked/sub/loop`` --
    never those around the link's target, which the walk does not read (the shape
    ubCode got wrong, P6). The walk does not enter the link, so its loop is silent."""
    bundle = _bundle(tmp_path)
    (bundle / ".git").mkdir()
    _write(bundle / ".gitignore", "/linked/sub/loop\n")
    sibling = tmp_path / "sibling"
    _write(sibling / "sub" / "s.rst", "S\n=\n")
    (sibling / "sub" / "loop").symlink_to(sibling, target_is_directory=True)
    (bundle / "index.rst").write_text(
        "Bundle\n======\n\n.. toctree::\n\n   linked/page\n   linked/sub/s\n",
        encoding="utf-8",
    )
    host = make_host_project()
    _toml(host, _mounted(bundle), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert "ext/linked/sub/s" in app.env.found_docs


def test_a_hidden_staged_file_link_is_the_bundles_own(
    make_app, make_host_project, tmp_path
):
    """A FILE link with a hidden name counts like any other (revB Y01)."""
    _write(tmp_path / "cache" / "img.txt", "HIDDEN_STAGED_FILE\n")
    bundle = tmp_path / "bundle"
    _write(bundle / "index.rst", "B\n=\n\n.. literalinclude:: .img.txt\n")
    (bundle / ".img.txt").symlink_to(tmp_path / "cache" / "img.txt")
    host = make_host_project()
    _toml(host, _mounted(bundle, path_check="error"))
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)


def test_a_link_the_walk_skips_inside_a_followed_link_legitimises_nothing(
    make_app, make_host_project, tmp_path
):
    """Behind a followed link, a hidden directory link is one the walk never follows,
    so what is behind it is not the bundle's own (revB Y03)."""
    _write(tmp_path / "o2" / "secret.txt", "SECRET\n")
    _write(tmp_path / "o1" / "p.txt", "P\n")
    (tmp_path / "o1" / ".n").symlink_to(tmp_path / "o2", target_is_directory=True)
    bundle = tmp_path / "bundle"
    _write(bundle / "index.rst", "B\n=\n\n.. literalinclude:: linked/.n/secret.txt\n")
    (bundle / "linked").symlink_to(tmp_path / "o1", target_is_directory=True)
    host = make_host_project()
    _toml(host, _mounted(bundle, path_check="warn"), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)

    assert len(_of(app, "mounts.path_escape")) == 1, build_warnings(app)


def test_every_followed_link_counts_nested_ones_too(
    make_app, make_host_project, tmp_path
):
    """Two followed links, and one followed inside a third: a reference through each
    is the bundle's own (revB Y05)."""
    for name in ("o1", "o2", "o3"):
        _write(tmp_path / name / f"{name}.txt", f"{name}\n")
    (tmp_path / "o2" / "inner").symlink_to(tmp_path / "o3", target_is_directory=True)
    bundle = tmp_path / "bundle"
    refs = ("a/o1.txt", "z/o2.txt", "z/inner/o3.txt")
    _write(
        bundle / "index.rst",
        "B\n=\n\n" + "".join(f".. literalinclude:: {ref}\n\n" for ref in refs),
    )
    (bundle / "a").symlink_to(tmp_path / "o1", target_is_directory=True)
    (bundle / "z").symlink_to(tmp_path / "o2", target_is_directory=True)
    host = make_host_project()
    _toml(host, _mounted(bundle, path_check="error"), "follow_links = true")
    _replace_index_toctree(host, "ext/index")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
