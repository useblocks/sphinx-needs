"""Sphinx extension entry point for sphinx-mounts."""

from __future__ import annotations

import os
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.errors import ExtensionError
from sphinx.project import EXCLUDE_PATHS
from sphinx.util import logging
from sphinx.util.matching import get_matching_files, patmatch

from sphinx_mounts import __version__, dialect, reference_lookup
from sphinx_mounts import logging as mounts_logging
from sphinx_mounts import warnings as mount_warnings
from sphinx_mounts.config import (
    MOUNT_CONDITION_KEY,
    NAMESPACED_MOUNTS_LOCATION,
    VARIANT_SOURCES_LOCATION,
    MountConfig,
    TomlConfigError,
    VariantRule,
    VariantRuleError,
    VariantSourcesConfig,
    load_follow_links_from_toml,
    load_mounts_from_toml,
    load_variant_sources_from_toml,
    mount_gate_label,
    mount_label,
    normalise_condition,
    parse_mounts,
    render_path,
)
from sphinx_mounts.logging import MOUNT_GATED_CODE, WarningTopics, log_warning
from sphinx_mounts.mounter import (
    BundleTargets,
    DocRoot,
    _is_within_any,
    _join_mount,
    _match_suffix,
    _MountAwareProject,
    allowed_folders,
    allowed_keys,
    install_mount_aware_project,
    is_allowed,
    is_host_excluded,
    logical_source_name,
    use_logical_search_filenames,
    walk_mount,
)
from sphinx_mounts.variants import (
    VariantConditionError,
    VariantEvalError,
    interpret,
    validate,
)
from ub_project import (
    VARIANT_DATA_LOCATION,
    VARIANTS_UNKNOWN_KEY,
    ProjectChain,
    ProjectConfigError,
    ProjectFile,
    VariantsResult,
    read_project_variants,
    resolve_variant_data,
)

logger = logging.getLogger(__name__)

_CACHED_KEY = "_sphinx_mounts_parsed"

#: Application attribute holding what the variant reader decided, for the
#: ``builder-inited`` half to act on. See :class:`_VariantState`.
_VARIANT_STATE_KEY = "_sphinx_mounts_variant_state"

#: Application attribute holding a :class:`collections.Counter` over the
#: NORMALISED condition strings of the gates the reader at priority 450 decided
#: to gate OFF this build.
#:
#: A multiset of strings rather than a set of ``(index, condition)`` pairs: a
#: mount's position in ``config.mounts`` is not stable across the (450, 500)
#: window, and pairing on it made a handler that merely REORDERS the list
#: produce a spurious warning on every build. Duplicate conditions keep their
#: multiplicity so that an extra mount carrying an already-decided string is
#: still caught.
#:
#: Only the gated-OFF ones: a mount whose condition HELD has its ``if``
#: stripped, so it carries no ``gated_by`` at 500 and would leave a spare entry
#: for an interloper to consume.
#:
#: The parser at 500 decrements against this, so a gate that reached it by some
#: other route is reported rather than applied in silence. See
#: :func:`_report_undecided_gates`.
_DECIDED_GATES_KEY = "_sphinx_mounts_decided_gates"

#: Application attribute holding the PARSE-list indices the seam at 500
#: reported as undecided, so :func:`_report_gated_mounts` does not record them
#: a second time as ordinary gates.
_UNDECIDED_GATES_KEY = "_sphinx_mounts_undecided_gates"

#: Application attribute caching the resolved TOML path setting, so the
#: deprecation warning for ``mounts_from_toml`` fires once rather than once per
#: reader.
_TOML_SETTING_KEY = "_sphinx_mounts_toml_setting"

#: Application attribute holding ``(state, attribution)`` so a second build of
#: the same application reuses the walk rather than repeating it. Keyed on the
#: state object's identity — see :func:`_on_install_variant_filter`.
_VARIANT_ATTRIBUTION_KEY = "_sphinx_mounts_variant_attribution"

#: Name of the :class:`~sphinx.environment.BuildEnvironment` attribute holding
#: the previous build's toctree-wiring signature.
#:
#: ``env-get-outdated`` compares the wiring the current build *would* produce
#: against this value, so an ``attach_to`` host doc is re-read exactly when a
#: mount's contribution to its toctree changed. The attribute travels inside
#: ``environment.pickle`` — ``BuildEnvironment.__getstate__`` clears only its
#: own unpickleable fields and keeps everything else — which is what lets the
#: comparison span two builds.
_WIRING_SIGNATURE_ATTR = "sphinx_mounts_wiring_signature"

#: Name of the :class:`~sphinx.environment.BuildEnvironment` attribute holding,
#: per ``attach_to`` host doc, the entries its last read left unwired because
#: ``toctree_index`` was out of range.
#:
#: The orphan mark those entries need lives in THEIR metadata, which Sphinx clears
#: whenever an entry doc is re-read — on a build that does not re-read the host.
#: So the host's verdict is kept here, maintained like any per-document env data
#: (``env-purge-doc`` drops a host's record before it is re-read,
#: ``env-merge-info`` carries it out of a parallel reader), and the marks are
#: (re)applied from it at ``env-updated``, after every document is read and merged.
_UNWIRED_ENTRIES_ATTR = "sphinx_mounts_unwired_entries"

#: Name of the :class:`~sphinx.environment.BuildEnvironment` attribute holding
#: the previous build's RESOLVED mount roots, per mount index.
#:
#: A mount records its paths lexically (``mapping-contract.md`` §3), so a
#: symlink in them that is repointed — ``bazel-bin`` switched to another build
#: configuration — changes no recorded path and no config value. Sphinx's own
#: mtime check then rereads only files NEWER than the last read, and another
#: configuration's outputs can be older. ``env-get-outdated`` compares the
#: resolved roots against this value and rereads a mount whose roots moved.
_ROOT_SIGNATURE_ATTR = "sphinx_mounts_root_signature"

#: Default file name for the declarative TOML configuration. The file is
#: resolved relative to Sphinx's ``confdir``. ``ubproject.toml`` is the
#: convention shared with other useblocks tooling (sphinx-needs,
#: sphinx-codelinks) so that a single declarative file can describe a
#: project's documentation setup to *every* downstream consumer — Sphinx,
#: IDE extensions, language servers, build-system integrations — without
#: any of them having to execute ``conf.py``.
DEFAULT_TOML_FILENAME = "ubproject.toml"


def _on_load_toml(app: Sphinx, config: Config) -> None:
    """Load mount entries from the TOML config file, if present.

    Runs on ``config-inited`` *before* :func:`_on_config_inited`. If
    ``mounts_from_toml`` resolves to an existing file, the mounts array it
    declares — ``[[source.mounts]]`` or top-level ``[[mounts]]``, see
    :func:`~sphinx_mounts.config.load_mounts_from_toml` for the two spellings
    and the rule against declaring both — replaces any value of ``mounts``
    set in ``conf.py``. If the file does not exist, or declares no mounts
    array at all, ``config.mounts`` is left untouched and any legacy
    conf.py-style value is used instead.
    """
    toml_setting = _resolve_toml_setting(app, config)
    if not toml_setting:
        _decide_follow_links(config, None, Path(app.confdir), mounts_declared=False)
        return
    toml_path = _named_toml_file(app, toml_setting)
    raw = load_mounts_from_toml(toml_path, Path(app.confdir))
    _decide_follow_links(
        config, toml_path, Path(app.confdir), mounts_declared=raw is not None
    )
    if raw is None:
        logger.debug(
            "sphinx-mounts: no mounts loaded from TOML (path=%s, exists=%s).",
            toml_path,
            toml_path.is_file(),
        )
        return
    config["mounts"] = raw
    logger.info(
        "sphinx-mounts: loaded %d mount(s) from %s",
        len(raw),
        toml_path,
    )


def _decide_follow_links(
    config: Config, toml_path: Path | None, confdir: Path, *, mounts_declared: bool
) -> None:
    """Decide whether directory mounts follow directory symlinks, and fold the
    answer into the ``mounts_follow_links`` config VALUE.

    **The TOML governs when it describes the walk**: when it declares
    ``[source] follow_links`` or the mounts array. Then its value is the
    setting — absent means ``false``, ubCode's default, because ubCode reads
    the same file and its mount walks inherit that key — and a
    ``mounts_follow_links`` WRITTEN to a different value (in ``conf.py`` or
    with ``-D``, :func:`_is_written`) is reported (``mounts.follow_links_conflict``)
    and ignored: honouring it would build a document set the file does not
    describe. One only another extension set is overridden too, silently, as
    an extension-set ``sources_from_toml`` is never reported. Otherwise — no TOML read, or one
    there only for other tools, with the mounts in ``conf.py`` — the confval is
    the setting.

    The value is written back so that a flip changes a ``rebuild="env"`` config
    value and is a full re-read in both directions, as a gating flip is
    (``mapping-contract.md`` §13.6).
    """
    confval = bool(getattr(config, "mounts_follow_links", False))
    toml_value = None if toml_path is None else load_follow_links_from_toml(toml_path)
    governs = toml_path is not None and (toml_value is not None or mounts_declared)
    if not governs:
        config["mounts_follow_links"] = confval
        return
    effective = bool(toml_value)
    if confval != effective and not _is_written(config, "mounts_follow_links"):
        logger.debug(
            "[sphinx-mounts] `mounts_follow_links` = %r set by another extension "
            "yields to the TOML's %r",
            confval,
            effective,
        )
    elif confval != effective:
        spelled = (
            f"`[source] follow_links = {str(effective).lower()}`"
            if toml_value is not None
            else "no `[source] follow_links` (false), while declaring the mounts"
        )
        msg = (
            f"sphinx-mounts: `mounts_follow_links = {confval}` is ignored: "
            f"{render_path(toml_path, confdir)} has {spelled}, and the file wins, because it is what "
            f"every other reader of it walks by. Set `follow_links` under "
            f"`[source]` in that file instead, and remove the confval."
        )
        log_warning(logger, msg, "follow_links_conflict")
    config["mounts_follow_links"] = effective


def _on_config_inited(app: Sphinx, config: Config) -> None:
    """Validate the ``mounts`` config and cache the parsed result.

    ``config-inited`` fires *before* ``app.project`` is constructed
    (see :mod:`sphinx.application`), so the actual project replacement is
    deferred to ``builder-inited``. We still parse here to surface
    configuration errors as early as possible.

    This is also the **last** seam a gate can pass through, which is why the
    undecided-gate report lives here rather than only in the reader at 450 —
    see :func:`_report_undecided_gates`.
    """
    parsed = parse_mounts(getattr(config, "mounts", None), Path(app.confdir))
    _report_undecided_gates(app, parsed)
    setattr(app, _CACHED_KEY, parsed)


def _report_undecided_gates(app: Sphinx, parsed: tuple[MountConfig, ...]) -> None:
    """Report every gate the reader at 450 did not decide.

    **Every route that gates has to be a route that reports.** The reader at
    450 reports the gates it stood down over, but it can only see the mounts
    that existed when it ran, and a surviving ``if`` is read as *gated off* by
    whatever produces a :class:`~sphinx_mounts.config.MountConfig`. Two routes
    reach the parser carrying a gate the reader never saw:

    * a ``config-inited`` handler at a priority **between 450 and 500** — a
      sibling extension, or a mono-repo ``conf.py`` computing its mounts —
      writing ``config["mounts"]`` after the reader has run;
    * a ``conf.py`` that constructs
      ``MountConfig(gated_by=…)`` directly. ``gated_by`` is documented as not a
      user key and ``_INTERNAL_MOUNT_FIELDS`` keeps it out of TOML, but the
      dataclass constructor is public enough to read.

    Both gate the bundle off — fail-closed is the only defensible reading of a
    condition nothing evaluated — and both used to do it in complete silence,
    which is the "where did my 400 pages go" hazard the ``mounts.mount_gated``
    record exists to prevent, reached through the one door the reader does not
    stand in front of.

    Decided gates are recognised by a **multiset of normalised condition
    strings**, never by position. An earlier version paired on
    ``(index, condition)`` and justified the resulting over-report as falling
    only on "a configuration that has already broken the index-keying
    :func:`_wiring_signature` documents". **That justification was measured
    false and is retracted.** A deterministic handler that merely *prepends* a
    computed mount produces a byte-identical ``mounts`` value on every build —
    exactly the condition the index-keying requires — and every one of those
    builds collected a spurious ``sphinx-build -W`` failure whose stated reason
    did not apply to the mount it named.

    The strings come from :func:`~sphinx_mounts.config.normalise_condition`,
    which is also what produces
    :attr:`~sphinx_mounts.config.MountConfig.gated_by`, so the two sides are
    the same string by construction rather than by agreement — which is what
    stopped a degenerate ``if`` being reported once by the reader as ``''`` and
    again here as ``"''"``. Matching decrements the count, so N mounts carrying
    one decided condition consume N entries and an ``N+1``-th is reported.

    What this cannot distinguish is a mount the reader never saw whose ``if``
    is *character-for-character* one the reader evaluated to FALSE for another
    mount. Its verdict is right anyway — that condition is false in this
    variant, so gating the bundle is the correct outcome — and what is lost is
    only the note that the reader did not personally see that entry. That is
    the whole of the residual, and it is quieter and rarer than a guaranteed
    spurious failure on a working project.
    """
    # A COPY: the decrementing below is this function's bookkeeping, not a
    # mutation of what the reader recorded. Draining the stored object made a
    # second pass over the same application report every correctly-decided gate
    # as undecided — latent today, since `config-inited` fires once, and a
    # spurious `-W` warning on every gated project the moment it stops being.
    decided: Counter[str] = Counter(getattr(app, _DECIDED_GATES_KEY, None) or {})
    undecided: list[int] = []
    for index, mount in enumerate(parsed):
        if mount.gated_by is None:
            continue
        if decided[mount.gated_by] > 0:
            decided[mount.gated_by] -= 1
            continue
        undecided.append(index)
        log_warning(
            logger,
            _unevaluable_gate_message(
                mount_gate_label(index, mount.gated_by),
                reason=(
                    "this extension's variant reader never saw it — the mount "
                    "reached the parser after that reader ran (a "
                    "`config-inited` handler at a priority between 450 and "
                    "500), or it was built as a `MountConfig` with `gated_by` "
                    "set directly"
                ),
                remedy=(
                    "Declare the mount before `config-inited` priority 450 — "
                    "in the TOML file this extension reads, or as a plain "
                    "mapping in `conf.py`'s `mounts` — and write the condition "
                    "as `if`, so the reader can evaluate it."
                ),
            ),
            "mount_gate_unevaluable",
        )
    setattr(app, _UNDECIDED_GATES_KEY, frozenset(undecided))


def _on_builder_inited(app: Sphinx) -> None:
    """Replace ``app.project`` with a mount-aware project.

    By the time ``builder-inited`` fires, ``app.project`` exists and the
    build environment has been bound to it. We swap both so that the
    subsequent ``env.find_files`` -> ``project.discover()`` call goes
    through our subclass.
    """
    parsed: tuple[MountConfig, ...] = getattr(app, _CACHED_KEY, ())
    if not parsed:
        return

    if not isinstance(app.project, _MountAwareProject):
        app.project = install_mount_aware_project(
            app.project, parsed, Path(app.confdir)
        )
        logger.info(
            "sphinx-mounts: installed mount-aware project with %d mount(s)",
            len(parsed),
        )
    app.project._follow_links = bool(app.config.mounts_follow_links)
    # Only the author's exclusions reach a mount — never `templates_path` or
    # the builder's asset paths, which `discover()` receives beside them.
    app.project._exclude_patterns = tuple(app.config.exclude_patterns)
    state: _VariantState | None = getattr(app, _VARIANT_STATE_KEY, None)
    app.project._variant_host_patterns = (
        ()
        if state is None
        else tuple(
            pattern for _, patterns in state.host_patterns for pattern in patterns
        )
    )

    if app.env is not None:
        app.env.project = app.project


