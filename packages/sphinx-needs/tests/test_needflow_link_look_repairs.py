"""No value of a link type's older keys costs a needflow its diagram or its build.

Three repairs of the text the engines are given, each proven by PAIRS drawn by the
committed jar (and, for the third, by ``dot``): the same link type with and without the
one key or value, read back from the SVG.

- **Brackets where PlantUML takes none.** The jar loses the whole diagram where an arrow's
  brackets come before its first line character (``-``, ``.``, ``=``, ``~``) -- after the
  source name, a blank or a head -- and in some other places. Where ``style_start`` holds no line character, the brackets go
  right after the first line character of ``style_start`` followed by ``style_end``
  (:data:`CLASSES`). The pair test asserts that each such link type draws the same heads,
  direction and length with brackets as without them, on an edge to a need and to a part,
  with and without ``:show_parts:``.
- **Blanks and empty pieces in a ``style``.** The jar refuses a blank around a token, or an
  empty piece, inside the brackets; such a value is given trimmed of the reader's blanks,
  its empty pieces left out, and drawn exactly as its trimmed spelling (:data:`SPELLINGS`).
- **A value that is no string.** It ends no build, on either engine; it is drawn as the
  reader reads it (:data:`NO_STRING`), but for a truthy ``style`` or ``style_part`` on
  PlantUML, whose ``str()`` in the brackets is written as before; and it is one
  ``needs.config`` warning per link type and key, on every route but a need type's
  declaration, which says it in its own words (:data:`ROUTES`).

And against ``master``'s emitter, copied here (:func:`_master_render_connections`): every
edge whose text moved was lost on the jar before, so no diagram ``master`` drew is drawn
otherwise or lost.

It needs both tools, ``java`` with the committed jar and graphviz's ``dot``.
"""

from __future__ import annotations

import datetime
import io
import math
import re
import shlex
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs._link_look import (
    displaced_style,
    ends_line,
    read_link_look,
    style_line,
    style_tokens,
)
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.directives.needflow import _graphviz, _plantuml
from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs.directives.needflow._model import NeedflowGraph
from sphinx_needs.directives.needflow._plantuml import get_entity_name
from sphinx_needs_testkit import (
    build_warnings,
    create_src_files_in_tmpdir,
    make_plantuml_inert,
)
from tests.test_link_look_engines import _head, _jar, _look_plantuml, _points

# --- master's emitter, copied ---------------------------------------------------------

#: master's helpers of ``_plantuml.py``, copied with the emitter so that a change to the
#: module's own cannot move what "master wrote" means (the look reader's helpers it
#: calls, ``displaced_style``, ``style_line`` and ``ends_line``, this change leaves alone)
_MASTER_LINES = {"solid": "", "dashed": "dashed", "dotted": "dotted", "thick": "bold"}
_MASTER_ARROWS = {
    "normal": ("-", "->"),
    "none": ("-", "-"),
    "both": ("<-", "->"),
    "circle": ("-", "-0"),
    "diamond": ("-", "-o"),
}


def _master_as_written(style: object) -> str:
    if isinstance(style, str):
        return style
    return str(style) if style else ""


def _master_render_connections(
    graph: NeedflowGraph, entity_names: Mapping[str, str]
) -> str:
    """``render_connections`` as ``master`` (b4546df8) wrote it, copied verbatim but for
    this docstring, its comments and the names of its copied helpers: the text every
    row is compared with."""
    puml_connections = ""
    for edge in graph.edges:
        if (label := edge.label(graph.link_labels)) is not None:
            comment = f": {label}\\n"
        else:
            comment = ""
        look = edge.look
        display = edge.link_type.display
        tokens = [
            _master_as_written(
                displaced_style(edge.style, look, part=edge.is_part, drop_solid=True)
            )
        ]
        if edge.is_part:
            line = style_line(edge.style)
        else:
            line = look.line if look.line_from in ("key", "style") else None
            if look.line_from == "key":
                tokens.append(_MASTER_LINES[str(look.line)])
        drawn = ends_line(display.style_start, display.style_end)
        start, end = display.style_start, display.style_end
        if look.arrow_from == "key":
            start, end = _MASTER_ARROWS[str(look.arrow)]
            if drawn is not None and line is None:
                tokens.insert(0, _MASTER_LINES[drawn])
        elif line == "solid" and isinstance(start, str) and isinstance(end, str):
            start, end = start.replace(".", "-"), end.replace(".", "-")
        if not edge.is_part and look.color_from == "key":
            tokens.append(str(look.color))
        style = ",".join(token for token in tokens if token)
        link_style = f"[{style}]" if style else ""
        if (
            link_style
            and start == ""
            and isinstance(end, str)
            and end[:1] in ("-", ".")
        ):
            start, end = end[:1], end[1:]
        source = get_entity_name(entity_names, edge.source_id)
        target = get_entity_name(entity_names, edge.target_id)
        arrow = start + link_style + end
        puml_connections += f"{source} {arrow} {target}{comment}\n"
    return puml_connections


# --- the rows -----------------------------------------------------------------------

#: Each class of ``style_start`` / ``style_end`` whose brackets master wrote where the
#: jar takes none, by a one-letter code: every pair of ends draws on the jar without
#: brackets (the control). ``kept`` is the class whose brackets already stand after a
#: line character: written as before.
CLASSES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "a": ("empty start, end starting <", [("", "<->"), ("", "<.>"), ("", "<-->")]),
    "b": (
        "empty start, end starting with a head",
        [("", "o->"), ("", "*->"), ("", "x->"), ("", "o.>")],
    ),
    "c": (
        "empty start, end starting with a blank",
        [("", " ->"), ("", "  ->"), ("", "\t->"), ("", " .>")],
    ),
    "d": (
        "a start of blanks alone",
        [(" ", "->"), ("  ", "-->"), ("\t", ".>"), (" ", "-o")],
    ),
    "e": (
        "a start ending in a head",
        [
            ("<", "->"),
            ("o", "->"),
            ("*", ".>"),
            ("x", "->"),
            ("<|", "->"),
            # the brackets go after the FIRST line character, not the last
            ("<", "-up->"),
        ],
    ),
    "f": (
        "an end starting = or ~",
        [("", "=>"), ("", "~>"), ("<", "=>"), ("o", "=>")],
    ),
    "g": (
        "kept: brackets already after a line character",
        [
            ("-", "->"),
            ("<-", "->"),
            (".", ".>"),
            ("", "->"),
            ("", ".>"),
            ("-up", "->"),
            ("=", ">"),
            ("<-", "down-->"),
            ("-", "-o"),
            # the earlier repair of an empty start, after the FIRST line character
            ("", "-left->"),
            # the documented way out for the rows left as they were (LEFT_LOST): the
            # head or the direction word written in `style_end`
            ("-", "0->"),
            ("-", "left->"),
        ],
    ),
}

