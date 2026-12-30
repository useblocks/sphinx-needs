"""Depth 1, only declared inputs, and only files of the page's root (contract §7.10).

Refusal happens during the REAL parse of a template's output, keyed on the inserted
lines: every line a template inserts carries the directive's own ``(source, line)``, and
nested bodies inherit it, so a directive lookup is on output exactly when the document's
current position is one a template inserted (or while output of the other markup is
parsed, which happens synchronously). A refused directive renders nothing and is
reported; the rest of the output renders.

A file is judged on the NODES the output becomes (:func:`._files.judge`), as soon as they
are parsed: after every nested parse, after every parse of a whole text, on what each
directive of the output returns, and once more before Sphinx collects the page's files. The
last alone is too late: a need's node is copied while the need is created.

Two lookups are wrapped, once per process: docutils' (``directives.directive``) and, around
it, Sphinx's, which answers for the directives of a domain (``need:req``, ``py:function``)
without asking docutils. They are inert outside template output, as the wrappers of the two
parses are.
"""

from __future__ import annotations

import contextlib
import functools
from collections.abc import Callable, Generator, Iterable
from contextvars import ContextVar
from typing import Any

from docutils import nodes
from docutils.parsers.rst import Directive, directives
from docutils.parsers.rst.states import RSTState, RSTStateMachine
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment
from sphinx.util.docutils import sphinx_domains

from ._files import Output, judge, refuses
from ._log import at, warn

#: ``env.temp_data`` key: ``{(source, line): Output}`` for the lines a template inserted and
#: the page's parse has not left yet (:func:`_leave_output`).
LINES = "ub_directives_lines"
#: The output being parsed synchronously (cross-markup, MyST).
ACTIVE: ContextVar[Output | None] = ContextVar("ub_directives_active", default=None)
#: Set while output is parsed only to see its structure: every directive is inert.
INERT: ContextVar[bool] = ContextVar("ub_directives_inert", default=False)
#: Set while a lookup is judged, so that the one inside it is not judged as well.
LOOKING: ContextVar[bool] = ContextVar("ub_directives_looking", default=False)
#: Set while this package notes its own dependencies.
OWN: ContextVar[bool] = ContextVar("ub_directives_own", default=False)

#: The directives that always read outside content.
ALWAYS = frozenset(
    {
        "autoattribute",
        "autoclass",
        "autodata",
        "autodecorator",
        "autoexception",
        "autofunction",
        "automethod",
        "automodule",
        "autoproperty",
        "include",
        "literalinclude",
        "needimport",
        "needservice",
        "src-trace",
    }
)
#: sphinx-test-reports' directives (they read a report file).
TEST_REPORTS = frozenset(
    {"test-file", "test-suite", "test-case", "test-report", "test-results", "test-env"}
)
#: The directives that read outside content with one of these options.
WITH_OPTION = {
    "csv-table": ("file", "url"),
    "raw": ("file", "url"),
    "needreport": ("template",),
}
#: The directives that read a file when given an argument.
WITH_ARGUMENT = frozenset({"graphviz", "mermaid", "plantuml", "uml"})
#: A need directive's options that read a template.
NEED_TEMPLATE_OPTIONS = ("template", "pre_template", "post_template", "jinja_content")

#: What a preset's class carries (set by ``_presets``): its base's name, the option keys
#: it merges in (defaults and forced), and whether it supplies a default argument.
PRESET_BASE = "ub_directives_base"
PRESET_KEYS = "ub_directives_preset_keys"
PRESET_ARGUMENT = "ub_directives_preset_argument"

#: The marker a template directive's class carries.
TEMPLATE_MARKER = "ub_directives_template"


def active_output(document: Any) -> Output | None:
    """The output ``document`` is parsing right now, if any."""
    output = ACTIVE.get()
    if output is not None:
        return output
    env = getattr(getattr(document, "settings", None), "env", None)
    if env is None:
        return None
    lines = env.temp_data.get(LINES)
    if not lines:
        return None
    key = (
        getattr(document, "current_source", None),
        getattr(document, "current_line", None),
    )
    found = lines.get(key)
    return found if isinstance(found, Output) else None


