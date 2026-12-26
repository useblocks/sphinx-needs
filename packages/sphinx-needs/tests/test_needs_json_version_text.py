"""The project's ``version`` is written to ``needs.json`` as text.

Sphinx keeps a ``version`` that ``conf.py`` sets to something other than text -- a number
such as ``1.0``, or ``None`` -- and only warns about its type. The file states it as text
all the same, in ``current_version`` and as the key of the version it names, so that the
file reads back with no version asked for: ``None`` as ``""`` (as an unset ``version``),
anything else as ``str(value)``. A project whose ``version`` is text, or unset, writes the
file it always did.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from sphinx_needs_testkit import build_warnings
from ub_needs_exchange import parse

INDEX = """\
Test
====

.. req:: A need
   :id: REQ_1
"""


def _conf(version_line: str, extra: str = "") -> str:
    return (
        'extensions = ["sphinx_needs"]\n'
        'project = "demo"\n'
        "needs_reproducible_json = True\n"
        f"{version_line}\n{extra}"
    )


def _project(version_line: str, extra: str = "") -> list[tuple[Path, str]]:
    return [(Path("conf.py"), _conf(version_line, extra)), (Path("index.rst"), INDEX)]


def _other_warnings(app) -> list[str]:
    """The build's warnings, less Sphinx's own about the type of ``version``: Sphinx gives
    that one no warning type, so it is told apart by the config value it names."""
    return [w for w in build_warnings(app) if "config value `version'" not in w]


def _is_draft_note(warning: str) -> bool:
    """The note every build in a draft format gives, that the format is experimental."""
    return "[needs.beta]" in warning and "is experimental" in warning


# (the line in conf.py, the version's name in the file)
NOT_TEXT = [
    pytest.param("version = 1.0", "1.0", id="float"),
    pytest.param("version = 1", "1", id="int"),
    pytest.param("version = None", "", id="none"),
    # a number that is false is written as its text all the same, not as an unset version
    pytest.param("version = 0", "0", id="zero"),
    pytest.param("version = True", "True", id="bool"),
    # its ``repr`` is not its ``str``: the text is ``str``'s
    pytest.param(
        'import decimal\nversion = decimal.Decimal("1.0")', "1.0", id="decimal"
    ),
]


def _assert_written_as_text(text: str, name: str) -> None:
    data = json.loads(text)
    assert isinstance(data["current_version"], str)
    assert data["current_version"] == name
    assert list(data["versions"]) == [name]
    # one version, written once: a JSON object may repeat a key, which `json.loads`
    # would hide by keeping the last
    assert text.count('"needs_amount"') == 1
    version = parse(text).select_version(None)
    assert version.name == name
    assert [record.key for record in version.records()] == ["REQ_1"]


@pytest.mark.parametrize(
    ("test_app", "name"),
    [
        pytest.param(
            {"buildername": "needs", "files": _project(*p.values[:1])},
            p.values[1],
            id=p.id,
        )
        for p in NOT_TEXT
    ],
    indirect=["test_app"],
)
def test_a_version_that_is_not_text_is_written_as_text(test_app, name):
    app = test_app
    app.build()
    assert _other_warnings(app) == []
    _assert_written_as_text(
        Path(app.outdir, "needs.json").read_text(encoding="utf-8"), name
    )


@pytest.mark.parametrize(
    ("test_app", "name"),
    [
        pytest.param(
            {"buildername": "needs_id", "files": _project(*p.values[:1])},
            p.values[1],
            id=p.id,
        )
        for p in NOT_TEXT
    ],
    indirect=["test_app"],
)
def test_the_per_id_builder_writes_the_version_as_text(test_app, name):
    app = test_app
    app.build()
    assert _other_warnings(app) == []
    _assert_written_as_text(
        Path(app.outdir, "needs_id", "REQ_1.json").read_text(encoding="utf-8"), name
    )


@pytest.mark.parametrize(
    ("test_app", "name"),
    [
        pytest.param(
            {"buildername": "needs", "files": _project(*p.values[:1])},
            p.values[1],
            id=p.id,
        )
        for p in NOT_TEXT
    ],
    indirect=["test_app"],
)
def test_a_second_build_onto_the_first_s_file_holds_the_version_once(
    test_app, make_app, name
):
    """``needs_file`` names the first build's file: its version's key is text, so the
    second build's version is the same text, replacing it rather than added beside it."""
    first = test_app
    first.build()
    shutil.copy(Path(first.outdir, "needs.json"), Path(first.srcdir, "history.json"))
    # the first application's node classes, directives and roles out of docutils, so
    # the second registers its own without a warning (the fixture's teardown repeats it)
    first.cleanup()

    second = make_app(
        buildername="needs",
        srcdir=first.srcdir,
        builddir=Path(first.srcdir).parent / "second_build",
        confoverrides={"needs_file": "history.json"},
    )
    second.build()
    assert _other_warnings(second) == []
    _assert_written_as_text(
        Path(second.outdir, "needs.json").read_text(encoding="utf-8"), name
    )


