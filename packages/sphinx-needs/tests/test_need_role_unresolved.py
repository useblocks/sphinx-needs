"""A need role whose target does not resolve: ``:need:``, ``:need_outgoing:`` and
``:need_incoming:``.

A need role takes a need id or a part address, never a condition: a target that is an id
followed by ``[…]`` is reported as such, naming the role and the target as written, and
stays unresolved (#2649). It used to be reported as an id that does not exist, while the
same text in a link option reads as a link with a condition. A need whose id holds the
brackets is still found, since the target is looked up as written first.

A role that does not resolve is drawn as its text, not a link, marked with the class a dead
link in a link field has, ``needs_dead_link`` (#2650). It used to be a link to the anchor
``#Unknown need``, which no page has.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sphinx.application import Sphinx

from sphinx_needs_testkit import build_warnings

CONF = 'extensions = ["sphinx_needs"]\n'

PROJECT = """\
Roles
=====

.. req:: Requirement one
   :id: REQ_1
   :links: REQ_2

   The need, with :np:`(p1) the part`.

.. req:: Linked
   :id: REQ_2

.. req:: An id holding brackets
   :id: REQ_1[x]

.. spec:: Links the part
   :id: SPEC_1
   :links: REQ_1.p1

.. test:: Links the need
   :id: TEST_1
   :links: REQ_1

Target: :{role}:`{target}`
"""

#: the line of the ``Target:`` paragraph of :data:`PROJECT`
TARGET_LINE = PROJECT.splitlines().index("Target: :{role}:`{target}`") + 1

ROLES = ("need", "need_outgoing", "need_incoming")


def _project(role: str, target: str, buildername: str = "html") -> dict[str, object]:
    return {
        "buildername": buildername,
        "files": [
            (Path("conf.py"), CONF),
            (Path("index.rst"), PROJECT.format(role=role, target=target)),
        ],
    }


def _target(html: str) -> str:
    """The HTML of the ``Target:`` paragraph, after its label."""
    match = re.search(r"<p>Target: (.*?)</p>", html, re.S)
    assert match is not None
    return match[1]


def _built_target(app: Sphinx) -> str:
    return _target(Path(app.outdir, "index.html").read_text(encoding="utf8"))


def _warning(message: str) -> str:
    return f"<srcdir>/index.rst:{TARGET_LINE}: WARNING: {message} [needs.link_ref]"


def _params(
    cases: list[tuple[str, str, str]], buildername: str = "html"
) -> list[object]:
    """One test per role and target: ``(role, target, expected)``."""
    return [
        pytest.param(
            _project(role, target, buildername),
            role,
            target,
            expected,
            id=f"{role}-{target}",
        )
        for role, target, expected in cases
    ]


#: an id followed by ``[…]``: a condition, which a role does not take
CONDITION_TARGETS = (
    'REQ_1[status=="open"]',
    "REQ_1[]",
    "REQ_1[x]y",
    "REQ_1.p1[x]",
    # the id does not exist either: the target as written is still an id and a bracket
    "NOPE[x]",
)


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params([(role, target, "") for role in ROLES for target in CONDITION_TARGETS]),
    indirect=["test_app"],
)
def test_a_condition_in_the_target_is_reported_as_one(
    test_app: Sphinx, role: str, target: str, expected: str
):
    """The report says that need roles take no condition, naming the role and the
    target as written; the role stays unresolved, so a build that warned does not
    start resolving it."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        _warning(f":{role}:`{target}` is not resolved: need roles take no condition")
    ]
    rendered = _built_target(app)
    assert 'href="#REQ_1' not in rendered
    assert "SPEC_1" not in rendered
    assert "REQ_2" not in rendered


