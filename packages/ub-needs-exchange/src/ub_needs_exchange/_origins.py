"""The origins table of the draft ``"2a3"``: its pure rules (**private, unreleased**).

``design/v2a3-draft.md`` is the contract; each function names the rule it implements,
and ``tests/fixtures/needs_json_2a3_draft_conformance.toml`` (its layers ``git-config``,
``entry``, ``decision``, ``copy`` and ``root``) pins them. Standard library only, and pure: nothing here reads a
file, runs a process or looks at the environment.

PRIVATE until the draft is released: nothing is exported from the package, nothing in
the package imports this module (``reader.py`` serves ``Version._origins`` without it),
and no released route of any consumer reaches it. A later release may rename or remove
any name here.

- :func:`config_remote_url` -- rule 16, the ``origin`` remote's url in a git ``config``;
- :func:`reduce_remote` -- rule 6, a remote URL reduced to ``{"host", "path"}``;
- :func:`written_origin` -- rule 10, what a writer writes for an upstream origin;
- :func:`reads_the_work_tree` -- rule 17, whether the writer reads the work tree at all;
- :func:`own_entry` -- rules 14 to 17, the writer's own entry, told wins key by key;
- :func:`names_a_file`, :func:`root_hops` -- rules 27, 28, 30 and 31, the root each hop
  of the writer's own build is written with, and the entry that names it;
- :func:`hold` -- rule 13, the entry each hop of a record holds;
- :func:`json_equal` -- rule 23, equality of JSON values;
- :func:`copy_origins` -- rules 20 to 24, the written table and each hop's key.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

__all__: list[str] = []

# the configuration codes of rule 17, compared by every tool as these strings
_JSON_ORIGIN_INVALID = "json_origin_invalid"
_JSON_ORIGIN_UNKNOWN_KEY = "json_origin_unknown_key"
_JSON_ORIGIN_NO_COMMIT = "json_origin_no_commit"
_JSON_ORIGIN_REMOTE_UNSURE = "json_origin_remote_unsure"
_JSON_ORIGIN_ROOT_AMBIGUOUS = "json_origin_root_ambiguous"

#: The keys ``[needs.json_origin]`` may set (rule 17), in the order a told table is read.
_TOLD_KEYS = ("git", "commit", "branch", "remote", "repo_path", "dirty", "shallow")

#: The root an entry always has (rules 7 and 27), the source directory, and the key of a
#: repository found for it that has no remote (rule 5).
_SRCDIR = "srcdir"

#: The other names of a root (rule 27): the writing machine, and what stands before the
#: ``<host>/<path>`` of another work tree's repository.
_LOCAL = "local"
_GIT = "git:"

#: What a hop's ``found`` says where its file is in the source directory's work tree
#: (rule 29).
_SOURCE = "source"

#: What a fallback label is written as when no segment of it can be (rule 10).
_URL = "url"


def _ascii_lower(text: str) -> str:
    """``A``-``Z`` to ``a``-``z``, nothing else (never Unicode case folding)."""
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


def _is_ascii_letter(char: str) -> bool:
    return "A" <= char <= "Z" or "a" <= char <= "z"


def _is_ascii_digit(char: str) -> bool:
    return "0" <= char <= "9"


# --------------------------------------------------------------------------- rule 16

_LF = 0x0A
_CR = 0x0D
#: Whitespace of rule 16: space, tab and CR -- not LF, not VT, not FF.
_WHITESPACE = frozenset({0x20, 0x09, _CR})
_SEMICOLON = 0x3B
_HASH = 0x23
_QUOTE = 0x22
_BACKSLASH = 0x5C
_EQUALS = 0x3D
_OPEN = 0x5B
_CLOSE = 0x5D
_DASH = 0x2D
_DOT = 0x2E
#: What ``\\`` followed by a byte stands for in a value (rule 16.4).
_ESCAPES = {_QUOTE: _QUOTE, _BACKSLASH: _BACKSLASH, 0x74: 0x09, 0x6E: _LF, 0x62: 0x08}


def _letter(byte: int) -> bool:
    return 0x41 <= byte <= 0x5A or 0x61 <= byte <= 0x7A


def _digit(byte: int) -> bool:
    return 0x30 <= byte <= 0x39


def _bytes_lower(data: bytes) -> bytes:
    return bytes(b + 32 if 0x41 <= b <= 0x5A else b for b in data)


class _NoRemote(Exception):
    """A line breaks rule 16.1 to 16.4: the file gives no remote."""


class _ConfigReader:
    """One pass over a ``config`` file's bytes, by rule 16."""

    def __init__(self, data: bytes) -> None:
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        # a CR followed by an LF is one LF; a lone CR stays (it is whitespace)
        self.data = data.replace(b"\r\n", b"\n")
        self.end = len(self.data)
        self.at = 0

    def peek(self) -> int:
        """The byte at the cursor; the end of the file reads as an LF, each time."""
        return self.data[self.at] if self.at < self.end else _LF

    def take(self) -> int:
        byte = self.peek()
        self.at += 1
        return byte

    def items(self) -> list[tuple[bytes, bytes | None, bytes, bytes | None]]:
        """Every key after the first header, in file order, as ``(section, subsection,
        key, value)``: the section's name and the key ASCII-lowercased; the subsection
        ``None`` where the header has none; the value ``None`` for a key with none. The
        old form ``[a.b.c]`` is the section ``a`` and the subsection ``b.c``
        (lowercased, as its whole name is); the extended form ``[a "s"]`` the section
        ``a`` and the subsection ``s`` as written."""
        found: list[tuple[bytes, bytes | None, bytes, bytes | None]] = []
        section: tuple[bytes, bytes | None] | None = None
        while self.at < self.end:
            byte = self.peek()
            if byte == _LF or byte in _WHITESPACE:
                self.at += 1
            elif byte in (_SEMICOLON, _HASH):
                while self.at < self.end and self.data[self.at] != _LF:
                    self.at += 1
            elif byte == _OPEN:
                section = self.header()
            elif _letter(byte):
                name, value = self.key()
                # 16.5: a key before the first header is skipped
                if section is not None:
                    found.append((*section, name, value))
            else:
                raise _NoRemote
        return found

    def header(self) -> tuple[bytes, bytes | None]:
        """Rule 16.2: the section and the subsection the header opens."""
        self.at += 1  # the "["
        name = bytearray()
        while self.at < self.end and (
            _letter(self.data[self.at])
            or _digit(self.data[self.at])
            or self.data[self.at] in (_DASH, _DOT)
        ):
            name.append(self.data[self.at])
            self.at += 1
        byte = self.peek()
        if byte == _CLOSE:
            # the old form: its name must not be empty
            if not name:
                raise _NoRemote
            self.at += 1
            old, dot, sub = _bytes_lower(bytes(name)).partition(b".")
            return old, (sub if dot else None)
        if byte not in _WHITESPACE:
            raise _NoRemote
        # the extended form: its name may be empty
        while self.at < self.end and self.data[self.at] in _WHITESPACE:
            self.at += 1
        if self.take() != _QUOTE:
            raise _NoRemote
        subsection = bytearray()
        while True:
            byte = self.take()
            if byte == _LF:
                raise _NoRemote
            if byte == _QUOTE:
                break
            if byte == _BACKSLASH:
                byte = self.take()
                if byte == _LF:
                    raise _NoRemote
            subsection.append(byte)
        if self.take() != _CLOSE:
            raise _NoRemote
        return _bytes_lower(bytes(name)), bytes(subsection)

    def key(self) -> tuple[bytes, bytes | None]:
        """Rule 16.3: the key, lowercased, and its value (``None`` for none)."""
        name = bytearray()
        while self.at < self.end and (
            _letter(self.data[self.at])
            or _digit(self.data[self.at])
            or self.data[self.at] == _DASH
        ):
            name.append(self.data[self.at])
            self.at += 1
        while self.at < self.end and self.data[self.at] in (0x20, 0x09):
            self.at += 1
        byte = self.take()
        if byte == _LF:
            return _bytes_lower(bytes(name)), None
        if byte != _EQUALS:
            raise _NoRemote
        return _bytes_lower(bytes(name)), self.value()

    def value(self) -> bytes:
        """Rule 16.4, from after the ``=`` to the end of its line."""
        quoted = False
        comment = False
        value = bytearray()
        run: int | None = None  # where a pending run of unquoted whitespace starts
        while True:
            byte = self.take()
            if byte == _LF:
                if quoted:
                    raise _NoRemote
                if run is not None:
                    del value[run:]  # the run is followed by the LF: cut
                return bytes(value)
            if comment:
                continue
            if not quoted and byte in _WHITESPACE:
                if value:
                    if run is None:
                        run = len(value)
                    value.append(byte)
                # dropped while the value is still empty
                continue
            if not quoted and byte in (_SEMICOLON, _HASH):
                comment = True
                if run is not None:
                    del value[run:]  # the run is followed by a comment: cut
                    run = None
                continue
            # any other byte read after a run keeps it, a quote or a backslash included
            run = None
            if byte == _QUOTE:
                quoted = not quoted
            elif byte == _BACKSLASH:
                byte = self.take()
                if byte == _LF:
                    continue  # the value continues on the next line
                if byte not in _ESCAPES:
                    raise _NoRemote
                value.append(_ESCAPES[byte])
            else:
                value.append(byte)


