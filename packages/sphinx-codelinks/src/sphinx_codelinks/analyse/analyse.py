import json
import os
from collections.abc import Callable, Collection, Generator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from tree_sitter import Node as TreeSitterNode
from tree_sitter import Parser, Query, Tree

from sphinx_codelinks.analyse import (
    cpp_lexer,
    doxygen,
    id_list,
    multiline_parser,
    utils,
)
from sphinx_codelinks.analyse.doxygen_grammar import Syntax
from sphinx_codelinks.analyse.doxygen_rst import Messages
from sphinx_codelinks.analyse.entity import (
    Association,
    CodeScope,
    code_scope,
    is_doc_comment,
    scope_language,
)
from sphinx_codelinks.analyse.models import (
    CodeDefinition,
    DoxygenBlock,
    MarkedContentType,
    MultilineNeed,
    NeedIdRefs,
    OneLineNeed,
    SourceComment,
    SourceFile,
    SourceMap,
    WarningSubTypeEnum,
)
from sphinx_codelinks.analyse.oneline_parser import (
    OnelineParserInvalidWarning,
    _is_alphanumeric,
    docstring_tag,
    doxygen_tag,
    find_marker_matches,
    jsdoc_tag,
    oneline_parser,
    opens_powershell_literal,
    swift_attribute,
)
from sphinx_codelinks.analyse.references import _relative_posix
from sphinx_codelinks.config import (
    UNIX_NEWLINE,
    CommentCategory,
    OneLineCommentStyle,
    SourceAnalyseConfig,
)
from sphinx_codelinks.logger import get_logger
from sphinx_codelinks.source_discover.config import CommentType
from sphinx_codelinks.source_discover.source_discover import GitignoreGlobs

if TYPE_CHECKING:
    from sphinx_codelinks.analyse.preproc.headers import (
        ClosureMemo,
        SkippedSpan,
        UnitKey,
        UnitRecord,
    )
    from sphinx_codelinks.analyse.preproc.libclang_parser import LibclangComment
    from sphinx_codelinks.analyse.preproc.target import Decision

logger = get_logger(__name__)

# The last key of the marked content's sort. Two entries can start at one position
# only with overlapping markers (a need-id marker that ends with the one-line start
# sequence), which the configuration check does not refuse, or when a reference or a
# multi-line need starts a Doxygen block. Such a tie is listed references, then
# one-line needs, then multi-line needs, then Doxygen blocks, then definitions: an
# explicit rank, because the type names sort otherwise. Two
# references never tie: the marker matches of a line do not overlap
# (``find_marker_matches``).
_KIND_RANK: dict[MarkedContentType, int] = {
    MarkedContentType.need_id_refs: 0,
    MarkedContentType.need: 1,
    MarkedContentType.multiline_need: 2,
    MarkedContentType.doxygen_block: 3,
    MarkedContentType.code_definition: 4,
}

# Where the arguments of a file whose every libclang parse was refused are set, as its
# ``preprocessor_parse_refused`` warning names them (:meth:`SourceAnalyse._warn_parse_refused`).
_DATABASE = "the compilation database"
_TABLE = "the `[preprocessor]` table"
_NO_INCLUDER = "preprocessor_no_includer"
"""The code of the note about the headers no entry includes, ubCode's finding's
(:meth:`SourceAnalyse._note_undecided`)."""


def _char_column(src: bytes, byte_offset: int) -> int:
    """The column, in characters, of ``byte_offset`` in the UTF-8 ``src``."""
    line_start = src.rfind(b"\n", 0, byte_offset) + 1
    return len(src[line_start:byte_offset].decode("utf-8", errors="replace"))


def _shown_relative(path: Path, database: Path | None) -> str:
    """``path`` as a note names it (both canonical): relative to the directory of
    ``database``, climbing out of it with ``..`` where it must, ``/``-separated; as
    given when there is no database, or no relative path (another drive)."""
    if database is None:
        return path.as_posix()
    try:
        relative = os.path.relpath(path, database.parent)
    except ValueError:
        return path.as_posix()
    return Path(relative).as_posix()


def _count(n: int, noun: str) -> str:
    """Format ``n noun`` with a naive (append-s) plural for progress summaries."""
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _row_count(src_comment: SourceComment) -> int:
    """The rows a comment covers: a Rust ``///`` node's text ends with its newline, which
    starts no row of its own."""
    return src_comment.text.rstrip(b"\n").count(b"\n") + 1


#: The message of a ``marker_above_conditional`` warning.
ABOVE_CONDITIONAL_MSG = (
    "directly above a preprocessor conditional, so attached to no entity: "
    "put the marker inside the arm, above the definition"
)

#: How a tag warning names the tag it found.
_TAG_NAMES = {
    WarningSubTypeEnum.docstring_tag: "docstring tag",
    WarningSubTypeEnum.jsdoc_tag: "JSDoc tag",
    WarningSubTypeEnum.doxygen_tag: "Doxygen tag",
    WarningSubTypeEnum.swift_attribute: "Swift attribute",
}


def _is_jsdoc(text: bytes) -> bool:
    """Whether the comment ``text`` is a JSDoc comment: a block comment opened by
    exactly ``/**``, as JSDoc reads one (``/***`` and the empty ``/**/`` are not)."""
    return (
        text.startswith(b"/**")
        and not text.startswith(b"/***")
        and not text.startswith(b"/**/")
    )


def _docstring_contents(
    node: TreeSitterNode, raw: bytes, column: int
) -> list[tuple[str, int, int]]:
    """The content of each string of a docstring statement, between its quotes.

    Each with its 0-based row and its column, in characters: the quotes' column plus
    the prefix letters' and the delimiter's length. ``raw`` is the statement's text as
    the file writes it, ``column`` its column.
    """
    contents = []
    for string in node.named_children:
        if string.type != "string":
            continue
        kinds = {child.type: child for child in string.children}
        start, end = kinds.get("string_start"), kinds.get("string_end")
        if start is None or end is None:
            continue
        begin = start.end_byte - node.start_byte
        before = raw[:begin]
        row_start = before.rfind(b"\n") + 1
        content_column = len(before[row_start:].decode("utf-8", errors="replace"))
        if row_start == 0:
            content_column += column
        contents.append(
            (
                raw[begin : end.start_byte - node.start_byte].decode(
                    "utf-8", errors="replace"
                ),
                start.end_point.row,
                content_column,
            )
        )
    return contents


def _scanned_texts(
    src_comment: SourceComment, claimed_rows: set[int] | None
) -> list[tuple[str, int, int]]:
    """What the one-line and reference extractors scan of a comment.

    Each text comes with the 0-based row and the column, in characters, at which it
    starts. A docstring is scanned as its content, without the quotes; a block
    comment without its closing ``*/``, a PowerShell ``<# … #>`` comment without its
    ``#>``, and a legacy ``<!-- … -->`` comment without its ``-->``, which are not
    marker text. The rows a multi-line need claims are blanked.
    """
    node = src_comment.node
    if getattr(node, "type", None) == CommentCategory.docstring:
        texts = _docstring_contents(node, src_comment.text, src_comment.column)
    else:
        text = src_comment.text.decode("utf-8")
        if (text.startswith("/*") and text.endswith("*/")) or (
            text.startswith("<#") and text.endswith("#>")
        ):
            text = text[:-2]
        elif text.startswith("<!--") and text.endswith("-->"):
            text = text[:-3]
        texts = [(text, node.start_point.row, src_comment.column)]
    if claimed_rows:
        # a block's lines are its own: no one-line need and no reference in them
        texts = [
            (multiline_parser.blank_rows(text, row, claimed_rows), row, column)
            for text, row, column in texts
        ]
    return texts


@dataclass
class AnalyseWarning:
    file_path: str
    lineno: int
    msg: str
    type: str
    sub_type: str


@dataclass
class BuiltinHeaderWarnings:
    """What the libclang engine has already warned about clang's builtin headers, and
    the headers no compilation-database entry includes it has already noted.

    One object shared by several analyses makes each warning, and names each header in
    a note, once across all of them: the CLI shares one across its projects, a Sphinx
    build one across its directives and its scan of config-only projects.
    """

    files: set[Path] = field(default_factory=set)
    """The parsed files already warned about a builtin header they could not find."""
    unavailable: bool = False
    """Whether the shipped builtin headers were warned to be unavailable."""
    no_includer: set[Path] = field(default_factory=set)
    """The headers no entry includes already named in a ``preprocessor_no_includer``
    note, canonical (:meth:`SourceAnalyse._note_undecided`)."""


@dataclass(frozen=True)
class _Waiting:
    """A compiled source with no compilation-database entry, waiting for its includer."""

    position: int
    """Its index in ``src_files``."""
    path: Path
    database: Path | None
    """The database that applies to it."""
    candidates: tuple[Path, ...]
    """The main files of the database's entries whose ``#include`` lines name it,
    ordered by path."""


@dataclass(frozen=True)
class _Header:
    """A header no compilation-database entry lists, waiting for the entries that
    include it (useblocks/ubcode#4866)."""

    position: int
    """Its index in ``src_files``."""
    path: Path
    database: Path | None
    """Its own database (named, or found by the walk-up); ``None`` when there is none,
    and the databases the analysis found apply."""


def _start(comment: SourceComment) -> tuple[int, int]:
    """Where ``comment`` starts: its 0-based row and its column, in characters, in the
    file with its line breaks normalised (CRLF and a lone CR to LF). Both engines measure
    a comment so, so the tree-sitter comment and the libclang comment of one comment
    start alike."""
    return comment.node.start_point.row, comment.column


@dataclass(frozen=True)
class _DoxygenSource:
    """A C or C++ file the libclang engine read, as the Doxygen pass reads it under
    ``[preprocessor]``: the file as written, parsed with tree-sitter, beside the
    comments libclang kept of it."""

    parsed: SourceFile
    """The tree-sitter parse of the file as written: its comments, rows and names."""
    tree: Tree
    """That parse's tree, which the definitions are read from, a file without comments
    included."""
    kept: dict[tuple[int, int], SourceComment]
    """Each comment libclang kept of the file, by where it starts (:func:`_start`);
    empty when it kept none."""

    def keeps(self, comment: SourceComment) -> bool:
        """Whether libclang kept the comment of the parse ``comment`` is: one that starts
        where it does."""
        return _start(comment) in self.kept


@dataclass(frozen=True)
class _Recovered:
    """A C or C++ file's recovery copy, as the Doxygen pass reads it where it keeps the
    file's text (:func:`~sphinx_codelinks.analyse.doxygen.recovery_copy`): every
    conditional group that breaks the file's parse read by one arm, parsed as the file
    is."""

    parsed: SourceFile
    """The copy's parse: its comments, rows and names (read from the copy)."""
    tree: Tree
    """That parse's tree, which the file's definitions are read from."""
    source: bytes
    """The copy."""
    comments: dict[int, SourceComment]
    """The copy's comments, by their first byte (the file's, since the copy keeps every
    offset)."""
    heads: tuple[doxygen.MisreadHead, ...] = ()
    """The file's misread heads (:func:`~sphinx_codelinks.analyse.doxygen.
    misread_heads`), whose decorators the copy blanks."""
    depth: cpp_lexer.BraceDepth | None = None
    """The lexical brace depth of the file's own text, which its parse's readings are
    judged by where the copy reads them otherwise."""