def _on_doctree_read(app: Sphinx, doctree: nodes.document) -> None:
    """Extend (or create) toctrees in host docs to reference mount entries.

    For every mount whose ``attach_to`` equals the doc currently being
    read, locate the configured toctree (by ``toctree_index``, 0-based)
    and append the mount's entry docname(s) to it. Normally that is the
    single ``{mount_at}/{entry_doc}``; when ``attach_each`` is set on a
    file-list mount, *every* docname the mount produced is appended, in
    ``files`` order. If the host doc contains no toctree at all, a new
    one is added beneath the first section. If ``toctree_index`` exceeds
    the number of toctrees in the doc, a ``mounts.toctree_index`` warning
    is emitted and the mount is left unwired — the host doc is never
    modified against the author's layout.
    """
    parsed: tuple[MountConfig, ...] = getattr(app, _CACHED_KEY, ())
    if not parsed:
        return
    docname = app.env.docname
    targets = [(i, m) for i, m in enumerate(parsed) if m.attach_to == docname]
    if not targets:
        return

    project = getattr(app.env, "project", None)
    mount_docnames: dict[int, list[str]] = getattr(project, "_mount_entry_docnames", {})
    toctrees: list[addnodes.toctree] = list(doctree.findall(addnodes.toctree))

    for index, mount in targets:
        entries = _wired_entries(mount, index, mount_docnames)
        if not entries:
            continue
        target = _select_or_create_toctree(
            doctree, toctrees, docname, mount, index, entries[0], Path(app.confdir)
        )
        if target is None:
            # toctree_index was out of range — the mount is left unwired.
            # Its docs are marked as orphans (by _on_env_updated, from this
            # record) so the build emits exactly one warning
            # (mounts.toctree_index) instead of additionally reporting each of
            # them as not included in any toctree (toc.not_included) — the
            # induced error must leave the host project untouched.
            _unwired_entries(app.env).setdefault(docname, []).extend(entries)
            continue
        added: list[str] = []
        for entry in entries:
            if entry in target["includefiles"]:
                # Already referenced — the host author wrote it by hand, or
                # a freshly created toctree was seeded with the first entry.
                # Skip so attach_to stays idempotent.
                continue
            target["entries"].append((None, entry))
            target["includefiles"].append(entry)
            added.append(entry)
        logger.info(
            "sphinx-mounts: wired %r into toctree of %r",
            added or entries,
            docname,
        )


def _unwired_entries(env: Any) -> dict[str, list[str]]:
    """The env's record of entries each host doc left unwired, created on first use."""
    record: dict[str, list[str]] | None = getattr(env, _UNWIRED_ENTRIES_ATTR, None)
    if record is None:
        record = {}
        setattr(env, _UNWIRED_ENTRIES_ATTR, record)
    return record


def _on_env_purge_doc(_app: Sphinx, env: Any, docname: str) -> None:
    """Forget what a host doc left unwired; re-reading it records it afresh."""
    _unwired_entries(env).pop(docname, None)


def _on_env_merge_info(_app: Sphinx, env: Any, docnames: set[str], other: Any) -> None:
    """Carry a parallel reader's unwired-entry records into the main environment."""
    theirs: dict[str, list[str]] = getattr(other, _UNWIRED_ENTRIES_ATTR, {})
    ours = _unwired_entries(env)
    for docname in docnames:
        if docname in theirs:
            ours[docname] = theirs[docname]


def _on_env_updated(_app: Sphinx, env: Any) -> list[str]:
    """Mark every entry a host left unwired as an orphan, after all reading.

    Applied here rather than while the host is read because the mark is the
    ENTRY's metadata: an incremental build that re-reads only the entry doc clears
    it, and used to leave a ``toc.not_included`` warning against the bundle file
    beside the ``mounts.toctree_index`` the build is documented to emit alone. It
    also lands in the merged environment of a parallel read, whichever worker read
    the entry. Runs before Sphinx's consistency check, which is what reads it.
    """
    found: frozenset[str] = frozenset(getattr(env, "found_docs", ()))
    for entries in _unwired_entries(env).values():
        for entry in entries:
            if entry in found:
                env.metadata[entry]["orphan"] = True
    return []


def _mount_toctree_entries(
    mount: MountConfig, index: int, mount_docnames: dict[int, list[str]]
) -> list[str]:
    """Return the docname(s) ``mount`` should wire into the host toctree.

    Normally the single ``{mount_at}/{entry_doc}`` (or bare ``entry_doc``
    for a root mount). With ``attach_each`` set, every docname the mount
    produced, in discovery order.
    """
    if mount.attach_each:
        return list(mount_docnames.get(index, []))
    if mount.mount_at is None:
        return [mount.entry_doc]
    return [f"{mount.mount_at}/{mount.entry_doc}"]


def _wired_entries(
    mount: MountConfig, index: int, mount_docnames: dict[int, list[str]]
) -> list[str]:
    """Return the entries ``mount`` may actually wire into its host toctree.

    This is :func:`_mount_toctree_entries` gated on what the mount really
    produced during ``discover()``. A mount that was skipped entirely
    (missing bundle, docname conflict, strict ``mount_at`` violation) or
    whose ``entry_doc`` is not among its files must not inject a reference
    into the host toctree — a dangling entry would be an un-suppressible
    ``toc.not_readable`` / ``toc.circular`` warning, i.e. the mount would
    modify the host project despite the problem.

    The same value is what :func:`_wiring_signature` compares across
    builds, so the "would wire" decision is made in exactly one place.
    """
    produced = set(mount_docnames.get(index, []))
    entries = _mount_toctree_entries(mount, index, mount_docnames)
    return [entry for entry in entries if entry in produced]


def _wiring_signature(
    parsed: tuple[MountConfig, ...], mount_docnames: dict[int, list[str]]
) -> dict[int, tuple[str, tuple[str, ...]]]:
    """Summarise the toctree wiring the current mount state implies.

    Maps the config-list index of every ``attach_to``-carrying mount to the
    pair ``(attach_to docname, entries it would inject)``.

    Mounts without ``attach_to`` never touch a host toctree, so they are
    **omitted entirely**. That omission is the only place the distinction is
    made: :func:`_on_env_get_outdated` walks this mapping rather than the
    mount list, so a mount that is not here cannot cause a host doc to be
    re-read. Keeping it as a single filter is deliberate — a second,
    redundant check in the handler would be untestable by construction, since
    nothing could observe its removal.

    Carrying ``attach_to`` in the value rather than looking it up again also
    means a mount that is re-pointed at a *different* host doc registers as a
    change.

    **Coupling worth knowing:** the mapping is keyed on the mount's position
    in the ``mounts`` config list, so inserting or reordering mounts shifts
    every key. That is safe only because ``mounts`` is registered with
    ``rebuild="env"`` (see :func:`setup`), which makes Sphinx re-read every
    document on any change to the config value — including a reorder. The
    signature therefore only has to survive changes to a bundle's *file set*,
    which never shift indices. If ``mounts`` ever loses ``rebuild="env"``, or
    a future mount source stops flowing through a config value, index-keying
    would silently mis-converge; ``test_mounts_confval_rebuilds_the_env``
    pins the setting so that cannot happen quietly. For the same reason
    ``toctree_index`` is not part of the signature.
    """
    return {
        index: (mount.attach_to, tuple(_wired_entries(mount, index, mount_docnames)))
        for index, mount in enumerate(parsed)
        if mount.attach_to is not None
    }


def _on_env_get_outdated(
    app: Sphinx,
    env: Any,
    _added: set[str],
    _changed: set[str],
    _removed: set[str],
) -> list[str]:
    """Report the ``attach_to`` host docs whose mount wiring went stale.

    :func:`_on_doctree_read` can only inject toctree entries into documents
    Sphinx decided to re-read, and a host doc's own mtime never moves when a
    *bundle* gains or loses its entry doc (``rebuild="env"`` does not help
    either — it fires on a change to the ``mounts`` config *value*, not to
    the bundle's file set). Without this handler the wiring goes permanently
    stale in both directions: a bundle that disappears leaves a dead
    ``href`` in the shipped HTML plus a ``toc.not_readable`` warning on every
    subsequent build, and a bundle that appears is never wired in at all —
    rendered, but missing from the navigation. Only ``sphinx-build -E``
    cleared either state.

    So compare the wiring this build would produce against the signature the
    previous build persisted on the env, and report every changed mount's
    ``attach_to`` docname as outdated.

    Reporting the host doc outdated has a second, load-bearing effect on a
    build that only *lost* documents: Sphinx guards both the env pickling
    and ``check_consistency()`` behind ``if updated_docnames:``, so such a
    build used to persist nothing and recompute the same "1 removed" for
    ever. One re-read makes it persist its env and converge. That only works
    when the ``attach_to`` target actually exists — see the ``found_docs``
    filtering below — so a mounted docname referenced solely by a
    hand-written host toctree keeps Sphinx's own removal-only behaviour.

    A missing previous signature means a fresh environment, where every
    document is read regardless, so nothing is reported and nothing is
    logged: the signature is simply recorded for the next build to compare
    against. An environment written by an older version of this extension
    cannot reach this branch, because adding ``env_version`` to
    :func:`setup` already invalidates it.

    The ``added`` / ``changed`` / ``removed`` sets Sphinx passes are not
    consulted — the decision rests entirely on the mount wiring, which is
    derived from ``discover()`` and not from what Sphinx already considers
    outdated — so they are named with a leading underscore.
    """
    parsed: tuple[MountConfig, ...] = getattr(app, _CACHED_KEY, ())
    if not parsed:
        return []
    mount_docnames: dict[int, list[str]] = getattr(
        getattr(env, "project", None), "_mount_entry_docnames", {}
    )
    followed: dict[int, list[tuple[str, str]]] = getattr(
        getattr(env, "project", None), "_followed_links", {}
    )
    moved = _moved_root_docnames(env, parsed, mount_docnames, followed)
    current = _wiring_signature(parsed, mount_docnames)
    previous = getattr(env, _WIRING_SIGNATURE_ATTR, None)
    setattr(env, _WIRING_SIGNATURE_ATTR, current)
    outdated: list[str] = []
    if previous is not None and previous != current:
        # Walking the signature, not ``parsed``: a mount without ``attach_to``
        # is not in it and so cannot reach this loop at all.
        for index, entry in current.items():
            if previous.get(index) == entry:
                continue
            attach_to = entry[0]
            if attach_to not in outdated:
                outdated.append(attach_to)
    # Sphinx intersects the returned names with ``env.found_docs`` anyway
    # (``sphinx/builders/__init__.py``: ``changed.update(set(docs) &
    # self.env.found_docs)``), so returning a name it will drop is harmless —
    # but *claiming* to re-read it is not. A mount whose ``attach_to`` is a
    # typo would otherwise announce "re-reading ['nosuchdoc']" on every build
    # for ever, an action it cannot perform. The missing target itself is
    # reported once, by ``_on_check_consistency``.
    found: frozenset[str] = frozenset(getattr(env, "found_docs", ()))
    actionable = [docname for docname in outdated if docname in found]
    if actionable:
        logger.info(
            "sphinx-mounts: mount wiring changed — re-reading %r",
            actionable,
        )
    reread = [*actionable, *(docname for docname in moved if docname in found)]
    if app.config.root_doc in reread:
        _forget_cached_root_doctree(env)
    return reread


def _root_signature(
    parsed: tuple[MountConfig, ...],
    followed: dict[int, list[tuple[str, str]]] | None = None,
) -> dict[int, tuple[str, ...]]:
    """Every mount's RESOLVED paths, by index: its ``dir``, or each listed file.

    The recorded paths are lexical, so this is where a repointed symlink shows
    up; see :data:`_ROOT_SIGNATURE_ATTR`. Listed files are taken one by one
    rather than through their parents, because a listed file can itself be the
    link that moved.

    A directory mount whose walk FOLLOWED directory symlinks adds each one,
    with its resolved target, from ``followed`` (what ``discover()`` saw): a
    followed link that is repointed moves the documents behind it exactly as a
    repointed root does, and records nothing different. Nothing is added for a
    mount that followed nothing, so the signature of a project that does not
    follow links is what it was.
    """
    followed = followed or {}
    signature: dict[int, tuple[str, ...]] = {}
    for index, mount in enumerate(parsed):
        paths = (mount.dir,) if mount.dir is not None else (mount.files or ())
        signature[index] = tuple(str(path.resolve()) for path in paths) + tuple(
            f"{link} -> {target}" for link, target in followed.get(index, ())
        )
    return signature


def _moved_root_docnames(
    env: Any,
    parsed: tuple[MountConfig, ...],
    mount_docnames: dict[int, list[str]],
    followed: dict[int, list[tuple[str, str]]] | None = None,
) -> list[str]:
    """The docnames of every mount whose resolved roots moved since last build.

    Records the current signature on the environment either way. No previous
    signature means a fresh environment (or one written before the signature
    existed, which ``env_version`` already invalidates), where every document is
    read regardless.
    """
    current = _root_signature(parsed, followed)
    previous = getattr(env, _ROOT_SIGNATURE_ATTR, None)
    setattr(env, _ROOT_SIGNATURE_ATTR, current)
    if previous is None or previous == current:
        return []
    moved: list[str] = []
    for index, roots in current.items():
        if previous.get(index) != roots:
            moved.extend(mount_docnames.get(index, []))
    if moved:
        logger.info(
            "sphinx-mounts: a mount's resolved root moved — re-reading its %d "
            "document(s)",
            len(moved),
        )
    return moved


def _forget_cached_root_doctree(env: Any) -> None:
    """Drop the root document's cached doctree, so the re-read one is used.

    The global toctree a sidebar renders (``globaltoc.html``, alabaster 0.7's
    ``navigation.html``, most third-party themes) is resolved from
    ``env.master_doctree``: a ``functools.cached_property`` in
    ``sphinx/environment/__init__.py`` (7.4 through 9.x) that nothing in Sphinx
    invalidates. So when the wiring re-reads the root document, a second build of
    the SAME application still drew its navigation from the doctree of the first
    build — an unwired entry stayed in the sidebar and warned ``toctree contains
    reference to non-existing document`` once per page, and a newly wired one was
    missing (sphinx-needs#1856). A ``sphinx-build`` run builds once, so only a
    reused application (a test harness, an editor or server driving Sphinx in
    process) ever saw it. Removing the cached value makes the next access read the
    doctree written by this build; it is harmless when nothing is cached.
    """
    vars(env).pop("master_doctree", None)


def _select_or_create_toctree(
    doctree: nodes.document,
    toctrees: list[addnodes.toctree],
    docname: str,
    mount: MountConfig,
    index: int,
    seed_entry: str,
    confdir: Path | None = None,
) -> addnodes.toctree | None:
    """Return the toctree in ``doctree`` that ``mount`` should extend.

    If the doc has no toctree yet, build one (seeded with ``seed_entry``),
    attach it at the end of the first section, and register it in
    ``toctrees`` so later mounts targeting the same doc reuse it. Otherwise
    return the toctree selected by ``mount.toctree_index``. When the index
    is out of range, emit a ``mounts.toctree_index`` warning and return
    ``None`` — the mount is left unwired instead of failing the build.

    :param index: The mount's position in the ``mounts`` config list,
        used in the warning's :func:`mount_label`.
    """
    if not toctrees:
        node = _build_toctree_node(docname, seed_entry)
        _attach_to_first_section(doctree, node)
        toctrees.append(node)
        return node
    if mount.toctree_index >= len(toctrees):
        msg = (
            f"sphinx-mounts: {mount_label(mount, index, confdir)} requested "
            f"toctree_index={mount.toctree_index} in host doc "
            f"{docname!r}, but only {len(toctrees)} toctree(s) exist — "
            f"the mount is not wired into any toctree."
        )
        log_warning(logger, msg, "toctree_index", location=docname)
        return None
    return toctrees[mount.toctree_index]


def _on_check_consistency(app: Sphinx, env: Any) -> None:
    """Warn when ``attach_to`` targets a docname that does not exist.

    A mount gated off by its own ``if`` is skipped: it wires nothing into any
    toctree in this variant, so its ``attach_to`` names a host doc that nothing
    was going to be attached to. Reporting it would be a warning about work
    that was never attempted, and ``-W`` would fail a correctly gated build
    over it. The same typo is still reported in every variant where the mount
    is live.
    """
    parsed: tuple[MountConfig, ...] = getattr(app, _CACHED_KEY, ())
    if not parsed:
        return
    found = set(env.found_docs)
    for index, mount in enumerate(parsed):
        if mount.attach_to is None or mount.gated_by is not None:
            continue
        if mount.attach_to not in found:
            msg = (
                f"sphinx-mounts: {mount_label(mount, index, Path(app.confdir))} "
                f"has attach_to={mount.attach_to!r}, but that docname does "
                f"not exist in the project — nothing was extended."
            )
            log_warning(logger, msg, "attach_to_missing")


