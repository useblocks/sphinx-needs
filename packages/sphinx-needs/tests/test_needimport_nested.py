"""``needimport`` and needs written inside needs (#1320).

An author may write a need inside another need. The parent's ``content`` then holds the
child's whole directive text, and a needs.json carries both: the child's text inside the
parent's content, and the child as a record of its own, whose ``parent_needs`` names the
parent. Reading such a file back, the import makes every need it selects from its
record, whatever the order of the records, and never runs a need directive it finds in
a record's content; the child keeps the parent its record names when this same
``needimport`` creates that parent.

The files are written by a real build (``tests/fixtures/needimport_nested/``, whose
``README.md`` says how), and each row of this module is a STORED value: what the needs
of the build hold, and how often the page draws each.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.nodes import Need
from sphinx_needs_testkit import build_warnings

FIXTURES = Path(__file__).parent / "fixtures" / "needimport_nested"

SHA256 = {
    "needs.json": "ad47c0113c7d5f13f0fe99efb81d05dfe29fd9315b6882820bab21e42b133df3",
    "needs_extended.json": (
        "e6e2afa90daf83a13f783917b57f3855dc22cf0718b6ed603a95d8dabdf06c01"
    ),
    "needs_child_removed.json": (
        "6e1ecbbfcc303bb6682e3c9ccda556f9f85e10dc7cf8449a5bff6fd972177531"
    ),
}


def read(name: str) -> str:
    return (FIXTURES / name).read_text("utf-8")


def records(name: str) -> dict[str, dict[str, Any]]:
    """The records of a fixture file, by id."""
    return json.loads(read(name))["versions"]["1.0"]["needs"]


EXTENDED = records("needs_extended.json")
PLAIN = records("needs.json")
REMOVED = records("needs_child_removed.json")
ALL = frozenset(EXTENDED)
#: each nested child's parent, as its record names it
PARENT = {key: r["parent_needs"][0] for key, r in EXTENDED.items() if r["parent_needs"]}
CHILDREN = frozenset(PARENT)
REQS = frozenset(key for key, r in EXTENDED.items() if r["type"] == "req")
#: what ``:ids:`` selects to import the parents alone
#: a filter selecting the children (and the need they link to) without their parents
CHILDREN_AND_TARGET = 'type != "req" or id == "T0_TARGET"'
PARENT_IDS = (
    "S1_A_PARENT,S2_B_PARENT,S3_A_GRANDPARENT,S4_A_PARENT,M5_A_PARENT,S6_A_PARENT"
)

CONF = """\
extensions = ["sphinx_needs", "myst_parser"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
needs_id_regex = "^[A-Z0-9_]{3,}"
show_warning_types = True
"""

NOT_IN_FILE = "the file has no record of that id"


def not_created(need_id: str, directive: str, parent: str) -> str:
    """The finding of a need directive in imported content whose id is no record."""
    return (
        f"Need {need_id!r} ({directive!r}) in the content of imported need "
        f"{parent!r} was not created: {NOT_IN_FILE}"
    )


def needimport(page: str, options: Sequence[str] = ()) -> str:
    """A ``needimport`` of ``needs.json`` with ``options``, in the page's markup."""
    if page.endswith(".rst"):
        return "\n".join([".. needimport:: needs.json", *(f"   {o}" for o in options)])
    return "\n".join(["```{needimport} needs.json", *options, "```"])


def in_host(page: str, body: str) -> str:
    """``body`` written inside the need ``HOST_1``."""
    if page.endswith(".rst"):
        indented = "\n".join(f"   {line}" if line else "" for line in body.splitlines())
        return f".. req:: Host need\n   :id: HOST_1\n\n   Host text.\n\n{indented}"
    return f"````{{req}} Host need\n:id: HOST_1\n\nHost text.\n\n{body}\n````"


def project(
    body: str,
    *,
    page: str = "index.rst",
    file: str = "needs_extended.json",
    text: str | None = None,
    conf: str = "",
    files: Sequence[tuple[Path, str]] = (),
) -> dict[str, Any]:
    """``test_app`` parameters: ``body`` on ``page``, importing ``file`` (or ``text``)
    as ``needs.json``."""
    head = "Importer\n========\n\n" if page.endswith(".rst") else "# Importer\n\n"
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), CONF + conf),
            (Path(page), f"{head}{body}\n"),
            (Path("needs.json"), read(file) if text is None else text),
            *files,
        ],
    }


