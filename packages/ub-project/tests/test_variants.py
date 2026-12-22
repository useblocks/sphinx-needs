"""The ``[variants]`` reader and its ``[needs]`` fallback: :func:`ub_project.read_variants`.

The conformance corpus covers the same ground as data, for two readers at once; these tests
pin what the corpus does not compare -- ``location``, severities, message content, the
Python-side types -- and name each precedence state so that a regression reads as one.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from ub_project import (
    NO_DATA_FILE,
    VARIANT_DATA_LEGACY_LOCATION,
    VARIANT_DATA_LOCATION,
    VARIANTS_UNKNOWN_KEY,
    Diagnostic,
    NoDataFile,
    ProjectConfigError,
    load_project,
    load_toml,
    read_project_variants,
    read_variants,
)


def _read(
    tmp_path: Path,
    toml: str,
    files: dict[str, object] | None = None,
    needs_table: str = "needs",
    variants_table: str = "variants",
    data_file_override: Path | NoDataFile | None = None,
):
    for name, payload in (files or {}).items():
        (tmp_path / name).write_text(json.dumps(payload), encoding="utf-8")
    toml_path = tmp_path / "ubproject.toml"
    toml_path.write_text(toml, encoding="utf-8")
    return read_variants(
        load_toml(toml_path),
        toml_path,
        needs_table=needs_table,
        variants_table=variants_table,
        data_file_override=data_file_override,
    )


def _codes(diagnostics: tuple[Diagnostic, ...]) -> list[tuple[str, str]]:
    return [(d.code, d.path) for d in diagnostics]


class TestPrecedence:
    """Whole-location: both keys come from one table, never one from each."""

    def test_neither_location(self, tmp_path: Path) -> None:
        result = _read(tmp_path, '[project]\nname = "demo"\n')
        assert result.data == {}
        assert result.data_file is None
        assert result.location is None
        assert result.diagnostics == ()

    def test_only_variants(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            '[variants]\ndata_file = "vd.json"\n[variants.data]\nedition = "pro"\n',
            {"vd.json": {"edition": "base", "cpu": "arm"}},
        )
        assert result.data == {"edition": "pro", "cpu": "arm"}
        assert result.data_file == tmp_path / "vd.json"
        assert result.location == "variants"
        assert result.diagnostics == ()

    def test_only_needs(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            '[needs]\nvariant_data_file = "vd.json"\n[needs.variant_data]\nedition = "pro"\n',
            {"vd.json": {"edition": "base", "cpu": "arm"}},
        )
        assert result.data == {"edition": "pro", "cpu": "arm"}
        assert result.data_file == tmp_path / "vd.json"
        assert result.location == "needs"

    def test_both_set_variants_wins_whole(self, tmp_path: Path) -> None:
        """The [needs] file is NOT merged under the [variants] inline table."""
        result = _read(
            tmp_path,
            '[variants.data]\nedition = "pro"\n'
            '[needs]\nvariant_data_file = "legacy.json"\n'
            '[needs.variant_data]\ncpu = "x86"\n',
            {"legacy.json": {"cpu": "arm", "extra": True}},
        )
        assert result.data == {"edition": "pro"}
        assert result.data_file is None
        assert result.location == "variants"

    def test_an_empty_variants_table_declares_nothing(self, tmp_path: Path) -> None:
        result = _read(tmp_path, '[variants]\n[needs.variant_data]\nedition = "pro"\n')
        assert result.location == "needs"
        assert result.data == {"edition": "pro"}

    def test_a_none_value_declares_nothing(self, tmp_path: Path) -> None:
        """TOML has no null; a Python caller's ``None`` is absent, as in ``select_table``."""
        toml_path = tmp_path / "ubproject.toml"
        result = read_variants(
            {
                "variants": {"data": None, "data_file": None},
                "needs": {"variant_data": {"x": 1}},
            },
            toml_path,
        )
        assert result.location == "needs"
        assert result.data == {"x": 1}
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LEGACY_LOCATION, "needs.variant_data")
        ]
        nothing = read_variants({"needs": {"variant_data": None}}, toml_path)
        assert nothing.location is None
        assert nothing.diagnostics == ()

    def test_an_empty_inline_table_is_a_declaration(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path, '[variants]\ndata = {}\n[needs.variant_data]\nedition = "pro"\n'
        )
        assert result.location == "variants"
        assert result.data == {}