@dataclass(frozen=True)
class _ConfigFacts:
    """What one parse of a ``config`` file by rule 16 gives (rules 15 and 16): every value
    as its bytes, after rule 16.4."""

    urls: tuple[bytes, ...] = ()
    """The values of the ``url`` keys of the ``origin`` sections, in file order (16.7: a
    key with no value is skipped)."""
    worktree: tuple[bytes | None, ...] = ()
    """Every ``core.worktree`` (the section ``core``, no subsection), in file order;
    ``None`` for one with no value."""
    bare: tuple[bytes | None, ...] = ()
    """Every ``core.bare``, the same way."""
    worktree_config: tuple[bytes | None, ...] = ()
    """Every ``extensions.worktreeConfig``, the same way."""
    include: bool = False
    """Whether a section ``include`` or ``includeIf`` (ASCII-case-insensitive, with or
    without a subsection) has a ``path`` key with a value."""
    instead_of: tuple[bytes, ...] = ()
    """The values of the ``insteadOf`` keys of every ``url`` section with a subsection
    (``url.<base>``), in file order."""


def _config_facts(data: bytes) -> _ConfigFacts | None:
    """The facts of a ``config`` file's bytes, from one parse; ``None`` where a line
    breaks rule 16.1 to 16.4 (rule 16.7)."""
    try:
        items = _ConfigReader(bytes(data)).items()
    except _NoRemote:
        return None
    urls: list[bytes] = []
    instead_of: list[bytes] = []
    last: dict[str, list[bytes | None]] = {name: [] for name in _LAST_KEYS.values()}
    include = False
    for section, sub, key, value in items:
        if sub is None and (section, key) in _LAST_KEYS:
            last[_LAST_KEYS[section, key]].append(value)
        elif value is None:
            continue  # 16.7
        elif section == b"remote" and sub == b"origin" and key == b"url":
            urls.append(value)
        elif section in (b"include", b"includeif") and key == b"path":
            include = True
        elif section == b"url" and sub is not None and key == b"insteadof":
            instead_of.append(value)
    return _ConfigFacts(
        urls=tuple(urls),
        worktree=tuple(last["worktree"]),
        bare=tuple(last["bare"]),
        worktree_config=tuple(last["worktree_config"]),
        include=include,
        instead_of=tuple(instead_of),
    )


