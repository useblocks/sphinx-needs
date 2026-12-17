# To maintain back-compatibility,
# we need to implement MutableMapping semantics, these are the methods that need to be implemented:
# - implement immutable: __getitem__, __iter__, __len__
# - implement mutable: __setitem__, __delitem__
# - inherit immutable: __contains__, keys, items, values, get, __eq__, and __ne__
# - inherit mutable: pop, popitem, clear, update, and setdefault
#
# For NeedPartItem, we should not allow any mutability, as it is a view into a need.
# For NeedItem, we allow mutability, but only for values, i.e. it should not allow adding or removing keys.
from __future__ import annotations

import copy
import dataclasses
import re
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, is_dataclass
from itertools import chain
from operator import attrgetter
from types import FunctionType
from typing import (
    TYPE_CHECKING,
    Any,
    Final,
    Literal,
    Protocol,
    overload,
    runtime_checkable,
)

from sphinx_needs._need_source import (
    NeedSourceHop,
    NeedSourcePhysical,
    NeedSourceSemantic,
    checked_hops,
    directive_hops,
    directive_line,
    first_line,
    placement_index,
    placement_of,
)
from sphinx_needs.data import (
    NeedsContentInfoType,
    NeedsInfoComputedType,
    NeedsInfoType,
    NeedsPartType,
    NeedsSourceInfoType,
)
from ub_needs_exchange import format_namespace, join_id

if TYPE_CHECKING:
    import docutils.parsers.rst

    from sphinx_needs.needs_schema import (
        AllowedTypes,
        FieldFunctionArray,
        FieldSchema,
        LinksFunctionArray,
        TypeFieldsSchema,
    )


@runtime_checkable
class NeedItemSourceProtocol(Protocol):
    """Protocol for need item source types."""

    @property
    def dict_repr(self) -> NeedsSourceInfoType:
        """Return a dictionary representation of the source."""
        ...


def _set(source: object, **values: object) -> None:
    """Set the fields of a frozen source from its own ``__init__``."""
    for name, value in values.items():
        object.__setattr__(source, name, value)


@dataclass(slots=True, frozen=True, kw_only=True, init=False, repr=False)
class NeedItemSource:
    """Where a need comes from: the hops its text came through, and the location facts
    the hops cannot give yet.

    Every need sphinx-needs creates has one, and so does a need an extension creates
    through :func:`~sphinx_needs.api.need.create_need`: in a directive,
    ``NeedItemSource.from_directive(self)``; for a need on the page at a line the caller
    gives (the directive's parser line, as ``add_need`` took it; a line its data names),
    ``NeedItemSource.on_page(docname, lineno=lineno)``.

    **Stable**: the class's name, :meth:`from_directive` (the ``first`` hops it takes are
    provisional, as every hop is), :meth:`on_page`, and reading a source through
    :class:`NeedItemSourceProtocol` (``dict_repr``). **Provisional**: the constructor
    itself and its keywords (``hops``, ``lineno``, ``lineno_content``,
    ``parser_lineno``, ``is_import``, ``upstream``, ``upstream_origins``), like the hop
    types, until the final
    ``needs.json`` format version 2 carries them (the drafts of it do not end that):
    through 9.x a minor release only adds to them (a new optional keyword), and a
    rename, a removal or a change of a keyword's meaning or type waits for 10.0, because
    published sibling extensions construct them (see :ref:`api_public`). They are the
    stored legacy facts a later release turns into projections of the hops, and are
    for sphinx-needs' own producers and advanced use.

    The legacy location keys of the need (``dict_repr``, which
    :class:`NeedItemSourceProtocol` requires), one rule each:

    - ``docname``: the ``document`` of the placement, the last hop with one (``None``
      without);
    - ``lineno``: ``lineno`` as given, else the start line of ``hops[0]``;
    - ``lineno_content``: as given;
    - ``is_external`` / ``external_url``: whether ``hops[0]`` is an ``external`` hop,
      and its URL;
    - ``is_import``: as given (no hop says that a ``needimport`` read the file: an
      included file is a ``file`` hop too).

    .. versionadded:: 9.2.0
    """

    hops: tuple[NeedSourceHop, ...]
    """Where the need's text came from, innermost first (**provisional**)."""
    _lineno: int | None
    """``lineno`` as given: a line the hops cannot give (the line a directive is
    written on, a service's and an import's included; the caller's line for an API
    need)."""
    lineno_content: int | None
    """The line of the content, as the parser counts it."""
    parser_lineno: int | None
    """The directive's line in the *parser's* own line space, where that differs from
    ``lineno``.

    ``lineno`` is the line the directive is written on, resolved back through the state
    machine. The parser counts the lines it was handed instead, and anything that puts
    text into the document -- ``rst_prolog``, ``.. include::``, ``.. list2need::`` --
    shifts that count. Content that exists in no file (a rendered
    ``pre_template``/``post_template``) is parsed at an offset into *that* space, so the
    unresolved number has to survive alongside the resolved one.

    Deliberately not part of ``dict_repr``: it is a parser coordinate rather than need
    data, and never reaches ``needs.json``. ``None`` means the two are the same, or the
    need has no directive.
    """
    is_import: bool
    """Whether :ref:`needimport` read the need from a ``needs.json``."""
    upstream: tuple[NeedSourceHop, ...]
    """The hops the need's text came through before this build read it, innermost
    first: those a ``needs.json`` of the experimental draft of format 2 records for it,
    read by :ref:`needimport` or :ref:`needs_external_needs`, each with the ``origin`` of the
    project it belongs to (**provisional**). They come before ``hops``, which are this
    build's; no legacy key and no ``c.source`` facet reads them."""
    upstream_origins: tuple[str | None, ...]
    """Aligned with ``upstream``: for each of its hops, the entry of the file's
    ``origins`` table the hop holds, as JSON text with its keys in the file's order, or
    ``None`` where it holds none (**provisional**, and read by the unreleased draft
    ``"2a3"`` only, whose rule 13 says which entry a hop holds). A file of any other
    format holds none, so every element is ``None``. The needs of one import whose hops
    hold the same entries share one tuple, and one text per entry."""
    dict_repr: NeedsSourceInfoType = field(init=False)

    def __init__(
        self,
        hops: Iterable[NeedSourceHop] = (),
        *,
        lineno: int | None = None,
        lineno_content: int | None = None,
        parser_lineno: int | None = None,
        is_import: bool = False,
        upstream: Iterable[NeedSourceHop] = (),
        upstream_origins: Iterable[str | None] | None = None,
    ) -> None:
        hops = checked_hops(hops)
        upstream = checked_hops(upstream)
        _set(
            self,
            hops=hops,
            _lineno=lineno,
            lineno_content=lineno_content,
            parser_lineno=parser_lineno,
            is_import=is_import,
            upstream=upstream,
            upstream_origins=_checked_origins(upstream_origins, len(upstream)),
            dict_repr=_legacy_keys(hops, lineno, lineno_content, is_import),
        )

    @classmethod
    def from_directive(
        cls,
        directive: docutils.parsers.rst.Directive,
        *,
        first: Iterable[NeedSourceHop] = (),
    ) -> NeedItemSource:
        """The source of a need a directive creates, as a need directive records its
        own.

        Its hops are the file and the page the directive is written on (the lines of the
        directive where the file holds them), after ``first``: the hops the need's text
        came through before the directive, innermost first, if any. ``lineno`` is the
        line the directive is written on, resolved through the state machine (which
        ``rst_prolog``, an include or generated input shift), in its file also inside an
        include's slice (``:start-line:``, ``:start-after:``), where docutils counts from
        the slice's first line; its content offset and its line in the parser's own
        count are kept as ``lineno_content`` and ``parser_lineno``.

        :param directive: The directive, a docutils ``Directive`` (a ``SphinxDirective``
            is one) being run in a Sphinx build.
        :param first: Hops to place before the directive's own (**provisional**, as the
            hops are).
        """
        _, resolved = directive_line(directive)
        return cls(
            directive_hops(directive, first=first),
            lineno=resolved or directive.lineno,
            lineno_content=directive.content_offset + 1,
            parser_lineno=directive.lineno,
        )

    @classmethod
    def on_page(
        cls, docname: str | None, *, lineno: int | None = None
    ) -> NeedItemSource:
        """The source of a need placed on the page ``docname``, at ``lineno``: one
        ``page`` hop of that document, with no line of its own (nothing is read from the
        file, nothing checked against it), whose file
        :func:`~sphinx_needs.api.need.create_need` records (``generate_need``, which has
        no application, records none); no hop without a document.

        It gives the need its page and the line the caller passes, nothing more: it is
        the source ``add_need(app, state, docname, lineno, ...)`` built. Use it where a
        parser state is at hand and the caller chooses the need's line: a directive
        keeping ``add_need``'s line, its own parser line (``self.lineno``), or one placing
        needs at the lines its data names; and as the ``need_source`` of
        :func:`~sphinx_needs.api.need.generate_need` or
        :func:`~sphinx_needs.api.need.ingest_need_record`. It works alike in a
        docutils ``Directive`` and in a nested parse. A need placed on a page is
        created with a parser state, so an event handler or a role, which has none,
        cannot create one: without a state only an external need is created
        (:func:`~sphinx_needs.api.need.add_external_need`). For a need the directive
        itself is written as, :meth:`from_directive` records more, and is the one to
        use.

        :param docname: The document the need is placed on, or ``None``.
        :param lineno: The need's line, as the caller counts it, or ``None``.
        """
        return cls(_page(docname), lineno=lineno)

    @property
    def docname(self) -> str | None:
        """The document of the placement hop."""
        return self.dict_repr["docname"]

    @property
    def lineno(self) -> int | None:
        """``lineno`` as given, else the start line of ``hops[0]``."""
        return self.dict_repr["lineno"]

    @property
    def placement(self) -> NeedSourceHop | None:
        """The hop of the page the need is placed on: the last hop with a ``document``.

        **Provisional**, as ``hops`` is.
        """
        return placement_of(self.hops)

    def _with_placement_semantic(
        self, semantic: tuple[NeedSourceSemantic, ...]
    ) -> NeedItemSource:
        """A copy of this source whose placement hop has ``semantic``.

        The doctree-read walk's one write, through ``NeedItem._set_placement_semantic``.

        :raises ValueError: if there is no placement, or its semantic location is
            already set: it is written once per need.
        """
        index = placement_index(self.hops)
        if index is None:
            raise ValueError("the source has no placement hop")
        hop = self.hops[index]
        if hop.semantic is not None:
            raise ValueError(
                "the semantic location of the placement hop is already set"
            )
        hops = (
            *self.hops[:index],
            dataclasses.replace(hop, semantic=semantic),
            *self.hops[index + 1 :],
        )
        new = copy.copy(self)
        object.__setattr__(new, "hops", hops)
        return new

    def _with_hops(self, hops: Iterable[NeedSourceHop]) -> NeedItemSource:
        """A copy of this source with ``hops`` in place of its own, its legacy keys
        computed from them as the constructor computes them, every other field kept.

        ``create_need``'s one write, before the need exists: what the creation adds to
        the hops it is given (a page's file, an external need's sections;
        :func:`~sphinx_needs._need_source.with_page_paths`,
        :func:`~sphinx_needs._need_source.with_external_sections`).
        """
        hops = checked_hops(hops)
        new = copy.copy(self)
        _set(
            new,
            hops=hops,
            dict_repr=_legacy_keys(
                hops, self._lineno, self.lineno_content, self.is_import
            ),
        )
        return new

    def _without_lines(
        self,
    ) -> tuple[type[NeedItemSource], tuple[tuple[str, object], ...]]:
        """This source with its line numbers left out, to compare where it is from: the
        key :meth:`NeedItem._moved_only` compares, for an incremental build.

        The class, and every field of it but the line fields
        (``_SOURCE_LINE_FIELDS``: ``_lineno``, ``lineno_content``, ``parser_lineno``)
        and ``dict_repr`` (computed from the rest), the hops with their start and end
        lines left out. It walks the fields, so it fails safe: a field added to the class
        later is compared, and a need differing in it counts as changed and is
        re-written, never as one that only moved.
        """
        return type(self), tuple(
            (
                item.name,
                tuple(hop._without_lines() for hop in self.hops)
                if item.name == "hops"
                else getattr(self, item.name),
            )
            for item in dataclasses.fields(self)
            if item.name not in _SOURCE_LINE_FIELDS and item.name != "dict_repr"
        )

    def __repr__(self) -> str:
        # the legacy keys and the parser line; not the hops, which are provisional
        keys = self.dict_repr
        return (
            f"{type(self).__qualname__}(docname={keys['docname']!r}, "
            f"lineno={keys['lineno']!r}, lineno_content={keys['lineno_content']!r}, "
            f"external_url={keys['external_url']!r}, "
            f"is_import={keys['is_import']!r}, is_external={keys['is_external']!r}, "
            f"parser_lineno={self.parser_lineno!r})"
        )


