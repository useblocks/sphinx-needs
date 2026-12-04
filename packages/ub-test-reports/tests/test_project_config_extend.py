"""``[test_reports]`` across an ``extend`` chain (sphinx-needs#2469).

A ``ubproject.toml`` may name a base file in a top-level ``extend`` key, as ubCode
reads it. The loader reads the file with every file it extends, through ub-project
(``load_project`` and ``ProjectChain.merge``), so a ``[test_reports]`` kept in a
shared base is read rather than silently missed, a nearer file's key wins by
ubCode's rule for the table, and a relative path is anchored at the directory of
the file that set it. The ubCode tests mirrored here are in
``rust/ubc_config/tests/test_test_reports_section.rs``.
"""

import json
import os
from pathlib import Path

import pytest

from ub_project import ProjectConfigError
from ub_test_reports.cli import main
from ub_test_reports.projectconfig import (
    DEFAULT_TOML_FILENAME,
    TomlConfigError,
    load_project_config,
    needs_settings,
)

PYTEST_XML = str(Path(__file__).parent / "fixtures" / "pytest_data.xml")

#: A complete named ``case`` entry, as the base of the folding cases below.
_BASE_CASE = """
[test_reports.case]
directive = "test-case"
type = "mycase"
name = "Test-Case"
prefix = "MC_"
color = "#999999"
style = "rectangle"
"""


def _project(tmp_path, files):
    """Write *files* (a relative path -> TOML text) under *tmp_path*.

    :returns: The first file's path, the one the loader is given.
    """
    written = []
    for name, text in files.items():
        path = tmp_path / Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written[0]