#: Each variant of a class's ends: the keys it adds to the control's, and the line and
#: colour it draws on the edge to a need and on the edge to a part, ``None`` where it
#: draws the control's. Every other property of the drawing is the control's.
VARIANTS: dict[str, tuple[dict[str, Any], tuple[Any, Any], tuple[Any, Any]]] = {
    "cc": ({}, (None, None), (None, None)),
    "ss": ({"style": "dotted"}, ("dotted", None), (None, None)),
    "rr": ({"style": "dashed,#AA0000"}, ("dashed", "AA0000"), (None, None)),
    "ll": ({"line": "thick"}, ("thick", None), (None, None)),
    "kk": ({"color": "#00AA00"}, (None, "00AA00"), (None, None)),
    "lk": ({"line": "dotted", "color": "#0000FF"}, ("dotted", "0000FF"), (None, None)),
    "pp": ({"style_part": "dotted"}, (None, None), ("dotted", None)),
    "pr": ({"style_part": "bold,#AA0000"}, (None, None), ("thick", "AA0000")),
}

#: The spellings of a ``style`` with a blank around a token or an empty piece, which the
#: jar refuses inside the brackets, each beside the trimmed spelling it is drawn as.
SPELLINGS: list[str] = [
    " dashed ",
    "dashed ",
    " dashed",
    "\tdashed",
    "dashed\t",
    "dotted, #AA0000",
    "dotted ,#AA0000",
    "dotted , #AA0000",
    "dotted,,#AA0000",
    ",dotted",
    "dotted,",
    ",",
    " ",
    "  ",
    "dotted,\t#AA0000",
    "dotted,\n#AA0000",
    "#AA0000, dotted",
    " #AA0000 ",
    "bold, dotted",
    "dashed,,",
    " , ",
    "dotted, thickness=3",
    "dotted, ,#AA0000",
    "dotted,\r#AA0000",
    "dotted,\f#AA0000",
    "dotted,\v#AA0000",
]

#: The spellings written as before: none has a blank around a token or an empty piece
#: (a no-break space is not one of the reader's blanks; those four were lost on master
#: and stay lost).
SPELLINGS_KEPT: list[str] = [
    "dotted",
    "dotted,#AA0000",
    "dotted,\xa0#AA0000",
    "\xa0dotted",
    "dotted\xa0",
    "dotted,#AA0000\xa0",
]

#: Ends whose brackets stay where master wrote them, though the jar takes none there,
#: each beside its control: a head or a direction word after a line character of
#: ``style_start``. Not drawn by the pair test; their text is pinned as master's.
LEFT_LOST: list[tuple[str, str]] = [("-0", "->"), ("-left-", ">")]

#: Ends beside a start with no line character whose ``style_end`` holds a second line
#: character before a direction word or a ``0``: the brackets move after the first line
#: character (``<-[dotted]-up->``) and the jar still loses them, as it lost master's,
#: though it draws the control. Their own document, ``v``; not drawn by the pair test.
SECOND_LINE: list[tuple[str, str]] = [
    ("<", "--up->"),
    ("", "<--up->"),
    ("o", "--down->"),
    ("<", "--0->"),
    ("", "<..up..>"),
]

#: Ends whose control the jar loses too: written as before.
LOST_CONTROLS: list[tuple[str, str]] = [
    ("", ">"),
    ("", ""),
    ("", "down->"),
    (" ", "down->"),
]


#: Ends holding a bracket group of their own beside a start with no line character:
#: written as master wrote them, as PlantUML keeps only the first of two groups, so the
#: brackets moved in front of theirs would draw them otherwise (the hidden link drawn,
#: the layout or the colour lost). Their own document, ``w``; not drawn by the pair test.
OWN_BRACKETS: list[tuple[str, str]] = [
    ("<", "-[hidden]->"),
    ("<", "-[norank]->"),
    ("<", "-[#0000FF]->"),
    ("o", "-[norank]->"),
    (" ", "-[hidden]->"),
    ("", "<-[norank]->"),
    # master's own repair of an empty start, kept: drawn, the link visible
    ("", "-[hidden]->"),
]


def _trimmed(spelling: str) -> str:
    return ",".join(token for token in style_tokens(spelling) if token)


def _links() -> dict[str, dict[str, Any]]:
    """Every link type of the project, by row name; a row's first letter is its
    document (its class), and the two rows of a pair have names of one length."""
    links: dict[str, dict[str, Any]] = {}
    for code, (_, ends) in CLASSES.items():
        for index, (start, end) in enumerate(ends):
            for variant, (keys, _, _) in VARIANTS.items():
                links[f"{code}{index}{variant}"] = {
                    "style_start": start,
                    "style_end": end,
                    "style_part": "",
                    **keys,
                }
    for index, spelling in enumerate(SPELLINGS):
        for mark, value in (("s", spelling), ("t", _trimmed(spelling))):
            links[f"h{index:02d}{mark}n"] = {"style": value, "style_part": value}
            links[f"h{index:02d}{mark}l"] = {
                "style": value,
                "style_part": "",
                "line": "thick",
            }
    lost = [*LEFT_LOST, *LOST_CONTROLS]
    for index, (start, end) in enumerate(lost):
        for variant in ("cc", "ss", "ll", "pp"):
            links[f"z{index}{variant}"] = {
                "style_start": start,
                "style_end": end,
                "style_part": "",
                **VARIANTS[variant][0],
            }
    for index, (start, end) in enumerate(SECOND_LINE):
        for variant in ("cc", "ss", "ll", "pp"):
            links[f"v{index}{variant}"] = {
                "style_start": start,
                "style_end": end,
                "style_part": "",
                **VARIANTS[variant][0],
            }
    for index, (start, end) in enumerate(OWN_BRACKETS):
        for variant in ("cc", "ss", "ll", "pp"):
            links[f"w{index}{variant}"] = {
                "style_start": start,
                "style_end": end,
                "style_part": "",
                **VARIANTS[variant][0],
            }
    for index, spelling in enumerate(SPELLINGS_KEPT):
        links[f"y{index}n"] = {"style": spelling, "style_part": spelling}
        links[f"y{index}l"] = {"style": spelling, "style_part": "", "line": "thick"}
    return links


