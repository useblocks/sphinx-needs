"""Following ``extend``: :func:`ub_project.load_project` and :meth:`ProjectChain.merge`.

The conformance corpus pins the chain as far as the variant data shows it, for two readers
at once. These tests pin the rest: every refusal and its message, the lexical
normalisation, each row of :data:`ub_project.MERGE_RULES` (ubCode's merge rule for each
table the sphinx-needs family reads) with a positive and a negative case, and the origins
-- which ubCode does not report, so no corpus can compare them.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from ub_project import (
    EXTEND_KEY,
    MERGE_RULES,
    Merge,
    MergedProject,
    ProjectChain,
    ProjectConfigError,
    ProjectFile,
    Rule,
    load_project,
)


def _write(root: Path, files: dict[str, str]) -> None:
    """Write *files*, each named by a ``/``-separated path relative to *root*."""
    for name, text in files.items():
        path = root.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _merged(root: Path, files: dict[str, str], named: str = "ubproject.toml"):
    _write(root, files)
    return load_project(root.joinpath(*named.split("/"))).merge()


class TestLoadProject:
    """The chain: which files, in which order, under which names."""

    def test_a_file_without_extend_is_a_chain_of_one(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": '[project]\nname = "x"\n'})
        chain = load_project(tmp_path / "ubproject.toml")
        assert [file.path for file in chain.files] == [tmp_path / "ubproject.toml"]
        assert chain.path == tmp_path / "ubproject.toml"
        assert chain.files[0].data == {"project": {"name": "x"}}

    def test_the_chain_is_nearest_first_and_keeps_each_file_s_own_document(
        self, tmp_path: Path
    ) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "a/a.toml"\nx = 1\n',
                "a/a.toml": 'extend = "../b/b.toml"\nx = 2\n',
                "b/b.toml": "x = 3\n",
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        assert [file.path for file in chain.files] == [
            tmp_path / "ubproject.toml",
            tmp_path / "a" / "a.toml",
            tmp_path / "b" / "b.toml",
        ]
        assert [file.data for file in chain.files] == [
            {EXTEND_KEY: "a/a.toml", "x": 1},
            {EXTEND_KEY: "../b/b.toml", "x": 2},
            {"x": 3},
        ]

    def test_extend_is_joined_onto_the_declaring_file_s_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Not the working directory: a decoy beside the working directory is not read."""
        _write(
            tmp_path,
            {
                "project/ubproject.toml": 'extend = "base.toml"\n',
                "project/base.toml": 'from_ = "project"\n',
                "base.toml": 'from_ = "cwd"\n',
            },
        )
        monkeypatch.chdir(tmp_path)
        chain = load_project(Path("project") / "ubproject.toml")
        assert chain.files[1].path == tmp_path / "project" / "base.toml"
        assert chain.files[1].data == {"from_": "project"}

    def test_a_relative_named_path_is_made_absolute(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _write(tmp_path, {"ubproject.toml": ""})
        monkeypatch.chdir(tmp_path)
        assert load_project("ubproject.toml").path == tmp_path / "ubproject.toml"

    def test_a_parent_segment_is_folded_lexically(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {
                "project/ubproject.toml": 'extend = "../shared/../shared/base.toml"\n',
                "shared/base.toml": "",
            },
        )
        chain = load_project(tmp_path / "project" / "ubproject.toml")
        assert chain.files[1].path == tmp_path / "shared" / "base.toml"
        assert ".." not in chain.files[1].path.parts

    @pytest.mark.skipif(
        sys.platform == "win32", reason="creating a symlink needs a privilege there"
    )
    def test_a_symlink_is_not_resolved(self, tmp_path: Path) -> None:
        """The base keeps the name it was reached by: ubCode's lexical normalisation."""
        _write(tmp_path, {"real/base.toml": "", "ubproject.toml": ""})
        (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
        _write(tmp_path, {"ubproject.toml": 'extend = "link/base.toml"\n'})
        chain = load_project(tmp_path / "ubproject.toml")
        assert chain.files[1].path == tmp_path / "link" / "base.toml"

    def test_an_absolute_extend_is_followed(self, tmp_path: Path) -> None:
        base = tmp_path / "elsewhere" / "base.toml"
        _write(
            tmp_path,
            {
                "elsewhere/base.toml": "x = 1\n",
                "project/ubproject.toml": f"extend = '{base.as_posix()}'\n",
            },
        )
        chain = load_project(tmp_path / "project" / "ubproject.toml")
        assert chain.files[1].path == base

    def test_a_parent_segment_in_the_named_path_folds_when_it_is_the_same_file(
        self, tmp_path: Path
    ) -> None:
        _write(tmp_path, {"a/ubproject.toml": "x = 1\n"})
        (tmp_path / "a" / "b").mkdir()
        chain = load_project(tmp_path / "a" / "b" / ".." / "ubproject.toml")
        assert chain.path == tmp_path / "a" / "ubproject.toml"

    @pytest.mark.skipif(
        sys.platform == "win32", reason="creating a symlink needs a privilege there"
    )
    def test_a_named_path_through_a_symlink_and_a_parent_reads_what_the_system_reads(
        self, tmp_path: Path
    ) -> None:
        """``conf/lnk/..`` is ``other`` for the system, where ``lnk`` links to
        ``other/sub``: the file read, and the directory its ``extend`` is followed from,
        are the system's -- folded lexically they would be ``conf/``'s, another file, and
        a project without ``extend`` would read something else than it always did."""
        _write(
            tmp_path,
            {
                "conf/ubproject.toml": "id_length = 7\n",
                "conf/base.toml": "from_ = 'conf'\n",
                "other/ubproject.toml": 'extend = "base.toml"\nid_required = true\n',
                "other/base.toml": "from_ = 'other'\n",
            },
        )
        (tmp_path / "other" / "sub").mkdir()
        (tmp_path / "conf" / "lnk").symlink_to(
            tmp_path / "other" / "sub", target_is_directory=True
        )
        chain = load_project(tmp_path / "conf" / "lnk" / ".." / "ubproject.toml")
        assert chain.path == tmp_path / "other" / "ubproject.toml"
        assert chain.files[0].data["id_required"] is True
        assert chain.files[1].path == tmp_path / "other" / "base.toml"
        assert chain.merge().data == {"id_required": True, "from_": "other"}

    def test_a_tilde_is_not_expanded(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {"ubproject.toml": 'extend = "~/base.toml"\n', "~/base.toml": "x = 1\n"},
        )
        chain = load_project(tmp_path / "ubproject.toml")
        assert chain.files[1].path == tmp_path / "~" / "base.toml"

    def test_there_is_no_depth_limit(self, tmp_path: Path) -> None:
        files = {f"f{n}.toml": f'extend = "f{n + 1}.toml"\n' for n in range(200)}
        files["f200.toml"] = "x = 1\n"
        _write(tmp_path, files)
        chain = load_project(tmp_path / "f0.toml")
        assert len(chain.files) == 201

    def test_follow_false_reads_the_named_file_alone(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": 'extend = "does-not-exist.toml"\n'})
        chain = load_project(tmp_path / "ubproject.toml", follow=False)
        assert len(chain.files) == 1


class TestRefusals:
    """Every refusal is a ``ProjectConfigError`` naming the file and the value."""

    @pytest.mark.parametrize(
        ("value", "got"),
        [
            ('["base.toml"]', "got list"),
            ("1", "got int"),
            ("true", "got bool"),
            ("{ path = 'base.toml' }", "got dict"),
            ('""', "got ''"),
        ],
        ids=["list", "int", "bool", "table", "empty"],
    )
    def test_extend_must_be_one_non_empty_string(
        self, tmp_path: Path, value: str, got: str
    ) -> None:
        _write(tmp_path, {"ubproject.toml": f"extend = {value}\n", "base.toml": ""})
        with pytest.raises(ProjectConfigError) as caught:
            load_project(tmp_path / "ubproject.toml")
        message = str(caught.value)
        assert message.startswith(str(tmp_path / "ubproject.toml"))
        assert "`extend` must be one non-empty path string" in message
        assert got in message

    def test_a_directory_is_refused(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": 'extend = "shared"\n'})
        (tmp_path / "shared").mkdir()
        with pytest.raises(ProjectConfigError, match="names a directory") as caught:
            load_project(tmp_path / "ubproject.toml")
        assert str(caught.value).startswith(str(tmp_path / "ubproject.toml"))
        assert "'shared'" in str(caught.value)

    def test_a_missing_base_names_the_base_and_the_declaring_file(
        self, tmp_path: Path
    ) -> None:
        _write(tmp_path, {"ubproject.toml": 'extend = "base.toml"\n'})
        with pytest.raises(ProjectConfigError) as caught:
            load_project(tmp_path / "ubproject.toml")
        message = str(caught.value)
        assert message.startswith(str(tmp_path / "base.toml"))
        assert f"extended by {tmp_path / 'ubproject.toml'}" in message

    def test_an_invalid_base_names_the_base(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {"ubproject.toml": 'extend = "base.toml"\n', "base.toml": "[needs\n"},
        )
        with pytest.raises(ProjectConfigError, match="invalid TOML") as caught:
            load_project(tmp_path / "ubproject.toml")
        assert str(caught.value).startswith(str(tmp_path / "base.toml"))

    def test_a_missing_named_file_is_load_toml_s_error(self, tmp_path: Path) -> None:
        with pytest.raises(ProjectConfigError, match="cannot be read"):
            load_project(tmp_path / "ubproject.toml")

    def test_a_nul_in_extend_is_a_project_config_error(self, tmp_path: Path) -> None:
        """A TOML escape can put a NUL in a path, which the system refuses outright."""
        _write(tmp_path, {"ubproject.toml": 'extend = "a\\u0000b"\n'})
        with pytest.raises(ProjectConfigError, match="extended by"):
            load_project(tmp_path / "ubproject.toml")

    def test_a_nul_in_the_named_path_is_a_project_config_error(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(ProjectConfigError, match="cannot be read"):
            load_project(tmp_path / "a\0b.toml")

    def test_a_nul_is_shown_escaped(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": 'extend = "a\\u0000b"\n'})
        with pytest.raises(ProjectConfigError) as caught:
            load_project(tmp_path / "ubproject.toml")
        assert "\0" not in str(caught.value)
        assert "\\x00" in str(caught.value)

    def test_deep_nesting_is_a_project_config_error(self, tmp_path: Path) -> None:
        """Deeper than the parser can follow: refused, the base named."""
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n',
                "base.toml": "x = " + "[" * 5000 + "]" * 5000 + "\n",
            },
        )
        with pytest.raises(ProjectConfigError, match="nested too deeply") as caught:
            load_project(tmp_path / "ubproject.toml")
        assert str(caught.value).startswith(str(tmp_path / "base.toml"))

    def test_no_working_directory_is_a_project_config_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A relative path cannot be made absolute when the working directory is gone."""

        def gone(*_args: object) -> str:
            raise FileNotFoundError(2, "No such file or directory")

        # POSIX's abspath asks getcwd; Windows' asks the system (nt._getfullpathname)
        # and never calls getcwd, so the working directory is taken away at both doors
        monkeypatch.setattr(os, "getcwd", gone)
        monkeypatch.setattr(os.path, "abspath", gone)
        with pytest.raises(ProjectConfigError, match="cannot resolve"):
            load_project("ubproject.toml")

    def test_a_cycle_names_the_file_extended_again(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "other.toml"\n',
                "other.toml": 'extend = "ubproject.toml"\n',
            },
        )
        with pytest.raises(ProjectConfigError) as caught:
            load_project(tmp_path / "ubproject.toml")
        named = tmp_path / "ubproject.toml"
        assert str(caught.value).startswith(
            f"circular `extend`: {named} is extended again"
        )
        assert f"{named} -> {tmp_path / 'other.toml'} -> {named}" in str(caught.value)

    def test_a_file_extending_itself_is_a_cycle(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": 'extend = "./ubproject.toml"\n'})
        with pytest.raises(ProjectConfigError, match="circular `extend`"):
            load_project(tmp_path / "ubproject.toml")

    def test_a_cycle_through_a_parent_segment_is_detected(self, tmp_path: Path) -> None:
        """The identity is the lexically normalised path, so ``a/../x`` is ``x``."""
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "a/../b.toml"\n',
                "b.toml": 'extend = "a/../ubproject.toml"\n',
            },
        )
        (tmp_path / "a").mkdir()
        with pytest.raises(ProjectConfigError, match="circular `extend`"):
            load_project(tmp_path / "ubproject.toml")


def _chain_of(tmp_path: Path, child: str, base: str):
    return _merged(
        tmp_path,
        {"ubproject.toml": 'extend = "base.toml"\n' + child, "base.toml": base},
    )


class TestMergeRules:
    """One test per row of ``MERGE_RULES``: the child's value against the base's."""

    def test_extend_is_dropped_and_virtual_is_not_inherited(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(tmp_path, "", "virtual = true\n")
        assert merged.data == {}
        merged = _chain_of(tmp_path, "virtual = false\n", "virtual = true\n")
        assert merged.data == {"virtual": False}

    def test_build_tags_is_taken_whole(self, tmp_path: Path) -> None:
        merged = _chain_of(tmp_path, 'build_tags = ["a"]\n', 'build_tags = ["b"]\n')
        assert merged.data["build_tags"] == ["a"]
        merged = _chain_of(tmp_path, "", 'build_tags = ["b"]\n')
        assert merged.data["build_tags"] == ["b"]

    def test_project_merges_key_by_key(self, tmp_path: Path) -> None:
        merged = _chain_of(
            tmp_path,
            '[project]\nname = "child"\n',
            '[project]\nname = "base"\nversion = "1"\n',
        )
        assert merged.data["project"] == {"name": "child", "version": "1"}

    @pytest.mark.parametrize(
        ("child", "base", "expected"),
        [
            pytest.param(
                '[[needs.types]]\ndirective = "a"\n',
                '[[needs.types]]\ndirective = "b"\n',
                {"types": [{"directive": "a"}]},
                id="types",
            ),
            pytest.param(
                '[needs.links.a]\noutgoing = "a"\n',
                '[needs.links.b]\noutgoing = "b"\n',
                {"links": {"a": {"outgoing": "a"}}},
                id="links",
            ),
            pytest.param(
                '[needs.fields.a]\ndescription = "a"\n',
                "[needs.fields.a]\nnullable = true\n[needs.fields.b]\n",
                {"fields": {"a": {"description": "a"}}},
                id="fields",
            ),
            pytest.param(
                "[needs.remote]\ntimeout = 1.0\n",
                "[needs.remote]\noffline = true\n",
                {"remote": {"timeout": 1.0}},
                id="remote",
            ),
            pytest.param(
                '[needs.schema]\ndebug_path = "a"\n',
                '[needs.schema]\ndefinitions_from_json = "b"\n',
                {"schema": {"debug_path": "a"}},
                id="schema",
            ),
        ],
    )
    def test_every_needs_key_is_taken_whole(
        self, tmp_path: Path, child: str, base: str, expected: dict[str, object]
    ) -> None:
        """ubCode replaces each ``[needs]`` key whole -- by entry it does not merge."""
        assert _chain_of(tmp_path, child, base).data["needs"] == expected

    def test_a_needs_key_the_child_does_not_set_is_inherited(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(
            tmp_path,
            "[needs]\nbuild_json = true\n",
            '[needs]\nid_required = true\n[[needs.types]]\ndirective = "w"\n',
        )
        assert merged.data["needs"] == {
            "build_json": True,
            "id_required": True,
            "types": [{"directive": "w"}],
        }

    @pytest.mark.parametrize("table", ["variants", "needs"])
    def test_the_inline_variant_tables_deep_merge(
        self, tmp_path: Path, table: str
    ) -> None:
        key = "data" if table == "variants" else "variant_data"
        merged = _chain_of(
            tmp_path,
            f"[{table}.{key}]\na = 1\nn = {{ x = 1 }}\nlist = [1]\n",
            f"[{table}.{key}]\na = 2\nb = 2\nn = {{ y = 2 }}\nlist = [2, 3]\n",
        )
        assert merged.data[table][key] == {
            "a": 1,
            "b": 2,
            "n": {"x": 1, "y": 2},
            "list": [1],
        }

    def test_variants_data_file_and_unknown_keys_are_per_key(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(
            tmp_path,
            '[variants]\ndata_file = "a.json"\nboth = 1\nmine = 1\n',
            '[variants]\ndata_file = "b.json"\nboth = 2\ntheirs = 2\n',
        )
        assert merged.data["variants"] == {
            "data_file": "a.json",
            "both": 1,
            "mine": 1,
            "theirs": 2,
        }

    def test_parse_keys_are_whole_but_parsers_and_extensions_merge_by_entry(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(
            tmp_path,
            "[parse]\n"
            '[parse.directive_presets.a]\nbase = "x"\n'
            '[parse.parsers.md]\nflavor = "myst"\n'
            '[parse.extensions]\nfoo = "on"\n',
            "[parse]\n"
            'default_role = "any"\n'
            '[parse.directive_presets.b]\nbase = "y"\n'
            '[parse.parsers.md]\nextensions = ["x"]\n'
            '[parse.parsers.rst]\nflavor = "rst"\n'
            '[parse.extensions]\nfoo = "off"\nbar = "on"\n',
        )
        assert merged.data["parse"] == {
            "directive_presets": {"a": {"base": "x"}},
            "parsers": {"md": {"flavor": "myst"}, "rst": {"flavor": "rst"}},
            "extensions": {"foo": "on", "bar": "on"},
            "default_role": "any",
        }

    @pytest.mark.parametrize(
        ("child", "base", "expected"),
        [
            pytest.param(
                'extensions = ["bar"]',
                "[parse.extensions]\nfoo = false",
                {"foo": False, "bar": True},
                id="array-over-table",
            ),
            pytest.param(
                "[parse.extensions]\nbar = true",
                'extensions = ["foo"]',
                {"foo": True, "bar": True},
                id="table-over-array",
            ),
            pytest.param(
                'extensions = ["bar", "foo"]',
                'extensions = ["foo", "baz"]',
                {"bar": True, "foo": True, "baz": True},
                id="array-over-array",
            ),
            pytest.param(
                "extensions = []",
                "[parse.extensions]\nfoo = false",
                {"foo": False},
                id="empty-array-over-table",
            ),
            pytest.param(
                "[parse.extensions]\nfoo = { active = false }",
                'extensions = ["foo"]',
                {"foo": {"active": False}},
                id="the-child-entry-wins-whole",
            ),
        ],
    )
    def test_an_extensions_array_is_its_entries_each_true(
        self, tmp_path: Path, child: str, base: str, expected: dict[str, object]
    ) -> None:
        """ubCode reads ``extensions = ["x"]`` as ``{ x = true }`` before the fold."""
        merged = _chain_of(tmp_path, f"[parse]\n{child}\n", f"[parse]\n{base}\n")
        assert merged.data["parse"]["extensions"] == expected

    def test_source_chains_extend_exclude_and_extend_include(
        self, tmp_path: Path
    ) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "a.toml"\n'
                '[source]\nextend_exclude = ["c1"]\nextend_include = ["ci"]\n',
                "a.toml": 'extend = "b.toml"\n[source]\nextend_exclude = ["a1", "a2"]\n',
                "b.toml": '[source]\nextend_exclude = ["b1"]\nextend_include = ["bi"]\n',
            },
        )
        merged = load_project(tmp_path / "ubproject.toml").merge()
        assert merged.data["source"] == {
            "extend_exclude": ["b1", "a1", "a2", "c1"],
            "extend_include": ["bi", "ci"],
        }
        child, a, b = (tmp_path / n for n in ("ubproject.toml", "a.toml", "b.toml"))
        assert merged.element_origins[("source", "extend_exclude")] == (b, a, a, child)
        assert merged.element_origins[("source", "extend_include")] == (b, child)
        assert merged.origin(("source", "extend_exclude")) is None

    def test_a_chain_stops_at_a_value_that_is_no_array(self, tmp_path: Path) -> None:
        """As the pairwise fold does: the array beyond a non-array is not chained in."""
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "a.toml"\n[source]\nextend_exclude = ["c"]\n',
                "a.toml": 'extend = "b.toml"\n[source]\nextend_exclude = "a"\n',
                "b.toml": '[source]\nextend_exclude = ["b"]\n',
            },
        )
        merged = load_project(tmp_path / "ubproject.toml").merge()
        assert merged.data["source"] == {"extend_exclude": ["c"]}
        assert merged.element_origins[("source", "extend_exclude")] == (
            tmp_path / "ubproject.toml",
        )

    def test_source_other_keys_are_whole(self, tmp_path: Path) -> None:
        merged = _chain_of(
            tmp_path,
            '[source]\nexclude = ["c"]\n[[source.mounts]]\ndir = "c"\n',
            '[source]\nexclude = ["b"]\ndir = "src"\n'
            '[[source.mounts]]\ndir = "b"\n[[source.variant_sources]]\nfiles = ["v"]\n',
        )
        assert merged.data["source"] == {
            "exclude": ["c"],
            "mounts": [{"dir": "c"}],
            "dir": "src",
            "variant_sources": [{"files": ["v"]}],
        }

    def test_codelinks_is_taken_whole_from_the_nearest_file(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(
            tmp_path,
            '[codelinks]\noutdir = "child"\n',
            '[codelinks]\noutdir = "base"\nset_local_url = true\n',
        )
        assert merged.data["codelinks"] == {"outdir": "child"}
        assert merged.origin("codelinks") == tmp_path / "ubproject.toml"
        merged = _chain_of(tmp_path, "", '[codelinks]\noutdir = "base"\n')
        assert merged.data["codelinks"] == {"outdir": "base"}
        assert merged.origin("codelinks.outdir") == tmp_path / "base.toml"

    @pytest.mark.parametrize("entry", ["file", "suite", "case"])
    def test_test_reports_entries_fold_key_by_key_when_both_are_tables(
        self, tmp_path: Path, entry: str
    ) -> None:
        merged = _chain_of(
            tmp_path,
            f'[test_reports]\nrootdir = "c"\n[test_reports.{entry}]\nprefix = "F_"\n',
            '[test_reports]\nrootdir = "b"\nimport_encoding = "utf-8"\n'
            f'[test_reports.{entry}]\ndirective = "tr_{entry}"\nprefix = "X_"\n',
        )
        assert merged.data["test_reports"] == {
            "rootdir": "c",
            entry: {"prefix": "F_", "directive": f"tr_{entry}"},
            "import_encoding": "utf-8",
        }
        assert merged.origin(("test_reports", entry, "directive")) == (
            tmp_path / "base.toml"
        )

    @pytest.mark.parametrize(
        ("child", "base", "expected"),
        [
            pytest.param(
                'case = ["tr_case", "Case", "C_"]',
                '[test_reports.case]\ncolor = "#fff"',
                ["tr_case", "Case", "C_"],
                id="array-over-table",
            ),
            pytest.param(
                '[test_reports.case]\nprefix = "C_"',
                'case = ["tr_case", "Case", "X_"]',
                {"prefix": "C_"},
                id="table-over-array",
            ),
        ],
    )
    def test_an_array_entry_is_one_value(
        self, tmp_path: Path, child: str, base: str, expected: object
    ) -> None:
        merged = _chain_of(
            tmp_path, f"[test_reports]\n{child}\n", f"[test_reports]\n{base}\n"
        )
        assert merged.data["test_reports"]["case"] == expected

    def test_test_reports_build_and_build_needs_merge_key_by_key(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(
            tmp_path,
            '[test_reports.build.needs]\nproject = "c"\n',
            "[test_reports.build]\nother = { a = 1 }\n"
            '[test_reports.build.needs]\nproject = "b"\nversion = "1"\n'
            "link_properties = { a = 1 }\n",
        )
        assert merged.data["test_reports"] == {
            "build": {
                "needs": {"project": "c", "version": "1", "link_properties": {"a": 1}},
                "other": {"a": 1},
            }
        }

    def test_report_template_carries_its_origin_and_empty_is_unset(
        self, tmp_path: Path
    ) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "shared/base.toml"\n'
                '[test_reports]\nreport_template = ""\n',
                "shared/base.toml": '[test_reports]\nreport_template = "t.j2"\n',
            },
        )
        merged = load_project(tmp_path / "ubproject.toml").merge()
        assert merged.data["test_reports"] == {"report_template": "t.j2"}
        assert merged.anchor("t.j2", "test_reports.report_template") == (
            tmp_path / "shared" / "t.j2"
        )

    def test_an_empty_report_template_alone_is_kept(self, tmp_path: Path) -> None:
        merged = _chain_of(tmp_path, '[test_reports]\nreport_template = ""\n', "")
        assert merged.data["test_reports"] == {"report_template": ""}

    def test_a_nearer_report_template_wins_with_its_own_origin(
        self, tmp_path: Path
    ) -> None:
        merged = _chain_of(
            tmp_path,
            '[test_reports]\nreport_template = "c.j2"\n',
            '[test_reports]\nreport_template = "b.j2"\n',
        )
        assert merged.data["test_reports"] == {"report_template": "c.j2"}
        assert merged.origin("test_reports.report_template") == (
            tmp_path / "ubproject.toml"
        )

    def test_a_table_outside_the_rules_merges_one_level(self, tmp_path: Path) -> None:
        merged = _chain_of(
            tmp_path,
            "[quality.types.a]\nx = 1\n",
            '[quality]\nmodel = "m"\n[quality.types.a]\ny = 2\n[quality.types.b]\n',
        )
        assert merged.data["quality"] == {"types": {"a": {"x": 1}}, "model": "m"}

    def test_a_non_table_value_ends_the_merge(self, tmp_path: Path) -> None:
        """As the pairwise fold does: the table beyond a non-table is not merged in."""
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "a.toml"\n[project]\nname = "c"\n',
                "a.toml": 'extend = "b.toml"\nproject = "not a table"\n',
                "b.toml": '[project]\nversion = "1"\n',
            },
        )
        merged = load_project(tmp_path / "ubproject.toml").merge()
        assert merged.data["project"] == {"name": "c"}

    def test_the_rules_are_one_declarative_table(self) -> None:
        assert MERGE_RULES.merge is Merge.KEYS
        assert MERGE_RULES.keys["codelinks"].merge is Merge.WHOLE
        assert MERGE_RULES.keys["source"].keys["extend_exclude"].merge is Merge.CHAIN
        assert MERGE_RULES.keys["needs"].keys["variant_data"].merge is Merge.DEEP
        assert MERGE_RULES.child("an-unknown-table").merge is Merge.KEYS

    def test_a_caller_may_pass_its_own_rules(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n[t]\na = 1\n',
                "base.toml": "[t]\nb = 2\n",
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        assert chain.merge(Rule(Merge.WHOLE)).data == {
            "extend": "base.toml",
            "t": {"a": 1},
        }


class TestOrigins:
    """Where each value came from, and anchoring at it."""

    @pytest.fixture
    def merged(self, tmp_path: Path) -> MergedProject:
        return _merged(
            tmp_path,
            {
                "project/ubproject.toml": 'extend = "../shared/base.toml"\n'
                "[needs]\nbuild_json = true\n[variants.data]\nx = 1\n",
                "shared/base.toml": '[needs]\nfile = "../out/needs.json"\n'
                '[[needs.external_needs]]\njson_path = "ext.json"\n'
                "[variants.data]\ny = 2\n",
            },
            named="project/ubproject.toml",
        )

    def test_a_value_taken_whole_names_its_file(
        self, merged: MergedProject, tmp_path: Path
    ) -> None:
        base = tmp_path / "shared" / "base.toml"
        child = tmp_path / "project" / "ubproject.toml"
        assert merged.origin("needs.build_json") == child
        assert merged.origin(("needs", "file")) == base
        assert merged.origin("variants.data.x") == child
        assert merged.origin("variants.data.y") == base

    def test_a_key_inside_a_whole_value_names_the_value_s_file(
        self, merged: MergedProject, tmp_path: Path
    ) -> None:
        assert merged.origin(("needs", "external_needs", "0", "json_path")) == (
            tmp_path / "shared" / "base.toml"
        )

    def test_a_merged_table_and_an_absent_key_have_no_origin(
        self, merged: MergedProject
    ) -> None:
        assert merged.origin("needs") is None
        assert merged.origin("variants.data") is None
        assert merged.origin("needs.absent") is None

    def test_anchor_joins_at_the_origin_s_directory(
        self, merged: MergedProject, tmp_path: Path
    ) -> None:
        assert merged.anchor("../out/needs.json", "needs.file") == (
            tmp_path / "shared" / ".." / "out" / "needs.json"
        )
        absolute = (tmp_path / "abs.json").as_posix()
        assert merged.anchor(absolute, "needs.file") == Path(absolute)

    def test_anchor_refuses_a_path_with_no_single_origin(
        self, merged: MergedProject
    ) -> None:
        with pytest.raises(ValueError, match="no single origin"):
            merged.anchor("x", "variants.data")

    def test_the_merged_document_is_a_copy(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n',
                "base.toml": '[needs]\ntypes = [{ directive = "a" }]\n',
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        merged = chain.merge()
        merged.data["needs"]["types"].append({"directive": "b"})
        assert chain.files[1].data == {"needs": {"types": [{"directive": "a"}]}}
        assert chain.merge().data == {"needs": {"types": [{"directive": "a"}]}}

    def test_chained_elements_are_copies(self, tmp_path: Path) -> None:
        """A chained array's elements are copies too, tables included."""
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\nt = [{ a = 1 }]\n',
                "base.toml": "t = [{ b = 2 }]\n",
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        merged = chain.merge(Rule(Merge.KEYS, default=Rule(Merge.CHAIN)))
        assert merged.data["t"] == [{"b": 2}, {"a": 1}]
        merged.data["t"][0]["b"] = 3
        merged.data["t"][1]["a"] = 3
        assert chain.files[0].data["t"] == [{"a": 1}]
        assert chain.files[1].data["t"] == [{"b": 2}]

    def test_a_chain_built_by_hand_merges_too(self, tmp_path: Path) -> None:
        chain = ProjectChain((ProjectFile(tmp_path / "x.toml", {"a": {"b": 1}}),))
        assert chain.merge().origin("a.b") == tmp_path / "x.toml"
        assert os.fspath(chain.path) == os.fspath(tmp_path / "x.toml")


class TestNearest:
    """The nearest file holding a key path, for a value with no single origin."""

    def test_the_nearest_file_that_holds_the_path(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "a.toml"\n[needs]\nx = 1\n',
                "a.toml": 'extend = "b.toml"\n[needs.variant_data]\na = 1\n',
                "b.toml": "[needs.variant_data]\nb = 1\n",
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        assert chain.nearest("needs.variant_data") == tmp_path / "a.toml"
        assert chain.nearest("needs") == tmp_path / "ubproject.toml"
        assert chain.nearest(("needs", "variant_data", "b")) == tmp_path / "b.toml"
        assert chain.nearest("needs.absent") is None

    def test_a_non_table_on_the_way_is_not_the_path(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": "needs = 1\n"})
        assert load_project(tmp_path / "ubproject.toml").nearest("needs.x") is None


def test_a_key_path_may_hold_an_empty_key(tmp_path: Path) -> None:
    """``"" = 1`` is a TOML key: looking it up is no caller's mistake."""
    chain = ProjectChain((ProjectFile(tmp_path / "x.toml", {"": {"a": 1}}),))
    assert chain.merge().origin(("", "a")) == tmp_path / "x.toml"
    assert chain.nearest(("", "a")) == tmp_path / "x.toml"


class TestCheckTypes:
    """``ProjectChain.check_types``: every file, on its own, held to the key types."""

    def test_a_base_value_the_child_replaces_is_still_refused(
        self, tmp_path: Path
    ) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "shared/base.toml"\n[source]\ndir = "docs"\n',
                "shared/base.toml": "[source]\ndir = 3\n",
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        assert chain.merge().data["source"] == {"dir": "docs"}
        with pytest.raises(ProjectConfigError) as caught:
            chain.check_types("source", {"dir": str})
        assert str(caught.value) == (
            f"{tmp_path / 'shared' / 'base.toml'}: [source] dir must be a string, got int"
        )

    def test_a_table_on_the_way_that_is_no_table_is_refused(
        self, tmp_path: Path
    ) -> None:
        _write(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n[test_reports]\nrootdir = "x"\n',
                "base.toml": "test_reports = 3\n",
            },
        )
        chain = load_project(tmp_path / "ubproject.toml")
        with pytest.raises(ProjectConfigError, match="must be a table") as caught:
            chain.check_types("test_reports", {"rootdir": str})
        assert str(caught.value).startswith(str(tmp_path / "base.toml"))

    def test_nothing_is_required(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": "[source]\n"})
        load_project(tmp_path / "ubproject.toml").check_types(
            "codelinks", {"outdir": str}
        )
        load_project(tmp_path / "ubproject.toml").check_types("source", {"dir": str})

    @pytest.mark.parametrize(
        ("value", "expected", "ok"),
        [
            ("true", int, False),
            ("true", (int, bool), True),
            ("1", int, True),
            ("1.5", (int, float), True),
            ("[1]", list, True),
            ("{ a = 1 }", dict, True),
            ('"x"', (list, dict), False),
            ("1", float, True),
            ("true", float, False),
            ("1.5", float, True),
            ("1.5", int, False),
        ],
    )
    def test_the_top_level_type_only(
        self, tmp_path: Path, value: str, expected: type | tuple[type, ...], ok: bool
    ) -> None:
        """A boolean is no integer unless it is listed; nothing below is looked at."""
        _write(tmp_path, {"ubproject.toml": f"[t]\nk = {value}\n"})
        chain = load_project(tmp_path / "ubproject.toml")
        if ok:
            chain.check_types("t", {"k": expected})
        else:
            with pytest.raises(ProjectConfigError, match=r"\[t\] k must be "):
                chain.check_types("t", {"k": expected})

    def test_a_key_is_spelled_as_toml_spells_it(self, tmp_path: Path) -> None:
        _write(tmp_path, {"ubproject.toml": '[t]\n"a.b" = 1\n'})
        with pytest.raises(ProjectConfigError, match=r'\[t\] "a\.b" must be words'):
            load_project(tmp_path / "ubproject.toml").check_types(
                "t", {"a.b": str}, describe={"a.b": "words"}
            )


class TestNamedDirectory:
    """A consumer's own directory for the named file's paths; a base's stay its own."""

    def test_only_the_named_file_s_values_move(self, tmp_path: Path) -> None:
        merged = _merged(
            tmp_path,
            {
                "ubproject.toml": 'extend = "shared/base.toml"\n[needs]\ncss = "a.css"\n',
                "shared/base.toml": '[needs]\nfile = "n.json"\n',
            },
        )
        elsewhere = tmp_path / "elsewhere"
        assert merged.directory("needs.css") == tmp_path
        assert merged.directory("needs.css", named_directory=elsewhere) == elsewhere
        assert merged.directory("needs.file", named_directory=elsewhere) == (
            tmp_path / "shared"
        )
        assert merged.anchor("a.css", "needs.css", named_directory=elsewhere) == (
            elsewhere / "a.css"
        )
        assert merged.directory("needs") is None
