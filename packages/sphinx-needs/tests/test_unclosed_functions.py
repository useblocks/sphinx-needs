"""A value that opens a function and does not close it is text (#2120).

An opener (``[[``, ``<<``, ``<{``) with no closer (``]]``, ``>>``, ``}>``) after it opens
nothing: it is two characters of the value, which is kept as written, with one
``needs.unclosed_function`` warning where the value is written. Before 9.5.0 the text
after such an opener was applied as the call it looked like, silently, whenever it
parsed (``:status: [[copy("id")`` set the need's id), and a lone ``<<`` in a variant
field ate the text after it.

Each route a value arrives by is here once, in reStructuredText and in MyST: a need's
own option, a ``needextend`` (the option is kept, as text), a field's ``default`` and
``predicates`` (once for the declaration, never for each need it applies to; in
``needs_fields``, ``ubproject.toml``, ``needs_global_options`` and a need type's
declaration), a ``needimport`` and ``needs_external_needs`` record, and ``create_need``. The
closed calls and the values without an opener are the controls: unchanged, unreported.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sphinx.application import Sphinx

from sphinx_needs_testkit import build_warnings
from tests.util import needs_by_id

_SUBTYPE = "[needs.unclosed_function]"
_OPENED = {
    "[[": "a dynamic function with '[[' that is not closed by ']]'",
    "<<": "a variant function with '<<' that is not closed by '>>'",
    "<{": "a variant data reference with '<{' that is not closed by '}>'",
}


def _unclosed(where: str, value: str, opener: str = "[[") -> str:
    """The warning for *value*, at *where* (``<file>:<line>: `` or nothing), with the
    subject it names."""
    return (
        f"{where}WARNING: {{}}: the value {value!r} opens {_OPENED[opener]}; "
        f"it is kept as text {_SUBTYPE}"
    )


def _at(text: str, marker: str, file: str) -> str:
    """The location prefix of the line of *text* that starts with *marker*."""
    lines = text.splitlines()
    (line,) = [no for no, line in enumerate(lines, 1) if line.startswith(marker)]
    return f"<srcdir>/{file}:{line}: "


UNCLOSED = '[[copy("id")'
VARIANT = "<<va:open, closed"

CONF = """\
from docutils.parsers.rst import Directive

from sphinx_needs.api import create_need
from sphinx_needs.need_item import NeedItemSource, NeedSourceHop, NeedSourcePhysical

