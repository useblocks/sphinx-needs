from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from docutils.nodes import Node
from sphinx import version_info
from sphinx.util import logging
from sphinx.util.logging import SphinxLoggerAdapter

if TYPE_CHECKING:
    from sphinx.application import Sphinx
    from sphinx.config import Config


def get_logger(name: str) -> SphinxLoggerAdapter:
    return logging.getLogger(name)


# --- Sphinx 7 only; remove with the Sphinx 8 floor -----------------------------------
# Sphinx renders a warning's ``[type.subtype]`` itself when ``show_warning_types`` is on
# (its default from 8.0). Before 8.0 the helpers below append it where Sphinx will not.
_sphinx_renders_types = version_info >= (8,)


def configure_warning_types(_app: Sphinx, config: Config) -> None:
    global _sphinx_renders_types
    _sphinx_renders_types = version_info >= (8,) or bool(config.show_warning_types)


# ------------------------------------------------------------------------------------


# keep below 2 dicts sorted to spot missing items
WarningSubTypes = Literal[
    "beta",
    "card_layout",
    "choose",
    "config",
    "constraint",
    "create_need",
    "delete_need",
    "deprecated",
    "derive_authored",
    "derive_cycle",
    "derive_dense",
    "derive_invalid",
    "derive_scope",
    "derive_unique",
    "diagram_scale",
    "directive",
    "directive_name_clash",
    "duplicate_id",
    "duplicate_part_id",
    "dynamic_function",
    "external_link_outgoing",
    "external_link_target_type",
    "external_needs",
    "filter_func",
    "filter",
    "filter_type",
    "github",
    "id_namespace",
    "if",
    "import_doctype",
    "import_namespace",
    "import_need",
    "import_nested",
    "import_restrict",
    "json_load",
    "layout",
    "layout_unknown",
    "link_condition_failed",
    "link_condition_invalid",
    "link_outgoing",
    "link_ref",
    "link_target_type",
    "link_text",
    "load_external_need",
    "load_service_need",
    "max_items",
    "mistyped_external_values",
    "mistyped_import_values",
    "mpl",
    "namespaced_ids_off",
    "needextend",
    "needextract",
    "needflow",
    "needgantt",
    "needimport",
    "needreport",
    "needsequence",
    "needuml",
    "option_name_underscore",
    "parent_needs",
    "part",
    "string_link",
    "template_missing",
    "template_output_reads_file",
    "template_render",
    "template_syntax",
    "template_undefined",
    "template_unresolved",
    "title",
    "type_conflict",
    "type_inherits",
    "type_near_name",
    "type_widening",
    "uml",
    "unclosed_function",
    "undeclared_for_type",
    "unknown_external_keys",
    "unknown_import_keys",
    "unknown_part_keys",
    "variant",
    "variant_data_location",
    "variants_unknown_key",
    "views_include_parts",
    "warnings",
]