LINKS = _links()

#: The documents a needflow is drawn for and its edges must draw; ``v``, ``w``, ``y`` and ``z``
#: hold rows written as master wrote them, most of which the jar loses.
DRAWN = [*CLASSES, "h"]


def _document(code: str, options: str) -> str:
    lines = [code, "=" * len(code), ""]
    for name in (name for name in LINKS if name[0] == code):
        lines += [
            f".. req:: S {name}",
            f"   :id: S_{name}",
            f"   :{name}: T_{name}",
            "",
            f".. req:: P {name}",
            f"   :id: P_{name}",
            f"   :{name}: T_{name}.p",
            "",
            f".. req:: T {name}",
            f"   :id: T_{name}",
            "",
            "   :np:`(p) a part`",
            "",
        ]
    lines += [
        ".. needflow::",
        "   :engine: plantuml",
        f'   :filter: docname == "{code}"',
        options,
    ]
    return "\n".join(lines)


def _project(options: str) -> dict[str, Any]:
    codes = sorted({name[0] for name in LINKS})
    index = "Repairs\n=======\n\n.. toctree::\n\n" + "".join(
        f"   {code}\n" for code in codes
    )
    return {
        "buildername": "html",
        "files": [
            (
                Path("conf.py"),
                'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
                f"needs_links = {LINKS!r}\n"
                'needs_id_regex = ".*"\n'
                "needs_views_include_parts = True\n",
            ),
            (Path("index.rst"), index),
            *((Path(f"{code}.rst"), _document(code, options)) for code in codes),
        ],
    }


#: The two ways a needflow draws a part: as a node of its own, and inside its need.
SHOW_PARTS = [
    pytest.param(_project(""), id="parts-in-the-flow"),
    pytest.param(_project("   :show_parts:\n"), id="show-parts"),
]


# --- reading the text and the drawing -----------------------------------------------


def _capture(
    app: SphinxTestApp, monkeypatch: pytest.MonkeyPatch
) -> dict[str, tuple[str, str]]:
    """The PlantUML source of each document's needflow, and the connections master's
    emitter writes for the same graph, by document."""
    pairs: list[tuple[str, str]] = []
    tip = _plantuml.render_connections

    def both(graph: NeedflowGraph, entity_names: Mapping[str, str]) -> str:
        try:
            master = _master_render_connections(graph, entity_names)
        except TypeError as error:
            # master ends the build here (a start or end that is no string)
            master = f"raised {error!r}"
        pairs.append((tip(graph, entity_names), master))
        return pairs[-1][0]

    monkeypatch.setattr(_plantuml, "render_connections", both)
    sources: dict[str, tuple[str, str]] = {}

    def collect(_app: Any, doctree: nodes.document, docname: str) -> None:
        for node in doctree.findall(plantuml):
            [master] = [m for t, m in pairs if t and t in node["uml"]]
            sources[docname] = (node["uml"], master)

    app.connect("doctree-resolved", collect, priority=999)
    return sources


#: A connection: its brackets may hold a line break (a ``style`` master wrote as it was).
_EDGE = re.compile(
    r"^(?P<source>[SP]_\S+) (?P<arrow>[^\[\n]*(?:\[[^\]]*\][^\n]*)?) (?P<target>T_\S+)$",
    re.M,
)


def _edges(text: str) -> dict[str, str]:
    """Each connection's arrow, by its source entity (each source has one link)."""
    text = text.split("' Connection definition", 1)[-1]
    return {m["source"]: m["arrow"] for m in _EDGE.finditer(text)}


def _render(tmp_path: Path, command: str, sources: Mapping[str, str]) -> dict[str, str]:
    """Each source drawn by the jar: its SVG, by the source's key."""
    files = {}
    for key, source in sources.items():
        path = tmp_path / f"{key}.puml"
        path.write_text(source, encoding="utf-8")
        files[key] = path
    subprocess.run(
        [*shlex.split(command), "-tsvg", *map(str, files.values())],
        capture_output=True,
        check=False,
    )
    return {
        key: path.with_suffix(".svg").read_text(encoding="utf-8")
        for key, path in files.items()
    }


_LINK = re.compile(r"<!--(reverse )?link (\S+) to (\S+)-->")


def _box(svg: str, name: str) -> tuple[float, float, float, float]:
    """The bounding box of an entity's (or a cluster's) outline."""
    match = re.search(
        rf"<!--(?:entity|cluster) {re.escape(name)}-->(.*?)(?:<!--|$)", svg, re.S
    )
    assert match is not None, name
    shape = re.search(
        r'<polygon points="([^"]*)"|<rect x="([^"]*)" y="([^"]*)" width="([^"]*)" height="([^"]*)"',
        match[1],
    )
    assert shape is not None, name
    if shape[1] is not None:
        points = _points(shape[1])
        xs, ys = [x for x, _ in points], [y for _, y in points]
        return (min(xs), min(ys), max(xs), max(ys))
    x, y, w, h = (float(shape[i]) for i in range(2, 6))
    return (x, y, x + w, y + h)


def _distance(point: tuple[float, float], box: tuple[float, ...]) -> float:
    dx = max(box[0] - point[0], 0, point[0] - box[2])
    dy = max(box[1] - point[1], 0, point[1] - box[3])
    return math.hypot(dx, dy)


