"""Which ``relfn2path`` calls sphinx-mounts answers, without a build or a symlink.

``test_reference_lookup.py`` builds the issue's shapes, which need symlinks, so it is
skipped on Windows; the decision itself -- a mounted document, a relative reference, not
``/``-rooted (``\\`` too, on Windows) -- is checked here on every platform, against a
stand-in environment (sphinx-needs#2716).
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from sphinx_mounts.mounter import SPHINX_RESOLVES_REFERENCES
from sphinx_mounts.reference_lookup import lexical_answer

MOUNTED = "api/page"


def _env(root: Path) -> SimpleNamespace:
    srcdir = root / "host"
    document = root / "bundle" / "linked" / "page.rst"
    return SimpleNamespace(
        srcdir=srcdir,
        docname=MOUNTED,
        project=SimpleNamespace(_doc_roots={MOUNTED: None}),
        doc2path=lambda name: document if name == MOUNTED else srcdir / f"{name}.rst",
    )


@pytest.mark.parametrize(
    "reference",
    ["/x.txt", f"{os.sep}x.txt", "/a/../x.txt"],
    ids=["slash", "os-sep", "slash-climb"],
)
def test_a_rooted_reference_is_not_answered(reference: str, tmp_path: Path) -> None:
    """A reference with a leading ``/`` (or the platform's separator) keeps Sphinx's
    answer, the host source directory."""
    assert lexical_answer(_env(tmp_path), reference, MOUNTED) is None


def test_a_host_document_is_not_answered(tmp_path: Path) -> None:
    assert lexical_answer(_env(tmp_path), "../x.txt", "host/page") is None


def test_no_document_is_not_answered(tmp_path: Path) -> None:
    env = _env(tmp_path)
    env.docname = None
    assert lexical_answer(env, "../x.txt", None) is None


@pytest.mark.parametrize(
    "reference",
    ["../x.txt", "sub/../../x.txt", f"..{os.sep}x.txt"],
    ids=["climb", "down-and-up", "os-sep-climb"],
)
def test_a_relative_reference_of_a_mounted_document_is_collapsed(
    reference: str, tmp_path: Path
) -> None:
    """``..`` is collapsed against the recorded directory, by string: one level up
    from ``bundle/linked/`` is ``bundle/``, whatever ``linked`` is. The rel half is
    srcdir-relative from Sphinx 8.2 and absolute below, as each derives its own."""
    root = tmp_path.resolve()
    rel, absolute = lexical_answer(_env(root), reference, None) or ("", "")
    expected = root / "bundle" / "x.txt"
    assert Path(absolute) == expected
    if SPHINX_RESOLVES_REFERENCES:
        assert rel == "../bundle/x.txt"
    else:
        assert Path(rel) == expected
