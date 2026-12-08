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
import sys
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
from tests.test_variant_sources import (
    _build,
    _pages,
    _stub_conf,
    make_project,
)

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
        assert f"in {base.as_posix()} is deprecated" in reported[0]

    @pytest.mark.parametrize(
        ("base_body", "child_body", "expected", "deprecated_in"),
        [
            pytest.param(
                '[[mounts]]\ndir = "a"\nmount_at = "base"\n',
                '[[source.mounts]]\ndir = "b"\nmount_at = "child"\n',
                ["child"],
                None,
                id="child-migrated-over-a-deprecated-base",
            ),
            pytest.param(
                '[[source.mounts]]\ndir = "a"\nmount_at = "base"\n',
                '[[mounts]]\ndir = "b"\nmount_at = "child"\n',
                ["child"],
                "child",
                id="deprecated-child-over-a-migrated-base",
            ),
            pytest.param(
                '[[mounts]]\ndir = "a"\nmount_at = "base"\n',
                "[source]\nmounts = []\n",
                [],
                None,
                id="empty-child-over-a-deprecated-base",
            ),
        ],
    )
    def test_the_two_spellings_are_one_setting_across_the_chain(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        base_body: str,
        child_body: str,
        expected: list[str],
        deprecated_in: str | None,
    ) -> None:
        """The nearest file declaring EITHER spelling wins, whole.

        ``[[mounts]]`` is the deprecated name of ``[[source.mounts]]``: one
        setting. Merged as two keys, a child could never replace a base's
        deprecated array with the recommended one -- the migration path of a
        project inheriting a base it cannot edit.
        """
        reported: list[str] = []
        monkeypatch.setattr(
            mount_config,
            "log_warning",
            lambda _logger, message, _topic: reported.append(message),
        )
        child, _ = _chain(tmp_path, base_body, child_body)
        raw = load_mounts_from_toml(child)
        assert raw is not None
        assert [mount["mount_at"] for mount in raw] == expected
        if deprecated_in is None:
            assert reported == []
        else:
            assert len(reported) == 1, reported
            assert f"in {child.as_posix()} is deprecated" in reported[0]

    def test_three_hops_take_the_nearest_spelling(self, tmp_path: Path) -> None:
        """top-level / source / top-level: the middle file's array, from the middle."""
        _write(tmp_path / "a" / "b" / "c.toml", '[[mounts]]\nmount_at = "far"\n')
        _write(
            tmp_path / "a" / "b.toml",
            'extend = "b/c.toml"\n[[source.mounts]]\ndir = "m"\nmount_at = "mid"\n',
        )
        child = _write(tmp_path / "ubproject.toml", 'extend = "a/b.toml"\n')
        raw = load_mounts_from_toml(child)
        assert raw is not None
        assert [mount["mount_at"] for mount in raw] == ["mid"]
        assert raw[0]["dir"] == str((tmp_path / "a" / "m").resolve())

    def test_both_spellings_in_one_file_of_the_chain_are_refused_naming_it(
        self, tmp_path: Path
    ) -> None:
        """Within ONE file the two spellings are still the hard error, base or not."""
        child, base = _chain(
            tmp_path,
            '[[mounts]]\ndir = "a"\n\n[[source.mounts]]\ndir = "b"\n',
            "",
        )
        with pytest.raises(TomlConfigError) as info:
            load_mounts_from_toml(child)
        message = str(info.value)
        assert f"{base.as_posix()} declares mounts in two places" in message
        assert "[[source.mounts]] and [[mounts]]" in message

    @pytest.mark.parametrize(
        "child_body",
        [
            '[[source.mounts]]\ndir = "c"\nmount_at = "child"\n',
            "[source]\nmounts = []\n",
        ],
        ids=["child-array", "child-empty"],
    )
    def test_a_base_declaring_both_is_refused_even_when_a_child_replaces_it(
        self, tmp_path: Path, child_body: str
    ) -> None:
        """Rule 1 applies PER FILE, not only to the file the array comes from.

        The base is malformed whoever inherits it, and ubCode refuses it at
        parse, before the fold; checking only the nearest declaring file let
        one reader build a project the other refuses.
        """
        child, base = _chain(
            tmp_path,
            '[[mounts]]\ndir = "a"\n\n[[source.mounts]]\ndir = "b"\n',
            child_body,
        )
        with pytest.raises(TomlConfigError) as info:
            load_mounts_from_toml(child)
        assert f"{base.as_posix()} declares mounts in two places" in str(info.value)

    def test_a_shape_error_names_the_base_that_wrote_it(self, tmp_path: Path) -> None:
        child, base = _chain(tmp_path, "[source]\nmounts = [1]\n", "")
        with pytest.raises(TomlConfigError) as info:
            load_mounts_from_toml(child)
        assert f"entry 0 of `[[source.mounts]]` in {base.as_posix()}" in str(info.value)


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
    # the fix is in the project's OWN file, never the shared base every other
    # project extending it would move with: from the child, the source directory
    # is `.`
    child = confdir.resolve() / "ubproject.toml"
    assert "do not edit that shared file" in message, message
    assert f"in its own file, `{child}` — `[source] dir = '.'`" in message, message
    assert f"source root in `{base.resolve()}`" not in message, message


