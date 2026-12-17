"""``files_root`` on a file-list mount: explicit files, tree-shaped docnames (sphinx-needs#1976).

Without it a file-list mount names every listed file by its basename, a flat namespace
under ``mount_at``. With it the docname tail is the listed path RELATIVE to
``files_root``, so an explicit subset of a structured tree keeps its structure while the
list stays the exact allowlist it was: nothing is walked.

What is fenced here, per the issue and ``design/mapping-contract.md`` (§4, §5.2, §6, §9):

* the tail is the LEXICAL relative path, suffix removed: a listed file that is a symlink
  keeps the name it is listed under, wherever it points;
* every listed file must be lexically under ``files_root`` -- one outside is a hard
  configuration error naming it, as is ``files_root`` on a ``dir`` mount;
* order is the ``files`` order, and ``attach_each`` wires in it;
* collisions follow the existing rules (two files with one tail skip the mount);
* the confinement roots are ``files_root`` itself, so a reference into a sibling
  directory under it passes where the union of the listed files' parents would have
  refused it, plus that union, so a file behind a directory symlink keeps its neighbours.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sphinx.errors import ExtensionError

from sphinx_mounts import mounted_docnames
from sphinx_mounts.config import MountConfig, MountConfigError, parse_mounts
from sphinx_needs_testkit import build_warnings, warning_count
from tests.conftest import write_ubproject_toml
from tests.test_path_directives import _replace_index_toctree, _tiny_png


def _page(path: Path, title: str, body: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{title}\n{'=' * len(title)}\n\n{body}", encoding="utf-8")
    return path


def _of(app, warning_type: str) -> list[str]:
    """The warnings of one type, by the ``[type]`` token ``warning_count`` matches."""
    return [w for w in build_warnings(app) if f"[{warning_type}]" in w]


def _build(make_app, host: Path):
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    return app


def _tree(tmp_path: Path) -> Path:
    """A structured documentation tree, of which the tests list subsets."""
    docs = tmp_path / "workspace" / "docs"
    _page(docs / "index.rst", "Component")
    _page(docs / "guide" / "intro.rst", "Intro")
    _page(docs / "guide" / "deep" / "detail.rst", "Detail")
    _page(docs / "ref" / "api.rst", "API")
    _page(docs / "unlisted.rst", "Unlisted")
    return docs


def test_the_tail_is_the_path_below_files_root(make_app, make_host_project, tmp_path):
    """The issue's example: ``guide/`` is kept, and nothing unlisted is mounted."""
    docs = _tree(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [str(docs / "index.rst"), str(docs / "guide" / "intro.rst")],
                "mount_at": "component",
            }
        ],
    )
    _replace_index_toctree(host, "component/index", "component/guide/intro")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert set(app.env.found_docs) == {
        "index",
        "component/index",
        "component/guide/intro",
    }
    # Read from the listed path, as every mounted page is.
    assert (
        Path(app.env.doc2path("component/guide/intro")) == docs / "guide" / "intro.rst"
    )
    assert (Path(app.outdir) / "component" / "guide" / "intro.html").is_file()


def test_files_from_several_nested_directories(make_app, make_host_project, tmp_path):
    """Files from different depths and sibling subtrees each keep their own path."""
    docs = _tree(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [
                    str(docs / "guide" / "deep" / "detail.rst"),
                    str(docs / "ref" / "api.rst"),
                    str(docs / "guide" / "intro.rst"),
                ],
                "mount_at": "c",
            }
        ],
    )
    _replace_index_toctree(host, "c/guide/deep/detail", "c/ref/api", "c/guide/intro")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert mounted_docnames(app)[0] == (
        "c/guide/deep/detail",
        "c/ref/api",
        "c/guide/intro",
    )


def test_a_root_mount_keeps_the_tree_at_the_host_root(
    make_app, make_host_project, tmp_path
):
    """No ``mount_at``: the tail stands alone, as for any root mount."""
    docs = _tree(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [
                    str(docs / "guide" / "intro.rst"),
                    str(docs / "ref" / "api.rst"),
                ],
            }
        ],
    )
    _replace_index_toctree(host, "guide/intro", "ref/api")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert set(app.env.found_docs) == {"index", "guide/intro", "ref/api"}


def test_without_files_root_the_namespace_stays_flat(
    make_app, make_host_project, tmp_path
):
    """The default is unchanged: basenames, ``guide/`` discarded."""
    docs = _tree(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files": [str(docs / "index.rst"), str(docs / "guide" / "intro.rst")],
                "mount_at": "component",
            }
        ],
    )
    _replace_index_toctree(host, "component/index", "component/intro")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert set(app.env.found_docs) == {"index", "component/index", "component/intro"}