_FINDING = re.compile(r"WARNING: (?P<message>.*?)(?: \[(?P<code>[\w.]+)\])?$", re.S)


def findings(app: SphinxTestApp) -> list[tuple[str, str]]:
    """The build's warnings as ``(code, message)``, the location left out; docutils'
    complaints about MyST content read as reStructuredText (an ``.md`` record on a
    reStructuredText page) are left out too: master gives them alike."""
    found = []
    for warning in build_warnings(app):
        match = _FINDING.search(warning)
        assert match is not None, warning
        code, message = match["code"] or "", match["message"]
        if code in ("", "docutils") and message.startswith("Inline "):
            continue
        found.append((code, message))
    return found


_IDS: re.Pattern[str] = re.compile(
    r"(?<!\w)(?:"
    + "|".join(map(re.escape, sorted(ALL, key=len, reverse=True)))
    + r")(?!\w)"
)


def stored_content(key: str, prefix: str, file: dict[str, dict[str, Any]]) -> str:
    """The content master stores for a record: its own, with each whole id of the file
    prefixed under a prefix (``import_prefix_link_edit``; measured equal to master's
    stored values on every need of the file, with ``X_`` and with ``SUP::``)."""
    content: str = file[key]["content"]
    return _IDS.sub(lambda m: prefix + m.group(0), content) if prefix else content


def table(
    app: SphinxTestApp,
    selected: frozenset[str],
    *,
    prefix: str = "",
    host: str | None = None,
    file: dict[str, dict[str, Any]] = EXTENDED,
) -> None:
    """Every selected record is a need of the build, once, drawn once, made from its
    record (``is_import``, its own status, tags and links, the content master stores),
    whose ``parent_needs`` is its record's parent when this import created it, else the
    need the import stands in (``host``) or none; and the build has no other need."""
    needs = SphinxNeedsData(app.env).get_needs_view()
    expected_ids = {prefix + key for key in selected} | ({host} if host else set())
    assert set(needs) == expected_ids

    in_doctree = Counter(
        node["refid"] for node in app.env.get_doctree("index").findall(Need)
    )
    html = Path(app.outdir, "index.html").read_text("utf8")

    def links(values: list[str]) -> list[str]:
        return [prefix + v if v in ALL else v for v in values]

    actual: dict[str, Any] = {}
    expected: dict[str, Any] = {}
    for key in sorted(selected):
        need_id = prefix + key
        need = needs[need_id]
        record = file[key]
        parent = PARENT.get(key)
        actual[need_id] = {
            "in doctree": in_doctree[need_id],
            "drawn": len(re.findall(rf'<table[^>]*id="{re.escape(need_id)}"', html)),
            "is_import": need["is_import"],
            "status": need["status"],
            "tags": need["tags"],
            "links": need["links"],
            "parent_needs": need["parent_needs"],
            "content": need["content"],
        }
        expected[need_id] = {
            "in doctree": 1,
            "drawn": 1,
            "is_import": True,
            "status": record["status"],
            "tags": record["tags"],
            "links": links(record["links"]),
            "parent_needs": [prefix + parent]
            if parent in selected
            else ([host] if host else []),
            "content": stored_content(key, prefix, file),
        }
    assert actual == expected


def test_the_files_are_the_written_ones():
    """The fixture files are the bytes the writing build wrote (and the hand edit made):
    a formatter that touches one is caught here, not as a puzzling row below."""
    actual = {
        name: hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
        for name in SHA256
    }
    assert actual == SHA256
    # the hand edit removed exactly one record, and the extended file differs from the
    # plain one only in its nested children's records (and a line of ``T0_TARGET``)
    assert set(PLAIN) - set(REMOVED) == {"S1_B_CHILD"}
    assert all(REMOVED[k] == PLAIN[k] for k in REMOVED)
    assert {k for k in PLAIN if PLAIN[k] != EXTENDED[k]} == CHILDREN | {"T0_TARGET"}
    assert all(EXTENDED[k]["status"] == "from_record" for k in CHILDREN)
    assert all(PLAIN[k]["content"] == EXTENDED[k]["content"] for k in PLAIN)


