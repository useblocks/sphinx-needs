"""Where ``needs-before-post-processing`` and ``needs-before-sealing`` fire.

An extension that writes into the needs at ``needs-before-post-processing`` writes into
the needs themselves, before every ``needextend``: its write stands where no
``needextend`` touches the field, and a document's ``needextend`` overrides it. A handler
of ``needs-before-sealing`` sees the needs after the ``needextend`` directives are
applied and the dynamic functions are resolved.
Both are emitted in the main process, so a ``-j 2`` build gives the same result.
A handler of either cannot set a derived field: it holds what its rule computes, and
the write raises ``KeyError``, which fails the build. Nor can it write a value of the
wrong type into a field: the write raises ``TypeError``, naming the field, the need and
the type the field's declaration expects, as it does for a link.
"""

import json
import os
import pickle
import re
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.application import Sphinx
from sphinx.errors import ExtensionError
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors
from sphinx.util.parallel import parallel_available

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import NeedLink
from sphinx_needs_testkit import build_warnings
from tests.util import PADDING, needs_by_id, serial_and_parallel

CONF = """\
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

extensions = ["sphinx_needs", "event_order_ext"]
needs_build_json = True
needs_fields = {"copied": {"schema": {"type": "string"}}}
"""

# what each handler saw of REQ_1, in the order they were called; written by the last of
# them. REQ_2 is written by the extension and touched by no needextend
EXTENSION = """\
import json
from pathlib import Path


def setup(app):
    seen = []

    def record(event, need):
        seen.append([event, need["status"], need["copied"]])

    def before_post_processing(app, needs):
        record("needs-before-post-processing", needs["REQ_1"])
        needs["REQ_1"]["status"] = "ext"
        needs["REQ_2"]["status"] = "ext"

    def before_sealing(app, needs):
        record("needs-before-sealing", needs["REQ_1"])
        Path(app.outdir, "seen.json").write_text(json.dumps(seen), encoding="utf-8")

    app.connect("needs-before-post-processing", before_post_processing)
    app.connect("needs-before-sealing", before_sealing)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
"""

INDEX = """\
Index
=====

.. toctree::

   a

.. req:: One
   :id: REQ_1
   :status: open
   :copied: [[copy("id")]]

.. req:: Two
   :id: REQ_2
"""

A = """\
A
=

.. needextend:: REQ_1
   :status: user
"""


@pytest.mark.parametrize(
    "test_app",
    serial_and_parallel(
        [
            (Path("conf.py"), CONF),
            (Path("event_order_ext.py"), EXTENSION),
            (Path("index.rst"), INDEX),
            (Path("a.rst"), A),
        ]
    ),
    indirect=True,
)
def test_needextend_overrides_an_extension_and_is_seen_at_sealing(test_app: Sphinx):
    """The extension writes into the needs first, the ``needextend`` wins, sealing sees it.

    M5 and M6 move one emit across ``extend_needs_data``; MR1 hands the first handler a
    copy, which only ``REQ_2`` shows; MR2 emits ``needs-before-sealing`` before the
    dynamic functions are resolved, which only ``copied`` shows.
    """
    app = test_app
    app.build()
    assert build_warnings(app) == []

    needs = needs_by_id(app)
    assert needs["REQ_1"]["status"] == "user"
    assert needs["REQ_1"]["modifications"] == 1
    assert needs["REQ_1"]["copied"] == "REQ_1"
    assert needs["REQ_2"]["status"] == "ext"
    assert needs["REQ_2"]["modifications"] == 0

    seen = json.loads(Path(app.outdir, "seen.json").read_text(encoding="utf-8"))
    assert seen == [
        ["needs-before-post-processing", "open", None],
        ["needs-before-sealing", "user", "REQ_1"],
    ]


DERIVED_CONF = """\
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

extensions = ["sphinx_needs", "{extension}"]
needs_fields = {
    "plain": {"schema": {"type": "string"}, "nullable": True},
    "copied": {
        "schema": {"type": "string"},
        "derive": {"kind": "copy", "field": "title"},
    },
}
"""

