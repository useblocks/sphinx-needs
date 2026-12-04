"""The reader, held to the shared conformance corpus.

``tests/fixtures/ubproject_reading_conformance.toml`` is the executable half of
``design/reading-contract.md``. This package is its repository of record and ubCode is to
vendor it, so every case here is a statement both readers are to be held to. Two things
are asserted and both matter:

* every case's outcome -- the merged map, the anchored data file and the findings, or a
  refusal -- read, as ubCode's runner reads it, with the case's ``extend`` chain followed;
* the number of cases, so that a trimmed corpus is a red test rather than quietly reduced
  coverage.
"""

from __future__ import annotations

import tomllib
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ub_project import (
    NO_DATA_FILE,
    NoDataFile,
    ProjectConfigError,
    VariantsResult,
    load_project,
    load_toml,
    loads_toml,
    read_project_variants,
    read_variants,
)

CORPUS_PATH = Path(__file__).parent / "fixtures" / "ubproject_reading_conformance.toml"

#: The number of ``[[case]]`` rows the corpus carries.
#:
#: Raising it is the normal consequence of adding a case; lowering it needs a reason in
#: the commit message, and ubCode's vendored copy has to follow either way.
EXPECTED_CASE_COUNT = 98

#: The placeholder a case's ``toml`` uses for the absolute path of its own directory.
CASE_DIR = "{case_dir}"


def _corpus() -> list[dict[str, Any]]:
    with CORPUS_PATH.open("rb") as handle:
        return tomllib.load(handle)["case"]


CASES = _corpus()


def test_the_corpus_still_has_every_case() -> None:
    assert len(CASES) == EXPECTED_CASE_COUNT, (
        f"{CORPUS_PATH.name} carries {len(CASES)} cases, expected "
        f"{EXPECTED_CASE_COUNT}. Adding a case means raising EXPECTED_CASE_COUNT; "
        "anything else means cases were lost."
    )


def test_every_case_name_is_unique() -> None:
    names = Counter(case["name"] for case in CASES)
    assert [name for name, count in names.items() if count > 1] == []


def test_every_case_has_a_complete_expectation() -> None:
    """A refusal states nothing else; every other case states the map and the findings."""
    for case in CASES:
        expect = case["expect"]
        assert case["why"], case["name"]
        if expect.get("error", False):
            assert set(expect) == {"error"}, case["name"]
        else:
            assert {"variant_data", "diagnostics"} <= set(expect), case["name"]
            assert set(expect) <= {
                "variant_data",
                "variant_data_file",
                "diagnostics",
            }, case["name"]


def test_the_corpus_header_records_where_it_is_canonical() -> None:
    """ubCode's copy names this path; the header must keep saying this one is canonical."""
    header = CORPUS_PATH.read_text(encoding="utf-8")
    assert (
        "packages/ub-project/tests/fixtures/ubproject_reading_conformance.toml"
        in header
    )
    assert "THIS copy is CANONICAL" in header


def _inside(case_dir: Path, relative: str) -> Path:
    """The case-directory path for *relative*, refusing one that would land outside it.

    The header's rule for every runner: a case writes only inside its own directory, so a
    typo such as ``../x.json`` is a broken case, not a file written somewhere else.
    """
    path = case_dir.joinpath(*relative.split("/"))
    if not path.resolve().is_relative_to(case_dir.resolve()):
        msg = f"{relative!r} is outside the case directory"
        raise AssertionError(msg)
    return path


def _write_case(case: dict[str, Any], case_dir: Path) -> Path:
    """Write the case's files and its TOML; return the TOML's path."""
    for relative, text in case.get("files", {}).items():
        path = _inside(case_dir, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    toml_path = _inside(case_dir, case.get("toml_path", "ubproject.toml"))
    toml_path.parent.mkdir(parents=True, exist_ok=True)
    toml_path.write_text(
        case["toml"].replace(CASE_DIR, case_dir.as_posix()), encoding="utf-8"
    )
    return toml_path


def _override(case_dir: Path, override: str | None) -> Path | NoDataFile | None:
    """The reader's ``data_file_override`` for a case's key: absent is no override,
    ``""`` the override that names no file, anything else a file in the case directory."""
    if override is None:
        return None
    if override == "":
        return NO_DATA_FILE
    return _inside(case_dir, override)


@pytest.mark.parametrize(
    "escape",
    [{"files": {"../x.json": "{}"}}, {"toml_path": "../ubproject.toml"}],
    ids=["files", "toml_path"],
)
def test_a_case_cannot_write_outside_its_directory(
    escape: dict[str, Any], tmp_path: Path
) -> None:
    case_dir = tmp_path / "case"
    case_dir.mkdir()
    with pytest.raises(AssertionError, match="outside the case directory"):
        _write_case({"toml": "", **escape}, case_dir)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["case"]


def _extends(case: dict[str, Any]) -> bool:
    """Whether the case's file has a top-level ``extend`` (a file that is no TOML has
    none: it is one file, refused alike by both readers)."""
    try:
        return "extend" in loads_toml(case["toml"], case["name"])
    except ProjectConfigError:
        return False


#: The cases with no ``extend``: one file, which both readers must read alike.
SINGLE_FILE_CASES = [case for case in CASES if not _extends(case)]


def _read_chain(toml_path: Path, **options: Any) -> VariantsResult:
    return read_project_variants(load_project(toml_path), **options)


def _read_single(toml_path: Path, **options: Any) -> VariantsResult:
    return read_variants(load_toml(toml_path), toml_path, **options)


def _check(
    case: dict[str, Any], case_dir: Path, read: Callable[..., VariantsResult]
) -> None:
    toml_path = _write_case(case, case_dir)
    expect = case["expect"]
    override = case.get("data_file_override")
    options = {
        "needs_table": case.get("needs_table", "needs"),
        "variants_table": case.get("variants_table", "variants"),
        "data_file_override": _override(case_dir, override),
    }

    if expect.get("error", False):
        with pytest.raises(ProjectConfigError):
            read(toml_path, **options)
        return

    result = read(toml_path, **options)
    assert result.data == expect["variant_data"]
    if "variant_data_file" in expect:
        expected_file = case_dir.joinpath(*expect["variant_data_file"].split("/"))
        assert result.data_file == expected_file
    else:
        assert result.data_file is None
    assert Counter((d.code, d.path) for d in result.diagnostics) == Counter(
        (d["code"], d["path"]) for d in expect["diagnostics"]
    )


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_case(case: dict[str, Any], tmp_path: Path) -> None:
    """Every case, read with its ``extend`` chain followed."""
    _check(case, tmp_path, _read_chain)


@pytest.mark.parametrize(
    "case", SINGLE_FILE_CASES, ids=[case["name"] for case in SINGLE_FILE_CASES]
)
def test_single_file_case_through_read_variants(
    case: dict[str, Any], tmp_path: Path
) -> None:
    """A case without ``extend`` is one file, and ``read_variants`` reads it as the
    chain reader does: the two entry points are one rule."""
    _check(case, tmp_path, _read_single)


def test_the_single_file_cases_are_the_cases_without_extend() -> None:
    assert len(SINGLE_FILE_CASES) == EXPECTED_CASE_COUNT - sum(
        case["name"].startswith("extend-") for case in CASES
    )
