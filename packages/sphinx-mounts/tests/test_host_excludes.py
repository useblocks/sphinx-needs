"""The host's own ``exclude_patterns`` reach a directory mount (sphinx-needs#1975).

Sphinx drops a host file whose path matches ``exclude_patterns``, silently. A host
that excludes ``**/internals/**`` expects that to hold for mounted bundles too. It
did not: every mounted ``internals/`` page was injected, read and reported
``toc.not_included``.

What these tests pin, beyond "it is excluded now":

* the match is on the path RELATIVE TO THE MOUNT ROOT and its directories, as
  ubCode re-anchors the host's excludes at each mount root — so the "make room
  for an in-tree bundle" pattern (``parent/**`` beside a mount of
  ``<srcdir>/parent`` at ``parent``) leaves the mount whole, and a pattern written
  against the logical ``<mount_at>/...`` path does not reach the mount at all;
* a pattern that removes EVERY file a mount would contribute is reported
  (``mounts.host_excluded``), naming the mount and one matching pattern, since a
  whole bundle vanishing silently is the failure #1975's first fix shipped;
* what a toctree reference to a removed page reads: Sphinx's toctree tests the
  LOGICAL path ``<docname><first suffix>``, so only a pattern that matches that
  too gives ``toc.excluded``; the rest read ``toc.not_readable``;
* the patterns a false variant rule's HOST arm appended do not leak into mounts
  (rules reach a mount only through its own, re-anchored arm), removed by count
  so a user pattern equal to one stays;
* a gated mount's attribution passes through the same filter;
* a ``files`` mount is an explicit request and is untouched, and
  ``include_patterns`` is not applied to mounts at all.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from sphinx_needs_testkit import build_warnings, warning_count


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


def _bundle(root: Path) -> Path:
    """A bundle whose own index lists every page it ships."""
    bundle = root / "bundle"
    _write(
        bundle / "index.rst",
        """
        Bundle
        ======

        .. toctree::

           keep
           drop
           internals/arch
           internals/deep/detail
        """,
    )
    _write(bundle / "keep.rst", "Keep\n====\n")
    _write(bundle / "drop.rst", "Drop\n====\n")
    _write(bundle / "internals/arch.rst", "Arch\n====\n")
    _write(bundle / "internals/deep/detail.rst", "Detail\n======\n")
    return bundle


def _host(
    root: Path,
    *,
    exclude: list[str],
    toml: str,
    conf_extra: str = "",
    index_entries: tuple[str, ...] = ("ext/index",),
) -> Path:
    host = root / "host"
    entries = "".join(f"   {entry}\n" for entry in index_entries)
    _write(
        host / "conf.py",
        f"""
        project = "host"
        extensions = ["sphinx_mounts"]
        exclude_patterns = {["_build", *exclude]!r}
        """,
    )
    if conf_extra:
        with (host / "conf.py").open("a", encoding="utf-8") as handle:
            handle.write(textwrap.dedent(conf_extra))
    (host / "index.rst").write_text(
        f"Host\n====\n\n.. toctree::\n\n{entries}", encoding="utf-8"
    )
    # Under a directory, because the host walk does not expand ``**/``: Sphinx's
    # ``Project.discover`` keeps a top-level ``internals/`` that
    # ``**/internals/**`` names (``compile_matchers``, not ``Matcher``).
    _write(host / "part/internals/secret.rst", "Secret\n======\n")
    (host / "ubproject.toml").write_text(textwrap.dedent(toml), encoding="utf-8")
    return host


def _dir_mount(bundle: Path, mount_at: str | None = "ext") -> str:
    at = "" if mount_at is None else f'mount_at = "{mount_at}"\n'
    return f'[[source.mounts]]\ndir = "{bundle.as_posix()}"\n{at}'


def _build(make_app, host: Path):
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    return app


def _excluded_references(app) -> int:
    """``toc.excluded`` records, by message: Sphinx 7.4 attaches no type to it."""
    return sum(
        "toctree contains reference to excluded document" in w
        for w in build_warnings(app)
    )


def _mounted(app, prefix: str = "ext/") -> set[str]:
    return {d for d in app.env.found_docs if d.startswith(prefix)}


def _not_readable_references(app) -> int:
    """``toc.not_readable`` records, by message, for the same reason."""
    return sum(
        "toctree contains reference to nonexisting document" in w
        for w in build_warnings(app)
    )


def test_host_exclude_patterns_drop_mounted_pages(make_app, tmp_path):
    """The reporter's shape: a ``**/`` pattern and a mount-relative file path.

    ``**/internals/**`` matches the logical path too, so the bundle's toctree
    reference to the two internals pages reads ``toc.excluded``. ``drop.rst``
    names the file at the mount root; the toctree tests ``ext/drop.rst``, which
    it does not match, so that reference reads ``toc.not_readable`` — what a
    reference to a page that is not built reads.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**", "drop.rst"],
        toml=_dir_mount(bundle),
    )
    app = _build(make_app, host)

    assert _mounted(app) == {"ext/index", "ext/keep"}
    assert "part/internals/secret" not in app.env.found_docs
    assert not (Path(app.outdir) / "ext/internals").exists()
    assert _excluded_references(app) == 2, build_warnings(app)
    assert _not_readable_references(app) == 1, build_warnings(app)
    assert warning_count(app) == 3, build_warnings(app)


def test_a_logical_pattern_does_not_reach_the_mount(make_app, tmp_path):
    """``ext/drop.rst`` is a host path; the mount's file is ``drop.rst`` there.

    The host walk never sees ``ext/`` (the mount is read from outside
    ``srcdir``), so the pattern matches nothing, as in ubCode, where the host's
    patterns are re-anchored at the mount root.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["part", "ext/drop.rst", "ext/internals"],
        toml=_dir_mount(bundle),
    )
    app = _build(make_app, host)
    assert _mounted(app) == {
        "ext/index",
        "ext/keep",
        "ext/drop",
        "ext/internals/arch",
        "ext/internals/deep/detail",
    }
    assert warning_count(app) == 0, build_warnings(app)


def test_a_pattern_making_room_for_an_in_tree_bundle_keeps_the_mount(
    make_app, tmp_path
):
    """The S-CORE shape: the bundle sits at ``<srcdir>/<mount_at>``.

    The host excludes ``parent/**`` so its own walk does not claim the bundle's
    files, and the mount publishes them under ``parent/``. Matching the host's
    patterns against the logical path removed every file of the mount, silently;
    against the mount-relative path ``parent/**`` matches nothing in it.
    """
    host = tmp_path / "host"
    _write(
        host / "conf.py",
        """
        project = "host"
        extensions = ["sphinx_mounts"]
        exclude_patterns = ["_build", "parent/**"]
        sources_from_toml = None
        mounts = [{"dir": "parent", "mount_at": "parent", "attach_to": "index"}]
        """,
    )
    _write(host / "index.rst", "Host\n====\n")
    _write(host / "parent/index.rst", "Parent\n======\n\n.. toctree::\n\n   sub/page\n")
    _write(host / "parent/sub/page.rst", "Page\n====\n")
    app = _build(make_app, host)
    assert set(app.env.found_docs) == {"index", "parent/index", "parent/sub/page"}
    assert warning_count(app) == 0, build_warnings(app)


@pytest.mark.parametrize("mount_at", ["ext", None], ids=["prefixed", "root"])
def test_a_bare_pattern_names_a_directory_under_every_root(
    make_app, tmp_path, mount_at
):
    """``internals`` names ``internals/`` at the host root AND at each mount root.

    The host's patterns are re-anchored at each mount root, so a pattern
    without ``**/`` means the same in every tree: ``<srcdir>/internals`` and the
    bundle's top-level ``internals/``, with everything below them.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["internals"],
        toml=_dir_mount(bundle, mount_at),
        index_entries=("ext/index",) if mount_at else (),
    )
    (host / "part").rename(host / "top")
    (host / "top/internals").rename(host / "internals")
    if mount_at is None:
        (host / "index.rst").unlink()
    app = _build(make_app, host)
    found = set(app.env.found_docs)
    assert "internals/secret" not in found
    prefix = f"{mount_at}/" if mount_at else ""
    assert {d for d in found if not d.startswith("top/")} == {
        f"{prefix}index",
        f"{prefix}keep",
        f"{prefix}drop",
    } | ({"index"} if mount_at else set())


