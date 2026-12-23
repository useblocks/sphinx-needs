import re
import string
from collections import deque
from collections.abc import Collection
from dataclasses import MISSING, dataclass, field, fields, replace
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypedDict, cast

from sphinx_codelinks.source_discover.config import (
    CommentType,
    SourceDiscoverConfig,
    SourceDiscoverSectionConfigType,
    resolve_comment_type,
)
from sphinx_codelinks.source_discover.source_discover import SourceDiscover
from ub_project import ProjectConfigError, anchor, load_project, select_table

# jsonschema is imported in each `check_schema`, where a configuration is checked, and not
# here: it is a third of what importing the analysis layer costs, and a process that only
# analyses (the libclang audit's children, `codelinks --help`) checks nothing

if TYPE_CHECKING:
    # annotations only: importing Sphinx here would load it in every process that reads
    # a configuration, the CLI and the libclang engine's included
    from sphinx.application import Sphinx
    from sphinx.config import Config as _SphinxConfig

UNIX_NEWLINE = "\n"


COMMENT_MARKERS = {
    # @Support C and C++ style comments, IMPL_C_1, impl, [FE_C_SUPPORT, FE_CPP]
    CommentType.cpp: ["//", "/*"],
    # @Support Python style comments, IMPL_PY_1, impl, [FE_PY]
    CommentType.python: ["#"],
    CommentType.cs: ["//", "/*", "///"],
    # @Support Go style comments, IMPL_GO_2, impl, [FE_GO]
    CommentType.go: ["//", "/*"],
}
ESCAPE = "\\"

# Default C/C++ standard for the standalone/defines parse path when no
# compile_commands.json entry supplies one.
DEFAULT_CPP_STD = "c++17"

# The standard a file outside every compilation-database entry is read with when it is
# read as C beside a C++ ``std`` (``c_std``).
DEFAULT_C_STD = "c17"

#: The values of ``header_language``: the language of a file outside every
#: compilation-database entry whose suffix names none (a ``.h`` header).
HEADER_LANGUAGES: tuple[str, ...] = ("c", "c++")
DEFAULT_HEADER_LANGUAGE = "c++"


class CommentCategory(str, Enum):  # noqa: UP042  # StrEnum changes str(member), which reaches CLI warnings and error messages
    comment = "comment"
    docstring = "expression_statement"


class NeedIdRefsMarkerType(TypedDict):
    """A reference marker given as a table: its text and the field its URLs go to."""

    marker: str
    field: str


class NeedIdRefsConfigType(TypedDict):
    markers: list[str | NeedIdRefsMarkerType]


MARKER_TABLE_KEYS: tuple[str, ...] = ("marker", "field")
"""The keys of a reference marker given as a table, every one required."""


def _marker_table(index: int, entry: dict[Any, Any]) -> tuple[str, str]:
    """The ``(marker, field)`` of the marker table at ``markers[index]``.

    :raises TypeError: If the table lacks a key, has another key, its ``marker`` is not
        a non-empty string or its ``field`` not a string.
    """
    where = f"markers[{index}]"
    unknown = [key for key in entry if key not in MARKER_TABLE_KEYS]
    if unknown:
        names = ", ".join(repr(key) for key in unknown)
        raise TypeError(
            f"{where}: unknown key {names}; a marker table takes 'marker' and 'field'"
        )
    missing = [key for key in MARKER_TABLE_KEYS if key not in entry]
    if missing:
        names = " and ".join(repr(key) for key in missing)
        raise TypeError(
            f"{where}: missing {names}; a marker table takes 'marker' and 'field'"
        )
    marker, field_name = entry["marker"], entry["field"]
    if not isinstance(marker, str) or not marker:
        raise TypeError(f"{where}: 'marker' must be a non-empty string")
    if not isinstance(field_name, str):
        raise TypeError(f"{where}: 'field' must be a string")
    return marker, field_name


@dataclass
class NeedIdRefsConfig:
    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    markers: list[str] = field(
        default_factory=lambda: ["@need-ids:"],
        metadata={
            "schema": {
                "type": "array",
                "items": {
                    "anyOf": [
                        {"type": "string"},
                        {
                            "type": "object",
                            "properties": {
                                "marker": {"type": "string", "minLength": 1},
                                "field": {"type": "string"},
                            },
                            "required": list(MARKER_TABLE_KEYS),
                            "additionalProperties": False,
                        },
                    ]
                },
            }
        },
    )
    """The markers to extract need ids from.

    Each entry is a marker string, whose references go to the project's
    ``ref_url_field``, or a table ``{"marker": ..., "field": ...}``, whose references go
    to ``field`` instead (``""``: to no field). Once constructed, this is the list of
    the marker texts, and :attr:`fields` holds the tables' fields.
    """
    fields: dict[str, str] = field(default_factory=dict, init=False)
    """Each marker given as a table, mapped to its field (resolved from ``markers``)."""

    def __post_init__(self) -> None:
        """Split the marker tables of ``markers`` into their texts and :attr:`fields`.

        :raises TypeError: For a malformed marker table (see :func:`_marker_table`).
        """
        if not isinstance(self.markers, list):
            return  # reported by check_schema
        texts: list[str] = []
        for index, entry in enumerate(self.markers):
            if isinstance(entry, dict):
                marker, field_name = _marker_table(index, entry)
                texts.append(marker)
                self.fields.setdefault(marker, field_name)
            else:
                texts.append(entry)
        self.markers = texts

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


class MultilineNeedsConfigType(TypedDict, total=False):
    start_sequence: str
    end_sequence: str
    default_markup: str
    markups: dict[str, str]


DEFAULT_MARKUPS: dict[str, str] = {"rst": ".rst", "md": ".md"}
"""The default ``markups`` table: markup tag -> the ``doctype`` suffix of the need."""


@dataclass
class MultilineNeedsConfig:
    """The markers and markups of multi-line needs (``[analyse.multiline_needs]``)."""

    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    start_sequence: str = field(
        default="@need", metadata={"schema": {"type": "string", "minLength": 1}}
    )
    """The word that opens a multi-line need, at the start of its line."""
    end_sequence: str = field(
        default="@endneed", metadata={"schema": {"type": "string", "minLength": 1}}
    )
    """The word that closes a multi-line need, alone on its line."""
    default_markup: str = field(
        default="rst", metadata={"schema": {"type": "string", "minLength": 1}}
    )
    """The markup tag of a block whose open line names none; a key of ``markups``."""
    markups: dict[str, str] = field(
        default_factory=lambda: dict(DEFAULT_MARKUPS),
        metadata={
            "schema": {
                "type": "object",
                "additionalProperties": {"type": "string", "minLength": 1},
                "minProperties": 1,
            }
        },
    )
    """Markup tag -> the ``doctype`` suffix the need's content is parsed with. Not
    checked against any parser: the consumer decides what it can parse."""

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

    def check_fields_configuration(self) -> list[str]:
        errors = self.check_schema()
        if self.start_sequence == self.end_sequence:
            errors.append("start_sequence and end_sequence cannot be the same.")
        if isinstance(self.markups, dict) and self.default_markup not in self.markups:
            errors.append(
                f"default_markup {self.default_markup!r} is not a key of markups "
                f"({', '.join(repr(tag) for tag in sorted(self.markups))})."
            )
        return errors


