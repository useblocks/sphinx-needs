import json
import os
import time
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from tree_sitter import Node as TreeSitterNode
from tree_sitter import Parser, Query

from sphinx_codelinks.analyse import id_list, multiline_parser, utils
from sphinx_codelinks.analyse.entity import (
    CodeScope,
    code_scope,
    is_doxygen_comment,
    scope_language,
)
from sphinx_codelinks.analyse.models import (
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
    jsdoc_tag,
    oneline_parser,
    opens_powershell_literal,
    swift_attribute,
)
from sphinx_codelinks.analyse.pending import Pending
from sphinx_codelinks.analyse.references import _relative_posix
from sphinx_codelinks.config import (
    UNIX_NEWLINE,
    CommentCategory,
    OneLineCommentStyle,
    SourceAnalyseConfig,
)
from sphinx_codelinks.logger import get_logger
from sphinx_codelinks.source_discover.config import CommentType, resolve_comment_type

if TYPE_CHECKING:
    from sphinx_codelinks.analyse.preproc.headers import (
        ClosureMemo,
        SkippedSpan,
        UnitKey,
        UnitRecord,
    )
    from sphinx_codelinks.analyse.preproc.libclang_parser import LibclangComment
    from sphinx_codelinks.analyse.preproc.target import Decision
    from sphinx_codelinks.analyse.preproc.toolchain import SpecRecord, Toolchains

logger = get_logger(__name__)

# The last key of the marked content's sort. Two entries can start at one position
# only with overlapping markers (a need-id marker that ends with the one-line start
# sequence), which the configuration check does not refuse. Such a tie is listed
# references, then one-line needs, then multi-line needs: an explicit rank, because
# the type names sort the other way round. Two references never tie: the marker
# matches of a line do not overlap (``find_marker_matches``).
_KIND_RANK: dict[MarkedContentType, int] = {
    MarkedContentType.need_id_refs: 0,
    MarkedContentType.need: 1,
    MarkedContentType.multiline_need: 2,
}

# Where the arguments of a file whose every libclang parse was refused are set, as its
# ``preprocessor_parse_refused`` warning names them (:meth:`SourceAnalyse._warn_parse_refused`).
_DATABASE = "the compilation database"
_TABLE = "the `[preprocessor]` table"
_NO_INCLUDER = "preprocessor_no_includer"
"""The code of the note about the headers no entry includes, ubCode's finding's
(:meth:`SourceAnalyse._note_undecided`)."""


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


_REPORTED_SYSROOTS: set[tuple[str, str, tuple[str, ...]]] = set()
"""The ``(sysroot, compiler, added directories)`` whose derivation was logged in this
process since the build began (:func:`forget_reported_sysroots`)."""


def _first_report(sysroot: str, compiler: str, added: tuple[str, ...]) -> bool:
    """Whether the line ``sysroot <dir> derived from the compiler <path>[, reading
    <dirs> first]`` is due: once per distinct compiler and added directories per
    build."""
    key = (sysroot, compiler, added)
    if key in _REPORTED_SYSROOTS:
        return False
    _REPORTED_SYSROOTS.add(key)
    return True


def forget_reported_sysroots() -> None:
    """A new build: log each derived sysroot again (``env-before-read-docs``; a
    ``codelinks analyse`` run is a process of its own)."""
    _REPORTED_SYSROOTS.clear()


