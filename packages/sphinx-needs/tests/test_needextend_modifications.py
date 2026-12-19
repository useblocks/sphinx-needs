"""What counts as a modification of a need by ``needextend`` (#2123).

A ``needextend`` counts as a modification of a need when it applied at least one of
its options to that need; whether the value changed is not considered. So an extend
that applied nothing to a need -- written with no options, every option skipped with a
warning at the directive, every option refused on the need's type, or a parent the need
cannot take refused with a warning -- does not count, while an extend setting the value
the need already has, appending a link or giving a parent the need already has, or
deleting a field, does. An extend counts once however many options it applied. ``is_modified`` and ``modifications`` say so in the
``needs.json`` and to every filter that reads them.
"""

import re
from pathlib import Path
from typing import Any

import pytest
from sphinx.application import Sphinx

from sphinx_needs_testkit import build_warnings
from tests.util import needs_by_id

#: ``x`` is declared on ``req`` alone, so an extend of it is refused on a ``spec``
CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_types = {
    "req": {
        "title": "Requirement",
        "prefix": "R_",
        "fields": {"x": {"schema": {"type": "string"}}},
    },
    "spec": {"title": "Specification", "prefix": "S_"},
}
"""

INDEX = """\
Index
=====

.. req:: Applied
   :id: R_APPLIED
   :status: open

.. req:: No options
   :id: R_NO_OPTIONS
   :status: open

.. req:: One applied, one skipped
   :id: R_ONE_OF_TWO
   :status: open

.. req:: Skipped
   :id: R_SKIPPED
   :status: open

.. req:: Equal value
   :id: R_EQUAL
   :status: open

.. req:: Link added again
   :id: R_LINK
   :links: R_APPLIED

.. req:: Tag appended again
   :id: R_TAG
   :tags: a

.. req:: Extended twice
   :id: R_TWICE
   :status: open

.. req:: Not extended
   :id: R_UNTOUCHED
   :status: open

.. spec:: Refused on its type
   :id: S_REFUSED
   :status: open

.. spec:: Partly refused on its type
   :id: S_PARTLY
   :status: open

.. needextend:: R_APPLIED
   :status: closed

.. needextend:: R_NO_OPTIONS

.. needextend:: R_ONE_OF_TWO
   :status: closed

.. needextend:: R_ONE_OF_TWO
   :hide: bad

.. needextend:: R_SKIPPED
   :hide: bad

.. needextend:: R_EQUAL
   :status: open

.. needextend:: R_LINK
   :+links: R_APPLIED

.. needextend:: R_TAG
   :+tags: a

.. needextend:: R_TWICE
   :status: closed

.. needextend:: R_TWICE
   :+tags: b

.. needextend:: S_REFUSED
   :x: v

.. needextend:: S_PARTLY
   :x: v
   :status: closed

.. req:: Written in no need
   :id: R_ORPHAN

.. req:: Holds a need
   :id: R_HOLDER

   .. req:: Written in a need
      :id: R_NESTED

.. needextend:: R_ORPHAN
   :parent_needs: R_HOLDER

.. needextend:: R_NESTED
   :parent_needs: R_ORPHAN

.. req:: States its parent
   :id: R_STATED
   :parent_needs: R_HOLDER

.. needextend:: R_STATED
   :+parent_needs: R_ORPHAN

.. req:: States the parent it is given again
   :id: R_STATED_SAME
   :parent_needs: R_HOLDER

.. req:: Holds another need
   :id: R_HOLDER_2

   .. req:: Written in a need, given it again
      :id: R_NESTED_SAME

.. req:: Its status deleted
   :id: R_DELETED
   :status: open

.. req:: Two options in one extend
   :id: R_TWO_OPTIONS
   :status: open

.. needextend:: R_STATED_SAME
   :+parent_needs: R_HOLDER

.. needextend:: R_NESTED_SAME
   :parent_needs: R_HOLDER_2

.. needextend:: R_DELETED
   :-status:

.. needextend:: R_TWO_OPTIONS
   :status: closed
   :+tags: b

modified-:need_count:`is_modified`-