def _recovered(
    src_path: Path,
    source: bytes,
    tree: Tree,
    parser: Parser,
    query: Query,
    kept: Collection[int] | None = None,
    parse_text: bytes | None = None,
) -> _Recovered | None:
    """The recovery copy of the C or C++ file ``src_path`` (``source`` as written, its
    parse ``tree``), parsed with ``parser`` as the file is (:func:`utils.parse_source`:
    a C++ file's own namespace macros are read from the copy), its comments captured
    with ``query``; ``None`` when the file is read as it is: its parse holds no error,
    and it has no decorator macro
    (:func:`~sphinx_codelinks.analyse.doxygen.decorator_spans`). Only such a file pays
    for the scan and the second parse; the copy's reading of a comment or a definition
    is taken where it is better or sound
    (:func:`~sphinx_codelinks.analyse.doxygen.recovery_copy`).

    :param kept: Under ``[preprocessor]``, the rows the comments libclang kept of the
        file start on, which decide the arm a group is read by.
    :param parse_text: The text the file's tree was parsed from
        (:attr:`~sphinx_codelinks.analyse.entity.CppNames.parse_text`), when it is not
        ``source``.
    """
    # the heads and decorators are read from the text the tree was parsed from, where
    # an invocation of the file's own namespace macros is a block, never a macro line
    parsed_text = parse_text if parse_text is not None else source
    heads = doxygen.misread_heads(parsed_text)
    decorators = doxygen.decorator_spans(
        tree.root_node, heads, doxygen.member_decorators(parsed_text)
    )
    if not tree.root_node.has_error and not decorators:
        return None
    text = source.decode("utf-8", errors="replace")
    copy = doxygen.recovery_copy(
        source, tree.root_node, text.split(UNIX_NEWLINE), kept, decorators
    )
    if copy is None:
        return None
    recovered_tree, cpp_names = utils.parse_source(
        copy.text, parser, CommentType.cpp, src_path
    )
    parsed = SourceFile(src_path.absolute())
    parsed.cpp_names = cpp_names
    parsed.lines = copy.text.decode("utf-8", errors="replace").split(UNIX_NEWLINE)
    parsed.brace_depth = cpp_lexer.BraceDepth(
        cpp_names.parse_text if cpp_names is not None else copy.text
    )
    parsed.misread_heads = tuple(
        head
        for head in heads
        if not doxygen.head_recovered(recovered_tree.root_node, head)
    )
    comments = [
        SourceComment(node, _char_column(copy.text, node.start_byte))
        for node in utils.captured_comments(recovered_tree, query) or []
    ]
    parsed.add_comments(comments)
    return _Recovered(
        parsed,
        recovered_tree,
        copy.text,
        {comment.node.start_byte: comment for comment in comments},
        tuple(heads),
        cpp_lexer.BraceDepth(parse_text if parse_text is not None else source),
    )


def _merged_definitions(
    own: Sequence[CodeDefinition],
    copied: Sequence[CodeDefinition],
    copy_depth: cpp_lexer.BraceDepth | None = None,
) -> list[CodeDefinition]:
    """The definitions of a file with a recovery copy, one per place a definition
    starts, ordered by it: where only one parse has one, that one; where both do, the
    copy's when the file's holds an error, or when the two name different functions
    (qualified name, kind or signature) and the copy's is sound
    (:func:`~sphinx_codelinks.analyse.doxygen.sound`); else the file's."""

    def start(definition: CodeDefinition) -> tuple[int, int]:
        return (
            definition.source_map["start"]["row"],
            definition.source_map["start"]["column"],
        )

    def names(definition: CodeDefinition) -> tuple[str | None, str | None, str | None]:
        scope = definition.scope
        return (
            None if scope is None else scope["qualified_name"],
            None if scope is None else scope["entity_kind"],
            definition.signature,
        )

    def sound(definition: CodeDefinition) -> bool:
        node = definition.tagged_scope
        return (
            node is not None
            and copy_depth is not None
            and doxygen.sound(node, copy_depth)
        )

    by_start = {start(d): d for d in own}
    for definition in copied:
        mine = by_start.get(start(definition))
        if (
            mine is None
            or _holds_error(mine)
            or (names(mine) != names(definition) and sound(definition))
        ):
            by_start[start(definition)] = definition
    return [by_start[key] for key in sorted(by_start)]


def _holds_error(definition: CodeDefinition) -> bool:
    """Whether a definition's node holds an error."""
    node = definition.tagged_scope
    return node is not None and node.has_error


@dataclass(frozen=True)
class _Unit:
    """A compilation-database entry, as a unit a header is read through."""

    key: "UnitKey"
    database: Path
    """The database as the analysis names it."""
    args: list[str]
    """Its arguments, its target decided, with clang's builtin headers."""
    entry_args: list[str]
    """Its arguments, its target decided, as the entry gives them."""
    decision: "Decision"
    record: "UnitRecord"