class TestInheritance:
    """A base's ``[test_reports]`` is read, and the nearer file wins."""

    def test_an_inherited_section_is_read(self, tmp_path):
        # The issue's report: the named file has no [test_reports] of its own, and
        # the section in the base it extends was silently missed.
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": 'extend = "../shared/base.toml"\n',
                "shared/base.toml": (
                    "[test_reports]\n"
                    'file_option = "report_file"\n'
                    "deterministic_case_ids = true\n"
                ),
            },
        )
        section = load_project_config(named)
        assert section == {
            "file_option": "report_file",
            "deterministic_case_ids": True,
        }

    def test_a_nearer_key_wins_and_an_inherited_key_is_kept(self, tmp_path):
        # ubCode: an_extended_section_anchors_at_its_own_file
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": (
                    'extend = "../shared/base.toml"\n\n'
                    "[test_reports]\ncase_id_length = 9\n"
                ),
                "shared/base.toml": (
                    "[test_reports]\n"
                    'rootdir = "reports"\n'
                    "case_id_length = 4\n"
                    "suite_id_length = 6\n"
                ),
            },
        )
        section = load_project_config(named)
        assert section["rootdir"] == str(tmp_path / "shared" / "reports")
        assert section["case_id_length"] == 9, "the nearer file wins"
        assert section["suite_id_length"] == 6, "the inherited key is kept"

    def test_a_three_file_chain_is_read_nearest_first(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "a/ubproject.toml": (
                    'extend = "../b/ubproject.toml"\n\n[test_reports]\ncase_id_length = 1\n'
                ),
                "b/ubproject.toml": (
                    'extend = "../c/ubproject.toml"\n\n'
                    "[test_reports]\ncase_id_length = 2\nsuite_id_length = 2\n"
                ),
                "c/ubproject.toml": (
                    "[test_reports]\n"
                    "case_id_length = 3\nsuite_id_length = 3\n"
                    'import_encoding = "latin1"\n'
                ),
            },
        )
        section = load_project_config(named)
        assert section == {
            "case_id_length": 1,
            "suite_id_length": 2,
            "import_encoding": "latin1",
        }

    @pytest.mark.parametrize(
        ("base", "child", "expected"),
        [
            pytest.param(
                _BASE_CASE,
                '[test_reports.case]\ncolor = "#123456"\n',
                ["test-case", "mycase", "Test-Case", "MC_", "#123456", "rectangle"],
                id="table-over-table",
            ),
            pytest.param(
                _BASE_CASE,
                "[test_reports]\n"
                'case = ["test-case", "c2", "C2", "C2_", "#222222", "node"]\n',
                ["test-case", "c2", "C2", "C2_", "#222222", "node"],
                id="list-over-table",
            ),
            pytest.param(
                "[test_reports]\n"
                'case = ["test-case", "c2", "C2", "C2_", "#222222", "node"]\n',
                _BASE_CASE,
                ["test-case", "mycase", "Test-Case", "MC_", "#999999", "rectangle"],
                id="table-over-list",
            ),
            pytest.param(
                # the base's table is incomplete on its own; the merged entry is
                # what is validated, as ubCode validates the folded value
                '[test_reports.case]\ntype = "mycase"\nprefix = "MC_"\n',
                "[test_reports.case]\n"
                'directive = "test-case"\nname = "Test-Case"\n'
                'color = "#123456"\nstyle = "rectangle"\n',
                ["test-case", "mycase", "Test-Case", "MC_", "#123456", "rectangle"],
                id="a-base-table-completed-by-the-child",
            ),
        ],
    )
    def test_an_extended_need_type_table_folds_key_by_key(
        self, tmp_path, base, child, expected
    ):
        # ubCode: an_extended_need_type_table_folds_key_by_key -- two tables fold
        # key by key (the child's color joins the base's other keys); a positional
        # list on either side is one value, and the nearer one is kept whole.
        # ubCode lets a table leave keys out, each taking its default; this reader
        # requires all six, so the base here is a complete table.
        named = _project(
            tmp_path,
            {
                "child/ubproject.toml": (
                    f'extend = "../parent/ubproject.toml"\n\n{child}'
                ),
                "parent/ubproject.toml": base,
            },
        )
        assert load_project_config(named)["case"] == expected

    def test_build_needs_folds_key_by_key(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "ubproject.toml": (
                    'extend = "base.toml"\n\n[test_reports.build.needs]\nversion = "2.0"\n'
                ),
                "base.toml": (
                    "[test_reports.build.needs]\n"
                    'project = "Shared"\nversion = "1.0"\ntags = ["ci"]\n'
                ),
            },
        )
        assert needs_settings(load_project_config(named)) == {
            "version": "2.0",
            "project": "Shared",
            "tags": ["ci"],
        }

    def test_the_converter_reads_an_inherited_build_needs_table(self, tmp_path):
        # The command line reads the merged section too: one loader, one verdict.
        (tmp_path / ".git").mkdir()
        _project(
            tmp_path,
            {
                "ubproject.toml": 'extend = "shared/base.toml"\n',
                "shared/base.toml": (
                    '[test_reports.build.needs]\nproject = "Shared"\nversion = "3.1"\n'
                ),
            },
        )
        previous = os.getcwd()
        os.chdir(tmp_path)
        try:
            code = main(["build", "needs", PYTEST_XML, "-o", "needs.json"])
        finally:
            os.chdir(previous)
        assert code == 0
        payload = json.loads((tmp_path / "needs.json").read_text(encoding="utf-8"))
        assert payload["project"] == "Shared"
        assert payload["current_version"] == "3.1"


class TestAnchoring:
    """A relative path is anchored at the directory of the file that set it."""

    def test_a_base_s_paths_anchor_at_the_base_s_directory(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": 'extend = "../shared/base.toml"\n',
                "shared/base.toml": (
                    "[test_reports]\n"
                    'rootdir = "reports"\n'
                    'report_template = "templates/report.txt"\n'
                ),
            },
        )
        section = load_project_config(named)
        assert section["rootdir"] == str(tmp_path / "shared" / "reports")
        assert section["report_template"] == str(
            tmp_path / "shared" / "templates" / "report.txt"
        )

    def test_each_key_anchors_at_its_own_file(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": (
                    'extend = "../shared/base.toml"\n\n[test_reports]\nrootdir = "docs"\n'
                ),
                "shared/base.toml": (
                    "[test_reports]\n"
                    'rootdir = "reports"\n'
                    'report_template = "report.txt"\n'
                ),
            },
        )
        section = load_project_config(named)
        assert section["rootdir"] == str(tmp_path / "project" / "docs")
        assert section["report_template"] == str(tmp_path / "shared" / "report.txt")

    def test_an_empty_report_template_inherits_the_base_s(self, tmp_path):
        # ubCode's sentinel: `report_template = ""` is not set, so the base's
        # template is taken, with the base's directory as its anchor.
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": (
                    'extend = "../shared/base.toml"\n\n'
                    '[test_reports]\nreport_template = ""\n'
                ),
                "shared/base.toml": '[test_reports]\nreport_template = "report.txt"\n',
            },
        )
        section = load_project_config(named)
        assert section["report_template"] == str(tmp_path / "shared" / "report.txt")

    def test_the_named_file_s_paths_anchor_as_the_file_was_given(
        self, tmp_path, monkeypatch
    ):
        # Following the chain changes what is read, not how the named file's own
        # paths are anchored: at its directory in the form the caller gave it
        # (here relative), while a base's are at the base's own directory, which
        # the chain names absolute.
        _project(
            tmp_path,
            {
                "project/ubproject.toml": (
                    'extend = "../shared/base.toml"\n\n[test_reports]\nrootdir = "docs"\n'
                ),
                "shared/base.toml": '[test_reports]\nreport_template = "report.txt"\n',
            },
        )
        monkeypatch.chdir(tmp_path)
        section = load_project_config(Path("project") / DEFAULT_TOML_FILENAME)
        assert section["rootdir"] == str(Path("project") / "docs")
        assert section["report_template"] == str(tmp_path / "shared" / "report.txt")