def _centre(box: tuple[float, ...]) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _signature(svg: str, source: str, target: str) -> dict[str, Any] | None:
    """What the jar drew for the link from *source* to *target*, or ``None`` where it
    drew none: its line (dash pattern and width) and colour, each head and the end it
    stands at, whether the jar wrote the link reversed, and where the target stands
    from the source (the arrow's direction and length)."""
    for match in _LINK.finditer(svg):
        if {match[2], match[3]} == {source, target}:
            break
    else:
        return None
    group = svg[match.end() :].split("<!--", 1)[0]
    line, _, colour = _look_plantuml(group)
    boxes = {"source": _box(svg, source), "target": _box(svg, target)}
    heads = []
    for element in re.findall(r"<(?:polygon|ellipse|line|path) [^>]*/>", group)[1:]:
        tag = re.match(r"<(\w+)", element)
        assert tag is not None
        if tag[1] in ("polygon", "ellipse"):
            fill = re.search(r'\bfill="([^"]*)"', element)
            kind = _head(element, fill and fill[1])
        else:
            kind = tag[1]
        numbers = re.search(
            r'points="([-\d.]+),([-\d.]+)|cx="([-\d.]+)" cy="([-\d.]+)"'
            r'|x1="([-\d.]+)" y1="([-\d.]+)"|d="M([-\d.]+),([-\d.]+)',
            element,
        )
        assert numbers is not None, element
        x, y = (float(n) for n in numbers.groups() if n is not None)
        end = min(boxes, key=lambda b: _distance((x, y), boxes[b]))
        heads.append((kind, end))
    (sx, sy), (tx, ty) = _centre(boxes["source"]), _centre(boxes["target"])
    return {
        "line": line,
        "colour": colour,
        "heads": sorted(heads),
        "reversed": bool(match[1]),
        "offset": (round(tx - sx), round(ty - sy)),
    }


# --- A1 and A2: drawn by pairs --------------------------------------------------------


def _pairs() -> list[tuple[str, str, tuple[Any, Any], tuple[Any, Any]]]:
    """Each row beside its control, and the line and colour the row draws on the edge
    to a need and to a part (``None``: the control's)."""
    pairs = []
    for code, (_, ends) in CLASSES.items():
        for index in range(len(ends)):
            for variant, (_, need, part) in VARIANTS.items():
                if variant != "cc":
                    pairs.append(
                        (f"{code}{index}{variant}", f"{code}{index}cc", need, part)
                    )
    for index in range(len(SPELLINGS)):
        for kind in ("n", "l"):
            pairs.append(
                (
                    f"h{index:02d}s{kind}",
                    f"h{index:02d}t{kind}",
                    (None, None),
                    (None, None),
                )
            )
    return pairs


PAIRS = _pairs()


@pytest.fixture(scope="module", params=SHOW_PARTS)
def sources(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
    test_app_events: Any,
) -> Iterator[dict[str, tuple[str, str]]]:
    """The project of each :data:`SHOW_PARTS` value, built once for the two tests that
    read it: what :func:`_capture` collects from the build, by document.

    Both tests read the same build and neither changes it, and the build is most of
    their time -- every one of the project's 1452 needs gets the default of each of its
    484 link types -- so it is made once per value rather than once per test (once per
    xdist worker that runs a test of that value: a worker that gets only one of the two
    builds it for itself, which costs what it did before). It is built with what
    ``test_app`` gives a build, in a temporary directory of its own: the renderer inert
    (each test draws what it reads with the jar itself), the suite's own
    ``test_app_events`` connected, and the master emitter put beside the module's for
    this build alone. A build that warns fails both tests here, once.
    """
    project = request.param
    srcdir = create_src_files_in_tmpdir(
        project["files"], tmp_path_factory.mktemp("link_look_repairs")
    )
    app = SphinxTestApp(
        project["buildername"],
        srcdir=srcdir,
        freshenv=True,
        status=io.StringIO(),
        warning=io.StringIO(),
    )
    try:
        if getattr(app.config, "plantuml", None) == "plantuml":
            make_plantuml_inert(app)
        for event, handler, priority in test_app_events:
            app.connect(event, handler, priority=priority)
        with pytest.MonkeyPatch.context() as monkeypatch:
            captured = _capture(app, monkeypatch)
            app.build()
        assert build_warnings(app) == []
    finally:
        app.cleanup()
    yield captured


def test_each_row_draws_as_its_control_but_the_brackets(
    sources: dict[str, tuple[str, str]],
    tmp_path: Path,
    plantuml_command: str,
) -> None:
    """Every row of :data:`CLASSES` and :data:`SPELLINGS` is drawn, on an edge to a need
    and to a part, with the heads, the direction and the length of its control; only
    the line, its width and the colour the brackets say may differ. A spelling with
    blanks is drawn exactly as its trimmed spelling."""
    svgs = _render(tmp_path, plantuml_command, {c: sources[c][0] for c in DRAWN})
    drawn: dict[str, dict[str, Any] | None] = {}
    for name in (name for name in LINKS if name[0] in DRAWN):
        svg = svgs[name[0]]
        drawn[f"S_{name}"] = _signature(svg, f"S_{name}", f"T_{name}")
        drawn[f"P_{name}"] = _signature(svg, f"P_{name}", f"T_{name}.p")
    lost = sorted(key for key, value in drawn.items() if value is None)
    assert lost == []
    problems = []
    for row, control, *looks in PAIRS:
        for end, (line, colour) in zip("SP", looks, strict=True):
            one, other = drawn[f"{end}_{row}"], drawn[f"{end}_{control}"]
            assert one is not None and other is not None
            expected = {
                **other,
                "line": line or other["line"],
                "colour": colour or other["colour"],
            }
            # the brackets may draw the line at another width (`=` is drawn bold)
            seen = {**one, "line": one["line"].split(" width")[0]}
            expected["line"] = expected["line"].split(" width")[0]
            if seen != expected:
                problems.append(f"{end}_{row} {one} vs {end}_{control} {other}")
    assert problems == [], "\n".join(problems)
    # a spelling with blanks is given as its trimmed spelling
    edges = _edges(sources["h"][0])
    for index in range(len(SPELLINGS)):
        for kind in ("n", "l"):
            row, control = f"h{index:02d}s{kind}", f"h{index:02d}t{kind}"
            for end in "SP":
                assert edges[f"{end}_{row}"] == edges[f"{end}_{control}"], (row, end)


def _rows(code: str) -> set[str]:
    return {name for name in LINKS if name[0] == code}


