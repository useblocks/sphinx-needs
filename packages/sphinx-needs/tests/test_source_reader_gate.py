"""``needs.source_unread``: the ``needs_from_toml`` file declares source tables no loaded
extension reads.

``[[source.variant_sources]]``, ``[[source.mounts]]`` and the deprecated top-level
``[[mounts]]`` decide which documents a project has. sphinx-needs does not read them;
sphinx-mounts does -- ``[[mounts]]`` from 0.1.0, the two ``[source]`` arrays from 0.2.0, and
a table a base file declares through ``extend`` from 0.5.0 -- and so does ubCode. A build
that loads no reader for one may publish a different document set from the one ubCode reads
from the same file, and said nothing: each test here pins one side of the warning that now
says so.
Every test is a real build, since the check runs during ``config-inited``.
"""

from __future__ import annotations

import importlib.metadata
from pathlib import Path

import pytest

from sphinx_needs.logging import WarningSubTypeDescription
from sphinx_needs_testkit import assert_no_warnings, build_warnings, warning_count

RST = "Title\n=====\n\nText.\n"

#: a ``[needs]`` table, without which the file is a ``needs.config`` warning of its own
NEEDS = "[needs]\nbuild_json = true\n\n"

VARIANT_SOURCES = """\
[variants.data]
edition = "pro"

[[source.variant_sources]]
if = "var.edition == 'pro'"
files = ["pro.rst"]
"""

SOURCE_MOUNTS = """\
[[source.mounts]]
dir = "../bundle"
mount_at = "ext"
"""

TOP_LEVEL_MOUNTS = """\
[[mounts]]
dir = "../bundle"
mount_at = "ext"
"""

TAIL = "so its document set can differ from the one ubCode reads from the same file."


def _not_loaded(
    tables: str, path: str = "ubproject.toml", *, them: bool = False
) -> str:
    pronoun = "them" if them else "it"
    return (
        f"WARNING: 'needs_from_toml' file '{path}' declares {tables}, which no loaded "
        f"extension reads: this build ignores {pronoun}, {TAIL} "
        "Add 'sphinx_mounts' to extensions. [needs.source_unread]"
    )


def _too_old(
    version: str,
    tables: str = "[[source.variant_sources]]",
    since: str = "0.2.0",
    *,
    them: bool = False,
) -> str:
    pronoun = "them" if them else "it"
    return (
        f"WARNING: 'needs_from_toml' file 'ubproject.toml' declares {tables}, which "
        f"sphinx-mounts {version} does not read: this build ignores {pronoun}, {TAIL} "
        f"Upgrade sphinx-mounts to {since} or later. [needs.source_unread]"
    )


def _conf(*lines: str, mounts: bool = False) -> str:
    extensions = '["sphinx_needs", "sphinx_mounts"]' if mounts else '["sphinx_needs"]'
    return "\n".join([f"extensions = {extensions}", *lines]) + "\n"


TOML_CONF = _conf('needs_from_toml = "ubproject.toml"')
MOUNTS_CONF = _conf('needs_from_toml = "ubproject.toml"', mounts=True)


@pytest.fixture
def build(make_app, tmp_path):
    """Write a project under ``src/`` (with a ``bundle/`` beside it for the mounts),
    build it, and return the application."""

    def _build(files: dict[str, str], **kwargs):
        srcdir = tmp_path / "src"
        bundle = tmp_path / "bundle"
        bundle.mkdir(parents=True, exist_ok=True)
        # orphans, so that no toctree has to name a page that may not be there
        (bundle / "page.rst").write_text(":orphan:\n\nExt\n===\n", encoding="utf-8")
        pages = {"index.rst": RST, "pro.rst": ":orphan:\n\nPro\n===\n"}
        for name, content in {**pages, **files}.items():
            path = srcdir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        app = make_app(srcdir=srcdir, freshenv=True, **kwargs)
        app.build()
        return app

    return _build