DERIVED_INDEX = """\
Index
=====

.. req:: One
   :id: REQ_1
"""


def _writing_extension(event: str, field: str) -> str:
    """An extension whose ``event`` handler writes ``field`` of ``REQ_1``."""
    return (
        "def setup(app):\n"
        "    def write(app, needs):\n"
        f"        needs['REQ_1'][{field!r}] = 'ext'\n"
        "\n"
        f"    app.connect({event!r}, write)\n"
        "    return {'parallel_read_safe': True, 'parallel_write_safe': True}\n"
    )


def _derived_write_project(event: str, field: str) -> dict[str, Any]:
    # a module of its own for each project: an extension module is imported once
    extension = f"write_{field}_{event.replace('-', '_')}"
    return {
        "buildername": "needs",
        "files": [
            (Path("conf.py"), DERIVED_CONF.replace("{extension}", extension)),
            (Path(f"{extension}.py"), _writing_extension(event, field)),
            (Path("index.rst"), DERIVED_INDEX),
        ],
    }


EVENTS = ("needs-before-post-processing", "needs-before-sealing")


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(_derived_write_project(event, "copied"), id=event)
        for event in EVENTS
    ],
    indirect=True,
)
def test_an_extension_cannot_set_a_derived_field(test_app: Sphinx):
    """A handler of either event writing a derived field fails the build, the field
    named: before post-processing the rule would overwrite the value, before sealing
    it would keep it."""
    app = test_app
    with pytest.raises(ExtensionError) as excinfo:
        app.build()
    cause = excinfo.value.__cause__
    assert isinstance(cause, KeyError)
    assert cause.args == (
        "Cannot set derived field 'copied' in NeedItem: its value is computed by its "
        "derive rule.",
    )


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(_derived_write_project(event, "plain"), id=event)
        for event in EVENTS
    ],
    indirect=True,
)
def test_an_extension_sets_a_field_without_a_rule(test_app: Sphinx):
    """The same handler writing a field without a rule sets it; every need of the build
    refuses a write to the derived field, with the schema's one set of names."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    needs = needs_by_id(app)
    assert needs["REQ_1"]["plain"] == "ext"
    assert needs["REQ_1"]["copied"] == "One"

    data = SphinxNeedsData(app.env)
    need = data.get_needs_view()["REQ_1"]
    assert need._derived is data.get_schema().derived_names
    with pytest.raises(KeyError, match=r"Cannot set derived field 'copied'"):
        need["copied"] = "other"


TYPED_CONF = """\
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

extensions = ["sphinx_needs", "{extension}"]
needs_build_json = True
needs_fields = {
    "refs": {"schema": {"type": "array", "items": {"type": "string"}}},
    "count": {"schema": {"type": "integer"}},
    "ratio": {"schema": {"type": "number"}},
    "label": {"schema": {"type": "string"}},
    "kept": {"schema": {"type": "string"}, "nullable": False, "default": "k"},
    "soft": {"schema": {"type": "string"}},
}
# a need of type req without a value for soft fails at a severity below violation
needs_types = {"req": {"fields": {"soft": {"nullable": False, "severity": "warning"}}}}
"""

# the issue's input (#2124): a needextend appending to the field the extension writes
TYPED_INDEX = """\
Index
=====

.. req:: One
   :id: REQ_1
   :soft: s

.. needextend:: REQ_1
   :+refs: a
