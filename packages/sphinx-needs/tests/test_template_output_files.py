"""A need template's output that names a file outside the page's root: reported, and still
published until 10.0.

A project ``docs`` beside the files ``secret-*``. Each case is judged by the finding
(``needs.template_output_reads_file``) AND by the published files: what a build copies to
``_images`` or ``_downloads``. The rule itself, target by target, is
``test_template_output_targets.py``'s.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp

from sphinx_needs import _template_output_files
from sphinx_needs_testkit import build_warnings

CODE = "needs.template_output_reads_file"

CONF = """\
extensions = ["sphinx_needs", "myst_parser"]
exclude_patterns = ["frag*"]
needs_fields = {
    "pic": {"schema": {"type": "string"}, "nullable": True},
    "pic2": {"schema": {"type": "string"}, "nullable": True},
}
"""

#: Every construct that names a file to publish, printing the field ``pic``.
CONSTRUCTS = {
    ("rst", "image"): ".. image:: {{ pic }}",
    ("rst", "figure"): ".. figure:: {{ pic }}\n\n   A caption.",
    ("rst", "download"): ":download:`x <{{ pic }}>`",
    ("md", "image"): "![x]({{ pic }})",
    ("md", "figure"): ":::{figure} {{ pic }}\nA caption.\n:::",
    ("md", "download"): "{download}`x <{{ pic }}>`",
    ("md", "link"): "[x]({{ pic }})",
}
OPTIONS = ("template", "pre_template", "post_template", "jinja_content")

TEMPLATES = {
    "needs_templates/img.need": ".. image:: {{ pic }}\n",
    "needs_templates/two.need": ".. image:: {{ pic }}\n\n.. image:: {{ pic2 }}\n",
    "needs_templates/body.need": "{{ content }}\n",
    "needs_templates/both.need": ".. image:: {{ pic }}\n\n{{ content }}\n",
}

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
    outside = ("one.png", "two.png", "three.txt", "one.png.bak")
    _write(tmp_path, {f"secret-{name}": f"harmless {name}\n" for name in outside})
    docs = tmp_path / "docs"
    own = {"own.png": "own\n", "own.txt": "own\n", "img/deep.png": "own\n"}
    _write(docs, {"conf.py": CONF + conf, **TEMPLATES, **own, **files})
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
    return [
        w for w in build_warnings(app) if f"[{CODE}]" in w or "sphinx-needs 10.0" in w
    ]


def _page(body: str, title: str = "Case") -> str:
    return f"{title}\n{'=' * len(title)}\n\n{body}"


def _need(need_id: str = "REQ_1", *, body: str = "Body.", **options: str) -> str:
    """A need of a reStructuredText page."""
    lines = [".. req:: T", f"   :id: {need_id}"]
    lines += [f"   :{key}: {value}".rstrip() for key, value in options.items()]
    lines += ["", *(f"   {line}".rstrip() for line in body.splitlines()), ""]
    return "\n".join(lines)


# --- what is reported, and is published all the same ----------------------------------


@pytest.mark.parametrize("option", OPTIONS)
@pytest.mark.parametrize(("markup", "construct"), list(CONSTRUCTS))
@pytest.mark.parametrize("inside", [False, True], ids=["outside", "inside"])
def test_a_file_a_field_names(
    make_app: MakeApp,
    tmp_path: Path,
    option: str,
    markup: str,
    construct: str,
    inside: bool,
) -> None:
    """Outside the source directory: one warning, at the need; inside it: none. The file is
    published in both cases, and the page draws what it drew."""
    text = CONSTRUCTS[markup, construct]
    name = "own.png" if inside else "../secret-one.png"
    options = {"id": "REQ_1", "pic": name, option: "tpl"}
    body = "Body."
    if option == "jinja_content":
        options[option], body = "true", text
    if markup == "rst":
        del options["id"]
        page = _page(_need(body=body, **options))
        line = 4
    else:
        fields = "\n".join(f":{key}: {value}" for key, value in options.items())
        page = f"# Case\n\n::::{{req}} T\n{fields}\n\n{body}\n::::\n"
        line = 3
    app = _build(
        make_app,
        tmp_path,
        {f"index.{markup}": page, "needs_templates/tpl.need": text + "\n"},
        conf='myst_enable_extensions = ["colon_fence"]\n',
    )
    file = name.rpartition("/")[2]
    assert published(app) == {file}, build_warnings(app)
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert file in html
    if inside:
        assert build_warnings(app) == []
        return
    (found,) = findings(app)
    assert build_warnings(app) == [found]
    assert found.startswith(f"<srcdir>/index.{markup}:{line}: WARNING: ")
    assert "'../secret-one.png'" in found
    assert "'REQ_1'" in found
    named = "jinja_content" if option == "jinja_content" else f"{option} 'tpl'"
    assert f"The {named} of need" in found


def test_the_message_says_what_happens_and_the_ways_out(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = _page(_need(template="img", pic="img/.././../secret-one.png"))
    (found,) = findings(_build(make_app, tmp_path, {"index.rst": page}))
    assert "'img/.././../secret-one.png'" in found, "the target as written"
    for words in (
        "outside the source directory",
        "sphinx-needs 10.0 would not publish it",
        "move the file into the source directory",
        "link it there and name it without a '..'",
        "write the target in the need's body",
    ):
        assert words in found
    assert "path_check_allow" not in found


def test_the_code_can_be_suppressed(make_app: MakeApp, tmp_path: Path) -> None:
    page = _page(_need(template="img", pic="../secret-one.png"))
    app = _build(
        make_app,
        tmp_path,
        {"index.rst": page},
        conf=f"suppress_warnings = ['{CODE}']\n",
    )
    assert build_warnings(app) == []
    assert published(app) == {"secret-one.png"}


def test_one_warning_per_target_and_need(make_app: MakeApp, tmp_path: Path) -> None:
    """Whatever prints it, and however often; the templates that do are named."""
    options = {
        "pre_template": "two",
        "post_template": "img",
        "pic": "../secret-one.png",
        "pic2": "../secret-two.png",
    }
    page = _page(_need("REQ_1", **options) + "\n" + _need("REQ_2", **options))
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert published(app) == {"secret-one.png", "secret-two.png"}
    found = findings(app)
    assert build_warnings(app) == found
    assert [
        (need, target)
        for message in found
        for need in re.findall("REQ_.", message)
        for target in re.findall(r"secret-\w+", message)
    ] == [
        (need, target)
        for need in ("REQ_1", "REQ_2")
        for target in ("secret-one", "secret-two")
    ]
    assert (
        found[0]
        .partition("WARNING: ")[2]
        .startswith(
            "The pre_template 'two' and the post_template 'img' of need 'REQ_1' name the file "
        )
    )
    assert "The pre_template 'two' of need 'REQ_1' names the file " in found[1]


def test_one_template_that_writes_a_target_twice_is_named_once(
    make_app: MakeApp, tmp_path: Path
) -> None:
    target = "../secret-one.png"
    page = _page(_need(pre_template="two", pic=target, pic2=target))
    (found,) = findings(_build(make_app, tmp_path, {"index.rst": page}))
    assert found.count("pre_template") == 1


def test_a_target_counts_from_the_page_being_read(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """As Sphinx counts it, whatever document an extension says its need is of."""
    extension = """
