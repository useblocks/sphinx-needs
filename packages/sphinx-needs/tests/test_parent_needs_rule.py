"""A need has at most one parent (#2661).

A need written inside another need is its child, as before. A need written in no need
may state its parent, with ``:parent_needs:`` on its directive or through a
``needextend``; the value is one need id. Each way of giving a need a second parent,
or a parent other than the need it is written in, is decided and reported as one
``needs.parent_needs`` warning naming the need:

- a parent stated on a NESTED need that is not the need it is written in: the nesting
  is kept (a stated parent equal to the nesting is silent);
- more than one parent on a need that is not nested: the first, as written, is kept,
  and a parent appended later never replaces the one the need has; this holds for two
  ids in the option, a ``needextend``, and a record a ``needimport`` reads;
- a need that is its own ancestor: one warning for each need on the cycle, the values
  as stated.

A ``needextend`` replacing the stated parent of a need that is not nested is no
finding; a need from ``needs_external_needs`` keeps what its record states, with no
finding; a stated parent that does not exist is the dead link it is, and
``target_types`` checks a stated parent as it checks a nested one.

Every row is pinned in reStructuredText and in MyST, as STORED values (``needs.json``:
``parent_needs``, ``parent_need``, ``parent_needs_back``) and as the build's warnings.
The ids are chosen so that the first written sorts SECOND: the stored lists are sorted,
so the stored order cannot pass for "the first as written".
"""

from __future__ import annotations

import json
import pickle
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.application import Sphinx
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs import data
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs_testkit import build_warnings
from tests.util import needs_by_id

#: The last ``ENV_DATA_VERSION`` that dropped a ``:parent_needs:`` written on a need
#: directive.
DROPPED_THE_OPTION = 41

CODE = " [needs.parent_needs]"


def _conf(markup: str, extra: str = "") -> str:
    myst = '"myst_parser", ' if markup == "md" else ""
    return (
        f'extensions = [{myst}"sphinx_needs"]\n'
        "needs_build_json = True\n"
        'needs_id_regex = "^[A-Z0-9_]+$"\n' + extra
    )


def need_line(text: str, need_id: str) -> int:
    """The line a need's directive is written on: the line before its ``:id:``."""
    lines = text.splitlines()
    (index,) = [i for i, line in enumerate(lines) if line.strip() == f":id: {need_id}"]
    return index  # 0-based index of ``:id:`` is the 1-based line of the directive


def directive_line(text: str, directive: str, argument: str, nth: int = 0) -> int:
    """The 1-based line of the ``nth`` directive ``directive`` written with
    ``argument``, in either markup."""
    found = [
        i + 1
        for i, line in enumerate(text.splitlines())
        if re.fullmatch(
            rf"\s*(?:\.\. {directive}::|`{{3,}}\{{{directive}\}}) {re.escape(argument)}",
            line,
        )
    ]
    return found[nth]


def finding(markup: str, line: int, message: str) -> str:
    return f"<srcdir>/index.{markup}:{line}: WARNING: {message}{CODE}"


# --------------------------------------------------------------------------------------
# The rows of the rule, in one project
# --------------------------------------------------------------------------------------

#: The records a ``needimport`` reads: one record with two parents the import creates
#: (the first written sorts second), one with a created parent and one the file does not
#: have (never kept, so no finding).
IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "R_IPAR": {"id": "R_IPAR", "type": "req", "title": "First"},
                "R_IOTH": {"id": "R_IOTH", "type": "req", "title": "Second"},
                "R_ITWO": {
                    "id": "R_ITWO",
                    "type": "req",
                    "title": "Imported with two kept parents",
                    "parent_needs": ["R_IPAR", "R_IOTH"],
                },
                "R_IKEEP": {
                    "id": "R_IKEEP",
                    "type": "req",
                    "title": "Imported with one kept parent and one never kept",
                    "parent_needs": ["R_IPAR", "R_INONE"],
                },
            }
        }
    },
}

#: A need of another project, extended here: it keeps every parent, with no finding.
EXTERNAL = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "EXT_A": {
                    "id": "EXT_A",
                    "type": "req",
                    "title": "External",
                    "docname": "ext",
                    "parent_needs": ["EXT_B"],
                },
                "EXT_B": {"id": "EXT_B", "type": "req", "title": "B", "docname": "ext"},
                "EXT_C": {"id": "EXT_C", "type": "req", "title": "C", "docname": "ext"},
            }
        }
    },
}

ROWS_RST = """\
Parents
=======

.. req:: The parent
   :id: R_PAR

   .. req:: Nested, stating the need it is written in
      :id: R_NEST_EQ
      :parent_needs: R_PAR

   .. req:: Nested, stating another parent
      :id: R_NEST_OPT
      :parent_needs: R_OTH

   .. req:: Nested, its parent replaced by a needextend
      :id: R_NEST_REP

   .. req:: Nested, a parent appended by a needextend
      :id: R_NEST_APP

   .. req:: Nested, its parent deleted by a needextend
      :id: R_NEST_DEL

   .. req:: Nested, stating another parent and appended to: two causes
      :id: R_NEST_TWO
      :parent_needs: R_OTH

.. req:: Another need
   :id: R_OTH

.. req:: A child stating its parent
   :id: R_CHILD
   :parent_needs: R_PAR

.. req:: A child given its parent by a needextend
   :id: R_EXT

.. req:: Two ids in the option
   :id: R_TWO1
   :parent_needs: R_PAR, R_OTH

.. req:: Two ids in a needextend
   :id: R_TWO2

.. req:: A parent set, then one appended
   :id: R_TWO3

.. req:: A stated parent replaced by a needextend
   :id: R_REPL
   :parent_needs: R_OTH

.. req:: A stated parent deleted by a needextend
   :id: R_UNSET
   :parent_needs: R_PAR

.. req:: Two ids appended to no parent
   :id: R_APP2

.. req:: Two ids in the option, then one appended: two causes
   :id: R_TWICE
   :parent_needs: R_PAR, R_OTH

.. req:: A stated parent that does not exist
   :id: R_DEAD
   :parent_needs: R_NONE

.. needimport:: imported.json

.. needextend:: R_EXT
   :parent_needs: R_PAR

.. needextend:: R_NEST_REP
   :parent_needs: R_OTH

.. needextend:: R_NEST_APP
   :+parent_needs: R_OTH

.. needextend:: R_NEST_DEL
   :-parent_needs:

.. needextend:: R_NEST_TWO
   :+parent_needs: R_OTH

.. needextend:: R_TWO2
   :parent_needs: R_PAR, R_OTH

.. needextend:: R_TWO3
   :parent_needs: R_PAR

.. needextend:: R_TWO3
   :+parent_needs: R_OTH

.. needextend:: R_REPL
   :parent_needs: R_PAR

.. needextend:: R_UNSET
   :-parent_needs:

.. needextend:: R_APP2
   :+parent_needs: R_PAR, R_OTH

.. needextend:: R_TWICE
   :+parent_needs: R_OTH

.. needextend:: EXT_A
   :+parent_needs: EXT_C

.. needextend:: id == "R_TWO1" and parent_needs == ["R_PAR"]
   :status: decided
"""