@dataclass
class PreprocessorConfig:
    """Opt-in libclang engine config. Presence => libclang engine for C/C++."""

    compile_commands: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """Explicit path to compile_commands.json. If None, walk-up auto-discovery."""

    defines: list[str] = field(
        default_factory=list,
        metadata={"schema": {"type": "array", "items": {"type": "string"}}},
    )
    """Fallback -D defines applied globally when no compile_commands.json applies."""

    includes: list[Path] = field(
        default_factory=list,
        metadata={"schema": {"type": "array", "items": {"type": "string"}}},
    )
    """Fallback -I include dirs for the defines path."""

    std: str = field(
        default=DEFAULT_CPP_STD,
        metadata={"schema": {"type": "string"}},
    )
    """C/C++ standard for a file outside every compilation-database entry (e.g.
    ``c++17``, ``c++20``, ``c11``). A C++ standard (``c++…``, ``gnu++…``) is the one a
    file read as C++ is read with, and such a file is read in the language its suffix
    names (``c_std``, ``header_language``); a C standard reads every such file as C with
    it. Files resolved from a ``compile_commands.json`` entry use that entry's own
    ``-x`` and ``-std`` instead."""

    c_std: str = field(
        default=DEFAULT_C_STD,
        metadata={"schema": {"type": "string"}},
    )
    """The C standard (``c17``, ``c11``, ``gnu99``) a file outside every
    compilation-database entry is read with when it is read as C beside a C++ ``std``:
    a ``.c`` file, and a header when ``header_language`` is ``c``. With a C ``std``, that
    ``std`` is used and this changes nothing."""

    header_language: str = field(
        default=DEFAULT_HEADER_LANGUAGE,
        metadata={"schema": {"type": "string", "enum": list(HEADER_LANGUAGES)}},
    )
    """The language, ``c`` or ``c++``, of a file outside every compilation-database
    entry whose suffix names none, beside a C++ ``std``: a ``.h`` header, and a ``.ci``
    or ``.ihl`` file. ``c`` reads it with ``c_std``, ``c++`` with ``std``. A ``.hpp``,
    ``.hh``, ``.hxx`` or ``.H`` header is read as C++ whatever it says. With a C ``std``
    every such file is read as C and this changes nothing."""

    resource_dir: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """A clang resource directory (``clang -print-resource-dir``), passed to every parse
    as ``-resource-dir``. If None, the builtin headers that ship with the package are
    passed, unless a compile command chooses its own (``-resource-dir``, ``-nostdinc``,
    ``-nobuiltininc``)."""

    target: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The target triple to read C/C++ files for when their build names none
    (``thumbv7em-none-eabihf``). A compilation-database entry that names its own
    ``--target``, or whose compiler's name carries one (``arm-none-eabi-gcc``), is read
    for that target, never for this one; a header, and a file no entry applies to,
    reads this one. If None, those files are read for the machine the analysis runs on.
    A triple the loaded libclang does not model is not used: a file that would take it is
    read as written, every ``#if`` branch kept. Spaces around it are not part of it, and
    ``""`` is None."""

    sysroot: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The system root of the cross toolchain the build uses, where its C library's
    headers are (``arm-none-eabi-gcc -print-sysroot``; on Debian and Ubuntu that prints
    an empty line, and the directory is ``/usr/lib/arm-none-eabi``): passed as
    ``--sysroot`` to every parse read for a target other than the machine the analysis
    runs on (an entry's compiler's name or ``--target``, or the ``target`` setting for a
    file no entry applies to), unless its compilation-database entry names its own
    system headers (``--sysroot``, ``-nostdinc``, ``--no-standard-includes``,
    ``-nostdlibinc``, and ``-isysroot`` unless libclang reads the setting's sysroot
    beside it for the target, which it does for ``arm-none-eabi``,
    ``aarch64-none-elf``, ``riscv64-unknown-elf``, GNU and musl Linux, MinGW and
    FreeBSD, and does
    not for macOS, iOS, Cygwin or generic ELF, nor for a target it cannot answer for);
    an entry's ``-isystem`` directories are still searched first, and its
    ``-isysroot`` still places its ``=``-prefixed directories. If None, an entry of a
    bare-metal GNU toolchain (``<triple>-gcc``, named with a directory) can be given the
    C library beside its compiler instead (``<bin>/../<triple>`` or
    ``<bin>/../lib/<triple>``, the first holding ``include/stdio.h``), by the rules the
    documentation's "A sysroot derived from the compiler's path" states in full
    (:mod:`.analyse.preproc.toolchain`); any other such parse finds no C library for a
    bare-metal target (``arm-none-eabi``), and on a Linux machine the machine's own
    ``/usr/include`` for a Linux one (``aarch64-linux-gnu``), the wrong C library, of
    which a header can then be missing too. ``""`` is None."""


def anchor_preproc_paths(preproc: PreprocessorConfig, base: Path) -> PreprocessorConfig:
    """Resolve a preprocessor config's ``compile_commands``, ``includes``,
    ``resource_dir`` and ``sysroot`` against ``base`` (the config file's directory), so a relative path resolves
    against the TOML file rather than the process CWD — matching ``src_dir`` /
    ``git_root``. An absolute path is not anchored, but it is resolved too
    (symlinks followed, ``..`` folded), like every other path here.
    """
    return replace(
        preproc,
        compile_commands=(
            anchor(preproc.compile_commands, base).resolve()
            if preproc.compile_commands is not None
            else None
        ),
        includes=[anchor(inc, base).resolve() for inc in preproc.includes],
        resource_dir=(
            anchor(preproc.resource_dir, base).resolve()
            if preproc.resource_dir is not None
            else None
        ),
        sysroot=(
            anchor(preproc.sysroot, base).resolve()
            if preproc.sysroot is not None
            else None
        ),
    )


class FieldConfig(TypedDict, total=False):
    name: str
    type: Literal["str", "list[str]"]
    default: str | list[str] | None


class OneLineCommentStyleType(TypedDict):
    start_sequence: str
    end_sequence: str
    field_split_char: str
    needs_fields: list[FieldConfig]


@dataclass
class OneLineCommentStyle:
    def __setattr__(self, name: str, value: Any) -> None:
        if name == "needs_fields":
            # apply default to fields
            self.apply_needs_field_default(value)
        return super().__setattr__(name, value)

    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    start_sequence: str = field(default="@", metadata={"schema": {"type": "string"}})
    """Chars sequence to indicate the start of the one-line comment."""

    end_sequence: str = field(
        default=UNIX_NEWLINE, metadata={"schema": {"type": "string"}}
    )
    """Chars sequence to indicate the end of the one-line comment."""

    field_split_char: str = field(default=",", metadata={"schema": {"type": "string"}})
    """Char sequence to split the fields."""

    needs_fields: list[FieldConfig] = field(
        default_factory=lambda: [
            {"name": "title"},
            {"name": "id"},
            {"name": "type", "default": "impl"},
            {"name": "links", "type": "list[str]", "default": []},
        ],
        metadata={
            "required_fields": ["title", "type"],
            "field_default": {
                "type": "str",
            },
            "schema": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "type": {
                            "type": "string",
                            "enum": ["str", "list[str]"],
                            "default": "str",
                        },
                        "default": {
                            "anyOf": [
                                {"type": "string"},
                                {"type": "array", "items": {"type": "string"}},
                            ]
                        },
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                    "allOf": [
                        {
                            "if": {"properties": {"type": {"const": "list[str]"}}},
                            "then": {
                                "properties": {
                                    "default": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    }
                                }
                            },
                        },
                        {
                            "if": {"properties": {"type": {"const": "str"}}},
                            "then": {"properties": {"default": {"type": "string"}}},
                        },
                    ],
                },
            },
        },
    )

    @classmethod
    def apply_needs_field_default(cls, given_fields: list[FieldConfig]) -> None:
        field_default = next(
            _field.metadata["field_default"]
            for _field in fields(cls)
            if _field.name == "needs_fields"
        )

        for _field in given_fields:
            for _default in field_default:
                if _default not in _field:
                    _field[_default] = field_default[
                        _default
                    ]  # dynamically assign keys

    @classmethod
    def get_required_fields(cls, name: str) -> list[str] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata:
            return cast(list[str], _field.metadata["required_fields"])
        return None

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
                )  # validate has no type specified
            except ValidationError as e:
                if _field_name == "needs_fields":
                    need_field_name = value[e.path[0]]["name"]
                    errors.append(
                        f"Schema validation error in need_fields '{need_field_name}': {e.message}"
                    )
                else:
                    errors.append(
                        f"Schema validation error in field '{_field_name}': {e.message}"
                    )
        return errors

    def check_required_fields(self) -> list[str]:
        errors = []
        required_fields = self.get_required_fields("needs_fields")
        if required_fields is None:
            errors.append("No required fields specified.")
            return errors
        given_field_names = [_field["name"] for _field in self.needs_fields]
        missing_fields = set(required_fields) - set(given_field_names)
        if len(missing_fields) != 0:
            errors.append(f"Missing required fields: {sorted(missing_fields)}")

        return errors

    def check_fields_mutually_exclusive(self) -> list[str]:
        errors = []
        needs_field_names = set()
        for _field in self.needs_fields:
            if _field["name"] in needs_field_names:
                errors.append(f"Field '{_field['name']}' is defined multiple times.")
            needs_field_names.add(_field["name"])
        return errors

    def check_fields_default_order(self) -> list[str]:
        errors = []
        seen_default = False
        first_default_field = ""
        for _field in self.needs_fields:
            has_default = _field.get("default") is not None
            if has_default and not seen_default:
                seen_default = True
                first_default_field = _field["name"]
            elif not has_default and seen_default:
                errors.append(
                    f"Field '{_field['name']}' without a default follows "
                    f"field '{first_default_field}' which has a default. "
                    f"Fields without defaults must be defined before fields with defaults."
                )
        return errors

    def check_fields_configuration(self) -> list[str]:
        return (
            self.check_schema()
            + self.check_required_fields()
            + self.check_fields_mutually_exclusive()
            + self.check_fields_default_order()
        )

    def get_cnt_required_fields(self) -> int:
        cnt_required_fields = 0
        for _field in self.needs_fields:
            if _field.get("default") is None:
                cnt_required_fields += 1
        return cnt_required_fields

    def get_pos_list_str(self) -> list[int]:
        pos_list_str = []
        for idx, _field in enumerate(self.needs_fields):
            if _field["type"] == "list[str]":
                pos_list_str.append(idx + 1)
        return pos_list_str


