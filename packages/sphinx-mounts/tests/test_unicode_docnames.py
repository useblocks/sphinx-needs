"""Mounted docnames are NFC, as Sphinx makes every host docname (sphinx-needs#1855).

Sphinx derives a host docname through ``path_stabilize``, which NFC-normalises it, so
every ``:doc:`` role and toctree entry in a host project compares against NFC. A mounted
docname built from an NFD ``mount_at`` -- or from an NFD *filename*, which is what macOS
and many tools write for an accented name -- was byte-distinct from that spelling while
rendering identically, so the page existed and nothing could reference it. Both halves
of the docname are normalised now; the file read is still the real one on disk.

The NFD spellings below are ``e`` + U+0301 COMBINING ACUTE ACCENT; the NFC one is U+00E9.
"""

from __future__ import annotations

import os
import unicodedata
from pathlib import Path

import pytest

from sphinx_needs_testkit import warning_count
from tests.conftest import write_ubproject_toml

NFD = "café"
NFC = "café"


def _index(host: Path, body: str) -> None:
    (host / "index.rst").write_text(f"Host\n====\n\n{body}\n", encoding="utf-8")


def _page(path: Path, title: str, marker: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{title}\n{'=' * len(title)}\n\n{marker}\n", encoding="utf-8")


def _build(make_app, host: Path):
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    return app


def test_spellings_are_distinct_strings() -> None:
    """Guards the fixtures below: were the two spellings equal, every test here would
    pass against unfixed code."""
    assert NFD != NFC
    assert unicodedata.normalize("NFC", NFD) == NFC


def test_nfd_mount_at_is_referenceable_by_its_nfc_spelling(
    make_app, make_host_project, tmp_path
):
    """An NFD ``mount_at`` in the TOML yields NFC docnames, which an NFC toctree entry
    and an NFC ``:doc:`` role both resolve -- and ``attach_to`` written in NFD finds the
    host page Sphinx named in NFC."""
    bundle = tmp_path / "bundle"
    _page(bundle / "index.rst", "Bundle", "NFD_PREFIX_MARKER")
    host = make_host_project()
    (host / "guide.rst").write_text("Guide\n=====\n\n.. toctree::\n", encoding="utf-8")
    _index(host, f".. toctree::\n\n   guide\n\nSee :doc:`{NFC}/index`.")
    write_ubproject_toml(host, [{"dir": str(bundle), "mount_at": NFD}])
    # attach_to is written by hand: the helper does not pass a non-ASCII host page.
    toml = host / "ubproject.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8").rstrip("\n") + '\nattach_to = "guide"\n',
        encoding="utf-8",
    )

    app = _build(make_app, host)

    assert warning_count(app) == 0, app._warning.getvalue()
    assert f"{NFC}/index" in app.env.found_docs
    assert f"{NFD}/index" not in app.env.found_docs
    assert "NFD_PREFIX_MARKER" in (Path(app.outdir) / NFC / "index.html").read_text(
        encoding="utf-8"
    )


def test_nfd_attach_to_and_entry_doc_match_nfc_docnames(
    make_app, make_host_project, tmp_path
):
    """``attach_to`` and ``entry_doc`` written in NFD name the NFC docnames Sphinx
    and the mount derived, so the entry is wired rather than silently dropped."""
    bundle = tmp_path / "bundle"
    _page(bundle / f"{NFC}.rst", "Entry", "NFD_ENTRY_MARKER")
    host = make_host_project()
    (host / f"{NFC}.rst").write_text(
        "Host page\n=========\n\n.. toctree::\n", encoding="utf-8"
    )
    _index(host, f".. toctree::\n\n   {NFC}")
    write_ubproject_toml(
        host,
        [{"dir": str(bundle), "mount_at": "m", "attach_to": NFD, "entry_doc": NFD}],
    )

    app = _build(make_app, host)

    assert warning_count(app) == 0, app._warning.getvalue()
    toctree_children = app.env.toctree_includes.get(NFC, [])
    assert f"m/{NFC}" in toctree_children, toctree_children