ROWS_MD = """\
# Parents

````{req} The parent
:id: R_PAR

```{req} Nested, stating the need it is written in
:id: R_NEST_EQ
:parent_needs: R_PAR
```

```{req} Nested, stating another parent
:id: R_NEST_OPT
:parent_needs: R_OTH
```

```{req} Nested, its parent replaced by a needextend
:id: R_NEST_REP
```

```{req} Nested, a parent appended by a needextend
:id: R_NEST_APP
```

```{req} Nested, its parent deleted by a needextend
:id: R_NEST_DEL
```

```{req} Nested, stating another parent and appended to: two causes
:id: R_NEST_TWO
:parent_needs: R_OTH
```
````

```{req} Another need
:id: R_OTH
```

```{req} A child stating its parent
:id: R_CHILD
:parent_needs: R_PAR
```

```{req} A child given its parent by a needextend
:id: R_EXT
```

```{req} Two ids in the option
:id: R_TWO1
:parent_needs: R_PAR, R_OTH
```

```{req} Two ids in a needextend
:id: R_TWO2
```

```{req} A parent set, then one appended
:id: R_TWO3
```

```{req} A stated parent replaced by a needextend
:id: R_REPL
:parent_needs: R_OTH
```

```{req} A stated parent deleted by a needextend
:id: R_UNSET
:parent_needs: R_PAR
```

```{req} Two ids appended to no parent
:id: R_APP2
```

```{req} Two ids in the option, then one appended: two causes
:id: R_TWICE
:parent_needs: R_PAR, R_OTH
```

```{req} A stated parent that does not exist
:id: R_DEAD
:parent_needs: R_NONE
```

```{needimport} imported.json
```

```{needextend} R_EXT
:parent_needs: R_PAR
```

```{needextend} R_NEST_REP
:parent_needs: R_OTH
```

```{needextend} R_NEST_APP
:+parent_needs: R_OTH
```

```{needextend} R_NEST_DEL
:-parent_needs:
```

```{needextend} R_NEST_TWO
:+parent_needs: R_OTH
```

```{needextend} R_TWO2
:parent_needs: R_PAR, R_OTH
```

```{needextend} R_TWO3
:parent_needs: R_PAR
```

```{needextend} R_TWO3
:+parent_needs: R_OTH
```

```{needextend} R_REPL
:parent_needs: R_PAR
```

```{needextend} R_UNSET
:-parent_needs:
```

```{needextend} R_APP2
:+parent_needs: R_PAR, R_OTH
```

```{needextend} R_TWICE
:+parent_needs: R_OTH
```

```{needextend} EXT_A
:+parent_needs: EXT_C
```

```{needextend} id == "R_TWO1" and parent_needs == ["R_PAR"]
:status: decided
```
"""

ROWS = {"rst": ROWS_RST, "md": ROWS_MD}

ROWS_CONF = """\
needs_external_needs = [{"base_url": "http://example.org", "json_path": "external.json"}]
"""


def rows_project(markup: str) -> list[tuple[Path, str]]:
    return [
        (Path("conf.py"), _conf(markup, ROWS_CONF)),
        (Path(f"index.{markup}"), ROWS[markup]),
        (Path("imported.json"), json.dumps(IMPORTED)),
        (Path("external.json"), json.dumps(EXTERNAL)),
    ]


#: Each need's stored ``parent_needs`` once built; ``parent_need`` is its first.
ROWS_PARENTS: dict[str, list[str]] = {
    "R_PAR": [],
    # nested: the need it is written in, whatever else is stated
    "R_NEST_EQ": ["R_PAR"],
    "R_NEST_OPT": ["R_PAR"],
    "R_NEST_REP": ["R_PAR"],
    "R_NEST_APP": ["R_PAR"],
    "R_NEST_DEL": ["R_PAR"],
    "R_NEST_TWO": ["R_PAR"],
    "R_OTH": [],
    # not nested: the parent stated, the first as written
    "R_CHILD": ["R_PAR"],
    "R_EXT": ["R_PAR"],
    "R_TWO1": ["R_PAR"],
    "R_TWO2": ["R_PAR"],
    "R_TWO3": ["R_PAR"],
    # a needextend replacing a stated parent: the new one, no finding
    "R_REPL": ["R_PAR"],
    # a needextend deleting a stated parent: none, no finding
    "R_UNSET": [],
    "R_APP2": ["R_PAR"],
    "R_TWICE": ["R_PAR"],
    # a dead stated parent stays, as the dead link it is
    "R_DEAD": ["R_NONE"],
    # imported: the first kept record parent; a never-kept one is no parent
    "R_IPAR": [],
    "R_IOTH": [],
    "R_ITWO": ["R_IPAR"],
    "R_IKEEP": ["R_IPAR"],
}

#: Each need's stored ``parent_needs_back``: the dropped parents list no child.
ROWS_BACK: dict[str, list[str]] = {
    "R_PAR": [
        "R_APP2",
        "R_CHILD",
        "R_EXT",
        "R_NEST_APP",
        "R_NEST_DEL",
        "R_NEST_EQ",
        "R_NEST_OPT",
        "R_NEST_REP",
        "R_NEST_TWO",
        "R_REPL",
        "R_TWICE",
        "R_TWO1",
        "R_TWO2",
        "R_TWO3",
    ],
    "R_OTH": [],
    "R_IPAR": ["R_IKEEP", "R_ITWO"],
    "R_IOTH": [],
}


def rows_findings(markup: str) -> list[str]:
    """The warnings of the rows project: each ``needs.parent_needs`` at the need it
    names, plus the one dead link of today."""
    text = ROWS[markup]

    def at(need_id: str, message: str) -> str:
        return finding(markup, need_line(text, need_id), message)

    def extend(need_id: str, nth: int = 0) -> str:
        return f"index:{directive_line(text, 'needextend', need_id, nth)}"

    imported = directive_line(text, "needimport", "imported.json")
    kept = "it keeps 'R_PAR', the need it is written in"
    return sorted(
        [
            # the option, decided where the need is read
            at(
                "R_NEST_OPT",
                f"Need 'R_NEST_OPT' is written in 'R_PAR' and states the parent "
                f"'R_OTH': {kept}",
            ),
            at(
                "R_NEST_TWO",
                f"Need 'R_NEST_TWO' is written in 'R_PAR' and states the parent "
                f"'R_OTH': {kept}",
            ),
            at(
                "R_TWO1",
                "Need 'R_TWO1' states more than one parent ('R_PAR', 'R_OTH'): it "
                "keeps the first, 'R_PAR'",
            ),
            at(
                "R_TWICE",
                "Need 'R_TWICE' states more than one parent ('R_PAR', 'R_OTH'): it "
                "keeps the first, 'R_PAR'",
            ),
            # the record, decided where the import reads it; located at the need,
            # whose line is the needimport's
            finding(
                markup,
                imported,
                "Need 'R_ITWO' is imported with more than one parent ('R_IPAR', "
                "'R_IOTH'): it keeps the first, 'R_IPAR'",
            ),
            # the needextends, decided where they apply
            at(
                "R_NEST_REP",
                f"Need 'R_NEST_REP' is written in 'R_PAR' and a needextend "
                f"({extend('R_NEST_REP')}) replaces its parent with 'R_OTH': {kept}",
            ),
            at(
                "R_NEST_APP",
                f"Need 'R_NEST_APP' is written in 'R_PAR' and a needextend "
                f"({extend('R_NEST_APP')}) appends the parent 'R_OTH': {kept}",
            ),
            at(
                "R_NEST_DEL",
                f"Need 'R_NEST_DEL' is written in 'R_PAR' and a needextend "
                f"({extend('R_NEST_DEL')}) deletes its parent: {kept}",
            ),
            at(
                "R_NEST_TWO",
                f"Need 'R_NEST_TWO' is written in 'R_PAR' and a needextend "
                f"({extend('R_NEST_TWO')}) appends the parent 'R_OTH': {kept}",
            ),
            at(
                "R_TWO2",
                f"Need 'R_TWO2' is given more than one parent ('R_PAR', 'R_OTH') by a "
                f"needextend ({extend('R_TWO2')}): it keeps the first, 'R_PAR'",
            ),
            at(
                "R_TWO3",
                f"Need 'R_TWO3' has the parent 'R_PAR' and a needextend "
                f"({extend('R_TWO3', 1)}) appends the parent 'R_OTH': it keeps 'R_PAR'",
            ),
            at(
                "R_APP2",
                f"Need 'R_APP2' is given more than one parent ('R_PAR', 'R_OTH') by a "
                f"needextend ({extend('R_APP2')}): it keeps the first, 'R_PAR'",
            ),
            at(
                "R_TWICE",
                f"Need 'R_TWICE' has the parent 'R_PAR' and a needextend "
                f"({extend('R_TWICE')}) appends the parent 'R_OTH': it keeps 'R_PAR'",
            ),
            # a dead stated parent: the dead link of today, once
            f"<srcdir>/index.{markup}:{need_line(text, 'R_DEAD')}: WARNING: Need "
            "'R_DEAD' has unknown outgoing link 'R_NONE' in field 'parent_needs' "
            "[needs.link_outgoing]",
        ]
    )


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param({"buildername": "needs", "files": rows_project(m)}, id=m)
        for m in ROWS
    ],
    indirect=True,
)
def test_each_row_of_the_rule(test_app: Sphinx) -> None:
    """Every row of the rule in one project: the stored parents and back links, and one
    ``needs.parent_needs`` per decision, at the need it names."""
    app = test_app
    app.build()
    markup = "md" if Path(app.srcdir, "index.md").exists() else "rst"
    assert sorted(build_warnings(app)) == rows_findings(markup)

    needs = needs_by_id(app)
    assert {i: needs[i]["parent_needs"] for i in ROWS_PARENTS} == ROWS_PARENTS
    assert {i: needs[i]["parent_need"] for i in ROWS_PARENTS} == {
        i: (p[0] if p else None) for i, p in ROWS_PARENTS.items()
    }
    assert {i: needs[i]["parent_needs_back"] for i in ROWS_BACK} == ROWS_BACK
    # a needextend filter sees the parent decided where the need is read
    assert needs["R_TWO1"]["status"] == "decided"

    # a need of another project keeps what its record and the needextend give it
    view = SphinxNeedsData(app.env).get_needs_view()
    assert view["EXT_A"]["parent_needs"] == ["EXT_B", "EXT_C"]
    assert view["EXT_B"]["parent_needs_back"] == ["EXT_A"]
    assert view["EXT_C"]["parent_needs_back"] == ["EXT_A"]