# The five source classes of 9.1.0, as deprecated factories of NeedItemSource, served by
# the module's ``__getattr__`` until 10.0 (an extension written against 9.1.0, such as
# sphinx-codelinks 2.0, imports one). Each takes its class's keywords and builds the
# source with the legacy keys that class gave; it refuses no combination of them.


def _legacy_keys(
    hops: tuple[NeedSourceHop, ...],
    lineno: int | None,
    lineno_content: int | None,
    is_import: bool,
) -> NeedsSourceInfoType:
    """The legacy location keys of a source (its ``dict_repr``), one rule each (see
    :class:`NeedItemSource`)."""
    placement = placement_of(hops)
    external = hops[0] if hops and hops[0].kind == "external" else None
    return {
        "docname": None if placement is None else placement.document,
        "lineno": first_line(hops) if lineno is None else lineno,
        "lineno_content": lineno_content,
        "external_url": None
        if external is None or external.physical is None
        else external.physical.url,
        "is_import": is_import,
        "is_external": external is not None,
    }


def _checked_origins(
    origins: Iterable[str | None] | None, length: int
) -> tuple[str | None, ...]:
    """``upstream_origins`` as given -- the very tuple, so that the needs of one import
    share it -- or, where none is given, ``None`` for each upstream hop.

    :raises ValueError: if it is not aligned with the upstream hops.
    :raises TypeError: if it is a text, or an element is neither a text nor ``None``.
    """
    if origins is None:
        return (None,) * length
    if isinstance(origins, str):
        raise TypeError(
            "upstream_origins must be an iterable of texts or None, not a text"
        )
    result = origins if isinstance(origins, tuple) else tuple(origins)
    if len(result) != length:
        raise ValueError(
            f"upstream_origins has {len(result)} elements for {length} upstream hops"
        )
    for origin in result:
        if origin is not None and not isinstance(origin, str):
            raise TypeError(
                f"an upstream origin must be a text or None, not {origin!r}"
            )
    return result


def _page(docname: str | None) -> tuple[NeedSourceHop, ...]:
    return () if docname is None else (NeedSourceHop(kind="page", document=docname),)


def _external(url: str | None) -> NeedSourceHop:
    return NeedSourceHop(
        kind="external", physical=None if url is None else NeedSourcePhysical(url=url)
    )


def _unknown(
    *,
    docname: str | None = None,
    lineno: int | None = None,
    lineno_content: int | None = None,
    external_url: str | None = None,
    is_import: bool = False,
    is_external: bool = False,
    hops: Iterable[NeedSourceHop] | None = None,
) -> NeedItemSource:
    """``NeedItemSourceUnknown``: the hops given, else the page of ``docname``; for an
    external need, its ``external`` hop first."""
    given = _page(docname) if hops is None else checked_hops(hops)
    if is_external and not (given and given[0].kind == "external"):
        given = (_external(external_url), *given)
    return NeedItemSource(
        given, lineno=lineno, lineno_content=lineno_content, is_import=is_import
    )


def _directive(
    *,
    docname: str | None = None,
    lineno: int | None = None,
    lineno_content: int,
    parser_lineno: int | None = None,
    hops: Iterable[NeedSourceHop] | None = None,
) -> NeedItemSource:
    """``NeedItemSourceDirective``: the hops given, else the page of ``docname``."""
    return NeedItemSource(
        _page(docname) if hops is None else hops,
        lineno=lineno,
        lineno_content=lineno_content,
        parser_lineno=parser_lineno,
    )


def _service(
    *,
    docname: str | None = None,
    lineno: int,
    hops: Iterable[NeedSourceHop] | None = None,
) -> NeedItemSource:
    """``NeedItemSourceService``: the hops given, else the page of ``docname``."""
    return NeedItemSource(_page(docname) if hops is None else hops, lineno=lineno)


def _external_source(
    *, url: str | None = None, hops: Iterable[NeedSourceHop] | None = None
) -> NeedItemSource:
    """``NeedItemSourceExternal``: the hops given, else the ``external`` hop of
    ``url``."""
    return NeedItemSource((_external(url),) if hops is None else hops)


def _import(
    *,
    docname: str | None = None,
    lineno: int,
    path: str,
    hops: Iterable[NeedSourceHop] | None = None,
) -> NeedItemSource:
    """``NeedItemSourceImport``: the hops given, else a ``file`` hop and the page of
    ``docname``; ``path`` (the argument as written) is not kept."""
    if hops is None:
        hops = (NeedSourceHop(kind="file"), *_page(docname))
    return NeedItemSource(hops, lineno=lineno, is_import=True)


def _named(name: str, factory: FunctionType) -> FunctionType:
    """``factory``, named as the class the caller wrote (a ``TypeError`` for a wrong
    keyword names it)."""
    factory.__name__ = factory.__qualname__ = name
    return factory


_DEPRECATED_SOURCES: Mapping[str, Callable[..., NeedItemSource]] = {
    name: _named(name, factory)
    for name, factory in (
        ("NeedItemSourceUnknown", _unknown),
        ("NeedItemSourceDirective", _directive),
        ("NeedItemSourceService", _service),
        ("NeedItemSourceExternal", _external_source),
        ("NeedItemSourceImport", _import),
    )
}
"""The five names of 9.1.0, and the factory each now is (removed in 10.0)."""


def _deprecation_message(name: str) -> str:
    """The warning of reading one of the five deprecated names."""
    return (
        f"sphinx_needs.need_item.{name} is deprecated and will be removed in "
        "sphinx-needs 10.0: use sphinx_needs.api.NeedItemSource "
        "(NeedItemSource.from_directive(self) in a directive)"
    )