#: The keys of rule 15's work-tree configuration, by (section, key), each in a section
#: with no subsection: the field of :class:`_ConfigFacts` that keeps them.
_LAST_KEYS = {
    (b"core", b"worktree"): "worktree",
    (b"core", b"bare"): "bare",
    (b"extensions", b"worktreeconfig"): "worktree_config",
}


def _url_bytes(urls: Sequence[bytes]) -> bytes | None:
    """Rule 16.6: an empty value resets the list; the url is the first after the last
    empty one."""
    last_empty = max((index for index, url in enumerate(urls) if not url), default=-1)
    after = urls[last_empty + 1 :]
    return after[0] if after else None


def _decoded(url: bytes | None) -> str | None:
    """Rule 16.8: the url's bytes as UTF-8; ``None`` where they are not UTF-8."""
    if url is None:
        return None
    try:
        return url.decode("utf-8")
    except UnicodeDecodeError:
        return None


def config_remote_url(data: bytes) -> str | None:
    """The url of the remote ``origin`` in a git ``config`` file's bytes, or ``None``
    (rule 16; what ``git remote get-url origin`` prints on git 2.46 and later, before
    ``insteadOf``, but where rule 18 says).

    :param data: The file's bytes, as read.
    """
    facts = _config_facts(data)
    return None if facts is None else _decoded(_url_bytes(facts.urls))


def _config_boolean(value: bytes) -> bool | None:
    """``true`` or ``false``, ASCII-case-insensitive; ``None`` for any other spelling."""
    lowered = _bytes_lower(value)
    if lowered == b"true":
        return True
    if lowered == b"false":
        return False
    return None


#: The cause of a remote left out by rule 16.9: an include, or a matching ``insteadOf``.
_DROPPED_INCLUDE = "include"
_DROPPED_INSTEAD_OF = "insteadOf"


