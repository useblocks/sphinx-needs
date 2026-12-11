"""The resolved model of a build: per need type, what its fields and link types may hold.

The model is read from what the build resolved -- the schema ``create_schema`` built, the
parent of each need type it kept, and the configuration for the texts an author wrote --
and printed in the keys and nesting of ``ubproject.toml``. It is not a dump of the schema
and not a second resolver. Its rules are the header of the shared corpus
``tests/fixtures/resolved_model_conformance.toml``, which holds ubCode's printer to the
same model; :func:`get_resolved_model` is the public door.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from copy import deepcopy
from typing import TYPE_CHECKING, Any, Final, cast

from sphinx_needs.config import _NEEDS_CONFIG, NeedsSphinxConfig
from sphinx_needs.data import NeedsCoreFields
from sphinx_needs.derive import Derive, DeriveInvalid
from sphinx_needs.needs_schema import (
    BackLinksSchema,
    FieldFunctionArray,
    FieldLiteralValue,
    FieldSchema,
    FieldsSchema,
    LinkSchema,
    LinksFunctionArray,
    LinksLiteralValue,
    TypedCountSchema,
)

if TYPE_CHECKING:
    from sphinx.application import Sphinx

    from sphinx_needs.need_item import NeedLink

__all__ = ("KEY_PLACES", "get_resolved_model")

#: Where each key a configuration entry may carry goes in the model (the contract's
#: M4): ``"declarations"``, ``"presentation"``, or ``"not in the model"`` with the
#: reason. One table per kind of entry: a field's (``needs_fields``,
#: ``needs_extra_options``), a link type's (``needs_links``, ``needs_extra_links``), a
#: need type's ``fields`` entry, ``links`` entry and ``back_links`` entry, and a typed
#: count (a value of a ``from`` or a ``to``). A test fails when a key an entry accepts is
#: in none of them.
KEY_PLACES: Final[Mapping[str, Mapping[str, str]]] = {
    "field": {
        "default": "declarations",
        "derive": "declarations",
        "derive_by_type": "declarations",
        "description": "declarations",
        "nullable": "declarations",
        "predicates": "declarations",
        "schema": "declarations",
        "parse_dynamic_functions": (
            "not in the model: how an authored value is read; a computed default or "
            "predicate value is marked"
        ),
        "parse_variants": (
            "not in the model: how an authored value is read; a computed default or "
            "predicate value is marked"
        ),
        "name": "not in the model: the entry's name (the legacy list form)",
    },
    "link_type": {
        "allow_dead_links": "declarations",
        "copy": "declarations",
        "default": "declarations",
        "derive": "declarations",
        "derive_by_type": "declarations",
        "description": "declarations",
        "parse_conditions": "declarations",
        "points_to": "declarations",
        "predicates": "declarations",
        "schema": "declarations",
        "summary": "declarations",
        "target_types": "declarations",
        "arrow": "presentation",
        "color": "presentation",
        "incoming": "presentation",
        "line": "presentation",
        "outgoing": "presentation",
        "style": "presentation",
        "style_end": "presentation",
        "style_part": "presentation",
        "style_start": "presentation",
        "parse_dynamic_functions": (
            "not in the model: how an authored value is read; a computed default or "
            "predicate value is marked"
        ),
        "parse_variants": (
            "not in the model: how an authored value is read; a computed default or "
            "predicate value is marked"
        ),
        "option": "not in the model: the entry's name (the legacy list form)",
    },
    "type_field": {
        "default": "declarations",
        "derive": "declarations",
        "description": "declarations",
        "nullable": "declarations",
        "predicates": "declarations",
        "schema": "declarations",
        "severity": "declarations",
    },
    "type_link": {
        "allow_dead_links": "declarations",
        "copy": "declarations",
        "default": "declarations",
        "derive": "declarations",
        "description": "declarations",
        "points_to": "declarations",
        "predicates": "declarations",
        "schema": "declarations",
        "severity": "declarations",
        "summary": "declarations",
        "target_types": "declarations",
        "to": "declarations",
        "arrow": "presentation",
        "color": "presentation",
        "incoming": "presentation",
        "line": "presentation",
        "outgoing": "presentation",
        "style": "presentation",
        "style_end": "presentation",
        "style_part": "presentation",
        "style_start": "presentation",
    },
    "back_links": {
        "description": "declarations",
        "from": "declarations",
        "schema": "declarations",
        "severity": "declarations",
    },
    "typed_count": {
        "description": "declarations",
        "schema": "declarations",
        "severity": "declarations",
    },
}

#: The descriptions the tool writes where the project writes none: not the author's, so
#: not printed (a core field's own text is not either, nor ``Declared by need types``).
_GENERATED_DESCRIPTIONS: Final = frozenset(
    {
        "Link field",
        "Added by needs_fields config",
        "Added by needs_extra_options config",
        "Added by add_extra_option API",
        "Added for needgantt functionality",
    }
)
_DECLARED_BY_TYPES: Final = "Declared by need types "

#: The keywords of a schema that hold a value of the field, or a bound of one: a float in
#: a ``number`` field (M15). A keyword counting items or characters is not one.
_VALUE_KEYWORDS: Final = (
    "const",
    "enum",
    "exclusiveMaximum",
    "exclusiveMinimum",
    "maximum",
    "minimum",
    "multipleOf",
)


def get_resolved_model(app: Sphinx) -> dict[str, Any]:
    """The resolved model of this build: per need type, what its fields and link types
    may hold, as the build resolved the configuration, in plain ``dict``, ``list``,
    ``str``, ``int``, ``float`` and ``bool`` values (``json.dumps`` writes it as it is).

    **Experimental**: the model may change until format 2 of ``needs.json`` is final.

    It has three parts. ``declarations`` holds the project's ``id_regex``, every field
    and link type declared for every need type (``fields``, ``link_types``: the built-in
    ones included), and per need type (``types``) its resolved ``inherits``, its
    ``id_regex`` patterns, its ``back_links`` counts and the entry of each field and link
    type that differs from the project-wide one or that need types alone declare, whole.
    ``defaults`` holds, per need type, the value an absent key of a need record reads as.
    ``presentation`` holds how need types and link types are drawn, and the style
    classes as resolved. Keys are named and nested as in :file:`ubproject.toml`: a
    computed default is its text as written (``default_computed``), a ``derive`` rule is
    normalised, and the values of a ``number`` field are floats.

    **When**: once sphinx-needs has built this build's schema, in its own
    ``env-before-read-docs`` handler (priority 500): from an ``env-before-read-docs``
    handler connected at a priority above 500, or at any later event, up to
    sphinx-needs' own ``build-finished`` handler at priority 10000, which ends it.

    **Usage**::

        import json
        from pathlib import Path

        from sphinx_needs.api import get_resolved_model

        def write_model(app, exception):
            if exception is None:
                model = get_resolved_model(app)
                Path(app.outdir, "model.json").write_text(json.dumps(model, indent=1))

        def setup(app):
            app.connect("build-finished", write_model)

    :param app: Sphinx application object.
    :return: The model: ``{"declarations": ..., "defaults": ..., "presentation": ...}``.
    :raises RuntimeError: If it is called before sphinx-needs has built this build's
        schema, or after the build (see above).

    .. versionadded:: 9.5.0
    """
    from sphinx_needs.data import _schema_of_this_build

    schema = _schema_of_this_build(app)
    if schema is None or _NEEDS_CONFIG.build.type_parents is None:
        raise RuntimeError(
            "get_resolved_model is available once sphinx-needs has built this "
            "build's schema, in its own 'env-before-read-docs' handler (priority "
            "500): call it from an 'env-before-read-docs' handler at a priority "
            "above 500, or at a later event, up to 'build-finished' below priority "
            "10000"
            + (
                ""
                if "sphinx_needs" in app.extensions
                else " (is sphinx_needs in extensions?)"
            )
        )
    return _Printer(
        schema, NeedsSphinxConfig(app.config), _NEEDS_CONFIG.build.type_parents
    ).model()


def _as_float(value: Any) -> Any:
    """An integer as a float (a boolean is no integer); any other value as it is."""
    if isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    return value


def _floats(value: Any) -> Any:
    """*value*, each integer in it a float: a value of a ``number`` field."""
    if isinstance(value, list):
        return [_as_float(item) for item in value]
    return _as_float(value)


def _number_keywords(schema: dict[str, Any]) -> None:
    """The value keywords of a ``number`` schema, as floats, in place."""
    for key in _VALUE_KEYWORDS:
        if key in schema:
            schema[key] = _floats(schema[key])


def _schema_of(field: FieldSchema) -> dict[str, Any]:
    """A field's effective schema, its values and bounds floats in a ``number`` field
    and in an array of numbers (its ``items`` and its ``contains``)."""
    schema: dict[str, Any] = deepcopy(dict(field.schema))
    if field.type == "number":
        _number_keywords(schema)
    elif field.item_type == "number":
        for key in ("items", "contains"):
            if isinstance(schema.get(key), dict):
                _number_keywords(schema[key])
    return schema


def _field_value(field: FieldSchema, value: Any) -> Any:
    """A literal value of a field, as the model prints it (M15)."""
    value = deepcopy(value)
    if field.type == "number" or field.item_type == "number":
        return _floats(value)
    return value


def _links_value(links: Sequence[NeedLink]) -> list[str | dict[str, str]]:
    """A literal list of links, each in the form a record writes a link (M8)."""
    from sphinx_needs._needsfile_draft import _link_to_json

    return [_link_to_json(link, conditions=True) for link in links]


def rule_of(rule: Derive) -> dict[str, Any]:
    """A ``derive`` rule in the configuration's keys, normalised (M7): a key holding the
    value the rule reads when it is absent is left out, a ``where`` or ``test`` text is
    as written, ``exclude`` is sorted by code point; a rule that cannot be read is
    ``{"invalid": true}``."""
    if isinstance(rule, DeriveInvalid):
        return {"invalid": True}
    out: dict[str, Any] = {"kind": rule.kind}
    if rule.field is not None:
        out["field"] = rule.field
    if rule.fields:
        out["fields"] = list(rule.fields)
    if rule.exclude:
        out["exclude"] = sorted(rule.exclude)
    if rule.over is not None:
        out["over"] = rule.over
    if rule.from_need is not None:
        out["from"] = rule.from_need
    if rule.join is not None:
        out["join"] = {"equals": rule.join.equals, "field": rule.join.field}
    if rule.where is not None:
        out["where"] = rule.where
    if rule.test is not None:
        out["test"] = rule.test
    # unset, `empty` is the kind's own: false for any, true for all
    if rule.empty is not None and rule.empty != (rule.kind == "all"):
        out["empty"] = rule.empty
    if rule.select != ("list" if rule.path else "first"):
        out["select"] = rule.select
    if rule.transitive:
        out["transitive"] = True
    if rule.include_self:
        out["include_self"] = True
    if rule.include_parts:
        out["include_parts"] = True
    if rule.after_derived:
        out["after"] = "derived"
    return out


def _count_of(count: BackLinksSchema | TypedCountSchema) -> dict[str, Any]:
    """A ``back_links`` total or a typed count: its ``description``, ``schema`` and
    ``severity``, each where it has a value (M3 b), ``{}`` with none."""
    out: dict[str, Any] = {}
    if count.description:
        out["description"] = count.description
    if count.schema:
        out["schema"] = dict(count.schema)
    if count.severity is not None:
        out["severity"] = count.severity
    return out


class _Printer:
    """The model of one build: its schema, its configuration and its parent map."""

    def __init__(
        self,
        schema: FieldsSchema,
        needs_config: NeedsSphinxConfig,
        parents: Mapping[str, str],
    ) -> None:
        self.schema = schema
        self.config = needs_config
        self.parents = parents
        #: each need type's entry, by directive, in the order they are listed
        self.types: dict[str, Mapping[str, Any]] = {
            t["directive"]: t for t in needs_config.types
        }

    # -- the texts an author wrote ---------------------------------------------------

    def _chain(self, need_type: str | None) -> Iterator[str]:
        """*need_type*, then its ancestors, the parent first."""
        seen: set[str] = set()
        node = need_type
        while node is not None and node not in seen:
            seen.add(node)
            yield node
            node = self.parents.get(node)

    def _authored(
        self, need_type: str | None, field: FieldSchema | LinkSchema, key: str
    ) -> Iterator[Any]:
        """The values of *key* (``default`` or ``predicates``) the configuration gives
        *field*, the nearest first: the need type's entry and its ancestors', then the
        field's or link type's own entry, then ``needs_global_options``."""
        table = "links" if isinstance(field, LinkSchema) else "fields"
        entries: list[object] = []
        for name in self._chain(need_type):
            declared = self.types.get(name, {}).get(table)
            if isinstance(declared, Mapping):
                entries.append(declared.get(field.name))
        if isinstance(field, LinkSchema):
            entries.append(self.config._links.get(field.name))
            entries.extend(
                extra
                for extra in self.config._extra_links
                if isinstance(extra, Mapping) and extra.get("option") == field.name
            )
        else:
            entries.append(self.config._fields.get(field.name))
            if (params := _NEEDS_CONFIG.fields.get(field.name)) is not None:
                entries.append({key: getattr(params, key, None)})
        entries.append(self.config._global_options.get(field.name))
        for entry in entries:
            if isinstance(entry, Mapping) and entry.get(key) is not None:
                yield cast(Mapping[str, Any], entry)[key]

    def _computed_text(
        self,
        need_type: str | None,
        field: FieldSchema | LinkSchema,
        held: FieldFunctionArray | LinksFunctionArray,
        *,
        filter_: str | None = None,
    ) -> Any:
        """The authored value of a computed default (or, with *filter_*, of the value of
        that predicate) that *field* holds as *held*: a string or an array, as written
        (M6). The nearest authored value that reads as *held* is the one in force."""
        key = "default" if filter_ is None else "predicates"
        for value in self._authored(need_type, field, key):
            candidates = (
                [value]
                if filter_ is None
                else [
                    pair[1]
                    for pair in (value if isinstance(value, list | tuple) else ())
                    if isinstance(pair, list | tuple)
                    and len(pair) == 2
                    and pair[0] == filter_
                ]
            )
            for candidate in candidates:
                try:
                    read = field.convert_or_type_check(candidate, allow_coercion=True)
                except Exception:
                    continue
                if read == held:
                    return deepcopy(candidate)
        raise RuntimeError(
            f"the authored text of the computed {key} of {field.name!r} is not in the "
            "configuration"
        )

    @staticmethod
    def _description(name: str, description: str) -> str | None:
        """The description an author wrote, or ``None`` for a generated one (M14)."""
        if (
            not description
            or description in _GENERATED_DESCRIPTIONS
            or description.startswith(_DECLARED_BY_TYPES)
            or (
                name in NeedsCoreFields
                and description == NeedsCoreFields[name].get("description")
            )
        ):
            return None
        return description

    # -- one entry ------------------------------------------------------------------

    def _rules(
        self,
        out: dict[str, Any],
        field: FieldSchema | LinkSchema,
        *,
        need_type: str | None,
        rule: Derive | None,
    ) -> None:
        """The rule in force, else the default and the predicates (M7 g)."""
        if rule is not None:
            out["derive"] = rule_of(rule)
            return
        value_of: Any = (
            _links_value
            if isinstance(field, LinkSchema)
            else (lambda value: _field_value(field, value))
        )
        default = field.default
        if isinstance(default, FieldLiteralValue | LinksLiteralValue):
            out["default"] = value_of(default.value)
        elif isinstance(default, FieldFunctionArray | LinksFunctionArray):
            out["default_computed"] = self._computed_text(need_type, field, default)
        if field.predicate_defaults:
            out["predicates"] = [
                [
                    filter_,
                    value_of(value.value)
                    if isinstance(value, FieldLiteralValue | LinksLiteralValue)
                    else {
                        "computed": self._computed_text(
                            need_type, field, value, filter_=filter_
                        )
                    },
                ]
                for filter_, value in field.predicate_defaults
            ]

    def field_entry(
        self,
        field: FieldSchema,
        *,
        need_type: str | None,
        rule: Derive | None,
        by_type: bool = False,
    ) -> dict[str, Any]:
        """One field's entry (M3): the project-wide one with *by_type* (its
        ``derive_by_type``), else a need type's, carrying *rule* as its ``derive``."""
        out: dict[str, Any] = {"schema": _schema_of(field), "nullable": field.nullable}
        if (
            description := self._description(field.name, field.description)
        ) is not None:
            out["description"] = description
        self._rules(out, field, need_type=need_type, rule=rule)
        if by_type and field.derive_by_type is not None:
            out["derive_by_type"] = {
                t: rule_of(r) for t, r in field.derive_by_type.items()
            }
        if field.severity is not None:
            out["severity"] = field.severity
        return out

    def link_entry(
        self,
        link: LinkSchema,
        *,
        need_type: str | None,
        rule: Derive | None,
        counts: Sequence[TypedCountSchema] = (),
        by_type: bool = False,
    ) -> dict[str, Any]:
        """One link type's entry (M3, M8): the project-wide one with *by_type*, else a
        need type's, carrying *rule* as its ``derive`` and its ``to`` *counts*."""
        out: dict[str, Any] = {
            "schema": deepcopy(dict(link.schema)),
            "summary": link.summary,
            "copy": link.copy,
            "parse_conditions": link.parse_conditions,
            "allow_dead_links": link.allow_dead_links,
            "points_to": link.points_to,
        }
        if (description := self._description(link.name, link.description)) is not None:
            out["description"] = description
        self._rules(out, link, need_type=need_type, rule=rule)
        if link.target_types is not None:
            out["target_types"] = list(link.target_types.names)
        if by_type and link.derive_by_type is not None:
            out["derive_by_type"] = {
                t: rule_of(r) for t, r in link.derive_by_type.items()
            }
        if link.severity is not None:
            out["severity"] = link.severity
        if counts:
            out["to"] = {count.need_type: _count_of(count) for count in counts}
        return out

    def entry(self, need_type: str | None, name: str) -> dict[str, Any]:
        """The entry of the field or link type *name* as *need_type* has it (``None``:
        the project-wide one, without its ``derive_by_type``), from the effective
        declaration, with the type's typed counts and the rule in force on it."""
        view = self.schema.for_type(need_type)
        field = view.get_any_field(name)
        assert field is not None, name
        rule = field.derive if need_type is None else field.rule_for(need_type)
        if isinstance(field, LinkSchema):
            counts = [
                count
                for count in view.typed_counts()
                if count.direction == "to" and count.link_type == name
            ]
            return self.link_entry(field, need_type=need_type, rule=rule, counts=counts)
        return self.field_entry(field, need_type=need_type, rule=rule)

    # -- the model ------------------------------------------------------------------

    def _is_local(self, name: str) -> bool:
        """Whether need types alone declare *name* (M8, M13)."""
        return self.schema.declaring_types(name) is not None

    def _names(self, need_type: str | None) -> tuple[list[str], list[str]]:
        """The fields and the link types *need_type* has (every project-wide one for
        ``None``)."""
        view = self.schema.for_type(need_type)
        fields = [
            f.name
            for f in (*view.iter_core_fields(), *view.iter_extra_fields())
            if (
                view.declares(f.name)
                if need_type is not None
                else not self._is_local(f.name)
            )
        ]
        links = [
            link.name
            for link in view.iter_link_fields()
            if (
                view.declares(link.name)
                if need_type is not None
                else not self._is_local(link.name)
            )
        ]
        return fields, links

    def _type_entry(self, need_type: str) -> dict[str, Any]:
        """A need type's declarations (M9 to M12): its resolved parent, its patterns,
        each field and link type whose entry differs from the project-wide one or that
        need types alone declare, and its ``back_links``."""
        out: dict[str, Any] = {}
        if (parent := self.parents.get(need_type)) is not None:
            out["inherits"] = parent
        if patterns := self.schema.id_patterns(need_type):
            out["id_regex"] = [
                {"pattern": pattern, "type": declaring}
                for declaring, pattern in patterns
            ]
        view = self.schema.for_type(need_type)
        fields, links = self._names(need_type)
        for table, names in (("fields", fields), ("links", links)):
            entries: dict[str, Any] = {}
            for name in names:
                own = self.entry(need_type, name)
                if self._is_local(name) or own != self.entry(None, name):
                    entries[name] = own
            if entries:
                out[table] = entries
        back_links: dict[str, Any] = {}
        counts = view.typed_counts()
        for back in view.back_links().values():
            entry = _count_of(back)
            if froms := {
                count.need_type: _count_of(count)
                for count in counts
                if count.direction == "from" and count.link_type == back.link_type
            }:
                entry["from"] = froms
            back_links[back.link_type] = entry
        if back_links:
            out["back_links"] = back_links
        return out

    def _defaults(self, need_type: str) -> dict[str, Any]:
        """The value an absent key of a record of *need_type* reads as (M17, M18):
        each literal default of a field or link type the type has, ``[]`` included,
        but where a predicate, a computed default or a rule (on any type) decides."""
        view = self.schema.for_type(need_type)
        fields, links = self._names(need_type)
        out: dict[str, dict[str, Any]] = {"fields": {}, "links": {}}
        for table, names in (("fields", fields), ("links", links)):
            for name in names:
                field = view.get_any_field(name)
                assert field is not None, name
                if (
                    field.derived
                    or field.predicate_defaults
                    or not isinstance(
                        field.default, FieldLiteralValue | LinksLiteralValue
                    )
                ):
                    continue
                out[table][name] = (
                    _links_value(field.default.value)
                    if isinstance(field, LinkSchema)
                    else _field_value(field, field.default.value)
                )
        return out

    def _presentation(self) -> dict[str, Any]:
        """How the types and link types are drawn, and the style classes (M16)."""
        from sphinx_needs._styles import read_stylesheet

        link_types: dict[str, Any] = {}
        for link in self.schema.iter_link_fields():
            display = link.display
            link_types[link.name] = {
                "outgoing": display.outgoing,
                "incoming": display.incoming,
                "line": display.line,
                "arrow": display.arrow,
                "color": display.color,
                "style": display.style,
                "style_part": display.style_part,
                "style_start": display.style_start,
                "style_end": display.style_end,
            }
        looks, _findings = read_stylesheet(self.config.styles)
        return {
            "types": {
                name: {
                    "title": entry.get("title", ""),
                    "prefix": entry.get("prefix", ""),
                    "color": entry.get("color", ""),
                    "style": entry.get("style", "node"),
                }
                for name, entry in self.types.items()
            },
            "link_types": link_types,
            "styles": {
                name: {
                    "node": {
                        key: value
                        for key in ("fill", "text", "border", "shape")
                        if (value := getattr(look, key)) is not None
                    }
                }
                for name, look in looks.items()
            },
        }

    def model(self) -> dict[str, Any]:
        """The model: ``declarations``, ``defaults`` and ``presentation``."""
        fields, links = self._names(None)
        schema = self.schema.for_type(None)
        declarations: dict[str, Any] = {
            "id_regex": self.config.id_regex,
            "fields": {},
            "link_types": {},
            "types": {},
        }
        for name in fields:
            field = schema.get_any_field(name)
            assert isinstance(field, FieldSchema), name
            declarations["fields"][name] = self.field_entry(
                field, need_type=None, rule=field.derive, by_type=True
            )
        for name in links:
            link = schema.get_link_field(name)
            assert link is not None, name
            declarations["link_types"][name] = self.link_entry(
                link, need_type=None, rule=link.derive, by_type=True
            )
        for need_type in self.types:
            declarations["types"][need_type] = self._type_entry(need_type)
        return {
            "declarations": declarations,
            "defaults": {t: self._defaults(t) for t in self.types},
            "presentation": self._presentation(),
        }