from docutils.parsers.rst import Directive
from sphinx_needs.api import add_need


class Other(Directive):
    required_arguments = 1

    def run(self):
        env = self.state.document.settings.env
        return add_need(
            env.app, self.state, "index", self.lineno, "req", "T", id="REQ_1",
            template="img", pic=self.arguments[0],
        )


def setup(app):
    app.add_directive("other", Other)
"""
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(".. toctree::\n\n   sub/page\n"),
            "sub/page.rst": _page(".. other:: ../own.png\n"),
        },
        conf=extension,
    )
    assert published(app) == {"own.png"}
    assert findings(app) == []


def test_what_names_no_file_or_one_inside(make_app: MakeApp, tmp_path: Path) -> None:
    text = (
        ".. image:: /img/deep.png\n\n.. image:: ../own.png\n"
        "   :target: ../secret-one.png\n\n.. image:: data:image/png;base64,AAAA\n\n"
        ".. image:: https://example.com/../../a.png\n\n:download:`x </own.txt>`\n"
    )
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(".. toctree::\n\n   sub/page\n"),
            "sub/page.rst": _page(_need(template="tpl")),
            "needs_templates/tpl.need": text,
        },
    )
    assert published(app) == {"own.png", "own.txt", "deep.png"}
    assert findings(app) == []


def test_a_picture_under_a_heading_of_pre_output(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A heading there opens a section: the picture in it is output like any."""
    text = "Heading\n-------\n\n.. image:: {{ pic }}\n"
    page = _page(_need(pre_template="tpl", pic="../secret-one.png"))
    app = _build(
        make_app, tmp_path, {"index.rst": page, "needs_templates/tpl.need": text}
    )
    assert published(app) == {"secret-one.png"}
    assert len(findings(app)) == 1


