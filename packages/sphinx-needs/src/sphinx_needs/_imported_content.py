"""What a directive written in an imported need's content may do (#1320).

A need made from a needs.json record by :ref:`needimport <needimport>` has its content
parsed on the importing page, and that content may hold the directive text of needs
written inside it: an author wrote a need inside another, so the parent's ``content``
holds the child's directive and the child is a record of the file of its own. The
record is the need; the text is not run. So none of the **generative directives** runs
in imported content, in any markup it is read as:

- every need type's directive, by its bare name and by its ``need:<type>`` spelling (and
  a directive preset of either, which runs as its base);
- ``list2need``, ``needimport`` and ``needreport`` (which creates no need, but generates
  a document of its own);
- and, through :func:`generative_directive` (public as
  ``sphinx_needs.api.generative_directive``), sphinx-codelinks' ``src-trace`` and
  sphinx-test-reports' ``test-file``, ``test-suite``, ``test-case`` and ``test-report``.

The set is ONE declaration: each generative directive's class is marked with
:func:`generative_directive` (or, for a need type's directive and ``needimport``, the
refusal of their own, :func:`refusing_in_imported_content`), which both refuses the
directive first thing in its ``run`` and marks the class. The parse of a visible
imported need's content asks the ``run``; the look through a hidden one's content
(:mod:`sphinx_needs._hidden_content`) asks the mark (:func:`is_generative`), and runs
nothing else.

Only a need ``needimport`` creates has its content fenced: one an extension makes with
``add_need`` or ``ingest_need_record``, imported or not, runs its content as written
(unless the directive making it is itself written in such content, which is fenced).

Each refused directive draws nothing where it stood. A need directive whose ``:id:`` is
a record of the file (any record, selected by the import or not) is refused silently:
the record is created, or deliberately left out, by the import. One whose ``:id:`` is no
record of the file is reported once (``needs.import_nested``), since the need it wrote
exists nowhere else; one written without ``:id:`` is not, since its id is minted from
the importing project's configuration, which need not be the writer's. Each other
generative directive is reported once; a ``needimport`` keeps its own refusal
(``needs.needimport``). Every finding is located where the ``needimport`` is written, as
its other findings are. A directive is judged only where it stands directly in a
record's content: one written inside a refused directive's body is never parsed, and is
lost with it.

The context is on the document's settings, which every route a content is parsed on
shares (the host state's ``nested_parse`` on a reStructuredText or MyST page, and the
declared-markup parsers of ``:parse_by_doctype:``), for the duration of one parse.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from functools import wraps
from typing import Any, TypeVar

from docutils import nodes
from docutils.parsers.rst import Directive

from sphinx_needs.logging import get_logger, log_warning

LOGGER = get_logger(__name__)

# set on the document's settings by a ``needimport`` for the duration of its records'
# creation (an :class:`ImportScope`)
_IMPORT = "_sphinx_needs_import_scope"
# set on the document's settings for the duration of an imported need's content parse
_CONTENT = "_sphinx_needs_imported_content"


@dataclass(frozen=True, slots=True)
class ImportScope:
    """A ``needimport`` creating its needs."""

    records: frozenset[str]
    """The ids of every record of its file, before ``:ids:`` and ``:filter:``, prefixed
    as the import names them (and as its content names them: the import prefixes each
    whole id of the file in it)."""
    location: str | tuple[str, int]
    """Where the ``needimport`` is written: where each of its findings is located."""


@dataclass(frozen=True, slots=True)
class ImportedContent:
    """The need ``needimport`` creates whose content is being parsed."""

    parent: str
    """The need's id (prefixed, as it is created)."""
    scope: ImportScope
    """The ``needimport`` creating it."""


@contextmanager
def _setting(settings: Any, name: str, value: object) -> Generator[None]:
    """``value`` as the attribute ``name`` of ``settings`` for the duration, and the
    attribute put back as it was after it, whatever happens inside."""
    missing = object()
    outer = getattr(settings, name, missing)
    setattr(settings, name, value)
    try:
        yield
    finally:
        if outer is missing:
            delattr(settings, name)
        else:
            setattr(settings, name, outer)


def import_records(
    settings: Any, records: frozenset[str], location: str | tuple[str, int]
) -> Any:
    """The context of a ``needimport`` creating its needs: the ids of its file's
    records, as its needs are named, and where it is written."""
    return _setting(settings, _IMPORT, ImportScope(records, location))