def test_a_directory_pattern_drops_the_subtree(make_app, tmp_path):
    """A pattern naming a mount-relative DIRECTORY prunes everything below it.

    The host walk prunes a matching directory, so ``internals/deep`` must drop
    ``internals/deep/detail.rst`` too, not only a file of that name. The
    toctree's reference to it reads ``toc.not_readable``: Sphinx's toctree tests
    only ``<docname><first suffix>``, never a directory above it.
    """
    bundle = _bundle(tmp_path)
    host = _host(tmp_path, exclude=["internals/deep"], toml=_dir_mount(bundle))
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/index", "ext/keep", "ext/drop", "ext/internals/arch"}
    assert _excluded_references(app) == 0, build_warnings(app)
    assert _not_readable_references(app) == 1, build_warnings(app)


def test_another_suffix_reads_not_readable(make_app, tmp_path):
    """A logical file pattern with a suffix other than the first reads not_readable.

    The toctree tests ``<docname><first source_suffix>`` only, so with ``.rst``
    first a ``**/drop.md`` pattern removes the ``.md`` page and its reference
    reads ``toc.not_readable``; ``**/keep.rst`` (the first suffix) reads
    ``toc.excluded``.
    """
    bundle = _bundle(tmp_path)
    (bundle / "drop.rst").rename(bundle / "drop.md")
    (bundle / "drop.md").write_text("# Drop\n", encoding="utf-8")
    host = _host(
        tmp_path,
        exclude=["**/drop.md", "**/keep.rst", "**/internals/**"],
        toml=_dir_mount(bundle),
        conf_extra=(
            'extensions.append("myst_parser")\n'
            'source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n'
        ),
    )
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/index"}
    assert _excluded_references(app) == 3, build_warnings(app)
    assert _not_readable_references(app) == 1, build_warnings(app)