@dataclass(frozen=True)
class _WorkTreeConfig:
    """What the work-tree configuration says (rule 15's work-tree test, rule 16.9)."""

    refused: bool
    """No repository: a file of it breaks rule 16.1 to 16.4, the common
    ``extensions.worktreeConfig`` is set to anything but ``true`` or ``false``
    (ASCII-case-insensitive; a key with no value included), the last ``core.bare`` is
    anything but ``false``, or the last ``core.worktree`` has no value."""
    worktree: bytes | None = None
    """The last ``core.worktree`` value, which must name the work tree's root; ``None``
    where none is set."""
    url: str | None = None
    """The url rule 16 reads from the sequence of the files (the common ``config``, then
    ``config.worktree`` when selected), before rule 16.9; ``None`` where it gives none
    (none, or one that is not UTF-8)."""
    dropped: str | None = None
    """The cause rule 16.9 hands (an include first): :data:`_DROPPED_INCLUDE` for an
    include, whether or not there is a url (the included file may hold one), and
    :data:`_DROPPED_INSTEAD_OF` for a matching ``insteadOf``, only where there is a url;
    else ``None``."""


def _work_tree_config(
    common: bytes | None,
    config_worktree: Callable[[], bytes | None],
    *,
    linked: bool,
) -> _WorkTreeConfig:
    """Rule 15's work-tree configuration and rule 16.9's remote, from the bytes of the
    common directory's ``config`` and, ONLY when that file's last
    ``extensions.worktreeConfig`` is ``true``, of the git directory's
    ``config.worktree`` (read then, through ``config_worktree``: nothing here reads a
    file). Each file is parsed once, starting outside any section.

    The work-tree configuration (the ``core.bare`` and ``core.worktree`` that count) is,
    under the extension, the common ``config`` then ``config.worktree``, for a main and
    a linked work tree alike; without it, the common ``config`` for a main work tree and
    NOTHING for a linked one (git ignores the common ``core.bare`` and ``core.worktree``
    in a linked work tree only without the extension).

    :param common: The common ``config``'s bytes; ``None`` where there is none.
    :param config_worktree: The ``config.worktree`` bytes, ``None`` where there is none;
        called at most once, and only when that file is selected.
    :param linked: Whether the git directory has a ``commondir`` (a linked work tree).
    """
    first = _ConfigFacts() if common is None else _config_facts(common)
    if first is None:
        return _WorkTreeConfig(refused=True)
    facts = [first]
    # git reads extensions.* from the common config only
    declared = first.worktree_config[-1:]
    selected = (
        False
        if not declared
        else None
        if declared[0] is None
        else _config_boolean(declared[0])
    )
    if selected:
        data = config_worktree()
        if data is not None:
            second = _config_facts(data)
            if second is None:
                return _WorkTreeConfig(refused=True)
            facts.append(second)
    # without the extension, a linked work tree's configuration is nothing
    chosen = facts if selected or not linked else []
    worktrees = [value for f in chosen for value in f.worktree]
    bares = [value for f in chosen for value in f.bare]
    worktree = worktrees[-1] if worktrees else None
    refused = (
        selected is None
        or bool(worktrees and worktree is None)
        or bool(
            bares and (bares[-1] is None or _config_boolean(bares[-1]) is not False)
        )
    )
    raw = _url_bytes([url for f in facts for url in f.urls])
    url = _decoded(raw)
    dropped = None
    if any(f.include for f in facts):
        # with a url or without one: the included file may hold the remote
        dropped = _DROPPED_INCLUDE
    elif (
        url is not None
        and raw is not None
        and any(raw.startswith(value) for f in facts for value in f.instead_of)
    ):
        dropped = _DROPPED_INSTEAD_OF
    return _WorkTreeConfig(refused=refused, worktree=worktree, url=url, dropped=dropped)


# --------------------------------------------------------------------------- rule 6

_HOST_CHARACTERS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.-"
)