class TestDiagnostics:
    def test_both_set_names_every_ignored_key(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            '[variants.data]\nedition = "pro"\n'
            '[needs]\nvariant_data_file = "legacy.json"\n'
            '[needs.variant_data]\ncpu = "x86"\n',
        )
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LOCATION, "needs.variant_data"),
            (VARIANT_DATA_LOCATION, "needs.variant_data_file"),
        ]
        for diagnostic in result.diagnostics:
            assert diagnostic.severity == "warning"
            assert str(tmp_path / "ubproject.toml") in diagnostic.message
            assert "[variants]" in diagnostic.message
        assert "variant_data_file" in result.diagnostics[1].message

    def test_both_set_with_one_legacy_key(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            '[variants.data]\nedition = "pro"\n[needs.variant_data]\nedition = "base"\n',
        )
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LOCATION, "needs.variant_data")
        ]

    def test_the_legacy_location_is_informational(self, tmp_path: Path) -> None:
        """The package takes no side: a consumer decides whether this is worth a warning."""
        result = _read(
            tmp_path,
            '[needs]\nvariant_data_file = "vd.json"\n[needs.variant_data]\nx = 1\n',
            {"vd.json": {}},
        )
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LEGACY_LOCATION, "needs.variant_data"),
            (VARIANT_DATA_LEGACY_LOCATION, "needs.variant_data_file"),
        ]
        assert {d.severity for d in result.diagnostics} == {"info"}
        assert "[variants] data_file" in result.diagnostics[1].message

    def test_an_unknown_key_in_variants_is_reported_not_raised(
        self, tmp_path: Path
    ) -> None:
        result = _read(
            tmp_path,
            '[variants]\nsources = ["a"]\nzeta = 1\n[variants.data]\nedition = "pro"\n',
        )
        assert result.data == {"edition": "pro"}
        assert _codes(result.diagnostics) == [
            (VARIANTS_UNKNOWN_KEY, "variants.sources"),
            (VARIANTS_UNKNOWN_KEY, "variants.zeta"),
        ]
        assert {d.severity for d in result.diagnostics} == {"warning"}
        assert "'sources'" in result.diagnostics[0].message

    def test_unknown_keys_do_not_declare_variants(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path, '[variants]\nfuture = 1\n[needs.variant_data]\nedition = "pro"\n'
        )
        assert result.location == "needs"
        assert _codes(result.diagnostics) == [
            (VARIANTS_UNKNOWN_KEY, "variants.future"),
            (VARIANT_DATA_LEGACY_LOCATION, "needs.variant_data"),
        ]

    def test_a_non_bare_key_is_a_toml_basic_string_in_the_path(
        self, tmp_path: Path
    ) -> None:
        """The contract's own example, §7.2: `variants."a.b"`, and a non-ASCII key as written."""
        result = _read(tmp_path, '[variants]\ndata = {}\n"a.b" = 1\n"café" = 2\n')
        assert _codes(result.diagnostics) == [
            (VARIANTS_UNKNOWN_KEY, 'variants."a.b"'),
            (VARIANTS_UNKNOWN_KEY, 'variants."café"'),
        ]

    @pytest.mark.parametrize(
        "key", ['a"b', "a\\b", "tab\there", "bell\x07", "é.ü", "plain"]
    )
    def test_a_rendered_path_reads_back_as_the_same_key(
        self, tmp_path: Path, key: str
    ) -> None:
        """Whatever the key, its rendered segment is TOML that names that key again."""
        result = read_variants({"variants": {key: 1}}, tmp_path / "ubproject.toml")
        (diagnostic,) = result.diagnostics
        segment = diagnostic.path.removeprefix("variants.")
        assert tomllib.loads(f"{segment} = 1") == {key: 1}

    def test_the_diagnostic_is_a_value(self) -> None:
        one = Diagnostic("c", "p", "m", "info")
        assert one == Diagnostic("c", "p", "m", "info")
        with pytest.raises(AttributeError):
            one.code = "other"  # type: ignore[misc]