def _on_check_path_confinement(app: Sphinx, env: Any) -> None:
    """Fail (or warn) when a mounted doc references a file outside its
    bundle root.

    Every file a doc references — via Sphinx ``relfn2path`` directives
    (literalinclude, image, graphviz, uml, mermaid, …) or docutils-native
    ones (include, ``raw :file:``, ``csv-table :file:``) — is recorded in
    ``env.dependencies[docname]``. Resolving each dependency and requiring
    it to live under the mount's bundle root catches escaping references
    uniformly, regardless of directive. An escape would otherwise drag an
    outside file into the host build (and, for asset directives, copy it
    into the host's ``_images``/``_downloads`` output, risking collisions
    with host files). ``path_check`` selects the reaction per mount.

    A dependency outside every root is still the bundle's own when it is the
    resolved target of a file under a root: a staged bundle's files are
    symlinks into another tree (see :class:`~sphinx_mounts.mounter.BundleTargets`).
    """
    doc_roots: dict[str, DocRoot] = getattr(
        getattr(env, "project", None), "_doc_roots", {}
    )
    if not doc_roots:
        return
    srcdir = Path(env.srcdir)
    targets = BundleTargets()
    allowed: dict[tuple[Path, ...], frozenset[str]] = {}
    folders: dict[tuple[Path, ...], tuple[Path, ...]] = {}
    for docname, doc_root in doc_roots.items():
        if doc_root.path_check == "off":
            continue
        for dep in env.dependencies.get(docname, ()):
            abs_dep = (srcdir / dep).resolve()
            if _is_within_any(doc_root.roots, abs_dep):
                continue
            # A file the mount names in `path_check_allow` (sphinx-needs#1858).
            keys = allowed.get(doc_root.allowed)
            if keys is None:
                keys = allowed[doc_root.allowed] = allowed_keys(doc_root.allowed)
            if is_allowed(keys, abs_dep):
                continue
            # A file below a folder the mount names in `path_check_allow`, written
            # with a trailing separator (sphinx-needs#2700).
            below = folders.get(doc_root.allowed_folders)
            if below is None:
                below = folders[doc_root.allowed_folders] = allowed_folders(
                    doc_root.allowed_folders
                )
            if _is_within_any(below, abs_dep):
                continue
            # The bundle's own file, staged as a symlink into another tree
            # (sphinx-needs#1852), or one of an allowed folder's own staged files
            # (sphinx-needs#2700). Only reached for a dependency outside every
            # root and every allowed folder, so a bundle with none never walks.
            if targets.contains(doc_root, abs_dep) or targets.in_allowed_folder(
                below, abs_dep
            ):
                continue
            msg = _path_escape_message(
                docname,
                srcdir / dep,
                abs_dep,
                doc_root.roots,
                doc_root.label,
                Path(app.confdir),
            )
            if doc_root.path_check == "error":
                # Log the actionable line FIRST. On Sphinx >= 8.2 every
                # ``SphinxError`` is rendered by
                # ``sphinx/_cli/util/errors.py:handle_exception``, which
                # unconditionally prints Versions / Last Messages / Loaded
                # Extensions / Traceback blocks and an invitation to open an
                # issue against Sphinx. Without this line the one sentence the
                # bundle author needs is buried inside a crash report about
                # someone else's project.
                logger.error(msg)
                # ``modname`` is what makes the header read "Extension error
                # (sphinx_mounts)" rather than a bare "Extension error", so the
                # report at least names the extension that objected. Matches
                # what ``TomlConfigError`` / ``MountConfigError`` pass.
                raise ExtensionError(msg, modname="sphinx_mounts")
            log_warning(logger, msg, "path_escape", location=docname)


def _path_escape_message(
    docname: str,
    dep: Path,
    abs_dep: Path,
    roots: tuple[Path, ...],
    label: str,
    confdir: Path | None = None,
) -> str:
    """Compose the ``path_check`` message for one escaping dependency.

    Both the recorded dependency and its resolved form are printed. They can
    differ in two ways that change what the author has to fix, and printing
    only the resolved path made the advice misleading in each:

    * Sphinx records the dependency as ``srcdir / rel_fn`` with the ``..``
      segments still in it, so the resolved path alone hides which directive
      argument produced it.
    * A directory symlink inside the bundle that points outside it is an
      escape even though the path written in the directive is plainly
      bundle-relative. Telling that author to avoid a leading ``/`` or ``..``
      describes something they never wrote. (A FILE symlink is not an escape:
      its target is one of the bundle's own files, which is what a staged
      bundle is made of.)

    ``label`` names the *mount* whose ``path_check`` fired. "The bundle root"
    on its own is ambiguous in a project with several mounts, and it is the
    mount's config block that has to change.

    A file-list mount has one root per listed file's directory, so every one
    of them is printed: the author needs to see the whole set they could move
    the file into, not just one arbitrary member of it.

    Every path is rendered relative to ``confdir``
    (:func:`~sphinx_mounts.config.render_path`). ``dep`` is the recorded
    dependency joined to ``srcdir`` — not normalised, so a ``..`` it climbs
    with still shows in the rendered form — and where it renders the same as
    the resolved path it is printed once.
    """
    if len(roots) == 1:
        where = f"which is not under {render_path(roots[0], confdir)}"
    else:
        listed = ", ".join(render_path(root, confdir) for root in roots)
        where = f"which is not under any of this mount's roots ({listed})"
    recorded = render_path(dep, confdir)
    resolved = render_path(abs_dep, confdir)
    what = (
        f"the recorded dependency {recorded}"
        if recorded == resolved
        else f"the recorded dependency {recorded} resolves to {resolved}"
    )
    return (
        f"sphinx-mounts: mounted doc {docname!r} references a file outside its "
        f"bundle root, which belongs to {label}: {what}, {where}. Mounted "
        f"bundles must be self-contained — use a path relative to the bundle "
        f"root (no leading '/', and no '..' climbing above the bundle). A "
        f"file reached through a directory symlink pointing out of the bundle "
        f"counts as an escape too, even when the path written in the directive "
        f"is plainly bundle-relative. To allow this file, list it in the mount's "
        f"path_check_allow, or list its folder with a trailing '/' to allow "
        f"every file below it; "
        f'set path_check = "warn" or "off" on the mount to relax the whole check.'
    )


def _on_html_page_context(
    app: Sphinx,
    pagename: str,
    _templatename: str,
    context: dict[str, Any],
    _doctree: Any,
) -> None:
    """Give a mounted page the source suffix and source name a host page has.

    ``StandaloneHTMLBuilder.get_doc_context`` computes ``page_source_suffix`` as
    ``doc2path(docname, base=False)[len(docname):]``. For a mounted page that
    path is the absolute one the file is read from, so the slice returned the
    tail of the build machine's path, and ``sourcename`` — built from it — put
    the "show source" copy in a junk directory chain under ``_sources/``. A
    theme that builds an edit URL from ``pagename + page_source_suffix`` (the
    pydata theme's edit button) produced garbage. Both values are recomputed
    here exactly as Sphinx computes them for a host page, from the LOGICAL name
    ``docname + suffix`` (:func:`~sphinx_mounts.mounter.logical_source_name`),
    honouring ``html_copy_source`` and ``html_sourcelink_suffix``.

    Connected at priority **100**: themes that read the suffix eagerly do it in
    their own handler at the default 500 (pydata, sphinx-book-theme), so this
    has to run first; a template-time reader sees the value either way. The
    builders copy ``_sources/`` from ``context["sourcename"]`` AFTER the event,
    the serialising ones (``json``, ``pickle``) included. Only pages whose
    context carries ``page_source_suffix`` — document pages — are touched.
    """
    if "page_source_suffix" not in context:
        return
    name = logical_source_name(app.env.project, pagename)
    if name is None:
        return
    suffix = name[len(pagename) :]
    context["page_source_suffix"] = suffix
    if getattr(app.config, "html_copy_source", True):
        link_suffix = getattr(app.config, "html_sourcelink_suffix", ".txt")
        context["sourcename"] = name if suffix == link_suffix else name + link_suffix
    else:
        context["sourcename"] = ""


def _on_html_collect_pages(app: Sphinx) -> list[tuple[str, dict[str, Any], str]]:
    """Name mounted pages logically in the search index, before it is dumped.

    ``html-collect-pages`` is emitted from the builder's ``finish`` — a serial
    task list that dumps the search index after it — in the main process, after
    every page was indexed. Contributes no page.
    """
    use_logical_search_filenames(app.builder, app.env.project)
    return []


def _build_toctree_node(parent: str, entry: str) -> addnodes.toctree:
    """Construct a fresh ``toctree`` node with sane defaults."""
    node = addnodes.toctree()
    node["parent"] = parent
    node["entries"] = [(None, entry)]
    node["includefiles"] = [entry]
    node["maxdepth"] = -1
    node["caption"] = None
    node["glob"] = False
    node["hidden"] = False
    node["includehidden"] = False
    node["numbered"] = 0
    node["titlesonly"] = False
    return node


def _attach_to_first_section(
    doctree: nodes.document, toctree_node: addnodes.toctree
) -> None:
    """Append ``toctree_node`` at the **end** of the first top-level section.

    Position matters: the host author owns the document's content and
    ordering. Any prose, directives, or subsections they wrote come
    first; the auto-injected mount entry is placed strictly below them
    so the host doc remains self-contained and the injected references
    are always at the bottom.

    The append happens after *all* existing children of the section,
    including nested subsections. Falls back to appending directly to
    the document if it has no top-level section (e.g. a doc with only a
    paragraph at the document root).
    """
    for child in doctree.children:
        if isinstance(child, nodes.section):
            # ``Element.append`` is ``self.children.append`` — i.e. end
            # of the list, so the toctree ends up after every existing
            # child of the section.
            child.append(toctree_node)
            return
    doctree.append(toctree_node)


# ---------------------------------------------------------------------------
# `[[source.variant_sources]]` — the reader, the fold, and the attribution
# ---------------------------------------------------------------------------


def _named_toml_file(app: Sphinx, setting: str) -> Path:
    """The file ``sources_from_toml`` names, relative to ``confdir``, NOT resolved.

    ``extend`` is followed from the file as named, a symlink kept where it is, as
    ubCode follows it (ub-project's reading contract, section 11.1); the file's
    own relative paths are still anchored at the directory of the file it resolves
    to, as they always were (the readers' ``named_directory``).
    """
    return Path(app.confdir) / setting


def _resolve_toml_setting(app: Sphinx, config: Config) -> str | None:
    """Decide which TOML file this extension reads, honouring both confvals.

    ``sources_from_toml`` is the current name. ``mounts_from_toml`` is
    deprecated-but-honoured, following the same warn-while-honouring pattern
    the ``[[mounts]]`` -> ``[[source.mounts]]`` migration used
    (``mapping-contract.md`` §1 rule 1a): a reader that honoured only the new
    name would describe a different project from one that honoured only the
    old, and warning while still reading the old spelling is what keeps them
    agreeing during the migration.

    The rename exists because the old name became a lie the moment this file
    stopped being only about mounts — and because a project with **no mounts**
    can now install sphinx-mounts purely for variant narrowing, which should
    not require setting a confval called *mounts*``_from_toml``.

    Setting both to different values is a hard error rather than a precedence
    puzzle. Setting either to ``None`` disables **everything** this extension
    reads from TOML — mounts and variant rules alike, so the coupling is named
    rather than discovered.

    "Set" means WRITTEN by the author, in ``conf.py`` or with ``-D`` — see
    :func:`_is_written`. A value another extension set (an integration that
    computes its own mounts and switches the TOML off, :func:`_is_programmatic`)
    WINS, since ``config-inited`` runs after ``conf.py`` and ``-D``: over the
    other key as over the same key it overwrote, the canonical key when it set
    both. It never fires the deprecation warning and is never one side of the
    hard error; an INFO line names what it overruled. Inferring it from the value ALONE produced three wrong
    answers, the worst of which read the wrong file: with
    ``sources_from_toml = "ubproject.toml"`` (the current spelling, named
    explicitly) beside ``mounts_from_toml = "other.toml"``, the deprecated key
    silently won, because writing the default value is indistinguishable from
    not writing the key. That is reachable during exactly the migration this
    pair exists for — someone adds the new key and forgets to delete the old
    line. The other two were missing warnings: both keys set to the same
    non-default value, and the old key set to the default.

    The decision is cached on the application, so the deprecation warning fires
    once per build rather than once per reader.
    """
    # Boxed in a 1-tuple so that "computed, and the answer was None" is
    # distinguishable from "not computed yet" without a sentinel type.
    cached: tuple[str | None] | None = getattr(app, _TOML_SETTING_KEY, None)
    if cached is not None:
        return cached[0]
    new_value = getattr(config, "sources_from_toml", DEFAULT_TOML_FILENAME)
    old_value = getattr(config, "mounts_from_toml", DEFAULT_TOML_FILENAME)
    new_written = _is_written(config, "sources_from_toml")
    old_written = _is_written(config, "mounts_from_toml")
    new_set = _is_programmatic(config, "sources_from_toml")
    old_set = _is_programmatic(config, "mounts_from_toml")
    if new_set or old_set:
        # Another extension wrote a key at config-inited, which always runs
        # after conf.py and -D: the later write wins, as it does for the same
        # key, whichever spelling it used — the canonical one when it set both.
        # Never a warning (an integration's users build with -W and can act on
        # neither) and never "Keep exactly one": an INFO line names what it
        # overruled, so the swap is diagnosable.
        if new_set:
            setting = new_value
            other = ("mounts_from_toml", old_value, old_set or old_written)
        else:
            setting = old_value
            other = ("sources_from_toml", new_value, new_written)
        name, value, competing = other
        winner = "sources_from_toml" if new_set else "mounts_from_toml"
        if competing and value != setting:
            logger.info(
                "sphinx-mounts: `%s` = %r, set by another extension at "
                "config-inited (after conf.py and -D), decides the TOML file "
                "read; it overrules `%s` = %r.",
                winner,
                setting,
                name,
                value,
            )
        else:
            logger.debug(
                "[sphinx-mounts] `%s` = %r was set by another extension; honoured",
                winner,
                setting,
            )
    elif new_written and old_written and new_value != old_value:
        msg = (
            f"sphinx-mounts: `sources_from_toml` is set to {new_value!r} and "
            f"the deprecated `mounts_from_toml` to {old_value!r}. Keep exactly "
            f"one — picking a winner would make the file this extension reads "
            f"depend on a precedence rule nobody reading conf.py can see. "
            f"`sources_from_toml` is the current spelling."
        )
        raise TomlConfigError(msg)
    else:
        setting = old_value if old_written and not new_written else new_value
    if old_written:
        # Fires whenever the old key is WRITTEN, including when it is written
        # beside the new one or set to the default value — those are the two
        # states the migration actually passes through, and they are exactly
        # where the nudge to delete the line is worth having.
        msg = (
            "sphinx-mounts: `mounts_from_toml` is deprecated; rename it to "
            "`sources_from_toml`. Nothing else changes — the same file is "
            "read, for the same keys. The name was renamed because this "
            "extension now also reads `[[source.variant_sources]]` out of it, "
            "and a project with no mounts at all can use that. Note that "
            "setting it to None disables everything read from the TOML file, "
            "variant rules included. Suppress with suppress_warnings = "
            '["mounts.deprecated_confval"] if you cannot migrate yet.'
        )
        log_warning(logger, msg, "deprecated_confval")
    setattr(app, _TOML_SETTING_KEY, (setting,))
    return setting


def _is_programmatic(config: Config, name: str) -> bool:
    """Whether another extension set ``name`` after ``conf.py`` and ``-D``.

    Seen as a value that differs from what the author wrote — the ``-D``
    string, else the ``conf.py`` value — or, where the author wrote nothing,
    from the default. A ``config-inited`` write of the value already there is
    indistinguishable from no write, and changes nothing either way.
    """
    value = getattr(config, name, DEFAULT_TOML_FILENAME)
    overrides = getattr(config, "overrides", None) or {}
    raw = getattr(config, "_raw_config", None) or {}
    if name in overrides:
        written = overrides[name]
        # `-D` hands a string; Sphinx may have converted it.
        return value != written and str(value) != str(written)
    if name in raw:
        return value != raw[name]
    return value != DEFAULT_TOML_FILENAME


