"""``needs_from_toml`` follows the file's ``extend``, as ubCode reads it (#2469).

The chain itself, its refusals and ubCode's merge rule per table are ub-project's and
pinned there (its reading contract, section 11); these tests pin what sphinx-needs does
with them: the merged ``[needs]`` applied as before, each relative path resolved at the
directory of the file that set it, the variant data read across the chain, an ``extend``
under ``needs_from_toml_table`` warned about rather than followed, and a chain that cannot
be followed reported the way an unreadable file is.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from sphinx_needs_testkit import assert_no_warnings, build_warnings

TOML_CONF = (
    'project = "fixture"\n'
    'extensions = ["sphinx_needs"]\n'
    'needs_from_toml = "ubproject.toml"\n'
)


@pytest.fixture
def build(make_app, tmp_path):
    """Write a project under ``src/`` (``/``-separated names may climb above it with
    ``../``), build it, and return the application."""

    def _build(files: dict[str, str], buildername: str = "html", **kwargs):
        srcdir = tmp_path / "src"
        for name, content in {"conf.py": TOML_CONF, **files}.items():
            path = srcdir.joinpath(*name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(content), encoding="utf-8")
        app = make_app(srcdir=srcdir, buildername=buildername, freshenv=True, **kwargs)
        app.build()
        return app

    return _build


#: The reproduction of the issue comment: the need types and the link type move to a
#: base file, which the project file reaches with ``extend``.
ISSUE_FILES = {
    "ubproject.toml": """\
        extend = "base.toml"

        [project]
        name = "fixture"

        [needs]
        build_json = true
        """,
    "base.toml": """\
        [needs]
        id_required = true

        [[needs.types]]
        directive = "req"
        title = "Requirement"
        prefix = "REQ_"

        [[needs.types]]
        directive = "widget"
        title = "Widget"
        prefix = "WID_"

        [needs.links.realises]
        incoming = "realised by"
        outgoing = "realises"
        """,
    "index.rst": """\
        Fixture
        =======

        .. req:: A requirement
           :id: REQ_1

        .. widget:: A widget
           :id: WID_1
           :realises: REQ_1
        """,
}


def test_the_types_of_an_extended_file_are_read(build):
    """The issue's reproduction: ``widget`` comes from the base, and the build knows it."""
    app = build(ISSUE_FILES, buildername="needs")
    assert_no_warnings(app)
    needs = json.loads(Path(app.outdir, "needs.json").read_text("utf8"))
    needs = needs["versions"][""]["needs"]
    assert {need_id: need["type"] for need_id, need in needs.items()} == {
        "REQ_1": "req",
        "WID_1": "widget",
    }
    assert needs["WID_1"]["realises"] == ["REQ_1"]
    assert app.config.needs_id_required is True
    assert app.config.needs_build_json is True


def test_a_child_without_a_needs_table_inherits_the_base_s(build):
    """The base's ``[needs]`` stands in for a missing one: no "Error loading" warning."""
    files = dict(ISSUE_FILES)
    files["ubproject.toml"] = 'extend = "base.toml"\n'
    app = build(files, buildername="needs")
    assert_no_warnings(app)
    assert [t["directive"] for t in app.config.needs_types] == ["req", "widget"]


def test_each_needs_key_is_the_nearest_file_s_whole(build):
    """ubCode's rule: a key the child sets replaces the base's whole, ``types`` included."""
    app = build(
        {
            "ubproject.toml": """\
                extend = "base.toml"
                [needs]
                id_length = 5
                types = [{ directive = "story", title = "Story", prefix = "US_" }]
                """,
            "base.toml": """\
                [needs]
                id_length = 3
                id_required = true
                types = [{ directive = "widget", title = "Widget", prefix = "W_" }]
                """,
            "index.rst": "Title\n=====\n",
        }
    )
    assert_no_warnings(app)
    assert app.config.needs_id_length == 5
    assert app.config.needs_id_required is True
    assert [t["directive"] for t in app.config.needs_types] == ["story"]