# --------------------------------------------------------------------------------------
# target_types on a stated parent (a regression pin: it checks it as a nested one)
# --------------------------------------------------------------------------------------

TARGET_RST = """\
Target types
============

.. req:: An accepted parent
   :id: REQ_1

.. spec:: An unaccepted parent
   :id: SPEC_1

   .. spec:: Nested in an unaccepted parent
      :id: SPEC_4

.. spec:: Stating an accepted parent
   :id: SPEC_2
   :parent_needs: REQ_1

.. spec:: Stating an unaccepted parent
   :id: SPEC_3
   :parent_needs: SPEC_1
"""

TARGET_MD = """\
# Target types

```{req} An accepted parent
:id: REQ_1
```

````{spec} An unaccepted parent
:id: SPEC_1

```{spec} Nested in an unaccepted parent
:id: SPEC_4
```
````

```{spec} Stating an accepted parent
:id: SPEC_2
:parent_needs: REQ_1
```

```{spec} Stating an unaccepted parent
:id: SPEC_3
:parent_needs: SPEC_1
```
"""

TARGET = {"rst": TARGET_RST, "md": TARGET_MD}


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {
                "buildername": "needs",
                "files": [
                    (
                        Path("conf.py"),
                        _conf(
                            m,
                            'needs_links = {"parent_needs": {"target_types": '
                            '["req"]}}\n',
                        ),
                    ),
                    (Path(f"index.{m}"), TARGET[m]),
                ],
            },
            id=m,
        )
        for m in TARGET
    ],
    indirect=True,
)
def test_target_types_check_a_stated_parent(test_app: Sphinx) -> None:
    """A stated parent of a type ``target_types`` refuses is the link finding of
    today, as a nested one is; one it accepts is none."""
    app = test_app
    app.build()
    markup = "md" if Path(app.srcdir, "index.md").exists() else "rst"
    text = TARGET[markup]

    def refused(need_id: str, parent: str) -> str:
        return (
            f"<srcdir>/index.{markup}:{need_line(text, need_id)}: WARNING: Need "
            f"'{need_id}' link '{parent}' in field 'parent_needs': target need type "
            "'spec' is not one of 'req' (or a type inheriting from it) "
            "[needs.link_target_type]"
        )

    assert build_warnings(app) == [
        refused("SPEC_4", "SPEC_1"),
        refused("SPEC_3", "SPEC_1"),
    ]
    needs = needs_by_id(app)
    assert needs["SPEC_2"]["parent_needs"] == ["REQ_1"]
    assert needs["SPEC_3"]["parent_needs"] == ["SPEC_1"]
    assert needs["SPEC_4"]["parent_needs"] == ["SPEC_1"]


# --------------------------------------------------------------------------------------
# Cycles, with a needflow on the page, in both engines
# --------------------------------------------------------------------------------------

#: Cycles a ``needimport`` reads: of one, two and three needs, and a record with a root
#: and itself (sphinx-needs#2656's), which keeps the first and is then no cycle.
CYCLES_IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "I_SELF": {
                    "id": "I_SELF",
                    "type": "req",
                    "title": "Its own parent",
                    "parent_needs": ["I_SELF"],
                },
                "I_TWO_A": {
                    "id": "I_TWO_A",
                    "type": "req",
                    "title": "One of two",
                    "parent_needs": ["I_TWO_B"],
                },
                "I_TWO_B": {
                    "id": "I_TWO_B",
                    "type": "req",
                    "title": "Two of two",
                    "parent_needs": ["I_TWO_A"],
                },
                "I_THREE_A": {
                    "id": "I_THREE_A",
                    "type": "req",
                    "title": "One of three",
                    "parent_needs": ["I_THREE_B"],
                },
                "I_THREE_B": {
                    "id": "I_THREE_B",
                    "type": "req",
                    "title": "Two of three",
                    "parent_needs": ["I_THREE_C"],
                },
                "I_THREE_C": {
                    "id": "I_THREE_C",
                    "type": "req",
                    "title": "Three of three",
                    "parent_needs": ["I_THREE_A"],
                },
                "I_TOP": {"id": "I_TOP", "type": "req", "title": "A root"},
                "I_RSELF": {
                    "id": "I_RSELF",
                    "type": "req",
                    "title": "A root, then itself",
                    "parent_needs": ["I_TOP", "I_RSELF"],
                },
            }
        }
    },
}

#: A need of another project whose record names a local need back: a mixed cycle.
CYCLES_EXTERNAL = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "X_MIX": {
                    "id": "X_MIX",
                    "type": "req",
                    "title": "External, its parent local",
                    "docname": "ext",
                    "parent_needs": ["R_MIX"],
                }
            }
        }
    },
}

