"""matplotlib's ``plot`` directive in a template's output (contract §7.10).

It draws into ``plot_directive``, a folder beside the doctrees and mostly outside the source
directory, and names the picture by its path. While the extension is loaded, that folder is
one more root of every page. Judged by the published files and by the findings of whole
builds, in each layout of the output folder and the doctrees.
"""

from __future__ import annotations

import os
import shutil
from importlib import import_module
from pathlib import Path

import pytest
from sphinx.cmd.build import build_main

from sphinx_needs_testkit import build_warnings

from .corpus import CONF_PY

pytest.importorskip("matplotlib")

CONF = CONF_PY + "plot_formats = ['png']\n"
CONFIG = """\
[needs]

[parse]
ub_template_enabled = true

[parse.directive_templates.wrap]
body = "{{ body }}"
content = true

[parse.directive_templates.wrap-md]
body = "{{ body }}"
content = true
markup = "md"

[parse.directive_templates.leak]
body = "{{ options.text | replace('~', '\\n') }}"
options = { text = {} }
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
    _write(root / "docs", {"conf.py": CONF + conf, "ubproject.toml": CONFIG, **files})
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


def _drawing(form: str, plot: str = PLOT, markup: str = "rst") -> dict[str, str]:
    """A page ``case`` whose template draws ``plot``: a file, an inline text or a body."""
    if markup == "md":
        plot = f"````{{eval-rst}}\n{plot}````\n"
        name = "wrap-md" if form == "declared" else "ub-template"
        page = f"# Case\n\n`````{{{name}}}\n{plot}`````\n"
        if form == "file":
            page = "# Case\n\n```{ub-template}\n:file: /t.j2\n```\n"
    elif form == "file":
        page = _page(".. ub-template::\n   :file: /t.j2\n")
    else:
        name = "wrap" if form == "declared" else "ub-template"
        page = _page(f".. {name}::\n\n{_indent(plot)}")
    files = {f"case.{markup}": page, "index.rst": _page(".. toctree::\n\n   case\n")}
    return files | ({"t.j2": plot} if form == "file" else {})


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("form", ["inline", "declared", "file"])
@pytest.mark.parametrize("markup", ["rst", "md"])
def test_a_plot_in_the_output_is_drawn(
    tmp_path: Path, layout: str, form: str, markup: str
) -> None:
    published, warnings = _build(tmp_path, _drawing(form, markup=markup), layout)
    assert warnings == []
    assert published == {"case-1.png", "case-1.py"}


def _named(root: Path, target: str, *, extension: bool = True) -> tuple[bool, int]:
    """Whether output naming ``target`` publishes it, and the number of findings."""
    text = f":download:`x <{target}>`"
    files = {"index.rst": _page(f".. leak::\n   :text: {text}\n")}
    published, warnings = _build(root, files, extension=extension)
    found = [w for w in warnings if "the rendered text names the file" in w]
    assert found == warnings
    return target.rpartition("/")[2] in published, len(found)


@pytest.mark.parametrize(
    ("target", "extension", "allowed"),
    [
        ("../out/plot_directive/own.txt", True, True),
        ("../out/plot_directive/own.txt", False, False),
        ("../out/x.txt", True, False),
        ("../out/.doctrees/x.txt", True, False),
        ("../out/plot_directive/../../secret.txt", True, False),
        ("../out/plot_directive/../x.txt", True, False),
        ("../out/plot_directive_more/x.txt", True, False),
    ],
)
def test_the_folder_and_nothing_above_it(
    tmp_path: Path, target: str, extension: bool, allowed: bool
) -> None:
    """What the output names in the folder itself is allowed: only the project's own
    ``plot`` directives write there. Without the extension it is no root."""
    names = ("plot_directive/own.txt", "x.txt", ".doctrees/x.txt")
    _write(tmp_path / "out", dict.fromkeys((*names, "plot_directive_more/x.txt"), "x"))
    _write(tmp_path, {"secret.txt": "x"})
    assert _named(tmp_path, target, extension=extension) == (allowed, not allowed)


@pytest.mark.skipif(os.name == "nt", reason="Windows folds the `..` first")
def test_a_link_in_the_folder_is_judged_as_in_any_root(tmp_path: Path) -> None:
    _write(tmp_path, {"else/deep/in.txt": "x", "else/secret.txt": "x"})
    _write(tmp_path / "out", {"plot_directive/secret.txt": "x"})
    link = tmp_path / "out" / "plot_directive" / "link"
    link.symlink_to(tmp_path / "else" / "deep", target_is_directory=True)
    folder = "../out/plot_directive"
    assert _named(tmp_path, f"{folder}/link/in.txt") == (True, 0)
    assert _named(tmp_path, f"{folder}/link/../secret.txt") == (False, 1)


def _mounted(root: Path, page: str) -> tuple[set[str], list[str]]:
    _write(root / "bundle", {"sub/case.rst": page})
    files = {
        "ubproject.toml": CONFIG + MOUNT,
        "index.rst": _page(".. toctree::\n\n   m/sub/case\n"),
        "s.py": SCRIPT,
    }
    return _build(root, files, conf=MOUNT_CONF)


@pytest.mark.parametrize("roots", ["mount", "older-sphinx-mounts"])
def test_a_plot_of_a_script_on_a_mounted_page_is_drawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, roots: str
) -> None:
    if roots != "mount":
        monkeypatch.delattr(import_module("sphinx_mounts.api"), "document_roots")
    published, warnings = _mounted(
        tmp_path, _drawing("inline", ".. plot:: s.py\n")["case.rst"]
    )
    assert warnings == []
    assert published == {"s.png", "s.py"}


def test_a_plot_of_a_script_outside_the_folder_of_conf_py(tmp_path: Path) -> None:
    """NOT covered, on any page: drawn into ``scripts``, beside ``plot_directive``."""
    _write(tmp_path, {"scripts/s.py": SCRIPT})
    files = _drawing("declared", ".. plot:: ../scripts/s.py\n")
    published, warnings = _build(tmp_path, files)
    assert (tmp_path / "out" / "scripts" / "s.png").is_file()
    assert published == set()
    assert warnings
    assert all("the rendered text names the file" in w for w in warnings)


def test_a_plot_written_on_a_mounted_page_is_drawn_elsewhere(tmp_path: Path) -> None:
    """NOT covered, and pinned so that a change of matplotlib is noticed: it appends the
    page's folder as seen from ``conf.py``, whose ``..`` folds ``plot_directive`` away. The
    ways out are the two tests beside this one."""
    published, warnings = _mounted(tmp_path, _drawing("inline")["case.rst"])
    assert (tmp_path / "out" / "bundle" / "sub" / "case-1.png").is_file()
    assert not (tmp_path / "out" / "plot_directive").exists()
    assert published == set()
    assert warnings
    assert all("the rendered text names the file" in w for w in warnings)


def test_a_plot_of_a_mounted_page_itself_is_drawn(tmp_path: Path) -> None:
    published, warnings = _mounted(tmp_path, _page(PLOT))
    assert warnings == []
    assert published == {"case-1.png", "case-1.py"}