class AnalyseSectionConfigType(TypedDict, total=False):
    """Define typing for loading `analyse` section from the file."""

    get_need_id_refs: bool
    get_oneline_needs: bool
    get_multiline_needs: bool
    outdir: str
    git_root: str
    need_id_refs: NeedIdRefsConfigType
    multiline_needs: MultilineNeedsConfigType
    oneline_comment_style: OneLineCommentStyleType
    preprocessor: dict[str, object]


class SourceAnalyseConfigType(TypedDict, total=False):
    """Define typing for its API configuration."""

    src_files: list[Path]
    src_dir: Path
    comment_type: CommentType
    get_need_id_refs: bool
    get_oneline_needs: bool
    get_multiline_needs: bool
    git_root: Path | None
    need_id_refs_config: NeedIdRefsConfig
    multiline_needs_config: MultilineNeedsConfig
    oneline_comment_style: OneLineCommentStyle
    preprocessor: PreprocessorConfig | None


class ProjectsAnalyseConfigType(TypedDict, total=False):
    projects_config: dict[str, SourceAnalyseConfigType]


@dataclass
class SourceAnalyseConfig:
    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    src_files: list[Path] = field(
        default_factory=list,
        metadata={"schema": {"type": "array", "items": {"type": "string"}}},
    )
    """A list of source files to be  processed."""
    src_dir: Path = field(
        default_factory=lambda: Path("./"), metadata={"schema": {"type": "string"}}
    )

    comment_type: CommentType = field(
        default=CommentType.cpp, metadata={"schema": {"type": "string"}}
    )
    """The type of comment to be processed."""

    get_need_id_refs: bool = field(
        default=True, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to extract need id references from comments"""

    get_oneline_needs: bool = field(
        default=False, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to extract oneline needs from comments.

    ``False`` is the default of this class, for a caller that builds it itself. A
    configured project that does not set the key reads one-line needs:
    :func:`generate_project_configs` switches them on, and a value the project wrote,
    ``false`` included, is the one every reader of the configuration gets.
    """

    get_multiline_needs: bool = field(
        default=False, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to extract multi-line needs (``@need`` … ``@endneed``) from comments"""

    git_root: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """Explicit path to the Git repository root. If not set, it will be auto-detected
    by traversing parent directories. Useful for Bazel builds or deeply nested configs."""

    need_id_refs_config: NeedIdRefsConfig = field(default_factory=NeedIdRefsConfig)
    """Configuration for extracting need id references from comments."""

    multiline_needs_config: MultilineNeedsConfig = field(
        default_factory=MultilineNeedsConfig
    )
    """Configuration for extracting multi-line needs from comments."""

    oneline_comment_style: OneLineCommentStyle = field(
        default_factory=OneLineCommentStyle
    )
    """Configuration for extracting oneline needs from comments."""

    preprocessor: PreprocessorConfig | None = field(default=None)
    """Opt-in libclang preprocessor engine. None => tree-sitter (default).

    No flat ``metadata["schema"]`` here: this is a nested dataclass, like the
    sibling ``need_id_refs_config`` / ``multiline_needs_config`` /
    ``oneline_comment_style`` fields. ``check_schema`` only validates fields that
    declare a flat schema; giving this field one made it validate the constructed
    ``PreprocessorConfig`` instance against JSON type ``object`` and fail at
    ``config-inited``. Its structure is enforced by ``convert_analyse_config``.
    """

    def __post_init__(self) -> None:
        # every per-language table of the analysis is keyed by ``CommentType``
        self.comment_type = resolve_comment_type(self.comment_type)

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
            if not schema:
                continue
            value = getattr(self, _field_name)
            if isinstance(value, Path):  # adapt to json schema restriction
                value = str(value)
            if _field_name == "src_files" and isinstance(
                value, list
            ):  # adapt to json schema restriction
                value: list[str] = [
                    str(src_file) for src_file in value
                ]  # only for value adaptation
            try:
                validate(instance=value, schema=schema)
            except ValidationError as e:
                errors.append(
                    f"Schema validation error in field '{_field_name}': {e.message}"
                )
        return errors

    def check_markers_mutually_exclusive(self) -> list[str]:
        errors = set()
        markers = set()
        # off, the one-line sequences are no markers of the project, as the multi-line
        # words below are none
        if self.get_oneline_needs:
            markers.add(self.oneline_comment_style.start_sequence)
            markers.add(self.oneline_comment_style.end_sequence)
        # equality only: the default one-line start ``@`` is a PREFIX of ``@need``, and
        # what keeps the two apart is that a block's lines are hidden from the one-line
        # parser, not this check. The two words are checked only when the feature is
        # on: off, they are no markers of the project.
        multiline_markers = (
            (
                self.multiline_needs_config.start_sequence,
                self.multiline_needs_config.end_sequence,
            )
            if self.get_multiline_needs
            else ()
        )
        for marker in multiline_markers:
            if marker in markers:
                errors.add(f"Marker {marker} is defined multiple times")
            else:
                markers.add(marker)

        # a reference marker listed twice is an error too, in whichever form (a string,
        # a table, or one of each): one text cannot name two fields
        for marker in self.need_id_refs_config.markers:
            if not isinstance(marker, str):
                continue  # reported by the schema check
            if marker in markers:
                errors.add(f"Marker {marker} is defined multiple times")
            else:
                markers.add(marker)
        return list(errors)

    def check_fields_configuration(self) -> list[str]:
        errors: deque[str] = deque()
        if self.get_need_id_refs:
            need_id_refs_errors = self.need_id_refs_config.check_schema()
            if need_id_refs_errors:
                errors.appendleft("NeedIdRefs configuration errors:")
                errors.extend(need_id_refs_errors)
        if self.get_oneline_needs:
            oneline_needs_errors = (
                self.oneline_comment_style.check_fields_configuration()
            )
            if oneline_needs_errors:
                errors.appendleft("OneLineCommentStyle configuration errors:")
                errors.extend(oneline_needs_errors)
        if self.get_multiline_needs:
            multiline_errors = self.multiline_needs_config.check_fields_configuration()
            if multiline_errors:
                errors.appendleft("MultilineNeeds configuration errors:")
                errors.extend(multiline_errors)
        analyse_errors = self.check_markers_mutually_exclusive() + self.check_schema()
        if analyse_errors:
            errors.appendleft("analyse configuration errors:")
            errors.extend(analyse_errors)
        return list(errors)


# Shared ubCode project file, which other useblocks tools (sphinx-needs,
# ubCode checker, ...) read as well, so all tools see the same projects.
DEFAULT_CONFIG_TOML: str = "ubproject.toml"

DEFAULT_REF_URL_FIELD: str = "code_url"
"""The need field ``@need-ids:`` references are attached to, unless a project's
``ref_url_field`` names another (``""`` disables the attach), or a marker table names
the field of its own references."""

#: The table of the TOML file that both readers, the Sphinx extension and the CLI,
#: take their configuration from.
CODELINKS_TABLE: str = "codelinks"


#: The type of each ``[codelinks]`` key, which every file of an ``extend`` chain is held
#: to on its own (ub-project's ``ProjectChain.check_types``), as ubCode's typed reading
#: holds every file before it merges any: the keys of ubCode's ``CodelinksConfig``, and
#: ``config_from_toml``. Exactly the keys whose type the configuration check
#: (``check_configuration``) already refused in a single file, so a project without
#: ``extend`` is refused for no value it was not refused for before; ``debug_measurement``
#: and ``debug_filters``, which nothing ever type-checked, are left out. Whether a value
#: is VALID is the merged table's question (``check_configuration``).
CODELINKS_KEY_TYPES: dict[str, type | tuple[type, ...]] = {
    "config_from_toml": str,
    "set_local_url": bool,
    "local_url_field": str,
    "set_remote_url": bool,
    "remote_url_field": str,
    "outdir": str,
    "projects": dict,
}


class CodeLinksKeyTypeError(ProjectConfigError):
    """A ``[codelinks]`` key of the wrong type in a file of the ``extend`` chain, the
    file named. Not the route of a file that cannot be read: in a single file such a
    key always stopped the Sphinx build (at the configuration check), so the Sphinx
    extension lets it propagate, for a base's key too; ``codelinks analyse`` reports it
    as a usage error, as any :class:`~ub_project.ProjectConfigError`."""


@dataclass(frozen=True, slots=True)
class CodeLinksTable:
    """What :func:`load_codelinks_table` read: the files of the ``extend`` chain, and
    the ``[codelinks]`` table with the file it came from, when one of them has it."""

    files: tuple[Path, ...]
    """The files read, the named one first, as ub-project normalised them (lexically:
    a symlink keeps its name)."""
    data: dict[str, object] | None
    """The table, its values RAW (see :func:`load_codelinks_table`); ``None`` when no
    file of the chain has one."""
    origin: Path | None
    """The file that set the table: :attr:`named`, or a file it extends."""
    directory: Path | None
    """The directory the table's relative paths are anchored at: the origin's, or the
    ``named_directory`` given for a table the named file sets."""

    @property
    def named(self) -> Path:
        """The named file: the first of the chain."""
        return self.files[0]

    @property
    def inherited(self) -> bool:
        """Whether the table came from a file :attr:`named` extends."""
        return self.origin is not None and self.origin != self.named

    def files_extended(self) -> str:
        """For a message about the whole chain: ``""`` for one file, else the files the
        named one extends, as `` (nor do the files it extends: <a>, <b>)``."""
        if len(self.files) == 1:
            return ""
        return f" (nor do the files it extends: {', '.join(map(str, self.files[1:]))})"


def load_codelinks_table(
    path: Path, *, named_directory: Path | None = None
) -> CodeLinksTable:
    """Read *path* and every file it ``extend``\\ s, and return the ``[codelinks]``
    table, through ub-project.

    ubCode's rule for the table: it is taken WHOLE from the nearest file of the chain
    that has one (ub-project's ``MERGE_RULES``), so a key only a farther file sets is
    not inherited. Every file of the chain is held, on its own, to ``codelinks`` being a
    table and to :data:`CODELINKS_KEY_TYPES`, as ubCode reads every file before it
    merges any: a wrong-typed value a nearer file replaces is still refused.

    ``extend`` is followed from *path* as given, a symlink kept where it is (ub-project
    normalises lexically, as ubCode does). The values are returned RAW: relative paths
    are anchored where they are used, at :attr:`~CodeLinksTable.directory`, never here.

    :param path: The TOML file, not resolved.
    :param named_directory: The directory a table the NAMED file sets is anchored at,
        for a caller that anchors it somewhere of its own; a base's table is anchored at
        the base's directory either way (ub-project's ``MergedProject.directory``).
    :raises CodeLinksKeyTypeError: If a ``[codelinks]`` key has the wrong type in a
        file of the chain (the message names that file).
    :raises ub_project.ProjectConfigError: If a file of the chain cannot be read, is
        not UTF-8 or not valid TOML, if ``codelinks`` is not a table in one of them (the
        message names that file), or if the chain cannot be followed (a cycle, a
        missing base, a bad ``extend``).
    :raises RecursionError: For a pathologically nested file, which ub-project does
        not wrap -- why both callers also catch ``Exception``.
    """
    chain = load_project(path)
    # two routes: ``codelinks`` that is no table is a file the readers cannot use (a
    # warning in the Sphinx build, as it always was), a key of the wrong type is a
    # configuration error (fatal there, as it always was) -- so the tables are checked
    # first, and ``check_types`` then only ever refuses a key
    for file in chain.files:
        select_table(file.data, CODELINKS_TABLE, source=file.path)
    try:
        chain.check_types(CODELINKS_TABLE, CODELINKS_KEY_TYPES)
    except ProjectConfigError as error:
        raise CodeLinksKeyTypeError(str(error)) from error
    merged = chain.merge()
    files = tuple(file.path for file in chain.files)
    table = select_table(merged.data, CODELINKS_TABLE)
    if table is None:
        return CodeLinksTable(files=files, data=None, origin=None, directory=None)
    return CodeLinksTable(
        files=files,
        data=table,
        origin=merged.origin(CODELINKS_TABLE),
        directory=merged.directory(CODELINKS_TABLE, named_directory=named_directory),
    )


class CodeLinksProjectConfigType(TypedDict, total=False):
    """TypedDict defining the configuration structure for individual SrcTrace projects.

    Contains both user-provided configuration:
    - source_discover
    - remote_url_pattern
    - ref_url_field
    - analyse
    and runtime-generated configuration objects
    - source_discover_config
    - analyse_config
    """

    source_discover: SourceDiscoverSectionConfigType
    remote_url_pattern: str
    ref_url_field: str
    analyse: AnalyseSectionConfigType
    source_discover_config: SourceDiscoverConfig
    analyse_config: SourceAnalyseConfig


class CodeLinksConfigType(TypedDict):
    config_from_toml: str | None
    set_local_url: bool
    local_url_field: str
    set_remote_url: bool
    remote_url_field: str
    outdir: Path
    projects: dict[str, CodeLinksProjectConfigType]
    debug_measurement: bool
    debug_filters: bool


@dataclass
class CodeLinksConfig:
    @classmethod
    def from_sphinx(cls, sphinx_config: "_SphinxConfig") -> "CodeLinksConfig":
        obj = cls()
        src_trace_projects = getattr(sphinx_config, "src_trace_projects", None)
        if isinstance(src_trace_projects, dict):
            generate_project_configs(src_trace_projects)
        super().__setattr__(obj, "_sphinx_config", sphinx_config)
        return obj

    def __getattribute__(self, name: str) -> Any:
        if name.startswith("__") or name == "_sphinx_config":
            return super().__getattribute__(name)
        sphinx_config = (
            object.__getattribute__(self, "_sphinx_config")
            if "_sphinx_config" in self.__dict__
            else None
        )
        if sphinx_config:
            return getattr(
                super().__getattribute__("_sphinx_config"), f"src_trace_{name}"
            )

        return object.__getattribute__(self, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_sphinx_config" and "src_trace_projects" in value:
            src_trace_projects: dict[str, CodeLinksProjectConfigType] = value[
                "src_trace_projects"
            ]
            generate_project_configs(src_trace_projects)

        if name.startswith("__") or name == "_sphinx_config":
            return super().__setattr__(name, value)

        sphinx_config = (
            object.__getattribute__(self, "_sphinx_config")
            if "_sphinx_config" in self.__dict__
            else None
        )

        if sphinx_config:
            setattr(
                super().__getattribute__("_sphinx_config"), f"src_trace_{name}", value
            )

        if name == "outdir" and isinstance(value, str):
            # Ensure outdir is a Path object
            value = Path(value)
        return object.__setattr__(self, name, value)

    @classmethod
    def add_config_values(cls, app: "Sphinx") -> None:
        """Add all config values to Sphinx application"""
        for item in fields(cls):
            if item.default_factory is not MISSING:
                default = item.default_factory()
            elif item.default is not MISSING:
                default = item.default
            else:
                raise Exception(f"Field {item.name} has no default value or factory")

            name = item.name
            app.add_config_value(
                f"src_trace_{name}",
                default,
                item.metadata["rebuild"],
                types=item.metadata["types"],
            )

    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        """Get the schema for a config item."""
        _field = next(field for field in fields(cls) if field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return _field.metadata["schema"]
        return None

    config_from_toml: str | None = field(
        default=DEFAULT_CONFIG_TOML,
        metadata={
            "rebuild": "env",
            "types": (str, type(None)),
            "schema": {
                "type": ["string", "null"],
                "examples": [DEFAULT_CONFIG_TOML, None],
            },
        },
    )
    """Path to a TOML file to load configuration from.

    Defaults to ``ubproject.toml`` next to :file:`conf.py`. The default is the
    value ``ubproject.toml`` exactly -- left unset, or written in conf.py as that
    string: missing, or without a ``[codelinks]`` table, it is silently ignored.
    Any other value, ``./ubproject.toml`` included, is an explicit file and warns
    in both cases. A file that exists but cannot be read or parsed warns
    (``codelinks.config``) either way, as any configured file did at 1.4.0.

    The file's ``extend`` is followed, and ``[codelinks]`` is taken whole from the
    nearest file of the chain that has one; when that is a file the named one extends,
    this value becomes that file's absolute path, the directory relative paths are
    anchored at.
    """

    set_local_url: bool = field(
        default=False,
        metadata={
            "rebuild": "env",
            "types": (bool,),
            "schema": {
                "type": "boolean",
            },
        },
    )
    """Set the file URL in the extracted need."""

    local_url_field: str = field(
        default="local-url",
        metadata={
            "rebuild": "env",
            "types": (str,),
            "schema": {
                "type": "string",
            },
        },
    )
    """The field name for the file URL in the extracted need."""

    set_remote_url: bool = field(
        default=False,
        metadata={
            "rebuild": "env",
            "types": (bool,),
            "schema": {
                "type": "boolean",
            },
        },
    )
    remote_url_field: str = field(
        default="remote-url",
        metadata={
            "rebuild": "env",
            "types": (str,),
            "schema": {
                "type": "string",
            },
        },
    )
    """The field name for the remote URL in the extracted need."""

    outdir: Path = field(
        default=Path("output"),
        metadata={"rebuild": "env", "types": (str), "schema": {"type": "string"}},
    )
    """The directory where  the generated artifacts and their caches will be stored."""

    projects: dict[str, CodeLinksProjectConfigType] = field(
        default_factory=dict,
        metadata={
            "rebuild": "env",
            "types": (),
            "schema": {
                "type": "object",
                "additionalProperties": {
                    "type": "object",
                    "properties": {
                        "source_discover": {},
                        "analyse": {},
                        "remote_url_pattern": {},
                        "ref_url_field": {},
                        "source_discover_config": {},
                        "analyse_config": {},
                    },
                    "additionalProperties": False,
                },
            },
        },
    )
    """The configuration for the source tracing projects."""

    debug_measurement: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log runtime information for various functions."""
    debug_filters: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log filter processing runtime information."""


def check_schema(config: CodeLinksConfig) -> list[str]:
    """Check only first layer's of schema, so that the nested dict is not validated here."""
    from jsonschema import ValidationError, validate

    errors = []
    for _field_name in CodeLinksConfig.field_names():
        schema = CodeLinksConfig.get_schema(_field_name)
        if not schema:
            continue
        value = getattr(config, _field_name)
        if isinstance(value, Path):  # adapt to json schema restriction
            value = str(value)
        try:
            validate(instance=value, schema=schema)
        except ValidationError as e:
            errors.append(
                f"Schema validation error in filed '{_field_name}': {e.message}"
            )
    return errors


def check_project_configuration(
    config: CodeLinksConfig, link_types: Collection[str] = ()
) -> list[str]:
    """Check nested project configurations.

    :param config: The configuration.
    :param link_types: The declared need link types, which no reference field may name
        (:func:`declared_link_types`; empty where no Sphinx-Needs configuration exists).
    """
    errors = []

    for project_name, project_config in config.projects.items():
        project_errors: list[str] = []

        # validate source_discover config
        src_discover_config: SourceDiscoverConfig | None = project_config.get(
            "source_discover_config"
        )
        src_discover_errors = []
        if src_discover_config:
            src_discover_errors.extend(src_discover_config.check_schema())

        # validate analyse config
        analyse_config: SourceAnalyseConfig | None = project_config.get(
            "analyse_config"
        )
        analyse_errors = []
        if analyse_config:
            analyse_errors = analyse_config.check_fields_configuration()

        # validate src-trace config
        if config.set_remote_url and "remote_url_pattern" not in project_config:
            project_errors.append(
                "remote_url_pattern must be given, as set_remote_url is enabled"
            )

        if "remote_url_pattern" in project_config and not isinstance(
            project_config["remote_url_pattern"], str
        ):
            project_errors.append("remote_url_pattern must be a string")

        ref_url_field = project_config.get("ref_url_field", DEFAULT_REF_URL_FIELD)
        if not isinstance(ref_url_field, str):
            project_errors.append("ref_url_field must be a string")
        # a field is checked where it can be written: URLs on, and ``ref_url_field``
        # while a plain-string marker exists, or a marker table's non-empty field
        if config.set_local_url or config.set_remote_url:
            refs_config = (
                analyse_config.need_id_refs_config
                if analyse_config
                else NeedIdRefsConfig()
            )
            has_plain_marker = any(
                isinstance(marker, str) and marker not in refs_config.fields
                for marker in refs_config.markers
            )
            if (
                has_plain_marker
                and isinstance(ref_url_field, str)
                and (
                    problem := reference_field_problem(
                        ref_url_field, config, link_types
                    )
                )
            ):
                project_errors.append(f"ref_url_field {ref_url_field!r} {problem}")
            for marker, field_name in refs_config.fields.items():
                if problem := reference_field_problem(field_name, config, link_types):
                    project_errors.append(
                        f"need_id_refs marker {marker!r}: field {field_name!r} {problem}"
                    )

        if analyse_errors or src_discover_errors or project_errors:
            errors.append(f"Project '{project_name}' has the following errors:")
            errors.extend(analyse_errors)
            errors.extend(src_discover_errors)
            errors.extend(project_errors)

    return errors


def config_base_dir(confdir: str | Path, config: CodeLinksConfig) -> Path:
    """The directory a project's relative paths are anchored at.

    The configuration file's directory when ``src_trace_config_from_toml`` names one
    (itself anchored at ``confdir``), else ``confdir``: ``src_dir``, ``git_root`` and
    the preprocessor paths all resolve against it. For a ``[codelinks]`` table inherited
    through ``extend``, the TOML loader has set ``config_from_toml`` to the file the
    table came from (``load_config_from_toml`` in ``sphinx_extension/source_tracing``).
    """
    base = Path(confdir)
    if config.config_from_toml:
        base = anchor(Path(config.config_from_toml).parent, base)
    return base


def locate_src_dir(
    confdir: str | Path,
    config: CodeLinksConfig,
    discover_config: SourceDiscoverConfig,
) -> Path:
    """A project's source directory, anchored (see :func:`config_base_dir`) and resolved."""
    return anchor(discover_config.src_dir, config_base_dir(confdir, config)).resolve()


def git_root_problem(git_root: Path, src_dir: Path) -> str | None:
    """Why a configured ``git_root`` cannot be a project's git root, or ``None``.

    Every source path is relative to the git root, so it must be ``src_dir`` or a
    directory above it (#2062). Both paths anchored and resolved by the caller: the
    Sphinx extension (``project_analysis.configured_git_root``) and ``codelinks
    analyse`` alike, each treating a value with a problem as unset.
    """
    try:
        if not git_root.exists():
            return f"git_root {git_root.as_posix()} does not exist"
        if not git_root.is_dir():
            return f"git_root {git_root.as_posix()} is not a directory"
    except OSError:
        return f"git_root {git_root.as_posix()} cannot be read"
    if not src_dir.is_relative_to(git_root):
        return (
            f"git_root {git_root.as_posix()} does not contain src_dir "
            f"{src_dir.as_posix()}"
        )
    return None


def git_root_warning(project: str, problem: str) -> str:
    """The one warning text for a project's ignored ``git_root`` (``codelinks.git_root``)."""
    return (
        f"project {project!r}: {problem}; it is ignored, and the repository root is "
        "detected from src_dir instead"
    )


def remote_url_pattern_warnings(config: CodeLinksConfig) -> list[str]:
    """Why a project's remote URL pattern will not render as one link, if it will not.

    The ``remote-url`` value is the pattern filled in, and Sphinx-Needs splits every
    string-linked value on ``,`` and ``;`` before turning the parts into links. A
    pattern containing either -- gitweb's ``?p=repo.git;a=blob;f={path}`` is the
    classic -- therefore renders as several links, none of them right.
    """
    if not config.set_remote_url or not isinstance(config.projects, dict):
        return []
    warnings = []
    for name, project_config in config.projects.items():
        if not isinstance(project_config, dict):
            continue
        pattern = project_config.get("remote_url_pattern")
        if isinstance(pattern, str) and ("," in pattern or ";" in pattern):
            warnings.append(
                f"Project {name!r}: remote_url_pattern {pattern!r} contains ',' or "
                "';'. Sphinx-Needs splits string-linked values on ',' and ';', so this "
                "pattern's links will not render as one link."
            )
    return warnings


def effective_local_url_field(config: CodeLinksConfig) -> str | None:
    """The field the local URL is written to, or ``None`` when none is written.

    ``None`` when local URLs are off, and when remote URLs are on under the same field
    name: the remote URL is written to the shared name and the local one is not, the
    rule every writer of the local URL takes from here (#2709);
    :func:`url_fields_warning` says so.
    """
    if not config.set_local_url:
        return None
    if config.set_remote_url and config.remote_url_field == config.local_url_field:
        return None
    return config.local_url_field


def url_fields_warning(config: CodeLinksConfig) -> str | None:
    """The warning for a local URL field that is not written because it shares its
    name with the remote one, both kinds being on (:func:`effective_local_url_field`),
    or ``None`` (``codelinks.config``)."""
    if not (
        config.set_local_url
        and config.set_remote_url
        and config.remote_url_field == config.local_url_field
    ):
        return None
    return (
        f'remote_url_field and local_url_field are both "{config.remote_url_field}"; '
        "the remote URL is written to it and the local URL is not. Give "
        "local_url_field another name to keep both"
    )


#: the placeholders a ``remote_url_pattern`` is filled with
REMOTE_URL_PLACEHOLDERS = ("commit", "path", "line")

#: what ``str.format`` raises for a pattern it cannot fill with the three placeholders
_FILL_ERRORS = (KeyError, IndexError, ValueError, AttributeError, TypeError)


def remote_url_pattern_problems(project: str, pattern: str) -> list[str]:
    """Why a project's ``remote_url_pattern`` cannot be filled, one message per
    problem, or ``[]`` (``codelinks.remote_url_pattern``; #2707).

    The pattern is filled by ``str.format`` with ``commit``, ``path`` and ``line``
    (:func:`~sphinx_codelinks.analyse.utils.fill_remote_url`), so three things stop
    it: a pattern ``str.format`` cannot parse (an unbalanced brace); a placeholder
    whose name, the text before its first ``.`` or ``[``, is none of the three (one
    message per distinct one, as written); and, when neither, a fill with the values
    the build passes -- a sha, a POSIX path, and the line as a number (a reference,
    ``codelinks analyse``) and as the text a created need gets (``"1"``, ``"1-L2"``
    for a marker spanning lines) -- that raises (``{commit:d}``, ``{commit.x}``), or
    that gives the line as a number and as text differently (``{line:03}``), since a
    created need's link and a reference's would then disagree. Everything else fills
    as it always did, format specs and doubled braces included. A project whose
    pattern has a problem gets no remote links (:func:`remote_url_pattern_fills`).
    """
    left_out = "and the project's remote links are left out"
    try:
        fields = [
            (name, conversion, spec)
            for _text, name, spec, conversion in string.Formatter().parse(pattern)
            if name is not None
        ]
    except ValueError as error:
        return [
            f"project {project!r}: remote_url_pattern '{pattern}' is not a valid "
            f"pattern ({error}), {left_out}"
        ]
    unknown: dict[str, None] = {}
    for name, conversion, spec in fields:
        if re.split(r"[.\[]", name, maxsplit=1)[0] not in REMOTE_URL_PLACEHOLDERS:
            written = name + (f"!{conversion}" if conversion else "")
            unknown.setdefault("{" + written + (f":{spec}" if spec else "") + "}")
    if unknown:
        return [
            f"project {project!r}: remote_url_pattern uses the unknown placeholder "
            f"{placeholder}; the known ones are {{commit}}, {{path}} and {{line}}, "
            f"{left_out}"
            for placeholder in unknown
        ]
    filled: dict[int | str, str] = {}
    for line in (1, "1", "1-L2"):
        try:
            filled[line] = pattern.format(commit="0" * 40, path="a/b.c", line=line)
        except _FILL_ERRORS as error:
            return [
                f"project {project!r}: remote_url_pattern '{pattern}' cannot be "
                f"filled ({error}), {left_out}"
            ]
    if filled[1] != filled["1"]:
        # the same line written by its type: a created need's link and a reference's
        # would disagree (``{line:03}`` is ``001`` for one, ``100`` for the other)
        return [
            f"project {project!r}: remote_url_pattern '{pattern}' cannot be filled "
            "alike for every link ({line} is text in a created need's link and a "
            "number in a reference's, and this pattern formats the two differently), "
            f"{left_out}"
        ]
    return []


def remote_url_pattern_fills(pattern: str) -> bool:
    """Whether ``pattern`` can be filled: the one rule the two places a pattern is
    taken for filling apply (``project_analysis.url_context``, the build's, and
    ``AnalyseProjects.run``, ``codelinks analyse``'s), which leave out the remote links
    of a project whose pattern cannot be (:func:`remote_url_pattern_problems`)."""
    return not remote_url_pattern_problems("", pattern)


def remote_url_placeholder_warnings(config: CodeLinksConfig) -> list[str]:
    """:func:`remote_url_pattern_problems` of every project that sets a pattern,
    whether or not remote URLs are on."""
    if not isinstance(config.projects, dict):
        return []
    warnings = []
    for name, project_config in config.projects.items():
        if not isinstance(project_config, dict):
            continue
        pattern = project_config.get("remote_url_pattern")
        if isinstance(pattern, str) and pattern:
            warnings.extend(remote_url_pattern_problems(name, pattern))
    return warnings


def _url_fields(config: CodeLinksConfig) -> set[str]:
    """The names of the URL fields the extension registers (when switched on)."""
    names: set[str] = set()
    if config.set_local_url:
        names.add(config.local_url_field)
    if config.set_remote_url:
        names.add(config.remote_url_field)
    return names


CORE_LINK_TYPES: frozenset[str] = frozenset({"links", "parent_needs"})
"""The link types every Sphinx-Needs project has."""


def declared_link_types(sphinx_config: "_SphinxConfig") -> frozenset[str]:
    """The need link types a Sphinx configuration declares.

    The core ones, ``needs_links``' keys and ``needs_extra_links``' ``option`` names:
    the link types Sphinx-Needs itself checks a field name against. Read from the
    configuration values, so it is complete once ``needs_from_toml`` has been loaded
    (early in ``config-inited``).
    """
    names = set(CORE_LINK_TYPES)
    links = getattr(sphinx_config, "needs_links", None)
    if isinstance(links, dict):
        names.update(name for name in links if isinstance(name, str))
    extra_links = getattr(sphinx_config, "needs_extra_links", None)
    if isinstance(extra_links, list | tuple):
        names.update(
            link["option"]
            for link in extra_links
            if isinstance(link, dict) and isinstance(link.get("option"), str)
        )
    return frozenset(names)


def reference_field_problem(
    field_name: str, config: CodeLinksConfig, link_types: Collection[str] = ()
) -> str | None:
    """Why a field cannot hold reference URLs, or ``None``.

    The one check of every field references are attached to, ``ref_url_field`` and a
    marker table's ``field`` alike. ``""`` (attach nowhere) has no problem.

    :param field_name: The field.
    :param config: The configuration, for the URL fields.
    :param link_types: The declared need link types (:func:`declared_link_types`).
    :return: The rest of a sentence naming the field, or ``None``.
    """
    if not field_name:
        return None
    if field_name in _url_fields(config):
        return "must differ from local_url_field and remote_url_field"
    if field_name in link_types:
        return "names a need link type, which cannot hold URLs"
    if is_back_link_name(field_name, link_types):
        return "names the back links of a need link type, which cannot hold URLs"
    return None


def is_back_link_name(field_name: str, link_types: Collection[str]) -> bool:
    """Whether ``field_name`` is the back links of one of ``link_types``
    (``<link type>_back``, as Sphinx-Needs names them), core or declared."""
    return field_name.endswith("_back") and field_name[: -len("_back")] in link_types


def need_id_refs_marker_fields(
    config: CodeLinksConfig, project_config: CodeLinksProjectConfigType
) -> dict[str, str]:
    """Each marker of a project whose references are attached, mapped to its field.

    The gate: URLs are on (local or remote) and references are extracted. A marker
    given as a table takes its own ``field``; a marker string takes the project's
    ``ref_url_field``. A marker whose field is ``""``, not a string, or one of the URL
    fields attaches nothing and is left out -- the last two are configuration errors
    reported by :func:`check_project_configuration`, as is a field naming a link type.
    An empty mapping: the project attaches no reference.
    """
    if not (config.set_remote_url or config.set_local_url):
        return {}
    analyse_config = project_config.get("analyse_config")
    if analyse_config is None or not analyse_config.get_need_id_refs:
        return {}
    refs_config = analyse_config.need_id_refs_config
    ref_url_field = project_config.get("ref_url_field", DEFAULT_REF_URL_FIELD)
    url_fields = _url_fields(config)
    marker_fields: dict[str, str] = {}
    for marker in refs_config.markers:
        if not isinstance(marker, str):
            continue
        field_name = refs_config.fields.get(marker, ref_url_field)
        if isinstance(field_name, str) and field_name and field_name not in url_fields:
            marker_fields[marker] = field_name
    return marker_fields


def need_id_refs_fields(config: CodeLinksConfig) -> dict[str, dict[str, str]]:
    """Each project whose references are attached, mapped to its markers' fields
    (:func:`need_id_refs_marker_fields`)."""
    projects = config.projects
    if not isinstance(projects, dict):
        return {}
    fields_by_project: dict[str, dict[str, str]] = {}
    for name, project_config in projects.items():
        if not isinstance(project_config, dict):
            continue
        marker_fields = need_id_refs_marker_fields(config, project_config)
        if marker_fields:
            fields_by_project[name] = marker_fields
    return fields_by_project


def need_id_refs_field_names(config: CodeLinksConfig) -> set[str]:
    """Every field some project attaches references to: the fields to register."""
    return {
        field_name
        for marker_fields in need_id_refs_fields(config).values()
        for field_name in marker_fields.values()
    }


def check_configuration(
    config: CodeLinksConfig, link_types: Collection[str] = ()
) -> list[str]:
    errors = []
    errors.extend(check_schema(config))
    errors.extend(check_project_configuration(config, link_types))
    return errors


def convert_src_discovery_config(
    config_dict: SourceDiscoverSectionConfigType | None,
) -> SourceDiscoverConfig:
    if config_dict:
        src_discover_dict = {
            key: (Path(value) if key == "src_dir" and isinstance(value, str) else value)
            for key, value in config_dict.items()
        }
        src_discover_config = SourceDiscoverConfig(**src_discover_dict)  # ty: ignore[invalid-argument-type]
    else:
        src_discover_config = SourceDiscoverConfig()

    return src_discover_config


def _validate_preprocessor_dict(preproc: dict[str, object]) -> None:
    """Validate the schema-less ``[preprocessor]`` TOML section.

    The section has no ``TypedDict``, so a mistyped scalar would otherwise be
    coerced into garbage instead of reported: e.g. ``defines = "X"`` (a bare
    string) becomes ``list("X") == ["X"]`` — or worse, ``defines = "cpp17"``
    becomes ``["c", "p", "p", "1", "7"]`` → five bogus ``-D`` flags. Fail loud.

    :param preproc: the raw ``[preprocessor]`` mapping from TOML.
    :raises TypeError: if a key has the wrong type, or ``header_language`` is neither
        ``"c"`` nor ``"c++"`` (through the channel every other error of the section
        takes).
    """
    for key in ("defines", "includes"):
        value = preproc.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(x, str) for x in value)
        ):
            raise TypeError(
                f"[preprocessor] {key} must be a list of strings, "
                f"got {type(value).__name__}: {value!r}"
            )
    for key in (
        "compile_commands",
        "std",
        "c_std",
        "header_language",
        "resource_dir",
        "target",
        "sysroot",
    ):
        value = preproc.get(key)
        if value is not None and not isinstance(value, str):
            raise TypeError(
                f"[preprocessor] {key} must be a string, "
                f"got {type(value).__name__}: {value!r}"
            )
    header_language = preproc.get("header_language")
    if header_language is not None and header_language not in HEADER_LANGUAGES:
        raise TypeError(
            f'[preprocessor] header_language must be "c" or "c++", '
            f"got {header_language!r}"
        )


