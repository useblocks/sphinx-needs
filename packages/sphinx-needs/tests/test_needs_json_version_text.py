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


# (the line in conf.py, the version's name in the file)
NOT_TEXT = [
    pytest.param("version = 1.0", "1.0", id="float"),
    pytest.param("version = 1", "1", id="int"),
    pytest.param("version = None", "", id="none"),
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
    text = Path(app.outdir, "needs.json").read_text(encoding="utf-8")
    assert json.loads(text)["project"]["version"] == name
    version = parse(text).select_version(None, drafts=("2a2",))
    assert version.name == name
    # a version that is not text is reported (``project_invalid``) and read as absent
    assert [d.code for d in version.diagnostics] == []


@pytest.mark.parametrize(
    ("test_app", "pinned"),
    [
        pytest.param(
            {"buildername": "needs", "files": _project('version = "1.0"')},
            ['"current_version": "1.0"', '"versions": {"1.0": {'],
            id="text",
        ),
        pytest.param(
            {"buildername": "needs", "files": _project("")},
            ['"current_version": ""', '"versions": {"": {'],
            id="unset",
        ),
    ],
    indirect=["test_app"],
)
def test_a_text_or_unset_version_is_written_as_before(test_app, pinned):
    """The control: the bytes that name the version, as they always were (the whole file
    is pinned by ``test_needs_builder.py::test_doc_needs_builder_reproducible``'s
    snapshot for ``"1.0"``, and ``…::test_doc_needs_builder_empty`` for unset)."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    text = Path(app.outdir, "needs.json").read_text(encoding="utf-8")
    for fragment in pinned:
        assert fragment in text