def test_a_substitution_is_judged_where_it_is_defined(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """One the page defines is its author's; one the output defines is output."""
    text = "|page| |mine|\n\n.. |mine| image:: ../secret-two.png\n"
    page = _page(".. |page| image:: ../secret-one.png\n\n" + _need(template="tpl"))
    app = _build(
        make_app, tmp_path, {"index.rst": page, "needs_templates/tpl.need": text}
    )
    assert published(app) == {"secret-one.png", "secret-two.png"}
    (found,) = findings(app)
    assert "secret-two" in found


def test_an_included_need_is_reported_where_it_is_written(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """As every need-template warning is; the target counts from the PAGE's folder."""
    fragment = "Text.\n\n" + _need(template="img", pic="../own.png")
    fragment += "\n" + _need("REQ_2", template="img", pic="../../secret-one.png")
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(".. toctree::\n\n   sub/page\n"),
            "sub/page.rst": _page(".. include:: /frag.rst\n"),
            "frag.rst": fragment,
        },
    )
    assert published(app) == {"own.png", "secret-one.png"}
    (found,) = findings(app)
    assert found.startswith("<srcdir>/frag.rst:10: WARNING: ")


# --- what the author of the need wrote ------------------------------------------------

IMAGE = ".. image:: ../secret-one.png"


@pytest.mark.parametrize(
    ("need", "count"),
    [
        pytest.param(_need(template="body", body=IMAGE), 0, id="in-the-body"),
        pytest.param(
            _need(template="both", pic="../secret-one.png", body=IMAGE), 0, id="in-both"
        ),
        pytest.param(
            _need(pre_template="img", pic="../secret-one.png", body=f".. {IMAGE[3:]}"),
            0,
            id="in-the-body-and-printed-before-it",
        ),
        pytest.param(
            _need(template="img", pic="../secret-one.png"), 1, id="in-a-field-alone"
        ),
        pytest.param(
            _need(
                template="both",
                pic="../secret-one.png",
                body=".. image:: ../secret-one.png.bak",
            ),
            1,
            id="as-a-part-of-a-longer-path",
        ),
        pytest.param(_need(jinja_content="true", body=IMAGE), 0, id="jinja-literal"),
        pytest.param(
            _need(
                jinja_content="true",
                pic="../secret-one.png",
                body=".. image:: {{ pic }}",
            ),
            1,
            id="jinja-of-a-field",
        ),
        pytest.param(_need(body=IMAGE), 0, id="no-template"),
        pytest.param(
            _need(post_template="img", pic="own.png", body=IMAGE), 0, id="post"
        ),
    ],
)
def test_the_authors_own_targets(
    make_app: MakeApp, tmp_path: Path, need: str, count: int
) -> None:
    """A target that stands whole in the need's body, as it is written, is the author's."""
    app = _build(make_app, tmp_path, {"index.rst": _page(need)})
    assert "secret-one.png" in published(app)
    assert len(findings(app)) == count, build_warnings(app)


def _md(need_id: str, body: str, **options: str) -> str:
    """A need of a MyST page."""
    fields = "\n".join(f":{k}: {v}" for k, v in {"id": need_id, **options}.items())
    return f"````{{req}} T\n{fields}\n\n{body}\n````\n"


@pytest.mark.parametrize("by", ["project", "page"])
@pytest.mark.parametrize("option", ["template", "pre_template", "jinja_content"])
def test_a_myst_substitution_is_text_its_author_wrote(
    make_app: MakeApp, tmp_path: Path, by: str, option: str
) -> None:
    """The page's or the project's, as a reStructuredText substitution of the page is; a
    path that stands in none of them is a field's all the same."""
    logo = "![x](../secret-one.png)"
    front = f"---\nmyst:\n  substitutions:\n    logo: '{logo}'\n---\n\n"
    text = "{{ content }}\n\n[y]({{ pic }})\n"
    body, value = "{{ logo }}", "tpl"
    if option == "jinja_content":
        body, value = '{{ "{{ logo }}" }}\n\n[y]({{ pic }})', "true"
    page = "# Case\n\n" + _md(
        "REQ_1", body, pic="../secret-three.txt", **{option: value}
    )
    app = _build(
        make_app,
        tmp_path,
        {
            "index.md": page if by == "project" else front + page,
            "needs_templates/tpl.need": text,
        },
        conf='myst_enable_extensions = ["substitution"]\n'
        + (f"myst_substitutions = {{'logo': {logo!r}}}\n" if by == "project" else ""),
    )
    assert published(app) == {"secret-one.png", "secret-three.txt"}, build_warnings(app)
    (found,) = findings(app)
    assert "'../secret-three.txt'" in found


