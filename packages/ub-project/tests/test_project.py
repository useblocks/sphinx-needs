"""Find, load, select and anchor: :mod:`ub_project.project`."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from datetime import datetime, time
from pathlib import Path

import pytest

from ub_project import (
    DEFAULT_FILENAME,
    ProjectConfigError,
    anchor,
    find_project_config,
    load_toml,
    loads_toml,
    select_table,
    table_path,
)


def _write(directory: Path, text: str = "", name: str = DEFAULT_FILENAME) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


class TestFindProjectConfig:
    """The upward search, bounded by the repository root or, outside one, the distribution root.

    Moved from sphinx-test-reports' ``projectconfig.py`` as is; these cases are that
    module's, re-pointed at this package.
    """

    def test_finds_the_file_in_the_starting_directory(self, tmp_path: Path) -> None:
        config = _write(tmp_path)
        assert find_project_config(tmp_path) == config

    def test_walks_up_to_the_repository_root(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        config = _write(tmp_path)
        deep = tmp_path / "docs" / "source"
        deep.mkdir(parents=True)
        assert find_project_config(deep) == config

    def test_a_pyproject_toml_beside_conf_py_does_not_end_the_search(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / ".git").mkdir()
        config = _write(tmp_path)
        docs = tmp_path / "docs"
        _write(docs, name="pyproject.toml")
        assert find_project_config(docs) == config

    def test_walks_past_a_workspace_member_pyproject_toml(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        config = _write(tmp_path)
        member = tmp_path / "packages" / "dist"
        docs = member / "docs"
        docs.mkdir(parents=True)
        _write(member, name="pyproject.toml")
        assert find_project_config(docs) == config

    def test_stops_at_a_nested_repository_without_the_file(
        self, tmp_path: Path
    ) -> None:
        _write(tmp_path)
        inner = tmp_path / "vendor" / "inner"
        docs = inner / "docs"
        docs.mkdir(parents=True)
        _write(inner, "gitdir: elsewhere\n", name=".git")
        assert find_project_config(docs) is None

    def test_stops_at_the_distribution_root_without_a_repository(
        self, tmp_path: Path
    ) -> None:
        _write(tmp_path)  # a stranger's, two levels up
        dist = tmp_path / "downloads" / "demo-1.0.0"
        docs = dist / "docs"
        docs.mkdir(parents=True)
        _write(dist, name="pyproject.toml")
        assert find_project_config(docs) is None

    def test_the_file_at_the_distribution_root_is_still_found(
        self, tmp_path: Path
    ) -> None:
        dist = tmp_path / "demo-1.0.0"
        docs = dist / "docs"
        docs.mkdir(parents=True)
        _write(dist, name="pyproject.toml")
        config = _write(dist)
        assert find_project_config(docs) == config

    def test_the_file_wins_over_the_marker_in_one_directory(
        self, tmp_path: Path
    ) -> None:
        config = _write(tmp_path)
        (tmp_path / ".git").mkdir()
        assert find_project_config(tmp_path) == config

    def test_missing_file_is_none(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        assert find_project_config(tmp_path) is None

    def test_a_fruitless_search_reports_where_it_ended(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        docs = tmp_path / "docs"
        docs.mkdir()
        reported: list[str] = []
        assert find_project_config(docs, report=reported.append) is None
        assert len(reported) == 1
        assert str(docs) in reported[0]
        assert f"repository root {tmp_path}" in reported[0]
        assert ".git" in reported[0]

    def test_a_fruitless_search_reports_the_distribution_root(
        self, tmp_path: Path
    ) -> None:
        dist = tmp_path / "demo-1.0.0"
        docs = dist / "docs"
        docs.mkdir(parents=True)
        _write(dist, name="pyproject.toml")
        reported: list[str] = []
        assert find_project_config(docs, report=reported.append) is None
        assert len(reported) == 1
        assert f"distribution root {dist}" in reported[0]
        assert "pyproject.toml" in reported[0]

    def test_a_successful_search_reports_nothing(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        _write(tmp_path)
        reported: list[str] = []
        find_project_config(tmp_path / "docs", report=reported.append)
        assert reported == []

    def test_an_explicit_filename_is_searched_for(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        _write(tmp_path)  # the default name must not satisfy the search
        config = _write(tmp_path, name="other.toml")
        docs = tmp_path / "docs"
        docs.mkdir()
        assert find_project_config(docs, filename="other.toml") == config

    def test_an_explicit_filename_that_is_absent_is_reported(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / ".git").mkdir()
        _write(tmp_path)
        reported: list[str] = []
        assert (
            find_project_config(tmp_path, filename="other.toml", report=reported.append)
            is None
        )
        assert reported
        assert "other.toml" in reported[0]

    def test_a_directory_named_like_the_file_is_not_the_file(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / ".git").mkdir()
        (tmp_path / "docs" / DEFAULT_FILENAME).mkdir(parents=True)
        config = _write(tmp_path)
        assert find_project_config(tmp_path / "docs") == config

    def test_a_relative_start_is_searched_from_the_working_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / ".git").mkdir()
        config = _write(tmp_path)
        docs = tmp_path / "docs"
        docs.mkdir()
        monkeypatch.chdir(docs)
        found = find_project_config(Path())
        assert found is not None
        # compared resolved on both sides: a Windows TEMP can be an 8.3 short name, which
        # `Path().absolute()` after a chdir spells differently from `tmp_path`
        assert found.resolve() == config.resolve()

    def test_a_symlinked_start_walks_the_link_s_parents(self, tmp_path: Path) -> None:
        """The start is made absolute WITHOUT resolving: a symlinked ``docs/`` belongs to
        the repository it is linked into, not to the one its target lives in."""
        repo = tmp_path / "repo"
        (repo / ".git").mkdir(parents=True)
        config = _write(repo)
        elsewhere = tmp_path / "elsewhere"
        (elsewhere / ".git").mkdir(parents=True)
        target = elsewhere / "docs"
        target.mkdir()
        link = repo / "docs"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:  # pragma: no cover - Windows without the symlink privilege
            pytest.skip("creating a symlink needs a privilege this account lacks")
        assert find_project_config(link) == config


class TestLoadToml:
    def test_reads_a_document(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "[needs]\nid_required = true\n[variants.data]\nx = 1\n")
        assert load_toml(path) == {
            "needs": {"id_required": True},
            "variants": {"data": {"x": 1}},
        }

    def test_invalid_toml_names_the_file(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "[variants\n")
        with pytest.raises(ProjectConfigError, match="invalid TOML") as info:
            load_toml(path)
        assert str(path) in str(info.value)

    def test_a_missing_file_names_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / DEFAULT_FILENAME
        with pytest.raises(ProjectConfigError, match="cannot be read") as info:
            load_toml(path)
        assert str(path) in str(info.value)

    def test_a_non_utf8_file_names_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / DEFAULT_FILENAME
        path.write_bytes('[project]\nname = "café"\n'.encode("latin-1"))
        with pytest.raises(ProjectConfigError, match="not valid UTF-8 TOML") as info:
            load_toml(path)
        assert str(path) in str(info.value)

    def test_a_path_holding_a_nul_names_the_path(self, tmp_path: Path) -> None:
        """The system refuses such a path with a ValueError, not an OSError."""
        path = tmp_path / "a\0b.toml"
        with pytest.raises(ProjectConfigError, match="cannot be read") as info:
            load_toml(path)
        assert isinstance(info.value.__cause__, ValueError)

    def test_an_integer_python_cannot_hold_is_invalid_toml(
        self, tmp_path: Path
    ) -> None:
        path = _write(tmp_path, "x = " + "1" * 5000 + "\n")
        with pytest.raises(ProjectConfigError, match="invalid TOML") as info:
            load_toml(path)
        assert str(path) in str(info.value)

    def test_deep_nesting_is_invalid_toml(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "x = " + "{ a = " * 3000 + "1" + " }" * 3000 + "\n")
        with pytest.raises(ProjectConfigError, match="nested too deeply") as info:
            load_toml(path)
        assert isinstance(info.value.__cause__, RecursionError)

    def test_a_directory_is_not_readable_as_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / DEFAULT_FILENAME
        path.mkdir()
        with pytest.raises(ProjectConfigError, match="cannot be read"):
            load_toml(path)

    @pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0,
        reason="root reads unreadable files",
    )
    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="os.chmod on Windows only sets the read-only attribute; the file stays readable",
    )
    def test_an_unreadable_file_names_the_file(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "[variants]\n")
        path.chmod(0o000)
        try:
            with pytest.raises(ProjectConfigError, match="cannot be read") as info:
                load_toml(path)
        finally:
            path.chmod(0o644)
        assert str(path) in str(info.value)


#: A realistic ``ubproject.toml`` with one line of TOML 1.1 syntax in its ``[needs]`` table.
_TOML_1_1_DOCUMENT = """\
[project]
name = "demo"

