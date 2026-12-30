"""``content.rendered`` of the draft needs.json (experimental): which records say that
their text was made by rendering.

``true`` where the project made the need's text by its own ``template`` or
``jinja_content``, or where the need was imported from a record that said ``true``; else no
key, and never ``false``. It is decided by what made the text, never by comparing texts,
so a template that prints exactly the body is marked. A pre or post template makes no
content, and a need that a template's output or a template directive writes has a text of
its own: neither is marked.

The chain: ``a`` writes the marks (its table is :data:`MARKS`), ``b`` imports the file by
every route, renders some of the needs again and writes its own, and ``c`` imports that.
The mark is carried on the need's source (``upstream_content_rendered``), which no field, filter,
schema or format-1 file shows.
"""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.parallel import parallel_available

from sphinx_needs._needsfile_draft import content_rendered
from sphinx_needs.data import NeedsCoreFields, SphinxNeedsData
from sphinx_needs.need_item import (
    NeedItem,
    NeedItemSource,
    NeedModification,
    NeedsContent,
)
from sphinx_needs_testkit import build_warnings
from tests.unreleased_draft import unreleased_draft

BETA = "[needs.beta]"

CONF = """\
project = {name!r}
version = "1.0"
extensions = ["sphinx_needs"]
exclude_patterns = ["_build"]
needs_id_regex = ".*"
needs_json_format_version = {format!r}
"""

A_INDEX = """\
A
=

.. req:: No template
   :id: PLAIN

   Plain body.

.. req:: A template
   :id: TPL
   :template: wrap

   Body.

.. req:: A template that prints exactly the body
   :id: TPL_SAME
   :template: same

   Body.

.. req:: A body run as a template
   :id: JINJA
   :jinja_content:

   Body of {{ id }}.

.. req:: A body run as a template, with no Jinja in it
   :id: JINJA_SAME
   :jinja_content:

   Body.

.. req:: Not run as a template
   :id: JINJA_OFF
   :jinja_content: false

   Body of {{ id }}.

.. req:: Both
   :id: BOTH
   :template: wrap
   :jinja_content:

   Body of {{ id }}.

.. req:: The project's default for this need
   :id: DEFAULT

   Body.

.. req:: Decorated alone
   :id: PRE
   :pre_template: wrap

   Body.

.. req:: Decorated alone
   :id: POST
   :post_template: wrap

   Body.

.. req:: Decorated on both sides
   :id: PRE_POST
   :pre_template: wrap
   :post_template: wrap

   Body.

.. req:: A template that writes a need
   :id: MAKER
   :template: maker

.. req:: Extended after its text was made
   :id: EXTENDED
   :template: wrap

   Body.

.. req:: Extended, with no template
   :id: EXTENDED_PLAIN

   Body.

.. needextend:: EXTENDED
   :status: open

.. needextend:: EXTENDED_PLAIN
   :status: open

.. list2need::
   :types: req

   * (LIST) An item. Body of the item.
   * (LIST_JINJA) An item run as a template. Body of {{ id }}. ((jinja_content="true"))
"""

#: Every need of ``a`` and whether its record is marked.
MARKS = {
    "PLAIN": False,
    "TPL": True,
    "TPL_SAME": True,
    "JINJA": True,
    "JINJA_SAME": True,
    "JINJA_OFF": False,
    "BOTH": True,
    "DEFAULT": True,
    "PRE": False,
    "POST": False,
    "PRE_POST": False,
    "MAKER": True,
    "MADE": False,
    "MADE_TPL": True,
    "EXTENDED": True,
    "EXTENDED_PLAIN": False,
    "LIST": False,
    "LIST_JINJA": True,
}

A_FILES = {
    "conf.py": CONF.format(name="a", format="2a2")
    + 'needs_fields = {"template": {"predicates": [(\'id == "DEFAULT"\', "wrap")]}}\n',
    "index.rst": A_INDEX,
    "needs_templates/wrap.need": "Wrapped {{ id }}: {{ content }}\n",
    "needs_templates/same.need": "{{ content }}",
    "needs_templates/maker.need": """\
.. req:: Made
   :id: MADE

   Its own body.

.. req:: Made, with a template of its own
   :id: MADE_TPL
   :template: wrap

   Its own body.
""",
}