def test_a_myst_substitution_that_is_no_string(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """A number is no path, and a path in a list is one its author wrote."""
    page = "# Case\n\n" + _md("REQ_1", "{{ n }} {{ logos[0] }}", template="body")
    app = _build(
        make_app,
        tmp_path,
        {"index.md": page},
        conf='myst_enable_extensions = ["substitution"]\n'
        "myst_substitutions = {'n': 5, 'logos': ['![x](../secret-one.png)']}\n",
    )
    assert published(app) == {"secret-one.png"}, build_warnings(app)
    assert build_warnings(app) == []


def test_a_myst_substitution_in_markdown_included_with_relative_images(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """MyST rewrites the path in a substitution too, by the folder of the included file."""
    _write(
        tmp_path,
        {
            "README.md": _md("REQ_1", "{{ logo }}", template="body"),
            "assets/logo.png": "logo\n",
        },
    )
    page = "# Case\n\n```{include} ../README.md\n:relative-images:\n```\n"
    app = _build(
        make_app,
        tmp_path,
        {"index.md": page},
        conf='myst_enable_extensions = ["substitution"]\n'
        "myst_substitutions = {'logo': '![x](assets/logo.png)'}\n",
    )
    assert published(app) == {"logo.png"}, build_warnings(app)
    assert build_warnings(app) == []


def test_a_myst_substitution_is_none_of_a_restructuredtext_page(
    make_app: MakeApp, tmp_path: Path
) -> None:
    page = _page(_need(template="img", pic="../secret-one.png"))
    conf = "myst_substitutions = {'logo': '![x](../secret-one.png)'}\n"
    app = _build(make_app, tmp_path, {"index.rst": page}, conf=conf)
    assert len(findings(app)) == 1


@pytest.mark.parametrize("option", ["template", "post_template"])
def test_an_image_of_markdown_included_with_relative_images(
    make_app: MakeApp, tmp_path: Path, option: str
) -> None:
    """MyST rewrites the path of an image of the included file for the page, and that is what
    the node holds: the author's own is allowed, however it is spelled. A field's is judged,
    and so is a download of a path the body only mentions."""
    body = "![a](assets/logo.png) ![b](./assets/../assets/more.png) secret-three.txt"
    text = "{{ content }}\n\n![c]({{ pic }}) {download}`../secret-three.txt`\n"
    need = _md("REQ_1", body, pic="secret-two.png", **{option: "tpl"})
    _write(
        tmp_path,
        {
            "README.md": need,
            "assets/logo.png": "logo\n",
            "assets/more.png": "more\n",
        },
    )
    page = "# Case\n\n```{include} ../README.md\n:relative-images:\n```\n"
    app = _build(
        make_app, tmp_path, {"index.md": page, "needs_templates/tpl.need": text}
    )
    names = {"logo.png", "more.png", "secret-two.png", "secret-three.txt"}
    assert published(app) == names, build_warnings(app)
    assert [re.findall("secret-[a-z]+", w) for w in findings(app)] == [
        ["secret-two"],
        ["secret-three"],
    ]


# --- a need in a need -------------------------------------------------------------------
#
# Each need judges what ITS templates wrote against ITS body, and names itself. The need
# around it skips what was reported, and judges what was allowed again, by its own body: it
# may be its template that wrote the inner need's.


def _spec(need_id: str, body: str, *options: str) -> str:
    """A need of a template's text."""
    lines = [
        ".. spec:: Nested",
        f"   :id: {need_id}",
        *(f"   {o}" for o in options),
        "",
    ]
    return "\n".join([*lines, *(f"   {line}" for line in body.splitlines()), ""])


def _by(app: SphinxTestApp) -> list[tuple[str, str]]:
    """Each finding, as the need and the template it names."""
    found = findings(app)
    assert build_warnings(app) == found
    pattern = re.compile(r"The \w+ '(\w+)' of need '(\w+)' names")
    return sorted((m[2], m[1]) for w in found if (m := pattern.search(w)))


FIELD = ":pic: ../secret-one.png"


@pytest.mark.parametrize(
    ("template", "outer", "expected"),
    [
        pytest.param(
            _spec("SPEC_1", IMAGE),
            "Body.",
            [("REQ_1", "nest")],
            id="its-body-is-output",
        ),
        pytest.param(
            _spec("SPEC_1", "{{ content }}"), IMAGE, [], id="its-body-is-the-outer-body"
        ),
        pytest.param(
            _spec("SPEC_1", "B", ":template: img", FIELD),
            "Body.",
            [("SPEC_1", "img")],
            id="its-own-template",
        ),
        pytest.param(
            _spec(
                "SPEC_1",
                _spec("SPEC_2", "B", ":template: img", FIELD),
                ":template: body",
            ),
            "Body.",
            [("SPEC_2", "img")],
            id="its-own-template-three-deep",
        ),
        pytest.param(
            _spec("SPEC_1", IMAGE, ":pre_template: body", ":post_template: body"),
            "Body.",
            [("REQ_1", "nest")],
            id="its-own-template-prints-its-body",
        ),
        pytest.param(
            _spec("SPEC_1", ".. image:: {{ pic }}", ":template: body"),
            "Body.",
            [("REQ_1", "nest")],
            id="its-body-is-data-its-template-prints",
        ),
        pytest.param(
            _spec(
                "SPEC_1",
                _spec("SPEC_2", ".. image:: {{ pic }}", ":template: body"),
                ":template: body",
            ),
            "Body.",
            [("REQ_1", "nest")],
            id="the-same-three-deep",
        ),
        pytest.param(
            _spec("SPEC_1", "B", ":pre_template: img", FIELD) + "\n" + IMAGE + "\n",
            "Body.",
            [("REQ_1", "nest"), ("SPEC_1", "img")],
            id="both-of-them",
        ),
        pytest.param(
            _spec("SPEC_1", IMAGE, ":template: body") + "\n" + IMAGE + "\n",
            "Body.",
            [("REQ_1", "nest")],
            id="the-outer-writes-what-the-inner-body-holds",
        ),
    ],
)
@pytest.mark.parametrize("option", ["template", "post_template"])
def test_a_need_in_the_output(
    make_app: MakeApp,
    tmp_path: Path,
    template: str,
    outer: str,
    expected: list[tuple[str, str]],
    option: str,
) -> None:
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(
                _need(body=outer, pic="../secret-one.png", **{option: "nest"})
            ),
            "needs_templates/nest.need": template,
        },
    )
    assert "secret-one.png" in published(app)
    assert _by(app) == expected


