"""Which files the output of a need's template may name: the rule itself.

``sphinx_needs._template_output_files`` holds a COPY of the rule sphinx-ub-directives has for
the output of its template directives (``design/directives-contract.md`` §7.10 there; neither
package imports the other). The two copies are compared as syntax trees, and held to the same
two tables, whose canonical copies are sphinx-ub-directives' fixtures and which are read from
there. The tables hold the half that reads text; the half that asks the file system is held
to real links below.

What a build reports and publishes is ``test_template_output_files.py``'s.
"""

from __future__ import annotations

import ast
import os
import subprocess
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sphinx_needs import _template_output_files as rule

TABLES = Path(__file__).parents[2] / "sphinx-ub-directives" / "tests" / "fixtures"


def _load(name: str) -> list[dict[str, Any]]:
    with (TABLES / name).open("rb") as handle:
        return tomllib.load(handle)["case"]


TARGETS = _load("output_targets.toml")
AUTHORED = _load("authored_targets.toml")


def test_the_tables_are_read() -> None:
    """Their owner's suite holds their size; here, that neither is empty."""
    assert {case["leaves"] for case in TARGETS} == {True, False}
    assert {case["whole"] for case in AUTHORED} == {True, False}


@pytest.mark.parametrize(
    ("case", "kind"),
    [
        pytest.param(case, kind, id=f"{case['name']}-{kind}")
        for case in TARGETS
        for kind in ([case["kind"]] if "kind" in case else ["image", "download"])
    ],
)
def test_target(
    case: dict[str, Any], kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """By the half that reads text, and by the whole rule: nothing of the table exists, so
    asking the file system too changes no answer."""
    monkeypatch.setattr(rule, "WINDOWS", False)
    source = case.get("source", "/w/docs")
    folder = case.get("folder", "/w/docs/guide")
    roots = case.get("roots", [source])
    target, image = case["target"], kind == "image"
    text = rule.names_file(target, image=image) and (
        rule.leaves_as_text(target, folder, source, roots)
    )
    assert text is case["leaves"], case["why"]
    whole = rule.leaves(target, folder, source, roots, image=image)
    assert whole is case["leaves"], case["why"]


@pytest.mark.parametrize("case", [pytest.param(c, id=c["name"]) for c in AUTHORED])
def test_a_target_that_stands_whole_in_a_text(case: dict[str, Any]) -> None:
    found = rule.stands_whole(case.get("target", "../a.png"), case["text"])
    assert found is case["whole"], case["why"]


@pytest.mark.parametrize(
    ("text", "folder", "target", "found"),
    [
        pytest.param("![a](a.png)", None, "../a.png", False, id="no-relative-images"),
        pytest.param("![a](a.png)", "..", "../a.png", True, id="rewritten"),
        pytest.param("![a](./x/../a.png)", "..", "../a.png", True, id="folded"),
        pytest.param("a.png(old)", "..", "../a.png", False, id="its-end"),
        pytest.param("x)a.png", "..", "../a.png", False, id="its-start"),
        pytest.param("b.png#a b=c.png", "..", "../b=c.png", True, id="the-second"),
    ],
)
def test_a_path_of_a_text_included_with_relative_images(
    text: str, folder: str | None, target: str, found: bool
) -> None:
    """The author's paths as MyST rewrites those of images for the page: none where the text
    is not included so, and each of them whole, as :func:`stands_whole` wants a target."""
    env = {} if folder is None else {"relative-images": folder}
    images = rule.included_images(text, SimpleNamespace(md_env=env))
    # the target as the node holds it: MyST joins with the system's separator
    held = target.replace("/", os.sep)
    assert rule.stands_whole(held, images) is found


OTHER = Path(__file__).parents[2] / (
    "sphinx-ub-directives/src/sphinx_ub_directives/_files.py"
)
#: What the two copies share, by name.
SHARED = (
    "WINDOWS",
    "_DRIVE",
    "_DRIVE_FURTHER_ON",
    "names_file",
    "leaves_as_text",
    "leaves",
    "_joined",
    "_within",
    "stands_whole",
    "included_images",
    "PLOT_EXTENSION",
    "_plot_folder",
)


def _definitions(path: Path) -> dict[str, str]:
    """The functions and the constants of a module, as syntax trees without docstrings."""
    found: dict[str, str] = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef):
            if ast.get_docstring(node) is not None:
                del node.body[0]
            found[node.name] = ast.dump(node)
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            found[node.targets[0].id] = ast.dump(node)
    return found


