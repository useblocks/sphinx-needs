"""The public API: ``sphinx_mounts.mounted_docnames`` and ``sphinx_mounts.mount_index``.

They exist so an integration can attribute a mounted page to the mount that provided it
without reading ``_mount_entry_docnames`` off the project -- the private table an
integration did read, and which the extension is free to reshape. These tests pin the
public answer, not that table: the build is real, and so is what it mounted.
"""

from __future__ import annotations

from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

import sphinx_mounts
from sphinx_mounts import mount_index, mounted_docnames
from sphinx_needs_testkit import warning_count
from tests.conftest import write_ubproject_toml
from tests.test_mount_gating import DIR_MOUNT_TOML, make_project


def _page(path: Path, title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{title}\n{'=' * len(title)}\n", encoding="utf-8")


def _three_mounts(make_host_project, tmp_path: Path) -> Path:
    """A directory mount, a file-list mount, and a mount whose root is absent."""
    tree = tmp_path / "tree"
    _page(tree / "index.rst", "Tree")
    _page(tree / "b.rst", "B")
    _page(tree / "a" / "deep.rst", "Deep")
    loose = tmp_path / "loose"
    _page(loose / "zeta.rst", "Zeta")
    _page(loose / "alpha.rst", "Alpha")
    host = make_host_project()
    (host / "index.rst").write_text(
        "Host\n====\n\n.. toctree::\n\n   t/index\n   t/a/deep\n   t/b\n"
        "   l/zeta\n   l/alpha\n",
        encoding="utf-8",
    )
    write_ubproject_toml(
        host,
        [
            {"dir": str(tree), "mount_at": "t"},
            {
                "files": [str(loose / "zeta.rst"), str(loose / "alpha.rst")],
                "mount_at": "l",
            },
            {"dir": str(tmp_path / "not-built-yet"), "mount_at": "gone"},
        ],
    )
    return host


def test_each_mount_maps_to_what_it_provided_in_enumeration_order(
    make_app, make_host_project, tmp_path
):
    """Every mount has an entry, in array order: a directory mount's docnames sorted
    by path, a file-list mount's in ``files`` order, and a skipped mount's empty."""
    host = _three_mounts(make_host_project, tmp_path)
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    assert warning_count(app) == 1, app._warning.getvalue()
    assert warning_count(app, "mounts.missing_path") == 1

    assert dict(mounted_docnames(app)) == {
        0: ("t/a/deep", "t/b", "t/index"),
        1: ("l/zeta", "l/alpha"),
        2: (),
    }
    assert list(mounted_docnames(app)) == [0, 1, 2]


def test_mount_index_names_the_providing_mount_and_nothing_else(
    make_app, make_host_project, tmp_path
):
    host = _three_mounts(make_host_project, tmp_path)
    app = make_app(srcdir=host, freshenv=True)
    app.build()

    assert mount_index(app, "t/a/deep") == 0
    assert mount_index(app, "l/alpha") == 1
    # A host page, a docname the build does not have, and the absent mount's.
    assert mount_index(app, "index") is None
    assert mount_index(app, "t/nope") is None
    assert mount_index(app, "gone/index") is None


def test_the_application_and_its_environment_answer_alike_during_the_build(
    make_app, make_host_project, tmp_path
):
    """At ``env-updated`` -- where an integration attributes pages -- the environment
    the event hands over gives the same answer the application gives after the build."""
    host = _three_mounts(make_host_project, tmp_path)
    app = make_app(srcdir=host, freshenv=True)
    seen: dict[str, Any] = {}

    def _capture(_app: Any, env: Any) -> list[str]:
        seen["mapping"] = dict(mounted_docnames(env))
        seen["index"] = mount_index(env, "l/zeta")
        return []

    app.connect("env-updated", _capture)
    app.build()

    assert (
        seen["mapping"]
        == dict(mounted_docnames(app))
        == dict(mounted_docnames(app.env))
    )
    assert seen["index"] == 1


def test_the_answer_is_a_read_only_snapshot(make_app, make_host_project, tmp_path):
    """A caller cannot reach the extension's own table through the answer."""
    host = _three_mounts(make_host_project, tmp_path)
    app = make_app(srcdir=host, freshenv=True)
    app.build()

    answer = mounted_docnames(app)
    assert isinstance(answer, MappingProxyType)
    with pytest.raises(TypeError):
        answer[0] = ()  # type: ignore[index]
    assert all(isinstance(docnames, tuple) for docnames in answer.values())


@pytest.mark.parametrize("edition", ["pro", "basic"])
def test_a_gated_off_mount_provided_nothing(make_app, tmp_path, edition: str):
    """A mount whose ``if`` is false for this variant maps to an empty tuple, and its
    would-be pages are attributed to no mount; the same mount gated on provides them."""
    confdir, _ = make_project(tmp_path, toml=DIR_MOUNT_TOML.replace("EDITION", edition))
    app = make_app(srcdir=confdir, freshenv=True)
    app.build()

    if edition == "pro":
        assert dict(mounted_docnames(app)) == {0: ("mnt/binternal", "mnt/index")}
        assert mount_index(app, "mnt/index") == 0
    else:
        assert dict(mounted_docnames(app)) == {0: ()}
        assert mount_index(app, "mnt/index") is None


def test_a_project_without_mounts_answers_empty(make_app, make_host_project):
    host = make_host_project()
    app = make_app(srcdir=host, freshenv=True)
    app.build()

    assert dict(mounted_docnames(app)) == {}
    assert mount_index(app, "index") is None


@pytest.mark.parametrize("reuse_app", [True, False], ids=["same-app", "new-app"])
def test_an_incremental_build_answers_for_itself(
    make_app, make_host_project, tmp_path, reuse_app: bool
):
    """A page added to a bundle between two builds is in the second build's answer,
    whether the same application builds again or a new one restores the cached
    environment -- the answer is the build's, never the cache's."""
    host = _three_mounts(make_host_project, tmp_path)
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    assert "t/c" not in mounted_docnames(app)[0]

    _page(tmp_path / "tree" / "c.rst", "C")
    (tmp_path / "not-built-yet").mkdir()
    _page(tmp_path / "not-built-yet" / "index.rst", "Late")
    if not reuse_app:
        app = make_app(srcdir=host, freshenv=False)
    app.build()

    assert mounted_docnames(app)[0] == ("t/a/deep", "t/b", "t/c", "t/index")
    assert mounted_docnames(app)[2] == ("gone/index",)
    assert mount_index(app, "gone/index") == 2


def test_both_functions_are_exported_from_the_package() -> None:
    assert {"mounted_docnames", "mount_index"} <= set(sphinx_mounts.__all__)
