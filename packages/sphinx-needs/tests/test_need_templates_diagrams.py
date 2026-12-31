"""Need templates whose output draws diagrams.

A ``.need`` file is rendered when its need is created; a :ref:`needuml` or
:ref:`needarch` in its output holds Jinja of its own, rendered when the page is written,
over every need of the project. So a template guards the inner Jinja with
``{% raw %}``, or builds it from its own values (``{{ '{{' }} flow("{{ id }}") {{ '}}' }}``),
and what is pinned here is that each is rendered at its own time: ``needs.json`` holds
the diagram as the template wrote it, and the diagram drawn holds what the project's
needs give.

Where the output stands decides what a diagram belongs to:

* a ``:template:``'s is the need's content: its diagrams are the need's ``arch``, and a
  ``needarch``'s ``need()`` is that need;
* a ``:post_template:``'s follows the need: a diagram there is no part of the need, so it
  is not in ``arch``, a ``needuml`` names the need by its id, and a ``needarch`` is
  refused, as it is anywhere outside a need, unless the output (or the need around)
  puts it in one, whose ``need()`` it then is.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.directives.needuml import NeedArchException
from sphinx_needs_testkit import build_warnings

CONF = """\
extensions = ["sphinx_needs", "sphinxcontrib.plantuml", "myst_parser"]
needs_build_json = True
needs_links = {"part_of": {"outgoing": "part of", "incoming": "parts"}}
"""

#: The body of the ``needarch``: ``need()``, ``needs[...]``, ``flow()`` and
#: ``filter(...)``, guarded, but for the id the template writes into the filter.
ARCH = """\
{% raw %}note "{{ need().title }} is {{ needs[need().id].status }}" as N
{{ flow(need().id) }} {
{% endraw %}{% raw %}{% for e in filter("'{% endraw %}{{ id }}{% raw %}' in part_of") %}
{{ flow(e.id) }}
{% endfor %}
}{% endraw %}
"""

#: The same text once the template is rendered: the inner Jinja as written.
ARCH_WRITTEN = """\
note "{{ need().title }} is {{ needs[need().id].status }}" as N
{{ flow(need().id) }} {
{% for e in filter("'REQ_IF' in part_of") %}
{{ flow(e.id) }}
{% endfor %}
}"""

#: The body of the ``needuml``, its inner Jinja built from the template's own values.
UML = """\
{{ '{{' }} flow("{{ id }}") {{ '}}' }}
note "{{ '{{' }} needs['{{ id }}'].title {{ '}}' }}" as T
"""

UML_WRITTEN = """\
{{ flow("REQ_IF") }}
note "{{ needs['REQ_IF'].title }}" as T"""


def _directive(suffix: str, name: str, body: str, *options: str) -> str:
    """A directive in a template of a page's markup."""
    if suffix == ".md":
        head = "".join(f":{option}\n" for option in options)
        return f"```{{{name}}}\n{head}\n{body}```\n"
    head = "".join(f"   :{option}\n" for option in options)
    indented = "".join(f"   {line}\n" for line in body.splitlines())
    return f".. {name}::\n{head}\n{indented}"


def _rst_need(need_id: str, title: str, *options: str) -> str:
    lines = [f".. req:: {title}", f"   :id: {need_id}", *(f"   :{o}" for o in options)]
    return "\n".join(lines) + "\n\n"


def _md_need(need_id: str, title: str, *options: str) -> str:
    lines = [f"```{{req}} {title}", f":id: {need_id}", *(f":{o}" for o in options)]
    return "\n".join(lines) + "\n```\n\n"


