import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ignore import Error as IgnoreError
from ignore import WalkBuilder
from ignore.overrides import OverrideBuilder

from sphinx_codelinks.logger import get_logger
from sphinx_codelinks.source_discover.config import (
    COMMENT_FILETYPE,
    CommentType,
    SourceDiscoverConfig,
)

logger = get_logger(__name__)


def glob_problem(pattern: str) -> str | None:
    """Why ``pattern`` is no glob, or ``None`` when it compiles.

    It is compiled as an ``include`` pattern is (:meth:`SourceDiscover._build_overrides`),
    by the glob library of the ``ignore`` crate, so the reason is that library's own
    (``unclosed character class; missing ']'``), as ubCode's is. A gitignore comment
    (a pattern starting with ``#``) compiles to nothing, and so is no problem.
    """
    try:
        OverrideBuilder(Path()).add(pattern)
    except IgnoreError as error:
        message = str(error)
        return message.removeprefix(f"error parsing glob '{pattern}': ")
    return None


# The ``include`` patterns, matched in memory. The ``ignore`` crate's Python binding
# compiles a pattern (``OverrideBuilder``) and walks with it, and offers no match of a
# path: the rule matching of the Doxygen plan, which reads no file, matches through this
# port of what the crate does with an ``include`` pattern -- the gitignore line
# (``GitignoreBuilder::add_line``), the glob (``globset``'s parser and its regular
# expression, separators literal, ``\`` an escape, case sensitive, and matched against
# the path's UTF-8 BYTES, as ``globset`` matches: ``?`` and a class take one byte, so
# ``?.c`` does not select ``é.c``) and the override's verdict, a directory included.
# ``tests/test_include_globs.py`` holds it to the walk. The two Doxygen keys read the
# same lines with ``.gitignore``'s own verdict instead (:class:`GitignoreGlobs`).
#
# ``globset`` reads one thing by platform: where ``\`` is a path separator (Windows,
# ``std::path::is_separator``), a ``\`` next to ``**`` counts as one when it decides
# whether the ``**`` stands between separators, so ``**\*.h`` is ``**/*.h`` there and
# ``**`` then an escaped ``*`` elsewhere; every other ``\`` escapes the next character
# on every platform (the ``ignore`` crate builds each line with ``backslash_escape``).
# :data:`BACKSLASH_SEPARATES` is this platform's reading, and each reader takes the
# reading as a parameter, so either is tested on any platform.

BACKSLASH_SEPARATES = os.sep == "\\"
"""Whether ``\`` is a path separator on this platform, as ``globset`` reads it next to
``**``: on Windows."""


@dataclass(frozen=True)
class _GlobToken:
    """One token of a glob, as ``globset`` parses it."""

    kind: str
    """``literal``, ``any``, ``zero_or_more``, ``recursive_prefix``,
    ``recursive_suffix``, ``recursive_zero_or_more``, ``class`` or ``alternates``."""
    text: str = ""
    """A literal's character; a class's members as a regular expression."""
    branches: tuple[tuple["_GlobToken", ...], ...] = ()
    """An alternation's branches."""


_RECURSIVE = ("recursive_prefix", "recursive_suffix")


def _class_member(char: str) -> str:
    """A character of a class as the regular expression over bytes writes it: an ASCII
    character escaped, any other as the ``\\xNN`` escapes of its UTF-8 bytes (each a
    member of its own, as in ``globset``'s byte-wise class)."""
    return _byte_literal(char).decode("ascii")


