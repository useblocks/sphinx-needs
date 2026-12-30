"""Where a need template's warnings are located: the file and line the need is written in.

A need's templates are rendered while its document is read, and what they lack is
reported at the need. For a need in a file an ``.. include::`` (or MyST's ``{include}``)
reads, that is the included file, with the need's line in it, as every warning located
at the need's node names it (#2122): the page's name with the included file's line would
name a line of the wrong file.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit import build_warnings

CONF = """\
extensions = ["sphinx_needs", "myst_parser"]
exclude_patterns = ["frag*"]
needs_fields = {"copied": {"schema": {"type": "string"}, "nullable": True}}
"""

TEMPLATES = {
    "needs_templates/typo.need": "{{ typo }}\n",
    "needs_templates/syntax.need": "{% if %}\n",
    "needs_templates/render.need": "{{ typo.attr }}\n",
    "needs_templates/copied.need": "{{ copied }}\n",
    "needs_templates/pre.need": "PRE {{ id }}\n",
}

IMPORTED = json.dumps(
    {
        "current_version": "1",
        "versions": {
            "1": {
                "needs": {
                    "IMP_1": {
                        "id": "IMP_1",
                        "type": "req",
                        "title": "Imported",
                        "content": "",
                        "pre_template": "pre",
                    }
                }
            }
        },
    }
)

#: each code, by the options of the need that gives it
NEEDS = {
    "template_missing": ("template", "gone"),
    "template_syntax": ("pre_template", "syntax"),
    "template_render": ("post_template", "render"),
    "template_undefined": ("template", "typo"),
    "template_unresolved": ("template", "copied"),
}


def _fragment(suffix: str) -> tuple[str, dict[str, int]]:
    """The included file, and the line of the directive giving each code."""
    lines = ["Fragment text.", ""]
    at: dict[str, int] = {}
    for number, (code, (option, value)) in enumerate(NEEDS.items()):
        at[code] = len(lines) + 1
        options = [f":id: REQ_{number}", f":{option}: {value}"]
        if code == "template_unresolved":
            options.append(':copied: [[copy("id")]]')
        if suffix == ".rst":
            lines += [".. req:: Broken", *(f"   {o}" for o in options), ""]
        else:
            lines += ["```{req} Broken", *options, "```", ""]
    at["deprecated"] = len(lines) + 1
    if suffix == ".rst":
        lines += [".. needimport:: /imp.json", "   :post_template: typo", ""]
    else:
        lines += ["```{needimport} /imp.json", ":post_template: typo", "```", ""]
    return "\n".join(lines), at


@pytest.mark.parametrize("suffix", [".rst", ".md"])
def test_a_template_warning_names_the_included_file(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, suffix: str
) -> None:
    """Each code, at a need written in an included file, and at a need a ``needimport``
    there creates, names that file and the directive's line in it."""
    fragment, at = _fragment(suffix)
    host = (
        "Host\n====\n\nText.\n\n.. include:: frag.rst\n"
        if suffix == ".rst"
        else "# Host\n\nText.\n\n```{include} frag.md\n```\n"
    )
    srcdir = tmp_path / "src"
    files = {
        "conf.py": CONF,
        f"index{suffix}": host,
        f"frag{suffix}": fragment,
        "imp.json": IMPORTED,
        **TEMPLATES,
    }
    for name, text in files.items():
        path = srcdir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    found = sorted(
        (warning.split(" WARNING: ")[0], warning.rsplit("[needs.", 1)[1].rstrip("]"))
        for warning in build_warnings(app)
    )
    # the line is the need's recorded one: for MyST that number differs between
    # myst-parser releases, which is not this test's concern
    needs = SphinxNeedsData(app.env).get_needs_view()
    ids = [*(f"REQ_{number}" for number in range(len(NEEDS))), "IMP_1"]
    lines = {
        code: needs[need_id]["lineno"] for code, need_id in zip(at, ids, strict=True)
    }
    if suffix == ".rst":
        assert lines == at
    at = lines
    expected = [(f"<srcdir>/frag{suffix}:{line}:", code) for code, line in at.items()]
    # the need the needimport creates, whose own post template holds the typo
    expected.append(
        (f"<srcdir>/frag{suffix}:{at['deprecated']}:", "template_undefined")
    )
    assert found == sorted(expected)


@pytest.mark.parametrize(
    "source",
    [
        "NeedItemSource.on_page(env.docname, lineno=77)",
        # a file under a root this build does not know, as a test report's test file is
        'NeedItemSource((NeedSourceHop(kind="code", physical=NeedSourcePhysical('
        'path="t.py", start_line=3)), NeedSourceHop(kind="page", '
        "document=env.docname)), lineno=77)",
    ],
    ids=["on-page", "unknown-root"],
)
def test_a_need_of_no_written_line_is_located_at_its_page(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, source: str
) -> None:
    """A need an extension creates at a line of its own counting, whose source names no
    file this build can find, keeps the page and that line in its template's warning."""
    srcdir = tmp_path / "src"
    (srcdir / "needs_templates").mkdir(parents=True)
    (srcdir / "needs_templates" / "typo.need").write_text("{{ typo }}\n", "utf-8")
    (srcdir / "index.rst").write_text("Host\n====\n\n.. extneed::\n", "utf-8")
    (srcdir / "conf.py").write_text(
        """\
from docutils.parsers.rst import Directive

extensions = ["sphinx_needs"]


class ExtNeed(Directive):
    def run(self):
        from sphinx_needs.api import create_need
        from sphinx_needs.need_item import (
            NeedItemSource,
            NeedSourceHop,
            NeedSourcePhysical,
        )

        env = self.state.document.settings.env
        _, nodes = create_need(
            env.app, self.state, SOURCE,
            "req", "Made", id="REQ_EXT", fields={"template": "typo"},
        )
        return nodes


def setup(app):
    app.add_directive("extneed", ExtNeed)
""".replace("SOURCE", source),
        "utf-8",
    )
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    (warning,) = build_warnings(app)
    assert warning.startswith("<srcdir>/index.rst:77: WARNING: The template 'typo'")
    assert warning.endswith("[needs.template_undefined]")