def _is_written(config: Config, name: str) -> bool:
    """Whether the AUTHOR wrote ``name`` — in ``conf.py`` or with ``-D``.

    Sphinx carries both: ``config._raw_config`` is the namespace ``conf.py``
    produced, and ``config.overrides`` is what ``-D`` supplied. Their union is
    the only thing that separates "the author named the default" from "the
    author said nothing" — a distinction the value cannot express and which
    decides which file is read.

    A value another extension set in a ``config-inited`` handler before the
    TOML loader (priority 400) is not in either, and is deliberately not
    "written" (:func:`_is_programmatic` finds it): :func:`_resolve_toml_setting`
    lets it win and never warns about it.

    Both attributes exist across the supported range (verified on 7.4.7 and
    9.1.0). If a future Sphinx drops either, a key written there reads as an
    extension's value, which still picks the file and never crashes.
    """
    raw = getattr(config, "_raw_config", None)
    overrides = getattr(config, "overrides", None)
    return name in (raw or {}) or name in (overrides or {})


@dataclass(frozen=True, slots=True)
class _NarrowedMount:
    """A mount whose file set a variant rule narrowed, and how.

    Kept so ``builder-inited`` can walk the mount **as it would have been**
    and diff, which is the only way to learn which docnames a rule removed: an
    excluded file is pruned at the walk, so nothing downstream can tell it from
    a file that was never written. That is the property the feature wants, and
    also why the attribution has to be computed rather than inferred.

    *Narrowed*, never *gated*: a rule takes files out of a mount that is still
    in the build, while a mount ``if`` (:class:`_MountGate`) takes the whole
    bundle out. The two live side by side in this module and their attribution
    paths have nothing in common, so they do not share a word.
    """

    index: int
    mount_at: str | None
    dir: Path | None
    include: tuple[str, ...]
    gitignore: bool
    excludes_before: tuple[str, ...]
    excludes_after: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _MountGate:
    """One mount entry's ``if`` condition, as authored.

    Whole-bundle gating: the condition decides whether the mount contributes
    anything at all, so there is nothing per-file to record here and no glob to
    anchor — which is why a project may gate mounts in a layout where
    :func:`_guard_layout` would refuse a rule.
    """

    index: int
    #: The value exactly as written. Typed ``Any`` because a TOML file may
    #: carry anything here, and a non-string is one of the offenders the
    #: shared validator refuses the whole configuration over.
    condition: Any

    @property
    def label(self) -> str:
        """Human-readable identifier used in every message about this gate."""
        return mount_gate_label(self.index, self.condition)


@dataclass(frozen=True, slots=True)
class _VariantState:
    """What the config-time reader decided, for the build-time half to use."""

    #: ``(rule label, translated exclude_patterns)`` for every FALSE rule.
    host_patterns: tuple[tuple[str, tuple[str, ...]], ...]
    #: ``config.exclude_patterns`` as it was *before* the fold.
    base_exclude_patterns: tuple[str, ...]
    #: Every mount a rule narrowed.
    narrowed_mounts: tuple[_NarrowedMount, ...]
    #: ``(rule label, authored globs)`` for every FALSE rule, for attributing a
    #: removed mounted file back to the pattern the author can edit.
    false_rules: tuple[tuple[str, tuple[str, ...]], ...]

    # The mount gates are deliberately NOT carried here. Their indices would be
    # the reader's view of ``config.mounts``, and anything writing that value
    # between priorities 450 and 500 makes those indices disagree with the ones
    # ``discover()`` keys its dictionaries by. Both consumers read the PARSED
    # tuple instead, so the two sides cannot drift — see
    # :func:`_gated_mounts`. A boolean "did anything gate" stood here for one
    # round and was never read: this reader returns before building the state
    # at all when nothing gates and nothing excludes.


def _on_load_variants(app: Sphinx, config: Config) -> None:
    """Read the two variant-gating keys and fold their verdict into config VALUES.

    Runs at ``config-inited`` priority **450**, the only slot that satisfies
    all three constraints, every one of them measured:

    * **> 11** — sphinx-needs loads its TOML at priority 10 and (from the
      release after 8.3.1) resolves the variant map at 11, so the merged map is
      available, or provably absent and the fallback runs;
    * **> 400** — :func:`_on_load_toml` has put the raw mount tables into
      ``config.mounts``, so there is something to fold into;
    * **< 500** — :func:`_on_config_inited` has not yet parsed them into
      :class:`~sphinx_mounts.config.MountConfig` s, so the fold is invisible to
      everything downstream.

    **Two keys, one fold.** ``[[source.variant_sources]]`` narrows the file set
    by glob; ``if`` on a ``[[source.mounts]]`` entry gates a whole bundle. They
    share a grammar, a validator and an interpreter, and they are decided
    together here so that one hard error can list the offenders from both — two
    error paths for one grammar could disagree.

    **The verdict is folded into config VALUES, not applied later.** Host-arm
    patterns are appended to ``config.exclude_patterns``; mount-arm patterns are
    appended to each raw mount table's ``exclude`` (or filter its ``files``); a
    mount whose own ``if`` is false keeps that key as its gate marker while
    every mount whose ``if`` holds has it stripped; and ``config["mounts"]`` is
    reassigned so the value really changes. Both confvals are ``rebuild="env"``,
    so a gating flip is a config change Sphinx already knows how to converge —
    it re-reads every document, in both directions, on the build where the flip
    happened. A reader that gated without touching a config value leaves both
    values byte-identical across a flip and needs an invalidation story of its
    own.

    **The strip is not cosmetic.** ``MountConfig.from_dict`` reports every key
    it does not model as ``mounts.unknown_key``, which is a *warning*, so
    leaving ``if`` on a mount whose condition holds would fail
    ``sphinx-build -W`` on a correctly gated project. ``if`` cannot become a
    dataclass field either — it is a Python keyword.

    Order matters and is the same order ubCode uses:

    1. the glob-dialect refusals and the layout guard, which are
       variant-**independent** — a pattern this key cannot interpret, or a
       layout no pattern can be anchored in, is unusable in every variant.
       Both are about rule GLOBS, so both are scoped to a project that declares
       rules: a mount ``if`` anchors nothing and a project that only gates
       mounts is legal wherever its ``ubproject.toml`` sits;
    2. the variant map;
    3. condition validation (hard) and evaluation (warn-and-gate-off), for both
       keys at once;
    4. the root-document guard, which is variant-**dependent** — a rule
       matching the root document is perfectly legal while its condition holds;
    5. the folds.
    """
    setattr(app, _VARIANT_STATE_KEY, None)
    setattr(app, _DECIDED_GATES_KEY, Counter())
    # Read BEFORE the stand-down paths below, so that a mount `if` this reader
    # cannot evaluate is decided rather than left on the table for the parser
    # at 500 to fail closed over in silence.
    gates = _mount_conditions(config)
    setting = _resolve_toml_setting(app, config)
    spec = None
    toml_path = None
    if setting:
        toml_path = _named_toml_file(app, setting)
        spec = load_variant_sources_from_toml(toml_path)
    if spec is None:
        # The mounts came from `conf.py` on both of these: a TOML-declared
        # mount cannot be in `config.mounts` without the file the loader at 400
        # read it from, and that loader stands down for the same two reasons.
        if not setting:
            reason = (
                "`sources_from_toml` is set to None, so nothing at all is read "
                "from TOML"
            )
            remedy = (
                "Stop setting `sources_from_toml` to None, or remove the `if` "
                "from the mount."
            )
        else:
            shown = render_path(_named_toml_file(app, setting), Path(app.confdir))
            reason = f"the TOML file this extension reads ({shown}) does not exist"
            remedy = (
                "Create that file (or point `sources_from_toml` at the one you "
                "meant), or remove the `if` from the mount."
            )
        _mark_gates_decided(app, gates)
        _report_unevaluable_gates(gates, reason, remedy)
        return

    rules = _usable_rules(spec)
    if not rules and not gates:
        return
    if rules:
        _refuse_glob_dialects(rules, spec.rules_path)
        _guard_layout(app, config, spec, rules)

    variant_data = _resolve_variant_map(app, config, spec, gates)
    if variant_data is None:
        # DEFENSIVE. `_resolve_variant_map` returns None only when
        # sphinx-needs is PRESENT and resolving ITS confvals raises — and
        # sphinx-needs resolves the same values (from 9.0.0 with the same
        # `ub_project` functions, before that with a deliberate mirror), so the
        # identical failure is normally raised first, at its own priority 10 or
        # 11, and the build never gets here. Not always: sphinx-needs 8.3.1
        # resolves late and copies a TOML `variant_data_file` into the confval
        # unvalidated, so a value that is not a path at all reaches this
        # reader — and is refused by `_anchor_data_file`, never stood down on,
        # because standing down skips every rule. It is kept because that
        # agreement is a property of two projects on independent release
        # cadences, not an invariant this one can enforce, and because what it
        # guards is a gating key: the arm that stops existing is the arm that
        # publishes.
        #
        # The mount gates still have to be decided — a gating key left
        # undecided is a gating key that publishes. Handing `gates` to the fold
        # is what keeps each marker on its table; passing `()` here would
        # publish every gated bundle.
        _mark_gates_decided(app, gates)
        _report_unevaluable_gates(
            gates,
            "the variant data could not be read, which sphinx-needs reports itself",
            "Fix the variant data sphinx-needs is reporting on. The mount is "
            "already declared in the file this extension reads, so nothing "
            "about the mount has to change.",
        )
        _fold_into_mounts(app, config, (), gates)
        return

    excluding, gated = _false_for_this_variant(rules, gates, variant_data)
    # AFTER the verdict, and only the gated-off ones: a mount whose condition
    # held has its `if` stripped, so it carries no `gated_by` for the parser to
    # match and recording it would leave a spare entry in the multiset.
    _mark_gates_decided(app, gated)

    host_patterns = tuple(
        (rule.label, tuple(_translated_host_patterns(rule))) for rule in excluding
    )
    _guard_root_doc(app, config, host_patterns)

    base_exclude = tuple(config.exclude_patterns)
    appended = [pattern for _, patterns in host_patterns for pattern in patterns]
    config.exclude_patterns = [*config.exclude_patterns, *appended]
    narrowed = _fold_into_mounts(app, config, excluding, gated)

    if not excluding and not gated:
        logger.info(
            "sphinx-mounts: every variant condition holds for this variant; "
            "the document set is unchanged."
        )
        return

    setattr(
        app,
        _VARIANT_STATE_KEY,
        _VariantState(
            host_patterns=host_patterns,
            base_exclude_patterns=base_exclude,
            narrowed_mounts=narrowed,
            false_rules=tuple((rule.label, rule.files) for rule in excluding),
        ),
    )
    logger.info(
        "sphinx-mounts: %d of %d `variant_sources` rule(s) exclude for this "
        "variant; %d exclude_patterns entr(ies) added, %d mount(s) narrowed, "
        "%d of %d mount(s) gated off.",
        len(excluding),
        len(rules),
        len(appended),
        len(narrowed),
        len(gated),
        len(gates),
    )


def _mount_conditions(config: Config) -> tuple[_MountGate, ...]:
    """Every mount entry that declares an ``if``, in config-list order.

    Reads the RAW tables, before :func:`_on_config_inited` parses them at 500,
    which is the only point where the key is still visible under its authored
    name.

    A ``conf.py``-declared :class:`~sphinx_mounts.config.MountConfig` *instance*
    is skipped rather than searched, because it cannot carry a condition: ``if``
    is a Python keyword, so no dataclass field can be named for it. A ``conf.py``
    mount written as a plain mapping is read here like any other — TOML is the
    primary config target, but the limitation is the dataclass's, not the route's.
    """
    gates: list[_MountGate] = []
    for index, entry in enumerate(getattr(config, "mounts", None) or ()):
        if isinstance(entry, Mapping) and MOUNT_CONDITION_KEY in entry:
            gates.append(_MountGate(index=index, condition=entry[MOUNT_CONDITION_KEY]))
    return tuple(gates)


def _mark_gates_decided(app: Sphinx, gated: tuple[_MountGate, ...]) -> None:
    """Record the gates this reader decided to gate OFF, for the parser at 500.

    Only the gated-off ones, and the asymmetry is load-bearing. A mount whose
    condition HELD has its ``if`` stripped from the table, so it reaches the
    parser with no ``gated_by`` at all and matches nothing — recording it would
    leave a spare entry in the multiset for a mount the reader never saw to
    consume, which is the one way an unevaluated gate could still pass silently.

    Keyed by :func:`~sphinx_mounts.config.normalise_condition`, the same
    function that produces the ``gated_by`` the parser compares against, so the
    two sides cannot spell one value two different ways.
    """
    setattr(
        app,
        _DECIDED_GATES_KEY,
        Counter(normalise_condition(gate.condition) for gate in gated),
    )


def _unevaluable_gate_message(label: str, *, reason: str, remedy: str) -> str:
    """Compose the message for one gate nothing could evaluate.

    No literal ``[mounts.mount_gate_unevaluable]`` in the text: this goes
    through :func:`~sphinx_mounts.logging.log_warning`, which already appends
    the subtype on Sphinx < 8 and lets Sphinx print the type from 8 on. The
    five messages in this module that DO carry a literal code are all
    ``raise``d, where Sphinx adds nothing.
    """
    return (
        f"sphinx-mounts: {label} declares a condition, but {reason}, so it "
        f"could not be evaluated. The whole mount is gated OFF — the safe "
        f"direction for a key whose purpose is keeping content out of the "
        f"build. {remedy}"
    )


def _report_unevaluable_gates(
    gates: tuple[_MountGate, ...], reason: str, remedy: str
) -> None:
    """Report every mount ``if`` this reader could not evaluate.

    Reachable on the three paths where the reader stands down with mounts still
    configured: ``sources_from_toml`` is ``None`` so nothing is read from TOML
    at all, the TOML file it reads does not exist, or the variant map itself is
    unreadable and sphinx-needs owns that failure. On the first two the mounts
    came from ``conf.py`` — a TOML-declared mount cannot be in ``config.mounts``
    without the file the loader at 400 read it from.

    The mount is gated **off** on all three; that is
    :attr:`~sphinx_mounts.config.MountConfig.gated_by`'s fail-closed reading of
    a surviving ``if``, and it is the only defensible one for a key whose
    purpose is keeping content out. What this adds is the sentence saying so,
    because the alternative is a bundle that silently disappears.

    A warning rather than a hard error, matching what an unevaluable *rule*
    condition does: reported, and what it gates is excluded. ``-W`` escalates
    it, which is right — this is a misconfiguration, not a variant.

    :param reason: Why the condition could not be evaluated, as a clause.
    :param remedy: What to do about it, as a sentence. It is a parameter for
        the same reason ``reason`` is, and a sharper one: the three paths share
        no remedy at all. "Declare the mount in the TOML file this extension
        reads" changes nothing when TOML reading is switched off, names a file
        that does not exist on the second path, and describes something already
        true on the third.
    """
    for gate in gates:
        log_warning(
            logger,
            _unevaluable_gate_message(gate.label, reason=reason, remedy=remedy),
            "mount_gate_unevaluable",
        )


def _gated_mounts(app: Sphinx, *, skip_undecided: bool) -> list[tuple[int, str]]:
    """``(parse index, gate label)`` for every gated-off mount, in list order.

    Read off the PARSED tuple — the same list ``_MountAwareProject`` enumerates
    to key ``_gated_entry_docnames`` and ``_gated_skips`` — rather than off the
    reader's own view of ``config.mounts``. Anything that writes that value
    between priorities 450 and 500 shifts the reader's indices out from under
    the discovery dictionaries, and the two consumers below would then be
    talking about different mounts: the label would name one and the docnames
    another, so a perfectly ordinary gated bundle would attribute nothing.

    :param skip_undecided: Omit the gates the parse seam already reported.
        **The two callers answer different questions and must pass different
        values.** "Has this mount already been reported?" is de-duplication,
        and the record passes ``True`` so a mount nothing evaluated collects
        one diagnostic rather than two. "Are this mount's pages absent for a
        gate?" is attribution, and the answer is yes for every gated-off mount
        however it got that way — so the downgrade passes ``False``. Sharing
        one exclusion between them applied a de-duplication decision to an
        unrelated concern, and an undecided mount's toctree references arrived
        as bare ``toc.not_readable`` warnings with nothing connecting them to
        any gate.
    """
    parsed: tuple[MountConfig, ...] = getattr(app, _CACHED_KEY, ())
    undecided: frozenset[int] = getattr(app, _UNDECIDED_GATES_KEY, None) or frozenset()
    return [
        (index, mount_gate_label(index, mount.gated_by))
        for index, mount in enumerate(parsed)
        if mount.gated_by is not None and not (skip_undecided and index in undecided)
    ]


