import re
from collections.abc import Iterable
from dataclasses import dataclass

from sphinx_codelinks.analyse.models import WarningSubTypeEnum
from sphinx_codelinks.config import ESCAPE, UNIX_NEWLINE, OneLineCommentStyle


def _is_alphanumeric(char: str) -> bool:
    """Whether ``char`` is a letter or number by Unicode general category (L* or N*).

    The one notion of alphanumeric of every marker rule: what may not precede a
    one-line start sequence whose end sequence is the newline, nor the start sequence
    of a docstring, JSDoc, Doxygen or Swift-attribute tag line, nor a reference
    marker on a reference line; and, with ``_``, a reference marker's word boundary.
    It is shared with another implementation of these rules. ``str.isalnum`` is
    exactly that test (no other character passes it): characters Unicode calls
    Alphabetic without being letters -- a circled letter (So), a combining mark (Mn,
    Mc) -- are not alphanumeric here. The classification follows each tool's own
    Unicode tables (here the running Python's, ``unicodedata.unidata_version``), so a
    character newer than the older of two tables can be classed differently.
    """
    return char.isalnum()


def _is_word_char(char: str) -> bool:
    """A word character, for a reference marker's boundary: alphanumeric (see
    :func:`_is_alphanumeric`) or ``_``."""
    return _is_alphanumeric(char) or char == "_"


def _find_marker(line: str, marker: str, start: int) -> int:
    """The index of the first match of ``marker`` in ``line`` at or after ``start``.

    A marker whose last character is a word character matches only where the
    character after it is not one (or the line ends): ``\\verifies`` does not match
    ``\\verifiesall``. No condition applies before the match. ``-1`` when none.
    """
    word_final = _is_word_char(marker[-1])
    idx = line.find(marker, start)
    while idx != -1:
        after = idx + len(marker)
        if not (word_final and after < len(line) and _is_word_char(line[after])):
            return idx
        idx = line.find(marker, idx + 1)
    return -1


def find_marker_matches(
    line: str, markers: Iterable[str], *, first_only: bool = False
) -> list[tuple[str, int, int]]:
    """The reference-marker matches of one line, left to right: ``(marker, start, end)``.

    The line is scanned from left to right. At each index, among the markers that
    match there (see :func:`_find_marker`), the LONGEST wins, and the scan resumes at
    the end of that match, so matches never overlap. The same marker can match more
    than once. An empty marker never matches.

    :param line: One line of a comment.
    :param markers: The configured reference markers.
    :param first_only: Stop after the first match.
    """
    candidates = [marker for marker in markers if marker]
    matches: list[tuple[str, int, int]] = []
    pos = 0
    while candidates:
        best: tuple[int, str] | None = None
        for marker in candidates:
            idx = _find_marker(line, marker, pos)
            if idx == -1:
                continue
            if (
                best is None
                or idx < best[0]
                or (idx == best[0] and len(marker) > len(best[1]))
            ):
                best = (idx, marker)
        if best is None:
            break
        idx, marker = best
        matches.append((marker, idx, idx + len(marker)))
        if first_only:
            break
        pos = idx + len(marker)
    return matches


# Tags of Python docstring conventions (Epydoc, Doxygen, Sphinx field names)
# that a one-line start sequence such as ``@`` also matches: ``@param a: the
# first, thing`` would otherwise become a need with the id ``thing``.
PYTHON_DOCSTRING_TAGS = frozenset(
    {
        "arg",
        "argument",
        "attention",
        "author",
        "brief",
        "bug",
        "cvar",
        "deprecated",
        "details",
        "except",
        "exception",
        "invariant",
        "ivar",
        "key",
        "keyword",
        "kwarg",
        "kwparam",
        "note",
        "param",
        "parameter",
        "post",
        "pre",
        "raise",
        "raises",
        "retval",
        "return",
        "returns",
        "rtype",
        "see",
        "since",
        "summary",
        "throw",
        "throws",
        "todo",
        "tparam",
        "type",
        "var",
        "vartype",
        "version",
        "warning",
        "yield",
        "yields",
        "ytype",
    }
)