if TYPE_CHECKING:
    # what type checkers see of the five names, which they cannot read from the
    # run-time ``__getattr__`` below: the factories' signatures, deprecated, so code
    # written against 9.1.0 type-checks until 10.0 rather than failing to resolve
    # (``test_need_item_source.py`` compares these with the run-time table)
    from typing_extensions import deprecated

    @deprecated(
        "sphinx_needs.need_item.NeedItemSourceUnknown is deprecated and will be removed in "
        "sphinx-needs 10.0: use sphinx_needs.api.NeedItemSource (NeedItemSource.from_directive(self) in a directive)"
    )
    def NeedItemSourceUnknown(  # noqa: N802
        *,
        docname: str | None = None,
        lineno: int | None = None,
        lineno_content: int | None = None,
        external_url: str | None = None,
        is_import: bool = False,
        is_external: bool = False,
        hops: Iterable[NeedSourceHop] | None = None,
    ) -> NeedItemSource: ...

    @deprecated(
        "sphinx_needs.need_item.NeedItemSourceDirective is deprecated and will be removed in "
        "sphinx-needs 10.0: use sphinx_needs.api.NeedItemSource (NeedItemSource.from_directive(self) in a directive)"
    )
    def NeedItemSourceDirective(  # noqa: N802
        *,
        docname: str | None = None,
        lineno: int | None = None,
        lineno_content: int,
        parser_lineno: int | None = None,
        hops: Iterable[NeedSourceHop] | None = None,
    ) -> NeedItemSource: ...

    @deprecated(
        "sphinx_needs.need_item.NeedItemSourceService is deprecated and will be removed in "
        "sphinx-needs 10.0: use sphinx_needs.api.NeedItemSource (NeedItemSource.from_directive(self) in a directive)"
    )
    def NeedItemSourceService(  # noqa: N802
        *,
        docname: str | None = None,
        lineno: int,
        hops: Iterable[NeedSourceHop] | None = None,
    ) -> NeedItemSource: ...

    @deprecated(
        "sphinx_needs.need_item.NeedItemSourceExternal is deprecated and will be removed in "
        "sphinx-needs 10.0: use sphinx_needs.api.NeedItemSource (NeedItemSource.from_directive(self) in a directive)"
    )
    def NeedItemSourceExternal(  # noqa: N802
        *,
        url: str | None = None,
        hops: Iterable[NeedSourceHop] | None = None,
    ) -> NeedItemSource: ...

    @deprecated(
        "sphinx_needs.need_item.NeedItemSourceImport is deprecated and will be removed in "
        "sphinx-needs 10.0: use sphinx_needs.api.NeedItemSource (NeedItemSource.from_directive(self) in a directive)"
    )
    def NeedItemSourceImport(  # noqa: N802
        *,
        docname: str | None = None,
        lineno: int,
        path: str,
        hops: Iterable[NeedSourceHop] | None = None,
    ) -> NeedItemSource: ...


if not TYPE_CHECKING:
    # at run time only: a type checker that saw a module ``__getattr__`` would type
    # every name of this module as ``Any``, so a misspelt import from it would pass

    def __getattr__(name: str) -> Any:
        """The five deprecated names, each warning where it is read."""
        if (factory := _DEPRECATED_SOURCES.get(name)) is not None:
            warnings.warn(
                _deprecation_message(name),
                DeprecationWarning,
                stacklevel=2,
            )
            return factory
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@dataclass(slots=True, frozen=True, kw_only=True)
class NeedsContent:
    """A class representing the content of a need item."""

    doctype: str
    content: str
    pre_content: str | None = None
    post_content: str | None = None
    jinja_content: bool = False
    template: str | None = None
    pre_template: str | None = None
    post_template: str | None = None

    dict_repr: NeedsContentInfoType = field(  # ty: ignore[no-matching-overload]
        init=False, default_factory=dict, repr=False
    )

    def __post_init__(self) -> None:
        d: NeedsContentInfoType = {
            "doctype": self.doctype,
            "content": self.content,
            "pre_content": self.pre_content,
            "post_content": self.post_content,
            "jinja_content": self.jinja_content,
            "template": self.template,
            "pre_template": self.pre_template,
            "post_template": self.post_template,
        }
        self.dict_repr.update(d)


@dataclass(slots=True, frozen=True, kw_only=True)
class NeedPartData:
    """A class representing a part of a need, which is generally derived from ``:np:`` role within the parent need."""

    id: str
    content: str
    backlinks: dict[str, list[NeedLink]] = field(default_factory=dict)
    origin: Literal["content", "stated"] = "stated"
    """Where the part comes from: ``"content"``, a part its need's content marks (a
    :ref:`need_part` role), or ``"stated"``, a part its need is given that the content
    does not mark (by a record, or by the caller creating the need). A part built
    without one is stated by the code that builds it. It is not written to needs.json,
    and a filter does not read it.

    .. versionadded:: 9.4.0
    """


@dataclass(slots=True, frozen=True, kw_only=True)
class NeedModification:
    """A class representing a modification to a need item, by a needextend directive."""

    docname: str | None = None
    lineno: int | None = None


class NeedConstraintResults(Mapping[str, tuple[tuple[str, bool, str | None], ...]]):
    """A class representing the results of constraints on a need item."""

    __slots__ = ("_data",)

    def __init__(
        self, constraints: Mapping[str, tuple[tuple[str, bool, str | None], ...]]
    ) -> None:
        self._data: Mapping[str, tuple[tuple[str, bool, str | None], ...]] = constraints

    def __getitem__(self, key: str) -> tuple[tuple[str, bool, str | None], ...]:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return f"NeedConstraintResults({self._data!r})"

    def to_dict(self) -> dict[str, dict[str, bool]]:
        """Convert the constraint results to a dictionary."""
        return {
            constraint: {check: result for check, result, _ in results}
            for constraint, results in self._data.items()
        }

    def first_error(self) -> str | None:
        """Return the first error message found in the constraint results, or None if none found."""
        for results in self._data.values():
            for _, passed, error in results:
                if not passed and error is not None:
                    return error
        return None

    def all_passed(self) -> bool:
        """Return True if all constraints passed, False otherwise."""
        return all(
            passed for results in self._data.values() for _, passed, _ in results
        )


#: A condition that starts with ``[``, after any spaces
_BRACKETED_CONDITION = re.compile(r" *\[")
#: A condition as :meth:`NeedLink.to_link_string` writes one of the above that also ends
#: with ``]``: one space more
_MARKED_CONDITION = re.compile(r" +\[")


@dataclass(slots=True, frozen=True, kw_only=True)
class NeedLink:
    """A class representing a link from one need to another.

    .. versionadded:: 8.0.0
    """

    id: str
    part: str | None = None
    condition: str | None = None
    _filter_string: str = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "_filter_string",
            # the empty part (`ID.`) keeps its `.`: it is no part, and no need
            f"{self.id}.{self.part}" if self.part is not None else self.id,
        )

    @staticmethod
    def from_string(link_str: str, *, parse_conditions: bool = True) -> NeedLink:
        """Parse a link from a string (infallible, best-effort).

        Supports formats: ``ID``, ``ID.part``, ``ID[condition]``,
        ``ID.part[condition]``, ``ID[[nested_condition]]``.

        The condition opens with the run of ``[`` after the address, and runs to the
        same number of ``]`` that end the string, so it may itself hold and end in
        ``]``: ``ID[x == a[0]]`` and ``ID[[x == a[0]]]`` are the condition
        ``x == a[0]``. A condition that starts with ``[`` and ends with ``]`` is
        written with one space after the opening brackets, which is dropped
        (``ID[ [1] == a[:1]]`` is ``[1] == a[:1]``); one that starts with ``[`` and
        does not end with ``]`` needs nothing (``ID[[1] == y]`` is ``[1] == y``). An
        empty condition is no condition.

        On malformed brackets (unclosed, trailing text), falls back to
        parsing without a condition. Use :meth:`from_string_with_warnings`
        if you need to detect malformed input.

        :param parse_conditions: Whether to parse ``[condition]`` brackets.
        """
        return NeedLink.from_string_with_warnings(
            link_str, parse_conditions=parse_conditions
        )[0]

    @staticmethod
    def from_string_with_warnings(
        link_str: str, *, parse_conditions: bool = True
    ) -> tuple[NeedLink, list[str]]:
        """Parse a link from a string, returning warnings for malformed input.

        Same parsing as :meth:`from_string`, but returns a list of warning
        messages instead of silently ignoring malformed brackets.

        :param parse_conditions: Whether to parse ``[condition]`` brackets.
        :returns: A tuple of ``(NeedLink, warnings)``.
        """
        warnings: list[str] = []

        if not parse_conditions:
            return NeedLink.parse_address(link_str), warnings

        # Find the first '[' that could start a condition
        bracket_start = link_str.find("[")
        if bracket_start <= 0:
            # No condition or no address before '[' — plain ID or ID.part
            return NeedLink.parse_address(link_str), warnings

        address = link_str[:bracket_start]
        rest = link_str[bracket_start:]

        # Count opening bracket depth
        depth = 0
        while depth < len(rest) and rest[depth] == "[":
            depth += 1

        # The condition runs to the closing brackets that end the link, so that it may
        # itself end in `]` (`REQ[x == a[0]]`). Where the link ends otherwise, the first
        # closing run is the end of the condition, and the text after it is malformed.
        closing = "]" * depth
        inner = rest[depth:]
        close_pos = inner.find(closing)
        if close_pos < 0:
            # A condition that starts with `[` adds its own to the opening run: the
            # link `REQ[[1] == y]` opens with two and ends with one. The condition is
            # what lies within the closing run that ends the link, and as many opening
            # brackets.
            closed = len(rest) - len(rest.rstrip("]"))
            if 0 < closed < depth:
                condition = rest[closed:-closed]
                return NeedLink.parse_address(address, condition=condition), warnings
            warnings.append(
                f"Unclosed condition brackets in link {link_str!r}: "
                f"expected {depth} closing ']' characters."
            )
            return NeedLink.parse_address(link_str), warnings

        if not inner.endswith(closing):
            trailing = inner[close_pos + depth :]
            warnings.append(
                f"Unexpected text after closing condition bracket "
                f"in link {link_str!r}: {trailing!r}."
            )
            return NeedLink.parse_address(address), warnings

        condition = inner[: len(inner) - depth]
        if condition.endswith("]") and _MARKED_CONDITION.match(condition):
            # the space `to_link_string` writes before a condition that starts with
            # `[` and ends with `]`
            condition = condition[1:]
        link = NeedLink.parse_address(
            address, condition=condition if condition else None
        )
        return link, warnings

    @staticmethod
    def parse_address(address: str, /, *, condition: str | None = None) -> NeedLink:
        """Parse an address string into a NeedLink, optionally with a condition."""
        if "." in address:
            id_, part = address.split(".", maxsplit=1)
            return NeedLink(id=id_, part=part, condition=condition)
        return NeedLink(id=address, condition=condition)

    def to_filter_string(self) -> str:
        """Convert the link to a filter string, e.g. 'NEED-1' or 'NEED-1.part'.

        This does **not** include the condition.
        """
        return self._filter_string

    def to_link_string(self) -> str:
        """Serialize the link including the condition, e.g. 'NEED-1[cond]' or 'NEED-1.part[cond]'.

        Uses bracket depth one greater than the longest consecutive run of
        ``]`` in the condition, and one space after the opening brackets when the
        condition starts with ``[`` (after any spaces) and ends with ``]``, so the
        result reads back through :meth:`from_string` as the same link. An empty
        condition is written ``ID[]``, which reads as no condition.
        """
        base = f"{self.id}.{self.part}" if self.part is not None else self.id
        if self.condition is None:
            return base
        condition = self.condition
        if condition.endswith("]") and _BRACKETED_CONDITION.match(condition):
            # Its own `[` would read as more opening brackets, and its own `]` as more
            # closing ones: one space after the opening brackets keeps them apart, and
            # the reader drops it.
            condition = " " + condition
        # Find the longest consecutive run of ']' in the condition
        max_run = 0
        current_run = 0
        for ch in self.condition:
            if ch == "]":
                current_run += 1
                if current_run > max_run:
                    max_run = current_run
            else:
                current_run = 0
        depth = max_run + 1
        open_b = "[" * depth
        close_b = "]" * depth
        return f"{base}{open_b}{condition}{close_b}"