def _leave_output(document: Any) -> None:
    """Forget the inserted lines: the page itself writes the directive being looked up, and
    text is read in order, so all output before it has been read. A file the page includes
    a second time then has its uses on lines that are the page's again."""
    env = getattr(getattr(document, "settings", None), "env", None)
    if env is not None and env.temp_data.get(LINES):
        env.temp_data[LINES].clear()


@contextlib.contextmanager
def parsing(output: Output) -> Generator[None]:
    """Mark ``output`` as being parsed synchronously."""
    token = ACTIVE.set(output)
    try:
        yield
    finally:
        ACTIVE.reset(token)


@contextlib.contextmanager
def inert() -> Generator[None]:
    """Make every directive inert: parsed, never run, so a structural look at output
    (does it hold a heading?) has no side effect -- no need is made, no file is read."""
    token = INERT.set(True)
    try:
        yield
    finally:
        INERT.reset(token)


@contextlib.contextmanager
def own() -> Generator[None]:
    """Mark this package's own dependency notes (the backstop ignores them)."""
    token = OWN.set(True)
    try:
        yield
    finally:
        OWN.reset(token)


class _AnyOptions(dict[str, Callable[[str], Any]]):
    """An option spec accepting every option, as raw text (docutils passes ``None`` for an
    option written without a value, which the identity returns as is)."""

    def __bool__(self) -> bool:
        return True

    def __getitem__(self, key: str) -> Callable[[str], Any]:
        return lambda text: text

    def __contains__(self, key: object) -> bool:
        return True


class _Inert(Directive):
    optional_arguments = 99
    final_argument_whitespace = True
    has_content = True
    option_spec = _AnyOptions()

    def run(self) -> list[nodes.Node]:
        # one inline placeholder: a substitution definition (whose directive this may be)
        # needs some content to be one, and the structural look must see it (§7.9)
        return [nodes.inline("", "inert")]


#: Directives whose body is not markup: the structural pass never reads their body as a
#: page would (title-like text in a code-block is no title, §7.8).
LITERAL_BODIES = frozenset(
    {
        "code-block",
        "code",
        "sourcecode",
        "code-cell",
        "literalinclude",
        "highlight",
        "math",
        "raw",
        "csv-table",
        "parsed-literal",
        "graphviz",
        "digraph",
        "graph",
        "mermaid",
        "plantuml",
        "uml",
        "needuml",
        "needarch",
        "doctest",
        "testcode",
        "testoutput",
        "productionlist",
        "ub-template",
        "jinja",
        "eval-rst",
    }
)


def _known_markup(name: str, cls: type[Directive] | None, language_module: Any) -> bool:
    """Whether the structural pass reads a directive's body as markup: a directive some
    loaded extension registers, that is no template directive and has no literal body."""
    if cls is None or getattr(cls, TEMPLATE_MARKER, False):
        return False
    lower, _merged, _argument = canonical(name, cls, language_module)
    return lower not in LITERAL_BODIES


def parses_body(name: str, app: Any) -> bool:
    """:func:`_known_markup` for a MyST fence name, looked up the way Sphinx would."""
    from ._presets import lookup

    found = lookup(app, name)
    return found is not None and _known_markup(name, found[0], None)


class _InertParsing(Directive):
    """An inert directive that reads its body as markup, so the structural pass finds a
    section title inside a ``note`` (or any container) the output writes (§7.8)."""

    optional_arguments = 99
    final_argument_whitespace = True
    has_content = True
    option_spec = _AnyOptions()

    def run(self) -> list[nodes.Node]:
        if type(self.state).__name__ == "SubstitutionDef":
            # a substitution definition takes inline content only (§7.9 must still see it)
            return [nodes.inline("", "inert")]
        holder = nodes.container()
        self.state.nested_parse(
            self.content, self.content_offset, holder, match_titles=True
        )
        return [holder]