def reduce_remote(url: str) -> dict[str, str] | None:
    """A remote URL reduced to ``{"host", "path"}``, or ``None`` (rule 6).

    Every case change is ASCII only; nothing is trimmed, normalised or percent-decoded.
    """
    # 6.1
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in url):
        return None
    if "://" in url:
        # 6.2 the URL form
        scheme, rest = url.split("://", 1)
        if _ascii_lower(scheme) == "file" or "/" not in rest:
            return None
        authority, path = rest.split("/", 1)
        host = authority.rpartition("@")[2].partition(":")[0]
    else:
        # 6.3 the scp form
        if ":" not in url:
            return None
        authority, path = url.split(":", 1)
        host = authority.rpartition("@")[2]
        if "/" in host:
            return None
    # 6.4
    if "@" in path:
        return None
    # 6.5
    while host.endswith("."):
        host = host[:-1]
    host = _ascii_lower(host)
    if not host or "." not in host or any(c not in _HOST_CHARACTERS for c in host):
        return None
    # 6.6
    for index, char in enumerate(path):
        if char in "?#":
            path = path[:index]
            break
    while path.startswith("/"):
        path = path[1:]
    while path.endswith("/"):
        path = path[:-1]
    if path.endswith(".git"):
        path = path[:-4]
    while path.endswith("/"):
        path = path[:-1]
    segments = path.split("/")
    if not path or any(s in ("", "..") for s in segments) or segments[0][:1] == "~":
        return None
    return {"host": host, "path": path}


# --------------------------------------------------------------------------- rule 10


def _normalised(path: str) -> list[str]:
    """``path``'s segments: empty and ``.`` ones dropped, each ``..`` removing the one
    before it (none above the root)."""
    segments: list[str] = []
    for segment in path.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    return segments


def _drive(segments: list[str]) -> str | None:
    """The drive a first segment of an ASCII letter and ``:`` is, ASCII-lowercased."""
    first = segments[0] if segments else ""
    if len(first) == 2 and _is_ascii_letter(first[0]) and first[1] == ":":
        return _ascii_lower(first)
    return None


def _fallback(label: str) -> str:
    """Rule 10's fallback for a label whose authority holds a ``:`` that is no port:
    what follows its last ``@``, its last non-empty ``/``-separated segment, written
    when it holds no ``:``, else the literal ``url``."""
    segments = [s for s in label.rpartition("@")[2].split("/") if s]
    if not segments or ":" in segments[-1]:
        return _URL
    return segments[-1]


def written_origin(key: str, srcdir: str) -> str:
    """What a writer writes for the upstream origin ``key`` (rule 10, O-S3).

    :param key: The origin as the writer holds it: a project's name, or an unnamed file's
        label as its reader names it.
    :param srcdir: The writer's resolved source directory, an absolute path, ``/``-separated.
    """
    if "://" not in key:
        return key
    scheme, rest = key.split("://", 1)
    for index, char in enumerate(rest):
        if char in "?#":
            rest = rest[:index]
            break
    slash = "/" in rest
    authority, _, path = rest.partition("/")
    if _ascii_lower(scheme) == "file":
        target = _normalised("/" + path)
        base = _normalised(srcdir)
        drive, base_drive = _drive(target), _drive(base)
        if drive != base_drive:
            return target[-1] if target else "."
        if drive is not None:
            # equal drives are one shared segment, whatever their case
            target = [drive, *target[1:]]
            base = [drive, *base[1:]]
        shared = 0
        while (
            shared < len(target)
            and shared < len(base)
            and target[shared] == base[shared]
        ):
            shared += 1
        parts = [".."] * (len(base) - shared) + target[shared:]
        return "/".join(parts) if parts else "."
    authority = authority.rpartition("@")[2]
    _, colon, port = authority.partition(":")
    if colon and not all(_is_ascii_digit(char) for char in port):
        return _fallback(f"{scheme}://{rest}")
    return f"{scheme}://{authority}" + (f"/{path}" if slash else "")


# --------------------------------------------------------------------------- rules 14 to 17


def _is_full_hex(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) in (40, 64)
        and all(char in "0123456789abcdef" for char in value)
    )