def _report_gated_mounts(app: Sphinx) -> None:
    """Record every gated-off mount, whether or not anything references it.

    The record is the whole mitigation for this key's one genuinely nasty
    failure shape. A gated-off bundle is a large, silent absence: unlike a rule,
    which names a glob the author wrote beside the files it removed, a mount
    ``if`` can remove hundreds of pages that live in another repository, and if
    nothing in the host project happens to reference them there is no other
    signal at all. "Where did my 400 pages go" has to be answerable from the
    build log.

    INFO rather than a warning, and deliberately so: gating is what the author
    asked for. A warning would fail ``sphinx-build -W`` on every correctly
    configured variant build, which is the same trap the toctree downgrade
    exists to close.

    Emitted from ``env-before-read-docs`` rather than from the reader at 450,
    because that is the first point where both halves of the record exist. The
    gate is a configuration fact; whether its attribution survived is a
    DISCOVERY fact, and they can disagree — every whole-mount skip the gated
    pipeline takes empties the attribution while the bundle is still gated.

    **The downgrade is promised only when it happened.** The closing clause
    used to be unconditional, which made it false for every one of those skips:
    a contested docname, an occupied ``strict_mount_at``, a bundle root that is
    not on disk, a listed file with no registered suffix. In each the user gets
    a bare ``toc.not_readable`` — under a log line that had just told them the
    reference was downgraded. The absent-root case is the sharpest, because "a
    bundle its CI has not checked out" is the reason that skip is silent in the
    first place.
    """
    project = getattr(app, "project", None)
    skips: dict[int, str] = getattr(project, "_gated_skips", {})
    produced: dict[int, list[str]] = getattr(project, "_gated_entry_docnames", {})
    for index, label in _gated_mounts(app, skip_undecided=True):
        reason = skips.get(index)
        if produced.get(index):
            tail = " Toctree references to its pages are downgraded."
        elif reason is not None:
            tail = (
                f" Attribution suppressed ({reason}), so toctree references "
                f"into this bundle are reported as ordinary missing-document "
                f"warnings rather than downgraded."
            )
        else:
            tail = ""
        logger.info(
            "sphinx-mounts: %s is false for this variant, so the whole mount "
            "is gated off — it contributes no documents and wires nothing into "
            "a host toctree.%s [%s]",
            label,
            tail,
            MOUNT_GATED_CODE,
        )


def _usable_rules(spec: VariantSourcesConfig) -> tuple[VariantRule, ...]:
    """Drop the rules that name no files, reporting each.

    An empty ``files`` list is the **one** safe drop, and the reason it is safe
    is the reason no other drop is: a rule that named nothing has nothing to
    leak, so dropping it leaves the document set unchanged rather than putting
    files back into the build.
    """
    usable: list[VariantRule] = []
    for rule in spec.rules:
        if not rule.files:
            msg = (
                f"sphinx-mounts: {rule.label} lists no files, so it gates "
                f"nothing; the rule is dropped. Give it at least one glob, or "
                f"remove it."
            )
            log_warning(logger, msg, "variant_rule_dropped")
            continue
        usable.append(rule)
    return tuple(usable)


def _refuse_glob_dialects(rules: tuple[VariantRule, ...], toml_path: Path) -> None:
    """Refuse the whole configuration if any glob has no faithful translation.

    Every offender is listed at once. Fixing one refused pattern only to meet
    the next on the following build is exactly the experience this avoids, and
    it is cheap to avoid because the check is a pure function of the text.
    """
    offenders: list[str] = []
    for rule in rules:
        for pattern in rule.files:
            reason = dialect.refuse(pattern)
            if reason is not None:
                offenders.append(f"  {rule.label}: {pattern!r} — {reason}")
    if not offenders:
        return
    listed = "\n".join(offenders)
    msg = (
        f"sphinx-mounts: {len(offenders)} `variant_sources` glob(s) in "
        f"{toml_path} cannot be interpreted the same way by every tool that "
        f"reads this file, so the configuration is refused:\n{listed}\n"
        f"This is deliberately not a warning that skips the rule: skipping a "
        f"rule leaves every file it names in the build, including the files "
        f"its other patterns name, which is the one outcome a gating key must "
        f"not have. [mounts.variant_glob_dialect]"
    )
    raise VariantRuleError(msg)


def _guard_layout(
    app: Sphinx,
    config: Config,
    spec: VariantSourcesConfig,
    rules: tuple[VariantRule, ...],
) -> None:
    """Require the rules' anchor to be Sphinx's ``srcdir``.

    A rule glob is anchored at the project's source root; an
    ``exclude_patterns`` entry is anchored at ``srcdir``. When the two coincide
    the mapping is the identity and a rule means one thing. When they do not, a
    prefix-shifted rewrite is *mechanically* possible for a path-naming pattern
    and has no correct form at all for a basename-matching one — and silently
    gating a root that happens to coincide is the failure this whole feature
    exists to prevent. So it is refused, naming both directories and both fixes.

    A source root that is also a **mount** root is not a layout problem: that
    is the mount arm's business, and it reaches it by handing the mount's own
    walker the translated pattern.

    Variant-independent, so it runs before any condition is evaluated: a layout
    no pattern can be anchored in is wrong in every variant.

    **Scoped to projects that declare rules**, and the caller enforces that by
    not calling this at all otherwise. The guard exists because a rule GLOB has
    to be re-expressible as an ``exclude_patterns`` entry anchored at
    ``srcdir``. A mount ``if`` carries no glob — it gates a whole bundle — so a
    project that only gates mounts has nothing to anchor and nothing to get
    wrong. Refusing it would refuse a configuration with nothing wrong with it,
    in a layout (``conf.py`` in ``docs/``, sources in ``docs/source/``) that is
    perfectly ordinary.
    """
    srcdir = Path(app.srcdir).resolve()
    if spec.source_root == srcdir:
        return
    if spec.source_root in _raw_mount_dirs(app, config):
        return
    named = "\n".join(f"  {rule.label}" for rule in rules)
    # The hint is always for the project's OWN file, the named one: a `dir` set
    # there is anchored at its directory (the one it resolves to), and it wins
    # over any base's. Rules inherited from a base are never fixed by editing the
    # base: it is shared, and every other project extending it would move too.
    relative = _relative_hint(srcdir, spec.named_directory)
    if spec.rules_path == spec.toml_path:
        remedy = (
            f"Two ways out. Either move `{spec.toml_path.name}` beside the source "
            f"directory, or declare that directory as the source root in the "
            f"file you already have, `{spec.toml_path}` — "
        )
    else:
        remedy = (
            f"The rules come from `{spec.rules_path}`, which `{spec.toml_path}` "
            f"extends; do not edit that shared file, since every project "
            f"extending it would change too. Declare this project's source "
            f"directory as its source root in its own file, `{spec.toml_path}` — "
        )
    msg = (
        f"sphinx-mounts: `{spec.rules_path}` declares "
        f"`[[source.variant_sources]]`, but the source root its globs are "
        f"anchored at ({spec.source_root}) is not Sphinx's source directory "
        f"({srcdir}), so no rule glob can be expressed as an "
        f"`exclude_patterns` entry:\n{named}\n"
        f"{remedy}`[source] dir = {relative!r}` (a string, not an "
        f"array). Note that `[source] dir` is also the DISCOVERY root for the "
        f"sibling tools reading this file, so choose a value that is right for "
        f"them too: widening it to the repository root would make them index "
        f"the whole repository. Gating only a root that happens to coincide "
        f"would publish files a rule excludes, which is the failure this key "
        f"exists to prevent. [mounts.variant_layout]"
    )
    raise VariantRuleError(msg)


def _relative_hint(srcdir: Path, toml_dir: Path) -> str:
    """Render ``srcdir`` relative to a TOML's directory, for the fix advice."""
    try:
        return srcdir.relative_to(toml_dir).as_posix()
    except ValueError:
        return srcdir.as_posix()


def _raw_mount_dirs(app: Sphinx, config: Config) -> set[Path]:
    """Resolved ``dir`` of every mount currently configured.

    Anchored at ``confdir``, exactly as ``parse_mounts`` will at priority 500.
    A TOML-declared ``dir`` is already absolute by the time it gets here (the
    loader anchors it at the TOML's directory at 400), so only a
    ``conf.py``-declared relative path reaches the join — and resolving that
    one against the process's working directory instead was a live defect: it
    made the mount's attribution silently vanish while the fold still gated its
    files, so every variant build of such a project failed under ``-W``.
    """
    confdir = Path(app.confdir)
    dirs: set[Path] = set()
    for entry in getattr(config, "mounts", None) or ():
        raw = (
            entry.get("dir")
            if isinstance(entry, Mapping)
            else getattr(entry, "dir", None)
        )
        if raw:
            dirs.add(_anchor_at_confdir(raw, confdir))
    return dirs


def _anchor_at_confdir(raw: Any, confdir: Path) -> Path:
    """Absolutise a mount ``dir`` the way ``parse_mounts`` will at 500."""
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate.resolve()
    return (confdir / candidate).resolve()


#: How each ``ub_project`` finding is reported when this extension is the only
#: reader of the file (sphinx-needs absent). A code missing here — the legacy
#: location's, and any a newer ``ub_project`` adds — goes to ``-v`` output: a
#: finding this version cannot know about must not fail a ``-W`` build.
_VARIANT_DIAGNOSTIC_TOPICS: dict[str, WarningTopics] = {
    VARIANT_DATA_LOCATION: "variant_data_location",
    VARIANTS_UNKNOWN_KEY: "unknown_key",
}


def _resolve_variant_map(
    app: Sphinx,
    config: Config,
    spec: VariantSourcesConfig,
    gates: tuple[_MountGate, ...],
) -> dict[str, Any] | None:
    """Compute the merged variant map, or ``None`` to stand down.

    The read rule: whenever sphinx-needs is installed, its map is the answer,
    so that the two tools cannot disagree about which documents exist; the
    file is read here only when nothing else computes the map, or to check
    that an empty map from sphinx-needs is not a loss. Three routes, told
    apart by the config alone — no import of sphinx-needs, no version gate:

    * **sphinx-needs absent** (its confvals are not registered — not
      installed, or not in ``extensions``): ``ub_project.read_project_variants``
      reads ``[variants]``, or the legacy ``[needs] variant_data*``, from the
      top level of the file this extension already reads and of every file it
      ``extend``\\ s, and its findings
      are reported here, since nothing else will. Its map is already merged.
    * **present, with a non-empty map**: ``needs_variant_data`` deep-merged
      over ``needs_variant_data_file``, exactly as before ``[variants]``
      existed, and the TOML's variant data is not read. The merge is
      ``ub_project``'s ``resolve_variant_data``, and it is idempotent
      (``packages/ub-project/tests/test_variant_data.py``:
      ``TestDeepMerge::test_is_idempotent`` and
      ``TestResolve::test_is_idempotent_over_an_already_merged_inline_map``):
      on a sphinx-needs that already resolved (from the release after 8.3.1)
      re-merging its map changes nothing, and on 8.3.1 and earlier, where
      ``needs_variant_data`` still holds the inline half only, it supplies
      the merge sphinx-needs has not performed yet.
    * **present, with an EMPTY map**: the file is read (findings unreported:
      sphinx-needs reports its own file) only for
      :func:`_guard_mispointed_needs` to decide whether the empty map is a
      loss. The empty map is the answer unless the guard refuses. When
      sphinx-needs is pointed at this file, the file is read as sphinx-needs
      read it: without the keys ``-D`` overrode (:func:`_without_overridden`).

    **Two anchors, not one.** A relative data file declared in the TOML —
    ``[variants] data_file`` or ``[needs] variant_data_file`` — is joined to
    the directory of the file of the ``extend`` chain that set it by
    ``ub_project`` (sphinx-needs anchors its TOML values there too); a
    ``needs_variant_data_file`` declared in ``conf.py``
    or with ``-D`` is absolutised against ``confdir``
    (:func:`_anchor_data_file`). Reading only one anchor means reading the
    wrong file for one of the two routes.

    Returns ``None`` when sphinx-needs is present and its confvals cannot be
    resolved: it raises its own ``NeedsConfigException`` for the same values,
    so reporting here would be a second message for one problem.

    :raises VariantRuleError: If this extension reads the file and cannot
        read its variant data, or if the guard refuses.
    """
    present = hasattr(config, "needs_variant_data") or hasattr(
        config, "needs_variant_data_file"
    )
    if not present:
        return _read_toml_variants(spec, present=False).data
    inline = getattr(config, "needs_variant_data", None)
    raw_file = getattr(config, "needs_variant_data_file", None)
    try:
        resolved = resolve_variant_data(
            inline, _anchor_data_file(raw_file, Path(app.confdir))
        )
    except (ProjectConfigError, ValueError) as exc:
        # ValueError: what `ub_project` lets through unwrapped — a data file
        # holding an integer beyond Python's conversion limit (#1995)
        logger.info(
            "sphinx-mounts: the variant data could not be read (%s); "
            "sphinx-needs reports this itself, so the `variant_sources` "
            "fold stands down rather than reporting it twice.",
            exc,
        )
        return None
    if resolved:
        return resolved
    pointer = _needs_toml_pointer(app, config)
    pointed = _points_here(pointer, spec)
    chain = _without_overridden(spec.chain, config) if pointed else spec.chain
    toml = _read_toml_variants(spec, present=True, chain=chain, pointed=pointed)
    _guard_mispointed_needs(app, config, spec, gates, toml=toml, pointer=pointer)
    return resolved


#: The keys of ``[variants]`` and, in the same order, their legacy ``[needs]``
#: spellings — which, prefixed with ``needs_``, are the confvals ``-D`` sets.
_VARIANT_KEY_PAIRS = (("data", "variant_data"), ("data_file", "variant_data_file"))


def _without_overridden(chain: ProjectChain, config: Config) -> ProjectChain:
    """*chain* without the variant keys ``-D`` overrode, as sphinx-needs reads it.

    This mirrors sphinx-needs' own rule for the file it is pointed at
    (``_load_variants_from_toml``): a key named in ``config.overrides`` — as the
    bare ``variant_data_file`` or as the confval ``needs_variant_data_file``,
    exact names — is removed from BOTH locations, top-level ``[variants]`` and
    ``[needs]``, before the read, whether or not Sphinx applied the override.
    It is applied only to the file sphinx-needs is pointed at, because that is
    the file sphinx-needs removed it from; a file sphinx-needs is not reading
    keeps every declaration. It is removed from every file of the ``extend``
    chain, which is what removing it from the merged document means. Each
    document is copied along the path, never modified.
    """
    overrides = getattr(config, "overrides", None)
    overridden = (
        {str(key) for key in overrides} if isinstance(overrides, dict) else set()
    )
    removed = [
        (table, name)
        for key, legacy_key in _VARIANT_KEY_PAIRS
        if legacy_key in overridden or f"needs_{legacy_key}" in overridden
        for table, name in (("variants", key), ("needs", legacy_key))
    ]
    if not removed:
        return chain
    return ProjectChain(
        tuple(
            ProjectFile(file.path, _without_keys(file.data, removed))
            for file in chain.files
        )
    )


def _without_keys(
    document: dict[str, object], removed: list[tuple[str, str]]
) -> dict[str, object]:
    """*document* without each ``(table, key)`` of *removed*, copied along the path."""
    result = document
    for table, name in removed:
        current = result.get(table)
        if isinstance(current, Mapping) and name in current:
            stripped = {k: v for k, v in current.items() if k != name}
            result = {**result, table: stripped}
    return result


