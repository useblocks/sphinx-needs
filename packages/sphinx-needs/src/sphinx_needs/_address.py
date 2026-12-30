"""The address of a source: what is written of it, and what is said of it.

A ``needimport`` and an external source can read their file from a URL, and a URL can hold
what no one but its server should read: a user and a password (its *userinfo*), or a
signed link's token in its query. What is fetched is the address as given; what a build
publishes and says of it is made here:

- :func:`reduced_address`, for a draft ``needs.json``: without userinfo, query and
  fragment;
- :func:`page_address`, for the page of an import that failed: the same, or ``url`` where
  an ``@`` after the host leaves open what the userinfo is, or one stands in front of the
  scheme;
- :func:`masked_address` (and :func:`mask_addresses`, over a text), for a message: the
  userinfo hidden, the query and the fragment kept, so that two addresses that differ in
  their query can be told apart in a log;
- :func:`failure_reason`, for a page and a message: why a fetch failed, with nothing of
  the address in it.

A text without ``://`` is no address here: a path, or a project's name. A value that is no
text (a ``Path`` in ``conf.py``, a number an extension gave) is read by its ``str()``.
"""

from __future__ import annotations

import re
from contextlib import suppress
from http import HTTPStatus
from typing import Final, TypeVar

import requests

_T = TypeVar("_T")

_MASK: Final = r"\1****:****@"

# What is hidden of an address, after its ``://``; the first of three that fits:
# 1. a ``:`` and an ``@`` anywhere after it: everything up to the last ``@``, since a user
#    or a password may hold any character. Not for a ``file:`` address (``C:/repo@1``);
# 2. an ``@`` in the authority, the text up to the first ``/``, ``?``, ``#`` or ``\``:
#    everything up to the authority's last ``@`` (a token alone);
# 3. a ``file:`` address with a ``:`` in the authority and an ``@`` later: as 1.
# The order matters: 2 first would end the userinfo of ``u:@p:/@host`` at its first ``@``.
# The cost of 1: a ``:`` that is no login's hides what stands before a later ``@`` too, and so
# are the host and the path of a URL that has a login and an ``@`` after its host.
_USERINFO: Final = re.compile(
    r"(://)(?:(?i:(?<!file://))[^:]*:.*@|[^/?#\\]*@|[^/?#\\@]*:.*@)", re.DOTALL
)
#: ... in a text, where an address ends at the next white space. One with the
#: mask after its ``://`` is masked already, and left: the ``:`` of the mask itself would be
#: read as a login's, and hide the host of ``https://****:****@host/pkg@1``. The cost: what
#: follows the mask is taken for the host, so ``http://****:****@u:p@host`` in a text shows
#: ``u:p``.
_USERINFO_IN_TEXT: Final = re.compile(
    r"(://)(?!\*{4}:\*{4}@)"
    r"(?:(?i:(?<!file://))[^\s:]*:\S*@|[^\s/?#\\]*@|[^\s/?#\\@]*:\S*@)"
)
#: An ``@`` after the end of an authority, matched from the authority's start.
_AT_AFTER_AUTHORITY: Final = re.compile(r"[^/?#\\]*[/?#\\].*@", re.DOTALL)


def reduced_address(address: _T, /) -> _T | str:
    """What a published file holds of ``address``: ``address`` itself where it holds no
    ``://`` or is a ``file:`` one (a value that is no text as it is, so a number is written
    as a number); else its scheme, host, port and path, without userinfo, query and
    fragment.

    Where what is left of the authority still holds a ``:`` that is not a port's (a
    password that was not percent-encoded, or an IPv6 address), the host cannot be told
    from a secret: the last segment of the path alone, or ``url``. A login in front of the
    scheme (``user:password@http://host``) is left: no file is fetched from such an address,
    but a hop that an extension made, or one of a file that was read, can hold it.

    The rule is O-S3 of ub-needs-exchange's ``design/v2a3-draft.md``, and this is a copy of
    that package's private ``written_origin`` for an address that is not a ``file:`` one: a
    released ub-needs-exchange does not have it yet. A test holds the two equal.
    """
    scheme, separator, rest = str(address).partition("://")
    if not separator or scheme.lower() == "file":
        return address
    rest = re.split("[?#]", rest, maxsplit=1)[0]
    authority, slash, path = rest.partition("/")
    authority = authority.rpartition("@")[2]
    _, colon, port = authority.partition(":")
    if colon and re.fullmatch("[0-9]*", port) is None:
        segments = [s for s in rest.rpartition("@")[2].split("/") if s]
        return segments[-1] if segments and ":" not in segments[-1] else "url"
    return f"{scheme}://{authority}{slash}{path}"