#: the html of each role naming ``REQ_1``, ``REQ_1.p1`` and ``REQ_1[x]``, captured at
#: 178deef (before #2649 and #2650): the change must not touch a role that resolves
RESOLVED = {
    ("need", "REQ_1"): (
        '<a class="reference internal" href="#REQ_1" title="REQ_1">'
        '<em class="xref need">Requirement one (REQ_1)</em></a>'
    ),
    ("need", "REQ_1.p1"): (
        '<a class="reference internal" href="#REQ_1.p1" title="REQ_1.p1">'
        '<em class="xref need">the part (REQ_1.p1)</em></a>'
    ),
    ("need", "REQ_1[x]"): (
        '<a class="reference internal" href="#REQ_1[x]" title="REQ_1[x]">'
        '<em class="xref need">An id holding brackets (REQ_1[x])</em></a>'
    ),
    ("need_outgoing", "REQ_1"): (
        '<span><a class="reference internal" href="#REQ_2" title="REQ_1">REQ_2</a></span>'
    ),
    ("need_outgoing", "REQ_1.p1"): (
        '<span><a class="reference internal" href="#REQ_2" title="REQ_1">REQ_2</a></span>'
    ),
    ("need_outgoing", "REQ_1[x]"): "<span>None</span>",
    ("need_incoming", "REQ_1"): (
        '<span><a class="reference internal" href="#SPEC_1" title="REQ_1">SPEC_1</a>, '
        '<a class="reference internal" href="#TEST_1" title="REQ_1">TEST_1</a></span>'
    ),
    ("need_incoming", "REQ_1.p1"): (
        '<span><a class="reference internal" href="#SPEC_1" title="REQ_1">SPEC_1</a></span>'
    ),
    ("need_incoming", "REQ_1[x]"): "<span>None</span>",
}


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params([(role, target, html) for (role, target), html in RESOLVED.items()]),
    indirect=["test_app"],
)
def test_a_target_that_resolves_is_drawn_as_before(
    test_app: Sphinx, role: str, target: str, expected: str
):
    """A need, a part, and a need whose id holds brackets (looked up as written first):
    no warning, and the html byte for byte as before the change."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    assert _built_target(app) == expected


#: a target with no ``[…]`` after an id keeps its report: ``REQ_1[`` is not closed
NOT_FOUND = (
    ("NOPE", "linked need NOPE not found"),
    ("NOPE.p1", "linked need NOPE.p1 not found"),
    ("REQ_1.nope", "linked need part REQ_1.nope not found"),
    ("REQ_1[", "linked need REQ_1[ not found"),
    # a bracket before the id is no condition after one
    ("[x]REQ_1", "linked need [x]REQ_1 not found"),
)


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params([(role, target, text) for role in ROLES for target, text in NOT_FOUND]),
    indirect=["test_app"],
)
def test_a_target_with_no_condition_keeps_its_report(
    test_app: Sphinx, role: str, target: str, expected: str
):
    app = test_app
    app.build()
    assert build_warnings(app) == [_warning(expected)]


def _dead(role: str, text: str) -> str:
    """The html of a role that does not resolve: its text, in the dead-link class."""
    return f'<span class="needs_dead_link"><em class="xref {role}">{text}</em></span>'


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params(
        [
            ("need", "NOPE", _dead("need", "NOPE")),
            ("need", "REQ_1.nope", _dead("need", "REQ_1.nope")),
            ("need", "REQ_1[]", _dead("need", "REQ_1[]")),
        ]
    ),
    indirect=["test_app"],
)
def test_need_that_does_not_resolve_is_text(
    test_app: Sphinx, role: str, target: str, expected: str
):
    """``:need:`` (#2650): no link, no ``href``, the class ``needs_dead_link`` and not
    ``forbidden`` (a role has no link type to forbid a dead link); the report stays."""
    app = test_app
    app.build()
    assert len(build_warnings(app)) == 1
    rendered = _built_target(app)
    assert rendered == expected
    assert "href" not in rendered


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params(
        [
            ("need_outgoing", "NOPE", _dead("need_outgoing", "NOPE")),
            ("need_outgoing", "REQ_1.nope", _dead("need_outgoing", "REQ_1.nope")),
        ]
    ),
    indirect=["test_app"],
)
def test_need_outgoing_that_does_not_resolve_is_text(
    test_app: Sphinx, role: str, target: str, expected: str
):
    """``:need_outgoing:`` is drawn as ``:need:`` is: no link, the class
    ``needs_dead_link``."""
    app = test_app
    app.build()
    assert len(build_warnings(app)) == 1
    rendered = _built_target(app)
    assert rendered == expected
    assert "href" not in rendered


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params(
        [
            ("need_incoming", "NOPE", _dead("need_incoming", "NOPE")),
            ("need_incoming", "REQ_1.nope", _dead("need_incoming", "REQ_1.nope")),
        ]
    ),
    indirect=["test_app"],
)
def test_need_incoming_that_does_not_resolve_is_text(
    test_app: Sphinx, role: str, target: str, expected: str
):
    """``:need_incoming:`` is drawn as ``:need:`` is: no link, the class
    ``needs_dead_link``."""
    app = test_app
    app.build()
    assert len(build_warnings(app)) == 1
    rendered = _built_target(app)
    assert rendered == expected
    assert "href" not in rendered


@pytest.mark.parametrize(
    "test_app,role,target,expected",
    _params([(role, "NOPE", "") for role in ROLES], buildername="latex"),
    indirect=["test_app"],
)
def test_latex_draws_the_text_of_a_role_that_does_not_resolve(
    test_app: Sphinx, role: str, target: str, expected: str
):
    """A LaTeX build draws the text, in the dead-link class, and no ``\\hyperref`` to a
    label no page has."""
    app = test_app
    app.build()
    assert build_warnings(app) == [_warning("linked need NOPE not found")]
    tex = next(Path(app.outdir).glob("*.tex")).read_text(encoding="utf8")
    paragraph = next(line for line in tex.splitlines() if line.startswith("Target:"))
    assert paragraph == (
        r"Target: \DUrole{needs_dead_link}{\sphinxstyleemphasis{NOPE}}"
    )


NO_URI_CONF = CONF + (
    'latex_documents = [("index", "project.tex", "T", "A", "manual")]\n'
)

NO_URI_INDEX = """\
Index
=====

Ref: :need:`REQ_1`

Part: :need:`REQ_1.p1`
"""

NO_URI_OTHER = """\
:orphan:

Other
=====

.. req:: Requirement one
   :id: REQ_1

   With :np:`(p1) the part`.
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "latex",
            "files": [
                (Path("conf.py"), NO_URI_CONF),
                (Path("index.rst"), NO_URI_INDEX),
                (Path("other.rst"), NO_URI_OTHER),
            ],
        }
    ],
    indirect=True,
)
def test_a_resolved_need_the_builder_cannot_link_is_its_text(test_app: Sphinx):
    """A ``:need:`` that resolves, to a need on a page the builder has no URI for
    (``NoUri``: a LaTeX document that does not take that page), is the text the role
    links where the page is written, with no link and no warning (#2672). It was a
    reference to the anchor ``Unknown need``, which no page has, with the target as
    written for its text. It is not a role that does not resolve, so it is not in the
    dead-link class either; ``tests/test_need_role_on_a_left_out_page.py`` pins the
    three roles in each builder."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    tex = Path(app.outdir, "project.tex").read_text(encoding="utf8")
    drawn = [line for line in tex.splitlines() if line.startswith(("Ref:", "Part:"))]
    assert drawn == [
        r"Ref: \sphinxstyleemphasis{Requirement one (REQ\_1)}",
        r"Part: \sphinxstyleemphasis{the part (REQ\_1.p1)}",
    ]


#: needs whose ids hold brackets, under an id regex that takes them
BRACKETED_CONF = CONF + 'needs_id_regex = r".*"\n'

BRACKETED = """\
Bracketed ids
=============

