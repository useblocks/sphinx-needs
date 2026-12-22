"""What a need template sees of a need whose values other features settle later.

A template renders once, when its need is created. The corpus pins the context both
tools share; this pins what it holds for a need's parent, for a need an import renames,
and for a value that only looks like a dynamic function.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sphinx.testing.util import SphinxTestApp

from tests.test_need_templates_incremental import _build, _write

CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_namespaced_ids = True
needs_fields = {"note": {"schema": {"type": "string"}, "nullable": True}}
"""

SHOW = (
    "id={{ id }} parents={{ parent_needs|join(',') }} parent={{ parent_need }} "
    "children={{ parent_needs_back|join(',') }}\n"
)


def _posts(needs: dict[str, dict[str, Any]]) -> dict[str, str | None]:
    return {need_id: need["post_content"] for need_id, need in needs.items()}


def test_a_stated_parent_is_seen_and_the_need_written_around_is_not(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """``:parent_needs:`` is a value the need is given, so the template sees it; the need
    it is written in, and the needs naming it as parent, are known only later (#2661)."""
    index = """\
Index
=====

.. req:: Outer
   :id: REQ_OUTER
   :post_template: show

   .. req:: Nested
      :id: REQ_NESTED
      :post_template: show

.. req:: Stated
   :id: REQ_STATED
   :parent_needs: REQ_OUTER
   :post_template: show
"""
    srcdir = _write(
        tmp_path / "src",
        {"conf.py": CONF, "index.rst": index, "needs_templates/show.need": SHOW},
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert warnings == []
    assert _posts(needs) == {
        "REQ_OUTER": "id=REQ_OUTER parents= parent=None children=",
        "REQ_NESTED": "id=REQ_NESTED parents= parent=None children=",
        "REQ_STATED": "id=REQ_STATED parents=REQ_OUTER parent=REQ_OUTER children=",
    }
    # both are in needs.json, which is written once every document is read
    assert needs["REQ_NESTED"]["parent_needs"] == ["REQ_OUTER"]
    assert needs["REQ_OUTER"]["parent_needs_back"] == ["REQ_NESTED", "REQ_STATED"]


def test_an_imported_need_is_seen_under_the_namespace_it_is_given(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The importer's own template sees an imported need as it is created: its id, and
    the parent its record names, with the prefix of ``:namespace:`` (#2568)."""
    records = {
        "UP_1": {"id": "UP_1", "type": "req", "title": "Up", "content": ""},
        "UP_2": {
            "id": "UP_2",
            "type": "req",
            "title": "Child",
            "content": "",
            "parent_needs": ["UP_1"],
        },
    }
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF,
            "index.rst": (
                "Index\n=====\n\n.. needimport:: up.json\n   :namespace: SUP\n"
                "   :post_template: show\n"
            ),
            "up.json": json.dumps(
                {"current_version": "1", "versions": {"1": {"needs": records}}}
            ),
            "needs_templates/show.need": SHOW,
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert warnings == []
    assert _posts(needs) == {
        "SUP::UP_1": "id=SUP::UP_1 parents= parent=None children=",
        "SUP::UP_2": "id=SUP::UP_2 parents=SUP::UP_1 parent=SUP::UP_1 children=",
    }


def test_an_unclosed_function_is_the_text_a_template_shows(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A value opening ``[[`` without closing it is text (#2120): the template shows it,
    and does not report the field as unresolved; a closed one beside it is reported."""
    index = """\
Index
=====

.. req:: Text
   :id: REQ_TEXT
   :note: see [[the note
   :template: note

.. req:: Call
   :id: REQ_CALL
   :note: [[copy("id")]]
   :template: note
"""
    srcdir = _write(
        tmp_path / "src",
        {
            "conf.py": CONF,
            "index.rst": index,
            "needs_templates/note.need": "note={{ note }}\n",
        },
    )
    _, needs, warnings = _build(make_app, srcdir, fresh=True)
    assert needs["REQ_TEXT"]["content"] == "note=see [[the note"
    assert needs["REQ_CALL"]["content"] == "note=None"
    codes = [(w.split(":")[1], w.rsplit("[", 1)[1]) for w in warnings]
    assert codes == [
        ("4", "needs.unclosed_function]"),
        ("9", "needs.template_unresolved]"),
    ], warnings
