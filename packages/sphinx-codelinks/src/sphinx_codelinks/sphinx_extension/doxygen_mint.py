"""Needs from Doxygen comments in a build: one plan per codelinks project and build.

The plan (:func:`~sphinx_codelinks.analyse.doxygen_plan.plan`) is a function of a
project's whole **universe** -- every file its ``source_discover`` finds, as a
``src-trace`` without ``:file:`` or ``:directory:`` would discover them -- never of the
scope of one directive: a derived ID, a pairing and a group's members must not depend on
how the directives slice the project. So every ``src-trace`` of a project with
``get_doxygen_needs`` on needs the same plan, and creates the planned needs whose site
file it discovered itself.

**Once per project, build and process.** :func:`project_plan` computes a project's plan
the first time a directive asks for it and keeps it, with the universe it was made from,
in memory (:data:`_PLANS`, keyed by the environment, emptied at ``env-before-read-docs``
by :func:`reset_plans`). Only the plan is kept, never the analysis: its records hold
tree-sitter nodes, and the trees of a whole project would stay in memory for the build.
Under ``-j N`` Sphinx reads each chunk of documents in a process forked from the main
one, which reads none itself: each such process computes the plan of a project at most
once, the first time one of its documents needs it. A directive whose own scope is the
universe lends its analysis, so a project traced by one whole-project directive is
analysed once, as before.

**The universe is a dependency of every such directive.** Each one notes every universe
file (and every other file the universe's analysis read, such as a compilation
database's includer) as a dependency of its document, and records a scope of the whole
project (``rediscovery.ScopeRecord``), so a file edited, removed or added anywhere in the
project reads every document holding one of its directives again.

**The plan's findings are reported once per project** (:func:`report_plan_findings`):
each directive keeps them in its scope record, and at ``env-updated`` -- in the main
process, after the workers' records are merged -- those of the documents read in the
build are reported, each once, whichever and however many documents hold the project's
directives.
"""

from __future__ import annotations

import weakref
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.config import Config as _SphinxConfig
from sphinx.environment import BuildEnvironment
from sphinx.util import logging

from sphinx_codelinks.analyse.analyse import BuiltinHeaderWarnings, SourceAnalyse
from sphinx_codelinks.analyse.doxygen_plan import (
    Plan,
    PlannedNeed,
    plan,
    universe_files,
)
from sphinx_codelinks.analyse.references import _relative_posix
from sphinx_codelinks.config import (
    CodeLinksConfig,
    CodeLinksProjectConfigType,
    declared_need_fields,
)
from sphinx_codelinks.source_discover.config import (
    COMMENT_FILETYPE,
    SourceDiscoverConfig,
)
from sphinx_codelinks.source_discover.source_discover import IncludeGlobs
from sphinx_codelinks.sphinx_extension.project_analysis import prepare_analyse_config
from sphinx_codelinks.sphinx_extension.rediscovery import (
    Fingerprint,
    build_output_dirs,
    discover_scope,
    files_fingerprint,
    header_units_store,
    purged_documents,
    scope_store,
)
from sphinx_needs.config import NeedsSphinxConfig

logger = logging.getLogger(__name__)

UNKNOWN_TYPE = "doxygen_unknown_type"
"""The warning about planned needs of a type the build does not declare."""

REFUSED = "doxygen_need"
"""The warning about a planned need Sphinx-Needs refuses (an ID ``needs_id_regex``
rejects, say)."""

UNCLAIMED_MARKUP = "doxygen_markup"
"""The warning that the project cannot parse reStructuredText content, so the Doxygen
needs' content was parsed as the page's markup (once per directive)."""

UNDISCOVERED = "doxygen_undiscovered"
"""The warning about a ``:file:`` that ``source_discover`` does not find, so that its
Doxygen comments make no needs (once per directive)."""


@dataclass(frozen=True)
class ProjectPlan:
    """A project's plan, and the universe it was made from."""

    plan: Plan
    universe: tuple[Path, ...]
    """Every file of the universe, resolved, in discovery order."""
    fingerprint: Fingerprint
    """The universe's files, relative to ``src_dir``, with their modification times
    and sizes: the whole-project scope a directive records."""
    dependencies: tuple[Path, ...]
    """The files besides the universe its analysis read (``SourceAnalyse.
    dependencies``), sorted."""


