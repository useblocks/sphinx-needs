"""Depth 1, only declared inputs, and only files of the page's root (contract §7.10).

Output is parsed SYNCHRONOUSLY, in the page's markup and in the other one, under
:data:`ACTIVE`: whatever is looked up or parsed meanwhile is output, whatever source and
line it carries. A directive that output may not hold is refused at its LOOKUP, during the
real parse; it renders nothing and is reported, and the rest of the output renders. A file is
judged on the NODES the output becomes (:func:`._files.judge`).

What :func:`install` wraps, once per process, each inert outside output:

- docutils' directive lookup, for the refusal;
- Sphinx's directive lookup around it, which answers for the directives of a domain
  (``need:req``, ``py:function``) without asking docutils;
- ``RSTState.nested_parse``, for the nodes: a need's node is COPIED while the need is
  created, and ``needextract`` publishes from the copy, so a check once the output is parsed
  is too late. (In Markdown every nested render of the output is judged by
  :func:`._templates._pinned` in the same way.) It also lets the structural pass find titles;
- ``BuildEnvironment.note_dependency``, for the report of a directive neither tool knows.

One road is left once the page is parsed: a picture that a transform makes of a node the
output holds. :class:`Parsed` notes what the page holds before any transform runs;
:class:`Made`, and :func:`judge_page` before Sphinx's collectors, judge the rest.
"""

from __future__ import annotations

import contextlib
import functools
import operator
import os
from collections.abc import Callable, Generator, Iterable
from contextvars import ContextVar
from typing import Any

from docutils import nodes
from docutils.parsers.rst import Directive, directives
from docutils.parsers.rst.states import RSTState
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment
from sphinx.transforms import SphinxTransform
from sphinx.util.docutils import sphinx_domains

from ._files import Output, _within, judge, judge_later, note_parsed, refuses
from ._log import warn

#: The output being parsed.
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


@contextlib.contextmanager
def parsing(output: Output) -> Generator[None]:
    """Mark ``output`` as being parsed."""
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


def _refuser(name: str, output: Output, code: str, why: str) -> type[Directive]:
    class Refused(Directive):
        optional_arguments = 99
        final_argument_whitespace = True
        has_content = True
        option_spec = _AnyOptions()

        def run(self) -> list[nodes.Node]:
            warn(code, output.use, why.format(name=name), location=output.place)
            return []

    return Refused


def _conditional(
    real: type[Directive] | None,
    name: str,
    output: Output,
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
                output.use,
                f"the rendered text holds a {name!r} directive that reads a file; a "
                "template's output reads only what the template declares",
                location=output.place,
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
    output: Output,
    language_module: Any = None,
    env: Any = None,
) -> type[Directive] | None:
    """The class a lookup of ``name`` in ``output`` resolves to, or ``None`` when the
    directive is allowed as it is."""
    if cls is not None and getattr(cls, TEMPLATE_MARKER, False):
        return _refuser(
            name.lower(),
            output,
            "template_nested_expansion",
            "the rendered text holds a {name!r} directive; a template's output is not "
            "expanded again",
        )
    lower, merged, argument = canonical(name, cls, language_module)
    shown = name.lower()
    if lower in ALWAYS or lower in test_report_names(env):
        return _refuser(
            shown,
            output,
            "template_output_reads_file",
            "the rendered text holds a {name!r} directive that reads a file; a "
            "template's output reads only what the template declares",
        )

    def has(d: Directive, keys: Iterable[str]) -> bool:
        return any(k in d.options or k in merged for k in keys)

    if lower in WITH_OPTION:
        keys = WITH_OPTION[lower]
        return _conditional(cls, shown, output, lambda d: has(d, keys))
    if lower in WITH_ARGUMENT:
        return _conditional(
            cls,
            shown,
            output,
            lambda d: argument or bool(d.arguments and d.arguments[0].strip()),
        )
    if _is_need_type(lower):
        # the need directive matches its options ignoring case (MyST keeps the written
        # case), so a ``:Template:`` reads a file as ``:template:`` does
        return _conditional(
            cls,
            shown,
            output,
            lambda d: any(
                k.lower() in NEED_TEMPLATE_OPTIONS for k in (*d.options, *merged)
            ),
        )
    if lower == "video" and cls is not None and not hasattr(cls, PRESET_BASE):
        # a preset of it asks for itself, with its values merged in
        return _video(cls)
    return None


def _video(cls: type[Directive]) -> type[Directive]:
    """``cls``, a ``video``, judged before it runs."""

    def run(self: Directive) -> Any:
        return [] if refuses_video(self) else cls.run(self)

    judged = type(cls.__name__, (cls,), {"run": run})
    assert issubclass(judged, Directive)
    return judged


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
    """What ``lookup`` finds for ``name``: as it is on the page's own text, and in output
    held to its rules."""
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
    output = ACTIVE.get()
    if output is None:
        return cls, messages
    env = getattr(getattr(document, "settings", None), "env", None)
    judged = _refusal(name, cls, output, language_module, env)
    return (cls, messages) if judged is None else (judged, [])


