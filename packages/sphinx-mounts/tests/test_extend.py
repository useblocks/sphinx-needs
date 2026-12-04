"""``extend``: a ``ubproject.toml`` read with every file it inherits from.

A project file may name one base in a top-level ``extend`` key, and the base a
further one. Both readers of the file -- the mounts array and the variant
sources with the variant data -- read the whole chain through ub-project
(``load_project`` and ``merge``), with ubCode's rule for each table:

* ``[[source.mounts]]`` and ``[[source.variant_sources]]`` are each taken WHOLE
  from the nearest file that declares them -- a child declaring one mount does
  not keep its base's three (ubCode's
  ``test_config_read.rs::extend_replaces_the_whole_mounts_list``);
* ``[source] dir`` and ``[project] srcdir`` are merged key by key;
* ``[variants]`` across the chain: ``data`` deep, the nearest ``data_file``.

Every relative path is anchored at the directory of the file that SET it, never
the named file's, because ubCode anchors each file's paths before it merges the
chain. Every base here therefore sits in a different directory from the file
that extends it, at a depth where anchoring at the wrong one names a different
path.

The chain mechanics themselves (normalisation, the refusals' wording) are
ub-project's and tested there; what is tested here is that this extension reads
through them and routes a refusal as the ``TomlConfigError`` a bad file is.
"""

from __future__ import annotations

import json
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sphinx_mounts import config as mount_config
from sphinx_mounts import extension as mount_extension
from sphinx_mounts import warnings as mount_warnings
from sphinx_mounts.config import (
    TomlConfigError,
    VariantRuleError,
    load_mounts_from_toml,
    load_variant_sources_from_toml,
)
from tests.test_variant_sources import _build, _pages, make_project

#: Both readers of the file: the mounts array, and the variant sources.
_TOML_READERS = [
    pytest.param(load_mounts_from_toml, id="mounts"),
    pytest.param(load_variant_sources_from_toml, id="variant-sources"),
]


@pytest.fixture(autouse=True)
def _detach_filters():
    """Keep the process-global logger filters from leaking between tests."""
    yield
    mount_warnings.remove_downgrade_filters()


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return path


def _chain(tmp_path: Path, base: str, child: str) -> tuple[Path, Path]:
    """A child ``proj/ubproject.toml`` extending ``shared/deep/base.toml``.

    Two levels apart on purpose: a path the base writes as ``bundle`` is
    ``shared/deep/bundle`` at the base's directory and ``proj/bundle`` at the
    child's, so a reader anchoring at the wrong file names the wrong directory.

    :return: ``(child, base)``.
    """
    base_path = _write(tmp_path / "shared" / "deep" / "base.toml", base)
    child_path = _write(
        tmp_path / "proj" / "ubproject.toml",
        'extend = "../shared/deep/base.toml"\n' + textwrap.dedent(child).lstrip(),
    )
    return child_path, base_path


# ---------------------------------------------------------------------------
# The mounts array
# ---------------------------------------------------------------------------