def test_attach_each_wires_in_files_order(make_app, make_host_project, tmp_path):
    """The listed order, not a sorted one, is the order the host toctree receives."""
    docs = _tree(tmp_path)
    host = make_host_project()
    (host / "index.rst").write_text("Host\n====\n\n.. toctree::\n", encoding="utf-8")
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [
                    str(docs / "ref" / "api.rst"),
                    str(docs / "guide" / "deep" / "detail.rst"),
                    str(docs / "index.rst"),
                ],
                "mount_at": "c",
                "attach_to": "index",
                "attach_each": True,
            }
        ],
    )
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert app.env.toctree_includes["index"] == [
        "c/ref/api",
        "c/guide/deep/detail",
        "c/index",
    ]


def test_same_basename_in_two_directories_no_longer_collides(
    make_app, make_host_project, tmp_path
):
    """The flat namespace's commonest collision is gone: each file has its own tail."""
    docs = tmp_path / "docs"
    _page(docs / "a" / "notes.rst", "A notes")
    _page(docs / "b" / "notes.rst", "B notes")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [str(docs / "a" / "notes.rst"), str(docs / "b" / "notes.rst")],
                "mount_at": "n",
            }
        ],
    )
    _replace_index_toctree(host, "n/a/notes", "n/b/notes")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert {"n/a/notes", "n/b/notes"} <= set(app.env.found_docs)


def test_two_files_with_one_tail_still_skip_the_mount(
    make_app, make_host_project, tmp_path
):
    """An intra-mount collision is today's: the whole mount is skipped, both named."""
    docs = tmp_path / "docs"
    _page(docs / "guide" / "page.rst", "Page")
    _page(docs / "guide" / "page.txt", "Page again")
    host = make_host_project()
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write(
            "\nsource_suffix = {'.rst': 'restructuredtext', "
            "'.txt': 'restructuredtext'}\n"
        )
    _replace_index_toctree(host)
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [
                    str(docs / "guide" / "page.rst"),
                    str(docs / "guide" / "page.txt"),
                ],
                "mount_at": "m",
            }
        ],
    )
    app = _build(make_app, host)

    conflicts = _of(app, "mounts.docname_conflict")
    assert len(conflicts) == 1, build_warnings(app)
    assert "'m/guide/page'" in conflicts[0]
    assert "m/guide/page" not in app.env.found_docs


def test_the_host_still_wins_a_tail_it_already_provides(
    make_app, make_host_project, tmp_path
):
    """Host precedence is unchanged: a root mount supplying the host's docname is skipped."""
    docs = tmp_path / "docs"
    _page(docs / "guide" / "intro.rst", "Mounted intro")
    host = make_host_project()
    _page(host / "guide" / "intro.rst", "Host intro")
    _replace_index_toctree(host, "guide/intro")
    write_ubproject_toml(
        host, [{"files_root": str(docs), "files": [str(docs / "guide" / "intro.rst")]}]
    )
    app = _build(make_app, host)

    conflicts = _of(app, "mounts.docname_conflict")
    assert len(conflicts) == 1, build_warnings(app)
    assert Path(app.env.doc2path("guide/intro")) == host / "guide" / "intro.rst"


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
def test_a_listed_symlink_keeps_the_path_it_is_listed_under(
    make_app, make_host_project, tmp_path
):
    """Bazel stages each file as a link: the tail is the LISTED path, not the target's.

    Containment is lexical for the same reason -- the target is outside ``files_root``
    -- and a relative reference in the file is looked up beside the listed path.
    """
    blobs = tmp_path / "cache" / "blobs"
    _page(
        blobs / "0a1b.rst",
        "Staged",
        ".. literalinclude:: inc.txt\n\n.. image:: img.png\n",
    )
    (blobs / "9f8e.png").write_bytes(_tiny_png())
    staged = tmp_path / "sandbox" / "docs"
    (staged / "guide").mkdir(parents=True)
    (staged / "guide" / "intro.rst").symlink_to(blobs / "0a1b.rst")
    # Staged like the page: a link into the cache. Sphinx 8.2+ records the image
    # resolved, so it is accepted only as one of the bundle's own files -- the
    # identity set walked under files_root.
    (staged / "guide" / "img.png").symlink_to(blobs / "9f8e.png")
    (staged / "guide" / "inc.txt").write_text("STAGED_NEIGHBOUR\n", encoding="utf-8")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(staged),
                "files": [str(staged / "guide" / "intro.rst")],
                "mount_at": "s",
                "path_check": "error",
            }
        ],
    )
    _replace_index_toctree(host, "s/guide/intro")
    app = _build(make_app, host)  # path_check="error": a false escape raises

    assert warning_count(app) == 0, build_warnings(app)
    assert "s/guide/intro" in app.env.found_docs
    html = (Path(app.outdir) / "s" / "guide" / "intro.html").read_text(encoding="utf-8")
    assert "STAGED_NEIGHBOUR" in html
    # Named after the link or its target, depending on the Sphinx version.
    assert list((Path(app.outdir) / "_images").glob("*.png"))