_NATURAL_SORT_RE = re.compile(r"(\d+)")


def _natural_sort_key(value: str) -> list[str | int]:
    """Build a sort key for natural ordering: digit runs are compared as ints.

    For example, ``REQ_2`` < ``REQ_9`` < ``REQ_10`` (instead of the default
    lexicographic ``REQ_10`` < ``REQ_2`` < ``REQ_9``). Non-digit runs are
    case-folded so the order is case-insensitive.
    """
    return [
        int(tok) if tok.isdigit() else tok.casefold()
        for tok in _NATURAL_SORT_RE.split(value)
    ]


def _natural_sort_key_total(value: str) -> tuple[list[str | int], str]:
    """A total natural sort key: :func:`_natural_sort_key`, ties broken by the string.

    ``R_02``, ``R_2`` and ``r_2`` share one natural key, so the string itself, compared
    by code point, orders them (``R_02`` < ``R_2`` < ``r_2``) whatever order they came in.
    """
    return _natural_sort_key(value), value


def _link_natural_sort_key(link: NeedLink) -> tuple[list[str | int], str, str]:
    """Natural sort key for a :class:`NeedLink`: its filter string's total natural key
    (see :func:`_natural_sort_key_total`), then the link with its condition, so that
    links to one target under different conditions (``R_2``, ``R_2[status == 'open']``)
    are ordered too, and the order is total."""
    natural, filter_string = _natural_sort_key_total(link.to_filter_string())
    return natural, filter_string, link.to_link_string()


_TYPE_NAMES: Final = {
    "string": ("a string", "strings"),
    "boolean": ("a boolean", "booleans"),
    "integer": ("an integer", "integers"),
    "number": ("a number", "numbers"),
}


def _expected_type(field: FieldSchema) -> str:
    """What a field admits, as a refusal names it: ``a list of strings or None``."""
    if field.item_type is not None:
        expected = f"a list of {_TYPE_NAMES[field.item_type][1]}"
    else:
        expected = _TYPE_NAMES[field.type][0]
    return f"{expected} or None" if field.admits_null else expected


