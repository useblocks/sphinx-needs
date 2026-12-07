"""``needs.source_unread``: the ``needs_from_toml`` file declares source tables no loaded
extension reads.

``[[source.variant_sources]]``, ``[[source.mounts]]`` and the deprecated top-level
``[[mounts]]`` decide which documents a project has. sphinx-needs does not read them;
sphinx-mounts does (``variant_sources`` from 0.2.0), and so does ubCode. A build that loads
no reader for them publishes a different document set from the one ubCode reads from the
same file, and said nothing: each test here pins one side of the warning that now says so.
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


def _too_old(version: str) -> str:
    return (
        "WARNING: 'needs_from_toml' file 'ubproject.toml' declares "
        f"[[source.variant_sources]], which sphinx-mounts {version} does not read: "
        f"this build ignores it, {TAIL} "
        "Upgrade sphinx-mounts to 0.2.0 or later. [needs.source_unread]"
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
        "[[source.mounts]] or [[mounts]], and no loaded extension reads them"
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
    """The merged file is what sphinx-mounts reads, so a base's rules count."""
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
        pytest.param("[needs]\nbuild_json = true\n\nmounts = []\n", id="empty mounts"),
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


def test_a_sphinx_mounts_before_0_2_0_names_only_variant_sources(
    build, sphinx_mounts_version
):
    """The mounts arrays are read by every release; only the rules are new in 0.2.0."""
    sphinx_mounts_version("0.1.4")
    app = build(
        {"conf.py": MOUNTS_CONF, "ubproject.toml": VARIANT_SOURCES + SOURCE_MOUNTS}
    )
    assert build_warnings(app) == [_too_old("0.1.4")]


def test_a_sphinx_mounts_before_0_2_0_with_only_mounts_is_no_warning(
    build, sphinx_mounts_version
):
    sphinx_mounts_version("0.1.4")
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": NEEDS + SOURCE_MOUNTS})
    assert_no_warnings(app)


@pytest.mark.parametrize(
    "version",
    ["0.2.0", "0.2", "0.2.1", "1.0", "0.2.0.post1", None],
    ids=["0.2.0", "0.2", "0.2.1", "1.0", "post-release", "no metadata"],
)
def test_a_sphinx_mounts_reading_variant_sources_is_no_warning(
    build, sphinx_mounts_version, version
):
    """From 0.2.0 on it reads them; with no distribution metadata the version is unknown,
    and a loaded reader is given the benefit of the doubt."""
    sphinx_mounts_version(version)
    app = build({"conf.py": MOUNTS_CONF, "ubproject.toml": VARIANT_SOURCES})
    assert_no_warnings(app)