class TestMounts:
    @pytest.mark.parametrize(
        ("child_body", "expected"),
        [
            pytest.param(
                '[[source.mounts]]\ndir = "../c1"\nmount_at = "c1"\n',
                ["c1"],
                id="child-declares-one",
            ),
            pytest.param("", ["p1", "p2"], id="child-declares-none"),
        ],
    )
    def test_extend_replaces_the_whole_mounts_list(
        self, tmp_path: Path, child_body: str, expected: list[str]
    ) -> None:
        """ubCode's ``extend_replaces_the_whole_mounts_list``, case for case.

        The array is one value, taken whole from the nearest file that declares
        it: a child declaring one mount silently losing its base's two is what
        ubCode documents, and what this reader must agree with.
        """
        _write(
            tmp_path / "parent.toml",
            """
            virtual = true
            [[source.mounts]]
            dir = "../p1"
            mount_at = "p1"

            [[source.mounts]]
            dir = "../p2"
            mount_at = "p2"
            """,
        )
        child = tmp_path / "child.toml"
        child.write_text(f'extend = "parent.toml"\n{child_body}', encoding="utf-8")
        raw = load_mounts_from_toml(child)
        assert raw is not None
        assert [mount["mount_at"] for mount in raw] == expected

    def test_an_inherited_mount_is_anchored_at_the_base_directory(
        self, tmp_path: Path
    ) -> None:
        """``dir`` and ``files`` written in a base resolve where the base is."""
        child, _ = _chain(
            tmp_path,
            """
            [[source.mounts]]
            dir = "bundle"
            mount_at = "a"

            [[source.mounts]]
            files = ["picked/one.rst"]
            mount_at = "b"
            """,
            "",
        )
        raw = load_mounts_from_toml(child)
        assert raw is not None
        base_dir = tmp_path / "shared" / "deep"
        assert raw[0]["dir"] == str((base_dir / "bundle").resolve())
        assert raw[1]["files"] == [str((base_dir / "picked" / "one.rst").resolve())]

    def test_a_child_mount_is_anchored_at_the_child_directory(
        self, tmp_path: Path
    ) -> None:
        """The child's array replaces the base's, and is anchored where the child is."""
        child, _ = _chain(
            tmp_path,
            '[[source.mounts]]\ndir = "bundle"\nmount_at = "base"\n',
            '[[source.mounts]]\ndir = "bundle"\nmount_at = "child"\n',
        )
        raw = load_mounts_from_toml(child)
        assert raw is not None
        assert [mount["mount_at"] for mount in raw] == ["child"]
        assert raw[0]["dir"] == str((tmp_path / "proj" / "bundle").resolve())

    def test_an_empty_child_array_overrides_the_base(self, tmp_path: Path) -> None:
        """``mounts = []`` is a declaration in a child too: the project has none."""
        child, _ = _chain(
            tmp_path,
            '[[source.mounts]]\ndir = "bundle"\nmount_at = "base"\n',
            "[source]\nmounts = []\n",
        )
        assert load_mounts_from_toml(child) == []

    def test_the_deprecated_spelling_is_inherited_and_reported_at_its_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A base's top-level ``[[mounts]]`` is read like any other key, whole.

        ubCode does not read the deprecated spelling at all; merged by the
        default rule it is taken whole from the nearest file, so a project whose
        base has not migrated keeps its mounts here. The deprecation names the
        file to edit: the base, not the file that extends it.
        """
        reported: list[str] = []
        monkeypatch.setattr(
            mount_config,
            "log_warning",
            lambda _logger, message, _topic: reported.append(message),
        )
        child, base = _chain(
            tmp_path, '[[mounts]]\ndir = "bundle"\nmount_at = "a"\n', ""
        )
        raw = load_mounts_from_toml(child)
        assert raw is not None
        assert raw[0]["dir"] == str((base.parent / "bundle").resolve())
        assert len(reported) == 1, reported
        assert f"in {base} is deprecated" in reported[0]

    def test_both_spellings_across_the_chain_are_refused_naming_each_file(
        self, tmp_path: Path
    ) -> None:
        """One project, two declarations: still the hard error, with both files named.

        Letting the nearer file win would make the effective mount list depend
        on a precedence rule between the two spellings that nobody reading
        either file can see -- the reason the error exists in one file.
        """
        child, base = _chain(
            tmp_path,
            '[[mounts]]\ndir = "a"\n',
            '[[source.mounts]]\ndir = "b"\n',
        )
        with pytest.raises(TomlConfigError) as info:
            load_mounts_from_toml(child)
        message = str(info.value)
        assert f"{child} declares mounts in two places" in message
        assert f"[[source.mounts]] (in {child})" in message
        assert f"[[mounts]] (in {base})" in message

    def test_a_shape_error_names_the_base_that_wrote_it(self, tmp_path: Path) -> None:
        child, base = _chain(tmp_path, "[source]\nmounts = [1]\n", "")
        with pytest.raises(TomlConfigError) as info:
            load_mounts_from_toml(child)
        assert f"entry 0 of `[[source.mounts]]` in {base}" in str(info.value)


# ---------------------------------------------------------------------------
# The variant sources, and the source root they anchor at
# ---------------------------------------------------------------------------


class TestVariantSources:
    def test_inherited_rules_are_read_and_attributed_to_the_base(
        self, tmp_path: Path
    ) -> None:
        child, base = _chain(
            tmp_path,
            """
            [[source.variant_sources]]
            if = "var.edition == 'pro'"
            files = ["pro/**"]
            """,
            "",
        )
        spec = load_variant_sources_from_toml(child)
        assert spec is not None
        assert spec.toml_path == child
        assert spec.rules_path == base
        assert spec.declared
        assert [rule.files for rule in spec.rules] == [("pro/**",)]

    def test_a_child_rule_array_replaces_the_base_s_whole(self, tmp_path: Path) -> None:
        child, _ = _chain(
            tmp_path,
            """
            [[source.variant_sources]]
            if = "var.a"
            files = ["a/**"]

            [[source.variant_sources]]
            if = "var.b"
            files = ["b/**"]
            """,
            """
            [[source.variant_sources]]
            if = "var.c"
            files = ["c/**"]
            """,
        )
        spec = load_variant_sources_from_toml(child)
        assert spec is not None
        assert spec.rules_path == child
        assert [rule.condition for rule in spec.rules] == ["var.c"]

    @pytest.mark.parametrize(
        ("table", "key"),
        [
            pytest.param("source", "dir", id="source-dir"),
            pytest.param("project", "srcdir", id="project-srcdir"),
        ],
    )
    def test_an_inherited_source_root_is_anchored_at_the_base_directory(
        self, tmp_path: Path, table: str, key: str
    ) -> None:
        child, base = _chain(tmp_path, f'[{table}]\n{key} = "src"\n', "")
        spec = load_variant_sources_from_toml(child)
        assert spec is not None
        assert spec.source_root == (base.parent / "src").resolve()

    def test_a_child_source_dir_overrides_the_base_s_key_by_key(
        self, tmp_path: Path
    ) -> None:
        """``[source]`` merges key by key: the child's ``dir``, the base's rules."""
        child, base = _chain(
            tmp_path,
            """
            [source]
            dir = "src"

            [[source.variant_sources]]
            if = "var.a"
            files = ["a/**"]
            """,
            '[source]\ndir = "docs"\n',
        )
        spec = load_variant_sources_from_toml(child)
        assert spec is not None
        assert spec.source_root == (tmp_path / "proj" / "docs").resolve()
        assert spec.rules_path == base
        assert [rule.condition for rule in spec.rules] == ["var.a"]

    def test_without_a_source_root_rules_anchor_where_they_were_written(
        self, tmp_path: Path
    ) -> None:
        """ubCode anchors each file's rule globs at that file's own directory."""
        child, base = _chain(
            tmp_path,
            '[[source.variant_sources]]\nif = "var.a"\nfiles = ["a/**"]\n',
            "",
        )
        spec = load_variant_sources_from_toml(child)
        assert spec is not None
        assert spec.source_root == base.parent.resolve()

    def test_a_single_file_still_anchors_at_its_own_directory(
        self, tmp_path: Path
    ) -> None:
        toml = _write(
            tmp_path / "ubproject.toml",
            '[[source.variant_sources]]\nif = "var.a"\nfiles = ["a/**"]\n',
        )
        spec = load_variant_sources_from_toml(toml)
        assert spec is not None
        assert spec.rules_path == toml
        assert spec.source_root == tmp_path.resolve()

    def test_a_rule_shape_error_names_the_base_that_wrote_it(
        self, tmp_path: Path
    ) -> None:
        child, base = _chain(
            tmp_path, '[[source.variant_sources]]\nif = 1\nfiles = ["a"]\n', ""
        )
        with pytest.raises(TomlConfigError) as info:
            load_variant_sources_from_toml(child)
        assert f"of `[[source.variant_sources]]` in {base}" in str(info.value)


# ---------------------------------------------------------------------------
# A chain that cannot be followed
# ---------------------------------------------------------------------------


class TestRefusals:
    """A broken chain is a ``TomlConfigError``, as an invalid file is."""

    @pytest.mark.parametrize("read", _TOML_READERS)
    def test_a_missing_base_is_refused_naming_it(
        self, tmp_path: Path, read: Callable[[Path], Any]
    ) -> None:
        child = _write(tmp_path / "ubproject.toml", 'extend = "nope/base.toml"\n')
        with pytest.raises(TomlConfigError) as info:
            read(child)
        message = str(info.value)
        assert message.startswith("sphinx-mounts: failed to parse TOML config ")
        assert str(tmp_path / "nope" / "base.toml") in message
        assert f"extended by {child}" in message

    @pytest.mark.parametrize("read", _TOML_READERS)
    def test_a_cycle_is_refused(
        self, tmp_path: Path, read: Callable[[Path], Any]
    ) -> None:
        child = _write(tmp_path / "ubproject.toml", 'extend = "base.toml"\n')
        _write(tmp_path / "base.toml", 'extend = "ubproject.toml"\n')
        with pytest.raises(TomlConfigError, match="circular `extend`"):
            read(child)

    @pytest.mark.parametrize("read", _TOML_READERS)
    def test_an_invalid_base_is_refused_naming_it(
        self, tmp_path: Path, read: Callable[[Path], Any]
    ) -> None:
        child, base = _chain(tmp_path, "not = valid = toml\n", "")
        with pytest.raises(TomlConfigError) as info:
            read(child)
        assert f"{base}: invalid TOML: " in str(info.value)


# ---------------------------------------------------------------------------
# A real build: the mounts, the rules and the variant data from a base
# ---------------------------------------------------------------------------

#: The base: one mount and the variant data. ``../../bundle`` is the bundle
#: only from ``shared/deep/``; from ``proj/`` it names a directory above
#: ``tmp_path``.
_BASE = """
[[source.mounts]]
dir = "../../bundle"
mount_at = "mnt"