@pytest.fixture
def sphinx_mounts_version(monkeypatch):
    """Make the installed sphinx-mounts report *version* (or be absent, for ``None``)
    to ``importlib.metadata``, every other distribution untouched."""
    real_version = importlib.metadata.version

    def _set(version: str | None) -> None:
        def fake_version(name: str) -> str:
            if name == "sphinx-mounts":
                if version is None:
                    raise importlib.metadata.PackageNotFoundError(name)
                return version
            return real_version(name)

        monkeypatch.setattr(importlib.metadata, "version", fake_version)

    return _set


def test_the_subtype_is_registered():
    """It is listed on the configuration page's warning list, which is generated from
    this table."""
    assert WarningSubTypeDescription["source_unread"] == (
        "The needs_from_toml file declares [[source.variant_sources]], "
        "[[source.mounts]] or [[mounts]], and no loaded extension reads them: "
        "sphinx-mounts is not loaded, or is older than the release that reads them"
    )


# --- no reader loaded -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("toml", "tables"),
    [
        pytest.param(
            VARIANT_SOURCES, "[[source.variant_sources]]", id="variant_sources"
        ),
        pytest.param(SOURCE_MOUNTS, "[[source.mounts]]", id="source.mounts"),
        pytest.param(TOP_LEVEL_MOUNTS, "[[mounts]]", id="top-level mounts"),
    ],
)
def test_a_source_table_without_sphinx_mounts_warns_once(build, toml, tables):
    app = build({"conf.py": TOML_CONF, "ubproject.toml": NEEDS + toml})
    assert build_warnings(app) == [_not_loaded(tables)]


def test_every_table_found_is_named_in_one_warning(build):
    """The deprecated and the current mounts location in one file is sphinx-mounts' error
    to report; with no reader loaded, all that is said is what the file declares."""
    app = build(
        {
            "conf.py": TOML_CONF,
            "ubproject.toml": NEEDS
            + VARIANT_SOURCES
            + SOURCE_MOUNTS
            + TOP_LEVEL_MOUNTS,
        }
    )
    assert build_warnings(app) == [
        _not_loaded(
            "[[source.variant_sources]], [[source.mounts]] and [[mounts]]", them=True
        )
    ]


def test_the_path_is_named_relative_to_the_confdir(build):
    app = build(
        {
            "conf.py": _conf('needs_from_toml = "config/ubproject.toml"'),
            "config/ubproject.toml": VARIANT_SOURCES,
        }
    )
    assert build_warnings(app) == [
        _not_loaded("[[source.variant_sources]]", "config/ubproject.toml")
    ]


def test_a_table_inherited_through_extend_warns(build):
    """The merged file is what sphinx-mounts reads (from 0.5.0), so a base's rules
    count."""
    app = build(
        {
            "conf.py": TOML_CONF,
            "ubproject.toml": 'extend = "base.toml"\n\n[needs]\nbuild_json = true\n',
            "base.toml": VARIANT_SOURCES,
        }
    )
    assert build_warnings(app) == [_not_loaded("[[source.variant_sources]]")]


def test_a_file_with_only_source_tables_still_warns(build):
    """A file with no ``[needs]`` table is reported for that too, but the source tables
    are not lost behind it."""
    app = build(
        {
            "conf.py": TOML_CONF,
            "ubproject.toml": SOURCE_MOUNTS,
        }
    )
    assert warning_count(app, "needs.source_unread") == 1


def test_under_a_table_prefix_the_top_level_source_table_is_read(build):
    """sphinx-mounts reads ``[source]`` at the top level of the file whatever
    ``needs_from_toml_table`` says, so that is where the check looks."""
    app = build(
        {
            "conf.py": _conf(
                'needs_from_toml = "ubproject.toml"', 'needs_from_toml_table = ["tool"]'
            ),
            "ubproject.toml": "[tool.needs]\nbuild_json = true\n\n" + SOURCE_MOUNTS,
        }
    )
    assert build_warnings(app) == [_not_loaded("[[source.mounts]]")]


