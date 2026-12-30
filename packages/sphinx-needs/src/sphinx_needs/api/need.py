from __future__ import annotations

import hashlib
import os
import warnings
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from copy import copy, deepcopy
from functools import partial
from pathlib import Path
from typing import Any, Literal, TypedDict, TypeVar

from docutils import nodes
from docutils.parsers import Parser
from docutils.parsers.rst.states import RSTState
from docutils.statemachine import StringList
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment

from sphinx_needs._hidden_content import look_through
from sphinx_needs._hidden_needs import collapsed as hidden_needs_collapsed
from sphinx_needs._imported_content import imported_content
from sphinx_needs._namespaced_ids import (
    id_matched_by_patterns,
    nor_local,
    read_id,
    unclean_id_message,
)
from sphinx_needs._need_source import (
    SRCDIR_ROOT,
    NeedSourceHop,
    NeedSourcePhysical,
    with_external_sections,
    with_page_paths,
)
from sphinx_needs._need_templates import TemplateOption, render_need_templates
from sphinx_needs._template_output_files import (
    TemplateOutput,
    authored_text,
    included_images,
)
from sphinx_needs.config import NeedsSphinxConfig, NeedType
from sphinx_needs.data import (
    NeedsCoreFields,
    NeedsInfoType,
    NeedsPartType,
    SphinxNeedsData,
)
from sphinx_needs.derive import typed_empty
from sphinx_needs.directives.needuml import Needuml, NeedumlException
from sphinx_needs.exceptions import InvalidNeedException, NeedsInvalidFilter
from sphinx_needs.filter_common import (
    PredicateContextData,
    apply_default_predicate,
)
from sphinx_needs.functions.functions import DynamicFunctionParsed
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_content import (
    ContentRoute,
    MarkupContent,
    content_route,
    parse_need_content,
    resolve_content_parser,
)
from sphinx_needs.need_item import (
    NeedItem,
    NeedItemSource,
    NeedItemSourceProtocol,
    NeedLink,
    NeedPartData,
    NeedsContent,
)
from sphinx_needs.needs_schema import (
    AllowedTypes,
    FieldFunctionArray,
    FieldLiteralValue,
    FieldSchema,
    FieldsSchema,
    LinkSchema,
    LinksFunctionArray,
    LinksLiteralValue,
    TypeFieldsSchema,
    UnclosedCallback,
)
from sphinx_needs.nodes import Need
from sphinx_needs.roles.need_part import (
    find_parts,
    part_id_is_one_word,
    update_need_with_parts,
)
from sphinx_needs.services.config.github import GITHUB_FIELDS
from sphinx_needs.variant_data import VariantDataParsed
from sphinx_needs.variants import VariantFunctionParsed
from sphinx_needs.views import NeedsView
from ub_needs_exchange import map_legacy_keys

logger = get_logger(__name__)

_deprecated_kwargs = {
    "constraints_passed",
    "links_string",
    "hide_tags",
    "hide_status",
    "delete",
}


def _warn_protocol_source(need_source: object, function: str) -> None:
    """One ``DeprecationWarning``, at the line calling ``function``, for a
    ``need_source`` that is not a :class:`~sphinx_needs.need_item.NeedItemSource`
    (an object with the :class:`~sphinx_needs.need_item.NeedItemSourceProtocol`
    interface alone): such a source is refused from 10.0, as :func:`create_need` refuses
    it now. ``None``, the function's default source, is no such source.

    Called first thing by :func:`generate_need`, :func:`add_external_need` and
    :func:`ingest_need_record`, never by :func:`add_need`, which is deprecated whole.
    """
    if need_source is not None and not isinstance(need_source, NeedItemSource):
        warnings.warn(
            "a need_source that is not a NeedItemSource is deprecated, and is refused "
            f"from sphinx-needs 10.0 ({function} was given a "
            f"{type(need_source).__name__!r}): use NeedItemSource.from_directive(self) "
            "in a directive, or NeedItemSource.on_page(docname, lineno=...)",
            DeprecationWarning,
            stacklevel=3,
        )


def generate_need(
    needs_config: NeedsSphinxConfig,
    needs_schema: FieldsSchema,
    need_type: str,
    title: str,
    *,
    need_source: NeedItemSourceProtocol | None = None,
    docname: str | None = None,
    lineno: int | None = None,
    id: str | None = None,
    doctype: str = ".rst",
    content: str = "",
    lineno_content: int | None = None,
    status: str | None = None,
    tags: str | list[str] | None = None,
    constraints: str | list[str] | None = None,
    parts: dict[str, NeedsPartType] | None = None,
    arch: dict[str, str] | None = None,
    signature: str | None = None,
    sections: Sequence[str] | None = None,
    jinja_content: bool | None = None,
    hide: bool | str | None = None,
    collapse: bool | str | None = None,
    style: str | None = None,
    layout: str | None = None,
    template_root: Path | None = None,
    template: str | None = None,
    pre_template: str | None = None,
    post_template: str | None = None,
    is_import: bool = False,
    is_external: bool = False,
    external_url: str | None = None,
    external_css: str = "external_link",
    full_title: str | None = None,
    allow_type_coercion: bool = True,
    **kwargs: Any,
) -> NeedItem:
    """Creates a validated need data entry, without adding it to the project.

    .. important:: This function does not parse or analyse the content,
        and so will not auto-populate the ``parts`` or ``arch`` fields of the need
        from the content.

        It will also not validate that the ID is not already in use within the project.

    :raises InvalidNeedException: If the data fails any validation issue, such as a
        ``full_title`` that is not a string (type ``invalid_value``).

    ``kwargs`` can contain options defined in ``needs_fields`` and ``needs_links``.
    If an entry is found in ``kwargs``, which *is not* specified in the configuration or registered e.g. via
    ``add_field``, an exception is raised.

    If the need is within the current project, i.e. not an external need,
    the following parameters are used to help provide source mapped warnings and errors:

    :param docname: documentation identifier, for the referencing document.
    :param lineno: line number of the top of the directive (1-indexed).
    :param lineno_content: line number of the content start of the directive (1-indexed).

    Otherwise, the following parameters are used:

    :param is_external: Is true, no node is created and need is referencing external url
    :param external_url: URL as string, which is used as target if ``is_external`` is ``True``
    :param external_css: CSS class name as string, which is set for the <a> tag.

    Additional parameters:

    :param app: Sphinx application object.
    :param state: Current state object.
    :param need_type: Name of the need type to create.
    :param title: String as title.
    :param full_title: This is given, if an auto-generated title was trimmed.
        It is used to auto-generate the ID, if required. A string.
    :param id: ID as string. If not given, an id will get generated.
    :param content: Content of the need
    :param status: Status as string.
    :param tags: A list of tags, or a comma separated string.
    :param constraints: Constraint names as comma separated string or list of strings
    :param constraints_passed: Contains bool describing if all constraints have passed
    :param hide: If True then the need is not rendered.
        ``None`` means that the value can be overriden by global defaults, else it is set to False.
    :param collapse: If True, then hide the meta-data information of the need.
        ``None`` means that the value can be overriden by global defaults, else it is set to False.
    :param style: String value of class attribute of node.
    :param layout: String value of layout definition to use
    :param template_root: Root path for template files, only required if the template_path config is relative.
    :param template: Template name to use for the content of this need
    :param pre_template: Template name to use for content added before need
    :param post_template: Template name to use for the content added after need
    :param allow_type_coercion: If true, values will be coerced to the expected type where possible.
    :param need_source: Where the need comes from, a
        :class:`~sphinx_needs.need_item.NeedItemSource`
        (``NeedItemSource.on_page(docname, lineno=lineno)``); given, it wins over
        ``docname``, ``lineno``, ``lineno_content``, ``is_import``, ``is_external`` and
        ``external_url``.

        .. deprecated:: 9.2.0
           Any other object (one with the
           :class:`~sphinx_needs.need_item.NeedItemSourceProtocol` interface alone) is
           one ``DeprecationWarning`` at the calling line, and is refused from 10.0.
    """
    _warn_protocol_source(need_source, "generate_need")
    return _generate_need(
        needs_config,
        needs_schema,
        need_type,
        title,
        source=_legacy_source(
            need_source,
            docname=docname,
            lineno=lineno,
            lineno_content=lineno_content,
            is_import=is_import,
            is_external=is_external,
            external_url=external_url,
        ),
        values={
            "status": status,
            "tags": tags,
            "constraints": constraints,
            "hide": hide,
            "collapse": collapse,
            "style": style,
            "layout": layout,
            "template": template,
            "pre_template": pre_template,
            "post_template": post_template,
            **kwargs,
        },
        id=id,
        doctype=doctype,
        content=content,
        parts=parts,
        arch=arch,
        signature=signature,
        sections=sections,
        jinja_content=jinja_content,
        template_root=template_root,
        external_css=external_css,
        full_title=full_title,
        allow_type_coercion=allow_type_coercion,
    )


def _legacy_source(
    need_source: NeedItemSourceProtocol | None,
    *,
    docname: str | None = None,
    lineno: int | None = None,
    lineno_content: int | None = None,
    is_import: bool = False,
    is_external: bool = False,
    external_url: str | None = None,
) -> NeedItemSourceProtocol:
    """The source :func:`add_need`, :func:`generate_need` and :func:`add_external_need`
    record: the one given, else the API's default, made from their location keywords --
    the page of ``docname``, and an external need's ``external`` hop (its URL, where it
    has one) before it."""
    if need_source is not None:
        return need_source
    hops = NeedItemSource.on_page(docname).hops
    if is_external:
        hops = (
            NeedSourceHop(
                kind="external",
                physical=None
                if external_url is None
                else NeedSourcePhysical(url=external_url),
            ),
            *hops,
        )
    return NeedItemSource(
        hops, lineno=lineno, lineno_content=lineno_content, is_import=is_import
    )


def _check_full_title(full_title: object) -> None:
    """Refuse a ``full_title`` that is given but is not a string: it is the text a
    generated id is hashed from (#2479).

    :raises InvalidNeedException: (type ``invalid_value``) If ``full_title`` is neither
        ``None`` nor a string.
    """
    if full_title is not None and not isinstance(full_title, str):
        raise InvalidNeedException(
            "invalid_value",
            f"full_title must be a string, not {type(full_title).__name__}",
        )