def _project(
    srcdir: Path, suffix: str, template: str, *options: str, more: str = ""
) -> Path:
    """A page with the interface need, given ``options``, two needs that are part of it,
    the second written after it, and ``more``; and the ``template``, ``diagrams``."""
    need = _md_need if suffix == ".md" else _rst_need
    page = (
        ("# Page\n\n" if suffix == ".md" else "Page\n====\n\n")
        + need("REQ_A", "Alpha", "part_of: REQ_IF")
        + need("REQ_IF", "Interface", "status: open", *options)
        + need("REQ_B", "Beta", "part_of: REQ_IF")
        + more
    )
    files = {
        "conf.py": CONF,
        f"index{suffix}": page,
        "needs_templates/diagrams.need": template,
    }
    for name, text in files.items():
        path = srcdir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return srcdir


def _build(make_app: Callable[..., SphinxTestApp], srcdir: Path) -> SphinxTestApp:
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    return app


def _need(app: SphinxTestApp, need_id: str) -> dict[str, Any]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"][need_id]


def _drawn(app: SphinxTestApp) -> dict[str, list[str]]:
    """The source each diagram is drawn from, its lines, by the diagram's caption key
    (``needuml`` / ``needarch``)."""
    drawn: dict[str, list[str]] = {}
    for name, uml in SphinxNeedsData(app.env).get_or_create_umls().items():
        kind = name.split("-", 1)[0]
        assert kind not in drawn
        text = uml["content_calculated"]
        drawn[kind] = [line for line in text.splitlines() if line.strip()]
    return drawn


def _node(need_id: str, title: str) -> str:
    """The node ``flow()`` draws."""
    return (
        f'node "<size:12>Requirement</size>\\n**{title}**\\n<size:10>{need_id}</size>"'
        f" as {need_id} [[../index.html#{need_id}]] #BFD8D2"
    )


TEMPLATE = "template: diagrams"
POST_TEMPLATE = "post_template: diagrams"

NOTE = 'note "Interface is open" as N'
WRAPPED = [
    NOTE,
    _node("REQ_IF", "Interface") + " {",
    _node("REQ_A", "Alpha"),
    _node("REQ_B", "Beta"),
    "}",
]


@pytest.mark.parametrize("suffix", [".rst", ".md"])
def test_a_template_draws_the_diagrams_of_its_need(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, suffix: str
) -> None:
    """A ``:template:``: ``need()`` is the templated need, ``filter()`` finds the needs
    written before and after it, and both diagrams are its ``arch``, as written."""
    template = (
        "Interface {{ id }}.\n\n"
        + _directive(suffix, "needuml", UML)
        + "\n"
        + _directive(suffix, "needarch", ARCH, "key: parts")
    )
    srcdir = _project(tmp_path / "src", suffix, template, TEMPLATE)
    app = _build(make_app, srcdir)
    assert build_warnings(app) == []
    need = _need(app, "REQ_IF")
    assert need["arch"] == {"diagram": UML_WRITTEN, "parts": ARCH_WRITTEN}
    assert need["content"] == "Interface REQ_IF.\n\n" + (
        _directive(suffix, "needuml", UML_WRITTEN + "\n")
        + "\n"
        + _directive(suffix, "needarch", ARCH_WRITTEN + "\n", "key: parts")
    ).rstrip("\n")
    drawn = _drawn(app)
    assert drawn["needarch"] == ["@startuml", *WRAPPED, "@enduml"]
    assert drawn["needuml"] == [
        "@startuml",
        _node("REQ_IF", "Interface"),
        'note "Interface" as T',
        "@enduml",
    ]


