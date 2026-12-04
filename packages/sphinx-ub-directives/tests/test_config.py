"""Reading the tables (contract §2)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.errors import ConfigError
from sphinx.testing.util import SphinxTestApp

from sphinx_needs_testkit import build_warnings
from sphinx_ub_directives import _config

from .corpus import CONF_PY

PRESET = '[parse.directive_presets.callout]\nbase = "note"\nappend_options = { class = "c" }\n'


def _app(
    make_app: Callable[..., SphinxTestApp], root: Path, toml: str, conf: str = CONF_PY
) -> SphinxTestApp:
    root.mkdir(parents=True, exist_ok=True)
    (root / "conf.py").write_text(conf, encoding="utf-8", newline="")
    (root / "ubproject.toml").write_text(toml, encoding="utf-8", newline="")
    (root / "index.rst").write_text(
        "Case\n====\n\n.. callout::\n\n   Body.\n", encoding="utf-8", newline=""
    )
    return make_app("html", srcdir=root, freshenv=True)


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root.joinpath(*relative.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")


#: A project file that inherits everything from a base one directory down.
EXTEND = 'extend = "shared/base.toml"\n'


def _base(root: Path) -> Path:
    """The base file of the :data:`EXTEND` projects, as the chain reaches it."""
    return root / "shared" / "base.toml"


def test_a_preset_declared_in_a_base_registers(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1: the project file's ``extend`` chain is followed through ub-project, so a
    preset declared only in the base is a directive of the build, and following the
    chain is no finding."""
    _write(tmp_path, {"shared/base.toml": PRESET})
    app = _app(make_app, tmp_path, EXTEND)
    app.build()
    html = (Path(app.outdir) / "index.html").read_text(encoding="utf-8")
    assert '<div class="c admonition note">' in html, html
    assert not [w for w in build_warnings(app) if "ub_directives" in w]