CYCLES_RST = """\
Cycles
======

.. req:: Its own parent
   :id: R_SELF
   :parent_needs: R_SELF

.. req:: One of two
   :id: R_TWO_A
   :parent_needs: R_TWO_B

.. req:: Two of two
   :id: R_TWO_B
   :parent_needs: R_TWO_A

.. req:: One of three
   :id: R_THREE_A
   :parent_needs: R_THREE_B

.. req:: Two of three
   :id: R_THREE_B
   :parent_needs: R_THREE_C

.. req:: Three of three
   :id: R_THREE_C
   :parent_needs: R_THREE_A

.. req:: Below a cycle
   :id: R_BELOW
   :parent_needs: R_SELF

.. req:: A root
   :id: R_ROOT

.. req:: A root, then a cycle, by a needextend
   :id: R_RC_A

.. req:: The other half of that cycle
   :id: R_RC_B

.. req:: A local need whose external parent names it back
   :id: R_MIX
   :parent_needs: X_MIX

.. req:: A parent
   :id: R_PAR

.. req:: A child stating it
   :id: R_CHILD
   :parent_needs: R_PAR

.. needextend:: R_RC_A
   :parent_needs: R_ROOT, R_RC_B

.. needextend:: R_RC_B
   :parent_needs: R_RC_A

.. needimport:: cycles.json

.. needflow::
   :engine: {engine}
"""

CYCLES_MD = """\
# Cycles

```{{req}} Its own parent
:id: R_SELF
:parent_needs: R_SELF
```

```{{req}} One of two
:id: R_TWO_A
:parent_needs: R_TWO_B
```

```{{req}} Two of two
:id: R_TWO_B
:parent_needs: R_TWO_A
```

```{{req}} One of three
:id: R_THREE_A
:parent_needs: R_THREE_B
```

```{{req}} Two of three
:id: R_THREE_B
:parent_needs: R_THREE_C
```

```{{req}} Three of three
:id: R_THREE_C
:parent_needs: R_THREE_A
```

```{{req}} Below a cycle
:id: R_BELOW
:parent_needs: R_SELF
```

```{{req}} A root
:id: R_ROOT
```

```{{req}} A root, then a cycle, by a needextend
:id: R_RC_A
```

```{{req}} The other half of that cycle
:id: R_RC_B
```

```{{req}} A local need whose external parent names it back
:id: R_MIX
:parent_needs: X_MIX
```

```{{req}} A parent
:id: R_PAR
```

```{{req}} A child stating it
:id: R_CHILD
:parent_needs: R_PAR
```

```{{needextend}} R_RC_A
:parent_needs: R_ROOT, R_RC_B
```

```{{needextend}} R_RC_B
:parent_needs: R_RC_A
```

```{{needimport}} cycles.json
```

```{{needflow}}
:engine: {engine}
```
"""

CYCLES = {"rst": CYCLES_RST, "md": CYCLES_MD}
ENGINES = ("graphviz", "plantuml")


def cycles_project(markup: str, engine: str) -> dict[str, Any]:
    myst = '"myst_parser", ' if markup == "md" else ""
    conf = (
        f'extensions = [{myst}"sphinx_needs", "sphinxcontrib.plantuml"]\n'
        "needs_build_json = True\n"
        'needs_id_regex = "^[A-Z0-9_]+$"\n'
        'needs_external_needs = [{"base_url": "http://example.org", '
        '"json_path": "external.json"}]\n'
    )
    return {
        "buildername": "html",
        "plantuml": engine == "plantuml",
        "files": [
            (Path("conf.py"), conf),
            (Path(f"index.{markup}"), CYCLES[markup].format(engine=engine)),
            (Path("cycles.json"), json.dumps(CYCLES_IMPORTED)),
            (Path("external.json"), json.dumps(CYCLES_EXTERNAL)),
        ],
    }


#: Each need on a cycle, and the cycle its warning names, from it.
ON_A_CYCLE = {
    "R_SELF": "R_SELF -> R_SELF",
    "R_TWO_A": "R_TWO_A -> R_TWO_B -> R_TWO_A",
    "R_TWO_B": "R_TWO_B -> R_TWO_A -> R_TWO_B",
    "R_THREE_A": "R_THREE_A -> R_THREE_B -> R_THREE_C -> R_THREE_A",
    "R_THREE_B": "R_THREE_B -> R_THREE_C -> R_THREE_A -> R_THREE_B",
    "R_THREE_C": "R_THREE_C -> R_THREE_A -> R_THREE_B -> R_THREE_C",
    "R_MIX": "R_MIX -> X_MIX -> R_MIX",
    "I_SELF": "I_SELF -> I_SELF",
    "I_TWO_A": "I_TWO_A -> I_TWO_B -> I_TWO_A",
    "I_TWO_B": "I_TWO_B -> I_TWO_A -> I_TWO_B",
    "I_THREE_A": "I_THREE_A -> I_THREE_B -> I_THREE_C -> I_THREE_A",
    "I_THREE_B": "I_THREE_B -> I_THREE_C -> I_THREE_A -> I_THREE_B",
    "I_THREE_C": "I_THREE_C -> I_THREE_A -> I_THREE_B -> I_THREE_C",
}

CYCLES_PARENTS = {
    "R_SELF": ["R_SELF"],
    "R_TWO_A": ["R_TWO_B"],
    "R_TWO_B": ["R_TWO_A"],
    "R_THREE_A": ["R_THREE_B"],
    "R_THREE_B": ["R_THREE_C"],
    "R_THREE_C": ["R_THREE_A"],
    "R_BELOW": ["R_SELF"],
    "R_ROOT": [],
    # the first as written: no cycle is left
    "R_RC_A": ["R_ROOT"],
    "R_RC_B": ["R_RC_A"],
    "R_MIX": ["X_MIX"],
    "R_CHILD": ["R_PAR"],
    "I_SELF": ["I_SELF"],
    "I_TWO_A": ["I_TWO_B"],
    "I_TWO_B": ["I_TWO_A"],
    "I_THREE_A": ["I_THREE_B"],
    "I_THREE_B": ["I_THREE_C"],
    "I_THREE_C": ["I_THREE_A"],
    "I_TOP": [],
    "I_RSELF": ["I_TOP"],
}

CYCLES_BACK = {
    "R_SELF": ["R_BELOW", "R_SELF"],
    "R_TWO_A": ["R_TWO_B"],
    "R_TWO_B": ["R_TWO_A"],
    "R_THREE_A": ["R_THREE_C"],
    "R_THREE_B": ["R_THREE_A"],
    "R_THREE_C": ["R_THREE_B"],
    "R_ROOT": ["R_RC_A"],
    "R_RC_A": ["R_RC_B"],
    "R_RC_B": [],
    "R_PAR": ["R_CHILD"],
    "I_SELF": ["I_SELF"],
    "I_TOP": ["I_RSELF"],
    "I_RSELF": [],
}


def capture_flows(app: SphinxTestApp) -> list[str]:
    """The source of each needflow, as the page is written."""
    sources: list[str] = []

    def collect(_app: Any, doctree: nodes.document, _docname: str) -> None:
        sources.extend(
            node["resolved_content"] for node in doctree.findall(NeedflowGraphiz)
        )
        sources.extend(node["uml"] for node in doctree.findall(plantuml))

    app.connect("doctree-resolved", collect, priority=900)
    return sources


_BLOCK_GRAPHVIZ = re.compile(r'^\s*subgraph "cluster_(\S+?)" \{$')
_NODE_GRAPHVIZ = re.compile(r'^\s*"(\S+?)" \[')
_NODE_PUML = re.compile(r'^\s*\S+ "[^"]*" as (\S+) .*?(\{)?$')


