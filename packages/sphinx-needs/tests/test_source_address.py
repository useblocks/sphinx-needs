"""The address of a source: what a build publishes of it, and what it says of it.

A ``needimport`` and an external source can read their file from a URL, and a URL can hold
a user and a password (its userinfo) or a signed link's token (its query). Three rules,
each pinned through a build:

- **a published file holds the reduced address** -- no user, password, query or fragment:
  a draft needs.json, whoever made the need, and the page a refused ``needimport`` draws,
  which names it ``url`` where an "@" after the host leaves open what a password is;
- **a message holds the masked address** -- the user and the password hidden, the query and
  the fragment kept, so that ``?ref=dev`` and ``?ref=main`` can be told apart in a log;
- **the reason a file could not be fetched is made of facts**, never of the error's own
  text, which can hold a piece of the address that no mask finds, nor of the server's.

A value of the configuration that is no text (a ``Path``, say) is no reason to end a build.

The files are served by a server on 127.0.0.1, which also says what was fetched: the
address as given.
"""

from __future__ import annotations

import base64
import html
import json
import random
import re
import socket
import subprocess
import sys
import threading
import tomllib
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import requests

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.external_needs import NeedsExternalException
from sphinx_needs.utils import _ADDRESS, clean_log
from sphinx_needs_testkit import build_warnings
from tests.unreleased_draft import unreleased_draft

CORPUS = (
    Path(__file__).parents[2]
    / "ub-needs-exchange/tests/fixtures/needs_json_2a3_draft_conformance.toml"
)

#: The four parts of each address no published file may hold, by who gives it.
IMPORT = ("iuser", "is3cret", "ITOKEN", "ifrag")
EXTERNAL = ("euser", "es3cret", "ETOKEN", "efrag")
#: ... the ones an upstream file, as 9.4.0 wrote it, holds of its own import.
UPSTREAM = ("uuser", "us3cret", "UTOKEN", "ufrag")
#: ... and the ones an extension's need holds.
EXTENSION = ("xuser", "xs3cret", "XTOKEN", "xfrag")

UPSTREAM_URL = "https://uuser:us3cret@up.example/deep@1/needs.json?sig=UTOKEN#ufrag"
UPSTREAM_REDUCED = "https://up.example/deep@1/needs.json"
#: The link to a need's page: written as held, whatever it holds.
UPSTREAM_PAGE = "https://puser:ppass@up.example/docs/index.html?v=1#DEEP"
EXTENSION_URL = "https://xuser:xs3cret@ext.example/needs.json?sig=XTOKEN#xfrag"
EXTENSION_REDUCED = "https://ext.example/needs.json"
EXTENSION_ORIGIN = "https://xuser:xs3cret@ext.example/origin.json?sig=XTOKEN#xfrag"
EXTENSION_ORIGIN_REDUCED = "https://ext.example/origin.json"


def _v1(need_id: str, *, project: str = "V1", content: str = "") -> str:
    record = {"id": need_id, "type": "req", "title": need_id, "content": content}
    return json.dumps(
        {
            "project": project,
            "current_version": "1.0",
            "versions": {"1.0": {"needs": {need_id: record}}},
        }
    )


def _draft(need_id: str, *, project: str | None) -> str:
    """A "2a2" file as 9.4.0 wrote it: its own URL import's address is held whole."""
    return json.dumps(
        {
            "format_version": "2a2",
            **({} if project is None else {"project": {"name": project}}),
            "creator": {"program": "sphinx_needs", "version": "9.4.0"},
            "needs": [
                {
                    "id": need_id,
                    "type": "req",
                    "fields": {"title": need_id},
                    "links": {},
                    "content": {"text": "", "doctype": ".rst"},
                    "source": [
                        {"kind": "external", "physical": {"url": UPSTREAM_PAGE}},
                        {"kind": "code", "physical": {"url": UPSTREAM_URL}},
                        {"kind": "file", "physical": {"url": UPSTREAM_URL}},
                        {"kind": "page", "document": "index"},
                    ],
                }
            ],
        }
    )


SERVED = {
    "/v1.json": _v1("ONE"),
    "/named.json": _draft("TWO", project="up"),
    "/unnamed.json": _draft("THREE", project=None),
    "/text.json": "not json",
    "/finding.json": json.dumps(
        {
            "current_version": "1.0",
            "versions": {
                "1.0": {
                    "needs": {"ONE": {"id": "ONE", "type": "req", "title": "x"}, "B": 1}
                }
            },
        }
    ),
}


#: The server's own words for an error, beside its 404 "File not found": a token and a user.
REFUSALS = {
    "/denied.json": (403, "Token ITOKEN for iuser expired"),
    "/odd.json": (599, "iuser"),
}


