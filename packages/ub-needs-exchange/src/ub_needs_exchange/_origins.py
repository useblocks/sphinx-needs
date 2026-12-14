"""The origins table of the draft ``"2a3"``: its pure rules (**private, unreleased**).

``design/v2a3-draft.md`` is the contract; each function names the rule it implements,
and ``tests/fixtures/needs_json_2a3_draft_conformance.toml`` (its layers ``git-config``,
``entry`` and ``copy``) pins them. Standard library only, and pure: nothing here reads a
file, runs a process or looks at the environment.

PRIVATE until the draft is released: nothing is exported from the package, nothing in
the package imports this module (``reader.py`` serves ``Version._origins`` without it),
and no released route of any consumer reaches it. A later release may rename or remove
any name here.

- :func:`config_remote_url` -- rule 16, the ``origin`` remote's url in a git ``config``;
- :func:`reduce_remote` -- rule 6, a remote URL reduced to ``{"host", "path"}``;
- :func:`written_origin` -- rule 10, what a writer writes for an upstream origin;
- :func:`own_entry` -- rules 14 to 17, the writer's own entry, told wins key by key;
- :func:`hold` -- rule 13, the entry each hop of a record holds;
- :func:`json_equal` -- rule 23, equality of JSON values;
- :func:`copy_origins` -- rules 20 to 24, the written table and each hop's key.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

__all__: list[str] = []

# the configuration codes of rule 17, compared by every tool as these strings
_JSON_ORIGIN_INVALID = "json_origin_invalid"
_JSON_ORIGIN_UNKNOWN_KEY = "json_origin_unknown_key"
_JSON_ORIGIN_NO_COMMIT = "json_origin_no_commit"

#: The keys ``[needs.json_origin]`` may set (rule 17), in the order a told table is read.
_TOLD_KEYS = ("git", "commit", "branch", "remote", "repo_path", "dirty", "shallow")

#: The root of the one root this draft has (rule 7), and the key of a repository found
#: for it that has no remote (rule 5).
_SRCDIR = "srcdir"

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

    def urls(self) -> list[bytes]:
        """The values of the ``url`` keys of the ``origin`` sections, in file order."""
        found: list[bytes] = []
        in_origin = False
        seen_header = False
        while self.at < self.end:
            byte = self.peek()
            if byte == _LF or byte in _WHITESPACE:
                self.at += 1
            elif byte in (_SEMICOLON, _HASH):
                while self.at < self.end and self.data[self.at] != _LF:
                    self.at += 1
            elif byte == _OPEN:
                in_origin = self.header()
                seen_header = True
            elif _letter(byte):
                name, value = self.key()
                # 16.5: a key before the first header is skipped; 16.7: so is a key
                # with no value
                if seen_header and value is not None and in_origin and name == b"url":
                    found.append(value)
            else:
                raise _NoRemote
        return found

    def header(self) -> bool:
        """Rule 16.2; whether the section is ``origin``."""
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
            return _bytes_lower(bytes(name)) == b"remote.origin"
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
        return _bytes_lower(bytes(name)) == b"remote" and bytes(subsection) == b"origin"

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


def config_remote_url(data: bytes) -> str | None:
    """The url of the remote ``origin`` in a git ``config`` file's bytes, or ``None``
    (rule 16; what ``git remote get-url origin`` prints on git 2.46 and later, before
    ``insteadOf``, but where rule 18 says).

    :param data: The file's bytes, as read.
    """
    try:
        urls = _ConfigReader(bytes(data)).urls()
    except _NoRemote:
        return None
    # 16.6: an empty value resets the list; the url is the first after the last empty
    last_empty = max((index for index, url in enumerate(urls) if not url), default=-1)
    after = urls[last_empty + 1 :]
    if not after:
        return None
    try:
        return after[0].decode("utf-8")
    except UnicodeDecodeError:
        return None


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


def own_entry(
    project: Mapping[str, Any],
    read: Mapping[str, Any] | None,
    told: Mapping[str, Any],
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """The writer's own entry (rules 14 to 17), and the findings of its told table.

    :param project: The writer's envelope ``project``.
    :param read: What the files reader found for the work tree of the source directory:
        ``commit``, and where known ``branch``, ``origin_url`` (rule 16's url),
        ``shallow`` and ``repo_path``; ``None`` for no work tree or no commit.
    :param told: The ``[needs.json_origin]`` table.
    :return: The entry, and each finding as ``(code, key)``.
    """
    valid, findings = _told(told)
    facts: dict[str, Any] = {}
    if read is not None and valid.get("git", True):
        for key in ("commit", "branch", "shallow", "repo_path"):
            if key in read:
                facts[key] = read[key]
        if isinstance(url := read.get("origin_url"), str) and (
            remote := reduce_remote(url)
        ):
            facts["remote"] = remote
    for key in ("commit", "branch", "remote", "dirty", "shallow", "repo_path"):
        if key in valid:
            facts[key] = valid[key]
    entry: dict[str, Any] = {"project": project}
    if "commit" not in facts:
        if any(key in valid for key in _TOLD_KEYS if key not in ("git", "commit")):
            findings.append((_JSON_ORIGIN_NO_COMMIT, "commit"))
        entry["roots"] = {_SRCDIR: {}}
        return entry, findings
    git = {
        key: facts[key]
        for key in ("commit", "branch", "remote", "dirty", "shallow")
        if key in facts
    }
    remote = git.get("remote")
    repository = f"{remote['host']}/{remote['path']}" if remote else _SRCDIR
    entry["repositories"] = {repository: {"git": git}}
    root: dict[str, Any] = {"repo": repository}
    if "repo_path" in facts:
        root["repo_path"] = facts["repo_path"]
    entry["roots"] = {_SRCDIR: root}
    return entry, findings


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
