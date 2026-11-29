# @Test suite for the needs src-trace creates from Doxygen comments, TEST_DOXYGEN_MINT_1, test, [IMPL_DOXYGEN_MINT_1, IMPL_DOXYGEN_MINT_2]
"""The needs ``src-trace`` creates from Doxygen comments, in real Sphinx builds.

Every case builds a copy of one ``doc_test/doxygen_*`` project, made into a git
repository with a remote, so that remote URLs carry a real commit:

- ``doxygen_example``: the design's worked example (useblocks/ubcode#4630, section 2),
  verbatim but for a requirement type and the URL settings: a group header, a header
  with a group, a documented function and its region, and a source with the function's
  definition and an undocumented ``static`` helper;
- ``doxygen_split``: a header and its source traced by two directives in two documents,
  with nested groups, trace lists, an explicit ``@need_id``, a documented definition, a
  declaration nothing implements and the ``needtable`` that lists it;
- ``doxygen_preprocessor``: a header and a source with ``#ifdef`` arms, under
  ``[preprocessor]``;
- ``doxygen_languages``: C#, Python and VHDL projects;
- ``doxygen_errors``: what goes wrong, and how each is warned;
- ``doxygen_soft_link``: a trace command that is also a reference marker.
"""

import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.parallel import parallel_available

from sphinx_codelinks.analyse.doxygen_plan import Plan
from sphinx_codelinks.sphinx_extension import doxygen_mint
from sphinx_needs_testkit import assert_no_warnings, build_warnings

from .test_need_id_refs import _SHOWS_WARNING_TYPES, _git, _json
from .test_rediscovery import _status, _touch_later

_MakeApp = Callable[..., SphinxTestApp]

FIXTURES = Path(__file__).parent / "doc_test"
#: where a warning at the worked example's ``src-trace`` points: Sphinx prints a
#: document's path with the OS's separators after ``<srcdir>/``
FIRMWARE_RST = f"<srcdir>/{Path('arms', 'firmware.rst')}"
REMOTE = "https://github.com/example/demo/blob/{commit}/{path}#L{line}"
LINK_TYPES = ("satisfies", "implements", "member_of")