def test_every_arrow_that_moved_was_lost_on_master(
    sources: dict[str, tuple[str, str]],
    tmp_path: Path,
    plantuml_command: str,
) -> None:
    """Against master's emitter, over every row: an arrow is written as master wrote
    it, or master's arrow is lost on the jar. So no diagram master drew is lost or
    drawn otherwise (the pair test draws every row that moved)."""
    moved: dict[str, str] = {}
    for text, master in sources.values():
        tip_edges, master_edges = _edges(text), _edges(master)
        assert tip_edges.keys() == master_edges.keys()
        moved |= {
            source: master_edges[source]
            for source, arrow in tip_edges.items()
            if arrow != master_edges[source]
        }
    forms = sorted(set(moved.values()))
    drawings = _jar(tmp_path, plantuml_command, forms)
    assert [f for f, d in zip(forms, drawings, strict=True) if d is not None] == []
    # what moved: every row of a class whose brackets stand on its edge, and every
    # spelling with blanks; never a kept row nor a row left as it was. A row whose
    # control the jar loses too may move (`down-[dotted]>`): lost either way
    lost_controls = {
        f"z{index}"
        for index in range(len(LEFT_LOST), len(LEFT_LOST) + len(LOST_CONTROLS))
    }
    assert {source[2:] for source in moved} <= {
        name for name in LINKS if name[0] in "abcdefhv" or name[:2] in lost_controls
    }
    # SECOND_LINE: every edge given brackets (`ss`, `ll` to a need, `pp` to a part)
    # moved and is lost; the control (`cc`) is drawn
    second = {
        source: arrow
        for text, _ in sources.values()
        for source, arrow in _edges(text).items()
        if source[2] == "v"
    }
    bracketed = {
        source: arrow
        for source, arrow in second.items()
        if (source[0], source[-2:]) in {("S", "ss"), ("S", "ll"), ("P", "pp")}
    }
    controls = {s: a for s, a in second.items() if s.endswith("cc")}
    assert len(bracketed) == 3 * len(SECOND_LINE)
    assert bracketed.keys() <= moved.keys()
    lost = _jar(tmp_path, plantuml_command, sorted(set(bracketed.values())))
    assert all(drawing is None for drawing in lost), bracketed
    drawn = _jar(tmp_path, plantuml_command, sorted(set(controls.values())))
    assert all(drawing is not None for drawing in drawn), controls
    named = {
        f"{end}_{code}{index}{variant}"
        for code, (_, ends) in CLASSES.items()
        if code != "g"
        for index in range(len(ends))
        for variant, end in (
            ("ss", "S"),
            ("rr", "S"),
            ("ll", "S"),
            ("kk", "S"),
            ("lk", "S"),
            ("pp", "P"),
            ("pr", "P"),
        )
    } | {f"{end}_h{index:02d}sn" for index in range(len(SPELLINGS)) for end in "SP"}
    assert named <= set(moved), sorted(named - set(moved))


#: Every arrow ``configuration.rst`` names for where PlantUML takes the brackets, and
#: whether the jar draws it, each rendered as written; and the arrows that refuted the
#: complete rules the documentation stated before (it names none now), kept so that no
#: such rule is stated again: drawn though no head ends them (``-[dotted]-``,
#: ``<-[dotted]-``), lost though they stand right after a direction word
#: (``-up[dotted]0->``).
DOCUMENTED_FORMS: dict[str, bool] = {
    # drawn: the moved forms, the way out, and the earlier rules' own examples
    "-[dotted]->": True,
    "<--[dotted]>": True,
    "=[dotted]>": True,
    "-[dotted]left->": True,
    "-[dotted]0->": True,
    "-up[dotted]->": True,
    "-[dotted]>": True,
    "<-[dotted]>": True,
    # refuted the earlier rules
    "-[dotted]-": True,
    "<-[dotted]-": True,
    "-up[dotted]0->": False,
    # lost: before the first line character
    "[dotted]->": False,
    "<[dotted]->": False,
    # SECOND_LINE: still lost, the controls drawn, and the way out (`0` has none)
    "<-[dotted]-up->": False,
    "<--up->": True,
    "<--up[dotted]->": True,
    "<--0[dotted]->": False,
    "<--0->": True,
    "<.[dotted].up..>": False,
    "<..up..>": True,
    # lost: the rows left as they were
    "-0[dotted]->": False,
    "-left-[dotted]>": False,
    "-[dotted]-up->": False,
    "-[dotted]-0->": False,
    "-[dotted]-left->": False,
    # the controls of the rows still lost, and of the way out
    "-0->": True,
    "-left->": True,
    "--up->": True,
    "--0->": True,
    "--left->": True,
    # no line character at all, with brackets and without
    ">": False,
    "<": False,
    "[dotted]>": False,
    # ends with brackets of their own, as written
    "<[dotted]-[norank]->": False,
    # a style that is no string, as PlantUML is given it
    "-[3]->": False,
    "-[True]->": False,
    "-[['dashed']]->": False,
    # a no-break space, kept, with the blank trimmed
    "-[dotted,\xa0#AA0000]->": False,
    "-[dotted,#AA0000]->": True,
}


def test_the_documented_forms_are_drawn_as_the_documentation_says(
    tmp_path: Path, plantuml_command: str
) -> None:
    """Each arrow the documentation names, drawn or lost as it says; among them the
    documented limit, brackets after a head or a direction word that follows a line
    character of ``style_start`` (or before line characters and one), which stay where
    they are and are lost though the jar draws the same ends without brackets; and a
    no-break space in ``style``, no blank, kept where a blank beside it is trimmed."""
    forms = list(DOCUMENTED_FORMS)
    drawn = [d is not None for d in _jar(tmp_path, plantuml_command, forms)]
    assert dict(zip(forms, drawn, strict=True)) == DOCUMENTED_FORMS
    assert _plantuml._without_refused_blanks("dotted, \xa0#AA0000") == (
        "dotted,\xa0#AA0000"
    )