@pytest.mark.parametrize(
    ("test_app", "name"),
    [
        pytest.param(
            {
                "buildername": "needs",
                "files": _project(
                    *p.values[:1], extra='needs_json_format_version = "2a2"\n'
                ),
            },
            p.values[1],
            id=p.id,
        )
        for p in NOT_TEXT
    ],
    indirect=["test_app"],
)
def test_the_draft_writes_the_project_version_as_text(test_app, name):
    app = test_app
    app.build()
    assert [w for w in _other_warnings(app) if not _is_draft_note(w)] == []
    text = Path(app.outdir, "needs.json").read_text(encoding="utf-8")
    assert json.loads(text)["project"]["version"] == name
    version = parse(text).select_version(None, drafts=("2a2",))
    assert version.name == name
    # a version that is not text is reported (``project_invalid``) and read as absent
    assert [d.code for d in version.diagnostics] == []


# (the line in conf.py, the version's name in the file)
TEXT_OR_UNSET = [
    pytest.param('version = "1.0"', "1.0", id="text"),
    # a capital letter and a trailing blank: text is written as it is, never folded
    # or stripped
    pytest.param('version = "Release 2.0 "', "Release 2.0 ", id="text-as-is"),
    pytest.param("", "", id="unset"),
]

# (the route's id, its builder, the extra conf.py lines, the file it writes, the bytes
# that name the version in it)
ROUTES = [
    (
        "needs",
        "needs",
        "",
        ("needs.json",),
        ['"current_version": "{0}"', '"versions": {{"{0}": {{'],
    ),
    (
        "per-id",
        "needs_id",
        "",
        ("needs_id", "REQ_1.json"),
        ['"current_version": "{0}"', '"versions": {{"{0}": {{'],
    ),
    (
        "draft",
        "needs",
        'needs_json_format_version = "2a2"\n',
        ("needs.json",),
        ['"project": {{"name": "demo", "version": "{0}"}}'],
    ),
]


@pytest.mark.parametrize(
    ("test_app", "path", "pinned"),
    [
        pytest.param(
            {"buildername": builder, "files": _project(*v.values[:1], extra=extra)},
            path,
            [fragment.format(v.values[1]) for fragment in fragments],
            id=f"{v.id}-{route}",
        )
        for v in TEXT_OR_UNSET
        for route, builder, extra, path, fragments in ROUTES
    ],
    indirect=["test_app"],
)
def test_a_text_or_unset_version_is_written_as_before(test_app, path, pinned):
    """The control: the bytes that name the version, as they always were, on each route
    (on the ``needs`` route the whole file is pinned too, by
    ``test_needs_builder.py::test_doc_needs_builder_reproducible``'s snapshot for
    ``"1.0"`` and ``…::test_doc_needs_builder_empty`` for unset)."""
    app = test_app
    app.build()
    assert [w for w in build_warnings(app) if not _is_draft_note(w)] == []
    text = Path(app.outdir, *path).read_text(encoding="utf-8")
    for fragment in pinned:
        assert fragment in text


#: A ``conf.py`` that writes a file of its own with the project's ``NeedsList``, as the
#: documentation's own ``conf.py`` writes the tutorial's, handing the writer's methods
#: the ``version`` it sets -- here a number -- as it is.
OWN_WRITER = """\
from pathlib import Path

from sphinx_needs.api import generate_need
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.needsfile import NeedsList


def write_own_needs(app, _env, _docnames):
    writer = NeedsList(app.env, outdir=app.outdir, confdir=app.confdir)
    writer.update_or_add_version(version)
    for i in (1, 2):
        need = generate_need(
            NeedsSphinxConfig(app.config),
            SphinxNeedsData(app.env).get_schema(),
            need_type="req",
            id=f"OWN_{i}",
            title=f"Own {i}",
        )
        writer.wipe_version(version)
        writer.add_need(version, need)
    Path(app.outdir).mkdir(parents=True, exist_ok=True)
    Path(app.outdir, "own.json").write_text(writer.dump_json(), encoding="utf-8")


def setup(app):
    app.connect("env-before-read-docs", write_own_needs, priority=600)
"""


@pytest.mark.parametrize(
    ("test_app", "name"),
    [
        pytest.param(
            {"buildername": "needs", "files": _project("version = 1.0", OWN_WRITER)},
            "1.0",
            id="float",
        ),
        pytest.param(
            {"buildername": "needs", "files": _project("version = None", OWN_WRITER)},
            "",
            id="none",
        ),
    ],
    indirect=["test_app"],
)
def test_a_version_handed_to_the_writer_as_it_is_is_written_as_text(test_app, name):
    """A version handed to ``NeedsList`` by its caller is the same text as the file's
    ``current_version``: one version, the second need replacing the first."""
    app = test_app
    app.build()
    assert _other_warnings(app) == []
    text = Path(app.outdir, "own.json").read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["current_version"] == name
    assert list(data["versions"]) == [name]
    assert list(data["versions"][name]["needs"]) == ["OWN_2"]
    assert parse(text).select_version(None).name == name