def imported_content(settings: Any, parent: str) -> AbstractContextManager[None]:
    """The context of one parse of the content of the need ``parent`` (or of the text
    its templates render), when a ``needimport`` is creating it; else none: a need made
    otherwise, outside a fenced content, runs its content as written."""
    scope = getattr(settings, _IMPORT, None)
    if not isinstance(scope, ImportScope):
        return nullcontext()
    return _setting(settings, _CONTENT, ImportedContent(parent, scope))


def in_imported_content(settings: Any) -> ImportedContent | None:
    """The imported need whose content is being parsed, if one is."""
    context = getattr(settings, _CONTENT, None)
    return context if isinstance(context, ImportedContent) else None


def in_import(settings: Any) -> ImportScope | None:
    """The ``needimport`` creating its needs, if one is."""
    scope = getattr(settings, _IMPORT, None)
    return scope if isinstance(scope, ImportScope) else None


Refusal = Callable[[Any, ImportedContent], Sequence[nodes.Node]]
"""What a generative directive does in imported content instead of running: it reports
(or not) and gives the nodes drawn where it stood (none, or a warning)."""

# the attribute a generative directive's class carries: its refusal
_REFUSAL = "_sphinx_needs_imported_content_refusal"
# the attribute of a ``run`` that refuses first in imported content
_REFUSING_RUN = "_sphinx_needs_refusing_run"
# the attribute of a subclass's ``run`` that calls its generative base's ``run``
_CALLS_GENERATIVE_RUN = "_sphinx_needs_calls_generative_run"

DirectiveClass = TypeVar("DirectiveClass", bound=type[Directive])
Run = TypeVar("Run", bound=Callable[..., Any])


def _refusing(run: Callable[..., Any], refusal: Refusal) -> Callable[..., Any]:
    """``run``, refusing first in imported content."""

    @wraps(run)
    def run_unless_imported(
        self: Directive, *args: Any, **kwargs: Any
    ) -> Sequence[nodes.Node]:
        # the arguments a directive's own callers may pass its ``run`` (a test-file's
        # suites, say) pass through
        context = in_imported_content(self.state.document.settings)
        if context is not None:
            return refusal(self, context)
        return run(self, *args, **kwargs)

    setattr(run_unless_imported, _REFUSING_RUN, True)
    return run_unless_imported


def refusing_in_imported_content(
    refusal: Refusal,
) -> Callable[[DirectiveClass], DirectiveClass]:
    """A class decorator making a directive class generative, with ``refusal`` as what
    it does in imported content: its ``run`` gives ``refusal(directive, context)``
    there, and runs as written everywhere else; and the class is marked so
    (:func:`is_generative`).

    A subclass is generative too: the ``run`` it resolves to when it is made (its own,
    or a mixin's) refuses first in the same way, unless :func:`calls_generative_run`
    says that ``run`` calls the base's, whose refusal then decides. A ``run`` set on a
    class after it is made is not supported: it never passes this, and the class is not
    generative (:func:`is_generative`)."""

    def mark(cls: DirectiveClass) -> DirectiveClass:
        cls.run = _refusing(cls.run, refusal)  # ty: ignore[invalid-assignment]
        setattr(cls, _REFUSAL, refusal)
        own = cls.__dict__.get("__init_subclass__")

        def init_subclass(sub: type[Directive], **kwargs: Any) -> None:
            if own is not None:
                own.__func__(sub, **kwargs)
            else:
                super(cls, sub).__init_subclass__(**kwargs)  # ty: ignore[invalid-super-argument]
            # the run the subclass resolves to: its own, or a mixin's before the base
            run = getattr(sub, "run", None)
            if run is not None and not (
                getattr(run, _REFUSING_RUN, False)
                or getattr(run, _CALLS_GENERATIVE_RUN, False)
            ):
                sub.run = _refusing(run, getattr(sub, _REFUSAL))  # ty: ignore[invalid-assignment]

        cls.__init_subclass__ = classmethod(init_subclass)  # ty: ignore[invalid-assignment]
        return cls

    return mark