def test_the_way_out_of_second_line_draws_as_its_control(
    tmp_path: Path, plantuml_command: str
) -> None:
    """The documented way out for :data:`SECOND_LINE`, the direction word written in
    ``style_start`` so that the brackets follow it: each drawn alone with the heads, the
    direction and the length of its control. (In one diagram with many others the
    jar's layout may place such a pair a few points apart, so they are drawn alone.)"""
    pairs = [
        ("<--up->", "<--up[dotted]->"),
        ("<..up..>", "<..up[dotted]..>"),
        ("o--r->", "o--r[dotted]->"),
    ]
    sources = {
        f"{kind}{index}": (
            f'@startuml\nrectangle "A" as A\nrectangle "B" as B\nA {arrow} B\n@enduml\n'
        )
        for index, pair in enumerate(pairs)
        for kind, arrow in zip(("c", "w"), pair, strict=True)
    }
    svgs = _render(tmp_path, plantuml_command, sources)
    for index, pair in enumerate(pairs):
        control = _signature(svgs[f"c{index}"], "A", "B")
        way_out = _signature(svgs[f"w{index}"], "A", "B")
        assert control is not None and way_out is not None, pair
        assert way_out["line"].startswith("dotted"), pair
        assert {**way_out, "line": None} == {**control, "line": None}, pair


def _own_bracket_drawing(svg: str) -> tuple[bool, str | None, str | None] | None:
    """How the jar drew ``A`` to ``B`` beside ``A -> C``: ``None`` where the diagram is
    lost, else whether the link is drawn at all (a hidden one is not), its stroke, and
    where ``B`` stands."""
    if "link A to B" not in svg:
        return None
    link = re.search(
        r'<g class="link" data-entity-1="ent0001" data-entity-2="ent0002".*?'
        r'<path [^>]*style="stroke:(#[0-9A-Fa-f]+)',
        svg,
        re.DOTALL,
    )
    where = re.search(r'x="([0-9.]+)" y="([0-9.]+)"[^>]*>B</text>', svg)
    return (
        link is not None,
        link[1] if link else None,
        f"{where[1]},{where[2]}" if where else None,
    )


def test_ends_with_brackets_of_their_own_are_written_as_before(
    tmp_path: Path, plantuml_command: str
) -> None:
    """Each row of :data:`OWN_BRACKETS` beside a start with no line character: the
    control is drawn; the brackets moved after the first line character would be drawn
    otherwise than it (the hidden link drawn, ``norank``'s layout lost, the colour
    lost), so they are written as master wrote them, which the jar loses -- but for
    master's own repair of an empty start, drawn and visible as before."""
    forms: list[str] = []
    for start, end in OWN_BRACKETS:
        whole = start + end
        first = next(i for i, c in enumerate(whole) if c in "-.=~")
        moved = f"{whole[: first + 1]}[dotted]{whole[first + 1 :]}"
        written = (
            f"{end[:1]}[dotted]{end[1:]}"
            if start == "" and end[:1] in "-."
            else f"{start}[dotted]{end}"
        )
        forms += [whole, written, moved]
    files = []
    for index, arrow in enumerate(forms):
        path = tmp_path / f"own{index}.puml"
        path.write_text(
            '@startuml\nrectangle "A" as A\nrectangle "B" as B\nrectangle "C" as C\n'
            f"A {arrow} B\nA -> C\n@enduml\n",
            encoding="utf-8",
        )
        files.append(path)
    subprocess.run(
        [*shlex.split(plantuml_command), "-tsvg", *map(str, files)],
        capture_output=True,
        check=False,
    )
    drawn = [
        _own_bracket_drawing(path.with_suffix(".svg").read_text(encoding="utf-8"))
        for path in files
    ]
    problems = []
    for index, (start, end) in enumerate(OWN_BRACKETS):
        control, written, moved = drawn[3 * index : 3 * index + 3]
        name = f"{start!r} + {end!r}"
        if control is None or moved is None:
            problems.append(f"{name}: control {control}, moved {moved} not drawn")
            continue
        # a hidden link is not drawn; a colour of its own is the stroke; `norank`
        # stands B elsewhere: the moved form draws each otherwise
        if moved == control:
            problems.append(f"{name}: moved drawn as the control {control}")
        if start == "" and end == "-[hidden]->":
            if written is None or not written[0]:
                problems.append(f"{name}: master's repair {written}, not drawn")
        elif written is not None:
            problems.append(f"{name}: as written {forms[3 * index + 1]} is drawn")
    assert problems == [], "\n".join(problems)
    hidden = drawn[0]
    assert hidden is not None and hidden[0] is False


# --- A3: a value that is no string ---------------------------------------------------

#: The values that are no string, each key of the four given each.
NO_STRING: list[Any] = [
    0,
    3,
    1.5,
    True,
    False,
    None,
    [],
    ["dashed"],
    {},
    datetime.date(2026, 1, 1),
]

#: The four older keys, by the digit of their rows.
OLDER_KEYS = ("style", "style_part", "style_start", "style_end")


def _no_string_links() -> dict[str, dict[str, Any]]:
    links: dict[str, dict[str, Any]] = {}
    for k, key in enumerate(OLDER_KEYS):
        for v, value in enumerate(NO_STRING):
            links[f"n{k}{v}"] = {key: value}
        # what the reader reads a value that is no string as: no token, an empty end
        links[f"n{k}r"] = {key: ""}
    links["nbx"] = {"style_start": None, "style_end": None}
    links["nbe"] = {"style_start": "", "style_end": ""}
    return links


NO_STRING_LINKS = _no_string_links()

#: Each document of the project and its rows: the ends, the styles, both ends.
NO_STRING_DOCS = {
    "ends": [n for n in NO_STRING_LINKS if n[1] in "23"],
    "styles": [n for n in NO_STRING_LINKS if n[1] in "01"],
    "both": ["nbx", "nbe"],
}


def _no_string_project() -> dict[str, Any]:
    files: list[tuple[Path, str]] = [
        (
            Path("conf.py"),
            "import datetime\n"
            'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
            f"needs_links = {NO_STRING_LINKS!r}\n"
            'needs_id_regex = ".*"\n'
            "needs_views_include_parts = True\n",
        ),
        (
            Path("index.rst"),
            "No string\n=========\n\n.. toctree::\n\n"
            + "".join(f"   {doc}\n" for doc in NO_STRING_DOCS),
        ),
    ]
    for doc, names in NO_STRING_DOCS.items():
        lines = [doc, "=" * len(doc), ""]
        for name in names:
            lines += [
                f".. req:: S {name}",
                f"   :id: S_{name}",
                f"   :{name}: T_{name}",
                "",
                f".. req:: P {name}",
                f"   :id: P_{name}",
                f"   :{name}: T_{name}.p",
                "",
                f".. req:: T {name}",
                f"   :id: T_{name}",
                "",
                "   :np:`(p) a part`",
                "",
            ]
        for engine in ("plantuml", "graphviz"):
            lines += [
                ".. needflow::",
                f"   :engine: {engine}",
                f'   :filter: docname == "{doc}"',
                "",
            ]
        files.append((Path(f"{doc}.rst"), "\n".join(lines)))
    return {"buildername": "html", "files": files}


