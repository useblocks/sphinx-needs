"""Answering ``BuildEnvironment.relfn2path`` for the references of a mounted page.

A relative reference from a mounted page -- an ``include``, a ``literalinclude``, an
image, a download, a diagram file, a needs file or a report template, the closed table of
``design/mapping-contract.md`` §3.1 -- is joined to the page's RECORDED directory with
``.`` and ``..`` collapsed by string and symlinks kept, as the page itself is recorded
(§3). Sphinx 7.4 to 8.1 already answer so; from 8.2 Sphinx ``resolve()``s the join, so a
``..`` below a directory link meant the link target's parent (sphinx-needs#2716). The
existence check, and the file then read, still follow links, as opening a file does:
that is Sphinx's own, on the path this module answers.

Sphinx has no extension point for ``relfn2path``: no event is emitted in it, and every
caller calls ``self.env.relfn2path`` directly. So this module installs an **instance**
override, an entry in the environment's ``__dict__`` that shadows the class method for
every caller and for nothing else in the process:

* **Installed** at ``env-before-read-docs`` whenever at least one mount contributes a
  document -- after the document set is settled, before any document is read and before
  a parallel read forks -- chained to whatever was bound before (another extension's
  instance override, or the class method, looked up at each call). A partial of ours an
  earlier build left behind is skipped, so a long-lived process does not grow the chain.
* **Told which calls to answer by flags the table's callers set**, never by inspecting
  the call stack. One :class:`contextvars.ContextVar` holds the flag on top: each
  function of the table, wrapped on its class, sets **admit** for the length of its call;
  the entry points that parse nested content, and Sphinx's ``EventManager.emit``, set
  **suspend**, so the unlisted directives and roles in content a table entry parses, and
  the listeners of an event it emits (``include-read``), get Sphinx's own answer, while a
  table entry inside that content admits again. Every flag is reset in a ``finally``.
  The two image and download collectors are reached through their ``doctree-read``
  listeners. Only what the application LOADED is wrapped: Sphinx's and docutils' rows
  always, a plugin's rows only when its extension is in ``app.extensions``. The wrappers
  stay for the life of the process; outside a build with the override nothing reads the
  flag, so they change no answer anywhere else.
* **Answered** for an admitted call, a mounted document and a reference without a
  leading ``/``: lexically (:func:`~sphinx_mounts.mounter.lexical_relfn2path`). Every
  other call goes to what was bound before. (An older partial of ours that another
  extension's override still holds, further down that chain, answers exactly as this
  one would: the partial carries nothing of the build it was made in. A partial that
  does carry per-build data must make that delegation under **suspend**.)
* **Removed** at ``env-updated`` -- every document read, before the environment is
  pickled -- and again at ``build-finished``, so a build that fails between the two
  leaves nothing behind; each only if the bound attribute is still ours, putting back
  what was there before, so ``environment.pickle`` holds no name of this module --
  unless another extension's override installed after ours delegates to it and is never
  removed: that override, pickled with the environment, holds our partial. A parallel
  reader pickles its environment with the override in it; that round trip works because
  the partial holds only the environment and what it chains to.
* **Reported** once per build, as ``mounts.reference_lookup_unreachable``, when a row of
  the table cannot reach the override: a later override replaced ours without
  delegating (found at ``env-updated`` or ``build-finished`` by a probe call), a table
  directive is registered as a class that does not have the wrapped function anywhere in
  its MRO (a class unrelated to the table's own; a subclass that overrides the function
  without calling it is not detected, rather than reporting every subclass that does),
  a loaded plugin lacks the function the table names, or a collector's listener is gone.
  Those rows then resolve as Sphinx resolves them. Reported on Sphinx 8.2 and later
  only: below 8.2 Sphinx's own answer is the lexical one, so nothing changes for them.

The flags are per call, not per calling extension: code that runs inside a table
function's call without parsing content or emitting an event -- a wrapper another
extension put around ``LiteralInclude.run`` before ours -- is inside it.
"""