def test_the_warning_is_suppressible_under_w(build):
    app = build(
        {
            "conf.py": _conf(
                'needs_from_toml = "ubproject.toml"',
                'suppress_warnings = ["needs.source_unread"]',
            ),
            "ubproject.toml": VARIANT_SOURCES,
        },
        warningiserror=True,
    )
    assert_no_warnings(app)
    assert app.statuscode == 0


# --- nothing to report --------------------------------------------------------------------


def test_sphinx_mounts_loaded_by_another_extension(build):
    """What counts is what Sphinx loaded, not what ``extensions`` lists: an extension
    whose ``setup`` loads sphinx-mounts is a reader too."""
    app = build(
        {
            "conf.py": "import os, sys\n"
            "sys.path.insert(0, os.path.dirname(__file__))\n"
            + _conf(
                'needs_from_toml = "ubproject.toml"',
                'extensions.append("gate_loads_sphinx_mounts")',
            ),
            "gate_loads_sphinx_mounts.py": "def setup(app):\n"
            '    app.setup_extension("sphinx_mounts")\n'
            '    return {"parallel_read_safe": True}\n',
            "ubproject.toml": VARIANT_SOURCES + SOURCE_MOUNTS,
        }
    )
    assert_no_warnings(app)
    assert Path(app.outdir, "ext", "page.html").is_file()


def test_sphinx_mounts_loaded_from_conf_py_setup(build):
    app = build(
        {
            "conf.py": _conf('needs_from_toml = "ubproject.toml"')
            + "\ndef setup(app):\n    app.setup_extension('sphinx_mounts')\n",
            "ubproject.toml": VARIANT_SOURCES + SOURCE_MOUNTS,
        }
    )
    assert_no_warnings(app)
    assert Path(app.outdir, "ext", "page.html").is_file()


def test_sphinx_mounts_loaded_by_its_module_name(build):
    """``sphinx_mounts.extension`` holds the ``setup`` the package re-exports; listing
    it loads the same reader under another name."""
    app = build(
        {
            "conf.py": _conf('needs_from_toml = "ubproject.toml"').replace(
                '["sphinx_needs"]', '["sphinx_needs", "sphinx_mounts.extension"]'
            ),
            "ubproject.toml": VARIANT_SOURCES + SOURCE_MOUNTS,
        }
    )
    assert_no_warnings(app)
    assert Path(app.outdir, "ext", "page.html").is_file()


def test_sphinx_mounts_loaded_reads_them(build):
    app = build(
        {"conf.py": MOUNTS_CONF, "ubproject.toml": VARIANT_SOURCES + SOURCE_MOUNTS}
    )
    assert_no_warnings(app)
    assert Path(app.outdir, "ext", "page.html").is_file()


def test_sphinx_mounts_loaded_reads_the_deprecated_location(build):
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": NEEDS + TOP_LEVEL_MOUNTS})
    # sphinx-mounts' own deprecation, and nothing of ours
    assert warning_count(app, "needs.source_unread") == 0
    assert warning_count(app, "mounts.deprecated_location") == 1


def test_no_needs_from_toml_is_no_warning(build):
    """sphinx-needs reads no file, so it has nothing to say about one."""
    app = build({"conf.py": _conf(), "ubproject.toml": VARIANT_SOURCES})
    assert_no_warnings(app)


@pytest.mark.parametrize(
    "toml",
    [
        pytest.param("[needs]\nbuild_json = true\n", id="no source table"),
        pytest.param(
            '[needs]\nbuild_json = true\n\n[source]\ndir = "."\n',
            id="other source keys",
        ),
        pytest.param(
            "[needs]\nbuild_json = true\n\n[source]\nvariant_sources = []\nmounts = []\n",
            id="empty arrays",
        ),
        # top-level keys come before the first table header, or they are the table's
        pytest.param("mounts = []\n\n[needs]\nbuild_json = true\n", id="empty mounts"),
        pytest.param(
            'source = "docs"\n\n[needs]\nbuild_json = true\n', id="source a string"
        ),
        pytest.param(
            "source = 1\n\n[needs]\nbuild_json = true\n", id="source an integer"
        ),
    ],
)
def test_a_file_without_source_tables_is_no_warning(build, toml):
    app = build({"conf.py": TOML_CONF, "ubproject.toml": toml})
    assert_no_warnings(app)