def _no_string_warning(
    key: str, value: Any, link: str, where: str = "needs_links"
) -> str:
    """The ``needs.config`` warning on the value of an older key that is no string."""
    read = (
        "it gives no line and no colour, and a PlantUML needflow is given its text "
        "in the arrow's brackets, as before"
        if key in ("style", "style_part") and value
        else "it is read as an empty string"
    )
    return (
        f"WARNING: the value {value!r} of key {key!r} of link type {link!r} in "
        f"{where!r} is not a string (got {type(value).__name__}); {read} "
        "[needs.config]"
    )


_GRAPHVIZ_EDGE = re.compile(
    r'^"(?P<source>[SP]_[^"]+)" -> "[^"]+" \[(?P<params>.*)\];$', re.M
)


def _graphviz_edges(source: str) -> dict[str, str]:
    """Each dot edge's attributes, less a cluster's ``ltail`` / ``lhead``, by source."""
    return {
        m["source"]: re.sub(
            r"^, ", "", re.sub(r'(?:, )?(?:ltail|lhead)="[^"]*"', "", m["params"])
        )
        for m in _GRAPHVIZ_EDGE.finditer(source)
    }


@pytest.mark.parametrize("test_app", [_no_string_project()], indirect=True)
def test_a_value_that_is_no_string_ends_no_build(
    test_app: SphinxTestApp,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    plantuml_command: str,
) -> None:
    """Each of the four older keys given each value of :data:`NO_STRING`, on an edge to
    a need and to a part, on both engines: the build ends, the edge is written as the
    reader reads the value (no token; an empty end), but for a ``style`` or
    ``style_part`` on PlantUML, written as master wrote it (its ``str()``, or nothing
    where it is falsy). The warnings are one ``needs.config`` warning per link type and
    key that is no string (none for the rows given an empty string, the controls), and
    Graphviz's existing word on a start and an end that are both empty."""
    sources = _capture(test_app, monkeypatch)
    dot_sources: dict[str, str] = {}

    def collect(_app: Any, doctree: nodes.document, docname: str) -> None:
        for node in doctree.findall(NeedflowGraphiz):
            dot_sources[docname] = node["resolved_content"]

    test_app.connect("doctree-resolved", collect, priority=999)
    # the translation of the older keys is cached, and warns once, per process
    _graphviz._style_params.cache_clear()
    _graphviz._arrow_params.cache_clear()
    test_app.build()
    assert sorted(build_warnings(test_app)) == sorted(
        [
            *(
                _no_string_warning(key, value, name)
                for name, keys in NO_STRING_LINKS.items()
                for key, value in keys.items()
                if not isinstance(value, str)
            ),
            "WARNING: Unknown link start/end style '' for graphviz engine "
            "[needs.needflow]",
        ]
    )
    # one per link type and key: every row that is no string, and both ends of nbx
    assert len(build_warnings(test_app)) == 4 * len(NO_STRING) + 2 + 1
    puml = {doc: _edges(text) for doc, (text, _) in sources.items()}
    master = {doc: _edges(text) for doc, (_, text) in sources.items()}
    dot = {doc: _graphviz_edges(text) for doc, text in dot_sources.items()}
    differing = []
    for k, key in enumerate(OLDER_KEYS):
        doc = "styles" if k < 2 else "ends"
        for v, value in enumerate(NO_STRING):
            for end in "SP":
                row, read = f"{end}_n{k}{v}", f"{end}_n{k}r"
                if dot[doc][row] != dot[doc][read]:
                    differing.append(f"graphviz {key}={value!r} {end}: {dot[doc][row]}")
                # PlantUML: an end as the reader reads it; a style as master wrote it
                want = puml[doc][read] if k >= 2 else master[doc][row]
                if puml[doc][row] != want:
                    differing.append(
                        f"plantuml {key}={value!r} {end}: {puml[doc][row]}"
                    )
    assert differing == [], "\n".join(differing)
    # a truthy style that is no string, given to PlantUML as before: each is lost
    truthy = sorted(
        {puml["styles"][f"S_n0{v}"] for v, value in enumerate(NO_STRING) if value}
    )
    assert all(d is None for d in _jar(tmp_path, plantuml_command, truthy)), truthy
    # both ends that are no string, or empty: as empty ends, no arrow attributes
    # (master wrote the empty pair so, and ended the build on the other; the jar loses
    # both, with brackets or without them)
    assert puml["both"] == {
        "S_nbx": "",
        "P_nbx": "[dotted]",
        "S_nbe": "",
        "P_nbe": "[dotted]",
    }
    assert (dot["both"]["S_nbx"], dot["both"]["P_nbx"]) == ("", 'style="dotted"')
    assert (dot["both"]["S_nbe"], dot["both"]["P_nbe"]) == ("", 'style="dotted"')
    # dot draws every flow, and the jar the ends, each cell as its reading
    for text in dot_sources.values():
        subprocess.run(
            ["dot", "-Tsvg"], input=text, text=True, check=True, capture_output=True
        )
    [svg] = _render(tmp_path, plantuml_command, {"ends": sources["ends"][0]}).values()
    for k in (2, 3):
        for v in range(len(NO_STRING)):
            for end, part in (("S", ""), ("P", ".p")):
                one = _signature(svg, f"{end}_n{k}{v}", f"T_n{k}{v}{part}")
                other = _signature(svg, f"{end}_n{k}r", f"T_n{k}r{part}")
                assert one is not None and one == other, (k, v, end)


#: The control: each older key given a string, which is said nothing of.
_STRINGS = {
    "style": "dotted",
    "style_part": "dashed",
    "style_start": "<-",
    "style_end": "->",
}

_NEED_TYPE = {"directive": "req", "title": "Requirement", "prefix": "R_"}

