"""Reading the tables (contract §2)."""

from __future__ import annotations

import sys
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
        pytest.param(
            EXTEND + "\n" + PRESET,
            {"shared/base.toml": "parse = 1\n"},
            r"base\.toml: \[parse\] must be a table",
            id="a-base-s-parse-not-a-table-a-child-has-parse",
        ),
        pytest.param(
            '[parse]\nub_template_enabled = "yes"\n',
            {},
            r"ubproject\.toml: \[parse\] ub_template_enabled must be true or false",
            id="ub-template-enabled-not-a-boolean",
        ),
        pytest.param(
            EXTEND + "\n[parse]\nub_template_enabled = true\n",
            {"shared/base.toml": "[parse]\nub_template_enabled = 1\n"},
            r"base\.toml: \[parse\] ub_template_enabled must be true or false",
            id="ub-template-enabled-not-a-boolean-in-a-base",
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


def test_templates_and_contexts_from_a_base_name_the_base(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1: every key's source is its own origin: declared templates and contexts a
    base sets name the base, beside presets the named file sets."""
    base = (
        '[parse.directive_templates.box]\nbody = "{{ contexts.team.lead }}"\n'
        "\n[parse.template_contexts.team]\nlead = 1\n"
    )
    _write(tmp_path, {"shared/base.toml": base})
    app = _app(make_app, tmp_path, EXTEND + "\n" + PRESET)
    sources = app.config[_config.CONFVAL]["sources"]
    assert sources["directive_templates"] == str(_base(tmp_path)), sources
    assert sources["template_contexts"] == str(_base(tmp_path)), sources
    assert sources["directive_presets"] == str(tmp_path / "ubproject.toml"), sources


def test_a_named_path_with_a_parent_segment_is_shown_as_given(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.5: a key the named file sets keeps the path the file was named by -- here
    ``needs_from_toml = "../ubproject.toml"``, its ``..`` unfolded -- so a project without
    ``extend`` locates its findings exactly as before the chain was followed."""
    docs = tmp_path / "docs"
    _write(
        tmp_path,
        {
            "ubproject.toml": '# presets\n\n[parse.directive_presets.x]\nbase = "no-such"\n',
            "docs/conf.py": CONF_PY.replace('"ubproject.toml"', '"../ubproject.toml"'),
            "docs/index.rst": "Case\n====\n",
        },
    )
    app = make_app("html", srcdir=docs, freshenv=True)
    named = str(docs / ".." / "ubproject.toml")
    assert app.config[_config.CONFVAL]["sources"]["directive_presets"] == named
    assert app.config[_config.CONFVAL]["file"] == named
    app.build()
    found = [
        w.replace("\\", "/")
        for w in build_warnings(app)
        if "directive_preset_unknown_base" in w
    ]
    assert found and found[0].startswith("<srcdir>/../ubproject.toml:3:"), found


#: A project that reads its ``ubproject.toml`` without sphinx-needs, so ``var`` is this
#: package's own read of the variant data.
WITHOUT_NEEDS = 'extensions = ["sphinx_ub_directives"]\n'


@pytest.mark.parametrize(
    ("toml", "expected"),
    [
        pytest.param(
            "[variants]\ndata = { a = 1 }\n\n[needs]\nvariant_data = 3\n",
            r"ubproject\.toml: \[needs\] variant_data must be a table",
            id="a-wrong-typed-ignored-legacy-key",
        ),
        pytest.param(
            '[variants]\ndata_file = "missing.json"\n',
            r"ubproject\.toml: \[variants\]: variant data file not found: .*missing\.json",
            id="a-missing-data-file",
        ),
    ],
)
def test_variant_data_ub_project_refuses_is_a_config_error(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, toml: str, expected: str
) -> None:
    """§4.6, without sphinx-needs: variant data ub-project refuses stops the build with a
    configuration error, as sphinx-needs refuses it when loaded -- in a project without
    ``extend`` too -- never a silently empty ``var``."""
    with pytest.raises(ConfigError, match=expected):
        _app(make_app, tmp_path, toml, conf=WITHOUT_NEEDS)


def test_with_sphinx_needs_the_variant_data_is_not_this_reader_s(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§4.6: with sphinx-needs loaded, ``var`` is sphinx-needs' variant data, so this
    package neither reads nor refuses the file's: here sphinx-needs is not told to read
    the file (no ``needs_from_toml``), and a data file that cannot be read is no
    configuration error of this package's."""
    conf = 'extensions = ["sphinx_needs", "sphinx_ub_directives"]\n'
    toml = '[variants]\ndata_file = "missing.json"\n\n' + PRESET
    app = _app(make_app, tmp_path, toml, conf=conf)
    assert app.config[_config.CONFVAL]["variants"] is None
    assert "callout" in app.config[_config.CONFVAL]["directive_presets"]


_NO_SYMLINKS = pytest.mark.skipif(
    sys.platform == "win32", reason="creating a symlink needs a privilege there"
)


@_NO_SYMLINKS
def test_a_symlinked_file_follows_extend_from_the_link_s_directory(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1, as ubCode does: a symlinked ``ubproject.toml`` is named unresolved, so its
    relative ``extend`` reads the base beside the LINK, not the one beside its target."""
    real, link = tmp_path / "real", tmp_path / "link"
    _write(
        tmp_path,
        {
            "real/docs/ubproject.toml": 'extend = "../base.toml"\n',
            "real/base.toml": '[parse.template_contexts.who]\nside = "REAL"\n',
            "link/base.toml": '[parse.template_contexts.who]\nside = "LINK"\n',
            "link/docs/conf.py": WITHOUT_NEEDS,
            "link/docs/index.rst": "Case\n====\n",
        },
    )
    (link / "docs" / "ubproject.toml").symlink_to(real / "docs" / "ubproject.toml")
    app = make_app("html", srcdir=link / "docs", freshenv=True)
    reading = app.config[_config.CONFVAL]
    assert reading["template_contexts"] == {"who": {"side": "LINK"}}, reading
    assert reading["sources"]["template_contexts"] == str(link / "base.toml")


@_NO_SYMLINKS
def test_a_symlinked_file_without_extend_anchors_its_data_file_as_before(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§4.6, without sphinx-needs: the named file's own ``data_file`` is anchored where it
    always was, beside the file as named -- the link -- not beside its target."""
    real, srcdir = tmp_path / "real", tmp_path / "src"
    _write(
        tmp_path,
        {
            "real/ubproject.toml": '[variants]\ndata_file = "vd.json"\n',
            "real/vd.json": '{"edition": "real"}',
            "src/vd.json": '{"edition": "link"}',
            "src/conf.py": WITHOUT_NEEDS,
            "src/index.rst": "Case\n====\n",
        },
    )
    (srcdir / "ubproject.toml").symlink_to(real / "ubproject.toml")
    app = make_app("html", srcdir=srcdir, freshenv=True)
    assert app.config[_config.CONFVAL]["variants"] == {"edition": "link"}


@_NO_SYMLINKS
def test_a_symlink_then_a_parent_segment_reads_the_file_the_system_reads(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """§2.1: ``needs_from_toml = "lnk/../ubproject.toml"`` with ``lnk`` a symlink names, for
    the system, the file beside the link's TARGET; it is read, as before the chain was
    followed, not the one a lexical fold would name, and its findings keep the path as
    given."""
    conf, other = tmp_path / "conf", tmp_path / "other"
    _write(
        tmp_path,
        {
            "conf/ubproject.toml": '[parse.template_contexts.t]\nside = "CONF"\n',
            "other/ubproject.toml": '[parse.template_contexts.t]\nside = "OTHER"\n',
            "conf/conf.py": CONF_PY.replace(
                '"ubproject.toml"', '"lnk/../ubproject.toml"'
            ),
            "conf/index.rst": "Case\n====\n",
        },
    )
    (other / "sub").mkdir()
    (conf / "lnk").symlink_to(other / "sub")
    app = make_app("html", srcdir=conf, freshenv=True)
    reading = app.config[_config.CONFVAL]
    assert reading["template_contexts"] == {"t": {"side": "OTHER"}}, reading
    assert reading["sources"]["template_contexts"] == str(
        conf / "lnk" / ".." / "ubproject.toml"
    )