def _glob_tokens(glob: str, backslash_separates: bool = False) -> list[_GlobToken]:
    """The tokens of ``glob`` (one :func:`glob_problem` accepts); with
    ``backslash_separates``, a ``\`` next to ``**`` is a separator, as ``/`` is
    (:data:`BACKSLASH_SEPARATES`)."""
    separators = ("/", "\\") if backslash_separates else ("/",)
    branches: list[list[_GlobToken]] = [[]]
    open_at: list[int] = []
    at = 0

    def push(kind: str, text: str = "") -> None:
        branches[-1].append(_GlobToken(kind, text))

    while at < len(glob):
        char = glob[at]
        at += 1
        if char == "?":
            push("any")
        elif char == "*":
            previous = glob[at - 2] if at >= 2 else None
            if at >= len(glob) or glob[at] != "*":
                push("zero_or_more")
            else:
                at += 1
                following = glob[at] if at < len(glob) else None
                if not branches[-1]:
                    if following is not None and following not in separators:
                        push("zero_or_more")
                        push("zero_or_more")
                    else:
                        push("recursive_prefix")
                        at += 1
                elif previous not in separators and (
                    len(branches) <= 1 or previous not in (",", "{")
                ):
                    push("zero_or_more")
                    push("zero_or_more")
                else:
                    if following is None or (
                        following in (",", "}") and len(branches) >= 2
                    ):
                        suffix = True
                    elif following in separators:
                        at += 1
                        suffix = False
                    else:
                        push("zero_or_more")
                        push("zero_or_more")
                        continue
                    last = branches[-1].pop()
                    if last.kind in _RECURSIVE:
                        branches[-1].append(last)
                    else:
                        push("recursive_suffix" if suffix else "recursive_zero_or_more")
        elif char == "[":
            negated = at < len(glob) and glob[at] in "!^"
            at += negated
            ranges: list[list[str]] = []
            first = True
            in_range = False
            while True:
                member = glob[at]
                at += 1
                if member == "]" and not first:
                    break
                if member == "-" and not first:
                    if in_range:
                        ranges[-1][1] = "-"
                    in_range = not in_range
                elif in_range:
                    ranges[-1][1] = member
                    in_range = False
                else:
                    ranges.append([member, member])
                first = False
            if in_range:
                ranges.append(["-", "-"])
            members = "".join(
                _class_member(low)
                if low == high
                else f"{_class_member(low)}-{_class_member(high)}"
                for low, high in ranges
            )
            push("class", f"[{'^' if negated else ''}{members}]")
        elif char == "{":
            open_at.append(len(branches))
            branches.append([])
        elif char == "}":
            start = open_at.pop()
            alternation = tuple(tuple(branch) for branch in branches[start:])
            del branches[start:]
            branches[-1].append(_GlobToken("alternates", branches=alternation))
        elif char == "," and open_at:
            branches.append([])
        elif char == "\\":
            char = glob[at]
            at += 1
            push("literal", char)
        else:
            push("literal", char)
    return branches[0]


_TOKEN_REGEX = {
    "any": rb"[^/]",
    "zero_or_more": rb"[^/]*",
    "recursive_prefix": rb"(?:/?|.*/)",
    "recursive_suffix": rb"/.*",
    "recursive_zero_or_more": rb"(?:/|/.*/)",
}


def _byte_literal(text: str) -> bytes:
    """``text`` as a regular expression over bytes that matches its UTF-8 encoding: an
    ASCII character escaped as itself, any other byte as ``\\xNN``, as ``globset``
    writes a character it does not leave as it is (inside a class too, where a
    character of several bytes is so several members)."""
    escaped = []
    for byte in text.encode("utf-8", "surrogateescape"):
        if byte < 0x80:
            escaped.append(re.escape(bytes((byte,))))
        else:
            escaped.append(b"\\x%02x" % byte)
    return b"".join(escaped)


def _tokens_regex(tokens: Iterable[_GlobToken]) -> bytes:
    regex = []
    for token in tokens:
        if token.kind == "literal":
            regex.append(_byte_literal(token.text))
        elif token.kind == "class":
            regex.append(token.text.encode("ascii"))
        elif token.kind == "alternates":
            parts = [
                part for branch in token.branches if (part := _tokens_regex(branch))
            ]
            if parts:
                regex.append(b"(?:" + b"|".join(parts) + b")")
        else:
            regex.append(_TOKEN_REGEX[token.kind])
    return b"".join(regex)


def _glob_regex(glob: str, backslash_separates: bool = False) -> bytes:
    """The regular expression ``globset`` matches a whole path's bytes against for
    ``glob`` (:func:`_glob_tokens`)."""
    tokens = _glob_tokens(glob, backslash_separates)
    if len(tokens) == 1 and tokens[0].kind == "recursive_prefix":
        return b".*"
    return _tokens_regex(tokens)