class TestPrefix:
    def test_the_legacy_keys_under_a_dotted_prefix(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            "[tool.acme.needs.variant_data]\nedition = 'pro'\n",
            needs_table="tool.acme.needs",
        )
        assert result.location == "needs"
        assert result.data == {"edition": "pro"}
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LEGACY_LOCATION, "tool.acme.needs.variant_data")
        ]

    def test_a_sequence_prefix(self, tmp_path: Path) -> None:
        toml_path = tmp_path / "ubproject.toml"
        data = {"tool": {"acme.docs": {"needs": {"variant_data": {"x": 1}}}}}
        result = read_variants(
            data, toml_path, needs_table=("tool", "acme.docs", "needs")
        )
        assert result.data == {"x": 1}
        # a segment that is not a TOML bare key is quoted, as TOML itself spells it:
        # `tool.acme.docs.needs` would name a different, four-level table
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LEGACY_LOCATION, 'tool."acme.docs".needs.variant_data')
        ]

    def test_prefixed_variants_win_over_the_prefixed_legacy_keys(
        self, tmp_path: Path
    ) -> None:
        result = _read(
            tmp_path,
            "[tool.acme.variants]\ndata_file = 'vd.json'\n"
            "[tool.acme.variants.data]\nedition = 'pro'\n"
            "[tool.acme.needs.variant_data]\nedition = 'base'\n",
            {"vd.json": {"edition": "file", "cpu": "arm"}},
            needs_table="tool.acme.needs",
            variants_table="tool.acme.variants",
        )
        assert result.location == "variants"
        assert result.data == {"edition": "pro", "cpu": "arm"}
        assert result.data_file == tmp_path / "vd.json"
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LOCATION, "tool.acme.needs.variant_data")
        ]

    @pytest.mark.parametrize(
        "toml",
        [
            "[variants]\nbogus = 1\n[variants.data]\nedition = 'pro'\n",
            # not even a table: the name is only this contract's where the
            # consumer put it, so a top-level `variants` under a prefix is
            # not the refusal it would be at the default path
            "variants = 'x'\n",
        ],
        ids=["a-table", "not-a-table"],
    )
    def test_a_top_level_variants_is_ignored_under_a_prefixed_variants_table(
        self, tmp_path: Path, toml: str
    ) -> None:
        """Someone else's table: not read, and not reported -- like a top-level [needs]."""
        result = _read(
            tmp_path,
            toml,
            needs_table="tool.acme.needs",
            variants_table="tool.acme.variants",
        )
        assert result.location is None
        assert result.data == {}
        assert result.diagnostics == ()

    def test_the_unknown_key_path_carries_a_non_bare_prefix(
        self, tmp_path: Path
    ) -> None:
        data = {"tool": {"acme.docs": {"variants": {"data": {}, "bogus": 1}}}}
        result = read_variants(
            data,
            tmp_path / "ubproject.toml",
            needs_table=("tool", "acme.docs", "needs"),
            variants_table=("tool", "acme.docs", "variants"),
        )
        assert result.location == "variants"
        assert _codes(result.diagnostics) == [
            (VARIANTS_UNKNOWN_KEY, 'tool."acme.docs".variants.bogus')
        ]
        assert '[tool."acme.docs".variants]' in result.diagnostics[0].message

    def test_the_location_warning_names_the_prefixed_variants_table(
        self, tmp_path: Path
    ) -> None:
        result = _read(
            tmp_path,
            "[tool.acme.variants.data]\nedition = 'pro'\n"
            "[tool.acme.needs]\nvariant_data_file = 'vd.json'\n",
            needs_table="tool.acme.needs",
            variants_table="tool.acme.variants",
        )
        (diagnostic,) = result.diagnostics
        assert diagnostic.code == VARIANT_DATA_LOCATION
        assert "because [tool.acme.variants] is set" in diagnostic.message

    def test_the_legacy_info_names_the_prefixed_variants_table(
        self, tmp_path: Path
    ) -> None:
        result = _read(
            tmp_path,
            "[tool.acme.needs.variant_data]\nedition = 'base'\n",
            needs_table="tool.acme.needs",
            variants_table="tool.acme.variants",
        )
        (diagnostic,) = result.diagnostics
        assert diagnostic.code == VARIANT_DATA_LEGACY_LOCATION
        assert "[tool.acme.variants] data is the current one" in diagnostic.message

    @pytest.mark.parametrize(
        ("toml", "match"),
        [
            (
                "[tool.acme.variants]\ndata = 'x'\n",
                r"\[tool\.acme\.variants\] data must be a table, got str",
            ),
            (
                "[tool.acme.variants]\ndata_file = ['vd.json']\n",
                r"\[tool\.acme\.variants\] data_file must be one non-empty path string",
            ),
            # the wrapped error from resolving the data: the prefix survives the wrap
            (
                "[tool.acme.variants]\ndata_file = 'nope.json'\n",
                r"\[tool\.acme\.variants\]: variant data file not found",
            ),
        ],
        ids=["data", "data_file", "resolve"],
    )
    def test_the_type_error_names_the_prefixed_variants_table(
        self, tmp_path: Path, toml: str, match: str
    ) -> None:
        with pytest.raises(ProjectConfigError, match=match):
            _read(
                tmp_path,
                toml,
                needs_table="tool.acme.needs",
                variants_table="tool.acme.variants",
            )

    @pytest.mark.parametrize(
        ("toml", "match"),
        [
            (
                "[tool.acme]\nvariants = 'x'\n",
                r"\[tool\.acme\.variants\] must be a table, got str",
            ),
            ("[tool]\nacme = 1\n", r"\[tool\.acme\] must be a table, got int"),
        ],
        ids=["the-table", "a-segment"],
    )
    def test_a_prefixed_variants_table_that_is_not_a_table_is_refused(
        self, tmp_path: Path, toml: str, match: str
    ) -> None:
        with pytest.raises(ProjectConfigError, match=match):
            _read(tmp_path, toml, variants_table="tool.acme.variants")


