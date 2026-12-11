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
- and, through :func:`refused_in_imported_content` (public as
  ``sphinx_needs.api.refused_in_imported_content``), sphinx-codelinks' ``src-trace`` and
  sphinx-test-reports' ``test-file``, ``test-suite``, ``test-case`` and ``test-report``.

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

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any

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


def refused_need_directive(directive: Directive, need_id: str | None) -> bool:
    """Whether a need directive is in imported content, and so creates no need.

    It is reported, at the ``needimport``, when ``need_id`` is no record of the file the
    content is imported from; a directive without an id is not.
    """
    if (context := in_imported_content(directive.state.document.settings)) is None:
        return False
    if need_id and need_id not in context.scope.records:
        log_warning(
            LOGGER,
            f"Need {need_id!r} ({directive.name!r}) in the content of imported need "
            f"{context.parent!r} was not created: the file has no record of that id",
            "import_nested",
            location=context.scope.location,
        )
    return True


def refused_in_imported_content(directive: Directive) -> bool:
    """Whether a directive is written in the content of a need
    :ref:`needimport <needimport>` creates, where a generative directive (one that
    creates needs, or generates a document) is never run: one ``needs.import_nested``
    warning when it is.

    Call it first thing in the ``run`` of a generative directive, and return no node
    when it answers ``True``:

    .. code-block:: python

       from sphinx_needs.api import refused_in_imported_content

       def run(self):
           if refused_in_imported_content(self):
               return []
           ...

    sphinx-codelinks' ``src-trace`` and sphinx-test-reports' ``test-file``,
    ``test-suite``, ``test-case`` and ``test-report`` do. Every need type's directive,
    ``list2need``, ``needimport`` and ``needreport`` are refused there by sphinx-needs
    itself.

    :param directive: The directive being run.
    :return: Whether it is in imported content (and was reported).

    .. versionadded:: 9.5.0
    """
    if (context := in_imported_content(directive.state.document.settings)) is None:
        return False
    log_warning(
        LOGGER,
        f"Directive {directive.name!r} in the content of imported need "
        f"{context.parent!r} was not run: a generative directive is never run in "
        "imported content",
        "import_nested",
        location=context.scope.location,
    )
    return True