def _path_bytes(path: str) -> bytes:
    """A relative path as the bytes a glob is matched against: its UTF-8 encoding (an
    undecodable file name's own bytes)."""
    return path.encode("utf-8", "surrogateescape")


def _include_glob(
    pattern: str, backslash_separates: bool = False
) -> tuple[re.Pattern[bytes], bool, bool] | None:
    """``pattern`` compiled as an ``include`` pattern is: the regular expression a path
    must match whole, whether the pattern is negated, and whether it matches directories
    only; ``None`` for a pattern that compiles to nothing (a ``#`` comment, or
    whitespace).

    The line loses trailing whitespace unless it ends in ``\\ ``; a leading ``!`` negates
    it (``\\!`` and ``\\#`` are those characters); a leading ``/`` anchors it at the root,
    as any ``/`` in it but a trailing one does, which makes it match directories only;
    an unanchored pattern matches at any depth (``**/`` is put in front), and one ending
    in ``/**`` matches only below its directory. With ``backslash_separates``, a ``\``
    next to ``**`` separates path parts in the glob (:func:`_glob_tokens`), but never
    anchors the line or makes it match directories only, as in the ``ignore`` crate.
    """
    if pattern.startswith("#"):
        return None
    line = pattern if pattern.endswith("\\ ") else pattern.rstrip()
    if not line:
        return None
    negated = False
    anchored = False
    if line.startswith(("\\!", "\\#")):
        line = line[1:]
        anchored = line.startswith("/")
    else:
        if line.startswith("!"):
            negated = True
            line = line[1:]
        if line.startswith("/"):
            line = line[1:]
            anchored = True
    only_dir = line.endswith("/")
    if only_dir:
        line = line[:-1]
        if line.endswith("\\"):
            line = line[:-1]
    glob = line
    if not anchored and "/" not in line and not glob.startswith("**/") and glob != "**":
        glob = f"**/{glob}"
    if glob.endswith("/**"):
        glob = f"{glob}/*"
    return (
        re.compile(_glob_regex(glob, backslash_separates), re.DOTALL),
        negated,
        only_dir,
    )


# @Match include patterns in memory as the discovery walk does, IMPL_INCLUDE_GLOBS_1, impl, [FE_DOXYGEN_NEEDS, FE_DISCOVERY]
class IncludeGlobs:
    """Patterns that select files as ``source_discover.include`` selects them
    (:meth:`SourceDiscover._build_overrides`), matched in memory: a path relative to the
    root, ``/``-separated, is selected exactly when a walk over a tree holding that file,
    with these patterns as its ``include``, lists it.

    So the patterns have gitignore syntax (:func:`_include_glob`), and the last one that
    matches decides: a ``!`` pattern leaves the path out, any other selects it. A path no
    pattern matches is left out when some pattern is not negated, and selected when
    every pattern is (or none compiles to anything, an empty list included). A directory
    a ``!`` pattern matches is not walked, so nothing below it is selected.

    :param patterns: The patterns, each one :func:`glob_problem` accepts.
    :param backslash_separates: Whether a ``\`` next to ``**`` separates path parts,
        as the walk reads it on Windows; by default this platform's reading
        (:data:`BACKSLASH_SEPARATES`).
    """

    def __init__(
        self,
        patterns: Iterable[str],
        *,
        backslash_separates: bool = BACKSLASH_SEPARATES,
    ) -> None:
        self._globs = [
            glob
            for pattern in patterns
            if (glob := _include_glob(pattern, backslash_separates)) is not None
        ]
        self._selecting = any(not negated for _, negated, _ in self._globs)

    def _verdict(self, path: str, *, is_dir: bool) -> bool | None:
        """``True`` when the last pattern matching ``path`` selects it, ``False`` when it
        leaves it out, ``None`` when none matches."""
        encoded = _path_bytes(path)
        for regex, negated, only_dir in reversed(self._globs):
            if (is_dir or not only_dir) and regex.fullmatch(encoded):
                return not negated
        return None

    def selects(self, path: str) -> bool:
        """Whether the patterns select the file ``path`` (relative, ``/``-separated)."""
        parts = path.split("/")
        for end in range(1, len(parts)):
            if self._verdict("/".join(parts[:end]), is_dir=True) is False:
                return False
        verdict = self._verdict(path, is_dir=False)
        return verdict if verdict is not None else not self._selecting