#: What follows the tag of an Epydoc field: ``:`` directly (``@return: text``), or
#: spaces or tabs, one word of characters other than space, tab and ``:``, and ``:``,
#: as in ``@param a: text``. Locale-free: ubCode spells the same.
_FIELD_SHAPE = re.compile(r":|[ \t]+[^ \t:]+:")


def docstring_tag(line: str, start_sequence: str) -> str | None:
    """The docstring tag a docstring line starts with, if any.

    The line starts with one when, after comment decoration and whitespace (no
    alphanumeric character), it holds ``start_sequence`` directly followed by a
    tag of :data:`PYTHON_DOCSTRING_TAGS` in the Epydoc field shape: ``:``
    directly, or spaces or tabs, one word without space, tab or ``:``, and ``:``.
    A line such as ``@todo fix it, IMPL_1, impl`` has no field shape and is left to
    the one-line parser.
    """
    if not start_sequence:
        return None
    idx = line.find(start_sequence)
    if idx == -1 or any(_is_alphanumeric(char) for char in line[:idx]):
        return None
    rest = line[idx + len(start_sequence) :]
    word_end = 0
    while word_end < len(rest) and rest[word_end].isalpha():
        word_end += 1
    tag = rest[:word_end]
    if tag not in PYTHON_DOCSTRING_TAGS or not _FIELD_SHAPE.match(rest, word_end):
        return None
    return tag


# Block tags of JSDoc, TSDoc and TypeScript's JSDoc support, and the inline tags that can
# start a line, which a one-line start sequence such as ``@`` also matches: ``@param a
# the first, thing`` would otherwise become a need with the id ``thing``.
JSDOC_TAGS = frozenset(
    {
        "abstract",
        "access",
        "alias",
        "alpha",
        "arg",
        "argument",
        "async",
        "augments",
        "author",
        "beta",
        "borrows",
        "callback",
        "class",
        "classdesc",
        "const",
        "constant",
        "constructor",
        "constructs",
        "copyright",
        "decorator",
        "default",
        "defaultValue",
        "defaultvalue",
        "deprecated",
        "desc",
        "description",
        "emits",
        "enum",
        "event",
        "eventProperty",
        "example",
        "exception",
        "experimental",
        "exports",
        "extends",
        "external",
        "file",
        "fileoverview",
        "fires",
        "func",
        "function",
        "generator",
        "global",
        "hideconstructor",
        "host",
        "ignore",
        "implements",
        "import",
        "inheritDoc",
        "inheritdoc",
        "inner",
        "instance",
        "interface",
        "internal",
        "jsx",
        "jsxFrag",
        "jsxImportSource",
        "jsxRuntime",
        "kind",
        "label",
        "lends",
        "license",
        "link",
        "linkcode",
        "linkplain",
        "listens",
        "member",
        "memberof",
        "method",
        "mixes",
        "mixin",
        "modifies",
        "module",
        "name",
        "namespace",
        "overload",
        "override",
        "overview",
        "package",
        "packageDocumentation",
        "param",
        "private",
        "privateRemarks",
        "prop",
        "property",
        "protected",
        "public",
        "readonly",
        "remarks",
        "requires",
        "return",
        "returns",
        "satisfies",
        "sealed",
        "see",
        "since",
        "static",
        "summary",
        "template",
        "this",
        "throws",
        "todo",
        "tutorial",
        "type",
        "typeParam",
        "typedef",
        "var",
        "variation",
        "version",
        "virtual",
        "yield",
        "yields",
    }
)


#: What ends a JSDoc tag: a space, a tab, a ``{type}``, the ``}`` of an inline tag, or the
#: end of the line. Locale-free: ubCode spells the same.
_JSDOC_TAG_END = re.compile(r"[ \t\n{}]|$")