#: each build's plans in this process, by project: filled by the first directive of a
#: project that needs one, emptied at ``env-before-read-docs`` (:func:`reset_plans`); in
#: memory only, so never pickled, and a ``-j N`` worker starts from the main process'
#: empty one
_PLANS: weakref.WeakKeyDictionary[BuildEnvironment, dict[str, ProjectPlan]] = (
    weakref.WeakKeyDictionary()
)


def reset_plans(env: BuildEnvironment) -> None:
    """Forget the plans of an earlier build (``env-before-read-docs``)."""
    _PLANS[env] = {}


def declared_need_types(sphinx_config: _SphinxConfig) -> dict[str, str]:
    """Each need type the build declares, mapped to its ``prefix``: the configured
    ``needs_types`` (Sphinx-Needs' defaults when none are), then those added from code.

    Complete from ``config-inited`` priority 12 on, where Sphinx-Needs resolves the
    configured types.
    """
    return {
        need_type["directive"]: need_type.get("prefix", "")
        for need_type in NeedsSphinxConfig(sphinx_config).types
    }


def _analyse_universe(
    app: Sphinx,
    codelinks_config: CodeLinksConfig,
    project: str,
    project_config: CodeLinksProjectConfigType,
    src_dir: Path,
    universe: Sequence[Path],
) -> SourceAnalyse:
    """The analysis the plan reads, of every universe file, with nothing logged.

    Its warnings are not reported: each file's are the directives' that discover it,
    as without Doxygen needs, so a file no directive traces warns of nothing. It reads
    the Doxygen comments, the definitions, the multi-line needs (whose rows are no line
    of a Doxygen block) and the reference markers (which leave a block's body) as the
    directives do, and no one-line need, which changes nothing the plan reads.
    """
    config = replace(
        prepare_analyse_config(
            app.confdir,
            codelinks_config,
            project_config,
            src_dir=src_dir,
            src_files=universe,
        ),
        get_oneline_needs=False,
    )
    with logging.suppress_logging():
        analysis = SourceAnalyse(
            config,
            name=project,
            # its own: a warning it is not allowed to give stays to give for the others
            builtin_header_warnings=BuiltinHeaderWarnings(),
            unit_memo=header_units_store(app.env),
        )
        analysis.run(log_summary=False)
    return analysis


# @Plan a project's Doxygen needs once per build, IMPL_DOXYGEN_MINT_2, impl, [FE_DOXYGEN_NEEDS]
def project_plan(
    app: Sphinx,
    codelinks_config: CodeLinksConfig,
    project: str,
    project_config: CodeLinksProjectConfigType,
    src_dir: Path,
    *,
    whole: tuple[Sequence[Path], SourceAnalyse] | None = None,
) -> ProjectPlan:
    """The plan of ``project``'s universe, computed once per build and process.

    :param app: The application.
    :param codelinks_config: The codelinks configuration.
    :param project: The project's name.
    :param project_config: Its configuration, ``get_doxygen_needs`` on.
    :param src_dir: Its source directory, resolved.
    :param whole: The files and the analysis of a directive whose scope is the whole
        project: they are the universe and its analysis, so nothing is analysed again.
    :return: The plan, from memory when this process made it already in this build.
    """
    memo = _PLANS.setdefault(app.env, {})
    known = memo.get(project)
    if known is not None:
        return known
    if whole is not None:
        universe, analysis = list(whole[0]), whole[1]
    else:
        discover_config = project_config["source_discover_config"]
        universe = discover_scope(
            src_dir,
            discover_config,
            "directory",
            "./",
            exclude=build_output_dirs(app, parents=not discover_config.gitignore),
            # the directives warn about the files they discover
            warn=False,
        )
        analysis = _analyse_universe(
            app, codelinks_config, project, project_config, src_dir, universe
        )
    planned = plan(
        universe_files(
            analysis.doxygen_blocks, analysis.definitions, src_dir, universe
        ),
        analysis.analyse_config.doxygen_needs_config,
        declared_need_types(app.config),
        declared_need_fields(app.config),
    )
    made = ProjectPlan(
        planned,
        tuple(universe),
        files_fingerprint(universe, src_dir),
        tuple(sorted(analysis.dependencies)),
    )
    memo[project] = made
    return made