def test_rules_of_the_named_file_keep_the_hint_for_that_file(make_app, tmp_path):
    """The named file's own rules, in a file that also extends a base: the two
    remedies as before -- move the file, or set ``dir`` in it.

    Its ``dir = "sub"`` anchors the rules away from ``srcdir`` (the directory
    the file is in), so the hint from that file is ``.``.
    """
    confdir, _ = make_project(
        tmp_path,
        toml='extend = "../shared/deep/base.toml"\n\n'
        '[source]\ndir = "sub"\n\n'
        "[[source.variant_sources]]\n"
        "if = \"var.edition == 'pro'\"\n"
        'files = ["hostgated.rst"]\n',
    )
    _write(
        tmp_path / "shared" / "deep" / "base.toml",
        '[variants.data]\nedition = "basic"\n',
    )
    with pytest.raises(VariantRuleError) as info:
        _build(make_app, confdir)
    message = str(info.value)
    named = confdir.resolve() / "ubproject.toml"
    assert f"`{named}` declares `[[source.variant_sources]]`" in message, message
    assert "Either move `ubproject.toml` beside the source directory" in message
    assert f"file you already have, `{named}` — `[source] dir = '.'`" in message
    assert "do not edit" not in message, message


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


# ---------------------------------------------------------------------------
# Every file held to the types of the keys read (ubCode's typed per-file read)
# ---------------------------------------------------------------------------

_SYMLINKS = pytest.mark.skipif(
    sys.platform == "win32", reason="creating a symlink needs a privilege there"
)