class TestMessages:
    """A message about a key names the file the key came from."""

    def test_a_wrong_type_in_a_base_names_the_base(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": 'extend = "../shared/base.toml"\n',
                "shared/base.toml": '[test_reports]\nsuite_id_length = "six"\n',
            },
        )
        with pytest.raises(TomlConfigError) as caught:
            load_project_config(named)
        assert str(caught.value).startswith(
            f"{tmp_path / 'shared' / 'base.toml'}: [test_reports] suite_id_length "
        )

    def test_a_wrong_type_in_the_named_file_names_it(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": (
                    'extend = "../shared/base.toml"\n\n'
                    '[test_reports.build.needs]\ntags = "ci"\n'
                ),
                "shared/base.toml": '[test_reports.build.needs]\nproject = "p"\n',
            },
        )
        with pytest.raises(TomlConfigError) as caught:
            load_project_config(named)
        assert str(caught.value).startswith(
            f"{named}: [test_reports] build.needs.tags "
        )

    def test_unknown_keys_are_reported_once_per_file(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "project/ubproject.toml": (
                    'extend = "../shared/base.toml"\n\n[test_reports]\nmine = 1\n'
                ),
                "shared/base.toml": (
                    "[test_reports]\ntheirs = 1\nalso_theirs = 2\n\n"
                    "[test_reports.build.needs]\nunmodelled = 3\n"
                ),
            },
        )
        reported = []
        load_project_config(named, reported.append)
        base = tmp_path / "shared" / "base.toml"
        assert [message.split(": ignoring")[0] for message in reported] == [
            str(base),
            str(named),
            str(base),
        ]
        assert "[test_reports]: also_theirs, theirs." in reported[0]
        assert "[test_reports]: mine." in reported[1]
        assert "[test_reports.build.needs]: unmodelled." in reported[2]


class TestRefusals:
    """A chain that cannot be followed goes through the loader's error route."""

    def _refusal(self, named):
        with pytest.raises(TomlConfigError) as caught:
            load_project_config(named)
        # the one exception both consumers catch, with ub-project's message
        assert type(caught.value) is TomlConfigError
        assert isinstance(caught.value.__cause__, ProjectConfigError)
        assert str(caught.value) == str(caught.value.__cause__)
        return str(caught.value)

    def test_a_cycle_is_refused(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "a.toml": 'extend = "b.toml"\n',
                "b.toml": 'extend = "a.toml"\n[test_reports]\ncase_id_length = 4\n',
            },
        )
        message = self._refusal(named)
        assert message.startswith(f"circular `extend`: {tmp_path / 'a.toml'} ")

    def test_a_missing_base_is_refused(self, tmp_path):
        named = _project(tmp_path, {"ubproject.toml": 'extend = "missing.toml"\n'})
        message = self._refusal(named)
        assert message.startswith(f"{tmp_path / 'missing.toml'}: ")
        assert message.endswith(f"(extended by {named}: `extend = 'missing.toml'`)")

    def test_an_invalid_base_is_refused(self, tmp_path):
        named = _project(
            tmp_path,
            {
                "ubproject.toml": 'extend = "base.toml"\n',
                "base.toml": "[test_reports\n",
            },
        )
        message = self._refusal(named)
        assert message.startswith(f"{tmp_path / 'base.toml'}: invalid TOML: ")
