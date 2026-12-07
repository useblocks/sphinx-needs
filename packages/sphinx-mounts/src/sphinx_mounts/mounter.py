"""Core mounting logic.

This module intentionally writes to ``sphinx.project.Project._docname_to_path``
and ``_path_to_docname``. Those attributes are private (single-underscore) in
Sphinx; we depend on the following observable contract from
``sphinx/project.py``:

* ``Project.doc2path(docname, absolute=True)`` returns
  ``self.srcdir / self._docname_to_path[docname]``.
* ``pathlib.Path("/srcdir") / Path("/abs/external")`` returns
  ``Path("/abs/external")`` because the right operand is absolute.

So storing an absolute external path in ``_docname_to_path`` causes Sphinx
to read from that external location transparently. This is the entire trick.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any, NamedTuple

from ignore import Error as WalkError
from ignore import IOError as WalkIOError
from ignore import Walk, WalkBuilder
from ignore.overrides import OverrideBuilder
from sphinx import version_info as _sphinx_version_info
from sphinx.errors import ExtensionError
from sphinx.project import EXCLUDE_PATHS, Project
from sphinx.util import logging
from sphinx.util.matching import Matcher

from sphinx_mounts.config import (
    MountConfig,
    files_root_tail,
    mount_label,
    render_path,
)
from sphinx_mounts.logging import log_warning

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    from sphinx_mounts.logging import WarningTopics

logger = logging.getLogger(__name__)


def _mount_problem(
    project: _MountAwareProject,
    index: int,
    message: str,
    topic: WarningTopics,
    *,
    gated: bool,
    skip_reason: str | None = None,
) -> None:
    """Report a mount-level problem, unless the mount is gated off.

    Two of the problems this covers are genuinely *hypothetical* for a mount a
    variant condition gated out of the build, and suppressing those is plainly
    right: an absent bundle root does not matter to a bundle nobody is
    building, and a host directory at its ``mount_at`` is not occupied by a
    mount that is not there. These are warnings, so reporting them would not
    merely be noise — it would fail ``sphinx-build -W`` on a project whose only
    sin is gating a bundle its CI has not checked out.

    The other four are **properties of the bundle itself**, true in every
    variant: a ``docname_conflict`` between two of the mount's own files, an
    ``unknown_suffix``, an ``empty_docname``, and ``ignored_option`` — a plain
    configuration typo. Suppressing those is a recorded trade-off rather than
    an obvious win: a CI that only ever builds the gated variant never learns
    the bundle is broken. It is taken because the alternative reintroduces the
    ``-W`` failure this suppression exists to remove, and because a variant
    that DOES build the bundle reports every one of them. Splitting the two
    classes is a follow-up candidate, not something to change under a gating
    key's own review.

    A ``docname_conflict`` against the HOST or an earlier LIVE mount is a third
    thing again — a contest, not a defect — and the caller records it so the
    gated record can say the attribution was suppressed by it.

    Whatever is suppressed, the problem still changes the OUTCOME for a gated
    mount, and that is the point: the whole-mount skips are exactly the
    reductions the attribution has to reproduce, which is why the real pipeline
    runs for a gated mount at all. Only the report is suppressed.
    """
    if gated:
        if skip_reason is not None:
            # First one wins: the pipeline stops at the first whole-mount skip,
            # so a later reason could only come from a different `discover()`.
            project._gated_skips.setdefault(index, skip_reason)
        logger.debug("sphinx-mounts: (gated-off mount) %s", message)
        return
    log_warning(logger, message, topic)


class DocRoot(NamedTuple):
    """What the path-confinement check needs to know about one mounted doc.

    :param roots: The directories the doc's file references must stay inside.
        A directory mount contributes exactly one (its ``dir``); a file-list
        mount contributes the parent directory of every listed file, and a
        reference is in-bundle if it is under **any** of them. All are
        already resolved — see :func:`_dir_root` and :func:`_listed_roots`.
    :param path_check: The owning mount's ``path_check`` mode.
    :param label: The owning mount's :func:`mount_label`, so a message about
        an escape can name the mount that has to be fixed rather than
        speaking of "the bundle root" in the abstract.
    :param allowed: The owning mount's ``path_check_allow``: exact files
        outside the roots a doc may still reference, as recorded (lexical).
    :param follow_links: Whether the owning mount's walk followed directory
        symlinks, so its identity set must follow them too
        (:class:`BundleTargets`).
    """

    roots: tuple[Path, ...]
    path_check: str
    label: str
    allowed: tuple[Path, ...] = ()
    follow_links: bool = False


def _dir_root(mount_dir: Path) -> tuple[Path, ...]:
    """The confinement root set of a directory mount: just ``dir`` itself."""
    return (mount_dir.resolve(),)


def _files_root_roots(files_root: Path, listed: Iterable[Path]) -> tuple[Path, ...]:
    """The confinement root set of a file-list mount with ``files_root``.

    ``files_root`` itself — a directory the user NAMED, exactly as a directory
    mount's ``dir`` is — UNION the resolved parent of every listed file that
    does not already lie under it (:func:`_listed_roots`, the rule a flat file
    list keeps). Both halves are directories the user named, so the bound
    :func:`_listed_roots` defends holds: no directory the user did not name is
    ever admitted.

    ``files_root`` lets a listed page reach a sibling directory under the root
    (``../snippets/x.py``) that is the parent of no listed file. The parents
    keep what the flat rule already accepted: a listed file under a DIRECTORY
    symlink inside ``files_root`` resolves elsewhere, and so do the files
    beside it, which only its resolved parent covers. Resolved, like every
    root: identity is compared resolved (``mapping-contract.md`` §3), and a
    staged bundle's files are reached through the identity set
    (:class:`BundleTargets`).
    """
    root = files_root.resolve()
    parents = (
        parent for parent in _listed_roots(listed) if not _is_within(root, parent)
    )
    return (root, *parents)


def _listed_roots(files: Iterable[Path]) -> tuple[Path, ...]:
    """The confinement root set of a file-list mount.

    Every listed file contributes its own parent directory, and a reference is
    in-bundle if it lives under **any** of them. Duplicates are collapsed
    (several files in one directory contribute one root) and order is
    preserved, so diagnostics list the roots in ``files`` order.

    This is the *union* of the directories the user actually named. Two
    alternatives were tried and are both wrong:

    * one root per *document* — each listed file confined to its own parent —
      made the verdict depend on how deep a file happened to sit. A reference
      from ``index.rst`` down into ``notes/`` passed while the mirror-image
      reference from ``notes/2026-q1.rst`` up to a shared ``../shared.txt``
      was rejected, in the same mount and the same tree.
    * the *common ancestor* of the listed parents. That fixes the asymmetry
      but is unbounded in the other direction: the user's ``files`` list
      drives the root arbitrarily wide. Two files in sibling subtrees make
      their shared parent the root, and two files on genuinely disjoint
      branches make it the filesystem root — at which point ``path_check``
      silently permits every file on the machine, with no diagnostic, even
      at ``"error"``.

    The union has neither problem. It is a strict superset of the per-document
    rule, so the asymmetry stays fixed, and a strict subset of the common
    ancestor, so it can never admit a directory the user did not name.
    """
    return tuple(dict.fromkeys(f.parent.resolve() for f in files))


def _is_within_any(roots: Iterable[Path], candidate: Path) -> bool:
    """Whether ``candidate`` is inside (or equal to) at least one root."""
    return any(_is_within(root, candidate) for root in roots)


def _is_within(root: Path, candidate: Path) -> bool:
    """Whether ``candidate`` is ``root`` itself or lives underneath it.

    Both sides pass through :func:`os.path.normcase` first.
    :meth:`pathlib.Path.resolve` normalises symlinks but **not** case, so on
    Windows — case-insensitive but case-preserving — a bundle configured with
    a directory spelled ``Bundle`` that is really ``bundle`` on disk, or an
    ``include:: SUB/x.txt`` where the directory is ``sub``, would otherwise
    compare unequal component by component, and a perfectly legitimate
    in-bundle reference would be reported as an escape.

    ``normcase`` folds on **Windows only**: on POSIX it is
    :func:`os.fspath`, the identity function, macOS included. So this
    comparison is case-sensitive on macOS even though the default filesystem
    (APFS/HFS+) is not, and a reference whose written case differs from the
    root's own spelling is reported as an escape there. That is the position
    ``design/mapping-contract.md`` §9 records; folding on macOS too would
    take a fold this function does not perform.

    ``PurePath`` is used for the comparison rather than the concrete
    ``Path``, because after ``normcase`` the strings are no longer required
    to name anything on disk — no filesystem access should happen here.
    """
    root_key = PurePath(os.path.normcase(str(root)))
    candidate_key = PurePath(os.path.normcase(str(candidate)))
    return candidate_key.is_relative_to(root_key)


def allowed_keys(allowed: Iterable[Path]) -> frozenset[str]:
    """The comparison keys of a mount's ``path_check_allow``: each entry as
    recorded (lexical) AND resolved, normcased.

    Both, because the main check compares resolved paths and an entry is the
    same file however it is spelled: an entry naming a symlink allows its
    target, and one naming a target allows a reference through a link to it.
    Resolved when the check runs rather than when the configuration is read,
    so an entry generated during the build resolves where it ended up.
    """
    keys: set[str] = set()
    for entry in allowed:
        keys.add(os.path.normcase(str(entry)))
        keys.add(os.path.normcase(str(entry.resolve())))
    return frozenset(keys)


def is_allowed(keys: frozenset[str], recorded: Path, resolved: Path) -> bool:
    """Whether a dependency is one of a mount's allowed files.

    ``recorded`` is the dependency as Sphinx recorded it, joined to ``srcdir``;
    it is compared with ``..`` collapsed (lexically equal). ``resolved`` is the
    form the main check uses (resolved-equal).
    """
    if not keys:
        return False
    lexical = os.path.normcase(os.path.normpath(recorded))
    return lexical in keys or os.path.normcase(str(resolved)) in keys


def _link_targets(root: Path, *, follow_links: bool = False) -> frozenset[str]:
    """The resolved targets of every file symlink under ``root``, normcased.

    Walked with :func:`os.walk` and, by default, ``followlinks=False``: a
    directory symlink is listed but never descended, so a file reached only
    THROUGH one contributes nothing — a directory link can bring a whole
    outside tree into a bundle, and nothing a build system stages looks like
    that. A file symlink is listed as a file and contributes its target. A
    regular file contributes nothing either, because under a resolved root its
    resolved path is already under the root.

    With ``follow_links`` — the mount's walk followed directory symlinks, so
    documents were mounted from behind them — the identity set follows the
    same links, and every file reached contributes its resolved path: a page
    reached through a link and the files beside it are the bundle's own, as
    the walk said. :func:`os.walk` does not detect a loop, so each real
    directory is descended once.
    """
    targets: set[str] = set()
    seen: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_links):
        if follow_links:
            real = os.path.realpath(dirpath)
            if real in seen:
                dirnames[:] = []
                continue
            seen.add(real)
        for name in filenames:
            path = os.path.join(dirpath, name)
            if follow_links or os.path.islink(path):
                targets.add(os.path.normcase(os.path.realpath(path)))
    return frozenset(targets)


class BundleTargets:
    """Which outside files a bundle's own files ARE — built lazily, per root.

    A build system that stages a bundle (Bazel's sandbox and runfiles trees,
    its external repositories, generated ``bazel-out`` data) makes the mount
    root a real directory of per-file symlinks into a cache or an execroot
    spelled differently. Every dependency of a mounted page then resolves into
    that other tree — Sphinx 8.1 and later resolve an image or
    ``literalinclude`` target before recording it, and the confinement check
    resolves every dependency — so a perfectly bundle-local reference was
    reported as an escape (sphinx-needs#1852).

    A dependency that is the resolved target of a file under the root is the
    bundle's own file, whatever path it resolves to, so it is accepted. The set
    is built only for a root that has a dependency outside it, once per root
    per check, because building it is one ``realpath`` per link in the tree.

    The cost is the shape this cannot tell from a staged file: a file symlink
    inside the bundle that points out of it is accepted too
    (``design/mapping-contract.md`` §9).
    """

    def __init__(self) -> None:
        self._by_root: dict[tuple[str, bool], frozenset[str]] = {}

    def contains(
        self, roots: Iterable[Path], candidate: Path, *, follow_links: bool = False
    ) -> bool:
        """Whether ``candidate`` is the target of a file under any of ``roots``.

        ``follow_links`` is the owning mount's walk setting: the set is built
        the way the documents were found, and cached per setting.
        """
        key = os.path.normcase(str(candidate))
        return any(key in self._targets(root, follow_links) for root in roots)

    def _targets(self, root: Path, follow_links: bool) -> frozenset[str]:
        key = (os.path.normcase(str(root)), follow_links)
        cached = self._by_root.get(key)
        if cached is None:
            cached = _link_targets(root, follow_links=follow_links)
            self._by_root[key] = cached
        return cached


#: Type to store paths as in ``Project._docname_to_path``/``_path_to_docname``.
#:
#: Must match what the running Sphinx stores itself, because both directions of
#: the mapping are read by core code that assumes its own type:
#:
#: * Sphinx <8.0 stores ``str`` and ``Project.doc2path`` returns the stored
#:   value *verbatim*, so a ``Path`` leaks out to callers that treat it as a
#:   string -- the HTML builder slices it to recover the source suffix and
#:   raises ``TypeError: 'PosixPath' object is not subscriptable``.
#: * Sphinx >=8.0 stores ``Path``, keys ``_path_to_docname`` by ``Path``, and
#:   ``Project.path2doc`` normalises its argument with ``Path(filename)``
#:   before the lookup -- so a ``str`` key never matches and ``path2doc``
#:   silently falls through to returning the absolute path minus its suffix
#:   instead of the docname.
_PathKey = str if _sphinx_version_info < (8, 0) else Path


def _shown(project: _MountAwareProject, path: str | os.PathLike[str]) -> str:
    """``path`` as a mount diagnostic prints it: see :func:`render_path`."""
    return render_path(path, project._confdir)


def _label(project: _MountAwareProject, mount: MountConfig, index: int) -> str:
    """:func:`mount_label`, its paths rendered relative to the project's confdir."""
    return mount_label(mount, index, project._confdir)


def _join_mount(mount_at: str | None, tail: str) -> str:
    """Compose a docname from a mount prefix and a relative tail.

    When ``mount_at`` is ``None`` the bundle is mounted at the host
    project root, so the tail stands alone. Otherwise the prefix is
    joined with a single slash.

    The tail comes from a filename and is NFC-normalised here, as Sphinx's
    ``path_stabilize`` normalises every host docname: a file named in NFD
    (macOS writes "é" as ``e`` + U+0301) otherwise mounts under a docname no
    NFC ``:doc:`` role or toctree entry can reach (sphinx-needs#1855). Only the
    docname is normalised; the path registered for it is still the file as it
    is on disk. ``mount_at`` arrives NFC from :class:`MountConfig`.
    """
    tail = unicodedata.normalize("NFC", tail)
    return tail if mount_at is None else f"{mount_at}/{tail}"


class _MountAwareProject(Project):
    """A :class:`sphinx.project.Project` that also discovers mounted trees.

    After ``super().discover()`` populates docnames from the host ``srcdir``,
    each configured mount is walked and its files are injected with
    **absolute** filesystem paths in ``_docname_to_path``.
    """

    def __init__(
        self,
        srcdir: str | os.PathLike[str],
        source_suffix: Iterable[str],
        mounts: tuple[MountConfig, ...],
    ) -> None:
        super().__init__(srcdir, source_suffix)
        self._mounts = mounts
        # Maps each mounted docname to the DocRoot the path-confinement check
        # in the extension needs. Rebuilt each discover().
        self._doc_roots: dict[str, DocRoot] = {}
        # Ordered docnames produced by each mount, keyed by its index in
        # ``self._mounts``. Consumed by the extension's ``attach_each``
        # wiring, which attaches every file rather than only the entry doc.
        # Rebuilt each discover().
        self._mount_entry_docnames: dict[int, list[str]] = {}
        # Ordered docnames each GATED-OFF mount would have produced, keyed the
        # same way. Deliberately a SECOND dictionary rather than entries in the
        # one above: `_wired_entries` treats that one as "what the mount
        # produced" and would wire a docname no document backs, which is a
        # dangling toctree entry — the host project modified by a mount that is
        # not even in the build. Consumed by the toctree downgrade's
        # attribution. Rebuilt each discover().
        self._gated_entry_docnames: dict[int, list[str]] = {}
        # For each gated-off mount whose attribution came out EMPTY because
        # the pipeline took a whole-mount skip, why. Every one of those skips
        # leaves references to the bundle's pages as bare `toc.not_readable`
        # warnings rather than downgraded records, so the gated record has to
        # stop promising a downgrade and say what happened instead. Keyed by
        # index into `self._mounts`, the same key `_gated_entry_docnames` uses.
        # Rebuilt each discover().
        self._gated_skips: dict[int, str] = {}
        # The patterns the variant reader's host arm appended to
        # ``config.exclude_patterns`` at config-inited. They reach
        # ``discover()`` inside ``exclude_paths`` but are NOT the host's own:
        # rules reach a mount only through the mount arm, re-anchored at its
        # ``dir``. Set by the extension at builder-inited.
        self._variant_host_patterns: tuple[str, ...] = ()
        # ``config.exclude_patterns`` — the author's own exclusions, variant
        # patterns included until `_host_exclude_matcher` takes them out. NOT
        # what `discover()` receives, which also carries `templates_path` and
        # the builder's asset paths: those are host directories, not
        # exclusions, and do not reach a mount. Set at builder-inited.
        self._exclude_patterns: tuple[str, ...] = ()
        # The author's exclusions plus Sphinx's built-in ones, applied to each
        # directory mount's paths RELATIVE TO ITS ROOT. Rebuilt each discover().
        self._host_exclude: _HostExcludes | None = None
        # The directory every path in a mount diagnostic is rendered relative
        # to (`render_path`). Set by `install_mount_aware_project`.
        self._confdir: Path | None = None
        # Whether directory mounts' walks follow directory symlinks: the TOML's
        # `[source] follow_links`, or `mounts_follow_links`. Set by the
        # extension at builder-inited.
        self._follow_links = False
        # Per directory mount index, every directory symlink its walk FOLLOWED,
        # as `(recorded path, resolved target)`, in walk order. Part of the
        # mount's root signature, so repointing a followed link re-reads the
        # documents behind it. Rebuilt each discover().
        self._followed_links: dict[int, list[tuple[str, str]]] = {}

    def __getstate__(self) -> dict[str, Any]:
        """Keep mount state out of ``environment.pickle``.

        ``BuildEnvironment.__getstate__`` clears only its own unpickleable
        fields, so ``env.project`` — this instance, including its ``_mounts``
        tuple of :class:`~sphinx_mounts.config.MountConfig` dataclasses —
        used to be serialised into every user's ``.doctrees`` cache.

        Nothing ever reads it back. ``env.setup()`` calls
        ``app.project.restore()``, which copies only the three docname/path
        dictionaries onto the fresh project, and ``builder-inited`` then
        installs a new ``_MountAwareProject`` built from the *current* parsed
        mounts, whose ``discover()`` rebuilds all three fields below from
        scratch. So the pickled state was pure cache weight plus a version
        coupling: restoring it imports this module's private class names by
        name, which would turn a rename into a hard failure inside someone
        else's CI rather than a cache miss.

        The fields are *emptied* rather than removed from the state.
        The unpickled instance is handed to ``Project.restore`` before it is
        discarded, and an emptied field keeps it structurally valid — whereas
        a missing attribute would make any future read a crash instead of a
        harmless empty. Emptying is enough for the goal, because the point is
        to keep this extension's own classes out of the serialised bytes.

        ``env_version`` in :func:`~sphinx_mounts.extension.setup` covers the
        remainder: the class *reference* for this subclass is still pickled,
        so a change to what does get serialised needs a version bump.
        """
        state = dict(self.__dict__)
        state["_mounts"] = ()
        state["_doc_roots"] = {}
        state["_mount_entry_docnames"] = {}
        state["_gated_entry_docnames"] = {}
        state["_gated_skips"] = {}
        state["_variant_host_patterns"] = ()
        state["_exclude_patterns"] = ()
        state["_host_exclude"] = None
        state["_followed_links"] = {}
        return state

    def discover(
        self,
        exclude_paths: Iterable[str] = (),
        include_paths: Iterable[str] = ("**",),
    ) -> set[str]:
        """Discover host srcdir docs plus all mounted external trees.

        **Two passes, and the order is load-bearing.** The live mounts register
        first; the mounts a variant condition gated OFF run afterwards, through
        the same per-mount pipeline, with their docnames recorded in
        ``_gated_entry_docnames`` and added to nothing.

        Running the real pipeline for a gated mount rather than a cheaper
        attribution-only walk is what keeps the downgrade honest. ``discover``
        applies six reductions no second implementation would reproduce for
        free — suffix matching, the host's own ``exclude_patterns``, host
        precedence, first-mount-wins, first-file-wins inside one mount, and
        the whole-mount skips
        (``strict_mount_at``, an absent root, an unregistered suffix, a
        docname that is only a suffix). Every one of them, missed, invents a
        docname that was never a document, and one such phantom is enough to
        downgrade a **genuine** toctree warning and stop ``-W`` from failing.
        That is the one thing the downgrade is not allowed to do.

        The second pass has to come second for the same reason. Two mounts with
        mutually exclusive conditions at one ``mount_at`` is the natural shape
        for this key — one variant mounts the pro bundle at ``guides``, another
        the basic one — and a gated mount evaluated before the live mount that
        replaces it would see the docname as free and attribute a page the
        build really provides. Deferring the pass means every gated docname is
        tested against the *complete* document set.

        **The host's own ``exclude_patterns`` reach directory mounts.** A
        mounted file whose path relative to the mount root (``<tail><suffix>``)
        — or any directory above it — matches one is dropped, as Sphinx drops
        a host file. ``templates_path`` and the builder's asset paths, which
        ``exclude_paths`` also carries, do not; see :func:`_host_exclude_matcher` for which patterns, and
        :func:`_attach_mount_dir` for where.
        """
        exclude_paths = list(exclude_paths)
        docs = super().discover(exclude_paths, include_paths)
        self._host_exclude = _host_exclude_matcher(
            list(self._exclude_patterns), self._variant_host_patterns
        )
        self._doc_roots = {}
        self._mount_entry_docnames = {}
        self._gated_entry_docnames = {}
        self._gated_skips = {}
        self._followed_links = {}
        for index, mount in enumerate(self._mounts):
            if mount.gated_by is not None:
                # Recorded as "produced nothing" rather than omitted, so
                # `_wiring_signature` still sees the index and a gating flip
                # registers as a change. The second pass fills in what it
                # WOULD have produced.
                self._mount_entry_docnames[index] = []
                continue
            if _enforce_strict_mount_at(self, mount, index, gated=False):
                # strict_mount_at violation — the whole mount is skipped,
                # so the host project stays completely untouched.
                self._mount_entry_docnames[index] = []
                continue
            added = _attach_mount(self, mount, index, gated=False)
            docs.update(added)
            self._mount_entry_docnames[index] = added
        for index, mount in enumerate(self._mounts):
            if mount.gated_by is None:
                continue
            if _enforce_strict_mount_at(self, mount, index, gated=True):
                self._gated_entry_docnames[index] = []
                continue
            self._gated_entry_docnames[index] = _attach_mount(
                self, mount, index, gated=True
            )
        return docs


def _enforce_strict_mount_at(
    project: _MountAwareProject, mount: MountConfig, index: int, *, gated: bool
) -> bool:
    """Warn (and report "skip") if ``mount.strict_mount_at`` is set and
    the host srcdir already contains a directory at ``mount.mount_at``.

    The check is intentionally a no-op when ``strict_mount_at`` is
    false (the default per-docname collision detector remains the only
    gate) or when ``mount_at`` is ``None`` (rejected at config time so
    this branch is defensive). It does not fire for stray files at the
    path — files are left to the per-docname check, which catches the
    only case Sphinx actually cares about.

    The violation is a ``mounts.mount_at_occupied`` warning and the
    mount is **not mounted at all**: the mount point being occupied
    means the bundle cannot be attached without modifying the host, so
    the only clean reaction is to skip it. Users who want a hard
    failure can escalate with ``sphinx-build -W``.

    :param index: The mount's position in the ``mounts`` config list,
        used in the warning's :func:`mount_label`.
    :return: ``True`` when the mount must be skipped, ``False`` to
        proceed.
    """
    if not mount.strict_mount_at or mount.mount_at is None:
        return False
    candidate = Path(project.srcdir) / mount.mount_at
    if candidate.is_dir():
        msg = (
            f"sphinx-mounts: strict_mount_at violation: host project "
            f"already has a directory at {_shown(project, candidate)}, but "
            f"{_label(project, mount, index)} requires the path to be free "
            f"— the whole mount is skipped. Rename or remove the host "
            f"directory, or set strict_mount_at = false to fall back "
            f"to per-docname collision checking."
        )
        _mount_problem(
            project,
            index,
            msg,
            "mount_at_occupied",
            gated=gated,
            skip_reason="the host already has a directory at the mount point",
        )
        return True
    return False


def _attach_mount(
    project: _MountAwareProject, mount: MountConfig, index: int, *, gated: bool
) -> list[str]:
    """Inject ``mount`` into ``project`` — either a directory or a file list.

    Directory mode (``mount.dir`` set): walk the directory and pick up
    every file whose suffix matches one of the project's configured
    source suffixes. The docname tail is the relative path under
    ``dir``, minus the matched suffix.

    File-list mode (``mount.files`` set): each file's *basename* (minus
    the matched suffix) becomes the docname tail under ``mount.mount_at``.
    Subdirectories in the file paths are ignored; the result is a flat
    namespace under ``mount_at``.

    :param project: The Sphinx :class:`Project` to inject into.
    :param mount: Validated mount configuration.
    :param index: The mount's position in the ``mounts`` config list,
        used in the warning's :func:`mount_label`.
    :return: The docnames added by this mount, in a deterministic order
        (sorted by path for a directory mount, ``files`` order for a
        file-list mount). ``[]`` when the mount was skipped entirely —
        missing paths, unregistered suffixes, and docname conflicts all
        drop the whole mount with a single typed warning (see
        :func:`log_warning`), leaving the host project untouched.
    :raises ExtensionError: If the mount has neither ``dir`` nor ``files``
        — unreachable in practice because :class:`MountConfig` validation
        guarantees exactly one is set.
    """
    if mount.dir is not None:
        return _attach_mount_dir(project, mount, mount.dir, index, gated=gated)
    if mount.files is not None:
        return _attach_mount_files(project, mount, mount.files, index, gated=gated)
    # MountConfig.__post_init__ guarantees exactly one of dir/files is
    # set, so this branch is unreachable in practice.
    msg = f"sphinx-mounts: {_label(project, mount, index)} has neither dir nor files."
    raise ExtensionError(msg)


def _attach_mount_dir(
    project: _MountAwareProject,
    mount: MountConfig,
    mount_dir: Path,
    index: int,
    *,
    gated: bool,
) -> list[str]:
    """Walk ``mount_dir`` with the ``ignore-python`` walker (a Rust
    binding to the same crate used by ``sphinx-codelinks`` and ubCode).

    The walker honours ``.gitignore`` and ``.ignore`` files *inside*
    the mounted tree (when ``mount.gitignore`` is true), and exposes
    the mount's ``include`` / ``exclude`` lists as gitignore-style
    allowlist / denylist overrides. Parent ``.gitignore`` files are
    NOT consulted regardless of the setting — otherwise mounting a
    directory whose parent gitignores it (the canonical
    ``bazel-bin/...`` case) would silently produce zero files.

    A missing directory is reported as a ``mounts.missing_path``
    warning and skipped, so a build whose upstream bundle is absent
    can still proceed (see :func:`parse_mounts`).
    """
    if not mount_dir.is_dir():
        # Wrong kind and absent are two remedies (fix the configuration, or
        # wait for the generator), so two messages under one subtype. Both
        # tests follow symlinks: a link is judged by its target, and a
        # dangling one does not exist.
        if mount_dir.exists():
            msg = (
                f"sphinx-mounts: mount directory exists but is not a directory, "
                f"and the whole mount is skipped: {_shown(project, mount_dir)}"
            )
            reason = "the bundle root is not a directory"
        else:
            msg = (
                f"sphinx-mounts: mount directory does not exist and the whole "
                f"mount is skipped: {_shown(project, mount_dir)}"
            )
            reason = "the bundle root is not on disk"
        _mount_problem(
            project, index, msg, "missing_path", gated=gated, skip_reason=reason
        )
        return []
    suffixes = tuple(project.source_suffix)

    walker = _build_walker(
        mount_dir,
        include=mount.include,
        exclude=mount.exclude,
        gitignore=mount.gitignore,
        follow_links=project._follow_links,
    )

    # Collect first, then process sorted, so docname order is
    # deterministic regardless of filesystem walk order.
    matched: list[tuple[Path, str]] = []
    followed: list[tuple[str, str]] = []
    for p in walk_paths(
        walker, lambda err: _report_walk_error(project, mount, index, err, gated=gated)
    ):
        if not p.is_file():
            if p.is_symlink() and p.is_dir():
                if project._follow_links:
                    followed.append((str(p), os.path.realpath(p)))
                else:
                    logger.debug(
                        "sphinx-mounts: directory symlink %s not followed "
                        "([source] follow_links / mounts_follow_links is off)",
                        p,
                    )
            continue
        suffix = _match_suffix(p.name, suffixes)
        if suffix is None:
            continue
        matched.append((p, suffix))
    matched.sort(key=lambda pair: pair[0].as_posix())

    entries: list[tuple[str, Path]] = []
    first_excluded: str | None = None
    for abs_path, suffix in matched:
        rel_path = abs_path.relative_to(mount_dir).as_posix()
        if _host_excludes(project._host_exclude, rel_path):
            # Before the collision checks, so an excluded file can neither
            # collide nor be reported; one by one silently, as Sphinx drops a
            # host file. Matched below the mount root, as ubCode does.
            logger.debug(
                "sphinx-mounts: %s of %s is excluded by the host's exclude_patterns",
                rel_path,
                _label(project, mount, index),
            )
            first_excluded = first_excluded or rel_path
            continue
        # Strip the matched suffix (which may be multi-dot like ".rst.txt").
        docname = _join_mount(mount.mount_at, rel_path[: -len(suffix)])
        entries.append((docname, abs_path))
    if not entries and first_excluded is not None and project._host_exclude:
        # Every file the mount would contribute is gone: a whole bundle
        # vanishing without a word is never what a host pattern is for.
        culprit = project._host_exclude.culprit(first_excluded)
        setting = (
            "the host's exclude_patterns"
            if culprit in project._host_exclude.authored
            else "Sphinx's built-in exclusions"
        )
        msg = (
            f"sphinx-mounts: {setting} remove every file "
            f"{_label(project, mount, index)} would mount (for example "
            f"{first_excluded!r}, matched by {culprit!r}). They are matched "
            f"below the mount root; to mount the bundle, narrow the pattern, "
            f"and to drop it, remove the mount."
        )
        _mount_problem(project, index, msg, "host_excluded", gated=gated)
    if not gated:
        project._followed_links[index] = followed
    return _attach_entries(
        project, mount, entries, _dir_root(mount_dir), index, gated=gated
    )


class _HostExcludes(Matcher):
    """A :class:`~sphinx.util.matching.Matcher` that remembers its patterns.

    ``Matcher`` keeps only the compiled forms; the written ones are kept so a
    mount the patterns empty can be reported naming the one that matched, and
    the setting it came from: ``authored`` is the author's
    ``exclude_patterns``; the rest are Sphinx's built-ins.
    """

    def __init__(self, patterns: list[str], *, authored: list[str]) -> None:
        super().__init__(patterns)
        self.written = tuple(patterns)
        self.authored = frozenset(authored)

    def culprit(self, path: str) -> str | None:
        """The first pattern that drops ``path``, or ``None``."""
        for pattern in self.written:
            if _host_excludes(Matcher([pattern]), path):
                return pattern
        return None


def walk_paths(walker: Walk, on_error: Callable[[Exception], None]) -> Iterator[Path]:
    """Every path ``walker`` yields, with a walk error handed to ``on_error``.

    The ``ignore`` iterator RAISES a walk error — a directory-symlink loop when
    following links, an unreadable directory — instead of yielding it, and then
    carries on with the rest of the tree (measured: the Rust walker yields the
    error as one item and continues). Unhandled, one such error aborted the
    whole build from inside ``discover()``; here it costs the part of the tree
    it names and nothing else.
    """
    iterator = iter(walker)
    while True:
        try:
            entry = next(iterator)
        except StopIteration:
            return
        except (WalkError, WalkIOError) as err:
            on_error(err)
            continue
        yield entry.path()


#: The ``ignore`` crate's message for a directory-symlink loop.
_LOOP_MESSAGE = re.compile(
    r"File system loop found: (?P<link>.+) points to an ancestor (?P<ancestor>.+)"
)


def _report_walk_error(
    project: _MountAwareProject,
    mount: MountConfig,
    index: int,
    err: Exception,
    *,
    gated: bool,
) -> None:
    """Report one walk error of a directory mount: ``mounts.walk_error``.

    Names the mount and the path. A loop's two paths are rendered relative to
    confdir like every mount path (the crate prints them absolute), as is the
    file an I/O error names; any other error is printed as the crate words it.
    """
    text = str(err)
    loop = _LOOP_MESSAGE.fullmatch(text)
    if loop is not None:
        detail = (
            f"the directory symlink {_shown(project, loop['link'])} points to "
            f"its own ancestor {_shown(project, loop['ancestor'])}, a loop"
        )
    elif isinstance(err, WalkIOError) and getattr(err, "filename", None):
        detail = (
            f"{getattr(err, 'strerror', None) or text}: {_shown(project, err.filename)}"
        )
    else:
        # Worded by the crate, whose other errors carry no separable path.
        detail = text
    msg = (
        f"sphinx-mounts: {_label(project, mount, index)} could not walk part of "
        f"its tree, which is skipped; the rest of the mount is mounted: {detail}."
    )
    _mount_problem(project, index, msg, "walk_error", gated=gated)


def _host_exclude_matcher(
    exclude_patterns: list[str], variant_patterns: tuple[str, ...]
) -> _HostExcludes:
    """The host's own exclusions, for matching a mount's root-relative paths.

    ``exclude_patterns`` is the author's ``config.exclude_patterns``, plus
    Sphinx's built-in ``EXCLUDE_PATHS`` (``**/_sources`` and editor droppings),
    which ``Project.discover`` applies to every host file. NOT what
    ``BuildEnvironment.find_files`` hands ``discover()``, which adds
    ``templates_path`` and the builder's asset paths (``html_static_path``,
    ``html_extra_path``): those name host DIRECTORIES Sphinx keeps out of its
    own walk, not exclusions anyone wrote, and re-anchored at a mount root they
    removed a bundle's own ``templates/`` or ``_static/`` pages — silently, or
    reported as an exclusion the author never made.

    They are matched against the path RELATIVE TO THE MOUNT ROOT, as ubCode
    re-anchors the host's excludes at each mount root: one written pattern
    means the same in every tree. Matching the logical ``<mount_at>/...`` path
    instead removed a whole mount whose bundle sits at ``<srcdir>/<mount_at>``
    — the host excludes that directory precisely so its own walk does not
    claim the bundle's files.

    What is taken OUT is the variant reader's host arm: the patterns a false
    ``[[source.variant_sources]]`` rule appended to ``exclude_patterns`` at
    config-inited. A rule reaches a mount through the mount arm, re-anchored at
    the mount's ``dir``, and is attributed there; counting its host translation
    as a host exclusion too would read the page as removed in EVERY variant, so
    a reference to it would no longer be credited to the rule. They are removed
    by count, last occurrence first — the fold appends them after the user's
    own — so a pattern the user wrote that happens to equal one stays.

    :class:`~sphinx.util.matching.Matcher` rather than ``compile_matchers``:
    its ``**/`` expansion lets ``**/internals/**`` reach a mount's top-level
    ``internals/``, as a globset ``**/`` does in ubCode.
    """
    own = list(exclude_patterns)
    for pattern in reversed(variant_patterns):
        for position in range(len(own) - 1, -1, -1):
            if own[position] == pattern:
                del own[position]
                break
    return _HostExcludes([*own, *EXCLUDE_PATHS], authored=own)


def _host_excludes(matcher: Matcher | None, relative_path: str) -> bool:
    """Whether the host's exclusions drop a mounted file.

    ``relative_path`` is ``<tail><suffix>``, the file's path below the mount
    root. Its directories are tested as well as the file itself, because the
    host walk (``get_matching_files``) prunes a matching directory with
    everything under it: ``exclude_patterns = ["internals"]`` drops every file
    below a mount's top-level ``internals/``, not only a file named so.
    """
    if matcher is None:
        return False
    parts = relative_path.split("/")
    return any(matcher("/".join(parts[:end])) for end in range(1, len(parts) + 1))


def is_host_excluded(project: Project, relative_path: str) -> bool:
    """Whether the host's own exclusions dropped a mounted file at ``discover()``.

    For the variant attribution, which diffs walks of its own and must not
    attribute to a rule a file the host's patterns remove in every variant.
    ``relative_path`` is the file's path below its mount root.
    """
    if not isinstance(project, _MountAwareProject):
        return False
    return _host_excludes(project._host_exclude, relative_path)


def _build_walker(
    mount_dir: Path,
    *,
    include: tuple[str, ...],
    exclude: tuple[str, ...],
    gitignore: bool,
    follow_links: bool = False,
) -> Walk:
    """Configure a ``WalkBuilder`` for a single mount and return its
    iterator.

    Behaviour:

    - When ``gitignore`` is ``True``: ``.gitignore`` and ``.ignore``
      files *inside* the walked tree are honoured (the Rust ``ignore``
      crate only activates ``.gitignore`` inside a git repository).
      When ``False``: those files are treated as data, not filters —
      useful for sibling repositories whose ``.gitignore`` excludes
      content you still want to publish.
    - Parent directories are NOT scanned for ignore files, regardless
      of ``gitignore``. Mounts often live under paths that the host
      workspace gitignores (e.g. ``bazel-bin/``); we do not want
      those rules to silently strip the mount.
    - The user's global git config and ``.git/info/exclude`` are NOT
      consulted — keeps builds reproducible across machines.
    - Hidden entries (dotfiles, ``.git/``) are skipped.
    - Directory symlinks are descended only with ``follow_links``
      (``[source] follow_links``, or ``mounts_follow_links``); a file under
      one is then yielded at the path THROUGH the link. A loop is a walk
      error, which :func:`walk_paths` hands on rather than raising.
    - ``include`` entries are added as positive overrides
      (allowlist); ``exclude`` entries are added as negated overrides
      (``!pattern``). Aligned with sphinx-codelinks'
      ``source_discover`` semantics.
    """
    builder = WalkBuilder(mount_dir)
    builder.ignore(gitignore)
    builder.git_ignore(gitignore)
    builder.parents(False)
    builder.git_global(False)
    builder.git_exclude(False)
    builder.hidden(True)
    builder.follow_links(follow_links)

    if include or exclude:
        ob = OverrideBuilder(mount_dir)
        for pattern in include:
            ob.add(pattern)
        for pattern in exclude:
            ob.add(f"!{pattern}")
        builder.overrides(ob.build())

    return builder.build()


def _warn_ignored_walk_options(
    project: _MountAwareProject, mount: MountConfig, index: int, *, gated: bool
) -> None:
    """Warn when a file-list mount sets options only directory mode reads.

    ``include`` and ``exclude`` are gitignore-style patterns handed to the
    directory walker. A file-list mount has no walker — the ``files`` list
    *is* the selection — so the patterns are ignored completely: setting
    ``include = ["one.rst"]`` on a two-file mount still mounts both. Nothing
    said so, which made it the odd one out among this extension's
    cross-key rules; every other contradictory combination
    (``attach_each`` without ``files``, ``strict_mount_at`` on a root mount)
    is rejected at config time.

    It is a warning rather than a hard error because, unlike those, it is not
    ambiguous what the user gets: the mount is well-formed and mounts exactly
    the files they listed. Only their filter is dead.
    """
    ignored = [name for name in ("include", "exclude") if getattr(mount, name, ())]
    if not ignored:
        return
    keys = " and ".join(ignored)
    msg = (
        f"sphinx-mounts: {_label(project, mount, index)} sets {keys}, which only "
        f"directory mounts read — a file-list mount has no walker to filter, "
        f"so the `files` list is the selection and {keys} has no effect. "
        f"Remove it, or switch the mount to `dir` if you meant to filter a "
        f"tree."
    )
    _mount_problem(project, index, msg, "ignored_option", gated=gated)


def _attach_mount_files(
    project: _MountAwareProject,
    mount: MountConfig,
    files: Iterable[Path],
    index: int,
    *,
    gated: bool,
) -> list[str]:
    """Mount an explicit list of files under ``mount.mount_at``.

    Every listed file's basename (minus the matched suffix) becomes a docname
    tail, so the result is a flat namespace. All of them share the mount's
    confinement root *set* — see :func:`_listed_roots`.

    With ``files_root`` the tail is instead the file's LEXICAL path below it
    (:func:`~sphinx_mounts.config.files_root_tail`), so the list keeps its
    tree's structure, and the root set is ``files_root`` plus any listed
    file's resolved parent outside it (:func:`_files_root_roots`). Every listed file was checked to lie below it
    when the configuration was parsed.
    """
    _warn_ignored_walk_options(project, mount, index, gated=gated)
    suffixes = tuple(project.source_suffix)
    listed = list(files)
    entries: list[tuple[str, Path]] = []
    for abs_path in listed:
        if not abs_path.is_file():
            # As for a directory mount: wrong kind and absent are reported
            # apart, judged through symlinks.
            if abs_path.exists():
                msg = (
                    f"sphinx-mounts: listed file exists but is not a file, and "
                    f"the whole mount is skipped: {_shown(project, abs_path)}"
                )
                reason = "a listed file is not a file"
            else:
                msg = (
                    f"sphinx-mounts: listed file does not exist and the whole "
                    f"mount is skipped: {_shown(project, abs_path)}"
                )
                reason = "a listed file is not on disk"
            _mount_problem(
                project, index, msg, "missing_path", gated=gated, skip_reason=reason
            )
            return []
        suffix = _match_suffix(abs_path.name, suffixes)
        if suffix is None:
            msg = (
                f"sphinx-mounts: file {_shown(project, abs_path)} has no extension matching "
                f"the project's source_suffix {list(suffixes)!r} — the "
                f"whole mount is skipped. Add a parser extension (e.g. "
                f"myst_parser for .md) or remove the file from the "
                f"mount's `files` list."
            )
            _mount_problem(
                project,
                index,
                msg,
                "unknown_suffix",
                gated=gated,
                skip_reason="a listed file has no registered source suffix",
            )
            return []
        if not abs_path.name[: -len(suffix)]:
            # The whole basename was the suffix, e.g. a file called exactly
            # ``.rst``. The docname would be the bare mount prefix with a
            # trailing slash — or, for a root mount, the empty string, which
            # writes a dotfile ``.html`` at the site root. Directory mode
            # never produces this because its walker skips hidden entries, so
            # rejecting it here also makes the two modes agree.
            msg = (
                f"sphinx-mounts: listed file {_shown(project, abs_path)} has no name before "
                f"its {suffix!r} suffix, so it has no docname — the whole "
                f"mount is skipped. Give the file a name (e.g. "
                f"index{suffix}) or remove it from the mount's `files` list."
            )
            _mount_problem(
                project,
                index,
                msg,
                "empty_docname",
                gated=gated,
                skip_reason="a listed file has no name before its suffix",
            )
            return []
        entries.append(
            (
                _join_mount(mount.mount_at, _listed_tail(mount, abs_path, suffix)),
                abs_path,
            )
        )

    roots = (
        _listed_roots(listed)
        if mount.files_root is None
        else _files_root_roots(mount.files_root, listed)
    )
    return _attach_entries(project, mount, entries, roots, index, gated=gated)


def _listed_tail(mount: MountConfig, abs_path: Path, suffix: str) -> str:
    """The docname tail of one listed file, its matched ``suffix`` removed.

    Its basename, a flat namespace — or, with ``files_root``, its path below
    the root, the tree's structure kept. Both are the LISTED spelling: a listed
    symlink is named by where it is listed, never by its target.
    """
    if mount.files_root is None:
        return abs_path.name[: -len(suffix)]
    below = files_root_tail(mount.files_root, abs_path)
    if below is None:  # pragma: no cover - refused by parse_mounts
        msg = f"sphinx-mounts: {abs_path} is not below files_root {mount.files_root}."
        raise ExtensionError(msg)
    return below[: -len(suffix)]


def _attach_entries(
    project: _MountAwareProject,
    mount: MountConfig,
    entries: list[tuple[str, Path]],
    roots: tuple[Path, ...],
    index: int,
    *,
    gated: bool,
) -> list[str]:
    """Register a mount's ``(docname, abs_path)`` entries.

    Every docname is checked for collisions **before** anything is
    registered, against two sets:

    * docnames the host project or an earlier mount already provides —
      the first provider of a docname wins, so the outcome is
      deterministic;
    * docnames *this* mount already produced. Two entries of one mount
      can collide in both modes: two listed files sharing a basename
      (file-list mode flattens the namespace), or two files that differ
      only in registered source suffix, e.g. ``index.rst`` next to
      ``index.md`` (directory mode strips the suffix). Without this
      second check the later registration silently overwrote the
      earlier one, so a document vanished with no diagnostic at all and
      ``_path_to_docname`` stopped being one-to-one — where core Sphinx
      reports ``multiple files found for the document``.

    Either collision skips the whole mount with a single
    ``mounts.docname_conflict`` warning. Skipping the whole mount rather
    than the colliding file is deliberate — a partially mounted bundle
    would leave its sibling files dangling (``toc.not_included``) and
    could wire broken toctrees, i.e. modify the host project despite the
    problem. Because that is a large consequence for one filename, the
    warning states how many files the mount would have provided and
    which knobs resolve it.

    :param project: The Sphinx :class:`Project` to inject into.
    :param mount: The mount these entries belong to.
    :param entries: ``(docname, abs_path)`` pairs, in enumeration order.
    :param roots: The mount's confinement root set, shared by every entry —
        one check for the whole mount rather than one per document.
    :param index: The mount's position in the ``mounts`` config list,
        used in the warning's :func:`mount_label`.
    :param gated: Whether this mount is gated OFF for the current variant.
        The collision checks still run — they are reductions the attribution
        must reproduce, and the first of them is what keeps a gated mount from
        claiming a docname a live mount or the host still provides — but
        nothing is registered and nothing is reported.
    :return: The docnames actually registered, or — when ``gated`` — the
        docnames the mount would have provided. ``[]`` when the whole mount
        was skipped, in both cases.
    """
    seen: dict[str, Path] = {}
    for docname, abs_path in entries:
        if docname in project.docnames:
            stored = project._docname_to_path.get(docname)
            # A host document's stored path is srcdir-relative, a mounted one's
            # absolute; joining with `/` keeps the latter as it is.
            existing = (
                "an unknown file"
                if stored is None
                else _shown(project, Path(project.srcdir) / stored)
            )
            msg = (
                f"sphinx-mounts: docname conflict for {docname!r}: "
                f"{_label(project, mount, index)} would supply {_shown(project, abs_path)}, "
                f"but {existing} already provides it — "
                f"{_skip_consequence(entries)} Mount the bundle under a "
                f"different mount_at, or {_drop_one_file_remedy(mount)}."
            )
            _mount_problem(
                project,
                index,
                msg,
                "docname_conflict",
                gated=gated,
                # A contest, not a conflict: this variant has no conflict at
                # all, because the mount is not in it. What it costs is the
                # attribution, and the gated record is where the user learns
                # that — so the contested docname is named.
                skip_reason=(
                    f"docname(s) contested by the live build, first {docname!r}"
                ),
            )
            return []
        if docname in seen:
            msg = (
                f"sphinx-mounts: docname conflict for {docname!r}: "
                f"{_label(project, mount, index)} maps two of its own files to "
                f"that docname — {_shown(project, seen[docname])} and "
                f"{_shown(project, abs_path)} — "
                f"{_skip_consequence(entries)} Rename one of the two files, "
                f"or {_drop_one_file_remedy(mount)}; changing mount_at does "
                f"not help, because both files move with it."
            )
            _mount_problem(
                project,
                index,
                msg,
                "docname_conflict",
                gated=gated,
                skip_reason=(
                    f"two of the mount's own files map to the docname {docname!r}"
                ),
            )
            return []
        seen[docname] = abs_path
    if gated:
        # Attribution only. The mount is not in this variant's build, so
        # nothing is registered — no docname, no path mapping, no confinement
        # root. What is returned is the set of docnames the mount WOULD have
        # provided, past every reduction above, which is exactly what the
        # toctree downgrade has to be told and nothing more.
        return [docname for docname, _ in entries]
    added: list[str] = []
    doc_root = DocRoot(
        roots,
        mount.path_check,
        _label(project, mount, index),
        mount.path_check_allow,
        # Only a directory mount walks; a listed file is taken as given.
        follow_links=project._follow_links and mount.dir is not None,
    )
    for docname, abs_path in entries:
        project.docnames.add(docname)
        path_key = _PathKey(abs_path)
        project._docname_to_path[docname] = path_key
        project._path_to_docname[path_key] = docname
        project._doc_roots[docname] = doc_root
        added.append(docname)
        logger.debug("sphinx-mounts: mounted %s -> %s", docname, abs_path)
    return added


def _skip_consequence(entries: list[tuple[str, Path]]) -> str:
    """Spell out what skipping the whole mount costs, for a warning message.

    One colliding filename removes the *entire* bundle from the build, which
    can be hundreds of documents. Naming the count keeps that consequence
    from hiding behind a single line in a long build log.
    """
    count = len(entries)
    if count == 1:
        return "the whole mount is skipped, dropping the only file it provides."
    return f"the whole mount is skipped, dropping all {count} files it provides."


def _drop_one_file_remedy(mount: MountConfig) -> str:
    """The "leave one of them out" half of a conflict message's remedy.

    It has to be mode-dependent. ``include`` / ``exclude`` are directory-mode
    patterns evaluated relative to ``dir``; on a file-list mount they are
    ignored entirely (see :func:`_warn_ignored_walk_options`), so offering
    them there described an action that would have no effect. And the
    intra-mount basename collision is *principally* a file-list failure —
    that mode is the flat namespace — so the mode where the advice was
    inapplicable was the mode where the message fires most.
    """
    if mount.files is not None:
        return "remove one of the two entries from the mount's `files` list"
    return "use the mount's include / exclude patterns to leave it out"


def _match_suffix(filename: str, suffixes: Iterable[str]) -> str | None:
    """Return the matching source suffix for ``filename``, or None."""
    for suffix in suffixes:
        if filename.endswith(suffix):
            return suffix
    return None


def logical_source_name(project: Project, docname: str) -> str | None:
    """The LOGICAL source file name of a mounted document, ``docname + suffix``.

    ``None`` for anything that is not a live mounted document, so the caller
    leaves Sphinx's own value alone for host pages.

    The stored path stays the absolute, physical one — that is how Sphinx reads
    the file in place, and ``BuildEnvironment.relfn2path`` (every image,
    ``literalinclude`` and download in a mounted page) and sphinx-needs' PlantUML
    working directory rely on it. But consumers that SLICE
    ``doc2path(docname, base=False)`` by the docname's length — the HTML builder's
    ``page_source_suffix`` in ``StandaloneHTMLBuilder.get_doc_context`` — or that
    publish it as a file name — the search index — need the name a host page
    would have had at the same docname. This is that name. The suffix is the one
    discovery matched, recovered the same way: the first registered suffix the
    file name ends with (``_match_suffix``).

    Reads ``Project._docname_to_path``, the private mapping this module owns the
    writes to (see the module docstring).
    """
    if not isinstance(project, _MountAwareProject):
        return None
    if docname not in project._doc_roots:
        return None
    stored = project._docname_to_path.get(docname)
    if stored is None:  # pragma: no cover - registered together in _attach_entries
        return None
    suffix = _match_suffix(PurePath(stored).name, tuple(project.source_suffix))
    if suffix is None:  # pragma: no cover - discovery only keeps matched files
        return None
    return docname + suffix


def use_logical_search_filenames(builder: Any, project: Project) -> None:
    """Replace each mounted document's file name in the search index.

    ``StandaloneHTMLBuilder.index_page`` feeds the indexer
    ``env.doc2path(pagename, base=False)``, which for a mounted document is its
    absolute path, and ``IndexBuilder.feed`` stores it in the private
    ``IndexBuilder._filenames`` dict (``sphinx/search/__init__.py``; it is the
    environment's ``_search_index_filenames`` from Sphinx 8 on, a plain
    attribute before). ``IndexBuilder.freeze`` writes it out as the
    ``"filenames"`` list of ``searchindex.js`` — publishing the build machine's
    directory layout with the site. Every entry for a live mounted document is
    rewritten to :func:`logical_source_name`, the name a host page at that
    docname would have.

    Called once per build, before the index is dumped, in the main process,
    where ``index_page`` runs even in a parallel write
    (``write_doc_serialized``). An indexer without the attribute — a future
    Sphinx — is left alone: the leak returns, nothing breaks.
    """
    indexer = getattr(builder, "indexer", None)
    filenames = getattr(indexer, "_filenames", None)
    if not isinstance(filenames, dict):
        return
    for docname in list(filenames):
        name = logical_source_name(project, docname)
        if name is not None:
            filenames[docname] = name


def install_mount_aware_project(
    app_project: Project,
    mounts: tuple[MountConfig, ...],
    confdir: Path | None = None,
) -> _MountAwareProject:
    """Build a :class:`_MountAwareProject` carrying state from ``app_project``.

    Every attribute of ``app_project`` travels across, so that state Sphinx
    populated between construction and now is preserved. It is copied
    wholesale rather than field by field on purpose: this is a hand-rolled
    copy-constructor over a class this extension does not own, and a field
    added to :class:`~sphinx.project.Project` by a future Sphinx would
    otherwise be dropped silently — the worst failure mode available, since
    the resulting project would look complete and simply be missing
    something.

    The fields this subclass owns are excluded (the constructor has
    just set them, and they are per-mount state that has nothing to do with
    the project being replaced), and the three docname/path dictionaries are
    re-copied afterwards so *those* are not shared. Any other attribute is
    carried **by reference**, which is safe only because the replaced project
    is discarded immediately — both ``app.project`` and ``env.project`` are
    repointed at the new one — so nothing can observe the sharing.

    ``vars()`` is read defensively: if a future ``Project`` were to define
    ``__slots__`` it would have no ``__dict__``, and falling back to the
    explicit copy below is better than raising inside someone's build.
    """
    new = _MountAwareProject(
        app_project.srcdir,
        app_project.source_suffix,
        mounts,
    )
    owned = {
        "_mounts",
        "_doc_roots",
        "_mount_entry_docnames",
        "_gated_entry_docnames",
        "_gated_skips",
        "_variant_host_patterns",
        "_exclude_patterns",
        "_host_exclude",
        "_confdir",
        "_follow_links",
        "_followed_links",
    }
    for name, value in getattr(app_project, "__dict__", {}).items():
        if name not in owned:
            setattr(new, name, value)
    new._confdir = confdir
    new.docnames = set(app_project.docnames)
    new._docname_to_path = dict(app_project._docname_to_path)
    new._path_to_docname = dict(app_project._path_to_docname)
    return new