@pytest.mark.parametrize("mode", ["dir", "files"])
def test_nfd_filename_gives_an_nfc_docname_and_reads_the_real_file(
    make_app, make_host_project, tmp_path, mode: str
):
    """A bundle file NAMED in NFD mounts under the NFC docname, in both modes, while the
    path Sphinx reads is still the file as it is on disk.

    This is wider than the issue as filed: an all-ASCII ``mount_at`` was enough to
    produce an unreferenceable page, because the tail came from the raw filename.
    """
    bundle = tmp_path / "bundle"
    source = bundle / f"{NFD}.rst"
    _page(source, "Accented", "NFD_FILENAME_MARKER")
    if unicodedata.normalize("NFC", os.listdir(bundle)[0]) == os.listdir(bundle)[0]:
        pytest.skip("this filesystem does not preserve an NFD filename")
    host = make_host_project()
    _index(host, f".. toctree::\n\n   m/{NFC}\n\nSee :doc:`m/{NFC}`.")
    mount = {"dir": str(bundle)} if mode == "dir" else {"files": [str(source)]}
    write_ubproject_toml(host, [{**mount, "mount_at": "m"}])

    app = _build(make_app, host)

    assert warning_count(app) == 0, app._warning.getvalue()
    assert f"m/{NFC}" in app.env.found_docs
    assert f"m/{NFD}" not in app.env.found_docs
    assert Path(app.project.doc2path(f"m/{NFC}", absolute=True)) == source
    assert "NFD_FILENAME_MARKER" in (Path(app.outdir) / "m" / f"{NFC}.html").read_text(
        encoding="utf-8"
    )


def test_nfc_and_nfd_mount_at_are_one_prefix_for_collisions(
    make_app, make_host_project, tmp_path
):
    """Two mounts whose ``mount_at`` differ only in normalisation claim the same
    docnames, so the first wins and the second is skipped with a conflict -- where a
    human reads one prefix declared twice, so does the collision check."""
    first = tmp_path / "first"
    second = tmp_path / "second"
    _page(first / "index.rst", "First", "FIRST_MARKER")
    _page(second / "index.rst", "Second", "SECOND_MARKER")
    host = make_host_project()
    _index(host, f".. toctree::\n\n   {NFC}/index")
    write_ubproject_toml(
        host,
        [
            {"dir": str(first), "mount_at": NFC},
            {"dir": str(second), "mount_at": NFD},
        ],
    )

    app = _build(make_app, host)

    assert warning_count(app) == 1, app._warning.getvalue()
    assert warning_count(app, "mounts.docname_conflict") == 1
    html = (Path(app.outdir) / NFC / "index.html").read_text(encoding="utf-8")
    assert "FIRST_MARKER" in html
    assert "SECOND_MARKER" not in html


def test_nfc_and_nfd_filenames_in_one_mount_collide(
    make_app, make_host_project, tmp_path
):
    """Two files of ONE mount whose names differ only in normalisation map to one
    docname, which is an intra-mount collision (contract §7 rule 3), not a pair of
    pages one of which nothing can reference."""
    bundle = tmp_path / "bundle"
    _page(bundle / f"{NFC}.rst", "Composed", "NFC_MARKER")
    _page(bundle / f"{NFD}.rst", "Decomposed", "NFD_MARKER")
    if len(os.listdir(bundle)) != 2:
        pytest.skip("this filesystem folds the two spellings into one file")
    host = make_host_project()
    _index(host, "No mounted page is referenced.")
    write_ubproject_toml(host, [{"dir": str(bundle), "mount_at": "m"}])

    app = _build(make_app, host)

    assert warning_count(app) == 1, app._warning.getvalue()
    assert warning_count(app, "mounts.docname_conflict") == 1
    assert f"m/{NFC}" not in app.env.found_docs