def test_a_path_set_in_the_base_is_resolved_at_the_base_s_directory(build, tmp_path):
    """Not at the project file's: a relative ``css`` and ``variant_data_file`` set in a
    base one directory up are resolved beside the base."""
    app = build(
        {
            "ubproject.toml": """\
                extend = "../shared/base.toml"
                [needs]
                id_required = false
                """,
            "../shared/base.toml": """\
                [needs]
                css = "custom.css"
                variant_data_file = "vd.json"
                """,
            "../shared/custom.css": "",
            "../shared/vd.json": '{"edition": "shared"}',
            "index.rst": "Title\n=====\n",
        }
    )
    shared = tmp_path / "shared"
    assert app.config.needs_css == str((shared / "custom.css").resolve())
    assert app.config.needs_variant_data_file == str((shared / "vd.json").resolve())


def test_a_path_the_child_sets_is_resolved_at_the_child_s_directory(build):
    app = build(
        {
            "ubproject.toml": """\
                extend = "../shared/base.toml"
                [needs]
                css = "custom.css"
                """,
            "../shared/base.toml": '[needs]\ncss = "base.css"\n',
            "custom.css": "",
            "index.rst": "Title\n=====\n",
        }
    )
    assert app.config.needs_css == str((app.srcdir / "custom.css").resolve())


def test_the_variant_data_is_read_across_the_chain(build, tmp_path):
    """The base's data file, resolved beside the base, under the child's inline table."""
    app = build(
        {
            "ubproject.toml": """\
                extend = "../shared/base.toml"
                [variants.data]
                edition = "pro"
                """,
            "../shared/base.toml": '[variants]\ndata_file = "vd.json"\n',
            "../shared/vd.json": '{"edition": "base", "cpu": "arm"}',
            "index.rst": "Title\n=====\n\n:variant:`edition` :variant:`cpu`\n",
        }
    )
    assert_no_warnings(app)
    assert app.config.needs_variant_data == {"edition": "pro", "cpu": "arm"}
    assert app.config.needs_variant_data_file == str(
        (tmp_path / "shared" / "vd.json").resolve()
    )
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "pro" in html
    assert "arm" in html


@pytest.mark.parametrize(
    "toml",
    [
        pytest.param(
            'extend = "base.toml"\n[tool.needs]\nid_required = true\n', id="top"
        ),
        pytest.param(
            '[tool]\nextend = "base.toml"\n[tool.needs]\nid_required = true\n',
            id="prefixed",
        ),
    ],
)
def test_extend_under_a_prefix_is_not_followed_and_warns(build, toml):
    app = build(
        {
            "conf.py": TOML_CONF + 'needs_from_toml_table = ["tool"]\n',
            "ubproject.toml": toml,
            "base.toml": "[tool.needs]\nid_length = 9\n",
            "index.rst": "Title\n=====\n",
        }
    )
    assert build_warnings(app) == [
        "WARNING: 'needs_from_toml' file <srcdir>/ubproject.toml has an `extend` key, "
        "which is not followed under needs_from_toml_table: only the tables of this "
        "file are read [needs.config]"
    ]
    assert app.config.needs_id_required is True
    assert app.config.needs_id_length != 9


def test_a_prefix_without_extend_does_not_warn(build):
    app = build(
        {
            "conf.py": TOML_CONF + 'needs_from_toml_table = ["tool"]\n',
            "ubproject.toml": "[tool.needs]\nid_required = true\n",
            "index.rst": "Title\n=====\n",
        }
    )
    assert_no_warnings(app)


@pytest.mark.parametrize(
    ("files", "tail"),
    [
        pytest.param(
            {
                "ubproject.toml": 'extend = "other.toml"\n[needs]\nid_required = true\n',
                "other.toml": 'extend = "ubproject.toml"\n',
            },
            "circular `extend`: <srcdir>/ubproject.toml is extended again",
            id="cycle",
        ),
        pytest.param(
            {
                "ubproject.toml": 'extend = "missing.toml"\n[needs]\nid_required = true\n'
            },
            "<srcdir>/missing.toml: cannot be read: ",
            id="missing-base",
        ),
    ],
)
def test_a_chain_that_cannot_be_followed_warns_and_reads_nothing(build, files, tail):
    app = build({**files, "index.rst": "Title\n=====\n"})
    (warning,) = build_warnings(app)
    assert warning.startswith(
        f"WARNING: Error loading 'needs_from_toml' file: {tail}"
    ), warning
    assert warning.endswith(" [needs.config]"), warning
    assert app.config.needs_id_required is False