REMOVED_ANALYSE_KEYS: dict[str, str] = {
    "get_rst": "get_multiline_needs",
    "marked_rst": "[analyse.multiline_needs]",
}
"""``[analyse]`` keys of the removed marked-rst blocks -> what replaces each."""


def check_removed_analyse_keys(config_dict: AnalyseSectionConfigType) -> None:
    """Refuse the keys of the removed ``@rst`` blocks with one message naming the cure.

    Any other unknown key keeps failing as before, in the dataclass constructor. The one
    exception: ``get_rst = false`` alone asks for nothing the blocks did, and
    configuration scaffolds wrote it into ``ubproject.toml`` files ubCode reads too, so
    it passes here silently -- this runs on every configuration read -- and the build
    and the CLI warn once per project (:func:`get_rst_ignored_warning`).

    :raises TypeError: through the channel every other configuration error of the
        section takes (``typer.BadParameter`` in the CLI, the ``config-inited`` error of
        a Sphinx build).
    """
    found = [key for key in REMOVED_ANALYSE_KEYS if key in config_dict]
    if not found:
        return
    removed = " and ".join(
        f"'{key}'" if key == "get_rst" else f"'[analyse.{key}]'" for key in found
    )
    replacements = " and ".join(REMOVED_ANALYSE_KEYS[key] for key in found)
    if _tolerated_get_rst(config_dict):
        return
    raise TypeError(
        f"analyse: {removed} {'is' if len(found) == 1 else 'are'} no longer supported: "
        "the marked-rst blocks were replaced by multi-line needs (the @need and "
        f"@endneed markers); use {replacements} instead"
    )