def reversed_records(name: str) -> str:
    """A fixture file with its records in the reverse order."""
    data = json.loads(read(name))
    needs = data["versions"]["1.0"]["needs"]
    data["versions"]["1.0"]["needs"] = dict(reversed(needs.items()))
    return json.dumps(data)


# ------------------------------------------------------------------------------------
# every markup the content is read as, with and without needs_import_restrict_content

PAGES = {
    # the page, and its needimport's options: the records' content is read as the
    # page's markup, or as the markup its ``doctype`` names (``.rst``; ``.md`` for M5)
    "rst-page": ("index.rst", []),
    "rst-page-by-doctype": ("index.rst", [":parse_by_doctype: true"]),
    "md-page": ("index.md", []),
    "md-page-by-doctype": ("index.md", [":parse_by_doctype: true"]),
}


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport(page, options),
                page=page,
                conf=f"needs_import_restrict_content = {restricted}\n",
            ),
            id=f"{name}-{'restricted' if restricted else 'open'}",
        )
        for name, (page, options) in PAGES.items()
        for restricted in (False, True)
    ],
    indirect=True,
)
def test_each_record_is_its_need(test_app: SphinxTestApp):
    """Every record is created once, from its record, and the children keep the parents
    their records name: a child after its parent (S1), before it (S2), three levels (S3,
    the grandchild's parent is the child), two children with text between (S4, and M5 in
    MyST), and a child written without ``:id:`` (S6). The parents' stored content still
    holds the children's directive text, byte for byte. Nothing is reported: no
    "already exists", and no finding for a nested directive whose id is a record."""
    test_app.build()
    table(test_app, ALL)
    assert findings(test_app) == []


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport(page, options),
                page=page,
                text=reversed_records("needs_extended.json"),
            ),
            id=name,
        )
        for name, (page, options) in PAGES.items()
    ],
    indirect=True,
)
def test_the_order_of_the_records_does_not_matter(test_app: SphinxTestApp):
    """The same file with its records in the reverse order (every child before its
    parent) gives the same needs."""
    assert next(iter(records_of(test_app))) == "T0_TARGET"
    test_app.build()
    table(test_app, ALL)
    assert findings(test_app) == []


def records_of(app: SphinxTestApp) -> dict[str, Any]:
    text = Path(app.srcdir, "needs.json").read_text("utf8")
    return json.loads(text)["versions"]["1.0"]["needs"]


# ------------------------------------------------------------------------------------
# a nested directive whose id is no record of the file


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport(page, options),
                page=page,
                file="needs_child_removed.json",
                conf=f"needs_import_restrict_content = {restricted}\n",
            ),
            id=f"{name}-{'restricted' if restricted else 'open'}",
        )
        for name, (page, options) in PAGES.items()
        if name != "md-page"
        for restricted in (False, True)
    ],
    indirect=True,
)
def test_a_child_whose_record_is_removed(test_app: SphinxTestApp):
    """A file whose child record was removed by hand: the child is not created (from its
    parent's text), and one warning names it, its directive and its parent. Every page
    here reads ``S1_A_PARENT``'s content as reStructuredText (on a MyST page without
    ``:parse_by_doctype:`` it is text, and holds no directive at all)."""
    test_app.build()
    table(test_app, ALL - {"S1_B_CHILD"}, file=REMOVED)
    assert findings(test_app) == [
        ("needs.import_nested", not_created("S1_B_CHILD", "spec", "S1_A_PARENT"))
    ]


# ------------------------------------------------------------------------------------
# the directive selects part of the file