def drawn_inside(source: str) -> dict[str, str | None]:
    """Each need a needflow's source draws, and the need it is drawn inside (``None``
    for none), in either engine."""
    inside: dict[str, str | None] = {}
    stack: list[str] = []
    for line in source.splitlines():
        if (match := _BLOCK_GRAPHVIZ.match(line)) is not None:
            inside[match[1]] = stack[-1] if stack else None
            stack.append(match[1])
        elif (match := _NODE_GRAPHVIZ.match(line)) is not None:
            if not stack or stack[-1] != match[1]:
                inside[match[1]] = stack[-1] if stack else None
        elif (match := _NODE_PUML.match(line)) is not None:
            inside[match[1]] = stack[-1] if stack else None
            if match[2]:
                stack.append(match[1])
        elif line.strip() in ("}", "};") and stack:
            # the last ``}`` of a graphviz source closes the graph, no need
            stack.pop()
    return inside


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(cycles_project(m, e), id=f"{m}-{e}")
        for m in CYCLES
        for e in ENGINES
    ],
    indirect=True,
)
def test_cycles_are_reported_and_every_build_finishes(test_app: SphinxTestApp) -> None:
    """A need that is its own ancestor, stated or in a needs.json a ``needimport``
    reads, keeps its parent as stated, and each need on the cycle is reported once; a
    need below a cycle is not on it; a need of another project on a mixed cycle is
    walked through and not reported. The build, with a needflow on the page, finishes
    and draws the needflow, a stated parent's child inside it."""
    app = test_app
    flows = capture_flows(app)
    app.build()
    markup = "md" if Path(app.srcdir, "index.md").exists() else "rst"
    text = CYCLES[markup].format(engine="x")
    imported = directive_line(text, "needimport", "cycles.json")
    extend = directive_line(text, "needextend", "R_RC_A")

    def line(need_id: str) -> int:
        return imported if need_id.startswith("I_") else need_line(text, need_id)

    expected = [
        finding(
            markup,
            line(need_id),
            f"Need '{need_id}' is its own ancestor ({cycle}): it keeps its parent "
            f"'{cycle.split(' -> ')[1]}'",
        )
        for need_id, cycle in ON_A_CYCLE.items()
    ] + [
        finding(
            markup,
            imported,
            "Need 'I_RSELF' is imported with more than one parent ('I_TOP', "
            "'I_RSELF'): it keeps the first, 'I_TOP'",
        ),
        finding(
            markup,
            need_line(text, "R_RC_A"),
            "Need 'R_RC_A' is given more than one parent ('R_ROOT', 'R_RC_B') by a "
            f"needextend (index:{extend}): it keeps the first, 'R_ROOT'",
        ),
    ]
    assert sorted(build_warnings(app)) == sorted(expected)

    needs = needs_by_id(app)
    assert {i: needs[i]["parent_needs"] for i in CYCLES_PARENTS} == CYCLES_PARENTS
    assert {i: needs[i]["parent_needs_back"] for i in CYCLES_BACK} == CYCLES_BACK
    view = SphinxNeedsData(app.env).get_needs_view()
    assert view["X_MIX"]["parent_needs"] == ["R_MIX"]

    # the needflow is drawn (read from the output directory), a stated parent's child
    # inside it
    (flow,) = flows
    assert drawn_inside(flow)["R_CHILD"] == "R_PAR"
    assert drawn_inside(flow)["R_RC_A"] == "R_ROOT"
    assert list(Path(app.outdir, "_images").glob("*.png")) or list(
        Path(app.outdir, "_images").glob("*.svg")
    )


# --------------------------------------------------------------------------------------
# Cycles in a file read by needs_external_needs: no finding; the build finishes. The
# rooted cycles (sphinx-needs#2656's file) overflow a needflow until #2656's fix (the
# first pull request of this stack) is in: this test waits on it.
# --------------------------------------------------------------------------------------

EXTERNAL_CYCLES = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                key: {
                    "id": key,
                    "type": "req",
                    "title": key,
                    "docname": "ext",
                    "parent_needs": parents,
                }
                for key, parents in {
                    "X_SELF": ["X_SELF"],
                    "X_TWO_A": ["X_TWO_B"],
                    "X_TWO_B": ["X_TWO_A"],
                    "X_THREE_A": ["X_THREE_B"],
                    "X_THREE_B": ["X_THREE_C"],
                    "X_THREE_C": ["X_THREE_A"],
                    "X_ROOT": [],
                    "X_RSELF": ["X_ROOT", "X_RSELF"],
                    "X_RTWO_A": ["X_ROOT", "X_RTWO_B"],
                    "X_RTWO_B": ["X_RTWO_A"],
                }.items()
            }
        }
    },
}


def external_conf(markup: str) -> str:
    myst = '"myst_parser", ' if markup == "md" else ""
    return (
        f'extensions = [{myst}"sphinx_needs", "sphinxcontrib.plantuml"]\n'
        'needs_external_needs = [{"base_url": "http://example.org", '
        '"json_path": "external.json"}]\n'
    )


EXTERNAL_FLOW = {
    "rst": "External\n========\n\n.. needflow::\n   :engine: {engine}\n",
    "md": "# External\n\n```{{needflow}}\n:engine: {engine}\n```\n",
}


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {
                "buildername": "html",
                "plantuml": e == "plantuml",
                "files": [
                    (Path("conf.py"), external_conf(m)),
                    (Path(f"index.{m}"), EXTERNAL_FLOW[m].format(engine=e)),
                    (Path("external.json"), json.dumps(EXTERNAL_CYCLES)),
                ],
            },
            id=f"{m}-{e}",
        )
        for m in EXTERNAL_FLOW
        for e in ENGINES
    ],
    indirect=True,
)
def test_external_cycles_stay_as_stated(test_app: SphinxTestApp) -> None:
    """Cycles of one, two and three needs in a file ``needs_external_needs`` reads, and
    the same rooted (two parents, one on the cycle): the values as their records state
    them, no finding, and the build finishes with a needflow on the page.

    Waits on sphinx-needs#2656 (a needflow over a rooted cycle recursed until
    ``RecursionError``), the first pull request of this stack."""
    app = test_app
    flows = capture_flows(app)
    app.build()
    assert build_warnings(app) == []
    view = SphinxNeedsData(app.env).get_needs_view()
    records = EXTERNAL_CYCLES["versions"]["1.0"]["needs"]
    assert {i: view[i]["parent_needs"] for i in records} == {
        i: sorted(r["parent_needs"]) for i, r in records.items()
    }
    assert len(flows) == 1
    assert list(Path(app.outdir, "_images").glob("*.png")) or list(
        Path(app.outdir, "_images").glob("*.svg")
    )


# --------------------------------------------------------------------------------------
# A warm rebuild, and an environment from before
# --------------------------------------------------------------------------------------

WARM_RST = """\
Warm
====

.. req:: The parent
   :id: R_PAR

   .. req:: Nested, stating another parent
      :id: R_NEST
      :parent_needs: R_OTH
      :unknown_option: x

.. req:: Another need
   :id: R_OTH

.. req:: A child stating its parent
   :id: R_CHILD
   :parent_needs: R_PAR

.. req:: Appended to
   :id: R_APP
   :parent_needs: R_PAR
   :links: R_NONE

.. req:: Its own parent
   :id: R_SELF
   :parent_needs: R_SELF

.. needextend:: R_APP
   :+parent_needs: R_OTH
"""