def _generate_need(
    needs_config: NeedsSphinxConfig,
    needs_schema: FieldsSchema,
    need_type: str,
    title: str,
    *,
    source: NeedItemSourceProtocol,
    values: Mapping[str, Any],
    id: str | None = None,
    doctype: str = ".rst",
    content: str = "",
    parts: dict[str, NeedsPartType] | None = None,
    arch: dict[str, str] | None = None,
    signature: str | None = None,
    sections: Sequence[str] | None = None,
    jinja_content: bool | None = None,
    template_root: Path | None = None,
    on_template_read: Callable[[Path], None] | None = None,
    template_location: str | None = None,
    not_by_default: set[str] | None = None,
    external_css: str | None = "external_link",
    full_title: str | None = None,
    allow_type_coercion: bool = True,
) -> NeedItem:
    """The body of :func:`generate_need`, which every creation path shares.

    :param values: The need's field and link values, by name: the core fields of the
        field schema (``title`` excepted, which is an argument of its own), the extra
        fields and the link types. A value ``None`` is a value not given. Never
        keyword arguments, so that no field name meets a parameter (#2392).
    :param template_location: Where a template's warnings are reported: the file and
        line the need is written in, where they are known; else the source's page and
        line.
    :param not_by_default: Core fields ``values`` gives, to compare with what the
        project's own default (or predicate) has for this need: each whose default has
        the value given is removed, so what is left is given by ``values`` alone. No
        other field's default is read.
    :raises InvalidNeedException: If the data fails any validation issue; (type
        ``invalid_kwargs``) if ``values`` names no field or link type of the need's
        type; (type ``invalid_value``) for a ``full_title`` that is not a string,
        whether or not an ``id`` is given.
    """
    _check_full_title(full_title)
    # location is used to provide source mapped warnings
    location = (
        (source.dict_repr["docname"], source.dict_repr["lineno"])
        if source.dict_repr["docname"]
        else None
    )

    # the fields of a need of this type, as the type declares them
    schema = needs_schema.for_type(need_type)

    #: the core fields of the field schema, which ``values`` sets (``title`` excepted)
    core_names = [name for name in schema.iter_core_field_names() if name != "title"]
    # validate the values
    allowed_kwargs = {
        *core_names,
        *schema.iter_link_field_names(),
        *schema.iter_extra_field_names(),
    }
    unknown_kwargs = set(values) - allowed_kwargs
    if unknown_kwargs:
        raise InvalidNeedException(
            "invalid_kwargs",
            f"{unknown_kwargs!r} not in 'needs_fields' or 'needs_links'.",
        )

    # get the need type data
    need_type_data = _get_need_type(needs_config, need_type)

    # generate and validate the id
    if id is None and needs_config.id_required:
        raise InvalidNeedException(
            "missing_id", "No ID defined, but 'needs_id_required' is set to True."
        )
    need_id = (
        _generate_need_id(
            needs_config, need_type_data["prefix"], title, content, full_title
        )
        if id is None
        else id
    )
    # the need's namespace and local id, read here alone, for every route
    id_namespace, id_local, _id_problem = read_id(need_id, needs_config.namespaced_ids)
    # a need from outside the project's sources (imported, external) is the source's
    # data: its id is not checked against ``needs_id_regex`` (a prefix may break any
    # pattern), and it keeps the values of its derived fields
    from_outside = bool(
        source.dict_repr["is_import"] or source.dict_repr["is_external"]
    )
    # the patterns accept the need's local id, or its whole id
    if (
        needs_config.id_regex
        and not from_outside
        and not id_matched_by_patterns(needs_config.id_regex, need_id, id_local)
    ):
        raise InvalidNeedException(
            "invalid_id",
            f"Given ID {need_id!r} does not match configured regex "
            f"{needs_config.id_regex!r}{nor_local(need_id, id_local)}",
        )
    # and the id_regex of its need type, and of each type that one inherits from
    for declared_by, pattern in (
        () if from_outside else needs_schema.id_patterns(need_type)
    ):
        if not id_matched_by_patterns(pattern, need_id, id_local):
            inherited = (
                ""
                if declared_by == need_type
                else f", which need type {need_type!r} inherits"
            )
            raise InvalidNeedException(
                "invalid_id",
                f"Given ID {need_id!r} does not match the id_regex {pattern!r} of need "
                f"type {declared_by!r}{inherited}{nor_local(need_id, id_local)}",
            )

    # Convert all schema-enabled core fields
    _raw_core: dict[str, Any] = {
        "title": title,
        **{name: values.get(name) for name in core_names},
    }
    core_converted: dict[str, FieldLiteralValue | FieldFunctionArray | None] = {}
    for _name, _raw in _raw_core.items():
        _fs = schema.get_core_field(_name)
        assert _fs is not None, f"{_name} field schema does not exist"
        try:
            core_converted[_name] = (
                None
                if _raw is None
                else _fs.convert_or_type_check(
                    _raw,
                    allow_coercion=allow_type_coercion,
                    on_unclosed=_unclosed_reporter("Field", _name, need_id, location),
                )
            )
        except Exception as err:
            raise InvalidNeedException(
                "invalid_value", f"{_name!r} value is invalid: {err}"
            ) from err

    if (
        isinstance(core_converted["constraints"], FieldLiteralValue)
        and isinstance(core_converted["constraints"].value, Iterable)
        and (
            unknown_constraints := set(core_converted["constraints"].value)
            - set(needs_config.constraints)
        )
    ):
        # TODO this check should be later in processing, once we have resolved any dynamic functions
        raise InvalidNeedException(
            "invalid_constraints",
            f"Constraints {unknown_constraints!r} not in 'needs_constraints'.",
        )

    # a need from outside keeps the values of its derived fields, as data; any other
    # need takes the rule's value, and what an author wrote in a derived field is
    # ignored. A field declared on need types alone is absent on the needs of every
    # other type, from outside or not: a value given for it is ignored, and reported
    # unless it is what the need holds anyway (a needs.json carries every field, the
    # empty ones too)
    extras_no_defaults: dict[str, FieldLiteralValue | FieldFunctionArray | None] = {}
    #: the fields an author cannot set: their value is final, no default applies
    final: set[str] = set()
    for extra_field in schema.iter_extra_fields():
        # a derived field the type does not declare is absent: no data from outside
        authored = not extra_field.derived or not schema.declares(extra_field.name)
        if not extra_field.directive_option and (
            authored or not from_outside or values.get(extra_field.name) is None
        ):
            if not from_outside or (
                authored
                and values.get(extra_field.name) != extra_field.off_type_value()
            ):
                _refuse_authored(
                    extra_field,
                    values,
                    location,
                    need_type,
                    need_id,
                    declared=schema.declares(extra_field.name),
                )
            extras_no_defaults[extra_field.name] = _unauthored_value(
                extra_field, need_type
            )
            final.add(extra_field.name)
        elif extra_field.name not in values:
            extras_no_defaults[extra_field.name] = None
        else:
            try:
                extras_no_defaults[extra_field.name] = (
                    None
                    if values[extra_field.name] is None
                    else extra_field.convert_or_type_check(
                        values[extra_field.name],
                        allow_coercion=allow_type_coercion,
                        on_unclosed=_unclosed_reporter(
                            "Field", extra_field.name, need_id, location
                        ),
                    )
                )
            except Exception as err:
                raise InvalidNeedException(
                    "invalid_field_value",
                    f"Field {extra_field.name!r} is invalid: {err}",
                ) from err

    links_no_defaults: dict[str, LinksLiteralValue | LinksFunctionArray | None] = {}
    for link_field in schema.iter_link_fields():
        # a derived link type the type does not declare is absent: no data from outside
        authored = not link_field.derived or not schema.declares(link_field.name)
        if not link_field.directive_option and (
            authored or not from_outside or values.get(link_field.name) is None
        ):
            if not from_outside or (
                authored and values.get(link_field.name) != link_field.off_type_value()
            ):
                _refuse_authored(
                    link_field,
                    values,
                    location,
                    need_type,
                    need_id,
                    declared=schema.declares(link_field.name),
                )
            links_no_defaults[link_field.name] = LinksLiteralValue(
                link_field.off_type_value()
                if link_field.derived and link_field.rule_for(need_type) is None
                else []
            )
        elif link_field.name not in values:
            links_no_defaults[link_field.name] = None
        else:
            try:
                links_no_defaults[link_field.name] = (
                    None
                    if values[link_field.name] is None
                    else link_field.convert_or_type_check(
                        values[link_field.name],
                        allow_coercion=allow_type_coercion,
                        on_unclosed=_unclosed_reporter(
                            "Link type", link_field.name, need_id, location
                        ),
                    )
                )
            except Exception as err:
                raise InvalidNeedException(
                    "invalid_link_option",
                    f"Link option {link_field.name!r} is invalid: {err}",
                ) from err

    defaults_ctx: PredicateContextData = {
        "id": need_id,
        "type": need_type,
        "title": core_converted["title"].value
        if isinstance(core_converted["title"], FieldLiteralValue)
        else "",  # ty: ignore[invalid-argument-type]
        "tags": copy(core_converted["tags"].value)
        if isinstance(core_converted["tags"], FieldLiteralValue)
        else [],  # TODO allow for non-df/vf values?  # ty: ignore[invalid-argument-type]
        "status": core_converted["status"].value
        if isinstance(core_converted["status"], FieldLiteralValue)
        else None,  # ty: ignore[invalid-argument-type]
        "docname": source.dict_repr["docname"],
        "is_import": source.dict_repr["is_import"],
        "is_external": source.dict_repr["is_external"],
    }
    defaults_extras_ctx = {
        k: copy(v.value) if isinstance(v, FieldLiteralValue) else None
        for k, v in extras_no_defaults.items()
    }
    defaults_links_ctx = {
        k: [nl.to_filter_string() for nl in v.value]
        if isinstance(v, LinksLiteralValue)
        else []
        for k, v in links_no_defaults.items()
    }

    context: DefaultContextData = {
        "config": needs_config,
        "core": defaults_ctx,
        "extras": defaults_extras_ctx,
        "links": defaults_links_ctx,
        "location": location,
    }

    if not_by_default:
        not_by_default.difference_update(
            [
                name
                for name in not_by_default
                if core_converted[name]
                == _get_field_default(schema.get_core_field(name), **context)
            ]
        )

    # Apply defaults to core fields (title excluded - always required)
    for _name in _raw_core:
        if _name == "title":
            continue
        if core_converted[_name] is None:
            core_converted[_name] = _get_field_default(
                schema.get_core_field(_name), **context
            )

    extras = {
        k: _get_field_default(schema.get_extra_field(k), **context)
        if v is None and k not in final
        else v
        for k, v in extras_no_defaults.items()
    }
    links = {
        k: _get_links_default(schema.get_link_field(k), **context) if v is None else v
        for k, v in links_no_defaults.items()
    }
    _copy_links(links, schema)

    # Unwrap core fields: extract concrete values and dynamic functions
    dynamic_fields: dict[str, FieldFunctionArray | LinksFunctionArray] = {}
    core_values: dict[str, Any] = {}
    for _name in _raw_core:
        _fs = schema.get_core_field(_name)
        assert _fs is not None
        core_values[_name], _func = _unwrap_field_value(_fs, core_converted[_name])
        if _func is not None:
            dynamic_fields[_name] = _func

    # Add the need and all needed information
    core_data: NeedsInfoType = {
        "id": need_id,
        "type": need_type,
        "type_name": need_type_data["title"],
        "type_prefix": need_type_data["prefix"],
        "type_color": need_type_data.get("color") or "",
        "type_style": need_type_data.get("style") or "node",
        "title": core_values["title"],
        "status": core_values["status"],
        "tags": core_values["tags"],
        "constraints": core_values["constraints"],
        "collapse": core_values["collapse"],
        "hide": core_values["hide"],
        "style": core_values["style"],
        "layout": core_values["layout"],
        "external_css": external_css or "external_link",
        "arch": arch or {},
        "has_dead_links": False,
        "has_forbidden_dead_links": False,
        "sections": tuple(sections or ()),
        "signature": signature,
    }

    content_info = NeedsContent(
        doctype=doctype,
        content=content,
        pre_content=None,
        post_content=None,
        template=core_values["template"],
        pre_template=core_values["pre_template"],
        post_template=core_values["post_template"],
        jinja_content=jinja_content or False,
    )

    parts_objects = []
    known_part_keys = {"id", "content"} | {k + "_back" for k in links}
    # each given part's keys the format does not define, in the order given: one
    # report for the need
    unknown_part_keys: list[str] = []
    for part_id, part_data in (parts or {}).items():
        if unknown := set(part_data) - known_part_keys:
            unknown_part_keys.append(f"{sorted(unknown)} in part {part_id!r}")
        parts_objects.append(
            NeedPartData(
                id=part_id, content=str(part_data.get("content", "")), origin="stated"
            )
        )
    if unknown_part_keys:
        log_warning(
            logger,
            f"Unknown keys in the parts of need {need_id!r}: "
            + ", ".join(unknown_part_keys),
            "unknown_part_keys",
            location,
        )

    extras_pre: dict[str, AllowedTypes | None] = {}
    for k, v in extras.items():
        extra_schema = schema.get_extra_field(k)
        if extra_schema is None:
            raise InvalidNeedException(
                "invalid_field_value",
                f"Field {k!r} not in 'needs_fields'.",
            )
        extras_pre[k], _func = _unwrap_field_value(extra_schema, v)
        if _func is not None:
            dynamic_fields[k] = _func

    links_pre: dict[str, list[NeedLink]] = {}
    for lk, lv in links.items():
        if lv is None:
            # TODO currently no link_schema.nullable
            raise InvalidNeedException(
                "invalid_link_option",
                f"Link option {lk!r} is not nullable, but no value or default was given.",
            )
        elif isinstance(lv, LinksLiteralValue):
            links_pre[lk] = lv.value
        elif isinstance(lv, LinksFunctionArray):
            dynamic_fields[lk] = lv
            links_pre[lk] = []
        else:
            raise InvalidNeedException(
                "invalid_link_option",
                f"Link option {lk!r} has unknown value {lv!r}.",
            )

    try:
        needs_info = NeedItem(
            core=core_data,
            extras=extras_pre,
            links=links_pre,
            source=source,
            content=content_info,
            parts=parts_objects,
            dynamic_fields=dynamic_fields,
            # one set for every need type, the schema's own (derived_names)
            derived=schema.derived_names,
            _id_split=(id_namespace, id_local),
            _validate=False,
        )
    except ValueError as err:
        raise InvalidNeedException("failed_init", str(err)) from err

    if jinja_content or any(
        core_values[option] for option in ("template", "pre_template", "post_template")
    ):
        # a template that cannot be rendered costs its output, never the need: the
        # renderer reports it at the need (``needs.template_*``)
        needs_info.set_content(
            render_need_templates(
                needs_config,
                needs_info,
                content_info,
                jinja_content=bool(jinja_content),
                template_root=template_root,
                location=template_location or location,
                on_read=on_template_read,
                unresolved=_unresolved_fields(
                    schema, need_type, dynamic_fields, from_outside=from_outside
                ),
            )
        )

    if _id_problem is not None and not from_outside:
        # the project's own id (authored or generated) holds the separator but does not
        # split cleanly: the need is kept, as a plain id. An imported or external one is
        # the source's data, as for the id patterns
        log_warning(
            logger,
            unclean_id_message(need_id, _id_problem),
            "id_namespace",
            location,
        )
    return needs_info