class TestAnchoring:
    def test_a_relative_data_file_is_anchored_at_the_toml_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "vd.json").write_text('{"cpu": "arm"}', encoding="utf-8")
        toml_path = docs / "ubproject.toml"
        toml_path.write_text('[variants]\ndata_file = "vd.json"\n', encoding="utf-8")
        monkeypatch.chdir(tmp_path)  # the working directory must not matter
        result = read_variants(load_toml(toml_path), toml_path)
        assert result.data_file == docs / "vd.json"
        assert result.data == {"cpu": "arm"}

    def test_a_symlinked_toml_directory_is_not_resolved(self, tmp_path: Path) -> None:
        real = tmp_path / "real"
        real.mkdir()
        (real / "vd.json").write_text('{"cpu": "arm"}', encoding="utf-8")
        link = tmp_path / "link"
        try:
            link.symlink_to(real, target_is_directory=True)
        except OSError:  # pragma: no cover - Windows without the symlink privilege
            pytest.skip("creating a symlink needs a privilege this account lacks")
        toml_path = link / "ubproject.toml"
        toml_path.write_text('[variants]\ndata_file = "vd.json"\n', encoding="utf-8")
        result = read_variants(load_toml(toml_path), toml_path)
        assert result.data_file == link / "vd.json"
        assert result.data == {"cpu": "arm"}


