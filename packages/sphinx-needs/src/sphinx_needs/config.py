from __future__ import annotations

import copy
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import MISSING, Field, dataclass, field, fields
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Final,
    Literal,
    NoReturn,
    SupportsIndex,
    TypeAlias,
    TypedDict,
    get_args,
)

from sphinx.application import Sphinx
from sphinx.config import Config as _SphinxConfig

from sphinx_needs.data import GraphvizStyleType, NeedsCoreFields
from sphinx_needs.defaults import DEFAULT_DIAGRAM_TEMPLATE
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.schema.config import (
    FieldBooleanSchemaType,
    FieldIntegerSchemaType,
    FieldMultiValueSchemaType,
    FieldNumberSchemaType,
    FieldSchemaTypes,
    FieldStringSchemaType,
    LinkSchemaType,
    SchemasFileRootType,
)

if TYPE_CHECKING:
    from typing import NotRequired, Required

    from sphinx.util.logging import SphinxLoggerAdapter

    from sphinx_needs.functions.functions import DynamicFunction
    from sphinx_needs.need_item import NeedItem
    from sphinx_needs.variant_data import VariantDataProxy


LOGGER = get_logger(__name__)


@dataclass(kw_only=True, slots=True)
class NewFieldParams:
    """Defines a single new field for needs"""

    source: Literal[
        "needs_extra_options",
        "needs_fields",
        "add_extra_option",
        "add_field",
        "service",
        "needs_types",
    ]
    """Where the field was added from (``needs_types``: declared on need types alone,
    by their entries' ``fields``)."""
    description: str
    """A description of the field."""
    nullable: bool | None = None
    """Whether the field allows unset values."""
    schema: (
        FieldStringSchemaType
        | FieldBooleanSchemaType
        | FieldIntegerSchemaType
        | FieldNumberSchemaType
        | FieldMultiValueSchemaType
        | None
    )
    """A JSON schema for the option."""
    parse_variants: bool | None = None
    """Whether variants are parsed in this field."""
    parse_dynamic_functions: bool | None = None
    """Whether dynamic functions are parsed in this field."""
    predicates: list[tuple[str, Any]] | None = None
    """List of (need filter, value) pairs for default predicate values.

    Used if the field has not been specifically set.

    The value from the first matching filter will be used, if any.
    """
    default: Any | None = None
    """Default value for the field.
    
    Used if the field has not been specifically set, and no predicate matches.
    """
    derive: Any | None = None
    """The ``derive`` rule computing the field, as configured (a dict), if any."""
    derive_by_type: Any | None = None
    """The rules per need type computing the field, as configured (a dict of need
    type to rule), if any: each overrides ``derive`` on its need type."""
    types: tuple[str, ...] | None = None
    """The need types an extension declares the field on alone (``add_field``'s
    ``types``), or ``None``: the field is declared on every need type."""


class NeedFunctionsType(TypedDict):
    name: str
    function: DynamicFunction
    reads: NotRequired[Any]
    """What the function reads (a ``Declaration`` of ``functions.order``), from
    ``add_dynamic_function``'s ``reads`` or the function's own declaration, as its
    registration checked it."""


@dataclass(frozen=True)
class TypeNarrowing:
    """A ``needs_types`` entry with neither a ``title`` nor a ``prefix`` that names no
    default type: a narrowing of the need type an extension registers under its
    directive, whenever the extension registers it (#2371).

    It is kept from ``config-inited`` (priority 12, where ``needs_types`` is resolved)
    to the building of the schema, where one no extension's type claims is reported.
    """

    named: str
    """The entry as a finding names it (``needs_types['story']``)."""
    entry: dict[str, Any]
    """The entry, of its shape: its ``directive``, and the keys it gives."""


@dataclass(slots=True)
class _BuildData:
    """What sphinx-needs derives from the configuration at the start of a build, for
    every filter of it to read: never a configuration value, and never pickled.

    Read through :class:`NeedsSphinxConfig` (``variant_data_proxy``, ``is_a_types``),
    which cannot write it; written by the build alone.
    """

    variant_data_proxy: VariantDataProxy | None = None
    """The ``var`` proxy over the variant data, or None when there is none: derived at
    ``config-inited`` and again at ``env-before-read-docs`` (``prepare_env``)."""
    is_a_types: Mapping[str, frozenset[str]] | None = None
    """Each need type with itself and every type inheriting from it, as ``c.is_a``
    reads them: set by ``create_schema``, None until a build has."""
    is_a_reported: set[tuple[str, object, str]] = field(default_factory=set)
    """The filters whose ``c.is_a`` literal naming no need type is reported, each as its
    string, where it is written (None where no caller says) and the origin its caller
    appends to its warnings (``(from warning filter 'x')``): once per build, emptied
    where the types are set."""
    namespaced_ids_off_reported: set[tuple[str, object, str]] = field(
        default_factory=set
    )
    """The filters reported for reading a namespace value while ``needs_namespaced_ids``
    is off, keyed as :attr:`is_a_reported` is: once per build, emptied with it."""
    views_include_parts_reported: set[tuple[str, object]] = field(default_factory=set)
    """The places reported while ``needs_views_include_parts`` is unset (a result
    holding a need part, a needflow that will draw links to parts to the parts' needs),
    each as what it is (the view, or the chart line or ``:need_count:`` with its filter)
    and where it is written: once per build, emptied with :attr:`is_a_reported`. Goes
    at 10.0, with the report."""