def _told_boolean(value: object) -> bool | None:
    """A told ``git``, ``dirty`` or ``shallow``: a boolean, or the text ``"true"`` or
    ``"false"`` exactly (what ``-D`` gives); ``None`` for anything else."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value == "true":
        return True
    if isinstance(value, str) and value == "false":
        return False
    return None


def _is_repo_path(value: object) -> bool:
    """``.``, or ``/``-separated segments none of which is empty, ``.`` or ``..``."""
    if not isinstance(value, str):
        return False
    if value == ".":
        return True
    return all(segment not in ("", ".", "..") for segment in value.split("/"))


def _told(told: Mapping[str, Any]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """The valid told values of rule 17, and a finding for each other key."""
    valid: dict[str, Any] = {}
    findings: list[tuple[str, str]] = []
    for key, value in told.items():
        if key not in _TOLD_KEYS:
            findings.append((_JSON_ORIGIN_UNKNOWN_KEY, key))
            continue
        given: Any = None
        if key in ("git", "dirty", "shallow"):
            given = _told_boolean(value)
        elif key == "commit":
            given = value if _is_full_hex(value) else None
        elif key == "branch":
            given = (
                value if isinstance(value, str) and value not in ("", "HEAD") else None
            )
        elif key == "remote":
            given = reduce_remote(value) if isinstance(value, str) else None
        elif key == "repo_path":
            given = value if _is_repo_path(value) else None
        if given is None:
            findings.append((_JSON_ORIGIN_INVALID, key))
        else:
            valid[key] = given
    return valid, findings


def reads_the_work_tree(told: Mapping[str, Any]) -> bool:
    """Whether the writer reads the work tree at all (rule 17): only where the told table
    holds a VALID ``git`` of ``true`` (the boolean, or the text ``"true"`` exactly).
    Anything else -- nothing told, ``false``, a value that is not valid, other keys
    alone -- reads nothing: git facts are written only on request.

    :param told: The ``[needs.json_origin]`` table.
    """
    return _told_boolean(told.get("git")) is True


def _read_facts(read: Mapping[str, Any]) -> dict[str, Any]:
    """What the files of a work tree give its repository: ``commit``, ``branch``,
    ``shallow`` and ``repo_path`` where they were read, and ``remote``, the url reduced by
    rule 6 -- absent where rule 16.9 leaves the remote out, whatever the url."""
    facts = {
        key: read[key]
        for key in ("commit", "branch", "shallow", "repo_path")
        if key in read
    }
    url = read.get("origin_url")
    if (
        read.get("origin_dropped") is None
        and isinstance(url, str)
        and (remote := reduce_remote(url))
    ):
        facts["remote"] = remote
    return facts


def _git_block(facts: Mapping[str, Any]) -> dict[str, Any]:
    """The git block of ``facts``, its keys in the order of rule 5."""
    return {
        key: facts[key]
        for key in ("commit", "branch", "remote", "dirty", "shallow")
        if key in facts
    }


def _repository_key(remote: Mapping[str, str]) -> str:
    """The key of a repository that has a remote (rule 5)."""
    return f"{remote['host']}/{remote['path']}"


def own_entry(
    project: Mapping[str, Any],
    read: Mapping[str, Any] | None,
    told: Mapping[str, Any],
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """The writer's own entry (rules 14 to 17), and the findings of its told table.

    :param project: The writer's envelope ``project``.
    :param read: What the files reader found for the work tree of the source directory:
        ``commit``, and where known ``branch``, ``origin_url`` (rule 16's url, before
        16.9), ``origin_dropped`` (the cause rule 16.9 handed: ``"include"`` or
        ``"insteadOf"``), ``shallow`` and ``repo_path``; ``None`` for no work tree or no
        commit. Used only where :func:`reads_the_work_tree` says so.
    :param told: The ``[needs.json_origin]`` table.
    :return: The entry, and each finding as ``(code, key)``.
    """
    valid, findings = _told(told)
    facts: dict[str, Any] = {}
    if read is not None and reads_the_work_tree(told):
        facts = _read_facts(read)
        if read.get("origin_dropped") is not None and "remote" not in valid:
            # rule 16.9: the remote is left out; told, it is written (below)
            findings.append((_JSON_ORIGIN_REMOTE_UNSURE, "remote"))
    for key in ("commit", "branch", "remote", "dirty", "shallow", "repo_path"):
        if key in valid:
            facts[key] = valid[key]
    entry: dict[str, Any] = {"project": project}
    if "commit" not in facts:
        if any(key in valid for key in _TOLD_KEYS if key not in ("git", "commit")):
            findings.append((_JSON_ORIGIN_NO_COMMIT, "commit"))
        entry["roots"] = {_SRCDIR: {}}
        return entry, findings
    git = _git_block(facts)
    remote = git.get("remote")
    repository = _repository_key(remote) if remote else _SRCDIR
    entry["repositories"] = {repository: {"git": git}}
    root: dict[str, Any] = {"repo": repository}
    if "repo_path" in facts:
        root["repo_path"] = facts["repo_path"]
    entry["roots"] = {_SRCDIR: root}
    return entry, findings


# --------------------------------------------------------------------------- rules 27 to 31


def names_a_file(hop: Mapping[str, Any]) -> bool:
    """Whether a hop is one whose root the writer chooses (rule 28): of its own build (it
    states no ``origin``), with the root ``srcdir`` and a ``path``. Any other is written
    as held, so its file need not be looked for."""
    return "origin" not in hop and "path" in hop and bool(hop.get("root") == _SRCDIR)


def root_hops(
    entry: Mapping[str, Any] | None,
    reads: bool,
    hops: Sequence[Mapping[str, Any]],
) -> tuple[
    list[tuple[str | None, str | None]],
    Mapping[str, Any] | None,
    list[tuple[str, str]],
]:
    """The root and the path each hop of ONE written file is written with, and the
    writer's own entry finished with every root and repository they name (rules 24, 27,
    28, 30 and 31). Nothing given is changed.

    :param entry: The writer's own entry (:func:`own_entry`), or ``None`` where it names
        no project.
    :param reads: Whether the writer reads the work tree (:func:`reads_the_work_tree`).
    :param hops: The file's hops of the writer's own build, each its ``origin``, ``root``
        and ``path`` where it has one, and ``found``, what rule 29 finds for its file:
        ``"source"`` (the source directory's work tree); absent or ``None`` (no work
        tree); or, for another work tree, a mapping of ``tree`` (its identity), what
        :func:`own_entry`'s ``read`` holds of a repository -- no ``commit`` where rule 15
        gives none --, and ``path``, the file's path below its root, absent where it
        cannot be spelled. Looked at only where :func:`names_a_file`.
    :return: Each hop's root and path (``None`` for one it has not), in order; the entry
        (``None`` exactly where none is given); and each finding as ``(code, root)``.
    """
    held = [(hop.get("root"), hop.get("path")) for hop in hops]
    if entry is None or not reads:
        return held, entry, []
    source = entry["roots"][_SRCDIR].get("repo")
    # rule 31's work trees: each that gives a repository with a remote, by the name that
    # gives it, whether or not the file it was found for can be spelled
    trees: dict[str, dict[Any, dict[str, Any]]] = {}
    keys: list[str | None] = []
    for hop in hops:
        key = None
        if names_a_file(hop) and isinstance(found := hop.get("found"), Mapping):
            facts = _read_facts(found)
            if "commit" in facts and "remote" in facts:
                key = _repository_key(facts["remote"])
                trees.setdefault(key, {})[found["tree"]] = facts
        keys.append(key)
    ambiguous = set()
    for key, named in trees.items():
        commits = {facts["commit"] for facts in named.values()}
        if key == source:
            # the name stands for the source directory's own repository too, at the
            # commit its entry holds, read or told
            commits.add(entry["repositories"][source]["git"]["commit"])
        if len(commits) > 1:
            ambiguous.add(key)

    written: list[tuple[str | None, str | None]] = []
    named_keys: set[str] = set()
    local = False
    for hop, key, (root, path) in zip(hops, keys, held, strict=True):
        found = hop.get("found")
        if names_a_file(hop) and found != _SOURCE:
            if (
                key is not None
                and key not in ambiguous
                and isinstance(found, Mapping)
                and "path" in found
            ):
                named_keys.add(key)
                root, path = _GIT + key, found["path"]
            elif source is not None:
                # a reader would compose the path from the source directory's repository
                local = True
                root = _LOCAL
        written.append((root, path))

    repositories = dict(entry.get("repositories", {}))
    roots = dict(entry["roots"])
    for key in named_keys:
        # the source directory's own repository keeps the block it has
        if key != source:
            repositories[key] = {"git": _git_block(_agreed(list(trees[key].values())))}
        roots[_GIT + key] = {"repo": key, "repo_path": "."}
    if local:
        roots[_LOCAL] = {}
    finished: dict[str, Any] = {"project": entry["project"]}
    if repositories:
        finished["repositories"] = dict(sorted(repositories.items()))
    finished["roots"] = dict(sorted(roots.items()))
    return (
        written,
        finished,
        [(_JSON_ORIGIN_ROOT_AMBIGUOUS, _GIT + key) for key in sorted(ambiguous)],
    )


def _agreed(trees: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The facts of the work trees of one name, and so of one commit (rule 31): ``branch``
    and ``shallow`` only where every one has it and all are equal."""
    first = trees[0]
    return {
        key: value
        for key, value in first.items()
        if key not in ("branch", "shallow")
        or all(key in facts and facts[key] == value for facts in trees)
    }