class TestOverride:
    """A data-file override swaps the file, never the table (contract section 6.8).

    The corpus compares the map, the file and the findings; these pin ``location``, the
    default, that the override is used as given, and the wording of its refusals.
    """

    def test_no_override_is_the_default(self, tmp_path: Path) -> None:
        toml = '[variants]\ndata_file = "nmc.json"\n'
        files = {"nmc.json": {"chem": "nmc"}}
        assert _read(tmp_path, toml, files) == _read(
            tmp_path, toml, files, data_file_override=None
        )

    @pytest.mark.parametrize(
        ("toml", "location"),
        [
            ('[variants]\ndata_file = "nmc.json"\n', "variants"),
            ('[needs]\nvariant_data_file = "nmc.json"\n', "needs"),
            ('[project]\nname = "demo"\n', "variants"),
            (
                '[variants]\ndata_file = "nmc.json"\n'
                '[needs]\nvariant_data_file = "nmc.json"\n',
                "variants",
            ),
        ],
        ids=["variants", "needs", "neither", "both"],
    )
    def test_the_location_is_the_documents(
        self, tmp_path: Path, toml: str, location: str
    ) -> None:
        override = tmp_path / "lfp.json"
        result = _read(
            tmp_path,
            toml,
            {"lfp.json": {"chem": "lfp"}},
            data_file_override=override,
        )
        assert result.location == location
        assert result.data_file == override
        assert result.data == {"chem": "lfp"}

    def test_the_findings_are_the_documents(self, tmp_path: Path) -> None:
        """The replaced [needs] file is still a key the document declares in the
        location it reads, so it is reported as it would be without the override."""
        toml = '[needs]\nvariant_data_file = "nmc.json"\n[needs.variant_data]\nx = 1\n'
        files = {"nmc.json": {"chem": "nmc"}, "lfp.json": {"chem": "lfp"}}
        plain = _read(tmp_path, toml, files)
        overridden = _read(
            tmp_path, toml, files, data_file_override=tmp_path / "lfp.json"
        )
        assert overridden.diagnostics == plain.diagnostics
        assert overridden.data == {"chem": "lfp", "x": 1}

    def test_a_relative_override_is_used_as_given(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Not anchored at the TOML's directory: the override did not come from it."""
        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "lfp.json").write_text('{"chem": "docs"}', encoding="utf-8")
        (tmp_path / "lfp.json").write_text('{"chem": "cwd"}', encoding="utf-8")
        toml_path = docs / "ubproject.toml"
        toml_path.write_text("[variants.data]\nx = 1\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        result = read_variants(
            load_toml(toml_path), toml_path, data_file_override=Path("lfp.json")
        )
        assert result.data_file == Path("lfp.json")
        assert result.data == {"chem": "cwd", "x": 1}

    def test_the_replaced_legacy_file_is_not_opened(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            '[needs]\nvariant_data_file = "absent.json"\n',
            {"lfp.json": {"chem": "lfp"}},
            data_file_override=tmp_path / "lfp.json",
        )
        assert result.data == {"chem": "lfp"}

    def test_a_prefixed_location_is_overridden_alike(self, tmp_path: Path) -> None:
        result = _read(
            tmp_path,
            '[tool.needs]\nvariant_data_file = "absent.json"\n'
            '[tool.needs.variant_data]\nedition = "pro"\n',
            {"lfp.json": {"chem": "lfp"}},
            needs_table="tool.needs",
            variants_table="tool.variants",
            data_file_override=tmp_path / "lfp.json",
        )
        assert result.location == "needs"
        assert result.data == {"chem": "lfp", "edition": "pro"}

    def test_a_missing_override_names_the_override_alone(self, tmp_path: Path) -> None:
        """The TOML and its table did not name the file, so the message does not
        blame them."""
        override = tmp_path / "absent.json"
        with pytest.raises(ProjectConfigError) as info:
            _read(
                tmp_path,
                '[variants]\ndata_file = "nmc.json"\n',
                {"nmc.json": {"chem": "nmc"}},
                data_file_override=override,
            )
        assert str(info.value) == f"variant data file not found: {override}"

    def test_an_inline_error_still_names_the_toml_and_the_table(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(
            ProjectConfigError, match=r"\[variants\]: var\.mixed\[1\]"
        ) as info:
            _read(
                tmp_path,
                "[variants.data]\nmixed = [1, 'a']\n",
                {"lfp.json": {"chem": "lfp"}},
                data_file_override=tmp_path / "lfp.json",
            )
        assert str(info.value).startswith(str(tmp_path / "ubproject.toml"))

    @pytest.mark.parametrize(
        "toml",
        ['[variants]\ndata_file = ["a.json"]\n', "[needs]\nvariant_data_file = 3\n"],
        ids=["variants-list", "needs-int"],
    )
    def test_the_replaced_value_is_still_held_to_its_type(
        self, tmp_path: Path, toml: str
    ) -> None:
        with pytest.raises(ProjectConfigError, match="must be one non-empty path"):
            _read(
                tmp_path,
                toml,
                {"lfp.json": {"chem": "lfp"}},
                data_file_override=tmp_path / "lfp.json",
            )


class TestNoDataFile:
    """An override may name NO file (``NO_DATA_FILE``): the location's file is replaced
    by none -- not opened, not validated -- and everything else is the document's."""

    @pytest.mark.parametrize(
        ("toml", "location", "data"),
        [
            (
                '[variants]\ndata_file = "absent.json"\n[variants.data]\nx = 1\n',
                "variants",
                {"x": 1},
            ),
            (
                '[needs]\nvariant_data_file = "absent.json"\n'
                "[needs.variant_data]\nx = 1\n",
                "needs",
                {"x": 1},
            ),
            ('[variants]\ndata_file = "absent.json"\n', "variants", {}),
            ('[project]\nname = "demo"\n', "variants", {}),
        ],
        ids=["variants", "needs", "file-only", "neither"],
    )
    def test_the_file_is_replaced_by_none(
        self, tmp_path: Path, toml: str, location: str, data: dict[str, object]
    ) -> None:
        result = _read(tmp_path, toml, data_file_override=NO_DATA_FILE)
        assert result.location == location
        assert result.data_file is None
        assert result.data == data

    def test_a_malformed_replaced_file_is_not_validated(self, tmp_path: Path) -> None:
        (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
        result = _read(
            tmp_path,
            '[variants]\ndata_file = "bad.json"\n',
            data_file_override=NO_DATA_FILE,
        )
        assert result.data == {}

    def test_the_findings_are_the_documents(self, tmp_path: Path) -> None:
        toml = (
            '[variants]\ndata_file = "absent.json"\n'
            '[needs]\nvariant_data_file = "absent.json"\n'
        )
        result = _read(tmp_path, toml, data_file_override=NO_DATA_FILE)
        assert _codes(result.diagnostics) == [
            (VARIANT_DATA_LOCATION, "needs.variant_data_file")
        ]

    def test_the_replaced_value_is_still_held_to_its_type(self, tmp_path: Path) -> None:
        with pytest.raises(ProjectConfigError, match="must be one non-empty path"):
            _read(
                tmp_path,
                '[variants]\ndata_file = ""\n',
                data_file_override=NO_DATA_FILE,
            )

    def test_the_sentinel_is_one_value(self) -> None:
        assert NO_DATA_FILE is NoDataFile.NO_DATA_FILE
        assert repr(NO_DATA_FILE) == "ub_project.NO_DATA_FILE"


class TestRefusals:
    @pytest.mark.parametrize(
        ("toml", "match"),
        [
            ('variants = ["pro"]\n', r"\[variants\] must be a table, got list"),
            ('[variants]\ndata = "x"\n', r"\[variants\] data must be a table, got str"),
            (
                '[variants]\ndata_file = ["a.json"]\n',
                r"\[variants\] data_file must be one non-empty path string, got list",
            ),
            (
                '[variants]\ndata_file = ""\n',
                r"\[variants\] data_file must be one non-empty path string, got ''",
            ),
            (
                '[needs]\nvariant_data = "x"\n',
                r"\[needs\] variant_data must be a table, got str",
            ),
            (
                "[needs]\nvariant_data_file = 3\n",
                r"\[needs\] variant_data_file must be one non-empty path string, got int",
            ),
            ('needs = "x"\n', r"\[needs\] must be a table, got str"),
            (
                "[variants.data]\nmixed = [1, 'a']\n",
                r"\[variants\]: var\.mixed\[1\]: an array must hold one type",
            ),
            (
                '[variants]\ndata_file = "absent.json"\n',
                r"\[variants\]: variant data file not found",
            ),
            (
                '[needs]\nvariant_data_file = "absent.json"\n',
                r"\[needs\]: variant data file not found",
            ),
        ],
        ids=[
            "variants-not-a-table",
            "data-not-a-table",
            "data-file-a-list",
            "data-file-empty",
            "legacy-data-not-a-table",
            "legacy-data-file-not-a-string",
            "needs-not-a-table",
            "invalid-inline-data",
            "missing-data-file",
            "missing-legacy-data-file",
        ],
    )
    def test_refusals_name_the_file_and_the_rule(
        self, tmp_path: Path, toml: str, match: str
    ) -> None:
        with pytest.raises(ProjectConfigError, match=match) as info:
            _read(tmp_path, toml)
        assert str(tmp_path / "ubproject.toml") in str(info.value)


def _read_chain(tmp_path: Path, files: dict[str, str], **options: object):
    """Write *files* (``/``-separated names, TOML or JSON text) and read the chain of
    ``ubproject.toml``."""
    for name, text in files.items():
        path = tmp_path.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return read_project_variants(load_project(tmp_path / "ubproject.toml"), **options)


class TestProjectVariants:
    """``read_project_variants``: the rules of ``read_variants`` over an ``extend`` chain.

    The corpus pins the outcomes; these pin what it does not compare -- the location,
    which file a message names, and the per-file type check.
    """

    def test_a_chain_of_one_reads_as_read_variants(self, tmp_path: Path) -> None:
        toml = (
            '[variants]\ndata_file = "vd.json"\nbogus = 1\n[needs]\nvariant_data = {}\n'
        )
        files = {"ubproject.toml": toml, "vd.json": '{"a": 1}'}
        chained = _read_chain(tmp_path, files)
        single = read_variants(
            load_toml(tmp_path / "ubproject.toml"), tmp_path / "ubproject.toml"
        )
        assert chained == single

    def test_the_location_is_chosen_on_the_merged_document(
        self, tmp_path: Path
    ) -> None:
        result = _read_chain(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n[needs.variant_data]\na = 1\n',
                "base.toml": "[variants.data]\nb = 2\n",
            },
        )
        assert result.location == "variants"
        assert result.data == {"b": 2}

    def test_a_finding_names_the_file_that_set_the_key(self, tmp_path: Path) -> None:
        result = _read_chain(
            tmp_path,
            {
                "ubproject.toml": 'extend = "shared/base.toml"\n[variants.data]\na = 1\n',
                "shared/base.toml": "[variants]\nbogus = 1\n[needs.variant_data]\nb = 2\n",
            },
        )
        base = str(tmp_path / "shared" / "base.toml")
        assert [d.message.startswith(base) for d in result.diagnostics] == [True, True]
        assert _codes(result.diagnostics) == [
            (VARIANTS_UNKNOWN_KEY, "variants.bogus"),
            (VARIANT_DATA_LOCATION, "needs.variant_data"),
        ]

    def test_a_missing_base_data_file_names_the_base(self, tmp_path: Path) -> None:
        with pytest.raises(ProjectConfigError) as caught:
            _read_chain(
                tmp_path,
                {
                    "ubproject.toml": 'extend = "shared/base.toml"\n',
                    "shared/base.toml": '[variants]\ndata_file = "missing.json"\n',
                },
            )
        message = str(caught.value)
        assert message.startswith(str(tmp_path / "shared" / "base.toml"))
        assert str(tmp_path / "shared" / "missing.json") in message

    @pytest.mark.parametrize(
        "base",
        [
            "[variants]\ndata_file = 3\n",
            "[variants]\ndata = 3\n",
            '[needs]\nvariant_data_file = ["a.json"]\n',
            '[needs]\nvariant_data = "x"\n',
            "variants = 3\n",
        ],
        ids=["data-file", "data", "legacy-data-file", "legacy-data", "table"],
    )
    def test_a_replaced_value_of_the_wrong_type_is_still_refused(
        self, tmp_path: Path, base: str
    ) -> None:
        """ubCode reads every file of the chain before it merges any."""
        with pytest.raises(ProjectConfigError) as caught:
            _read_chain(
                tmp_path,
                {
                    "ubproject.toml": 'extend = "base.toml"\n'
                    '[variants]\ndata = {}\ndata_file = "vd.json"\n'
                    '[needs]\nvariant_data = {}\nvariant_data_file = "vd.json"\n',
                    "base.toml": base,
                    "vd.json": "{}",
                },
            )
        assert str(caught.value).startswith(str(tmp_path / "base.toml"))

    def test_an_empty_base_data_file_a_child_replaces_is_not_refused(
        self, tmp_path: Path
    ) -> None:
        """Only the types are held per file: emptiness is the merged value's question."""
        result = _read_chain(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n[variants]\ndata_file = "vd.json"\n',
                "base.toml": '[variants]\ndata_file = ""\n',
                "vd.json": '{"a": 1}',
            },
        )
        assert result.data == {"a": 1}

    def test_the_prefix_reads_the_merged_document(self, tmp_path: Path) -> None:
        """A prefix is one table of the document, merged one level like any other."""
        result = _read_chain(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n[tool.acme.variants.data]\na = 1\n',
                "base.toml": "[tool.other]\nx = 1\n",
            },
            needs_table="tool.acme.needs",
            variants_table="tool.acme.variants",
        )
        assert result.data == {"a": 1}