def _write(srcdir: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = srcdir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return srcdir


def _build(
    make_app: Callable[..., SphinxTestApp],
    srcdir: Path,
    *,
    fresh: bool = True,
    parallel: int = 1,
) -> tuple[SphinxTestApp, Path]:
    app = make_app("needs", srcdir=srcdir, freshenv=fresh, parallel=parallel)
    read: list[str] = []
    app.connect("env-before-read-docs", lambda _app, _env, docs: read.extend(docs))
    try:
        app.build()
    finally:
        # the next application of the test registers its nodes anew
        app.cleanup()
    app.read_documents = sorted(read)  # type: ignore[attr-defined]
    return app, Path(app.outdir, "needs.json")


def _contents(path: Path) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {record["id"]: record["content"] for record in data["needs"]}


def _marks(path: Path) -> dict[str, bool]:
    """Whether each record of a draft file is marked. A mark is the last key of its
    ``content`` and is ``true``; an unmarked content has no such key."""
    marks = {}
    for need_id, content in _contents(path).items():
        marked = "rendered" in content
        assert list(content) == ["text", "doctype", *(["rendered"] if marked else [])]
        if marked:
            assert content["rendered"] is True, need_id
        marks[need_id] = marked
    return marks


def _warnings(app: SphinxTestApp) -> list[str]:
    return [w for w in build_warnings(app) if BETA not in w]


@pytest.fixture
def a_json(make_app: Callable[..., SphinxTestApp], tmp_path: Path) -> Path:
    app, path = _build(make_app, _write(tmp_path / "a", A_FILES))
    assert _warnings(app) == []
    return path


def _importer(tmp_path: Path, name: str, upstream: Path, files: dict[str, str]) -> Path:
    srcdir = _write(tmp_path / name, files)
    shutil.copy(upstream, srcdir / "up.json")
    return srcdir


# --- the writer --------------------------------------------------------------------


def test_a_text_the_project_rendered_is_marked(a_json: Path) -> None:
    """By its own ``template`` or ``jinja_content``, wherever that comes from (an option, a
    default, a ``list2need`` item), and nothing else."""
    assert _marks(a_json) == MARKS


def test_the_mark_is_not_read_off_the_texts(a_json: Path) -> None:
    """The controls of the table: a marked text can be the body as written, and an
    unmarked one can hold Jinja."""
    contents = _contents(a_json)
    assert contents["TPL_SAME"]["text"] == contents["JINJA_SAME"]["text"] == "Body."
    assert contents["JINJA_OFF"]["text"] == "Body of {{ id }}."
    assert contents["TPL"]["text"] == "Wrapped TPL: Body."
    assert contents["PRE_POST"]["text"] == "Body."
    # the need the template's output writes has the text written for it
    assert contents["MADE"]["text"] == "Its own body."


def test_a_text_no_template_could_make_is_marked(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A template that is missing or cannot be rendered leaves an empty text where the
    body was, unless the need's other option makes one: the render made that text too."""
    srcdir = _write(
        tmp_path / "broken",
        {
            "conf.py": CONF.format(name="broken", format="2a2"),
            "index.rst": """\
Broken
======

.. req:: No such template
   :id: MISSING
   :template: nowhere

   Body.

.. req:: A template that does not parse
   :id: SYNTAX
   :template: syntax

   Body.

.. req:: A body that does not parse
   :id: BODY
   :jinja_content:

   Body {{

.. req:: A body that does not parse, in a template that does
   :id: BODY_IN_TEMPLATE
   :jinja_content:
   :template: wrap

   Body {{

.. req:: A decoration that does not exist
   :id: DECORATION
   :pre_template: nowhere

   Body.
""",
            "needs_templates/syntax.need": "{% if %}",
            "needs_templates/wrap.need": "Wrapped {{ content }}\n",
        },
    )
    app, path = _build(make_app, srcdir)
    assert len(_warnings(app)) == 5
    assert _contents(path) == {
        "MISSING": {"text": "", "doctype": ".rst", "rendered": True},
        "SYNTAX": {"text": "", "doctype": ".rst", "rendered": True},
        "BODY": {"text": "", "doctype": ".rst", "rendered": True},
        # the other option made a text, from the body as written
        "BODY_IN_TEMPLATE": {
            "text": "Wrapped Body {{",
            "doctype": ".rst",
            "rendered": True,
        },
        "DECORATION": {"text": "Body.", "doctype": ".rst"},
    }


def test_a_need_a_template_directive_writes_is_not_marked(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The whole need is generated there, its text included, and that text is the need's
    own, whichever kind of template directive writes it."""
    pytest.importorskip("sphinx_ub_directives")
    srcdir = _write(
        tmp_path / "directives",
        {
            "conf.py": CONF.format(name="directives", format="2a2").replace(
                '["sphinx_needs"]', '["sphinx_needs", "sphinx_ub_directives"]'
            ),
            "ubproject.toml": """\
[parse]
ub_template_enabled = true

[parse.directive_templates.req-row]
template = "_templates/req_row.rst.j2"
argument = { required = true }
""",
            "_templates/req_row.rst.j2": (
                ".. req:: Row\n   :id: {{ argument }}\n\n   Body of {{ argument }}.\n"
            ),
            "needs_templates/wrap.need": "Wrapped {{ content }}\n",
            "index.rst": """\
Directives
==========

.. ub-template::

   {% for name in ["LOOP_1", "LOOP_2"] %}
   .. req:: {{ name }}
      :id: {{ name }}

      Body of {{ name }}.

   {% endfor %}

.. req-row:: ROW

.. req:: The control, a template of its own
   :id: OWN
   :template: wrap

   Body.
""",
        },
    )
    app, path = _build(make_app, srcdir)
    assert _warnings(app) == []
    assert _marks(path) == {
        "LOOP_1": False,
        "LOOP_2": False,
        "ROW": False,
        "OWN": True,
    }


def test_the_mark_goes_with_the_content(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """It is a key of ``content``: a file written without it has no mark, and one written
    without the source, whose template names or doctype are left out, has it."""
    for name, excluded, expected in (
        ("content", ["content"], None),
        (
            "rest",
            ["source", "template", "jinja_content", "doctype"],
            {"text": "Wrapped TPL: Body.", "rendered": True},
        ),
    ):
        conf = A_FILES["conf.py"] + f"needs_json_exclude_fields = {excluded!r}\n"
        _, path = _build(
            make_app, _write(tmp_path / name, {**A_FILES, "conf.py": conf})
        )
        records = json.loads(path.read_text(encoding="utf-8"))["needs"]
        (record,) = (r for r in records if r["id"] == "TPL")
        assert record.get("content") == expected, name


INNER = {
    "rst": """\
Inner
=====

.. req:: outer
   :id: OUT_J
   :jinja_content:

   Outer.

   .. req:: inner
      :id: IN_J

      Inner of {{ id }}: {{ 1 + 1 }}.
""",
    "md": """\
# Inner

````{req} outer
:id: OUT_J
:jinja_content:

Outer.

```{req} inner
:id: IN_J

Inner of {{ id }}: {{ 1 + 1 }}.
```
````
""",
}


@pytest.mark.parametrize("markup", ["rst", "md"])
def test_a_need_in_a_body_run_as_a_template_is_not_marked(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, markup: str
) -> None:
    """The text of the inner need is rendered with the outer one's body, before the inner
    need exists, and it is NOT marked, by the draft's rule (``v2a2-draft.md`` section 3.2,
    point 4), though on a MyST page its source names the lines of the need as written,
    where the body is not its text. In reStructuredText its source has no lines.

    Whoever widens ``content.rendered`` to such a need changes that rule and meets this
    test."""
    conf = CONF.format(name="inner", format="2a2")
    if markup == "md":
        pytest.importorskip("myst_parser")
        conf = conf.replace('["sphinx_needs"]', '["sphinx_needs", "myst_parser"]')
    srcdir = _write(
        tmp_path / "inner", {"conf.py": conf, f"index.{markup}": INNER[markup]}
    )
    app, path = _build(make_app, srcdir)
    assert _warnings(app) == []
    assert _marks(path) == {"OUT_J": True, "IN_J": False}
    assert _contents(path)["IN_J"]["text"] == "Inner of OUT_J: 2."
    records = json.loads(path.read_text(encoding="utf-8"))["needs"]
    (inner,) = (r for r in records if r["id"] == "IN_J")
    (page,) = inner["source"]
    if markup == "rst":
        assert not {"start_line", "end_line"} & set(page["physical"])
    else:
        written = INNER[markup].splitlines()[page["physical"]["start_line"] - 1]
        assert written == "```{req} inner"


def test_a_field_named_rendered_is_no_mark(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A project's own field of the name is a field: its value marks nothing, and
    excluding the name leaves the field out and keeps the mark."""
    conf = CONF.format(name="field", format="2a2") + (
        'needs_fields = {"rendered": {"schema": {"type": "boolean"}, "nullable": True}}\n'
    )
    files = {
        "index.rst": """\
Field
=====

.. req:: The field alone
   :id: FIELD
   :rendered: true

   Body.

.. req:: The mark alone
   :id: MARK
   :jinja_content:

   Body.
""",
    }
    marks = {"FIELD": False, "MARK": True}
    app, path = _build(make_app, _write(tmp_path / "field", {**files, "conf.py": conf}))
    assert _warnings(app) == []
    assert _marks(path) == marks
    records = json.loads(path.read_text(encoding="utf-8"))["needs"]
    assert {r["id"]: r["fields"].get("rendered") for r in records} == {
        "FIELD": True,
        "MARK": None,
    }

    conf += 'needs_json_exclude_fields = ["rendered"]\n'
    app, path = _build(
        make_app, _write(tmp_path / "excluded", {**files, "conf.py": conf})
    )
    assert _warnings(app) == []
    assert _marks(path) == marks
    records = json.loads(path.read_text(encoding="utf-8"))["needs"]
    assert not any("rendered" in r["fields"] for r in records)


def test_the_unreleased_draft_writes_and_reads_the_mark(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The mark is the "2a2" document's, which "2a3" takes unchanged."""
    a_files = {**A_FILES, "conf.py": A_FILES["conf.py"].replace("'2a2'", "'2a3'")}
    b_files = {
        "conf.py": CONF.format(name="b", format="2a3"),
        "index.rst": "B\n=\n\n.. needimport:: up.json\n",
    }
    with unreleased_draft():
        _, a_path = _build(make_app, _write(tmp_path / "a3", a_files))
        assert json.loads(a_path.read_text(encoding="utf-8"))["format_version"] == "2a3"
        assert _marks(a_path) == MARKS
        _, b_path = _build(make_app, _importer(tmp_path, "b3", a_path, b_files))
        assert _marks(b_path) == MARKS


# --- the importers and the chain ---------------------------------------------------

B_INDEX = """\
B
=

Section
-------

.. needimport:: up.json

.. needimport:: up.json
   :id_prefix: OWN_
   :ids: PLAIN,TPL
   :template: wrap

.. needimport:: up.json
   :id_prefix: DECO_
   :ids: PLAIN,TPL
   :pre_template: wrap
   :post_template: wrap

.. needimport:: up.json
   :id_prefix: DEF_
   :ids: PLAIN,TPL

.. needimport:: up.json
   :id_prefix: HIDDEN_
   :ids: PLAIN,TPL
   :hide:

.. req:: A need of b's own
   :id: B_OWN

   Body.

.. needextend:: TPL
   :status: closed

.. needextract::
   :filter: id in ["TPL", "PLAIN", "OWN_TPL"]
"""

B_FILES = {
    "conf.py": CONF.format(name="b", format="2a2")
    + """\
needs_fields = {"template": {"predicates": [
    ('id == "DEF_PLAIN" or id == "EXTDEF_PLAIN"', "wrap"),
]}}
needs_external_needs = [
    {"base_url": "http://a.example", "json_path": "up.json", "id_prefix": "EXT_"},
    {"base_url": "http://a.example", "json_path": "up.json", "id_prefix": "EXTDEF_"},
]
# the external needs are written too, to show what they hold
needs_builder_filter = ""
""",
    "index.rst": B_INDEX,
    "needs_templates/wrap.need": "Wrapped again {{ id }}: {{ content }}\n",
}

#: What ``b`` writes: a need as the record said, by either importer; one it renders again
#: with its own template, by an option or by a default, marked whatever the record said;
#: one it only decorates as the record said; and its own.
B_MARKS = {
    **MARKS,
    "OWN_PLAIN": True,
    "OWN_TPL": True,
    "DECO_PLAIN": False,
    "DECO_TPL": True,
    "DEF_PLAIN": True,
    "DEF_TPL": True,
    "HIDDEN_PLAIN": False,
    "HIDDEN_TPL": True,
    "B_OWN": False,
    **{f"EXT_{key}": marked for key, marked in MARKS.items()},
    **{f"EXTDEF_{key}": marked for key, marked in MARKS.items()},
    "EXTDEF_PLAIN": True,
}

C_FILES = {
    "conf.py": CONF.format(name="c", format="2a2"),
    "index.rst": "C\n=\n\n.. needimport:: up.json\n",
}


def test_the_mark_goes_through_a_chain_of_projects(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, a_json: Path
) -> None:
    b_app, b_json = _build(make_app, _importer(tmp_path, "b", a_json, B_FILES))
    assert _warnings(b_app) == []
    assert _marks(b_json) == B_MARKS
    contents = _contents(b_json)
    # what each route holds: the record's text, or b's rendering of it
    assert contents["TPL"]["text"] == "Wrapped TPL: Body."
    assert contents["OWN_PLAIN"]["text"] == "Wrapped again OWN_PLAIN: Plain body."
    assert contents["DEF_PLAIN"]["text"] == "Wrapped again DEF_PLAIN: Plain body."
    assert contents["DECO_PLAIN"]["text"] == "Plain body."
    assert contents["EXTDEF_PLAIN"]["text"] == "Wrapped again EXTDEF_PLAIN: Plain body."

    c_app, c_json = _build(make_app, _importer(tmp_path, "c", b_json, C_FILES))
    assert _warnings(c_app) == []
    assert _marks(c_json) == B_MARKS


def _reader(route: str) -> dict[str, str]:
    """The files of a project that reads ``up.json`` by ``route`` and writes what it
    holds, an external need too."""
    if route == "needimport":
        return C_FILES
    return {
        "conf.py": C_FILES["conf.py"]
        + 'needs_builder_filter = ""\nneeds_external_needs = '
        '[{"base_url": "http://a.example", "json_path": "up.json"}]\n',
        "index.rst": "C\n=\n",
    }


ROUTES = pytest.mark.parametrize("route", ["needimport", "external"])


@pytest.mark.parametrize("value", [False, 1, "yes", None, {"by": "x"}, [True]])
@ROUTES
def test_only_true_is_carried(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    a_json: Path,
    value: Any,
    route: str,
) -> None:
    """A file stating anything else is read as one stating nothing: nothing is
    reported, and the re-export has no key."""
    data = json.loads(a_json.read_text(encoding="utf-8"))
    data["needs"] = [r for r in data["needs"] if r["id"] in ("PLAIN", "TPL")]
    for record in data["needs"]:
        if record["id"] == "PLAIN":
            record["content"]["rendered"] = value
    stated = tmp_path / "stated.json"
    stated.write_text(json.dumps(data), encoding="utf-8")
    app, path = _build(make_app, _importer(tmp_path, "c", stated, _reader(route)))
    assert _warnings(app) == []
    assert _marks(path) == {"PLAIN": False, "TPL": True}


def _stated(tmp_path: Path, *records: dict[str, Any]) -> Path:
    """A draft file of ``records`` written by hand."""
    path = tmp_path / "by_hand.json"
    document = {
        "format_version": "2a2",
        "project": {"name": "hand", "version": "1.0"},
        "needs": [
            {"type": "req", "links": {}, **record, "fields": {"title": "T"} | fields}
            for record in records
            for fields in [record.get("fields", {})]
        ],
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


@ROUTES
def test_the_mark_alone_says_so(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, route: str
) -> None:
    """A draft record that names a template among its fields, which no writer of the draft
    does, is not marked by it; and the mark of an empty text, which a template that failed
    leaves, is kept as any other."""
    stated = _stated(
        tmp_path,
        {
            "id": "NAMES",
            "fields": {"template": "wrap", "jinja_content": True},
            "content": {"text": "x", "doctype": ".rst"},
        },
        {
            "id": "EMPTY",
            "content": {"text": "", "doctype": ".rst", "rendered": True},
        },
    )
    app, path = _build(make_app, _importer(tmp_path, "c", stated, _reader(route)))
    assert _warnings(app) == []
    assert _marks(path) == {"NAMES": False, "EMPTY": True}
    assert _contents(path)["NAMES"]["text"] == "x"
    assert _contents(path)["EMPTY"]["text"] == ""


def test_an_importers_own_template_that_is_missing_marks(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, a_json: Path
) -> None:
    """The importer's render that fails made the text as well: an empty one."""
    index = "C\n=\n\n.. needimport:: up.json\n   :ids: PLAIN\n   :template: nowhere\n"
    files = {**C_FILES, "index.rst": index}
    app, path = _build(make_app, _importer(tmp_path, "c", a_json, files))
    (warning,) = _warnings(app)
    assert "[needs.template_missing]" in warning
    assert _contents(path) == {
        "PLAIN": {"text": "", "doctype": ".rst", "rendered": True}
    }


@ROUTES
def test_nothing_is_derived_from_a_format_1_record(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, route: str
) -> None:
    """A format-1 record names the ``template`` and ``jinja_content`` that made its text;
    the need read from it is not marked."""
    a_files = {**A_FILES, "conf.py": A_FILES["conf.py"].replace("'2a2'", "1")}
    _, a_path = _build(make_app, _write(tmp_path / "a1", a_files))
    data = json.loads(a_path.read_text(encoding="utf-8"))
    needs = data["versions"][data["current_version"]]["needs"]
    assert needs["TPL"]["template"] == "wrap"
    assert needs["JINJA"]["jinja_content"] is True
    app, path = _build(make_app, _importer(tmp_path, "c", a_path, _reader(route)))
    assert _warnings(app) == []
    assert _marks(path) == dict.fromkeys(MARKS, False)


# --- the need ----------------------------------------------------------------------


def _all_text(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _all_text(item)
    elif isinstance(value, list):
        for item in value:
            yield from _all_text(item)


def test_the_mark_is_no_field_of_the_need(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, a_json: Path
) -> None:
    """An imported need carries it on its source alone: it is no key of the need, no name
    of a filter, no field of the schema, and nowhere in a format-1 file."""
    b_files = {**C_FILES, "conf.py": CONF.format(name="b", format=1)}
    app, path = _build(make_app, _importer(tmp_path, "b", a_json, b_files))
    assert _warnings(app) == []
    data = SphinxNeedsData(app.env)
    needs = data.get_needs_mutable()
    assert {
        key: need.source.upstream_content_rendered for key, need in needs.items()
    } == MARKS
    names = {"rendered", "content_rendered", "upstream_content_rendered"}
    for need in needs.values():
        assert not names & {*need, *need.filter_context(), *need.source.dict_repr}
    schema = data.get_schema()
    assert not any(schema.get_any_field(name) for name in names)
    written = json.loads(path.read_text(encoding="utf-8"))
    assert "versions" in written
    assert not names & set(_all_text(written))


def _need(content: NeedsContent, **source: Any) -> NeedItem:
    """A need of ``content`` whose source is given ``source``."""
    needs_info = {
        "id": "A",
        "type": "req",
        "title": "A",
        "status": None,
        "tags": [],
        "constraints": [],
        "collapse": False,
        "hide": False,
        "style": None,
        "layout": None,
        "arch": {},
        "sections": (),
        "signature": None,
        "has_dead_links": False,
        "has_forbidden_dead_links": False,
        "type_name": "Requirement",
        "type_prefix": "",
        "type_color": "",
        "type_style": "node",
        "external_css": "",
    }
    return NeedItem(
        core=needs_info,  # type: ignore[arg-type]
        extras={},
        links={"links": []},
        content=content,
        source=NeedItemSource.on_page("index") if not source else _source(**source),
        _validate=False,
    )


def _source(**source: Any) -> NeedItemSource:
    page = NeedItemSource.on_page("index")
    return NeedItemSource(page.hops, is_import=True, **source)


def test_a_copy_of_a_need_keeps_the_mark() -> None:
    """Every way a need, or its source, is copied; and two needs differing in it differ,
    not only in where they are written, so that an incremental build writes them anew."""
    content = NeedsContent(doctype=".rst", content="x")
    marked, plain = _need(content, upstream_content_rendered=True), _need(content)
    unmarked = _need(content, upstream_content_rendered=False)
    assert content_rendered(marked)
    assert not content_rendered(plain)
    assert not content_rendered(unmarked)
    for copied in (marked.copy(), marked._working_copy(), copy.deepcopy(marked)):
        assert content_rendered(copied)
        copied._set_placement_semantic(())
        assert content_rendered(copied)
    source = marked.source
    assert isinstance(source, NeedItemSource)
    assert source._with_hops(()).upstream_content_rendered is True
    assert marked != unmarked
    assert not marked._moved_only(unmarked)
    # a modified need is the same need
    extended = marked.copy()
    extended.add_modification(NeedModification(docname="index", lineno=1))
    assert content_rendered(extended)


def test_nothing_changes_the_options_once_the_text_is_made() -> None:
    """What the mark is read from: the need's ``template`` and ``jinja_content`` as they
    are when the file is written are those its text was made with. No ``needextend``, no
    dynamic function, no variant and no derive rule sets one, and no assignment does."""
    template = NeedsCoreFields["template"]
    for permission in ("allow_extend", "allow_df", "allow_variants"):
        assert not template.get(permission), permission
    # not a field a project declares, extends or gives a default
    assert not NeedsCoreFields["jinja_content"].get("add_to_field_schema")
    need = _need(NeedsContent(doctype=".rst", content="x"))
    for key in ("template", "jinja_content", "content"):
        with pytest.raises(KeyError, match="Cannot modify content key"):
            need[key] = "y"
        with pytest.raises(KeyError, match="Cannot modify content key"):
            need._set_resolved(key, "y")


@pytest.mark.parametrize("parallel", [1, 2], ids=["serial", "parallel"])
def test_the_mark_is_stored_with_the_need(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    a_json: Path,
    parallel: int,
) -> None:
    """A need read by a parallel reader is merged with its mark, a build that does not
    read its page writes the same marks, and one whose imported file changed in a mark alone
    reads the page again and writes the new one."""
    if parallel > 1 and not parallel_available:
        pytest.skip("parallel reading is not available")
    # enough documents that a parallel build reads them in parallel
    pages = [f"p{i}" for i in range(8)]
    files = {
        "conf.py": C_FILES["conf.py"],
        "index.rst": "C\n=\n\n.. toctree::\n\n   imp\n"
        + "".join(f"   {page}\n" for page in pages),
        "imp.rst": "Imp\n===\n\n.. needimport:: up.json\n",
        **{f"{page}.rst": f"{page}\n====\n\ntext\n" for page in pages},
    }
    srcdir = _importer(tmp_path, "c", a_json, files)
    _, path = _build(make_app, srcdir, parallel=parallel)
    assert _marks(path) == MARKS

    # another page changes, so that every Sphinx writes the file again (Sphinx 7 writes
    # none in a build with nothing to do)
    path.unlink()
    (srcdir / "p0.rst").write_text("p0\n====\n\nother text\n", encoding="utf-8")
    app, path = _build(make_app, srcdir, fresh=False, parallel=parallel)
    assert app.read_documents == ["p0"]  # type: ignore[attr-defined]
    assert _marks(path) == MARKS

    data = json.loads((srcdir / "up.json").read_text(encoding="utf-8"))
    for record in data["needs"]:
        if record["id"] == "TPL":
            del record["content"]["rendered"]
    (srcdir / "up.json").write_text(json.dumps(data), encoding="utf-8")
    app, path = _build(make_app, srcdir, fresh=False, parallel=parallel)
    assert app.read_documents == ["imp"]  # type: ignore[attr-defined]
    assert _marks(path) == {**MARKS, "TPL": False}