# --------------------------------------------------------------------------- rule 13


def hold(
    origins: Mapping[str, Mapping[str, Any]],
    project_name: str | None,
    hops: Iterable[Mapping[str, Any]],
) -> tuple[Mapping[str, Any] | None, ...]:
    """The entry each hop of a record of a ``"2a3"`` file holds, or ``None`` (rule 13).

    A hop that states ``origin: o`` holds ``origins[o]``; a hop that states none holds
    ``origins[project_name]`` when the file names a project, else nothing -- never an
    entry looked up by the name a reader fills such a hop with.

    :param origins: The file's valid table (``Version._origins``).
    :param project_name: The file's ``project.name``, or ``None`` where it names none.
    :param hops: The record's hops as the file has them, before any fill.
    """
    held: list[Mapping[str, Any] | None] = []
    for hop in hops:
        if "origin" in hop:
            held.append(origins.get(hop["origin"]))
        elif project_name:
            held.append(origins.get(project_name))
        else:
            held.append(None)
    return tuple(held)


# --------------------------------------------------------------------------- rule 23


def _canonical(value: Any) -> tuple[Any, ...]:
    """A hashable form of a JSON value in which two values are equal exactly when rule 23
    says they are: an object's keys in any order, an integer never a float, a boolean
    never a number."""
    if isinstance(value, bool):
        return ("b", value)
    if isinstance(value, int):
        return ("i", value)
    if isinstance(value, float):
        return ("f", value)
    if isinstance(value, str):
        return ("s", value)
    if value is None:
        return ("n",)
    if isinstance(value, Mapping):
        return ("o", frozenset((key, _canonical(item)) for key, item in value.items()))
    if isinstance(value, (list, tuple)):
        return ("a", tuple(_canonical(item) for item in value))
    raise TypeError(f"not a JSON value: {value!r}")