@pytest.mark.parametrize("gated", [False, True], ids=["live", "gated"])
def test_a_mount_emptied_by_host_patterns_is_reported(make_app, tmp_path, gated):
    """Every file the mount would contribute removed: a ``mounts.host_excluded``.

    A host pattern is not the place to switch a mount off, and a whole bundle
    vanishing without a word is what the logical match did to the S-CORE shape.
    The warning names the mount and one pattern that matched. A gated mount is
    not reported, as for every whole-mount problem of a bundle nobody builds.
    """
    bundle = _bundle(tmp_path)
    gate = (
        'if = "var.edition == \'pro\'"\n\n[needs.variant_data]\nedition = "basic"\n'
        if gated
        else ""
    )
    # The host walk keeps its top-level index.rst (no `**/` expansion there);
    # the mount's files are matched with Sphinx's `Matcher`, which expands it.
    host = _host(
        tmp_path, exclude=["**/*.rst"], toml=_dir_mount(bundle) + gate, index_entries=()
    )
    (host / "index.rst").write_text("Host\n====\n", encoding="utf-8")
    app = _build(make_app, host)
    assert _mounted(app) == set()
    reported = warning_count(app, "mounts.host_excluded")
    assert reported == (0 if gated else 1), build_warnings(app)
    if not gated:
        (message,) = [w for w in build_warnings(app) if "host_excluded" in w]
        assert "mounts[0] (dir=../bundle)" in message, message
        assert "'**/*.rst'" in message, message
        assert "exclude_patterns" in message, message
        assert str(tmp_path) not in message, message


def test_a_partly_excluded_mount_is_not_reported(make_app, tmp_path):
    """Only an EMPTIED mount is reported; removing some pages is the feature."""
    bundle = _bundle(tmp_path)
    host = _host(tmp_path, exclude=["**/internals/**"], toml=_dir_mount(bundle))
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/index", "ext/keep", "ext/drop"}
    assert warning_count(app, "mounts.host_excluded") == 0, build_warnings(app)