"""


def _typed_write_project(event: str, case: str, field: str, value: str) -> dict:
    """A project whose extension's ``event`` handler runs ``needs['REQ_1'][field] =
    <value>``, ``value`` the Python source of the value."""
    # a module of its own for each project: an extension module is imported once
    extension = f"typed_{case.replace('-', '_')}_{event.replace('-', '_')}"
    source = (
        "from sphinx_needs.need_item import NeedLink\n"
        "\n"
        "\n"
        "def setup(app):\n"
        "    def write(app, needs):\n"
        f"        needs['REQ_1'][{field!r}] = {value}\n"
        "\n"
        f"    app.connect({event!r}, write)\n"
        "    return {'parallel_read_safe': True, 'parallel_write_safe': True}\n"
    )
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), TYPED_CONF.replace("{extension}", extension)),
            (Path(f"{extension}.py"), source),
            (Path("index.rst"), TYPED_INDEX),
        ],
    }


#: (case, field, the value's Python source, the refusal's message)
WRONG_TYPED = [
    (
        # the issue's exact write: before the check, the needextend's ``:+refs: a``
        # ended the build with a TypeError in needextend.py
        "int-into-string-array",
        "refs",
        "5",
        "Value for field 'refs' of need 'REQ_1' must be a list of strings or None, "
        "not int 5.",
    ),
    (
        "int-items-into-string-array",
        "refs",
        "['a', 1]",
        "Value for field 'refs' of need 'REQ_1' must be a list of strings or None, "
        "not list ['a', 1].",
    ),
    (
        "tuple-into-array",
        "refs",
        "('a',)",
        "Value for field 'refs' of need 'REQ_1' must be a list of strings or None, "
        "not tuple ('a',).",
    ),
    (
        "need-links-into-string-array",
        "refs",
        "[NeedLink(id='X')]",
        "Value for field 'refs' of need 'REQ_1' must be a list of strings or None, "
        f"not list {[NeedLink(id='X')]!r}.",
    ),
    (
        "str-into-tags",
        "tags",
        "'a,b'",
        "Value for field 'tags' of need 'REQ_1' must be a list of strings, "
        "not str 'a,b'.",
    ),
    (
        "bool-into-integer",
        "count",
        "True",
        "Value for field 'count' of need 'REQ_1' must be an integer or None, "
        "not bool True.",
    ),
    (
        "bool-into-number",
        "ratio",
        "False",
        "Value for field 'ratio' of need 'REQ_1' must be a number or None, "
        "not bool False.",
    ),
    (
        "str-into-boolean",
        "collapse",
        "'yes'",
        "Value for field 'collapse' of need 'REQ_1' must be a boolean, not str 'yes'.",
    ),
    (
        "int-into-string",
        "status",
        "1",
        "Value for field 'status' of need 'REQ_1' must be a string or None, not int 1.",
    ),
    (
        "none-into-non-nullable",
        "kept",
        "None",
        "Value for field 'kept' of need 'REQ_1' must be a string, not NoneType None.",
    ),
]


@pytest.mark.parametrize(
    ("test_app", "message"),
    [
        pytest.param(
            _typed_write_project(event, case, field, value),
            message,
            id=f"{event}-{case}",
        )
        for event in EVENTS
        for case, field, value, message in WRONG_TYPED
    ],
    indirect=["test_app"],
)
def test_an_extension_cannot_write_a_wrong_typed_field(test_app: Sphinx, message: str):
    """A handler of either event writing a value its field's declaration refuses fails
    the build at the write, as a wrong-typed link does: Sphinx names the extension's
    handler, and the cause is a ``TypeError`` naming the field, the need, the type
    expected and the value. Before, the value was kept, and the issue's
    ``:+refs: a`` then ended the build in the ``needextend`` (#2124)."""
    app = test_app
    with pytest.raises(ExtensionError) as excinfo:
        app.build()
    cause = excinfo.value.__cause__
    assert isinstance(cause, TypeError)
    assert cause.args == (message,)
    # the handler Sphinx names is the extension's, not sphinx-needs' own
    assert re.search(r"Handler <function setup\.<locals>\.write ", str(excinfo.value))
    # raised at the write, never in the needextend
    files = [
        Path(frame.filename).name for frame in traceback.extract_tb(cause.__traceback__)
    ]
    assert files[-1] == "need_item.py"
    assert "needextend.py" not in files


#: (case, field, the value's Python source, the value the needs.json holds)
WELL_TYPED = [
    ("none-into-nullable", "label", "None", None),
    ("list-of-strings", "tags", "['x']", ["x"]),
    ("int-into-integer", "count", "3", 3),
    # stored as written: an integer, where an authored ``:ratio: 3`` is 3.0
    ("int-into-number", "ratio", "3", 3),
    ("float-into-number", "ratio", "2.5", 2.5),
    # a value, never parsed: the text as written
    ("function-text-into-string", "label", "'[[copy(\"id\")]]'", '[[copy("id")]]'),
    ("empty-list-into-tags", "tags", "[]", []),
]


@pytest.mark.parametrize(
    ("test_app", "expected"),
    [
        pytest.param(
            _typed_write_project(event, case, field, value),
            (field, stored),
            id=f"{event}-{case}",
        )
        for event in EVENTS
        for case, field, value, stored in WELL_TYPED
    ],
    indirect=["test_app"],
)
def test_an_extension_writes_a_well_typed_field(
    test_app: Sphinx, expected: tuple[str, Any]
):
    """A value of the field's type is kept as written: ``None`` where the field is
    nullable, an integer in a ``number`` field (not converted), the text of a dynamic
    function (not parsed)."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    field, stored = expected
    value = needs_by_id(app)["REQ_1"][field]
    assert value == stored
    assert type(value) is type(stored)


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            _typed_write_project(event, "none-below-violation", "soft", "None"),
            id=event,
        )
        for event in EVENTS
    ],
    indirect=True,
)
def test_an_extension_writes_none_into_a_field_failing_below_violation(
    test_app: Sphinx,
):
    """``None`` is taken in a field that is not nullable at a severity below
    ``violation``: a need may hold it, and the schema validation reports it at that
    severity, as for a need written without a value."""
    app = test_app
    app.build()
    warnings = build_warnings(app)
    assert len(warnings) == 1
    assert "Field 'soft' is not nullable" in warnings[0]
    assert "[sn_schema_warning.field_fail]" in warnings[0]
    assert needs_by_id(app)["REQ_1"]["soft"] is None


API_EXAMPLE = """\
def default_status(app, needs):
    for need in needs.values():
        if need["type"] == "req" and not need["status"]:
            need["status"] = "draft"


def setup(app):
    app.connect("needs-before-post-processing", default_status)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), TYPED_CONF.replace("{extension}", "api_example")),
                (Path("api_example.py"), API_EXAMPLE),
                (Path("index.rst"), TYPED_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_the_documented_example_writes_a_well_typed_field(test_app: Sphinx):
    """The example of the events in ``docs/api.rst`` passes the check."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    assert needs_by_id(app)["REQ_1"]["status"] == "draft"


RETYPED_CONF = """\
from pathlib import Path

extensions = ["sphinx_needs"]


def setup(app):
    from sphinx_needs.api import add_field

    # an extension's declaration, which no configuration value records: changing it
    # reads no document again
    kind = Path(__file__).with_name("kind.txt").read_text(encoding="utf-8").strip()
    add_field("x", description="x", schema={"type": kind}, nullable=True)

    def write(app, needs):
        needs["REQ_1"]["x"] = "text"

    app.connect("needs-before-post-processing", write)

    if Path(__file__).with_name("early.txt").exists():
        # the view asked for before any document is read: the needs are
        # post-processed then, the needs kept from the first build as they are
        def view(app, env, docnames):
            from sphinx_needs.data import SphinxNeedsData

            SphinxNeedsData(env).get_needs_view()

        app.connect("env-before-read-docs", view, priority=900)
"""

RETYPED_PAGES = {
    "index.rst": "Index\n=====\n\n.. toctree::\n\n   a\n   b\n",
    "a.rst": "A\n=\n\n.. req:: One\n   :id: REQ_1\n",
    "b.rst": "B\n=\n\nProse.\n",
}


def _read_documents(app: SphinxTestApp) -> list[str]:
    """The documents the build read, from its ``reading sources`` lines."""
    status = strip_colors(app._status.getvalue())
    return re.findall(r"reading sources\.\.\. \[\s*\d+%\] (\S+)", status)


@pytest.mark.parametrize("early", [False, True], ids=["in-the-write-phase", "early"])
def test_a_stored_need_checks_against_this_builds_schema(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, early: bool
):
    """A need kept from an earlier build, its document not read again, is checked
    against the field declarations of the build in progress, not the ones it was
    created with: here the extension's field ``x`` changes from a string to an
    integer between two builds, and the same write is taken, then refused. So it is
    when the needs are post-processed before any document is read (``early``): the
    working copy is pointed at this build's fields, the stored need not yet."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(RETYPED_CONF, encoding="utf-8")
    for name, text in RETYPED_PAGES.items():
        (srcdir / name).write_text(text, encoding="utf-8")
    (srcdir / "kind.txt").write_text("string", encoding="utf-8")

    app = make_app("html", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        assert build_warnings(app) == []
        assert SphinxNeedsData(app.env).get_needs_view()["REQ_1"]["x"] == "text"
    finally:
        app.cleanup()

    (srcdir / "kind.txt").write_text("integer", encoding="utf-8")
    if early:
        (srcdir / "early.txt").write_text("", encoding="utf-8")
    # only b.rst is read again: REQ_1 is the need the first build stored
    b = srcdir / "b.rst"
    b.write_text(RETYPED_PAGES["b.rst"] + "\nMore prose.\n", encoding="utf-8")
    later = b.stat().st_mtime + 10
    os.utime(b, (later, later))

    app = make_app("html", srcdir=srcdir, freshenv=False)
    try:
        with pytest.raises(ExtensionError) as excinfo:
            app.build()
        assert _read_documents(app) == ([] if early else ["b"])
    finally:
        app.cleanup()
    cause = excinfo.value.__cause__
    assert isinstance(cause, TypeError)
    assert cause.args == (
        "Value for field 'x' of need 'REQ_1' must be an integer or None, "
        "not str 'text'.",
    )


PRIVATE_WRITE_INDEX = """\
Index
=====

.. req:: One
   :id: REQ_1

.. needextend:: REQ_1
   :+refs: [[copy("id")]]
"""

PRIVATE_WRITE_EXTENSION = """\
def setup(app):
    def write(app, needs):
        # private, and unchecked: past the public door
        needs["REQ_1"]._extras["refs"] = 5

    app.connect("needs-before-post-processing", write)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), TYPED_CONF.replace("{extension}", "private_write")),
                (Path("private_write.py"), PRIVATE_WRITE_EXTENSION),
                (Path("index.rst"), PRIVATE_WRITE_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_a_needextend_names_the_value_it_cannot_append_to(test_app: Sphinx):
    """A wrong-typed value written past ``need[key] = value`` (into the need's private
    data) still ends the build in the ``needextend``, which now names the value it
    found, where it named the value it appended."""
    app = test_app
    with pytest.raises(ExtensionError) as excinfo:
        app.build()
    cause = excinfo.value.__cause__
    assert isinstance(cause, RuntimeError)
    assert cause.args == (
        "Cannot append to field 'refs' of need 'REQ_1', which holds int 5: only a "
        "string, a list or None can be appended to.",
    )


PLAIN_CONF = """\
extensions = ["sphinx_needs"]
needs_fields = {"x": {"schema": {"type": "string"}}}
"""


def _pickled_needs_hold_the_pickled_schema(doctreedir: Path) -> None:
    """Every need of the pickled environment holds the fields of its type in the
    environment's own schema, the one schema the pickle holds."""
    env = pickle.loads((doctreedir / "environment.pickle").read_bytes())
    schema = env._needs_schema
    needs = SphinxNeedsData(env)._stored_needs
    assert needs
    for need in needs.values():
        assert need._fields is schema.for_type(need["type"]), need["id"]


def test_the_needs_kept_from_an_earlier_build_hold_this_builds_schema(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A need whose document is not read again is pointed at the schema of the build
    that keeps it, so the pickled environment holds that one schema, not one more for
    each earlier build whose needs it keeps."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(PLAIN_CONF, encoding="utf-8")
    for name, text in RETYPED_PAGES.items():
        (srcdir / name).write_text(text, encoding="utf-8")
    app = make_app("html", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        assert build_warnings(app) == []
    finally:
        app.cleanup()

    b = srcdir / "b.rst"
    b.write_text(RETYPED_PAGES["b.rst"] + "\nMore prose.\n", encoding="utf-8")
    later = b.stat().st_mtime + 10
    os.utime(b, (later, later))
    app = make_app("html", srcdir=srcdir, freshenv=False)
    try:
        app.build()
        assert build_warnings(app) == []
        assert _read_documents(app) == ["b"]
        _pickled_needs_hold_the_pickled_schema(Path(app.doctreedir))
    finally:
        app.cleanup()


@pytest.mark.skipif(not parallel_available, reason="Parallel execution not supported")
def test_the_needs_a_parallel_build_merges_hold_its_schema(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A need read by a parallel worker is pointed at the main process's schema, not
    the worker's copy of it."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(PLAIN_CONF, encoding="utf-8")
    for name, text in [*RETYPED_PAGES.items(), *PADDING]:
        (srcdir / name).write_text(text, encoding="utf-8")
    app = make_app("html", srcdir=srcdir, freshenv=True, parallel=2)
    try:
        app.build()
        assert build_warnings(app) == []
        _pickled_needs_hold_the_pickled_schema(Path(app.doctreedir))
    finally:
        app.cleanup()


#: every core field with a schema that ``need[key] = value`` can write, each of which
#: it checks; the others (the content keys) are closed to every write
CHECKED_CORE_FIELDS = (
    "status",
    "tags",
    "title",
    "style",
    "layout",
    "collapse",
    "hide",
    "constraints",
)


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), TYPED_CONF.replace("{extension}", "api_example")),
                (Path("api_example.py"), API_EXAMPLE),
                (Path("index.rst"), TYPED_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_the_stored_needs_check_field_types(test_app: Sphinx):
    """The needs ``get_needs_mutable()`` hands out after the build are checked too, for
    every core field with a schema that a write can reach and every extra field; a
    content key with a schema is refused as closed, as before, whatever the value; a
    core field without a schema (``signature``) is not checked."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    data = SphinxNeedsData(app.env)
    need = data.get_needs_mutable()["REQ_1"]
    checked, closed = [], []
    for field in data.get_schema().for_type("req").iter_core_fields():
        try:
            need[field.name] = object()
        except TypeError as exc:
            assert str(exc).startswith(f"Value for field '{field.name}' of need")
            checked.append(field.name)
        except KeyError as exc:
            assert exc.args == (
                f"Cannot modify content key {field.name!r} in NeedItem.",
            )
            closed.append(field.name)
    assert sorted(checked) == sorted(CHECKED_CORE_FIELDS)
    assert sorted(closed) == ["post_template", "pre_template", "template"]
    for key in ("refs", "count", "label"):
        with pytest.raises(TypeError, match=rf"^Value for field '{key}' of need"):
            need[key] = object()
    need["signature"] = 5
    assert need["signature"] == 5


#: ``x`` a nullable string, which the need type ``spec`` makes not nullable
OVERLAY_CONF = """\
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

extensions = ["sphinx_needs", "{extension}"]
needs_build_json = True
needs_fields = {"x": {"schema": {"type": "string"}, "nullable": True}}
needs_types = {"spec": {"fields": {"x": {"nullable": False, "default": "d"}}}}
"""

OVERLAY_INDEX = """\
Index
=====

.. req:: One
   :id: REQ_1

.. spec:: Two
   :id: SPEC_1
"""


def _overlay_project(need_id: str) -> dict:
    extension = f"overlay_{need_id.lower()}"
    source = (
        "def setup(app):\n"
        "    def write(app, needs):\n"
        f"        needs[{need_id!r}]['x'] = None\n"
        "\n"
        "    app.connect('needs-before-post-processing', write)\n"
        "    return {'parallel_read_safe': True, 'parallel_write_safe': True}\n"
    )
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), OVERLAY_CONF.replace("{extension}", extension)),
            (Path(f"{extension}.py"), source),
            (Path("index.rst"), OVERLAY_INDEX),
        ],
    }


@pytest.mark.parametrize(
    "test_app", [_overlay_project("REQ_1")], indirect=True, ids=["req"]
)
def test_a_write_is_checked_against_its_needs_type_allowing(test_app: Sphinx):
    """``None`` into ``x`` of a need of a type that keeps it nullable is taken."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    assert needs_by_id(app)["REQ_1"]["x"] is None


@pytest.mark.parametrize(
    "test_app", [_overlay_project("SPEC_1")], indirect=True, ids=["spec"]
)
def test_a_write_is_checked_against_its_needs_type_refusing(test_app: Sphinx):
    """``None`` into ``x`` of a need of the type that makes ``x`` not nullable is
    refused: the need's own type's declaration is the one checked, not the field as
    every type shares it (which admits ``None``)."""
    app = test_app
    with pytest.raises(ExtensionError) as excinfo:
        app.build()
    cause = excinfo.value.__cause__
    assert isinstance(cause, TypeError)
    assert cause.args == (
        "Value for field 'x' of need 'SPEC_1' must be a string, not NoneType None.",
    )


EXTENDED_RETYPED_CONF = """\
import json
from pathlib import Path

extensions = ["sphinx_needs"]


def setup(app):
    from sphinx_needs.api import add_field

    # an extension's declaration, which no configuration value records: changing it
    # reads no document again
    schema = json.loads(Path(__file__).with_name("kind.json").read_text("utf-8"))
    add_field("x", description="x", schema=schema, nullable=True)
"""

STRINGS = '{"type": "array", "items": {"type": "string"}}'
INTEGERS = '{"type": "array", "items": {"type": "integer"}}'


@pytest.mark.parametrize(
    ("kinds", "need_option", "extend_option", "value", "message"),
    [
        pytest.param(
            ('{"type": "string"}', '{"type": "integer"}'),
            "",
            ":x: text",
            "text",
            '"text" is not of type "integer"',
            id="replace",
        ),
        pytest.param(
            (STRINGS, INTEGERS),
            "",
            ":+x: 1",
            ["1"],
            '"1" is not of type "integer"',
            id="append-list",
        ),
        pytest.param(
            ('{"type": "string"}', '{"type": "integer"}'),
            "",
            ":+x: more",
            "more",
            '"more" is not of type "integer"',
            id="append-string-to-empty",
        ),
        pytest.param(
            ('{"type": "string"}', '{"type": "integer"}'),
            "   :x: a\n",
            ":+x: more",
            "a more",
            '"a more" is not of type "integer"',
            id="append-string",
        ),
    ],
)
def test_a_needextend_kept_from_an_earlier_build_is_not_refused(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    kinds: tuple[str, str],
    need_option: str,
    extend_option: str,
    value: object,
    message: str,
):
    """A ``needextend`` in a document not read again keeps the value its field's
    declaration converted when the document was read; the field's declaration
    changes type in code between two builds. The extend still applies, and the schema
    validation reports the value, as before the type check: ``need[key] = value``
    refuses an extension's write, not sphinx-needs' own (no traceback)."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(EXTENDED_RETYPED_CONF, encoding="utf-8")
    pages = {
        **RETYPED_PAGES,
        "a.rst": RETYPED_PAGES["a.rst"]
        + need_option
        + f"\n.. needextend:: REQ_1\n   {extend_option}\n",
    }
    for name, text in pages.items():
        (srcdir / name).write_text(text, encoding="utf-8")
    (srcdir / "kind.json").write_text(kinds[0], encoding="utf-8")

    app = make_app("html", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        assert build_warnings(app) == []
    finally:
        app.cleanup()

    (srcdir / "kind.json").write_text(kinds[1], encoding="utf-8")
    b = srcdir / "b.rst"
    b.write_text(pages["b.rst"] + "\nMore prose.\n", encoding="utf-8")
    later = b.stat().st_mtime + 10
    os.utime(b, (later, later))

    app = make_app("html", srcdir=srcdir, freshenv=False)
    try:
        app.build()
        assert _read_documents(app) == ["b"]
        warnings = build_warnings(app)
        assert SphinxNeedsData(app.env).get_needs_view()["REQ_1"]["x"] == value
    finally:
        app.cleanup()
    assert len(warnings) == 1
    assert "Need path:      REQ_1" in warnings[0]
    assert f"Schema message: {message} [sn_schema_violation.field_fail]" in warnings[0]