def test_a_need_in_the_output_that_names_two_files(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """The need around it skips each of them, not the last alone."""
    fields = (FIELD, ":pic2: ../secret-two.png")
    nest = _spec("SPEC_1", "B", ":template: two", *fields)
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(_need(template="nest")),
            "needs_templates/nest.need": nest,
        },
    )
    assert published(app) == {"secret-one.png", "secret-two.png"}
    assert _by(app) == [("SPEC_1", "two")] * 2


#: A need: its id, its options, and its body: lines, and needs.
Tree = tuple[str, dict[str, str], list["str | Tree"]]


def _written(need: Tree, markup: str, depth: int = 5) -> str:
    """``need`` as a page of ``markup`` holds it."""
    need_id, options, body = need
    inner = "\n\n".join(
        part if isinstance(part, str) else _written(part, markup, depth - 1)
        for part in body
    )
    if markup == "rst":
        return _need(need_id, body=inner, **options)
    fence = "`" * depth
    fields = "\n".join(f":{k}: {v}" for k, v in {"id": need_id, **options}.items())
    return f"{fence}{{req}} T\n{fields}\n\n{inner}\n{fence}"


PRINTS = "{% if pic %}@{% endif %}\n\n{{ content }}\n"
DEFAULT = 'needs_fields["template"] = {"default": "prints"}\n'
ONE, TWO = {"pic": "../secret-one.png"}, {"pic": "../secret-two.png"}