def test_a_warm_rebuild_reports_as_every_warning_of_its_kind(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The option is decided where the need is read, so its warning is a read-time
    warning: a warm rebuild of an unchanged project does not read the page again, and
    does not repeat it, as it does not repeat the directive's ``Unknown option``. The
    decisions of post-processing -- a needextend's, a cycle's -- are reported again
    exactly when a dead link is. The stored values are the same in both builds."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(_conf("rst"), encoding="utf-8")
    (srcdir / "index.rst").write_text(WARM_RST, encoding="utf-8")

    def build(*, fresh: bool) -> tuple[list[str], dict[str, Any]]:
        app = make_app("needs", srcdir=srcdir, freshenv=fresh)
        try:
            app.build()
            return build_warnings(app), needs_by_id(app)
        finally:
            app.cleanup()

    line = lambda need_id: need_line(WARM_RST, need_id)  # noqa: E731
    read_time = [
        f"<srcdir>/index.rst:{line('R_NEST')}: WARNING: Unknown option "
        "'unknown_option' [needs.directive]",
        finding(
            "rst",
            line("R_NEST"),
            "Need 'R_NEST' is written in 'R_PAR' and states the parent 'R_OTH': it "
            "keeps 'R_PAR', the need it is written in",
        ),
    ]
    every_build = [
        finding(
            "rst",
            line("R_APP"),
            "Need 'R_APP' has the parent 'R_PAR' and a needextend (index:"
            f"{directive_line(WARM_RST, 'needextend', 'R_APP')}) appends the parent "
            "'R_OTH': it keeps 'R_PAR'",
        ),
        finding(
            "rst",
            line("R_SELF"),
            "Need 'R_SELF' is its own ancestor (R_SELF -> R_SELF): it keeps its parent "
            "'R_SELF'",
        ),
        f"<srcdir>/index.rst:{line('R_APP')}: WARNING: Need 'R_APP' has unknown "
        "outgoing link 'R_NONE' in field 'links' [needs.link_outgoing]",
    ]
    parents = {
        "R_NEST": ["R_PAR"],
        "R_CHILD": ["R_PAR"],
        "R_APP": ["R_PAR"],
        "R_SELF": ["R_SELF"],
    }

    warnings, needs = build(fresh=True)
    assert sorted(warnings) == sorted(read_time + every_build)
    assert {i: needs[i]["parent_needs"] for i in parents} == parents

    warnings, needs = build(fresh=False)
    # whether post-processing reports again over an unchanged project is Sphinx's to
    # decide (Sphinx 7's needs builder does not, 8 and 9 do): its findings come exactly
    # when the dead link's do, and the read-time ones never
    assert sorted(warnings) == sorted(
        every_build if every_build[-1] in warnings else []
    )
    assert {i: needs[i]["parent_needs"] for i in parents} == parents


def test_an_environment_from_before_is_read_again(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """An environment pickled by an ``ENV_DATA_VERSION`` that dropped a written
    ``:parent_needs:`` is read again, so an unchanged document gives the stated parent.

    The first build pickles the environment; it is then rewritten as version
    ``DROPPED_THE_OPTION`` left it -- its number, and the stated parent dropped -- and
    the second build, over the unchanged source, must not reuse it.
    """
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(_conf("rst"), encoding="utf-8")
    (srcdir / "index.rst").write_text(WARM_RST, encoding="utf-8")

    def build(*, fresh: bool) -> tuple[dict[str, Any], Path]:
        app = make_app("needs", srcdir=srcdir, freshenv=fresh)
        try:
            app.build()
            return needs_by_id(app), Path(app.doctreedir)
        finally:
            app.cleanup()

    needs, doctreedir = build(fresh=True)
    assert needs["R_CHILD"]["parent_needs"] == ["R_PAR"]

    pickled = doctreedir / "environment.pickle"
    with pickled.open("rb") as stream:
        env = pickle.load(stream)
    assert data.ENV_DATA_VERSION > DROPPED_THE_OPTION
    env.version = {**env.version, "sphinx_needs": DROPPED_THE_OPTION}
    env._needs_all_needs["R_CHILD"]["parent_needs"] = []
    with pickled.open("wb") as stream:
        pickle.dump(env, stream, pickle.HIGHEST_PROTOCOL)

    needs, _ = build(fresh=False)
    assert needs["R_CHILD"]["parent_needs"] == ["R_PAR"]


# --------------------------------------------------------------------------------------
# A long chain: the cycle pass is iterative
# --------------------------------------------------------------------------------------

#: Longer than Python's default recursion limit (1000): a recursive walk overflows.
CHAIN = 3000


def chain_project() -> list[tuple[Path, str]]:
    """A needs.json of ``CHAIN`` needs, each the parent of the one before, the last its
    own parent."""
    records = {
        f"C_{i:04}": {
            "id": f"C_{i:04}",
            "type": "req",
            "title": f"Link {i}",
            "parent_needs": [f"C_{min(i + 1, CHAIN - 1):04}"],
        }
        for i in range(CHAIN)
    }
    return [
        (Path("conf.py"), _conf("rst")),
        (Path("index.rst"), "Chain\n=====\n\n.. needimport:: chain.json\n"),
        (
            Path("chain.json"),
            json.dumps(
                {"current_version": "1.0", "versions": {"1.0": {"needs": records}}}
            ),
        ),
    ]


@pytest.mark.parametrize(
    "test_app", [{"buildername": "needs", "files": chain_project()}], indirect=True
)
def test_a_long_chain_below_a_cycle(test_app: Sphinx) -> None:
    """A chain of needs longer than the recursion limit, its top its own parent: the
    build finishes, and the one need on the cycle is reported, none below it."""
    app = test_app
    app.build()
    last = f"C_{CHAIN - 1:04}"
    assert build_warnings(app) == [
        finding(
            "rst",
            4,
            f"Need '{last}' is its own ancestor ({last} -> {last}): it keeps its "
            f"parent '{last}'",
        )
    ]
    needs = needs_by_id(app)
    assert needs["C_0000"]["parent_needs"] == ["C_0001"]
    assert needs[last]["parent_needs"] == [last]


# --------------------------------------------------------------------------------------
# Corners: parts and conditions, nothing appended, computed parents, an import in a need
# --------------------------------------------------------------------------------------

#: The records of a ``needimport`` written inside the need ``R_HOST``: ``R_I_KEPT``'s
#: record parent is created by the import (a stated parent, not nested); ``R_I_FALL``'s is
#: not in the file, so it falls back to the host (nested in it), as ``R_I_TOP`` does.
CORNERS_IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "R_I_TOP": {"id": "R_I_TOP", "type": "req", "title": "Top"},
                "R_I_KEPT": {
                    "id": "R_I_KEPT",
                    "type": "req",
                    "title": "Its record parent kept",
                    "parent_needs": ["R_I_TOP"],
                },
                "R_I_FALL": {
                    "id": "R_I_FALL",
                    "type": "req",
                    "title": "Its record parent not in the file",
                    "parent_needs": ["R_I_GONE"],
                },
            }
        }
    },
}

CORNERS_RST = """\
Corners
=======

.. req:: The parent
   :id: R_PAR

   :np:`(p1) a part of the parent`

   .. req:: Nested, its parent's part stated
      :id: R_NEST_PART
      :parent_needs: R_PAR.p1

   .. req:: Nested, its parent with a condition stated
      :id: R_NEST_COND
      :parent_needs: R_PAR[status == "open"]

   .. req:: Nested, another need's part stated
      :id: R_NEST_OPART
      :parent_needs: R_OTH.o1

   .. req:: Nested, nothing appended
      :id: R_NEST_EMPTY

   .. req:: Nested, a computed parent that computes the nesting
      :id: R_NEST_DYN
      :links: R_PAR
      :parent_needs: [[copy("links")]]

.. req:: Another need
   :id: R_OTH

   :np:`(o1) a part of the other need`

.. req:: A part, then its need, stated
   :id: R_PARTS
   :parent_needs: R_OTH.o1, R_OTH

.. req:: A parent stated with a condition it fails
   :id: R_COND
   :parent_needs: R_OTH[status == "open"]

.. req:: Nothing appended to no parent
   :id: R_EMPTY1

.. req:: Nothing appended to a parent
   :id: R_EMPTY2
   :parent_needs: R_PAR

.. req:: A computed parent computing two
   :id: R_DYN2
   :links: R_PAR, R_OTH
   :parent_needs: [[copy("links")]]

.. req:: Given a computed parent computing two by a needextend
   :id: R_DYN_EXT
   :links: R_PAR, R_OTH

.. req:: A computed parent computing none, then one appended
   :id: R_DYN0_APP
   :parent_needs: [[copy("links")]]

.. req:: A computed parent computing one, then one appended
   :id: R_DYN1_APP
   :links: R_OTH
   :parent_needs: [[copy("links")]]

.. req:: The host of an import
   :id: R_HOST

   .. needimport:: corners.json

.. needextend:: R_NEST_EMPTY
   :+parent_needs:

.. needextend:: R_EMPTY1
   :+parent_needs:

.. needextend:: R_EMPTY2
   :+parent_needs:

.. needextend:: R_DYN_EXT
   :parent_needs: [[copy("links")]]

.. needextend:: R_DYN0_APP
   :+parent_needs: R_PAR

.. needextend:: R_DYN1_APP
   :+parent_needs: R_PAR

.. needextend:: R_I_KEPT
   :parent_needs: R_OTH

.. needextend:: R_I_FALL
   :parent_needs: R_OTH
"""