def page_address(address: object, /) -> str:
    """What the page of an import that failed names ``address``: ``url`` where an ``@``
    stands in front of its ``://``, since the text before that ``@`` may be a login
    (``user:password@http://host``) and not a path (``a@b/http://host``); ``url`` too where
    one stands anywhere after the authority of an address that is not a ``file:`` one, since
    the text before it may be a password (``http://user:12/pw@host``) and not a path
    (``https://host/pkg@1.2.3``); else as :func:`reduced_address` gives it.

    A file does not need this: a hop is made only after a fetch that succeeded, so what was
    read as the host is the host."""
    scheme, separator, rest = str(address).partition("://")
    if separator and (
        "@" in scheme or (scheme.lower() != "file" and _AT_AFTER_AUTHORITY.match(rest))
    ):
        return "url"
    return str(reduced_address(address))


def masked_address(address: object, /) -> str:
    """What a message holds of ``address``, the whole of which is one address or a path.

    First, a login written in front of the scheme (``user:password@http://host``): where an
    ``@`` stands before the first ``://``, everything up to the last such ``@`` is hidden.
    Then, of the rest, the text :func:`mask_addresses` says is hidden, whatever it holds, a
    white space or the mask itself too.

    The cost of the first: a path that holds an ``@`` and a ``://`` after it
    (``a@b/http://h/n.json``) is hidden up to that ``@``.
    """
    text = str(address)
    head, separator, rest = text.partition("://")
    if separator and "@" in head:
        text = f"****:****@{head.rpartition('@')[2]}://{rest}"
    return _USERINFO.sub(_MASK, text)


def mask_addresses(text: str, /) -> str:
    """``text`` with the userinfo of each address in it hidden (``****:****@``).

    An address runs from its ``://`` to the next white space. One with the mask after its
    ``://`` is masked already and left as it is, so a login that follows the mask is shown
    (``http://****:****@u:p@host``). A login in front of an address' scheme is not looked
    for here, but by :func:`~sphinx_needs.utils.clean_log`. Else, in this order:

    1. a ``:`` anywhere after the ``://`` and an ``@`` anywhere after that ``:``:
       everything up to the last ``@`` is hidden, since a user and a password may hold any
       character;
    2. else an ``@`` in the authority (the text up to the first ``/``, ``?``, ``#`` or
       ``\\``): hidden up to the authority's last ``@``, a token alone;
    3. else nothing is hidden: the ``@`` of a path or a query is left.

    The cost: an address with a ``:`` after its ``://`` (a port, a time in its query, an
    IPv6 host) and an ``@`` later is hidden up to its last ``@``, and so are the host and
    the path of a URL that has a login and an ``@`` after its host.

    Of a ``file:`` address (``file:///C:/repo@1``) the authority alone is asked for the
    ``@``, or for the ``:`` where the ``@`` comes later.
    """
    return _USERINFO_IN_TEXT.sub(_MASK, text)


def failure_reason(error: Exception, /) -> str:
    """Why fetching an address failed, made of facts: the HTTP status and its standard
    phrase (``404 Not Found``; the status alone where it has none), or the name of the
    error's class, with that of its innermost cause where it has one (``ConnectionError
    (ConnectionRefusedError)``).

    Never the error's own text: it repeats the address, and may name a piece of its
    password that is no address any more (``Failed to parse: 'user:se' is not a valid
    host or port``). Nor the server's phrase, which may repeat a token or a user.
    """
    response = error.response if isinstance(error, requests.HTTPError) else None
    if response is not None:
        code = response.status_code
        with suppress(ValueError):
            return f"{code} {HTTPStatus(code).phrase}"
        return str(code)
    chain: list[BaseException] = [error]
    while (cause := _cause(chain[-1])) is not None and cause not in chain:
        chain.append(cause)
    name = type(error).__name__
    return name if len(chain) == 1 else f"{name} ({type(chain[-1]).__name__})"


def _cause(error: BaseException) -> BaseException | None:
    if error.__cause__ is not None or error.__suppress_context__:
        return error.__cause__
    return error.__context__