class TestTypesPerFile:
    @pytest.mark.parametrize("read", _TOML_READERS)
    @pytest.mark.parametrize(
        ("base_body", "child_body", "named"),
        [
            pytest.param(
                "[source]\ndir = 3\n", '[source]\ndir = "."\n', "dir", id="dir"
            ),
            pytest.param(
                "[source]\nmounts = 3\n",
                "[source]\nmounts = []\n",
                "mounts",
                id="mounts",
            ),
            pytest.param(
                "[source]\nvariant_sources = 3\n",
                "[source]\nvariant_sources = []\n",
                "variant_sources",
                id="variant-sources",
            ),
            pytest.param(
                "[project]\nsrcdir = 3\n",
                '[project]\nsrcdir = "."\n',
                "srcdir",
                id="srcdir",
            ),
            pytest.param(
                "source = 3\n", "[source]\nmounts = []\n", "[source]", id="source"
            ),
            pytest.param(
                "project = 3\n", '[project]\nsrcdir = "."\n', "[project]", id="project"
            ),
        ],
    )
    def test_a_wrong_type_in_a_base_is_refused_though_the_child_replaces_it(
        self,
        tmp_path: Path,
        read: Callable[[Path], Any],
        base_body: str,
        child_body: str,
        named: str,
    ) -> None:
        """ubCode reads every file against its typed schema before it merges any.

        So a value the child replaces is still refused when it has the wrong
        type, and the message names the BASE -- the file to edit.
        """
        child, base = _chain(tmp_path, base_body, child_body)
        with pytest.raises(TomlConfigError) as info:
            read(child)
        message = str(info.value)
        assert message.startswith(f"sphinx-mounts: {base}: "), message
        assert named in message, message

    def test_an_unread_srcdir_of_the_wrong_type_is_refused_in_one_file(
        self, tmp_path: Path
    ) -> None:
        """No ``extend``: ``[project] srcdir`` is held to a string even where
        ``[source] dir`` makes it unread, as ubCode holds it."""
        toml = _write(
            tmp_path / "ubproject.toml",
            '[source]\ndir = "."\n\n[project]\nsrcdir = 3\n',
        )
        with pytest.raises(TomlConfigError) as info:
            load_variant_sources_from_toml(toml)
        assert str(info.value).startswith(f"sphinx-mounts: {toml}: [project] srcdir")


# ---------------------------------------------------------------------------
# A symlinked named file: `extend` is followed from the LINK's directory
# ---------------------------------------------------------------------------


@_SYMLINKS
class TestSymlinkedNamedFile:
    def _link(self, tmp_path: Path, named_body: str) -> Path:
        """``link/docs/ubproject.toml`` -> ``real/docs/ubproject.toml``, with a
        base beside each ``docs``: only the link's is the one ubCode reads."""
        _write(tmp_path / "real" / "docs" / "ubproject.toml", named_body)
        _write(
            tmp_path / "real" / "base.toml",
            '[[source.mounts]]\ndir = "bundle"\nmount_at = "real"\n',
        )
        _write(
            tmp_path / "link" / "base.toml",
            '[[source.mounts]]\ndir = "bundle"\nmount_at = "link"\n',
        )
        link = tmp_path / "link" / "docs" / "ubproject.toml"
        link.parent.mkdir()
        link.symlink_to(tmp_path / "real" / "docs" / "ubproject.toml")
        return link

    def test_the_base_beside_the_link_is_read_and_anchored_there(
        self, tmp_path: Path
    ) -> None:
        link = self._link(tmp_path, 'extend = "../base.toml"\n')
        raw = load_mounts_from_toml(link)
        assert raw is not None
        assert [mount["mount_at"] for mount in raw] == ["link"]
        assert raw[0]["dir"] == str((tmp_path / "link" / "bundle").resolve())

    def test_the_named_file_s_own_paths_anchor_where_it_resolves(
        self, tmp_path: Path
    ) -> None:
        """As before ``extend``: the named file's ``dir`` values at its target."""
        link = self._link(
            tmp_path,
            'extend = "../base.toml"\n[source]\ndir = "src"\n\n'
            '[[source.mounts]]\ndir = "own"\nmount_at = "own"\n',
        )
        raw = load_mounts_from_toml(link)
        assert raw is not None
        real_docs = tmp_path / "real" / "docs"
        assert raw[0]["dir"] == str((real_docs / "own").resolve())
        spec = load_variant_sources_from_toml(link)
        assert spec is not None
        assert spec.source_root == (real_docs / "src").resolve()
        assert spec.named_directory == real_docs.resolve()


@_SYMLINKS
def test_a_build_through_a_symlinked_file_reads_the_link_side_base(make_app, tmp_path):
    """The extension hands the file over as named, not resolved.

    The base sits beside the LINK only; resolving the named file first would
    look for it beside the target, where there is none, and refuse the build.
    """
    confdir, bundle = make_project(tmp_path, toml="")
    real = _write(tmp_path / "real" / "ubproject.toml", 'extend = "base.toml"\n')
    _write(
        confdir / "base.toml",
        f'[[source.mounts]]\ndir = "{bundle.as_posix()}"\nmount_at = "mnt"\n',
    )
    (confdir / "ubproject.toml").unlink()
    (confdir / "ubproject.toml").symlink_to(real)
    app = _build(make_app, confdir)
    assert "mnt/index.html" in _pages(app)


