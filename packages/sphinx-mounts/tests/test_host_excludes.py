"""The host's own ``exclude_patterns`` reach a directory mount (sphinx-needs#1975).

Sphinx drops a host file whose path matches ``exclude_patterns``, silently, and a
toctree reference to it reads ``toc.excluded``. A mounted file is read from
outside ``srcdir`` but is named as if it lived at ``<mount_at>/<tail><suffix>``,
so a host that excludes ``**/internals/**`` expects that to hold for mounted
bundles too. It did not: every mounted ``internals/`` page was injected, read and
reported ``toc.not_included``.

What these tests pin, beyond "it is excluded now":

* the match is on the LOGICAL path and its directories, with Sphinx's own
  ``Matcher`` — so a bare ``internals`` stays host-only while a root mount's
  top-level ``internals/`` is the host's too;
* the patterns a false variant rule's HOST arm appended do not leak into mounts
  (rules reach a mount only through its own, re-anchored arm);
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


def test_host_exclude_patterns_drop_mounted_pages(make_app, tmp_path):
    """The reporter's shape: a ``**/`` pattern and an exact logical path.

    The bundle's own toctree references the excluded pages, and that reference
    now reads ``toc.excluded`` — Sphinx's verdict for a reference to an excluded
    document — rather than the pages being built and reported as not included.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**", "ext/drop.rst"],
        toml=_dir_mount(bundle),
    )
    app = _build(make_app, host)

    assert _mounted(app) == {"ext/index", "ext/keep"}
    assert "part/internals/secret" not in app.env.found_docs
    assert not (Path(app.outdir) / "ext/internals").exists()
    assert _excluded_references(app) == 3, build_warnings(app)
    assert warning_count(app) == 3, build_warnings(app)


@pytest.mark.parametrize(
    ("mount_at", "expected"),
    [
        (
            "ext",
            {
                "ext/index",
                "ext/keep",
                "ext/drop",
                "ext/internals/arch",
                "ext/internals/deep/detail",
            },
        ),
        (None, {"index", "keep", "drop"}),
    ],
    ids=["prefixed-mount-untouched", "root-mount-excluded"],
)
def test_a_bare_pattern_is_the_hosts_own_directory(
    make_app, tmp_path, mount_at, expected
):
    """``internals`` names ``<srcdir>/internals``, and nothing deeper.

    It reaches a mounted file only where the file's logical path IS under that
    directory — a root mount's top-level ``internals/`` — exactly as a host
    file there. The host index is the root mount's index in the second case.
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
    if mount_at is None:
        assert found == expected
    else:
        assert _mounted(app) == expected


def test_a_directory_pattern_drops_the_subtree(make_app, tmp_path):
    """A pattern naming a logical DIRECTORY prunes everything below it.

    The host walk prunes a matching directory, so ``ext/internals`` must drop
    ``ext/internals/deep/detail.rst`` too, not only a file of that name.
    """
    bundle = _bundle(tmp_path)
    host = _host(tmp_path, exclude=["ext/internals"], toml=_dir_mount(bundle))
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/index", "ext/keep", "ext/drop"}


def test_a_file_list_mount_is_an_explicit_request(make_app, tmp_path):
    """Listed files are mounted even where the host's patterns match them.

    A ``files`` mount has no walk to filter: the list is the selection, so a
    host pattern cannot remove what the mount names one by one — as ubCode
    treats a ``files`` mount.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**", "ext/drop.rst", "ext/arch.rst"],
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

    ``guide/*.rst`` is anchored at the source root: it removes the host's
    ``guide/`` pages, and reaches a mount only through the mount arm, anchored
    at the mount's ``dir`` (where it matches nothing here). Matching its host
    translation against logical paths as well would remove the whole mount at
    ``mount_at = "guide"``.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=[],
        toml=_dir_mount(bundle, "guide") + VARIANT_RULE.format(glob="guide/*.rst"),
        index_entries=("guide/index",),
    )
    _write(host / "guide/hostpage.rst", "Host guide\n==========\n")
    app = _build(make_app, host)
    assert "guide/hostpage" not in app.env.found_docs
    assert _mounted(app, "guide/") == {
        "guide/index",
        "guide/keep",
        "guide/drop",
        "guide/internals/arch",
        "guide/internals/deep/detail",
    }


def test_a_host_excluded_page_is_not_attributed_to_a_variant_rule(make_app, tmp_path):
    """A reference to a page the host excludes anyway stays a warning.

    The rule removes ``drop.rst`` in this variant, but the host's own pattern
    removes it in every variant. Attributing it to the rule would downgrade the
    genuine ``toc.excluded`` the bundle's toctree earns to an INFO record, and
    ``-W`` would stop failing on it.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["ext/drop.rst", "**/internals/**"],
        toml=_dir_mount(bundle) + VARIANT_RULE.format(glob="drop.rst"),
    )
    app = _build(make_app, host)
    assert _mounted(app) == {"ext/index", "ext/keep"}
    assert _excluded_references(app) == 3, build_warnings(app)
    assert "mounts.variant_excluded_reference" not in app._warning.getvalue()


def test_a_gated_mount_is_attributed_through_the_same_filter(make_app, tmp_path):
    """The second, gated pass of ``discover()`` drops the same pages.

    Its attribution is what a toctree reference into a gated bundle is
    downgraded against, so a host-excluded page in it must not be attributed —
    that reference is a genuine ``toc.excluded`` in every variant.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**", "ext/drop.rst"],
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


def test_a_leading_double_star_reaches_a_root_mounts_top_level(make_app, tmp_path):
    """The documented consequence of matching with Sphinx's ``Matcher``.

    For a root mount ``**/internals/**`` drops the bundle's top-level
    ``internals/`` (``Matcher`` expands a leading ``**/``), while Sphinx's own
    host walk keeps a top-level ``internals/`` of the host — it compiles the
    patterns without that expansion. Pinned so the asymmetry stays a decision.
    """
    bundle = _bundle(tmp_path)
    host = _host(
        tmp_path,
        exclude=["**/internals/**"],
        toml=_dir_mount(bundle, None),
        index_entries=(),
    )
    (host / "index.rst").unlink()
    _write(host / "internals" / "hostpage.rst", "Host internals\n==============\n")
    app = _build(make_app, host)
    found = set(app.env.found_docs)
    assert "internals/arch" not in found
    assert "internals/deep/detail" not in found
    assert "internals/hostpage" in found
    assert "part/internals/secret" not in found