GET_RST_IGNORED = (
    "analyse: 'get_rst' is no longer read: the marked-rst blocks were replaced by "
    "multi-line needs (the @need and @endneed markers); get_rst = false asks for "
    "nothing and can be removed"
)
"""The warning for a tolerated ``get_rst = false``."""


def _tolerated_get_rst(config_dict: Any) -> bool:
    """Whether an ``[analyse]`` section's only removed key is ``get_rst = false``."""
    return (
        isinstance(config_dict, dict)
        and config_dict.get("get_rst") is False
        and not any(
            key in config_dict for key in REMOVED_ANALYSE_KEYS if key != "get_rst"
        )
    )


def get_rst_ignored_warning(name: str, project_config: Any) -> str | None:
    """The warning for a project whose ``[analyse]`` section sets ``get_rst = false``
    (tolerated, and dropped, by :func:`check_removed_analyse_keys`), else ``None``.

    It names the project, as :func:`remote_url_pattern_warnings` does; the rest is
    :data:`GET_RST_IGNORED`. Called once per project where a configuration is loaded --
    a Sphinx build's ``config-inited``, the CLI before it analyses -- never per read
    of it.
    """
    if isinstance(project_config, dict) and _tolerated_get_rst(
        project_config.get("analyse")
    ):
        return f"Project {name!r}: {GET_RST_IGNORED}"
    return None


