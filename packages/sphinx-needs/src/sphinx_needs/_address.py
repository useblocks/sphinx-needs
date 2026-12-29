"""The address of a source: what is written of it, and what is said of it.

A ``needimport`` and an external source can read their file from a URL, and a URL can hold
what no one but its server should read: a user and a password (its *userinfo*), or a
signed link's token in its query. What is fetched is the address as given; what a build
publishes and says of it is made here:

- :func:`reduced_address`, for a file a build publishes (a draft ``needs.json``, a page):
  without userinfo, query and fragment;
- :func:`masked_address` (and :func:`mask_addresses`, over a text), for a message: the
  userinfo hidden, the query and the fragment kept, so that two addresses that differ in
  their query can be told apart in a log;
- :func:`failure_reason`, for both: why a file could not be fetched, with nothing of the
  address in it.

A text without ``://`` is no address here: a path, or a project's name.
"""

from __future__ import annotations

import re
from contextlib import suppress
from http import HTTPStatus
from typing import Final

import requests

_MASK: Final = r"\1****:****@"

# The userinfo of an address, after its ``://``. The authority runs to the first ``/``,
# ``?``, ``#`` or ``\``. With an ``@`` in it, the userinfo ends at the last one of the
# authority; with none, but a ``:`` in the authority and an ``@`` later, a password may
# hold one of those characters, so everything up to the last ``@`` is hidden.
_USERINFO: Final = re.compile(r"(://)(?:[^/?#\\]*@|[^/?#\\@]*:.*@)", re.DOTALL)
#: ... in a text, where an address ends at the next white space.
_USERINFO_IN_TEXT: Final = re.compile(r"(://)(?:[^\s/?#\\]*@|[^\s/?#\\@]*:\S*@)")


def reduced_address(address: str, /) -> str:
    """What a published file holds of ``address``: ``address`` itself where it holds no
    ``://`` or is a ``file:`` one; else its scheme, host, port and path, without userinfo,
    query and fragment.

    Where what is left of the authority still holds a ``:`` that is not a port's (a
    password that was not percent-encoded, or an IPv6 address), the host cannot be told
    from a secret: the last segment of the path alone, or ``url``.

    The rule is O-S3 of ub-needs-exchange's ``design/v2a3-draft.md``, and this is a copy of
    that package's private ``written_origin`` for an address that is not a ``file:`` one: a
    released ub-needs-exchange does not have it yet. A test holds the two equal.
    """
    scheme, separator, rest = address.partition("://")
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


def masked_address(address: str, /) -> str:
    """What a message holds of ``address``, the whole of which is one address or a path:
    its userinfo hidden (:func:`mask_addresses` says which text that is), whatever it
    holds, a white space too."""
    return _USERINFO.sub(_MASK, address)


def mask_addresses(text: str, /) -> str:
    """``text`` with the userinfo of each address in it hidden (``****:****@``).

    An address runs from its ``://`` to the next white space, its authority to the first
    ``/``, ``?``, ``#`` or ``\\``:

    - an ``@`` in the authority: the userinfo ends at the authority's last ``@``;
    - none there, but a ``:`` in the authority and an ``@`` later: everything up to the
      last ``@`` is hidden, since a password may hold a character that ends an authority.
      This hides too much of an address with a port and an ``@`` in its path;
    - no ``:`` in the authority either: there is no userinfo, and an ``@`` in the path or
      the query is left.
    """
    return _USERINFO_IN_TEXT.sub(_MASK, text)


def failure_reason(error: Exception, /) -> str:
    """Why fetching an address failed, made of facts: the HTTP status and its phrase
    (``404 Not Found``), or the name of the error's class, with that of its innermost
    cause where it has one (``ConnectionError (ConnectionRefusedError)``).

    Never the error's own text: it repeats the address, and may name a piece of its
    password that is no address any more (``Failed to parse: 'user:se' is not a valid
    host or port``).
    """
    response = error.response if isinstance(error, requests.HTTPError) else None
    if response is not None:
        phrase = response.reason
        # the phrase of a ``file:`` address is the system's error, its path included
        if not isinstance(phrase, str) or re.search(r"[/\\?#@]", phrase):
            phrase = ""
        with suppress(ValueError):
            phrase = phrase or HTTPStatus(response.status_code).phrase
        return f"{response.status_code} {phrase}".rstrip()
    chain: list[BaseException] = [error]
    while (cause := _cause(chain[-1])) is not None and cause not in chain:
        chain.append(cause)
    name = type(error).__name__
    return name if len(chain) == 1 else f"{name} ({type(chain[-1]).__name__})"


def _cause(error: BaseException) -> BaseException | None:
    if error.__cause__ is not None or error.__suppress_context__:
        return error.__cause__
    return error.__context__