def _unresolved_fields(
    schema: TypeFieldsSchema,
    need_type: str,
    dynamic_fields: Mapping[str, Any],
    *,
    from_outside: bool,
) -> frozenset[str]:
    """The fields of a need just created whose value is resolved only once every
    document is read: those holding a dynamic function or a variant, and those a derive
    rule computes on the need's type (a type without a rule holds its fixed value).

    :param from_outside: Whether the need is imported or external: no derive rule runs
        on it (``materialise_derive_rules``), so what its record gives a derived field,
        or its empty value, is final.
    """
    if from_outside:
        return frozenset(dynamic_fields)
    derived = set()
    for name in schema.derived_names:
        field = schema.get_extra_field(name) or schema.get_link_field(name)
        if field is not None and field.rule_for(need_type) is not None:
            derived.add(name)
    return frozenset(dynamic_fields).union(derived)


def _unclosed_reporter(
    what: str,
    name: str,
    need_id: str,
    location: tuple[str | None, int | None] | None,
) -> UnclosedCallback:
    """Report, where the need is written, that its value of the field (or link type)
    *name* opens a function it does not close, and is kept as text."""

    def report(message: str) -> None:
        log_warning(
            logger,
            f"{what} {name!r} of need {need_id!r}: {message}",
            "unclosed_function",
            location,
        )

    return report


def _refuse_authored(
    field_schema: FieldSchema | LinkSchema,
    kwargs: Mapping[str, Any],
    location: tuple[str | None, int | None] | None,
    need_type: str,
    need_id: str,
    *,
    declared: bool = True,
) -> None:
    """Report a value given for a field an author cannot set: a derived one, or one
    declared on need types alone that the need's type does not declare (``declared``
    false; derived or not, as it is absent on the type).

    The value, a literal or a ``[[…]]``, ``<<…>>`` or ``<{…}>``, is ignored; also on a
    need of a type a derived field has no rule for, which holds the field's default.
    """
    if (value := kwargs.get(field_schema.name)) is None:
        return
    what = "Link type" if isinstance(field_schema, LinkSchema) else "Field"
    if not declared or not field_schema.derived:
        # every global declaration an author cannot set is derived: this is the
        # declaration of a need type that does not declare the field
        log_warning(
            logger,
            f"{what} {field_schema.name!r} is not declared on need type {need_type!r} "
            f"and cannot be set in need {need_id!r}; the value {value!r} is ignored",
            "undeclared_for_type",
            location,
        )
        return
    if (type_rule := field_schema.rule_for(need_type)) is not None:
        rule = f"derived ({type_rule.describe()})"
    else:
        rule = f"derived (with no rule on need type {need_type!r})"
    log_warning(
        logger,
        f"{what} {field_schema.name!r} is {rule} and cannot be set in a need; "
        f"the value {value!r} is ignored",
        "derive_authored",
        location,
    )


def _unauthored_value(
    field_schema: FieldSchema, need_type: str
) -> FieldLiteralValue | None:
    """The value of a field an author cannot set, at the need's creation.

    A derived field holds its empty value until its rule computes it: ``None`` when it
    is nullable, else the empty value of its type. On a need of a type it has no rule
    for, it holds that type's value for good: its default (see
    :meth:`~sphinx_needs.needs_schema.FieldSchema.off_type_value`).
    """
    if field_schema.derived and field_schema.rule_for(need_type) is None:
        value = field_schema.off_type_value()
        return None if value is None else FieldLiteralValue(value)
    if field_schema.nullable:
        return None
    return FieldLiteralValue(_typed_empty(field_schema))


def _typed_empty(field_schema: FieldSchema) -> Any:
    """The empty value of a field's type: ``""``, ``False``, ``0``, ``0.0`` or ``[]``.

    :raises InvalidNeedException: If the field's type is unknown.
    """
    if (empty := typed_empty(field_schema.type)) is None:
        raise InvalidNeedException(
            "invalid_value",
            f"Field {field_schema.name!r} has unknown type {field_schema.type!r}.",
        )
    return empty


def _unwrap_field_value(
    field_schema: FieldSchema,
    converted: FieldLiteralValue | FieldFunctionArray | None,
) -> tuple[Any, FieldFunctionArray | None]:
    """Unwrap a converted field value into a concrete value and optional dynamic function.

    A field without a value holds ``None`` where its declaration admits it
    (:attr:`~sphinx_needs.needs_schema.FieldSchema.admits_null`): it is nullable, or
    not nullable at a ``severity`` below ``violation``, which the schema validation
    reports rather than the need being refused.

    :param field_schema: The schema for the field.
    :param converted: The converted value from ``convert_or_type_check``.
    :return: A tuple of (concrete_value, dynamic_func_or_none).
    :raises InvalidNeedException: If the value is invalid for the field.
    """
    if converted is None:
        if not field_schema.admits_null:
            raise InvalidNeedException(
                "invalid_value",
                f"Field {field_schema.name!r} is not nullable, but no value or default was given.",
            )
        return None, None
    elif isinstance(converted, FieldLiteralValue):
        return converted.value, None
    elif isinstance(converted, FieldFunctionArray):
        # Use a type-appropriate placeholder while the dynamic function is unresolved
        placeholder = None if field_schema.nullable else _typed_empty(field_schema)
        return placeholder, converted
    else:
        raise InvalidNeedException(
            "invalid_value",
            f"Field {field_schema.name!r} has unexpected value type {type(converted).__name__}.",
        )


def add_need(
    app: Sphinx,
    state: RSTState | None = None,
    docname: str | None = None,
    lineno: int | None = None,
    need_type: str = "",
    title: str = "",
    *,
    need_source: NeedItemSourceProtocol | None = None,
    id: str | None = None,
    content: str | StringList | MarkupContent = "",
    lineno_content: int | None = None,
    doctype: str | None = None,
    status: str | None = None,
    tags: str | list[str] | None = None,
    constraints: str | list[str] | None = None,
    parts: dict[str, NeedsPartType] | None = None,
    arch: dict[str, str] | None = None,
    signature: str | None = None,
    sections: list[str] | None = None,
    jinja_content: bool | None = None,
    hide: bool | str | None = None,
    collapse: bool | str | None = None,
    style: str | None = None,
    layout: str | None = None,
    template: str | None = None,
    pre_template: str | None = None,
    post_template: str | None = None,
    is_import: bool = False,
    is_external: bool = False,
    external_url: str | None = None,
    external_css: str = "external_link",
    full_title: str | None = None,
    allow_type_coercion: bool = True,
    **kwargs: Any,
) -> list[nodes.Node]:
    """
    Creates a new need and returns its node.

    ``add_need`` allows to create needs programmatically and use its returned node to be integrated in any
    docutils based structure.

    .. deprecated:: 9.2.0

       Use :func:`create_need`, which takes the need's location as a
       :class:`~sphinx_needs.need_item.NeedItemSource`
       (``NeedItemSource.from_directive(self)`` in a directive) and its fields and links
       as two mappings, and returns the need with its nodes. Each call is a
       ``DeprecationWarning`` at the calling line; ``add_need`` is removed in 10.0. See
       :ref:`api_migrating_add_need`.

    ``kwargs`` can contain options defined in ``needs_fields`` and ``needs_links``.
    If an entry is found in ``kwargs``, which *is not* specified in the configuration or registered e.g. via
    ``add_field``, an exception is raised.

    If ``is_external`` is set to ``True``, no node will be created.
    Instead, the need is referencing an external url.
    Used mostly for :ref:`needs_external_needs` to integrate and reference needs from external documentation.

    :raises InvalidNeedException: If the need could not be added due to a validation issue,
        such as a ``full_title`` that is not a string (type ``invalid_value``);
        also, before the need is recorded, if a ``MarkupContent``'s ``markup`` names no
        reStructuredText or MyST parser of the project.

    If the need is within the current project, i.e. not an external need,
    the following parameters are used to help provide source mapped warnings and errors:

    :param docname: documentation identifier, for the referencing document.
    :param lineno: line number of the top of the directive (1-indexed).
    :param lineno_content: line number of the content start of the directive (1-indexed).

    Otherwise, the following parameters are used:

    :param is_external: Is true, no node is created and need is referencing external url
    :param external_url: URL as string, which is used as target if ``is_external`` is ``True``
    :param external_css: CSS class name as string, which is set for the <a> tag.

    Additional parameters:

    :param app: Sphinx application object.
    :param state: Current state object.
    :param need_type: Name of the need type to create.
    :param title: String as title.
    :param full_title: This is given, if an auto-generated title was trimmed.
        It is used to auto-generate the ID, if required. A string.
    :param id: ID as string. If not given, an id will get generated.
    :param content: Content of the need, either as a ``str``
        or a ``StringList`` (a string with mapping to the source text), parsed by the
        parser of the document the need is created in; or as a
        :class:`~sphinx_needs.api.MarkupContent`, the content with the markup it is
        written in (parsed by that markup's parser) and optionally the file and line it
        came from. See :ref:`api_content_markup`.

        .. versionchanged:: 9.0.0 ``content`` may be a ``MarkupContent``.

    :param doctype: The source suffix the need is recorded as written in
        (e.g. ``".rst"``). If not given, it is the ``markup`` of a ``MarkupContent``
        content, else the suffix of the document the need is created in.
    :param status: Status as string.
    :param tags: A list of tags, or a comma separated string.
    :param constraints: Constraints as single, comma separated, string.
    :param parts: The need's parts, keyed by part id, each ``{"id": ..., "content":
        <its text>}`` (the key is the part's id). They are merged as ``create_need``'s
        ``parts`` are: a need on a page has the parts its content marks (its
        :ref:`need_part` roles), then the given parts whose id its content does not
        mark, in the order given, shown after its content, each text taken on one line
        (each run of white space holding a line break, LF, VT, FF, CR, NEL, LS or PS,
        as one space), except a part whose id is not one word (it holds white space or
        a control character), which it does not take; an external need, or a hidden
        need whose content is not read (``needs_hidden_needs`` unset), has the given
        parts, as given.

        .. versionchanged:: 9.4.0 A need on a page keeps the given parts its content
           does not mark, where they were dropped with one ``needs.part`` warning.
    :param constraints_passed: Contains bool describing if all constraints have passed
    :param hide: If True then the need is not rendered.
        ``None`` means that the value can be overriden by global defaults, else it is set to False.
    :param collapse: If True, then hide the meta-data information of the need.
        ``None`` means that the value can be overriden by global defaults, else it is set to False.
    :param style: String value of class attribute of node.
    :param layout: String value of layout definition to use
    :param template: Template name to use for the content of this need
    :param pre_template: Template name to use for content added before need
    :param post_template: Template name to use for the content added after need
    :param allow_type_coercion: If true, values will be coerced to the expected type where possible.

    :return: list of nodes
    """
    warnings.warn(
        "add_need is deprecated and will be removed in sphinx-needs 10.0: use "
        "sphinx_needs.api.create_need, which takes the need's location as a "
        "NeedItemSource (NeedItemSource.from_directive(self) in a directive) and its "
        "fields and links as two mappings; see 'Migrating from add_need' in the API "
        "documentation",
        DeprecationWarning,
        stacklevel=2,
    )
    # remove deprecated kwargs
    if kwargs.keys() & _deprecated_kwargs:
        warnings.warn(
            "deprecated key found in kwargs", DeprecationWarning, stacklevel=1
        )
        kwargs = {k: v for k, v in kwargs.items() if k not in _deprecated_kwargs}

    _, need_nodes = _create_need(
        app,
        state,
        _legacy_source(
            need_source,
            docname=docname,
            lineno=lineno,
            lineno_content=lineno_content,
            is_import=is_import,
            is_external=is_external,
            external_url=external_url,
        ),
        need_type,
        title,
        values={
            "status": status,
            "tags": tags,
            "constraints": constraints,
            "hide": hide,
            "collapse": collapse,
            "style": style,
            "layout": layout,
            "template": template,
            "pre_template": pre_template,
            "post_template": post_template,
            **kwargs,
        },
        id=id,
        content=content,
        doctype=doctype,
        jinja_content=jinja_content,
        full_title=full_title,
        allow_type_coercion=allow_type_coercion,
        parts=parts,
        arch=arch,
        signature=signature,
        sections=sections,
        external_css=external_css,
    )
    return need_nodes