class _Config:
    """Stores sphinx-needs configuration values that can be set both via the sphinx configuration,
    and also via the API functions.
    """

    def __init__(self) -> None:
        self._fields: dict[str, NewFieldParams] = {}
        self._functions: dict[str, NeedFunctionsType] = {}
        self._warnings: dict[
            str, str | Callable[[NeedItem, SphinxLoggerAdapter], bool]
        ] = {}
        self._types: dict[str, NeedType] = {}
        self._layouts: dict[str, dict[str, Any]] = {}
        self._builtin_types: dict[str, NeedType] = {}
        self._builtin_layouts: dict[str, dict[str, Any]] = {}
        self._builtin_services: list[str] = []
        self._type_narrowings: dict[str, TypeNarrowing] = {}
        self._type_entries: frozenset[str] | None = None
        self._build = _BuildData()

    def clear(self) -> None:
        self._fields = {}
        self._functions = {}
        self._warnings = {}
        self._types = {}
        self._layouts = {}
        self._builtin_types = {}
        self._builtin_layouts = {}
        self._builtin_services = []
        self._type_narrowings = {}
        self._type_entries = None
        self._build = _BuildData()

    @property
    def build(self) -> _BuildData:
        """What the build derives from the configuration for its filters to read, kept
        here rather than on Sphinx's ``Config``, which holds the declared options alone."""
        return self._build

    @property
    def fields(self) -> Mapping[str, NewFieldParams]:
        """Custom need fields.

        These fields can be added via sphinx configuration,
        and also via the `add_field` API function.

        They are added to the each needs data item,
        and as directive options on `NeedDirective` and `NeedserviceDirective`.
        """
        return self._fields

    def add_field(
        self,
        name: str,
        description: str,
        source: Literal[
            "needs_extra_options",
            "needs_fields",
            "add_extra_option",
            "add_field",
            "service",
        ],
        *,
        schema: FieldStringSchemaType
        | FieldBooleanSchemaType
        | FieldIntegerSchemaType
        | FieldNumberSchemaType
        | FieldMultiValueSchemaType
        | None = None,
        nullable: bool | None = None,
        default: Any | None = None,
        predicates: list[tuple[str, Any]] | None = None,
        parse_variants: bool | None = None,
        parse_dynamic_functions: bool | None = None,
        derive: Any | None = None,
        derive_by_type: Any | None = None,
        types: tuple[str, ...] | None = None,
        override: bool = False,
    ) -> None:
        """Adds a need field to the configuration."""
        if name in NeedsCoreFields:
            from sphinx_needs.exceptions import (
                NeedsApiConfigWarning,  # avoid circular import
            )

            raise NeedsApiConfigWarning(
                f"Cannot add need field with name {name!r}"
                + (f" ({description!r})" if description else "")
                + ", as it is already used as a core field name."
            )
        if (existing := self._fields.get(name)) is not None:
            message = f"Duplicate need field {name!r}, registered via {existing.source}({existing.description!r}) and {source}({description!r})."
            if override:
                log_warning(LOGGER, message, "config", None)
            else:
                from sphinx_needs.exceptions import (
                    NeedsApiConfigWarning,  # avoid circular import
                )

                raise NeedsApiConfigWarning(message)
        self._fields[name] = NewFieldParams(
            source=source,
            description=description,
            schema=schema,
            nullable=nullable,
            default=default,
            predicates=predicates,
            parse_variants=parse_variants,
            parse_dynamic_functions=parse_dynamic_functions,
            derive=derive,
            derive_by_type=derive_by_type,
            types=types,
        )

    @property
    def functions(self) -> Mapping[str, NeedFunctionsType]:
        """Dynamic functions that are added by the user."""
        return self._functions

    def add_function(
        self,
        function: DynamicFunction,
        name: str | None = None,
        *,
        reads: Any = None,
    ) -> None:
        """Adds a dynamic function to the configuration.

        :param reads: What the function reads (a ``Reads``), over the declaration it
            carries itself (:func:`~sphinx_needs.api.configuration.reads`).
            A declaration naming what is not a parameter of the function is one
            ``needs.config`` warning, and the function is registered as one that
            declares nothing.

        :raises NeedsApiConfigException: If ``name`` is not given and the function has
            no ``__name__`` to register it by, such as a ``functools.partial``.
        """
        if name is None:
            name = getattr(function, "__name__", None)
            if not isinstance(name, str):
                from sphinx_needs.exceptions import (
                    NeedsApiConfigException,  # avoid circular import
                )

                raise NeedsApiConfigException(
                    f"Dynamic function {function!r} has no __name__; "
                    "pass the name to call it by with name=..."
                )
        func_name = name
        if func_name in self._functions:
            log_warning(
                LOGGER,
                f"Dynamic function {func_name} already registered.",
                "config",
                None,
            )
        self._functions[func_name] = {"name": func_name, "function": function}
        # it imports this module
        from sphinx_needs.functions.functions import declaration_of

        declaration = declaration_of(function, reads)
        if isinstance(declaration, str):
            log_warning(
                LOGGER,
                f"Dynamic function {func_name!r} declares what it reads, but "
                f"{declaration}; it is computed after the built-in functions, as a "
                "function that declares nothing",
                "config",
                None,
            )
        elif declaration is not None:
            self._functions[func_name]["reads"] = declaration

    @property
    def warnings(
        self,
    ) -> Mapping[str, str | Callable[[NeedItem, SphinxLoggerAdapter], bool]]:
        """Warning handlers that are added by the user,
        then called at the end of the build.
        """
        return self._warnings

    def add_warning(
        self,
        name: str,
        filter: str | Callable[[NeedItem, SphinxLoggerAdapter], bool],
    ) -> None:
        """Adds a warning handler to the configuration."""
        self._warnings[name] = filter

    @property
    def types(self) -> Mapping[str, NeedType]:
        """Need types added from code, by directive name, in the order they were added.

        These are added with the ``add_need_type`` API function, by other extensions,
        never written into the ``needs_types`` configuration value:
        ``NeedsSphinxConfig.types`` reads them after the configured types.
        """
        return self._types

    def add_need_type(self, need_type: NeedType) -> None:
        """Adds a need type to the registry.

        The registry keeps a deep copy, as :meth:`add_layout` and the two
        ``add_builtin_*`` methods do: the views hand out the registry's own entries, so
        a change through one never reaches the caller's value -- nor the GitHub
        services' module constants, which survive :meth:`clear` -- and a later change
        to that value never reaches the registry. A layout nests dicts and lists, which
        a shallow copy would leave shared.

        :raises NeedsApiConfigException: If a need type of its directive is already
            registered.
        """
        directive = need_type["directive"]
        if directive in self._types:
            from sphinx_needs.exceptions import (
                NeedsApiConfigException,  # avoid circular import
            )

            raise NeedsApiConfigException(f"{directive} already exists as need type")
        self._types[directive] = copy.deepcopy(need_type)

    @property
    def layouts(self) -> Mapping[str, dict[str, Any]]:
        """Need layouts added from code, by name, in the order they were added.

        These are never written into the ``needs_layouts`` configuration value:
        ``NeedsSphinxConfig.layouts`` reads them after the configured layouts.
        """
        return self._layouts

    def add_layout(self, name: str, layout: dict[str, Any]) -> None:
        """Adds a need layout to the registry.

        :raises NeedsApiConfigException: If a layout of the name is already registered.
        """
        if name in self._layouts:
            from sphinx_needs.exceptions import (
                NeedsApiConfigException,  # avoid circular import
            )

            raise NeedsApiConfigException(f"{name} already exists as need layout")
        self._layouts[name] = copy.deepcopy(layout)

    @property
    def builtin_services(self) -> Sequence[str]:
        """The built-in GitHub services ``needs_services`` configures, by name, in the
        order sphinx-needs registers them.

        Decided once, at ``config-inited`` priority 12, together with their need types
        and layout, and read when the services are registered, so the services and
        their types cannot disagree.
        """
        return tuple(self._builtin_services)

    def add_builtin_service(self, name: str) -> None:
        """Records a built-in GitHub service as configured (see
        :attr:`builtin_services`)."""
        if name not in self._builtin_services:
            self._builtin_services.append(name)

    @property
    def builtin_types(self) -> Mapping[str, NeedType]:
        """The need types sphinx-needs itself provides (the configured GitHub
        services'), by directive (:meth:`add_builtin_need_type`)."""
        return self._builtin_types

    def add_builtin_need_type(self, need_type: NeedType) -> None:
        """Adds a need type sphinx-needs itself provides (the configured GitHub
        services' ones).

        Built-in types are the lowest tier: read after the configured and the added
        types, each only where no type of its directive is configured or added, and
        never counted when ``add_need_type`` checks a directive is free.
        """
        self._builtin_types[need_type["directive"]] = copy.deepcopy(need_type)

    def add_builtin_layout(self, name: str, layout: dict[str, Any]) -> None:
        """Adds a need layout sphinx-needs itself provides (the configured GitHub
        services' one), the lowest tier, as :meth:`add_builtin_need_type`."""
        self._builtin_layouts[name] = copy.deepcopy(layout)

    @property
    def type_narrowings(self) -> Mapping[str, TypeNarrowing]:
        """The bare ``needs_types`` entries naming no default type, by directive: each
        narrows the need type an extension adds under its directive, once one does
        (:meth:`merged_types`)."""
        return self._type_narrowings

    @property
    def type_entries(self) -> frozenset[str] | None:
        """The directives the project's own ``needs_types`` entries name, bare ones
        included; ``None`` until ``needs_types`` is resolved. A default type no entry
        names is not one: an extension adding its directive is refused."""
        return self._type_entries

    def set_type_entries(
        self, named: frozenset[str], narrowings: Mapping[str, TypeNarrowing]
    ) -> None:
        """Record what the resolved ``needs_types`` names, and its pending narrowings
        (:attr:`type_entries`, :attr:`type_narrowings`)."""
        self._type_entries = named
        self._type_narrowings = dict(narrowings)

    def merged_types(self, configured: list[NeedType]) -> list[NeedType]:
        """The configured need types, then the added ones, then the built-in ones,
        each tier without the directives an earlier one has.

        A configured entry naming a type added from code narrows it: the keys the entry
        gives win, and the ``color`` and ``style`` it leaves out are the added type's.
        So does a pending narrowing (:attr:`type_narrowings`), at the added type's
        position. The built-in types (the GitHub services') are not narrowed: a
        configured type replaces one of its directive.
        """
        merged: list[NeedType] = []
        seen: set[str] = set()
        for need_type in configured:
            directive = need_type["directive"]
            seen.add(directive)
            added = self._types.get(directive)
            merged.append(need_type if added is None else {**added, **need_type})
        for directive, need_type in self._types.items():
            if directive in seen:
                continue
            seen.add(directive)
            narrowing = self._type_narrowings.get(directive)
            merged.append(
                need_type if narrowing is None else {**need_type, **narrowing.entry}
            )
        for directive, need_type in self._builtin_types.items():
            if directive not in seen:
                seen.add(directive)
                merged.append(need_type)
        return merged

    def merged_layouts(
        self, configured: Mapping[str, dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """The configured need layouts, then the added ones, then the built-in ones,
        each tier without the names an earlier one has."""
        merged = dict(configured)
        for tier in (self._layouts, self._builtin_layouts):
            for name, layout in tier.items():
                merged.setdefault(name, layout)
        return merged


_NEEDS_CONFIG = _Config()


def type_field_names(config: _SphinxConfig) -> set[str]:
    """The names the ``fields`` of the ``needs_types`` entries declare, the pending
    narrowings of the types extensions add included (:attr:`_Config.type_narrowings`).

    The configuration readers that run before the fields schema is built read them
    beside the registered fields: a name only a need type declares is the name of a
    field (declared on need types alone) once the schema is built. The value is read
    as the configuration holds it, which is the list once ``config-inited`` has
    resolved it; a configuration without ``needs_types`` declares none.
    """
    # the configured types and the pending narrowings of the types extensions add,
    # not NeedsSphinxConfig.types: a type added from code (add_need_type, the GitHub
    # services) declares no fields itself, as it takes none; an entry narrowing it
    # does, whether or not the extension has added the type yet
    need_types = getattr(config, "needs_types", [])
    if not isinstance(need_types, list):
        return set()
    narrowings = [
        narrowing.entry for narrowing in _NEEDS_CONFIG.type_narrowings.values()
    ]
    return {
        name
        for entry in [*need_types, *narrowings]
        if isinstance(entry, Mapping)
        and isinstance(table := entry.get("fields"), Mapping)
        for name in table
        if isinstance(name, str)
    }


class ConstraintFailedType(TypedDict):
    """Defines what to do if a constraint is not fulfilled"""

    on_fail: list[Literal["warn", "break"]]
    """warn: log a warning, break: raise a ``NeedsConstraintFailed`` exception"""
    style: list[str]
    """How to style the rendered need."""
    force_style: bool
    """If True, append styles to existing styles, else replace existing styles."""


class ExternalSource(TypedDict, total=False):
    """Defines an external source to import needs from.

    External source will be a JSON with the key path::

        versions -> <local project version> -> needs -> <list of needs>

    """

    # either
    json_path: str
    """A local path to a JSON file"""
    # or
    json_url: str
    """A remote URL to a JSON object"""

    version: str
    """Override `current_version` from loaded JSON (optional)"""

    base_url: str
    """Used to create the `external_url` field for each need item (required, may be ``""``);
    not put in front of a `target_url` that renders an absolute URL"""

    target_url: str
    """Used to create the `external_url` field for each need item (optional):
    appended to `base_url`, unless it renders an absolute URL (`scheme://…` or `//…`),
    which is used as it is"""

    id_prefix: str
    """Prefix all IDs from the external source with this string, as written (optional)"""

    namespace: str
    """Put the needs of the external source into this namespace (optional; not with
    `id_prefix`): ``SUP`` gives the source's ``REQ_1`` the id ``SUP::REQ_1``, as an
    `id_prefix` of ``SUP::`` does, with the namespace checked"""

    css_class: str
    """Added as the `external_css` field for each need item (optional)"""

    allow_type_coercion: bool
    """If true, values will be coerced to the expected type where possible (optional, default: True)."""


GlobalOptionsType = dict[str, Any]
"""Default values given to specified fields of needs

Values can be:

- a tuple: ``(value, filter_string)``, where the default is only applied if the filter_string is fulfilled
- a tuple: ``(value, filter_string, alternative default)``, 
    where the default is applied if the filter_string is fulfilled, 
    otherwise the alternative default is used
- a list of the tuples above
- otherwise, always set as the given value
"""


LinkPointsTo: TypeAlias = Literal["upstream", "downstream", "peer"]
"""Where the linked need stands against the need a link is written on, as a link
type's ``points_to`` names it: it comes first (``"upstream"``), it comes after
(``"downstream"``), or neither comes first (``"peer"``)."""

#: The values of a link type's ``points_to``: the names of :data:`LinkPointsTo`, the
#: one place they are written.
LINK_POINTS_TO_VALUES: Final[tuple[LinkPointsTo, ...]] = get_args(LinkPointsTo)


class NeedLinksConfig(TypedDict, total=False):
    """Defines a link type for needs (used in needs_links dict)"""

    description: NotRequired[str]
    """A description of the link type."""
    incoming: str
    """The incoming link title. Default: '<name> incoming'"""
    outgoing: str
    """The outgoing link title. Default: '<name>'"""
    copy: bool
    """Copy to common links data. Default: False

    Deprecated, to be removed in 10.0: declare a link type deriving the ``union`` of
    ``links`` and this link type instead, and read it where the copies were read.
    """
    color: str
    """The colour a needflow draws the link type's edges to needs in: ``#`` and three or
    six hex digits. Unset by default: the engine's own colour."""
    style: str
    """Used for needflow, as PlantUML syntax; read as ``line`` and ``color`` where they
    are not set. Default: empty"""
    style_part: str
    """Used for needflow. Default: '[dotted]'"""
    style_start: str
    """Used for needflow. Default: '-'"""
    style_end: str
    """Used for needflow. Default: '->'"""
    line: str
    """The line a needflow draws the link type's edges to needs with: ``solid``,
    ``dashed``, ``dotted`` or ``thick``. Unset by default: what ``style``, ``style_start``
    and ``style_end`` say, else the engine's own line."""
    arrow: str
    """The heads a needflow draws on the link type's edges, to needs and to need parts:
    ``normal``, ``none``, ``both``, ``circle`` or ``diamond``. Unset by default: what
    ``style_start`` and ``style_end`` say."""
    allow_dead_links: bool
    """If True, add a 'forbidden' class to dead links"""
    summary: NotRequired[bool]
    """Whether the link type is a summary: its links are shortcuts across the trace
    rather than steps in it, such as a test result linked to the requirements it covers.

    It works as any link type where it is named (a filter, a needtable column, a rule's
    ``over``, a needflow's ``link_types``, a schema rule) and in a need's links and back
    links, and is left out of every view that takes all link types (a needflow without
    ``link_types``). A link type a ``copy`` or ``collect`` rule computes is one. Default:
    False. On a link type declared on need types alone, the first root declaration's
    ``summary`` sets it (the others may repeat it).
    """
    points_to: NotRequired[LinkPointsTo]
    """Where the linked need stands against the need the link is written on.
    ``"upstream"``: the linked need comes first, and the need the link is written on
    is derived from it, refines it, verifies it or depends on it (a specification's
    ``satisfies`` a requirement, a task's ``depends_on`` another task);
    ``"downstream"``: the linked need comes after, derived from the need the link is
    written on or depending on it (a requirement's ``satisfied_by`` a component);
    ``"peer"``: neither comes first (a specification's ``related`` another).
    Default: ``"upstream"``.

    sphinx-needs checks it and keeps it (:attr:`.LinkSchema.points_to`), and does not
    act on it; impact analysis reads it. A value that is none of the names is a
    ``needs.config`` finding, and ignored. It is the link type's own value: a need
    type's entry of the link type may give its own, for the links written on its
    needs and on those of the types inheriting from it that give none
    (:meth:`.FieldsSchema.points_to` answers for a need type). On a summary link type
    (``summary = true``, or one a ``copy`` or ``collect`` computes) or a ``union`` it is
    kept and means nothing: impact analysis does not follow such a link type, and
    follows the link types a computed one is computed from.
    """
    target_types: NotRequired[list[str]]
    """
    The need types the links may point to, by directive name: a link to a need of
    another type, other than a type inheriting from a listed one, is reported where
    the links are resolved (``needs.link_target_type``). Unset: any type.
    """
    schema: NotRequired[LinkSchemaType]
    """
    A JSON schema for the link option.
    
    If given, the schema will apply to all needs that use this link option.
    The schema is applied locally on unresolved links, i.e. on the list of string ids.
    For more granular control and graph traversal, use the `needs_schema_definitions` configuration.
    """
    default: NotRequired[Any]
    """Default value for the link option."""
    predicates: NotRequired[list[tuple[str, Any]]]
    """List of (need filter, value) pairs for predicate default values."""
    parse_variants: NotRequired[bool]
    """Whether variants are parsed in this field."""
    parse_dynamic_functions: NotRequired[bool]
    """Whether dynamic functions are parsed in this field."""
    parse_conditions: NotRequired[bool]
    """Whether conditions (bracket syntax) are parsed in this field."""
    derive: NotRequired[dict[str, Any]]
    """
    A rule computing the links of every need: a table naming a ``kind``
    (``links``, ``content_links`` or ``union``) and its roles; ``links`` takes a
    ``where`` filter, a ``join`` (the needs whose field equals one of the need's
    values), or both; ``union`` takes the link types whose links it holds, in
    ``fields``.

    A derived link type cannot be set in a need or by a ``needextend``,
    and takes no ``default`` or ``predicates``.
    """
    derive_by_type: NotRequired[dict[str, Any]]
    """
    Rules per need type: a table of need type (the directive name) to a rule,
    each as ``derive`` takes one, computing the links of the needs of that type
    and overriding ``derive`` there.

    A need of a type without a rule holds the ``default`` (a literal; only when
    ``derive`` is not given), else no links. The link type is derived on every
    need type: it cannot be set in a need or by a ``needextend``.
    """


class LinkOptionsType(NeedLinksConfig):
    """Options for links between needs (deprecated, use NeedLinksConfig instead)"""

    option: Required[str]
    """The name of the link"""


class NeedType(TypedDict):
    """Defines a need type"""

    directive: str
    """The directive name."""
    directive_name: NotRequired[str]
    """Whether the bare directive name is the need's: ``"claim"``, ``"yield"`` or
    ``"qualified"``, over ``needs_directive_name``. ``need:<directive>`` always is."""
    title: str
    """A human readable title."""
    prefix: str
    """The prefix to use for the need ID."""
    color: NotRequired[str]
    """The default color to use in diagrams.
    If unset or empty, no color is applied and the diagram engine's default is used."""
    style: NotRequired[str]
    """The default node style to use in diagrams (default: "node")."""
    inherits: NotRequired[str]
    """The need type whose declarations of fields and link types this type starts from."""
    id_regex: NotRequired[str]
    """A regular expression the id of a need of this type matches (``re.match``), as it
    matches ``needs_id_regex``, and the ``id_regex`` of every type it inherits from."""
    fields: NotRequired[dict[str, NeedTypeFieldDeclaration]]
    """The fields this type declares anew: field name to its declaration. A name
    nothing else declares is a field of the types that declare it alone."""
    links: NotRequired[dict[str, NeedTypeLinkDeclaration]]
    """The link types this type declares anew: link type name to its declaration. A
    name nothing else declares is a link type of the types that declare it alone."""
    back_links: NotRequired[dict[str, NeedTypeBackLinksDeclaration]]
    """How many links of a link type point to a need of this type: link type name to
    the count of its back links (``<l>_back``)."""


#: The default need types: the value of ``needs_types`` when it is not configured.
#:
#: A configured ``needs_types`` none of whose entries gives a ``title`` or a ``prefix``
#: keeps them all; an entry naming one of them with neither key narrows it, taking
#: the ``title``, ``prefix``, ``color`` and ``style`` it leaves out
#: (:func:`sphinx_needs.needs.normalise_need_types`).
DEFAULT_NEED_TYPES: Final[tuple[NeedType, ...]] = (
    {
        "directive": "req",
        "title": "Requirement",
        "prefix": "R_",
        "color": "#BFD8D2",
        "style": "node",
    },
    {
        "directive": "spec",
        "title": "Specification",
        "prefix": "S_",
        "color": "#FEDCD2",
        "style": "node",
    },
    {
        "directive": "impl",
        "title": "Implementation",
        "prefix": "I_",
        "color": "#DF744A",
        "style": "node",
    },
    {
        "directive": "test",
        "title": "Test Case",
        "prefix": "T_",
        "color": "#DCB239",
        "style": "node",
    },
    # Kept for backwards compatibility
    {
        "directive": "need",
        "title": "Need",
        "prefix": "N_",
        "color": "#9856a5",
        "style": "node",
    },
)


class NeedTypeFieldDeclaration(TypedDict, total=False):
    """A need type's declaration of a field: a narrowing of the field's declaration."""

    description: str
    schema: dict[str, Any]
    nullable: bool
    default: Any
    predicates: list[tuple[str, Any]]
    derive: dict[str, Any]
    severity: Literal["violation", "warning", "info"]


class NeedTypeTypedCountDeclaration(TypedDict, total=False):
    """A typed count: how many links of a link type have a need of one need type, or
    of a type inheriting from it, at the other end -- the value of a key of the
    ``from`` of a need type's ``back_links`` entry (the links pointing to a need of the
    type, by their source's type) or of the ``to`` of its ``links`` entry (the links a
    need of the type holds, by their target's type). Narrowed per key by the types
    inheriting from the type.

    .. versionadded:: 9.5.0
    """

    description: str
    schema: dict[str, int]
    """``minItems`` and ``maxItems`` alone."""
    severity: Literal["violation", "warning", "info"]


class NeedTypeLinkDeclaration(TypedDict, total=False):
    """A need type's declaration of a link type: a narrowing of its declaration.

    The display, ``copy``, ``allow_dead_links`` and ``summary`` keys are a link type's
    on every need type: a declaration gives them only of a link type declared on need
    types alone, whose first root declaration sets them, as a ``needs_links`` entry
    would. ``points_to`` is no narrowing: a declaration may give any value, for the
    links written on the type's needs (:meth:`.FieldsSchema.points_to`). ``to`` holds
    the typed counts of the links a need of the type holds, by their target's type
    (need type name to its count).
    """

    description: str
    schema: dict[str, Any]
    default: Any
    predicates: list[tuple[str, Any]]
    derive: dict[str, Any]
    target_types: list[str]
    severity: Literal["violation", "warning", "info"]
    incoming: str
    outgoing: str
    copy: bool
    allow_dead_links: bool
    summary: bool
    points_to: LinkPointsTo
    color: str
    style: str
    style_part: str
    style_start: str
    style_end: str
    line: str
    arrow: str
    to: dict[str, NeedTypeTypedCountDeclaration]


#: A need type's declaration of how many links of a link type point to each of its
#: needs: a count of the link type's back links (``description``, ``schema`` of
#: ``minItems`` and ``maxItems`` alone, ``severity``), and the typed counts of those
#: links by their source's type (``from``: need type name to its count), narrowed by
#: the types inheriting from the type. Any other key refuses the declaration. Spelled
#: in the functional form, since ``from`` is a Python keyword.
NeedTypeBackLinksDeclaration = TypedDict(
    "NeedTypeBackLinksDeclaration",
    {
        "description": str,
        "schema": dict[str, int],
        "severity": Literal["violation", "warning", "info"],
        "from": dict[str, NeedTypeTypedCountDeclaration],
    },
    total=False,
)


class NeedFields(TypedDict):
    """Defines a field for needs"""

    description: NotRequired[str]
    """A description of the field."""
    schema: NotRequired[FieldSchemaTypes]
    """
    A JSON schema definition for the field.
    
    If given, the schema will apply to all needs that use this option.
    For more granular control, use the `needs_schema_definitions` configuration.
    """
    nullable: NotRequired[bool]
    """Whether the field allows unset values."""
    default: NotRequired[Any]
    """Default value for the field."""
    predicates: NotRequired[list[tuple[str, Any]]]
    """List of (need filter, value) pairs for predicate default values."""
    parse_variants: NotRequired[bool]
    """Whether variants are parsed in this field."""
    parse_dynamic_functions: NotRequired[bool]
    """Whether dynamic functions are parsed in this field."""
    derive: NotRequired[dict[str, Any]]
    """
    A rule computing the field for every need: a table naming a ``kind``
    (``copy``, ``sum``, ``count``, ``min``, ``max``, ``any``, ``all``, ``collect``,
    ``hash`` or ``fingerprint``) and its roles; ``copy`` reads its own need, the
    need ``from`` names, the needs ``over`` names, or the needs a ``join`` matches.

    A derived field cannot be set in a need or by a ``needextend``,
    and takes no ``default`` or ``predicates``.
    """
    derive_by_type: NotRequired[dict[str, Any]]
    """
    Rules per need type: a table of need type (the directive name) to a rule,
    each as ``derive`` takes one, computing the field on the needs of that type
    and overriding ``derive`` there.

    A need of a type without a rule holds the ``default`` (a literal; only when
    ``derive`` is not given), else ``None`` when the field is nullable, else the
    empty value of its type. The field is derived on every need type: it cannot
    be set in a need or by a ``needextend``, and takes no ``predicates``.
    """


class NeedField(TypedDict):
    """Defines an extra option for needs (an entry of ``needs_extra_options``, deprecated:
    use ``needs_fields`` instead).

    These are the keys such an entry is read for; any other key is reported, and ignored.
    """

    name: str
    """The name of the option."""
    description: NotRequired[str]
    """A description of the field."""
    schema: NotRequired[FieldSchemaTypes]
    """A JSON schema definition for the field, as a ``needs_fields`` entry takes one."""
    derive: NotRequired[dict[str, Any]]
    """A rule computing the field for every need, as a ``needs_fields`` entry takes one."""
    derive_by_type: NotRequired[dict[str, Any]]
    """Rules per need type, as a ``needs_fields`` entry takes them."""


class StringLinkConf(TypedDict):
    """Defines a single string-to-link transformation (used in the needs_string_links dict).

    Every key is required; a configuration missing one of them is reported as a
    ``needs.string_link`` warning and skipped
    (see :func:`~sphinx_needs.string_links.compile_string_links`).
    """

    regex: str | re.Pattern[str]
    """A regular expression, searched (unanchored) in each value.

    Named capture groups are made available to both templates.
    An already-compiled pattern is accepted, and keeps its flags.
    """
    link_url: str
    """The link target, rendered as a template."""
    link_name: str
    """The link text, rendered as a template."""
    options: list[str]
    """The names of the need fields this transformation applies to.

    A tuple, set or frozenset is also accepted, and is normalised to a list.
    """


class NeedStatusesOption(TypedDict):
    name: str
    description: NotRequired[str]


class NeedTagsOption(TypedDict):
    name: str
    description: NotRequired[str]


def _abs_path(value: Any, base: Path) -> Any:
    """Convert a possibly relative path to an absolute path,
    based on the given base path.
    """
    if isinstance(value, str | Path):
        path = Path(value)
        if not path.is_absolute():
            path = base / path
            return str(path.resolve())
    return value


def _abs_path_external_sources(
    value: list[ExternalSource], base: Path
) -> list[ExternalSource]:
    """Convert possibly relative paths in external sources to absolute paths,
    based on the given base path.
    """
    new_sources: list[ExternalSource] = []
    for source in value:
        new_source = source.copy()
        if "json_path" in source:
            new_source["json_path"] = _abs_path(source["json_path"], base)
        new_sources.append(new_source)
    return new_sources


#: Why the need types every reader sees cannot be changed through the read
TYPES_READ_ONLY = (
    "NeedsSphinxConfig.types is read-only: configure need types with needs_types in "
    "the project configuration, or add one from an extension with add_need_type"
)

#: Why the need layouts every reader sees cannot be changed through the read
LAYOUTS_READ_ONLY = (
    "NeedsSphinxConfig.layouts is read-only: configure need layouts with "
    "needs_layouts in the project configuration, or add one from an extension with "
    "add_need_layout"
)


#: Why a value the build derives cannot be changed through the read
BUILD_DATA_READ_ONLY = (
    "NeedsSphinxConfig.{name} is read-only: sphinx-needs derives it from the "
    "configuration at the start of each build"
)


def _read_only(message: str) -> NoReturn:
    from sphinx_needs.exceptions import (
        NeedsApiConfigException,  # avoid circular import
    )

    raise NeedsApiConfigException(message)


class _ReadOnlyNeedTypes(list["NeedType"]):
    """The need types as :attr:`NeedsSphinxConfig.types` reads them: a list every
    change of which raises, as it would reach neither the configuration nor the
    registry. A copy (``copy``, ``deepcopy``, ``pickle``, ``list(...)``) is a plain
    list."""

    def _refuse(self, *_args: object, **_kwargs: object) -> NoReturn:
        _read_only(TYPES_READ_ONLY)

    append = extend = insert = remove = pop = clear = sort = reverse = _refuse
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refuse

    def __copy__(self) -> list[NeedType]:
        return list(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> list[NeedType]:
        return copy.deepcopy(list(self), memo)

    def __reduce_ex__(self, _protocol: SupportsIndex) -> tuple[Any, ...]:
        return (list, (list(self),))


class _ReadOnlyLayouts(dict[str, dict[str, Any]]):
    """The need layouts as :attr:`NeedsSphinxConfig.layouts` reads them: a dict every
    change of which raises, as :class:`_ReadOnlyNeedTypes`. A copy is a plain dict."""

    def _refuse(self, *_args: object, **_kwargs: object) -> NoReturn:
        _read_only(LAYOUTS_READ_ONLY)

    pop = popitem = clear = setdefault = update = _refuse
    __setitem__ = __delitem__ = __ior__ = _refuse

    def __copy__(self) -> dict[str, dict[str, Any]]:
        return dict(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(dict(self), memo)

    def __reduce_ex__(self, _protocol: SupportsIndex) -> tuple[Any, ...]:
        return (dict, (dict(self),))


#: The attributes :class:`NeedsSphinxConfig` answers itself, rather than from a
#: ``needs_*`` configuration value of the same name.
_OWN_ATTRIBUTES = (
    "_config",
    "functions",
    "warnings",
    "types",
    "layouts",
    "variant_data_proxy",
    "is_a_types",
)


class _OverrideAsText:
    """The default a configuration value is registered with when its field's metadata
    says ``"override_as_text": True``: Sphinx calls it for the value of an unset
    option, and gets the field's default back.

    Sphinx's ``Config.convert_overrides`` passes a ``-D`` value through as the text it
    is for a callable default (Sphinx 7.4 to 9), as for a text or ``None`` one; a
    callable is the one kind that does so while the unset value stays what the field
    says, such as the integer ``1``. For an integer default Sphinx tries
    ``int(value)`` and drops anything else with a warning.
    """

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value

    def __call__(self, _config: _SphinxConfig) -> Any:
        return self.value

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.value!r})"


@dataclass
class NeedsSphinxConfig:
    """A wrapper around the Sphinx configuration,
    to access the needs specific configuration values,
    with working type annotations.
    """

    # This is a modification of the normal dataclass pattern,
    # such that we simply redirect all attribute access to the
    # Sphinx config object, but in a manner where type annotations will work
    # for static type analysis.
    # Note also that we treat `functions`, `warnings`, `types` and `layouts` as
    # special-cases, since these configurations can also be added to via the API:
    # each is a property reading sphinx-needs' own registry (`_NEEDS_CONFIG`), and the
    # configuration value itself is the dataclass field of the same name with a
    # leading underscore (`_types` is `needs_types`).
    # `variant_data_proxy` and `is_a_types` are no configuration values at all: the
    # build derives them, and they are read-only properties over the same registry.

    def __init__(self, config: _SphinxConfig) -> None:
        super().__setattr__("_config", config)

    @property
    def variant_data_proxy(self) -> VariantDataProxy | None:
        """The ``var`` proxy filters read over the variant data (``needs_variant_data``,
        merged with its file), or None when there is none. Derived at ``config-inited``,
        and again at the start of each build, so a map written after it was resolved
        still matches what the ``variant`` role reads.

        Read-only: a write raises ``NeedsApiConfigException``.
        """
        return _NEEDS_CONFIG.build.variant_data_proxy

    @variant_data_proxy.setter
    def variant_data_proxy(self, _value: object) -> None:
        _read_only(BUILD_DATA_READ_ONLY.format(name="variant_data_proxy"))

    @property
    def is_a_types(self) -> Mapping[str, frozenset[str]] | None:
        """The need types as ``c.is_a("...")`` reads them: each with itself and every
        type inheriting from it, from the declarations once ``inherits`` is checked.
        Set at the start of every build, where the schema is created, so a filter of the
        build reads the build's own declarations; None until a build has.

        Read-only: a write raises ``NeedsApiConfigException``.
        """
        return _NEEDS_CONFIG.build.is_a_types

    @is_a_types.setter
    def is_a_types(self, _value: object) -> None:
        _read_only(BUILD_DATA_READ_ONLY.format(name="is_a_types"))

    def __getattribute__(self, name: str) -> Any:
        if name.startswith("__") or name in _OWN_ATTRIBUTES:
            return super().__getattribute__(name)
        if name.startswith("_"):
            name = name[1:]
        return getattr(super().__getattribute__("_config"), f"needs_{name}")

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("__") or name in _OWN_ATTRIBUTES:
            return super().__setattr__(name, value)
        if name.startswith("_"):
            name = name[1:]
        return setattr(super().__getattribute__("_config"), f"needs_{name}", value)

    @classmethod
    def add_config_values(cls, app: Sphinx) -> None:
        """Add all config values to the Sphinx application.

        A field whose metadata says ``"override_as_text": True`` is registered with a
        callable default (:class:`_OverrideAsText`) rather than its default itself, so
        that Sphinx passes a ``-D`` value for it through as the text it is rather than
        converting it by the default's type; the value it reads unset is the field's
        default all the same.
        """
        for item in fields(cls):
            if item.default_factory is not MISSING:
                default = item.default_factory()
            elif item.default is not MISSING:
                default = item.default
            else:
                raise Exception(
                    f"Config item {item.name} has no default value or factory."
                )
            if item.metadata.get("override_as_text", False):
                default = _OverrideAsText(default)
            name = item.name
            if name.startswith("_"):
                name = name[1:]
            app.add_config_value(
                f"needs_{name}",
                default,
                item.metadata["rebuild"],
                types=item.metadata["types"],
            )

    @classmethod
    def field_names(cls) -> set[str]:
        """Get all config fields (without ``needs_`` prefix)"""
        names = [field.name for field in fields(cls)]
        return {name[1:] if name.startswith("_") else name for name in names}

    @classmethod
    def _get_field(cls, name: str) -> Field[Any]:
        """Get a config field by its name (without ``needs_`` prefix)."""
        try:
            return next(
                field for field in fields(cls) if field.name in (name, f"_{name}")
            )
        except StopIteration:
            raise ValueError(f"Unknown config field: {name!r}")

    @classmethod
    def convert_field_value(cls, name: str, value: Any, base_path: Path) -> Any:
        """Convert a config field value from toml, if a converter is defined."""
        converter = cls._get_field(name).metadata.get("toml_convert")
        if converter:
            return converter(value, base_path)
        return value

    @classmethod
    def toml_ignored_reason(cls, name: str) -> str | None:
        """Why a config field is ignored in the toml file, or ``None`` if it is read.

        A field that cannot be set from toml says so with ``"toml": False`` in its
        metadata, and gives the reason, for the warning, as ``"toml_reason"`` (a
        generic one is used otherwise).
        """
        metadata = cls._get_field(name).metadata
        if metadata.get("toml", True):
            return None
        return str(metadata.get("toml_reason", "it cannot be set from the toml file"))

    @classmethod
    def get_default(cls, name: str) -> Any:
        """Get the default value for a config item."""
        _field = next(
            field for field in fields(cls) if field.name in (name, f"_{name}")
        )
        if _field.default_factory is not MISSING:
            return _field.default_factory()
        return _field.default

    from_toml: str | None = field(
        default=None, metadata={"rebuild": "env", "types": (str, type(None))}
    )
    """Path to a TOML file to load configuration from."""

    from_toml_table: list[str] = field(
        default_factory=list, metadata={"rebuild": "env", "types": (list,)}
    )
    """Path to the root table in the toml file to load configuration from."""

    schema_validation_enabled: bool = field(
        default=True,
        metadata={"rebuild": "env", "types": (bool,)},
    )
    """Enable schema validation for needs."""
    schema_definitions: SchemasFileRootType = field(
        default_factory=SchemasFileRootType,
        metadata={"rebuild": "env", "types": (dict,)},
    )
    """Schema definitions to write complex validations based on selectors."""

    schema_definitions_from_json: str | None = field(
        default=None,
        metadata={
            "rebuild": "env",
            "types": (str, type(None)),
            "toml_convert": _abs_path,
        },
    )
    """Path to a JSON file to load the schemas from."""

    schema_debug_active: bool = field(
        default=False,
        metadata={"rebuild": "env", "types": (bool,)},
    )
    """Activate the debug mode for schema validation to dump JSON/schema files and messages."""

    schema_debug_path: str = field(
        default="schema_debug",
        metadata={"rebuild": "env", "types": (str,), "toml_convert": _abs_path},
    )
    """
    Path to the directory where the debug files are stored.

    If the path is relative, the caller needs to make sure
    it gets converted to a use case specific absolute path, e.g.
    with confdir for Sphinx.
    """

    schema_debug_ignore: list[str] = field(
        default_factory=lambda: [
            "field_success",
            "link_success",
            "select_success",
            "select_fail",
            "local_success",
            "network_local_success",
        ],
        metadata={
            "rebuild": "env",
            "types": (list,),
        },
    )
    """List of scenarios that are ignored for dumping debug information."""

    _types: list[NeedType] = field(
        default_factory=lambda: [need_type.copy() for need_type in DEFAULT_NEED_TYPES],
        # "html", not "env" as ``_fields`` is: "env" compares this value alone, which
        # holds the configured need types only; those added from code (``add_need_type``,
        # the GitHub services) are kept in sphinx-needs' registry. The complete list,
        # ``NeedsSphinxConfig.types``, is compared by ``reread_on_need_types_change``,
        # which re-reads every document when it changed (#2287)
        metadata={"rebuild": "html", "types": ()},
    )
    """Custom user need types.

    A mapping from directive name to the other keys of a type is accepted too, and
    resolved at ``config-inited`` (priority 12) to this list, in the mapping's order;
    after that the value is always a list. Sphinx's own type check (at ``config-inited``
    priority 800, inferred from the list default) sees the resolved list.
    """

    @property
    def types(self) -> list[NeedType]:
        """The need types: the configured ``needs_types``, then those added with the
        ``add_need_type`` API function by other extensions, then the ``issue``, ``pr``
        and ``commit`` of the GitHub services ``needs_services`` configures (from
        sphinx-needs' own ``config-inited`` handler at priority 12 on, so from a handler
        above 12); a type is read only where no earlier one has its directive.

        A read-only list, made anew on each read: a change through it raises
        ``NeedsApiConfigException``, as does assigning the attribute. A type is
        configured with ``needs_types``, or added with ``add_need_type``. Read it from
        a ``config-inited`` handler at a priority above 12, or later: before that, a
        mapping-shaped ``needs_types`` is not yet resolved to its list, and is
        returned as it is configured.
        """
        # the declared list type holds from config-inited priority 12, where
        # resolve_need_types writes the list; before that, the value is as configured
        configured = self._types
        if not isinstance(configured, list):
            return configured
        return _ReadOnlyNeedTypes(_NEEDS_CONFIG.merged_types(configured))

    @types.setter
    def types(self, _value: object) -> None:
        _read_only(TYPES_READ_ONLY)

    directive_name: str | None = field(
        default=None, metadata={"rebuild": "env", "types": (str, type(None))}
    )
    """Whether a need type's bare directive name is the need's when another directive
    has it too: ``"claim"`` (it is the need's), ``"yield"`` (it is the other one's) or
    ``"qualified"`` (never the need's); ``need:<directive>`` always is. Unset behaves
    as ``"claim"`` and reports the clash. A type's ``directive_name`` wins."""

    include_needs: bool = field(
        default=True, metadata={"rebuild": "html", "types": (bool,)}
    )
    id_length: int = field(default=5, metadata={"rebuild": "html", "types": (int,)})
    """Length of auto-generated IDs (without prefix)"""
    id_from_title: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Base auto-generated IDs on the title."""
    id_required: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Require an ID for each need."""
    id_regex: str = field(
        default="^[A-Z0-9_]{5,}", metadata={"rebuild": "html", "types": ()}
    )
    """Regex to validate need IDs."""
    namespaced_ids: bool = field(
        default=False, metadata={"rebuild": "env", "types": (bool,)}
    )
    """Read a namespace out of every need id that holds ``::``: ``nc::m2::REQ_1`` is
    the local id ``REQ_1`` in the namespace ``nc::m2``. False reads every id as a plain
    id. Off by default in the 9.x series; on by default from 10.0."""
    show_link_type: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Show the link type in the need incoming/outgoing roles."""
    show_link_title: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Show the link title in the need incoming/outgoing roles."""
    show_link_id: bool = field(
        default=True, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Show the link ID in the need incoming/outgoing roles."""
    file: str | None = field(
        default=None,
        metadata={"rebuild": "html", "types": (), "toml_convert": _abs_path},
    )
    """Path to the needs builder input file."""
    table_columns: str = field(
        default="ID;TITLE;STATUS;TYPE;OUTGOING;TAGS",
        metadata={"rebuild": "html", "types": (str,)},
    )
    """Default columns to show in the needtable."""
    table_style: str = field(
        default="DATATABLES", metadata={"rebuild": "html", "types": (str,)}
    )
    """Default style for the needtable."""
    table_page_size: int = field(
        default=10, metadata={"rebuild": "html", "types": (int,)}
    )
    """Default number of rows an interactive needtable shows per page."""
    table_page_sizes: list[int] = field(
        default_factory=lambda: [10, 25, 50, 0],
        metadata={"rebuild": "html", "types": (list,)},
    )
    """Page sizes an interactive needtable offers; ``0`` means all rows."""
    role_need_template: str = field(
        default="{{ title }} ({{ id }})",
        metadata={"rebuild": "html", "types": (str,)},
    )
    """Jinja template for the need role output."""
    role_need_max_title_length: int = field(
        default=30, metadata={"rebuild": "html", "types": (int,)}
    )
    """Maximum length of the title in the need role output."""
    # "env": a changed field re-reads every document, so its default, predicates and
    # derive rule apply to the needs of unchanged documents too
    _fields: dict[str, NeedFields] = field(
        default_factory=dict, metadata={"rebuild": "env", "types": (dict,)}
    )
    _extra_options: list[str | NeedField] = field(
        default_factory=list, metadata={"rebuild": "env", "types": (list,)}
    )
    """List of extra options for needs, that get added as directive options and need fields."""

    title_optional: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, the title of a need directive is optional."""
    max_title_length: int = field(
        default=-1, metadata={"rebuild": "html", "types": (int,)}
    )
    """Maximum length of an auto-generated need title."""
    title_from_content: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Create auto-generated titles from the first sentence of content."""
    diagram_template: str = field(
        default=DEFAULT_DIAGRAM_TEMPLATE,
        metadata={"rebuild": "html", "types": (str,)},
    )
    """Template for node content in needflow diagrams (with plantuml engine)."""
    _functions: list[DynamicFunction] = field(
        default_factory=list,
        metadata={
            "rebuild": "html",
            "types": (list,),
            # a toml file holds data, and a dynamic function is a Python callable
            "toml": False,
            "toml_reason": "dynamic functions are Python callables, registered in "
            "conf.py as needs_functions or through the add_dynamic_function API",
        },
    )
    """List of dynamic functions."""

    @property
    def functions(self) -> Mapping[str, NeedFunctionsType]:
        """Dynamic functions that are added by the user.

        These functions can be added via sphinx configuration,
        but also via the `add_dynamic_function` API function.
        """
        return _NEEDS_CONFIG.functions

    # "env", as for ``_fields``: a default is given to a need as it is created
    _global_options: GlobalOptionsType = field(
        default_factory=dict, metadata={"rebuild": "env", "types": (dict,)}
    )
    """Default values given to specified fields of needs"""

    duration_option: str = field(
        default="duration", metadata={"rebuild": "html", "types": (str,)}
    )
    """Added to options on need directives, and key on need data items, for use by ``needgantt``"""
    completion_option: str = field(
        default="completion", metadata={"rebuild": "html", "types": (str,)}
    )
    """Added to options on need directives, and key on need data items, for use by ``needgantt``"""
    needextend_strict: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Raise exceptions if a needextend filter does not match any needs."""
    statuses: list[NeedStatusesOption] = field(
        default_factory=list, metadata={"rebuild": "html", "types": ()}
    )
    """If given, only the defined statuses are allowed."""
    tags: list[NeedTagsOption] = field(
        default_factory=list, metadata={"rebuild": "html", "types": (list,)}
    )
    """If given, only the defined tags are allowed."""
    css: str = field(
        default="modern.css",
        metadata={"rebuild": "html", "types": (str,), "toml_convert": _abs_path},
    )
    """Path of css file, which shall be used for need style"""
    part_prefix: str = field(
        default="→\xa0", metadata={"rebuild": "html", "types": (str,)}
    )
    """Prefix for need_part output in tables"""
    # "env", as for ``_fields``
    _links: dict[str, NeedLinksConfig] = field(
        default_factory=dict, metadata={"rebuild": "env", "types": (dict,)}
    )
    """Dict of additional link types between needs (name -> config)."""
    _extra_links: list[LinkOptionsType] = field(
        default_factory=list, metadata={"rebuild": "env", "types": ()}
    )
    """DEPRECATED: List of additional link types between needs. Use needs_links instead."""
    report_dead_links: bool = field(
        default=True, metadata={"rebuild": "html", "types": (bool,)}
    )
    """DEPRECATED: Use ``suppress_warnings = ["needs.link_outgoing"]`` instead."""
    filter_data: dict[str, str] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Additional context data for filters.

    .. deprecated:: 8.2.0
        Use :confval:`needs_variant_data` with the ``var.*`` namespace instead.
    """
    variant_data: dict[str, Any] = field(
        default_factory=dict, metadata={"rebuild": "env", "types": (dict,)}
    )
    """Nested variant data accessible as ``var.*`` in filter expressions.

    Supports nested dicts with scalar leaf values (str, bool, int, float)
    and uniform-type arrays of scalars.

    Example::

        needs_variant_data = {
            "cpu": "arm",
            "debug": True,
            "build": {"optimization": 2},
        }

    Then in filters: ``var.cpu == "arm"`` or ``var.build.optimization > 1``.
    """
    variant_data_file: str | None = field(
        default=None,
        metadata={
            "rebuild": "env",
            "types": (str, type(None)),
            "toml_convert": _abs_path,
        },
    )
    """Path to a JSON file containing variant data.

    If both this and :confval:`needs_variant_data` are set, the file is loaded first
    and inline values are deep-merged on top (inline wins).
    """
    allow_unsafe_filters: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Allow filters to change the need data."""
    filter_max_time: int | float | None = field(
        default=None, metadata={"rebuild": "html", "types": (type(None), int, float)}
    )
    """Warn if process_filter runs for longer than this time (in seconds)."""
    derive_max_links_per_need: int = field(
        default=100, metadata={"rebuild": "html", "types": (int,)}
    )
    """Warn of a link type whose computed lists hold more links than this number times
    the needs of the project (``needs.derive_dense``); 0 never warns."""
    views_max_items: int = field(
        default=0, metadata={"rebuild": "html", "types": (int,)}
    )
    """Maximum number of items shown by a view directive (0, the default, means no limit)."""
    hidden_needs: str | None = field(
        default=None, metadata={"rebuild": "env", "types": (str, type(None))}
    )
    """How a need with ``hide`` set is read and drawn. Unset, a need hidden when it is
    created is not read (its content is not parsed: none of the parts its content
    marks, no needs written inside it, no anchor) and is drawn nowhere. ``"collapsed"``
    reads it as a visible need is read and, from its resolved ``hide``, draws its card
    in a closed disclosure in an HTML-format builder, and as a visible need's card in
    every other builder. Any other value is reported (``needs.config``) and read as
    unset."""
    views_include_parts: bool | None = field(
        default=None, metadata={"rebuild": "html", "types": (bool, type(None))}
    )
    """Whether a view's filter is tested on the need parts beside the needs: the filter of
    a needtable, needlist, needflow, needgantt, needpie or needbar (a chart's lines or
    cells, and its scope) and of ``:need_count:``. ``True`` tests every need and every
    need part, ``False`` the needs alone, a needtable listing parts where it asks
    (``:show_parts:``). Unset is ``True`` in the 9.x series, reporting each view whose
    result holds a part and each needflow that will draw links to parts to the parts'
    needs (``needs.views_include_parts``), and ``False`` from 10.0."""
    uml_process_max_time: int | float | None = field(
        default=None, metadata={"rebuild": "html", "types": (type(None), int, float)}
    )
    """Warn if process_needuml runs for longer than this time (in seconds)."""
    flow_engine: Literal["plantuml", "graphviz"] = field(
        default="plantuml", metadata={"rebuild": "env", "types": (str,)}
    )
    """The rendering engine to use for needflow diagrams."""
    flow_show_links: bool | str = field(
        default=False, metadata={"rebuild": "html", "types": (bool, str)}
    )
    """What needflow diagrams label their edges with, by default.

    One of ``none``, ``outgoing``, ``incoming`` or ``type``.
    ``True`` and ``False`` are also accepted, and mean ``outgoing`` and ``none``.

    .. versionchanged:: 8.4.0
       Accepts a value as well as a boolean.
    """
    flow_direction: Literal["down", "up", "right", "left"] = field(
        default="down", metadata={"rebuild": "html", "types": (str,)}
    )
    """The default direction needflow diagrams are drawn in.

    .. versionadded:: 8.4.0
    """
    flow_legends: dict[str, dict[str, Any]] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Named legend configurations that the needflow ``:show_legend:`` option selects.

    .. versionadded:: 8.4.0
    """
    styles: dict[str, dict[str, Any]] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """What a style class means, by class name: its ``node`` look in a diagram
    (``fill``, ``text``, ``border``, ``shape``), read by :mod:`sphinx_needs._styles`.

    .. versionadded:: 9.4.0
    """
    flow_show_legend: str = field(
        default="", metadata={"rebuild": "html", "types": (str,)}
    )
    """Which legend a needflow shows when it asks for one without naming it.

    This selects *which* legend, never *whether*: asking for one stays per directive.

    .. versionadded:: 8.4.0
    """
    flow_link_types: list[str] = field(
        default_factory=lambda: ["links"], metadata={"rebuild": "html", "types": ()}
    )
    """Defines the link_types to show in a needflow diagram."""
    _warnings: dict[str, Any] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Defines warnings to be checked at the end of the build (name -> string filter / filter function)."""

    @property
    def warnings(
        self,
    ) -> Mapping[str, str | Callable[[NeedItem, SphinxLoggerAdapter], bool]]:
        """Defines warnings to be checked at the end of the build (name -> string filter / filter function).

        These handlers can be added via sphinx configuration,
        but also via the `add_warning` API function.
        """
        return _NEEDS_CONFIG.warnings

    warnings_always_warn: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log individual warnings per warning check failed."""
    _layouts: dict[str, dict[str, Any]] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Defines custom layouts for needs rendering."""

    @property
    def layouts(self) -> dict[str, dict[str, Any]]:
        """The need layouts: the configured ``needs_layouts`` -- which holds
        sphinx-needs' own layouts and the compiled ``needs_card_layouts`` too, once
        ``config-inited`` has run -- then those added from code, then the ``github``
        layout of the configured GitHub services; a layout is read only where no earlier
        one has its name.

        A read-only dict, made anew on each read: a change through it raises
        ``NeedsApiConfigException``, as does assigning the attribute. A layout is
        configured with ``needs_layouts``, or added with ``add_need_layout``.
        """
        return _ReadOnlyLayouts(_NEEDS_CONFIG.merged_layouts(self._layouts))

    @layouts.setter
    def layouts(self, _value: object) -> None:
        _read_only(LAYOUTS_READ_ONLY)

    card_layouts: dict[str, dict[str, Any]] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Declarative card specifications, compiled into ``needs_layouts`` entries."""
    default_layout: str = field(
        default="clean", metadata={"rebuild": "html", "types": (str,)}
    )
    """The default layout to use for needs rendering."""
    default_style: str | None = field(
        default=None, metadata={"rebuild": "html", "types": ()}
    )
    """The default style to use for needs rendering."""
    flow_configs: dict[str, str] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Additional configuration for needflow diagrams (plantuml engine)."""
    graphviz_styles: dict[str, GraphvizStyleType] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Additional configuration for needflow diagrams (graphviz engine)."""
    template_folder: str = field(
        default="needs_templates/",
        metadata={"rebuild": "html", "types": (str,), "toml_convert": _abs_path},
    )
    """Path to the template folder for needs rendering templates."""
    services: dict[str, dict[str, Any]] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": ()}
    )
    """Extra configuration options for services."""
    service_all_data: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, unknown sevice option data is shown in the need content."""
    import_keys: dict[str, str] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": (dict,)}
    )
    """Mapping of keys that can be used as needimport arguments and replaced by the value."""
    import_parse_by_doctype: bool = field(
        default=False, metadata={"rebuild": "env", "types": (bool,)}
    )
    """If True, needimport parses each imported need's content in the markup its doctype names."""
    import_restrict_content: bool = field(
        default=False, metadata={"rebuild": "env", "types": (bool,)}
    )
    """If True, the content of a need needimport creates, and the text its templates
    render, is parsed with docutils' file insertion and raw markup switched off."""
    external_needs: list[ExternalSource] = field(
        default_factory=list,
        metadata={
            "rebuild": "html",
            "types": (list,),
            "toml_convert": _abs_path_external_sources,
        },
    )
    """List of external sources to load needs from."""
    builder_filter: str = field(
        default="is_external==False", metadata={"rebuild": "html", "types": (str,)}
    )
    """Filter string to use for the needs builder."""
    table_classes: list[str] = field(
        default_factory=list, metadata={"rebuild": "html", "types": (list,)}
    )
    """Additional classes to set for needs and needtable."""
    string_links: dict[str, StringLinkConf] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": (dict,)}
    )
    """In the need representation, find and render links in field values.

    Validated, and pruned of any invalid entry, during ``config-inited``
    by :func:`~sphinx_needs.string_links.compile_string_links`.
    """
    build_json: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, the JSON needs file should be built."""
    reproducible_json: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, the JSON needs file should be idempotent for multiple builds fo the same documentation."""
    json_exclude_fields: list[str] = field(
        default_factory=lambda: [
            name
            for name, params in NeedsCoreFields.items()
            if params.get("exclude_json")
        ],
        metadata={"rebuild": "html", "types": (list,)},
    )
    """List of keys to exclude from the JSON needs file."""
    json_remove_defaults: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, remove need fields with default values from the JSON needs file."""
    json_include_link_conditions: bool = field(
        default=True, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, include link conditions in outgoing link fields of the JSON needs file output (e.g. 'NEED-1[cond]').
    If False, link conditions are stripped and only the target ID is written (e.g. 'NEED-1').
    Backlink fields are unaffected as they never carry conditions.
    """
    json_format_version: int | str = field(
        default=1,
        # "env": a build whose value differs from the environment's reads the project
        # again, so that it writes the file at all -- Sphinx 7.4 writes none for a build
        # that reads nothing, which a value set for one build with ``-D`` would hit
        metadata={"rebuild": "env", "types": (int, str), "override_as_text": True},
    )
    """The format version of the ``needs.json`` the needs builders write: ``1`` (the
    default; the text ``"1"`` too, which is what ``-D`` gives), or ``"2a2"``, the
    experimental draft of version 2."""
    json_origin: dict[str, Any] = field(
        default_factory=dict,
        # "": read when a file is written, so it moves no cache: "env" would read every
        # document again on each commit told, "html" would rewrite every page
        metadata={"rebuild": "", "types": (dict,)},
    )
    """What the writer's own entry of the UNRELEASED draft ``"2a3"`` is told about the
    work tree of the source directory (``git``, ``commit``, ``branch``, ``remote``,
    ``repo_path``, ``dirty``, ``shallow``), each told value winning over the one read;
    the work tree is read only where ``git`` is told ``true``. Read by that draft's
    writer only, and checked there. A dotted ``-D
    needs_json_origin.<key>=<value>`` wins over the same key of ``ubproject.toml``'s
    ``[needs.json_origin]``. Not documented until the draft is released."""
    build_needumls: str = field(
        default="", metadata={"rebuild": "html", "types": (str,)}
    )
    permalink_file: str = field(
        default="permalink.html", metadata={"rebuild": "html", "types": (str,)}
    )
    """Permalink related config values.
    path to permalink.html; absolute path from web-root
    """
    permalink_data: str = field(
        default="needs.json", metadata={"rebuild": "html", "types": (str,)}
    )
    """path to needs.json relative to permalink.html"""
    report_template: str = field(
        default="", metadata={"rebuild": "html", "types": (str,)}
    )
    """path to needs_report_template file which is based on the conf.py directory."""

    constraints: dict[str, dict[str, str]] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": (dict,)}
    )
    """Mapping of constraint name, to check name, to filter string.
    There are also some special keys for a constraint:

    - severity: The severity of the constraint. This is used to determine what to do if the constraint is not fulfilled.
    - error_message: A help text for the constraint, can include Jinja2 variables.
    """
    constraint_failed_options: dict[str, ConstraintFailedType] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": (dict,)}
    )
    """Mapping of constraint severity to what to do if a constraint is not fulfilled."""
    constraints_failed_color: str = field(
        default="", metadata={"rebuild": "html", "types": (str,)}
    )
    """DEPRECATED: Use constraint_failed_options instead."""

    # add variants option
    variants: dict[str, str] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": (dict,)}
    )
    """Mapping of variant name to filter string."""
    _variant_options: list[str] = field(
        default_factory=list, metadata={"rebuild": "html", "types": (list,)}
    )
    """List of need fields that may contain variants."""

    _parse_dynamic_functions: bool = field(
        default=True, metadata={"rebuild": "html", "types": (bool,)}
    )
    """Global default for whether dynamic functions (``[[...]]``) are parsed in extra fields and links.

    When ``True`` (the default), all extra fields and links will have dynamic function
    parsing enabled unless explicitly set to ``False`` per-field/link.

    .. note::

        This default is ``True`` for backward compatibility.
        In a future major release, the default will change to ``False``,
        requiring users to explicitly opt-in to dynamic function parsing per-field/link.
    """

    # add render context option
    render_context: dict[str, Any] = field(
        default_factory=dict, metadata={"rebuild": "html", "types": (dict,)}
    )
    """Jinja context for rendering templates"""

    # add config for needs_id_builder
    build_json_per_id: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    build_json_per_id_path: str = field(
        default="needs_id", metadata={"rebuild": "html", "types": (str,)}
    )

    debug_measurement: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log runtime information for various functions."""
    debug_filters: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log filter processing runtime information."""