class NeedItem:
    """A class representing a single need item."""

    __slots__ = (
        "_backlinks",
        "_backlinks_keymap",
        "_computed",
        "_constraint_results",
        "_content",
        "_core",
        "_derived",
        "_dynamic_fields",
        "_extras",
        "_fields",
        "_id_local",
        "_id_ns",
        "_links",
        "_modifications",
        "_nested_in",
        "_parts",
        "_source",
    )

    _immutable_core = {"id", "type"}

    def __init__(
        self,
        *,
        source: NeedItemSourceProtocol | None,
        content: NeedsContent,
        core: NeedsInfoType,
        extras: dict[str, AllowedTypes | None],
        links: dict[str, list[str]] | dict[str, list[NeedLink]],
        backlinks: dict[str, list[str]] | dict[str, list[NeedLink]] | None = None,
        parts: Sequence[NeedPartData] = (),
        modifications: Sequence[NeedModification] = (),
        constraint_results: NeedConstraintResults | None = None,
        dynamic_fields: dict[str, FieldFunctionArray | LinksFunctionArray]
        | None = None,
        derived: Iterable[str] = (),
        fields: TypeFieldsSchema | None = None,
        _id_split: tuple[tuple[str, ...], str] | None = None,
        _nested_in: str | None = None,
        _validate: bool = True,
    ) -> None:
        """Initialize the NeedItem instance.

        :param source: The source of the need item.
        :param core: The core data of the need item.
        :param extras: Additional data for the need item.
            This should contain all extra keys that are defined in the configuration,
            and should not contain any keys that are in core, links or backlinks.
        :param links: Links associated with the need item.
            This should contain all link keys that are defined in the configuration,
            and should not contain any keys that are in core or extras.
        :param backlinks: Backlinks associated with the need item.
           If set, this must contain all keys that are in links,
           and should not contain any keys that are in core or extras.
        :param derived: The keys of the derived fields (extras or links keys), which
            ``need[key] = value`` refuses: they hold what their rules compute
            (:attr:`~sphinx_needs.needs_schema.FieldsSchema.derived_names`).
        :param fields: The fields of the need's type
            (:meth:`~sphinx_needs.needs_schema.FieldsSchema.for_type`), which
            ``need[key] = value`` checks a value against; ``None`` (the default, a need
            built by hand) checks none.
        :param _id_split: The need's namespace, as a tuple of segments, and its local
            id, as the creation of the need read them from its id
            (:ref:`needs_namespaced_ids`); ``None`` is a plain id, ``((), id)``.
            Internal: read once, where a need is created, and kept by every copy.
        :param _nested_in: The id of the need this need is written in, ``None`` for a
            need written in no need. Internal: set where the need's place is read
            (``analyse_need_locations``), and kept by every copy.
        :param _validate: Perform runtime type validation of initialisation inputs
        """
        if _validate:
            # run pre-checks
            if not isinstance(core, dict):
                raise TypeError("NeedItem core must be a dictionary.")
            if missing_core := set(NeedsInfoType.__annotations__).difference(core):
                raise ValueError(
                    f"NeedItem core missing required keys: {sorted(missing_core)}"
                )
            if extra_core := set(core).difference(NeedsInfoType.__annotations__):
                raise ValueError(
                    f"NeedItem core contains extra keys: {sorted(extra_core)}"
                )
            if not isinstance(extras, dict):
                raise TypeError("NeedItem extras must be a dictionary.")
            if not isinstance(links, dict):
                raise TypeError("NeedItem links must be a dictionary.")
            if backlinks is not None and not isinstance(backlinks, dict):
                raise TypeError("NeedItem backlinks must be a dictionary.")
            if source is not None and not isinstance(source, NeedItemSourceProtocol):
                raise TypeError("NeedItem source must obey the NeeItemSourceProtocol.")
            if not isinstance(content, NeedsContent):
                raise TypeError("NeedItem content must be a NeedsContent instance.")
            if not isinstance(modifications, Sequence) or any(
                not isinstance(m, NeedModification) for m in modifications
            ):
                raise TypeError(
                    "NeedItem modifications must be a sequence of NeedModification instances."
                )
            if not isinstance(dynamic_fields, None | dict):
                raise TypeError("NeedItem dynamic_fields must be a dictionary or None.")
            if _id_split is not None and join_id(*_id_split) != core["id"]:
                raise ValueError(
                    f"NeedItem namespace and local id {_id_split!r} do not make its "
                    f"id {core['id']!r}"
                )

        # set internal fields
        self._dynamic_fields: dict[str, FieldFunctionArray | LinksFunctionArray] = (
            dynamic_fields.copy() if dynamic_fields is not None else {}
        )
        self._core: NeedsInfoType = core.copy()
        self._extras: dict[str, AllowedTypes | None] = extras.copy()
        # one set shared by the needs of a build, per process (a parallel worker
        # unpickles its own): a frozenset is not copied
        self._derived: frozenset[str] = frozenset(derived)
        # the schema of the need's type, shared by the needs of that type: never
        # copied, and pointed at each build's own (its working copies, and the stored
        # needs at env-updated)
        self._fields: TypeFieldsSchema | None = fields
        self._links: dict[str, list[NeedLink]] = {
            key: [NeedLink.from_string(v) if isinstance(v, str) else v for v in value]
            for key, value in links.items()
        }
        if backlinks is None:
            self._backlinks: dict[str, list[NeedLink]] = {li: [] for li in self._links}
        else:
            self._backlinks = {
                key: [
                    NeedLink.from_string(v) if isinstance(v, str) else v for v in value
                ]
                for key, value in backlinks.items()
            }
        self._backlinks_keymap: dict[str, str] = {
            f"{key}_back": key for key in self._links
        }
        """mapping of exposed backlink keys to actual link keys, e.g. {'link_type_back': 'link_type'}
        
        This is required for distinct access to backlinks in the NeedItem API.

        """
        # set once, where the need is created: the id never changes, so neither can
        # they. The tuple is shared by the needs of one namespace
        self._id_ns: tuple[str, ...]
        self._id_local: str
        self._id_ns, self._id_local = (
            ((), core["id"]) if _id_split is None else _id_split
        )
        self._nested_in: str | None = _nested_in
        self._content: NeedsContent = content
        self._source: NeedItemSourceProtocol = (
            source if source is not None else NeedItemSource()
        )
        self.set_parts(parts, _recompute=False)
        self._modifications: tuple[NeedModification, ...] = tuple(modifications)
        self.set_constraint_results(constraint_results, _recompute=False)
        self._recompute()

        # consistency checks for data, this is optional so that we don't have to re-run when copying an instance.
        if _validate:
            if not all(
                isinstance(v, list) and all(isinstance(i, NeedLink) for i in v)
                for v in self._links.values()
            ):
                raise TypeError(
                    "NeedItem links must be a dictionary of lists of NeedLink instances."
                )
            if not all(
                isinstance(v, list) and all(isinstance(i, NeedLink) for i in v)
                for v in self._backlinks.values()
            ):
                raise TypeError(
                    "NeedItem backlinks must be a dictionary of lists of NeedLink instances."
                )
            if set(self._backlinks) != set(self._links):
                raise ValueError(
                    f"Backlink keys must be the same as link keys, difference found: {sorted(set(self._backlinks) ^ set(self._links))}"
                )
            all_keys = [
                *self._core,
                *self._extras,
                *self._links,
                *self._backlinks_keymap,
                *self._source.dict_repr,
                *self._content.dict_repr,
                *self._computed,
            ]
            if len(all_keys) != len(set(all_keys)):
                duplicates = sorted(
                    key for key in set(all_keys) if all_keys.count(key) > 1
                )
                raise ValueError(
                    f"NeedItem keys must be unique across core, computed, extras, links, and backlinks. Duplicate keys: {duplicates}"
                )
            if constraint_results is not None and set(constraint_results) != set(
                self._core.get("constraints", [])
            ):
                raise ValueError(
                    "constraint_results keys must match the constraints defined in the need."
                )
            if not_fields := self._derived.difference(self._extras, self._links):
                raise ValueError(
                    f"NeedItem derived keys must be extras or links keys, not: {sorted(not_fields)}"
                )

    def _recompute(self) -> None:
        parts: Mapping[str, NeedsPartType] = {
            p.id: {
                "id": p.id,
                "content": p.content,
                **(
                    {
                        f"{k}_back": [li.to_filter_string() for li in v]
                        for k, v in p.backlinks.items()
                        if v
                    }
                    if p.backlinks is not None
                    else {}
                ),
            }
            for p in self._parts.values()
        }
        self._computed: NeedsInfoComputedType = {
            "is_need": True,
            "is_part": False,
            "modifications": len(self._modifications),
            "is_modified": bool(self._modifications),
            "id_parent": self._core["id"],
            "id_complete": self._core["id"],
            "parts": parts,
            "constraints_results": self._constraint_results.to_dict()
            if self._constraint_results is not None
            else None,
            "constraints_error": self._constraint_results.first_error()
            if self._constraint_results is not None
            else None,
            "constraints_passed": self._constraint_results.all_passed()
            if self._constraint_results is not None
            else None,
            "section_name": sections[0]
            if (sections := self._core["sections"])
            else None,
            "parent_need": parent_needs[0].to_filter_string()
            if (parent_needs := self._links.get("parent_needs"))
            else None,
        }

    @property
    def id(self) -> str:
        """Return the ID of the need item."""
        return self._core["id"]

    @property
    def id_ns(self) -> str:
        """The need's namespace, as text: ``"nc::m2"`` for the id ``nc::m2::REQ_1``,
        ``""`` for a plain id (:ref:`namespaced_ids`). **Experimental.**"""
        return format_namespace(self._id_ns)

    @property
    def id_ns_segments(self) -> tuple[str, ...]:
        """The need's namespace, as its segments: ``("nc", "m2")`` for the id
        ``nc::m2::REQ_1``, ``()`` for a plain id (:ref:`namespaced_ids`).
        **Experimental.**"""
        return self._id_ns

    @property
    def id_local(self) -> str:
        """The need's local id: ``"REQ_1"`` for the id ``nc::m2::REQ_1``, the whole id
        for a plain id (:ref:`namespaced_ids`). **Experimental.**"""
        return self._id_local

    @property
    def source(self) -> NeedItemSourceProtocol:
        """Return the source of the need item."""
        return self._source

    def _set_placement_semantic(self, semantic: tuple[NeedSourceSemantic, ...]) -> None:
        """Replace the source once, its placement hop given ``semantic``.

        Internal: the doctree-read walk (``analyse_need_locations``) is its one caller,
        as the resolver is ``_set_resolved``'s. The source and its hops are immutable,
        so this is the one way a hop changes after the need is created. A source without
        hops (a third party's, which obeys only :class:`NeedItemSourceProtocol`) or
        without a placement (an external need) is left as it is.

        :raises ValueError: if the placement's semantic location is already set.
        """
        source = self._source
        if not isinstance(source, NeedItemSource) or source.placement is None:
            return
        self._source = source._with_placement_semantic(semantic)

    @property
    def nested_in(self) -> str | None:
        """The id of the need this need is written in (its content holds the need's
        directive), or ``None`` for a need written in no need: its parent is then the
        one it states, if any (#2661). **Experimental.**"""
        return self._nested_in

    def _set_nested_in(self, need_id: str | None) -> None:
        """Record the need this need is written in.

        Internal: the doctree-read walk (``analyse_need_locations``) is its one caller.
        """
        self._nested_in = need_id

    @property
    def content(self) -> NeedsContent:
        """Return the content of the need item."""
        return self._content

    @property
    def parts(self) -> Iterable[NeedPartData]:
        """Return the parts of the need item."""
        yield from self._parts.values()

    @property
    def has_dynamic_fields(self) -> bool:
        """Return True if the need item has dynamic fields, False otherwise."""
        return bool(self._dynamic_fields)

    @property
    def modifications(self) -> tuple[NeedModification, ...]:
        """Return the modifications of the need item."""
        return self._modifications

    @property
    def constraint_results(self) -> NeedConstraintResults | None:
        """Return the constraint results of the need item."""
        return self._constraint_results

    def __repr__(self) -> str:
        """Return a string representation of the NeedItem."""
        return f"NeedItem(core={self._core!r}, extras={self._extras!r}, links={self._links!r}, backlinks={self._backlinks!r}, source={self._source!r}, content={self._content!r}, parts={self._parts!r}, modifications={self._modifications!r}, dynamic_fields={self._dynamic_fields!r})"

    def __str__(self) -> str:
        """Return a string representation of the NeedItem."""
        return f"NeedItem(core={self._core!s}, extras={self._extras!s}, links={self._links!s}, backlinks={self._backlinks!s}, source={self._source!s}, content={self._content!s}, parts={self._parts!s}, modifications={self._modifications!s}, dynamic_fields={self._dynamic_fields!s})"

    def copy(self) -> NeedItem:
        """Return a copy of the NeedItem."""
        return NeedItem(
            core=self._core,
            extras=self._extras,
            links=self._links,
            backlinks=self._backlinks,
            source=self._source,
            content=self._content,
            parts=list(self._parts.values()),
            modifications=self._modifications,
            constraint_results=self._constraint_results,
            dynamic_fields=self._dynamic_fields,
            derived=self._derived,
            fields=self._fields,
            _id_split=(self._id_ns, self._id_local),
            _nested_in=self._nested_in,
            _validate=False,
        )

    def _working_copy(self, *, fields: TypeFieldsSchema | None) -> NeedItem:
        """A copy that a build's post-processing writes into, this need left as it is.

        :meth:`copy` gives the copy dictionaries and link lists of its own; here every
        list or dictionary value of a core or extra field is copied too (a callback may
        append to one in place), and each part, with back link lists of its own (the
        back links are built into a part's lists in place). Every other value is
        immutable or is replaced, never written into.

        :param fields: The fields of the need's type in the build in progress, which
            ``need[key] = value`` checks the copy's values against: a need kept from an
            earlier build holds that build's.
        """
        copied = self.copy()
        copied._fields = fields
        # the values are written by key, whatever the field: as plain dictionaries
        core: dict[str, Any] = copied._core  # ty: ignore[invalid-assignment]
        extras: dict[str, Any] = copied._extras
        for values in (core, extras):
            for key, value in values.items():
                if isinstance(value, list):
                    values[key] = list(value)
                elif isinstance(value, dict):
                    values[key] = dict(value)
        copied._parts = {
            part_id: dataclasses.replace(
                part, backlinks={k: list(v) for k, v in part.backlinks.items()}
            )
            for part_id, part in copied._parts.items()
        }
        return copied

    def __eq__(self, other: object) -> bool:
        """Check if two NeedItems are equal."""
        if not isinstance(other, NeedItem):
            return False
        return self._source == other._source and self._equal_but_source(other)

    def _moved_only(self, other: NeedItem) -> bool:
        """Whether ``other`` is this need written at other lines: equal to it but for the
        line numbers of its source (``lineno``, ``lineno_content``, the parser's, and
        the lines its hops record).

        That is what an edit above a need in its document changes, and nothing else.
        """
        return (
            self._source != other._source
            and _without_lines(self._source) == _without_lines(other._source)
            and self._equal_but_source(other)
        )

    def _equal_but_source(self, other: NeedItem) -> bool:
        # the derived keys and the fields are not compared: they are wiring from the
        # schema, not data
        return (
            self._core == other._core
            and self._extras == other._extras
            and self._links == other._links
            and self._backlinks == other._backlinks
            and self._content == other._content
            and self._parts == other._parts
            and self._modifications == other._modifications
            and self._constraint_results == other._constraint_results
            and self._dynamic_fields == other._dynamic_fields
            and self._nested_in == other._nested_in
        )

    def __ne__(self, other: object) -> bool:
        """Check if two NeedItems are not equal."""
        return not self.__eq__(other)

    def __contains__(self, key: str) -> bool:
        """Check if the need item contains a key."""
        return (
            key in self._core
            or key in self._extras
            or key in self._links
            or key in self._backlinks_keymap
            or key in self._source.dict_repr
            or key in self._content.dict_repr
            or key in self._computed
        )

    def __iter__(self) -> Iterator[str]:
        """Return an iterator over the keys of the need item."""
        return chain(
            self._core,
            self._extras,
            self._links,
            self._backlinks_keymap,
            self._source.dict_repr,
            self._content.dict_repr,
            self._computed,
        )

    @overload
    def __getitem__(
        self,
        key: Literal[
            "collapse",
            "hide",
            "is_import",
            "is_external",
            "is_modified",
            "is_need",
            "is_part",
            "jinja_content",
            "has_dead_links",
            "has_forbidden_dead_links",
            "constraints_passed",
        ],
    ) -> bool: ...

    @overload
    def __getitem__(
        self,
        key: Literal[
            "id",
            "id_parent",
            "id_complete",
            "type",
            "type_name",
            "type_prefix",
            "type_color",
            "type_style",
            "content",
            "pre_content",
            "post_content",
            "doctype",
            "external_url",
            "external_css",
        ],
    ) -> str: ...

    @overload
    def __getitem__(
        self,
        key: Literal[
            "status",
            "docname",
            "external_url",
            "layout",
            "style",
            "template",
            "post_template",
            "pre_template",
            "constraints_error",
            "section_name",
            "parent_need",
        ],
    ) -> str | None: ...

    @overload
    def __getitem__(self, key: Literal["modifications"]) -> int: ...

    @overload
    def __getitem__(self, key: Literal["lineno", "lineno_content"]) -> int | None: ...

    @overload
    def __getitem__(self, key: Literal["tags", "constraints"]) -> Sequence[str]: ...

    @overload
    def __getitem__(self, key: Literal["arch"]) -> Mapping[str, str]: ...

    @overload
    def __getitem__(self, key: Literal["parts"]) -> Mapping[str, NeedsPartType]: ...

    @overload
    def __getitem__(
        self, key: Literal["constraints_results"]
    ) -> Mapping[str, Mapping[str, bool]]: ...

    @overload
    def __getitem__(self, key: str) -> Any: ...

    def __getitem__(self, key: str) -> Any:
        """Get an item by key."""
        if key in self._computed:
            return self._computed[key]  # ty: ignore[non-literal-typed-dict-key]
        if key in self._core:
            return self._core[key]  # ty: ignore[non-literal-typed-dict-key]
        elif key in self._extras:
            return self._extras[key]
        elif key in self._links:
            return [li.to_filter_string() for li in self._links[key]]
        elif key in self._backlinks_keymap:
            return [
                li.to_filter_string()
                for li in self._backlinks[self._backlinks_keymap[key]]
            ]
        elif key in self._source.dict_repr:
            return self._source.dict_repr[key]  # ty: ignore[non-literal-typed-dict-key]
        elif key in self._content.dict_repr:
            return self._content.dict_repr[key]  # ty: ignore[non-literal-typed-dict-key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        """Get an item by key with a default value."""
        if key in self:
            return self[key]
        return default

    def keys(self) -> Iterable[str]:
        """Return the keys of the need item."""
        return chain(
            self._core.keys(),
            self._extras.keys(),
            self._links.keys(),
            self._backlinks_keymap.keys(),
            self._source.dict_repr.keys(),
            self._content.dict_repr.keys(),
            self._computed.keys(),
        )

    def values(self) -> Iterable[Any]:
        """Return the values of the need item."""
        return chain(
            self._core.values(),
            self._extras.values(),
            ([li.to_filter_string() for li in links] for links in self._links.values()),
            (
                [li.to_filter_string() for li in links]
                for links in self._backlinks.values()
            ),
            self._source.dict_repr.values(),
            self._content.dict_repr.values(),
            self._computed.values(),
        )

    def items(self) -> Iterable[tuple[str, Any]]:
        """Return the items of the need item."""
        return chain(
            self._core.items(),
            self._extras.items(),
            ((k, [li.to_filter_string() for li in v]) for k, v in self._links.items()),
            (
                (k1, [li.to_filter_string() for li in self._backlinks[k2]])
                for k1, k2 in self._backlinks_keymap.items()
            ),
            self._source.dict_repr.items(),
            self._content.dict_repr.items(),
            self._computed.items(),
        )

    def iter_core_items(self) -> Iterable[tuple[str, Any]]:
        """Return the core items of the need item."""
        return chain(
            self._core.items(),
            self._source.dict_repr.items(),
            self._content.dict_repr.items(),
            self._computed.items(),
        )

    def __setitem__(self, key: str, value: Any) -> None:
        """Set an item by key.

        A derived field (``derived``) cannot be set: it holds what its rule computes.
        A value of a field its declaration does not admit is refused with
        ``TypeError``, as a link that is not a list of strings is: ``None`` where the
        field does not admit it, else a value not of the field's type (a list of
        items of its type, for an array). The value is set as written: an integer in
        a ``number`` field is not converted. Write a new value rather than change one
        in place (``need[key] = [*need[key], "x"]``, not ``need[key].append("x")``):
        a list changed in place is not checked.

        .. versionchanged:: 9.5.0

           A value of the wrong type for a field (a core field with a schema, such as
           ``status`` or ``tags``, or an extra field) is refused; it was set.
        """
        self._refuse_derived(key)
        self._refuse_closed(key)
        if (
            self._fields is not None
            and (
                (field := self._fields.get_core_field(key)) is not None
                or (field := self._fields.get_extra_field(key)) is not None
            )
            and not (field.admits_null if value is None else field.type_check(value))
        ):
            raise TypeError(
                f"Value for field {key!r} of need {self.id!r} must be "
                f"{_expected_type(field)}, not {type(value).__name__} {value!r}."
            )
        self._store(key, value)

    def _set_extended(self, key: str, value: Any) -> None:
        """Set a field as a ``needextend`` applies it.

        Every refusal of ``need[key] = value`` holds here but the type check: the value
        was converted by the field's declaration when the needextend's document was
        read, and a need kept from an earlier build is checked against this build's
        declarations, which a field declared from code may have changed since (the
        schema validation then reports the value, as it did before the check).
        """
        self._refuse_derived(key)
        self._set_resolved(key, value)

    def _set_resolved(self, key: str, value: Any) -> None:
        """Set a field as the resolver computes it, a derived field too.

        The resolver's own write (:mod:`sphinx_needs.functions.functions`), for every
        value it computes: a derived field's, and an authored ``[[…]]``, ``<<…>>`` or
        ``<{…}>`` value's alike, so it is the resolver's write, not the derived write.
        Every other writer sets through ``need[key] = value``, which refuses a derived
        field; every other refusal of ``need[key] = value`` holds here but the type check
        of a field, as the resolver checks the type of what it computes itself, and
        reports a value of the wrong type as a warning.
        """
        self._refuse_closed(key)
        self._store(key, value)

    def _refuse_derived(self, key: str) -> None:
        """:raises KeyError: if ``key`` is a derived field, which its rule computes."""
        if key in self._derived:
            raise KeyError(
                f"Cannot set derived field {key!r} in NeedItem: its value is computed by its derive rule."
            )

    def _refuse_closed(self, key: str) -> None:
        """:raises KeyError: if ``key`` is closed to every write: immutable, computed,
        a source or content key, or ``constraints`` once its results are computed."""
        if key in self._immutable_core:
            raise KeyError(f"Cannot modify immutable key {key!r} in NeedItem.")
        if key == "constraints" and self._constraint_results is not None:
            raise KeyError(
                "Cannot modify 'constraints' if 'constraints_results' has already been computed."
            )
        if key in self._computed:
            raise KeyError(f"Cannot modify computed key {key!r} in NeedItem.")
        if key in self._source.dict_repr:
            raise KeyError(f"Cannot modify source key {key!r} in NeedItem.")
        if key in self._content.dict_repr:
            raise KeyError(f"Cannot modify content key {key!r} in NeedItem.")

    def _store(self, key: str, value: Any) -> None:
        """Store ``value`` under ``key``, a link's value checked and converted, once the
        refusals of the caller have run."""
        if key == "constraints":
            # as before the refusals were split from the writes: a write of
            # ``constraints`` its results do not refuse stores nothing
            pass
        elif key in self._core:
            self._core[key] = value  # ty: ignore[non-literal-typed-dict-key]
        elif key in self._extras:
            self._extras[key] = value
        elif key in self._links:
            if not isinstance(value, list) or not all(
                isinstance(v, str | NeedLink) for v in value
            ):
                raise TypeError(
                    f"Value for link key {key!r} must be a list of strings or NeedLink instances."
                )
            self._links[key] = [
                NeedLink.from_string(v) if isinstance(v, str) else v for v in value
            ]
        elif key in self._backlinks_keymap:
            if not isinstance(value, list) or not all(
                isinstance(v, str | NeedLink) for v in value
            ):
                raise TypeError(
                    f"Value for backlink key {key!r} must be a list of strings."
                )
            self._backlinks[self._backlinks_keymap[key]] = [
                NeedLink.from_string(v) if isinstance(v, str) else v for v in value
            ]
        else:
            raise KeyError(f"Only existing keys can be set, not: {key!r}")
        self._recompute()

    def reset_backlinks(self) -> None:
        """Reset all backlinks to empty lists (including parts)."""
        for key in self._backlinks:
            self._backlinks[key] = []
        for part in self._parts.values():
            for k in part.backlinks:
                part.backlinks[k] = []

    def sort_backlinks(self) -> None:
        """Sort the back links, and the parts' back links, in need-id order.

        Ids are compared as strings (``REQ_10`` before ``REQ_9``), as the dynamic
        functions read the needs of a set. This is the order a dynamic function reads
        a back link list in; :meth:`sort_links` sorts it again for the output.
        """
        for value in self._backlinks.values():
            value.sort(key=attrgetter("id"))
        for part in self._parts.values():
            for value in part.backlinks.values():
                value.sort(key=attrgetter("id"))

    def sort_links(self) -> None:
        """Sort all link and backlink lists in place, removing duplicates.

        Sorts outgoing links, backlinks, and part backlinks by the link's
        string representation, treating embedded digit sequences as integers
        so that e.g. ``REQ_2`` < ``REQ_9`` < ``REQ_10``, ids with one such key
        by the string itself (``R_02`` < ``R_2`` < ``r_2``), and links to one
        target by the link with its condition (``R_2`` < ``R_2[status == 'open']``).
        This makes the order of linked need IDs deterministic, regardless of the
        order in which they were added or the iteration order of the needs collection.
        Duplicate :class:`NeedLink` entries (same id, part, and condition)
        are collapsed.
        """
        for key, value in self._links.items():
            self._links[key] = sorted(set(value), key=_link_natural_sort_key)
        for key, value in self._backlinks.items():
            self._backlinks[key] = sorted(set(value), key=_link_natural_sort_key)
        for part in self._parts.values():
            for key, value in part.backlinks.items():
                part.backlinks[key] = sorted(set(value), key=_link_natural_sort_key)

    def add_backlink(self, link_type: str, backlink: str | NeedLink) -> None:
        """Add a backlink to the need."""
        if link_type not in self._backlinks:
            raise KeyError(f"Link type {link_type!r} does not exist in backlinks.")
        backlink = (
            NeedLink.from_string(backlink) if isinstance(backlink, str) else backlink
        )
        if backlink not in self._backlinks[link_type]:
            self._backlinks[link_type].append(backlink)

    def get_part_item(self, part_id: str) -> NeedPartItem | None:
        """Get a part, merged with its parent need, by its ID."""
        try:
            return NeedPartItem(self, part_id)
        except KeyError:
            return None

    def iter_part_items(self) -> Iterable[NeedPartItem]:
        """Yield all parts, merged with the parent part, from a need."""
        for part in self.parts:
            if (part_item := self.get_part_item(part.id)) is not None:
                yield part_item

    def get_extra(self, key: str) -> AllowedTypes | None:
        """Get an extra by key.

        :raises KeyError: If the key is not an extra.
        """
        return self._extras[key]

    def iter_extra_keys(self) -> Iterable[str]:
        """Yield all extra keys."""
        yield from self._extras.keys()

    def iter_extra_items(self) -> Iterable[tuple[str, AllowedTypes | None]]:
        """Yield all extras as key-value pairs."""
        yield from self._extras.items()

    @overload
    def get_links(
        self, link_type: str, *, as_str: Literal[True] = True
    ) -> list[str]: ...

    @overload
    def get_links(
        self, link_type: str, *, as_str: Literal[False]
    ) -> list[NeedLink]: ...

    def get_links(
        self, link_type: str, *, as_str: bool = True
    ) -> list[str] | list[NeedLink]:
        """Get link references by link_type key.

        :raises KeyError: If the link_type is not a link type.
        """
        if as_str:
            return [li.to_filter_string() for li in self._links[link_type]]
        return self._links[link_type]

    def iter_links_keys(self) -> Iterable[str]:
        """Yield all link_type keys."""
        yield from self._links.keys()

    @overload
    def iter_links_items(
        self, as_str: Literal[True] = True
    ) -> Iterable[tuple[str, list[str]]]: ...

    @overload
    def iter_links_items(
        self, as_str: Literal[False] = False
    ) -> Iterable[tuple[str, list[NeedLink]]]: ...

    def iter_links_items(
        self, as_str: bool = True
    ) -> Iterable[tuple[str, list[str]]] | Iterable[tuple[str, list[NeedLink]]]:
        """Yield all links as (link_type, references) pairs."""
        if as_str:
            yield from (
                (key, [li.to_filter_string() for li in value])
                for key, value in self._links.items()
            )
        else:
            yield from self._links.items()

    @overload
    def get_backlinks(
        self, link_type: str, *, as_str: Literal[True] = True
    ) -> list[str]: ...

    @overload
    def get_backlinks(
        self, link_type: str, *, as_str: Literal[False]
    ) -> list[NeedLink]: ...

    def get_backlinks(
        self, link_type: str, *, as_str: bool = True
    ) -> list[str] | list[NeedLink]:
        """Get backlink references by link_type key.

        :raises KeyError: If the link_type is not a backlink type.
        """
        if as_str:
            return [li.to_filter_string() for li in self._backlinks[link_type]]
        return self._backlinks[link_type]

    @overload
    def iter_backlinks_items(
        self, as_str: Literal[True] = True
    ) -> Iterable[tuple[str, list[str]]]: ...

    @overload
    def iter_backlinks_items(
        self, as_str: Literal[False] = False
    ) -> Iterable[tuple[str, list[NeedLink]]]: ...

    def iter_backlinks_items(
        self, as_str: bool = True
    ) -> Iterable[tuple[str, list[str]]] | Iterable[tuple[str, list[NeedLink]]]:
        """Yield all backlinks as (link_type, references) pairs."""
        if as_str:
            yield from (
                (key, [li.to_filter_string() for li in value])
                for key, value in self._backlinks.items()
            )
        else:
            yield from self._backlinks.items()

    def set_content(self, content: NeedsContent) -> None:
        """Replace the content of the need item.

        :param new_content: The new content to set.
        """
        if not isinstance(content, NeedsContent):
            raise TypeError("new_content must be a NeedsContent instance.")
        self._content = content

    def _validate_part(self, part: NeedPartData) -> None:
        """Add a part to the need item."""
        if not isinstance(part, NeedPartData):
            raise TypeError("part must be a NeedPartData instance.")
        if not isinstance(part.id, str) or not part.id:
            raise ValueError(f"Part must have a non-empty string ID: {part.id!r}")
        if not isinstance(part.content, str):
            raise ValueError(f"Part {part.id!r} must have content of string type")
        if part.origin not in ("content", "stated"):
            raise ValueError(
                f"Part {part.id!r} must have the origin 'content' or 'stated', "
                f"not {part.origin!r}"
            )
        if not isinstance(part.backlinks, dict) or any(
            not isinstance(k, str)
            or not isinstance(v, list)
            or any(not isinstance(i, NeedLink) for i in v)
            for k, v in part.backlinks.items()
        ):
            raise ValueError(
                f"Part {part.id!r} backlinks must be a dictionary of lists of NeedLink instances."
            )
        if unknown_part_links := (set(part.backlinks) - set(self._links)):
            raise ValueError(
                f"Part {part.id!r} backlinks keys must be a subset of the need's link types, got unknown keys: {sorted(unknown_part_links)}"
            )

    def set_parts(
        self, parts: Sequence[NeedPartData], *, _recompute: bool = True
    ) -> None:
        """Set the parts of the need item.

        :param parts: The parts to set.
        """
        if not isinstance(parts, Sequence):
            raise TypeError("parts must be a sequence of NeedPartData instances.")
        for part in parts:
            self._validate_part(part)
        if len({p.id for p in parts}) != len(parts):
            raise ValueError("NeedItem parts must have unique IDs.")
        self._parts: dict[str, NeedPartData] = {part.id: part for part in parts}
        if _recompute:
            self._recompute()

    def get_part(self, part_id: str) -> NeedPartData | None:
        """Get a part by its ID."""
        return self._parts.get(part_id)

    def add_modification(self, modification: NeedModification) -> None:
        """Add a modification to the need item.

        :param modification: The modification to add.
        """
        if not isinstance(modification, NeedModification):
            raise TypeError("modification must be a NeedModification instance.")
        self._modifications += (modification,)
        self._recompute()

    def set_constraint_results(
        self,
        constraint_results: NeedConstraintResults | None,
        *,
        _recompute: bool = True,
    ) -> None:
        """Set the constraint results for the need item.

        :param constraint_results: The constraint results to set.
        """
        if constraint_results is not None and not isinstance(
            constraint_results, NeedConstraintResults
        ):
            raise TypeError(
                "constraint_results must be a NeedConstraintResults instance or None."
            )
        if constraint_results is not None and set(constraint_results) != set(
            self._core.get("constraints", [])
        ):
            raise ValueError(
                "constraint_results keys must match the constraints defined in the need."
            )
        self._constraint_results: NeedConstraintResults | None = constraint_results
        if _recompute:
            self._recompute()

    def filter_context(self) -> dict[str, Any]:
        """Build a flat dict of all need fields, suitable for use as an eval/template context.

        This is more efficient than ``{**need}`` because it avoids the per-key
        multi-namespace lookup chain and materializes link string lists only once.
        """
        ctx: dict[str, Any] = {}
        ctx.update(self._core)
        ctx.update(self._extras)
        for key, links in self._links.items():
            ctx[key] = [li.to_filter_string() for li in links]
        for exposed_key, link_key in self._backlinks_keymap.items():
            ctx[exposed_key] = [
                li.to_filter_string() for li in self._backlinks[link_key]
            ]
        ctx.update(self._source.dict_repr)
        ctx.update(self._content.dict_repr)
        ctx.update(self._computed)
        return ctx

    def is_in_document(self, docname: str) -> bool:
        """Check if the need is in a given document."""
        return self._source.dict_repr.get("docname") == docname