WarningSubTypeDescription: dict[WarningSubTypes, str] = {
    "beta": "Beta feature, subject to change",
    "card_layout": "Invalid ``needs_card_layouts`` specification",
    "choose": "Error in processing choose/when/otherwise directive",
    "config": "Invalid configuration",
    "constraint": "Constraint violation",
    "create_need": "Creation of a need from directive failed",
    "delete_need": "Deletion of a need failed",
    "deprecated": "Deprecated feature",
    "derive_authored": "A derived field is set in a need or by a needextend; the value is ignored",
    "derive_cycle": "A dynamic function or variant is on a cycle of computed values; the field is not computed",
    "derive_dense": "A link type's derive rule, or its link-valued dynamic functions, store more links than needs_derive_max_links_per_need per need of the project",
    "derive_invalid": "A derive rule of needs_fields or needs_links cannot be read, or a default is given beside it",
    "derive_scope": "A dynamic function, variant or needextend filter reads a value that cannot be computed before it",
    "derive_unique": 'A derived copy with select = "unique" finds several needs that set the field; the lowest id is copied',
    "diagram_scale": "Failed to process diagram scale option",
    "directive": "Error in processing a need directive",
    "directive_name_clash": "A need type's directive name is another directive's too, and needs_directive_name does not say which one the bare name is",
    "duplicate_id": "Duplicate need ID found when merging needs from parallel processes",
    "duplicate_part_id": "Duplicate part ID found when parsing need content",
    "dynamic_function": "Failed to load/execute dynamic function",
    "external_link_outgoing": "Unknown outgoing link in external need",
    "external_link_target_type": "A link of an external need points to a need of a type its link type's target_types does not accept",
    "external_needs": "An external needs source cannot be read, or what it holds is reported",
    "filter_func": "Error loading needs filter function",
    "filter": "Error processing needs filter",
    "filter_type": "A filter's c.is_a names no need type, so it selects no need",
    "github": "Error in processing GitHub service directive",
    "id_namespace": "A need id contains '::' but is not a namespaced id; it is read as a plain id",
    "if": "Error in processing if directive",
    "import_doctype": "Imported need content declares a doctype the project cannot parse; parsed as the page's markup",
    "import_namespace": "An import under a namespace holds ids that cannot be joined to it; they are imported as plain ids, with the namespace's prefix, outside the namespace",
    "import_need": "Failed to import a need",
    "import_nested": "A generative directive in an imported need's content is not run: a need directive whose id is no record of the file, or another generative directive",
    "import_restrict": "Raw markup removed from an imported need under needs_import_restrict_content",
    "layout": "Error occurred during layout rendering of a need",
    "layout_unknown": "A layout a need names, or a view asks for it, is not defined; the default layout is used instead",
    "link_condition_failed": "Link condition not satisfied by targeted need",
    "link_condition_invalid": "Link condition has invalid filter syntax",
    "link_outgoing": "Unknown outgoing link in standard need",
    "link_ref": "Need could not be referenced",
    "link_target_type": "A link points to a need of a type its link type's target_types does not accept",
    "link_text": "Reference text could not be generated",
    "load_external_need": "Failed to load an external need",
    "load_service_need": "Failed to load a service need",
    "max_items": "View truncated by a max_items limit",
    "mistyped_external_values": "Unexpected value types found in external need data",
    "mistyped_import_values": "Unexpected value types found in imported need data",
    "mpl": "Matplotlib required but not installed",
    "namespaced_ids_off": "A filter reads c.id.ns, c.id.local or c.in_namespace(), or an import gives its needs a namespace, while needs_namespaced_ids is off, when every id is plain",
    "needextend": "Error processing needextend directive",
    "needextract": "Error processing needextract directive",
    "needflow": "Error processing needflow directive",
    "needgantt": "Error processing needgantt directive",
    "needimport": "Error processing needimport directive",
    "needreport": "Error processing needreport directive",
    "needsequence": "Error processing needsequence directive",
    "needuml": "Error processing needuml/needarch directive",
    "option_name_underscore": "A field or link type has a name ending in '_', which reStructuredText may read as a reference in an option name; it is declared all the same",
    "parent_needs": "A need is given a parent other than the need it is written in (or a needextend would remove that one), more than one parent, or is its own ancestor; the need it is written in, or the first parent as written, is kept",
    "part": "Error processing need part",
    "string_link": "Invalid ``needs_string_links`` configuration",
    "template_missing": "A need's template file (or its template folder) does not exist; the need is created, the template's output is empty",
    "template_output_reads_file": "The output of a need's template names an image or a download outside the source directory (or the mount of its page); it is published, which Sphinx-Needs 10.0 will not do",
    "template_render": "A need's template fails while it is rendered; the need is created, the template's output is empty",
    "template_syntax": "A need's template (or its ``jinja_content``) cannot be parsed; the need is created, the template's output is empty",
    "template_undefined": "A need's template (or its ``jinja_content``) uses an undefined value, which renders empty",
    "template_unresolved": "A need's template reads a field whose dynamic function, variant or derived value is resolved only after the template is rendered; it renders as the unset value",
    "title": "Error creating need title",
    "type_conflict": "A need type's declaration of a field or link type cannot be applied to it; the declaration is ignored",
    "type_inherits": "A need type's inherits names no need type, or is on a cycle; it is ignored and the type has no parent",
    "type_near_name": "A field or link type declared on need types alone has a name close to that of a declared field or link type; it is declared all the same",
    "type_widening": "A need type's declaration of a field or link type widens the declaration it inherits; the declaration is ignored",
    "uml": "Error in processing of UML diagram",
    "unclosed_function": "A value opens a dynamic function, variant function or variant data reference (``[[``, ``<<``, ``<{``) that it does not close; the value is kept as text",
    "undeclared_for_type": "A field or link type is set on a need of a need type that does not declare it; the value is ignored",
    "unknown_external_keys": "Unknown keys found in external need data",
    "unknown_import_keys": "Unknown keys found in imported need data",
    "unknown_part_keys": "Unknown keys found in need part data",
    "variant": "Error processing variant in need field",
    "variant_data_location": "Variant data set in both ``[variants]`` and ``[needs]``; the ``[needs]`` keys are ignored",
    "variants_unknown_key": "Unknown key in the ``[variants]`` table",
    "views_include_parts": "While needs_views_include_parts is unset, a view, chart line or cell, or need_count whose filter selects need parts, or a needflow that will draw links to parts to the parts' needs: from 10.0 a view's filter selects needs only",
    "warnings": "Need warning check failed for one or more needs",
}


def log_warning(
    logger: SphinxLoggerAdapter,
    message: str,
    subtype: WarningSubTypes,
    /,
    location: str | tuple[str | None, int | None] | Node | None,
    *,
    color: str | None = None,
    once: bool = False,
    type: str = "needs",
) -> None:
    if not _sphinx_renders_types:
        message += f" [{type}.{subtype}]"

    logger.warning(
        message,
        type=type,
        subtype=subtype,
        location=location,
        color=color,
        once=once,
    )


def log_error(
    logger: SphinxLoggerAdapter,
    message: str,
    subtype: WarningSubTypes,
    /,
    location: str | tuple[str | None, int | None] | Node | None,
    *,
    color: str | None = None,
    once: bool = False,
    type: str = "needs",
) -> None:
    if not _sphinx_renders_types:
        message += f" [{type}.{subtype}]"

    logger.error(
        message,
        type=type,
        subtype=subtype,
        location=location,
        color=color,
        once=once,
    )