CORNERS_MD = """\
# Corners

`````{req} The parent
:id: R_PAR

{np}`(p1) a part of the parent`

```{req} Nested, its parent's part stated
:id: R_NEST_PART
:parent_needs: R_PAR.p1
```

```{req} Nested, its parent with a condition stated
:id: R_NEST_COND
:parent_needs: R_PAR[status == "open"]
```

```{req} Nested, another need's part stated
:id: R_NEST_OPART
:parent_needs: R_OTH.o1
```

```{req} Nested, nothing appended
:id: R_NEST_EMPTY
```

```{req} Nested, a computed parent that computes the nesting
:id: R_NEST_DYN
:links: R_PAR
:parent_needs: [[copy("links")]]
```
`````

````{req} Another need
:id: R_OTH

{np}`(o1) a part of the other need`
````

```{req} A part, then its need, stated
:id: R_PARTS
:parent_needs: R_OTH.o1, R_OTH
```

```{req} A parent stated with a condition it fails
:id: R_COND
:parent_needs: R_OTH[status == "open"]
```

```{req} Nothing appended to no parent
:id: R_EMPTY1
```

```{req} Nothing appended to a parent
:id: R_EMPTY2
:parent_needs: R_PAR
```

```{req} A computed parent computing two
:id: R_DYN2
:links: R_PAR, R_OTH
:parent_needs: [[copy("links")]]
```

```{req} Given a computed parent computing two by a needextend
:id: R_DYN_EXT
:links: R_PAR, R_OTH
```

```{req} A computed parent computing none, then one appended
:id: R_DYN0_APP
:parent_needs: [[copy("links")]]
```

```{req} A computed parent computing one, then one appended
:id: R_DYN1_APP
:links: R_OTH
:parent_needs: [[copy("links")]]
```

````{req} The host of an import
:id: R_HOST

```{needimport} corners.json
```
````

```{needextend} R_NEST_EMPTY
:+parent_needs:
```

```{needextend} R_EMPTY1
:+parent_needs:
```

```{needextend} R_EMPTY2
:+parent_needs:
```

```{needextend} R_DYN_EXT
:parent_needs: [[copy("links")]]
```

```{needextend} R_DYN0_APP
:+parent_needs: R_PAR
```

```{needextend} R_DYN1_APP
:+parent_needs: R_PAR
```

```{needextend} R_I_KEPT
:parent_needs: R_OTH
```

```{needextend} R_I_FALL
:parent_needs: R_OTH
```
"""

CORNERS = {"rst": CORNERS_RST, "md": CORNERS_MD}

#: Each need's stored ``parent_needs`` once built.
CORNERS_PARENTS: dict[str, list[str]] = {
    # nested: compared with the nesting by need id; the nesting is kept as it is
    "R_NEST_PART": ["R_PAR"],
    "R_NEST_COND": ["R_PAR"],
    "R_NEST_OPART": ["R_PAR"],
    "R_NEST_EMPTY": ["R_PAR"],
    "R_NEST_DYN": ["R_PAR"],
    # a part and its need are one parent: the first as written, its part kept
    "R_PARTS": ["R_OTH.o1"],
    # a stated parent is checked as any link is: one failing its condition is kept,
    # and reported by the link checks
    "R_COND": ['R_OTH[status == "open"]'],
    # an append of nothing changes nothing
    "R_EMPTY1": [],
    "R_EMPTY2": ["R_PAR"],
    # a computed value giving more than one parent keeps the first it computes
    "R_DYN2": ["R_PAR"],
    "R_DYN_EXT": ["R_PAR"],
    # an append onto a computed parent: the first of what it computes, then the
    # appended; one computing nothing leaves the appended one
    "R_DYN0_APP": ["R_PAR"],
    "R_DYN1_APP": ["R_OTH"],
    # an import in a need: a kept record parent is stated (a needextend replaces it,
    # P5); a record parent not in the file falls back to the host, the nesting
    "R_I_TOP": ["R_HOST"],
    "R_I_KEPT": ["R_OTH"],
    "R_I_FALL": ["R_HOST"],
}


def corners_findings(markup: str) -> list[str]:
    text = CORNERS[markup]
    imported = directive_line(text, "needimport", "corners.json")

    def at(need_id: str, message: str) -> str:
        line = imported if need_id.startswith("R_I_") else need_line(text, need_id)
        return finding(markup, line, message)

    kept = "it keeps 'R_PAR', the need it is written in"
    return sorted(
        [
            at(
                "R_NEST_OPART",
                f"Need 'R_NEST_OPART' is written in 'R_PAR' and states the parent "
                f"'R_OTH.o1': {kept}",
            ),
            # decided where the need is read, before any computed value is: reported
            # whatever it computes
            at(
                "R_NEST_DYN",
                f"Need 'R_NEST_DYN' is written in 'R_PAR' and states a computed parent: "
                f"{kept}",
            ),
            # not a parent finding: the link checks report it, as for any link
            f"<srcdir>/index.{markup}:{need_line(text, 'R_COND')}: WARNING: Need "
            "'R_COND' link 'R_OTH' in field 'parent_needs': condition 'status == "
            "\"open\"' not satisfied by target need 'R_OTH' "
            "[needs.link_condition_failed]",
            at(
                "R_DYN2",
                "Need 'R_DYN2' has more than one parent ('R_PAR', 'R_OTH'): it keeps the "
                "first, 'R_PAR'",
            ),
            at(
                "R_DYN_EXT",
                "Need 'R_DYN_EXT' has more than one parent ('R_PAR', 'R_OTH'): it keeps "
                "the first, 'R_PAR'",
            ),
            at(
                "R_DYN1_APP",
                "Need 'R_DYN1_APP' has more than one parent ('R_OTH', 'R_PAR'): it keeps "
                "the first, 'R_OTH'",
            ),
            at(
                "R_I_FALL",
                "Need 'R_I_FALL' is written in 'R_HOST' and a needextend (index:"
                f"{directive_line(text, 'needextend', 'R_I_FALL')}) replaces its parent "
                "with 'R_OTH': it keeps 'R_HOST', the need it is written in",
            ),
        ]
    )


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {
                "buildername": "needs",
                "files": [
                    (Path("conf.py"), _conf(m)),
                    (Path(f"index.{m}"), CORNERS[m]),
                    (Path("corners.json"), json.dumps(CORNERS_IMPORTED)),
                ],
            },
            id=m,
        )
        for m in CORNERS
    ],
    indirect=True,
)
def test_the_corners_of_the_rule(test_app: Sphinx) -> None:
    """Parts and conditions are compared by need id; a stated parent failing its
    condition is kept and reported by the link checks; an append of nothing changes
    nothing; a computed parent is decided once computed, an append onto one too; a
    ``needimport`` in a need gives its kept record parents as stated and the rest the
    need it is written in."""
    app = test_app
    app.build()
    markup = "md" if Path(app.srcdir, "index.md").exists() else "rst"
    assert sorted(build_warnings(app)) == corners_findings(markup)
    needs = needs_by_id(app)
    assert {i: needs[i]["parent_needs"] for i in CORNERS_PARENTS} == CORNERS_PARENTS
    assert needs["R_OTH"]["parent_needs_back"] == [
        "R_COND",
        "R_DYN1_APP",
        "R_I_KEPT",
        "R_PARTS",
    ]
    assert needs["R_HOST"]["parent_needs_back"] == ["R_I_FALL", "R_I_TOP"]