def _refuser(name: str, use: str, code: str, why: str) -> type[Directive]:
    class Refused(Directive):
        optional_arguments = 99
        final_argument_whitespace = True
        has_content = True
        option_spec = _AnyOptions()

        def run(self) -> list[nodes.Node]:
            warn(code, use, why.format(name=name), location=at(self))
            return []

    return Refused


def _conditional(
    real: type[Directive] | None,
    name: str,
    use: str,
    refused: Callable[[Directive], bool],
) -> type[Directive]:
    """``real``, refused when ``refused(self)``; a directive no extension provides is
    the unknown directive it would have been."""
    base = real if real is not None else Directive
    attrs: dict[str, Any] = {}
    if real is None:
        attrs.update(
            optional_arguments=99,
            final_argument_whitespace=True,
            has_content=True,
            option_spec=_AnyOptions(),
        )

    def run(self: Directive) -> list[nodes.Node]:
        if refused(self):
            warn(
                "template_output_reads_file",
                use,
                f"the rendered text holds a {name!r} directive that reads a file; a "
                "template's output reads only what the template declares",
                location=at(self),
            )
            return []
        if real is None:
            error = self.state_machine.reporter.error(
                f'Unknown directive type "{name}".', line=self.lineno
            )
            return [error]
        return list(real.run(self))

    attrs["run"] = run
    cls = type(f"Conditional_{name}", (base,), attrs)
    assert issubclass(cls, Directive)
    return cls


def _is_need_type(name: str) -> bool:
    """Whether ``name`` (as Sphinx looks a directive up, in lower case) is a need type's
    directive, bare or ``need:``-qualified, by sphinx-needs' public ``get_need_types``. The build's application is the
    one templates registered with, never the deprecated ``env.app``."""
    from ._templates import APP

    app = APP[-1] if APP else None
    if app is None or "sphinx_needs" not in app.extensions:
        return False
    from sphinx_needs.api import get_need_types

    # a need type is also written ``need:<type>`` (sphinx-needs' ``need`` domain)
    return name.removeprefix("need:") in get_need_types(app)


def test_report_names(env: Any) -> frozenset[str]:
    """The sphinx-test-reports directives of this project (§7.10): with the extension
    loaded, the names it is configured to register; else its defaults."""
    config = getattr(env, "config", None)
    configured: set[str] = set()
    for confval in ("tr_file", "tr_suite", "tr_case"):
        value = getattr(config, confval, None) if config is not None else None
        first = value[0] if isinstance(value, list | tuple) and value else None
        if isinstance(first, str):
            configured.add(first.lower())
    if not configured:
        return TEST_REPORTS
    return frozenset({"test-report", "test-results", "test-env", *configured})


def canonical(
    name: str, cls: type[Directive] | None, language_module: Any
) -> tuple[str, frozenset[str], bool]:
    """The name a lookup of ``name`` is judged by, the option keys a preset merges in, and
    whether it supplies an argument (§7.10): a preset is judged as its BASE written with its
    merged options; a localized docutils name as the directive it translates."""
    lower = name.lower()
    base = getattr(cls, PRESET_BASE, None) if cls is not None else None
    if isinstance(base, str):
        keys = getattr(cls, PRESET_KEYS, None)
        merged: frozenset[str] = frozenset(
            str(k) for k in (keys if isinstance(keys, frozenset) else ())
        )
        return str(base).lower(), merged, getattr(cls, PRESET_ARGUMENT, False) is True
    table = getattr(language_module, "directives", None)
    translated = table.get(lower) if isinstance(table, dict) else None
    if isinstance(translated, str):
        lower = translated
    return lower, frozenset(str(k) for k in ()), False


