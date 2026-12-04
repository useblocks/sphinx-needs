"""What a line of a Doxygen block holds: commands, symbols and code spans.

The recognition rules of Doxygen needs, shared byte for byte with ubCode's
``doxygen::grammar`` (the design's section 4.4.1):

- A **named command** is ``@`` or ``\\``, then the maximal run of ASCII
  ``[A-Za-z0-9_]``, which must be a known name exactly: one of
  :data:`~sphinx_codelinks.analyse.oneline_parser.DOXYGEN_COMMANDS`, ``need_id``, or a
  configured trace command. It is recognised at the line's start, or after whitespace or
  one of ``( [ { < , ; " '``; so the ``\\file`` of ``C:\\file`` is text, and so is a
  command inside a word (an e-mail address).
- A **symbol command** is recognised anywhere: a region token (``{`` or ``}`` after the
  sigil), inline math and the math blocks (``f$``, ``f[``, ``f]``, ``f{``, ``f}``), the
  escapes, and backslash-space, a space that ends no sentence. At a sigil the symbol
  commands are tried first, the longest first.
- A **code span** opens at a run of n backticks and closes at the next run of exactly n
  backticks on the line; nothing inside it is recognised, and a run that closes nowhere is
  text.

Whitespace is Python's (``str.isspace``) throughout. Offsets are positions in the
``str``: they count code points, where ubCode's count UTF-8 bytes; no offset leaves this
layer, so the two agree on everything they return.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from sphinx_codelinks.analyse.oneline_parser import DOXYGEN_COMMANDS
from sphinx_codelinks.config import DoxygenTraceCommand
from sphinx_codelinks.source_discover.config import CommentType

NEED_ID = "need_id"
"""The command that gives a block's need its ID."""

_COMMAND_PRECEDERS = frozenset("([{<,;\"'")
"""The characters after which a named command is recognised, besides whitespace."""

_ESCAPES = frozenset('@\\&$#<>%".|')
"""The characters an escape of one character stands for (``@@``, ``\\.``)."""

_NAME = re.compile(r"[A-Za-z0-9_]*")
"""A command's name after its sigil: ASCII only, so a letter beyond ASCII ends it."""

_SIGIL_OR_TICK = re.compile(r"[`@\\]")
"""What a token can start with."""

_SIGIL = re.compile(r"[@\\]")

_TICKS = re.compile(r"`+")

_WORD = re.compile(r"\s*(\S+)")
"""A word argument: the whitespace before it skipped, then non-whitespace."""

_ONLY_REGIONS = re.compile(r"\s*(?:[@\\][{}]\s*)*")
"""A line of region tokens and whitespace only."""

_MATH_ENDS = {close: re.compile(r"[@\\]f" + re.escape(close)) for close in "]}$"}
"""The end of a math block (``f]``, ``f}``) or of inline math (``f$``), anywhere."""

_TRAILING_PUNCTUATION = frozenset(".,;:!?")
"""What an inline command's word loses at its end."""


@dataclass(frozen=True)
class Syntax:
    """What a block is read with: the configuration and the file's language."""

    trace_commands: tuple[DoxygenTraceCommand, ...] = ()
    """The configured trace commands, each a named command whose IDs become links."""
    reference_markers: tuple[str, ...] = ()
    """The need-ID reference markers whose text leaves the body (``need_id_refs.markers``
    when ``get_need_id_refs`` is on, else none)."""
    language: CommentType = CommentType.cpp
    """The file's comment type: a C# block has its XML tags dropped first, and only a
    Python block's ``package`` command makes it a file block."""
    scope_language: str = "cpp"
    """The file's scope language (``entity.scope_language``): the language of a code
    block that names none."""
    trace_names: frozenset[str] = field(init=False, repr=False, compare=False)
    """The trace commands' names, for the lookup."""

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "trace_names",
            frozenset(trace.command for trace in self.trace_commands),
        )


