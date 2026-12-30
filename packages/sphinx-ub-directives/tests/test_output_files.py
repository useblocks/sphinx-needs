"""What a template's output may publish (contract §7.10), judged by the PUBLISHED FILES.

A project ``docs`` beside the files ``secret-*``: a file is published when a build copies it
to ``_images`` or ``_downloads``, whatever was reported. The rule's own table and its links
are ``test_output_targets.py``'s; the findings of single-page cases are the corpus's.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from docutils.parsers.rst import Directive, directives
from sphinx.testing.util import SphinxTestApp

from sphinx_needs_testkit import build_warnings

from .corpus import CONF_PY

CODE = "ub_directives.template_output_reads_file"

#: ``emit`` prints its body (the text of the page's author); ``leak`` prints its option
#: (data, as a field is), with a ``~`` for each line break.
CONFIG = """\
[needs]

[parse]
ub_template_enabled = true

[parse.directive_templates.emit]
body = "{{ body }}"
content = true

[parse.directive_templates.leak]
body = "{{ options.text | replace('~', '\\n') }}"
options = { text = {} }

[parse.directive_templates.leak-md]
body = "{{ options.text | replace('~', '\\n') }}"
options = { text = {} }
markup = "md"

[parse.directive_templates.named]
body = ".. image:: {{ argument }}"
argument = {}
"""

#: Lets a project's own folder hold an extension.
LOCAL = (
    "import os, sys\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
    "extensions = [*extensions, '{name}']\n"
)

MakeApp = Callable[..., SphinxTestApp]


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")


def _build(
    make_app: MakeApp, tmp_path: Path, files: dict[str, str], conf: str = ""
) -> SphinxTestApp:
    """Build ``files`` in ``docs``, with secrets beside it and pictures in it."""
    outside = ["one.png", "two.png", "three.png", "four.txt", "five.txt"]
    _write(tmp_path, {f"secret-{name}": f"harmless {name}\n" for name in outside})
    docs = tmp_path / "docs"
    own = {"own.png": "own\n", "own.txt": "own\n", "img/deep.png": "own\n"}
    _write(docs, {"conf.py": CONF_PY + conf, "ubproject.toml": CONFIG, **own, **files})
    app = make_app("html", srcdir=docs, freshenv=True)
    app.build()
    return app


def published(app: SphinxTestApp) -> set[str]:
    """The files copied into the site, read from the output directory."""
    return {
        path.name
        for folder in ("_images", "_downloads")
        for path in Path(app.outdir, folder).rglob("*")
        if path.is_file()
    }


def findings(app: SphinxTestApp) -> list[str]:
    return [w for w in build_warnings(app) if CODE in w]


def _page(body: str, title: str = "Case") -> str:
    return f"{title}\n{'=' * len(title)}\n\n{body}"


# --- the road a check at the end of the page leaves open -----------------------------

BOTH = ".. image:: ../secret-one.png~~:download:`x <../secret-four.txt>`"
NEED = (
    ".. req:: T~   :id: REQ_LEAK~~   .. image:: ../secret-one.png~~"
    "   :download:`x <../secret-four.txt>`"
)


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(
            {"index.rst": _page(f".. leak::\n   :text: {NEED}\n")}, id="need-of-output"
        ),
        pytest.param(
            {
                "index.rst": _page(
                    f".. req:: T\n   :id: REQ_LEAK\n\n   .. leak::\n      :text: {BOTH}\n"
                )
            },
            id="need-around-the-use",
        ),
        pytest.param(
            {
                "index.md": "# Case\n\n```{leak-md}\n---\ntext: |\n  :::{req} T\n"
                "  :id: REQ_LEAK\n\n  ![x](../secret-one.png)\n\n"
                "  [x](../secret-four.txt) {download}`../secret-five.txt`\n"
                "  :::\n---\n```\n"
            },
            id="md",
        ),
        pytest.param(
            {
                "index.md": "# Case\n\n````{req} T\n:id: REQ_LEAK\n\n```{eval-rst}\n"
                f".. leak::\n   :text: {BOTH}\n```\n````\n"
            },
            id="eval-rst-in-a-need",
        ),
        pytest.param(
            {"index.md": f"# Case\n\n```{{leak}}\n:text: '{NEED}'\n```\n"},
            id="cross-markup",
        ),
        pytest.param(
            {
                "index.rst": _page(
                    f".. leak::\n   :text: {NEED.replace('req::', 'need:req::')}\n"
                )
            },
            id="need-of-a-domain",
        ),
    ],
)
def test_an_extract_publishes_nothing_from_the_copy_of_a_need(
    make_app: MakeApp, tmp_path: Path, files: dict[str, str]
) -> None:
    """sphinx-needs copies a need's node while the need is created, and ``needextract`` runs
    Sphinx's collectors on that copy: a node judged only once the page is read has left
    already."""
    extract = _page(".. needextract::\n   :filter: id == 'REQ_LEAK'\n", "Extract")
    app = _build(
        make_app,
        tmp_path,
        {**files, "zz.rst": extract},
        conf="myst_enable_extensions = ['colon_fence']\n",
    )
    html = Path(app.outdir, "zz.html").read_text(encoding="utf-8")
    assert "REQ_LEAK" in html
    # a download the extract collects is linked and registered, and only a parallel or a
    # later build copies it
    assert not re.search(r"""(?:src|href)="[^"]*secret""", html)
    registered = [*app.env.images, *app.env.dlfiles]
    assert not [name for name in registered if "secret" in name], registered
    assert not {n for n in published(app) if n.startswith("secret")}
    assert len(findings(app)) == (3 if "secret-five" in str(files) else 2)


# --- every construct ------------------------------------------------------------------

#: What an output writes, with a ``~`` for each line break. Each names one file it may not
#: publish, once (``block-quote``: twice).
RST = {
    "image": ".. image:: ../secret-one.png",
    "image-with-a-link": ".. image:: ../secret-one.png~   :target: https://example.com",
    "figure": ".. figure:: ../secret-one.png~~   Caption.",
    "figure-with-a-link": ".. figure:: ../secret-one.png~   :target: https://example.com",
    "download": "See :download:`the text <../secret-four.txt>` there.",
    "glob": ".. image:: ../secret-one.*",
    "note": ".. note::~~   .. image:: ../secret-one.png",
    "list-item": "- first~~  - :download:`../secret-four.txt`",
    "definition": "term~   :download:`../secret-four.txt`",
    "definition-term": "a :download:`../secret-four.txt`~   text",
    "field-body": ":name: :download:`../secret-four.txt`",
    "field-name": ":a :download:`../secret-four.txt`: text",
    "option-list": "-a  :download:`../secret-four.txt`",
    "line-block": "| one~| :download:`../secret-four.txt`",
    "block-quote": "Text~~   :download:`../secret-four.txt`~~   -- :download:`../secret-four.txt`",
    "footnote": "[1]_~~.. [1] :download:`../secret-four.txt`",
    "list-table": ".. list-table:: T~~   * - .. image:: ../secret-one.png",
    "simple-table": "=====  ===============~a      :download:`../secret-four.txt`~=====  ===============",
    "rubric": ".. rubric:: :download:`../secret-four.txt`",
    "replace": ".. |x| replace:: :download:`../secret-four.txt`~~a |x| b",
    "substitution": ".. |x| image:: ../secret-one.png~~a |x| b",
    "card": ".. card:: C~   :img-top: ../secret-one.png~~   Text",
    "card-background": ".. card:: C~   :img-background: ../secret-one.png~~   Text",
    "need": ".. req:: T~   :id: REQ_OUT~~   .. image:: ../secret-one.png",
}
MD = {
    "image": "![x](../secret-one.png)",
    "image-in-a-link": "[![x](../secret-one.png)](https://example.com)",
    "figure": ":::{figure} ../secret-one.png~Caption.~:::",
    "link": "[x](../secret-four.txt)",
    "link-path": "[x](path:../secret-four.txt)",
    "link-encoded": "[x](%2e%2e/secret-four.txt)",
    "autolink": "<path:../secret-four.txt>",
    "download": "{download}`x <../secret-four.txt>`",
    "table": "| a |~|---|~| ![x](../secret-one.png) |",
    "list": "- a~  - [x](../secret-four.txt)",
    "eval-rst": "```{eval-rst}~.. image:: ../secret-one.png~```",
    "eval-rst-role": "```{eval-rst}~- :download:`../secret-four.txt`~```",
    "card": ":::{card} C~:img-top: ../secret-one.png~~Text~:::",
    "html": '<img src="../secret-one.png">',
}
#: Constructs that belong to a whole document, refused in cross-markup output (§7.9).
WHOLE_DOCUMENT = {"footnote", "replace", "substitution"}


def _constructs() -> list[Any]:
    rows = []
    for name, text in RST.items():
        count = 2 if name == "block-quote" else 1
        page = _page(f"Before.\n\n.. leak::\n   :text: {text}\n\nAfter.\n")
        rows.append(pytest.param("index.rst", 6, page, count, id=f"rst-{name}"))
        if name not in WHOLE_DOCUMENT:
            page = f"# Case\n\n```{{leak}}\n:text: '{text}'\n```\n\nAfter.\n"
            rows.append(
                pytest.param("index.md", 3, page, count, id=f"rst-in-md-{name}")
            )
    for name, text in MD.items():
        lines = "".join(f"  {line}\n" for line in text.split("~"))
        page = f"# Case\n\n````{{leak-md}}\n---\ntext: |\n{lines}---\n````\n\nAfter.\n"
        rows.append(pytest.param("index.md", 3, page, 1, id=f"md-{name}"))
        page = _page(f".. leak-md::\n   :text: {text}\n\nAfter.\n")
        rows.append(pytest.param("index.rst", 4, page, 1, id=f"md-in-rst-{name}"))
    return rows


@pytest.mark.parametrize(("name", "line", "text", "count"), _constructs())
def test_no_construct_publishes_a_file_from_outside(
    make_app: MakeApp, tmp_path: Path, name: str, line: int, text: str, count: int
) -> None:
    app = _build(
        make_app,
        tmp_path,
        {name: text},
        conf="myst_enable_extensions = ['colon_fence', 'html_image']\n",
    )
    assert not {n for n in published(app) if n.startswith("secret")}
    found = findings(app)
    assert len(found) == count, found
    for message in found:
        assert f"{name}:{line}: " in message
        assert "../secret-" in message
    # nothing else is reported: no broken substitution, no unreadable file
    assert build_warnings(app) == found
    assert "After." in Path(app.outdir, "index.html").read_text(encoding="utf-8")


#: What a directive refused only WITH AN OPTION lets through when it is allowed (contract
#: §7.10): it parses, or inserts, text whose lines are not the use's.
WITHIN = {
    "csv-image": '.. csv-table:: T~~   ".. image:: ../secret-one.png"',
    "csv-card": '.. csv-table:: T~~   ".. card:: C~      :img-top: ../secret-one.png~~      t"',
    "csv-include": '.. csv-table:: T~~   ".. include:: ../secret-four.txt"',
    "csv-literalinclude": '.. csv-table:: T~~   ".. literalinclude:: ../secret-four.txt"',
    "csv-in-a-note": '.. note::~~   .. csv-table:: T~~      ".. include:: ../secret-four.txt"',
    "csv-then-include": '.. csv-table:: T~~   ".. note:: x"~~.. include:: ../secret-four.txt',
    "csv-then-a-use": '.. csv-table:: T~~   ".. note:: x"~~.. ub-template::~~   DEEP {{ 1 }}',
    "report-then-include": ".. needreport::~   :types:~~.. include:: ../secret-four.txt",
    "report-then-card": ".. needreport::~   :types:~~.. card:: C~   :img-top: ../secret-one.png",
    "report-then-a-use": ".. needreport::~   :types:~~.. ub-template::~~   DEEP {{ 1 }}",
    "raw-then-include": ".. raw:: html~~   <b>x</b>~~.. include:: ../secret-four.txt",
    "need-with-csv": '.. req:: T~   :id: REQ_LEAK~~   .. csv-table:: T~~      ".. image:: ../secret-one.png"',
}
#: The same after or in a need, where the project's needs have a template by default.
TEMPLATED = {
    "then-include": ".. req:: T~   :id: REQ_LEAK~~   text~~.. include:: ../secret-four.txt",
    "then-card": ".. req:: T~   :id: REQ_LEAK~~   text~~.. card:: C~   :img-top: ../secret-one.png",
    "card-in-it": ".. req:: T~   :id: REQ_LEAK~~   .. card:: C~      :img-top: ../secret-one.png",
}


def _within() -> list[Any]:
    rows = [pytest.param(text, "", id=name) for name, text in WITHIN.items()]
    conf = (
        "needs_template_folder = 'needs_templates/'\n"
        "needs_fields = {'template': {'default': 'tpl'}}\n"
    )
    return rows + [
        pytest.param(text, conf, id=f"templated-need-{name}")
        for name, text in TEMPLATED.items()
    ]


@pytest.mark.parametrize("name", ["index.rst", "index.md"])
@pytest.mark.parametrize(("text", "conf"), _within())
def test_what_an_allowed_directive_parses_is_output(
    make_app: MakeApp, tmp_path: Path, name: str, text: str, conf: str
) -> None:
    """Judged by the files AND by the page's text: an ``include`` prints a file into it."""
    page = (
        _page(f".. leak::\n   :text: {text}\n\nAfter.\n")
        if name == "index.rst"
        else f"# Case\n\n```{{leak}}\n:text: '{text}'\n```\n\nAfter.\n"
    )
    app = _build(
        make_app,
        tmp_path,
        {
            name: page,
            "zz.rst": _page(".. needextract::\n   :types: req\n", "Extract"),
            "needs_templates/tpl.need": "Body\n\n{{ content }}\n\n.. note:: of the project\n",
        },
        conf=conf,
    )
    assert not {n for n in published(app) if n.startswith("secret")}
    registered = [*app.env.images, *app.env.dlfiles]
    assert not [n for n in registered if "secret" in n], registered
    for built in Path(app.outdir).glob("*.html"):
        html = built.read_text(encoding="utf-8")
        assert "harmless" not in html
        assert "DEEP" not in html
    index = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "After." in index
    refused = [w for w in build_warnings(app) if "[ub_directives.template_" in w]
    assert len(refused) == 1, build_warnings(app)
    assert f"{name}:{4 if name == 'index.rst' else 3}: " in refused[0]