@pytest.mark.parametrize("suffix", [".rst", ".md"])
def test_a_post_template_draws_a_needuml_and_a_need_holding_a_needarch(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, suffix: str
) -> None:
    """A ``:post_template:``: its ``needuml`` is after the need, so it names the need by
    id and is not in its ``arch``; a ``needarch`` in a need the output writes belongs to
    THAT need, whose ``need()`` it is."""
    arch = _directive(
        suffix, "needarch", ARCH.replace("need().id", "'{% endraw %}{{ id }}{% raw %}'")
    )
    if suffix == ".md":
        holder = (
            "````{spec} Drawing\n:id: ARCH_{{ id }}\n:status: drawn\n\n"
            + arch
            + "````\n"
        )
    else:
        holder = (
            ".. spec:: Drawing\n   :id: ARCH_{{ id }}\n   :status: drawn\n\n"
            + "".join(f"   {line}\n" if line else "\n" for line in arch.splitlines())
        )
    template = _directive(suffix, "needuml", UML) + "\n" + holder
    srcdir = _project(tmp_path / "src", suffix, template, POST_TEMPLATE)
    app = _build(make_app, srcdir)
    assert build_warnings(app) == []
    need = _need(app, "REQ_IF")
    assert need["arch"] == {}
    assert need["content"] == ""
    assert need["post_content"].startswith(
        _directive(suffix, "needuml", UML_WRITTEN + "\n")
    )
    written = ARCH_WRITTEN.replace("need().id", "'REQ_IF'")
    assert _need(app, "ARCH_REQ_IF")["arch"] == {"diagram": written}
    drawn = _drawn(app)
    assert drawn["needuml"][1:3] == [
        _node("REQ_IF", "Interface"),
        'note "Interface" as T',
    ]
    # need() is the need the output writes, not the templated one
    assert drawn["needarch"] == [
        "@startuml",
        'note "Drawing is open" as N',
        *WRAPPED[1:],
        "@enduml",
    ]


@pytest.mark.parametrize("suffix", [".rst", ".md"])
def test_a_needarch_directly_in_post_output_ends_the_build(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, suffix: str
) -> None:
    """The output of a ``:post_template:`` is outside the need: a ``needarch`` standing
    directly in it, of a need written in no other, ends the build as any ``needarch``
    outside a need does."""
    template = _directive(suffix, "needarch", ARCH)
    srcdir = _project(tmp_path / "src", suffix, template, POST_TEMPLATE)
    app = make_app("html", srcdir=srcdir, freshenv=True)
    with pytest.raises(NeedArchException, match="can only be used inside a need"):
        app.build()


def test_a_needarch_in_the_post_output_of_a_nested_need_is_the_outer_needs(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The post output of a need written inside another is in the outer need: a
    ``needarch`` there draws, and its ``need()`` is the OUTER need. The outer need's
    ``arch`` holds it, as any diagram directly in its content."""
    template = _directive(
        ".rst",
        "needarch",
        'note "{% raw %}{{ need().id }}{% endraw %} for {{ id }}" as N\n',
    )
    outer = (
        ".. req:: Outer\n   :id: REQ_OUTER\n\n   .. req:: Inner\n      :id: REQ_INNER\n"
        "      :post_template: diagrams\n"
    )
    srcdir = _project(tmp_path / "src", ".rst", template, more=outer)
    app = _build(make_app, srcdir)
    assert build_warnings(app) == []
    assert _drawn(app)["needarch"][1] == 'note "REQ_OUTER for REQ_INNER" as N'
    assert _need(app, "REQ_INNER")["arch"] == {}
    assert _need(app, "REQ_OUTER")["arch"] == {
        "diagram": 'note "{{ need().id }} for REQ_INNER" as N'
    }


def test_unguarded_diagram_jinja_is_the_templates_own(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """Without a guard, the diagram's functions are called by the need template, which has
    none of them: that is a render error, reported at the need, which keeps no output
    (and draws nothing)."""
    template = _directive(".rst", "needarch", "{{ flow(need().id) }}\n")
    srcdir = _project(tmp_path / "src", ".rst", template, TEMPLATE)
    app = _build(make_app, srcdir)
    (warning,) = build_warnings(app)
    assert warning.startswith("<srcdir>/index.rst:8: WARNING: The template 'diagrams'")
    assert warning.endswith("[needs.template_render]")
    need = _need(app, "REQ_IF")
    assert (need["content"], need["arch"]) == ("", {})
    assert _drawn(app) == {}
