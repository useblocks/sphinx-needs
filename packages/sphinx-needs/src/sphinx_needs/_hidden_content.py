"""Looking through a hidden imported need's text for the generative directives (#2658).

A need :ref:`needimport <needimport>` creates is hidden by the directive's ``:hide:``,
or by its record's own ``hide``. Its content is then not parsed (unless
``needs_hidden_needs = "collapsed"``), and the text its ``pre_template`` and
``post_template`` render never is. A generative directive written there is lost all the
same, as it is in the content of a drawn imported need, where it is reported
(:mod:`sphinx_needs._imported_content`). So each text a drawn need would parse, and a
hidden one does not, is looked through for them instead:

- it is parsed with the parser a drawn need would parse it with, into a detached
  document of which nothing is kept, under the same imported-content context;
- each directive name is looked up as the page looks it up; the class of a generative
  directive (:func:`~sphinx_needs._imported_content.is_generative`) is returned as it
  is, so its own ``run`` refuses it first thing (a directive preset's sets its options
  and name, then its base refuses) and reports what a drawn need's content reports,
  where it reports it; every other directive is an inert stand-in, which runs
  nothing and parses no body, and every role is a no-op;
- only the generative directives' findings leave it: what else the parse would say
  (docutils' complaints about the markup, myst-parser's warnings) is a drawn need's
  alone, as before.

Nothing of the text is recorded in the build: the reStructuredText parser notes a label,
a target or a footnote on the detached document alone, and MyST is rendered by
myst-parser's docutils renderer told there is no Sphinx, so a labelled equation or a
glossary list notes nothing in a domain either.

So a directive is judged where it stands directly in the text. One written inside the
body of another directive that parses its body (``note``, ``only``), or in a file the
text includes, is not: only running that directive would reach it. MyST's ``{eval-rst}`` is no directive that
runs: myst-parser reads its body as reStructuredText where it stands, so a directive
there is judged.

A text in which no directive can be written is not parsed at all: a reStructuredText
directive is written ``.. <name>::``, a MyST one in a fence (```````, ``~~~`` or ``:::``)
or a block substitution (``{{ key }}``, with the project's delimiters) can expand to one.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from functools import cache
from types import SimpleNamespace
from typing import Any

from docutils import nodes
from docutils.parsers.rst import Directive, directives, languages, roles, states
from docutils.statemachine import StringList
from docutils.utils import new_document
from sphinx.util.logging import pending_logging

from sphinx_needs._imported_content import imported_content, in_import, is_generative
from sphinx_needs.need_content import ContentRoute

#: the findings that leave a look through: those of the generative directives
_FINDINGS = frozenset({"import_nested", "needimport"})

#: where a reStructuredText directive can start: an explicit markup start, and the
#: directive's name ended by its double colon later on the same line
_RST_DIRECTIVE = re.compile(r"\.\.\s.*::")
#: where a MyST directive can start, but a substitution: a fence of backticks or tildes
#: (``{name}``, a ``fence_as_directive`` name, or ``{eval-rst}``) or a colon fence
_MYST_FENCE = re.compile(r"```|~~~|:::")


def may_hold_directive(
    text: str, route: ContentRoute, substitution_start: str = "{"
) -> bool:
    """Whether a directive can be written in ``text`` read as ``route``.

    A reStructuredText directive starts ``.. <name>::`` on one line (after a list's
    bullet, say). A MyST one is a fence of backticks or tildes, a colon fence, or a block
    substitution, whose value is rendered where it stands: its opening delimiter
    (``substitution_start``, the first of ``myst_sub_delimiters``) written twice, as
    myst-parser's substitution plugin reads it. These are every route by which
    myst-parser resolves a directive (``render_directive`` from the two fences,
    ``run_directive`` from HTML, which is an image or an admonition, and
    ``MockRSTParser`` from ``{eval-rst}``, a fence) or renders more text
    (``nested_render_text``: a block substitution, a colon fence's container, a front
    matter's title, an attribution).
    """
    if route == "rst":
        return _RST_DIRECTIVE.search(text) is not None
    return _MYST_FENCE.search(text) is not None or substitution_start * 2 in text


def look_through(
    state: Any,
    parent: str,
    lines: Sequence[str],
    route: ContentRoute,
    *,
    on_page: bool,
    match_titles: bool,
) -> None:
    """Look through ``lines``, a text of the hidden need ``parent`` a ``needimport`` is
    creating, for the generative directives, and report each as its content would.

    :param state: The page's parser state.
    :param parent: The hidden need's id.
    :param lines: The lines a drawn need would parse: the text split as its route
        splits it.
    :param route: The parser a drawn need would parse it with.
    :param on_page: Whether a drawn need would parse it with the page's own parser (a
        MyST page's parser has the page's configuration), rather than with a parser
        declared for the record's markup.
    :param match_titles: Whether a drawn need would read a section title in it.
    """
    settings = state.document.settings
    if not lines or in_import(settings) is None:
        return
    source = "\n".join(lines)
    config = None if route == "rst" else _myst_config(state, on_page=on_page)
    substitution_start = config.sub_delimiters[0] if config is not None else "{"
    if not may_hold_directive(source, route, substitution_start):
        return
    # a copy of the page's settings, which carry the import (and Sphinx's env); and
    # docutils reports nothing of the detached document, whatever its level
    detached = copy.copy(settings)
    detached.report_level = 5
    detached.halt_level = 5
    document = new_document(state.document.get("source") or "", detached)
    with (
        _only_findings(),
        imported_content(detached, parent),
        _generative_directives_alone(),
    ):
        if route == "rst":
            _parse_rst(document, lines, match_titles=match_titles)
        else:
            _parse_myst(document, source, config)


class _Inert(Directive):
    """Stands in for a directive that is not generative: runs nothing, and parses no
    body."""

    def run(self) -> list[nodes.Node]:
        return []


def _no_role(*_args: Any, **_kwargs: Any) -> tuple[list[nodes.Node], list[Any]]:
    """Stands in for every role: does nothing."""
    return [], []


@contextmanager
def _generative_directives_alone() -> Generator[None]:
    """For the duration, a directive resolves as the page resolves it, a generative one
    to its own class and every other to :class:`_Inert`; and every role to a no-op."""
    outer_directive = directives.directive
    outer_role = roles.role

    def directive(name: str, language_module: Any, document: Any) -> Any:
        cls, messages = outer_directive(name, language_module, document)
        if cls is None or is_generative(cls):
            return cls, messages
        return _Inert, messages

    def role(name: str, language_module: Any, lineno: int, reporter: Any) -> Any:
        function, messages = outer_role(name, language_module, lineno, reporter)
        return (None if function is None else _no_role), messages

    directives.directive = directive  # ty: ignore[invalid-assignment]
    roles.role = role  # ty: ignore[invalid-assignment]
    try:
        yield
    finally:
        directives.directive = outer_directive
        roles.role = outer_role


@contextmanager
def _only_findings() -> Generator[None]:
    """The log of the duration, held back and then given on with only the generative
    directives' findings in it."""
    with pending_logging() as held:
        try:
            yield
        finally:
            held.buffer[:] = [
                record
                for record in held.buffer
                if getattr(record, "type", None) == "needs"
                and getattr(record, "subtype", None) in _FINDINGS
            ]