def test_templates_and_asset_paths_do_not_reach_mounts(make_app, tmp_path):
    """Only the user's ``exclude_patterns`` are re-anchored at a mount root.

    ``templates_path``, ``html_static_path`` and ``html_extra_path`` are host
    DIRECTORIES that Sphinx keeps out of its own walk, not exclusions an author
    wrote; a bundle's own ``templates/`` or ``_static/`` pages are content. An
    integration that appends ``templates`` to ``templates_path`` used to lose a
    bundle's ``templates/`` pages silently, and a bundle made only of them was
    reported as emptied by ``exclude_patterns`` it never named.
    """
    proc = tmp_path / "b1"
    _write(proc / "index.rst", "Proc\n====\n")
    _write(proc / "templates/req_template.rst", "Req\n===\n")
    _write(proc / "_static/notes.rst", "Notes\n=====\n")
    _write(proc / "_extra/more.rst", "More\n====\n")
    tmpl = tmp_path / "b2"
    _write(tmpl / "templates/only.rst", "Only\n====\n")
    host = tmp_path / "host"
    _write(
        host / "conf.py",
        """
        project = "host"
        extensions = ["sphinx_mounts"]
        exclude_patterns = ["_build"]
        templates_path = ["_templates", "templates"]
        html_static_path = ["_static"]
        html_extra_path = ["_extra"]
        sources_from_toml = None
        suppress_warnings = ["toc.not_included"]
        mounts = [
            {"dir": "../b1", "mount_at": "proc"},
            {"dir": "../b2", "mount_at": "tmpl"},
        ]
        """,
    )
    _write(host / "index.rst", "Host\n====\n")
    for asset in ("_static", "_extra", "_templates", "templates"):
        (host / asset).mkdir()
    app = _build(make_app, host)
    assert set(app.env.found_docs) == {
        "index",
        "proc/index",
        "proc/templates/req_template",
        "proc/_static/notes",
        "proc/_extra/more",
        "tmpl/templates/only",
    }
    assert warning_count(app, "mounts.host_excluded") == 0, build_warnings(app)


def test_a_mount_emptied_by_a_builtin_names_sphinx_not_exclude_patterns(
    make_app, tmp_path
):
    """The report names the setting that removed the files.

    Sphinx's built-in exclusions (``**/_sources`` among them) are not the
    author's ``exclude_patterns``, so a mount they empty is not blamed on it.
    """
    bundle = tmp_path / "bundle"
    _write(bundle / "_sources/page.rst", "Page\n====\n")
    host = _host(tmp_path, exclude=["part"], toml=_dir_mount(bundle), index_entries=())
    app = _build(make_app, host)
    (message,) = [w for w in build_warnings(app) if "host_excluded" in w]
    assert "Sphinx's built-in exclusions" in message, message
    assert "exclude_patterns" not in message, message


def test_a_file_list_mount_is_an_explicit_request(make_app, tmp_path):
    """Listed files are mounted even where the host's patterns match them.

    A ``files`` mount has no walk to filter: the list is the selection, so a
    host pattern cannot remove what the mount names one by one — as ubCode
    treats a ``files`` mount.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**", "drop.rst", "arch.rst", "ext/drop.rst"],
        toml=(
            "[[source.mounts]]\n"
            f'files = ["{(bundle / "drop.rst").as_posix()}", '
            f'"{(bundle / "internals/arch.rst").as_posix()}"]\n'
            'mount_at = "ext"\n'
        ),
        index_entries=("ext/drop", "ext/arch"),
    )
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/drop", "ext/arch"}
    assert warning_count(app) == 0, build_warnings(app)


def test_include_patterns_do_not_narrow_a_mount(make_app, tmp_path):
    """A mount is its own inclusion; ``include_patterns`` stays host-only.

    Applying it would drop every mount of a project that narrows
    ``include_patterns`` without listing ``<mount_at>/**``.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=[],
        toml=_dir_mount(bundle),
        conf_extra='include_patterns = ["index.rst"]\n',
    )
    app = _build(make_app, host)
    assert "part/internals/secret" not in app.env.found_docs
    assert _mounted(app) == {
        "ext/index",
        "ext/keep",
        "ext/drop",
        "ext/internals/arch",
        "ext/internals/deep/detail",
    }


VARIANT_RULE = """
[[source.variant_sources]]
if = "var.edition == 'pro'"
files = ["{glob}"]

[needs.variant_data]
edition = "basic"
"""


def test_a_variant_rules_host_arm_does_not_leak_into_mounts(make_app, tmp_path):
    """A false rule's ``exclude_patterns`` translation stays the host's.

    The rule removes ``drop.rst`` from the mount through the mount arm, and the
    bundle's toctree reference to it is downgraded to the INFO record — the
    rule's doing, in this variant only. Were the host arm (``drop.rst``,
    ``**/drop.rst``) matched against the mount as a host exclusion too, the page
    would read as removed in EVERY variant, the attribution would skip it, and
    the reference would stay a warning that fails ``-W``.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["part"],
        toml=_dir_mount(bundle) + VARIANT_RULE.format(glob="drop.rst"),
    )
    app = _build(make_app, host)
    assert "ext/drop" not in _mounted(app)
    assert "ext/keep" in _mounted(app)
    assert warning_count(app) == 0, build_warnings(app)
    assert "mounts.variant_excluded_reference" in app._status.getvalue()