def _read_toml_variants(
    spec: VariantSourcesConfig,
    *,
    present: bool,
    chain: ProjectChain | None = None,
    pointed: bool = False,
) -> VariantsResult:
    """Read the file's variant data through ``ub_project``, top-level tables.

    Read across the file's ``extend`` chain (``read_project_variants``): the
    location is chosen on the merged document, and a relative data file is
    anchored at the directory of the file that set it. No
    ``needs_from_toml_table`` prefix: that is sphinx-needs' option, and
    this extension reads the file whole. Findings are reported only when
    sphinx-needs is absent (*present* false); when it is present they are
    its to report, for the file it reads. *chain* replaces the files read
    (the ``-D``-stripped copy, :func:`_without_overridden`). *pointed* says
    whether sphinx-needs is pointed at this file; when it is present and not,
    the refusal also names the one-line fix the guard would have named.

    :raises VariantRuleError: If ``ub_project`` refuses the variant data.
    """
    try:
        result = read_project_variants(
            spec.chain if chain is None else chain,
            named_directory=spec.named_directory,
        )
    except (ProjectConfigError, ValueError) as exc:
        # ValueError: what `ub_project` lets through unwrapped — a data file
        # holding an integer beyond Python's conversion limit (#1995)
        causes = (
            "it could not load this file's `[needs]` table (see its "
            "`needs.config` warning), or it predates 9.0.0 and does not read "
            "`[variants]`"
        )
        if not pointed:
            causes = f"it is not pointed at it, {causes}"
        who = (
            f"sphinx-needs did not resolve this file's variant data — {causes} — "
            f"so nothing else will stop the build for this"
            if present
            else "sphinx-needs is not installed, so nothing else will report this"
        )
        remedy = (
            f"\nPoint sphinx-needs at the same file, in conf.py:\n"
            f'    needs_from_toml = "{spec.toml_path.name}"\n'
            if present and not pointed
            else " "
        )
        msg = (
            f"sphinx-mounts: the variant data could not be read, so there is "
            f"no defensible answer to which files this variant contains: "
            f"{exc}. {who}.{remedy}[mounts.variant_data_unreadable]"
        )
        raise VariantRuleError(msg) from exc
    if not present:
        for diagnostic in result.diagnostics:
            message = f"sphinx-mounts: {diagnostic.message}"
            topic = _VARIANT_DIAGNOSTIC_TOPICS.get(diagnostic.code)
            if topic is None:
                logger.verbose(message)
            else:
                log_warning(logger, message, topic)
    return result


def _points_here(pointer: Path | None, spec: VariantSourcesConfig) -> bool:
    """Whether sphinx-needs' resolved pointer names the file this extension reads.

    Compared resolved, so a symlink and the file it links to are one file.
    """
    return pointer is not None and pointer == spec.toml_path.resolve()


def _needs_toml_pointer(app: Sphinx, config: Config) -> Path | None:
    """Where sphinx-needs' own ``needs_from_toml`` points, resolved.

    ``None`` when the confval is unset or switched off. Relative values are
    anchored at ``confdir``, which is how sphinx-needs reads it.
    """
    pointer = getattr(config, "needs_from_toml", None)
    if not pointer or not isinstance(pointer, str):
        return None
    candidate = Path(pointer)
    if candidate.is_absolute():
        return candidate.resolve()
    return (Path(app.confdir) / candidate).resolve()


_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def _toml_string(text: str) -> str:
    """*text* as a TOML basic string: ``"``, ``\\`` and every control escaped.

    Escaped exactly as ``ub_project`` renders a table path (U+007F included,
    as TOML requires); every other character is written as itself.
    """
    escapes = {
        '"': '\\"',
        "\\": "\\\\",
        "\b": "\\b",
        "\t": "\\t",
        "\n": "\\n",
        "\f": "\\f",
        "\r": "\\r",
    }
    out = [
        escapes[char]
        if char in escapes
        else f"\\u{ord(char):04X}"
        if ord(char) < 0x20 or ord(char) == 0x7F
        else char
        for char in text
    ]
    return '"' + "".join(out) + '"'


def _toml_key(segment: str) -> str:
    """One table-path segment as TOML spells it: bare, or a basic string."""
    return segment if _BARE_KEY.fullmatch(segment) else _toml_string(segment)


def _needs_table_prefix(config: Config) -> str | None:
    """sphinx-needs' ``needs_from_toml_table`` as a TOML table path, or ``None``.

    ``None`` only when it is unset or empty: ANY non-empty value is a prefix
    that keeps sphinx-needs off the top-level ``[variants]`` — an empty segment
    (``[""]``) included, rendered ``""``. A segment that is not a bare key is
    quoted, so ``["tool", "a.b"]`` is ``tool."a.b"``, not three segments.
    (``ub_project`` renders paths the same way, but does not export it.) A
    value that is not a list or a string is named as one quoted segment.
    """
    prefix = getattr(config, "needs_from_toml_table", None)
    if prefix is None:
        return None
    if isinstance(prefix, str):
        return _toml_key(prefix) if prefix else None
    if isinstance(prefix, (list, tuple)):
        return ".".join(_toml_key(str(segment)) for segment in prefix) or None
    # not a table path at all (sphinx-needs warns about it itself): named as
    # one quoted segment rather than failing on it here
    return _toml_string(str(prefix))


def _guard_mispointed_needs(
    app: Sphinx,
    config: Config,
    spec: VariantSourcesConfig,
    gates: tuple[_MountGate, ...],
    *,
    toml: VariantsResult,
    pointer: Path | None,
) -> None:
    """Refuse a project whose variant data is declared but never read.

    The conjunction is deliberately narrow, and every conjunct is statically
    knowable at this point: at least one variant-gating key is declared —
    ``[[source.variant_sources]]`` rules, ``if`` on a mount entry, or both, the
    caller having already returned when neither is — sphinx-needs is
    **present** (so its resolved map is what this reader must agree with),
    that map came out **empty** (the caller calls this only then), the TOML
    **declares** variant data (*toml* read a location: ``[variants]`` or the
    legacy ``[needs] variant_data*``), and sphinx-needs' own
    ``needs_from_toml`` does **not** point at this file.

    The first conjunct used to read "rules are declared", and the caller used to
    enforce it by standing down before this function whenever a project had no
    rules. It no longer does, because a project that gates only mounts has to
    reach the fold — so the message has to name what the file actually
    declares. A hard error with no ``-W`` escape that names a table the author
    never wrote, and describes work ("every rule would exclude its files") that
    cannot happen, is the same defect this key's own diagnostics were shaped to
    avoid.

    The pointer conjunct is the one that makes the guard safe to fire. Without
    it the guard read "the map is empty" and refused a correctly wired project
    whose data legitimately *is* empty — an empty ``[variants.data]``
    placeholder, or a base-variant data file of ``{}`` — and told it to apply
    a fix its ``conf.py`` already contained. A hard error whose message names
    no remedy is the worst shape a fail-closed refusal can take.

    **One cell past the pointer check is still a loss**: sphinx-needs pointed
    at this file, the file declaring ``[variants]`` with a NON-empty map, and
    sphinx-needs' map empty anyway. *toml* was read as sphinx-needs read the
    file — a key overridden with ``-D`` removed from both locations, exactly as
    sphinx-needs removes it — so an override cannot make this cell fire; the
    key it names is removed as sphinx-needs 9.0 removes it, so on an older
    sphinx-needs an override of ``variant_data`` / ``needs_variant_data`` also
    drops a ``[variants.data]`` that release never read. A
    sphinx-needs pointed at this file resolves the file's own map unless it did
    not READ the table: because it predates 9.0.0, because it abandoned the
    file on a ``[needs]`` error before reaching ``[variants]``, or because
    ``needs_from_toml_table`` scopes it to another table. It is refused. The
    legacy location needs no such cell: every supported sphinx-needs reads
    ``[needs]``. A map with no leaves (``[variants.data] a = {}``) counts as
    non-empty here, so an old sphinx-needs is refused where a 9.0 one would
    warn-and-exclude to the same document set; harmless, and not special-cased.

    It used to ride a *suppressible* ``mounts.variant_rule_unevaluable``
    warning per rule. That contradicts this key's own rule, argued in three
    other places here: for a gating key, a failure behind a diagnostic a
    project can silence is not a failure. ``suppress_warnings = ["mounts"]`` is
    itself recommended in these docs as the "quiet this extension" switch, and
    with it set the loss was completely silent.

    A project that legitimately supplies the map from ``conf.py`` or ``-D``
    cannot reach this either: its resolved map is not empty.
    """
    if toml.location is None:
        return
    if _points_here(pointer, spec):
        if toml.location == "variants" and toml.data:
            raise VariantRuleError(_unread_variants_message(config, spec, gates))
        # Correctly wired, and the data is simply empty. Not this guard's
        # business — the per-rule warn-and-exclude reports it instead.
        return
    where = (
        f"sphinx-needs is reading `{pointer}` instead"
        if pointer is not None
        else "sphinx-needs was never pointed at it"
    )
    table = "`[variants]`" if toml.location == "variants" else "`[needs] variant_data`"
    declared, consequence = _declared_gating_keys(spec, gates)
    named = _named_with_origin(spec, _variant_data_declared_in(spec, toml.location))
    msg = (
        f"sphinx-mounts: {named} declares {table} "
        f"and {declared}, but {where}, so it resolved an EMPTY variant map: "
        f"{consequence}, and the whole gated document set would silently "
        f"disappear.\n"
        f"Point sphinx-needs at the same file, in conf.py:\n"
        f'    needs_from_toml = "{spec.toml_path.name}"\n'
        f"This reader deliberately takes the map FROM sphinx-needs whenever it "
        f"is installed, so that the two tools cannot disagree about which "
        f"documents exist. [mounts.variant_data_unreadable]"
    )
    raise VariantRuleError(msg)


def _unread_variants_message(
    config: Config, spec: VariantSourcesConfig, gates: tuple[_MountGate, ...]
) -> str:
    """The refusal of a ``[variants]`` table that sphinx-needs, pointed here, did not read."""
    declared, consequence = _declared_gating_keys(spec, gates)
    declared_in = _variant_data_declared_in(spec, "variants")
    prefix = _needs_table_prefix(config)
    if prefix is not None:
        cause = (
            f"`needs_from_toml_table` scopes sphinx-needs to `[{prefix}.variants]`, "
            f"and this file's `[variants]` is top-level, so sphinx-needs does "
            f"not read it."
        )
        remedy = (
            "Move the table under the prefix (merging it into the one there, if "
            "any), or stop setting `needs_from_toml_table`."
        )
    else:
        cause = (
            "sphinx-needs did not read this file's `[variants]` table: a "
            "sphinx-needs before 9.0.0 does not read it, and a later one does "
            "not when it could not load this file's `[needs]` table (its "
            "`needs.config` warning above says why)."
        )
        if declared_in != spec.toml_path:
            cause += (
                f" The table is inherited from `{declared_in}` through `extend`, "
                f"which a sphinx-needs that does not follow `extend` does not read."
            )
        remedy = (
            "Upgrade sphinx-needs to 9.0.0 or later and fix any `[needs]` error "
            "it reports, or keep the two keys in `[needs]` until you can."
        )
    return (
        f"sphinx-mounts: {_named_with_origin(spec, declared_in)} declares variant data in "
        f"`[variants]`, and sphinx-needs is pointed at this file, but it "
        f"resolved an EMPTY variant map where the file yields a non-empty "
        f"one. {cause} Because the file also declares {declared}, "
        f"{consequence}, and the whole gated document set would silently "
        f"disappear.\n"
        f"{remedy} [mounts.variant_data_unreadable]"
    )


def _variant_data_declared_in(spec: VariantSourcesConfig, location: str) -> Path:
    """The nearest file of the chain that declares the variant data at *location*.

    *location* is ``"variants"`` or ``"needs"`` (the legacy keys); the named
    file when no file of the chain declares it.
    """
    table, keys = (
        ("variants", ("data", "data_file"))
        if location == "variants"
        else ("needs", ("variant_data", "variant_data_file"))
    )
    found = {spec.chain.nearest((table, key)) for key in keys}
    return next(
        (file.path for file in spec.chain.files if file.path in found),
        spec.toml_path,
    )


def _named_with_origin(spec: VariantSourcesConfig, declared_in: Path) -> str:
    """The named file, and the file of its chain a value came from when it differs."""
    if declared_in == spec.toml_path:
        return f"`{spec.toml_path}`"
    return f"`{spec.toml_path}` (through `extend`, in `{declared_in}`)"


def _declared_gating_keys(
    spec: VariantSourcesConfig, gates: tuple[_MountGate, ...]
) -> tuple[str, str]:
    """Name the variant-gating keys this file actually carries, and their cost.

    Both halves are needed by the same message and neither can be a constant
    any more: a project may declare rules, mount ``if``s, or both, and what an
    empty variant map costs is different for each — a rule excludes the files
    it names, a mount ``if`` takes a whole bundle.

    :return: ``(what the file declares, what an empty map would do)``.
    """
    # Both halves are lower-cased and joined with "and", because the caller
    # drops them into the MIDDLE of a sentence. Capitalised and `; `-joined,
    # the result read as two sentences beginning inside a third.
    rule_key = f"`{VARIANT_SOURCES_LOCATION}`"
    mount_key = f"`{MOUNT_CONDITION_KEY}` on `{NAMESPACED_MOUNTS_LOCATION}`"
    rule_cost = "every rule would report an unknown key and exclude its files"
    mount_cost = (
        "every mount `if` would report an unknown key and gate its whole bundle off"
    )
    if spec.rules and gates:
        return f"both {rule_key} and {mount_key}", f"{rule_cost}, and {mount_cost}"
    if gates:
        return mount_key, mount_cost
    return rule_key, rule_cost


def _anchor_data_file(raw: Any, confdir: Path) -> Path | None:
    """Absolutise a ``needs_variant_data_file`` value against ``confdir``.

    A TOML-declared path arrives already absolute (sphinx-needs absolutises it
    against the TOML's directory at priority 10), so only the ``conf.py`` /
    ``-D`` route reaches the join — which is exactly the anchor sphinx-needs
    uses for it.

    :raises VariantRuleError: If the value is not a path at all.
    """
    if raw is None or (isinstance(raw, str) and not raw):
        return None
    if not isinstance(raw, (str, os.PathLike)):
        # sphinx-needs 8.3.1 copies a TOML `variant_data_file` into the confval
        # unvalidated. Refused, never stood down on: the stand-down skips every
        # rule, which would publish everything they gate.
        msg = (
            f"sphinx-mounts: `needs_variant_data_file` is {raw!r} (of type "
            f"{type(raw).__name__}), not a path, so there is no defensible answer "
            f"to which files this variant contains. Set `variant_data_file` (or "
            f"`needs_variant_data_file`) to one path string. "
            f"[mounts.variant_data_unreadable]"
        )
        raise VariantRuleError(msg)
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate.resolve()
    return (confdir / candidate).resolve()


def _false_for_this_variant(
    rules: tuple[VariantRule, ...],
    gates: tuple[_MountGate, ...],
    variant_data: dict[str, Any],
) -> tuple[tuple[VariantRule, ...], tuple[_MountGate, ...]]:
    """Split both keys into the entries that gate and the entries that do not.

    *Every rule whose condition is false excludes its files; a file no false
    rule matches is unaffected.* Equivalently: a file is in the build unless
    some rule matching it is false, which is an AND over the conditions of all
    rules matching it. Order-independent, and rules only ever narrow. A mount
    ``if`` reads the same way with the bundle in place of the files.

    The two keys go through :func:`_excluding_conditions` **together**, in one
    call, so that a configuration with an offender in each is refused once
    naming both rather than twice naming one.
    """
    labelled: list[tuple[str, Any]] = [(rule.label, rule.condition) for rule in rules]
    labelled += [(gate.label, gate.condition) for gate in gates]
    verdicts = _excluding_conditions(labelled, variant_data)
    excluding = tuple(
        rule
        for rule, excludes in zip(rules, verdicts[: len(rules)], strict=True)
        if excludes
    )
    gated = tuple(
        gate
        for gate, excludes in zip(gates, verdicts[len(rules) :], strict=True)
        if excludes
    )
    return excluding, gated