def _cycle_import(size: int) -> str:
    """A ``needimport`` file of one cycle of ``size`` needs, ``L_00`` -> ``L_01`` ->
    … -> ``L_00``."""
    return json.dumps(
        {
            "current_version": "1.0",
            "versions": {
                "1.0": {
                    "needs": {
                        f"L_{i:02}": {
                            "id": f"L_{i:02}",
                            "type": "req",
                            "title": f"Link {i}",
                            "parent_needs": [f"L_{(i + 1) % size:02}"],
                        }
                        for i in range(size)
                    }
                }
            },
        }
    )


#: Each cycle's size, and how the warning of ``L_00`` names it: whole up to ten
#: needs, then the first ten and how many it has.
CYCLE_NAMES = {
    10: "L_00 -> L_01 -> L_02 -> L_03 -> L_04 -> L_05 -> L_06 -> L_07 -> "
    "L_08 -> L_09 -> L_00",
    11: "L_00 -> L_01 -> L_02 -> L_03 -> L_04 -> L_05 -> L_06 -> L_07 -> "
    "L_08 -> L_09 -> … (11 needs)",
    12: "L_00 -> L_01 -> L_02 -> L_03 -> L_04 -> L_05 -> L_06 -> L_07 -> "
    "L_08 -> L_09 -> … (12 needs)",
}


@pytest.mark.parametrize(
    ("test_app", "size"),
    [
        pytest.param(
            {
                "buildername": "needs",
                "files": [
                    (Path("conf.py"), _conf("rst")),
                    (Path("index.rst"), "Cycle\n=====\n\n.. needimport:: cycle.json\n"),
                    (Path("cycle.json"), _cycle_import(size)),
                ],
            },
            size,
            id=f"{size}-needs",
        )
        for size in CYCLE_NAMES
    ],
    indirect=["test_app"],
)
def test_a_long_cycle_is_named_in_part(test_app: Sphinx, size: int) -> None:
    """A warning names at most ten needs of its cycle, then how many it has, so a long
    cycle's warnings stay short; a cycle of exactly ten is named whole, and the cut
    starts at eleven."""
    app = test_app
    app.build()
    warnings = build_warnings(app)
    assert len(warnings) == size
    assert warnings[0] == finding(
        "rst",
        4,
        f"Need 'L_00' is its own ancestor ({CYCLE_NAMES[size]}): it keeps its parent "
        "'L_01'",
    )


# --------------------------------------------------------------------------------------
# A hidden import decides and reports the parents of its records as the visible one does
# --------------------------------------------------------------------------------------

#: Records with two kept parents, a cycle of one, and a parent not in the file (the
#: need then falls back to the host need of the import).
HIDDEN_IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "I_PAR": {"id": "I_PAR", "type": "req", "title": "First"},
                "I_OTH": {"id": "I_OTH", "type": "req", "title": "Second"},
                "I_TWO": {
                    "id": "I_TWO",
                    "type": "req",
                    "title": "Two kept parents",
                    "parent_needs": ["I_PAR", "I_OTH"],
                },
                "I_SELF": {
                    "id": "I_SELF",
                    "type": "req",
                    "title": "Its own parent",
                    "parent_needs": ["I_SELF"],
                },
                "I_FALL": {
                    "id": "I_FALL",
                    "type": "req",
                    "title": "Its parent not in the file",
                    "parent_needs": ["I_GONE"],
                },
            }
        }
    },
}


def hidden_page(markup: str, *, hide: bool) -> str:
    """A host need holding the import, after the one needextend (so ``:hide:`` moves
    no line a warning names)."""
    if markup == "rst":
        return (
            "Hidden\n======\n\n.. needextend:: I_FALL\n   :parent_needs: I_PAR\n\n"
            ".. req:: The host\n   :id: R_HOST\n\n   .. needimport:: hidden.json\n"
            + ("      :hide:\n" if hide else "")
        )
    return (
        "# Hidden\n\n```{needextend} I_FALL\n:parent_needs: I_PAR\n```\n\n"
        "````{req} The host\n:id: R_HOST\n\n```{needimport} hidden.json\n"
        + (":hide:\n" if hide else "")
        + "```\n````\n"
    )


@pytest.mark.parametrize("markup", ["rst", "md"])
def test_a_hidden_import_decides_parents_as_the_visible_one(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, markup: str
) -> None:
    """The parent of an imported need is decided where the import keeps its record
    parents, and on the stored needs after it, whether the import is hidden or not:
    the same ``needs.parent_needs`` findings, at the same lines, and the same parents
    (sphinx-needs#2658 holds a hidden import's other findings to the visible one's)."""

    def build(*, hide: bool) -> tuple[list[str], dict[str, Any]]:
        srcdir = tmp_path / ("hidden" if hide else "visible")
        srcdir.mkdir()
        (srcdir / "conf.py").write_text(_conf(markup), encoding="utf-8")
        (srcdir / f"index.{markup}").write_text(
            hidden_page(markup, hide=hide), encoding="utf-8"
        )
        (srcdir / "hidden.json").write_text(
            json.dumps(HIDDEN_IMPORTED), encoding="utf-8"
        )
        app = make_app("needs", srcdir=srcdir, freshenv=True)
        try:
            app.build()
            return build_warnings(app), needs_by_id(app)
        finally:
            app.cleanup()

    visible, visible_needs = build(hide=False)
    hidden, hidden_needs = build(hide=True)
    text = hidden_page(markup, hide=False)
    imported = directive_line(text, "needimport", "hidden.json")
    extend = directive_line(text, "needextend", "I_FALL")
    assert sorted(visible) == sorted(
        [
            finding(
                markup,
                imported,
                "Need 'I_TWO' is imported with more than one parent ('I_PAR', "
                "'I_OTH'): it keeps the first, 'I_PAR'",
            ),
            finding(
                markup,
                imported,
                f"Need 'I_FALL' is written in 'R_HOST' and a needextend (index:{extend}) "
                "replaces its parent with 'I_PAR': it keeps 'R_HOST', the need it is "
                "written in",
            ),
            finding(
                markup,
                imported,
                "Need 'I_SELF' is its own ancestor (I_SELF -> I_SELF): it keeps its "
                "parent 'I_SELF'",
            ),
        ]
    )
    assert hidden == visible
    parents = {key: need["parent_needs"] for key, need in visible_needs.items()}
    assert parents == {
        "R_HOST": [],
        "I_PAR": ["R_HOST"],
        "I_OTH": ["R_HOST"],
        "I_TWO": ["I_PAR"],
        "I_SELF": ["I_SELF"],
        "I_FALL": ["R_HOST"],
    }
    assert {key: need["parent_needs"] for key, need in hidden_needs.items()} == parents