@pytest.mark.parametrize(
    ("needs", "rule"),
    [
        ("variant_data_file = 3", "must be one non-empty path string, got int"),
        ('variant_data = "x"', "must be a table, got str"),
        (
            'variant_data_file = ["a.json"]',
            "must be one non-empty path string, got list",
        ),
    ],
    ids=["data-file-int", "data-str", "data-file-list"],
)
@pytest.mark.parametrize("reader", ["read_variants", "read_project_variants"])
def test_the_location_not_read_is_held_to_its_types(
    tmp_path: Path, needs: str, rule: str, reader: str
) -> None:
    """ubCode reads the file against its typed schema, so a wrong-typed [needs] key is
    refused even when [variants] is read; both readers hold it alike (section 6.4)."""
    toml_path = tmp_path / "ubproject.toml"
    toml_path.write_text(
        f"[variants.data]\na = 1\n[needs]\n{needs}\n", encoding="utf-8"
    )
    with pytest.raises(ProjectConfigError, match=rule) as info:
        if reader == "read_variants":
            read_variants(load_toml(toml_path), toml_path)
        else:
            read_project_variants(load_project(toml_path))
    assert str(info.value).startswith(f"{toml_path}: [needs] ")


def test_an_empty_ignored_data_file_is_not_refused(tmp_path: Path) -> None:
    """Only the type: whether a data file names one is the location read's question."""
    toml_path = tmp_path / "ubproject.toml"
    toml_path.write_text(
        '[variants.data]\na = 1\n[needs]\nvariant_data_file = ""\n', encoding="utf-8"
    )
    result = read_variants(load_toml(toml_path), toml_path)
    assert result.data == {"a": 1}
    assert _codes(result.diagnostics) == [
        (VARIANT_DATA_LOCATION, "needs.variant_data_file")
    ]