@pytest.mark.parametrize("markup", ["rst", "md"])
@pytest.mark.parametrize(
    ("need", "conf", "expected"),
    [
        pytest.param(
            ("OUTER", {}, [("INNER", ONE, ["Body."])]),
            DEFAULT,
            [("INNER", "prints")],
            id="a-default-template-for-all",
        ),
        pytest.param(
            ("OUTER", {}, [("INNER", ONE | {"template": "prints"}, ["Body."])]),
            "",
            [("INNER", "prints")],
            id="an-outer-need-without-a-template",
        ),
        pytest.param(
            (
                "OUTER",
                {"template": "body"},
                [(i, {"template": "hard"}, ["Body."]) for i in ("INNER1", "INNER2")],
            ),
            "",
            [("INNER1", "hard"), ("INNER2", "hard")],
            id="a-path-in-the-inner-template",
        ),
        pytest.param(
            (
                "OUTER",
                {"pre_template": "body"},
                [("INNER", ONE | {"template": "prints"}, ["Body."])],
            ),
            "",
            None,
            id="a-pre-template-that-prints-the-content",
        ),
        pytest.param(
            ("OUTER", ONE, [("MIDDLE", TWO, [("INNER", ONE, ["Body."])])]),
            DEFAULT,
            [("INNER", "prints"), ("MIDDLE", "prints")],
            id="three-deep",
        ),
    ],
)
def test_a_need_in_the_body(
    make_app: MakeApp,
    tmp_path: Path,
    markup: str,
    need: Tree,
    conf: str,
    expected: list[tuple[str, str]] | None,
) -> None:
    """A field of the inner need stands in the body of the need around it, and is a field
    all the same. (That body also holds the path, so what ITS template prints is allowed:
    ``OUTER`` of ``three-deep``.)"""
    image = {"rst": ".. image:: @", "md": "![x](@)"}[markup]
    app = _build(
        make_app,
        tmp_path,
        {
            f"index.{markup}": {"rst": _page, "md": "# Case\n\n{}\n".format}[markup](
                _written(need, markup)
            ),
            "needs_templates/prints.need": PRINTS.replace(
                "@", image.replace("@", "{{ pic }}")
            ),
            "needs_templates/hard.need": image.replace("@", "../secret-two.png") + "\n",
        },
        conf=conf,
    )
    assert published(app)
    if expected is not None:
        assert _by(app) == expected
        return
    # the content is printed twice, so its need is created twice, which is refused
    assert ["INNER" in w for w in findings(app)] == [True]


# --- the other roads to a need --------------------------------------------------------


def test_an_extract_reports_nothing_more(make_app: MakeApp, tmp_path: Path) -> None:
    page = _page(
        _need(template="img", pic="../secret-one.png")
        + "\n.. needextract::\n   :filter: id == 'REQ_1'\n"
    )
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert published(app) == {"secret-one.png"}
    assert len(findings(app)) == 1


def _records(*records: dict[str, str]) -> str:
    needs = {r["id"]: {"type": "req", "title": r["id"], **r} for r in records}
    versions = {"1.0": {"needs": needs}}
    return json.dumps({"current_version": "1.0", "versions": versions})


def test_an_import_with_a_template(make_app: MakeApp, tmp_path: Path) -> None:
    """The importer's template prints the records: a record's content is the body of its
    need, a field of it is not; a record's picture without a template is a page's."""
    records = _records(
        {"id": "IMP_BODY", "content": IMAGE},
        {"id": "IMP_FIELD", "content": "", "pic": "../secret-two.png"},
    )
    page = _page(
        ".. needimport:: /n.json\n   :template: both\n\n"
        ".. needimport:: /n.json\n   :id_prefix: P_\n"
    )
    app = _build(make_app, tmp_path, {"index.rst": page, "n.json": records})
    assert {"secret-one.png", "secret-two.png"} <= published(app)
    (found,) = findings(app)
    assert found.startswith("<srcdir>/index.rst:4: WARNING: ")
    assert "'IMP_FIELD'" in found


def test_an_import_in_the_output(make_app: MakeApp, tmp_path: Path) -> None:
    """The records it writes are output of the need whose template imports them."""
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(_need(post_template="imp")),
            "needs_templates/imp.need": ".. needimport:: /n.json\n",
            "n.json": _records({"id": "IMP_1", "content": IMAGE}),
        },
    )
    assert published(app) == {"secret-one.png"}
    (found,) = findings(app)
    assert "'REQ_1'" in found


def test_a_list2need(make_app: MakeApp, tmp_path: Path) -> None:
    """Its needs name a template by the project's default."""
    page = _page(
        ".. list2need::\n   :types: req\n   :delimiter: |\n\n"
        '   * (REQ_A) One ((pic="../secret-one.png"))\n   * (REQ_B) Two ((pic="own.png"))\n'
    )
    app = _build(
        make_app,
        tmp_path,
        {"index.rst": page},
        conf='needs_fields["template"] = {"default": "both"}\n',
    )
    assert "secret-one.png" in published(app), build_warnings(app)
    (found,) = findings(app)
    assert "'REQ_A'" in found