def _referencing(docs: Path, reference: str) -> Path:
    return _page(
        docs / "guide" / "intro.rst",
        "Intro",
        f".. literalinclude:: {reference}\n",
    )


def test_the_confinement_root_is_files_root(make_app, make_host_project, tmp_path):
    """A reference into ``snippets/`` -- under ``files_root``, but the parent of no
    listed file -- passes at ``path_check = "error"``. The union of the listed files'
    parents (``guide/``) would have refused it.
    """
    docs = tmp_path / "docs"
    _referencing(docs, "../snippets/code.py")
    _page(docs / "snippets" / "code.py", "SNIPPET_UNDER_FILES_ROOT")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [str(docs / "guide" / "intro.rst")],
                "mount_at": "c",
                "path_check": "error",
            }
        ],
    )
    _replace_index_toctree(host, "c/guide/intro")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    html = (Path(app.outdir) / "c" / "guide" / "intro.html").read_text(encoding="utf-8")
    assert "SNIPPET_UNDER_FILES_ROOT" in html


def test_a_reference_outside_files_root_still_escapes(
    make_app, make_host_project, tmp_path
):
    """The root is ``files_root``, not anything wider."""
    docs = tmp_path / "docs"
    _referencing(docs, "../../outside.txt")
    (tmp_path / "outside.txt").write_text("OUTSIDE\n", encoding="utf-8")
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [str(docs / "guide" / "intro.rst")],
                "mount_at": "c",
            }
        ],
    )
    _replace_index_toctree(host, "c/guide/intro")
    app = _build(make_app, host)

    escapes = _of(app, "mounts.path_escape")
    assert len(escapes) == 1, build_warnings(app)
    assert "which is not under ../docs" in escapes[0]


def test_a_file_outside_files_root_is_refused_naming_every_one(tmp_path):
    """Hard error, naming each file outside -- including one that climbs out with ``..``.

    A file equal to ``files_root`` is not below it either.
    """
    docs = tmp_path / "docs"
    with pytest.raises(MountConfigError) as caught:
        parse_mounts(
            [
                {
                    "files_root": "docs",
                    "files": [
                        "docs/guide/intro.rst",
                        "other/page.rst",
                        "docs/../elsewhere/x.rst",
                    ],
                    "mount_at": "c",
                }
            ],
            tmp_path,
        )
    message = str(caught.value)
    assert "mounts[0]" in message
    assert "other/page.rst" in message
    assert "elsewhere/x.rst" in message
    assert "docs/guide/intro.rst" not in message
    assert str(tmp_path) not in message, "paths are rendered relative to confdir"
    with pytest.raises(MountConfigError, match="not under"):
        parse_mounts([{"files_root": str(docs), "files": [str(docs)]}], tmp_path)


def test_a_symlinked_files_root_is_compared_lexically(tmp_path):
    """Containment never resolves: a root that is a link still contains what is listed
    beneath it, and a listed file whose TARGET is under the root but whose listed path
    is not is outside."""
    real = tmp_path / "real"
    (real / "guide").mkdir(parents=True)
    (tmp_path / "link").symlink_to(real, target_is_directory=True)
    mounts = parse_mounts(
        [{"files_root": "link", "files": ["link/guide/a.rst"]}], tmp_path
    )
    assert mounts[0].files_root == tmp_path / "link"
    with pytest.raises(MountConfigError, match="not under"):
        parse_mounts([{"files_root": "link", "files": ["real/guide/a.rst"]}], tmp_path)


def test_files_root_on_a_directory_mount_is_refused():
    with pytest.raises(MountConfigError, match="files_root"):
        MountConfig.from_dict({"dir": "/x", "files_root": "/x"})


@pytest.mark.parametrize("value", [3, ["docs"], True])
def test_files_root_must_be_a_path(value):
    with pytest.raises(MountConfigError, match="files_root must be a string"):
        MountConfig.from_dict({"files": ["/x/a.rst"], "files_root": value})


def test_conf_py_files_root_is_anchored_at_confdir(tmp_path):
    mounts = parse_mounts(
        [{"files_root": "../docs", "files": ["../docs/a/b.rst"]}], tmp_path / "conf"
    )
    assert mounts[0].files_root == tmp_path / "docs"


def test_toml_files_root_is_anchored_at_the_toml(make_app, make_host_project, tmp_path):
    """Relative to the file that declares it, as ``files`` is -- not to confdir."""
    docs = _tree(tmp_path)
    host = make_host_project()
    cfg = host / "cfg"
    cfg.mkdir()
    rel = os.path.relpath(docs, cfg)
    write_ubproject_toml(
        cfg,
        [
            {
                "files_root": rel,
                "files": [f"{rel}/guide/intro.rst"],
                "mount_at": "c",
            }
        ],
    )
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write('\nsources_from_toml = "cfg/ubproject.toml"\n')
    _replace_index_toctree(host, "c/guide/intro")
    app = _build(make_app, host)

    assert warning_count(app) == 0, build_warnings(app)
    assert "c/guide/intro" in app.env.found_docs