def test_an_image_goes_and_a_download_keeps_its_text(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = _page(
        ".. leak::\n   :text: .. figure:: ../secret-one.png~~   Its caption.~~"
        "See :download:`the text <../secret-four.txt>` there.\n"
    )
    app = _build(make_app, tmp_path, {"index.rst": page})
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "Its caption." not in html
    assert "<figure" not in html
    assert re.search(r"<code[^>]*>.*the.*text.*</code>", html)
    assert "there." in html
    assert "secret" not in html
    assert len(findings(app)) == 2


def test_what_output_may_name(make_app: MakeApp, tmp_path: Path) -> None:
    """The allowed twins: inside the root by every spelling, a link that is no file, and
    a picture or a download the page itself defined."""
    text = (
        ".. image:: own.png~~.. image:: /img/deep.png~~.. image:: img/../own.png~~"
        ":download:`own.txt`~~.. image:: https://example.com/../../x.png~~"
        ".. image:: data:image/png;base64,iVBORw0KGgo=~~"
        ".. image:: own.png~   :target: ../secret-four.txt~~|pic| and |file|"
    )
    page = _page(
        f".. leak::\n   :text: {text}\n\n.. |pic| image:: ../secret-one.png\n\n"
        ".. |file| replace:: :download:`../secret-four.txt`\n"
    )
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert findings(app) == []
    assert published(app) == {
        "own.png",
        "deep.png",
        "own.txt",
        "secret-one.png",
        "secret-four.txt",
    }


def test_the_pages_own_files_are_the_pages(make_app: MakeApp, tmp_path: Path) -> None:
    """What the page writes beside a use, in the same list item too, is not judged."""
    page = _page(
        ".. image:: ../secret-one.png\n\n"
        "- .. leak::\n     :text: Text\n\n"
        "  .. card:: C\n     :img-top: ../secret-two.png\n\n"
        "  | a :download:`../secret-four.txt`\n\n"
        ".. note::\n\n   .. leak::\n      :text: .. image:: own.png\n\n"
        "   .. image:: ../secret-three.png\n"
    )
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert findings(app) == []
    assert published(app) == {
        "own.png",
        "secret-one.png",
        "secret-two.png",
        "secret-three.png",
        "secret-four.txt",
    }


@pytest.mark.parametrize("cell", ["image", "download", "substitution", "definition"])
def test_the_pages_own_file_in_the_table_row_of_a_use(
    make_app: MakeApp, tmp_path: Path, cell: str
) -> None:
    """The cells of a grid table's row have one line: what the page writes beside a use is
    the page's, and what the use's output holds is judged all the same."""
    own = {
        "image": ".. image:: ../secret-two.png",
        "download": ":download:`../secret-two.png`",
        "substitution": "|pic|",
        # each use of it is a copy a transform makes, on the definition's line
        "definition": ".. |pic| image:: ../secret-two.png",
    }[cell]
    below = "|pic|" if cell == "definition" else ".. |pic| image:: ../secret-two.png"
    row = f"| {'.. leak::':38} | {own:38} |\n| {'   :text: .. image:: ../secret-one.png':38} | {'':38} |\n"
    rule = f"+{'-' * 40}+{'-' * 40}+\n"
    page = _page(f"{rule}{row}{rule}\n{below}\n")
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert len(findings(app)) == 1
    assert published(app) == {"secret-two.png"}


LATE = """\
from docutils import nodes
from docutils.parsers.rst import Directive
from sphinx.transforms import SphinxTransform

class late(nodes.Element):
    pass

class Late(Directive):
    required_arguments = 1

    def run(self):
        node = late(pic=self.arguments[0])
        node.source, node.line = self.state_machine.get_source_and_line(self.lineno)
        return [node]

class Draw(SphinxTransform):
    default_priority = PRIORITY

    def apply(self, **kwargs):
        for node in list(self.document.findall(late)):
            picture = nodes.image(uri=node["pic"])
            picture.source, picture.line = node.source, node.line
            node.replace_self(picture)

def setup(app):
    app.add_directive("late", Late)
    app.add_transform(Draw)
"""


def _late(priority: int) -> str:
    return LATE.replace("PRIORITY", str(priority))


class Drop(Directive):
    """Takes the node before it from the page."""

    def run(self) -> list[nodes.Node]:
        machine: Any = self.state_machine
        machine.node.children.pop()
        return []


@pytest.mark.parametrize("own", ["Own.\n\n", "One.\n\nOwn.\n\n"])
def test_output_after_a_directive_that_takes_a_node_of_the_page_is_judged(
    make_app: MakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, own: str
) -> None:
    """What output added is known by the nodes, not by their number."""
    monkeypatch.setitem(directives._directives, "drop", Drop)  # type: ignore[attr-defined]
    use = ".. leak::\n   :text: .. drop::~~.. image:: ../secret-one.png~~Text.\n\n"
    app = _build(make_app, tmp_path, {"index.rst": _page(f"{own}{use}After.\n")})
    assert published(app) == set()
    assert len(findings(app)) == 1
    text = app.env.get_doctree("index").astext()
    assert "Own." not in text
    assert ["One." in text, "Text." in text, "After." in text] == [
        "One." in own,
        True,
        True,
    ]
    assert text.count("Text.") == 1


@pytest.mark.parametrize("priority", [1, 8, 400])
def test_a_picture_a_transform_makes_of_output_is_judged(
    make_app: MakeApp, tmp_path: Path, priority: int
) -> None:
    """A directive may return a node that a transform turns into a picture once the page is
    parsed: the page is judged again before Sphinx collects its files, and before that ahead
    of the transform of Sphinx (10) that sets the line of every picture to 0."""
    page = _page(
        ".. leak::\n   :text: .. late:: ../secret-one.png\n\n.. late:: ../secret-two.png\n"
    )
    md = "# M\n\n```{leak-md}\n:text: ':::{late} ../secret-three.png'\n```\n"
    try:
        app = _build(
            make_app,
            tmp_path,
            {"late_picture.py": _late(priority), "index.rst": page, "m.md": md},
            conf=LOCAL.format(name="late_picture")
            + "myst_enable_extensions = ['colon_fence']\n",
        )
    finally:
        sys.modules.pop("late_picture", None)
    assert published(app) == {"secret-two.png"}
    # and before that: a collector registers the pictures of the page for every builder
    assert set(app.env.images) == {"../secret-two.png"}
    assert len(findings(app)) == 2


def test_a_picture_a_transform_makes_where_the_page_has_its_own(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """In the row of a use a transform's picture has the use's line, and is judged: only what
    the page held once it was parsed is known to be the page's."""
    rule = f"+{'-' * 40}+{'-' * 40}+\n"
    cells = [".. leak::", "   :text: .. late:: ../secret-one.png"]
    own = [".. image:: ../secret-two.png", ""]
    row = "".join(f"| {a:38} | {b:38} |\n" for a, b in zip(cells, own, strict=True))
    try:
        app = _build(
            make_app,
            tmp_path,
            {"late_picture.py": _late(400), "index.rst": _page(f"{rule}{row}{rule}")},
            conf=LOCAL.format(name="late_picture"),
        )
    finally:
        sys.modules.pop("late_picture", None)
    assert published(app) == {"secret-two.png"}
    assert len(findings(app)) == 1


# --- the text the page's author wrote -------------------------------------------------


def test_a_target_in_the_authored_text_is_the_authors(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = _page(
        ".. emit::\n\n   .. image:: ../secret-one.png\n\n"
        "   :download:`x <../secret-four.txt>`\n\n"
        ".. ub-template::\n\n   {% for n in ['../secret-two.png'] %}\n"
        "   .. image:: {{ n }}\n   {% endfor %}\n"
    )
    md = "# M\n\n```{ub-template}\n![x](../secret-three.png) [x](../secret-five.txt#part)\n```\n"
    app = _build(make_app, tmp_path, {"index.rst": page, "m.md": md})
    assert findings(app) == []
    assert {n for n in published(app) if n.startswith("secret")} == {
        "secret-one.png",
        "secret-two.png",
        "secret-three.png",
        "secret-four.txt",
        "secret-five.txt",
    }


@pytest.mark.parametrize(
    "use",
    [
        pytest.param(
            ".. ub-template::\n\n   {% set p = '../secret-one.png.bak' %}\n"
            "   .. image:: {{ p | replace('.bak', '') }}\n",
            id="part-of-a-longer-path",
        ),
        pytest.param(
            '.. ub-template::\n   :ctx: {"p": "secret-one"}\n\n'
            "   .. image:: ../{{ p }}.png\n",
            id="assembled",
        ),
        pytest.param(
            '.. ub-template::\n   :ctx: {"p": "../secret-one.png"}\n\n'
            "   .. image:: {{ p }}\n",
            id="ctx",
        ),
        pytest.param(".. named:: ../secret-one.png\n", id="argument"),
        pytest.param(".. ub-template::\n   :file: pic.rst.j2\n", id="template-file"),
        pytest.param(
            ".. emit::\n\n   A picture: ../secret-one.png\n\n"
            ".. ub-template::\n   :file: pic.rst.j2\n",
            id="another-use",
        ),
    ],
)
def test_a_target_the_author_did_not_write_whole_is_refused(
    make_app: MakeApp, tmp_path: Path, use: str
) -> None:
    app = _build(
        make_app,
        tmp_path,
        {"index.rst": _page(use), "pic.rst.j2": ".. image:: ../secret-one.png\n"},
    )
    assert published(app) == set()
    assert len(findings(app)) == 1


@pytest.mark.parametrize(
    ("name", "directive", "body", "allowed"),
    [
        ("index.md", "ub-template", "[x](../secret%20six.txt)", False),
        ("index.md", "ub-template", "[x](<../secret six.txt>)", True),
        (
            "index.md",
            "ub-template",
            "[x](../secret%20six.txt) {# ../secret six.txt #}",
            True,
        ),
        ("index.rst", "ub-template", ".. image:: ../secret\\ six.txt", False),
        (
            "index.rst",
            "ub-template",
            "{# ../secret six.txt #}.. image:: ../secret\\ six.txt",
            True,
        ),
        ("index.rst", "emit", ":download:`x <../secret six.txt>`", True),
    ],
)
def test_the_author_writes_the_target_as_the_page_reads_it(
    make_app: MakeApp,
    tmp_path: Path,
    name: str,
    directive: str,
    body: str,
    allowed: bool,
) -> None:
    """The text is searched for the target as the node holds it (§7.10): a path the markup
    rewrites does not stand there, unless it is written plainly as well."""
    _write(tmp_path, {"secret six.txt": "harmless six\n"})
    md = f"# M\n\n```{{{directive}}}\n{body}\n```\n"
    page = md if name == "index.md" else _page(f".. {directive}::\n\n   {body}\n")
    app = _build(make_app, tmp_path, {name: page})
    assert bool(published(app)) == allowed, build_warnings(app)
    assert len(findings(app)) == (not allowed)


def test_a_myst_substitution_of_the_page_is_the_pages(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = (
        "---\nmyst:\n  substitutions:\n    pic: '![x](../secret-one.png)'\n---\n\n"
        "# Case\n\n```{ub-template}\n:file: sub.md.j2\n```\n"
    )
    template = '{{ "{{ pic }}" }} ![y](../secret-two.png)\n'
    app = _build(
        make_app,
        tmp_path,
        {"index.md": page, "sub.md.j2": template},
        conf="myst_enable_extensions = ['substitution']\n",
    )
    assert published(app) == {"secret-one.png"}
    assert len(findings(app)) == 1


def test_a_substitution_of_the_project_is_the_projects(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """``myst_substitutions``, in Markdown output of a reStructuredText page."""
    page = _page(".. leak-md::\n   :text: {{ pic }}\n")
    app = _build(
        make_app,
        tmp_path,
        {"index.rst": page},
        conf="myst_enable_extensions = ['substitution']\n"
        "myst_substitutions = {'pic': '![x](../secret-one.png)'}\n",
    )
    assert published(app) == {"secret-one.png"}
    assert findings(app) == []


def test_an_image_of_markdown_included_with_relative_images(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """MyST rewrites the path of an image of the included file for the page, and that is what
    the node holds: the author's own is allowed, however it is spelled. One from data is
    judged, and so is a download of a path the text only mentions."""
    use = (
        "```{ub-template} d\n![a](assets/logo.png) ![b](./assets/../assets/more.png)"
        " ![c]({{ pic }})\n{# secret-four.txt #}\n"
        "{% raw %}{download}{% endraw %}`{{ doc }}`\n```\n"
    )
    _write(
        tmp_path,
        {"README.md": use, "assets/logo.png": "logo\n", "assets/more.png": "more\n"},
    )
    page = "# Case\n\n```{include} ../README.md\n:relative-images:\n```\n"
    config = (
        CONFIG + "[parse.template_contexts.d]\n"
        "pic = 'secret-two.png'\ndoc = '../secret-four.txt'\n"
    )
    app = _build(make_app, tmp_path, {"index.md": page, "ubproject.toml": config})
    assert published(app) == {"logo.png", "more.png"}, build_warnings(app)
    assert [re.findall("secret-[a-z]+", w) for w in findings(app)] == [
        ["secret-two"],
        ["secret-four"],
    ]


def test_a_finding_names_the_target_as_written(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = _page(".. leak::\n   :text: .. image:: img/.././../secret-one.png\n")
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert len(findings(app)) == 1
    assert "'img/.././../secret-one.png'" in findings(app)[0]


def test_a_link_that_holds_more_than_the_image_stays(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = "# Case\n\n```{leak-md}\n:text: '[words ![x](../secret-one.png)](https://example.com)'\n```\n"
    app = _build(make_app, tmp_path, {"index.md": page})
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert re.search(r'<a [^>]*href="https://example.com"[^>]*>words', html)
    assert len(findings(app)) == 1


# --- the page's root ------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="file symlinks need elevated rights there")
def test_a_staged_tree_keeps_its_pictures(make_app: MakeApp, tmp_path: Path) -> None:
    """Every file of the tree is a link into a cache (a build system's staging): the project
    placed them, so ``../img/a.png`` from a page in a folder is inside, wherever the
    file's real path is. ``link/../x`` is beside the link's target, and is not."""
    cache = tmp_path / "cache"
    _write(cache, {"img/a.png": "a\n", "deep/b.png": "b\n", "secret-six.png": "s\n"})
    docs = tmp_path / "docs"
    (docs / "img").mkdir(parents=True)
    (docs / "img" / "a.png").symlink_to(cache / "img" / "a.png")
    (docs / "linked").symlink_to(cache / "deep")
    text = (
        ".. image:: ../img/a.png~~.. image:: ../linked/b.png~~"
        ".. image:: ../linked/../secret-six.png"
    )
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(".. toctree::\n\n   sub/page\n"),
            "sub/page.rst": _page(f".. leak::\n   :text: {text}\n"),
        },
    )
    assert published(app) == {"a.png", "b.png"}
    assert len(findings(app)) == 1


@pytest.mark.skipif(os.name == "nt", reason="file symlinks need elevated rights there")
def test_a_page_that_is_a_link_counts_from_where_it_is_listed(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = _page(".. leak::\n   :text: .. image:: ../own.png\n")
    _write(tmp_path, {"cache/deep/er/page.rst": page})
    (tmp_path / "docs" / "sub").mkdir(parents=True)
    (tmp_path / "docs" / "sub" / "page.rst").symlink_to(
        tmp_path / "cache" / "deep" / "er" / "page.rst"
    )
    index = _page(".. toctree::\n\n   sub/page\n")
    app = _build(make_app, tmp_path, {"index.rst": index})
    assert published(app) == {"own.png"}
    assert findings(app) == []


MOUNT = """
[[source.mounts]]
dir = "../bundle"
mount_at = "m"
path_check = "off"
path_check_allow = ["_static/logo.png", "../gen/"]
"""
MOUNTED = (
    ".. image:: beside.png~~.. image:: ../pics/up.png~~.. image:: /_static/logo.png~~"
    ".. image:: ../../gen/api/gen.png~~.. image:: /_static/other.png~~"
    ".. image:: ../../docs/own.png~~.. image:: ../../secret-one.png"
)


def _mounted(make_app: MakeApp, tmp_path: Path, mount: str = MOUNT) -> SphinxTestApp:
    _write(
        tmp_path,
        {
            "bundle/sub/page.rst": _page(f".. leak::\n   :text: {MOUNTED}\n"),
            "bundle/sub/beside.png": "beside\n",
            "bundle/pics/up.png": "up\n",
            "gen/api/gen.png": "gen\n",
        },
    )
    return _build(
        make_app,
        tmp_path,
        {
            "ubproject.toml": CONFIG + mount,
            "index.rst": _page(".. toctree::\n\n   m/sub/page\n   sub/host\n"),
            "sub/host.rst": _page(
                ".. leak::\n   :text: .. image:: ../img/deep.png\n", "Host"
            ),
            "_static/logo.png": "logo\n",
            "_static/other.png": "other\n",
        },
        conf="extensions = [*extensions, 'sphinx_mounts']\n",
    )


def test_a_mounted_page_has_the_roots_of_its_mount(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """The mount's folder and what ``path_check_allow`` adds; the host's other files are
    outside, and the message names the key."""
    app = _mounted(make_app, tmp_path)
    # ``deep.png`` is a HOST page's, whose root is the source directory all the same
    names = {"beside.png", "up.png", "logo.png", "gen.png", "deep.png"}
    assert published(app) == names
    found = findings(app)
    assert len(found) == 3, found
    assert all("path_check_allow" in message for message in found)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need elevated rights there")
def test_a_mount_declared_through_a_link_to_the_workspace(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """The mount's ``dir`` is spelled through a link and the allowed folder is not (Sphinx
    resolves the source directory): one place in two spellings."""
    other = tmp_path.parent / f"{tmp_path.name}-link"
    other.symlink_to(tmp_path, target_is_directory=True)
    mount = MOUNT.replace("../bundle", (other / "bundle").as_posix())
    app = _mounted(make_app, tmp_path, mount)
    assert "gen.png" in published(app)
    assert len(findings(app)) == 3


@pytest.mark.parametrize("gone", ["function", "module"])
def test_an_older_sphinx_mounts_gives_the_pages_folder(
    make_app: MakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    """A sphinx-mounts without ``document_roots`` (0.5.0 has no ``api`` at all): a page
    outside the source directory has the folder it is in as its root."""
    import_module("sphinx_mounts")  # whose own import of ``api`` 0.5.0 does not have
    if gone == "function":
        monkeypatch.delattr(import_module("sphinx_mounts.api"), "document_roots")
    else:
        monkeypatch.setitem(sys.modules, "sphinx_mounts.api", None)
    app = _mounted(make_app, tmp_path)
    assert published(app) == {"beside.png", "deep.png"}
    assert len(findings(app)) == 6


def test_sphinx_mounts_is_optional(
    make_app: MakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A project that does not load it never imports it."""
    for name in [n for n in sys.modules if n.split(".")[0] == "sphinx_mounts"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "sphinx_mounts", None)
    page = _page(
        ".. leak::\n   :text: .. image:: own.png~~.. image:: ../secret-one.png\n"
    )
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert published(app) == {"own.png"}
    assert len(findings(app)) == 1


def test_the_page_decides_not_the_included_file(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """Sphinx counts a target from the page, also in text the page includes, and each
    copy of the included text is judged."""
    part = ".. leak::\n   :text: .. image:: ../own.png~~.. image:: own.png\n"
    page = _page(".. include:: sub/part.txt\n\n.. include:: sub/part.txt\n")
    app = _build(make_app, tmp_path, {"index.rst": page, "sub/part.txt": part})
    assert published(app) == {"own.png"}
    assert len(findings(app)) == 2


# --- video, which registers its file while it runs ------------------------------------

VIDEO = """\
from docutils.parsers.rst import directives
from sphinx.util.docutils import SphinxDirective

class Video(SphinxDirective):
    required_arguments = 1
    optional_arguments = 1
    option_spec = {"poster": directives.unchanged}

    def run(self):
        for name in self.arguments:
            rel, _ = self.env.relfn2path(name, self.env.docname)
            self.env.images.add_file(self.env.docname, rel)
        return []

def setup(app):
    app.add_directive("video", Video)
"""
VIDEO_CONFIG = """
[parse.directive_presets.clip]
base = "video"
argument = "../secret-one.png"

[parse.directive_presets.posted]
base = "video"
options = { poster = "../secret-one.png" }
"""


def _video(make_app: MakeApp, tmp_path: Path, use: str) -> SphinxTestApp:
    try:
        return _build(
            make_app,
            tmp_path,
            {
                "fake_video.py": VIDEO,
                "ubproject.toml": CONFIG + VIDEO_CONFIG,
                "index.rst": _page(use),
            },
            conf=LOCAL.format(name="fake_video"),
        )
    finally:
        sys.modules.pop("fake_video", None)


@pytest.mark.parametrize(
    ("text", "names", "refused"),
    [
        (".. video:: own.png", {"own.png"}, 0),
        (".. video:: own.png /img/deep.png", {"own.png", "img/deep.png"}, 0),
        (".. video:: ../secret-one.png", set(), 1),
        (".. video:: own.png ../secret-one.png", set(), 1),
        (".. video:: ../secret-one.png ../secret-two.png", set(), 2),
        (".. Video:: ../secret-one.png", set(), 1),
        (".. video:: own.png~   :poster: data:image/../../../x", {"own.png"}, 0),
        (".. video:: own.png~   :poster: ../secret-one.png", set(), 1),
        (".. video:: own.png~   :poster: https://example.com/../x", {"own.png"}, 0),
        # a preset is judged as its base, written with the preset's values (§7.10)
        (".. clip::", set(), 1),
        (".. clip:: own.png", {"own.png"}, 0),
        (".. posted:: own.png", set(), 1),
        (".. posted:: own.png~   :poster: own.png", {"own.png"}, 0),
    ],
)
def test_a_video_is_judged_before_it_runs(
    make_app: MakeApp, tmp_path: Path, text: str, names: set[str], refused: int
) -> None:
    """sphinxcontrib-video notes its file inside ``run()``, so its node comes too late; the
    stand-in here does what it does."""
    app = _video(make_app, tmp_path, f".. leak::\n   :text: {text}\n")
    assert len(findings(app)) == refused, build_warnings(app)
    assert set(app.env.images) == names


def test_a_video_the_page_wrote_is_the_pages(make_app: MakeApp, tmp_path: Path) -> None:
    use = (
        ".. video:: ../secret-one.png\n\n.. emit::\n\n   .. video:: ../secret-two.png\n"
    )
    app = _video(make_app, tmp_path, use)
    assert findings(app) == []
    assert set(app.env.images) == {"../secret-one.png", "../secret-two.png"}


def test_a_substitution_in_markdown_included_with_relative_images(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """MyST rewrites the path in a substitution too, by the folder of the included file."""
    use = '```{ub-template}\n{{ "{{ logo }}" }}\n```\n'
    _write(tmp_path, {"README.md": use, "assets/logo.png": "logo\n"})
    page = "# Case\n\n```{include} ../README.md\n:relative-images:\n```\n"
    app = _build(
        make_app,
        tmp_path,
        {"index.md": page},
        conf="myst_enable_extensions = ['substitution']\n"
        "myst_substitutions = {'logo': '![x](assets/logo.png)'}\n",
    )
    assert published(app) == {"logo.png"}, build_warnings(app)
    assert build_warnings(app) == []
