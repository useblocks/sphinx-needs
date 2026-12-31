"""The draft ``"2a3"`` as the reader reads it (UNRELEASED): what its corpus cannot state.

The corpus (``needs_json_2a3_draft_conformance.toml``, run by
``test_draft_2a3_conformance.py``) pins the table and its findings by code and path. Here:
that no released caller reaches the draft (the private switch is the only way in), the
findings' messages, and that ``Version._origins`` hands on the document's own objects.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterator
from typing import Any

import pytest

import ub_needs_exchange as nx
from ub_needs_exchange import reader


@pytest.fixture
def unreleased() -> Iterator[None]:
    """The private switch: the unreleased drafts read as if they were released."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reader, "_DRAFTS", reader._DRAFTS | reader._UNRELEASED_DRAFTS)
        yield


def draft(**envelope: Any) -> str:
    return json.dumps(
        {
            "format_version": "2a3",
            "project": {"name": "up", "version": "1.0"},
            **envelope,
            "needs": [],
        }
    )


def test_no_released_caller_reaches_the_draft():
    """Without the switch, "2a3" is a name ``drafts`` refuses and a file every reader
    refuses, as any later format is."""
    assert "2a3" not in reader._DRAFTS
    assert {"2a3"} == reader._UNRELEASED_DRAFTS
    document = nx.parse(draft())
    with pytest.raises(ValueError, match=r"unknown drafts \['2a3'\]"):
        document.select_version(None, drafts=("2a3",))
    for drafts in ((), ("2a2",), ("2a1", "2a2")):
        with pytest.raises(nx.ExchangeError) as info:
            document.select_version(None, drafts=drafts)
        assert info.value.code == nx.FORMAT_VERSION_UNSUPPORTED


def test_nothing_public_names_the_table():
    """The slice's surface is private: no exported name, no public accessor."""
    assert not [name for name in nx.__all__ if "origin" in name.lower()]
    assert not hasattr(nx.Version, "origins")
    assert isinstance(vars(nx.Version)["_origins"], property)


def test_importing_the_package_does_not_load_the_rules():
    """``reader.py`` serves ``Version._origins`` without ``_origins.py``: importing the
    package, and reading a "2a3" file through the switch, never loads it (a fresh
    interpreter, so that no earlier test hides an import)."""
    probe = (
        "import sys, json\n"
        "import ub_needs_exchange as nx\n"
        "from ub_needs_exchange import reader\n"
        "reader._DRAFTS = reader._DRAFTS | reader._UNRELEASED_DRAFTS\n"
        f"v = nx.parse({draft(origins={'up': {'project': {}}})!r})"
        ".select_version(None, drafts=('2a3',))\n"
        "assert dict(v._origins) == {'up': {'project': {}}}\n"
        "print(json.dumps(['ub_needs_exchange._origins' in sys.modules,"
        " hasattr(nx, '_origins')]))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == [False, False]


@pytest.mark.usefixtures("unreleased")
def test_a_rendered_content_is_marked_as_in_2a2():
    """``content.rendered`` is the "2a2" document's, which "2a3" takes unchanged."""
    document = json.loads(draft())
    document["needs"] = [
        {"id": "A", "type": "req", "content": {"text": "x", "rendered": True}},
        {"id": "B", "type": "req", "content": {"text": "x", "rendered": 1}},
    ]
    version = nx.parse(json.dumps(document)).select_version(None, drafts=("2a3",))
    assert [(r.key, r.content_rendered) for r in version.records()] == [
        ("A", True),
        ("B", False),
    ]


@pytest.mark.usefixtures("unreleased")
def test_the_table_is_the_document_s_own_objects():
    document = nx.parse(
        draft(origins={"b": {"project": {"name": "b"}}, "a": {"project": {}}})
    )
    version = document.select_version(None, drafts=("2a3",))
    table = version._origins
    assert list(table) == ["b", "a"]
    assert table["b"] is document.data["origins"]["b"]
    assert table["a"] is document.data["origins"]["a"]


@pytest.mark.usefixtures("unreleased")
@pytest.mark.parametrize("format_version", [1, "2a2"])
def test_another_format_has_no_table(format_version: Any):
    data: dict[str, Any] = {
        "format_version": format_version,
        "origins": {"up": {"project": {}}},
    }
    if format_version == 1:
        data.update(current_version="1.0", versions={"1.0": {"needs": {}}})
    else:
        data.update(project={"name": "up", "version": "1.0"}, needs=[])
    version = nx.parse(json.dumps(data)).select_version(None, drafts=("2a2",))
    assert dict(version._origins) == {}
    assert version.diagnostics == ()


@pytest.mark.usefixtures("unreleased")
def test_the_table_findings_messages():
    version = nx.parse(
        draft(origins={"": {"project": {}}, "x": 1, "ok": {}})
    ).select_version(None, drafts=("2a3",))
    assert [(d.code, d.path, d.message) for d in version.diagnostics] == [
        (
            "origin_invalid",
            "origins.",
            "the origin '' has an empty key; it is not read",
        ),
        (
            "origin_invalid",
            "origins.x",
            "the origin 'x' is not an object; it is not read",
        ),
    ]
    assert list(version._origins) == ["ok"]
    version = nx.parse(draft(origins=[])).select_version(None, drafts=("2a3",))
    assert [(d.code, d.path, d.message) for d in version.diagnostics] == [
        ("origins_not_object", "origins", "'origins' is not an object; it is not read")
    ]


@pytest.mark.usefixtures("unreleased")
def test_the_table_findings_come_after_the_project_s_and_before_the_records():
    data = {
        "format_version": "2a3",
        "project": {"name": 1, "version": "1.0"},
        "origins": [],
        "needs": [1],
    }
    version = nx.parse(json.dumps(data)).select_version(None, drafts=("2a3",))
    assert [d.code for d in version.diagnostics] == [
        "project_invalid",
        "origins_not_object",
        "record_not_object",
    ]


@pytest.mark.usefixtures("unreleased")
def test_a_2a3_record_reads_as_a_2a2_one():
    """Slice 1 changes no record: the same record reads the same in both drafts."""
    need = {
        "id": "A",
        "type": "req",
        "fields": {"title": "T"},
        "links": {"links": ["B"]},
        "source": [{"kind": "page", "origin": "fw", "document": "index"}],
    }
    two = {"format_version": "2a2", "project": {"name": "up", "version": "1.0"}}
    three = {**two, "format_version": "2a3"}
    read = [
        nx.parse(json.dumps({**envelope, "needs": [need]}))
        .select_version(None, drafts=("2a2", "2a3"))
        .records()
        for envelope in (two, three)
    ]
    assert read[0] == read[1]
