"""The public Python API: which mount provided which document.

For extensions and build integrations that need to attribute a mounted document to the
mount that provided it -- to tag a page with the bundle it came from, say -- without
reading this extension's private state, whose shape is free to change between releases.

A mount is identified by its **index**: its position in the effective mounts array (the
``[[source.mounts]]`` array, or ``mounts`` in ``conf.py``), the same ``N`` every
``mounts[N]`` diagnostic names. An integration that builds that array keeps its own
list in the same order and indexes into it.

Both functions answer for the build in progress. Mounts are discovered when Sphinx
looks for source files at the start of each build's read phase, so the answer is
current from ``env-get-outdated`` onwards -- ``env-before-read-docs``, ``doctree-read``,
``env-updated``, ``env-check-consistency`` and after the build -- on a fresh and on an
incremental build alike. Before that (``config-inited``, ``builder-inited``) it is the
previous build's answer in a reused application, and empty otherwise.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING

from sphinx_mounts.mounter import _MountAwareProject

if TYPE_CHECKING:
    from sphinx.application import Sphinx
    from sphinx.environment import BuildEnvironment

__all__ = ["mount_index", "mounted_docnames"]


def mounted_docnames(
    source: Sphinx | BuildEnvironment,
) -> Mapping[int, tuple[str, ...]]:
    """The docnames each mount provided to the current build.

    Every mount in the effective array has an entry, in array order. A mount that
    provided nothing maps to an empty tuple: one gated off by its ``if``, one skipped
    as a whole (an absent root, a docname conflict, an occupied ``strict_mount_at``,
    and the other whole-mount skips), and one whose tree simply holds no source file.
    The docnames of a mount are in its enumeration order: sorted by path for a
    directory mount, the order of ``files`` for a file-list mount.

    :param source: The application or its build environment; both answer the same.
    :return: A read-only snapshot, mount index to docnames. Empty when the project
        declares no mounts.
    """
    project = _mount_aware_project(source)
    if project is None:
        return MappingProxyType({})
    return MappingProxyType(
        {
            index: tuple(docnames)
            for index, docnames in sorted(project._mount_entry_docnames.items())
        }
    )


def mount_index(source: Sphinx | BuildEnvironment, docname: str) -> int | None:
    """The index of the mount that provided ``docname`` to the current build.

    :param source: The application or its build environment; both answer the same.
    :param docname: Any docname.
    :return: The mount's index, or ``None`` for a document of the host source
        directory, a docname the build does not have, and a page of a gated-off mount.
    """
    for index, docnames in mounted_docnames(source).items():
        if docname in docnames:
            return index
    return None


def _mount_aware_project(source: object) -> _MountAwareProject | None:
    """The mount-aware project ``source`` carries, if it has one.

    The application and its environment hold the same project once the extension has
    installed it at ``builder-inited``; a project that declares no mounts never gets
    one.
    """
    project = getattr(source, "project", None)
    return project if isinstance(project, _MountAwareProject) else None