def _refusal(
    name: str,
    cls: type[Directive] | None,
    use: str,
    language_module: Any = None,
    env: Any = None,
) -> type[Directive] | None:
    """The class a lookup of ``name`` on output of ``use`` resolves to, or ``None`` when
    the directive is allowed."""
    if cls is not None and getattr(cls, TEMPLATE_MARKER, False):
        return _refuser(
            name.lower(),
            use,
            "template_nested_expansion",
            "the rendered text holds a {name!r} directive; a template's output is not "
            "expanded again",
        )
    lower, merged, argument = canonical(name, cls, language_module)
    shown = name.lower()
    if lower in ALWAYS or lower in test_report_names(env):
        return _refuser(
            shown,
            use,
            "template_output_reads_file",
            "the rendered text holds a {name!r} directive that reads a file; a "
            "template's output reads only what the template declares",
        )

    def has(d: Directive, keys: Iterable[str]) -> bool:
        return any(k in d.options or k in merged for k in keys)

    if lower in WITH_OPTION:
        keys = WITH_OPTION[lower]
        return _conditional(cls, shown, use, lambda d: has(d, keys))
    if lower in WITH_ARGUMENT:
        return _conditional(
            cls,
            shown,
            use,
            lambda d: argument or bool(d.arguments and d.arguments[0].strip()),
        )
    if _is_need_type(lower):
        # the need directive matches its options ignoring case (MyST keeps the written
        # case), so a ``:Template:`` reads a file as ``:template:`` does
        return _conditional(
            cls,
            shown,
            use,
            lambda d: any(
                k.lower() in NEED_TEMPLATE_OPTIONS for k in (*d.options, *merged)
            ),
        )
    return None


def _scoped(cls: type[Directive], output: Output, *, video: bool) -> type[Directive]:
    """``cls``, run with ``output`` marked active: a directive of the output runs after the
    output's lines are read (the state machine has read ahead into docutils' padding by
    then), so the dependency backstop learns the use from the run, not the position. What
    it returns is judged here, where every node of it is known to be output."""

    def run(self: Directive) -> Any:
        with parsing(output):
            if video and refuses_video(self):
                return []
            returned = cls.run(self)
        if not isinstance(returned, list):
            return returned
        kept = judge(returned, self.state.document.settings.env, output)
        if returned and not kept and type(self.state).__name__ == "SubstitutionDef":
            # a definition that says nothing, not a broken one
            return [nodes.inline("", "")]
        return kept

    scoped = type(cls.__name__, (cls,), {"run": run})
    assert issubclass(scoped, Directive)
    return scoped


def refuses_video(directive: Directive) -> bool:
    """Whether ``directive``, a ``video`` with the values it will run with, is output that
    names a file the output may not publish. (sphinxcontrib-video registers its files while
    it runs, so its node comes too late. The poster is a link there, and a picture in
    ubCode.)"""
    output = ACTIVE.get()
    if output is None:
        return False
    env = directive.state.document.settings.env
    files = [refuses(output, name, env, image=False) for name in directive.arguments]
    poster = directive.options.get("poster")
    files.append(bool(poster) and refuses(output, str(poster), env, image=True))
    return any(files)


def _judged_lookup(
    lookup: Callable[[str, Any, Any], tuple[Any, list[Any]]],
    name: str,
    language_module: Any,
    document: Any,
) -> tuple[Any, list[Any]]:
    """What ``lookup`` finds for ``name``: as it is on the page's own text, and on output
    refused, or run as a part of it."""
    if LOOKING.get():
        return lookup(name, language_module, document)
    token = LOOKING.set(True)
    try:
        cls, messages = lookup(name, language_module, document)
    finally:
        LOOKING.reset(token)
    if INERT.get():
        known = _known_markup(name, cls, language_module)
        return (_InertParsing if known else _Inert), []
    output = active_output(document)
    if output is None:
        _leave_output(document)
        return cls, messages
    env = getattr(getattr(document, "settings", None), "env", None)
    refused = _refusal(name, cls, output.use, language_module, env)
    if refused is not None:
        return refused, []
    if cls is None:
        return None, messages
    # a preset of ``video`` asks for itself, with its values merged in
    video = name.lower() == "video" and not hasattr(cls, PRESET_BASE)
    return _scoped(cls, output, video=video), messages