@pytest.mark.parametrize("collapsed", [False, True])
def test_a_hidden_need(make_app: MakeApp, tmp_path: Path, collapsed: bool) -> None:
    """Its pre and post output is never drawn, so publishes nothing; its content is read
    under ``needs_hidden_needs = "collapsed"`` alone."""
    drawn = _need("REQ_1", hide="", template="img", pic="../secret-one.png")
    undrawn = _need("REQ_2", hide="", pre_template="img", pic="../secret-two.png")
    app = _build(
        make_app,
        tmp_path,
        {"index.rst": _page(drawn + "\n" + undrawn)},
        conf='needs_hidden_needs = "collapsed"\n' if collapsed else "",
    )
    assert published(app) == ({"secret-one.png"} if collapsed else set())
    found = findings(app)
    assert len(found) == collapsed
    assert all("'REQ_1'" in w for w in found)


def test_a_need_of_a_source_file(make_app: MakeApp, tmp_path: Path) -> None:
    """``src-trace``'s needs, whose template is the project's default; reported at the
    marker, as every warning of their templates."""
    pytest.importorskip("sphinx_codelinks")
    toml = """\
[codelinks.projects.src.source_discover]
src_dir = "code"

[codelinks.projects.src.analyse.oneline_comment_style]
start_sequence = "@"
end_sequence = ""
field_split_char = ","
needs_fields = [
  { name = "title" },
  { name = "id" },
  { name = "pic" },
  { name = "type", default = "impl" },
]
"""
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(".. src-trace::\n   :project: src\n"),
            "ubproject.toml": toml,
            "code/a.cpp": "// text\n// @ Title, IMPL_1, ../secret-one.png\nint a;\n",
        },
        conf='extensions += ["sphinx_codelinks"]\n'
        'src_trace_config_from_toml = "ubproject.toml"\n'
        'needs_fields["template"] = {"default": "img"}\n',
    )
    assert published(app) == {"secret-one.png"}, build_warnings(app)
    (found,) = findings(app)
    assert "'IMPL_1'" in found
    # the source file's own path: with the system's separator
    place = found.partition(": WARNING: ")[0].replace("\\", "/")
    assert place == "<srcdir>/code/a.cpp:2", found


# --- the page's root ------------------------------------------------------------------

MOUNTS = """\
[[source.mounts]]
dir = "../bundle"
mount_at = "m"
path_check = "off"
path_check_allow = ["_static/logo.png", "../gen/"]
"""
MOUNTED = {
    "beside": "beside.png",
    "up": "../pics/up.png",
    "allowed": "/_static/logo.png",
    "gen": "../../gen/api/gen.png",
    "host": "/_static/other.png",
    "secret": "../../secret-one.png",
}


def _mounted(make_app: MakeApp, tmp_path: Path) -> SphinxTestApp:
    needs = [
        _need(f"REQ_{name.upper()}", template="img", pic=target)
        for name, target in MOUNTED.items()
    ]
    _write(
        tmp_path,
        {
            "bundle/sub/page.rst": _page("\n".join(needs)),
            "bundle/sub/beside.png": "beside\n",
            "bundle/pics/up.png": "up\n",
            "gen/api/gen.png": "gen\n",
        },
    )
    host = _need("REQ_HOSTPAGE", template="img", pic="../img/deep.png")
    app = _build(
        make_app,
        tmp_path,
        {
            "ubproject.toml": MOUNTS,
            "index.rst": _page(".. toctree::\n\n   m/sub/page\n   sub/host\n"),
            "sub/host.rst": _page(host, "Host"),
            "_static/logo.png": "logo\n",
            "_static/other.png": "other\n",
        },
        conf='extensions += ["sphinx_mounts"]\nmounts_from_toml = "ubproject.toml"\n',
    )
    names = {"beside.png", "up.png", "logo.png", "gen.png", "other.png"}
    assert published(app) == names | {"secret-one.png", "deep.png"}
    return app


def _reported(app: SphinxTestApp) -> list[str]:
    return [i for w in findings(app) for i in re.findall(r"REQ_\w+", w)]