twice-:need_count:`modifications > 1`-
"""

PROJECT = {
    "buildername": "html",
    "files": [(Path("conf.py"), CONF), (Path("index.rst"), INDEX)],
}

#: need id -> (is_modified, modifications, the field it is read for, its value)
EXPECTED: dict[str, tuple[bool, int, str, Any]] = {
    # an option applied
    "R_APPLIED": (True, 1, "status", "closed"),
    # no option to apply: nothing applied (counted before 9.5.0)
    "R_NO_OPTIONS": (False, 0, "status", "open"),
    # the first extend applied, the second applied nothing
    "R_ONE_OF_TWO": (True, 1, "status", "closed"),
    # its one option skipped at the directive, with a warning
    "R_SKIPPED": (False, 0, "status", "open"),
    # the value it already has: applied, whether or not it changed
    "R_EQUAL": (True, 1, "status", "open"),
    # a link it already has: applied, and kept unique
    "R_LINK": (True, 1, "links", ["R_APPLIED"]),
    # a tag it already has: applied, and appended
    "R_TAG": (True, 1, "tags", ["a", "a"]),
    # two extends, each applying an option
    "R_TWICE": (True, 2, "tags", ["b"]),
    # no extend
    "R_UNTOUCHED": (False, 0, "status", "open"),
    # its one option refused on its type, with a warning
    "S_REFUSED": (False, 0, "status", "open"),
    # one option refused on its type, the other applied
    "S_PARTLY": (True, 1, "status", "closed"),
    # a parent given to a need written in no need
    "R_ORPHAN": (True, 1, "parent_needs", ["R_HOLDER"]),
    # its parent is the need it is written in: the extend is refused, with a warning
    "R_NESTED": (False, 0, "parent_needs", ["R_HOLDER"]),
    # a second parent appended to a need that has one: refused, with a warning
    "R_STATED": (False, 0, "parent_needs", ["R_HOLDER"]),
    # the parent it states, appended again: applied, nothing changes
    "R_STATED_SAME": (True, 1, "parent_needs", ["R_HOLDER"]),
    # the need it is written in, given as its parent again: applied, nothing changes
    "R_NESTED_SAME": (True, 1, "parent_needs", ["R_HOLDER_2"]),
    # a field deleted: applied
    "R_DELETED": (True, 1, "status", None),
    # one extend applying two options: one modification, counted per extend
    "R_TWO_OPTIONS": (True, 1, "tags", ["b"]),
}


@pytest.mark.parametrize("test_app", [PROJECT], indirect=True)
def test_an_extend_counts_when_it_applied_an_option(test_app: Sphinx) -> None:
    """Each need's ``is_modified`` and ``modifications`` in the ``needs.json``, and the
    value each extend left, so that a counted extend is seen to have applied."""
    app = test_app
    app.build()

    assert build_warnings(app) == [
        "<srcdir>/index.rst:56: WARNING: Invalid value for 'hide' option: Cannot "
        "convert 'bad' to boolean [needs.needextend]",
        "<srcdir>/index.rst:59: WARNING: Invalid value for 'hide' option: Cannot "
        "convert 'bad' to boolean [needs.needextend]",
        # located at the need, and reported as the extends apply
        "<srcdir>/index.rst:90: WARNING: Need 'R_NESTED' is written in 'R_HOLDER' and "
        "a needextend (index:96) replaces its parent with 'R_ORPHAN': it keeps "
        "'R_HOLDER', the need it is written in [needs.parent_needs]",
        "<srcdir>/index.rst:99: WARNING: Need 'R_STATED' has the parent 'R_HOLDER' "
        "and a needextend (index:103) appends the parent 'R_ORPHAN': it keeps "
        "'R_HOLDER' [needs.parent_needs]",
        "<srcdir>/index.rst:77: WARNING: Option 'x' does not support extend "
        "operations on need type 'spec'; it does not extend 1 need (S_REFUSED). "
        "[needs.needextend]",
        "<srcdir>/index.rst:80: WARNING: Option 'x' does not support extend "
        "operations on need type 'spec'; it does not extend 1 need (S_PARTLY). "
        "[needs.needextend]",
    ]
    needs = needs_by_id(app)
    assert {
        need_id: (
            needs[need_id]["is_modified"],
            needs[need_id]["modifications"],
            field,
            needs[need_id][field],
        )
        for need_id, (_, _, field, _) in EXPECTED.items()
    } == EXPECTED


@pytest.mark.parametrize("test_app", [PROJECT], indirect=True)
def test_a_filter_reads_the_count(test_app: Sphinx) -> None:
    """A filter on ``is_modified`` and on ``modifications`` counts the needs an extend
    applied an option to, not every need an extend matched."""
    app = test_app
    app.build()

    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    counts = dict(re.findall(r"(modified|twice)-(\d+)-", html))
    assert sum(is_modified for is_modified, *_ in EXPECTED.values()) == 12
    assert counts == {"modified": "12", "twice": "1"}