class CommandKind(Enum):
    """What a named command does."""

    TRACE = "trace"
    """A configured trace command."""
    NEED_ID = "need_id"
    GROUP = "group"
    """``defgroup``, ``addtogroup``, ``weakgroup``."""
    INGROUP = "ingroup"
    NAME = "name"
    """Removed with the rest of its line; makes a member-group block."""
    FILE = "file"
    """``file`` or ``package``: removed with one optional word."""
    COND = "cond"
    """Removed with everything up to its ``endcond``."""
    END_COND = "end_cond"
    """An ``endcond`` outside a ``cond``: removed."""
    LABEL = "label"
    """``if``, ``ifnot``, ``elseif``: removed with their label."""
    BARE = "bare"
    """``else``, ``endif``: removed."""
    BLOCK = "block"
    """Starts an element of the body."""
    END = "end"
    """An end command outside its region: written as an other command."""
    INLINE = "inline"
    """Marks up text inside a line."""
    STRUCTURAL = "structural"
    """Documents an entity named elsewhere, or a page."""
    OTHER = "other"
    """Any other known command: written as itself."""


class Block(Enum):
    """What a block command starts."""

    BRIEF = "brief"
    DETAILS = "details"
    PARAM = "param"
    TPARAM = "tparam"
    RETVAL = "retval"
    EXCEPTION = "exception"
    RETURNS = "returns"
    DIRECTIVE = "directive"
    """A command written as a directive (:attr:`Command.directive`)."""
    PAR = "par"
    FIELD = "field"
    """A field, by its name (:attr:`Command.argument`)."""
    LIST_ITEM = "list_item"
    CODE = "code"
    VERBATIM = "verbatim"
    DIAGRAM = "diagram"
    """A literal block up to the end command :attr:`Command.argument`."""
    ONLY = "only"
    """Removed up to the end command :attr:`Command.argument`."""
    INTERNAL = "internal"
    """Removed up to ``endinternal`` or the block's end."""
    COPY = "copy"
    """``copydoc``, ``copybrief``, ``copydetails``: a see-also of the entity it names,
    nothing copied."""


class Inline(Enum):
    """What an inline command does."""

    CODE = "code"
    """``c``, ``p``: an inline literal."""
    EMPHASIS = "emphasis"
    """``a``, ``e``, ``em``."""
    STRONG = "strong"
    """``b``."""
    REF = "ref"
    LINK = "link"
    """Removed with its target."""
    DROP = "drop"
    """``endlink``, ``n``: removed."""


@dataclass(frozen=True)
class Directive:
    """A command written as a directive: its opening line, and the title of the rubric
    written instead when its content is empty."""

    opening: str
    title: str


@dataclass(frozen=True)
class Command:
    """What a named command does, with what it needs to do it."""

    kind: CommandKind
    block: Block | None = None
    inline: Inline | None = None
    argument: str = ""
    """The group command's name for :attr:`CommandKind.GROUP`, ``package`` for that
    command, a field's name, or the end command of a diagram or removed region."""
    directive: Directive | None = None


def _directive(name: str, title: str) -> Command:
    return Command(
        CommandKind.BLOCK, Block.DIRECTIVE, directive=Directive(f".. {name}::", title)
    )


def _admonition(title: str) -> Command:
    return Command(
        CommandKind.BLOCK,
        Block.DIRECTIVE,
        directive=Directive(f".. admonition:: {title}", title),
    )


def _block(block: Block, argument: str = "") -> Command:
    return Command(CommandKind.BLOCK, block, argument=argument)


def _inline(inline: Inline) -> Command:
    return Command(CommandKind.INLINE, inline=inline)