def test_the_named_file_s_data_file_may_anchor_elsewhere(tmp_path: Path) -> None:
    """``named_directory`` moves the named file's data file only; a base's stays put."""
    (tmp_path / "shared").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "vd.json").write_text('{"a": "other"}', encoding="utf-8")
    (tmp_path / "shared" / "vd.json").write_text('{"a": "shared"}', encoding="utf-8")
    toml_path = tmp_path / "ubproject.toml"
    toml_path.write_text(
        'extend = "shared/base.toml"\n[variants]\ndata_file = "vd.json"\n',
        encoding="utf-8",
    )
    (tmp_path / "shared" / "base.toml").write_text(
        '[needs]\nvariant_data_file = "vd.json"\n', encoding="utf-8"
    )
    chain = load_project(toml_path)
    result = read_project_variants(chain, named_directory=tmp_path / "other")
    assert result.data_file == tmp_path / "other" / "vd.json"
    assert result.data == {"a": "other"}
    toml_path.write_text('extend = "shared/base.toml"\n', encoding="utf-8")
    (tmp_path / "shared" / "base.toml").write_text(
        '[variants]\ndata_file = "vd.json"\n', encoding="utf-8"
    )
    result = read_project_variants(
        load_project(toml_path), named_directory=tmp_path / "other"
    )
    assert result.data_file == tmp_path / "shared" / "vd.json"
