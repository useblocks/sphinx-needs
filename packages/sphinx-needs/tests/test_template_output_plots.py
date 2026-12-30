"""matplotlib's ``plot`` directive in the output of a need's template.

It draws into ``plot_directive``, a folder beside the doctrees and mostly outside the source
directory, and names the picture by its path. While the extension is loaded, that folder is
one more root of every page, as in sphinx-ub-directives (``design/directives-contract.md``
§7.10 there). Judged by the published files and by the warnings of whole builds, in each
layout of the output folder and the doctrees.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from sphinx.cmd.build import build_main

from sphinx_needs_testkit import build_warnings

pytest.importorskip("matplotlib")

CODE = "needs.template_output_reads_file"
CONF = """\
extensions = ["sphinx_needs", "myst_parser"]
needs_fields = {"pic": {"schema": {"type": "string"}, "nullable": True}}
plot_formats = ["png"]
"""

#: ``sphinx-build``'s arguments for where a build goes: the doctrees in the output folder
#: (its default), beside it, and all of it inside the source directory.
LAYOUTS = {
    "default": ("out", None),
    "beside": ("out/html", "out/trees"),
    "in-the-source": ("docs/_build/html", "docs/_build/trees"),
}


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")


def _indent(text: str) -> str:
    return "".join(
        f"   {line}" if line.strip() else line for line in text.splitlines(True)
    )


def _page(body: str) -> str:
    return f"Case\n====\n\n{body}"


def _build(
    root: Path,
    files: dict[str, str],
    layout: str = "default",
    *,
    extension: bool = True,
    conf: str = "",
) -> tuple[set[str], list[str]]:
    """Build ``docs`` as ``sphinx-build`` does: the files copied into the site, and the
    warnings."""
    _write(root / "docs", {"conf.py": CONF + conf, **files})
    if extension:
        with (root / "docs" / "conf.py").open("a", encoding="utf-8") as handle:
            handle.write(f"extensions.append({PLOT_EXTENSION!r})\n")
    out, trees = LAYOUTS[layout]
    log = root / "log.txt"
    log.unlink(missing_ok=True)
    for folder in ("_images", "_downloads"):
        shutil.rmtree(root / out / folder, ignore_errors=True)
    arguments = ["-q", "-E", "-w", str(log), "-b", "html"]
    if trees:
        arguments += ["-d", str(root / trees)]
    assert build_main([*arguments, str(root / "docs"), str(root / out)]) == 0
    published = {
        path.name
        for folder in ("_images", "_downloads")
        for path in Path(root, out, folder).rglob("*")
        if path.is_file()
    }
    return published, build_warnings(
        log.read_text(encoding="utf-8") if log.exists() else ""
    )


PLOT_EXTENSION = "matplotlib.sphinxext.plot_directive"
SCRIPT = "import matplotlib.pyplot as plt\nplt.plot([1, 2])\n"
PLOT = f".. plot::\n\n{_indent(SCRIPT)}"

MOUNT = """
[[source.mounts]]
dir = "../bundle"
mount_at = "m"
path_check = "off"
"""
MOUNT_CONF = "extensions.append('sphinx_mounts')\n"


def _need(plot: str, form: str, markup: str = "rst") -> dict[str, str]:
    """A page ``case`` with a need whose template draws ``plot``, or prints its body,
    which does."""
    if markup == "md":
        plot = f"```{{eval-rst}}\n{plot}```\n"
    body, template = (
        ("Body.\n", plot) if form == "template" else (plot, "{{ content }}\n")
    )
    if markup == "md":
        page = f"# Case\n\n````{{req}} T\n:id: REQ_1\n:template: t\n\n{body}````\n"
    else:
        page = _page(f".. req:: T\n   :id: REQ_1\n   :template: t\n\n{_indent(body)}")
    return {
        f"case.{markup}": page,
        "index.rst": _page(".. toctree::\n\n   case\n"),
        "needs_templates/t.need": template,
    }


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("form", ["template", "body"])
@pytest.mark.parametrize("markup", ["rst", "md"])
def test_a_plot_in_the_output_is_no_file_it_names(
    tmp_path: Path, layout: str, form: str, markup: str
) -> None:
    published, warnings = _build(tmp_path, _need(PLOT, form, markup), layout)
    assert warnings == []
    assert published == {"case-1.png", "case-1.py"}


def _named(root: Path, target: str, *, extension: bool = True) -> int:
    """The number of findings of a template naming ``target``, which is published."""
    files = {
        "index.rst": _page(
            f".. req:: T\n   :id: REQ_1\n   :template: t\n   :pic: {target}\n"
        ),
        "needs_templates/t.need": ":download:`x <{{ pic }}>`\n",
    }
    published, warnings = _build(root, files, extension=extension)
    assert published == {target.rpartition("/")[2]}
    assert all(f"[{CODE}]" in w for w in warnings)
    return len(warnings)


@pytest.mark.parametrize(
    ("target", "extension", "count"),
    [
        ("../out/plot_directive/own.txt", True, 0),
        ("../out/plot_directive/own.txt", False, 1),
        ("../out/x.txt", True, 1),
        ("../out/.doctrees/x.txt", True, 1),
        ("../out/plot_directive/../../secret.txt", True, 1),
        ("../out/plot_directive/../x.txt", True, 1),
        ("../out/plot_directive_more/x.txt", True, 1),
    ],
)
def test_the_folder_and_nothing_above_it(
    tmp_path: Path, target: str, extension: bool, count: int
) -> None:
    """What the output names in the folder itself is allowed: only the project's own
    ``plot`` directives write there. Without the extension it is no root."""
    names = ("plot_directive/own.txt", "x.txt", ".doctrees/x.txt")
    _write(tmp_path / "out", dict.fromkeys((*names, "plot_directive_more/x.txt"), "x"))
    _write(tmp_path, {"secret.txt": "x"})
    assert _named(tmp_path, target, extension=extension) == count


@pytest.mark.skipif(os.name == "nt", reason="Windows folds the `..` first")
def test_a_link_in_the_folder_is_judged_as_in_any_root(tmp_path: Path) -> None:
    _write(tmp_path, {"else/deep/in.txt": "x", "else/secret.txt": "x"})
    _write(tmp_path / "out", {"plot_directive/secret.txt": "x"})
    link = tmp_path / "out" / "plot_directive" / "link"
    link.symlink_to(tmp_path / "else" / "deep", target_is_directory=True)
    folder = "../out/plot_directive"
    assert _named(tmp_path, f"{folder}/link/in.txt") == 0
    assert _named(tmp_path, f"{folder}/link/../secret.txt") == 1


def _mounted(root: Path, plot: str) -> tuple[set[str], list[str]]:
    pytest.importorskip("sphinx_mounts")
    files = _need(plot, "template")
    _write(root / "bundle", {"sub/case.rst": files.pop("case.rst")})
    files |= {
        "ubproject.toml": MOUNT,
        "index.rst": _page(".. toctree::\n\n   m/sub/case\n"),
        "s.py": SCRIPT,
    }
    return _build(root, files, conf=MOUNT_CONF)


@pytest.mark.parametrize("roots", ["mount", "older-sphinx-mounts"])
def test_a_plot_of_a_script_on_a_mounted_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, roots: str
) -> None:
    if roots != "mount":
        api = pytest.importorskip("sphinx_mounts.api")
        monkeypatch.delattr(api, "document_roots", raising=False)
    published, warnings = _mounted(tmp_path, ".. plot:: s.py\n")
    assert warnings == []
    assert published == {"s.png", "s.py"}


def test_a_plot_of_a_script_outside_the_folder_of_conf_py(tmp_path: Path) -> None:
    """NOT covered, on any page: drawn into ``scripts``, beside ``plot_directive``."""
    _write(tmp_path, {"scripts/s.py": SCRIPT})
    published, warnings = _build(tmp_path, _need(".. plot:: ../scripts/s.py\n", "body"))
    assert (tmp_path / "out" / "scripts" / "s.png").is_file()
    assert published == {"s.png", "s.py"}
    assert warnings
    assert all(f"[{CODE}]" in w for w in warnings)


def test_a_plot_written_on_a_mounted_page_is_drawn_elsewhere(tmp_path: Path) -> None:
    """NOT covered, and pinned so that a change of matplotlib is noticed: it appends the
    page's folder as seen from ``conf.py``, whose ``..`` folds ``plot_directive`` away. The
    way out that a template has, a script, is the test above."""
    published, warnings = _mounted(tmp_path, PLOT)
    assert (tmp_path / "out" / "bundle" / "sub" / "case-1.png").is_file()
    assert not (tmp_path / "out" / "plot_directive").exists()
    assert published == {"case-1.png", "case-1.py"}
    assert warnings
    assert all(f"[{CODE}]" in w for w in warnings)