def _project(
    root: Path,
    name: str,
    *,
    files: dict[str, str] | None = None,
    replace: dict[str, tuple[str, str]] | None = None,
) -> str:
    """Copy ``doc_test/doxygen_<name>`` into ``root``, change it, commit it; return the
    commit.

    :param files: Files to write, by path below ``root``.
    :param replace: ``(old, new)`` to replace once in a file, by path below ``root``.
    """
    shutil.copytree(FIXTURES / f"doxygen_{name}", root, dirs_exist_ok=True)
    for relative, content in (files or {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    for relative, (old, new) in (replace or {}).items():
        _rewrite(root / relative, old, new, touch=False)
    _git(root, "init", "--quiet")
    _git(root, "remote", "add", "origin", "https://github.com/example/demo.git")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "init")
    return _git(root, "rev-parse", "HEAD")


def _rewrite(path: Path, old: str, new: str, *, touch: bool = True) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    if touch:
        _touch_later(path)


def _build(root: Path, make_app: _MakeApp, **kwargs: Any) -> SphinxTestApp:
    kwargs.setdefault("freshenv", True)
    app = make_app(srcdir=root / "docs", **kwargs)
    app.build()
    return app


def _minted(app: SphinxTestApp, *fields: str) -> dict[str, dict[str, Any]]:
    """Each need but the hand-written requirements, by ID: its type, title, links,
    content and document, and ``fields``."""
    return {
        need_id: {
            "type": need["type"],
            "title": need["title"],
            "links": {link: need[link] for link in LINK_TYPES if need.get(link)},
            "content": need["content"],
            "docname": need["docname"],
            **{field: need.get(field) for field in fields},
        }
        for need_id, need in sorted(_json(app)["needs"].items())
        if need["type"] != "req"
    }


def _warning(location: str, subtype: str, message: str) -> str:
    suffix = f" [codelinks.{subtype}]" if _SHOWS_WARNING_TYPES else ""
    return f"{location}: WARNING: {message}{suffix}"


def _warnings(app: SphinxTestApp) -> list[str]:
    """The build's warnings but those of setting the extensions up again, which a
    second application in one process gives."""
    return [w for w in build_warnings(app) if "while setting up extension" not in w]


def _read(app: SphinxTestApp) -> set[str]:
    """The documents the build read."""
    return set(re.findall(r"reading sources\.\.\. \[[^\]]*\] (\S+)", _status(app)))


# -- the worked example --------------------------------------------------------------

#: the design's table: ID, type, title and links of each of the four needs
EXAMPLE = {
    "DD_BMS_CONTACTOR_OPEN": (
        "dd",
        "De-energise both coil channels within 10 ms of the open command",
        {
            "satisfies": ["SWREQ_CONTACTOR_DEENERGISE"],
            "member_of": ["GRP_BMS_CONTACTOR"],
        },
    ),
    "GRP_BMS_CELL_PROTECTION": ("swgroup", "Cell Protection", {}),
    "GRP_BMS_CONTACTOR": (
        "swgroup",
        "High-Voltage Contactor Actuator",
        {
            "satisfies": ["ARCH_CONTACTOR_ACTUATOR"],
            "member_of": ["GRP_BMS_CELL_PROTECTION"],
        },
    ),
    "UNIT_BMS_CONTACTOR_OPEN": (
        "unit",
        "bms_contactor_open",
        {"implements": ["DD_BMS_CONTACTOR_OPEN"]},
    ),
}


def test_the_worked_example_mints_its_four_needs(
    tmp_path: Path, make_app: _MakeApp, snapshot_extraction: Any
) -> None:
    """The one ``src-trace`` of the worked example creates exactly the design's four
    needs, with its IDs, types, titles, links and contents, and nothing for the
    undocumented ``static`` helper; the build warns of nothing (R1-R3, R5, R6)."""
    _project(tmp_path, "example")
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    minted = _minted(app, "local-url")
    assert {
        need_id: (need["type"], need["title"], need["links"])
        for need_id, need in minted.items()
    } == EXAMPLE
    assert minted["GRP_BMS_CELL_PROTECTION"]["content"] == ""
    assert (
        minted["GRP_BMS_CONTACTOR"]["content"]
        == "Drives the two coil channels of the main contactor."
    )
    assert minted["DD_BMS_CONTACTOR_OPEN"]["content"] == (
        ".. code-block:: cpp\n\n"
        "   uint32_t bms_contactor_open(uint32_t now_ms);\n\n"
        "Both channels are written in the same call, so the measured reaction\n"
        "is the call itself.\n\n"
        ".. rubric:: Parameters\n\n"
        "- ``now_ms`` (in): Current time in milliseconds.\n\n"
        ".. rubric:: Returns\n\n"
        "Time at which the coils were released, in ms."
    )
    assert minted["UNIT_BMS_CONTACTOR_OPEN"]["content"] == (
        ".. code-block:: c\n\n   uint32_t bms_contactor_open(uint32_t now_ms)"
    )
    # each URL names its site's line: the comment's first line, the definition's line
    assert minted["DD_BMS_CONTACTOR_OPEN"]["local-url"] == (
        "../firmware/include/bms_contactor.h#L12"
    )
    assert minted["UNIT_BMS_CONTACTOR_OPEN"]["local-url"] == (
        "../firmware/src/bms_contactor.c#L8"
    )
    needs = _json(app)["needs"]
    assert all(need["doctype"] == ".rst" for need in needs.values())
    # the header function nothing implements yet is the one with no incoming link
    assert needs["DD_BMS_CONTACTOR_OPEN"]["implements_back"] == [
        "UNIT_BMS_CONTACTOR_OPEN"
    ]
    assert needs["GRP_BMS_CONTACTOR"]["member_of_back"] == ["DD_BMS_CONTACTOR_OPEN"]
    assert minted == snapshot_extraction


def test_the_worked_example_renders_as_api_documentation(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The body is reStructuredText, parsed as such: the declaration is a highlighted
    code block in the scope's language, the parameters a list under a rubric; each
    need's source file is copied and paged, with a link back to the need."""
    _project(tmp_path, "example")
    app = _build(tmp_path, make_app)

    html = Path(app.outdir, "arms", "firmware.html").read_text(encoding="utf-8")
    card = html[html.index('id="DD_BMS_CONTACTOR_OPEN"') :]
    card = card[: card.index("</table>")]
    assert '<div class="highlight-cpp notranslate">' in card
    assert '<span class="nf">bms_contactor_open</span>' in card
    assert '<p class="rubric">Parameters</p>' in card
    assert '<span class="pre">now_ms</span></code> (in): Current time' in card
    assert '<p class="rubric">Returns</p>' in card
    unit = html[html.index('id="UNIT_BMS_CONTACTOR_OPEN"') :]
    assert '<div class="highlight-c notranslate">' in unit[: unit.index("</table>")]
    page = Path(app.outdir, "firmware", "include", "bms_contactor.html")
    links = re.findall(r'href="([^"]*#[A-Z_]+)"', page.read_text(encoding="utf-8"))
    assert links == [
        "../../arms/firmware.html#GRP_BMS_CONTACTOR",
        "../../arms/firmware.html#DD_BMS_CONTACTOR_OPEN",
    ]


# -- a header and its source, traced apart -------------------------------------------


def test_a_header_and_its_source_traced_by_two_directives(
    tmp_path: Path, make_app: _MakeApp, snapshot_extraction: Any
) -> None:
    """Each directive creates the planned needs of the files it discovered, from the
    plan of the whole project: the header's in ``design``, the source's in ``units``,
    and the implementation needs link to the header's (R3-R6). Nested groups, a trace
    list continued on the next line, an explicit ``@need_id`` that the implementation
    need's link follows, a documented definition whose title is its own, an
    undocumented ``static`` helper that creates nothing; the remote URLs name each
    site's line."""
    commit = _project(tmp_path, "split")
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    minted = _minted(app, "remote-url")
    urls = {need_id: need.pop("remote-url") for need_id, need in minted.items()}
    assert {need_id: need["docname"] for need_id, need in minted.items()} == {
        "DD_MOTOR_BRAKE": "design",
        "DD_MOTOR_SET_SPEED": "design",
        "DD_MOTOR_STOP_PINNED": "design",
        "GRP_MOTOR": "design",
        "GRP_MOTOR_SPEED": "design",
        "UNIT_MOTOR_SET_SPEED": "units",
        "UNIT_MOTOR_STOP": "units",
    }
    assert minted["GRP_MOTOR_SPEED"]["links"] == {"member_of": ["GRP_MOTOR"]}
    assert minted["DD_MOTOR_SET_SPEED"]["links"] == {
        "satisfies": ["REQ_SPEED"],
        "member_of": ["GRP_MOTOR_SPEED"],
    }
    assert minted["DD_MOTOR_STOP_PINNED"]["links"] == {
        "satisfies": ["REQ_STOP", "REQ_STOP_TIME"],
        "member_of": ["GRP_MOTOR"],
    }
    assert minted["UNIT_MOTOR_STOP"]["links"] == {
        "implements": ["DD_MOTOR_STOP_PINNED"]
    }
    assert minted["UNIT_MOTOR_STOP"]["title"] == (
        "Opens both coil channels, then releases the brake"
    )
    assert urls["UNIT_MOTOR_STOP"] == REMOTE.format(
        commit=commit, path="motor/src/motor.c", line=14
    )
    assert urls["DD_MOTOR_STOP_PINNED"] == REMOTE.format(
        commit=commit, path="motor/include/motor.h", line=26
    )
    assert minted == snapshot_extraction


def test_the_declarations_not_implemented_yet_are_a_filter(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """``type == "dd" and not implements_back`` lists the documented header functions
    no definition implements (R6): the ``needtable`` of ``open`` shows ``motor_brake``'s
    need alone."""
    _project(tmp_path, "split")
    app = _build(tmp_path, make_app)

    html = Path(app.outdir, "open.html").read_text(encoding="utf-8")
    assert re.findall(r'href="design.html#(\w+)"', html) == ["DD_MOTOR_BRAKE"]


# -- incremental builds --------------------------------------------------------------


def test_an_unchanged_project_reads_nothing_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The whole-project scope two directives record is stable: a second build with
    nothing touched reads no document."""
    _project(tmp_path, "split")
    _build(tmp_path, make_app)
    app = _build(tmp_path, make_app, freshenv=False)

    assert "0 added, 0 changed, 0 removed" in _status(app)


def test_an_edited_header_reads_the_source_s_document_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """``units`` traces only ``src``, yet its implementation need links to the
    header's need: an edit that gives the header function another ID reads ``units``
    again, and the link follows the new ID."""
    _project(tmp_path, "split")
    first = _build(tmp_path, make_app)
    assert _minted(first)["UNIT_MOTOR_SET_SPEED"]["links"] == {
        "implements": ["DD_MOTOR_SET_SPEED"]
    }

    _rewrite(
        tmp_path / "motor" / "include" / "motor.h",
        " * @satisfies REQ_SPEED\n",
        " * @satisfies REQ_SPEED\n * @need_id DD_SPEED\n",
    )
    app = _build(tmp_path, make_app, freshenv=False)

    assert {"design", "units"} <= _read(app)
    minted = _minted(app)
    assert "DD_MOTOR_SET_SPEED" not in minted
    assert minted["UNIT_MOTOR_SET_SPEED"]["links"] == {"implements": ["DD_SPEED"]}
    assert _warnings(app) == []


def test_a_deleted_source_takes_its_implementation_needs_along(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The source deleted, ``units`` (whose dependency it was) is read again and
    creates nothing; the header's needs lose their incoming links, so all three are
    "not implemented yet"."""
    _project(tmp_path, "split")
    _build(tmp_path, make_app)

    (tmp_path / "motor" / "src" / "motor.c").unlink()
    app = _build(tmp_path, make_app, freshenv=False)

    assert {"design", "units"} <= _read(app)
    minted = _minted(app)
    assert not [need_id for need_id in minted if need_id.startswith("UNIT_")]
    html = Path(app.outdir, "open.html").read_text(encoding="utf-8")
    assert re.findall(r'href="design.html#(\w+)"', html) == [
        "DD_MOTOR_BRAKE",
        "DD_MOTOR_SET_SPEED",
        "DD_MOTOR_STOP_PINNED",
    ]


def test_an_unrelated_file_reads_again_and_changes_nothing(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A file added anywhere in the project may change a derived ID, so every document
    holding one of its directives is read again -- ``design`` too, although the file is
    outside its scope -- and a file of another name changes no need."""
    _project(tmp_path, "split")
    first = _minted(_build(tmp_path, make_app))

    (tmp_path / "motor" / "src" / "spare.c").write_text(
        "void spare(void)\n{\n}\n", encoding="utf-8"
    )
    app = _build(tmp_path, make_app, freshenv=False)

    assert {"design", "units"} <= _read(app)
    assert _minted(app) == first


def test_the_switch_turned_off_and_on_reads_everything_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """``get_doxygen_needs`` is configuration: turning it off reads every document
    again and leaves no Doxygen need, turning it on brings them all back."""
    _project(tmp_path, "split")
    first = _minted(_build(tmp_path, make_app))
    toml = tmp_path / "docs" / "ubproject.toml"

    _rewrite(toml, "get_doxygen_needs = true", "get_doxygen_needs = false")
    off = _build(tmp_path, make_app, freshenv=False)
    assert "[config changed ('src_trace_projects')]" in _status(off)
    assert _minted(off) == {}

    _rewrite(toml, "get_doxygen_needs = false", "get_doxygen_needs = true")
    on = _build(tmp_path, make_app, freshenv=False)
    assert "[config changed ('src_trace_projects')]" in _status(on)
    assert _minted(on) == first


# -- sites and scopes ----------------------------------------------------------------


def test_a_source_traced_without_its_header_links_to_a_missing_need(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A directive tracing only the source creates the implementation need, whose ID
    and link still come from the whole project; the header's need is no directive's,
    so the link is dead, and Sphinx-Needs says so as for any link."""
    _project(
        tmp_path,
        "example",
        replace={
            "docs/arms/firmware.rst": (
                ":project: firmware\n",
                ":project: firmware\n   :file: src/bms_contactor.c\n",
            )
        },
    )
    app = _build(tmp_path, make_app)

    assert list(_minted(app)) == ["UNIT_BMS_CONTACTOR_OPEN"]
    # Sphinx-Needs writes its warning type itself on every Sphinx
    assert build_warnings(app) == [
        f"{FIRMWARE_RST}:4: WARNING: Need 'UNIT_BMS_CONTACTOR_OPEN' has "
        "unknown outgoing link 'DD_BMS_CONTACTOR_OPEN' in field 'implements' "
        "[needs.link_outgoing]"
    ]


def test_a_site_two_directives_discover_is_created_once_and_moves(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """``all`` traces the whole project and is read first: it creates every need, and
    ``design`` and ``units`` skip theirs with one ``codelinks.duplicate_need`` warning
    each. Once ``all`` is gone, both are read again and create them."""
    page = "All\n===\n\n.. src-trace::\n   :project: motor\n"
    _project(
        tmp_path,
        "split",
        files={"docs/all.rst": page},
        replace={"docs/index.rst": ("   design\n", "   all\n   design\n")},
    )
    app = _build(tmp_path, make_app)

    assert {need["docname"] for need in _minted(app).values()} == {"all"}
    duplicates = [w for w in build_warnings(app) if "is already defined" in w]
    assert len(duplicates) == 7
    assert duplicates[0] == _warning(
        "motor/include/motor.h:5",
        "duplicate_need",
        "Doxygen need 'GRP_MOTOR' is already defined in document 'all': not created "
        "again by the src-trace directive in 'design' (narrow one directive's scope)",
    )

    (tmp_path / "docs" / "all.rst").unlink()
    _rewrite(tmp_path / "docs" / "index.rst", "   all\n", "")
    moved = _build(tmp_path, make_app, freshenv=False)
    assert {need["docname"] for need in _minted(moved).values()} == {
        "design",
        "units",
    }
    assert _warnings(moved) == []


# -- the soft link stays selectable (R7) ---------------------------------------------


@pytest.mark.parametrize(
    ("doxygen", "refs", "typed", "soft"),
    [
        pytest.param(False, True, False, True, id="soft_link_only"),
        pytest.param(False, False, False, False, id="neither"),
        pytest.param(True, False, True, False, id="typed_link_only"),
        pytest.param(True, True, True, True, id="both"),
    ],
)
def test_a_trace_command_s_link_by_the_two_switches(
    tmp_path: Path,
    make_app: _MakeApp,
    doxygen: bool,
    refs: bool,
    typed: bool,
    soft: bool,
) -> None:
    """A comment holding ``@satisfies REQ_START``, with ``satisfies`` a trace command
    and ``@satisfies`` a reference marker: the design's table of what a trace command
    does, row by row. The
    soft link is the URL in the referenced need's ``code_url``, the typed link a
    ``satisfies`` link of the comment's own need."""
    commit = _project(
        tmp_path,
        "soft_link",
        replace={
            "docs/ubproject.toml": (
                "get_doxygen_needs = false\nget_need_id_refs = false\n",
                f"get_doxygen_needs = {str(doxygen).lower()}\n"
                f"get_need_id_refs = {str(refs).lower()}\n",
            )
        },
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    needs = _json(app)["needs"]
    if typed:
        assert needs["DD_MOTOR_START"]["satisfies"] == ["REQ_START"]
        assert needs["REQ_START"]["satisfies_back"] == ["DD_MOTOR_START"]
    else:
        assert "DD_MOTOR_START" not in needs
    url = REMOTE.format(commit=commit, path="src/motor.h", line=3)
    assert needs["REQ_START"].get("code_url") == ([url] if soft else None)


# -- languages and the preprocessor --------------------------------------------------


def test_csharp_python_and_vhdl_comments_become_needs(
    tmp_path: Path, make_app: _MakeApp, snapshot_extraction: Any
) -> None:
    """C#'s ``///`` (its XML documentation read as Doxygen commands), Python's ``##``
    comments
    and ``\"\"\"!`` docstrings (a module's docstring the file's need, typed by a rule
    whose ID template falls back to the table's),
    and VHDL's ``--!`` each become needs with their declaration in their language
    (R8)."""
    _project(tmp_path, "languages")
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    minted = _minted(app)
    assert {need_id: need["title"] for need_id, need in minted.items()} == {
        "API_CS_PLANT_COUNTER": "Counts the encoder's pulses",
        "API_CS_PLANT_COUNTER_ADD": "Adds one pulse",
        "API_PY_COUNTER": "Count the pulses of an encoder",
        "API_PY_COUNTER_ADD": "Add one pulse",
        "API_VHDL_COUNTER": "Counts the encoder's pulses",
        "MOD_PY_COUNTER_PY": "The pulse counter",
    }
    assert minted["MOD_PY_COUNTER_PY"]["type"] == "pymodule"
    assert minted["API_VHDL_COUNTER"]["content"].startswith(".. code-block:: vhdl\n")
    assert minted == snapshot_extraction


def test_a_class_need_lists_its_members_through_the_scope_link(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """T5: with ``scope_link`` set to a declared link type, a member's need links to its
    class's need, so the class need lists its members through the back link; a project
    whose table does not set it gets no such link."""
    _project(
        tmp_path,
        "languages",
        replace={
            "docs/ubproject.toml": (
                "[needs.links.satisfies]",
                '[needs.links.member_of_class]\noutgoing = "member of class"\n'
                'incoming = "class members"\n\n[needs.links.satisfies]',
            )
        },
    )
    _rewrite(
        tmp_path / "docs" / "ubproject.toml",
        'id_template = "{prefix}CS_{name}"',
        'id_template = "{prefix}CS_{name}"\nscope_link = "member_of_class"',
        touch=False,
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    needs = _json(app)["needs"]
    assert needs["API_CS_PLANT_COUNTER_ADD"]["member_of_class"] == [
        "API_CS_PLANT_COUNTER"
    ]
    assert needs["API_CS_PLANT_COUNTER"]["member_of_class_back"] == [
        "API_CS_PLANT_COUNTER_ADD"
    ]
    assert needs["API_PY_COUNTER_ADD"].get("member_of_class") in (None, [])


def test_csharp_is_read_in_ubcode_s_spelling_too(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """``comment_type = "csharp"``, the spelling ubCode documents, is read as ``cs``, so
    one ``ubproject.toml`` serves both tools (decision Y9; trial D2, where it aborted
    the build with Sphinx's crash banner)."""
    _project(
        tmp_path,
        "languages",
        replace={
            "docs/ubproject.toml": ('comment_type = "cs"', 'comment_type = "csharp"')
        },
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    assert {"API_CS_PLANT_COUNTER", "API_CS_PLANT_COUNTER_ADD"} <= set(_minted(app))


def test_under_the_preprocessor_only_the_compiled_arm_becomes_a_need(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """``VARIANT_A`` defined, the comment of the ``#else`` arm is not read, so
    ``contactor_close`` has one need, the compiled arm's; its definitions, read in
    every arm, are one implementation need. Without ``[preprocessor]`` both arms'
    comments are read, and the first documents the one entity they declare."""
    pytest.importorskip("clang.cindex")
    _project(tmp_path, "preprocessor")
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    minted = _minted(app)
    assert {need_id: need["title"] for need_id, need in minted.items()} == {
        "DD_CONTACTOR_CLOSE": "Close the contactor through the pre-charge relay",
        "DD_CONTACTOR_OPEN": "Open the contactor",
        "UNIT_CONTACTOR_CLOSE": "contactor_close",
        "UNIT_CONTACTOR_OPEN": "contactor_open",
    }
    assert minted["UNIT_CONTACTOR_CLOSE"]["links"] == {
        "implements": ["DD_CONTACTOR_CLOSE"]
    }


def test_without_the_preprocessor_the_first_arm_documents(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The same project without ``[preprocessor]``: both declarations of
    ``contactor_close`` are documented, in sibling arms of one conditional, so they are
    one entity: the first arm's comment makes its need, the second makes none and warns
    nothing, and the implementation need implements it (design ``doxygen-needs.md``
    X3; before, both were reported as ``doxygen_duplicate_id`` and neither was
    created)."""
    _project(
        tmp_path,
        "preprocessor",
        replace={
            "docs/ubproject.toml": (
                '[codelinks.projects.firmware.analyse.preprocessor]\ndefines = ["VARIANT_A"]\n',
                "",
            )
        },
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    minted = _minted(app)
    assert {need_id: need["title"] for need_id, need in minted.items()} == {
        "DD_CONTACTOR_CLOSE": "Close the contactor through the pre-charge relay",
        "DD_CONTACTOR_OPEN": "Open the contactor",
        "UNIT_CONTACTOR_CLOSE": "contactor_close",
        "UNIT_CONTACTOR_OPEN": "contactor_open",
    }
    assert minted["UNIT_CONTACTOR_CLOSE"]["links"] == {
        "implements": ["DD_CONTACTOR_CLOSE"]
    }


# -- rules that skip, and needs refused with their links ------------------------------

#: the worked example's table, as its ``ubproject.toml`` writes the first two keys
EXAMPLE_TABLE = 'type = "dd"\ntrace_commands = ["satisfies"]\n'
EXAMPLE_RULES = 'rules = [{ files = ["src/**"], type = "unit" }]\n'


def test_a_rule_that_skips_leaves_the_file_block_out_of_the_not_implemented_list(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The header's ``@file`` block, which almost every real header has, would be a
    ``dd`` need nothing implements; a rule ``{ kinds = ["file"], skip = true }`` (no
    ``files``: every file) makes it none, so ``type == "dd" and not implements_back``
    lists only declarations, and the worked example's four needs are made as before."""
    file_block = "/** @file\n * @brief The contactor interface.\n */\n"
    _project(
        tmp_path,
        "example",
        replace={
            "firmware/include/bms_contactor.h": (
                "#include <stdint.h>\n",
                file_block + "#include <stdint.h>\n",
            ),
            "docs/ubproject.toml": (
                EXAMPLE_RULES,
                'rules = [{ kinds = ["file"], skip = true }, '
                '{ files = ["src/**"], type = "unit" }]\n',
            ),
        },
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    minted = _minted(app)
    assert {
        need_id: (need["type"], need["title"], need["links"])
        for need_id, need in minted.items()
    } == EXAMPLE
    needs = _json(app)["needs"]
    assert [
        need_id
        for need_id, need in needs.items()
        if need["type"] == "dd" and not need.get("implements_back")
    ] == []


def test_a_skipped_comment_s_trace_command_keeps_only_its_soft_link(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A skipped comment is still a Doxygen comment: its trace command, which is also
    a reference marker, writes its URL into the referenced need (the soft link), but
    makes no need and no typed link; nothing warns."""
    commit = _project(
        tmp_path,
        "soft_link",
        replace={
            "docs/ubproject.toml": (
                "get_doxygen_needs = false\nget_need_id_refs = false\n",
                "get_doxygen_needs = true\nget_need_id_refs = true\n",
            ),
        },
        files={},
    )
    _rewrite(
        tmp_path / "docs" / "ubproject.toml",
        'trace_commands = ["satisfies"]\n',
        'trace_commands = ["satisfies"]\nrules = [{ skip = true }]\n',
        touch=False,
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    needs = _json(app)["needs"]
    assert sorted(needs) == ["REQ_START"]
    assert needs["REQ_START"].get("satisfies_back") in (None, [])
    url = REMOTE.format(commit=commit, path="src/motor.h", line=3)
    assert needs["REQ_START"]["code_url"] == [url]


def test_a_need_of_an_undeclared_type_takes_its_links_along(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The table's type and the groups' type are not declared: their needs are not
    created, and the links other Doxygen needs would have to them are dropped, so the
    unit is created with no ``implements`` and no dead link is reported. The
    configuration warning and the one ``codelinks.doxygen_unknown_type`` per type are
    the only messages, and the latter says the links are dropped."""
    _project(
        tmp_path,
        "example",
        replace={
            "docs/ubproject.toml": (
                EXAMPLE_TABLE,
                EXAMPLE_TABLE.replace('"dd"', '"design"'),
            ),
        },
    )
    _rewrite(
        tmp_path / "docs" / "ubproject.toml",
        'type = "swgroup"\n',
        'type = "grp"\n',
        touch=False,
    )
    app = _build(tmp_path, make_app)

    config = " [codelinks.config]" if _SHOWS_WARNING_TYPES else ""
    assert build_warnings(app) == [
        "WARNING: Project 'firmware': need type `design` of `doxygen_needs.type` is "
        "not declared in [needs.types]; its Doxygen needs are not created" + config,
        "WARNING: Project 'firmware': need type `grp` of `doxygen_needs.groups.type` "
        "is not declared in [needs.types]; its Doxygen needs are not created" + config,
        _warning(
            f"{FIRMWARE_RST}:4",
            "doxygen_unknown_type",
            "doxygen_unknown_type: need type 'grp' is not declared in [needs.types]; "
            "its 2 Doxygen needs are not created, and the implementation and "
            "membership links to them are dropped",
        ),
        _warning(
            f"{FIRMWARE_RST}:4",
            "doxygen_unknown_type",
            "doxygen_unknown_type: need type 'design' is not declared in "
            "[needs.types]; its 1 Doxygen need is not created, and the implementation "
            "and membership links to it are dropped",
        ),
    ]
    minted = _minted(app)
    assert {need_id: need["links"] for need_id, need in minted.items()} == {
        "UNIT_BMS_CONTACTOR_OPEN": {}
    }


# -- the one-line switch ----------------------------------------------------------------

#: a Doxygen line holding a comma, which the default one-line style (``@``, fields split
#: on ``,``) reads as a need, and a plain comment that is one
ONELINE_LINES = {
    "src/motor.h": (
        " * @satisfies REQ_START\n",
        " * @param[in] t Time, in ms.\n * @satisfies REQ_START\n",
    )
}
PLAIN_MARKER = "/* @Start the motor quickly, DD_QUICK_START, dd */\nvoid quick(void);\n"


@pytest.mark.parametrize(
    ("oneline", "read"),
    [
        pytest.param("", True, id="unset_reads_one_line_needs"),
        pytest.param("get_oneline_needs = false\n", False, id="false_reads_none"),
    ],
)
def test_the_soft_link_only_mode_with_one_line_needs_off(
    tmp_path: Path, make_app: _MakeApp, oneline: str, read: bool
) -> None:
    """The soft link alone (``get_doxygen_needs = false``, references on) on a real
    Doxygen comment. Left unset, ``get_oneline_needs`` reads one-line needs, as before:
    a Doxygen line holding a comma becomes a malformed one-line need, warned
    ``codelinks.oneline``, and a plain comment's marker a need. Set to ``false``, it
    is honoured (#1889): no one-line need is read, nothing warns, and the soft link
    still writes its URL."""
    commit = _project(
        tmp_path,
        "soft_link",
        replace={
            "docs/ubproject.toml": (
                "get_doxygen_needs = false\nget_need_id_refs = false\n",
                f"get_doxygen_needs = false\nget_need_id_refs = true\n{oneline}",
            ),
            **ONELINE_LINES,
        },
    )
    with (tmp_path / "src" / "motor.h").open("a", encoding="utf-8") as header:
        header.write(PLAIN_MARKER)
    _git(tmp_path, "commit", "--quiet", "-am", "marker")
    commit = _git(tmp_path, "rev-parse", "HEAD")
    app = _build(tmp_path, make_app)

    needs = _json(app)["needs"]
    malformed = [
        w for w in build_warnings(app) if "one-line need could not be created" in w
    ]
    if read:
        assert len(malformed) == 1
        assert "src/motor.h:3" in malformed[0]
        assert sorted(needs) == ["DD_QUICK_START", "REQ_START"]
    else:
        assert_no_warnings(app)
        assert sorted(needs) == ["REQ_START"]
    url = REMOTE.format(commit=commit, path="src/motor.h", line=4)
    assert needs["REQ_START"]["code_url"] == [url]


def test_one_line_needs_off_and_nothing_else_is_an_empty_trace(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A project with one-line needs off and no other extractor on traces nothing:
    the ``src-trace`` creates no need and the build warns of nothing, even over a
    marker a one-line need would be read from."""
    _project(
        tmp_path,
        "soft_link",
        replace={
            "docs/ubproject.toml": (
                "get_doxygen_needs = false\nget_need_id_refs = false\n",
                "get_doxygen_needs = false\nget_need_id_refs = false\n"
                "get_oneline_needs = false\n",
            ),
            **ONELINE_LINES,
        },
        files={"src/quick.h": PLAIN_MARKER},
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    assert sorted(_json(app)["needs"]) == ["REQ_START"]


# -- configuration mistakes ---------------------------------------------------------------

_NOT_TRACED = (
    "src-trace: project 'firmware' is not traced: its [analyse.doxygen_needs] "
    "configuration has errors, each reported as a codelinks.config warning"
)
_PATH = "codelinks.projects.firmware.analyse.doxygen_needs"


@pytest.mark.parametrize(
    ("old", "new", "findings"),
    [
        pytest.param(
            'trace_commands = ["satisfies"]\n',
            'trace_command = ["satisfies"]\n',
            [
                f"{_PATH}.trace_command: `doxygen_needs` has no key `trace_command`; "
                "did you mean `trace_commands`? Its keys are `type`, `id_template`, "
                "`id_case`, `declaration`, `trace_commands`, `rules`, `groups`, "
                "`implementation`, `scope_link`, `tags`, `fields`"
            ],
            id="misspelt_key",
        ),
        pytest.param(
            EXAMPLE_TABLE,
            'trace_commands = ["satisfies"]\n',
            [
                f"{_PATH}.type: `doxygen_needs.type` is required when "
                "`get_doxygen_needs` is on"
            ],
            id="missing_type",
        ),
        pytest.param(
            'trace_commands = ["satisfies"]\n',
            'trace_commands = ["satisfies"]\nid_case = 1\n',
            [
                f"{_PATH}.id_case: Schema validation error in field "
                "'doxygen_needs.id_case': 1 is not of type 'string'"
            ],
            id="wrong_value_type",
        ),
        pytest.param(
            EXAMPLE_RULES,
            'rules = [{ files = ["src/**"], type = "unit", skip = true }]\n',
            [
                f"{_PATH}.rules[0].skip: `doxygen_needs.rules[0].skip` is true, so the "
                "rule must not give `type` or `id_template`: it makes no need"
            ],
            id="skip_with_type",
        ),
        pytest.param(
            EXAMPLE_RULES,
            'rules = [{ files = ["src/**"], typ = "unit" }]\n',
            [
                f"{_PATH}.rules[0].typ: `doxygen_needs.rules[0]` has no key `typ`; did "
                "you mean `type`? Its keys are `files`, `kinds`, `groups`, `type`, "
                "`id_template`, `skip`, `fields`"
            ],
            id="unknown_key_in_a_rule",
        ),
        pytest.param(
            'link = "member_of"\n',
            'link = "member_of"\ntitle = "Groups"\n',
            [
                f"{_PATH}.groups.title: `doxygen_needs.groups` has no key `title`. Its "
                "keys are `type`, `link`, `id_template`, `fields`"
            ],
            id="unknown_key_in_groups",
        ),
        pytest.param(
            'link = "implements"\nfiles = ["src/**"]\n',
            'link = "implements"\nfile = ["src/**"]\n',
            [
                f"{_PATH}.implementation.file: `doxygen_needs.implementation` has no "
                "key `file`; did you mean `files`? Its keys are `type`, `link`, "
                "`id_template`, `title`, `files`, `fields`"
            ],
            id="unknown_key_in_implementation",
        ),
    ],
)
def test_a_configuration_mistake_is_warned_and_the_project_not_traced(
    tmp_path: Path, make_app: _MakeApp, old: str, new: str, findings: list[str]
) -> None:
    """A mistake in ``[analyse.doxygen_needs]`` does not crash the build (no Sphinx
    error banner, no Python internals): each finding is a ``codelinks.config`` warning
    at its full key path, naming the close key or the valid ones; the project is not
    traced, which its ``src-trace`` says once; the rest of the build (the hand-written
    needs) goes on."""
    _project(tmp_path, "example", replace={"docs/ubproject.toml": (old, new)})
    app = _build(tmp_path, make_app)

    config = " [codelinks.config]" if _SHOWS_WARNING_TYPES else ""
    assert build_warnings(app) == [
        *(f"WARNING: {finding}{config}" for finding in findings),
        _warning(f"{FIRMWARE_RST}:4", "config", _NOT_TRACED),
    ]
    assert sorted(_json(app)["needs"]) == [
        "ARCH_CONTACTOR_ACTUATOR",
        "SWREQ_CONTACTOR_DEENERGISE",
    ]


# -- what goes wrong -----------------------------------------------------------------


def test_what_goes_wrong_is_warned_where_it_is(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """Every failure of the design's table, each warned once: the configuration's
    undeclared need type and link type at configuration time; the extraction's
    findings at their source lines; at the directive, the needs of the undeclared type
    not created; the second need of an explicit ID skipped; an ID ``needs_id_regex``
    refuses; and the plan's findings, after the read, at their sites (derived IDs that
    collide, neither created; a group defined twice). The link of the undeclared link
    type is dropped from a need that is still created."""
    _project(tmp_path, "errors")
    app = _build(tmp_path, make_app)

    project = "Project 'io': "
    assert build_warnings(app) == [
        "WARNING: "
        + project
        + "need type `unit` of `doxygen_needs.rules[0].type` is not declared in "
        "[needs.types]; its Doxygen needs are not created"
        + (" [codelinks.config]" if _SHOWS_WARNING_TYPES else ""),
        "WARNING: "
        + project
        + "link type `tests` of `doxygen_needs.trace_commands` is not declared in "
        "[needs.links]; those links are dropped"
        + (" [codelinks.config]" if _SHOWS_WARNING_TYPES else ""),
        _warning(
            "io/include/io.h:35",
            "doxygen_empty_trace",
            "doxygen_empty_trace: '@satisfies' names no need ID",
        ),
        _warning(
            "io/include/io.h:45",
            "doxygen_unattached",
            "doxygen_unattached: Doxygen comment documents no entity, file or group "
            "that becomes a need; its trace, group and ID commands are not read",
        ),
        _warning(
            "<srcdir>/index.rst:7",
            "doxygen_unknown_type",
            "doxygen_unknown_type: need type 'unit' is not declared in [needs.types]; "
            "its 1 Doxygen need is not created, and the implementation and membership "
            "links to it are dropped",
        ),
        _warning(
            "io/include/io.h:21",
            "duplicate_need",
            "Doxygen need 'DD_TWICE' is already defined in document 'index': not "
            "created again by the src-trace directive in 'index' (narrow one "
            "directive's scope, or give the comment a distinct need_id)",
        ),
        _warning(
            "io/include/io.h:40",
            "doxygen_need",
            "invalid_id: Doxygen need could not be created: Given ID 'dd_lower' does "
            "not match configured regex '^[A-Z0-9_]{5,}'",
        ),
        _warning(
            "io/include/io.h:4",
            "doxygen_duplicate_id",
            "doxygen_duplicate_id: Doxygen need ID 'DD_RESET' is derived for 2 "
            "entities (include/io.h:4, include/io.h:11); this one is not created, and "
            "the implementation and membership links to it are dropped; give each one "
            "'@need_id'",
        ),
        _warning(
            "io/include/io.h:11",
            "doxygen_duplicate_id",
            "doxygen_duplicate_id: Doxygen need ID 'DD_RESET' is derived for 2 "
            "entities (include/io.h:4, include/io.h:11); this one is not created, and "
            "the implementation and membership links to it are dropped; give each one "
            "'@need_id'",
        ),
        _warning(
            "io/include/io_more.h:1",
            "doxygen_duplicate_group",
            "doxygen_duplicate_group: group 'io' is already defined at "
            "include/io.h:1; this definition's documentation is added to it",
        ),
    ]
    minted = _minted(app)
    assert sorted(minted) == ["DD_IO_POLL", "DD_IO_TOGGLE", "DD_TWICE", "GRP_IO"]
    assert minted["DD_TWICE"]["title"] == "Read the inputs"
    assert minted["DD_IO_POLL"]["links"] == {"satisfies": ["REQ_IO"]}


def test_an_undeclared_link_type_named_like_a_field_is_dropped(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A trace command whose link type is no declared link type but the name of a field
    (``status``) gives the need no ``status``: only declared link types reach a need,
    whatever else the project declares under that name."""
    _project(
        tmp_path,
        "errors",
        replace={
            "docs/ubproject.toml": (
                '{ command = "verifies", link = "tests" }',
                '{ command = "verifies", link = "status" }',
            )
        },
    )
    app = _build(tmp_path, make_app)

    needs = _json(app)["needs"]
    assert needs["DD_IO_POLL"]["status"] is None
    assert needs["DD_IO_POLL"]["satisfies"] == ["REQ_IO"]
    assert not [w for w in build_warnings(app) if "io/include/io.h:27" in w]


# -- once per project, build and process ---------------------------------------------


def _counting_plan(monkeypatch: pytest.MonkeyPatch, log: Path) -> None:
    """Make every plan the build computes append its process' id to ``log``."""
    plan = doxygen_mint.plan

    def counted(*args: Any, **kwargs: Any) -> Plan:
        with log.open("a", encoding="utf-8") as file:
            file.write(f"{os.getpid()}\n")
        return plan(*args, **kwargs)

    monkeypatch.setattr(doxygen_mint, "plan", counted)


#: four documents tracing one file each, and a group defined twice: the plan's finding
SCOPED_PAGES = {
    f"docs/page{index}.rst": (
        f"Page {index}\n======\n\n.. src-trace::\n   :project: motor\n   :file: {file}\n"
    )
    for index, file in enumerate(
        ["include/motor.h", "include/motor_again.h", "src/motor.c", "src/spare.c"], 1
    )
}
SCOPED_FILES = {
    **SCOPED_PAGES,
    "docs/design.rst": "Design\n======\n",
    "docs/units.rst": "Units\n=====\n",
    "docs/index.rst": (FIXTURES / "doxygen_split" / "docs" / "index.rst")
    .read_text(encoding="utf-8")
    .replace(
        ".. toctree::\n\n   design\n   units\n   open\n",
        ".. toctree::\n   :glob:\n\n   *\n",
    ),
    "motor/include/motor_again.h": "/** @defgroup motor Motor control, again */\n",
    "motor/src/spare.c": "void spare(void)\n{\n}\n",
}
DUPLICATE_GROUP = _warning(
    "motor/include/motor_again.h:1",
    "doxygen_duplicate_group",
    "doxygen_duplicate_group: group 'motor' is already defined at include/motor.h:5; "
    "this definition's documentation is added to it",
)


def test_the_plan_is_made_once_per_build_and_its_findings_reported_once(
    tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Four documents trace four files of one project: the plan is computed once,
    each document creates its files' needs, and the plan's finding is reported once.
    A second build reading one document again computes it once more, and reports it
    once more."""
    _project(tmp_path, "split", files=SCOPED_FILES)
    log = tmp_path / "plans.log"
    _counting_plan(monkeypatch, log)
    app = _build(tmp_path, make_app)

    assert len(log.read_text(encoding="utf-8").splitlines()) == 1
    assert _warnings(app) == [DUPLICATE_GROUP]
    docnames = {need["docname"] for need in _minted(app).values()}
    assert docnames == {"page1", "page3"}

    _touch_later(tmp_path / "docs" / "page4.rst")
    again = _build(tmp_path, make_app, freshenv=False)
    assert _read(again) == {"page4"}
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2
    assert _warnings(again) == [DUPLICATE_GROUP]


@pytest.mark.skipif(
    not parallel_available, reason="Sphinx reads sources in parallel on POSIX only"
)
def test_a_parallel_build_plans_once_per_process_and_reports_once(
    tmp_path: Path, make_app: _MakeApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``-j 2`` reads ``design .. page2`` and ``page3 .. units`` in two processes:
    each computes the plan once, when its first document needs it, and the needs are
    those of a serial build; the plan's finding, which both documents' records carry,
    is reported once, by the main process after the merge."""
    _project(tmp_path, "split", files=SCOPED_FILES)
    serial = _minted(_build(tmp_path, make_app))
    log = tmp_path / "plans.log"
    _counting_plan(monkeypatch, log)
    app = _build(tmp_path, make_app, parallel=2)

    assert re.search(r"reading sources\.\.\. \[\s*\d+%\] \S+ \.\. \S+", _status(app))
    processes = log.read_text(encoding="utf-8").splitlines()
    assert len(processes) == len(set(processes)) == 2
    assert os.getpid() not in {int(pid) for pid in processes}
    assert _minted(app) == serial
    assert _warnings(app) == [DUPLICATE_GROUP]


def test_a_scope_record_pickled_before_findings_existed_still_loads() -> None:
    """A ``ScopeRecord`` pickled without the ``findings`` field loads with none."""
    import pickle

    from sphinx_codelinks.sphinx_extension.rediscovery import ScopeRecord

    record = ScopeRecord("p", "directory", "./", ())
    state = dict(record.__dict__)
    del state["findings"]
    old = ScopeRecord.__new__(ScopeRecord)
    old.__dict__.update(state)
    loaded = pickle.loads(pickle.dumps(old))
    assert loaded.findings == ()
    assert loaded.deferred == ()


# -- round two: titles, tags, undiscovered files, globs, dependencies -----------------


def test_a_title_s_double_brackets_are_never_a_dynamic_function(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A Doxygen need's title is made of prose, and prose holds C++ attributes: it is
    created as a literal value, so ``[[nodiscard]]`` and even ``[[copy("id")]]`` stay as
    written, and nothing warns (decision Y3; engine review E-2, where a title was
    evaluated, or the need refused)."""
    _project(
        tmp_path,
        "example",
        replace={
            "firmware/include/bms_contactor.h": (
                "within 10 ms of the open command",
                'within 10 ms [[copy("id")]] of the [[nodiscard]] open command',
            )
        },
    )
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    assert _minted(app)["DD_BMS_CONTACTOR_OPEN"]["title"] == (
        'De-energise both coil channels within 10 ms [[copy("id")]] of the '
        "[[nodiscard]] open command"
    )


def test_each_need_carries_tags_that_say_what_it_is(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """Every Doxygen need is created with its kind tags (decision Y11), so the
    not-implemented filter can keep to declarations:
    ``type == "dd" and "declaration" in tags and not implements_back``."""
    _project(tmp_path, "example")
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    assert {
        need_id: need["tags"] for need_id, need in _minted(app, "tags").items()
    } == {
        "DD_BMS_CONTACTOR_OPEN": ["function", "declaration"],
        "GRP_BMS_CELL_PROTECTION": ["group"],
        "GRP_BMS_CONTACTOR": ["group"],
        "UNIT_BMS_CONTACTOR_OPEN": ["function", "definition", "implementation"],
    }


def test_tags_off_leave_a_project_s_own_default_and_constraints_alone(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """Kind tags are a need's ``tags``, so a project that constrains ``tags`` to its own
    words gets a schema violation for each Doxygen need, and a ``tags`` default does not
    apply to them; ``tags = false`` creates them without tags, so both apply as to any
    need."""
    constraints = '\n[needs.fields.tags]\ndefault = ["fw"]\n\n[needs.fields.tags.schema.items]\nenum = ["fw"]\n'
    _project(
        tmp_path,
        "example",
        replace={
            "docs/ubproject.toml": (
                'trace_commands = ["satisfies"]\n',
                'trace_commands = ["satisfies"]\ntags = false\n',
            )
        },
    )
    with (tmp_path / "docs" / "ubproject.toml").open("a", encoding="utf-8") as toml:
        toml.write(constraints)
    app = _build(tmp_path, make_app)

    assert_no_warnings(app)
    assert {need["tags"][0] for need in _minted(app, "tags").values()} == {"fw"}

    tagged = tmp_path / "tagged"
    _project(tagged, "example")
    with (tagged / "docs" / "ubproject.toml").open("a", encoding="utf-8") as toml:
        toml.write(constraints)
    violations = [
        warning
        for warning in _warnings(_build(tagged, make_app))
        if "schema" in warning
    ]
    assert violations, "an enum of tags refuses the kind tags"


def test_a_file_discovery_leaves_out_makes_no_doxygen_needs_and_says_why(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A ``:file:`` is traced as written, but the plan is made of the files
    ``source_discover`` finds: a file it leaves out makes no Doxygen needs, and the
    directive says so once, naming the file and why (decision Y7; review T-1, where
    nothing said so)."""
    _project(
        tmp_path,
        "split",
        replace={
            "docs/ubproject.toml": (
                'comment_type = "cpp"\n',
                'comment_type = "cpp"\nexclude = ["src/**"]\n',
            ),
            "docs/units.rst": (":directory: src", ":file: src/motor.c"),
        },
    )
    app = _build(tmp_path, make_app)

    suffix = " [codelinks.doxygen_glob_unmatched]" if _SHOWS_WARNING_TYPES else ""
    assert _warnings(app) == [
        _warning(
            "<srcdir>/units.rst:4",
            "doxygen_undiscovered",
            "doxygen_undiscovered: src-trace: src/motor.c is not one of the files "
            "source_discover finds for project 'motor' (include or exclude leaves it "
            "out), so its Doxygen comments make no needs",
        ),
        # with src/ excluded, ``implementation.files`` selects no file of the project
        "WARNING: doxygen_glob_unmatched: project 'motor': "
        "`doxygen_needs.implementation.files` selects none of the project's files "
        "(its patterns are matched like .gitignore lines against each file's path "
        f"below src_dir){suffix}",
    ]
    assert not any(need_id.startswith("UNIT_") for need_id in _minted(app))


@pytest.mark.parametrize(
    ("files", "target", "reason"),
    [
        pytest.param(
            {"motor/src/extra.inc": "/** @brief Extra. */\nvoid extra(void);\n"},
            "src/extra.inc",
            "its extension is not one of comment_type 'cpp''s",
            id="extension",
        ),
        pytest.param(
            {
                "motor/.gitignore": "gen/\n",
                "motor/gen/g.h": "/** @brief Generated. */\nvoid g(void);\n",
            },
            "gen/g.h",
            "a .gitignore or .ignore file, or the build's output directory, leaves it "
            "out",
            id="gitignore",
        ),
    ],
)
def test_the_reason_a_file_is_not_discovered(
    tmp_path: Path, make_app: _MakeApp, files: dict[str, str], target: str, reason: str
) -> None:
    """The warning names the extension when it is not the comment type's, else an
    ignore file when ``include`` and ``exclude`` keep the file."""
    _project(
        tmp_path,
        "split",
        files=files,
        replace={"docs/units.rst": (":directory: src", f":file: {target}")},
    )
    app = _build(tmp_path, make_app)

    assert [
        warning for warning in _warnings(app) if "doxygen_undiscovered" in warning
    ] == [
        _warning(
            "<srcdir>/units.rst:4",
            "doxygen_undiscovered",
            f"doxygen_undiscovered: src-trace: {target} is not one of the files "
            f"source_discover finds for project 'motor' ({reason}), so its Doxygen "
            "comments make no needs",
        )
    ]


def test_a_glob_key_that_selects_no_file_is_warned_once_per_project(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A rule's ``files`` that selects no file of the project is warned once, about the
    project's configuration, without a location (decision Y8); a directory pattern
    (``src/``) selects everything below it, as a ``.gitignore`` line does."""
    _project(
        tmp_path,
        "example",
        replace={
            "docs/ubproject.toml": (
                EXAMPLE_RULES,
                'rules = [{ files = ["source/"], type = "unit" }, '
                '{ files = ["src/"], kinds = ["file"], skip = true }]\n',
            ),
        },
    )
    app = _build(tmp_path, make_app)

    suffix = " [codelinks.doxygen_glob_unmatched]" if _SHOWS_WARNING_TYPES else ""
    assert _warnings(app) == [
        "WARNING: doxygen_glob_unmatched: project 'firmware': "
        "`doxygen_needs.rules[0].files` selects none of the project's files (its "
        "patterns are matched like .gitignore lines against each file's path below "
        f"src_dir){suffix}"
    ]


def test_a_universe_file_is_no_dependency_of_its_own(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The files of the project are watched through the whole project's scope record,
    which holds each one's modification time and size, so a directive notes as its
    document's dependencies only its own scope's files and those its analysis read
    outside the project (review T-9): the header is no dependency of ``units.rst``, and
    editing it still reads that document again."""
    _project(tmp_path, "split")
    app = _build(tmp_path, make_app)
    header = (tmp_path / "motor" / "include" / "motor.h").resolve()
    dependencies = {Path(path).resolve() for path in app.env.dependencies["units"]}
    assert header not in dependencies
    assert (tmp_path / "motor" / "src" / "motor.c").resolve() in dependencies

    _rewrite(header, "@brief", "@brief Edited:")
    again = _build(tmp_path, make_app, freshenv=False)
    assert "units" in _read(again)


def test_the_new_extraction_warnings_are_reported_at_their_lines(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """The round's extraction warnings reach the build under their own codes, at their
    lines: a misspelt trace command, a list missing its ``]``, and a one-line need in a
    Doxygen comment (one-line needs on)."""
    _project(
        tmp_path,
        "example",
        replace={
            "firmware/include/bms_contactor.h": (
                " * @satisfies SWREQ_CONTACTOR_DEENERGISE\n",
                " * @satisfies SWREQ_CONTACTOR_DEENERGISE\n * @satisfy SWREQ_X\n"
                " * @satisfies [SWREQ_Y,\n *\n * @Do it, IMPL_1, impl\n",
            ),
            "docs/ubproject.toml": (
                "get_oneline_needs = false\n",
                "get_oneline_needs = true\n",
            ),
        },
    )
    app = _build(tmp_path, make_app)

    codes = [
        re.search(r"(doxygen_[a-z_]+):", warning).group(1)  # ty: ignore[possibly-missing-attribute]
        for warning in _warnings(app)
        if "doxygen_" in warning
    ]
    assert sorted(codes) == [
        "doxygen_oneline_ignored",
        "doxygen_unclosed_list",
        "doxygen_unknown_command",
    ]


def test_content_parsed_as_the_page_s_markup_has_a_code_of_its_own(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A project that cannot parse reStructuredText (MyST pages only) has the Doxygen
    needs' content parsed as the page's markup, warned once per directive under
    ``codelinks.doxygen_markup``, not ``codelinks.doxygen_need``, which stays the code
    of a need Sphinx-Needs refuses (review T-8)."""
    pytest.importorskip("myst_parser")
    _project(
        tmp_path,
        "example",
        files={
            "docs/conf.py": (
                'extensions = ["sphinx_needs", "sphinx_codelinks", "myst_parser"]\n'
                'exclude_patterns = ["_build", "ubproject.toml"]\n'
                'needs_from_toml = "ubproject.toml"\n'
                "needs_build_json = True\n"
                'source_suffix = {".md": "markdown"}\n'
            ),
            "docs/index.md": (
                "# Battery management\n\n"
                "```{req} The contactor actuator\n:id: ARCH_CONTACTOR_ACTUATOR\n```\n\n"
                "```{req} De-energise the contactor within 10 ms\n"
                ":id: SWREQ_CONTACTOR_DEENERGISE\n```\n\n"
                "```{src-trace}\n:project: firmware\n```\n"
            ),
        },
    )
    (tmp_path / "docs" / "index.rst").unlink()
    shutil.rmtree(tmp_path / "docs" / "arms")
    app = _build(tmp_path, make_app)

    warnings = _warnings(app)
    assert len(warnings) == 1, warnings
    assert "Doxygen needs are written in reStructuredText ('.rst')" in warnings[0]
    if _SHOWS_WARNING_TYPES:
        assert warnings[0].endswith("[codelinks.doxygen_markup]")
    assert set(_minted(app)) == set(EXAMPLE)


# -- package V: fields, implementation rules, unknown group names ---------------------

_ASIL_FIELD = '[needs.fields.asil]\ndescription = "Safety integrity"\n\n'
_LEVEL_FIELD = '[needs.fields.level]\nschema = { type = "integer" }\n\n'


def test_fields_reach_the_needs_and_implementation_rules_type_them(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """V1, V2: the table's ``fields`` reach every entity and file need, ``groups``'
    every group need, ``implementation``'s every implementation need, and the first
    matching rule's over them key by key; ``tags`` adds to the kind tags; ``status`` is
    set. A rule naming the kind ``implementation`` types the implementation need of the
    files it selects. A field the needs configuration does not declare, one of another
    type than text, and a link type are each warned once at configuration time and
    dropped; the needs are made as before."""
    _project(
        tmp_path,
        "example",
        replace={
            "docs/ubproject.toml": (
                "[needs.links.satisfies]\n",
                _ASIL_FIELD + _LEVEL_FIELD + "[needs.links.satisfies]\n",
            ),
        },
    )
    _rewrite(
        tmp_path / "docs" / "ubproject.toml",
        EXAMPLE_RULES,
        'fields = { asil = "QM", status = "draft", tags = "safety", level = "2", '
        'owner = "x", implements = "Y" }\n'
        'rules = [{ kinds = ["implementation"], files = ["src/"], type = "unit", '
        'fields = { asil = "D" } }]\n',
        touch=False,
    )
    _rewrite(
        tmp_path / "docs" / "ubproject.toml",
        'type = "swgroup"\nlink = "member_of"\n',
        'type = "swgroup"\nlink = "member_of"\nfields = { asil = "B" }\n',
        touch=False,
    )
    app = _build(tmp_path, make_app)

    config = " [codelinks.config]" if _SHOWS_WARNING_TYPES else ""
    prefix = "WARNING: Project 'firmware': field "
    assert [w for w in build_warnings(app) if "field `" in w] == [
        f"{prefix}`implements` of `doxygen_needs.fields` is a link type; a Doxygen "
        f"need's links come from its trace commands, so it is dropped{config}",
        f"{prefix}`level` of `doxygen_needs.fields` is declared with the type "
        f"`integer`, but a field table gives text; it is dropped{config}",
        f"{prefix}`owner` of `doxygen_needs.fields` is not declared in "
        f"[needs.fields]; it is dropped{config}",
    ]
    needs = _json(app)["needs"]
    assert {
        need_id: (need.get("asil"), need.get("status"), need["tags"])
        for need_id, need in needs.items()
        if need["type"] != "req"
    } == {
        "DD_BMS_CONTACTOR_OPEN": ("QM", "draft", ["function", "declaration", "safety"]),
        "GRP_BMS_CELL_PROTECTION": ("B", None, ["group"]),
        "GRP_BMS_CONTACTOR": ("B", None, ["group"]),
        "UNIT_BMS_CONTACTOR_OPEN": (
            "D",
            None,
            ["function", "definition", "implementation"],
        ),
    }
    assert {need_id: need["type"] for need_id, need in needs.items()} == {
        "ARCH_CONTACTOR_ACTUATOR": "req",
        "SWREQ_CONTACTOR_DEENERGISE": "req",
        **{need_id: values[0] for need_id, values in EXAMPLE.items()},
    }


def test_an_unknown_group_name_in_a_rule_is_warned_once(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """V3: a rule's group name that no comment of the project defines or names in an
    ``@ingroup`` is one ``codelinks.doxygen_group_unmatched`` warning about the
    project's configuration, without a location, suggesting the close group; the
    needs are made as before (the rule selects nothing)."""
    _project(
        tmp_path,
        "example",
        replace={
            "docs/ubproject.toml": (
                EXAMPLE_RULES,
                'rules = [{ groups = ["bms_contactr"], type = "unit" }]\n',
            )
        },
    )
    app = _build(tmp_path, make_app)

    suffix = " [codelinks.doxygen_group_unmatched]" if _SHOWS_WARNING_TYPES else ""
    assert [w for w in build_warnings(app) if "group_unmatched" in w] == [
        "WARNING: doxygen_group_unmatched: project 'firmware': "
        "`doxygen_needs.rules[0].groups` names `bms_contactr`, which is no Doxygen "
        f"group of the project; did you mean `bms_contactor`?{suffix}"
    ]
    assert {
        need_id: need["type"]
        for need_id, need in _json(app)["needs"].items()
        if need["type"] != "req"
    } == {need_id: values[0] for need_id, values in EXAMPLE.items()}