@pytest.mark.parametrize(
    ("test_app", "selected", "prefix"),
    [
        pytest.param(
            project(needimport(page, [*options, f":ids: {PARENT_IDS}"]), page=page),
            frozenset(PARENT_IDS.split(",")),
            "",
            id=f"ids-{name}",
        )
        for name, (page, options) in PAGES.items()
    ]
    + [
        pytest.param(
            project(needimport(page, [*options, ':filter: type == "req"']), page=page),
            REQS,
            "",
            id=f"filter-{name}",
        )
        for name, (page, options) in PAGES.items()
    ]
    + [
        pytest.param(
            project(needimport("index.rst", [f":ids: {PARENT_IDS}", ":id_prefix: X_"])),
            frozenset(PARENT_IDS.split(",")),
            "X_",
            id="ids-prefixed",
        )
    ],
    indirect=["test_app"],
)
def test_the_parents_alone(
    test_app: SphinxTestApp, selected: frozenset[str], prefix: str
):
    """``:ids:`` or ``:filter:`` selecting the parents alone: no child is created, and
    nothing is reported -- a nested directive whose id is a record of the file is
    silent whether or not the directive selects that record, and no need names a
    missing parent or a missing link target."""
    test_app.build()
    table(test_app, selected, prefix=prefix)
    assert findings(test_app) == []


@pytest.mark.parametrize(
    ("test_app", "selected", "host"),
    [
        pytest.param(
            project(
                needimport("index.rst", [":ids: S1_B_CHILD,S3_C_GRANDCHILD,T0_TARGET"])
            ),
            frozenset({"S1_B_CHILD", "S3_C_GRANDCHILD", "T0_TARGET"}),
            None,
            id="ids",
        ),
        pytest.param(
            project(needimport("index.rst", [f":filter: {CHILDREN_AND_TARGET}"])),
            CHILDREN | {"T0_TARGET"},
            None,
            id="filter",
        ),
        pytest.param(
            project(
                in_host(
                    "index.rst",
                    needimport("index.rst", [f":filter: {CHILDREN_AND_TARGET}"]),
                )
            ),
            CHILDREN | {"T0_TARGET"},
            "HOST_1",
            id="filter-in-a-need",
        ),
    ],
    indirect=["test_app"],
)
def test_the_parent_filtered_out(
    test_app: SphinxTestApp, selected: frozenset[str], host: str | None
):
    """A child whose parent the directive does not create keeps today's rule: the need
    the ``needimport`` stands in, or none -- never a parent that is not there. The
    grandchild keeps the child, which this import does create."""
    test_app.build()
    table(test_app, selected, host=host)
    assert findings(test_app) == []


# ------------------------------------------------------------------------------------
# a prefix


@pytest.mark.parametrize(
    ("test_app", "prefix", "expected"),
    [
        pytest.param(
            project(needimport("index.rst", [*options, ":id_prefix: X_"])),
            "X_",
            [],
            id=f"id_prefix-{name}",
        )
        for name, (_, options) in PAGES.items()
        if name.startswith("rst")
    ]
    + [
        pytest.param(
            project(needimport("index.rst", [*options, ":namespace: SUP"])),
            "SUP::",
            ["needs.namespaced_ids_off"],
            id=f"namespace-{name}",
        )
        for name, (_, options) in PAGES.items()
        if name.startswith("rst")
    ]
    + [
        pytest.param(
            project(
                needimport("index.rst", [":namespace: SUP"]),
                conf="needs_namespaced_ids = True\n",
            ),
            "SUP::",
            [],
            id="namespace-namespaced_ids",
        )
    ],
    indirect=["test_app"],
)
def test_a_prefix(test_app: SphinxTestApp, prefix: str, expected: list[str]):
    """Under ``:id_prefix:`` or ``:namespace:`` each child's ``parent_needs`` is its
    PREFIXED parent, and the parents' stored content is what master stores (every whole
    id of the file prefixed). The child written without ``:id:`` is created once, as
    its prefixed record: not again under the unprefixed id its text would mint."""
    test_app.build()
    table(test_app, ALL, prefix=prefix)
    assert [code for code, _ in findings(test_app)] == expected