def jsdoc_tag(line: str, start_sequence: str) -> str | None:
    """The JSDoc tag a line of a JSDoc comment starts with, if any.

    The line starts with one when, after comment decoration and whitespace (no
    alphanumeric character), it holds ``start_sequence`` directly followed by a tag of
    :data:`JSDOC_TAGS` that ends there: at a space, a tab, a ``{``, a ``}`` or the end of
    the line (``@param a text``, ``@param{number} a``, ``{@link Foo}``, ``@returns``).
    """
    if not start_sequence:
        return None
    idx = line.find(start_sequence)
    if idx == -1 or any(_is_alphanumeric(char) for char in line[:idx]):
        return None
    rest = line[idx + len(start_sequence) :]
    word_end = 0
    while word_end < len(rest) and rest[word_end].isalpha():
        word_end += 1
    tag = rest[:word_end]
    if tag not in JSDOC_TAGS or not _JSDOC_TAG_END.match(rest, word_end):
        return None
    return tag


#: What follows PowerShell's ``@`` sigil in a hashtable (``@{ }``) or an array
#: subexpression (``@( )``) literal.
POWERSHELL_LITERAL_OPENERS = ("{", "(")


# @PowerShell hashtable and array literals are no markers, IMPL_PS_10, impl, [FE_POWERSHELL]
def opens_powershell_literal(line: str, start_sequence: str) -> bool:
    """Whether the first ``start_sequence`` of ``line`` is directly followed by ``{``
    or ``(``, as the ``@`` of PowerShell's hashtable and array literals is: such a
    line is commented-out code or ``.EXAMPLE`` help, never a marker.
    """
    if not start_sequence:
        return False
    idx = line.find(start_sequence)
    if idx == -1:
        return False
    return line[idx + len(start_sequence) : idx + len(start_sequence) + 1] in (
        POWERSHELL_LITERAL_OPENERS
    )


# Doxygen's special commands, by name, as the Doxygen 1.19.0 manual lists them: a line
# of a Doxygen comment that a one-line start sequence such as ``@`` also matches (``@param
# clk Clock input, rising edge``) would otherwise become a need with the id ``rising
# edge``. The list the shared corpus file ``doxygen.yaml`` writes in its header, which
# ``test_doxygen_commands_are_the_corpus_list`` holds equal.
DOXYGEN_COMMANDS = frozenset(
    {
        "a",
        "addindex",
        "addtogroup",
        "anchor",
        "arg",
        "attention",
        "author",
        "authors",
        "b",
        "brief",
        "bug",
        "c",
        "callergraph",
        "callgraph",
        "category",
        "cite",
        "class",
        "code",
        "collaborationgraph",
        "concept",
        "cond",
        "copybrief",
        "copydetails",
        "copydoc",
        "copyright",
        "date",
        "def",
        "defgroup",
        "deprecated",
        "details",
        "diafile",
        "dir",
        "directorygraph",
        "docbookinclude",
        "docbookonly",
        "dontinclude",
        "dot",
        "dotfile",
        "doxyconfig",
        "e",
        "else",
        "elseif",
        "em",
        "emoji",
        "endcode",
        "endcond",
        "enddocbookonly",
        "enddot",
        "endhtmlonly",
        "endif",
        "endinternal",
        "endlatexonly",
        "endlink",
        "endmanonly",
        "endmermaid",
        "endmsc",
        "endparblock",
        "endrtfonly",
        "endsecreflist",
        "enduml",
        "endverbatim",
        "endxmlonly",
        "enum",
        "example",
        "exception",
        "extends",
        "file",
        "fileinfo",
        "fn",
        "groupgraph",
        "headerfile",
        "hidecallergraph",
        "hidecallgraph",
        "hidecollaborationgraph",
        "hidedirectorygraph",
        "hideenumvalues",
        "hidegroupgraph",
        "hideincludedbygraph",
        "hideincludegraph",
        "hideinheritancegraph",
        "hideinitializer",
        "hideinlinesource",
        "hiderefby",
        "hiderefs",
        "htmlinclude",
        "htmlonly",
        "idlexcept",
        "if",
        "ifnot",
        "image",
        "implements",
        "important",
        "include",
        "includedbygraph",
        "includedoc",
        "includegraph",
        "includelineno",
        "ingroup",
        "inheritancegraph",
        "interface",
        "internal",
        "invariant",
        "latexinclude",
        "latexonly",
        "li",
        "line",
        "lineinfo",
        "link",
        "mainpage",
        "maninclude",
        "manonly",
        "memberof",
        "mermaid",
        "mermaidfile",
        "module",
        "msc",
        "mscfile",
        "n",
        "name",
        "namespace",
        "noop",
        "nosubgrouping",
        "note",
        "overload",
        "p",
        "package",
        "page",
        "par",
        "paragraph",
        "param",
        "parblock",
        "plantumlfile",
        "post",
        "pre",
        "private",
        "privatesection",
        "property",
        "protected",
        "protectedsection",
        "protocol",
        "public",
        "publicsection",
        "pure",
        "qualifier",
        "raisewarning",
        "ref",
        "refitem",
        "related",
        "relatedalso",
        "relates",
        "relatesalso",
        "remark",
        "remarks",
        "requirement",
        "result",
        "return",
        "returns",
        "retval",
        "rtfinclude",
        "rtfonly",
        "sa",
        "satisfies",
        "secreflist",
        "section",
        "see",
        "short",
        "showdate",
        "showenumvalues",
        "showinitializer",
        "showinlinesource",
        "showrefby",
        "showrefs",
        "since",
        "skip",
        "skipline",
        "snippet",
        "snippetdoc",
        "snippetlineno",
        "startuml",
        "static",
        "struct",
        "subpage",
        "subparagraph",
        "subsection",
        "subsubparagraph",
        "subsubsection",
        "tableofcontents",
        "test",
        "throw",
        "throws",
        "todo",
        "tparam",
        "typedef",
        "union",
        "until",
        "var",
        "verbatim",
        "verbinclude",
        "verifies",
        "version",
        "vhdlflow",
        "warning",
        "weakgroup",
        "xmlinclude",
        "xmlonly",
        "xrefitem",
    }
)