#: Each route a link type is configured by: its ``conf.py`` lines, its
#: ``ubproject.toml`` (or none), and the name the warning gives the configuration (none
#: for a need type's declaration, which says it in its own words).
ROUTES: dict[str, tuple[str, str | None, str | None]] = {
    "needs_links": (
        f"needs_links = {{'t': {{'style_start': 3}}, 's': {_STRINGS!r}}}\n",
        None,
        "needs_links",
    ),
    "needs_extra_links": (
        "needs_extra_links = [{'option': 't', 'style_start': 3}, "
        f"{{'option': 's', **{_STRINGS!r}}}]\n",
        None,
        "needs_extra_links",
    ),
    "toml-links": (
        'needs_from_toml = "ubproject.toml"\n',
        "[needs.links.t]\nstyle_start = 3\n[needs.links.s]\n"
        + "".join(f'{k} = "{v}"\n' for k, v in _STRINGS.items()),
        "needs_links",
    ),
    "toml-extra-links": (
        'needs_from_toml = "ubproject.toml"\n',
        '[[needs.extra_links]]\noption = "t"\nstyle_start = 3\n'
        '[[needs.extra_links]]\noption = "s"\n'
        + "".join(f'{k} = "{v}"\n' for k, v in _STRINGS.items()),
        "needs_extra_links",
    ),
    "needs_types": (
        "needs_types = ["
        f"{{**{_NEED_TYPE!r}, 'links': {{'t': {{'style_start': 3}}, 's': {_STRINGS!r}}}}}"
        "]\n",
        None,
        None,
    ),
}


def _route_project(conf: str, toml: str | None) -> dict[str, Any]:
    files = [
        (Path("conf.py"), 'extensions = ["sphinx_needs"]\n' + conf),
        (Path("index.rst"), "Routes\n======\n\n.. req:: A\n   :id: R_001\n"),
    ]
    if toml is not None:
        files.append((Path("ubproject.toml"), toml))
    return {"buildername": "html", "files": files}


@pytest.mark.parametrize(
    ("test_app", "where"),
    [
        pytest.param(_route_project(conf, toml), where, id=route)
        for route, (conf, toml, where) in ROUTES.items()
    ],
    indirect=["test_app"],
)
def test_a_value_that_is_no_string_is_said_once_on_each_route(
    test_app: SphinxTestApp, where: str | None
) -> None:
    """On each route a link type's older keys are written by, a value that is no string
    is one ``needs.config`` warning, and a string none (the link type ``s``); on a need
    type's declaration it is that route's own finding, and not this one."""
    test_app.build()
    warnings = [
        w
        for w in build_warnings(test_app)
        if "[needs.deprecated]" not in w  # the host's word on needs_extra_links
    ]
    said = [
        w for w in warnings if w.startswith("WARNING: the value 3 of key 'style_start'")
    ]
    if where is None:
        assert said == []
        assert len([w for w in warnings if "'style_start'" in w]) == 1, warnings
    else:
        assert warnings == [_no_string_warning("style_start", 3, "t", where)]


#: The keys of a link type's look, and the values a need type's declaration gives each.
LOOK_KEYS = ("line", "arrow", "color", *OLDER_KEYS)
NOT_STRINGS: dict[str, Any] = {"0": 0, "3": 3, "True": True, "[]": [], "{}": {}}


def _declared_project(keys: dict[str, Any]) -> dict[str, Any]:
    need_type = {**_NEED_TYPE, "links": {"t": keys}}
    return {
        "buildername": "html",
        "files": [
            (
                Path("conf.py"),
                f'extensions = ["sphinx_needs"]\nneeds_types = [{need_type!r}]\n',
            ),
            (
                Path("index.rst"),
                "Declared\n========\n\n.. req:: A\n   :id: R_001\n",
            ),
        ],
    }


def _stored_keys(app: SphinxTestApp, name: str) -> dict[str, Any]:
    """The seven keys of the look of the link type ``name`` as the build stores them."""
    link = SphinxNeedsData(app.env).get_schema().get_link_field(name)
    assert link is not None
    return {key: getattr(link.display, key) for key in LOOK_KEYS}


def _look_of(app: SphinxTestApp, name: str) -> tuple[Any, Any, Any]:
    """The look of the link type ``name`` as the build stores it, read by the reader
    the link-look corpus is held to."""
    look, _ = read_link_look(_stored_keys(app, name))
    return look.line, look.arrow, look.color


#: The keys a declaration naming none stores: the defaults of ``LinkDisplayConfig``.
CONTROL_KEYS = {
    "line": "",
    "arrow": "",
    "color": "",
    "style": "",
    "style_part": "dotted",
    "style_start": "-",
    "style_end": "->",
}


@pytest.mark.parametrize(
    ("test_app", "key", "value"),
    [
        pytest.param(_declared_project({}), None, None, id="control"),
        *(
            pytest.param(
                _declared_project({key: value}), key, value, id=f"{key}-{value_id}"
            )
            for key in LOOK_KEYS
            for value_id, value in NOT_STRINGS.items()
        ),
    ],
    indirect=["test_app"],
)
def test_a_need_type_declaring_a_look_key_that_is_no_string(
    test_app: SphinxTestApp, key: str | None, value: Any
) -> None:
    """A need type's declaration of a link type (``needs_types``, ``links``) giving one
    of the seven keys of its look a value that is no string: one ``needs.config``
    warning naming the key, which is ignored, and no second one (the warning of the
    other routes does not fire here); the look, and every key stored, is the control's,
    a declaration naming no key (no line, a normal arrow, no colour). ubCode pins the
    same cells."""
    test_app.build()
    control = (None, "normal", None)
    assert _look_of(test_app, "t") == control
    # the key is ignored, not stored as something else: every key as the control's
    assert _stored_keys(test_app, "t") == CONTROL_KEYS
    if key is None:
        assert build_warnings(test_app) == []
        return
    # the existing finding's own words, `an 'arrow'` among them
    article = "an" if key[0] in "aeiou" else "a"
    assert build_warnings(test_app) == [
        f"WARNING: needs_types entry 1 ('req').links['t'] has {article} {key!r} that is not a "
        f"string (got {type(value).__name__}); the key is ignored [needs.config]"
    ]