[variants]
data_file = "vd.json"

[variants.data]
edition = "pro"
"""

#: The child: the rules, and nothing else.
_CHILD = """
extend = "../shared/deep/base.toml"

[[source.variant_sources]]
if = "var.edition == 'pro'"
files = ["hostgated.rst"]

[[source.variant_sources]]
if = "var.cpu == 'arm'"
files = ["gated/**"]
"""


def _extending_project(tmp_path: Path) -> Path:
    """The host project of ``make_project`` with its file extending a base.

    The base's data file says ``cpu = "arm"``; a decoy beside the child says
    ``cpu = "x86"``, so reading the data file at the child's directory instead
    of the base's gates ``gated/**`` off.
    """
    confdir, _ = make_project(tmp_path, toml=_CHILD)
    base_dir = tmp_path / "shared" / "deep"
    _write(base_dir / "base.toml", _BASE)
    (base_dir / "vd.json").write_text(
        json.dumps({"edition": "basic", "cpu": "arm"}), encoding="utf-8"
    )
    (confdir / "vd.json").write_text(
        json.dumps({"edition": "basic", "cpu": "x86"}), encoding="utf-8"
    )
    return confdir


def test_a_build_reads_mounts_and_variant_data_from_the_base(make_app, tmp_path):
    """The mount, the inline data and the data file all come from the base.

    ``mnt/index.html`` exists only if the base's mount is read and anchored at
    the base; ``hostgated.html`` only if the base's inline ``edition = "pro"``
    is read over its data file; ``gated/*`` only if the data file is the
    base's (``cpu = "arm"``), not the decoy beside the child.
    """
    confdir = _extending_project(tmp_path)
    app = _build(make_app, confdir)
    warnings = app._warning.getvalue()
    assert "mounts.variant_rule_unevaluable" not in warnings, warnings
    pages = _pages(app)
    assert {"mnt/index.html", "hostgated.html", "gated/a.html"} <= pages, pages


def test_a_build_with_rules_only_in_a_distant_base_is_refused(make_app, tmp_path):
    """Rules from a base, with no source root set, anchor at the base.

    That is not Sphinx's source directory, so no rule glob can be expressed as
    an ``exclude_patterns`` entry: the layout guard refuses, naming the base
    as the file that declares the rules, rather than gating the host tree with
    globs written for a different one.
    """
    confdir, _ = make_project(tmp_path, toml='extend = "../shared/deep/base.toml"\n')
    base = _write(
        tmp_path / "shared" / "deep" / "base.toml",
        """
        [[source.variant_sources]]
        if = "var.edition == 'pro'"
        files = ["hostgated.rst"]

        [variants.data]
        edition = "basic"
        """,
    )
    with pytest.raises(VariantRuleError) as info:
        _build(make_app, confdir)
    message = str(info.value)
    assert f"`{base.resolve()}` declares `[[source.variant_sources]]`" in message
    assert "[mounts.variant_layout]" in message


def test_a_dash_d_override_removes_the_key_from_every_file_of_the_chain(tmp_path):
    """``-D needs_variant_data_file`` removes the key as sphinx-needs removes it.

    The reader strips an overridden key before reading the file sphinx-needs
    is pointed at; across a chain that means from every file, or a base's
    ``data_file`` comes back through the merge as though no ``-D`` was given.
    """
    child, _ = _chain(
        tmp_path,
        '[variants]\ndata_file = "vd.json"\n\n[needs]\nvariant_data_file = "vd.json"\n',
        '[variants.data]\nedition = "pro"\n',
    )
    spec = load_variant_sources_from_toml(child)
    assert spec is not None

    class _Config:
        overrides = {"needs_variant_data_file": "other.json"}

    stripped = mount_extension._without_overridden(spec.chain, _Config())
    merged = stripped.merge().data
    assert merged["variants"] == {"data": {"edition": "pro"}}
    assert merged["needs"] == {}
    # copied along the path: the files read are untouched
    assert spec.chain.files[1].data["variants"] == {"data_file": "vd.json"}