def test_the_refusal_stops_the_build(make_app, make_host_project, tmp_path):
    """From the TOML too: a configuration this reader cannot interpret is not suppressible."""
    docs = _tree(tmp_path)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs / "guide"),
                "files": [str(docs / "ref" / "api.rst")],
                "mount_at": "c",
            }
        ],
    )
    with pytest.raises(ExtensionError, match="not under"):
        make_app(srcdir=host, freshenv=True)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
def test_a_file_under_a_symlinked_subdirectory_keeps_its_neighbours(
    make_app, make_host_project, tmp_path
):
    """``files_root/linked`` is a directory link: the listed page behind it resolves
    elsewhere, and so do the files beside it. The confinement roots are
    ``files_root`` UNION the listed files' resolved parents, so its relative
    references pass at ``path_check = "error"``, as they did without
    ``files_root``. (A ``..`` reference out of the linked directory is not used
    here: what it names depends on the caller and the Sphinx version, which
    sphinx-needs#2716 and ``test_reference_lookup.py`` pin.)
    """
    elsewhere = tmp_path / "elsewhere"
    _page(
        elsewhere / "page.rst",
        "Linked",
        ".. literalinclude:: inc.txt\n",
    )
    (elsewhere / "inc.txt").write_text("BESIDE_THE_LINKED_PAGE\n", encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "linked").symlink_to(elsewhere, target_is_directory=True)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(docs),
                "files": [str(docs / "linked" / "page.rst")],
                "mount_at": "c",
                "path_check": "error",
            }
        ],
    )
    _replace_index_toctree(host, "c/linked/page")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    html = (Path(app.outdir) / "c" / "linked" / "page.html").read_text(encoding="utf-8")
    assert "BESIDE_THE_LINKED_PAGE" in html
    # files_root first, then the listed file's resolved parent outside it.
    assert app.env.project._doc_roots["c/linked/page"].roots == (
        docs.resolve(),
        elsewhere.resolve(),
    )


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
def test_a_symlinked_files_root_is_a_resolved_confinement_root(
    make_app, make_host_project, tmp_path
):
    """``files_root`` names the tail lexically (above), but as a confinement root it
    is RESOLVED, like every root: a page under ``tree -> real_tree`` referencing a
    sibling directory under the root passes at ``path_check = "error"``, where the
    root taken as written would report the resolved dependency as an escape (revB
    probe r08)."""
    real = tmp_path / "real_tree"
    _page(real / "a" / "page.rst", "Page", ".. literalinclude:: ../snippets/x.py\n")
    (real / "snippets").mkdir()
    (real / "snippets" / "x.py").write_text("SIBLING_SNIPPET = 1\n", encoding="utf-8")
    (tmp_path / "tree").symlink_to(real, target_is_directory=True)
    host = make_host_project()
    write_ubproject_toml(
        host,
        [
            {
                "files_root": str(tmp_path / "tree"),
                "files": [str(tmp_path / "tree" / "a" / "page.rst")],
                "mount_at": "b",
                "path_check": "error",
            }
        ],
    )
    _replace_index_toctree(host, "b/a/page")
    app = _build(make_app, host)  # must not raise

    assert warning_count(app) == 0, build_warnings(app)
    assert app.env.project._doc_roots["b/a/page"].roots == (real.resolve(),)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights on Windows")
def test_a_file_list_identity_set_never_follows_a_directory_link(
    make_app, make_host_project, tmp_path
):
    """A file-list mount has no walk, so following links -- on for the project's
    directory mounts -- does not reach its identity set: a reference through a
    directory link beside the listed page, out of the bundle, stays an escape (revB
    probe r10)."""
    _page(tmp_path / "bundle" / "index.rst", "B", ".. literalinclude:: ln/secret.txt\n")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.txt").write_text("SECRET\n", encoding="utf-8")
    (tmp_path / "bundle" / "ln").symlink_to(
        tmp_path / "outside", target_is_directory=True
    )
    host = make_host_project()
    path = write_ubproject_toml(
        host,
        [
            {
                "files": [str(tmp_path / "bundle" / "index.rst")],
                "mount_at": "b",
                "path_check": "warn",
            }
        ],
    )
    path.write_text(
        "[source]\nfollow_links = true\n\n" + path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    _replace_index_toctree(host, "b/index")
    app = _build(make_app, host)

    assert app.config.mounts_follow_links is True
    assert len(_of(app, "mounts.path_escape")) == 1, build_warnings(app)