def _excluding_conditions(
    labelled: list[tuple[str, Any]], variant_data: dict[str, Any]
) -> tuple[bool, ...]:
    """For each ``(label, condition)``: does that condition GATE for this variant?

    One function over ``(label, condition)`` pairs rather than one per key, so
    that the two variant-gating keys cannot drift into two grammars, two
    validators or two failure postures. The label is the only thing that
    differs between them, and the label is a parameter.

    Two failure modes, on opposite sides of the line:

    * a condition **outside the grammar** is a hard error, listing every
      offender from **either** key at once. It is statically knowable, so it is
      a configuration mistake rather than something to evaluate. A non-string
      condition is listed the same way — reachable only from a mount table,
      since the rule loader already rejects one;
    * a condition inside the grammar that cannot be **evaluated** — an unknown
      ``var.*`` key, a type mismatch — is reported and it GATES. That is the
      warn-and-exclude contract the ``.. if::`` directive already has, and the
      safe direction for a key whose purpose is keeping content out.

    :return: One verdict per input pair, in input order. ``True`` means the
        condition is false for this variant, i.e. what it gates is removed.
    """
    offenders: list[str] = []
    validated: list[tuple[str, Any]] = []
    for label, condition in labelled:
        if not isinstance(condition, str):
            offenders.append(
                f"  {label}: the condition must be a string; got "
                f"{type(condition).__name__}."
            )
            continue
        try:
            validated.append((label, validate(condition)))
        except VariantConditionError as exc:
            offenders.append(f"  {label}: {exc}")
    if offenders:
        listed = "\n".join(offenders)
        msg = (
            f"sphinx-mounts: {len(offenders)} variant condition(s) are outside "
            f"the condition grammar, so the configuration is "
            f"refused:\n{listed}\n"
            f"A condition is comparisons, `in` / `not in`, `is None` / "
            f"`is not None`, `.startswith(…)` / `.endswith(…)`, `and` / `or` / "
            f"`not`, parentheses, nested `var.*` access and the literals "
            f"`True` / `False`. It must be boolean-valued and every field "
            f"reference must be rooted at `var`. The same grammar applies to a "
            f"`{VARIANT_SOURCES_LOCATION}` rule and to `{MOUNT_CONDITION_KEY}` "
            f"on a `{NAMESPACED_MOUNTS_LOCATION}` entry."
        )
        raise VariantRuleError(msg)
    verdicts: list[bool] = []
    for label, tree in validated:
        try:
            holds = interpret(tree, variant_data)
        except VariantEvalError as exc:
            msg = (
                f"sphinx-mounts: {label} could not be evaluated against the "
                f"variant data: {exc}. What it gates is excluded — the safe "
                f"direction for a key whose purpose is keeping content out of "
                f"the build."
            )
            log_warning(logger, msg, "variant_rule_unevaluable")
            holds = False
        verdicts.append(not holds)
    return tuple(verdicts)


def _translated_host_patterns(rule: VariantRule) -> list[str]:
    """Every ``exclude_patterns`` entry one FALSE rule contributes."""
    return [
        pattern
        for authored in rule.files
        for pattern in dialect.to_exclude_patterns(authored)
    ]


def _guard_root_doc(
    app: Sphinx,
    config: Config,
    host_patterns: tuple[tuple[str, tuple[str, ...]], ...],
) -> None:
    """Refuse a FALSE rule that would exclude ``root_doc``.

    Sphinx's own reaction is to abort with *"Sphinx is unable to load the
    master document … The master document must be within the source directory
    or a subdirectory of it"* — which is actively misleading for this cause:
    the document is inside the source directory, and excluded. A user reading
    it spends the next ten minutes checking paths.

    The candidate suffixes are the project's registered ones — the confval
    UNION the extension registry, see :func:`_source_suffixes` — so the
    candidate paths are the real ones, which is stronger than ubCode's guard on
    that axis (it has to infer candidate suffixes from the project's include
    globs and is best-effort in one corner). It is WEAKER on another: a root
    document provided by a *mount* is not covered here and is covered there.

    Variant-**dependent**, unlike the glob-dialect refusal: a rule matching the
    root document is perfectly legal while its condition holds, so
    ``files = ["**"]`` with a true condition is a valid "this whole tree, this
    variant only".
    """
    root_doc = getattr(config, "root_doc", "index")
    candidates = [f"{root_doc}{suffix}" for suffix in _source_suffixes(app, config)]
    for label, patterns in host_patterns:
        for pattern in patterns:
            hit = next((c for c in candidates if patmatch(c, pattern)), None)
            if hit is None:
                continue
            msg = (
                f"sphinx-mounts: {label} is false for this variant and its "
                f"pattern {pattern!r} would exclude the root document "
                f"{hit!r}. The root document is what the navigation tree and "
                f"the document ordering are built from, so a build without it "
                f"is not a smaller site — Sphinx would abort with a message "
                f"blaming the source directory. Narrow the rule's pattern, or "
                f"change `root_doc`. [mounts.variant_root_doc]"
            )
            raise VariantRuleError(msg)


def _source_suffixes(app: Sphinx, config: Config) -> tuple[str, ...]:
    """Every registered source suffix — the confval AND the registry.

    An extension adds a suffix with ``app.add_source_suffix``, which writes
    ``app.registry.source_suffix`` — a different place from the ``source_suffix``
    confval, which such a project never touches. Reading only the confval made
    the root-document guard blind to exactly the mainstream case: a MyST
    project with an ``index.md`` root document. The guard then tested
    ``patmatch('index.rst', 'index.md')``, passed the rule, folded the pattern
    in, and the user met Sphinx's abort — naming ``index.rst``, a file that
    does not exist, which is worse than the misleading message the guard exists
    to prevent.

    The registry is fully populated at ``config-inited``: every extension's
    ``setup()`` has already run.

    Sphinx normalises the confval to a mapping in a ``config-inited`` handler
    at priority **800**, which is after this reader, so the value may still be
    the string or list the user wrote.
    """
    raw = getattr(config, "source_suffix", None)
    if isinstance(raw, str):
        from_confval: tuple[str, ...] = (raw,)
    elif isinstance(raw, Mapping):
        from_confval = tuple(raw)
    elif isinstance(raw, list | tuple):
        from_confval = tuple(str(item) for item in raw)
    else:
        from_confval = (".rst",)
    registered = tuple(getattr(app.registry, "source_suffix", ()) or ())
    return tuple(dict.fromkeys((*from_confval, *registered)))


def _fold_into_mounts(
    app: Sphinx,
    config: Config,
    excluding: tuple[VariantRule, ...],
    gated: tuple[_MountGate, ...],
) -> tuple[_NarrowedMount, ...]:
    """Fold both keys' verdicts into the mount tables, then reassign the value.

    **The mount gate first, because it subsumes the rule fold.** A mount whose
    own ``if`` is false contributes nothing at all, so narrowing its file set
    would be work with no observable effect — and worse, it would record a
    :class:`_NarrowedMount` whose attribution walk runs on every build to
    attribute documents that the gate has already removed. Its entry is passed
    through **untouched**, so its ``if`` survives as the gate marker
    :attr:`~sphinx_mounts.config.MountConfig.gated_by` reads at 500.

    Every other entry has ``if`` **stripped**, whether or not any rule
    excludes. That strip is the whole reason this function now runs on a build
    with no false rules at all: leaving the key on a mount whose condition
    holds makes ``MountConfig.from_dict`` report ``mounts.unknown_key``, which
    is a warning, which fails ``sphinx-build -W`` on a correctly gated project.

    Two code paths for two mount modes, as everywhere else in this extension:

    * **directory mode** appends the gitignore translation to the entry's
      ``exclude``. That list is already a last-match-wins override list, and
      every ``include`` is added before every ``exclude``, so an appended
      variant exclude beats any user ``include`` — which is exactly the
      "rules only narrow" semantics wanted.
    * **a file-list mount is not NARROWED by a rule**, and that is parity
      rather than a gap. ubCode cannot narrow one either: a ``files`` mount's
      entries are pushed straight into its result with no include or exclude
      consulted, and a variant rule reaches its discovery only through
      ``extend_exclude``, so **no rule can remove a file-list mount's document
      under any spelling there** (``rust/ubc_config/src/resolved.rs``). Gating
      one here — by basename, which is what this reader used to do — was a
      divergence in the removes-more-here direction, and it is the one thing
      this key must never be: two readers, two document sets, from one rule
      string.

      A whole-mount ``if`` is a different question with a different answer: it
      gates a file-list mount exactly as it gates a directory one, in both
      readers, because dropping a whole bundle touches neither ``include`` nor
      ``exclude``. The gate branch above is mode-blind by construction, which
      is the whole of the implementation. What stays unsupported is per-FILE
      rule gating of a file-list mount.

    ``config["mounts"]`` is reassigned at the end even though the entries were
    mutated in place, because it is the config *value* changing that makes a
    gating flip a ``[config changed ('mounts')]`` rebuild.
    """
    raw = getattr(config, "mounts", None)
    if not raw:
        return ()
    confdir = Path(app.confdir)
    gated_indices = {gate.index for gate in gated}
    narrowed: list[_NarrowedMount] = []
    folded: list[Any] = []
    for index, entry in enumerate(raw):
        if index in gated_indices:
            # Untouched, `if` and all: the key IS the marker at 500, and a
            # bundle that is not in the build has no file set to narrow.
            folded.append(entry)
            continue
        if isinstance(entry, Mapping):
            live: Any = dict(entry)
            live.pop(MOUNT_CONDITION_KEY, None)
        else:
            live = entry
        if not excluding:
            folded.append(live)
            continue
        if isinstance(live, Mapping):
            new_entry, record = _fold_into_mount_entry(live, index, excluding, confdir)
        elif isinstance(live, MountConfig):
            new_entry, record = _fold_into_mount_config(live, index, excluding, confdir)
        else:
            new_entry, record = live, None
        folded.append(new_entry)
        if record is not None:
            narrowed.append(record)
    config["mounts"] = folded
    return tuple(narrowed)


def _fold_into_mount_entry(
    entry: dict[str, Any],
    index: int,
    excluding: tuple[VariantRule, ...],
    confdir: Path,
) -> tuple[dict[str, Any], _NarrowedMount | None]:
    """Fold into one raw TOML mount table."""
    mount_at = entry.get("mount_at")
    mount_at = mount_at.strip("/") if isinstance(mount_at, str) else None
    if "dir" in entry:
        before = tuple(entry.get("exclude") or ())
        added = [
            dialect.to_gitignore(pattern)
            for rule in excluding
            for pattern in rule.files
        ]
        entry["exclude"] = [*before, *added]
        return entry, _NarrowedMount(
            index=index,
            mount_at=mount_at,
            dir=(
                _anchor_at_confdir(entry["dir"], confdir)
                if isinstance(entry["dir"], str)
                else None
            ),
            include=tuple(entry.get("include") or ()),
            gitignore=bool(entry.get("gitignore", True)),
            excludes_before=before,
            excludes_after=tuple(entry["exclude"]),
        )
    # A file-list mount is never NARROWED by a rule; see `_fold_into_mounts`.
    # Its whole-mount `if` gate is handled by that function's own loop, and
    # is mode-blind.
    return entry, None


def _fold_into_mount_config(
    mount: MountConfig,
    index: int,
    excluding: tuple[VariantRule, ...],
    confdir: Path,
) -> tuple[MountConfig, _NarrowedMount | None]:
    """Fold into a ``conf.py``-declared :class:`MountConfig`.

    The legacy path carries dataclass instances rather than tables, so the fold
    replaces the instance instead of mutating a dict. Same two modes, same
    semantics — a variant rule must not mean one thing in TOML and another in
    ``conf.py``.
    """
    if mount.dir is not None:
        added = tuple(
            dialect.to_gitignore(pattern)
            for rule in excluding
            for pattern in rule.files
        )
        updated = replace(mount, exclude=(*mount.exclude, *added))
        return updated, _NarrowedMount(
            index=index,
            mount_at=mount.mount_at,
            dir=_anchor_at_confdir(mount.dir, confdir),
            include=mount.include,
            gitignore=mount.gitignore,
            excludes_before=mount.exclude,
            excludes_after=updated.exclude,
        )
    # A file-list mount is never NARROWED by a rule; see `_fold_into_mounts`.
    # Its whole-mount `if` gate is handled by that function's own loop, and
    # is mode-blind.
    return mount, None


# ---------------------------------------------------------------------------
# Attribution: which docnames the rules removed, and which rule removed each
# ---------------------------------------------------------------------------


def _on_install_variant_filter(app: Sphinx, _env: Any, _docnames: list[str]) -> None:
    """Work out what the rules removed, and hook the toctree downgrade.

    Runs at ``env-before-read-docs``, which fires **once per build** — after
    ``app.builder`` and ``app.project`` exist (the docname derivation needs the
    builder's asset paths and the project's registered source suffixes) and
    before any document is read, so before any toctree warning can be emitted.

    Per BUILD, not per application, and that distinction is the whole point.
    ``builder-inited`` fires once per *construction*, so an application built
    twice through the public ``Sphinx.build()`` API — which exists precisely
    for that — installed on its first build and ran its second unfiltered: a
    correctly configured variant project emitted its variant-excluded toctree
    warning un-downgraded and failed ``-W`` on rebuild. The module's own rule
    is "whoever starts a build owns the loggers until it finishes"; this is
    where that sentence is implemented.

    **This is the one new IO**, and it is bounded: one extra pass over the
    source directory plus one per narrowed mount, only for a project that
    declares rules *and* has at least one false rule. It is needed because an
    excluded file is pruned at the walk, so nothing downstream can tell it from
    a file that was never written — which is the property the feature wants,
    and also why the downgrade has to be *told* which documents a variant
    removed rather than inferring it.

    The result is **reused** across builds of one application rather than
    recomputed. That is safe because the attribution is a pure function of the
    fold's state, and the fold runs at ``config-inited``: a second
    ``app.build()`` in the same process cannot have re-read ``conf.py`` or the
    TOML, so the state object is identical and so is the answer. A changed
    configuration means a new application, which means a new state object,
    which the identity check below notices.
    """
    state: _VariantState | None = getattr(app, _VARIANT_STATE_KEY, None)
    if state is None:
        mount_warnings.remove_downgrade_filters()
        return
    _report_gated_mounts(app)
    cached = getattr(app, _VARIANT_ATTRIBUTION_KEY, None)
    if cached is not None and cached[0] is state:
        walked = cached[1]
    else:
        suffixes = tuple(app.project.source_suffix)
        # Both walks are keyed on the rule arm, and a project that only gates
        # mounts has neither. The `[0]` fallbacks inside them would be an
        # IndexError rather than a missing attribution.
        walked = (
            _host_excluded_docnames(app, state, suffixes) if state.host_patterns else {}
        )
        walked.update(_mount_excluded_docnames(app, state, suffixes))
        setattr(app, _VARIANT_ATTRIBUTION_KEY, (state, walked))
    # Outside the cache, and on a copy. The two halves above are extra IO and
    # are pure functions of the fold's state, so reusing them across builds of
    # one application is both worthwhile and safe. The gated-mount half is
    # neither: `discover()` recomputes it every build for free, and caching a
    # snapshot of it would go stale the moment a bundle's file set changed
    # under a long-lived application (sphinx-autobuild, a multi-build script).
    excluded = dict(walked)
    excluded.update(_gated_mount_docnames(app))
    if not excluded:
        mount_warnings.remove_downgrade_filters()
        return
    _, names, degraded = mount_warnings.install_downgrade_filter(excluded, app)
    if degraded:
        msg = (
            f"sphinx-mounts: could not resolve the emitting toctree logger(s) "
            f"from Sphinx's own modules and fell back to the hard-coded "
            f"name(s) {list(degraded)}. Variant-excluded toctree references "
            f"may still be reported as warnings on this Sphinx version. This "
            f"is a compatibility problem in sphinx-mounts, not in your project."
        )
        logger.warning(msg)
    logger.info(
        "sphinx-mounts: %d document(s) excluded by variant rules; toctree "
        "references to them are downgraded on %r.",
        len(excluded),
        list(names),
    )