_BEHAVIOUR: dict[str, Command] = {
    "defgroup": Command(CommandKind.GROUP, argument="defgroup"),
    "addtogroup": Command(CommandKind.GROUP, argument="addtogroup"),
    "weakgroup": Command(CommandKind.GROUP, argument="weakgroup"),
    "ingroup": Command(CommandKind.INGROUP),
    "name": Command(CommandKind.NAME),
    "file": Command(CommandKind.FILE),
    "package": Command(CommandKind.FILE, argument="package"),
    "cond": Command(CommandKind.COND),
    "endcond": Command(CommandKind.END_COND),
    "if": Command(CommandKind.LABEL),
    "ifnot": Command(CommandKind.LABEL),
    "elseif": Command(CommandKind.LABEL),
    "else": Command(CommandKind.BARE),
    "endif": Command(CommandKind.BARE),
    "brief": _block(Block.BRIEF),
    "short": _block(Block.BRIEF),
    "details": _block(Block.DETAILS),
    "param": _block(Block.PARAM),
    "tparam": _block(Block.TPARAM),
    "retval": _block(Block.RETVAL),
    "throw": _block(Block.EXCEPTION),
    "throws": _block(Block.EXCEPTION),
    "exception": _block(Block.EXCEPTION),
    "return": _block(Block.RETURNS),
    "returns": _block(Block.RETURNS),
    "result": _block(Block.RETURNS),
    "see": _directive("seealso", "See also"),
    "sa": _directive("seealso", "See also"),
    "note": _directive("note", "Note"),
    "warning": _directive("warning", "Warning"),
    "attention": _directive("attention", "Attention"),
    "important": _directive("important", "Important"),
    "remark": _admonition("Remark"),
    "remarks": _admonition("Remark"),
    "pre": _admonition("Precondition"),
    "post": _admonition("Postcondition"),
    "invariant": _admonition("Invariant"),
    "since": _admonition("Since"),
    "deprecated": _admonition("Deprecated"),
    "todo": _admonition("To do"),
    "bug": _admonition("Bug"),
    "test": _admonition("Test"),
    "par": _block(Block.PAR),
    "author": _block(Block.FIELD, "Author"),
    "authors": _block(Block.FIELD, "Author"),
    "version": _block(Block.FIELD, "Version"),
    "date": _block(Block.FIELD, "Date"),
    "copyright": _block(Block.FIELD, "Copyright"),
    "li": _block(Block.LIST_ITEM),
    "arg": _block(Block.LIST_ITEM),
    "code": _block(Block.CODE),
    "verbatim": _block(Block.VERBATIM),
    "dot": _block(Block.DIAGRAM, "enddot"),
    "msc": _block(Block.DIAGRAM, "endmsc"),
    "startuml": _block(Block.DIAGRAM, "enduml"),
    "mermaid": _block(Block.DIAGRAM, "endmermaid"),
    "htmlonly": _block(Block.ONLY, "endhtmlonly"),
    "latexonly": _block(Block.ONLY, "endlatexonly"),
    "xmlonly": _block(Block.ONLY, "endxmlonly"),
    "rtfonly": _block(Block.ONLY, "endrtfonly"),
    "manonly": _block(Block.ONLY, "endmanonly"),
    "docbookonly": _block(Block.ONLY, "enddocbookonly"),
    "internal": _block(Block.INTERNAL, "endinternal"),
    "copydoc": _block(Block.COPY),
    "copybrief": _block(Block.COPY),
    "copydetails": _block(Block.COPY),
    **dict.fromkeys(
        (
            "endcode",
            "endverbatim",
            "enddot",
            "endmsc",
            "enduml",
            "endmermaid",
            "endhtmlonly",
            "endlatexonly",
            "endxmlonly",
            "endrtfonly",
            "endmanonly",
            "enddocbookonly",
            "endinternal",
        ),
        Command(CommandKind.END),
    ),
    "c": _inline(Inline.CODE),
    "p": _inline(Inline.CODE),
    "a": _inline(Inline.EMPHASIS),
    "e": _inline(Inline.EMPHASIS),
    "em": _inline(Inline.EMPHASIS),
    "b": _inline(Inline.STRONG),
    "ref": _inline(Inline.REF),
    "link": _inline(Inline.LINK),
    "endlink": _inline(Inline.DROP),
    "n": _inline(Inline.DROP),
    **dict.fromkeys(
        (
            "fn",
            "var",
            "def",
            "typedef",
            "class",
            "struct",
            "union",
            "enum",
            "namespace",
            "interface",
            "protocol",
            "category",
            "property",
            "concept",
            "module",
            "page",
            "mainpage",
            "subpage",
            "dir",
            "example",
            "requirement",
        ),
        Command(CommandKind.STRUCTURAL),
    ),
}
"""What each Doxygen command read for its own meaning does: the five command sets of
the configuration, which ``test_doxygen_text`` holds to this table."""

_OTHER = Command(CommandKind.OTHER)
_TRACE = Command(CommandKind.TRACE)
_NEED_ID = Command(CommandKind.NEED_ID)

