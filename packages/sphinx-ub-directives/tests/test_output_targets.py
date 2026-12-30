"""Which files a template's output may publish (contract §7.10): the rule itself.

The half that reads TEXT is held to ``fixtures/output_targets.toml``, a table of paths that
names no language, whose canonical copy is here and which ubCode vendors. The half that asks
the file system is held to real links below: a symlink on POSIX, a directory junction (or a
symlink, where the account may make one) on Windows, whose answers differ and are both stated.
"""

from __future__ import annotations

import os
import subprocess
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import Any

import pytest

from sphinx_ub_directives import _files

from .corpus import FIXTURES, load

TABLE = "output_targets.toml"

#: The number of ``[[case]]`` rows of the table (ubCode's copy has to follow a change).
EXPECTED_CASE_COUNT = 73

#: The second table: when a path stands whole in the text an author wrote.
AUTHORED = "authored_targets.toml"
EXPECTED_AUTHORED_COUNT = 63

KEYS = frozenset(
    {"name", "why", "target", "kind", "source", "folder", "roots", "leaves"}
)

CASES = load(TABLE)
AUTHORED_CASES = load(AUTHORED)


def _rows() -> list[Any]:
    return [
        pytest.param(case, kind, id=f"{case['name']}-{kind}")
        for case in CASES
        for kind in ([case["kind"]] if "kind" in case else ["image", "download"])
    ]


def _bases(case: dict[str, Any]) -> tuple[str, str, list[str]]:
    source = case.get("source", "/w/docs")
    return source, case.get("folder", "/w/docs/guide"), case.get("roots", [source])


def test_the_tables_still_have_every_case() -> None:
    assert len(CASES) == EXPECTED_CASE_COUNT
    assert len(AUTHORED_CASES) == EXPECTED_AUTHORED_COUNT
    for cases in (CASES, AUTHORED_CASES):
        names = Counter(case["name"] for case in cases)
        assert [name for name, count in names.items() if count > 1] == []


def test_every_case_is_complete() -> None:
    for case in CASES:
        assert set(case) <= KEYS, case
        assert {"name", "why", "target", "leaves"} <= set(case), case
        assert case.get("kind", "image") in {"image", "download"}, case
        assert isinstance(case["leaves"], bool), case
    for case in AUTHORED_CASES:
        assert set(case) - {"target"} == {"name", "why", "text", "whole"}, case
        assert isinstance(case["whole"], bool), case


@pytest.mark.parametrize("table", [TABLE, AUTHORED])
def test_the_table_records_where_it_is_canonical(table: str) -> None:
    header = (FIXTURES / table).read_text(encoding="utf-8")
    assert f"packages/sphinx-ub-directives/tests/fixtures/{table}" in header
    assert "THIS copy is CANONICAL" in header


@pytest.mark.parametrize(("case", "kind"), _rows())
def test_case(case: dict[str, Any], kind: str) -> None:
    source, folder, roots = _bases(case)
    found = _files.names_file(case["target"], image=kind == "image") and (
        _files.leaves_as_text(case["target"], folder, source, roots)
    )
    assert found is case["leaves"], case["why"]