def create_need(
    app: Sphinx,
    state: RSTState | None,
    source: NeedItemSource,
    need_type: str,
    title: str,
    *,
    id: str | None = None,
    fields: Mapping[str, Any] | None = None,
    links: Mapping[str, Any] | None = None,
    content: str | StringList | MarkupContent = "",
    doctype: str | None = None,
    jinja_content: bool | None = None,
    full_title: str | None = None,
    allow_type_coercion: bool = True,
    parts: Mapping[str, str] | None = None,
) -> tuple[NeedItem, list[nodes.Node]]:
    """Create a need, record it in the project, and return it with its nodes.

    The need's field values and its links are two mappings, kept apart from the
    function's own parameters, so any name the project declares for a field or a link
    type can be used: nothing a project names a field meets an argument of this
    function. It is how sphinx-needs' need directives, ``list2need`` and
    ``needservice``, sphinx-codelinks' one-line needs and sphinx-test-reports' needs are
    created; ``needimport``, ``needs_external_needs`` and sphinx-codelinks' multi-line
    needs are created from records, through the same path.

    .. code-block:: python

        from sphinx.util.docutils import SphinxDirective

        from sphinx_needs.api import NeedItemSource, create_need


        class ReqDirective(SphinxDirective):
            def run(self):
                need, need_nodes = create_need(
                    self.env.app,
                    self.state,
                    NeedItemSource.from_directive(self),
                    "req",
                    "A requirement",
                    id="REQ_1",
                    fields={"status": "open", "priority": "high"},
                    links={"links": ["REQ_0"]},
                )
                return need_nodes

    :param app: Sphinx application object.
    :param state: The parser state of the document the need is rendered in; ``None``
        only for an external source, whose need has no nodes.
    :param source: Where the need comes from, a
        :class:`~sphinx_needs.need_item.NeedItemSource`. It gives the need its
        ``docname``, ``lineno`` and the other location fields, and says whether it is
        imported or external. In a directive it is
        ``NeedItemSource.from_directive(self)``, as above; for a need on the page at
        a line the caller gives (the directive's parser line, as ``add_need`` took
        it), ``NeedItemSource.on_page(docname, lineno=lineno)``. Those two spellings
        are stable; ``NeedItemSource``'s general constructor and its keywords are
        provisional (see :ref:`api_public`). Any other object, even one with the
        :class:`~sphinx_needs.need_item.NeedItemSourceProtocol` interface, is refused:
        the protocol is how a need's source is read (``need.source``), not what a
        need is created from.
    :param need_type: The need type, by the name of its directive.
    :param title: The need's title.
    :param id: The need's id. If not given, one is generated (see
        :func:`generate_need_id`).
    :param fields: The need's field values, by field name: the core fields the field
        schema declares, such as ``status``, ``tags``, ``hide`` or ``template``
        (``title`` is an argument of its own), and the fields the project declares
        (:ref:`needs_fields`). A value ``None`` is a value not given, so a default
        applies.
    :param links: The need's links, by link type (:ref:`needs_links`): a string of
        comma separated ids, or a list of ids.
    :param content: The need's content, either as a ``str`` or a ``StringList`` (a
        string with mapping to the source text), parsed by the parser of the document
        the need is created in; or as a :class:`~sphinx_needs.api.MarkupContent`, the
        content with the markup it is written in. See :ref:`api_content_markup`.
    :param doctype: The source suffix the need is recorded as written in (e.g.
        ``".rst"``). If not given, it is the ``markup`` of a ``MarkupContent`` content,
        else the suffix of the document the need is created in.
    :param jinja_content: If true, the content is rendered as a Jinja template first.
    :param full_title: The title before it was trimmed, if it was: the generated id is
        derived from it. A string; any other value is refused.
    :param allow_type_coercion: If true, values are coerced to the type of their field
        where possible.
    :param parts: Parts the need is given, a mapping of part id to text, besides the
        parts its content marks (:ref:`need_part`). A need whose content is read has
        the parts its content marks, in the order written, then the given parts whose
        id its content does not mark, in the order given, each with its text on one
        line: each run of white space holding a line break (LF, VT, FF, CR, NEL, LS or
        PS) is one space, every other character as given; where both give an id, the
        content's part is the part. A part id is one word: one holding white space or a
        control character is refused. The given parts a need on a page has are shown
        after its content, each with its anchor ``NEED.part``. An external need, or a
        hidden need whose content is not read (``needs_hidden_needs`` unset), has the
        given parts, as given.

        .. versionadded:: 9.4.0
    :return: The need, as it is recorded in the project (the object, not a copy), and
        the nodes to insert into the document (none for an external need). The need is
        the one created in this read of the document: in a parallel build (``-j``) the
        merge of the processes' needs may still drop it, for an id another process
        created too.
    :raises InvalidNeedException: If the need is refused, before anything is recorded:
        for a value its field or link type refuses, an id that is missing, invalid or
        taken, a ``MarkupContent`` whose ``markup`` names no reStructuredText or MyST
        parser of the project, and any other validation the need fails, such as an
        unknown need type, a constraint not in :ref:`needs_constraints`, a template that
        does not exist, or Jinja content that does not render; (type ``invalid_value``)
        for a ``full_title`` that is not a string, whether or not an ``id`` is given; (type
        ``invalid_kwargs``) for a name in ``fields`` or ``links`` the project does not
        declare, or one given in the wrong place: a link type in ``fields``, a field in
        ``links``, or one of this function's own arguments (``title``, ``content``, ...)
        in either; (type ``parts``) for ``parts`` that are not a mapping, a part id that
        is not a non-empty string or not one word, or a text that is not a string.
    :raises TypeError: If ``source`` is not a ``NeedItemSource``, before anything is
        recorded.
    :raises ValueError: If ``state`` is ``None`` for a source that is not external.

    .. versionadded:: 9.2.0
    """
    if not isinstance(source, NeedItemSource):
        raise TypeError(
            "create_need takes a NeedItemSource as its source, not "
            f"{type(source).__name__!r}: NeedItemSource.from_directive(self) in a "
            "directive, or NeedItemSource.on_page(docname, lineno=...) for a need on "
            "a page at a line the caller gives"
        )
    if state is None and not source.dict_repr["is_external"]:
        raise ValueError("a parser state is required for a need that is not external")
    schema = SphinxNeedsData(app.env).get_schema()
    fields = fields or {}
    links = links or {}
    link_names = set(schema.iter_link_field_names())
    if misplaced := sorted(fields.keys() & link_names):
        raise InvalidNeedException(
            "invalid_kwargs",
            f"{misplaced!r} are link types: give them in 'links', not in 'fields'.",
        )
    #: what ``fields`` takes: the field schema's core fields (``title`` excepted, an
    #: argument of its own) and the extra fields
    field_names = {
        *schema.iter_core_field_names(),
        *schema.iter_extra_field_names(),
    } - {"title"}
    if misplaced := sorted(links.keys() & field_names):
        raise InvalidNeedException(
            "invalid_kwargs",
            f"{misplaced!r} are fields: give them in 'fields', not in 'links'.",
        )
    # a name of one of the need's values this function takes as an argument, unless
    # the project declares a field or a link type of that name
    arguments = _NEED_VALUE_ARGUMENTS - field_names - link_names
    for given, mapping in ((fields, "fields"), (links, "links")):
        if misplaced := sorted(given.keys() & arguments):
            raise InvalidNeedException(
                "invalid_kwargs",
                f"{misplaced[0]!r} is an argument of create_need: give it as "
                f"{misplaced[0]}=, not in {mapping!r}."
                if len(misplaced) == 1
                else f"{misplaced!r} are arguments of create_need: give them as "
                f"{', '.join(name + '=' for name in misplaced)}, not in {mapping!r}.",
            )
    return _create_need(
        app,
        state,
        source,
        need_type,
        title,
        values={**fields, **links},
        id=id,
        content=content,
        doctype=doctype,
        jinja_content=jinja_content,
        full_title=full_title,
        allow_type_coercion=allow_type_coercion,
        parts=None if parts is None else _given_parts(parts),
    )


def _given_parts(parts: Mapping[str, str]) -> dict[str, NeedsPartType]:
    """``create_need``'s ``parts``, id to text, as the parts a record gives.

    :raises InvalidNeedException: (type ``parts``) If ``parts`` is not a mapping, a part
        id not a non-empty string or not one word (:func:`part_id_is_one_word`), or a
        text not a string.
    """
    if not isinstance(parts, Mapping):
        raise InvalidNeedException(
            "parts", f"parts must be a mapping, not {type(parts).__name__}"
        )
    given: dict[str, NeedsPartType] = {}
    for part_id, text in parts.items():
        if not isinstance(part_id, str) or not part_id:
            raise InvalidNeedException(
                "parts", f"a part id must be a non-empty string, not {part_id!r}"
            )
        if not part_id_is_one_word(part_id):
            raise InvalidNeedException(
                "parts",
                "a part id is one word, with no white space and no control "
                f"character, not {part_id!r}",
            )
        if not isinstance(text, str):
            raise InvalidNeedException(
                "parts",
                f"the text of part {part_id!r} must be a string, not "
                f"{type(text).__name__}",
            )
        given[part_id] = {"id": part_id, "content": text}
    return given