_KNOWN: dict[str, Command] = {
    name: _BEHAVIOUR.get(name, _OTHER) for name in DOXYGEN_COMMANDS
}
"""Every Doxygen command, by name: a name of no set is written as itself."""


# @Doxygen command recognition, IMPL_DOXYGEN_GRAMMAR_1, impl, [FE_DOXYGEN_NEEDS]
def command(name: str, syntax: Syntax) -> Command | None:
    """What the named command ``name`` does.

    A configured trace command wins over the name's Doxygen meaning, and ``need_id`` is
    a command although Doxygen knows no such name.

    :param name: The name, without its sigil.
    :param syntax: What the block is read with.
    :return: What it does, or ``None`` when it is no known name (it is then text).
    """
    if name in syntax.trace_names:
        return _TRACE
    if name == NEED_ID:
        return _NEED_ID
    return _KNOWN.get(name)


class TokenKind(Enum):
    """What a line holds at one place."""

    NAMED = "named"
    REGION = "region"
    """A region token; :attr:`Token.flag` says whether it opens."""
    INLINE_MATH = "inline_math"
    MATH_OPEN = "math_open"
    """``f[`` or ``f{``; :attr:`Token.flag` says whether an environment name follows."""
    MATH_CLOSE = "math_close"
    """``f]`` or ``f}`` outside a math block."""
    ESCAPE = "escape"
    """An escape; :attr:`Token.text` holds the characters it stands for."""
    SPACE = "space"
    """Backslash-space: a space that ends no sentence."""
    CODE_SPAN = "code_span"
    """A code span; :attr:`Token.content` is the range of the text between its runs."""


@dataclass(frozen=True, slots=True)
class Token:
    """One token of a line: what it is and where, as ``str`` offsets."""

    kind: TokenKind
    start: int
    end: int
    """One past its last character."""
    name: str = ""
    """A named command's name, without the sigil."""
    command: Command | None = None
    """What a named command does."""
    flag: bool = False
    text: str = ""
    content: tuple[int, int] = (0, 0)


def next_token(line: str, start: int, syntax: Syntax) -> Token | None:
    """The first token of ``line`` at or after ``start``.

    :param line: The line.
    :param start: Where to start looking.
    :param syntax: What the block is read with.
    :return: The token, or ``None`` when the line holds no more.
    """
    at = start
    while (found := _SIGIL_OR_TICK.search(line, at)) is not None:
        at = found.start()
        if line[at] == "`":
            run = _run_end(line, at) - at
            close = _closing_run(line, at + run, run)
            if close is not None:
                return Token(
                    TokenKind.CODE_SPAN, at, close + run, content=(at + run, close)
                )
            at += run
            continue
        token = _symbol_at(line, at) or _named_at(line, at, syntax)
        if token is not None:
            return token
        at += 1
    return None


def _run_end(line: str, at: int) -> int:
    """One past the run of backticks that starts at ``at``."""
    found = _TICKS.match(line, at)
    return found.end() if found is not None else at


def _closing_run(line: str, start: int, length: int) -> int | None:
    """The start of the first run of exactly ``length`` backticks at or after ``start``
    (each run read whole)."""
    for run in _TICKS.finditer(line, start):
        if run.end() - run.start() == length:
            return run.start()
    return None


def _symbol_at(line: str, at: int) -> Token | None:
    """The symbol command at the sigil at ``at``, if any."""
    after = at + 1
    kind: TokenKind
    if line.startswith("{", after):
        kind, length, flag, text = TokenKind.REGION, 1, True, ""
    elif line.startswith("}", after):
        kind, length, flag, text = TokenKind.REGION, 1, False, ""
    elif line.startswith("f$", after):
        kind, length, flag, text = TokenKind.INLINE_MATH, 2, False, ""
    elif line.startswith("f[", after):
        kind, length, flag, text = TokenKind.MATH_OPEN, 2, False, ""
    elif line.startswith("f{", after):
        kind, length, flag, text = TokenKind.MATH_OPEN, 2, True, ""
    elif line.startswith("f]", after) or line.startswith("f}", after):
        kind, length, flag, text = TokenKind.MATH_CLOSE, 2, False, ""
    elif line.startswith("---", after):
        kind, length, flag, text = TokenKind.ESCAPE, 3, False, "---"
    elif line.startswith("--", after):
        kind, length, flag, text = TokenKind.ESCAPE, 2, False, "--"
    elif line.startswith("::", after):
        kind, length, flag, text = TokenKind.ESCAPE, 2, False, "::"
    elif line[at] == "\\" and line.startswith(" ", after):
        kind, length, flag, text = TokenKind.SPACE, 1, False, ""
    elif after < len(line) and line[after] in _ESCAPES:
        kind, length, flag, text = TokenKind.ESCAPE, 1, False, line[after]
    else:
        return None
    return Token(kind, at, after + length, flag=flag, text=text)