# @Match the Doxygen keys' globs as .gitignore lines, IMPL_INCLUDE_GLOBS_2, impl, [FE_DOXYGEN_NEEDS]
class GitignoreGlobs(IncludeGlobs):
    """Patterns that select files as the lines of a ``.gitignore`` file select what they
    ignore: the reading of the two Doxygen keys ``rules[].files`` and
    ``implementation.files`` (ubCode's ``DoxygenGlobs``, through the ``ignore`` crate's
    ``Gitignore::matched_path_or_any_parents``).

    The lines are :class:`IncludeGlobs`' (same syntax, same bytes), only the verdict on a
    file differs: the file itself is asked first, then each directory it lies in, from
    the nearest to the top, and the first of them that some pattern matches decides, by
    the last pattern that matches it: a ``!`` pattern leaves the file out, any other
    selects it. So a pattern that matches a directory selects everything below it
    (``source/``, ``source`` and ``drivers/source/`` select ``drivers/source/drv.c``),
    and a file's own match decides before its directories' (``["src/**", "!src/gen/"]``
    still selects ``src/gen/a.c``, which ``src/**`` matches; ``!src/gen/**`` leaves it
    out). A file that neither it nor a directory of it is matched by is left out when
    some pattern is not negated, and selected when every pattern is (or none compiles to
    anything).

    ``source_discover.include`` keeps the walk's reading (:class:`IncludeGlobs`).
    """

    def selects(self, path: str) -> bool:
        """Whether the patterns select the file ``path`` (relative, ``/``-separated)."""
        verdict = self._verdict(path, is_dir=False)
        parts = path.split("/")
        end = len(parts) - 1
        while verdict is None and end > 0:
            verdict = self._verdict("/".join(parts[:end]), is_dir=True)
            end -= 1
        return verdict if verdict is not None else not self._selecting


def lies_within(path: Path, directory: Path) -> bool:
    """Whether ``path`` lies below ``directory``, both resolved.

    Strings, not ``Path.is_relative_to``, which costs as much as the walk itself over
    thousands of files. ``normcase`` folds case on Windows; on a case-insensitive POSIX
    file system (APFS) a differently-spelled ancestor still counts as outside --
    harmless, the file is traced under its own spelling.
    """
    prefix = os.path.join(os.path.normcase(str(directory)), "")
    return os.path.normcase(str(path)).startswith(prefix)


def warn_outside_src_dir(walked: Path, resolved: Path, src_dir: Path) -> None:
    """Say that ``walked`` -- the path discovery reached, the link -- is not traced:
    it resolves to outside ``src_dir``. POSIX on every platform.

    The walked path leads the message rather than being its location: the CLI prints
    the message alone, and Sphinx reads a location without a ``:`` as a document
    name (``<path>.rst``) -- while a Windows path has one. It is normalised for the
    message only (``src/../x.cpp`` reads ``x.cpp``).
    """
    shown = Path(os.path.normpath(walked)).as_posix()
    logger.warning(
        f"{shown} resolves to {resolved.as_posix()}, outside src_dir "
        f"{src_dir.as_posix()}: not traced (widen src_dir to cover it, or exclude "
        "the link)",
        subtype="outside_src_dir",
    )


def _json_starts_with_comment(filepath: Path, sample_size: int = 256) -> bool:
    """Return True if a ``.json`` file's first non-whitespace content is a comment.

    Used to decide whether a ``.json`` file should be treated as JSONC. Per
    https://jsonc.org/#filename-extension a ``.json`` file should only be treated as
    JSONC when it opens with a comment (e.g. the mode line ``// -*- mode: jsonc -*-``).
    """
    try:
        with filepath.open("rb") as f:
            chunk = f.read(sample_size)
    except OSError:
        return False
    # strip a leading UTF-8 BOM, then leading whitespace
    text = chunk.removeprefix(b"\xef\xbb\xbf").lstrip()
    return text.startswith((b"//", b"/*"))