def _gated_mount_docnames(app: Sphinx) -> dict[str, str]:
    """Docnames a gated-off mount would have provided, each mapped to its gate.

    Read straight off ``discover()``'s own second pass rather than recomputed
    here, and that is the whole design. The host arm and the rule-narrowed
    mount arm both work by DIFFING two walks, and the diff is what cancels
    their approximations: a docname that both walks produce is not excluded, so
    an approximation that invents one on the "before" side invents it on the
    "after" side too and drops out.

    A whole-mount gate has no "after" — the mount produces nothing — so there
    is no diff and nothing cancels. Every reduction ``discover`` applies would
    have to be reproduced exactly by a second implementation, and each one
    missed invents a docname that was never a document. One such phantom
    downgrades a **genuine** toctree warning and stops ``-W`` from failing,
    which is the one thing the downgrade must never do. So the real pipeline
    runs for a gated mount and publishes into
    ``_MountAwareProject._gated_entry_docnames``; this function only reads it.

    ``setdefault`` rather than assignment, so that when two gated mounts would
    both have supplied a docname the lower-numbered one owns the attribution.
    The document is genuinely absent either way, so only the label is at stake
    — but an arbitrary label would make the message depend on iteration order.

    The gates come from :func:`_gated_mounts`, i.e. from the PARSED tuple, so
    the index the label is built from and the index the dictionary is keyed by
    are the same number by construction — and with ``skip_undecided=False``,
    because a mount's pages are absent for a gate whether or not this extension
    was the thing that evaluated it. Only the RECORD de-duplicates.
    """
    produced: dict[int, list[str]] = getattr(
        getattr(app, "project", None), "_gated_entry_docnames", {}
    )
    excluded: dict[str, str] = {}
    for index, label in _gated_mounts(app, skip_undecided=False):
        for docname in produced.get(index, ()):
            excluded.setdefault(docname, label)
    return excluded


def _on_remove_variant_filter(_app: Sphinx, _exception: Exception | None) -> None:
    """Detach the downgrade filter when this build ends.

    Every filter comes off, not only this application's — the loggers are
    process-global and a build is what owns them; see
    :func:`sphinx_mounts.warnings.remove_downgrade_filters`.
    """
    mount_warnings.remove_downgrade_filters()


def _host_excluded_docnames(
    app: Sphinx, state: _VariantState, suffixes: tuple[str, ...]
) -> dict[str, str]:
    """Docnames the host arm removed, each mapped to the rule that removed it.

    A diff of two passes over ``get_matching_files`` — the same function
    ``Project.discover`` goes through — with the SAME inputs and the SAME
    post-filters ``discover`` applies. Going through the same function with
    different arguments is not the same thing, and each of the three
    differences below invented docnames that were never documents:

    * ``BuildEnvironment.find_files`` passes
      ``exclude_patterns + templates_path + builder.get_asset_paths()``.
      Omitting the third put every source file under ``html_extra_path`` /
      ``html_static_path`` into the "before" set, so gating one of them made a
      phantom docname — and a phantom is enough to downgrade a **genuine**
      toctree warning and stop ``-W`` from failing. That is the one thing the
      downgrade is not allowed to do.
    * ``discover`` skips a file it cannot read (``os.access(.., R_OK)``), so an
      unreadable gated file was a phantom too.
    * ``discover`` keeps the FIRST file that claims a docname and warns about
      the rest, so a docname is only excluded when NO surviving file still
      provides it. Diffing file names instead meant that gating ``a.md``
      beside a surviving ``a.rst`` marked the live docname ``a`` excluded, and
      every toctree reference to it was silently downgraded — a fail-open in
      the other direction.

    Running at ``builder-inited`` is what makes the first of those available:
    ``app.builder`` does not exist at ``config-inited``.
    """
    srcdir = Path(app.srcdir)
    base = [
        *state.base_exclude_patterns,
        *app.config.templates_path,
        *_asset_paths(app),
        *EXCLUDE_PATHS,
    ]
    variant = [pattern for _, patterns in state.host_patterns for pattern in patterns]
    include = app.config.include_patterns
    before = _docname_providers(srcdir, include, base, suffixes)
    after = _docname_providers(srcdir, include, [*base, *variant], suffixes)
    excluded: dict[str, str] = {}
    for docname, files in sorted(before.items()):
        if after.get(docname):
            # Some other file still provides this docname, so the document is
            # very much alive and a reference to it is not variant-excluded.
            continue
        label = next(
            (
                label
                for label, patterns in state.host_patterns
                for relative in files
                if any(patmatch(relative, pattern) for pattern in patterns)
            ),
            state.host_patterns[0][0],
        )
        excluded[docname] = label
    return excluded


def _asset_paths(app: Sphinx) -> list[str]:
    """The builder's own excluded asset paths, or nothing if it has none."""
    builder = getattr(app, "builder", None)
    get_asset_paths = getattr(builder, "get_asset_paths", None)
    if get_asset_paths is None:  # pragma: no cover - every builder has one
        return []
    return list(get_asset_paths())


def _docname_providers(
    srcdir: Path,
    include: list[str],
    exclude: list[str],
    suffixes: tuple[str, ...],
) -> dict[str, list[str]]:
    """Map each docname to the source files that would provide it.

    Mirrors ``Project.discover``: only readable files count, and a docname may
    have several providers (Sphinx keeps the first and warns about the rest).
    """
    providers: dict[str, list[str]] = {}
    for relative in get_matching_files(srcdir, include, exclude):
        docname = _docname_for(relative, suffixes)
        if docname is None:
            continue
        if not os.access(srcdir / relative, os.R_OK):
            continue
        providers.setdefault(docname, []).append(relative)
    return providers


def _mount_excluded_docnames(
    app: Sphinx, state: _VariantState, suffixes: tuple[str, ...]
) -> dict[str, str]:
    """Docnames the mount arm removed, each mapped to the rule that removed it.

    Directory mounts only: a file-list mount is never narrowed by a rule (see
    :func:`_fold_into_mounts`), so it has nothing to attribute.

    A file the host's own ``exclude_patterns`` drop is not attributed: it is
    gone in every variant, so a toctree reference to it is a genuine
    ``toc.excluded``, and attributing it to the rule would downgrade that. The
    host arm gets the same answer by diffing two passes that BOTH carry the
    base patterns (:func:`_host_excluded_docnames`); ``discover()`` has already
    applied them to the mount, so they are read back from the project here.
    """
    excluded: dict[str, str] = {}
    follow_links = bool(app.config.mounts_follow_links)
    srcdir = Path(app.srcdir)
    for narrowed in state.narrowed_mounts:
        if narrowed.dir is None or not narrowed.dir.is_dir():
            continue
        before = _walked_relatives(
            narrowed, narrowed.excludes_before, follow_links, srcdir, app.project
        )
        after = _walked_relatives(
            narrowed, narrowed.excludes_after, follow_links, srcdir, app.project
        )
        for relative in sorted(before - after):
            docname = _docname_for(relative, suffixes)
            if docname is None:
                continue
            if is_host_excluded(app.project, relative):
                continue
            label = next(
                (
                    label
                    for label, authored in state.false_rules
                    if any(dialect.matches(p, relative) for p in authored)
                ),
                state.false_rules[0][0],
            )
            excluded[_join_mount(narrowed.mount_at, docname)] = label
    return excluded


def _walked_relatives(
    narrowed: _NarrowedMount,
    excludes: tuple[str, ...],
    follow_links: bool,
    srcdir: Path,
    project: Any,
) -> set[str]:
    """Mount-relative POSIX paths one walk configuration produces.

    Walked as ``discover()`` walks the mount (:func:`walk_mount`) — following
    the links it follows, and not the ones it does not — and its problems are
    dropped in silence: ``discover()`` has already reported them, once.
    """
    assert narrowed.dir is not None
    walk = walk_mount(
        narrowed.dir,
        include=narrowed.include,
        exclude=excludes,
        gitignore=narrowed.gitignore,
        follow_links=follow_links,
        srcdir=srcdir,
        host_excluded=lambda relative: is_host_excluded(project, relative),
    )
    return {path.relative_to(narrowed.dir).as_posix() for path in walk.files}


def _docname_for(relative: str, suffixes: tuple[str, ...]) -> str | None:
    """Strip the first matching registered suffix, as Sphinx core does.

    NFC-normalised, because Sphinx's ``found_docs`` is: ``Project.discover``
    runs every docname through ``path_stabilize``. The attribution diff's own
    inputs are NOT reliably NFC — on Linux ``get_matching_files`` yields the
    filename's literal bytes, so an NFD-named file (the form macOS filesystems
    hand out, and what a checkout made there can carry) keys the attribution
    set in NFD while the toctree warning's docname is NFC, and the downgrade
    silently misses. CI on Linux caught exactly that; the macOS measurement
    alone had suggested the normalisation came for free.
    """
    suffix = _match_suffix(relative, suffixes)
    if suffix is None or len(suffix) >= len(relative):
        return None
    return unicodedata.normalize("NFC", relative[: -len(suffix)])


def setup(app: Sphinx) -> dict[str, Any]:
    """Register the extension with Sphinx."""
    app.add_config_value("mounts", default=[], rebuild="env", types=(list,))
    app.add_config_value(
        "sources_from_toml",
        default=DEFAULT_TOML_FILENAME,
        rebuild="env",
        types=(str, type(None)),
    )
    # Deprecated spelling of the value above, still honoured. See
    # ``_resolve_toml_setting`` for the precedence rule and for why the rename
    # happened at all.
    app.add_config_value(
        "mounts_from_toml",
        default=DEFAULT_TOML_FILENAME,
        rebuild="env",
        types=(str, type(None)),
    )
    # Whether directory mounts follow directory symlinks, for mounts that come
    # from `conf.py`. When the TOML describes the walk its `[source]
    # follow_links` wins, and the decision is written back here; see
    # `_decide_follow_links`.
    app.add_config_value(
        "mounts_follow_links", default=False, rebuild="env", types=(bool,)
    )
    # Sphinx 7 only: read show_warning_types before the first handler that can warn
    app.connect("config-inited", mounts_logging.configure_warning_types, priority=0)
    # Priority is "lower = earlier"; the TOML loader must run before the
    # validator so that the TOML-derived list is what gets validated.
    app.connect("config-inited", _on_load_toml, priority=400)
    # 450 is the only slot that is after sphinx-needs' variant resolution (11),
    # after the mount tables are loaded (400) and before they are parsed (500).
    # See ``_on_load_variants``.
    app.connect("config-inited", _on_load_variants, priority=450)
    app.connect("config-inited", _on_config_inited, priority=500)
    app.connect("builder-inited", _on_builder_inited)
    # After ``_on_builder_inited``, because the docname derivation reads the
    # project's registered source suffixes.
    # Per BUILD, not per construction: `Sphinx.build()` may be called more
    # than once on one application, and each of those builds needs the filter.
    # `env-before-read-docs` fires every build, after the builder exists and
    # before any document is read.
    app.connect("env-before-read-docs", _on_install_variant_filter)
    # The emitting loggers are process-global and this application is not, so
    # the filter comes off when the build ends. Without it, the NEXT build in
    # the same process — sphinx-autobuild, a multi-project script, a test
    # harness — has its own genuine toctree warnings silenced and attributed
    # to a rule in a different project, with `_warncount` one lower.
    app.connect("build-finished", _on_remove_variant_filter)
    # A relative reference from a mounted page is resolved beside the page's recorded
    # path, `..` collapsed by string (sphinx-needs#2716): an instance override of
    # `env.relfn2path`, per build, installed before any document is read and removed
    # before the environment is pickled, and again when the build ends whatever
    # happened. See `sphinx_mounts.reference_lookup`.
    app.connect("env-before-read-docs", reference_lookup.on_env_before_read_docs)
    app.connect("env-updated", reference_lookup.on_env_updated)
    app.connect("build-finished", reference_lookup.on_build_finished)
    # Must run before the read phase: it is what makes an ``attach_to`` host
    # doc be re-read when a mount's set of wired entries changed, which is
    # the only way ``_on_doctree_read`` gets a chance to fix the wiring.
    app.connect("env-get-outdated", _on_env_get_outdated)
    # ``doctree-read`` priority 400 (< 500) places our toctree
    # mutation *before* Sphinx's TocTreeCollector.process_doc, so the
    # collector's pass sees the injected entries and includes them in
    # ``env.included`` — without that, Sphinx's ``toc.not_included``
    # consistency check would flag every mounted entry doc.
    app.connect("doctree-read", _on_doctree_read, priority=400)
    # The orphan marks for entries an out-of-range ``toctree_index`` left
    # unwired: recorded per host doc while it is read, kept like any per-doc env
    # data, and applied once every document is read — before Sphinx's
    # consistency check, which is what reads them.
    app.connect("env-purge-doc", _on_env_purge_doc)
    app.connect("env-merge-info", _on_env_merge_info)
    app.connect("env-updated", _on_env_updated)
    app.connect("env-check-consistency", _on_check_consistency)
    app.connect("env-check-consistency", _on_check_path_confinement)
    # Priority 100 (< 500): the eager theme handlers that read
    # ``page_source_suffix`` run at the default priority and must see the
    # logical value. See :func:`_on_html_page_context`.
    app.connect("html-page-context", _on_html_page_context, priority=100)
    app.connect("html-collect-pages", _on_html_collect_pages)

    return {
        "version": __version__,
        # This extension contributes to the pickled build environment, so it
        # must declare a version Sphinx can fold into ``env.version``:
        #
        # * ``env.project`` is an instance of our own ``_MountAwareProject``
        #   subclass, so the class reference is in ``environment.pickle`` and
        #   restoring the cache imports it by name;
        # * ``env-get-outdated`` persists the toctree-wiring signature as an
        #   env attribute (``_WIRING_SIGNATURE_ATTR``).
        #
        # Sphinx sums every extension's ``env_version`` into the value
        # ``BuildEnvironment.setup`` compares, so bumping this makes stale
        # ``.doctrees`` caches start a fresh env instead of being restored
        # into a shape their writer never produced. Bump it whenever what
        # this extension puts into the env changes — the pickled shape of
        # ``_MountAwareProject`` (see its ``__getstate__``) or the layout of
        # the wiring signature.
        #
        # 1 -> 2: the `[[source.variant_sources]]` reader changes **which
        # docnames the project produces**, so an environment written before it
        # existed describes a document set this version would not have built.
        # A stale `.doctrees` cache must start fresh rather than be restored
        # into a shape its writer never produced, which is why this is a
        # version bump and not just a config change: the config *values* do
        # converge on their own (both are `rebuild="env"`), but only for a
        # cache that already knows about the reader.
        #
        # 2 -> 3: `if` on a `[[source.mounts]]` entry, for the same reason and
        # two more that are specific to it. The reader changes which docnames
        # the project produces — a whole bundle at a time — so the first
        # sentence above transfers verbatim. Beyond that:
        #
        # * `_MountAwareProject` gained a field (`_gated_entry_docnames`), and
        #   the pickled shape of that class is named above as a bump trigger;
        # * the wiring signature is keyed on a mount's INDEX in the `mounts`
        #   config list, which is safe only while that confval really changes
        #   on a gating flip. It does — the gate lives in the value, as a key
        #   present on a gated table and stripped from a live one — but the
        #   coupling is one an environment written by a version that did not
        #   read the key cannot know about.
        #
        # 3 -> 4, one bump for two changes that shipped together (nothing was
        # released in between):
        #
        # * the env carries a new attribute, the per-host record of entries
        #   an out-of-range `toctree_index` left unwired
        #   (`_UNWIRED_ENTRIES_ATTR`). An environment written before it has no
        #   record, so an incremental build re-reading only an unwired entry
        #   doc would lose that entry's orphan mark until the host is re-read;
        # * a mount RECORDS its paths lexically (`..` collapsed, symlinks
        #   kept), so `_docname_to_path` / `_path_to_docname` hold different
        #   keys for a mount reached through a symlink, and the environment
        #   gains `sphinx_mounts_root_signature`, which an environment written
        #   before cannot carry — without the bump it would be read as "fresh"
        #   and a symlink repointed in between would go unnoticed.
        #   `_MountAwareProject` also gained two fields (the host's own
        #   exclusions, and the variant host-arm patterns kept out of them),
        #   and two more for following directory symlinks (the setting, and
        #   the links each walk followed, which join that root signature).
        #
        #   Still unreleased, so riding on the same bump: a relative reference from a
        #   mounted page is resolved beside the page's recorded path, `..` collapsed
        #   by string (sphinx-needs#2716). Nothing new is stored -- the override that
        #   does it is removed before the environment is pickled -- but on Sphinx 8.2
        #   and later the same page can read another file and record another
        #   dependency than an environment written before holds.
        "env_version": 4,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