def _split_values(
    schema: FieldsSchema, values: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A flat mapping of a need's field and link values as :func:`create_need`'s
    ``(fields, links)``: the project's link types to ``links``, the rest to ``fields``
    (a field and a link type never share a name).

    For this package's producers that hold the two in one mapping, as the options of a
    ``list2need`` item or a service's datum do.
    """
    link_names = set(schema.iter_link_field_names())
    fields = {k: v for k, v in values.items() if k not in link_names}
    links = {k: v for k, v in values.items() if k in link_names}
    return fields, links


_NEED_VALUE_ARGUMENTS = frozenset(
    ("title", "id", "content", "doctype", "jinja_content", "full_title", "parts")
)
"""The arguments of :func:`create_need` that are values of the need, which a name in its
``fields`` or ``links`` is refused as, naming the argument, unless the project declares
it. Its other arguments (``app``, ``state``, ``source``, ...) are the caller's, and a
field of their name is an unknown name like any other."""


def _create_need(
    app: Sphinx,
    state: RSTState | None,
    source: NeedItemSourceProtocol,
    need_type: str,
    title: str,
    *,
    values: Mapping[str, Any],
    id: str | None = None,
    content: str | StringList | MarkupContent = "",
    doctype: str | None = None,
    jinja_content: bool | None = None,
    full_title: str | None = None,
    allow_type_coercion: bool = True,
    parts: dict[str, NeedsPartType] | None = None,
    arch: dict[str, str] | None = None,
    signature: str | None = None,
    sections: Sequence[str] | None = None,
    external_css: str | None = "external_link",
    not_by_default: set[str] | None = None,
) -> tuple[NeedItem, list[nodes.Node]]:
    """The one creation path: generate the need, record it, render its nodes.

    Every entry point comes here: :func:`create_need`, :func:`add_need`,
    :func:`ingest_need_record`, :func:`add_external_need` and the external needs
    reader. The fields and links are ``values``, one mapping (see
    :func:`_generate_need`), never keyword arguments. ``parts``, ``arch``,
    ``signature``, ``sections`` and ``external_css`` are computed for a need placed on
    a page, so only the record paths and :func:`add_need` give them.
    """
    if isinstance(source, NeedItemSource):
        # what the source's own producer could not record: the file of a page given
        # with no path (``NeedItemSource.on_page``, ``add_need``'s default source),
        # and an external need's sections on the other site, on its external hop
        hops = with_external_sections(
            with_page_paths(source.hops, app.env.srcdir, app.env.doc2path), sections
        )
        if hops is not source.hops:
            source = source._with_hops(hops)
    content_parser: type[Parser] | None = None
    content_source: tuple[str, int] | None = None
    if isinstance(content, MarkupContent):
        content_parser = resolve_content_parser(app, content.markup)
        content_source = content.source
        if doctype is None:
            doctype = content.markup
        content = content.text

    if (
        doctype is None
        and not source.dict_repr["is_external"]
        and (_docname := source.dict_repr["docname"])
    ):
        doctype = _page_doctype(
            app, state, os.path.splitext(app.env.doc2path(_docname))[1]
        )

    # the body as authored, before a template replaces it
    authored = _content_text(content)
    template_location = _written_location(app, state, source)
    needs_info = _generate_need(
        NeedsSphinxConfig(app.config),
        SphinxNeedsData(app.env).get_schema(),
        need_type,
        title,
        source=source,
        values=values,
        id=id,
        doctype=doctype or "",
        content=authored,
        parts=parts,
        arch=arch,
        signature=signature,
        sections=sections,
        jinja_content=jinja_content,
        template_root=Path(str(app.srcdir)),
        on_template_read=partial(_note_template_dependency, app.env),
        template_location=template_location,
        not_by_default=not_by_default,
        external_css=external_css,
        full_title=full_title,
        allow_type_coercion=allow_type_coercion,
    )

    data = SphinxNeedsData(app.env)
    if data.needs_is_post_processed:
        # refused as frozen before any lookup, whether the id exists or not
        raise RuntimeError("Needs have already been post-processed and frozen.")
    if (existing := data.find_need(needs_info["id"])) is not None:
        if existing["is_external"] and not needs_info["is_external"]:
            # a need of this project (on a page, or imported) replaces an external need
            # of its id: what is authored here wins over what lives elsewhere
            data.remove_need(needs_info["id"])
            log_warning(
                logger,
                f"Need {needs_info['id']!r} replaces the external need of the same id "
                f"from {existing['external_url']}",
                "create_need",
                location=(needs_info["docname"], needs_info["lineno"])
                if needs_info["docname"]
                else None,
            )
        else:
            if id is None:
                # this is a generated ID
                message = f"Unique ID could not be generated for need with title {needs_info['title']!r}"
            else:
                message = f"A need with ID {needs_info['id']!r} already exists"
            raise InvalidNeedException(
                "duplicate_id", f"{message}{_defined_where(existing)}."
            )

    data.add_need(needs_info)

    if needs_info["is_external"]:
        return needs_info, []

    assert state is not None, "parser state must be set if need is not external"

    if needs_info["jinja_content"] or needs_info["template"]:
        # if the content was generated by jinja,
        # then we can no longer use the original potentially source mapped StringList
        content = needs_info["content"]

    return needs_info, _create_need_node(
        needs_info,
        app,
        state,
        content,
        authored=authored,
        template_location=template_location,
        content_parser=content_parser,
        content_source=content_source,
    )


def _page_doctype(app: Sphinx, state: RSTState | None, suffix: str) -> str:
    """The markup a need created on a page is written in: the page's suffix, except
    for a need a docutils reStructuredText state parses on a page MyST parses -- one
    inside ``{eval-rst}`` -- which is written in reStructuredText (``".rst"``)."""
    if not isinstance(state, RSTState):
        return suffix
    filetype = app.registry.source_suffix.get(suffix)
    parser = app.registry.source_parsers.get(filetype) if filetype else None
    if parser is not None and content_route(parser) == "myst":
        return ".rst"
    return suffix


def _written_location(
    app: Sphinx, state: RSTState | None, source: NeedItemSourceProtocol
) -> str | None:
    """The file and line a need is written in; ``None`` where no file is known.

    That is the first place its source records, where that names a line of a file of
    this project (an included file, or the source file of a need sphinx-codelinks'
    ``src-trace`` creates); else, as an import's file, a service or a docstring names no
    line, the directive creating it, as a warning located at the need's node names it
    (:func:`_written_in`, #2122). An external need's source is a page of another site.
    """
    if (
        isinstance(source, NeedItemSource)
        and source.hops
        and (physical := source.hops[0].physical) is not None
        and physical.root == SRCDIR_ROOT
        and physical.path is not None
        and physical.start_line is not None
    ):
        path = os.path.normpath(os.path.join(app.srcdir, physical.path))
        return f"{path}:{physical.start_line}"
    if state is None or (path := _written_in(state, source)) is None:
        return None
    return f"{path}:{source.dict_repr['lineno']}"


def _note_template_dependency(env: BuildEnvironment, path: Path) -> None:
    """Record a need template file as a dependency of the document being read, if
    one is (a need created outside the read of a document has none)."""
    if env.temp_data.get("docname") is not None:
        env.note_dependency(str(path))


def _defined_where(need: NeedItem) -> str:
    """Where an existing need is defined, as a parenthesised suffix of a message."""
    if need["is_external"]:
        return f" (external, {need['external_url']})"
    if not (docname := need["docname"]):
        return ""
    where = f"{docname}:{need['lineno']}" if need["lineno"] else docname
    if need["is_import"]:
        return f" (imported at {where})"
    return f" (defined at {where})"


RecordReader = Literal["import", "external"]
"""Which reader a needs.json record is read by: a ``needimport`` directive, or an
external source of ``needs_external_needs``."""


def _import_key_sets(
    needs_schema: FieldsSchema, *, reader: RecordReader = "import"
) -> tuple[set[str], set[str]]:
    """The keys a need record may carry in this project, and those never read.

    The core fields a reader omits are the ``exclude_import`` or ``exclude_external``
    column of ``NeedsCoreFields``; the two differ on ten fields. An imported need is
    rendered on the importing page, so it keeps how it is rendered (``collapse``,
    ``hide``, ``layout``, ``style``, ``jinja_content`` and the templates) and takes its
    ``sections`` and ``signature`` from that page; an external need lives elsewhere, so
    it keeps the latter and drops the former.

    :param reader: Which reader the record is read by.
    :return: ``(known, omitted)``: every need field the project knows (core fields,
        links and their ``_back`` names, extra fields, and the legacy ``full_title``),
        and the subset that is computed rather than read.
    """
    flag = "exclude_import" if reader == "import" else "exclude_external"
    link_names = list(needs_schema.iter_link_field_names())
    extra_names = set(needs_schema.iter_extra_field_names())
    known = {
        "full_title",  # legacy
        *NeedsCoreFields,
        *link_names,
        *(f"{x}_back" for x in link_names),
        *extra_names,
    }
    omitted = {
        # legacy, unless the project declares a field (#2392) or a link type (#2466)
        # of that name
        *({"full_title"} - extra_names - {*link_names}),
        *(k for k, v in NeedsCoreFields.items() if v.get(flag)),
        *(f"{x}_back" for x in link_names),
    }
    return known, omitted


def _need_record_params(
    record: Mapping[str, Any],
    needs_schema: FieldsSchema,
    *,
    reader: RecordReader = "import",
) -> tuple[dict[str, Any], set[str]]:
    """The creation parameters of a needs.json-style record: its keys that the project
    reads, ``type`` defaulting to ``""`` (see :func:`_create_from_record`).

    :param reader: Which reader the record is read by: the core fields it omits.
    :return: The parameters, and the record's keys the project does not know (dropped).
    """
    params = dict(record)
    map_legacy_keys(params)
    # Remove unknown keys, as they may be defined in the source system, but not in this
    # project, and the keys that are computed rather than read; the keys of the
    # record's need type (a type that is not a string is refused later)
    need_type = params.get("type")
    known, omitted = _import_key_sets(
        needs_schema.for_type(need_type if isinstance(need_type, str) else None),
        reader=reader,
    )
    unknown: set[str] = set()
    for key in list(params):
        if key not in known:
            # every needs.json written before the GitHub services were registered only
            # when configured carries their fields on each need, null (or "" in older
            # files) where no service made it: an empty one is no data to lose
            if not (key in GITHUB_FIELDS and params[key] in (None, "")):
                unknown.add(key)
            del params[key]
        elif key in omitted:
            del params[key]
    params.setdefault("type", "")
    return params, unknown


def _check_record_params(params: Mapping[str, Any]) -> None:
    """Refuse a record whose values the creation reads before it validates any field.

    :raises InvalidNeedException: If its ``id`` is given but empty or not a string, its ``title``
        is missing or not a string, its ``content`` or ``type`` not a string, or its
        ``parts`` not a mapping of mappings.
    """
    if (need_id := params.get("id")) is not None and not isinstance(need_id, str):
        raise InvalidNeedException(
            "invalid_id", f"id must be a string, not {type(need_id).__name__}"
        )
    if need_id == "":
        raise InvalidNeedException("invalid_id", "id is empty")
    if "title" not in params:
        raise InvalidNeedException("invalid_value", "title is missing")
    if not isinstance(params["title"], str):
        raise InvalidNeedException(
            "invalid_value",
            f"title must be a string, not {type(params['title']).__name__}",
        )
    if "content" in params and not isinstance(params["content"], str):
        raise InvalidNeedException(
            "content",
            f"content must be a string, not {type(params['content']).__name__}",
        )
    if not isinstance(params["type"], str):
        raise InvalidNeedException(
            "invalid_type",
            f"type must be a string, not {type(params['type']).__name__}",
        )
    if (parts := params.get("parts")) is not None:
        if not isinstance(parts, Mapping):
            raise InvalidNeedException(
                "parts", f"parts must be a mapping, not {type(parts).__name__}"
            )
        for part_id, part in parts.items():
            if not isinstance(part, Mapping):
                raise InvalidNeedException(
                    "parts",
                    f"part {part_id!r} must be a mapping, not {type(part).__name__}",
                )


def _record_params(
    record: Mapping[str, Any],
    needs_schema: FieldsSchema,
    *,
    reader: RecordReader,
    unknown_keys: set[str] | None = None,
) -> tuple[dict[str, Any], set[str]]:
    """The one record path of both needs.json readers: a record's creation
    parameters, checked.

    :param reader: Which reader the record is read by.
    :param unknown_keys: If given, the record's keys unknown to the project are added
        to it before the record is checked, so a caller collecting them over several
        records has them also for a record that is refused.
    :return: The parameters, and the record's keys the project does not know (dropped).
    :raises InvalidNeedException: What :func:`_check_record_params` raises.
    """
    params, unknown = _need_record_params(record, needs_schema, reader=reader)
    if unknown_keys is not None:
        unknown_keys.update(unknown)
    _check_record_params(params)
    return params, unknown


def ingest_need_record(
    app: Sphinx,
    state: RSTState,
    record: Mapping[str, Any],
    *,
    need_source: NeedItemSourceProtocol,
    content_markup: str | None = None,
    content_source: tuple[str, int] | None = None,
    allow_type_coercion: bool = True,
    unknown_keys: set[str] | None = None,
) -> tuple[list[nodes.Node], set[str]]:
    """Create one need from a record of a needs.json ``format_version`` 1.

    This is the path for needs that come from outside the page they are rendered on;
    :ref:`needimport <needimport>` creates each of its needs through it.

    ``record`` holds the keys a need object has in a needs.json of ``format_version`` 1
    (the format sphinx-needs writes): ``type``, ``title``, ``id``, fields and links as
    authored, ``content``, ``doctype``, and so on. A record of a later format is not
    read by this function.
    It is not modified. A legacy ``description`` is taken as the ``content`` when the
    record has none (no ``content`` key: sphinx-needs before 4.0 wrote the content as
    ``description``); a record with a ``content``, even an empty one, keeps its
    ``description`` as the field or link of that name. A caller that builds records
    sets ``content``, even ``""``, for a need without one, so that a ``description`` it
    gives is not taken as the content. Keys the project does not know are dropped and
    returned; keys that are
    computed rather than imported (such as ``docname``, ``lineno`` or the ``<link>_back``
    names) are dropped silently, and so is the legacy ``full_title``, unless the project
    has a field or a link type of that name. The need is created from the rest
    through the same path as :func:`create_need`: ``type`` as its ``need_type``, and
    its fields and links as one mapping, so a record key named like an argument of
    that path is the field of its name.

    :param app: The Sphinx application.
    :param state: The parser state of the document the need is rendered in.
    :param record: The need record.
    :param need_source: Where the need is recorded as coming from, a
        :class:`~sphinx_needs.need_item.NeedItemSource`: for a need placed at a line the
        caller gives, ``NeedItemSource.on_page(docname, lineno=lineno)``; for one placed
        at a directive, ``NeedItemSource.from_directive(self)``. A need recorded as
        imported (``is_import``) takes the provisional general constructor,
        ``NeedItemSource(hops, lineno=lineno, is_import=True)``, as :ref:`needimport`
        does: no stable constructor carries ``is_import`` yet.

        .. deprecated:: 9.2.0
           Any other object (one with the
           :class:`~sphinx_needs.need_item.NeedItemSourceProtocol` interface alone) is
           one ``DeprecationWarning`` at the calling line, and is refused from 10.0.
    :param content_markup: The source suffix of the markup the record's ``content`` is
        written in: given, the content is created as a
        :class:`~sphinx_needs.api.MarkupContent` with this ``markup``, and the need
        records it as its ``doctype`` if the record has none.
    :param content_source: The ``source`` of that ``MarkupContent``: ``(path,
        first_line)`` of the content. Only meaningful with ``content_markup``.
    :param allow_type_coercion: As for :func:`create_need`.
    :param unknown_keys: If given, the record's keys that are unknown to the project
        are added to it before the need is created, so a caller collecting them over
        several records has them also for a record whose need cannot be created.
    :return: The need's nodes, and the set of the record's keys that were dropped as
        unknown to the project (the caller decides whether to warn about them).
    :raises InvalidNeedException: What :func:`create_need` raises; (type ``content``) if
        the record's ``content`` (or the legacy ``description`` taken as it) is present
        but not a string; (type ``invalid_type``) if its ``type`` is not a string;
        (type ``invalid_value``) if its ``title`` is missing or not a string; (type
        ``invalid_id``) if its ``id`` is given but empty or not a string; (type ``parts``) if its
        ``parts`` is not a mapping of mappings; and (type ``content_markup``) if
        ``content_source`` is given without ``content_markup``. The caller decides how
        to report it.

    .. versionadded:: 9.0.0
    """
    _warn_protocol_source(need_source, "ingest_need_record")
    return _ingest_need_record(
        app,
        state,
        record,
        need_source=need_source,
        content_markup=content_markup,
        content_source=content_source,
        allow_type_coercion=allow_type_coercion,
        unknown_keys=unknown_keys,
    )


def _ingest_need_record(
    app: Sphinx,
    state: RSTState,
    record: Mapping[str, Any],
    *,
    need_source: NeedItemSourceProtocol,
    content_markup: str | None = None,
    content_source: tuple[str, int] | None = None,
    allow_type_coercion: bool = True,
    unknown_keys: set[str] | None = None,
    not_by_default: set[str] | None = None,
) -> tuple[list[nodes.Node], set[str]]:
    """:func:`ingest_need_record`, for :ref:`needimport <needimport>`.

    :param not_by_default: As for :func:`_generate_need`.
    """
    params, unknown = _record_params(
        record,
        SphinxNeedsData(app.env).get_schema(),
        reader="import",
        unknown_keys=unknown_keys,
    )
    if content_markup is not None:
        params["content"] = MarkupContent(
            params.get("content", ""), markup=content_markup, source=content_source
        )
    elif content_source is not None:
        raise InvalidNeedException(
            "content_markup",
            "content_source is only meaningful together with content_markup.",
        )
    _, need_nodes = _create_from_record(
        app,
        state,
        params,
        source=need_source,
        allow_type_coercion=allow_type_coercion,
        not_by_default=not_by_default,
    )
    return need_nodes, unknown


def _create_from_record(
    app: Sphinx,
    state: RSTState | None,
    params: dict[str, Any],
    *,
    source: NeedItemSourceProtocol,
    allow_type_coercion: bool = True,
    not_by_default: set[str] | None = None,
) -> tuple[NeedItem, list[nodes.Node]]:
    """Create a need from a record's parameters (:func:`_record_params`), as both
    needs.json readers do.

    The keys that are arguments of :func:`_create_need` are taken out of ``params``,
    which is consumed; the rest are its fields and links. Each of those keys is a core
    field, which no field of the project can be named like.
    """
    return _create_need(
        app,
        state,
        source,
        params.pop("type"),
        params.pop("title"),
        id=params.pop("id", None),
        content=params.pop("content", ""),
        doctype=params.pop("doctype", None),
        jinja_content=params.pop("jinja_content", None),
        parts=params.pop("parts", None),
        arch=params.pop("arch", None),
        signature=params.pop("signature", None),
        sections=params.pop("sections", None),
        # ``None``: the default css class (``_generate_need`` holds it)
        external_css=params.pop("external_css", None),
        allow_type_coercion=allow_type_coercion,
        not_by_default=not_by_default,
        values=params,
    )


def _template_parse_offset(data: NeedItem) -> int:
    """The offset at which to parse a need's rendered ``pre``/``post`` template content.

    That content exists in no file, so the only sensible place to anchor a warning
    raised inside it is the need's own directive. ``nested_parse`` resolves a nested
    parse's locations through the *enclosing* state machine
    (``abs_line_number()`` = ``line_offset + input_offset + 1``), so the anchor has to be
    given in that machine's line space -- the same space ``lineno_content`` is kept in,
    and **not** the resolved source line a need records since #1349. Every directive
    that creates needs (a need directive, ``list2need``, ``needimport``,
    ``needservice``) keeps the unresolved number as ``parser_lineno`` for exactly this;
    a source without one (an API need, at the line its caller gives) is anchored at its
    ``lineno``. The content of a need with no ``lineno_content`` is parsed at the same
    offset.
    """
    source = data.source
    parser_lineno = source.parser_lineno if isinstance(source, NeedItemSource) else None
    if parser_lineno is None:
        parser_lineno = data["lineno"]
    return (parser_lineno - 1) if parser_lineno else 0


@contextmanager
def _reset_rst_titles(state: RSTState) -> Generator[None]:
    """Temporarily reset the title styles and section level in the parser state,
    so that title styles can have different levels to the surrounding document.
    """
    # this is basically a horrible hack to get the docutils parser to work correctly with generated content
    surrounding_title_styles = state.memo.title_styles
    surrounding_section_level = state.memo.section_level
    state.memo.title_styles = []
    state.memo.section_level = 0
    yield
    state.memo.title_styles = surrounding_title_styles
    state.memo.section_level = surrounding_section_level


@contextmanager
def _template_titles(state: RSTState, node: nodes.Element) -> Generator[None]:
    """Let a heading in pre/post template output open a section IN PLACE: as a child of
    ``node``, the element the output is parsed into, which is put where the output is
    (before or after the need), whatever the levels of the page's own sections.

    On a reStructuredText page that is :func:`_reset_rst_titles`. myst-parser instead
    appends a new section to the page's section of the level above (its renderer's
    ``_level_to_section``), so a pre-template heading landed after the need, as a
    sibling of the section the need is in; every level is mapped to ``node`` for the
    parse, so the heading's section is ``node``'s child at any level, and the levels of
    the template's own headings nest as they say.
    """
    if isinstance(state, RSTState):
        with _reset_rst_titles(state):
            yield
        return
    renderer = getattr(state, "_renderer", None)
    levels = getattr(renderer, "_level_to_section", None)
    if not isinstance(levels, dict):
        # not a myst-parser state this knows: parse as it parses
        yield
        return
    # one more level than a heading can have: a level-n heading's parent is level n-1
    renderer._level_to_section = dict.fromkeys(range(7), node)
    try:
        yield
    finally:
        renderer._level_to_section = levels


# set on the document's settings for the duration of a restricted parse: a
# ``needimport`` met there refuses to read (docutils' own switch can be off for a whole
# project)
_RESTRICTED_MARKER = "_sphinx_needs_import_restricted"


@contextmanager
def _restricted_parse(settings: Any) -> Generator[None]:
    """docutils' ``file_insertion_enabled`` and ``raw_enabled`` off for the duration of
    one parse, with this module's marker set, and all three put back as they were after
    it, whatever happens inside."""
    previous = (
        getattr(settings, "file_insertion_enabled", True),
        getattr(settings, "raw_enabled", True),
    )
    outer = getattr(settings, _RESTRICTED_MARKER, None)
    settings.file_insertion_enabled = settings.raw_enabled = False
    setattr(settings, _RESTRICTED_MARKER, True)
    try:
        yield
    finally:
        settings.file_insertion_enabled, settings.raw_enabled = previous
        if outer is None:
            delattr(settings, _RESTRICTED_MARKER)
        else:
            setattr(settings, _RESTRICTED_MARKER, outer)


def _in_restricted_parse(settings: Any) -> bool:
    """Whether an imported need's content is being parsed restricted."""
    return bool(getattr(settings, _RESTRICTED_MARKER, False))


# the raw nodes myst-parser itself makes for ordinary Markdown, as ``(format, text)``:
# a hard line break and a task-list checkbox (disabled, or enabled by
# ``myst_enable_checkboxes``, whose text differs between myst-parser 4 and 5); measured
# with myst-parser 4.0.1 and 5.1.0. A restricted parse keeps them, matched exactly
_CHECKBOX = '<input class="task-list-item-checkbox"{} type="checkbox">'
_MYST_OWN_RAW = frozenset(
    {
        ("html", "<br />\n"),
        ("latex", "\\\\\n"),
        *(
            ("html", _CHECKBOX.format(checked + enabled))
            for checked in ("", ' checked="checked"')
            for enabled in (' disabled="disabled"', "", " ")
        ),
    }
)
# strikethrough, which a restricted parse keeps only as a pair: an ``<s>`` with a later
# ``</s>`` among the same parent's children, as myst-parser writes ``~~x~~``
_S_OPEN, _S_CLOSE = ("html", "<s>"), ("html", "</s>")


def _remove_raw(node: nodes.Element) -> int:
    """Remove the raw nodes a restricted parse still made, but for myst-parser's own
    output for ordinary Markdown: its HTML blocks and inline HTML never consult
    ``raw_enabled``.

    :return: How many were removed.
    """
    parents = {
        id(r.parent): r.parent for r in node.findall(nodes.raw) if r.parent is not None
    }
    raws: list[nodes.raw] = []
    for parent in parents.values():
        opened: list[nodes.raw] = []
        for raw in [c for c in parent.children if isinstance(c, nodes.raw)]:
            key = (raw.get("format"), raw.astext())
            if key == _S_OPEN:
                opened.append(raw)
            elif key == _S_CLOSE and opened:
                opened.pop()
            elif key not in _MYST_OWN_RAW:
                raws.append(raw)
        raws.extend(opened)
    for raw in raws:
        raw.parent.remove(raw)
    return len(raws)


def _written_in(state: RSTState, source: NeedItemSourceProtocol) -> str | None:
    """The file docutils gives for the line of the need's directive, made absolute.

    That is the file the need is written in, an included one included, or the source
    docutils gives other text (a docstring autodoc reads), where the source's ``lineno``
    is the line: the pair locates the need's node, and what is located at it (#2122).
    ``None`` where the need has no directive line in the parser's count (``add_need``
    at a line of its caller's own counting, which names no file), or the line is
    outside the input the state machine is parsing.
    """
    line = source.parser_lineno if isinstance(source, NeedItemSource) else None
    if not line:
        return None
    machine = state.state_machine
    # as in ``_host_content_anchor``: a nested machine covers only part of the page,
    # and a line outside its input would map to another line of it
    if isinstance(state, RSTState) and not (
        0 <= line - 1 - machine.input_offset < len(machine.input_lines or ())
    ):
        return None
    path, _ = machine.get_source_and_line(line)
    # docutils names an included file relative to the working directory (#2028)
    return os.path.abspath(path) if path else None


def _host_content_anchor(
    state: RSTState, input_offset: int, host_source: str, need_line: int | None
) -> tuple[str, int]:
    """Where the host's own ``nested_parse`` at ``input_offset`` reports its first line.

    :param input_offset: A 0-based line in the parser's line space (a directive's
        ``self.content_offset``, or its ``self.lineno - 1``).
    :param need_line: The need's own line, the anchor when ``input_offset`` is not a
        line of the input the state machine is parsing.
    :return: ``(source, 1-based line)``.
    """
    source: str | None = None
    line: int | None = None
    if isinstance(state, RSTState):
        # docutils: the offset is a line in the parser's own space, which ``rst_prolog``
        # and ``.. include::`` shift; the state machine maps it back to a file line.
        # The machine may be a nested one, covering only part of the page: a line
        # outside its input would map to another line of it (a negative index counts
        # from its end), so such a line is not mapped
        machine = state.state_machine
        input_lines = machine.input_lines or ()
        if 0 <= input_offset - machine.input_offset < len(input_lines):
            source, line = machine.get_source_and_line(input_offset + 1)
        else:
            return host_source, need_line or input_offset + 1
    else:
        # myst-parser's ``MockState.nested_parse`` offsets from the directive's own line,
        # which is what its state machine reports when asked for no line in particular
        source, line = state.state_machine.get_source_and_line()
        line = None if line is None else line + input_offset + 1
    return (str(source) if source else host_source), (
        line if line is not None else input_offset + 1
    )


def _declared_lines(content: str | StringList) -> list[str]:
    """The lines of content given in a declared markup: a file's lines are what ``\n``
    separates, not ``str.splitlines``, which also breaks on a form feed and the like;
    and a ``\r`` ending a line (CRLF text, or lines split from it on ``\n``) is not
    part of it."""
    return [
        line.removesuffix("\r")
        for line in (
            content if isinstance(content, StringList) else content.split("\n")
        )
    ]


def _page_lines(text: str | StringList | None) -> list[str]:
    """The lines the page's own parser reads a text in, as ``nested_parse`` is given
    them here: a ``StringList`` as it is, a string split by ``str.splitlines``."""
    if text is None:
        return []
    return list(text) if isinstance(text, StringList) else text.splitlines()


def _parse_declared_content(
    data: NeedItem,
    state: RSTState,
    content: str | StringList,
    content_offset: int,
    node: nodes.Element,
    *,
    parser: type[Parser],
    content_source: tuple[str, int] | None,
    host_source: str,
) -> None:
    """Parse a need's content in the markup of the ``MarkupContent`` it was given as."""
    lines = _declared_lines(content)
    if data["jinja_content"] or data["template"]:
        # rendered text exists in no file: anchor it at the need's own line, as the
        # pre/post template content is
        if isinstance(state, RSTState):
            source, first_line = _host_content_anchor(
                state, _template_parse_offset(data), host_source, data["lineno"]
            )
        else:
            # ``_template_parse_offset`` is a line of the page, while myst-parser's
            # nested parse offsets from the directive's line: the need's own line is
            # already the page line wanted
            source, first_line = host_source, data["lineno"] or 1
    elif content_source is not None:
        source, first_line = content_source
    else:
        source, first_line = _host_content_anchor(
            state, content_offset, host_source, data["lineno"]
        )
    parse_need_content(
        state, lines, parser=parser, source=source, first_line=first_line, node=node
    )


def _create_need_node(
    data: NeedItem,
    app: Sphinx,
    state: RSTState,
    content: str | StringList,
    *,
    authored: str,
    template_location: str | None = None,
    content_parser: type[Parser] | None = None,
    content_source: tuple[str, int] | None = None,
) -> list[nodes.Node]:
    """Create a Need node (and surrounding nodes) to be added to the document.

    Note, some additional data is added to the node once the whole document has been processed
    (see ``process_need_nodes()``).

    :param data: The full data entry for this node.
    :param app: The Sphinx application.
    :param state: The current parser state.
    :param content: The main content to be rendered inside the need.
        Note, this content my be different to ``data["content"]``,
        in that it may be a ``StringList`` type with source-mapping directly parsed from a directive.
    :param authored: The need's body before its templates were rendered.
    :param template_location: Where the need's template warnings are reported, if not at
        its document and line.
    :param content_parser: If given, the content is parsed by this parser (the one
        resolved for a ``MarkupContent``'s markup) rather than by ``state``.
    :param content_source: ``(path, first_line)`` of the content, used with ``content_parser``.
    """
    env = app.env
    source = env.doc2path(data["docname"]) if data["docname"] else None

    style_classes = ["need", f"need-{data['type'].lower()}"]
    if data["style"]:
        style_classes.append(data["style"])

    node_need = Need("", classes=style_classes, ids=[data["id"]], refid=data["id"])
    # the file the need is written in, with its line in that file (#2122); ``source``
    # stays the page, for the text parsed below
    node_need.source = _written_in(state, data.source) or source
    node_need.line = data["lineno"]
    # the document whose need this node renders: under ``-j N`` two documents read by
    # different workers can each create a need with the same id, and the merge keeps
    # only one of them, so ``format_need_nodes`` renders a node only if its need is
    # still recorded on the document the node was written in (#2087). ``node.source``
    # cannot say which document that is in general, and the name ``doctree-resolved``
    # passes is the root document's for ``singlehtml`` and ``latex``. The node is
    # replaced before any writer sees it, so the attribute reaches no output.
    node_need["docname"] = data["docname"]

    # the output of a hidden need's pre and post templates is not drawn, whichever way
    # the need is read (needs.json holds it)
    hidden = bool(data["hide"])
    page_route: ContentRoute = "rst" if isinstance(state, RSTState) else "myst"

    def look_through_hidden(
        lines: list[str],
        route: ContentRoute,
        *,
        on_page: bool,
        match_titles: bool,
    ) -> None:
        # a text of a hidden need ``needimport`` creates that a drawn one would parse
        # is looked through for the generative directives, and nothing else of it runs
        # (#2658): what is lost there is reported as a drawn need's content reports it
        if hidden and data["is_import"]:
            look_through(
                state,
                data["id"],
                lines,
                route,
                on_page=on_page,
                match_titles=match_titles,
            )

    if hidden and not hidden_needs_collapsed(NeedsSphinxConfig(env.config)):
        # ``needs_hidden_needs`` unset: the need is not read. Its node is still added to
        # the doctree, as a placeholder that is removed once the need is located (see
        # analyse_need_locations), so it has no ``parts`` from its content, no ``arch``,
        # no stored node and no anchor, and no need written inside it is created.
        # "collapsed" reads it in full, below, and draws it at write time.
        look_through_hidden(
            _page_lines(data.get("pre_content")),
            page_route,
            on_page=True,
            match_titles=True,
        )
        look_through_hidden(
            _page_lines(content)
            if content_parser is None
            else _declared_lines(content),
            page_route
            if content_parser is None
            else content_route(content_parser) or page_route,
            on_page=content_parser is None,
            match_titles=False,
        )
        look_through_hidden(
            _page_lines(data.get("post_content")),
            page_route,
            on_page=True,
            match_titles=True,
        )
        node_need["hidden"] = True
        return [node_need]

    return_nodes: list[nodes.Node] = []

    # an imported need's content, and the text its templates render (the record names
    # the template, and a template renders the record's fields), are the source's data:
    # parsed with docutils' file insertion and raw markup off when the project asks
    restricted = (
        data["is_import"] and NeedsSphinxConfig(env.config).import_restrict_content
    )
    removed = 0

    # the content of a need ``needimport`` creates, and the text its templates render,
    # run no generative directive, whatever the option (#1320): the need written inside
    # it is a record of the file, or nowhere
    def imported() -> AbstractContextManager[None]:
        if not data["is_import"]:
            return nullcontext()
        return imported_content(state.document.settings, data["id"])

    # what the need's templates wrote may name a file outside the page's root
    content_option: TemplateOption | None = (
        "template"
        if data["template"]
        else "jinja_content"
        if data["jinja_content"]
        else None
    )
    output: TemplateOutput | None = None
    # a picture's path counts from the page being read
    docname = env.temp_data.get("docname") or data["docname"]
    if docname and (content_option or data["pre_template"] or data["post_template"]):
        written = authored_text(authored, state)
        output = TemplateOutput(
            app,
            data,
            docname,
            written,
            included_images(written, getattr(state, "_renderer", None)),
            template_location or (data["docname"], data["lineno"]),
        )

    def judged(
        option: TemplateOption | None, node: nodes.Element
    ) -> AbstractContextManager[None]:
        if output is None or option is None:
            return nullcontext()
        return output.parsing(option, node)

    if not hidden and (pre_content := data.get("pre_content")):
        node = nodes.Element()
        with (
            _template_titles(state, node),
            _restricted_parse(state.document.settings) if restricted else nullcontext(),
            imported(),
            judged("pre_template", node),
        ):
            state.nested_parse(
                StringList(pre_content.splitlines(), source=source),
                _template_parse_offset(data),
                node,
                match_titles=True,
            )
        if restricted:
            removed += _remove_raw(node)
        return_nodes.extend(node.children)
    else:
        look_through_hidden(
            _page_lines(data.get("pre_content")),
            page_route,
            on_page=True,
            match_titles=True,
        )

    # Calculate target id, to be able to set a link back
    return_nodes.append(
        nodes.target("", "", ids=[data["id"]], refid=data["id"], anonymous="")
    )

    if data["lineno_content"]:
        content_offset = data["lineno_content"] - 1
    else:
        content_offset = _template_parse_offset(data)
    with (
        _restricted_parse(state.document.settings) if restricted else nullcontext(),
        imported(),
        judged(content_option, node_need),
    ):
        if content_parser is not None:
            _parse_declared_content(
                data,
                state,
                content,
                content_offset,
                node_need,
                parser=content_parser,
                content_source=content_source,
                host_source=str(source) if source else "",
            )
        elif isinstance(content, StringList):
            state.nested_parse(content, content_offset, node_need, match_titles=False)
        else:
            state.nested_parse(
                StringList(content.splitlines(), source=source),
                content_offset,
                node_need,
                match_titles=False,
            )
    if restricted:
        removed += _remove_raw(node_need)

    # Extract plantuml diagrams and store needumls with keys in arch, e.g. need_info['arch']['diagram']
    arch = {}
    node_need_needumls_without_key = []
    node_need_needumls_key_names = []
    for child in node_need.children:
        if isinstance(child, Needuml):
            needuml_id = child.rawsource
            if needuml := SphinxNeedsData(env).get_or_create_umls().get(needuml_id):
                try:
                    key_name = needuml["key"]
                    if key_name:
                        # check if key_name already exists in needs_info["arch"]
                        if key_name in node_need_needumls_key_names:
                            raise NeedumlException(
                                f"Inside need: {data['id']}, found duplicate Needuml option key name: {key_name}"
                            )
                        else:
                            arch[key_name] = needuml["content"]
                            node_need_needumls_key_names.append(key_name)
                    else:
                        node_need_needumls_without_key.append(needuml)
                except KeyError:
                    pass

    # only store the first needuml-node which has no key option under diagram
    if node_need_needumls_without_key:
        arch["diagram"] = node_need_needumls_without_key[0]["content"]

    data["arch"] = arch

    need_parts = find_parts(node_need)
    # the parts the need is given that its content does not mark are shown after it
    if (stated_parts := update_need_with_parts(env, data, need_parts)) is not None:
        node_need.append(stated_parts)

    SphinxNeedsData(env).set_need_node(data["id"], node_need)

    return_nodes.append(node_need)

    if not hidden and (post_content := data.get("post_content")):
        node = nodes.Element()
        with (
            _template_titles(state, node),
            _restricted_parse(state.document.settings) if restricted else nullcontext(),
            imported(),
            judged("post_template", node),
        ):
            state.nested_parse(
                StringList(post_content.splitlines(), source=source),
                _template_parse_offset(data),
                node,
                match_titles=True,
            )
        if restricted:
            removed += _remove_raw(node)
        return_nodes.extend(node.children)
    else:
        look_through_hidden(
            _page_lines(data.get("post_content")),
            page_route,
            on_page=True,
            match_titles=True,
        )

    if output is not None:
        output.report()

    if removed:
        # one warning per imported need, a need written inside its content counted in
        log_warning(
            logger,
            "Raw markup (an HTML block or inline HTML) removed from "
            f"imported need {data['id']!r} ({removed} node(s)): "
            "needs_import_restrict_content is on",
            "import_restrict",
            location=(data["docname"], data["lineno"]),
        )

    return return_nodes


def del_need(app: Sphinx, need_id: str) -> None:
    """
    Deletes an existing need.

    :param app: Sphinx application object.
    :param need_id: Sphinx need id.
    """
    data = SphinxNeedsData(app.env)
    if not data.has_need(need_id):
        log_warning(logger, f"Given need id {need_id} not exists!", "delete_need", None)
    else:
        data.remove_need(need_id)


def add_external_need(
    app: Sphinx,
    need_type: str,
    title: str | None = None,
    id: str | None = None,
    need_source: NeedItemSourceProtocol | None = None,
    external_url: str | None = None,
    external_css: str = "external_link",
    content: str = "",
    status: str | None = None,
    tags: str | list[str] | None = None,
    constraints: str | None = None,
    **kwargs: Any,
) -> list[nodes.Node]:
    """
    Adds an external need from an external source.
    This need does not have any representation in the current documentation project.
    However, it can be linked and filtered.
    It's reference will open a link to another, external  sphinx documentation project.

    It returns an empty list (without any nodes), so no nodes will be added to the document.

    :param app: Sphinx application object.
    :param need_type: Name of the need type to create.
    :param title: String as title.
    :param id: ID as string. If not given, a id will get generated. A namespaced id is
        built with ``ub_needs_exchange.join_id``: ``id=join_id(["SUP"], "REQ_1")`` is
        ``SUP::REQ_1``, the need ``REQ_1`` in the namespace ``SUP`` (with
        ``needs_namespaced_ids`` on); this function takes no namespace of its own.
    :param external_url: URL as string, which shall be used as link to the original need source
    :param content: Content as single string.
    :param status: Status as string.
    :param tags: A list of tags, or a comma separated string.
    :param constraints: constraints as single, comma separated string.
    :param external_css: CSS class name as string, which is set for the <a> tag.
    :param need_source: Where the need comes from, a
        :class:`~sphinx_needs.need_item.NeedItemSource`; given, it wins over
        ``external_url``.

        .. deprecated:: 9.2.0
           Any other object (one with the
           :class:`~sphinx_needs.need_item.NeedItemSourceProtocol` interface alone) is
           one ``DeprecationWarning`` at the calling line, and is refused from 10.0.

    :raises InvalidNeedException: If the need could not be added due to a validation issue.

    """
    _warn_protocol_source(need_source, "add_external_need")
    for fixed_key in ("docname", "lineno", "is_external"):
        if fixed_key in kwargs:
            kwargs.pop(fixed_key)
            # TODO Although it seems prudent to not silently ignore user input here,
            # raising an error here currently breaks some existing tests
            # raise ValueError(
            #     f"{fixed_key} is not allowed in kwargs for add_external_need"
            # )
    schema = SphinxNeedsData(app.env).get_schema()
    if "state" in kwargs and "state" not in {
        *schema.iter_extra_field_names(),
        *schema.iter_link_field_names(),
    }:
        # ``add_need``'s parser state, which an external need has none of: dropped as
        # before, but a field of the project of that name is a field (#2403)
        kwargs.pop("state")
    if kwargs.keys() & _deprecated_kwargs:
        # as ``add_need``, which this function called, warns of them
        warnings.warn(
            "deprecated key found in kwargs", DeprecationWarning, stacklevel=1
        )
        kwargs = {k: v for k, v in kwargs.items() if k not in _deprecated_kwargs}
    # a key naming one of ``add_need``'s other keywords is that keyword, as when this
    # function called it; the rest are the need's fields and links
    keywords = {k: kwargs.pop(k) for k in _ADD_NEED_KEYWORDS if k in kwargs}
    _, need_nodes = _create_need(
        app,
        None,
        _legacy_source(
            need_source,
            lineno_content=keywords.pop("lineno_content", None),
            is_import=keywords.pop("is_import", False),
            is_external=True,
            external_url=external_url,
        ),
        need_type,
        # TODO a title being None is not "type compatible" with other parts of the code base,
        # however, at present changing it to an empty string breaks some existing tests.
        title,  # ty: ignore[invalid-argument-type]
        values={"status": status, "tags": tags, "constraints": constraints, **kwargs},
        id=id,
        content=content,
        doctype=keywords.get("doctype"),
        jinja_content=keywords.get("jinja_content"),
        full_title=keywords.get("full_title"),
        allow_type_coercion=keywords.get("allow_type_coercion", True),
        parts=keywords.get("parts"),
        arch=keywords.get("arch"),
        signature=keywords.get("signature"),
        sections=keywords.get("sections"),
        external_css=external_css,
    )
    return need_nodes


_ADD_NEED_KEYWORDS = (
    "lineno_content",
    "is_import",
    "doctype",
    "jinja_content",
    "full_title",
    "allow_type_coercion",
    "parts",
    "arch",
    "signature",
    "sections",
)
"""The keywords of :func:`add_need` that :func:`add_external_need` takes from its
``**kwargs`` as keywords rather than as fields, as it did when it called
:func:`add_need`: those it does not name itself, and that are no field of the field
schema."""


def generate_need_id(
    app: Sphinx,
    need_type: str,
    title: str,
    content: str | StringList | MarkupContent = "",
    *,
    full_title: str | None = None,
) -> str:
    """Return the id :func:`create_need` (and :func:`add_need`) assigns to a need that
    is given no ``id``.

    The arguments are those of the same name given to :func:`create_need`, which
    derives the id with this same code: the type's ``prefix``, followed by a hash of
    ``full_title`` (if given, else ``title``), or of ``content`` when that is empty,
    shaped by :ref:`needs_id_from_title` and :ref:`needs_id_length`.
    An extension that creates needs can use it to find out, before it calls
    :func:`create_need`, whether a need with that id already exists.

    The id is not checked: :func:`create_need` may still refuse the need, for example
    because :ref:`needs_id_required` is set, the id does not match
    :ref:`needs_id_regex`, or a need with that id already exists.

    :param app: Sphinx application object.
    :param need_type: Name of the need type, as given to :func:`create_need`.
    :param title: Title of the need.
    :param content: Content of the need, either as a ``str``
        or a ``StringList``, as :func:`create_need` takes it.
    :param full_title: The untrimmed title, if ``title`` was trimmed: a string.
    :return: The generated id.
    :raises InvalidNeedException: If ``need_type`` is not a configured need type
        (type ``invalid_type``), or ``full_title`` is not a string (type
        ``invalid_value``), as :func:`create_need` raises it.
    """
    _check_full_title(full_title)
    needs_config = NeedsSphinxConfig(app.config)
    return _generate_need_id(
        needs_config,
        _get_need_type(needs_config, need_type)["prefix"],
        title,
        _content_text(content),
        full_title,
    )


def _content_text(content: str | StringList | MarkupContent) -> str:
    """A need's content as the text :func:`generate_need` is given, whether it came as
    a ``str``, a ``StringList``, or the ``text`` of a ``MarkupContent``."""
    if isinstance(content, MarkupContent):
        content = content.text
    return "\n".join(content) if isinstance(content, StringList) else content


def _get_need_type(needs_config: NeedsSphinxConfig, need_type: str) -> NeedType:
    """The configuration of a need type, by its directive name.

    :raises InvalidNeedException: If the type is not configured.
    """
    configured_need_types = {ntype["directive"]: ntype for ntype in needs_config.types}
    if not (need_type_data := configured_need_types.get(need_type)):
        raise InvalidNeedException("invalid_type", f"Unknown need type {need_type!r}.")
    return need_type_data


def _generate_need_id(
    needs_config: NeedsSphinxConfig,
    type_prefix: str,
    title: str,
    content: str,
    full_title: str | None,
) -> str:
    """The id of a need given no ``id``: the one derivation behind both
    :func:`generate_need` and :func:`generate_need_id`."""
    return _make_hashed_id(
        type_prefix,
        title if full_title is None else full_title,
        content,
        needs_config,
    )


def _make_hashed_id(
    type_prefix: str, full_title: str, content: str, config: NeedsSphinxConfig
) -> str:
    """Create an ID based on the type and title of the need.

    Private. Kept for the published sibling packages, which import it
    (sphinx-codelinks 2.0.x; sphinx-test-reports up to 3.0.x, including its uncapped
    1.x and 2.0.0); removed in 10.0. New code calls :func:`generate_need_id`.
    """
    hashable_content = full_title or content
    hashed = hashlib.sha1(hashable_content.encode("UTF-8")).hexdigest().upper()
    if config.id_from_title:
        hashed = full_title.upper().replace(" ", "_") + "_" + hashed
    return f"{type_prefix}{hashed[: config.id_length]}"


def _copy_links(
    links: dict[str, LinksLiteralValue | LinksFunctionArray | None],
    schema: TypeFieldsSchema,
) -> None:
    """Implement 'copy' logic for links, on the schema of the need's type.

    The link types copied are :meth:`~.FieldsSchema.copying_link_types`: nothing is
    copied into a derived ``links``, which holds what its rule computes, nor from a
    derived link type, whose ``copy`` is refused at load.
    """
    if "links" not in links:
        return  # should not happen, but be defensive
    copy_links: list[
        NeedLink | DynamicFunctionParsed | VariantFunctionParsed | VariantDataParsed
    ] = []
    for name in schema.copying_link_types():
        other = links[name]
        if isinstance(other, LinksLiteralValue | LinksFunctionArray):
            copy_links.extend(other.value)
    if any(
        isinstance(
            li, DynamicFunctionParsed | VariantFunctionParsed | VariantDataParsed
        )
        for li in copy_links
    ):
        if links["links"] is None:
            links["links"] = LinksFunctionArray(tuple(copy_links))
        else:
            links["links"] = LinksFunctionArray(
                tuple(links["links"].value) + tuple(copy_links)
            )
    else:
        copy_links_literal = [li for li in copy_links if isinstance(li, NeedLink)]
        if links["links"] is None:
            links["links"] = LinksLiteralValue(copy_links_literal)
        elif isinstance(links["links"], LinksLiteralValue):
            links["links"].value.extend(copy_links_literal)
        else:
            links["links"] = LinksFunctionArray(
                tuple(links["links"].value) + tuple(copy_links_literal)
            )


class DefaultContextData(TypedDict):
    config: NeedsSphinxConfig
    core: PredicateContextData
    extras: dict[str, AllowedTypes | None]
    links: dict[str, list[str]]
    location: tuple[str | None, int | None] | None


_PredicateValue = TypeVar("_PredicateValue")


def _match_predicate_default(
    predicate_defaults: Sequence[tuple[str, _PredicateValue]],
    config_name: str,
    field_name: str,
    config: NeedsSphinxConfig,
    core: PredicateContextData,
    extras: dict[str, AllowedTypes | None],
    links: dict[str, list[str]],
    location: tuple[str | None, int | None] | None,
) -> _PredicateValue | None:
    """Return the value of the first predicate that matches this need, if any.

    A predicate that cannot be evaluated is reported and skipped:
    it used to raise out of the need's creation and end the whole build with a
    traceback, so a single mistake in the configuration cost the project every need.
    The remaining predicates are still evaluated, and if none of them matches then
    the caller falls back to the plain ``default``, exactly as an unmatched
    predicate has always done.
    """
    for predicate, value in predicate_defaults:
        try:
            matched = apply_default_predicate(predicate, config, core, extras, links)
        except NeedsInvalidFilter as err:
            # once=True: a configuration mistake that breaks the expression outright
            # would otherwise be repeated for every need in the project. The dedup
            # key is the whole message, so a predicate that fails only for SOME
            # needs, or for different reasons on different needs, is still reported
            # once per distinct error -- evaluability is data-dependent, which is
            # why the predicate must keep being evaluated per need rather than
            # being marked broken and skipped wholesale.
            log_warning(
                logger,
                f"{config_name}[{field_name!r}]['predicates']: {err} "
                "The predicate is skipped.",
                "config",
                location,
                once=True,
            )
            continue
        if matched:
            return value
    return None


def _get_field_default(
    scheme: FieldSchema | None,
    config: NeedsSphinxConfig,
    core: PredicateContextData,
    extras: dict[str, AllowedTypes | None],
    links: dict[str, list[str]],
    location: tuple[str | None, int | None] | None,
) -> FieldLiteralValue | FieldFunctionArray | None:
    if scheme is None:
        return None  # TODO except (and catch upstream)
    # TODO if we stored default lists as tuples we could avoid the deepcopy here
    if (
        value := _match_predicate_default(
            scheme.predicate_defaults,
            "needs_fields",
            scheme.name,
            config,
            core,
            extras,
            links,
            location,
        )
    ) is not None:
        return deepcopy(value)
    if scheme.default is not None:
        return deepcopy(scheme.default)
    return None


def _get_links_default(
    scheme: LinkSchema | None,
    config: NeedsSphinxConfig,
    core: PredicateContextData,
    extras: dict[str, AllowedTypes | None],
    links: dict[str, list[str]],
    location: tuple[str | None, int | None] | None,
) -> LinksLiteralValue | LinksFunctionArray | None:
    if scheme is None:
        return None  # TODO except (and catch upstream)
    if (
        value := _match_predicate_default(
            scheme.predicate_defaults,
            "needs_links",
            scheme.name,
            config,
            core,
            extras,
            links,
            location,
        )
    ) is not None:
        return _own_links(value)
    if scheme.default is not None:
        return _own_links(scheme.default)
    return None


def _own_links(
    value: LinksLiteralValue | LinksFunctionArray,
) -> LinksLiteralValue | LinksFunctionArray:
    """A link type's stored default, as one need's own value.

    A literal's list is the one thing a need changes (:func:`_copy_links` extends
    ``links`` in place), so each need takes a new list of the same links: a
    :class:`.NeedLink` is frozen and holds strings, and is shared as it is. Copying each
    one deeply, for every link type of every need, was most of the time a project with
    hundreds of link types spent creating its needs. A function array is still copied
    deeply: it is frozen, but a dynamic function's list argument is handed to the
    function as it is, and the function may change it.
    """
    if isinstance(value, LinksLiteralValue):
        return LinksLiteralValue(list(value.value))
    return deepcopy(value)


def get_needs_view(app: Sphinx) -> NeedsView:
    """Return a read-only view of all resolved needs.

    .. important:: this should only be called within the write phase,
        after the needs have been fully collected.
        If not already done, this will ensure all needs are resolved
        (e.g. back links have been computed etc),
        and, during a build, lock the data against further modification until the
        build has finished.

    Each build post-processes a copy of the needs as read, once, and this returns the
    view of that copy: on every later call of the build, in a ``build-finished``
    handler of any priority, and once ``app.build()`` has returned. A need created or
    removed after the build (:func:`create_need`, :func:`del_need`) drops that view, as
    does a call of ``SphinxNeedsData.get_needs_mutable()`` then (a lookup included): the
    next call post-processes once more, a new need with the others, so a need it links
    to lists its back link (and the warnings of the post-processing are logged again).
    After a build that post-processed nothing (it failed before, or Sphinx 7 wrote
    nothing because no document was out of date), the first such call post-processes
    the needs once, and the application can still be built again. The next build of
    the application, in the same process or in a new one over the environment it
    pickled, post-processes once more, from the needs as read, never over what an
    earlier build made of them.

    .. versionchanged:: 9.5.0

        A call after the build had finished post-processed the needs a second time,
        logging their warnings again and applying a ``needextend``'s ``+`` options
        again. A second build of the same application filtered with the view of its
        first build, and post-processed the needs that build had left post-processed.
    """
    return SphinxNeedsData(app.env).get_needs_view()