# @Source code file discovery with gitignore support, IMPL_DISC_1, impl, [FE_DISCOVERY, FE_CLI_DISCOVER]
class SourceDiscover:
    """The source files below ``src_discover_config.src_dir``, as ``source_paths``.

    A file that resolves to outside ``boundary`` -- a symbolic link out of the tree, or
    a file below a followed directory link -- is not listed, and a warning names
    its walked path (``codelinks.outside_src_dir``) unless ``warn`` is false: every
    record and copy is relative to the source directory, which cannot hold it.

    :param src_discover_config: What to walk, and how.
    :param boundary: The directory every listed file lies below; the walked directory
        when ``None``. A ``src-trace`` scope passes its project's ``src_dir``, which
        its ``:directory:`` lies below.
    :param warn: Whether to warn about a file outside ``boundary``.
    """

    def __init__(
        self,
        src_discover_config: SourceDiscoverConfig,
        *,
        boundary: Path | None = None,
        warn: bool = True,
    ):
        self.src_discover_config = src_discover_config
        self.boundary = boundary
        self.warn = warn
        # normalize the file types to lower case with leading dot
        self.file_types = {
            f".{ext}" for ext in COMMENT_FILETYPE[src_discover_config.comment_type]
        }

        self.source_paths = self._discover()

    def _build_overrides(self) -> OverrideBuilder | None:
        """Build an OverrideBuilder for include/exclude patterns.

        Include patterns are added as whitelist globs.
        Exclude patterns are added as negated globs (prefixed with ``!``).
        """
        include = self.src_discover_config.include
        # ``SourceDiscoverConfig.__post_init__`` always resolves ``exclude``
        # to a concrete list (never leaves it ``None``); the ``| None`` on
        # the field itself only exists to detect "not explicitly set".
        exclude = self.src_discover_config.exclude

        if not include and not exclude:
            return None

        ob = OverrideBuilder(self.src_discover_config.src_dir)

        if include:
            for pattern in include:
                ob.add(pattern)

        if exclude:
            for pattern in exclude:
                ob.add(f"!{pattern}")

        return ob

    def _discover(self) -> list[Path]:
        """Discover source files recursively in the given directory."""
        src_dir = self.src_discover_config.src_dir
        if not src_dir.is_dir():
            return []

        gitignore = self.src_discover_config.gitignore

        builder = WalkBuilder(src_dir)
        # Replicate the Rust ignore crate's standard_filters(gitignore)
        # followed by hidden(false), matching ubc_codelinks behaviour.
        builder.ignore(gitignore)
        builder.parents(gitignore)
        builder.git_ignore(gitignore)
        builder.git_global(gitignore)
        builder.git_exclude(gitignore)
        builder.hidden(False)
        builder.follow_links(self.src_discover_config.follow_links)

        override_builder = self._build_overrides()
        if override_builder is not None:
            builder.overrides(override_builder.build())

        boundary = (self.boundary or src_dir).resolve()
        discovered_files = []
        for entry in builder.build():
            filepath = entry.path()
            if not filepath.is_file():
                continue
            if self.file_types and filepath.suffix.lower() not in self.file_types:
                continue
            # @JSONC .json files require a leading comment, IMPL_JSONC_3, impl, [FE_JSONC]
            # A plain ``.json`` file is only treated as JSONC when it opens with a
            # comment; otherwise it is skipped under the ``jsonc`` comment type.
            if (
                self.src_discover_config.comment_type == CommentType.jsonc
                and filepath.suffix.lower() == ".json"
                and not _json_starts_with_comment(filepath)
            ):
                continue
            # resolve() produces canonical absolute paths; follow_links only
            # controls whether the walker descends into symlinked directories
            resolved = filepath.resolve()
            if not lies_within(resolved, boundary):
                # a link out of the tree: no root-relative path, no copy (#2062)
                if self.warn:
                    warn_outside_src_dir(filepath, resolved, boundary)
                continue
            discovered_files.append(resolved)

        # a file reached through a symbolic link inside the tree resolves to a path
        # already found: list each file once, or every caller analyses it once per
        # path to it
        sorted_filepaths = sorted(
            dict.fromkeys(discovered_files),
            key=lambda x: os.path.normcase(os.path.normpath(x)),
        )
        return sorted_filepaths