def may_start_command(line: str, at: int) -> bool:
    """Whether a named command may start at ``at``: at the line's start, or after
    whitespace or one of ``( [ { < , ; " '``."""
    if at == 0:
        return True
    before = line[at - 1]
    return before.isspace() or before in _COMMAND_PRECEDERS


def _name_end(line: str, at: int) -> int:
    """One past the name after the sigil at ``at``."""
    found = _NAME.match(line, at + 1)
    return found.end() if found is not None else at + 1


def _named_at(line: str, at: int, syntax: Syntax) -> Token | None:
    """The named command at the sigil at ``at``, if any."""
    if not may_start_command(line, at):
        return None
    end = _name_end(line, at)
    name = line[at + 1 : end]
    found = command(name, syntax)
    if found is None:
        return None
    return Token(TokenKind.NAMED, at, end, name=name, command=found)


def find_named(
    line: str, start: int, names: tuple[str, ...]
) -> tuple[int, int, int] | None:
    """The first named command at or after ``start`` whose name is one of ``names``,
    recognised as named commands are while nothing else on the line is (inside a
    verbatim region).

    :return: Its start, its end, and the index of its name in ``names``; ``None`` when
        there is none.
    """
    at = start
    while (found := _SIGIL.search(line, at)) is not None:
        at = found.start()
        if may_start_command(line, at):
            end = _name_end(line, at)
            name = line[at + 1 : end]
            if name in names:
                return at, end, names.index(name)
        at += 1
    return None


def find_math_end(
    line: str, start: int, close: str, limit: int | None = None
) -> tuple[int, int] | None:
    """The first sigil, ``f`` and ``close`` at or after ``start`` (and before
    ``limit``): the end of a math block (``]``, ``}``) or of inline math (``$``),
    recognised anywhere.

    :return: Its start and end, or ``None``.
    """
    found = _MATH_ENDS[close].search(line, start, len(line) if limit is None else limit)
    return None if found is None else found.span()


def argument_end(line: str, start: int, syntax: Syntax) -> int:
    """Where an argument that runs to the end of its line stops: at the next named
    command or region token at or after ``start``, else at the line's end. A code span is
    skipped whole, so a command inside one does not stop it."""
    at = start
    while (token := next_token(line, at, syntax)) is not None:
        if token.kind is TokenKind.NAMED or token.kind is TokenKind.REGION:
            return token.start
        at = token.end
    return len(line)


def word_at(line: str, start: int, limit: int | None = None) -> tuple[int, int] | None:
    """The word argument after ``start``: the whitespace after it skipped, then the
    maximal run of non-whitespace characters, nothing in it recognised.

    :param limit: Where the line is taken to end.
    :return: The word's range, or ``None`` when the line ends first.
    """
    found = _WORD.match(line, start, len(line) if limit is None else limit)
    return None if found is None else found.span(1)


def trim_word(word: str) -> str:
    """An inline command's word without what trails it: a trailing ``.``, ``,``, ``;``,
    ``:``, ``!`` or ``?``, or a trailing ``)`` while the word holds more ``)`` than
    ``(``, removed as long as one is there."""
    while word:
        if word[-1] in _TRAILING_PUNCTUATION or (
            word[-1] == ")" and word.count(")") > word.count("(")
        ):
            word = word[:-1]
        else:
            break
    return word


def only_regions(line: str) -> bool:
    """Whether ``line`` holds nothing but region tokens and whitespace (a grouping
    block's lines): those tokens are recognised anywhere, and any other character, a
    backtick opening a code span among them, is content."""
    return _ONLY_REGIONS.fullmatch(line) is not None