class SourceAnalyse:
    def __init__(
        self,
        analyse_config: SourceAnalyseConfig,
        *,
        name: str = "",
        builtin_header_warnings: BuiltinHeaderWarnings | None = None,
        unit_memo: "dict[UnitKey, UnitRecord] | None" = None,
        git_states: utils.GitStates | None = None,
        remote_url_pattern: str | None = None,
        derive_remote_url: bool = True,
    ) -> None:
        """
        :param remote_url_pattern: The project's ``remote_url_pattern``, where remote URLs
            are on: each record's ``remote_url`` is then the pattern filled in, as the
            Sphinx build fills it (:meth:`fill_pattern`).
        :param derive_remote_url: Without a pattern, whether ``remote_url`` is derived
            from the git remote's URL (:func:`~.utils.git_host`). The Sphinx build turns
            it off: it forms its links from the pattern alone and reads no record's
            ``remote_url``, so deriving one would only warn.
        :param builtin_header_warnings: What was already warned about clang's builtin
            headers, shared with other analyses so that each warning is made once
            across them all; by default this analysis' own.
        :param unit_memo: What each compilation-database entry contributes to the
            headers it includes, kept between analyses (the Sphinx environment keeps
            one), so that an entry whose files did not change is not parsed again; by
            default this analysis' own.
        :param git_states: What each project's repository, and each one nested below a
            ``src_dir``, said, kept between analyses (a Sphinx build keeps one per
            build), so that a repository is read, and a project's git warning about it
            made, once however many analyses there are; by default this analysis' own.
        """
        self.name = name
        self.analyse_config = analyse_config
        # an alias assigned after construction: every table below is keyed without one
        analyse_config.comment_type = resolve_comment_type(analyse_config.comment_type)
        self.src_files: list[SourceFile] = []
        self.src_comments: list[SourceComment] = []
        self.need_id_refs: list[NeedIdRefs] = []
        self.oneline_needs: list[OneLineNeed] = []
        self.multiline_needs: list[MultilineNeed] = []
        self.all_marked_content: list[NeedIdRefs | OneLineNeed | MultilineNeed] = []
        # the configured git_root if given (already checked), else the nearest work
        # tree: read once per project and memo (#2708), each warning made once
        git_key = (name, analyse_config.src_dir, analyse_config.git_root)
        self._git_states = git_states if git_states is not None else utils.GitStates()
        state = self._git_states.own.get(git_key)
        if state is None:
            state = self._git_states.own[git_key] = utils.read_git_state(
                name, analyse_config.src_dir, analyse_config.git_root
            )
        self.git_root: Path | None = state.root
        self.git_remote_url: str | None = state.remote_url
        self.git_commit_rev: str | None = state.commit
        self.project_path: Path = self.git_root or self.analyse_config.src_dir
        self.remote_url_pattern = remote_url_pattern
        self.derive_remote_url = derive_remote_url
        # the remote URL the derivation was decided for, and whether it derives a link:
        # decided once per analysis, so an unsupported host warns once, not per marker
        self._derived_host: tuple[str, bool] | None = None
        self.warnings: list[AnalyseWarning] = []
        """The analysis' warnings, one-line and multi-line alike, in extraction order."""
        # Per-run memo of parsed compile_commands.json, keyed by DB path, so the
        # database is read once per run instead of once per source file.
        self._flags_map_cache: dict[Path, dict[Path, list[str]] | None] = {}
        # Each database entry's target decision, by the same keys (see
        # ``_flags_map_for``).
        self._decisions_cache: dict[Path, dict[Path, Decision]] = {}
        # The sysroots derived from the entries' compilers' paths, memoised per
        # compiler, and what each gave (``_entries_for``).
        self._toolchains: Toolchains | None = None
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
        self.pending = Pending()
        """Where the files the libclang engine's parses did not find would have been
        found, every parse's and every kept header unit's in one record
        (:meth:`.Pending.merged`, #2584): a file that appears at one of them can change
        what is extracted. Set by :meth:`create_src_objects_libclang`."""
        self._pending: list[Pending] = []
        """The record of each parse made or header unit kept, merged into
        :attr:`pending` once every file is read."""
        self._started_ns = 0
        """When :meth:`create_src_objects_libclang` began: before every parse it makes
        and every check of a kept unit's record."""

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
            comments: list[TreeSitterNode] | None = utils.captured_comments(tree, query)
            if not comments:
                continue
            src_comments: list[SourceComment] = [
                SourceComment(node, _char_column(src_string, node.start_byte))
                for node in comments
            ]

            src_file = SourceFile(src_path.absolute())
            src_file.cpp_names = cpp_names
            src_file.add_comments(src_comments)
            if self.analyse_config.get_multiline_needs:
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
        cannot be read. A cross target's arguments carry the ``sysroot`` setting
        (:func:`.preproc.sysroot.give`)."""
        from sphinx_codelinks.analyse.preproc import compile_db, sysroot, target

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
            args, decision = sysroot.give(
                args,
                decision,
                entry=True,
                setting=self._sysroot_setting(),
                host=target.host_by,
                sysroot_read=target.reads_the_sysroot_beside_isysroot_by,
                toolchain=self._toolchain_of(
                    entry.compiler,
                    entry.directory,
                    refused=entry.derivation_refused,
                    specs=entry.specs,
                    isysroot=entry.isysroot,
                ),
            )
            entries.append((path, ordinal, args, decision))
        self._entries_cache[db_path] = entries
        return entries

    @property
    def toolchains(self) -> "Toolchains":
        """What the analysis derived from its entries' compilers' paths
        (:mod:`.preproc.toolchain`), made on first use (the libclang engine's alone)."""
        if self._toolchains is None:
            from sphinx_codelinks.analyse.preproc import target, toolchain

            self._toolchains = toolchain.Toolchains(target.bare_metal_sysroot_by)
        return self._toolchains

    def toolchain_record(self) -> tuple[tuple[str, str | None], ...]:
        """Each compiler path the analysis read the file system for, with the sysroot
        it derived (``None``: none) (:meth:`.Toolchains.record`): the Sphinx extension
        keeps it and derives each again in a later build. Empty for an analysis that
        derived for none, the tree-sitter engine's among them."""
        return () if self._toolchains is None else self._toolchains.record()

    def spec_record(self) -> "SpecRecord":
        """Each ``(toolchain, NAME)`` the analysis read a spec file for, with what it
        gave (:meth:`.Toolchains.spec_record`): the Sphinx extension keeps it and reads
        each again in a later build. Empty for an analysis that read none."""
        return () if self._toolchains is None else self._toolchains.spec_record()

    def _toolchain_of(
        self,
        compiler: str | None,
        directory: Path | None,
        *,
        refused: bool = False,
        specs: tuple[tuple[str, bool], ...] = (),
        isysroot: bool = False,
    ) -> Callable[[list[str], str], tuple[str, tuple[str, ...]] | None] | None:
        """What :func:`.preproc.sysroot.give` asks for the sysroot derived from an
        entry's compiler (``compiler`` as written, run in ``directory``, its words as
        the database writes them refusing a derivation or not: ``refused``, its spec
        words ``specs``, an ``-isysroot`` among them: ``isysroot``): the entry's arguments (unread: the verdict on its words
        decides) and triple in, the directory and the directories its spec files add
        out (:meth:`.Toolchains.derivation_for`),
        each derivation logged at the verbose level at least once per build (each
        parallel worker may repeat it); ``None`` for an
        entry whose compiler is not known."""
        from sphinx_codelinks.analyse.preproc.toolchain import compiler_path

        if compiler is None or directory is None:
            return None
        word, where = compiler, directory

        def derived(
            _args: list[str], triple: str
        ) -> tuple[str, tuple[str, ...]] | None:
            found = self.toolchains.derivation_for(
                word, where, triple, refused=refused, specs=specs, isysroot=isysroot
            )
            if found is not None:
                sysroot, added = found
                path = compiler_path(word, where)
                if _first_report(sysroot, str(path), added):
                    first = f", reading {', '.join(added)} first" if added else ""
                    logger.debug(
                        f"codelinks: sysroot {sysroot} derived from the compiler "
                        f"{path}{first}"
                    )
            return found

        return derived

    def _target_setting(self) -> str | None:
        """The ``[preprocessor] target`` setting, if one is set."""
        preproc = self.analyse_config.preprocessor
        return preproc.target if preproc is not None else None

    def _sysroot_setting(self) -> Path | None:
        """The ``[preprocessor] sysroot`` setting, if one is set."""
        preproc = self.analyse_config.preprocessor
        return preproc.sysroot if preproc is not None else None

    def _entry_decision(self, db_path: Path, main: Path) -> "Decision":
        """The target decision of ``db_path``'s entry for ``main``."""
        from sphinx_codelinks.analyse.preproc import target

        return self._decisions_cache.get(db_path, {}).get(main, target.HOST)

    def _defines_args(self, src_path: Path) -> tuple[list[str], "Decision"]:
        """The ``defines`` path's arguments for ``src_path``, in the language and the
        standard :func:`.preproc.compile_db.standalone_language` gives it, for the
        ``target`` setting's target, else the host's: a file with no entry of its own
        reads the setting alone (not the target the database's entries declare, which
        without their flags would blank arms their build compiles), and, for a cross
        one, the ``sysroot`` setting (:func:`.preproc.sysroot.give`)."""
        from sphinx_codelinks.analyse.preproc import compile_db, sysroot, target

        preproc = self.analyse_config.preprocessor
        if preproc is None:
            return [], target.HOST
        args, decision = target.decide(
            compile_db.defines_to_args(src_path, preproc),
            entry=False,
            setting=preproc.target,
            modelled=target.modelled_by,
        )
        return sysroot.give(
            args,
            decision,
            entry=False,
            setting=preproc.sysroot,
            host=target.host_by,
            sysroot_read=target.reads_the_sysroot_beside_isysroot_by,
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
                return *self._defines_args(src_path), False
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
            return *self._defines_args(src_path), False
        if not compile_db.is_translation_unit_source(src_path):
            # a header: through the entries of the databases the analysis found
            return None
        return *self._defines_args(src_path), False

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
            # read as written (its target unknown), no arm is left out: a file the
            # parse did not find decides none, and is not recorded
            if not decision.unknown:
                self._warn_missing_builtin_header(path, tu, args)
                self._pending.append(
                    libclang_parser.pending_of(tu, args, self._started_ns)
                )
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
                # what the parse did not find, collected by the same walk
                unresolved: list[loader.Unresolved] | None = (
                    [] if loader.has_error(tu) else None
                )
                includes = libclang_parser.main_file_inclusions(
                    tu, working_directory, unresolved
                )
                if unresolved:
                    self._pending.append(
                        libclang_parser.pending_of(
                            tu, args, self._started_ns, unresolved
                        )
                    )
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
                    # a file one of their parses did not find can change what includes
                    # the header: each unit's record, once
                    self._pending.extend(
                        unit.record.pending for unit in units[database]
                    )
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
                    *self._defines_args(header.path),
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
        written (:func:`.preproc.headers.lexical_closure`).

        Its record keeps where every file its read did not find would be found
        (:class:`.pending.Pending`): its target known, its parse's; read as written, each
        place of a forced include or an ``#include`` line its lexical closure did not
        resolve, but a line its parse, when it had one, resolved to a file (found where
        the closure does not search: clang's own directories); then what that parse did
        not find (#2654). An ``#include`` in an arm the parse skipped is read as
        written, so it counts as soon as its file exists."""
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

        def as_written(
            tu: Any, parsed_with: list[str], how: headers.Contribution
        ) -> tuple[dict[Path, Any], Pending]:
            # what its lexical closure did not resolve and its parse (made with
            # ``parsed_with``), if any, did not resolve either, then what that parse did
            # not find
            if self._closure_memo is None:
                self._closure_memo = headers.ClosureMemo()
            working = compile_db.working_directory(parsed_with)
            queried = (
                libclang_parser.QueriedLines(tu, working) if tu is not None else None
            )
            missing: list[Path] = []
            files = headers.lexical_closure(
                main,
                entry_args,
                keep,
                self._closure_memo,
                missing=missing,
                parsed=queried if queried is not None else headers.NO_PARSE,
            )
            if queried is not None:
                files |= libclang_parser.project_included_files(tu, working, keep)
                files.discard(main)
                # the walk made for an error lists what the parse did not find
                missing += libclang_parser.missed_places(
                    tu, parsed_with, queried.unresolved
                )
            return dict.fromkeys(files, how), Pending.of(missing, self._started_ns)

        triple: str | None = None
        if decision.unknown:
            # a parse for the host, for what it includes only
            try:
                tu = parse(args, decision)
            except translation_unit_load_error:
                tu = None
            contributions, pending = as_written(tu, args, headers.UNKNOWN)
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
                contributions, pending = as_written(
                    None,
                    args,
                    headers.UNKNOWN if decision.unknown else headers.REFUSED,
                )
            else:
                if decision.unknown:
                    contributions, pending = as_written(tu, used, headers.UNKNOWN)
                else:
                    triple = target.triple_of(tu)
                    contributions = libclang_parser.unit_contributions(
                        tu, compile_db.working_directory(used), main, keep
                    )
                    pending = libclang_parser.pending_of(tu, used, self._started_ns)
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
            pending=pending,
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

        self._started_ns = time.time_ns()
        self._pending = []
        src_files = self.analyse_config.src_files
        read: dict[int, list[LibclangComment]] = {}
        # the compiled sources the database has no entry for: read through the entry
        # that includes them, with that entry's flags, once every other file is read
        waiting: list[_Waiting] = []
        # the headers no database lists: read through every entry that includes them
        headers: list[_Header] = []
        for position, src_path in enumerate(src_files):
            # libclang reads the file itself; the same rule decides whether it is read
            if self.read_source(src_path) is None:
                continue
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
        self.pending = Pending.merged(self._pending, self._started_ns)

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

    def extract_marker(
        self,
        text: str,
        changes: list[tuple[int, list[str], list[str]]] | None = None,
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

        :param changes: Where given, each match whose ids the split before the grammar
            read differently (:func:`.id_list.changed`) appends ``(row_offset, ids,
            old_ids)`` to it, a match with no id now included: the
            ``id_list_changed`` warning, a migration aid.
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
                if changes is not None:
                    old_ids = id_list.changed(after_marker, need_ids)
                    if old_ids is not None:
                        changes.append((row_offset, need_ids, old_ids))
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
        changes: list[tuple[int, list[str], list[str]]] = []
        for (
            marker,
            need_ids,
            row_offset,
            start_column,
            end_column,
        ) in self.extract_marker(text, changes):
            lineno = first_row + row_offset + 1
            line_column = first_column if row_offset == 0 else 0
            remote_url = self.remote_url(filepath, lineno)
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
        for row_offset, need_ids, old_ids in changes:
            self.warnings.append(
                AnalyseWarning(
                    str(filepath),
                    first_row + row_offset + 1,
                    id_list.changed_message(need_ids, old_ids),
                    MarkedContentType.need_id_refs,
                    WarningSubTypeEnum.id_list_changed.value,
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
        # Only a Doxygen comment can hold Doxygen commands: a C, C++, C# or Go ``/**``,
        # ``/*!``, ``///`` or ``//!`` comment, or a VHDL ``--!`` one (a ``////`` or a
        # ``--!!`` comment is a plain one)
        in_doxygen = is_doxygen_comment(
            src_comment.text, self.analyse_config.comment_type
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
            remote_url = self.remote_url(filepath, lineno)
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
        remote_url = self.remote_url(filepath, lineno)
        source_map: SourceMap = {
            "start": {"row": block.open_row, "column": block.open_col},
            "end": {"row": block.close_row, "column": block.end_col},
        }
        content_start = (
            {"line": block.content_start[0] + 1, "col": block.content_start[1]}
            if block.content_start is not None
            else None
        )
        # where the file is, and at which commit: its own repository's (#2735)
        repository = self.repository(filepath)
        source: dict[str, Any] = {
            "project": self.name,
            "path": _relative_posix(filepath, self._link_root(repository)),
            "root": "git" if repository.root is not None else "src_dir",
            "commit": repository.commit,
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

        A libclang comment has no tree-sitter node, so it is attached to nothing.
        """
        if getattr(src_comment.node, "is_libclang", False):
            return None, None, None
        comment_type = self.analyse_config.comment_type
        association = utils.associate(
            src_comment.node, comment_type, text=src_comment.text
        )
        if association is None:
            return None, None, None
        if isinstance(association, utils.Unattached):
            return None, None, association
        source_file = src_comment.source_file
        written = (
            source_file.node_text(association.node)
            if source_file is not None
            else association.node.text
        )
        if not written:
            return None, None, None
        return (
            association.node,
            code_scope(
                association,
                comment_type,
                scope_language(comment_type, filepath),
                source_file.cpp_names if source_file is not None else None,
            ),
            None,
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

    def extract_marked_content(self) -> None:
        claimed: dict[int, set[int]] = {}
        if self.analyse_config.get_multiline_needs:
            claimed = self.extract_multiline_needs()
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
                if self.analyse_config.get_oneline_needs:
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

    # @A link names the repository its file is in, IMPL_LNK_2, impl, [FE_LNK]
    def repository(self, filepath: Path) -> utils.GitState | utils.NestedRepository:
        """The repository ``filepath`` is in: the ONE place it is decided (#2735).

        A file in a work tree nested below ``src_dir`` -- a submodule, a nested clone, a
        linked work tree -- is in that one's, a configured ``git_root`` or not; any other
        file in the project's own. Reading a nested one never warns: leaving out a link
        does (:meth:`fill_pattern`, :meth:`remote_url`).

        It says what a LINK holds, and a record's ``source``. The files are still the
        project's: a warning's location, a reference's ``path`` and what counts as a
        project file are relative to :attr:`git_root`, or ``src_dir``.
        """
        # absolute for a direct caller, whose paths may be relative: a build and the
        # CLI resolve both
        nested = self._git_states.nested_repository(
            filepath.absolute().parent, self.analyse_config.src_dir.absolute()
        )
        if nested is not None:
            return nested
        return utils.GitState(self.git_root, self.git_remote_url, self.git_commit_rev)

    def fill_pattern(self, pattern: str, filepath: Path, line: int | str) -> str | None:
        """``pattern``, the project's, filled in for one line of ``filepath``: the ONE
        place that is done, for a build's links and ``codelinks analyse``'s.

        The commit and the path are those of the file's :meth:`repository`. ``None``
        without a git root or a commit, and for a file of another repository than the
        project's, nested below ``src_dir``: the pattern names the project's (a linked
        work tree of the project's own repository is no other). Each such nested
        repository is one warning per project, with the reason.
        """
        if self.git_root is None:
            # the pattern's repository is not known: warned about once already
            return None
        repository = self.repository(filepath)
        if isinstance(repository, utils.NestedRepository):
            # the failure first: a git directory that cannot be read does not say
            # which repository it is of
            if repository.problem is not None:
                self._leave_out(repository.root, repository.problem)
                return None
            if not self._git_states.same_repository(repository.root, self.git_root):
                self._git_states.report(
                    self.name,
                    repository.root,
                    utils.another_repository(repository.root),
                )
                return None
        if repository.commit is None:
            return None
        return utils.fill_remote_url(
            pattern,
            repository.commit,
            filepath.absolute().relative_to(self._link_root(repository)),
            line,
        )

    def _leave_out(self, root: Path, problem: utils.GitProblem) -> None:
        """Warn, once per project, that the nested repository at ``root`` gives no
        commit, or no remote URL a link is derived from."""
        self._git_states.report(self.name, root, utils.nested_failure(root, problem))

    def _link_root(self, repository: utils.GitState | utils.NestedRepository) -> Path:
        """What a link's path is relative to: the root of the file's repository (the
        source directory, outside any)."""
        if isinstance(repository, utils.NestedRepository):
            return repository.root
        return self.project_path

    def remote_url(self, filepath: Path, lineno: int) -> str | None:
        """The ``remote_url`` of a record at ``lineno`` of ``filepath``.

        The project's ``remote_url_pattern`` filled in (:meth:`fill_pattern`), when one
        is given; else, when the derivation is on, a link derived from the remote URL of
        the file's own :meth:`repository` for a host :func:`~.utils.git_host`
        recognises, and ``None`` for any other host. The project's own is then warned
        about ONCE per analysis (``codelinks.git_host``). Without a commit there is no
        link either way (``None``); a nested repository that gives no commit, or no
        remote URL a link is derived from, is one warning per project.
        """
        if self.remote_url_pattern is not None:
            return self.fill_pattern(self.remote_url_pattern, filepath, lineno)
        if not self.derive_remote_url:
            return None
        repository = self.repository(filepath)
        if isinstance(repository, utils.NestedRepository):
            found = repository.problem or self._git_states.nested_remote_url(
                repository.root
            )
            if isinstance(found, utils.GitProblem):
                self._leave_out(repository.root, found)
                return None
            git_url: str | None = found
        else:
            git_url = repository.remote_url
        if not git_url or not repository.commit:
            # no commit, no link -- and never the remote URL itself, which can carry a
            # credential (``https://oauth2:<token>@host/...``)
            return None
        if isinstance(repository, utils.GitState) and not self._derives_link(git_url):
            return None
        return utils.form_https_url(
            git_url,
            repository.commit,
            self._link_root(repository),
            filepath,
            lineno,
        )

    def _derives_link(self, git_url: str) -> bool:
        """Whether a link is derived from ``git_url``, the project's own remote; decided,
        and an unsupported host warned about, once per analysis."""
        if self._derived_host is None or self._derived_host[0] != git_url:
            host = utils.git_host(git_url)
            if host.template is None:
                logger.warning(
                    utils.unsupported_git_host_message(host), subtype="git_host"
                )
            self._derived_host = (git_url, host.template is not None)
        return self._derived_host[1]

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