def _parse_rst(
    document: nodes.document, lines: Sequence[str], *, match_titles: bool
) -> None:
    """Run the reStructuredText parser on ``lines``, into ``document``: the nested
    state machine a need's content is parsed with, and a memo with the fields
    ``RSTStateMachine.run`` gives its own."""
    inliner = states.Inliner()
    inliner.init_customizations(document.settings)
    memo = SimpleNamespace(
        document=document,
        reporter=document.reporter,
        language=languages.get_language(
            document.settings.language_code, document.reporter
        ),
        title_styles=[],
        section_level=0,
        section_bubble_up_kludge=False,
        inliner=inliner,
    )
    block = StringList(list(lines), source=document.get("source") or "")
    machine = states.NestedStateMachine(states.state_classes, "Body")
    try:
        machine.run(block, 0, memo=memo, node=document, match_titles=match_titles)
    finally:
        machine.unlink()


def _myst_config(state: Any, *, on_page: bool) -> Any:
    """The MyST configuration a drawn need's text is read with: the page's (its
    front matter applied) where the page's parser reads it, else the project's."""
    renderer = getattr(state, "_renderer", None)
    if on_page and renderer is not None:
        return renderer.md_config
    return state.document.settings.env.myst_config


@cache
def _detached_renderer() -> type[Any]:
    """myst-parser's docutils renderer, told there is no Sphinx: a Sphinx renderer
    notes what it renders in the build (a labelled equation in the math domain, a
    glossary list's terms in the standard domain, the page's metadata), and a look
    through records nothing. Every directive and role is still looked up as the page
    looks it up."""
    # myst-parser is an optional dependency, and not in the type-checking environment
    from myst_parser.mdit_to_docutils.base import (  # ty: ignore[import-not-found]
        DocutilsRenderer,
    )

    class DetachedRenderer(DocutilsRenderer):  # type: ignore[misc,valid-type]
        @property
        def sphinx_env(self) -> None:
            return None

    return DetachedRenderer


def _parse_myst(document: nodes.document, source: str, config: Any) -> None:
    """Render ``source`` as MyST, into ``document``, recording nothing in the build."""
    from myst_parser.parsers.mdit import (  # ty: ignore[import-not-found]
        create_md_parser,
    )

    md = create_md_parser(config, _detached_renderer())
    renderer = md.renderer
    renderer.setup_render(
        {**md.options, "document": document, "current_node": document}, {}
    )
    renderer.nested_render_text(source, 0)