# ------------------------------------------------------------------------------------
# the page around the import


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport(page, options) + "\n\n" + needimport(page, options),
                page=page,
            ),
            id=name,
        )
        for name, (page, options) in PAGES.items()
    ],
    indirect=True,
)
def test_the_same_file_imported_twice(test_app: SphinxTestApp):
    """The control that the duplicate check still fires: the second import's needs are
    each refused as a duplicate, and the first import's are as above."""
    test_app.build()
    table(test_app, ALL)
    found = findings(test_app)
    assert Counter(code for code, _ in found) == {"needs.import_need": len(ALL)}
    refused = {re.match(r"Need '(\w+)' could not be imported: ", m) for _, m in found}
    assert {m[1] for m in refused if m} == ALL
    assert all("already exists" in m for _, m in found)


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(in_host(page, needimport(page, options)), page=page),
            id=name,
        )
        for name, (page, options) in PAGES.items()
    ],
    indirect=True,
)
def test_an_import_inside_a_need(test_app: SphinxTestApp):
    """A ``needimport`` written inside a need: the file's roots get that need as their
    parent, and the file's children keep the parents the file gives them."""
    test_app.build()
    table(test_app, ALL, host="HOST_1")
    needs = SphinxNeedsData(test_app.env).get_needs_view()
    assert needs["HOST_1"]["parent_needs"] == []
    assert findings(test_app) == []


# ------------------------------------------------------------------------------------
# the text a template renders for an imported need

TEMPLATE = (
    Path("needs_templates/nest.need"),
    ".. spec:: From the template\n   :id: TPL_{{ id }}\n",
)


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport("index.rst", [":ids: T0_TARGET", f":{option}: nest"]),
                files=[TEMPLATE],
            ),
            id=option,
        )
        for option in ("pre_template", "template", "post_template")
    ],
    indirect=True,
)
def test_a_need_directive_a_template_renders(test_app: SphinxTestApp):
    """The text a ``template``, ``pre_template`` or ``post_template`` renders for an
    imported need is parsed as its content is: a need directive there creates no need,
    and, its id being no record of the file, is reported once."""
    test_app.build()
    assert set(SphinxNeedsData(test_app.env).get_needs_view()) == {"T0_TARGET"}
    assert findings(test_app) == [
        (
            "needs.import_nested",
            not_created("TPL_T0_TARGET", "spec", "T0_TARGET"),
        )
    ]


# ------------------------------------------------------------------------------------
# where a finding is located


def inline_file(records: dict[str, dict[str, Any]]) -> str:
    """A needs.json of ``records`` (``id`` -> fields), each a ``req`` titled by its id."""
    needs = {
        key: {"id": key, "type": "req", "title": key, **fields}
        for key, fields in records.items()
    }
    return json.dumps({"current_version": "1.0", "versions": {"1.0": {"needs": needs}}})


GENERATIVE_RECORDS = inline_file(
    {
        "P_NEED": {"content": ".. spec:: Lost\n   :id: NOREC", "doctype": ".rst"},
        "P_L2N": {
            "content": ".. list2need::\n   :types: spec\n\n   * (L2N_1) one",
            "doctype": ".rst",
        },
        "P_NI": {"content": ".. needimport:: other.json", "doctype": ".rst"},
    }
)


#: the same in MyST, read on a MyST page as the page's own markup
GENERATIVE_RECORDS_MD = inline_file(
    {
        "P_NEED": {"content": "```{spec} Lost\n:id: NOREC\n```", "doctype": ".md"},
        "P_L2N": {
            "content": "```{list2need}\n:types: spec\n\n* (L2N_1) one\n```",
            "doctype": ".md",
        },
        "P_NI": {"content": "```{needimport} other.json\n```", "doctype": ".md"},
    }
)