def split_added(
    node: nodes.Element, before: list[nodes.Node]
) -> tuple[list[nodes.Node], list[nodes.Node]]:
    """The children of ``node`` that were there ``before``, and those added since. By the
    nodes, not by their number: a directive may take one of the page away."""
    now = node.children
    if len(now) >= len(before) and all(map(operator.is_, before, now)):
        return before, now[len(before) :]
    known = {id(child) for child in before}
    return (
        [child for child in now if id(child) in known],
        [child for child in now if id(child) not in known],
    )


def judge_added(
    node: nodes.Element, before: list[nodes.Node], env: Any, output: Output
) -> None:
    """Judge what output added to ``node``, which may be the page's own, and hold more."""
    for child in split_added(node, before)[1]:
        kept = judge([child], env, output)
        if len(kept) != 1 or kept[0] is not child:
            node.replace(child, kept)


class Parsed(SphinxTransform):
    """Before any other transform: what the page holds now is judged, or is its own."""

    default_priority = 0

    def apply(self, **kwargs: Any) -> None:
        note_parsed(self.document, self.env)


class Made(SphinxTransform):
    """What transforms made up to here, while a picture still has its place: Sphinx's
    ``ApplySourceWorkaround`` (10) sets the line of every image to 0."""

    default_priority = 9

    def apply(self, **kwargs: Any) -> None:
        judge_later(self.document, self.env)


def judge_page(app: Sphinx, doctree: nodes.document) -> None:
    """``doctree-read``, before Sphinx's collectors (priority 500): what a transform made
    since."""
    judge_later(doctree, app.env)


#: What a wrapper of this package carries, so that each is installed once.
WRAPPED = "ub_directives_wrapped"


def _wrap(owner: Any, name: str, wrapper: Callable[[Any], Any]) -> None:
    """Replace ``owner.name`` by ``wrapper`` of it, unless it is one of this package's."""
    original = getattr(owner, name)
    if not hasattr(original, WRAPPED):
        wrapped = wrapper(original)
        setattr(wrapped, WRAPPED, True)
        setattr(owner, name, wrapped)


def install() -> None:
    """Wrap the two lookups, the nested parse and the dependency note (once per process,
    each by itself: another extension may have wrapped one of them again since)."""
    _wrap(directives, "directive", _wrapped_lookup)
    _wrap(sphinx_domains, "directive", _wrapped_domain_lookup)
    _wrap(RSTState, "nested_parse", _wrapped_nested_parse)
    _wrap(BuildEnvironment, "note_dependency", _wrapped_note)


def _wrapped_lookup(lookup: Any) -> Any:
    def directive(
        name: str, language_module: Any, document: Any
    ) -> tuple[Any, list[Any]]:
        return _judged_lookup(lookup, name, language_module, document)

    return directive


def _wrapped_domain_lookup(lookup: Any) -> Any:
    def directive(
        self: Any, directive_name: str, language_module: Any, document: Any
    ) -> tuple[Any, list[Any]]:
        bound = functools.partial(lookup, self)
        return _judged_lookup(bound, directive_name, language_module, document)

    return directive


def _wrapped_nested_parse(nested_parse: Any) -> Any:
    def parse(self: Any, *args: Any, **kwargs: Any) -> Any:
        # the structural pass (§7.8): every nested body may hold titles, so a title in a
        # block quote or a list item is a section node rather than a complaint
        if INERT.get():
            if len(args) >= 4:
                args = (*args[:3], True, *args[4:])
            else:
                kwargs["match_titles"] = True
            return nested_parse(self, *args, **kwargs)
        output = ACTIVE.get()
        if output is None:
            return nested_parse(self, *args, **kwargs)
        node = args[2] if len(args) >= 3 else kwargs.get("node")
        if node is None:
            node = self.state_machine.node
        before = list(node.children)
        offset = nested_parse(self, *args, **kwargs)
        judge_added(node, before, self.document.settings.env, output)
        return offset

    return parse


def _is_need_template(env: BuildEnvironment, filename: Any) -> bool:
    """Whether ``filename`` is a need template of sphinx-needs, which notes the one it
    renders for a need. A need of the output cannot name one, so it is the project's
    default for its needs: a file that the project's configuration chose."""
    # sphinx-needs' setting, which is there only where the project loads it
    folder = getattr(env.config, "needs_template_folder", None)
    if folder is None or not str(filename).endswith(".need"):
        return False
    root = os.path.normpath(os.path.join(env.srcdir, folder))
    path = os.path.normpath(os.path.join(env.srcdir, filename))
    return _within(path, [root])


def _wrapped_note(note: Any) -> Any:
    def note_dependency(
        self: BuildEnvironment, filename: Any, *args: Any, **kwargs: Any
    ) -> None:
        note(self, filename, *args, **kwargs)
        output = ACTIVE.get()
        if output is None or OWN.get() or _is_need_template(self, filename):
            return
        warn(
            "template_reads_dependency",
            output.use,
            f"a directive in the rendered text read {filename}, which the template "
            "did not declare; this is the project's responsibility (only a Sphinx "
            "build runs such a directive)",
            location=self.docname,
        )

    return note_dependency
