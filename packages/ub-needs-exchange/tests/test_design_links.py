"""The relative links between the files of ``design/`` lead to files.

A contract that is replaced leaves a stub at its old path, because released documentation
links there, and the stub is nothing but its link to the successor. This holds every
``](<name>.md)`` link of a design file against the directory, the stub's among them.
"""

from __future__ import annotations

import re
from pathlib import Path

DESIGN = Path(__file__).resolve().parents[1] / "design"
#: A relative link to a Markdown file, with or without a fragment (no scheme, no space).
LINK = re.compile(r"\]\(([^)#:\s]+\.md)(?:#[^)]*)?\)")


def test_every_relative_link_of_a_design_file_resolves():
    links = [
        (path.name, target)
        for path in sorted(DESIGN.glob("*.md"))
        for target in LINK.findall(path.read_text(encoding="utf-8"))
    ]
    # the stub of the replaced draft is read, and its link is one of them
    assert ("v2a1-draft.md", "v2a2-draft.md") in links
    assert [
        f"{name} -> {target}"
        for name, target in links
        if not (DESIGN / target).is_file()
    ] == []


#: The repository's root, which every path an "Enforced by" names is relative to.
ROOT = DESIGN.parents[2]
#: The corpus whose case names a ``2a3`` "Enforced by" cites bare.
CORPUS_2A3 = (
    ROOT
    / "packages/ub-needs-exchange/tests/fixtures/needs_json_2a3_draft_conformance.toml"
)


#: The corpus's layer names, which an "Enforced by" may cite beside its cases.
LAYERS = frozenset({"document", "git-config", "entry", "copy"})


def _enforced_by(text: str) -> list[str]:
    """The backticked names of every ``Enforced by:`` paragraph (to its blank line)."""
    names: list[str] = []
    for paragraph in re.findall(
        r"Enforced by:(.*?)(?:\n\s*\n|\n\d+\. |\Z)", text, re.S
    ):
        names += re.findall(r"`([^`]+)`", paragraph)
    return names


def test_every_enforced_by_of_the_2a3_draft_names_a_test_or_a_case():
    """``v2a3-draft.md``'s "Enforced by" names exist: a ``<path>::<test>`` names a
    function of that file (a path a bare file name is read beside the last one named,
    and a bare ``test_...`` is a function of that last file); a kebab-case name is a
    case of the draft's corpus. Read as text, so it needs no Sphinx."""
    import tomllib

    cases = {
        case["name"]
        for case in tomllib.loads(CORPUS_2A3.read_text(encoding="utf-8"))["case"]
    }
    names = _enforced_by((DESIGN / "v2a3-draft.md").read_text(encoding="utf-8"))
    assert names, "no Enforced by"
    missing: list[str] = []
    last: Path | None = None
    for name in names:
        if "::" in name or name.startswith("test_"):
            path, _, function = name.rpartition("::")
            if path:
                last = ROOT / path if "/" in path else (last or ROOT).parent / path
            if last is None or not re.search(
                rf"^def {re.escape(function)}\(",
                last.read_text(encoding="utf-8"),
                re.M,
            ):
                missing.append(name)
        elif (
            re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", name)
            and name not in LAYERS
            and name not in cases
        ):
            missing.append(name)
    assert missing == []