class Served:
    """The server: its address, and every request it was sent."""

    def __init__(self, port: int) -> None:
        self.host = f"127.0.0.1:{port}"
        self.requests: list[tuple[str, str | None]] = []

    def url(self, name: str, parts: tuple[str, str, str, str] = IMPORT) -> str:
        user, password, token, fragment = parts
        return f"http://{user}:{password}@{self.host}/{name}?sig={token}#{fragment}"

    def masked(self, name: str, parts: tuple[str, str, str, str] = IMPORT) -> str:
        return f"http://****:****@{self.host}/{name}?sig={parts[2]}#{parts[3]}"

    def reduced(self, name: str) -> str:
        return f"http://{self.host}/{name}"


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Served]:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")
    # requests reads a netrc, and only where there is one does it parse the address itself
    netrc = tmp_path / "netrc"
    netrc.write_text("", encoding="utf-8")
    monkeypatch.setenv("NETRC", str(netrc))
    seen: list[tuple[str, str | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append((self.path, self.headers.get("Authorization")))
            name = self.path.partition("?")[0]
            if name in REFUSALS:
                self.send_error(*REFUSALS[name])
                return
            text = SERVED.get(name)
            if text is None:
                self.send_error(404, "File not found")
                return
            body = text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    result = Served(server.server_address[1])
    result.requests = seen
    try:
        yield result
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


#: An extension that makes one need: ``xneed``, whose own hop holds a whole address and
#: whose origin is one; ``xhop``, the same with the origin and the URL of its argument (a
#: JSON list); ``xrestricted``, an imported need with a needimport in its content. And
#: ``Url``, a URL that is no text.
EXTENSION_CODE = f"""
import json

from sphinx.util.docutils import SphinxDirective

from sphinx_needs._need_source import NeedSourceHop, NeedSourcePhysical
from sphinx_needs.api import add_need, ingest_need_record
from sphinx_needs.need_item import NeedItemSource


class Url:
    def __init__(self, text):
        self.text = text

    def __str__(self):
        return self.text


class XNeed(SphinxDirective):
    given = ({EXTENSION_ORIGIN!r}, {EXTENSION_URL!r})

    def run(self):
        origin, url = self.given
        source = NeedItemSource(
            (
                NeedSourceHop(
                    kind="file", origin=origin, physical=NeedSourcePhysical(url=url)
                ),
                NeedSourceHop(kind="page", document=self.env.docname),
            ),
            lineno=self.lineno,
        )
        record = {{"id": "EXT_1", "type": "req", "title": "made by an extension"}}
        return ingest_need_record(self.env.app, self.state, record, need_source=source)[0]


class XHop(XNeed):
    required_arguments = 1
    final_argument_whitespace = True

    def run(self):
        self.given = json.loads(self.arguments[0])
        return super().run()


class XRestricted(SphinxDirective):
    has_content = True

    def run(self):
        return add_need(
            self.env.app, self.state, self.env.docname, self.lineno, "req",
            "Restricted", id="RES", content="\\n".join(self.content), is_import=True,
        )


def setup(app):
    app.add_directive("xneed", XNeed)
    app.add_directive("xhop", XHop)
    app.add_directive("xrestricted", XRestricted)
    return {{"parallel_read_safe": True}}
"""


class Code(str):
    """A value of ``conf.py`` given as the expression that makes it."""

    __slots__ = ()

    def __repr__(self) -> str:
        return str(self)


def _build(
    make_app: Any, srcdir: Path, page: str, *, builder: str = "html", **conf: Any
) -> Any:
    """The project of one page, built; ``conf`` its further configuration."""
    srcdir.mkdir(parents=True, exist_ok=True)
    values = {
        "project": "P",
        "version": "1.0",
        "extensions": ["sphinx_needs", "address_ext"],
        "html_copy_source": False,
        "smartquotes": False,
        **conf,
    }
    (srcdir / "address_ext.py").write_text(EXTENSION_CODE, encoding="utf-8")
    (srcdir / "conf.py").write_text(
        "import os, sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, os.path.dirname(__file__))\nfrom address_ext import Url\n"
        + "".join(f"{key} = {value!r}\n" for key, value in values.items()),
        encoding="utf-8",
    )
    (srcdir / "index.rst").write_text(f"Page\n====\n\n{page}\n", encoding="utf-8")
    app = make_app(builder, srcdir=srcdir, freshenv=True)
    try:
        app.build()
    finally:
        app.cleanup()
    return app


def _said(app: Any, capsys: pytest.CaptureFixture[str]) -> str:
    """Everything the build said: its status and warning streams, stdout and stderr."""
    captured = capsys.readouterr()
    text = app._status.getvalue() + app._warning.getvalue()
    assert "build succeeded" in text
    return re.sub(r"\x1b\[[0-9;]*m", "", text + captured.out + captured.err)


def _published(app: Any, parts: tuple[str, ...]) -> list[str]:
    """Each file of the output directory holding one of ``parts``, as ``file: part``."""
    outdir = Path(app.outdir)
    files = [path for path in outdir.rglob("*") if path.is_file()]
    assert files
    return sorted(
        f"{path.relative_to(outdir).as_posix()}: {part}"
        for path in files
        for part in parts
        if part.lower().encode() in path.read_bytes().lower()
    )


def _page_warnings(app: Any) -> list[str]:
    """The text of each warning node drawn in the page."""
    page = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    texts = re.findall(
        r'<div class="admonition warning">.*?</p>\s*<p>(.*?)</p>', page, re.S
    )
    return [html.unescape(text) for text in texts]


def _page_warning(app: Any) -> str:
    """The text of the one warning node drawn in the page."""
    (text,) = _page_warnings(app)
    return text


# ------------------------------------------------------------------------------------
# a draft file


def _switch(draft: str) -> Any:
    return unreleased_draft() if draft == "2a3" else nullcontext()


def _sources(app: Any) -> dict[str, list[tuple[str, str | None, str | None]]]:
    """Each written need's hops: their kind, origin and URL."""
    document = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return {
        record["id"]: [
            (hop["kind"], hop.get("origin"), hop.get("physical", {}).get("url"))
            for hop in record["source"]
        ]
        for record in document["needs"]
    }


def _imports(served: Served) -> str:
    return "".join(
        f".. needimport:: {served.url(f'{name}.json')}\n   :id_prefix: I_\n\n"
        for name in ("v1", "named", "unnamed")
    )


def _externals(served: Served) -> list[dict[str, Any]]:
    return [
        {
            "base_url": "http://site.example/docs",
            "json_url": served.url(f"{name}.json", EXTERNAL),
            "id_prefix": "E_",
        }
        for name in ("v1", "named", "unnamed")
    ]


@pytest.mark.parametrize("draft", ["2a2", "2a3"])
def test_a_draft_file_holds_the_reduced_address(
    make_app: Any, tmp_path: Path, served: Served, draft: str
) -> None:
    """Every hop but an ``external`` one is written with the reduced address, whatever its
    kind: the hop of this build's own import, a hop copied from a file, and a hop an extension
    made, which a need holds whole (as a need pickled by an older run does: the writer
    reduces it, so no ``ENV_DATA_VERSION`` is needed). An ``external`` hop's URL is the
    link to the need's page, its fragment the anchor: written as held, a login and a query
    in it too. An unnamed
    upstream file's label is reduced as the hops' ``origin``, and so is the one an
    extension states."""
    with _switch(draft):
        app = _build(
            make_app,
            tmp_path / "src",
            _imports(served) + ".. xneed::\n",
            builder="needs",
            needs_json_format_version=draft,
            needs_external_needs=_externals(served),
        )
    assert _published(app, (*IMPORT, *EXTERNAL, *UPSTREAM, *EXTENSION)) == []

    unnamed = served.reduced("unnamed.json")
    page = "http://site.example/docs/index.html"

    def copied(origin: str) -> list[tuple[str, str | None, str | None]]:
        return [
            ("external", origin, UPSTREAM_PAGE),
            ("code", origin, UPSTREAM_REDUCED),
            ("file", origin, UPSTREAM_REDUCED),
            ("page", origin, None),
        ]

    # an external need is no need of this project, so the needs builder leaves it out
    assert _sources(app) == {
        "I_ONE": [("file", None, served.reduced("v1.json")), ("page", None, None)],
        "I_TWO": [
            *copied("up"),
            ("file", None, served.reduced("named.json")),
            ("page", None, None),
        ],
        "I_THREE": [
            *copied(unnamed),
            ("file", None, unnamed),
            ("page", None, None),
        ],
        "EXT_1": [
            ("file", EXTENSION_ORIGIN_REDUCED, EXTENSION_REDUCED),
            ("page", None, None),
        ],
    }

    # ... unless the project asks for every need, which its filter does
    with _switch(draft):
        app = _build(
            make_app,
            tmp_path / "all",
            "",
            builder="needs",
            needs_json_format_version=draft,
            needs_external_needs=_externals(served),
            needs_builder_filter="",
        )
    assert _published(app, (*EXTERNAL, *UPSTREAM)) == []
    assert _sources(app) == {
        "E_ONE": [("external", None, "http://site.example/docs/__error__.html#ONE")],
        "E_TWO": [*copied("up"), ("external", None, f"{page}#TWO")],
        "E_THREE": [*copied(unnamed), ("external", None, f"{page}#THREE")],
    }


@pytest.mark.parametrize("draft", ["2a2", "2a3"])
def test_a_file_url_is_written_as_given(
    make_app: Any, tmp_path: Path, draft: str
) -> None:
    """A ``file:`` address is no address to reduce: not in the need, not in the file."""
    path = tmp_path / "v1.json"
    path.write_text(_v1("ONE"), encoding="utf-8")
    url = path.as_uri() + "?x=1#f"
    with _switch(draft):
        app = _build(
            make_app,
            tmp_path / "src",
            f".. needimport:: {url}\n",
            builder="needs",
            needs_json_format_version=draft,
        )
    assert _sources(app) == {"ONE": [("file", None, url), ("page", None, None)]}
    hop = SphinxNeedsData(app.env).get_needs_view()["ONE"].source.hops[0]
    assert hop.physical.url == url


def test_the_need_holds_the_reduced_address(
    make_app: Any, tmp_path: Path, served: Served
) -> None:
    """The hop a ``needimport`` makes holds the reduced address from the start. What is
    fetched is the address as given, and the label a need holds of an unnamed file is
    the address as given too: the next draft's table is keyed by it."""
    app = _build(make_app, tmp_path / "src", _imports(served), builder="needs")
    needs = SphinxNeedsData(app.env).get_needs_view()
    assert {key: need.source.hops[0].physical.url for key, need in needs.items()} == {
        "I_ONE": served.reduced("v1.json"),
        "I_TWO": served.reduced("named.json"),
        "I_THREE": served.reduced("unnamed.json"),
    }
    login = "Basic " + base64.b64encode(b"iuser:is3cret").decode()
    assert served.requests == [
        (f"/{name}.json?sig=ITOKEN", login) for name in ("v1", "named", "unnamed")
    ]
    assert {hop.origin for hop in needs["I_THREE"].source.upstream} == {
        served.url("unnamed.json")
    }


def test_the_label_of_an_unnamed_external_file_is_the_address_as_given(
    make_app: Any, tmp_path: Path, served: Served
) -> None:
    """As a ``needimport``'s: the next draft's table is keyed by it."""
    app = _build(
        make_app,
        tmp_path / "src",
        "",
        builder="needs",
        needs_external_needs=_externals(served),
    )
    needs = SphinxNeedsData(app.env).get_needs_view()
    assert {hop.origin for hop in needs["E_THREE"].source.upstream} == {
        served.url("unnamed.json", EXTERNAL)
    }


@pytest.mark.parametrize(
    ("origin", "url"), [(5, "https://h.example/x"), ("p", 6), (5, 6)]
)
def test_a_hop_that_holds_a_number_is_written_with_it(
    make_app: Any, tmp_path: Path, origin: Any, url: Any
) -> None:
    """An extension can give a hop anything: what is no address is written as held, a
    number as a number."""
    app = _build(
        make_app,
        tmp_path / "src",
        f".. xhop:: {json.dumps([origin, url])}\n",
        builder="needs",
        needs_json_format_version="2a2",
    )
    assert _sources(app) == {"EXT_1": [("file", origin, url), ("page", None, None)]}


# ------------------------------------------------------------------------------------
# a needimport's messages, and the page


NOT_JSON = "not valid JSON: Expecting value: line 1 column 1 (char 0)"
COULD_NOT = "Could not load needs import file "

#: family: (the file, its options, the message after the masked address, the reason the
#: page gives after the reduced one).
REFUSED = {
    "fetch": ("missing.json", "", ": getting it failed: 404 Not Found"),
    # what the server says of an error is not said: it may repeat the token
    "status": ("denied.json", "", ": getting it failed: 403 Forbidden"),
    "unknown-status": ("odd.json", "", ": getting it failed: 599"),
    "no-needs-json": ("text.json", "", f": {NOT_JSON}"),
    "version": (
        "v1.json",
        "   :version: 7\n",
        ": Version '7' not found in the file: ['1.0']",
    ),
}


def _assert_refused(
    app: Any, capsys: Any, served: Served, name: str, reason: str
) -> None:
    """One warning naming the masked address, the page's text naming the reduced one, no
    file of the output holding any part, and no user or password said anywhere."""
    (warning,) = build_warnings(app)
    assert warning.endswith(
        f"WARNING: {COULD_NOT}{served.masked(name)}{reason} [needs.needimport]"
    )
    assert _page_warning(app) == f"{COULD_NOT}{served.reduced(name)}{reason}"
    assert _published(app, IMPORT) == []
    said = _said(app, capsys)
    assert [part for part in IMPORT[:2] if part in said] == []
    # the token of the query, in the address alone
    assert "ITOKEN" not in said.replace(served.masked(name), "")


@pytest.mark.parametrize("family", REFUSED)
def test_a_refused_import_names_no_login_and_the_page_no_query(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    family: str,
) -> None:
    name, options, reason = REFUSED[family]
    app = _build(
        make_app, tmp_path / "src", f".. needimport:: {served.url(name)}\n{options}"
    )
    _assert_refused(app, capsys, served, name, reason)
    assert f"Downloading needs.json from url {served.masked(name)}\n" in (
        app._status.getvalue()
    )


def test_a_restricted_import_names_no_login_and_the_page_no_query(
    make_app: Any, tmp_path: Path, served: Served, capsys: pytest.CaptureFixture[str]
) -> None:
    app = _build(
        make_app,
        tmp_path / "src",
        f".. xrestricted::\n\n   .. needimport:: {served.url('v1.json')}\n",
        needs_import_restrict_content=True,
    )
    _assert_refused(
        app, capsys, served, "v1.json", ": needs_import_restrict_content is on"
    )
    assert served.requests == []


@pytest.mark.parametrize("by", ["url", "key"])
def test_an_import_in_imported_content_names_no_login_and_the_page_no_query(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    by: str,
) -> None:
    """Named by its URL, also where the content names a key of ``needs_import_keys``."""
    url = served.url("v1.json")
    src = tmp_path / "src"
    src.mkdir()
    (src / "outer.json").write_text(
        _v1("OUT", content=f".. needimport:: {'k' if by == 'key' else url}"),
        encoding="utf-8",
    )
    app = _build(
        make_app, src, ".. needimport:: outer.json\n", needs_import_keys={"k": url}
    )
    _assert_refused(
        app,
        capsys,
        served,
        "v1.json",
        ": it is written in the content of imported need 'OUT'",
    )
    assert served.requests == []


#: The templates of the importing project, by how each fails (``gone`` is no file).
TEMPLATES = {
    "fine": "FINE {{ id }}\n",
    "broken": "{% if %}\n",
    "undefined": "{{ typo }} {{ source }}\n",
}
#: template: the warnings it gives named by a RECORD (as its pre template), and named by
#: the directive.
TEMPLATE_WARNINGS = {
    "fine": (["deprecated"], []),
    "broken": (["deprecated", "template_syntax"], ["template_syntax"]),
    "undefined": (["deprecated", "template_undefined"], ["template_undefined"]),
    "gone": ([], ["template_missing"]),
}


@pytest.mark.parametrize("by", ["record", "directive"])
@pytest.mark.parametrize("template", TEMPLATE_WARNINGS)
def test_a_template_of_an_imported_need_names_no_login(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    template: str,
    by: str,
) -> None:
    """What the templates of an import from such an address report, draw and write: the
    login and the token stand in the page's copied source, as its author wrote them there,
    and in no other file; the login in nothing the build says."""
    data = json.loads(_v1("ONE", content="Body."))
    if by == "record":
        (record,) = data["versions"]["1.0"]["needs"].values()
        record |= {"template": template, "pre_template": template}
    monkeypatch.setitem(SERVED, "/templates.json", json.dumps(data))
    src = tmp_path / "src"
    (src / "needs_templates").mkdir(parents=True)
    for name, text in TEMPLATES.items():
        (src / "needs_templates" / f"{name}.need").write_text(text, encoding="utf-8")
    page = f".. needimport:: {served.url('templates.json')}\n"
    if by == "directive":
        page += f"   :pre_template: {template}\n"
    app = _build(make_app, src, page, needs_build_json=True, html_copy_source=True)
    found = [re.findall(r"\[needs\.(\w+)\]$", w) for w in build_warnings(app)]
    assert (
        sorted(code for codes in found for code in codes)
        == (TEMPLATE_WARNINGS[template][by == "directive"])
    )
    assert _published(app, IMPORT) == [
        f"_sources/index.rst.txt: {part}" for part in sorted(IMPORT)
    ]
    assert Path(app.outdir, "needs.json").is_file()
    said = _said(app, capsys)
    assert [part for part in IMPORT[:2] if part in said] == []
    assert len(served.requests) == 1
    assert served.requests[0][1], "the login was sent"


#: family: (the file, the directive's options, the project's configuration, the message
#: after ``Needs import file <masked address>``, its warning type).
FOUND = {
    "finding": (
        "finding.json",
        "",
        {},
        ": the need 'B' is not an object; it is skipped "
        "(at versions.1.0.needs.B) [needs.needimport]",
    ),
    "ids": (
        "v1.json",
        "   :ids: ONE, GONE\n",
        {},
        " has no needs with the ids ['GONE'] [needs.needimport]",
    ),
    "namespace": (
        "v1.json",
        "   :namespace: SUP\n",
        {},
        ": the namespace 'SUP' puts 'SUP::' in front of the file's ids, but namespaced "
        "ids are off for this project, so they are read as plain ids, in no namespace. "
        "Set needs_namespaced_ids = True to read '::' in an id as a namespace separator, "
        "or suppress needs.namespaced_ids_off. [needs.namespaced_ids_off]",
    ),
}


@pytest.mark.parametrize("family", FOUND)
def test_a_finding_of_an_imported_file_names_no_login(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    family: str,
) -> None:
    name, options, conf, message = FOUND[family]
    app = _build(
        make_app,
        tmp_path / "src",
        f".. needimport:: {served.url(name)}\n{options}",
        **conf,
    )
    (warning,) = build_warnings(app)
    assert warning.endswith(
        f"WARNING: Needs import file {served.masked(name)}{message}"
    )
    assert _published(app, IMPORT) == []
    said = _said(app, capsys)
    assert [part for part in IMPORT[:2] if part in said] == []


def test_a_local_path_is_named_as_it_is(
    make_app: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A path is no address, whatever it holds: the messages and the page name it as
    before. The mask for a login without a scheme would take the drive and the
    directory of ``C:/repo@1`` for one (``test_clean_log.py`` shows it)."""
    argument = "C:/repo@1/needs.json"
    app = _build(make_app, tmp_path / "src", f".. needimport:: {argument}\n")
    path = app.env.relfn2path(argument, "index")[1]
    said = _said(app, capsys)
    assert f"Importing needs from {argument}\n" in said
    assert f"WARNING: {COULD_NOT}{path} [needs.needimport]" in said
    assert _page_warning(app) == f"{COULD_NOT}{path}"

    app = _build(
        make_app,
        tmp_path / "restricted",
        f".. xrestricted::\n\n   .. needimport:: {argument}\n",
        needs_import_restrict_content=True,
    )
    message = f"{COULD_NOT}{argument}: needs_import_restrict_content is on"
    assert f"WARNING: {message} [needs.needimport]" in _said(app, capsys)
    assert _page_warning(app) == message


@pytest.mark.parametrize(
    ("argument", "masked", "drawn"),
    [
        (
            "<http://quser:zcret@h.example/n.json>",
            "<http://****:****@h.example/n.json>",
            "<http://h.example/n.json>",
        ),
        (
            '"http://quser:zcret@h.example/n.json"',
            '"http://****:****@h.example/n.json"',
            '"http://h.example/n.json"',
        ),
        (
            "http:///quser:zcret@h.example/n.json",
            "http://****:****@h.example/n.json",
            "url",
        ),
    ],
    ids=["angle-brackets", "quotes", "three-slashes"],
)
def test_a_url_read_as_a_path_names_no_login(
    make_app: Any,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    argument: str,
    masked: str,
    drawn: str,
) -> None:
    """A URL with no scheme or no host where one is looked for is taken for a path under
    the source directory: it is named as the URL it is, not as that path."""
    app = _build(make_app, tmp_path / "src", f".. needimport:: {argument}\n")
    (warning,) = build_warnings(app)
    assert warning.endswith(f"WARNING: {COULD_NOT}{masked} [needs.needimport]")
    assert _page_warning(app) == f"{COULD_NOT}{drawn}"
    assert _published(app, ("quser", "zcret")) == []
    said = _said(app, capsys)
    assert f"Importing needs from {masked}\n" in said
    assert [part for part in ("quser", "zcret") if part in said] == []


# ------------------------------------------------------------------------------------
# a value that is no text

#: a value of ``needs_import_keys``: its expression, and its text (``{src}`` the source
#: directory) in a message and in the page.
KEY_VALUES = {
    "path": ("Path(__file__).parent / 'up.json'", "{src}/up.json", "{src}/up.json"),
    "number": ("5", "5", "5"),
    "url": (
        "Url('http://quser:zcret@h.example/n.json?sig=T')",
        "http://****:****@h.example/n.json?sig=T",
        "http://h.example/n.json",
    ),
}
KEY_PLACES = {
    "nested": (
        ".. needimport:: outer.json\n",
        ": it is written in the content of imported need 'OUT'",
    ),
    "restricted": (
        ".. xrestricted::\n\n   .. needimport:: k\n",
        ": needs_import_restrict_content is on",
    ),
}


@pytest.mark.parametrize("place", KEY_PLACES)
@pytest.mark.parametrize("value", KEY_VALUES)
def test_a_refused_import_key_that_is_no_text_is_one_warning(
    make_app: Any, tmp_path: Path, value: str, place: str
) -> None:
    expression, *names = KEY_VALUES[value]
    page, reason = KEY_PLACES[place]
    src = tmp_path / "src"
    src.mkdir()
    (src / "outer.json").write_text(
        _v1("OUT", content=".. needimport:: k"), encoding="utf-8"
    )
    app = _build(
        make_app,
        src,
        page,
        needs_import_keys={"k": Code(expression)},
        needs_import_restrict_content=place == "restricted",
    )
    # as the platform writes the path
    masked, drawn = (
        str(src / "up.json") if value == "path" else name for name in names
    )
    assert len(build_warnings(app)) == 1
    assert f"WARNING: {COULD_NOT}{masked}{reason}" in app._warning.getvalue()
    assert _page_warning(app) == f"{COULD_NOT}{drawn}{reason}"


@pytest.mark.parametrize("value", ["path", "number"])
def test_an_import_key_that_is_no_text_ends_the_build_of_a_page(
    make_app: Any, tmp_path: Path, value: str
) -> None:
    """In a page of the project, where its file is looked for, as it always has."""
    with pytest.raises(AttributeError, match="decode"):
        _build(
            make_app,
            tmp_path / "src",
            ".. needimport:: k\n",
            needs_import_keys={"k": Code(KEY_VALUES[value][0])},
        )


@pytest.mark.parametrize("name", ["up.json", "gone.json"])
def test_a_json_path_may_be_a_path(make_app: Any, tmp_path: Path, name: str) -> None:
    """The messages name it by its text."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "up.json").write_text(_v1("ONE"), encoding="utf-8")
    source = {
        "base_url": "http://site.example",
        "json_path": Code(f"Path(__file__).parent / {name!r}"),
    }
    app = _build(make_app, src, "", needs_external_needs=[source])
    needs = set(SphinxNeedsData(app.env).get_needs_view())
    path = str(src / name)
    if name == "up.json":
        assert (build_warnings(app), needs) == ([], {"ONE"})
    else:
        assert app._warning.getvalue().count("WARNING") == 1
        assert (
            f"Could not load external needs from {path!r}: the file {path} does not exist"
        ) in app._warning.getvalue()
        assert needs == set()


#: a ``json_url`` that is no text: how ``conf.py`` makes it, how a message names it.
JSON_URLS = {
    "object": ("Url({url!r})", "{masked}"),
    "bytes": ("{url!r}.encode()", "b'{masked}'"),
}


@pytest.mark.parametrize("kind", JSON_URLS)
def test_a_json_url_that_is_no_text_is_fetched(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    kind: str,
) -> None:
    expression, shown = JSON_URLS[kind]
    source = {
        "base_url": "http://site.example",
        "json_url": Code(expression.format(url=served.url("v1.json"))),
    }
    app = _build(make_app, tmp_path / "src", "", needs_external_needs=[source])
    assert build_warnings(app) == []
    assert set(SphinxNeedsData(app.env).get_needs_view()) == {"ONE"}
    said = _said(app, capsys)
    masked = shown.format(masked=served.masked("v1.json"))
    assert f"Loading external needs from url {masked}.\n" in said
    assert [part for part in IMPORT[:2] if part in said] == []

    # ... and refused beside a json_path, in the words for a text
    with pytest.raises(NeedsExternalException) as refused:
        _build(
            make_app,
            tmp_path / "both",
            "",
            needs_external_needs=[{**source, "json_path": "up.json"}],
        )
    assert str(refused.value) == (
        "json_path and json_url are both configured, but only one is allowed.\n"
        f"json_path: up.json\njson_url: {masked}."
    )


# ------------------------------------------------------------------------------------
# an external source's messages


@pytest.mark.parametrize(
    ("password", "written"),
    [("es3cret", "es3cret"), ("p%40ss", "p@ss"), ("pa$$w!rd", "pa$$w!rd")],
)
def test_an_external_source_s_messages_name_no_login(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    password: str,
    written: str,
) -> None:
    """Every message about the source, the namespace's too; with a password the mask did
    not see before, and with the query kept."""
    parts = ("euser", password, "ETOKEN", "efrag")
    app = _build(
        make_app,
        tmp_path / "src",
        "",
        needs_external_needs=[
            {"base_url": "http://site.example", "json_url": served.url(name, parts)}
            | extra
            for name, extra in (
                ("finding.json", {"namespace": "SUP"}),
                ("text.json", {}),
                ("v1.json", {"version": "7"}),
                ("missing.json", {}),
            )
        ],
    )
    said = _said(app, capsys)

    def masked(name: str) -> str:
        return served.masked(name, parts)

    for name in ("finding.json", "text.json", "v1.json", "missing.json"):
        assert f"Loading external needs from url {masked(name)}.\n" in said
    warnings = [
        warning.removeprefix("WARNING: ")[: len(masked("x")) + 60]
        for warning in build_warnings(app)
    ]
    assert [w.split("'")[1] for w in warnings] == [
        masked("finding.json"),
        masked("finding.json"),
        masked("text.json"),
        masked("v1.json"),
        masked("missing.json"),
    ]
    login = base64.b64encode(f"euser:{written}".encode()).decode()
    assert {seen for _, seen in served.requests} == {f"Basic {login}"}
    assert [part for part in ("euser", password, written) if part in said] == []


# ------------------------------------------------------------------------------------
# the reason a fetch failed


def _closed_port() -> int:
    # given back before it is used, so another process could take it: not seen, and a
    # port kept bound but not listening is no cure (macOS gives a timeout for it)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


#: failure: (the address, ``{host}`` the server's and ``{closed}`` a port nothing listens
#: at; the pieces of its user and password; the reason, ``*`` for what follows a start: the
#: error urllib3 raises within a malformed address differs between its series).
FAILING: dict[str, tuple[str, tuple[str, ...], str]] = {
    "404": (
        "http://wuser:pw3secret@{host}/missing.json?sig=T",
        ("wuser", "pw3secret"),
        "404 Not Found",
    ),
    "refused": (
        "http://wuser:pw3secret@127.0.0.1:{closed}/n.json",
        ("wuser", "pw3secret"),
        "ConnectionError (ConnectionRefusedError)",
    ),
    "no-such-host": (
        "http://wuser:pw3secret@nowhere.example/n.json",
        ("wuser", "pw3secret"),
        "ConnectionError (gaierror)",
    ),
    "no-scheme-adapter": (
        "ftp://wuser:pw3secret@127.0.0.1/n.json",
        ("wuser", "pw3secret"),
        "InvalidSchema",
    ),
    "no-host": (
        "http://wuser:pw3secret@/n.json",
        ("wuser", "pw3secret"),
        "InvalidURL",
    ),
    "slash": (
        "http://wuser:abcd/efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL*",
    ),
    "hash": (
        "http://wuser:abcd#efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL*",
    ),
    "question": (
        "http://wuser:abcd?efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL*",
    ),
    "backslash": (
        "http://wuser:abcd\\efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL*",
    ),
    "digits-then-question": (
        "http://wuser:1234?efgh@127.0.0.1/n.json",
        ("wuser", "1234", "efgh"),
        "ConnectionError (gaierror)",
    ),
    "space": (
        "http://wuser:abcd efgh@{host}/missing.json",
        ("wuser", "abcd", "efgh"),
        "404 Not Found",
    ),
    "bracket": (
        "http://wuser:abcd[efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "ValueError",
    ),
    "at": (
        "http://wuser:abcd@efgh@{host}/missing.json",
        ("wuser", "abcd", "efgh"),
        "404 Not Found",
    ),
    # the ":" of the login stands after the end of the authority
    "domain-backslash": (
        "http://QCORP\\quser:zcret@127.0.0.1/n.json",
        ("quser", "zcret"),
        "ConnectionError (gaierror)",
    ),
    "domain-slash": (
        "http://QCORP/quser:zcret@127.0.0.1/n.json",
        ("quser", "zcret"),
        "ConnectionError (gaierror)",
    ),
    "user-hash": (
        "http://wus#quser:zcret@127.0.0.1/n.json",
        ("quser", "zcret"),
        "ConnectionError (gaierror)",
    ),
    "user-question": (
        "http://wus?quser:zcret@127.0.0.1/n.json",
        ("quser", "zcret"),
        "ConnectionError (gaierror)",
    ),
    "login-in-the-query": (
        "https://web.example/get?u=quser:zcret@h.example/n.json",
        ("quser", "zcret"),
        "ConnectionError (gaierror)",
    ),
    "three-slashes": (
        "http:///quser:zcret@127.0.0.1/n.json",
        ("quser", "zcret"),
        "InvalidURL",
    ),
    # ... and an "@" before it
    "at-then-slash": (
        "http://wuser:@Zabxy:/@127.0.0.1/n.json",
        ("wuser", "Zabxy"),
        "ConnectionError (gaierror)",
    ),
    "at-slash-colon": (
        "http://wuser:@/:Zabxy@127.0.0.1/n.json",
        ("wuser", "Zabxy"),
        "InvalidURL*",
    ),
    # a login in front of the scheme, and one after it too
    "before-the-scheme": (
        "quser:zcret@http://127.0.0.1/n.json",
        ("quser", "zcret"),
        "InvalidSchema",
    ),
    "before-and-after-the-scheme": (
        "quser:zcret@http://wuser:pw3secret@127.0.0.1/n.json",
        ("quser", "zcret", "wuser", "pw3secret"),
        "InvalidSchema",
    ),
}

#: ... of these, the ones a needimport takes for a path: it fetches nothing.
TAKEN_FOR_A_PATH = ("three-slashes", "before-the-scheme", "before-and-after-the-scheme")


@pytest.fixture
def no_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """No host but 127.0.0.1 resolves, and nothing is looked up."""
    real: Callable[..., Any] = socket.getaddrinfo

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host in ("127.0.0.1", b"127.0.0.1"):
            return real(host, *args, **kwargs)
        raise socket.gaierror(socket.EAI_NONAME, f"no lookup of {host}")

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def _matches(end: str, text: str) -> bool:
    """Whether ``text`` ends with ``end``, whose ``InvalidURL*`` is that name and what
    may follow it, a class in brackets."""
    pattern = re.escape(end).replace(r"InvalidURL\*", r"InvalidURL( \(\w+\))?")
    return re.search(pattern + r"\Z", text) is not None


@pytest.mark.parametrize("reader", ["import", "external"])
@pytest.mark.parametrize("failure", FAILING)
@pytest.mark.usefixtures("no_lookup")
def test_a_failed_fetch_says_no_piece_of_the_login(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    reader: str,
    failure: str,
) -> None:
    """The reason is the HTTP status, or the names of the error's class and of its
    innermost cause: the error's own text names a piece of the password where it holds a
    character that ends an address's authority (``Failed to parse: 'user:se' is not a
    valid host or port``)."""
    template, pieces, reason = FAILING[failure]
    url = template.replace("{host}", served.host).replace(
        "{closed}", str(_closed_port())
    )
    masked = "://".join(
        f"****:****@{part.rpartition('@')[2]}" if "@" in part else part
        for part in url.split("://")
    )
    said_reason = f": getting it failed: {reason}"
    if reader == "import":
        app = _build(make_app, tmp_path / "src", f".. needimport:: {url}\n")
        if failure in TAKEN_FOR_A_PATH:
            said_reason = ""
        expected = f"{COULD_NOT}{masked}{said_reason} [needs.needimport]"
        assert _matches(said_reason, _page_warning(app))
    else:
        app = _build(
            make_app,
            tmp_path / "src",
            "",
            needs_external_needs=[{"base_url": "http://site.example", "json_url": url}],
        )
        expected = (
            f"Could not load external needs from {masked!r}{said_reason} "
            "[needs.external_needs]"
        )
    (warning,) = build_warnings(app)
    assert _matches(f"WARNING: {expected}", warning)
    said = _said(app, capsys)
    assert [piece for piece in pieces if piece in said] == []


@pytest.mark.parametrize("failure", FAILING)
def test_the_page_of_a_failed_fetch_holds_no_password(
    make_app: Any, tmp_path: Path, served: Served, no_lookup: None, failure: str
) -> None:
    """In the published files too: no piece of it in any of them."""
    template, pieces, _ = FAILING[failure]
    url = template.replace("{host}", served.host).replace(
        "{closed}", str(_closed_port())
    )
    app = _build(make_app, tmp_path / "src", f".. needimport:: {url}\n")
    assert _published(app, pieces) == []


def test_a_json_path_with_a_login_in_front_of_a_scheme_names_none(
    make_app: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The reason repeats the path, in the text around an address."""
    source = {
        "base_url": "http://site.example",
        "json_path": "quser:zcret@http://h.example/n.json",
    }
    app = _build(make_app, tmp_path / "src", "", needs_external_needs=[source])
    (warning,) = build_warnings(app)
    assert warning.startswith(
        "WARNING: Could not load external needs from "
        "'****:****@http://h.example/n.json': the file "
    )
    assert warning.endswith(
        "****:****@http://h.example/n.json does not exist [needs.external_needs]"
    )
    said = _said(app, capsys)
    assert [piece for piece in ("quser", "zcret") if piece in said] == []
    assert _published(app, ("quser", "zcret")) == []


def test_a_json_url_beside_a_json_path_is_refused_without_its_login(
    make_app: Any, tmp_path: Path
) -> None:
    source = {
        "base_url": "http://site.example",
        "json_path": "n.json",
        "json_url": "quser:zc%40ret@http://h.example/n.json",
    }
    with pytest.raises(NeedsExternalException) as refused:
        _build(make_app, tmp_path / "src", "", needs_external_needs=[source])
    said = str(refused.value)
    assert "json_url: ****:****@http://h.example/n.json" in said
    assert [piece for piece in ("quser", "zc%40ret") if piece in said] == []


@pytest.mark.parametrize("name", REFUSALS)
def test_an_external_source_does_not_repeat_the_server_s_words(
    make_app: Any,
    tmp_path: Path,
    served: Served,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    url = f"http://{served.host}{name}"
    app = _build(
        make_app,
        tmp_path / "src",
        "",
        needs_external_needs=[{"base_url": "http://site.example", "json_url": url}],
    )
    reason = {"/denied.json": "403 Forbidden", "/odd.json": "599"}[name]
    (warning,) = build_warnings(app)
    assert warning == (
        f"WARNING: Could not load external needs from {url!r}: getting it failed: "
        f"{reason} [needs.external_needs]"
    )
    said = _said(app, capsys)
    assert [part for part in ("iuser", "ITOKEN", "Token") if part in said] == []


#: Of a refused import, the argument and the name of the file on the page: ``url`` where an
#: "@" stands after the host, since what stands before that "@" may be a password. The
#: pieces a row must not publish are the ones written ``qz<a letter>wx``.
PAGE_NAMES = {
    # a login with a character that ends an authority
    "http://qzuwx:77/qzpwx@h.example/n.json": "url",
    "http://qzuwx:/qzpwx@h.example/n.json": "url",
    "http://QZCWX/qzuwx:qzpwx@h.example/n.json": "url",
    "http://qzawx/qzbwx@h.example/n.json": "url",
    "http://QZCWX\\qzuwx:qzpwx@h.example/n.json": "url",
    "http://h.example\\qzawx@v2/n.json": "url",
    "http://qzuwx:za/qzbwx?qzcwx@h.example/n.json": "url",
    "http://qzuwx:p@qzawx/qzbwx@h.example/n.json": "url",
    "http://qzawx#qzuwx:qzpwx@h.example/n.json": "url",
    "http://qzuwx:77?qzpwx@h.example/n.json": "url",
    # an address with an "@" of its own
    "https://pkgs.example/pkg@1.2.3/n.json": "url",
    "https://npm.example/@scope/pkg/n.json": "url",
    "https://reg.example/repo@sha256:abc/n.json": "url",
    "https://h.example/n.json?mail=a@b.example": "url",
    "https://h.example/n.json#L3@v2": "url",
    # a login in front of the scheme, or a token alone
    "qzuwx:qzpwx@http://h.example/n.json": "url",
    "qztwx@http://h.example/n.json": "url",
    "qzuwx:qzpwx@file:///srv/n.json": "url",
}
#: ... and where none does, or the address is a ``file:`` one: as a file holds it.
PAGE_NAMES_KEPT = {
    "http://qzuwx:qzpwx@h.example/n.json?sig=qzswx#qzfwx": "http://h.example/n.json",
    "http://qzuwx:z@qzpwx@h.example/n.json": "http://h.example/n.json",
    "http://qztwx@h.example:8443/n.json": "http://h.example:8443/n.json",
    "http://h.example/a/n.json?x=1": "http://h.example/a/n.json",
    "http://qzuwx:qzpwx@[::1]:80/n.json": "n.json",
    # what follows the "@" is the host, by every reading
    "http://qzuwx:p@ssword/n.json": "http://ssword/n.json",
    "file:///C:/repo@1/gone.json": "file:///C:/repo@1/gone.json",
    "FILE:///gone/repo@1/n.json?x=1": "FILE:///gone/repo@1/n.json?x=1",
}


@pytest.mark.parametrize("names", [PAGE_NAMES, PAGE_NAMES_KEPT], ids=["url", "kept"])
@pytest.mark.usefixtures("served", "no_lookup")
def test_the_page_names_a_url_no_password_stands_in(
    make_app: Any, tmp_path: Path, names: dict[str, str]
) -> None:
    app = _build(
        make_app,
        tmp_path / "src",
        "".join(f".. needimport:: {argument}\n\n" for argument in names),
    )
    drawn = [
        text.removeprefix(COULD_NOT).partition(": getting it failed: ")[0]
        for text in _page_warnings(app)
    ]
    assert dict(zip(names, drawn, strict=True)) == names
    pieces = {piece for name in names for piece in re.findall("(?i)qz[a-z]wx", name)}
    assert _published(app, tuple(pieces)) == []


@pytest.mark.parametrize("reader", ["import", "external"])
def test_a_file_url_that_is_missing_names_no_path_in_its_reason(
    make_app: Any, tmp_path: Path, reader: str
) -> None:
    """What the ``file:`` adapter gives as the response's reason phrase is the operating
    system's error, path included: the status's own phrase is said instead."""
    url = (tmp_path / "gone.json").as_uri()
    if reader == "import":
        app = _build(make_app, tmp_path / "src", f".. needimport:: {url}\n")
    else:
        sources = [{"base_url": "http://site.example", "json_url": url}]
        app = _build(make_app, tmp_path / "src", "", needs_external_needs=sources)
    (warning,) = build_warnings(app)
    assert ": getting it failed: 404 Not Found [needs." in warning
    assert warning.count(url) == 1


# ------------------------------------------------------------------------------------
# the reduction and the mask of one address


def _corpus_keys() -> list[str]:
    """The URLs of the "2a3" corpus' ``copy`` cases a rule-10 key is made of, ``file:``
    ones aside. All are labels of upstream files: an origin that a hop of one states is
    looked at too, but none in the corpus is a URL."""
    keys: set[str] = set()
    with CORPUS.open("rb") as handle:
        cases = tomllib.load(handle)["case"]
    for case in cases:
        if case["layer"] != "copy":
            continue
        for read in case.get("reads", []):
            keys.add(read["label"])
            for need in json.loads(read["document"])["needs"]:
                keys.update(hop.get("origin", "") for hop in need.get("source", []))
    return sorted(k for k in keys if "://" in k and not k.lower().startswith("file:"))


#: address -> the reduced address, beside the corpus' keys.
REDUCED = {
    "": "",
    "up": "up",
    "data/needs.json": "data/needs.json",
    "C:/repo@1/needs.json": "C:/repo@1/needs.json",
    "http://iuser:is3cret@127.0.0.1:8765/n.json?sig=T#f": "http://127.0.0.1:8765/n.json",
    "https://user:p%40ss@h.example.org/needs.json": "https://h.example.org/needs.json",
    "https://user:pa$$w!rd@h.example.org/needs.json": "https://h.example.org/needs.json",
    "https://user:@h.example.org/needs.json": "https://h.example.org/needs.json",
    "https://ghp_TOKEN@h.example.org/needs.json": "https://h.example.org/needs.json",
    "https://user:p@ss@h.example.org/needs.json": "https://h.example.org/needs.json",
    "https://u:p/a@host/needs.json": "needs.json",
    "https://h.example.org": "https://h.example.org",
    "https://h.example.org/": "https://h.example.org/",
    "https://h.example.org:8443": "https://h.example.org:8443",
    "https://h.example.org:": "https://h.example.org:",
    "https://h.example.org?sig=S": "https://h.example.org",
    "https://h.example.org#f": "https://h.example.org",
    "https://h.example.org/n.json#f?x": "https://h.example.org/n.json",
    "HTTPS://U:P@H.example.org/N.json": "HTTPS://H.example.org/N.json",
    "ftp://u:p@h.example.org/n.json": "ftp://h.example.org/n.json",
    "https://192.0.2.7:80/n.json": "https://192.0.2.7:80/n.json",
    "https://u:p@[::1]:80/x/n.json": "n.json",
    "https://h.example.org/pkg@1.2.3/n.json": "https://h.example.org/pkg@1.2.3/n.json",
    "https://h.example.org/n.json?m=a@b.org": "https://h.example.org/n.json",
    "https://a.example/to/https://u:p@b.example/x": (
        "https://a.example/to/https://u:p@b.example/x"
    ),
    "https://h.example.org/s/TOKEN/n.json": "https://h.example.org/s/TOKEN/n.json",
    "https://user:secret": "url",
    # a limit: a login in front of the scheme is kept. No file is fetched from such an
    # address, so no import makes a hop that holds one: an extension or a file read can
    "user:pw@http://h.example/n.json": "user:pw@http://h.example/n.json",
    "https://user:1é@h/x:y": "https://h/x:y",
    "https://user:se#cret@h.example.org/n.json": "url",
    "https://user:12?cret@h.example.org/n.json": "https://user:12",
    "https://user:٣@/": "https:///",
    "https://user:٣": "url",
    "://u:p@h/x?y": "://h/x",
}


def test_the_reduction_is_the_next_draft_s_rule() -> None:
    """``reduced_address`` is a copy of ``written_origin`` (rule O-S3 of
    ``v2a3-draft.md``) for an address that is no ``file:`` one, since a released
    ub-needs-exchange has no ``_origins``: held equal here, key by key."""
    from sphinx_needs._address import reduced_address
    from ub_needs_exchange._origins import written_origin

    keys = _corpus_keys()
    assert len(keys) >= 10
    for key in [*keys, *REDUCED]:
        assert reduced_address(key) == written_origin(key, "/w/docs"), key


@pytest.mark.parametrize("address", REDUCED)
def test_an_address_is_reduced(address: str) -> None:
    from sphinx_needs._address import reduced_address

    assert reduced_address(address) == REDUCED[address]


def test_reducing_twice_reduces_no_further() -> None:
    from sphinx_needs._address import reduced_address

    for key in [*_corpus_keys(), *REDUCED]:
        once = reduced_address(key)
        assert reduced_address(once) == once, key


@pytest.mark.parametrize(
    "address",
    ["file:///srv/n.json?x=1#f", "FILE:///srv/n.json#f", "file://u:p@h/n.json?x"],
)
def test_a_file_address_is_not_reduced(address: str) -> None:
    from sphinx_needs._address import reduced_address

    assert reduced_address(address) == address


#: The released mask (sphinx-needs 9.4.0), kept as an oracle: what it hid of a user and a
#: password stays hidden. It is applied nowhere else.
RELEASED_MASK = re.compile(
    r"(https://|http://|www\.|[\w]*?)([\w\-/.]+):([\w\-/.]+)@([\w\-/.]+)"
)
MARKS = ("Uaq", "Ubq", "Paz", "Pbz", "Pcz")


def _generated(count: int) -> list[str]:
    """Addresses with a user and a password, built around two characters that end an
    authority, a user, or a word of the released mask; the same ones at every run."""
    generator = random.Random(20261230)
    pick = generator.choice
    between = ["", "/", "?", "#", "\\", "@", ":", ".", "-", "%40"]
    schemes = ["http://", "https://", "HTTPS://", "http:///", "ftp://"]
    tails = [
        "h.example/n.json",
        "h.example:8443/n.json",
        "h.example/pkg@1.2.3/n.json",
        "h.example/n.json?mail=a@b.example",
        "[::1]:80/n.json",
    ]
    made: dict[str, None] = {}
    while len(made) < count:
        places = [""] * 6
        for place in generator.sample(range(6), 2):
            places[place] = pick(between)
        a, b, c, d, e, f = places
        login = f"{a}Uaq{b}Ubq{c}:{d}Paz{e}Pbz{f}Pcz"
        made[f"{pick(schemes)}{login}@{pick(tails)}"] = None
    return list(made)


@pytest.mark.parametrize("reader", ["import", "external"])
def test_what_the_released_mask_hid_stays_hidden(
    make_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reader: str
) -> None:
    def refuse(self: object, url: str, **kwargs: object) -> None:
        raise requests.ConnectionError("no network in this test")

    monkeypatch.setattr(requests.Session, "get", refuse)
    addresses = _generated(600)
    if reader == "import":
        page = "".join(f".. needimport:: {address}\n\n" for address in addresses)
        app = _build(make_app, tmp_path / "src", page, builder="needs")
        info = r"(?:Downloading needs\.json from url|Importing needs from) (.*)\n"
        warned = r"Could not load needs import file (.*)\n"
    else:
        sources = [{"base_url": "http://s.example", "json_url": a} for a in addresses]
        app = _build(
            make_app,
            tmp_path / "src",
            "",
            builder="needs",
            needs_external_needs=sources,
        )
        info = r"Loading external needs from url (.*)\n"
        warned = r"Could not load external needs from (.*)\n"
    messages = [
        re.findall(info, app._status.getvalue()),
        re.findall(warned, app._warning.getvalue()),
    ]
    shown = []
    hidden_before = 0
    for address, *said in zip(addresses, *messages, strict=True):
        released = RELEASED_MASK.sub(r"\1****:****@\4", f"from {address!r}: x")
        hidden = [mark for mark in MARKS if mark not in released]
        hidden_before += bool(hidden)
        if any(mark in text for mark in hidden for text in said):
            shown.append((address, *said))
    assert hidden_before > len(addresses) / 3
    assert shown == []


#: The seconds a child interpreter may take for a text that a slow mask would hang on.
TIMEOUT = 120


def test_a_long_query_is_masked_in_linear_time(tmp_path: Path) -> None:
    """The messages of both readers for an address whose query is one word of 10,000
    characters, with no ":" and "@" after it. In a child interpreter, since a slow mask
    would hang."""
    # processor time for the external reader's message of such an address: the released
    # mask, run over the whole text, 0.74 s for a word of 800 characters and 5.9 s for
    # 1,600, which grows with the cube of the length: some 1,400 s for this one, over ten
    # times the timeout. The masks of this package: 0.0001 s for this one
    word = "a" * 10_000
    url = f"ftp://h.example/n.json?sig={word}"
    conf = {
        "extensions": ["sphinx_needs"],
        "needs_import_keys": {"k": url},
        "needs_external_needs": [{"base_url": "http://s.example", "json_url": url}],
    }
    (tmp_path / "conf.py").write_text(
        "".join(f"{key} = {value!r}\n" for key, value in conf.items()), encoding="utf-8"
    )
    (tmp_path / "index.rst").write_text(
        "Page\n====\n\n.. needimport:: k\n", encoding="utf-8"
    )
    done = subprocess.run(
        [sys.executable, "-m", "sphinx", "-b", "needs", ".", "out"],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=TIMEOUT,
    )
    said = done.stdout + done.stderr
    assert done.returncode == 0, said[-2000:]
    assert f"Could not load external needs from {url!r}: " in said
    assert f"{COULD_NOT}{url}: " in said


def test_a_long_word_outside_an_address_is_read_in_linear_time() -> None:
    """A text with one word of 700,000 characters and what looks like the end of a login,
    and no address. In a child interpreter, as above."""
    # processor time for the split of such a text into its addresses: tried at every
    # character of the word, 8.1 s for 50,000 characters and 33 s for 100,000, which grows
    # with the square of the length: some 1,600 s for this one, over ten times the
    # timeout. Tried only where a word starts: 0.015 s for this one
    code = (
        "from sphinx_needs.utils import clean_log\n"
        "print(clean_log('unknown keys: ' + 'a' * 700_000 + ':x@y'))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        encoding="utf-8",
        timeout=TIMEOUT,
    )
    assert done.stdout == "unknown keys: ****:****@y\n", done.stderr[-2000:]


def test_an_address_starts_where_a_word_starts() -> None:
    """The split of a text into its addresses is the one of the plainer pattern, which
    tries every character of a word."""
    plain = re.compile(r"([\w+.\-]*://\S*)")
    generator = random.Random(20261230)
    pieces = [
        "a",
        "b.",
        "+",
        "-",
        "://",
        "://",
        ":",
        "/",
        "@",
        " ",
        "\n",
        "é",
        "http",
        "'",
    ]
    addresses = 0
    for _ in range(20_000):
        text = "".join(generator.choices(pieces, k=generator.randrange(1, 14)))
        split = plain.split(text)
        assert _ADDRESS.split(text) == split, text
        addresses += len(split) > 1
    assert addresses > 5_000


#: An address -> what a message holds of it.
MASKED = {
    # 1. a ":" after the "://" and an "@" after that: hidden up to the last "@"
    "https://u:p/a@host/n.json": "https://****:****@host/n.json",
    "http://QCORP\\user:pw@h/n.json": "http://****:****@h/n.json",
    "http://QCORP/user:pw@h/n.json": "http://****:****@h/n.json",
    "http://us#er:pw@h/n.json": "http://****:****@h/n.json",
    "http:///user:pw@h/n.json": "http://****:****@h/n.json",
    "https://web/get?u=user:pw@h/n.json": "https://****:****@h/n.json",
    "http://user:@pw:/@h/n.json": "http://****:****@h/n.json",
    "http://user:@/:pw@h/n.json": "http://****:****@h/n.json",
    "s3://user:pw@bucket/n.json": "s3://****:****@bucket/n.json",
    "git+ssh://user:pw@h/n.json": "git+ssh://****:****@h/n.json",
    # ... which hides too much of these: a ":" that is no login's
    "https://h/n.json?t=10:30&m=a@b.org": "https://****:****@b.org",
    "https://h/a:b/pkg@2/n.json": "https://****:****@2/n.json",
    "https://h/x#L10:3@v2": "https://****:****@v2",
    "https://user:pw@host.example/pkg@1.2.3/n.json": "https://****:****@1.2.3/n.json",
    "http://[::1]/pkg@1/n.json": "http://****:****@1/n.json",
    # 2. no such ":", an "@" in the authority: hidden up to the authority's last "@"
    "https://token@h/pkg@1/n.json": "https://****:****@h/pkg@1/n.json",
    "https://to@ken@h/n.json": "https://****:****@h/n.json",
    # 3. neither: the "@" of a path or a query is left
    "https://pkgs.example.org/pkg@1.2.3/needs.json": None,
    "https://h.example.org/n.json?mail=a@b.org": None,
    "https://reg.example/repo@sha256:abc/n.json": None,
    "https://h.example.org\\pkg@1.2.3/n.json": None,
    # ... of a token alone that holds a "/" too: a limit, it reads as a path
    "https://a/b@h/n.json": None,
    "https://h.example/pkg@1/get?u=https://g.example/n.json": None,
    "https://h.example.org#pkg@1.2.3/n.json": None,
    # a ``file:`` address: the ":" of a login stands in the authority
    "file:///C:/repo@1/needs.json": None,
    "FILE:///C:/repo@1/needs.json": None,
    "file://user:pw@host/n.json": "file://****:****@host/n.json",
    "file://user:p/w@host/n.json": "file://****:****@host/n.json",
    # ... and so is one whose scheme only ends in "file" read
    "xfile://user:pw@h/n.json": "xfile://****:****@h/n.json",
    "xfile://CORP/user:pw@h/n.json": None,
}


@pytest.mark.parametrize("address", MASKED)
def test_an_address_is_masked(address: str) -> None:
    """Alone, and in a text, where it ends at the next white space."""
    from sphinx_needs._address import mask_addresses, masked_address

    result = MASKED[address] or address
    assert masked_address(address) == result
    assert mask_addresses(address) == result
    assert clean_log(f"from {address!r}: 404") == f"from {result!r}: 404"
    # an external source's name is masked, and its message then masked again
    assert (
        clean_log(f"from {masked_address(address)!r}: 404") == f"from {result!r}: 404"
    )


def test_a_line_break_ends_no_page_address() -> None:
    from sphinx_needs._address import page_address

    assert page_address("http://user:7/\npw@h.example/n.json") == "url"


def test_the_rule_is_per_address() -> None:
    """A ``file:`` address in a text does not make the next one a ``file:`` one."""
    assert (
        clean_log("file:///C:/repo@1/n.json then https://web/get?u=user:pw@h/n.json")
        == "file:///C:/repo@1/n.json then https://****:****@h/n.json"
    )


@pytest.mark.parametrize(
    ("address", "masked"),
    [
        ("http://user:pa ss@h.example/n.json", "http://****:****@h.example/n.json"),
        ("http://user:pa ss/x y@h.example/n", "http://****:****@h.example/n"),
        ("http://user:a\nb@h.example/n.json", "http://****:****@h.example/n.json"),
        ("http://user:a\nb/c@h.example/n.json", "http://****:****@h.example/n.json"),
        # a login in front of the scheme, or of a later address: up to the last "@" there
        ("user:pw@http://h.example/n.json", "****:****@http://h.example/n.json"),
        ("us/er:p@w@http://h.example/n.json", "****:****@http://h.example/n.json"),
        ("user:pw@file:///srv/n.json", "****:****@file:///srv/n.json"),
        ("user:pw@s3://h.example/n.json", "****:****@s3://h.example/n.json"),
        (
            "u:p@http://v:q r@h.example/n.json",
            "****:****@http://****:****@h.example/n.json",
        ),
        (
            "u:p@http://v:q@h.example/n.json",
            "****:****@http://****:****@h.example/n.json",
        ),
        ("user:pw@h/n.json?u=http://x/", "****:****@h/n.json?u=http://x/"),
        # ... which hides too much of a path with an "@" and an address after it
        ("a@b/http://h/n.json", "****:****@b/http://h/n.json"),
        # what starts with the mask is an address like any other
        ("http://****:****@u:p@h.example/n.json", "http://****:****@h.example/n.json"),
        ("C:/repo@1/needs.json", "C:/repo@1/needs.json"),
        ("user:pw@h.example/n.json", "user:pw@h.example/n.json"),
    ],
)
def test_a_known_address_is_masked_to_its_end(address: str, masked: str) -> None:
    """An address the reader knows ends where it ends, not at a white space; and what
    holds no ``://`` is no address."""
    from sphinx_needs._address import masked_address

    assert masked_address(address) == masked


# ------------------------------------------------------------------------------------
# the cause of a failure


def _raised(*errors: type[Exception], suppressed: bool = False) -> Exception:
    """An error of the first class, raised while each of the next was handled."""
    first, *rest = errors
    try:
        if rest:
            raise _raised(*rest)
        raise first
    except Exception as cause:
        if not rest:
            return cause
        try:
            if suppressed:
                raise first from None
            raise first
        except Exception as error:
            return error


def test_the_innermost_cause_is_named() -> None:
    from sphinx_needs._address import failure_reason

    chain = _raised(ValueError, KeyError, OSError)
    assert failure_reason(chain) == "ValueError (OSError)"


def test_a_cause_that_is_suppressed_is_not_named() -> None:
    from sphinx_needs._address import failure_reason

    assert failure_reason(_raised(ValueError, KeyError, suppressed=True)) == (
        "ValueError"
    )


def test_only_a_refused_request_is_named_by_its_status() -> None:
    """Another error can hold a response too: the last redirect of a loop."""
    from sphinx_needs._address import failure_reason

    response = requests.Response()
    response.status_code = 302
    loop = requests.TooManyRedirects("Exceeded 30 redirects.", response=response)
    assert failure_reason(loop) == "TooManyRedirects"
    assert failure_reason(requests.HTTPError(response=response)) == "302 Found"


def test_a_chain_of_causes_that_cycles_ends() -> None:
    """In a child interpreter: without an end it would never return."""
    code = (
        "from sphinx_needs._address import failure_reason\n"
        "first, second, third = ValueError(), KeyError(), OSError()\n"
        "first.__cause__, second.__cause__, third.__cause__ = second, third, second\n"
        "print(failure_reason(first))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, encoding="utf-8", timeout=60
    )
    assert (done.returncode, done.stdout) == (0, "ValueError (OSError)\n"), done.stderr