def json_equal(left: Any, right: Any) -> bool:
    """Whether two JSON values are equal by rule 23."""
    return _canonical(left) == _canonical(right)


# --------------------------------------------------------------------------- rules 20 to 24


def copy_origins(
    own_key: str | None,
    own: Mapping[str, Any] | None,
    records: Iterable[tuple[str, Sequence[tuple[str, Mapping[str, Any] | None]], bool]],
    srcdir: str,
) -> tuple[dict[str, Any] | None, dict[str, list[str]]]:
    """The table a writer writes, and the key each upstream hop is written with (rules
    20 to 24).

    :param own_key: The writer's ``project.name``, or ``None`` where it names none.
    :param own: The writer's own entry (:func:`own_entry`), or ``None`` without a name.
    :param records: Per WRITTEN record: its id, its upstream hops innermost first --
        each the origin it holds (filled on read) and the entry it holds or ``None``
        (:func:`hold`) --, and whether it has a hop of the writer's own build.
    :param srcdir: The writer's resolved source directory (rule 10).
    :return: The table, its keys in code point order (``None`` when it would be empty),
        and per record that has upstream hops, their written origins, innermost first.
    """
    if (own_key is None) != (own is None):
        raise ValueError("an own entry is given exactly when the writer names itself")
    # records in the order written: by id, code point order
    written = sorted(records, key=lambda record: record[0])
    # each key used, with the canonical form of what holds it (None for NOTHING)
    used: dict[str, tuple[Any, Mapping[str, Any] | None]] = {}
    if own_key is not None and own is not None:
        used[own_key] = (_canonical(own), own)
    pairs = [
        (
            record_id,
            [(written_origin(key, srcdir), entry) for key, entry in hops],
            has_own,
        )
        for record_id, hops, has_own in written
    ]
    keyed: dict[tuple[str, Any], str] = {}
    for with_entry in (True, False):
        for _, hops, _ in pairs:
            for key, entry in hops:
                if (entry is not None) != with_entry:
                    continue
                canonical = None if entry is None else _canonical(entry)
                if (key, canonical) in keyed:
                    continue
                candidate, suffix = key, 1
                while candidate in used and used[candidate][0] != canonical:
                    suffix += 1
                    candidate = f"{key}~{suffix}"
                used.setdefault(candidate, (canonical, entry))
                keyed[(key, canonical)] = candidate
    hop_keys = {
        record_id: [
            keyed[(key, None if entry is None else _canonical(entry))]
            for key, entry in hops
        ]
        for record_id, hops, _ in pairs
        if hops
    }
    named = {key for keys in hop_keys.values() for key in keys}
    own_named = own_key is not None and any(has_own for _, _, has_own in pairs)
    table: dict[str, Any] = {}
    for key in sorted(used):
        canonical, entry = used[key]
        if entry is None:
            continue
        if key in named or (key == own_key and own_named):
            table[key] = entry
    return (table or None), hop_keys