def convert_analyse_config(
    config_dict: AnalyseSectionConfigType | None,
    src_discover: SourceDiscover | None = None,
) -> SourceAnalyseConfig:
    analyse_config_dict: SourceAnalyseConfigType = {}
    if config_dict:
        check_removed_analyse_keys(config_dict)
        for k, v in config_dict.items():
            if k not in {
                "oneline_comment_style",
                "need_id_refs",
                "multiline_needs",
                "preprocessor",
                # tolerated (``check_removed_analyse_keys``) and ignored
                "get_rst",
            }:
                # Convert string paths to Path objects
                if k in {"src_dir", "git_root"} and isinstance(v, str):
                    analyse_config_dict[k] = Path(v)
                else:
                    # dynamical assignment
                    analyse_config_dict[k] = v  # ty: ignore[non-literal-typed-dict-key]

        # Get oneline_comment_style configuration
        oneline_comment_style_dict: OneLineCommentStyleType | None = config_dict.get(
            "oneline_comment_style"
        )
        oneline_comment_style: OneLineCommentStyle = (
            convert_oneline_comment_style_config(oneline_comment_style_dict)
        )

        # Get need_id_refs configuration
        need_id_refs_config_dict: NeedIdRefsConfigType | None = config_dict.get(
            "need_id_refs"
        )
        need_id_refs_config = convert_need_id_refs_config(need_id_refs_config_dict)

        # Get multiline_needs configuration
        multiline_needs_config_dict: MultilineNeedsConfigType | None = config_dict.get(
            "multiline_needs"
        )
        multiline_needs_config = convert_multiline_needs_config(
            multiline_needs_config_dict
        )

        analyse_config_dict["need_id_refs_config"] = need_id_refs_config
        analyse_config_dict["multiline_needs_config"] = multiline_needs_config
        analyse_config_dict["oneline_comment_style"] = oneline_comment_style

        preprocessor_dict = config_dict.get("preprocessor")
        if preprocessor_dict is not None:
            # The preprocessor section has no TypedDict; its values are dynamic
            # TOML (typed ``object``), so validate the shapes up front -- a mistyped
            # scalar would otherwise coerce into garbage flags.
            _validate_preprocessor_dict(preprocessor_dict)
            analyse_config_dict["preprocessor"] = PreprocessorConfig(
                compile_commands=(
                    Path(str(preprocessor_dict["compile_commands"]))
                    if preprocessor_dict.get("compile_commands")
                    else None
                ),
                defines=list(preprocessor_dict.get("defines", [])),  # ty: ignore[invalid-argument-type]
                includes=[Path(str(p)) for p in preprocessor_dict.get("includes", [])],  # ty: ignore[not-iterable]
                std=str(preprocessor_dict.get("std", DEFAULT_CPP_STD)),
                c_std=str(preprocessor_dict.get("c_std", DEFAULT_C_STD)),
                header_language=str(
                    preprocessor_dict.get("header_language", DEFAULT_HEADER_LANGUAGE)
                ),
                resource_dir=(
                    Path(str(preprocessor_dict["resource_dir"]))
                    if preprocessor_dict.get("resource_dir")
                    else None
                ),
                target=str(preprocessor_dict.get("target") or "").strip() or None,
                sysroot=(
                    Path(str(preprocessor_dict["sysroot"]))
                    if preprocessor_dict.get("sysroot")
                    else None
                ),
            )

    if src_discover:
        analyse_config_dict["src_files"] = src_discover.source_paths
        analyse_config_dict["src_dir"] = src_discover.src_discover_config.src_dir
        try:
            analyse_config_dict["comment_type"] = CommentType(
                src_discover.src_discover_config.comment_type
            )
        except ValueError:
            # If invalid comment_type, keep the string value
            # Validation will catch this error later
            comment_type_str: str = src_discover.src_discover_config.comment_type
            analyse_config_dict["comment_type"] = comment_type_str  # ty: ignore[invalid-assignment]

    return SourceAnalyseConfig(**analyse_config_dict)