class SourceAnalyse:
    def __init__(
        self,
        analyse_config: SourceAnalyseConfig,
        *,
        name: str = "",
        builtin_header_warnings: BuiltinHeaderWarnings | None = None,
        unit_memo: "dict[UnitKey, UnitRecord] | None" = None,
    ) -> None:
        """
        :param builtin_header_warnings: What was already warned about clang's builtin
            headers, shared with other analyses so that each warning is made once
            across them all; by default this analysis' own.
        :param unit_memo: What each compilation-database entry contributes to the
            headers it includes, kept between analyses (the Sphinx environment keeps
            one), so that an entry whose files did not change is not parsed again; by
            default this analysis' own.
        """
        self.name = name
        self.analyse_config = analyse_config
        self.src_files: list[SourceFile] = []
        self.src_comments: list[SourceComment] = []
        self.need_id_refs: list[NeedIdRefs] = []
        self.oneline_needs: list[OneLineNeed] = []
        self.multiline_needs: list[MultilineNeed] = []
        self.doxygen_blocks: list[DoxygenBlock] = []
        """The Doxygen blocks that document an entity, the file or a group, read only
        with ``get_doxygen_needs`` on."""
        self.definitions: list[CodeDefinition] = []
        """The C and C++ function definitions of the files
        ``doxygen_needs.implementation.files`` matches, read only with
        ``get_doxygen_needs`` on and ``implementation`` configured."""
        self.all_marked_content: list[
            NeedIdRefs | OneLineNeed | MultilineNeed | DoxygenBlock | CodeDefinition
        ] = []
        self._placements: dict[
            int,
            tuple[
                Association | utils.Unattached | None,
                TreeSitterNode | None,
                CodeScope | None,
                utils.Unattached | None,
            ],
        ] = {}
        """Each comment's attachment, by ``id()``, made once whichever pass asks."""
        self._libclang_engine = False
        """Whether the files were read by the libclang engine, whose comments the
        Doxygen pass does not read: it reads :attr:`_doxygen_sources` instead."""
        self._doxygen_sources: list[_DoxygenSource] = []
        """Under the libclang engine with ``get_doxygen_needs`` on, each file it read,
        as the Doxygen pass reads it (:meth:`_parse_for_doxygen`)."""
        self._definition_sources: list[tuple[SourceFile, Tree, bytes]] = []
        """Each file whose definitions are read (:meth:`_reads_definitions_of`): its
        tree-sitter parse, a file without comments included, and its text; its recovery
        copy's when it has one."""
        self._macro_comments: list[tuple[Path, list[tuple[int, str]]]] = []
        """With ``get_doxygen_needs`` on, the member comments each C or C++ file's parse
        reads as a macro's value (:func:`~sphinx_codelinks.analyse.doxygen.
        macro_value_comments`), which the Doxygen pass warns about; files without
        comments included."""
        self._recovered: dict[int, _Recovered] = {}
        """With ``get_doxygen_needs`` on, each C or C++ file's recovery copy, by
        ``id()`` of the file the Doxygen pass reads (:func:`_recovered`), when it has
        one: its blocks are placed through the copy's tree."""
        implementation = analyse_config.doxygen_needs_config.implementation
        self._implementation_files: GitignoreGlobs | None = (
            GitignoreGlobs(implementation.files)
            if analyse_config.get_doxygen_needs
            and implementation is not None
            and analyse_config.comment_type == CommentType.cpp
            else None
        )
        """The files whose function definitions are read, while they are read at all:
        with ``get_doxygen_needs`` on and ``implementation`` configured, in a C and C++
        project."""
        # Use explicitly configured git_root if provided, otherwise auto-detect
        if self.analyse_config.git_root is not None:
            self.git_root: Path | None = self.analyse_config.git_root.resolve()
        else:
            self.git_root = utils.locate_git_root(self.analyse_config.src_dir)
        self.git_remote_url: str | None = (
            utils.get_remote_url(self.git_root) if self.git_root else None
        )
        self.git_commit_rev: str | None = (
            utils.get_current_rev(self.git_root) if self.git_root else None
        )
        self.project_path: Path = self.git_root or self.analyse_config.src_dir
        self.warnings: list[AnalyseWarning] = []
        """The analysis' warnings, one-line and multi-line alike, in extraction order."""
        # Per-run memo of parsed compile_commands.json, keyed by DB path, so the
        # database is read once per run instead of once per source file.
        self._flags_map_cache: dict[Path, dict[Path, list[str]] | None] = {}
        # Each database entry's target decision, by the same keys (see
        # ``_flags_map_for``).
        self._decisions_cache: dict[Path, dict[Path, Decision]] = {}
        # Every entry of each database, in order (``_entries_for``).
        self._entries_cache: dict[
            Path, list[tuple[Path, int, list[str], Decision]] | None
        ] = {}
        # Per-run memo of each database's inclusion index (included file -> the
        # entries' main files that include it), built only when a source needs it.
        self._inclusion_index_cache: dict[Path, dict[Path, list[Path]]] = {}
        # The readable databases the analysis' files resolved to, in the order found:
        # a header with no database of its own is read through their entries.
        self._databases_found: dict[Path, None] = {}
        # what the lexical closures of this analysis' units share (each file's
        # directives, each lookup of a name), made with the first
        self._closure_memo: ClosureMemo | None = None
        self.unit_memo: dict[UnitKey, UnitRecord] = (
            unit_memo if unit_memo is not None else {}
        )
        """What each compilation-database entry contributes to the headers it
        includes, by entry (:mod:`.preproc.headers`)."""
        self.builtin_header_warnings = (
            builtin_header_warnings
            if builtin_header_warnings is not None
            else BuiltinHeaderWarnings()
        )
        self.dependencies: set[Path] = set()
        """Files besides ``src_files`` the extraction read: the main file of every
        entry tried as a source's includer, the files its unit included that are not
        system headers, and the database. An edit to one of them can change what is
        extracted."""

    @property
    def oneline_warnings(self) -> list[AnalyseWarning]:
        """The old name of :attr:`warnings`, kept for one release; read-only."""
        return self.warnings

    def read_source(self, src_path: Path) -> str | None:
        """The text of ``src_path``, decoded as UTF-8 (:func:`.utils.decode_source`),
        or ``None`` for a file that is not UTF-8 text, which is skipped with a
        ``not_text`` warning naming it and the first byte that stops it."""
        text = utils.decode_source(src_path.read_bytes())
        if isinstance(text, utils.NotText):
            logger.warning(
                f"codelinks: skipping {src_path} — {text.reason}",
                subtype="not_text",
                location=f"{src_path}:{text.line}",
            )
            return None
        return text

    def get_src_strings(self) -> Generator[tuple[Path, bytes], Any, None]:
        """Load source files and extract their content."""
        for src_path in self.analyse_config.src_files:
            text = self.read_source(src_path)
            if text is None:
                continue
            # Normalize all line endings to Unix LF
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            yield src_path, text.encode("utf-8")

    def create_src_objects(self) -> None:
        comment_type = self.analyse_config.comment_type
        # One (parser, query) pair per distinct grammar actually needed, built
        # lazily so a parser is never rebuilt per file. Every comment type
        # except TypeScript uses a single grammar for the whole run;
        # TypeScript alone varies its grammar per file (utils.ts_grammar_key)
        # because a legacy TypeScript-only cast parses as JSX under the wrong
        # grammar — see the CommentType.ts branch of utils.init_tree_sitter.
        parser_cache: dict[str, tuple[Parser, Query]] = {}

        for src_path, src_string in self.get_src_strings():
            # `comment_type` is normally a CommentType member, but a few call
            # sites carry it as a plain (possibly invalid) str instead — see
            # SourceAnalyseConfig.comment_type — so key on `str(comment_type)`
            # rather than `.value`, which only the enum has.
            cache_key = (
                utils.ts_grammar_key(src_path)
                if comment_type == CommentType.ts
                else str(comment_type)
            )
            if cache_key not in parser_cache:
                parser_cache[cache_key] = utils.init_tree_sitter(comment_type, src_path)
            parser, query = parser_cache[cache_key]

            tree, cpp_names = utils.parse_source(
                src_string, parser, comment_type, src_path
            )
            src_file = SourceFile(src_path.absolute())
            src_file.cpp_names = cpp_names
            recovered = (
                _recovered(
                    src_path,
                    src_string,
                    tree,
                    parser,
                    query,
                    parse_text=None if cpp_names is None else cpp_names.parse_text,
                )
                if self.analyse_config.get_doxygen_needs
                and comment_type == CommentType.cpp
                else None
            )
            if recovered is not None:
                self._recovered[id(src_file)] = recovered
                src_file.misread_heads = recovered.heads
                src_file.brace_depth = recovered.depth
            if (
                self.analyse_config.get_doxygen_needs
                and comment_type == CommentType.cpp
            ):
                self._note_macro_comments(src_path, tree)
            if self._reads_definitions_of(src_path):
                # a file without comments has definitions all the same
                self._definition_sources.append((src_file, tree, src_string))
            comments: list[TreeSitterNode] | None = utils.captured_comments(tree, query)
            if not comments:
                continue
            src_comments: list[SourceComment] = [
                SourceComment(node, _char_column(src_string, node.start_byte))
                for node in comments
            ]
            src_file.add_comments(src_comments)
            if (
                self.analyse_config.get_multiline_needs
                or self.analyse_config.get_doxygen_needs
            ):
                # what precedes a comment on its row, and its column in characters
                src_file.lines = src_string.decode("utf-8").split(UNIX_NEWLINE)
            self.src_files.append(src_file)
            self.src_comments.extend(src_comments)

    def _flags_map_for(self, db_path: Path) -> dict[Path, list[str]] | None:
        """Return the parsed compile_commands.json for ``db_path``, memoized.

        The database is read and parsed once per run instead of once per source
        file (O(files x entries) -> O(entries)). A present-but-malformed or
        unreadable database is warned once and cached as ``None`` so callers fall
        back to the configured defines without re-reading or re-warning per file.

        Each entry's arguments carry the target decided for it
        (:func:`.preproc.target.decide`), whose decision ``_decisions_cache`` keeps:
        every parse of an entry, its own or as an includer, reads them so. A file
        compiled more than once keeps its last entry here (every entry is a unit a
        header is read through: :meth:`_entries_for`).
        """
        if db_path in self._flags_map_cache:
            return self._flags_map_cache[db_path]
        entries = self._entries_for(db_path)
        if entries is None:
            self._flags_map_cache[db_path] = None
            return None
        flags: dict[Path, list[str]] = {}
        decisions: dict[Path, Decision] = {}
        for path, _ordinal, args, decision in entries:
            flags[path], decisions[path] = args, decision
        self._flags_map_cache[db_path] = flags
        self._decisions_cache[db_path] = decisions
        return flags

    def _entries_for(
        self, db_path: Path
    ) -> list[tuple[Path, int, list[str], "Decision"]] | None:
        """Every entry of ``db_path``, in the database's order: its main file, its
        ordinal among that file's entries, its arguments with the target decided for
        it and the decision; memoized. ``None``, warned once, for a database that
        cannot be read."""
        from sphinx_codelinks.analyse.preproc import compile_db, target

        if db_path in self._entries_cache:
            return self._entries_cache[db_path]
        try:
            database = compile_db.load_entries(db_path)
        except (OSError, ValueError, TypeError) as exc:
            logger.warning(
                f"codelinks: failed to read {db_path} ({exc}); "
                f"falling back to the configured defines"
            )
            self._entries_cache[db_path] = None
            return None
        entries: list[tuple[Path, int, list[str], Decision]] = []
        ordinals: dict[Path, int] = {}
        for path, entry in database:
            ordinal = ordinals.get(path, 0)
            ordinals[path] = ordinal + 1
            args, decision = target.decide(
                entry.args,
                entry=True,
                compiler=entry.compiler_target,
                setting=self._target_setting(),
                modelled=target.modelled_by,
                reads_the_rest=target.reads_the_rest,
            )
            entries.append((path, ordinal, args, decision))
        self._entries_cache[db_path] = entries
        return entries

    def _target_setting(self) -> str | None:
        """The ``[preprocessor] target`` setting, if one is set."""
        preproc = self.analyse_config.preprocessor
        return preproc.target if preproc is not None else None

    def _entry_decision(self, db_path: Path, main: Path) -> "Decision":
        """The target decision of ``db_path``'s entry for ``main``."""
        from sphinx_codelinks.analyse.preproc import target

        return self._decisions_cache.get(db_path, {}).get(main, target.HOST)

    def _defines_args(self) -> tuple[list[str], "Decision"]:
        """The ``defines`` path's arguments, for the ``target`` setting's target, else
        the host's: a file with no entry of its own reads the setting alone (not the
        target the database's entries declare, which without their flags would blank
        arms their build compiles)."""
        from sphinx_codelinks.analyse.preproc import compile_db, target

        preproc = self.analyse_config.preprocessor
        if preproc is None:
            return [], target.HOST
        return target.decide(
            compile_db.defines_to_args(preproc.defines, preproc.includes, preproc.std),
            entry=False,
            setting=preproc.target,
            modelled=target.modelled_by,
        )

    def _compile_db_for(self, src_path: Path) -> Path | None:
        """The compilation database that applies to ``src_path``, if one is named
        or found (an explicit path that is not a readable file included)."""
        from sphinx_codelinks.analyse.preproc import compile_db

        preproc = self.analyse_config.preprocessor
        if preproc is None:
            return None
        if preproc.compile_commands is not None:
            return preproc.compile_commands
        return compile_db.find_compile_db(src_path, self.project_path)

    def _resolve_preproc_args(self, src_path: Path) -> list[str] | None:
        """The arguments ``src_path`` is parsed with (:meth:`_resolve_preproc`)."""
        resolved = self._resolve_preproc(src_path)
        return resolved[0] if resolved is not None else None

    def _resolve_preproc(
        self, src_path: Path
    ) -> tuple[list[str], "Decision", bool] | None:
        """The arguments ``src_path`` is parsed with, its target decided, the decision,
        and whether they are its own compilation-database entry's (else the ``defines``
        path's); ``None`` for a file the database has no entry for: a compiled source
        (read through an entry that includes it, or skipped), and a header (read through
        every entry that includes it, :meth:`_read_headers`, also when no database
        applies to it and the analysis' others do)."""
        from sphinx_codelinks.analyse.preproc import compile_db, target

        # `run()` calls this (via create_src_objects_libclang) only when
        # `preprocessor is not None`, but keep the guard: it narrows the type for
        # the checker and is a cheap defense (an `assert` would trip bandit S101).
        preproc = self.analyse_config.preprocessor
        if preproc is None:
            return [], target.HOST, False
        db_path = self._compile_db_for(src_path)
        if db_path is not None and db_path.is_file():
            flags = self._flags_map_for(db_path)
            if flags is None:
                # Present-but-malformed/unreadable DB (warned once in the helper):
                # fall back to the configured defines so extraction still runs.
                return *self._defines_args(), False
            self._databases_found.setdefault(db_path, None)
            key = src_path.absolute().resolve()
            args = flags.get(key)
            if args is not None:
                return args, self._entry_decision(db_path, key), True
            # Absent from the DB. compile_commands.json lists only compiled
            # translation units, never headers — so a header here is read through
            # every entry that includes it, else standalone with the global defines
            # (useblocks/ubcode#4866). A compiled source absent from the DB has no
            # arguments of its own: it is read through an entry that includes it, or
            # skipped (spec §3.3).
            return None
        # No readable DB. `find_compile_db` only ever returns a real file, so a
        # non-None `db_path` that reaches here is an explicit `compile_commands`
        # path that is not a readable file (typo/missing): warn and fall back
        # rather than skip silently. A genuinely absent DB (db_path is None) just
        # falls back to the manual defines applied globally.
        if db_path is not None:
            logger.warning(
                f"codelinks: compile_commands path {db_path} is not a readable "
                f"file; falling back to the configured defines"
            )
            return *self._defines_args(), False
        if not compile_db.is_translation_unit_source(src_path):
            # a header: through the entries of the databases the analysis found
            return None
        return *self._defines_args(), False

    def _with_builtin_headers(self, args: list[str]) -> list[str]:
        """``args`` with the resource directory that gives a parse clang's builtin
        headers (:func:`.preproc.builtin_headers.resource_dir_args`); warns once (see
        :class:`BuiltinHeaderWarnings`) when the headers that ship with the package
        are wanted but missing."""
        from sphinx_codelinks.analyse.preproc import builtin_headers

        preproc = self.analyse_config.preprocessor
        configured = preproc.resource_dir if preproc is not None else None
        args, unavailable = builtin_headers.resource_dir_args(args, configured)
        if unavailable and not self.builtin_header_warnings.unavailable:
            self.builtin_header_warnings.unavailable = True
            logger.warning(
                f"codelinks: clang's builtin headers are not under "
                f"{builtin_headers.BUNDLED_RESOURCE_DIR / 'include'}, so C/C++ files "
                f"are parsed without them, and an #if on what <stddef.h>, <stdint.h>, "
                f"<limits.h> or <stdatomic.h> define may take the wrong branch; set "
                f"resource_dir in [analyse.preprocessor] to a clang resource directory "
                f"(clang -print-resource-dir)",
                subtype="builtin_header",
            )
        return args

    def _warn_missing_builtin_header(
        self, path: Path, tu: Any, args: list[str]
    ) -> None:
        """Warn, once per parsed file (see :class:`BuiltinHeaderWarnings`), when its
        parse found no builtin header. When its arguments ``args`` leave clang's
        builtin headers out (``-nostdinc``), the warning names that flag, which no
        ``resource_dir`` overrides; otherwise it points at ``resource_dir``."""
        from sphinx_codelinks.analyse.preproc import builtin_headers, compile_db

        warned = self.builtin_header_warnings.files
        if path in warned:
            return
        missing = builtin_headers.missing_builtin_header(
            tu, compile_db.working_directory(args)
        )
        if missing is None:
            return
        warned.add(path)
        name, file, line = missing
        where = f" (included at {file}:{line})" if file is not None else ""
        excluding = builtin_headers.excluding_flag(args)
        remedy = (
            f"the compile command's {excluding} leaves clang's builtin headers out"
            if excluding is not None
            else "set resource_dir in [analyse.preprocessor] to a clang resource "
            "directory that has it (clang -print-resource-dir)"
        )
        logger.warning(
            f"codelinks: {path}: clang's builtin header '{name}' was not "
            f"found{where}, so an #if on what it defines takes its #else branch; "
            f"{remedy}",
            subtype="builtin_header",
        )

    def _read_active(
        self, path: Path, args: list[str], decision: "Decision", *, orphan: bool
    ) -> tuple[list["LibclangComment"], str, int]:
        """The active comments of ``path`` parsed with ``args`` for ``decision``, the
        triple libclang parsed it for, and how many of its arms are read as written for
        a condition the configuration does not decide; warns about a builtin header the
        parse did not find. A file whose target is unknown is read as written
        (:attr:`.preproc.target.Decision.unknown`): every comment is kept, and no
        builtin header changes which arms are read. A header no compilation-database
        entry includes (``orphan``) leaves out only the arms its configuration decides
        (:mod:`.preproc.decided`, useblocks/ubcode#4866 slice 2: a stated target's
        macros decide only when the ``target`` setting states it); every other file,
        every arm its parse skips.

        :raises clang.cindex.TranslationUnitLoadError: libclang could not load it.
        """
        from sphinx_codelinks.analyse.preproc import libclang_parser, target
        from sphinx_codelinks.analyse.preproc.decided import Stated

        triples: list[str] = []

        def on_parse(tu: Any) -> None:
            if not decision.unknown:
                self._warn_missing_builtin_header(path, tu, args)
            triples.append(target.triple_of(tu))

        if orphan:
            stated = Stated.of(
                args, target=decision.source is target.TargetSource.setting
            )
            comments, undecided = libclang_parser.extract_decided_comments(
                path, args, stated, on_parse=on_parse, as_written=decision.unknown
            )
            return comments, triples[0], undecided
        comments = libclang_parser.extract_active_comments(
            path, args, on_parse=on_parse, as_written=decision.unknown
        )
        return comments, triples[0], 0

    def _warn_target(
        self, path: Path, decision: "Decision", read_for: str, *, includer: bool
    ) -> None:
        """Warn, at its first line, that ``path`` is read for ``read_for`` (the triple
        libclang parsed it for), not for the target its build declares, which the
        loaded libclang does not model or refused the entry's flags with (``decision``;
        through its includer when ``includer``), or that it is read as written, its
        target unknown."""
        message = decision.message(str(path), read_for, includer)
        if message is not None:
            logger.warning(
                message,
                subtype="preprocessor_target_unknown",
                location=f"{path}:1",
            )

    def _warn_parse_refused(
        self,
        path: Path,
        decision: "Decision",
        *,
        whose: str,
        fix_in: str,
        includer: bool = False,
    ) -> None:
        """Warn, at its first line, that ``path`` is read as written without libclang
        because libclang refused every parse of it for a target it reads (``decision``:
        :meth:`.preproc.target.Decision.refused`), with the arguments of what ``whose``
        names (its own compilation-database entry, the entry of its includer, or the
        ``[preprocessor]`` table), which are set in ``fix_in``; through its includer
        when ``includer``."""
        message = decision.refused_message(str(path), whose, fix_in, includer=includer)
        if message is not None:
            logger.warning(
                message,
                subtype="preprocessor_parse_refused",
                location=f"{path}:1",
            )

    def _includer_candidates(self, db_path: Path, src_path: Path) -> list[Path]:
        """The main files of ``db_path``'s entries whose ``#include`` lines name
        ``src_path``, ordered by path (see :mod:`.preproc.includer`)."""
        from sphinx_codelinks.analyse.preproc import includer

        if db_path not in self._inclusion_index_cache:
            flags = self._flags_map_for(db_path) or {}
            self._inclusion_index_cache[db_path] = includer.inclusion_index(flags)
        return self._inclusion_index_cache[db_path].get(src_path.resolve(), [])

    def _read_through_includers(
        self, waiting: list[_Waiting]
    ) -> dict[int, list["LibclangComment"]]:
        """Read each waiting source through its includer; warn about the rest.

        A source's includer is the first of its candidates, by path, whose parse
        confirms that its main file includes the source (the lexical scan cannot see
        ``#if`` arms). The candidates are parsed in path order across every waiting
        source, each once, and each unit is released before the next is parsed: when
        a candidate is parsed it is the next candidate of every source that lists
        it, so it is never needed again. One libclang cannot load confirms nothing.

        A candidate whose target is unknown (:attr:`.preproc.target.Decision.unknown`),
        as decided or after its parse was refused, is not parsed for that, and one whose
        every parse is refused for a target it reads
        (:meth:`.preproc.target.Decision.refused`, useblocks/ubcode#4862) has none: no
        parse decides which of its ``#include`` lines it compiles, so its ``#include``
        lines confirm (the lexical candidates), and each source it includes is read as
        written, without libclang (:meth:`_read_without_libclang`); but only a source
        no candidate whose parse reads confirms, as a parse that confirms decides more
        than the text does. Such candidates come after every other one, in path order
        among themselves.

        :return: The comments read, by the source's position in ``src_files``.
        """
        from sphinx_codelinks.analyse.preproc import (
            compile_db,
            libclang_parser,
            loader,
            target,
        )

        translation_unit_load_error = (
            loader.load_clang_cindex().TranslationUnitLoadError
        )
        read: dict[int, list[LibclangComment]] = {}
        # the candidates read as written (their target unknown, or every parse of them
        # refused), with their decisions: they confirm after every other one
        unknown: dict[tuple[Path, Path], Decision] = {}
        # each unread source's next candidate, by position
        next_candidate = {w.position: 0 for w in waiting}
        unread = {w.position: w for w in waiting}
        while True:
            heads = {
                (w.database, w.candidates[next_candidate[position]])
                for position, w in unread.items()
                if w.database is not None
                and next_candidate[position] < len(w.candidates)
            }
            if not heads:
                break
            database, main = min(
                heads, key=lambda head: (os.fsencode(head[1]), os.fsencode(head[0]))
            )
            entry_args = (self._flags_map_for(database) or {})[main]
            args = self._with_builtin_headers(entry_args)
            self.dependencies.update((database, main))
            decision = self._entry_decision(database, main)
            read_for = ""
            tu = None
            includes: set[Path] = set()
            # where each file the unit includes starts, found once for the unit
            starts: dict[tuple[int, int, int], Any] = {}
            if not decision.unknown:
                try:
                    tu, args, decision = target.parse_or_again(
                        args,
                        decision,
                        lambda attempt, _decision, main=main: (
                            libclang_parser.parse_translation_unit(main, attempt)
                        ),
                        translation_unit_load_error,
                    )
                except target.AllRefused as refused:
                    # its target known, or its command refused, no parse reads it:
                    # its #include lines confirm, as an unknown one's do
                    # (useblocks/ubcode#4862), worded by what libclang reported
                    decision = refused.decision.after_every_refusal(
                        entry_args, command=loader.refused_by_command(refused.error)
                    )
                    if decision.parse_refused:
                        logger.debug(
                            f"codelinks: every parse of {main} was refused; its "
                            f"#include lines confirm the sources it includes"
                        )
            if decision.unknown or decision.parse_refused:
                # no parse decides which of its #include lines it compiles: its
                # #include lines confirm, once no candidate whose parse reads has
                tu = None
                unknown[(database, main)] = decision
            if tu is not None:
                read_for = target.triple_of(tu)
                self._warn_missing_builtin_header(main, tu, args)
                working_directory = compile_db.working_directory(args)
                includes = libclang_parser.main_file_inclusions(tu, working_directory)
                starts = libclang_parser.unit_starts(tu)
                self.dependencies.update(
                    libclang_parser.included_files(tu, working_directory, starts)
                )
            for position, w in list(unread.items()):
                if w.database != database or next_candidate[position] >= len(
                    w.candidates
                ):
                    continue
                if w.candidates[next_candidate[position]] != main:
                    continue
                if tu is not None and w.path.resolve() in includes:
                    logger.debug(
                        f"codelinks: reading {w.path} through {main}, which includes it"
                    )
                    read[position] = libclang_parser.extract_included_active_comments(
                        tu, w.path, starts=starts
                    )
                    self._warn_target(w.path, decision, read_for, includer=True)
                    del unread[position]
                else:
                    next_candidate[position] += 1
            # released before the next candidate is parsed, with what is made of it
            del tu, starts
        for position, w in list(unread.items()):
            first = next(
                (main for main in w.candidates if (w.database, main) in unknown), None
            )
            if first is None or w.database is None:
                continue
            decision = unknown[(w.database, first)]
            logger.debug(
                f"codelinks: reading {w.path} as written through {first}, whose "
                f"#include lines name it and which no parse reads"
            )
            read[position] = self._read_without_libclang(w.path)
            if decision.parse_refused:
                self._warn_parse_refused(
                    w.path,
                    decision,
                    whose=f"the compilation-database entry of its includer {first}",
                    fix_in=_DATABASE,
                    includer=True,
                )
            else:
                self._warn_target(w.path, decision, "", includer=True)
            del unread[position]
        for w in unread.values():
            logger.warning(
                f"codelinks: skipping {w.path} — it has no entry in "
                f"{w.database} and no entry of it includes it",
                subtype="not_in_compile_database",
            )
        return read

    def _read_without_libclang(self, path: Path) -> list["LibclangComment"]:
        """The comments of ``path`` read as written without libclang, by the
        tree-sitter engine: for a file whose every parse was refused (its target
        unknown, or known: :meth:`.preproc.target.Decision.refused`), and a source read
        through an includer whose target is unknown or whose every parse was refused.
        No parse decides anything for either, so nothing is lost: every comment is
        kept, attached to no entity, as the libclang engine keeps them."""
        from sphinx_codelinks.analyse.preproc.libclang_parser import LibclangComment

        text = path.read_text(encoding="utf-8", errors="replace")
        source = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        parser, query = utils.init_tree_sitter(CommentType.cpp, path)
        tree, _ = utils.parse_source(source, parser, CommentType.cpp, path)
        return [
            LibclangComment(
                node.text or b"",
                node.start_point.row,
                _char_column(source, node.start_byte),
            )
            for node in utils.captured_comments(tree, query) or []
        ]

    def _read_headers(
        self, headers: list[_Header]
    ) -> dict[int, list["LibclangComment"]]:
        """Read each of ``headers`` through the units that include it
        (useblocks/ubcode#4866, :mod:`.preproc.headers`).

        Its units are the entries of its own database, or of every database the
        analysis found when it has none, whose contributions include it. With none,
        it is read with the ``[preprocessor]`` defines (``no_includer``): when a
        database applies, leaving out only the arms they decide
        (:mod:`.preproc.decided`, useblocks/ubcode#4866 slice 2), noted per database
        (:meth:`_note_undecided`); with no database at all, as every other file is.
        Else it leaves out only the ranges every one of them skipped
        (:func:`.preproc.headers.union_of_arms`), read from its reader: of the units
        whose target is known, the one that includes the most project files, the
        first by main file, database and ordinal among equals, parsed again once for
        every header it reads. When none is known (each reads it as written, its
        target unknown or every parse of it refused), it is read as written without
        libclang, warned as its first unit's includer would be.

        :return: The comments read, by the header's position in ``src_files``.
        """
        from sphinx_codelinks.analyse.preproc.headers import (
            ContributionKind,
            union_of_arms,
        )

        if not headers:
            return {}
        root = self.project_path.resolve()
        found = list(self._databases_found)
        units: dict[Path, list[_Unit]] = {}
        read: dict[int, list[LibclangComment]] = {}
        readers: dict[UnitKey, tuple[_Unit, list[tuple[_Header, list[SkippedSpan]]]]]
        readers = {}
        # the headers no entry includes read with arms on an undecided condition, and
        # how many, by the database their note is anchored at (``None``: several)
        undecided: dict[Path | None, dict[Path, int]] = {}
        for header in headers:
            databases = [header.database] if header.database is not None else found
            in_scope: list[_Unit] = []
            for database in databases:
                if database not in units:
                    units[database] = self._units_of(database, root)
                in_scope.extend(units[database])
            in_scope.sort(key=lambda unit: unit.key.order())
            for unit in in_scope:
                # an edit to any of them can change what includes the header
                self.dependencies.update((unit.database, unit.key.main))
                self.dependencies.update(unit.record.contributions)
            canonical = header.path.absolute().resolve()
            includers = [
                (unit, unit.record.contributions[canonical])
                for unit in in_scope
                if canonical in unit.record.contributions
            ]
            if not includers:
                logger.debug(
                    f"codelinks: no compilation-database entry includes {header.path} "
                    f"(no_includer); reading it with the configured defines, leaving "
                    f"out only the arms they decide"
                )
                # the rule is for a header the entries of a database could include:
                # with none, the defines are the build's own configuration
                read[header.position], arms = self._read_alone(
                    header.path,
                    *self._defines_args(),
                    from_entry=False,
                    orphan=bool(databases),
                )
                if arms:
                    anchor = databases[0] if len(databases) == 1 else None
                    undecided.setdefault(anchor, {})[header.path] = arms
                continue
            ranges = union_of_arms(each for _, each in includers)
            known = [unit for unit, _ in includers if unit.record.triple is not None]
            if known:
                reader = min(
                    known,
                    key=lambda unit: (
                        -len(unit.record.contributions),
                        unit.key.order(),
                    ),
                )
                readers.setdefault(reader.key, (reader, []))[1].append((header, ranges))
                if all(each.kind is ContributionKind.skipped for _, each in includers):
                    self._warn_without_refused_flags(header.path, known)
                continue
            # no unit reads it with a target: as written, warned as its first unit's
            # includer would be
            first = includers[0][0]
            decision = first.record.decision
            logger.debug(
                f"codelinks: reading {header.path} as written: no entry that includes "
                f"it reads it for a target"
            )
            read[header.position] = self._read_without_libclang(header.path)
            self._warn_header_as_written(header.path, first.key.main, decision)
        for reader, waiting in readers.values():
            read.update(self._read_from(reader, waiting))
        self._note_undecided(undecided)
        return read

    def _note_undecided(self, undecided: dict[Path | None, dict[Path, int]]) -> None:
        """Note, once per compilation database, the headers no entry of it includes
        whose arms on a condition the ``[preprocessor]`` table does not decide are read
        as written (``undecided``: by database, each header and how many arms;
        ``None`` for headers looked for in several), naming them relative to the
        database's directory, at most five, and counting the arms
        (useblocks/ubcode#4866, slice 2; ubCode's ``preprocessor_no_includer``).

        At information level, not a warning: nothing is hidden (it can over-report,
        never hide), so a ``-W`` build does not fail on it. It is anchored at the
        database's first line, canonical, or at nothing when the headers were looked
        for in several databases. A header is named once across the analyses that
        share :attr:`builtin_header_warnings` (once per build, as ubCode's note is:
        once per reading chunk under ``-j N``); a note whose every header was named
        already is not made again.
        """
        noted = self.builtin_header_warnings.no_includer
        for anchor, by_path in undecided.items():
            database = anchor.resolve() if anchor is not None else None
            headers = {
                canonical: arms
                for path, arms in by_path.items()
                if (canonical := path.resolve()) not in noted
            }
            if not headers:
                continue
            noted.update(headers)
            count = len(headers)
            arms = sum(headers.values())
            shown = [
                f"`{_shown_relative(path, database)}`" for path in sorted(headers)[:5]
            ]
            named = ", ".join(shown)
            if count > 5:
                named += f" and {count - 5} more"
            whose = (
                "that no entry of this compilation database includes"
                if database is not None
                else "that no compilation-database entry includes"
            )
            verb, them = ("is", "it") if count == 1 else ("are", "them")
            arms_verb = "is" if arms == 1 else "are"
            logger.info(
                f"codelinks: {_count(count, 'header')} {whose} {verb} read with "
                f"{_TABLE}, and {_count(arms, '`#if` arm')} on a condition the table "
                f"does not decide {arms_verb} read as written rather than left out: "
                f"{named}. To leave out what the build leaves out, state the macros in "
                f"`[preprocessor] defines` and the target in `target`, or include "
                f"{them} from an entry's file. [codelinks.{_NO_INCLUDER}]",
                location=f"{database}:1" if database is not None else None,
            )

    def _warn_header_as_written(
        self, path: Path, includer: Path, decision: "Decision"
    ) -> None:
        """Warn about the header ``path``, read as written because no unit that
        includes it reads it for a target, as its includer ``includer``'s unit would be,
        for ``decision`` (its target unknown, or every parse of it refused)."""
        if decision.parse_refused:
            self._warn_parse_refused(
                path,
                decision,
                whose=f"the compilation-database entry of its includer {includer}",
                fix_in=_DATABASE,
                includer=True,
            )
        else:
            self._warn_target(path, decision, "", includer=True)

    def _warn_without_refused_flags(self, path: Path, units: list[_Unit]) -> None:
        """Warn about the header ``path`` as a file its first unit of ``units`` (each
        with a known target, each leaving out the ranges it skipped) reads without the
        ``-m`` flags libclang refused would be: those flags decide arms the header leaves
        out as the parse without them decides. Once, worded for its includer."""
        for unit in units:
            triple = unit.record.triple or ""
            if unit.record.decision.message(str(path), triple, True) is not None:
                self._warn_target(path, unit.record.decision, triple, includer=True)
                return

    def _units_of(self, database: Path, root: Path) -> list[_Unit]:
        """Every entry of ``database`` as a unit, with its record: from
        :attr:`unit_memo` while it holds, else parsed (:meth:`_parse_unit`). An entry
        whose main file cannot be read is none. Records of entries the database no
        longer has are dropped from the memo."""
        from sphinx_codelinks.analyse.preproc import target
        from sphinx_codelinks.analyse.preproc.headers import UnitKey, mtime_ns

        canonical = database.absolute().resolve()
        units: list[_Unit] = []
        current: set[UnitKey] = set()
        for main, ordinal, entry_args, decision in self._entries_for(database) or []:
            key = UnitKey(canonical, main, ordinal)
            current.add(key)
            main_mtime = mtime_ns(main)
            if main_mtime is None:
                continue
            args = self._with_builtin_headers(entry_args)
            fingerprint = (
                tuple(args),
                repr(decision),
                str(canonical),
                target.libclang_version(),
                str(root),
            )
            record = self.unit_memo.get(key)
            if record is None or not record.fresh(fingerprint, main_mtime):
                record = self._parse_unit(
                    key, args, entry_args, decision, root, fingerprint, main_mtime
                )
                self.unit_memo[key] = record
            units.append(_Unit(key, database, args, entry_args, decision, record))
        for key in [
            key
            for key in self.unit_memo
            if key.database == canonical and key not in current
        ]:
            del self.unit_memo[key]
        return units

    def _parse_unit(
        self,
        key: "UnitKey",
        args: list[str],
        entry_args: list[str],
        decision: "Decision",
        root: Path,
        fingerprint: tuple[Any, ...],
        main_mtime: int,
    ) -> "UnitRecord":
        """What the unit ``key`` (parsed with ``args``, its entry's arguments with
        clang's builtin headers, for ``decision``, made again while refused)
        contributes to each file under ``root`` it includes. Its target known: the
        ranges each one's first inclusion skipped, or the file as written
        (:func:`.preproc.libclang_parser.unit_contributions`). Its target unknown:
        every file a parse for the host includes or its ``#include`` lines name, as
        written; every parse refused: every file its ``#include`` lines name, as
        written (:func:`.preproc.headers.lexical_closure`)."""
        from sphinx_codelinks.analyse.preproc import (
            compile_db,
            headers,
            libclang_parser,
            loader,
            target,
        )

        translation_unit_load_error = (
            loader.load_clang_cindex().TranslationUnitLoadError
        )
        main = key.main
        # a project file: under the project's root, canonical or as given (a path the
        # compiler names through a symbolic link in it)
        given = self.project_path.absolute()

        def keep(path: Path) -> bool:
            return path.is_relative_to(root) or path.is_relative_to(given)

        def parse(attempt: list[str], _decision: "Decision") -> Any:
            return libclang_parser.parse_translation_unit(main, attempt)

        def as_written(tu: Any, how: headers.Contribution) -> dict[Path, Any]:
            if self._closure_memo is None:
                self._closure_memo = headers.ClosureMemo()
            files = headers.lexical_closure(main, entry_args, keep, self._closure_memo)
            if tu is not None:
                working = compile_db.working_directory(args)
                files |= libclang_parser.project_included_files(tu, working, keep)
                files.discard(main)
            return dict.fromkeys(files, how)

        triple: str | None = None
        if decision.unknown:
            # a parse for the host, for what it includes only
            try:
                tu = parse(args, decision)
            except translation_unit_load_error:
                tu = None
            contributions = as_written(tu, headers.UNKNOWN)
        else:
            try:
                tu, used, decision = target.parse_or_again(
                    args, decision, parse, translation_unit_load_error
                )
            except target.AllRefused as refused:
                tu = None
                decision = refused.decision.after_every_refusal(
                    entry_args, command=loader.refused_by_command(refused.error)
                )
                logger.debug(
                    f"codelinks: every parse of {main} was refused; its #include lines "
                    f"name the headers it reads as written"
                )
                contributions = as_written(
                    None, headers.UNKNOWN if decision.unknown else headers.REFUSED
                )
            else:
                if decision.unknown:
                    contributions = as_written(tu, headers.UNKNOWN)
                else:
                    triple = target.triple_of(tu)
                    contributions = libclang_parser.unit_contributions(
                        tu, compile_db.working_directory(used), main, keep
                    )
        del tu  # released before the next unit is parsed
        return headers.UnitRecord(
            fingerprint=fingerprint,
            main_mtime=main_mtime,
            decision=decision,
            triple=triple,
            contributions=contributions,
            deps={
                path: mtime
                for path in contributions
                if (mtime := headers.mtime_ns(path)) is not None
            },
        )

    def _read_from(
        self, reader: _Unit, waiting: list[tuple[_Header, list["SkippedSpan"]]]
    ) -> dict[int, list["LibclangComment"]]:
        """Read each of ``waiting``, a header and the ranges every unit that includes
        it skipped, from ``reader``, one of them, parsed again once: its comments
        outside those ranges. A reader that no longer reads (a file changed since its
        record: every parse refused, or its target now unknown) reads each as written,
        without libclang, warned as a header no unit reads for a target is."""
        from sphinx_codelinks.analyse.preproc import libclang_parser, loader, target

        translation_unit_load_error = (
            loader.load_clang_cindex().TranslationUnitLoadError
        )
        main = reader.key.main
        try:
            tu, used, decision = target.parse_or_again(
                reader.args,
                reader.decision,
                lambda attempt, _decision: libclang_parser.parse_translation_unit(
                    main, attempt
                ),
                translation_unit_load_error,
            )
        except target.AllRefused as refused:
            tu, used = None, reader.args
            decision = refused.decision.after_every_refusal(
                reader.entry_args, command=loader.refused_by_command(refused.error)
            )
        read: dict[int, list[LibclangComment]] = {}
        if tu is None or decision.unknown:
            for header, _ranges in waiting:
                read[header.position] = self._read_without_libclang(header.path)
                self._warn_header_as_written(header.path, main, decision)
            return read
        self._warn_missing_builtin_header(main, tu, used)
        # where each header starts, found once for every header read through the unit
        starts = libclang_parser.starts_of(tu, [header.path for header, _ in waiting])
        for header, ranges in waiting:
            logger.debug(
                f"codelinks: reading {header.path} through {main} and every entry "
                f"that includes it"
            )
            read[header.position] = libclang_parser.extract_comments_outside(
                tu, header.path, ranges, starts
            )
        del tu, starts
        return read

    def _read_alone(
        self,
        src_path: Path,
        entry_args: list[str],
        decision: "Decision",
        *,
        from_entry: bool,
        orphan: bool = False,
    ) -> tuple[list["LibclangComment"], int]:
        """The comments of ``src_path``, parsed as its own translation unit with
        ``entry_args`` (its own compilation-database entry's when ``from_entry``, else
        the ``defines`` path's) for ``decision``, made again while refused; read as
        written without libclang when every parse is refused. Warns as the read
        decides.

        :param orphan: ``src_path`` is a header no compilation-database entry includes,
            which leaves out only the arms its configuration decides
            (:meth:`_read_active`).
        :return: The comments, and how many arms are read as written for a condition
            the configuration does not decide (0 for any read but an orphan's).
        """
        from sphinx_codelinks.analyse.preproc import loader, target

        # Resolve the exception via the loader (never a direct ``import
        # clang.cindex``) so a missing ``libclang`` extra still surfaces the
        # loader's friendly install hint rather than a bare ImportError.
        translation_unit_load_error = (
            loader.load_clang_cindex().TranslationUnitLoadError
        )
        args = self._with_builtin_headers(entry_args)
        try:
            (comments, read_for, undecided), _, decision = target.parse_or_again(
                args,
                decision,
                lambda attempt, attempt_decision, path=src_path: self._read_active(
                    path, attempt, attempt_decision, orphan=orphan
                ),
                translation_unit_load_error,
            )
        except target.AllRefused as refused:
            # Its target unknown, the parse was for its comments only; its target
            # known, no parse read it (a flag of its own refused for that target,
            # or its command, whatever the target, which the warning names,
            # useblocks/ubcode#4862): either way, read as written without libclang,
            # nothing is lost. Worded by what libclang reported.
            decision = refused.decision.after_every_refusal(
                entry_args, command=loader.refused_by_command(refused.error)
            )
            if decision.unknown:
                self._warn_target(src_path, decision, "", includer=False)
            else:
                self._warn_parse_refused(
                    src_path,
                    decision,
                    whose=("its compilation-database entry" if from_entry else _TABLE),
                    fix_in=_DATABASE if from_entry else _TABLE,
                )
            return self._read_without_libclang(src_path), 0
        self._warn_target(src_path, decision, read_for, includer=False)
        return comments, undecided

    # @Extract traceability objects with the preprocessor-aware libclang engine, IMPL_PREPROC_1, impl, [FE_PREPROC]
    def create_src_objects_libclang(self) -> None:
        from sphinx_codelinks.analyse.preproc import compile_db

        self._libclang_engine = True
        src_files = self.analyse_config.src_files
        read: dict[int, list[LibclangComment]] = {}
        # the compiled sources the database has no entry for: read through the entry
        # that includes them, with that entry's flags, once every other file is read
        waiting: list[_Waiting] = []
        # the headers no database lists: read through every entry that includes them
        headers: list[_Header] = []
        # every file the engine reads, kept or skipped: the Doxygen pass parses each
        readable: list[int] = []
        for position, src_path in enumerate(src_files):
            # libclang reads the file itself; the same rule decides whether it is read
            if self.read_source(src_path) is None:
                continue
            readable.append(position)
            resolved = self._resolve_preproc(src_path)
            if resolved is None:
                database = self._compile_db_for(src_path)
                if not compile_db.is_translation_unit_source(src_path):
                    headers.append(_Header(position, src_path, database))
                    continue
                candidates = (
                    ()
                    if database is None
                    else tuple(self._includer_candidates(database, src_path))
                )
                waiting.append(_Waiting(position, src_path, database, candidates))
                continue
            entry_args, decision, from_entry = resolved
            read[position], _ = self._read_alone(
                src_path, entry_args, decision, from_entry=from_entry
            )
        read.update(self._read_through_includers(waiting))
        read.update(self._read_headers(headers))

        # the file each position's comments went to, for the Doxygen pass
        files: dict[int, SourceFile] = {}
        for position in sorted(read):
            src_path = src_files[position]
            comments = read[position]
            if not comments:
                continue
            # ``c`` is a LibclangComment duck-typing the tree-sitter Node
            # interface SourceComment reads (``.text`` / ``.start_point.row``);
            # the Node-only path (find_associated_scope) is guarded by
            # ``is_libclang`` so it never runs on these. The cast is that duck typing,
            # which is why ty, seeing two unrelated classes, has to be told.
            src_comments = [
                SourceComment(
                    cast("TreeSitterNode", c),  # ty: ignore[disjoint-cast]
                    c.column,
                )
                for c in comments
            ]
            src_file = SourceFile(src_path.absolute())
            src_file.add_comments(src_comments)
            if self.analyse_config.get_multiline_needs:
                # multi-line needs read what precedes a comment on its row from
                # the row itself
                text = src_path.read_text(encoding="utf-8", errors="replace")
                text = text.replace("\r\n", "\n").replace("\r", "\n")
                src_file.lines = text.split(UNIX_NEWLINE)
            self.src_files.append(src_file)
            self.src_comments.extend(src_comments)
            files[position] = src_file
        if self.analyse_config.get_doxygen_needs:
            self._parse_for_doxygen(
                [(src_files[position], files.get(position)) for position in readable]
            )

    # @Read the Doxygen comments of libclang-read files from their tree-sitter parse, IMPL_DOXYGEN_PREPROC_1, impl, [FE_DOXYGEN_NEEDS, FE_PREPROC]
    def _parse_for_doxygen(self, files: list[tuple[Path, SourceFile | None]]) -> None:
        """Parse each file the libclang engine read with tree-sitter, as written, for
        the Doxygen pass, which reads its blocks and attaches them through that tree
        whatever the marker engine; libclang's comments decide only which arms are read
        (:meth:`extract_doxygen_blocks`). Every file is parsed: one libclang kept no
        comment of (each of its comments in a skipped arm, or the file skipped, its
        compilation-database entry missing) yields no block, but its definitions are
        read. One tree-sitter parse per file, only with ``get_doxygen_needs`` on.

        :param files: Each file the engine read, with the file its kept comments went
            to (``None`` when it kept none).
        """
        parser, query = utils.init_tree_sitter(CommentType.cpp)
        for src_path, read in files:
            text = src_path.read_text(encoding="utf-8", errors="replace")
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            source = text.encode("utf-8")
            tree, cpp_names = utils.parse_source(
                source, parser, CommentType.cpp, src_path
            )
            parsed = SourceFile(src_path.absolute())
            parsed.cpp_names = cpp_names
            parsed.lines = text.split(UNIX_NEWLINE)
            parsed.add_comments(
                [
                    SourceComment(node, _char_column(source, node.start_byte))
                    for node in utils.captured_comments(tree, query) or []
                ]
            )
            kept = (
                {_start(comment): comment for comment in read.src_comments}
                if read is not None
                else {}
            )
            self._doxygen_sources.append(_DoxygenSource(parsed, tree, kept))
            recovered = _recovered(
                src_path,
                source,
                tree,
                parser,
                query,
                {row for row, _column in kept},
                None if cpp_names is None else cpp_names.parse_text,
            )
            if recovered is not None:
                self._recovered[id(parsed)] = recovered
                parsed.misread_heads = recovered.heads
                parsed.brace_depth = recovered.depth
            self._note_macro_comments(src_path, tree)
            if self._reads_definitions_of(src_path):
                # every arm: the tree is the file as written (or its recovery copy)
                self._definition_sources.append((parsed, tree, source))

    def _note_macro_comments(self, src_path: Path, tree: Tree) -> None:
        """Keep the member comments the parse ``tree`` of ``src_path`` reads as a macro's
        value, for the Doxygen pass to warn about."""
        found = doxygen.macro_value_comments(tree.root_node)
        if found:
            self._macro_comments.append((src_path.absolute(), found))

    def _reads_definitions_of(self, src_path: Path) -> bool:
        """Whether the function definitions of ``src_path`` are read: while they are
        read at all, for a file ``implementation.files`` matches, by its path relative
        to ``src_dir``, as ``source_discover.include`` matches."""
        return self._implementation_files is not None and (
            self._implementation_files.selects(
                _relative_posix(src_path, self.analyse_config.src_dir)
            )
        )

    def extract_definitions(self) -> None:
        """Read the function definitions of every file :meth:`_reads_definitions_of`
        names into :attr:`definitions` (:func:`~sphinx_codelinks.analyse.doxygen.
        extract_definitions`), from its tree-sitter parse under either engine."""
        for src_file, tree, source in self._definition_sources:
            filepath = src_file.filepath

            def remote_url(lineno: int, path: Path = filepath) -> str | None:
                return self._remote_url(path, lineno)

            recovered = self._recovered.get(id(src_file))
            own = doxygen.extract_definitions(tree, src_file, source, remote_url)
            if recovered is None:
                self.definitions.extend(own)
                continue
            self.definitions.extend(
                _merged_definitions(
                    own,
                    doxygen.extract_definitions(
                        recovered.tree, recovered.parsed, recovered.source, remote_url
                    ),
                    recovered.parsed.brace_depth,
                )
            )

    def extract_marker(
        self,
        text: str,
    ) -> Generator[tuple[str, list[str], int, int, int], None, None]:
        """Yield each reference-marker match of ``text`` with its ids.

        Yields ``(marker, need_ids, row_offset, start_column, end_column)``. The
        matches of a line are found by :func:`find_marker_matches`; a match's id text
        runs from its end to the start of the next match on the line, or to the end of
        the line. That text loses a one-line block comment's closing ``*/`` (only the
        last match's text can end in one), and its ids are read by the grammar of
        :mod:`~sphinx_codelinks.analyse.id_list`: commas, brackets and whitespace
        separate them, a ``(description)`` is no id, and braces right after the marker
        hold an alias's arguments. A match with no id yields nothing. The columns span
        the trimmed text, whatever the ids in it.
        """
        markers = self.analyse_config.need_id_refs_config.markers
        row_offset = 0
        for line in text.split(UNIX_NEWLINE):
            matches = find_marker_matches(line, markers)
            for index, (marker, _start, end) in enumerate(matches):
                is_last = index == len(matches) - 1
                after_marker = (
                    line[end:] if is_last else line[end : matches[index + 1][1]]
                )
                if is_last and after_marker.rstrip().endswith("*/"):
                    # The end of a one-line block comment, not an id.
                    after_marker = after_marker.rstrip()[:-2]
                markered_text = after_marker.strip()
                # The untrimmed text: whether a ``{`` follows the marker directly
                # decides how the list is read.
                need_ids = id_list.split(after_marker)
                if not need_ids:
                    continue
                start_column = end + len(after_marker) - len(after_marker.lstrip())
                end_column = start_column + len(markered_text)
                yield marker, need_ids, row_offset, start_column, end_column
            row_offset += 1

    # @Extract need ID references from code comments, IMPL_LNK_1, impl, [FE_LNK]
    def extract_anchors(
        self,
        text: str,
        filepath: Path,
        tagged_scope: TreeSitterNode | None,
        src_comment: SourceComment,
        first_row: int | None = None,
        first_column: int | None = None,
        *,
        scope: CodeScope | None = None,
    ) -> list[NeedIdRefs]:
        """Extract need-ids-refs from a comment.

        ``text`` starts at ``first_row`` and ``first_column`` (by default the
        comment's own row and column). ``scope`` is the named ``tagged_scope``.
        """
        if first_row is None:
            first_row = src_comment.node.start_point.row
        if first_column is None:
            first_column = src_comment.column
        anchors: list[NeedIdRefs] = []
        for (
            marker,
            need_ids,
            row_offset,
            start_column,
            end_column,
        ) in self.extract_marker(text):
            lineno = first_row + row_offset + 1
            line_column = first_column if row_offset == 0 else 0
            remote_url = self.git_remote_url
            if self.git_remote_url and self.git_commit_rev:
                remote_url = utils.form_https_url(
                    self.git_remote_url,
                    self.git_commit_rev,
                    self.project_path,
                    filepath,
                    lineno,
                )
            source_map: SourceMap = {
                "start": {
                    "row": lineno - 1,
                    "column": line_column + start_column,
                },
                "end": {
                    "row": lineno - 1,
                    "column": line_column + end_column,
                },
            }
            anchors.append(
                NeedIdRefs(
                    filepath,
                    remote_url,
                    source_map,
                    src_comment,
                    tagged_scope,
                    need_ids,
                    marker,
                    scope=scope,
                )
            )
        return anchors

    def _is_need_id_refs_line(self, line: str) -> bool:
        """Whether a comment line is an ``@need-ids:`` reference rather than a need.

        A line whose text, after comment decoration and whitespace, starts with a
        configured need-id-refs marker is a reference, and never a one-line need.
        Without it the default one-line start sequence ``@`` also
        matched ``// @need-ids: A, B`` and made a need titled ``need-ids: A`` with the id
        ``B``. A line with anything alphanumeric before the marker is not a reference
        line here (``// see @need-ids: X`` -- the one-line parser ignores it anyway, and
        the references on it are still extracted), and a line holding a one-line need
        before the marker (``[[…]] @need-ids: X``) keeps its need: only a line that
        STARTS with the marker is withheld from the one-line parser. The marker is the
        line's first match as :func:`find_marker_matches` finds it, so a word that only
        begins with a marker (``\\verifiesall`` for ``\\verifies``) is none.
        """
        matches = find_marker_matches(
            line, self.analyse_config.need_id_refs_config.markers, first_only=True
        )
        return bool(matches) and not any(
            _is_alphanumeric(char) for char in line[: matches[0][1]]
        )

    def extract_oneline_need(
        self,
        text: str,
        src_comment: SourceComment,
        oneline_comment_style: OneLineCommentStyle,
        first_row: int | None = None,
    ) -> Generator[tuple[dict[str, str | list[str] | int], int]]:
        if first_row is None:
            first_row = src_comment.node.start_point.row
        # every line counts as terminated, the last one too
        lines = [f"{line}{UNIX_NEWLINE}" for line in text.split(UNIX_NEWLINE)]
        row_offset = 0

        # Only a Python docstring can hold docstring tags; a ``#`` comment never does.
        in_docstring = (
            getattr(src_comment.node, "type", None) == CommentCategory.docstring
        )
        # Only a TypeScript or JavaScript JSDoc comment can hold JSDoc tags.
        in_jsdoc = self.analyse_config.comment_type == CommentType.ts and _is_jsdoc(
            src_comment.text
        )
        in_powershell = self.analyse_config.comment_type == CommentType.powershell
        # Only a VHDL ``--!`` comment, Doxygen's VHDL comment, can hold Doxygen commands
        # (a ``--!!`` comment is a plain one)
        in_doxygen = self.analyse_config.comment_type == CommentType.vhdl and (
            is_doc_comment(src_comment.node, CommentType.vhdl, text=src_comment.text)
        )
        # Any Swift comment can hold an attribute's shape (``@available(iOS 15, *)``)
        in_swift = self.analyse_config.comment_type == CommentType.swift
        for line in lines:
            if self._is_need_id_refs_line(line):
                row_offset += 1
                continue
            start_sequence = oneline_comment_style.start_sequence
            if in_powershell and opens_powershell_literal(line, start_sequence):
                # a hashtable or an array, ``@{ … }`` or ``@( … )``: code, not a marker
                row_offset += 1
                continue
            tag, kind, holders = None, WarningSubTypeEnum.docstring_tag, "docstrings"
            if in_docstring:
                tag = docstring_tag(line, start_sequence)
            elif in_jsdoc and start_sequence == "@":
                # ``@`` is JSDoc's own sigil: under any other start sequence a JSDoc
                # line is read as any other line is
                tag = jsdoc_tag(line, start_sequence)
                kind, holders = WarningSubTypeEnum.jsdoc_tag, "JSDoc comments"
                if tag is not None and not oneline_parser(line, oneline_comment_style):
                    # a tag line the one-line parser would ignore stays silent
                    row_offset += 1
                    continue
            elif in_doxygen and start_sequence == "@":
                # as for JSDoc: ``@`` is Doxygen's sigil, and a silent line stays silent
                tag = doxygen_tag(line, start_sequence)
                kind, holders = WarningSubTypeEnum.doxygen_tag, "Doxygen comments"
                if tag is not None and not oneline_parser(line, oneline_comment_style):
                    row_offset += 1
                    continue
            elif in_swift and start_sequence == "@":
                # as for JSDoc: ``@`` is the sigil of Swift's attributes, and a silent
                # line stays silent
                tag = swift_attribute(line, start_sequence)
                kind, holders = WarningSubTypeEnum.swift_attribute, "Swift attributes"
                if tag is not None and not oneline_parser(line, oneline_comment_style):
                    row_offset += 1
                    continue
            if tag is not None:
                if src_comment.source_file:
                    self.warnings.append(
                        AnalyseWarning(
                            str(src_comment.source_file.filepath),
                            first_row + row_offset + 1,
                            f"'{start_sequence}{tag}' is a {_TAG_NAMES[kind]}, not a "
                            "one-line need; use a start sequence that "
                            f"{holders} do not contain",
                            MarkedContentType.need,
                            kind.value,
                        )
                    )
                row_offset += 1
                continue
            resolved = oneline_parser(line, oneline_comment_style)
            if not resolved:
                row_offset += 1
                continue
            if isinstance(resolved, OnelineParserInvalidWarning):
                if not src_comment.source_file:
                    row_offset += 1
                    continue
                lineno = first_row + row_offset + 1
                warning = AnalyseWarning(
                    str(src_comment.source_file.filepath),
                    lineno,
                    resolved.msg,
                    MarkedContentType.need,
                    resolved.sub_type.value,
                )
                self.warnings.append(warning)
                row_offset += 1
                continue
            yield resolved, row_offset
            row_offset += 1

    # @Extract one-line traceability needs from comments, IMPL_ONE_1, impl, [FE_DEF, FE_CMT]
    def extract_oneline_needs(
        self,
        text: str,
        filepath: Path,
        tagged_scope: TreeSitterNode | None,
        src_comment: SourceComment,
        oneline_comment_style: OneLineCommentStyle,
        first_row: int | None = None,
        first_column: int | None = None,
        *,
        scope: CodeScope | None = None,
    ) -> list[OneLineNeed]:
        """Extract the one-line needs of a comment.

        ``text`` starts at ``first_row`` and ``first_column`` (by default the
        comment's own row and column). ``scope`` is the named ``tagged_scope``.
        """
        if first_row is None:
            first_row = src_comment.node.start_point.row
        if first_column is None:
            first_column = src_comment.column
        row_offset = 0
        oneline_needs = []
        for resolved, row_offset in self.extract_oneline_need(
            text, src_comment, oneline_comment_style, first_row
        ):
            lineno = first_row + row_offset + 1
            line_column = first_column if row_offset == 0 else 0
            start_column = line_column + cast("int", resolved["start_column"])
            end_column = line_column + cast("int", resolved["end_column"])
            remote_url = self.git_remote_url
            if self.git_remote_url and self.git_commit_rev:
                remote_url = utils.form_https_url(
                    self.git_remote_url,
                    self.git_commit_rev,
                    self.project_path,
                    filepath,
                    lineno,
                )
            source_map: SourceMap = {
                "start": {
                    "row": lineno - 1,
                    "column": start_column,
                },
                "end": {
                    "row": lineno - 1,
                    "column": end_column,
                },
            }
            del resolved["start_column"]
            del resolved["end_column"]
            oneline_needs.append(
                OneLineNeed(
                    filepath,
                    remote_url,
                    source_map,
                    src_comment,
                    tagged_scope,
                    resolved,  # int arguments were deleted  # ty: ignore[invalid-argument-type]
                    scope=scope,
                )
            )
        return oneline_needs

    # @Extract multi-line needs from comment runs, IMPL_MLN_1, impl, [FE_MULTILINE_NEEDS]
    def extract_multiline_needs(self) -> dict[int, set[int]]:
        """Extract the multi-line needs of every file, and the rows their blocks claim.

        Runs before the other extractors: the rows a block claims (and those of a
        refused header, consumed to its close) are hidden from them.

        :return: For each comment holding claimed rows (keyed by ``id()`` of its
            :class:`SourceComment`), those 0-based rows.
        """
        claimed: dict[int, set[int]] = {}
        config = self.analyse_config.multiline_needs_config
        for src_file in self.src_files:
            for run in multiline_parser.form_runs(
                src_file.src_comments, src_file.lines
            ):
                result = multiline_parser.parse_run(
                    run.lines,
                    config,
                    leaderless_block=run.leaderless_block,
                    mixed_leaders=run.mixed_leaders,
                )
                for issue in result.issues:
                    self.warnings.append(
                        AnalyseWarning(
                            str(src_file.filepath),
                            issue.row + 1,
                            issue.msg,
                            MarkedContentType.multiline_need,
                            issue.kind.value,
                        )
                    )
                for block in result.blocks:
                    self.multiline_needs.append(
                        self._multiline_need(block, run, src_file.filepath)
                    )
                if not result.claimed_rows:
                    continue
                for src_comment in run.comments:
                    first = src_comment.node.start_point.row
                    rows = result.claimed_rows.intersection(
                        range(first, first + _row_count(src_comment))
                    )
                    if rows:
                        claimed.setdefault(id(src_comment), set()).update(rows)
        return claimed

    def _multiline_need(
        self,
        block: multiline_parser.ParsedBlock,
        run: multiline_parser.CommentRun,
        filepath: Path,
    ) -> MultilineNeed:
        """The record of one parsed block (see :class:`MultilineNeed`)."""
        src_comment = next(
            (
                comment
                for comment in run.comments
                if comment.node.start_point.row
                <= block.open_row
                < comment.node.start_point.row + _row_count(comment)
            ),
            run.comments[0],
        )
        tagged_scope, scope, unattached = self._associate(src_comment, filepath)
        lineno = block.open_row + 1
        remote_url = self.git_remote_url
        if self.git_remote_url and self.git_commit_rev:
            remote_url = utils.form_https_url(
                self.git_remote_url,
                self.git_commit_rev,
                self.project_path,
                filepath,
                lineno,
            )
        source_map: SourceMap = {
            "start": {"row": block.open_row, "column": block.open_col},
            "end": {"row": block.close_row, "column": block.end_col},
        }
        content_start = (
            {"line": block.content_start[0] + 1, "col": block.content_start[1]}
            if block.content_start is not None
            else None
        )
        source: dict[str, Any] = {
            "project": self.name,
            "path": _relative_posix(filepath, self.project_path),
            "root": "git" if self.git_root is not None else "src_dir",
            "commit": self.git_commit_rev,
            "start": {"line": lineno, "col": block.open_col},
            "end": {"line": block.close_row + 1, "col": block.end_col},
            "content_start": content_start,
            "option_lines": dict(block.option_rows),
            "scope": scope,
        }
        need = MultilineNeed(
            filepath,
            remote_url,
            source_map,
            src_comment,
            tagged_scope,
            block.need,
            block.markup,
            source,
            scope=scope,
        )
        self._warn_unattached(unattached, [need])
        return need

    def _associate(
        self, src_comment: SourceComment, filepath: Path
    ) -> tuple[TreeSitterNode | None, CodeScope | None, utils.Unattached | None]:
        """The entity a comment of ``filepath`` is attached to: its node and its
        ``scope`` object, and why it is attached to none where the analysis warns
        about that (:class:`~sphinx_codelinks.analyse.utils.Unattached`).

        A libclang comment has no tree-sitter node, so it is attached to nothing. Each
        comment is attached once, whichever pass asks first (:meth:`_placement`).
        """
        _, node, scope, unattached = self._placement(src_comment, filepath)
        return node, scope, unattached

    def _placement(
        self, src_comment: SourceComment, filepath: Path
    ) -> tuple[
        Association | utils.Unattached | None,
        TreeSitterNode | None,
        CodeScope | None,
        utils.Unattached | None,
    ]:
        """:meth:`_associate`'s answer, after :func:`~sphinx_codelinks.analyse.utils.
        associate`'s own: computed on first use and kept, so the multi-line, Doxygen,
        one-line and reference passes place a comment once between them."""
        key = id(src_comment)
        placed = self._placements.get(key)
        if placed is None:
            placed = self._place(src_comment, filepath)
            self._placements[key] = placed
        return placed

    def _place(
        self, src_comment: SourceComment, filepath: Path, *, following: bool = False
    ) -> tuple[
        Association | utils.Unattached | None,
        TreeSitterNode | None,
        CodeScope | None,
        utils.Unattached | None,
    ]:
        """:func:`~sphinx_codelinks.analyse.utils.associate`'s answer for a comment of
        ``filepath``, named; with ``following``, :func:`~sphinx_codelinks.analyse.utils.
        associate_following`'s, the place of a documentation block with code before it
        on its row."""
        if getattr(src_comment.node, "is_libclang", False):
            return None, None, None, None
        comment_type = self.analyse_config.comment_type
        attach = utils.associate_following if following else utils.associate
        association = attach(src_comment.node, comment_type, text=src_comment.text)
        if association is None:
            return None, None, None, None
        if isinstance(association, utils.Unattached):
            return association, None, None, association
        source_file = src_comment.source_file
        written = (
            source_file.node_text(association.node)
            if source_file is not None
            else association.node.text
        )
        if not written:
            return association, None, None, None
        return (
            association,
            association.node,
            code_scope(
                association,
                comment_type,
                scope_language(comment_type, filepath),
                source_file.cpp_names if source_file is not None else None,
            ),
            None,
        )

    def _doxygen_placement(
        self, src_comment: SourceComment, filepath: Path, following: bool = False
    ) -> doxygen.Placement:
        """Where the Doxygen pass finds a block's first comment placed: on the entity
        :meth:`_placement` gives, or at file level where it gives none and the
        attachment leaves the comment on the file (:func:`~sphinx_codelinks.analyse.
        utils.placed_on_file`). With ``following`` (a block that is no member comment,
        with code before it on its row), by the next-entity rule instead, which only
        the Doxygen pass asks and is not kept."""
        return self._placement_in(src_comment, filepath, following, None)

    def _recovered_placement(
        self, src_comment: SourceComment, filepath: Path, following: bool = False
    ) -> doxygen.Placement | None:
        """Where the recovery copy's parse places a block's first comment
        (:meth:`_doxygen_placement`, through the copy's comment that starts at the same
        byte); ``None`` when the file has no copy, or the copy no such comment (its row
        blanked)."""
        source_file = src_comment.source_file
        recovered = (
            self._recovered.get(id(source_file)) if source_file is not None else None
        )
        if recovered is None:
            return None
        twin = recovered.comments.get(src_comment.node.start_byte)
        if twin is None:
            return None
        return self._placement_in(twin, filepath, following, recovered.parsed)

    def _placement_in(
        self,
        src_comment: SourceComment,
        filepath: Path,
        following: bool,
        source: SourceFile | None,
    ) -> doxygen.Placement:
        """:meth:`_doxygen_placement` of ``src_comment`` in the tree it belongs to:
        ``source`` the recovery copy's parse, ``None`` for the file's own."""
        association, node, scope, _ = (
            self._place(src_comment, filepath, following=True)
            if following
            else self._placement(src_comment, filepath)
        )
        if node is not None:
            return doxygen.Placement(
                node, scope, comment=src_comment.node, source=source
            )
        return doxygen.Placement(
            None,
            None,
            association is None
            and utils.placed_on_file(
                src_comment.node, self.analyse_config.comment_type, src_comment.text
            ),
            comment=src_comment.node,
            source=source,
        )

    def _warn_unattached(
        self,
        unattached: utils.Unattached | None,
        records: Iterable[NeedIdRefs | OneLineNeed | MultilineNeed],
    ) -> None:
        """Warn about each marker in ``records`` that rule 7 attached to no entity, at
        its line (a multi-line need's open line)."""
        if unattached is not utils.Unattached.above_conditional:
            return
        for record in records:
            self.warnings.append(
                AnalyseWarning(
                    str(record.filepath),
                    record.source_map["start"]["row"] + 1,
                    ABOVE_CONDITIONAL_MSG,
                    record.type,
                    WarningSubTypeEnum.marker_above_conditional.value,
                )
            )

    # @Run the Doxygen pass over every file, IMPL_DOXYGEN_EXTRACT_1, impl, [FE_DOXYGEN_NEEDS]
    def extract_doxygen_blocks(
        self, multiline_claimed: dict[int, set[int]]
    ) -> set[int]:
        """Read every file's Doxygen blocks into :attr:`doxygen_blocks` and their
        warnings into :attr:`warnings` (:func:`~sphinx_codelinks.analyse.doxygen.
        extract_blocks`).

        Runs after the multi-line pass, whose rows are no line of a block, and before
        the one-line and reference extractors.

        Under the libclang engine the pass reads each file's tree-sitter parse
        (:attr:`_doxygen_sources`), and libclang's comments cross into it at three
        points, each matched to a tree-sitter comment by where it starts (:func:`_start`):
        a run is read only when libclang kept its first comment, and a region marker
        counts in the group regions only when libclang kept it; a comment's lines lose
        the rows the multi-line pass claimed in the libclang comment that starts where
        it does; and the libclang comments the one-line parser skips are those that
        start where a claimed tree-sitter comment does.

        :param multiline_claimed: The rows the multi-line pass claimed, per comment.
        :return: The comments the one-line parser skips (``id()`` of their
            :class:`SourceComment`, of :attr:`src_comments`): every comment of a
            Doxygen run and every region marker. The reference extractor still reads
            them.
        """
        config = self.analyse_config
        comment_type = config.comment_type
        markers = (
            tuple(config.need_id_refs_config.markers) if config.get_need_id_refs else ()
        )
        trace_commands = tuple(config.doxygen_needs_config.trace_commands)
        oneline = self._reads_oneline_need if config.get_oneline_needs else None
        claimed: set[int] = set()
        sources: list[tuple[SourceFile, _DoxygenSource | None]] = (
            [(source.parsed, source) for source in self._doxygen_sources]
            if self._libclang_engine
            else [(src_file, None) for src_file in self.src_files]
        )
        for src_file, libclang in sources:
            filepath = src_file.filepath
            syntax = Syntax(
                trace_commands=trace_commands,
                reference_markers=markers,
                language=comment_type,
                scope_language=scope_language(comment_type, filepath),
            )
            rows: Mapping[int, Collection[int]] = multiline_claimed
            kept: Callable[[SourceComment], bool] | None = None
            if libclang is not None:
                rows = {
                    id(comment): multiline_claimed[id(twin)]
                    for comment in src_file.src_comments
                    if (twin := libclang.kept.get(_start(comment))) is not None
                    and id(twin) in multiline_claimed
                }
                kept = libclang.keeps
            found = doxygen.extract_blocks(
                src_file,
                comment_type,
                syntax,
                rows,
                lambda comment, following, path=filepath: self._doxygen_placement(
                    comment, path, following
                ),
                lambda lineno, path=filepath: self._remote_url(path, lineno),
                kept,
                oneline,
                None
                if id(src_file) not in self._recovered
                else lambda comment, following, path=filepath: (
                    self._recovered_placement(comment, path, following)
                ),
            )
            if libclang is None:
                claimed |= found.claimed
            else:
                claimed.update(
                    id(twin)
                    for comment in src_file.src_comments
                    if id(comment) in found.claimed
                    and (twin := libclang.kept.get(_start(comment))) is not None
                )
            self.doxygen_blocks.extend(found.blocks)
            self.warnings.extend(
                AnalyseWarning(
                    str(filepath),
                    warning.row + 1,
                    warning.message,
                    MarkedContentType.doxygen_block,
                    warning.code.value,
                )
                for warning in found.warnings
            )
        return claimed

    def _warn_macro_comments(self) -> None:
        """Warn about each member comment a C or C++ file's parse reads as a macro's
        value (``doxygen_unattached``, at its row): it documents nothing."""
        for filepath, found in self._macro_comments:
            self.warnings.extend(
                AnalyseWarning(
                    str(filepath),
                    row + 1,
                    Messages.macro_value_comment(marker),
                    MarkedContentType.doxygen_block,
                    WarningSubTypeEnum.doxygen_unattached.value,
                )
                for row, marker in found
            )

    def _reads_oneline_need(self, line: str) -> bool:
        """Whether the one-line parser reads a need from ``line`` (a line of a comment,
        its prefix stripped): a reference line is none (:meth:`_is_need_id_refs_line`),
        and neither is a line the parser ignores or warns about."""
        if self._is_need_id_refs_line(line):
            return False
        resolved = oneline_parser(
            f"{line}{UNIX_NEWLINE}", self.analyse_config.oneline_comment_style
        )
        return isinstance(resolved, dict)

    def _remote_url(self, filepath: Path, lineno: int) -> str | None:
        """The remote URL of ``lineno`` (1-based) of ``filepath``, or the bare remote
        when there is no revision to point at."""
        if self.git_remote_url and self.git_commit_rev:
            return utils.form_https_url(
                self.git_remote_url,
                self.git_commit_rev,
                self.project_path,
                filepath,
                lineno,
            )
        return self.git_remote_url

    def extract_marked_content(self) -> None:
        claimed: dict[int, set[int]] = {}
        if self.analyse_config.get_multiline_needs:
            claimed = self.extract_multiline_needs()
        doxygen_claimed: set[int] = set()
        if self.analyse_config.get_doxygen_needs:
            doxygen_claimed = self.extract_doxygen_blocks(claimed)
            self._warn_macro_comments()
            self.extract_definitions()
        for src_comment in self.src_comments:
            if not src_comment.text:
                continue
            filepath = (
                src_comment.source_file.filepath if src_comment.source_file else None
            )
            if not filepath:
                continue
            tagged_scope, scope, unattached = self._associate(src_comment, filepath)
            for text, first_row, first_column in _scanned_texts(
                src_comment, claimed.get(id(src_comment))
            ):
                if self.analyse_config.get_need_id_refs:
                    anchors = self.extract_anchors(
                        text,
                        filepath,
                        tagged_scope,
                        src_comment,
                        first_row,
                        first_column,
                        scope=scope,
                    )
                    self._warn_unattached(unattached, anchors)
                    self.need_id_refs.extend(anchors)
                # a Doxygen comment's lines are Doxygen commands, never one-line needs
                if (
                    self.analyse_config.get_oneline_needs
                    and id(src_comment) not in doxygen_claimed
                ):
                    oneline_needs = self.extract_oneline_needs(
                        text,
                        filepath,
                        tagged_scope,
                        src_comment,
                        self.analyse_config.oneline_comment_style,
                        first_row,
                        first_column,
                        scope=scope,
                    )
                    self._warn_unattached(unattached, oneline_needs)
                    self.oneline_needs.extend(oneline_needs)

    def merge_marked_content(self) -> None:
        """List the marked content in source order: by file, row and column (#2150).

        Tree-sitter hands a file's comments over in an order that differs between
        runs, so the column is what keeps two entries of one row in a stable order.
        ``oneline_needs`` is sorted too, by row, then file, then column: ``src-trace``
        creates and renders the needs in its order, so of two markers with one id in
        one file the leftmost is the one created, and on one row the needs of two files
        keep the file order they had before the column was a key -- for a caller that
        passes the files in discovery order, as every production caller does.
        """
        # The file component is the key discovery sorts the files by
        # (``SourceDiscover``), not the ``Path``: a ``Path`` compares by parts, so
        # ``a/b.cpp`` would sort before ``a-c.cpp``, which discovery lists first.
        self.oneline_needs.sort(
            key=lambda x: (
                x.source_map["start"]["row"],
                os.path.normcase(os.path.normpath(x.filepath)),
                x.source_map["start"]["column"],
            )
        )
        self.all_marked_content.extend(self.need_id_refs)
        self.all_marked_content.extend(self.oneline_needs)
        self.all_marked_content.extend(self.multiline_needs)
        self.all_marked_content.extend(self.doxygen_blocks)
        self.all_marked_content.extend(self.definitions)
        self.all_marked_content.sort(
            key=lambda x: (
                x.filepath,
                x.source_map["start"]["row"],
                x.source_map["start"]["column"],
                _KIND_RANK[x.type],
            )
        )

    def dump_marked_content(self, outdir: Path) -> None:
        output_path = outdir / "marked_content.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        to_dump = [
            marked_content.to_dict() for marked_content in self.all_marked_content
        ]
        with output_path.open("w") as f:
            json.dump(to_dump, f)

    def run(self, *, log_summary: bool = True) -> None:
        """Parse the source files and extract their markers.

        :param log_summary: Whether to print the per-project summary line; a caller
            that prints its own (the configuration pass of the Sphinx extension) passes
            ``False``.
        """
        if (
            self.analyse_config.preprocessor is not None
            and self.analyse_config.comment_type == CommentType.cpp
        ):
            self.create_src_objects_libclang()
        else:
            self.create_src_objects()
        self.extract_marked_content()
        self.merge_marked_content()
        if log_summary:
            self.log_summary()

    def log_summary(self, extra: str = "") -> None:
        """Emit a per-project marker (default-visible) plus a -v breakdown.

        :param extra: Appended to the default-visible line (the ``src-trace``
            directive's count of the one-line needs it did not create).
        """
        label = f"codelinks [{self.name}]" if self.name else "codelinks"
        logger.info(
            f"{label}: {_count(len(self.src_files), 'file')}, "
            f"{_count(len(self.all_marked_content), 'marker')}{extra}"
        )
        logger.debug(
            f"{label}: {_count(len(self.src_comments), 'comment')}, "
            f"{_count(len(self.oneline_needs), 'oneline need')}, "
            f"{_count(len(self.need_id_refs), 'id-ref')}, "
            f"{_count(len(self.multiline_needs), 'multi-line need')}"
        )