@pytest.mark.parametrize("name", SHARED)
def test_the_two_copies_are_one(name: str) -> None:
    """The tables hold the half of the rule that reads text; this holds all of it."""
    here, there = _definitions(Path(rule.__file__)), _definitions(OTHER)
    assert name in here, f"{name} is gone from {rule.__file__}: change SHARED with it"
    assert name in there, f"{name} is gone from {OTHER}: change SHARED with it"
    assert here[name] == there[name], (
        f"{name} is not the same in {rule.__file__} and in {OTHER}: a change of one is a "
        "change of both"
    )


def test_what_the_shared_functions_use_is_shared() -> None:
    """A helper that both copies call and :data:`SHARED` leaves out could differ unseen."""
    own = _definitions(Path(rule.__file__))
    used = {
        name.id
        for node in ast.parse(Path(rule.__file__).read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name in SHARED
        for name in ast.walk(node)
        if isinstance(name, ast.Name)
    }
    assert used & own.keys() <= set(SHARED)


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


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """``docs`` with its links, beside ``elsewhere`` and a ``cache`` files are staged from."""
    root = Path(os.path.realpath(tmp_path))
    for name in (
        "elsewhere/secret.txt",
        "elsewhere/deep/x.txt",
        "cache/staged/a.png",
        "docs/img/own.png",
        "docs/guide/beside.png",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    _link(root / "docs" / "pics" / "link", root / "elsewhere" / "deep")
    _link(root / "docs" / "staged", root / "cache" / "staged")
    return root


def _leaves(tree: Path, target: str, folder: str = "") -> bool:
    docs = tree / "docs"
    return rule.leaves(target, docs / folder, docs, [docs], image=True)


@pytest.mark.parametrize(
    ("folder", "target"),
    [
        ("", "pics/link/x.txt"),
        ("", "/staged/a.png"),
        ("guide", "../staged/a.png"),
        ("guide", "../img/missing.png"),
    ],
)
def test_a_file_the_project_linked_stays_inside(
    tree: Path, folder: str, target: str
) -> None:
    """The project placed the link (a staged tree is nothing but such links)."""
    assert _leaves(tree, target, folder) is False


def test_up_from_a_link_out_of_the_root(tree: Path) -> None:
    """``pics/link/../secret.txt`` folds to ``pics/secret.txt``, inside. POSIX takes ``..``
    from the link's target, so the file is ``elsewhere/secret.txt``; WINDOWS folds a ``..``
    before it looks at the disk, and nothing leaves."""
    target = "pics/link/../secret.txt"
    assert _leaves(tree, target) is (os.name != "nt")
    assert _leaves(tree, target.replace("/", "\\")) is (os.name != "nt")


def test_a_backslash_with_a_dot_dot_stays_inside_by_both_readings(tree: Path) -> None:
    """One name to POSIX, two folders to Windows: ``x\\y/../..`` is ``docs/..`` to the one
    and ``docs`` to the other."""
    target = "x\\y/../../elsewhere/secret.txt"
    assert _leaves(tree, target) is (os.name != "nt")
    assert _leaves(tree, "guide\\..\\img\\own.png") is False


@pytest.mark.parametrize("linked", ["folder", "source", "root"])
def test_two_spellings_of_one_place_are_one_place(tree: Path, linked: str) -> None:
    """A workspace reached through a link (``/tmp`` on macOS): one base is spelled through
    the link and the others are not."""
    other = tree.parent / f"{tree.name}-link"
    _link(other, tree)
    docs = {
        base: (other if base == linked else tree) / "docs"
        for base in ("folder", "source", "root")
    }

    def leaves(target: str) -> bool:
        return rule.leaves(
            target, docs["folder"] / "guide", docs["source"], [docs["root"]], image=True
        )

    assert not leaves("beside.png")
    assert not leaves("/img/own.png")
    assert not leaves("../staged/a.png")
    assert leaves("../../elsewhere/secret.txt")
    assert leaves("../pics/link/../secret.txt") is (os.name != "nt")


@pytest.mark.parametrize("target", ["img/c:x.png", "img/../c:/x.png"])
def test_a_drive_letter_further_on_is_a_path_on_windows(
    tree: Path, target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rule, "WINDOWS", False)
    assert _leaves(tree, target) is False
    monkeypatch.setattr(rule, "WINDOWS", True)
    assert _leaves(tree, target) is True


def test_a_name_no_system_can_look_up_leaves(tree: Path) -> None:
    assert _leaves(tree, "../guide/a\0b.png", "guide") is True
