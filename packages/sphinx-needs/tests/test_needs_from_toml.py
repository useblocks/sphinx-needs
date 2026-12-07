import json
from pathlib import Path

import pytest
from syrupy.filters import props

from sphinx_needs_testkit import assert_no_warnings


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "srcdir": "doc_test/needs_from_toml",
        }
    ],
    indirect=True,
)
def test_needs_from_toml(test_app, snapshot):
    app = test_app
    app.build()
    assert not app._warning.getvalue()
    data = json.loads(Path(app.outdir, "needs.json").read_text("utf8"))
    assert data == snapshot(
        exclude=props("created", "project", "creator", "needs_schema")
    )


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "srcdir": "doc_test/needs_from_toml",
            "confoverrides": {"needs_reproducible_json": False},
        }
    ],
    indirect=True,
)
def test_needs_from_toml_respects_overrides(test_app):
    app = test_app
    app.build()
    assert not app._warning.getvalue()
    assert app.config.needs_reproducible_json is False


def test_needs_from_toml_reads_toml_1_1(make_app, tmp_path):
    """The file is read as TOML 1.1: an inline table ending in a trailing comma, which
    TOML 1.0 refuses, is read like any other."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\nneeds_from_toml = "ubproject.toml"\n',
        encoding="utf-8",
    )
    (srcdir / "ubproject.toml").write_text(
        "[needs]\n"
        "id_required = true\n"
        "types = [\n"
        '  { directive = "story", title = "User Story", prefix = "US_", },\n'
        "]\n",
        encoding="utf-8",
    )
    (srcdir / "index.rst").write_text(
        "Title\n=====\n\n.. story:: A story\n   :id: US_001\n", encoding="utf-8"
    )
    app = make_app(srcdir=srcdir, freshenv=True)
    app.build()
    assert_no_warnings(app)
    assert app.config.needs_id_required is True
    assert [t["directive"] for t in app.config.needs_types] == ["story"]
    assert "US_001" in Path(app.outdir, "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "schema",
    [
        pytest.param(
            '[needs.schema]\ndefinitions_from_json = "s.json"\ndebug_path = "dbg"\n',
            id="unprefixed-sub-table",
        ),
        pytest.param(
            '[needs.schema]\nschema_definitions_from_json = "s.json"\n'
            'schema_debug_path = "dbg"\n',
            id="prefixed-sub-table",
        ),
        pytest.param("schema = 1\n", id="not-a-table"),
    ],
)
def test_a_schema_key_is_ignored_as_ubcode_ignores_it(make_app, tmp_path, schema):
    """A ``schema`` key of the ``[needs]`` table is no option: the ``schema_*`` options
    are keys of ``[needs]`` itself, and ubCode reads only those. It is ignored, as any
    other unknown key is, and the file's options are read.

    Until it was ignored, a ``[needs.schema]`` sub-table was read by a loop which set
    nothing: its keys without the ``schema_`` prefix were skipped, a key with it stopped
    the build (it was written to a ``needs_schema_`` option that does not exist), and a
    ``schema`` that is not a table stopped the file being read at all.
    """
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\nneeds_from_toml = "ubproject.toml"\n',
        encoding="utf-8",
    )
    (srcdir / "s.json").write_text("{}", encoding="utf-8")
    (srcdir / "ubproject.toml").write_text(
        "[needs]\nid_required = true\nid_length = 5\n" + schema, encoding="utf-8"
    )
    (srcdir / "index.rst").write_text("Title\n=====\n", encoding="utf-8")
    app = make_app(srcdir=srcdir, freshenv=True)
    app.build()
    assert_no_warnings(app)
    assert app.config.needs_id_required is True
    assert app.config.needs_id_length == 5
    assert app.config.needs_schema_definitions_from_json is None
    # the default, which the build anchors at the confdir
    assert Path(app.config.needs_schema_debug_path) == srcdir / "schema_debug"