@pytest.mark.parametrize(
    ("test_app", "where"),
    [
        pytest.param(
            project(needimport("index.rst"), text=GENERATIVE_RECORDS),
            "<srcdir>/index.rst:4",
            id="rst-page",
        ),
        pytest.param(
            project(
                needimport("index.md"), page="index.md", text=GENERATIVE_RECORDS_MD
            ),
            "<srcdir>/index.md:3",
            id="md-page",
        ),
        pytest.param(
            project(
                needimport("index.md", [":parse_by_doctype: true"]),
                page="index.md",
                text=GENERATIVE_RECORDS,
            ),
            "<srcdir>/index.md:3",
            id="md-page-by-doctype",
        ),
    ],
    indirect=["test_app"],
)
def test_a_finding_is_located_at_the_needimport(test_app: SphinxTestApp, where: str):
    """Every finding about a generative directive in imported content is located where
    every other finding of the import is: at the line the ``needimport`` is written on,
    not at the directive's line inside the record's content, which the page does not
    have."""
    test_app.build()
    assert sorted(build_warnings(test_app)) == sorted(
        [
            f"{where}: WARNING: "
            + not_created("NOREC", "spec", "P_NEED")
            + " [needs.import_nested]",
            f"{where}: WARNING: Directive 'list2need' in the content of imported need "
            "'P_L2N' was not run: a generative directive is never run in imported "
            "content [needs.import_nested]",
            f"{where}: WARNING: Could not load needs import file other.json: it is "
            "written in the content of imported need 'P_NI' [needs.needimport]",
        ]
    )


# ------------------------------------------------------------------------------------
# a need written inside a refused directive's body


def without(*keys: str) -> str:
    """``needs.json`` with the records ``keys`` deleted."""
    data = json.loads(read("needs.json"))
    for key in keys:
        del data["versions"]["1.0"]["needs"][key]
    return json.dumps(data)


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport("index.rst"), text=without("S3_B_CHILD", "S3_C_GRANDCHILD")
            ),
            id="rst-page",
        )
    ],
    indirect=True,
)
def test_a_need_inside_a_refused_directive_is_lost_with_it(test_app: SphinxTestApp):
    """A need directive is judged only where it stands directly in a record's content:
    the grandchild written inside the child's directive is lost with the child, whose
    body is never parsed, and gets no finding of its own. With both records removed,
    the child is reported, once."""
    test_app.build()
    table(test_app, ALL - {"S3_B_CHILD", "S3_C_GRANDCHILD"}, file=PLAIN)
    assert findings(test_app) == [
        (
            "needs.import_nested",
            not_created("S3_B_CHILD", "spec", "S3_A_GRANDPARENT"),
        )
    ]


# ------------------------------------------------------------------------------------
# a record parent that names a part


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport("index.rst"),
                text=inline_file(
                    {
                        "PP": {"content": "Text :np:`(p1) part one`."},
                        "CH_PART": {"parent_needs": ["PP.p1"]},
                        "CH_NEED": {"parent_needs": ["PP"]},
                    }
                ),
            ),
            id="rst-page",
        )
    ],
    indirect=True,
)
def test_a_record_parent_naming_a_part_is_not_kept(test_app: SphinxTestApp):
    """A record's parent that names a need part (``PP.p1``) is not kept, even of a need
    the import creates: the need is located by today's rule, here no parent; the parent
    naming the need itself is kept."""
    test_app.build()
    needs = SphinxNeedsData(test_app.env).get_needs_view()
    assert needs["CH_PART"]["parent_needs"] == []
    assert needs["CH_NEED"]["parent_needs"] == ["PP"]
    assert needs["PP"]["parent_needs"] == []


# ------------------------------------------------------------------------------------
# a need made through the API, not by needimport