def finding_locations(
    planned: Plan, src_dir: Path, root: Path
) -> tuple[tuple[str, str, str], ...]:
    """The plan's findings as ``(code, location, message)``, each located at its
    ``path:line`` relative to ``root`` (the git root, else ``src_dir``), as the
    analysis' warnings are; a finding about the configuration (its ``path`` empty, a
    glob key that selects no file) at ``""``, no location."""
    return tuple(
        (
            finding.code,
            f"{_relative_posix(src_dir / finding.path, root)}:{finding.row + 1}"
            if finding.path
            else "",
            finding.message,
        )
        for finding in planned.findings
    )


def report_plan_findings(_app: Sphinx, env: BuildEnvironment) -> list[str]:
    """Report the plan findings of every project a document read in this build traces,
    each once (``env-updated``): ``codelinks.doxygen_duplicate_group`` and
    ``codelinks.doxygen_duplicate_id``, the code leading the message, by project, in
    the plan's order. Writes no document."""
    store = scope_store(env)
    found: dict[str, dict[tuple[str, str, str], None]] = {}
    for docname in sorted(purged_documents(env) & store.keys()):
        for scope in store[docname]:
            for finding in scope.findings:
                found.setdefault(scope.project, {})[finding] = None
    for project in sorted(found):
        for code, location, message in found[project]:
            logger.warning(
                f"{code}: {message}"
                if location
                else f"{code}: project {project!r}: {message}",
                type="codelinks",
                subtype=code,
                location=location or None,
            )
    return []


def undiscovered_reason(
    path: Path, src_dir: Path, discover_config: SourceDiscoverConfig
) -> str:
    """Why ``source_discover`` does not find the file ``path`` (below ``src_dir``),
    for the ``codelinks.doxygen_undiscovered`` warning: its extension is not of the
    project's ``comment_type``; ``include`` or ``exclude`` leaves it out (matched as the
    walk matches them, :class:`~sphinx_codelinks.source_discover.source_discover.
    IncludeGlobs`); else an ignore file or the build's output directory does."""
    comment_type = discover_config.comment_type
    if path.suffix.lower().removeprefix(".") not in COMMENT_FILETYPE.get(
        comment_type, ()
    ):
        return f"its extension is not one of comment_type {comment_type!r}'s"
    selected = IncludeGlobs(
        [
            *discover_config.include,
            *(f"!{pattern}" for pattern in discover_config.exclude or ()),
        ]
    ).selects(_relative_posix(path, src_dir))
    if not selected:
        return "include or exclude leaves it out"
    return (
        "a .gitignore or .ignore file, or the build's output directory, leaves it out"
    )


def unknown_type_message(need_type: str, count: int) -> str:
    """The ``codelinks.doxygen_unknown_type`` message (after its code) for ``count``
    planned needs of the undeclared ``need_type``: they are not created, and the plan
    left out the implementation and membership links to them."""
    if count == 1:
        return (
            f"need type {need_type!r} is not declared in [needs.types]; its 1 Doxygen "
            "need is not created, and the implementation and membership links to it "
            "are dropped"
        )
    return (
        f"need type {need_type!r} is not declared in [needs.types]; its {count} "
        "Doxygen needs are not created, and the implementation and membership links "
        "to them are dropped"
    )


def unknown_types(
    needs: Sequence[PlannedNeed], types: Collection[str]
) -> dict[str, int]:
    """Each type of ``needs`` that is not one of ``types``, with how many of ``needs``
    have it, in the order the types first appear."""
    unknown: dict[str, int] = {}
    for need in needs:
        if need.type not in types:
            unknown[need.type] = unknown.get(need.type, 0) + 1
    return unknown