.. req:: Two
   :id: B[2]

.. req:: Trailing text
   :id: X[1]y

.. req:: Bracketed
   :id: REQ_1[x]

Target: :{role}:`{target}`
"""

#: the line of the ``Target:`` paragraph of :data:`BRACKETED`
BRACKETED_LINE = BRACKETED.splitlines().index("Target: :{role}:`{target}`") + 1


def _bracketed(role: str, target: str, conf: str, ns: str = "") -> dict[str, object]:
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), conf),
            (
                Path("index.rst"),
                BRACKETED.replace(":id: ", f":id: {ns}").format(
                    role=role, target=target
                ),
            ),
        ],
    }


@pytest.mark.parametrize(
    "test_app,role,target",
    [
        pytest.param(
            _bracketed(role, target, BRACKETED_CONF),
            role,
            target,
            id=f"{role}-{target}",
        )
        for role in ROLES
        # the need ``B[2]`` exists and has no part ``nope``: there is no condition
        for target in ("B[2].nope", "X[1]y.nope", "REQ_1[x].p1")
    ],
    indirect=["test_app"],
)
def test_a_part_missing_from_a_need_whose_id_holds_brackets(
    test_app: Sphinx, role: str, target: str
):
    """The need named exists, its id holding the brackets, and lacks the part: the
    report says so, as it did before, rather than naming a condition there is not."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        f"<srcdir>/index.rst:{BRACKETED_LINE}: WARNING: linked need part {target} "
        "not found [needs.link_ref]"
    ]