#: What ends a Doxygen command: a space, a tab, a ``[`` as in ``@param[in]``, a ``{`` as
#: in ``@code{.vhd}``, or the end of the line. Locale-free.
_DOXYGEN_COMMAND_END = re.compile(r"[ \t\n\[{]|$")


def doxygen_tag(line: str, start_sequence: str) -> str | None:
    """The Doxygen command a line of a Doxygen comment starts with, if any.

    The line starts with one when, after comment decoration and whitespace (no
    alphanumeric character), it holds ``start_sequence`` directly followed by a command of
    :data:`DOXYGEN_COMMANDS` that ends there: at a space, a tab, a ``[``, a ``{`` or the end
    of the line (``@param clk text``, ``@param[in] clk``, ``@code{.vhd}``, ``@brief``).
    """
    if not start_sequence:
        return None
    idx = line.find(start_sequence)
    if idx == -1 or any(_is_alphanumeric(char) for char in line[:idx]):
        return None
    rest = line[idx + len(start_sequence) :]
    word_end = 0
    while word_end < len(rest) and rest[word_end].isalpha():
        word_end += 1
    tag = rest[:word_end]
    if tag not in DOXYGEN_COMMANDS or not _DOXYGEN_COMMAND_END.match(rest, word_end):
        return None
    return tag