def calls_generative_run(run: Run) -> Run:
    """Say that a ``run`` defined on a subclass of a generative directive calls its
    base's ``run``, after preparing the directive (a directive preset sets its options
    and its name): in imported content the base's refusal decides, as it does when the
    subclass is used anywhere else, rather than a refusal before the subclass's own
    ``run``. Mark the function before the class is made:

    .. code-block:: python

       from sphinx_needs.api import calls_generative_run

       class Preset(NeedDirective):
           @calls_generative_run
           def run(self):
               self.options.setdefault("status", "draft")
               return super().run()

    :param run: The subclass's ``run``.
    :return: ``run``, marked.

    .. versionadded:: 9.5.0
    """
    setattr(run, _CALLS_GENERATIVE_RUN, True)
    return run


def is_generative(cls: type) -> bool:
    """Whether a directive class is generative: its ``run`` refuses first in imported
    content, or calls (through runs that :func:`calls_generative_run` marks) a ``run``
    that does. A ``run`` set on a class after it was made never passed the decorator,
    and the class is not generative."""
    if not callable(getattr(cls, _REFUSAL, None)):
        return False
    for klass in cls.__mro__:
        run = klass.__dict__.get("run")
        if run is None:
            continue
        if getattr(run, _REFUSING_RUN, False):
            return True
        if not getattr(run, _CALLS_GENERATIVE_RUN, False):
            return False
    return False


def _not_run(directive: Directive, context: ImportedContent) -> list[nodes.Node]:
    """The refusal of a generative directive: one ``needs.import_nested`` warning."""
    log_warning(
        LOGGER,
        f"Directive {directive.name!r} in the content of imported need "
        f"{context.parent!r} was not run: a generative directive is never run in "
        "imported content",
        "import_nested",
        location=context.scope.location,
    )
    return []


def generative_directive(cls: DirectiveClass) -> DirectiveClass:
    """A class decorator for a directive that creates needs, or generates a document:
    a **generative directive**, which is never run where it is written in the content
    of a need :ref:`needimport <needimport>` creates. There it draws nothing and is
    reported once (``needs.import_nested``), whether the need is drawn or hidden.

    .. code-block:: python

       from sphinx.util.docutils import SphinxDirective

       from sphinx_needs.api import generative_directive

       @generative_directive
       class MyDirective(SphinxDirective):
           def run(self):
               ...

    The decorator wraps the class's ``run`` and marks the class, so a subclass is
    generative too: the ``run`` the subclass resolves to when it is made (its own, or a
    mixin's) refuses first as well, unless :func:`calls_generative_run` marks it as
    calling the base's. A ``run`` set on a class after it is made is not supported: the
    class is then not generative to a hidden import, which runs nothing of it. sphinx-codelinks'
    ``src-trace`` and sphinx-test-reports' ``test-file``, ``test-suite``, ``test-case``
    and ``test-report`` are generative. Every need
    type's directive, ``list2need``, ``needimport`` and ``needreport`` are generative in
    sphinx-needs itself.

    So a subclass of the need directive (``sphinx_needs.directives.need.NeedDirective``)
    needs no decorator: it is already generative, and refused as a need directive is,
    so a nested need whose ``:id:`` is a record of the file, or which has no ``:id:``,
    is silent, and one whose ``:id:`` is no record is reported by its id. Decorating it
    puts the generic refusal in front of the need directive's own: every nested need
    written with it is then reported, a record of the file and one without ``:id:``
    too, with this decorator's message, which names the directive and not the nested
    need.

    An extension that also supports an earlier sphinx-needs imports it guarded:

    .. code-block:: python

       try:
           from sphinx_needs.api import generative_directive
       except ImportError:  # sphinx-needs before 9.5.0

           def generative_directive(cls):
               return cls

    :param cls: The directive class.
    :return: The class, its ``run`` refusing in imported content.

    .. versionadded:: 9.5.0
    """
    return refusing_in_imported_content(_not_run)(cls)


def report_need_not_created(
    directive: Directive, need_id: str | None, context: ImportedContent
) -> None:
    """Report a need directive in imported content whose ``need_id`` is no record of the
    file the content is imported from, at the ``needimport``; a directive without an id,
    or with the id of a record, is not."""
    if need_id and need_id not in context.scope.records:
        log_warning(
            LOGGER,
            f"Need {need_id!r} ({directive.name!r}) in the content of imported need "
            f"{context.parent!r} was not created: the file has no record of that id",
            "import_nested",
            location=context.scope.location,
        )