def test_a_mounted_page_has_the_roots_of_its_mount(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """The mount's folder and what ``path_check_allow`` adds; the source directory is not
    part of it, and the message names the key. A page of the host keeps its own root."""
    api = pytest.importorskip("sphinx_mounts.api")
    if not hasattr(api, "document_roots"):
        pytest.skip("this sphinx-mounts does not say a page's roots")
    app = _mounted(make_app, tmp_path)
    assert _reported(app) == ["REQ_HOST", "REQ_SECRET"]
    for message in findings(app):
        assert "outside the folders of the mount this page is from" in message
        assert "path_check_allow" in message


@pytest.mark.parametrize("gone", ["function", "module"])
def test_an_older_sphinx_mounts_gives_the_pages_folder(
    make_app: MakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    """A sphinx-mounts without ``document_roots`` (0.5.0 has no ``api`` at all): a page
    outside the source directory has the folder it is in as its root."""
    pytest.importorskip("sphinx_mounts")
    if gone == "module":
        monkeypatch.setitem(sys.modules, "sphinx_mounts.api", None)
    else:
        api = pytest.importorskip("sphinx_mounts.api")
        monkeypatch.delattr(api, "document_roots", raising=False)
    app = _mounted(make_app, tmp_path)
    assert _reported(app) == [
        "REQ_UP",
        "REQ_ALLOWED",
        "REQ_GEN",
        "REQ_HOST",
        "REQ_SECRET",
    ]
    assert all("outside the folder of this page" in w for w in findings(app))


def test_sphinx_mounts_is_optional(
    make_app: MakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A project that does not load it never imports it."""
    for name in [n for n in sys.modules if n.split(".")[0] == "sphinx_mounts"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "sphinx_mounts", None)
    asked: list[str] = []
    monkeypatch.setattr(_template_output_files, "import_module", asked.append)
    page = _page(_need(template="two", pic="own.png", pic2="../secret-one.png"))
    app = _build(make_app, tmp_path, {"index.rst": page})
    assert published(app) == {"own.png", "secret-one.png"}
    assert len(findings(app)) == 1
    assert asked == []


# --- the output of a template directive (sphinx-ub-directives) ------------------------

LEAK = """\
[parse]
ub_template_enabled = true

[parse.directive_templates.leak]
body = "{{ options.text | replace('~', '\\n') }}"
options = { text = {} }

[parse.directive_templates.leak-md]
body = "{{ options.text | replace('~', '\\n') }}"
options = { text = {} }
markup = "md"
"""


def _assert_refused_there(app: SphinxTestApp) -> None:
    """One warning, sphinx-ub-directives' own (Sphinx 7 shows no type of it)."""
    (found,) = build_warnings(app)
    assert "WARNING: [leak" in found
    assert "the rendered text names the file '../secret-one.png'" in found
    assert findings(app) == []


@pytest.mark.parametrize("markup", ["rst", "md"])
def test_a_need_a_template_directive_writes_is_judged_there(
    make_app: MakeApp, tmp_path: Path, markup: str
) -> None:
    """sphinx-ub-directives refuses the file in the output of its directive, need templates
    included: no second warning from here."""
    pytest.importorskip("sphinx_ub_directives")
    need = ".. req:: T~   :id: REQ_1~   :pic: ../secret-one.png~~   Body."
    page = _page(f".. leak::\n   :text: {need}\n")
    if markup == "md":
        need = need.replace(".. req::", ":::{req}").replace("~   ", "~")
        page = f"# Case\n\n```{{leak-md}}\n:text: '{need}~:::'\n```\n"
    app = _build(
        make_app,
        tmp_path,
        {
            f"index.{markup}": page,
            "ubproject.toml": LEAK,
            "needs_templates/tpl.need": CONSTRUCTS[markup, "image"],
        },
        conf='extensions += ["sphinx_ub_directives"]\n'
        'myst_enable_extensions = ["colon_fence"]\n'
        'needs_fields["post_template"] = {"default": "tpl"}\n',
    )
    _assert_refused_there(app)
    assert published(app) == set()


def test_a_template_directive_in_the_output(make_app: MakeApp, tmp_path: Path) -> None:
    """The other way round: what sphinx-ub-directives refused is gone, and is no output."""
    pytest.importorskip("sphinx_ub_directives")
    app = _build(
        make_app,
        tmp_path,
        {
            "index.rst": _page(_need(template="use", pic="../secret-one.png")),
            "ubproject.toml": LEAK,
            "needs_templates/use.need": ".. leak::\n   :text: .. image:: {{ pic }}\n",
        },
        conf='extensions += ["sphinx_ub_directives"]\n',
    )
    _assert_refused_there(app)
    assert published(app) == set()


def test_the_node_is_untouched(make_app: MakeApp, tmp_path: Path) -> None:
    """9.x reports, and nothing else: the page's figure and link are in the doctree."""
    text = ".. figure:: {{ pic }}\n\n   Cap.\n\n:download:`x <{{ pic }}>`\n"
    page = _page(_need(template="tpl", pic="../secret-one.png"))
    app = _build(
        make_app, tmp_path, {"index.rst": page, "needs_templates/tpl.need": text}
    )
    doctree = app.env.get_doctree("index")
    assert len(list(doctree.findall(nodes.figure))) == 1
    assert len(list(doctree.findall(nodes.image))) == 1
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "Cap." in html
    assert 'class="reference download' in html