@pytest.mark.parametrize(("case", "kind"), _rows())
def test_case_through_the_whole_rule(
    case: dict[str, Any], kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing of the table exists, so asking the file system too changes no answer."""
    monkeypatch.setattr(_files, "WINDOWS", False)
    source, folder, roots = _bases(case)
    found = _files.leaves(case["target"], folder, source, roots, image=kind == "image")
    assert found is case["leaves"], case["why"]


# --- the file the system reaches ------------------------------------------------------


def _link(link: Path, target: Path) -> None:
    """A link to the folder ``target``: a symlink, or on Windows, where an account may not
    be allowed to make one, a junction."""
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            capture_output=True,
        )


def _write(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    return path


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """``docs`` with its links, beside ``elsewhere`` and a ``cache`` files are staged from."""
    root = Path(os.path.realpath(tmp_path))
    docs = root / "docs"
    _write(root / "elsewhere" / "secret.txt")
    _write(root / "elsewhere" / "deep" / "x.txt")
    _write(root / "cache" / "staged" / "a.png")
    _write(docs / "img" / "own.png")
    _write(docs / "guide" / "beside.png")
    (docs / "pics").mkdir()
    _link(docs / "pics" / "link", root / "elsewhere" / "deep")
    _link(docs / "staged", root / "cache" / "staged")
    _link(docs / "shortcut", docs / "img")
    return root


def _leaves(tree: Path, target: str, folder: str = "") -> bool:
    docs = tree / "docs"
    return _files.leaves(target, docs / folder, docs, [docs], image=True)


@pytest.mark.parametrize(
    "target",
    [
        "pics/link/x.txt",
        "pics/link/missing.txt",
        "staged/a.png",
        "/staged/a.png",
        "../staged/a.png",
        "../guide/beside.png",
        "../shortcut/own.png",
        "../img/missing.png",
    ],
)
def test_a_file_the_project_linked_stays_inside(tree: Path, target: str) -> None:
    """The project placed the link; a path that goes through it, or up and then through it,
    reaches the file its folded text names (a staged tree is nothing but such links)."""
    folder = "guide" if target.startswith("..") else ""
    assert _leaves(tree, target, folder) is False


def test_up_from_a_page_in_a_linked_folder_stays_inside(tree: Path) -> None:
    """The page's own folder is staged: ``..`` from it is, on POSIX, beside the link's
    target, where the staged file really is -- the file the folded text names too."""
    (tree / "cache" / "pages").mkdir()
    _link(tree / "docs" / "pages", tree / "cache" / "pages")
    assert _leaves(tree, "../staged/a.png", "pages") is False


def test_up_from_a_link_out_of_the_root(tree: Path) -> None:
    """``pics/link/../secret.txt`` folds to ``pics/secret.txt``, inside. POSIX takes ``..``
    from the link's target, so the file is ``elsewhere/secret.txt``, and it is refused.
    WINDOWS folds a ``..`` before it looks at the disk, so the file there IS
    ``pics\\secret.txt`` and nothing leaves: this row is where CI says so."""
    target = "pics/link/../secret.txt"
    reached = os.path.realpath(tree / "docs" / "pics" / "link" / ".." / "secret.txt")
    outside = not Path(reached).is_relative_to(tree / "docs")
    assert outside is (os.name != "nt"), reached
    assert _leaves(tree, target) is outside
    assert _leaves(tree, target.replace("/", "\\")) is outside


def test_up_from_a_link_to_another_file_inside(tree: Path) -> None:
    """Up from a link that stays in the root reaches another file than the folded text
    names, but one inside."""
    _write(tree / "docs" / "logo.png")
    _link(tree / "docs" / "guide" / "in", tree / "docs" / "img")
    assert _leaves(tree, "guide/in/../logo.png") is False


@pytest.mark.parametrize(
    ("target", "outside"),
    [
        # one name to POSIX (nothing of it exists), two folders to Windows: `x\\y/../..` is
        # `docs/..` to the one and `docs` to the other
        ("x\\y/../../elsewhere/secret.txt", os.name != "nt"),
        ("guide\\..\\x/../../elsewhere/secret.txt", True),
        ("x\\y/../guide/beside.png", False),
        ("guide\\..\\img\\own.png", False),
        ("pics\\link\\..\\secret.txt", os.name != "nt"),
        ("pics/link\\../secret.txt", os.name != "nt"),
    ],
)
def test_a_backslash_with_a_dot_dot_stays_inside_by_both_readings(
    tree: Path, target: str, outside: bool
) -> None:
    """The text half takes a ``\\`` for a separator; on POSIX the file system does not, so the
    file it reaches by the target AS WRITTEN has to be inside too."""
    reached = os.path.realpath(f"{tree / 'docs'}/{target}")
    if not Path(reached).is_relative_to(tree / "docs"):
        assert outside
    assert _leaves(tree, target) is outside


@pytest.mark.parametrize("linked", ["folder", "source", "root", "all"])
def test_two_spellings_of_one_place_are_one_place(tree: Path, linked: str) -> None:
    """A workspace reached through a link (``/tmp`` on macOS): one base is spelled through
    the link and another is not. A target inside by the bases as written OR by the bases
    resolved is inside; one outside by both is outside."""
    _link(tree.parent / f"{tree.name}-link", tree)
    through = tree.parent / f"{tree.name}-link" / "docs"
    docs = tree / "docs"

    def leaves(target: str) -> bool:
        return _files.leaves(
            target,
            (through if linked in ("folder", "all") else docs) / "guide",
            through if linked in ("source", "all") else docs,
            [through if linked in ("root", "all") else docs],
            image=True,
        )

    assert not leaves("beside.png")
    assert not leaves("../img/own.png")
    assert not leaves("/img/own.png")
    assert not leaves("../staged/a.png")
    assert leaves("../../elsewhere/secret.txt")
    assert leaves("/../elsewhere/secret.txt")
    assert leaves("../pics/link/../secret.txt") is (os.name != "nt")


@pytest.mark.skipif(os.name == "nt", reason="Windows folds the `..` first")
def test_really_inside_asks_where_the_root_really_is(tree: Path) -> None:
    """The root is itself a link, and the page stands in a folder linked out of it: up from
    a link that leads back in reaches a file really inside, by the root's real place."""
    _link(tree / "docs" / "pages", tree / "cache" / "pages")
    (tree / "cache" / "pages").mkdir()
    _link(tree / "cache" / "pages" / "back", tree / "docs" / "img")
    root = tree / "root"
    _link(root, tree / "docs")
    target = "back/../logo.png"
    assert not _files.leaves(target, root / "pages", root, [root], image=True)


@pytest.mark.parametrize("target", ["img/c:x.png", "/img/c:x.png", "img/../c:/x.png"])
def test_a_drive_letter_further_on_is_a_path_on_windows(
    tree: Path, target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows no file's name holds a colon, and ``pathlib``, through which Sphinx joins
    a target to its base, reads a drive in the middle of one; elsewhere it is a name."""
    monkeypatch.setattr(_files, "WINDOWS", False)
    assert _leaves(tree, target) is False
    monkeypatch.setattr(_files, "WINDOWS", True)
    assert _leaves(tree, target) is True
    # the reason, on every platform (3.11 does it for a relative target too)
    joined = PureWindowsPath("D:/docs").joinpath(*PureWindowsPath("/img/c:x").parts[1:])
    assert not joined.is_relative_to("D:/docs")


@pytest.mark.parametrize("target", ["a\0b.png", "../guide/a\0b.png"])
def test_a_name_no_system_can_look_up_leaves(tree: Path, target: str) -> None:
    """A NUL: Python's ``realpath`` raises on it, or gives it back as it is on Windows."""
    assert _leaves(tree, target, "guide") is True


# --- the text an author wrote ---------------------------------------------------------


@pytest.mark.parametrize(
    "case", [pytest.param(case, id=case["name"]) for case in AUTHORED_CASES]
)
def test_a_target_that_stands_whole_in_a_text(case: dict[str, Any]) -> None:
    found = _files.stands_whole(case.get("target", "../a.png"), case["text"])
    assert found is case["whole"], case["why"]
