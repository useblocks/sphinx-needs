"""The address of a source: what a build publishes of it, and what it says of it.

A ``needimport`` and an external source can read their file from a URL, and a URL can hold
a user and a password (its userinfo) or a signed link's token (its query). Three rules,
each pinned through a build:

- **a published file holds the reduced address** -- no user, password, query or fragment:
  a draft needs.json, whoever made the need, and the page a refused ``needimport`` draws;
- **a message holds the masked address** -- the user and the password hidden, the query and
  the fragment kept, so that ``?ref=dev`` and ``?ref=main`` can be told apart in a log;
- **the reason a file could not be fetched is made of facts**, never of the error's own
  text, which can hold a piece of the address that no mask finds.

The files are served by a server on 127.0.0.1, which also says what was fetched: the
address as given.
"""

from __future__ import annotations

import base64
import json
import re
import socket
import threading
import tomllib
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs.data import SphinxNeedsData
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

UPSTREAM_URL = "https://uuser:us3cret@up.example/deep/needs.json?sig=UTOKEN#ufrag"
UPSTREAM_REDUCED = "https://up.example/deep/needs.json"
UPSTREAM_PAGE = "https://up.example/docs/index.html#DEEP"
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
def served(monkeypatch: pytest.MonkeyPatch) -> Iterator[Served]:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")
    seen: list[tuple[str, str | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append((self.path, self.headers.get("Authorization")))
            text = SERVED.get(self.path.partition("?")[0])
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
#: whose origin is one; ``xrestricted``, an imported need with a needimport in its content.
EXTENSION_CODE = f"""
from sphinx.util.docutils import SphinxDirective

from sphinx_needs._need_source import NeedSourceHop, NeedSourcePhysical
from sphinx_needs.api import add_need, ingest_need_record
from sphinx_needs.need_item import NeedItemSource


class XNeed(SphinxDirective):
    def run(self):
        source = NeedItemSource(
            (
                NeedSourceHop(
                    kind="file",
                    origin={EXTENSION_ORIGIN!r},
                    physical=NeedSourcePhysical(url={EXTENSION_URL!r}),
                ),
                NeedSourceHop(kind="page", document=self.env.docname),
            ),
            lineno=self.lineno,
        )
        record = {{"id": "EXT_1", "type": "req", "title": "made by an extension"}}
        return ingest_need_record(self.env.app, self.state, record, need_source=source)[0]


class XRestricted(SphinxDirective):
    has_content = True

    def run(self):
        return add_need(
            self.env.app, self.state, self.env.docname, self.lineno, "req",
            "Restricted", id="RES", content="\\n".join(self.content), is_import=True,
        )


def setup(app):
    app.add_directive("xneed", XNeed)
    app.add_directive("xrestricted", XRestricted)
    return {{"parallel_read_safe": True}}
"""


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
        "import os, sys\nsys.path.insert(0, os.path.dirname(__file__))\n"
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


def _page_warning(app: Any) -> str:
    """The text of the one warning node drawn in the page."""
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    (text,) = re.findall(
        r'<div class="admonition warning">.*?</p>\s*<p>(.*?)</p>', html, re.S
    )
    return text.replace("&#64;", "@").replace("&#39;", "'").replace("&quot;", '"')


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
    """Every hop but an ``external`` one is written with the reduced address: the hop of
    this build's own import, a hop copied from a file 9.4.0 wrote, and a hop an extension
    made, which a need holds whole (as a need pickled by an older run does: the writer
    reduces it, so no ``ENV_DATA_VERSION`` is needed). An ``external`` hop's URL is the
    link to the need's page, its fragment the anchor: written as held. An unnamed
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


# ------------------------------------------------------------------------------------
# a needimport's messages, and the page


NOT_JSON = "not valid JSON: Expecting value: line 1 column 1 (char 0)"
COULD_NOT = "Could not load needs import file "

#: family: (the file, its options, the message after the masked address, the reason the
#: page gives after the reduced one).
REFUSED = {
    "fetch": ("missing.json", "", ": getting it failed: 404 File not found"),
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


def test_an_import_in_imported_content_names_no_login_and_the_page_no_query(
    make_app: Any, tmp_path: Path, served: Served, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "outer.json").write_text(
        _v1("OUT", content=f".. needimport:: {served.url('v1.json')}"), encoding="utf-8"
    )
    app = _build(make_app, src, ".. needimport:: outer.json\n")
    _assert_refused(
        app,
        capsys,
        served,
        "v1.json",
        ": it is written in the content of imported need 'OUT'",
    )
    assert served.requests == []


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
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


#: failure: (the address, ``{host}`` the server's and ``{closed}`` a port nothing listens
#: at; the pieces of its user and password; the reason).
FAILING: dict[str, tuple[str, tuple[str, ...], str]] = {
    "404": (
        "http://wuser:pw3secret@{host}/missing.json?sig=T",
        ("wuser", "pw3secret"),
        "404 File not found",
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
        "InvalidURL (LocationParseError)",
    ),
    "hash": (
        "http://wuser:abcd#efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL (LocationParseError)",
    ),
    "question": (
        "http://wuser:abcd?efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL (LocationParseError)",
    ),
    "backslash": (
        "http://wuser:abcd\\efgh@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh"),
        "InvalidURL (LocationParseError)",
    ),
    "digits-then-question": (
        "http://wuser:1234?efgh@127.0.0.1/n.json",
        ("wuser", "1234", "efgh"),
        "ConnectionError (gaierror)",
    ),
    "space": (
        "http://wuser:abcd efgh@{host}/missing.json",
        ("wuser", "abcd", "efgh"),
        "404 File not found",
    ),
    "bracket": (
        "http://wuser:abcd[efgh]ijkl@127.0.0.1/n.json",
        ("wuser", "abcd", "efgh", "ijkl"),
        "ValueError",
    ),
}


@pytest.fixture
def no_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """No host but 127.0.0.1 resolves, and nothing is looked up."""
    real: Callable[..., Any] = socket.getaddrinfo

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host in ("127.0.0.1", b"127.0.0.1"):
            return real(host, *args, **kwargs)
        raise socket.gaierror(socket.EAI_NONAME, f"no lookup of {host}")

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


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
    tail = url.rpartition("@")[2]
    masked = f"{url.partition('://')[0]}://****:****@{tail}"
    if reader == "import":
        app = _build(make_app, tmp_path / "src", f".. needimport:: {url}\n")
        expected = (
            f"{COULD_NOT}{masked}: getting it failed: {reason} [needs.needimport]"
        )
        page = _page_warning(app)
        assert page.endswith(f": getting it failed: {reason}")
    else:
        app = _build(
            make_app,
            tmp_path / "src",
            "",
            needs_external_needs=[{"base_url": "http://site.example", "json_url": url}],
        )
        expected = (
            f"Could not load external needs from {masked!r}: getting it failed: "
            f"{reason} [needs.external_needs]"
        )
    (warning,) = build_warnings(app)
    assert warning.endswith(f"WARNING: {expected}")
    said = _said(app, capsys)
    assert [piece for piece in pieces if piece in said] == []


@pytest.mark.parametrize("failure", FAILING)
def test_the_page_of_a_failed_fetch_holds_no_password(
    make_app: Any, tmp_path: Path, served: Served, no_lookup: None, failure: str
) -> None:
    """In the published files too, but for what rule O-S3 of the next draft cannot tell
    from a port: a password of digits up to a ``?`` or ``#``."""
    template, pieces, _ = FAILING[failure]
    url = template.replace("{host}", served.host).replace(
        "{closed}", str(_closed_port())
    )
    app = _build(make_app, tmp_path / "src", f".. needimport:: {url}\n")
    left = {"digits-then-question": ["wuser", "1234"]}.get(failure, [])
    found = {hit.partition(": ")[2] for hit in _published(app, pieces)}
    assert found == set(left)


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
    ones aside: each upstream file's label, and each origin a hop of one states."""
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


@pytest.mark.parametrize(
    ("address", "masked"),
    [
        ("http://user:pa ss@h.example/n.json", "http://****:****@h.example/n.json"),
        ("http://user:pa ss/x y@h.example/n", "http://****:****@h.example/n"),
        ("http://user:a\nb@h.example/n.json", "http://****:****@h.example/n.json"),
        ("C:/repo@1/needs.json", "C:/repo@1/needs.json"),
        ("user:pw@h.example/n.json", "user:pw@h.example/n.json"),
        ("file:///C:/repo@1/needs.json", "file:///C:/repo@1/needs.json"),
    ],
)
def test_a_known_address_is_masked_to_its_end(address: str, masked: str) -> None:
    """An address the reader knows ends where it ends, not at a white space; and what
    holds no ``://`` is no address."""
    from sphinx_needs._address import masked_address

    assert masked_address(address) == masked