def _judge_children(node: Any, state: Any) -> None:
    """Judge what was parsed into ``node``: all of it, while output is parsed."""
    document = getattr(state, "document", None)
    env = getattr(getattr(document, "settings", None), "env", None)
    if env is not None:
        judge_children(node, env, ACTIVE.get())


def judge_children(node: nodes.Element, env: Any, output: Output | None = None) -> None:
    """Judge the children of ``node``, in place."""
    kept = judge(node.children, env, output)
    if len(kept) != len(node.children) or any(
        a is not b for a, b in zip(kept, node.children, strict=True)
    ):
        node.children = []
        node.extend(kept)


def judge_page(app: Sphinx, doctree: nodes.document) -> None:
    """``doctree-read``, before Sphinx's collectors (priority 500): what a transform made of
    a directive's node since the page was parsed."""
    judge_children(doctree, app.env)


def install() -> None:
    """Wrap the directive lookup and the two parses (once per process), and the dependency
    note."""
    original = directives.directive
    if getattr(original, TEMPLATE_MARKER, False):
        return

    nested_parse: Any = RSTState.nested_parse

    def titled_nested_parse(self: Any, *args: Any, **kwargs: Any) -> Any:
        # the structural pass (§7.8): every nested body may hold titles, so a title in a
        # block quote or a list item is a section node rather than a complaint
        if INERT.get():
            if len(args) >= 4:
                args = (*args[:3], True, *args[4:])
            else:
                kwargs["match_titles"] = True
            return nested_parse(self, *args, **kwargs)
        offset = nested_parse(self, *args, **kwargs)
        node = args[2] if len(args) >= 3 else kwargs.get("node")
        _judge_children(node if node is not None else self.state_machine.node, self)
        return offset

    RSTState.nested_parse = titled_nested_parse  # type: ignore[method-assign]

    run: Any = RSTStateMachine.run

    def judged_run(
        self: Any, input_lines: Any, document: Any, *args: Any, **kw: Any
    ) -> Any:
        # a whole text: the page, output of the other markup, or an ``{eval-rst}`` of a
        # Markdown page, whose nodes may join a need's body
        run(self, input_lines, document, *args, **kw)
        if not INERT.get():
            _judge_children(document, self)

    RSTStateMachine.run = judged_run  # type: ignore[method-assign]

    def directive(
        name: str, language_module: Any, document: Any
    ) -> tuple[Any, list[Any]]:
        return _judged_lookup(original, name, language_module, document)

    setattr(directive, TEMPLATE_MARKER, True)
    setattr(directives, "directive", directive)  # noqa: B010 - the stubs type it narrowly

    in_domains: Any = sphinx_domains.directive

    def domain_directive(
        self: Any, directive_name: str, language_module: Any, document: Any
    ) -> tuple[Any, list[Any]]:
        lookup = functools.partial(in_domains, self)
        return _judged_lookup(lookup, directive_name, language_module, document)

    sphinx_domains.directive = domain_directive  # type: ignore[method-assign]

    note = BuildEnvironment.note_dependency

    def note_dependency(
        self: BuildEnvironment, filename: Any, *args: Any, **kwargs: Any
    ) -> None:
        note(self, filename, *args, **kwargs)
        if OWN.get():
            return
        output = ACTIVE.get()
        if output is not None:
            warn(
                "template_reads_dependency",
                output.use,
                f"a directive in the rendered text read {filename}, which the template "
                "did not declare; this is the project's responsibility (only a Sphinx "
                "build runs such a directive)",
                location=self.docname,
            )

    BuildEnvironment.note_dependency = note_dependency  # type: ignore[method-assign]