from __future__ import annotations

import contextvars
import functools
import importlib
import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple

from sphinx.environment.collectors.asset import DownloadFileCollector, ImageCollector
from sphinx.util import logging

from sphinx_mounts.logging import log_warning
from sphinx_mounts.mounter import (
    SPHINX_RESOLVES_REFERENCES,
    lexical_relfn2path,
    registered_directive,
    wrap_listeners,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from sphinx.application import Sphinx

logger = logging.getLogger(__name__)

#: The flag a table function sets: its own ``relfn2path`` calls are answered.
ADMIT = "admit"
#: The flag nested parsing and event emission set: no call below is answered.
SUSPEND = "suspend"


class _Probe:
    """The flag the unreachable check sets: our override marks it reached."""

    reached = False


_FLAG: contextvars.ContextVar[object] = contextvars.ContextVar(
    "sphinx_mounts_reference_flag", default=None
)

#: The attribute a wrapper of ours carries, naming its flag.
_MARK = "__sphinx_mounts_reference_flag__"

#: The application attribute holding this build's state.
_STATE_KEY = "_sphinx_mounts_reference_lookup"


class _Row(NamedTuple):
    """One function the override depends on."""

    #: The extension that must be loaded for the row to apply; ``None``: always.
    extension: str | None
    module: str
    owner: str
    attribute: str
    flag: str
    #: The directive whose registered class must still run this function.
    directive: str | None = None

    @property
    def name(self) -> str:
        return f"{self.module}.{self.owner}.{self.attribute}"


#: The table's callers (``mapping-contract.md`` §3.1), each wrapped to ADMIT, and the
#: entry points of nested parsing and event emission, each wrapped to SUSPEND. The image
#: and download collectors are the table's other two rows (:data:`_COLLECTORS`). Sphinx's
#: translated-name probe (``search_image_for_language``) is not wrapped: its two callers,
#: the image collector and ``graphviz``, are table entries, so it is answered inside them.
_ROWS = (
    _Row(None, "sphinx.directives.other", "Include", "run", ADMIT, "include"),
    _Row(
        None, "sphinx.directives.code", "LiteralInclude", "run", ADMIT, "literalinclude"
    ),
    _Row(
        "sphinx.ext.graphviz",
        "sphinx.ext.graphviz",
        "Graphviz",
        "run",
        ADMIT,
        "graphviz",
    ),
    _Row(
        "sphinxcontrib.plantuml",
        "sphinxcontrib.plantuml",
        "UmlDirective",
        "run",
        ADMIT,
        "uml",
    ),
    # the helper ``Mermaid.run`` calls, which is where ``relfn2path`` is called
    _Row(
        "sphinxcontrib.mermaid",
        "sphinxcontrib.mermaid",
        "Mermaid",
        "get_mm_code",
        ADMIT,
        "mermaid",
    ),
    # wrapped as the class attribute is found, so outside its own decorators
    _Row(
        "sphinx_needs",
        "sphinx_needs.directives.needimport",
        "NeedimportDirective",
        "run",
        ADMIT,
        "needimport",
    ),
    _Row(
        "sphinx_needs",
        "sphinx_needs.directives.needreport",
        "NeedReportDirective",
        "run",
        ADMIT,
        "needreport",
    ),
    _Row("myst_parser", "myst_parser.mocking", "MockIncludeDirective", "run", ADMIT),
    _Row(None, "docutils.parsers.rst.directives.misc", "Include", "run", SUSPEND),
    _Row(None, "docutils.parsers.rst.states", "RSTState", "nested_parse", SUSPEND),
    _Row(None, "docutils.parsers.rst.states", "Inliner", "parse", SUSPEND),
    _Row(None, "sphinx.events", "EventManager", "emit", SUSPEND),
    _Row(
        "myst_parser",
        "myst_parser.mdit_to_docutils.base",
        "DocutilsRenderer",
        "nested_render_text",
        SUSPEND,
    ),
)

#: The collectors whose ``doctree-read`` listener resolves images and downloads.
_COLLECTORS = (ImageCollector, DownloadFileCollector)


@dataclass
class _BuildState:
    """What one build of one application knows about the override."""

    installed: bool = False
    removed: bool = False
    reported: bool = False
    causes: list[str] = field(default_factory=list)


def _wrap(func: Callable[..., Any], flag: str) -> Callable[..., Any]:
    """*func*, setting *flag* for the length of each call."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        token = _FLAG.set(flag)
        try:
            return func(*args, **kwargs)
        finally:
            _FLAG.reset(token)

    setattr(wrapper, _MARK, flag)
    return wrapper


def _carries(func: object, flag: str) -> bool:
    """Whether a wrapper of ours setting *flag* is anywhere in *func*'s
    ``__wrapped__`` chain (guarded against a cycle)."""
    seen: set[int] = set()
    while func is not None and id(func) not in seen:
        seen.add(id(func))
        if getattr(func, _MARK, None) == flag:
            return True
        func = getattr(func, "__wrapped__", None)
    return False


def _reaches(registered: type, attribute: str) -> bool:
    """Whether a class's own *attribute* or one it inherits is wrapped to ADMIT.

    A subclass of the table's class that overrides the function and calls ``super()``
    reaches the wrap, and is not reported. One that overrides it without calling it
    passes too: telling the two apart needs running it, and a false report would fail a
    ``-W`` build that is answered correctly.
    """
    return any(
        _carries(vars(klass).get(attribute), ADMIT)
        for klass in getattr(registered, "__mro__", ())
    )


def _wrap_table(app: Sphinx) -> list[str]:
    """Wrap every row the application loaded; return what could not be reached."""
    causes: list[str] = []
    for row in _ROWS:
        if row.extension is not None and row.extension not in app.extensions:
            continue
        try:
            owner = getattr(importlib.import_module(row.module), row.owner)
        except (ImportError, AttributeError):
            owner = None
        func = getattr(owner, row.attribute, None)
        if owner is None or not callable(func):
            causes.append(f"{row.name} is missing")
            continue
        if not _carries(func, row.flag):
            setattr(owner, row.attribute, _wrap(func, row.flag))
        if row.directive is None:
            continue
        registered = registered_directive(row.directive)
        if registered is None:
            continue
        if not _reaches(registered, row.attribute):
            causes.append(
                f"the {row.directive!r} directive is registered as "
                f"{registered.__module__}.{registered.__qualname__}, which does not run "
                f"{row.name}"
            )
    for collector in _COLLECTORS:
        connected = wrap_listeners(
            app,
            "doctree-read",
            collector,
            lambda handler: _wrap(handler, ADMIT),
            lambda handler: _carries(handler, ADMIT),
        )
        if not connected:
            causes.append(
                f"Sphinx's {collector.__name__} no longer listens to doctree-read"
            )
    return causes


def lexical_answer(
    env: Any, filename: Any, docname: str | None
) -> tuple[str, str] | None:
    """The answer for a reference of a mounted document, or ``None`` to delegate.

    ``None`` for a host document (or none at all), and for a reference written with a
    leading ``/``, which keeps its meaning, the host source directory.
    """
    name = docname or getattr(env, "docname", None)
    if not name or name not in getattr(env.project, "_doc_roots", {}):
        return None
    written = os.fspath(filename)
    if written.startswith(("/", os.sep)):
        return None
    return lexical_relfn2path(env.srcdir, env.doc2path(name), written)


def _delegate(env: Any, previous: Any, filename: Any, docname: str | None) -> Any:
    """What was bound before ours answers.

    Not under SUSPEND: an older partial of ours further down the chain is bound to the
    same environment and carries nothing else, so it answers what this one would.
    """
    if previous is None:
        return type(env).relfn2path(env, filename, docname)
    return previous(filename, docname)


def _relfn2path(
    env: Any, previous: Any, filename: Any, docname: str | None = None
) -> tuple[str, str]:
    """The override: the instance attribute ``env.relfn2path`` while it is installed."""
    flag = _FLAG.get()
    if isinstance(flag, _Probe):
        flag.reached = True
    elif flag == ADMIT:
        answer = lexical_answer(env, filename, docname)
        if answer is not None:
            return answer
    return _delegate(env, previous, filename, docname)


def _is_ours(bound: object) -> bool:
    return isinstance(bound, functools.partial) and bound.func is _relfn2path


def install(app: Sphinx, env: Any) -> None:
    """Install the override for this build, when a mount contributes a document."""
    state = _BuildState()
    setattr(app, _STATE_KEY, state)
    if not getattr(env.project, "_doc_roots", None):
        return
    causes = _wrap_table(app)
    previous = env.__dict__.get("relfn2path")
    while _is_ours(previous):
        previous = previous.args[1]
    env.relfn2path = functools.partial(_relfn2path, env, previous)
    state.installed = True
    _report(app, state, causes)


def remove(app: Sphinx, env: Any) -> None:
    """Remove the override if it is still ours; report it if another replaced it."""
    state: _BuildState | None = getattr(app, _STATE_KEY, None)
    if state is None or not state.installed or state.removed or env is None:
        return
    bound = env.__dict__.get("relfn2path")
    if bound is None:
        # deleted under us (another extension removing "its" override with a plain
        # `del`): there is nothing left to remove, and nothing displaced ours
        state.removed = True
        return
    if _is_ours(bound):
        previous = bound.args[1]
        if previous is None:
            del env.__dict__["relfn2path"]
        else:
            env.__dict__["relfn2path"] = previous
        state.removed = True
        return
    if state.reported:
        return
    probe = _Probe()
    token = _FLAG.set(probe)
    try:
        docname = next(iter(sorted(getattr(env.project, "_doc_roots", {}))), None)
        bound("sphinx-mounts-reference-probe.invalid", docname)
    except Exception:
        logger.debug("sphinx-mounts: the relfn2path probe raised", exc_info=True)
    finally:
        _FLAG.reset(token)
    if not probe.reached:
        func = getattr(bound, "func", bound)
        what = getattr(func, "__qualname__", type(func).__qualname__)
        module = getattr(func, "__module__", type(func).__module__)
        _report(
            app,
            state,
            [f"env.relfn2path is replaced by {module}.{what}, which does not delegate"],
        )


def _report(app: Sphinx, state: _BuildState, causes: list[str]) -> None:
    """Report every cause found.

    Once per build: the install reports first, and :func:`remove` probes only while
    nothing was reported, so the first that finds a cause reports every cause it found.
    """
    if not causes or not SPHINX_RESOLVES_REFERENCES:
        # below Sphinx 8.2 the answer these references fall back to is the same one
        return
    state.reported = True
    state.causes = list(causes)
    log_warning(
        logger,
        "sphinx-mounts: a relative reference from a mounted page can no longer be "
        "resolved beside the page's recorded path, because "
        f"{'; '.join(causes)}. Those references resolve as Sphinx resolves them, "
        "through a directory link before '..' is collapsed. This is a "
        "conflict with another extension in this project, or with its version.",
        "reference_lookup_unreachable",
    )


def on_env_before_read_docs(app: Sphinx, env: Any, _docnames: list[str]) -> None:
    """``env-before-read-docs``: see :func:`install`."""
    install(app, env)


def on_env_updated(app: Sphinx, env: Any) -> None:
    """``env-updated``: see :func:`remove`."""
    remove(app, env)


def on_build_finished(app: Sphinx, _exception: Exception | None) -> None:
    """``build-finished``: see :func:`remove`."""
    remove(app, getattr(app, "env", None))
