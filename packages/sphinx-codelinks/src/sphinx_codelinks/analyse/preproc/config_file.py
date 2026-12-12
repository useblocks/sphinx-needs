"""Clang configuration files (``--config=<file>``), read as clang 18 reads them.

A compile command may name a configuration file, whose options clang applies before
the command line's own. The compile-command filter (:mod:`.compile_db`) does not pass
the ``--config`` on: it reads the file here, into the options it holds, and filters
those as it filters the command line, so that a writer in the file is left out like
any other and the target and macros the file sets are applied.

The grammar is clang 18.1.1's (``Driver::loadConfigFiles`` and ``readConfigFile`` in
``clang/lib/Driver/Driver.cpp``; ``tokenizeConfigFile``, ``TokenizeGNUCommandLine``
and ``ExpansionContext`` in ``llvm/lib/Support/CommandLine.cpp``):

- a UTF-16 file with a byte order mark is read as UTF-16; a UTF-8 one loses its mark;
- outside a line, whitespace is skipped and a line whose first other character is ``#``
  is a comment; a backslash before a line end joins the next line; each line is split
  into words as a POSIX shell would, with backslash escapes and ``"``/``'`` quotes;
- ``<CFGDIR>`` in a word is replaced by the file's directory;
- a word ``@<file>`` is replaced by the words of ``<file>``, read the same way (a
  relative name against the directory of the file it is in); a word
  ``--config=<file>`` naming a path is the same as ``@<file>``, ``<file>`` appended to
  that directory even when it is absolute (as clang 18 does: such a file is then not
  found); a missing file, or one included again inside itself, is an error.

Where clang would refuse the compile (a file it cannot read), the configuration file is
left out instead, and so is one this module bounds: a file over :data:`MAX_BYTES`, more
than :data:`MAX_DEPTH` nested ``@`` files, a nested ``--config=`` naming no path (clang
searches the folders of its own program, which a parse does not have), and a file,
nested or not, that is not a regular file (a pipe would make the parse wait; standard
input would be read). One :class:`Budget` bounds the whole expansion of an entry: every
file read counts toward :data:`MAX_FILES`, every word (an ``@`` word included) toward
:data:`MAX_WORDS`; it is not refunded, so when a cap is passed the configuration file
being read is left out whole, and so is every later one of the entry.

A file that is not valid UTF-8 is read with its undecodable bytes kept as they are
(``surrogateescape``): the loader hands every argument to libclang as the bytes it was
read from, as clang reads the file.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

#: The largest configuration (or nested ``@``) file read, in bytes.
MAX_BYTES = 1 << 20
#: The deepest nesting of ``@`` files read inside a configuration file.
MAX_DEPTH = 16
#: The most words the configuration files of one entry may expand to, ``@`` words
#: included.
MAX_WORDS = 100_000
#: The most files (configuration and nested ``@`` files, each time one is read) the
#: configuration files of one entry may read.
MAX_FILES = 256

_CFGDIR = "<CFGDIR>"
_CONFIG_EQ = "--config="
_SEPARATORS = "/\\" if os.name == "nt" else "/"
_PREFERRED = "\\" if os.name == "nt" else "/"
_WHITESPACE = " \t\r\n"


class ConfigFileError(Exception):
    """A configuration file that is left out, and why."""


@dataclass
class Budget:
    """What the configuration files of one entry have used of :data:`MAX_FILES` and
    :data:`MAX_WORDS`."""

    files: int = 0
    words: int = 0

    def read(self) -> None:
        self.files += 1
        if self.files > MAX_FILES:
            raise ConfigFileError(f"more than {MAX_FILES} files")

    def word(self) -> None:
        self.words += 1
        if self.words > MAX_WORDS:
            raise ConfigFileError(f"more than {MAX_WORDS} words")


def names_a_path(name: str) -> bool:
    """Whether a ``--config`` value names a file by its path (it has a directory part)
    rather than by a name clang looks for in its own folders."""
    return any(separator in name for separator in _SEPARATORS)


def _append(base: str, component: str) -> str:
    """``component`` appended to the path ``base`` as ``llvm::sys::path::append``
    appends it: one separator between, a leading separator of ``component`` kept
    only when ``base`` does not end with one (so an absolute ``component`` is
    appended, not substituted)."""
    if base and base[-1] in _SEPARATORS:
        return base + component.lstrip(_SEPARATORS)
    if not base or (component and component[0] in _SEPARATORS):
        return base + component
    return base + _PREFERRED + component


def _expand_cfgdir(word: str, base: str) -> str:
    """``word`` with each ``<CFGDIR>`` replaced by ``base``, as clang's
    ``ExpandBasePaths`` does: the text before the first is kept as it is, each later
    piece and the rest are appended as path components."""
    if _CFGDIR not in word:
        return word
    pieces = word.split(_CFGDIR)
    result = ""
    for index, piece in enumerate(pieces[:-1]):
        result = piece if index == 0 else _append(result, piece)
        result += base
    if pieces[-1]:
        result = _append(result, pieces[-1])
    return result


def _gnu_words(line: str) -> list[str]:
    """``line`` split as ``TokenizeGNUCommandLine`` splits it."""
    words: list[str] = []
    token: list[str] = []
    index, end = 0, len(line)
    while index < end:
        if not token:
            while index < end and line[index] in _WHITESPACE:
                index += 1
            if index == end:
                break
        char = line[index]
        if char == "\\" and index + 1 < end:
            token.append(line[index + 1])
            index += 2
            continue
        if char in "\"'":
            index += 1
            while index < end and line[index] != char:
                if line[index] == "\\" and index + 1 < end:
                    index += 1
                token.append(line[index])
                index += 1
            if index == end:
                break
            index += 1
            continue
        if char in _WHITESPACE:
            if token:
                words.append("".join(token))
            token = []
            index += 1
            continue
        token.append(char)
        index += 1
    if token:
        words.append("".join(token))
    return words


def tokenize(text: str) -> list[str]:
    """The words of the configuration file ``text``, as ``tokenizeConfigFile`` reads
    them: comment lines left out, continued lines joined, each line split into
    words."""
    words: list[str] = []
    index, end = 0, len(text)
    while index < end:
        if text[index] in _WHITESPACE:
            index += 1
            continue
        if text[index] == "#":
            while index < end and text[index] != "\n":
                index += 1
            continue
        line: list[str] = []
        start = index
        while index < end:
            if text[index] == "\\":
                if index + 1 < end:
                    index += 1
                    if text[index] == "\n" or (
                        text[index] == "\r"
                        and index + 1 < end
                        and text[index + 1] == "\n"
                    ):
                        line.append(text[start : index - 1])
                        if text[index] == "\r":
                            index += 1
                        start = index + 1
            elif text[index] == "\n":
                break
            index += 1
        line.append(text[start:index])
        words += _gnu_words("".join(line))
    return words


def _read(path: Path) -> str:
    """The text of the regular file ``path``, decoded as clang decodes it."""
    try:
        info = path.stat()
    except (OSError, ValueError) as error:
        raise ConfigFileError(f"cannot open {path}: {error}") from error
    if not stat.S_ISREG(info.st_mode):
        raise ConfigFileError(f"{path} is not a regular file")
    if info.st_size > MAX_BYTES:
        raise ConfigFileError(f"{path} is over {MAX_BYTES} bytes")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ConfigFileError(f"cannot read {path}: {error}") from error
    if len(data) > MAX_BYTES:
        raise ConfigFileError(f"{path} is over {MAX_BYTES} bytes")
    try:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        return data.decode("utf-8", "surrogateescape")
    except UnicodeDecodeError as error:
        raise ConfigFileError(f"cannot decode {path}: {error}") from error


def _words_of(path: Path) -> tuple[str, ...]:
    """The words of the file ``path`` (:func:`_read_words`), read once per path, size
    and modification time, for the process: an edited file has a new key."""
    try:
        info = path.stat()
    except (OSError, ValueError) as error:
        raise ConfigFileError(f"cannot open {path}: {error}") from error
    return _read_words(str(path), info.st_mtime_ns, info.st_size)


@lru_cache(maxsize=256)
def _read_words(name: str, mtime_ns: int, size: int) -> tuple[str, ...]:
    """The words of the file ``name``, ``<CFGDIR>`` replaced and every ``@<file>`` and
    ``--config=<path>`` made an ``@`` of an absolute name, as clang's
    ``expandResponseFile`` makes them inside a configuration file (``mtime_ns`` and
    ``size`` key the cache)."""
    del mtime_ns, size
    path = Path(name)
    base = str(path.parent)
    words = []
    for word in tokenize(_read(path)):
        word = _expand_cfgdir(word, base)
        if word.startswith("@"):
            name = word[1:]
            if not Path(name).is_absolute():
                word = "@" + _append(base, name)
        elif word.startswith(_CONFIG_EQ):
            name = word[len(_CONFIG_EQ) :]
            if not names_a_path(name):
                raise ConfigFileError(f"{path} names the configuration file {name!r}")
            word = "@" + _append(base, name)
        words.append(word)
    return tuple(words)


def _expand(words: tuple[str, ...], stack: list[Path], budget: Budget) -> list[str]:
    """``words`` with every ``@<file>`` replaced by that file's words, recursively."""
    out: list[str] = []
    for word in words:
        budget.word()
        if not word.startswith("@"):
            out.append(word)
            continue
        path = Path(word[1:])
        if not path.exists():
            raise ConfigFileError(f"cannot open {path}")
        if any(_same(path, outer) for outer in stack):
            raise ConfigFileError(f"recursive expansion of {path}")
        if len(stack) > MAX_DEPTH:
            raise ConfigFileError(f"more than {MAX_DEPTH} nested files")
        budget.read()
        out += _expand(_words_of(path), [*stack, path], budget)
    return out


def _same(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def read_config_file(
    name: str, directory: Path, budget: Budget | None = None
) -> list[str]:
    """The options of the configuration file ``name`` (a ``--config`` value naming a
    path; a relative one is taken against ``directory``, the entry's), every nested
    file read in, counted in ``budget`` (the entry's, shared by its files).

    :raises ConfigFileError: The file is left out (see the module's docstring).
    """
    budget = budget if budget is not None else Budget()
    path = Path(name)
    if not path.is_absolute():
        path = directory / path
    budget.read()
    return _expand(_words_of(path), [path], budget)