def convert_oneline_comment_style_config(
    config_dict: OneLineCommentStyleType | None,
) -> OneLineCommentStyle:
    if config_dict is None:
        oneline_comment_style = OneLineCommentStyle()
    else:
        try:
            oneline_comment_style = OneLineCommentStyle(**config_dict)
        except TypeError as e:
            raise TypeError(f"Invalid oneline comment style configuration: {e}") from e
    return oneline_comment_style


def convert_need_id_refs_config(
    config_dict: NeedIdRefsConfigType | None,
) -> NeedIdRefsConfig:
    if not config_dict:
        need_id_refs_config = NeedIdRefsConfig()
    else:
        try:
            # a marker table is resolved to its text by ``__post_init__``
            need_id_refs_config = NeedIdRefsConfig(**config_dict)  # ty: ignore[invalid-argument-type]
        except TypeError as e:
            raise TypeError(f"Invalid need_id_refs configuration: {e}") from e
    return need_id_refs_config


def convert_multiline_needs_config(
    config_dict: MultilineNeedsConfigType | None,
) -> MultilineNeedsConfig:
    if not config_dict:
        return MultilineNeedsConfig()
    try:
        return MultilineNeedsConfig(**config_dict)
    except TypeError as e:
        raise TypeError(f"Invalid multiline_needs configuration: {e}") from e