[needs]
id_required = true
{line}

[variants.data]
edition = "pro"
"""

#: The six TOML 1.1 additions TOML 1.0 refuses: the line, its key and the value it reads as.
_TOML_1_1_LINES = [
    pytest.param(
        "a = { x = 1,\n  y = 2 }", "a", {"x": 1, "y": 2}, id="newline-in-inline-table"
    ),
    pytest.param(
        "a = { x = 1, y = 2, }",
        "a",
        {"x": 1, "y": 2},
        id="trailing-comma-in-inline-table",
    ),
    pytest.param('s = "\\e"', "s", "\x1b", id="escape-e"),
    pytest.param('s = "\\x41"', "s", "A", id="escape-x"),
    pytest.param("t = 12:30", "t", time(12, 30), id="time-without-seconds"),
    pytest.param(
        "d = 2026-11-03T12:30",
        "d",
        datetime(2026, 11, 3, 12, 30),
        id="datetime-without-seconds",
    ),
]


def _through_load_toml(directory: Path, text: str) -> dict[str, object]:
    return load_toml(_write(directory, text))


def _through_loads_toml(directory: Path, text: str) -> dict[str, object]:
    return loads_toml(text, directory / DEFAULT_FILENAME)


class TestLoadsToml:
    """The text twin of :func:`load_toml`, and TOML 1.1 read through both."""

    @pytest.mark.parametrize(
        "read",
        [
            pytest.param(_through_load_toml, id="load_toml"),
            pytest.param(_through_loads_toml, id="loads_toml"),
        ],
    )
    @pytest.mark.parametrize(("line", "key", "value"), _TOML_1_1_LINES)
    def test_toml_1_1_is_read(
        self,
        tmp_path: Path,
        read: Callable[[Path, str], dict[str, object]],
        line: str,
        key: str,
        value: object,
    ) -> None:
        data = read(tmp_path, _TOML_1_1_DOCUMENT.format(line=line))
        assert data == {
            "project": {"name": "demo"},
            "needs": {"id_required": True, key: value},
            "variants": {"data": {"edition": "pro"}},
        }
        needs = data["needs"]
        assert isinstance(needs, dict)
        assert type(needs[key]) is type(value)
        if isinstance(value, datetime):
            read_value = needs[key]
            assert isinstance(read_value, datetime)
            assert read_value.tzinfo is None
            assert read_value.second == 0

    def test_reads_a_document(self) -> None:
        assert loads_toml("[needs]\nid_required = true\n", "ubproject.toml") == {
            "needs": {"id_required": True}
        }

    def test_invalid_toml_names_the_source(self) -> None:
        with pytest.raises(ProjectConfigError, match="invalid TOML") as info:
            loads_toml("[variants\n", "contexts/c.toml")
        message = str(info.value)
        assert message.startswith("contexts/c.toml: invalid TOML: ")
        # the parser's own error is the cause, and its text is the message's tail
        assert info.value.__cause__ is not None
        assert message == f"contexts/c.toml: invalid TOML: {info.value.__cause__}"

    def test_a_path_source_is_named_as_the_path(self, tmp_path: Path) -> None:
        path = tmp_path / DEFAULT_FILENAME
        with pytest.raises(ProjectConfigError, match="invalid TOML") as info:
            loads_toml("a = \n", path)
        assert str(info.value).startswith(f"{path}: invalid TOML: ")


class TestSelectTable:
    DATA: dict[str, object] = {
        "needs": {"id_required": True},
        "tool": {"acme": {"needs": {"variant_data": {"x": 1}}}, "flat": "text"},
    }

    def test_a_present_table(self) -> None:
        assert select_table(self.DATA, "needs") == {"id_required": True}

    def test_a_dotted_path(self) -> None:
        assert select_table(self.DATA, "tool.acme.needs") == {"variant_data": {"x": 1}}

    def test_a_sequence_path_can_hold_a_dotted_key(self) -> None:
        data = {"tool": {"acme.docs": {"needs": {"a": 1}}}}
        assert select_table(data, ("tool", "acme.docs", "needs")) == {"a": 1}
        assert select_table(data, "tool.acme.docs.needs") is None

    @pytest.mark.parametrize(
        "path", ["absent", "tool.absent", "tool.acme.absent.deeper"]
    )
    def test_an_absent_table_is_none(self, path: str) -> None:
        assert select_table(self.DATA, path) is None

    def test_a_segment_that_is_not_a_table_is_an_error(self, tmp_path: Path) -> None:
        source = tmp_path / DEFAULT_FILENAME
        with pytest.raises(ProjectConfigError) as info:
            select_table(self.DATA, "tool.flat.needs", source=source)
        message = str(info.value)
        assert "[tool.flat] must be a table, got str" in message
        assert str(source) in message

    def test_the_last_segment_not_a_table_is_an_error(self) -> None:
        with pytest.raises(
            ProjectConfigError, match=r"\[needs\.id_required\] must be a table"
        ):
            select_table(self.DATA, "needs.id_required")

    def test_the_result_is_a_copy(self) -> None:
        selected = select_table(self.DATA, "needs")
        assert selected is not None
        selected["added"] = 1
        assert self.DATA["needs"] == {"id_required": True}

    @pytest.mark.parametrize("path", ["", "a..b", ".a", "a.", ()])
    def test_a_malformed_path_is_the_callers_mistake(
        self, path: str | tuple[str, ...]
    ) -> None:
        with pytest.raises(ValueError, match="invalid table path"):
            table_path(path)


class TestAnchor:
    """Joined, never resolved: the consumer decides what happens to symlinks and ``..``."""

    def test_a_relative_value_is_joined_onto_the_base(self, tmp_path: Path) -> None:
        assert anchor("vd.json", tmp_path) == tmp_path / "vd.json"
        assert anchor(Path("sub", "vd.json"), tmp_path) == tmp_path / "sub" / "vd.json"

    def test_an_absolute_value_is_untouched(self, tmp_path: Path) -> None:
        absolute = (tmp_path / "elsewhere" / "vd.json").absolute()
        base = tmp_path / "docs"
        assert anchor(str(absolute), base) == absolute
        assert anchor(absolute, base) == absolute

    def test_an_absolute_value_with_a_parent_segment_is_untouched(
        self, tmp_path: Path
    ) -> None:
        absolute = (tmp_path / "a" / ".." / "b" / "vd.json").absolute()
        anchored = anchor(str(absolute), tmp_path / "docs")
        assert anchored == absolute
        assert ".." in anchored.parts

    def test_an_absolute_value_through_a_symlink_is_untouched(
        self, tmp_path: Path
    ) -> None:
        real = tmp_path / "real"
        real.mkdir()
        link = tmp_path / "link"
        try:
            link.symlink_to(real, target_is_directory=True)
        except OSError:  # pragma: no cover - Windows without the symlink privilege
            pytest.skip("creating a symlink needs a privilege this account lacks")
        absolute = (link / "vd.json").absolute()
        anchored = anchor(absolute, tmp_path / "docs")
        assert anchored == absolute
        assert anchored != anchored.resolve()

    def test_a_parent_segment_is_kept(self, tmp_path: Path) -> None:
        base = tmp_path / "docs"
        anchored = anchor(str(Path("..", "shared", "vd.json")), base)
        assert anchored == base / ".." / "shared" / "vd.json"
        assert ".." in anchored.parts

    def test_a_symlinked_base_is_not_resolved(self, tmp_path: Path) -> None:
        real = tmp_path / "real"
        real.mkdir()
        (real / "vd.json").write_text("{}", encoding="utf-8")
        link = tmp_path / "link"
        try:
            link.symlink_to(real, target_is_directory=True)
        except OSError:  # pragma: no cover - Windows without the symlink privilege
            pytest.skip("creating a symlink needs a privilege this account lacks")
        anchored = anchor("vd.json", link)
        assert anchored == link / "vd.json"
        assert anchored != anchored.resolve()
        assert anchored.resolve() == (real / "vd.json").resolve()


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("x = " + "[" * 5000 + "]" * 5000 + "\n", "nested too deeply"),
        ("x = " + "1" * 5000 + "\n", "invalid TOML"),
    ],
    ids=["deep", "integer-limit"],
)
def test_loads_toml_refuses_what_load_toml_refuses(text: str, rule: str) -> None:
    """The text twin wraps the same two parser failures in a ``ProjectConfigError``."""
    with pytest.raises(ProjectConfigError, match=rule) as info:
        loads_toml(text, "the-source")
    assert str(info.value).startswith("the-source: ")