# --- the version gate ---------------------------------------------------------------------


def test_a_sphinx_mounts_before_0_2_0_with_variant_sources_warns(
    build, sphinx_mounts_version
):
    sphinx_mounts_version("0.1.4")
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": VARIANT_SOURCES})
    assert build_warnings(app) == [_too_old("0.1.4")]


def test_a_sphinx_mounts_before_0_2_0_names_both_source_arrays(
    build, sphinx_mounts_version
):
    """0.2.0 made ``[source]`` readable: 0.1.x reads the top-level ``[[mounts]]``
    alone, so ``[[source.mounts]]`` is as unread there as the rules."""
    sphinx_mounts_version("0.1.4")
    app = build(
        {"conf.py": MOUNTS_CONF, "ubproject.toml": VARIANT_SOURCES + SOURCE_MOUNTS}
    )
    assert build_warnings(app) == [
        _too_old("0.1.4", "[[source.variant_sources]] and [[source.mounts]]", them=True)
    ]


def test_a_sphinx_mounts_before_0_2_0_with_source_mounts_warns(
    build, sphinx_mounts_version
):
    sphinx_mounts_version("0.1.4")
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": NEEDS + SOURCE_MOUNTS})
    assert build_warnings(app) == [_too_old("0.1.4", "[[source.mounts]]")]


def test_the_top_level_mounts_is_read_by_every_release(build, sphinx_mounts_version):
    sphinx_mounts_version("0.1.0")
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": NEEDS + TOP_LEVEL_MOUNTS})
    # sphinx-mounts' own deprecation, and nothing of ours
    assert warning_count(app, "needs.source_unread") == 0
    assert warning_count(app, "mounts.deprecated_location") == 1


# --- a table a base file declares: read through `extend` from 0.5.0 ---------------------

EXTENDING = 'extend = "base.toml"\n\n' + NEEDS


@pytest.mark.parametrize(
    ("base", "tables"),
    [
        pytest.param(
            VARIANT_SOURCES,
            "[[source.variant_sources]] (inherited through extend)",
            id="variant_sources",
        ),
        pytest.param(
            NEEDS + SOURCE_MOUNTS,
            "[[source.mounts]] (inherited through extend)",
            id="source.mounts",
        ),
        pytest.param(
            NEEDS + TOP_LEVEL_MOUNTS,
            "[[mounts]] (inherited through extend)",
            id="top-level mounts",
        ),
    ],
)
def test_a_sphinx_mounts_before_0_5_0_does_not_read_an_inherited_table(
    build, sphinx_mounts_version, base, tables
):
    """0.2.0 to 0.4.x read the named file alone, so a table only a base declares is
    lost there, even one the release reads in the named file."""
    sphinx_mounts_version("0.4.0")
    app = build(
        {"conf.py": MOUNTS_CONF, "ubproject.toml": EXTENDING, "base.toml": base}
    )
    assert [w for w in build_warnings(app) if "[needs.source_unread]" in w] == [
        _too_old("0.4.0", tables, "0.5.0")
    ]


def test_an_inherited_table_beside_an_own_one_names_only_the_inherited(
    build, sphinx_mounts_version
):
    sphinx_mounts_version("0.4.0")
    app = build(
        {
            "conf.py": MOUNTS_CONF,
            "ubproject.toml": EXTENDING + SOURCE_MOUNTS,
            "base.toml": VARIANT_SOURCES,
        }
    )
    assert build_warnings(app) == [
        _too_old(
            "0.4.0", "[[source.variant_sources]] (inherited through extend)", "0.5.0"
        )
    ]