# ---------------------------------------------------------------------------
# The variant-data refusals name the base the table came from
# ---------------------------------------------------------------------------


def _variants_in_a_base(
    tmp_path: Path, module: str, from_toml: str
) -> tuple[Path, Path]:
    """Rules in the child, the ``[variants]`` data in a base; sphinx-needs stubbed
    with an EMPTY map. :return: ``(confdir, base)``."""
    confdir, _ = make_project(
        tmp_path,
        toml='extend = "../shared/deep/base.toml"\n\n'
        "[[source.variant_sources]]\n"
        "if = \"var.edition == 'pro'\"\n"
        'files = ["hostgated.rst"]\n',
    )
    base = _write(
        tmp_path / "shared" / "deep" / "base.toml", '[variants.data]\nedition = "pro"\n'
    )
    _stub_conf(confdir, module, inline="{}", file_ref="None", from_toml=from_toml)
    return confdir, base


def _refused(make_app, confdir: Path) -> str:
    with pytest.raises(VariantRuleError) as info:
        _build(make_app, confdir)
    message = str(info.value)
    assert message.rstrip().endswith("[mounts.variant_data_unreadable]"), message
    return message


def test_the_mispointed_refusal_names_the_base_holding_the_variants(make_app, tmp_path):
    confdir, base = _variants_in_a_base(tmp_path, "needs_stub_ext_unpointed", "None")
    message = _refused(make_app, confdir)
    assert "sphinx-needs was never pointed at it" in message, message
    assert f"(through `extend`, in `{base.resolve()}`) declares `[variants]`" in message


def test_the_unread_variants_refusal_says_the_table_is_inherited(make_app, tmp_path):
    """Pointed at this file, an empty map: one cause is a sphinx-needs that does
    not follow ``extend``, and the message says so only for an inherited table."""
    confdir, base = _variants_in_a_base(
        tmp_path, "needs_stub_ext_unread", "'ubproject.toml'"
    )
    message = _refused(make_app, confdir)
    assert f"(through `extend`, in `{base.resolve()}`) declares variant data" in message
    assert (
        f"The table is inherited from `{base.resolve()}` through `extend`, which a "
        "sphinx-needs that does not follow `extend` does not read."
    ) in message, message


@_SYMLINKS
def test_sphinx_needs_pointed_at_the_target_of_a_symlinked_file_points_here(
    make_app, tmp_path
):
    """ "sphinx-needs is pointed at this file" compares RESOLVED files.

    The file this extension reads is a symlink; sphinx-needs names its target.
    One file: the refusal is the pointed one (sphinx-needs read the file and
    still came back empty), not the "pointed elsewhere" one.
    """
    confdir, bundle = make_project(tmp_path, toml="")
    real = _write(
        tmp_path / "real" / "ubproject.toml",
        f'[source]\ndir = "{confdir.resolve().as_posix()}"\n\n'
        f'[[source.mounts]]\ndir = "{bundle.as_posix()}"\nmount_at = "mnt"\n\n'
        "[[source.variant_sources]]\n"
        "if = \"var.edition == 'pro'\"\n"
        'files = ["hostgated.rst"]\n\n'
        '[variants.data]\nedition = "pro"\n',
    )
    (confdir / "ubproject.toml").unlink()
    (confdir / "ubproject.toml").symlink_to(real)
    _stub_conf(
        confdir,
        "needs_stub_ext_symlink_pointer",
        inline="{}",
        file_ref="None",
        from_toml=repr(str(real)),
    )
    message = _refused(make_app, confdir)
    assert "and sphinx-needs is pointed at this file" in message, message
    assert "instead" not in message, message
