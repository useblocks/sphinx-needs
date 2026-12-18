"""Convert the generated JSON file created by CodeLinks analyse to need-extend in RST."""

from collections import deque
from dataclasses import dataclass, field, fields
from os import linesep
from string import Template
from typing import Any, NotRequired, TypedDict, cast

from sphinx_codelinks.analyse.models import MarkedContentType, SourceMap

# jsonschema is imported in each `check_schema`, where a configuration is checked, and not
# here: it is a third of what importing the analysis layer costs, and a process that only
# analyses (the libclang audit's children, `codelinks --help`) checks nothing

NEEDEXTEND_TEMPLATE = Template(""".. needextend:: $need_id
   :$remote_url_field: $remote_url

""")


@dataclass
class MarkedContentSchema:
    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    filepath: str = field(
        metadata={"schema": {"type": "string"}},
    )
    """filepath where the marked content is located."""

    remote_url: str | None = field(metadata={"schema": {"type": ["string", "null"]}})
    """remote url which can be directed to the the marked content."""

    source_map: SourceMap = field(
        metadata={
            "schema": {
                "type": "object",
                "properties": {
                    "start": {
                        "type": "object",
                        "properties": {
                            "row": {"type": "integer"},
                            "column": {"type": "integer"},
                        },
                        "required": ["row", "column"],
                    },
                    "end": {
                        "type": "object",
                        "properties": {
                            "row": {"type": "integer"},
                            "column": {"type": "integer"},
                        },
                        "required": ["row", "column"],
                    },
                },
                "required": ["start", "end"],
                "additionalProperties": False,
            }
        }
    )
    """Coordinate of the marked content in a file"""

    tagged_scope: str | None = field(metadata={"schema": {"type": ["string", "null"]}})
    """The scoped tagged by the marked content"""

    type: MarkedContentType = field(
        metadata={
            "schema": {
                "type": "string",
                "enum": [key.value for key in MarkedContentType],
            }
        }
    )
    """Type of the marked content."""

    marker: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """Marker of the marked content."""

    need_ids: list[str] | None = field(
        default=None,
        metadata={"schema": {"type": ["array", "null"], "items": {"type": "string"}}},
    )
    """Need id refs which is associated to the need items in the documentation."""
    need: dict[str, str | list[str]] | None = field(
        default=None,
        metadata={
            "schema": {
                "type": ["object", "null"],
                "properties": {"title": {"type": "string"}, "id": {"type": "string"}},
                "required": ["title", "id"],
                "additionalProperties": True,
            }
        },
    )
    """Definition of a need item"""

    markup: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The markup tag of a multi-line need."""

    source: dict[str, Any] | None = field(
        default=None, metadata={"schema": {"type": ["object", "null"]}}
    )
    """Where a multi-line need is (root-relative path, lines, columns)."""

    scope: dict[str, Any] | None = field(
        default=None, metadata={"schema": {"type": ["object", "null"]}}
    )
    """The entity the marker is attached to (kind, lines, language, name and its parts,
    mechanism)."""

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return cast(dict[str, Any], _field.metadata["schema"])
        return None

    def check_schema(self) -> list[str]:
        from jsonschema import ValidationError, validate

        errors = []
        for _field_name in self.field_names():
            schema = self.get_schema(_field_name)
            if schema is None:
                # no schema to check against; `validate` would raise TypeError
                continue
            value = getattr(self, _field_name)
            try:
                validate(
                    instance=value,
                    schema=schema,
                )
            except ValidationError as e:
                errors.append(
                    f"Schema validation error in field '{_field_name}': {e.message}"
                )
        return errors

    def check_conditional_required_fields(self) -> list[str]:
        errors = []
        if self.type == MarkedContentType.need.value and not self.need:
            errors.append(
                "Need definition is required for marked content of type 'need'"
            )
        elif self.type == MarkedContentType.need_id_refs.value:
            if not self.marker:
                errors.append(
                    "Marker is required for marked content of type 'need_id_refs'"
                )
            if not self.need_ids:
                errors.append(
                    "Need id refs are required for marked content of type 'need_id_refs'"
                )
        elif self.type == MarkedContentType.need.value and not self.need_ids:
            errors.append(
                "Need id refs are required for marked content of type 'need_id_refs'"
            )
        elif self.type == MarkedContentType.multiline_need.value and not self.need:
            errors.append(
                "Need definition is required for marked content of type 'multiline-need'"
            )
        return errors

    def check_loaded_objs(self) -> list[str]:
        return self.check_schema() + self.check_conditional_required_fields()


class MarkedObjType(TypedDict):
    filepath: str
    remote_url: str | None
    source_map: SourceMap
    tagged_scope: str | None
    type: MarkedContentType
    need_ids: list[str] | None
    need: dict[str, str | list[str]] | None
    markup: NotRequired[str | None]
    source: NotRequired[dict[str, Any] | None]
    scope: NotRequired[dict[str, Any] | None]


def convert_marked_content(
    marked_objs: list[MarkedObjType],
    remote_url_field: str = "remote-url",
    title: str | None = None,
) -> tuple[list[str], list[str]]:
    """Convert marked objects extracted by analyse CLI to needextend in RST.

    Only the ``@need-ids:`` references are converted: one-line and multi-line needs
    are ignored, as they always were.
    """
    errors = []
    needextend_texts: list[str] = []
    intersted_objs = [
        obj
        for obj in marked_objs
        if obj["type"] == MarkedContentType.need_id_refs.value
    ]

    for obj in intersted_objs:
        try:
            schema = MarkedContentSchema(**obj)
        except TypeError as e:
            errors.append(str(e))
            continue
        obj_errors: deque[str] = deque()
        obj_errors.extend(schema.check_schema())
        obj_errors.extend(schema.check_conditional_required_fields())
        if obj_errors:
            obj_errors.appendleft(f"{obj} has the following errors:")
            errors.extend(list(obj_errors))

    if errors:
        return needextend_texts, errors

    # handle N:1 mapping of need_id and remote_url
    id_urls: dict[str, list[str]] = {}
    for obj in intersted_objs:
        if obj["type"] == MarkedContentType.need_id_refs.value and obj["need_ids"]:
            for need_id in obj["need_ids"]:
                if need_id not in id_urls:
                    id_urls[need_id] = []
                if obj["remote_url"]:
                    id_urls[need_id].append(obj["remote_url"])

    if title:
        needextend_texts.append(f"{title}{linesep}{'=' * len(title)}{linesep}{linesep}")

    for id, urls in id_urls.items():
        # Connect urls with comma, if there are multiple urls
        if not urls:
            continue
        remote_url = ",".join(urls)
        needextend_text = NEEDEXTEND_TEMPLATE.safe_substitute(
            need_id=id,
            remote_url_field=remote_url_field,
            remote_url=remote_url,
        )
        needextend_texts.append(needextend_text)

    return needextend_texts, errors