#: What a Swift attribute's shape is after the start sequence: an identifier (an ASCII
#: letter or ``_``, then ASCII letters, digits and ``_``) directly followed by ``(``, as
#: the ``available`` attribute is. Locale-free: ubCode spells the same.
_SWIFT_ATTRIBUTE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\(")


# @A Swift attribute in a comment is no marker, IMPL_SWIFT_12, impl, [FE_SWIFT]
def swift_attribute(line: str, start_sequence: str) -> str | None:
    """The Swift attribute a line of a Swift comment starts with, if any: its name.

    The line starts with one when, after comment decoration and whitespace (no
    alphanumeric character), it holds ``start_sequence`` directly followed by an
    identifier and ``(``, with no whitespace between: a Swift attribute such as
    ``available`` or ``objc``, a DocC directive such as ``Available``, or an
    attribute-shaped example such as argument-parser's ``Flag``. Such a line is
    commented-out code or documentation, which the default style would otherwise split
    at its commas into a need (the analysis docs show the lines).
    """
    if not start_sequence:
        return None
    idx = line.find(start_sequence)
    if idx == -1 or any(_is_alphanumeric(char) for char in line[:idx]):
        return None
    match = _SWIFT_ATTRIBUTE.match(line, idx + len(start_sequence))
    return match.group(1) if match is not None else None


@dataclass
class OnelineParserInvalidWarning:
    """Invalid oneline comments."""

    sub_type: WarningSubTypeEnum
    msg: str


# @One-line comment parser for traceability markers, IMPL_OLP_1, impl, [FE_DEF, FE_CMT]
def oneline_parser(  # handel warnings
    oneline: str, oneline_config: OneLineCommentStyle
) -> dict[str, str | list[str] | int] | OnelineParserInvalidWarning | None:
    """
    Extract the string from the custom one-line comment style with the following steps.

    - Locate the start and end sequences
    - extract the string between them
    - return ``None`` for an empty content, whatever the start sequence
    - on a one-character start sequence, return ``None`` for a content without the
      field separator where more than one field is required: not a marker, and not a
      warning either. The rule is ubCode's, and so are its words: "when a
      single-character start_sequence (like `@`) matches but the content has no field
      delimiter at all, this is likely a stray match
      (e.g., Doxygen `@param`, `@brief`, `@return`) rather than a real marker.
      Treating these as NoMatch avoids noisy TooFewFields warnings on codebases with
      Doxygen annotations. Multi-character sequences (like `[[`) are specific enough
      that a missing delimiter should still produce a warning."
    - apply custom_split to split the strings into a list of fields by `field_split_char`
    - check the number of required fields and the max number of the given fields
    - split the strings located in the field with `type: list[str]` to a list of string
    - introduce the default values to those fields which are not given
    """
    # find indices start and end char
    start_idx = oneline.find(oneline_config.start_sequence)
    end_idx = oneline.rfind(oneline_config.end_sequence)
    if start_idx == -1 or end_idx == -1:
        # start or end sequences do not exist
        return None

    # A marker whose end sequence is the newline extends to the end of the
    # line, so an unanchored start sequence would swallow trailing prose. Anchor
    # such a marker to the start of the comment content: everything preceding
    # the start sequence must be comment decoration (`//`, `#`, `*`, ...) and
    # whitespace. A word character before it means the start sequence is part of
    # free-form prose (e.g. `// see @author, ...`) and the line is ignored
    # (issue #88). Explicitly-bounded markers (e.g. `[[ ... ]]`) are
    # self-delimiting and may appear anywhere, so they are exempt.
    if oneline_config.end_sequence == UNIX_NEWLINE and any(
        _is_alphanumeric(char) for char in oneline[:start_idx]
    ):
        return None

    # extract the string wrapped by start and end
    start_idx = start_idx + len(oneline_config.start_sequence)
    string = oneline[start_idx:end_idx].strip()

    # numbers of needs_fields which are required
    cnt_required_fields = oneline_config.get_cnt_required_fields()

    if not string:
        # nothing between the start and end sequences: not a marker either
        return None

    # a documentation tag such as `@param x`, not a marker (see the docstring)
    if (
        len(oneline_config.start_sequence) == 1
        and oneline_config.field_split_char not in string
        and cnt_required_fields > 1
    ):
        return None
    # indices of the field which has type:list[str]
    positions_list_str = oneline_config.get_pos_list_str()

    min_fields = cnt_required_fields
    max_fields = len(oneline_config.needs_fields)

    string_fields = [
        _field.strip(" ")
        for _field in custom_split(
            string, oneline_config.field_split_char, positions_list_str
        )
    ]
    if len(string_fields) < min_fields:
        return OnelineParserInvalidWarning(
            sub_type=WarningSubTypeEnum.too_few_fields,
            msg=f"{len(string_fields)} given fields, minimum is {min_fields}",
        )

    if len(string_fields) > max_fields:
        return OnelineParserInvalidWarning(
            sub_type=WarningSubTypeEnum.too_many_fields,
            msg=f"{len(string_fields)} given fields, maximum is {max_fields}",
        )
    resolved: dict[str, str | list[str] | int] = {}
    for idx in range(len(oneline_config.needs_fields)):
        field_name: str = oneline_config.needs_fields[idx]["name"]
        if len(string_fields) > idx:
            # given fields
            if is_newline_in_field(string_fields[idx]):
                # the case where the field contains a new line character
                return OnelineParserInvalidWarning(
                    sub_type=WarningSubTypeEnum.newline_in_field,
                    msg=f"Field '{field_name}' contains a newline character",
                )
            if oneline_config.needs_fields[idx]["type"] == "str":
                resolved[field_name] = string_fields[idx]
            elif oneline_config.needs_fields[idx]["type"] == "list[str]":
                # find the indices of "[" and "]"
                list_start_idx = string_fields[idx].find("[")
                list_end_idx = string_fields[idx].rfind("]")
                if list_start_idx == -1 or list_end_idx == -1:
                    # brackets are not  found
                    return OnelineParserInvalidWarning(
                        sub_type=WarningSubTypeEnum.missing_square_brackets,
                        msg=f"Field '{field_name}' with 'type': '{oneline_config.needs_fields[idx]['type']}' must be given with '[]' brackets",
                    )

                if list_start_idx != 0 or list_end_idx != len(string_fields[idx]) - 1:
                    # brackets are found but not at the beginning and the end
                    return OnelineParserInvalidWarning(
                        sub_type=WarningSubTypeEnum.not_start_or_end_with_square_brackets,
                        msg=f"Field '{field_name}' with 'type': '{oneline_config.needs_fields[idx]['type']}' must start with '[' and end with ']'",
                    )

                string_items = string_fields[idx][list_start_idx + 1 : list_end_idx]

                if not string_items.strip():
                    # the case where the empty string ("") or only spaces between "[" "]"
                    resolved[field_name] = []
                else:
                    items = [_item.strip() for _item in custom_split(string_items, ",")]
                    resolved[field_name] = [item.strip() for item in items]
        else:
            # for not given fields, introduce the default
            default = oneline_config.needs_fields[idx].get("default")
            if default is None:
                continue
            resolved[field_name] = default

    resolved["start_column"] = start_idx
    resolved["end_column"] = end_idx
    return resolved


def custom_split(
    string: str, delimiter: str, positions_list_str: list[int] | None = None
) -> list[str]:
    """
    A string shall be split with the following conditions:

    - To use special chars in literal , escape ('\') must be used
    - String shall be split by the given delimiter
    - In a field with `type: str`:
        - Special chars are delimiter, '\', '[' and ']'
    - In a field with `type: list[str]`:
        - Special chars are only '[' and ']'

    When the string is given without any fields with `type: list[str]` (positions_list_str=None),
    it's considered as it is in a field with `type: str`.
    """
    if positions_list_str is None:
        positions_list_str = []
    escape_chars = [delimiter, "[", "]", ESCAPE]
    field = []  # a list of string for a field
    fields: list[str] = []  # a list of string which contains
    leading_escape = False
    expect_closing_bracket = False

    for char in string:
        # +1 to locate the current field position
        current_field_idx = len(fields) + 1
        is_list_str_field = current_field_idx in positions_list_str

        if leading_escape:
            if char not in escape_chars:
                # leading escape is considered as a literal
                field.append(ESCAPE)
            field.append(char)
            leading_escape = False
            continue

        if char == ESCAPE and not is_list_str_field:
            leading_escape = True
            continue

        if char == delimiter:
            if is_list_str_field and expect_closing_bracket:
                # delimiter occurs in the field with type:list[str]
                field.append(char)
            else:
                fields.append("".join(field))
                field = []
            continue

        if is_list_str_field:
            if char == "[":
                expect_closing_bracket = True
            if char == "]":
                expect_closing_bracket = False

        field.append(char)

    # add last field
    fields.append("".join(field))
    return fields


def is_newline_in_field(field: str) -> bool:
    """
    Check if the field contains a new line character.
    """
    return UNIX_NEWLINE in field