def test_a_user_pattern_equal_to_a_rules_stays(make_app, tmp_path):
    """The rule's host arm is subtracted by COUNT, not by value.

    The user wrote ``drop.rst`` themselves, and a false rule appends the same
    string. Removing every occurrence would drop the user's own pattern from the
    mount's filter: the page would then be credited to the rule and its
    reference downgraded, though the host removes it in every variant.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["part", "drop.rst"],
        toml=_dir_mount(bundle) + VARIANT_RULE.format(glob="drop.rst"),
    )
    app = _build(make_app, host)
    assert "ext/drop" not in _mounted(app)
    # `toc.excluded`, not `not_readable`: the rule's `**/drop.rst` is in
    # `exclude_patterns` too, which is what Sphinx's toctree tests.
    assert _excluded_references(app) == 1, build_warnings(app)
    assert warning_count(app) == 1, build_warnings(app)
    assert "mounts.variant_excluded_reference" not in app._status.getvalue()


def test_a_host_excluded_page_is_not_attributed_to_a_variant_rule(make_app, tmp_path):
    """A reference to a page the host excludes anyway stays a warning.

    The rule removes ``drop.rst`` in this variant, but the host's own pattern
    removes it in every variant. Attributing it to the rule would downgrade the
    genuine warning the bundle's toctree earns to an INFO record, and ``-W``
    would stop failing on it.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/drop.rst", "**/internals/**"],
        toml=_dir_mount(bundle) + VARIANT_RULE.format(glob="drop.rst"),
    )
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/index", "ext/keep"}
    assert _excluded_references(app) == 3, build_warnings(app)
    assert "mounts.variant_excluded_reference" not in app._status.getvalue()


def test_a_gated_mount_is_attributed_through_the_same_filter(make_app, tmp_path):
    """The second, gated pass of ``discover()`` drops the same pages.

    Its attribution is what a toctree reference into a gated bundle is
    downgraded against, so a host-excluded page in it must not be attributed —
    that reference is a genuine ``toc.excluded`` in every variant.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**", "drop.rst"],
        toml=(
            _dir_mount(bundle)
            + "if = \"var.edition == 'pro'\"\n\n[needs.variant_data]\n"
            + 'edition = "basic"\n'
        ),
        index_entries=("ext/internals/arch",),
    )
    app = _build(make_app, host)
    assert _mounted(app) == set()
    assert app.project._gated_entry_docnames == {0: ["ext/index", "ext/keep"]}
    assert _excluded_references(app) == 1, build_warnings(app)


def test_a_leading_double_star_reaches_a_mounts_top_level(make_app, tmp_path):
    """``**/internals/**`` drops a bundle's top-level ``internals/``.

    The mount's files are matched with Sphinx's ``Matcher``, which expands a
    leading ``**/`` to also match at the top level — what ubCode's globset
    reading of the same pattern does at each mount root. Sphinx's own host walk
    compiles the patterns without that expansion and keeps a top-level
    ``internals/`` of the host. Pinned so the asymmetry stays a decision.
    """
    bundle = _bundle(tmp_path)
    host = _host(tmp_path, exclude=["**/internals/**"], toml=_dir_mount(bundle))
    _write(host / "internals" / "hostpage.rst", "Host internals\n==============\n")
    app = _build(make_app, host)
    found = set(app.env.found_docs)
    assert "ext/internals/arch" not in found
    assert "ext/internals/deep/detail" not in found
    assert "internals/hostpage" in found
    assert "part/internals/secret" not in found