@pytest.mark.parametrize(
    "test_app,role,target",
    [
        pytest.param(
            _bracketed(
                role, target, BRACKETED_CONF + "needs_namespaced_ids = True\n", "nc::"
            ),
            role,
            target,
            id=f"{role}-{target}",
        )
        for role in ROLES
        for target in ("B[2]",)
    ],
    indirect=["test_app"],
)
def test_a_bracketed_id_named_without_its_namespace_keeps_its_hint(
    test_app: Sphinx, role: str, target: str
):
    """With namespaced ids, ``B[2]`` names no need but ``nc::B[2]`` is one: the report
    offers it, as it did before, rather than naming a condition there is not."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        f"<srcdir>/index.rst:{BRACKETED_LINE}: WARNING: linked need {target} not found "
        f"(did you mean 'nc::{target}'?) [needs.link_ref]"
    ]


@pytest.mark.parametrize(
    "test_app,role,target",
    [
        pytest.param(
            _bracketed(
                role, target, BRACKETED_CONF + "needs_namespaced_ids = True\n", "nc::"
            ),
            role,
            target,
            id=f"{role}-{target}",
        )
        for role in ROLES
        # ``nc::B[2]`` exists and has no part ``p``, so no hint is offered either
        for target in ("B[2].p",)
    ],
    indirect=["test_app"],
)
def test_a_part_of_a_bracketed_local_id_keeps_its_report(
    test_app: Sphinx, role: str, target: str
):
    """With namespaced ids, ``B[2]`` is the local id of ``nc::B[2]``: its brackets are
    an id's, not a condition, so the report stays what it was."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        f"<srcdir>/index.rst:{BRACKETED_LINE}: WARNING: linked need {target} not found "
        "[needs.link_ref]"
    ]


NAMESPACED = """\
Namespaced
==========

.. req:: Requirement one
   :id: nc::REQ_1

   With :np:`(p1) the part`.

.. req:: Short
   :id: nc::B

Target: :{role}:`{target}`
"""

#: the line of the ``Target:`` paragraph of :data:`NAMESPACED`
NAMESPACED_LINE = NAMESPACED.splitlines().index("Target: :{role}:`{target}`") + 1


@pytest.mark.parametrize(
    "test_app,role,target",
    [
        pytest.param(
            {
                "buildername": "html",
                "files": [
                    (
                        Path("conf.py"),
                        BRACKETED_CONF + "needs_namespaced_ids = True\n",
                    ),
                    (Path("index.rst"), NAMESPACED.format(role=role, target=target)),
                ],
            },
            role,
            target,
            id=f"{role}-{target}",
        )
        for role in ROLES
        for target in ("REQ_1.p1[x]", "B.p[x]")
    ],
    indirect=["test_app"],
)
def test_a_condition_after_a_local_id_is_reported_as_one(
    test_app: Sphinx, role: str, target: str
):
    """With namespaced ids, ``REQ_1`` and ``B`` are local ids, holding no bracket: the
    brackets after the part are a condition, reported as one."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        f"<srcdir>/index.rst:{NAMESPACED_LINE}: WARNING: :{role}:`{target}` is not "
        "resolved: need roles take no condition [needs.link_ref]"
    ]