#: The fields of a source class holding a line number, and nothing else.
_SOURCE_LINE_FIELDS: Final = frozenset(
    {"lineno", "_lineno", "lineno_content", "parser_lineno"}
)


def _without_lines(source: NeedItemSourceProtocol) -> object:
    """A need's source with its line numbers left out, to compare where it is from.

    The line fields of the source class, and the start and end line of each hop's
    file (its hops record the lines too); ``dict_repr`` is computed from the rest.
    """
    # sphinx-needs' own source gives the key itself, beside the fields it knows
    # (``NeedItemSource._without_lines``, and ``NeedSourceHop._without_lines`` for its
    # hops). A third party's source obeys only ``NeedItemSourceProtocol``: a dataclass is
    # compared by its fields but the line fields (a field added to it fails safe: it is
    # compared, so a moved need counts as changed and is re-written), anything else as it
    # is.
    if isinstance(source, NeedItemSource):
        return source._without_lines()
    if not is_dataclass(source) or isinstance(source, type):
        return source
    kept: list[tuple[str, object]] = []
    for item in fields(source):
        if item.name in _SOURCE_LINE_FIELDS or item.name == "dict_repr":
            continue
        value = getattr(source, item.name)
        if item.name == "hops":
            value = tuple(_hop_without_lines(hop) for hop in value)
        kept.append((item.name, value))
    return type(source), tuple(kept)