def test_a_child_s_presets_replace_the_base_s_whole(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1: ubCode's rule for ``[parse]`` takes each key whole from the nearest file that
    sets it, so a child's ``directive_presets`` replaces the base's table -- its entries
    are not merged with the base's -- while a key only the base sets is still read."""
    base = (
        PRESET + '\n[parse.directive_presets.boxed]\nbase = "note"\n'
        "\n[parse]\nub_template_enabled = true\n"
    )
    _write(tmp_path, {"shared/base.toml": base})
    child = EXTEND + '\n[parse.directive_presets.own]\nbase = "tip"\n'
    app = _app(make_app, tmp_path, child)
    reading = app.config[_config.CONFVAL]
    assert list(reading["directive_presets"]) == ["own"], reading
    assert reading["ub_template_enabled"] is True, reading
    app.build()
    # the base's `callout` is not a directive of this build
    assert [w for w in build_warnings(app) if 'Unknown directive type "callout"' in w]


def test_each_source_names_the_file_that_set_it(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1: where each key was read from is its ORIGIN -- the base for an inherited key,
    the named file for its own -- so a finding about an inherited table is located in the
    base, at its header's line."""
    base = '# shared presets\n\n[parse.directive_presets.x]\nbase = "no-such"\n'
    _write(tmp_path, {"shared/base.toml": base})
    child = EXTEND + "\n[parse.template_contexts.t]\na = 1\n"
    app = _app(make_app, tmp_path, child)
    sources = app.config[_config.CONFVAL]["sources"]
    assert sources["directive_presets"] == str(_base(tmp_path)), sources
    assert sources["template_contexts"] == str(tmp_path / "ubproject.toml"), sources
    assert app.config[_config.CONFVAL]["file"] == str(tmp_path / "ubproject.toml")
    app.build()
    found = [
        w.replace("\\", "/")  # the base's path as the chain reached it, on Windows too
        for w in build_warnings(app)
        if "directive_preset_unknown_base" in w
    ]
    assert found and found[0].startswith("<srcdir>/shared/base.toml:3:"), found


def test_a_base_s_template_paths_stay_relative_to_the_source_directory(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.4: template and context paths are anchored at the source root, whichever file of
    the chain sets them -- not at the base's directory, as ub-project anchors its own
    path keys."""
    base = (
        "[parse]\nub_template_enabled = true\n"
        '\n[parse.template_contexts.team]\nfile = "data/team.json"\n'
    )
    _write(
        tmp_path,
        {
            "shared/base.toml": base,
            "data/team.json": '{"lead": "from-srcdir"}',
            "shared/data/team.json": '{"lead": "from-base-dir"}',
        },
    )
    app = _app(make_app, tmp_path, EXTEND)
    (tmp_path / "index.rst").write_text(
        "Case\n====\n\n.. ub-template:: team\n\n   Lead {{ lead }}.\n",
        encoding="utf-8",
        newline="",
    )
    app.build()
    html = (Path(app.outdir) / "index.html").read_text(encoding="utf-8")
    assert "Lead from-srcdir." in html, html


def test_a_base_s_variant_data_file_is_anchored_at_the_base(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1, without sphinx-needs: ``var`` is ub-project's read of the chain, so a
    relative ``data_file`` set in a base is anchored at the BASE's directory (a decoy sits
    beside the named file)."""
    _write(
        tmp_path,
        {
            "shared/base.toml": '[variants]\ndata_file = "vd.json"\n',
            "shared/vd.json": '{"edition": "shared"}',
            "vd.json": '{"edition": "decoy"}',
        },
    )
    conf = 'extensions = ["sphinx_ub_directives"]\n'
    app = _app(make_app, tmp_path, EXTEND, conf=conf)
    assert app.config[_config.CONFVAL]["variants"] == {"edition": "shared"}


@pytest.mark.parametrize(
    ("toml", "files", "expected"),
    [
        pytest.param(EXTEND, {}, r"shared[\\/]base\.toml", id="missing-base"),
        pytest.param(
            EXTEND,
            {"shared/base.toml": 'extend = "../ubproject.toml"\n'},
            "circular `extend`",
            id="cycle",
        ),
        pytest.param(
            EXTEND + "\n" + PRESET,
            {"shared/base.toml": "[parse]\ndirective_presets = 1\n"},
            r"base\.toml: \[parse\] directive_presets must be a table of entries",
            id="wrong-type-in-a-base-a-child-replaces",
        ),
    ],
)
def test_a_chain_that_cannot_be_read_is_a_config_error(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    toml: str,
    files: dict[str, str],
    expected: str,
) -> None:
    """§2.1: a chain that cannot be followed (a missing base, a cycle) is the error a file
    that cannot be read is; and every file of the chain is held to the types of these
    keys on its own, as ubCode reads each before it merges any, so a base's value of the
    wrong type is refused even where the child replaces it, naming the base."""
    _write(tmp_path, files)
    with pytest.raises(ConfigError, match=expected):
        _app(make_app, tmp_path, toml)


def test_the_tables_are_a_rebuild_env_confval(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.2: a change to the tables is a change to a `rebuild="env"` confval, so Sphinx
    re-reads every document, although `ubproject.toml` is outside `conf.py`."""
    app = _app(make_app, tmp_path, PRESET)
    assert app.config.values[_config.CONFVAL].rebuild == "env"
    assert app.config[_config.CONFVAL]["directive_presets"]["callout"]["base"] == "note"


def test_without_sphinx_needs_the_file_is_found_from_the_confdir(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1: sphinx-needs is optional; without it, ub-project finds the file."""
    conf = 'extensions = ["sphinx_ub_directives"]\n'
    app = _app(make_app, tmp_path, PRESET, conf=conf)
    app.build()
    html = (Path(app.outdir) / "index.html").read_text(encoding="utf-8")
    assert '<div class="c admonition note">' in html, html
    assert not [w for w in build_warnings(app) if "ub_directives" in w]