def generate_project_configs(
    project_configs: dict[str, CodeLinksProjectConfigType],
) -> None:
    """Generate configs of source discover and analyse from their classes dynamically."""
    for project_config in project_configs.values():
        # overwrite the config into different types on purpose
        # covert dicts to their own classes
        src_discover_section: SourceDiscoverSectionConfigType | None = cast(
            SourceDiscoverSectionConfigType,
            project_config.get("source_discover"),
        )
        source_discover_config = convert_src_discovery_config(src_discover_section)
        project_config["source_discover_config"] = source_discover_config

        analyse_section_config: AnalyseSectionConfigType | None = cast(
            AnalyseSectionConfigType, project_config.get("analyse")
        )
        analyse_config = convert_analyse_config(analyse_section_config)
        if not analyse_section_config or (
            "get_oneline_needs" not in analyse_section_config
        ):
            # a project that does not say reads one-line needs; a written value counts
            analyse_config.get_oneline_needs = True
        # Copy comment_type from source_discover_config to analyse_config
        try:
            analyse_config.comment_type = CommentType(
                source_discover_config.comment_type
            )
        except ValueError:
            # If invalid comment_type, keep the string value
            # Validation will catch this error later
            analyse_config.comment_type = source_discover_config.comment_type  # ty: ignore[invalid-assignment]
        project_config["analyse_config"] = analyse_config