def _hop_without_lines(hop: NeedSourceHop) -> NeedSourceHop:
    """A hop with its file's start and end line left out."""
    return hop._without_lines()


class NeedPartItem:
    """A class representing a part of a need, which is a sub-need, merged with the parent need.

    Any data coming from the part will override the data from the parent need.

    Note this is a read-only view into a need part.
    It does not allow modification of the underlying data.
    """

    __slots__ = ("_need", "_overrides", "_part")

    def __init__(self, need: NeedItem, part_id: str) -> None:
        """Initialize the NeedPartItem instance."""
        if not isinstance(need, NeedItem):
            raise TypeError("NeedPartItem requires a NeedItem instance.")
        if (part := need.get_part(part_id)) is None:
            raise KeyError(f"Part ID {part_id!r} does not exist in NeedItem parts.")
        self._need = need.copy()
        self._part = part

        self._overrides: dict[str, Any] = {
            "id": part.id,
            "id_complete": f"{need.id}.{part.id}",
            "id_parent": need.id,
            "is_need": False,
            "is_part": True,
            "parent_need": None,
            "parts": {},  # parts cannot have parts
            "content": part.content,
            # a part has no title of its own: its text is its title, as a needtable
            # row, `:show_parts:` and `:need:` show it
            "title": part.content,
            # parts cannot link to anything
            **{name: [] for name in need.iter_links_keys()},
            # backlinks should be what links to the part and not what links to the parent need
            **{
                f"{name}_back": []
                if part.backlinks is None or not (blinks := part.backlinks.get(name))
                else [li.to_filter_string() for li in blinks]
                for name in need.iter_links_keys()
            },
        }

    @property
    def part_id(self) -> str:
        """Return the part ID."""
        return self._part.id

    @property
    def id_ns(self) -> str:
        """The namespace of the part's need, as text (:attr:`NeedItem.id_ns`).
        **Experimental.**"""
        return self._need.id_ns

    @property
    def id_ns_segments(self) -> tuple[str, ...]:
        """The namespace of the part's need, as its segments
        (:attr:`NeedItem.id_ns_segments`). **Experimental.**"""
        return self._need.id_ns_segments

    @property
    def id_local(self) -> str:
        """The local id of the part's need (:attr:`NeedItem.id_local`); the part's own
        id is ``id``. **Experimental.**"""
        return self._need.id_local

    def __repr__(self) -> str:
        """Return a string representation of the NeedPartItem."""
        return f"NeedPartItem(part={self.part_id!r}, need={self._need!r})"

    def __str__(self) -> str:
        """Return a string representation of the NeedPartItem."""
        return f"NeedPartItem(part={self.part_id!s}, need={self._need!s})"

    def copy(self) -> NeedPartItem:
        """Return a copy of the NeedPartItem."""
        return NeedPartItem(self._need, self.part_id)

    def copy_for_needtable(self) -> NeedPartItem:
        """Return a copy of the NeedPartItem with specific fields for needtable."""
        # TODO this is a hack for current logic in the needtable processing
        # but we don't want to start exposing mutability on the part just for this
        new_part = self.copy()
        new_part._overrides["id"] = new_part["id_complete"]
        return new_part

    def __eq__(self, other: object) -> bool:
        """Check if two NeedItems are equal."""
        if not isinstance(other, NeedPartItem):
            return False
        return self._need == other._need and self.part_id == other.part_id

    def __ne__(self, other: object) -> bool:
        """Check if two NeedItems are not equal."""
        return not self.__eq__(other)

    def __contains__(self, key: str) -> bool:
        """Check if the need item contains a key."""
        return key in self._need or key in self._overrides

    def __iter__(self) -> Iterator[str]:
        """Return an iterator over the keys of the need item."""
        yield from set(chain(self._need, self._overrides))

    @overload
    def __getitem__(
        self,
        key: Literal[
            "collapse",
            "hide",
            "is_import",
            "is_external",
            "is_modified",
            "is_need",
            "is_part",
            "jinja_content",
            "has_dead_links",
            "has_forbidden_dead_links",
            "constraints_passed",
        ],
    ) -> bool: ...

    @overload
    def __getitem__(
        self,
        key: Literal[
            "id",
            "id_parent",
            "id_complete",
            "type",
            "type_name",
            "type_prefix",
            "type_color",
            "type_style",
            "content",
            "doctype",
            "external_css",
        ],
    ) -> str: ...

    @overload
    def __getitem__(
        self,
        key: Literal[
            "status",
            "docname",
            "external_url",
            "layout",
            "style",
            "template",
            "post_template",
            "pre_template",
            "constraints_error",
            "parent_need",
            "pre_content",
            "post_content",
            "section_name",
        ],
    ) -> str | None: ...

    @overload
    def __getitem__(self, key: Literal["modifications"]) -> int: ...

    @overload
    def __getitem__(self, key: Literal["lineno", "lineno_content"]) -> int | None: ...

    @overload
    def __getitem__(self, key: Literal["tags", "constraints"]) -> Sequence[str]: ...

    @overload
    def __getitem__(self, key: Literal["parts"]) -> Mapping[str, NeedsPartType]: ...

    @overload
    def __getitem__(self, key: Literal["arch"]) -> Mapping[str, str]: ...

    @overload
    def __getitem__(
        self, key: Literal["constraints_results"]
    ) -> Mapping[str, Mapping[str, bool]]: ...

    @overload
    def __getitem__(self, key: str) -> Any: ...

    def __getitem__(self, key: str) -> Any:
        """Get an item by key."""
        if key in self._overrides:
            return self._overrides[key]
        elif key in self._need:
            return self._need[key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        """Get an item by key with a default value."""
        if key in self:
            return self[key]
        return default

    def keys(self) -> Iterable[str]:
        """Return the keys of the need item."""
        yield from self

    def values(self) -> Iterable[Any]:
        """Return the values of the need item."""
        for key in self:
            if key in self._overrides:
                yield self._overrides[key]
            else:
                yield self._need[key]

    def items(self) -> Iterable[tuple[str, Any]]:
        """Return the items of the need item."""
        for key in self:
            if key in self._overrides:
                yield (key, self._overrides[key])
            else:
                yield (key, self._need[key])

    def filter_context(self) -> dict[str, Any]:
        """Build a flat dict of all need part fields, suitable for use as an eval/template context.

        This is more efficient than ``{**need_part}`` because it avoids
        per-key lookup overhead.
        """
        ctx = self._need.filter_context()
        ctx.update(self._overrides)
        return ctx

    def get_extra(self, key: str) -> str:
        """Get an extra by key.

        :raises KeyError: If the key is not an extra.
        """
        if key not in self._need._extras:
            raise KeyError(key)
        return self[key]

    def iter_extra_keys(self) -> Iterable[str]:
        """Yield all extra keys."""
        yield from self._need._extras.keys()

    def iter_extra_items(self) -> Iterable[tuple[str, str]]:
        """Yield all extras as key-value pairs."""
        for key in self._need._extras:
            yield (key, self[key])

    @overload
    def get_links(
        self, link_type: str, *, as_str: Literal[True] = True
    ) -> list[str]: ...

    @overload
    def get_links(
        self, link_type: str, *, as_str: Literal[False]
    ) -> list[NeedLink]: ...

    def get_links(
        self, link_type: str, *, as_str: bool = True
    ) -> list[str] | list[NeedLink]:
        """Get link references by link_type key.

        :raises KeyError: If the link_type is not a link type.
        """
        if link_type not in self._need._links:
            raise KeyError(link_type)
        # parts cannot link to anything, so return empty list
        return []

    def iter_links_keys(self) -> Iterable[str]:
        """Yield all link_type keys."""
        yield from self._need._links.keys()

    @overload
    def iter_links_items(
        self, as_str: Literal[True] = True
    ) -> Iterable[tuple[str, list[str]]]: ...

    @overload
    def iter_links_items(
        self, as_str: Literal[False] = False
    ) -> Iterable[tuple[str, list[NeedLink]]]: ...

    def iter_links_items(
        self, as_str: bool = True
    ) -> Iterable[tuple[str, list[str]]] | Iterable[tuple[str, list[NeedLink]]]:
        """Yield all links as (link_type, references) pairs."""
        if as_str:
            for key in self._need._links:
                yield (key, self[key])
        else:
            # parts cannot link to anything, so return empty lists
            yield from ((key, []) for key in self._need._links)

    @overload
    def get_backlinks(
        self, link_type: str, *, as_str: Literal[True] = True
    ) -> list[str]: ...

    @overload
    def get_backlinks(
        self, link_type: str, *, as_str: Literal[False]
    ) -> list[NeedLink]: ...

    def get_backlinks(
        self, link_type: str, *, as_str: bool = True
    ) -> list[str] | list[NeedLink]:
        """Get backlink references by link_type key.

        :raises KeyError: If the link_type is not a backlink type.
        """
        if link_type not in self._need._backlinks:
            raise KeyError(link_type)
        if as_str:
            return self[f"{link_type}_back"]
        part = self._need.get_part(self.part_id)
        assert part is not None
        return part.backlinks.get(link_type, [])

    @overload
    def iter_backlinks_items(
        self, as_str: Literal[True] = True
    ) -> Iterable[tuple[str, list[str]]]: ...

    @overload
    def iter_backlinks_items(
        self, as_str: Literal[False] = False
    ) -> Iterable[tuple[str, list[NeedLink]]]: ...

    def iter_backlinks_items(
        self, as_str: bool = True
    ) -> Iterable[tuple[str, list[str]]] | Iterable[tuple[str, list[NeedLink]]]:
        """Yield all backlinks as (link_type, references) pairs."""
        if as_str:
            for key in self._need._backlinks:
                yield (key, self.get_backlinks(key))
        else:
            for key in self._need._backlinks:
                part = self._need.get_part(self.part_id)
                assert part is not None
                yield (
                    key,
                    part.backlinks.get(key, []),
                )

    def is_in_document(self, docname: str) -> bool:
        """Check if the need is in a given document."""
        return self._need.is_in_document(docname)