def test_an_inherited_table_under_0_2_0_asks_for_0_5_0(build, sphinx_mounts_version):
    sphinx_mounts_version("0.1.4")
    app = build(
        {
            "conf.py": MOUNTS_CONF,
            "ubproject.toml": EXTENDING + SOURCE_MOUNTS,
            "base.toml": VARIANT_SOURCES,
        }
    )
    assert build_warnings(app) == [
        _too_old(
            "0.1.4",
            "[[source.variant_sources]] (inherited through extend) and [[source.mounts]]",
            "0.5.0",
            them=True,
        )
    ]


# The two mounts spellings are ONE setting in sphinx-mounts: the nearest file declaring
# EITHER wins (`_extract_toml_mounts` in sphinx_mounts/config.py; its 0.5.0 changelog), while
# ub-project merges them as two keys. So a base's spelling the file shadows is read by no
# release, and is neither inherited nor unread.


@pytest.mark.parametrize(
    ("own", "base"),
    [
        pytest.param(SOURCE_MOUNTS, TOP_LEVEL_MOUNTS, id="file source.mounts"),
        pytest.param(TOP_LEVEL_MOUNTS, SOURCE_MOUNTS, id="file top-level mounts"),
    ],
)
def test_a_mounts_spelling_the_file_shadows_is_not_inherited(
    build, sphinx_mounts_version, own, base
):
    """The migration shape: a file replaces its base's ``[[mounts]]`` with
    ``[[source.mounts]]`` (or the reverse). Every release from the file's spelling on
    reads the file's own array, so the document sets agree."""
    sphinx_mounts_version("0.4.0")
    app = build(
        {
            "conf.py": MOUNTS_CONF,
            "ubproject.toml": EXTENDING + own,
            "base.toml": NEEDS + base,
        }
    )
    assert warning_count(app, "needs.source_unread") == 0


def test_a_mounts_spelling_the_file_shadows_is_not_named(build):
    app = build(
        {
            "conf.py": TOML_CONF,
            "ubproject.toml": EXTENDING + SOURCE_MOUNTS,
            "base.toml": NEEDS + TOP_LEVEL_MOUNTS,
        }
    )
    assert build_warnings(app) == [_not_loaded("[[source.mounts]]")]


def test_an_empty_mounts_in_the_file_shadows_the_base(build):
    """``mounts = []`` declares the setting: the file says it has no mounts, and the
    base's ``[[source.mounts]]`` is read by no release of sphinx-mounts."""
    app = build(
        {
            "conf.py": TOML_CONF,
            "ubproject.toml": 'extend = "base.toml"\nmounts = []\n\n' + NEEDS,
            "base.toml": NEEDS + SOURCE_MOUNTS,
        }
    )
    assert_no_warnings(app)


def test_a_sphinx_mounts_from_0_5_0_reads_an_inherited_table(
    build, sphinx_mounts_version
):
    sphinx_mounts_version("0.5.0")
    app = build(
        {
            "conf.py": MOUNTS_CONF,
            "ubproject.toml": EXTENDING,
            "base.toml": VARIANT_SOURCES + SOURCE_MOUNTS,
        }
    )
    assert_no_warnings(app)


@pytest.mark.parametrize(
    "version",
    ["0.2.0", "0.2", "0.2.1", "1.0", "0.2.0.post1", None],
    ids=["0.2.0", "0.2", "0.2.1", "1.0", "post-release", "no metadata"],
)
def test_a_sphinx_mounts_reading_variant_sources_is_no_warning(
    build, sphinx_mounts_version, version
):
    """From 0.2.0 on it reads them in the named file; with no distribution metadata the
    version is unknown, and a loaded reader is given the benefit of the doubt."""
    sphinx_mounts_version(version)
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": VARIANT_SOURCES})
    assert_no_warnings(app)