API_EXTENSION = """
from sphinx.util.docutils import SphinxDirective
from sphinx_needs.api import add_need, ingest_need_record
from sphinx_needs.need_item import NeedItemSource

CONTENT = (
    "Parent text.\\n\\n.. spec:: Nested via API\\n   :id: API_CHILD\\n\\n   child text\\n\\n"
    ".. list2need::\\n   :types: req\\n\\n   * (API_L1) listed\\n"
)


class AddNeedImport(SphinxDirective):
    def run(self):
        return add_need(
            self.env.app, self.state, self.env.docname, self.lineno, "req",
            "Via add_need", id="API_ADD", content=CONTENT.replace("API_", "ADD_"),
            is_import=True,
        )


class IngestImport(SphinxDirective):
    def run(self):
        source = NeedItemSource(
            NeedItemSource.on_page(self.env.docname).hops, lineno=self.lineno,
            is_import=True,
        )
        record = {"id": "API_ING", "type": "req", "title": "Via ingest",
                  "content": CONTENT.replace("API_", "ING_")}
        return ingest_need_record(self.env.app, self.state, record, need_source=source)[0]


class RestrictedImport(SphinxDirective):
    def run(self):
        return add_need(
            self.env.app, self.state, self.env.docname, self.lineno, "req",
            "Restricted", id="API_RES", content=".. needimport:: missing.json",
            is_import=True,
        )


def setup(app):
    app.add_directive("addneedimport", AddNeedImport)
    app.add_directive("ingestimport", IngestImport)
    app.add_directive("restrictedimport", RestrictedImport)
    return {"parallel_read_safe": True}
"""
API_CONF = "import os, sys\nsys.path.insert(0, os.path.dirname(__file__))\n"


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                ".. addneedimport::\n\n.. ingestimport::",
                conf=API_CONF + "extensions.append('apiext')\n",
                files=[(Path("apiext.py"), API_EXTENSION)],
            ),
            id="api",
        )
    ],
    indirect=True,
)
def test_a_need_made_through_the_api_runs_its_content_as_before(
    test_app: SphinxTestApp,
):
    """The fence is ``needimport``'s: a need ``add_need`` or ``ingest_need_record`` makes
    with ``is_import`` outside ``needimport`` has its content parsed as before, so a
    need directive and a ``list2need`` written there run (#2130 is another question)."""
    test_app.build()
    assert set(SphinxNeedsData(test_app.env).get_needs_view()) == {
        "API_ADD",
        "ADD_CHILD",
        "ADD_L1",
        "API_ING",
        "ING_CHILD",
        "ING_L1",
    }
    assert findings(test_app) == []


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                ".. restrictedimport::",
                conf=API_CONF
                + "extensions.append('apiext')\nneeds_import_restrict_content = True\n",
                files=[(Path("apiext.py"), API_EXTENSION)],
            ),
            id="api-restricted",
        )
    ],
    indirect=True,
)
def test_a_needimport_in_an_api_need_is_refused_as_before(test_app: SphinxTestApp):
    """Under ``needs_import_restrict_content``, a ``needimport`` in the content of a need
    made through the API with ``is_import`` refuses to read, as before, with the
    option's own warning."""
    test_app.build()
    assert findings(test_app) == [
        (
            "needs.needimport",
            "Could not load needs import file missing.json: "
            "needs_import_restrict_content is on",
        )
    ]


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            project(
                needimport("index.rst"),
                text=inline_file(
                    {
                        "PP": {"status": "closed"},
                        "CH_FAIL": {"parent_needs": ['PP[status=="open"]']},
                        "CH_PASS": {"parent_needs": ['PP[status=="closed"]']},
                        "CH_BOTH": {
                            "parent_needs": [
                                'PP[status=="closed"]',
                                'PP[status=="open"]',
                            ]
                        },
                    }
                ),
            ),
            id="rst-page",
        )
    ],
    indirect=True,
)
def test_a_record_parent_keeps_its_condition(test_app: SphinxTestApp):
    """A condition on a record's parent is kept and checked (#2698). One parent named
    twice, under two conditions, is one parent: the first is kept, with no warning."""
    test_app.build()
    needs = SphinxNeedsData(test_app.env).get_needs_view()
    stored = {
        key: [
            link.to_link_string()
            for link in needs[key].get_links("parent_needs", as_str=False)
        ]
        for key in ("CH_FAIL", "CH_PASS", "CH_BOTH")
    }
    assert stored == {
        "CH_FAIL": ['PP[status=="open"]'],
        "CH_PASS": ['PP[status=="closed"]'],
        "CH_BOTH": ['PP[status=="closed"]'],
    }
    warnings = build_warnings(test_app)
    assert len(warnings) == 1
    assert "Need 'CH_FAIL' link 'PP' in field 'parent_needs'" in warnings[0]
    assert "[needs.link_condition_failed]" in warnings[0]