extensions = ["sphinx_needs", "myst_parser"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
needs_build_json = True
# the external needs are written too
needs_builder_filter = ""
needs_variants = {"va": "True"}
needs_variant_data = {"x": "OWN_S"}
needs_fields = {
    "status": {"parse_variants": True},
    "tags": {"parse_variants": True},
    "xs": {"schema": {"type": "string"}, "parse_variants": True},
    "xa": {
        "schema": {"type": "array", "items": {"type": "string"}},
        "parse_variants": True,
    },
    "xi": {"schema": {"type": "integer"}, "parse_variants": True},
    "d_df": {"schema": {"type": "string"}, "default": '[[copy("id")'},
    "d_arr": {
        "schema": {"type": "array", "items": {"type": "string"}},
        "default": 'a, [[copy("id")',
    },
    # a list is data: its unclosed item is already its text, and not reported
    "d_list": {
        "schema": {"type": "array", "items": {"type": "string"}},
        "default": ["a", '[[copy("id")'],
    },
    # the controls: a closed call, and a closed reference with an extra brace,
    # applied on every need
    "d_ok": {"schema": {"type": "string"}, "default": '[[copy("id")]]'},
    "d_vd": {
        "schema": {"type": "string"},
        "parse_variants": True,
        "default": "<{ var.x }}>",
    },
    "p_vf": {
        "schema": {"type": "string"},
        "parse_variants": True,
        "predicates": [("status == 'pred'", "<<va:open, closed")],
    },
}
needs_links = {"rel": {"parse_variants": True}}
needs_external_needs = [
    {"json_path": "needs.json", "base_url": "http://x", "id_prefix": "EXT_"}
]


class ApiNeed(Directive):
    def run(self):
        env = self.state.document.settings.env
        _, nodes = create_need(
            env.app,
            self.state,
            NeedItemSource.from_directive(self),
            "req",
            "Api, located",
            id="API_LOC",
            fields={"status": '[[copy("id")'},
        )
        return nodes


def _unlocated(app, env):
    create_need(
        app,
        None,
        NeedItemSource(
            (NeedSourceHop(kind="external", physical=NeedSourcePhysical(url="http://x")),)
        ),
        "req",
        "Api, unlocated",
        id="API_EXT",
        fields={"status": "<<va:open, closed"},
    )


def setup(app):
    app.add_directive("apineed", ApiNeed)
    app.connect("env-updated", _unlocated)
"""

INDEX = """\
Index
=====

.. toctree::

   page

.. req:: Own string
   :id: OWN_S
   :status: [[copy("id")

.. req:: Own extra string
   :id: OWN_XS
   :xs: <<va:open, closed

.. req:: Own array
   :id: OWN_A
   :tags: a, <<va:open, closed

.. req:: Own extra array
   :id: OWN_XA
   :xa: a, [[copy("id")

.. req:: Own integer
   :id: OWN_XI
   :xi: [[copy("id")

.. req:: Own link
   :id: OWN_L
   :links: [[copy("id")

.. req:: Own variant link
   :id: OWN_R
   :rel: OWN_S, <<va:OWN_A, OWN_XA

.. req:: Closed call, unclosed tail
   :id: OWN_M
   :status: [[copy("id")]] mid [[copy("title")

.. req:: Lone opener
   :id: OWN_LTLT
   :status: a << b

.. req:: Text before an opener
   :id: C2_TEXT
   :status: see [[note

.. req:: Opener before a comma
   :id: C2_COMMA
   :tags: [[copy("id"), b

.. req:: Unparsable inside
   :id: C2_INSIDE
   :status: [[copy(need.id)

.. req:: Closed
   :id: CTL_C
   :status: [[copy("id")]]
   :xs: <<va:open, closed>>
   :tags: a, [[copy("id")]]

.. req:: No opener
   :id: CTL_N
   :status: a >> b
   :xs: a ]] b

.. req:: Closed reference, extra brace
   :id: CTL_VD
   :status: <{ var.x }}>
   :xa: a, <{var.x}}>
   :rel: <{ var.x }}>

.. req:: Predicate one
   :id: PRED_1
   :status: pred

.. req:: Predicate two
   :id: PRED_2
   :status: pred

.. req:: Extended
   :id: EXT_T
   :status: open
   :tags: a

.. needextend:: EXT_T
   :xs: [[copy("id")
   :+status: <<va:x, y
   :+tags: [[copy("id")
   :+links: [[copy("id")
   :xi: [[copy("id")

.. apineed::

.. needimport:: needs.json
   :id_prefix: IMP_
"""

PAGE = """\
# Page

```{req} MyST own
:id: MD_OWN
:status: [[copy("id")
```

```{needextend} MD_OWN
:xs: <<va:open, closed
```
"""

RECORDS = json.dumps(
    {
        "current_version": "1.0",
        "versions": {
            "1.0": {
                "needs": {
                    "R_U": {
                        "id": "R_U",
                        "type": "req",
                        "title": "Record, unclosed",
                        "status": '[[copy("id")',
                        "xa": ["a", '[[copy("id")'],
                    },
                    "R_C": {
                        "id": "R_C",
                        "type": "req",
                        "title": "Record, closed",
                        "status": '[[copy("id")]]',
                    },
                }
            }
        },
    }
)


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), CONF),
                (Path("index.rst"), INDEX),
                (Path("page.md"), PAGE),
                (Path("needs.json"), RECORDS),
            ],
        }
    ],
    indirect=True,
)
def test_every_route(test_app: Sphinx):
    """Every route: the value as written, one warning where it is written; a default
    or predicate once for its declaration, however many needs it applies to."""
    app = test_app
    app.build()

    def rst(marker: str) -> str:
        return _at(INDEX, marker, "index.rst")

    # a need is located at its directive, the line before its ``:id:``
    own = {
        need_id: f"<srcdir>/index.rst:{INDEX.splitlines().index(f'   :id: {need_id}')}: "
        for need_id in (
            "OWN_S",
            "OWN_XS",
            "OWN_A",
            "OWN_XA",
            "OWN_XI",
            "OWN_L",
            "OWN_R",
            "OWN_M",
            "OWN_LTLT",
            "C2_TEXT",
            "C2_COMMA",
            "C2_INSIDE",
        )
    }
    extend = rst(".. needextend:: EXT_T")
    md_need = _at(PAGE, "```{req} MyST own", "page.md")
    md_extend = _at(PAGE, "```{needextend} MD_OWN", "page.md")
    expected = [
        # a default and a predicate: once each, unlocated, as the configuration's
        # other findings; d_list (a list) and d_ok (closed) are not reported
        _unclosed("", UNCLOSED).format("needs_fields['d_df']['default']"),
        _unclosed("", 'a, [[copy("id")').format("needs_fields['d_arr']['default']"),
        _unclosed("", VARIANT, "<<").format("needs_fields['p_vf']['predicates']"),
        # a need's own option, at the need
        _unclosed(own["OWN_S"], UNCLOSED).format("Field 'status' of need 'OWN_S'"),
        _unclosed(own["OWN_XS"], VARIANT, "<<").format("Field 'xs' of need 'OWN_XS'"),
        _unclosed(own["OWN_A"], "a, <<va:open, closed", "<<").format(
            "Field 'tags' of need 'OWN_A'"
        ),
        _unclosed(own["OWN_XA"], 'a, [[copy("id")').format(
            "Field 'xa' of need 'OWN_XA'"
        ),
        # an integer: as before, the text does not convert, and nothing more
        f"{own['OWN_XI']}WARNING: Need could not be created: Field 'xi' is invalid: "
        "Cannot convert '[[copy(\"id\")' to integer [needs.create_need]",
        _unclosed(own["OWN_L"], UNCLOSED).format("Link type 'links' of need 'OWN_L'"),
        _unclosed(own["OWN_R"], "OWN_S, <<va:OWN_A, OWN_XA", "<<").format(
            "Link type 'rel' of need 'OWN_R'"
        ),
        _unclosed(own["OWN_M"], '[[copy("id")]] mid [[copy("title")').format(
            "Field 'status' of need 'OWN_M'"
        ),
        _unclosed(own["OWN_LTLT"], "a << b", "<<").format(
            "Field 'status' of need 'OWN_LTLT'"
        ),
        # refused before (the need was not created): now created, with the text
        _unclosed(own["C2_TEXT"], "see [[note").format(
            "Field 'status' of need 'C2_TEXT'"
        ),
        _unclosed(own["C2_COMMA"], '[[copy("id"), b').format(
            "Field 'tags' of need 'C2_COMMA'"
        ),
        # parsed as a call before, which named no field and resolved to nothing
        # (needs.dynamic_function): now the text
        _unclosed(own["C2_INSIDE"], "[[copy(need.id)").format(
            "Field 'status' of need 'C2_INSIDE'"
        ),
        # a needextend, at the directive, each option kept as text
        _unclosed(extend, UNCLOSED).format("Option 'xs'"),
        _unclosed(extend, "<<va:x, y", "<<").format("Option '+status'"),
        _unclosed(extend, UNCLOSED).format("Option '+tags'"),
        _unclosed(extend, UNCLOSED).format("Option '+links'"),
        # an integer: as before, the option is skipped, and nothing more
        f"{extend}WARNING: Invalid value for 'xi' option: "
        "Cannot convert '[[copy(\"id\")' to integer [needs.needextend]",
        # create_need, at its caller's location
        _unclosed(rst(".. apineed::"), UNCLOSED).format(
            "Field 'status' of need 'API_LOC'"
        ),
        # a needimport record's string, at the directive; its list is data
        _unclosed(rst(".. needimport:: needs.json"), UNCLOSED).format(
            "Field 'status' of need 'IMP_R_U'"
        ),
        # MyST, the same
        _unclosed(md_need, UNCLOSED).format("Field 'status' of need 'MD_OWN'"),
        _unclosed(md_extend, VARIANT, "<<").format("Option 'xs'"),
        # an external record, and create_need with no location: unlocated
        _unclosed("", UNCLOSED).format("Field 'status' of need 'EXT_R_U'"),
        _unclosed("", VARIANT, "<<").format("Field 'status' of need 'API_EXT'"),
        # the text kept as a link names no need
        f"{own['OWN_L']}WARNING: Need 'OWN_L' has unknown outgoing link "
        "'[[copy(\"id\")' in field 'links' [needs.link_outgoing]",
        f"{own['OWN_R']}WARNING: Need 'OWN_R' has unknown outgoing link "
        "'<<va:OWN_A' in field 'rel' [needs.link_outgoing]",
        f"{rst('.. req:: Extended')}WARNING: Need 'EXT_T' has unknown outgoing link "
        "'[[copy(\"id\")' in field 'links' [needs.link_outgoing]",
    ]
    assert sorted(build_warnings(app)) == sorted(expected)

    needs = needs_by_id(app)
    assert {
        need_id: {
            field: needs[need_id][field]
            for field in ("status", "xs", "tags", "xa", "links", "rel")
            if needs[need_id][field] not in (None, "", [])
        }
        for need_id in (
            "OWN_S",
            "OWN_XS",
            "OWN_A",
            "OWN_XA",
            "OWN_L",
            "OWN_R",
            "OWN_M",
            "OWN_LTLT",
            "C2_TEXT",
            "C2_COMMA",
            "C2_INSIDE",
            "CTL_C",
            "CTL_N",
            "CTL_VD",
            "EXT_T",
            "API_LOC",
            "API_EXT",
            "IMP_R_U",
            "IMP_R_C",
            "EXT_R_U",
            "EXT_R_C",
            "MD_OWN",
        )
    } == {
        "OWN_S": {"status": UNCLOSED},
        "OWN_XS": {"xs": VARIANT},
        # the comma after the opener ends the item: it is not a variant
        "OWN_A": {"tags": ["a", "<<va:open", "closed"]},
        "OWN_XA": {"xa": ["a", UNCLOSED]},
        "OWN_L": {"links": [UNCLOSED]},
        # (links are written sorted)
        "OWN_R": {"rel": ["<<va:OWN_A", "OWN_S", "OWN_XA"]},
        # the closed call is applied, the tail is its text
        "OWN_M": {"status": 'OWN_M  mid [[copy("title")'},
        "OWN_LTLT": {"status": "a << b"},
        "C2_TEXT": {"status": "see [[note"},
        "C2_COMMA": {"tags": [UNCLOSED, "b"]},
        "C2_INSIDE": {"status": "[[copy(need.id)"},
        "CTL_C": {"status": "CTL_C", "xs": "open", "tags": ["a", "CTL_C"]},
        "CTL_N": {"status": "a >> b", "xs": "a ]] b"},
        "CTL_VD": {"status": "OWN_S", "xa": ["a", "OWN_S"], "rel": ["OWN_S"]},
        "EXT_T": {
            "status": "open <<va:x, y",
            "xs": UNCLOSED,
            "tags": ["a", UNCLOSED],
            "links": [UNCLOSED],
        },
        "API_LOC": {"status": UNCLOSED},
        "API_EXT": {"status": VARIANT},
        "IMP_R_U": {"status": UNCLOSED, "xa": ["a", UNCLOSED]},
        "IMP_R_C": {"status": "IMP_R_C"},
        "EXT_R_U": {"status": UNCLOSED, "xa": ["a", UNCLOSED]},
        "EXT_R_C": {"status": "EXT_R_C"},
        "MD_OWN": {"status": UNCLOSED, "xs": VARIANT},
    }
    assert "OWN_XI" not in needs
    # a default or a predicate is the text on every need it applies to
    assert {needs[need_id]["d_df"] for need_id in needs} == {UNCLOSED}
    assert {tuple(needs[need_id]["d_arr"]) for need_id in needs} == {("a", UNCLOSED)}
    assert {tuple(needs[need_id]["d_list"]) for need_id in needs} == {("a", UNCLOSED)}
    assert all(needs[need_id]["d_ok"] == need_id for need_id in needs)
    assert {needs[need_id]["d_vd"] for need_id in needs} == {"OWN_S"}
    assert {
        need_id: needs[need_id]["p_vf"] for need_id in needs if needs[need_id]["p_vf"]
    } == {"PRED_1": VARIANT, "PRED_2": VARIANT}


TOML_CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_from_toml = "ubproject.toml"
"""

TOML = """\
[needs]
variants = { va = "True" }

[needs.fields.xt]
schema = { type = "string" }
default = '[[copy("id")'

[needs.fields.xp]
schema = { type = "string" }
parse_variants = true
predicates = [["status == 'p'", '<<va:open, closed']]
"""

TOML_INDEX = """\
Index
=====

.. req:: One
   :id: TOML_1
   :status: p

.. req:: Two
   :id: TOML_2
   :status: p

.. req:: Three
   :id: TOML_3
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), TOML_CONF),
                (Path("ubproject.toml"), TOML),
                (Path("index.rst"), TOML_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_ubproject_toml_default_and_predicates(test_app: Sphinx):
    """A ``default`` and ``predicates`` from ``ubproject.toml``: the text on every need,
    one warning each."""
    app = test_app
    app.build()

    assert sorted(build_warnings(app)) == sorted(
        [
            _unclosed("", UNCLOSED).format("needs_fields['xt']['default']"),
            _unclosed("", VARIANT, "<<").format("needs_fields['xp']['predicates']"),
        ]
    )
    needs = needs_by_id(app)
    assert {need_id: needs[need_id]["xt"] for need_id in needs} == {
        "TOML_1": UNCLOSED,
        "TOML_2": UNCLOSED,
        "TOML_3": UNCLOSED,
    }
    assert {need_id: needs[need_id]["xp"] for need_id in needs} == {
        "TOML_1": VARIANT,
        "TOML_2": VARIANT,
        "TOML_3": None,
    }


TYPES_CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_types = [
    {"directive": "req", "title": "Requirement", "prefix": "R_"},
    {
        "directive": "impl",
        "title": "Implementation",
        "prefix": "I_",
        "fields": {"per_type": {"default": '[[copy("id")'}},
    },
]
needs_fields = {
    "per_type": {"schema": {"type": "string"}},
    "xg": {"schema": {"type": "string"}},
}
needs_global_options = {"xg": {"default": '[[copy("id")'}}
"""

TYPES_INDEX = """\
Index
=====

.. req:: Requirement
   :id: REQ_1

.. impl:: Implementation one
   :id: IMPL_1

.. impl:: Implementation two
   :id: IMPL_2
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), TYPES_CONF),
                (Path("index.rst"), TYPES_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_type_declaration_and_global_options_default(test_app: Sphinx):
    """A need type's ``default`` and a (deprecated) ``needs_global_options`` one: the
    text, one warning each, once for the declaration."""
    app = test_app
    app.build()

    assert sorted(build_warnings(app)) == sorted(
        [
            'WARNING: Config option "needs_global_options" is deprecated. Please use '
            "needs_fields and needs_links instead. [needs.deprecated]",
            _unclosed("", UNCLOSED).format("needs_global_options['xg']['default']"),
            _unclosed("", UNCLOSED).format(
                "needs_types['impl'].fields['per_type'] sets a 'default'"
            ),
        ]
    )
    needs = needs_by_id(app)
    assert {need_id: needs[need_id]["xg"] for need_id in needs} == {
        "REQ_1": UNCLOSED,
        "IMPL_1": UNCLOSED,
        "IMPL_2": UNCLOSED,
    }
    assert {need_id: needs[need_id]["per_type"] for need_id in needs} == {
        "REQ_1": None,
        "IMPL_1": UNCLOSED,
        "IMPL_2": UNCLOSED,
    }


ROUTES_CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_variants = {"va": "True"}
needs_types = [
    {
        "directive": "req",
        "title": "Requirement",
        "prefix": "R_",
        "fields": {"t1": {"default": "per type [["}},
    },
    {"directive": "spec", "title": "Specification", "prefix": "S_"},
]
needs_fields = {
    "p1": {
        "schema": {"type": "string"},
        "parse_variants": True,
        "predicates": [("True", "<<va:a"), ("False", "[[x")],
    },
    "p2": {"schema": {"type": "string"}, "default": "dflt [["},
    "t1": {"schema": {"type": "string"}},
    "dbt": {
        "schema": {"type": "string"},
        "default": '[[copy("id")',
        "derive_by_type": {"spec": {"kind": "copy", "field": "title"}},
    },
    # the silencing the warning names: parsing off, the value is its text
    "lit": {"schema": {"type": "string"}, "parse_dynamic_functions": False},
    "litv": {"schema": {"type": "string"}},
}
needs_links = {
    "rel": {"parse_variants": True, "default": '[[copy("id")'},
    "rel2": {"parse_variants": True, "predicates": [("True", "<<va:REQ_ONE")]},
}
"""

ROUTES_INDEX = """\
Index
=====

.. req:: Requirement one
   :id: REQ_ONE
   :lit: [[copy("id")
   :litv: <<va:x

.. spec:: Specification one
   :id: SPEC_ONE
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), ROUTES_CONF),
                (Path("index.rst"), ROUTES_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_configuration_routes(test_app: Sphinx):
    """A link type's ``default`` and ``predicates``, and a ``default`` beside
    ``derive_by_type``: the text, one warning each.

    Before, these were set as calls or refused: ``predicates`` and a ``default`` whose
    call did not parse were dropped (``needs.config``), a need type's entry ignored
    (``needs.type_conflict``), a ``default`` beside ``derive_by_type`` refused
    (``needs.derive_invalid``); a link type's applied as if closed. With the field's
    parsing off (``lit``, and ``litv`` without ``parse_variants``) the value is its text,
    and nothing is reported."""
    app = test_app
    app.build()

    req = f"{_at(ROUTES_INDEX, '.. req:: Requirement one', 'index.rst')}"
    spec = f"{_at(ROUTES_INDEX, '.. spec:: Specification one', 'index.rst')}"
    assert sorted(build_warnings(app)) == sorted(
        [
            # two values of one field's predicates: one warning each
            _unclosed("", "<<va:a", "<<").format("needs_fields['p1']['predicates']"),
            _unclosed("", "[[x").format("needs_fields['p1']['predicates']"),
            _unclosed("", "dflt [[").format("needs_fields['p2']['default']"),
            _unclosed("", UNCLOSED).format("needs_fields['dbt']['default']"),
            _unclosed("", "per type [[").format(
                "needs_types['req'].fields['t1'] sets a 'default'"
            ),
            _unclosed("", UNCLOSED).format("needs_links['rel']['default']"),
            _unclosed("", "<<va:REQ_ONE", "<<").format(
                "needs_links['rel2']['predicates']"
            ),
            # the text kept as a link names no need
            *(
                f"{where}WARNING: Need {need_id!r} has unknown outgoing link "
                f"{target!r} in field {link!r} [needs.link_outgoing]"
                for where, need_id in ((req, "REQ_ONE"), (spec, "SPEC_ONE"))
                for link, target in (("rel", UNCLOSED), ("rel2", "<<va:REQ_ONE"))
            ),
        ]
    )
    needs = needs_by_id(app)
    fields = ("p1", "p2", "t1", "dbt", "lit", "litv", "rel", "rel2")
    assert {
        need_id: {field: needs[need_id][field] for field in fields} for need_id in needs
    } == {
        "REQ_ONE": {
            "p1": "<<va:a",
            "p2": "dflt [[",
            "t1": "per type [[",
            "dbt": UNCLOSED,
            "lit": UNCLOSED,
            "litv": "<<va:x",
            "rel": [UNCLOSED],
            "rel2": ["<<va:REQ_ONE"],
        },
        "SPEC_ONE": {
            "p1": "<<va:a",
            "p2": "dflt [[",
            "t1": None,
            "dbt": "Specification one",
            "lit": None,
            "litv": None,
            "rel": [UNCLOSED],
            "rel2": ["<<va:REQ_ONE"],
        },
    }


INCLUDE_INDEX = """\
Index
=====

.. include:: inc.rst.txt
"""

INCLUDED = """\
.. req:: Included
   :id: INC_REQ
   :xs: [[copy("id")

.. needextend:: INC_REQ
   :+xs: <<va:open, closed
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), CONF.replace(', "myst_parser"', "")),
                (Path("index.rst"), INCLUDE_INDEX),
                (Path("inc.rst.txt"), INCLUDED),
                (Path("needs.json"), RECORDS),
            ],
        }
    ],
    indirect=True,
)
def test_included_file_locations(test_app: Sphinx):
    """In an included file, the needextend's warning names the included file, and a
    need's own option names the INCLUDING page with the line in the included file.

    The second is how every warning of a need's creation is located today
    (``needs.undeclared_for_type`` too), sphinx-needs#2441; this pins what is given
    now, to be updated with that fix, not the location it should have."""
    app = test_app
    app.build()

    unclosed = [w for w in build_warnings(app) if _SUBTYPE in w and "INC_REQ" in w]
    unclosed += [w for w in build_warnings(app) if "Option '+xs'" in w]
    assert unclosed == [
        _unclosed("<srcdir>/index.rst:1: ", UNCLOSED).format(
            "Field 'xs' of need 'INC_REQ'"
        ),
        _unclosed("<srcdir>/inc.rst.txt:5: ", VARIANT, "<<").format("Option '+xs'"),
    ]
    assert needs_by_id(app)["INC_REQ"]["xs"] == f"{UNCLOSED} {VARIANT}"
