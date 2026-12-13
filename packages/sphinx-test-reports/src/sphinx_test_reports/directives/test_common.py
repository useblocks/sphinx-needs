"""
A Common directive, from which all other test directives inherit the shared functions.
"""

# fmt: off
import hashlib
import os
import pathlib
import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import PurePath
from typing import Any, TypeVar

from docutils import nodes
from docutils.parsers.rst import Directive
from docutils.parsers.rst.states import RSTState
from sphinx.util import logging

from sphinx_needs.api import (
    NeedItemSource,
    NeedSourceHop,
    NeedSourcePhysical,
    NeedSourceSemantic,
    create_need,
)
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.exceptions import InvalidNeedException
from sphinx_test_reports.exceptions import SphinxError
from ub_test_reports.fields import FILE_NEED_FIELDS, SUITE_NEED_FIELDS
from ub_test_reports.identity import (
    UNKNOWN,
    case_name_and_parameter,
    deterministic_case_id,
)
from ub_test_reports.jsonparser import JsonParser
from ub_test_reports.junitparser import JUnitParser, ReportReadError

# fmt: on

_Class = TypeVar("_Class")

try:
    # a test directive is generative: never run in an imported need's content, drawn or
    # hidden (sphinx-needs#1320, #2658), where sphinx-needs reports it once
    from sphinx_needs.api import generative_directive
except ImportError:  # sphinx-needs before 9.5.0: the directives run in imported content

    def generative_directive(cls: _Class) -> _Class:
        """The class as it is: this sphinx-needs does not say whether a directive is in
        imported content."""
        return cls


logger = logging.getLogger(__name__)


def _fallback_id(
    need_type: str, title: str, content: str, config: NeedsSphinxConfig
) -> str:
    """The id of a ``test-file``, ``test-suite`` or ``test-case`` given no ``:id:``.

    The need type's NAME (``testfile``, not its prefix ``TF_``), then the upper-case sha1
    of the title (or of the content, for an empty title); with ``needs_id_from_title``,
    the title in upper case with underscores for spaces and an underscore come first.
    The part after the type name is cut to ``needs_id_length``.

    This package's own scheme, not the id Sphinx-Needs generates, so not
    ``generate_need_id``, which starts with the type's prefix: ``tests/test_hashed_ids_table.py``
    pins it byte for byte. Whether to move to the type's prefix is open: #2422.
    """
    hashed = hashlib.sha1((title or content).encode("UTF-8")).hexdigest().upper()
    if config.id_from_title:
        hashed = title.upper().replace(" ", "_") + "_" + hashed
    return f"{need_type}{hashed[: config.id_length]}"


#: The fields the creation call of every directive is given beside the counts or the
#: case's own: the core fields it sets (``id``, ``type``, ``title`` and ``content`` as
#: its own arguments, ``links`` as a link type).
_EVERY_NEED = ("id", "type", "title", "content", "links", "tags", "status", "collapse")

#: The names an extra option or a report value may have that ``add_need`` took as its
#: own keywords, and that ``create_need`` takes as arguments rather than as fields
#: (``content`` and ``title`` every directive sets itself).
_CREATION_ARGUMENTS = ("doctype", "jinja_content", "full_title", "allow_type_coercion")

#: The need fields each directive sets itself, by the kind of need it creates: what
#: :meth:`TestCommonDirective.create_report_need` is handed, exactly, beside the
#: report-path and source-location fields (named by configuration) and the configured
#: extra options. ``tr_extra_options`` may name none of them (#2181), but a core field
#: of the field schema a directive leaves unset (``style``, which test-case alone sets):
#: there it is the field, and on a test case it refuses the need.
DIRECTIVE_FIELDS: dict[str, frozenset[str]] = {
    "file": frozenset({*_EVERY_NEED, *FILE_NEED_FIELDS}),
    "suite": frozenset({*_EVERY_NEED, *SUITE_NEED_FIELDS}),
    "case": frozenset(
        {
            *_EVERY_NEED,
            "style",
            "suite",
            "case",
            "case_name",
            "case_parameter",
            "classname",
            "result",
            "time",
        }
    ),
}


def _report_physical(
    srcdir: str | os.PathLike[str], path: str | os.PathLike[str]
) -> NeedSourcePhysical | None:
    """Where a report file is, for its ``report`` hop: under the ``"srcdir"`` root.

    The path is POSIX and relative to the Sphinx source directory, with ``..`` for a file
    outside it; ``None`` where no relative path exists (another drive, on Windows). No
    line: the parsers keep no position for an element of the report.

    Sphinx-Needs' own rule for a file's location (its private ``physical_for``),
    computed here because this package imports no private Sphinx-Needs name;
    ``tests/test_source_hops.py`` holds the two equal.
    """
    try:
        relative = os.path.relpath(os.path.abspath(path), os.path.abspath(srcdir))
    except ValueError:
        return None
    return NeedSourcePhysical(root="srcdir", path=PurePath(relative).as_posix())


def _given(value: Any) -> str | None:
    """A report value as a string, or ``None`` for the parsers' placeholder of an
    absent one (``"unknown"``) and for no value at all."""
    return None if value in (UNKNOWN, None, "") else str(value)


def _case_source_file(case: Mapping[str, Any]) -> str | None:
    """The test's source file as the report gives it, or ``None`` when it gives none.

    The parsers report ``"unknown"`` for an absent ``file`` attribute (the norm for
    pytest, whose default ``junit_family = xunit2`` leaves it out).
    """
    return _given(case.get("file", UNKNOWN))


_SOURCE_LANGUAGES: Mapping[str, str] = {
    # every suffix sphinx-codelinks traces, with the name it gives a file of it
    # (``tests/test_source_hops.py`` holds the two equal)
    ".c": "c",
    **dict.fromkeys(
        (".ci", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hxx", ".hh", ".ihl"), "cpp"
    ),
    ".py": "python",
    ".cs": "csharp",
    **dict.fromkeys((".ts", ".tsx", ".mts", ".cts"), "typescript"),
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs"), "javascript"),
    ".yml": "yaml",
    ".yaml": "yaml",
    ".rs": "rust",
    ".go": "go",
    ".jsonc": "jsonc",
    ".json": "jsonc",
    **dict.fromkeys((".sh", ".bash", ".zsh", ".ksh"), "bash"),
    # the other languages whose test runners write a report naming the test's file
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".groovy": "groovy",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
    ".erl": "erlang",
    ".fs": "fsharp",
    ".fsx": "fsharp",
    ".vb": "vb",
    ".lua": "lua",
    ".pl": "perl",
    ".pm": "perl",
    ".r": "r",
}
"""The language of a test's source file by its suffix, in lower case: the names a
``code`` hop records, as editors' language identifiers spell them."""


def _source_language(path: str) -> str | None:
    """The language of a test's source file by its suffix, in any case
    (:data:`_SOURCE_LANGUAGES`), or ``None`` for a suffix it does not list.

    Only a lower-case ``.c`` is C: a ``.C`` file is C++, as compilers read it and as
    sphinx-codelinks names it. A ``\\`` separates the path too (a report written on
    Windows).
    """
    suffix = pathlib.PurePosixPath(path.replace("\\", "/")).suffix
    language = _SOURCE_LANGUAGES.get(suffix.lower())
    return "cpp" if language == "c" and suffix != ".c" else language


def _case_source_line(case: Mapping[str, Any]) -> int | None:
    """The test's line in its source file, counted from 1, or ``None`` where it is not
    known to be one.

    The JUnit reader says whether it knew the base of the report's ``line``
    (``line_base_known``, #2381); a line it passed through without knowing, a line
    below 1 (``-1`` is "no line") and a JSON report's line (its mapping says nothing of
    a base) are none. Read from the case itself, as its file is.
    """
    line = case.get("line")
    if case.get("line_base_known") is True and type(line) is int and line >= 1:
        return line
    return None


def _suite_chain(
    suites: list[dict[str, Any]], suite: Mapping[str, Any]
) -> list[Mapping[str, Any]] | None:
    """The suites from a top-level one of ``suites`` down to ``suite``, outermost first,
    or ``None`` if ``suite`` is not in them.

    A parsed suite names its nested suites (``testsuite_nested``), not its parent: the
    chain is read from the parsed report, by identity.
    """
    for candidate in suites:
        if candidate is suite:
            return [candidate]
        below = _suite_chain(candidate.get("testsuite_nested", []), suite)
        if below is not None:
            return [candidate, *below]
    return None


def warn(directive: Directive, subtype: str, message: str) -> None:
    """Report ``message`` as a warning of the ``test_reports.<subtype>`` family.

    Located on ``directive`` -- the file it is WRITTEN in and its line there, as
    ``"<source>:<line>"`` (what Sphinx's own ``SphinxDirective.get_location()`` gives; a
    directive in an included file is located in that file, as docutils' own
    errors are) -- and typed, so ``suppress_warnings`` takes ``test_reports`` or
    ``test_reports.<subtype>``. Any directive will do, ``test-results`` and ``test-env``
    included: only its state machine and line are read.
    """
    source, line = directive.state_machine.get_source_and_line(directive.lineno)
    logger.warning(
        message,
        type="test_reports",
        subtype=subtype,
        location=f"{source}:{line}",
    )


def error_node(message: str) -> nodes.error:
    """The in-page box a directive returns in place of what it could not produce.

    It holds the warning's text as is: Sphinx's smartquotes leaves it alone, so the
    straight quotes of a message (``'<' not found``) are not curled in the page.
    """
    box = nodes.error()
    box["support_smartquotes"] = False
    box += nodes.paragraph(text=message)
    return box


def _links_with(existing: str, link_id: str) -> str:
    """``existing``, a ``:links:`` value, with ``link_id`` appended unless already in it.

    "In it" means one of its ELEMENTS -- the value split on ``;``, ``|`` and ``,``, the
    delimiters sphinx-needs' link parser splits on (``_split_list`` in
    ``sphinx_needs/needs_schema.py``) -- not a substring: ``TF_1`` is not in ``TF_10``.
    The value is otherwise returned as written, so the string handed on only ever gains
    ``;<link_id>`` at its end.
    """
    if not existing:
        return link_id
    if link_id in (element.strip() for element in re.split("[;|,]", existing)):
        return existing
    return existing + ";" + link_id


def _suites_in_pre_order(suites: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Every suite of ``suites`` at every depth: a suite, then its nested suites."""
    for suite in suites:
        yield suite
        yield from _suites_in_pre_order(suite.get("testsuite_nested", []))


def find_suite(results: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    """The suite a hand-written ``:suite:`` names, or ``None``.

    The first TOP-LEVEL suite called ``name``, else the first suite of that name at any
    depth, in pre-order (a suite before its nested suites, report order). A name under
    two parents finds the first in report order; there is no path syntax. ubCode looks a
    suite up by the same rule (``find_suite`` in its ``ubc_test_reports``).
    """
    for suite in results:
        if suite["name"] == name:
            return suite
    for suite in _suites_in_pre_order(results):
        if suite["name"] == name:
            return suite
    return None


#: Who minted an id of an ``:auto_suites:`` / ``:auto_cases:`` expansion: ``("suite",
#: name)`` or ``("case", classname, name, suite id, suite name)`` -- the suite the case is
#: directly in, by its (unique) id and its name. One registry per expansion, suites and
#: cases together (ubCode's ``Planner.seen``).
IdHolder = tuple[str, ...]


def _holder_name(holder: IdHolder) -> str:
    """The name of what minted an id: a suite's name, or a case's."""
    return holder[1] if holder[0] == "suite" else holder[2]


def suite_collision(suite_id: str, first: IdHolder, name: str) -> str:
    """The ``duplicate_id`` text for a suite whose id ``first`` minted already.

    Chosen on whether the two claimants' NAMES are equal, never on the id scheme: two
    suites of one name collide at any length, two different names only in one slice.
    """
    if first == ("suite", name):
        return (
            f"Suite ID {suite_id} already exists by {name} ({name}): the report holds two "
            f"suites named {name}; only the first is expanded"
        )
    return (
        f"Suite ID {suite_id} already exists by {_holder_name(first)} ({name}); "
        "raise tr_suite_id_length"
    )


def case_collision(
    case_id: str,
    first: IdHolder,
    case: IdHolder,
    deterministic: bool,
) -> str:
    """The ``duplicate_id`` text for a case (``case``, an :data:`IdHolder`) whose id
    ``first`` minted already -- ubCode's texts (``case_collision`` in its
    ``ubc_test_reports/src/expansion.rs``), with this extension's option names.

    The same ``classname`` and ``name`` in two suites (deterministic ids do not depend on
    the suite); the same twice in one suite; two different cases that share a
    deterministic id (it keeps only the last dot-separated part of the classname); two
    different cases in one ``tr_case_id_length`` slice of a legacy id. "Only the first is
    expanded" also when sphinx-needs refused the first (another directive held its id):
    the registry records an id before the need is created -- rare, left as is.
    """
    _, classname, name, suite_id, suite_name = case
    if first[0] == "case" and first[1:3] == (classname, name):
        if first[3] != suite_id:
            return (
                f"Case ID exists: {case_id}: the report holds the case {classname}.{name} "
                f"in two suites ({first[4]} and {suite_name}); with deterministic ids "
                "they share one id \N{EM DASH} switch tr_deterministic_case_ids off to "
                "keep them apart, or only the first is expanded"
            )
        return (
            f"Case ID exists: {case_id}: the report holds the case {classname}.{name} "
            "twice; only the first is expanded"
        )
    if first[0] == "case" and deterministic:
        return (
            f"Case ID exists: {case_id}: the cases {first[1]}.{first[2]} and "
            f"{classname}.{name} share a deterministic id (a deterministic id keeps only "
            "the last part of the classname and joins it to the name with `__`); only "
            "the first is expanded"
        )
    return (
        f"Case ID exists: {case_id}; raise tr_case_id_length, or switch "
        "tr_deterministic_case_ids on"
    )


def new_section(state: RSTState, title_text: str) -> nodes.section:
    """A section titled ``title_text``, registered the way an authored one is.

    What the RST parser does for a section heading (``new_subsection`` in
    ``docutils/parsers/rst/states.py``): the normalised title as the section's name, and
    ``note_implicit_target``, which gives the section its id -- so it has a permalink, a
    ``.. contents::`` entry and a place in the page's table of contents. A second section
    of the same name on the page gets an id of its own; docutils reports the duplicate
    name at INFO level, not as a warning. Append the section itself to the nodes a
    directive returns: ``+=`` on a list splices its CHILDREN instead.
    """
    section = nodes.section()
    section += nodes.title(text=title_text)
    section["names"].append(nodes.fully_normalize_name(title_text))
    state.document.note_implicit_target(section, section)
    return section


class ExtraOptionSpec(dict[str, Callable[[str], Any]]):
    """The ``option_spec`` of a directive taking ``tr_extra_options``: an extra option is
    found by any case of its name.

    Each extra option is registered under its name in lower case, as docutils looks a
    reStructuredText option up after lowercasing its name. myst-parser looks the name
    up as written, so a name written in another case -- ``:TestType:`` -- is found here
    by its lower case. The directive's own options (``own``, the keys the spec was made
    with) are not: myst-parser matches those exactly, as for every directive.
    """

    def __init__(self, spec: Mapping[str, Callable[[str], Any]]) -> None:
        super().__init__(spec)
        #: the directive's own options
        self.own = frozenset(spec)

    def __missing__(self, key: str) -> Callable[[str], Any]:
        lowered = key.lower()
        if lowered != key and lowered not in self.own and lowered in self:
            return self[lowered]
        raise KeyError(key)


class TestCommonDirective(Directive):
    """
    Common directive, which provides some shared functions to "real" directives.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.env = self.state.document.settings.env
        self.app = self.env.app
        if not hasattr(self.app, "testreport_data"):
            self.app.testreport_data = {}

        # Every one of these is populated by `prepare_basic_options` (and `results` by
        # `load_test_file`) before any directive reads it. Declared here with the type each
        # one actually holds, because the bare `None` they used to start as is what the
        # subclasses' `self.results[0]`, `for x in self.results`, `self.extra_options[k]`
        # and the need's `title=self.test_name` were all being type-checked against.
        # `test_file` and `test_id` start EMPTY rather than `None`: both are required, and
        # the two guards that enforced that are now falsiness checks. For `test_id` that is
        # exactly identical behaviour. For `test_file` it is NOT, and the difference is a
        # bug fix: `prepare_basic_options` runs before `load_test_file` in all four
        # directives, so `test_file_given = self.test_file[:]` raised TypeError on a
        # directive written without `:file:` before the guard in `load_test_file` could
        # ever be reached -- that guard was dead code. The slice is now a no-op and the
        # guard is live: such a directive is an `option_missing` refusal (#2052; it raised
        # TestReportFileNotSetError, a SphinxError, until then).
        self.test_file: str = ""
        #: Whatever the JUnit/JSON parser returned -- untyped by construction.
        self.results: Any = None
        self.docname: str = ""
        self.test_name: str = ""
        self.test_id: str = ""
        self.test_content: str = ""
        self.test_file_given: str = ""
        #: Why ``load_test_file`` returned ``None``: the text it warned, for the box.
        self.report_error: str = ""
        #: The first option the directive refuses, as ``(subtype, message)``: recorded by
        #: ``prepare_basic_options`` (and the directive's own option checks), reported by
        #: ``run`` through ``refuse`` before any need is created.
        self.refusal: tuple[str, str] | None = None
        self.test_links: str = ""
        self.test_tags: str = ""
        self.test_status: str | None = None
        self.collapse: bool | str = False
        self.need_type: str = ""
        #: Values read off the Sphinx config and the report, so `Any` rather than `str`.
        self.extra_options: dict[str, Any] = {}

        self.log = logging.getLogger(__name__)

    def report_file_field(self) -> str:
        """Need field carrying the XML report path (renameable via config).

        Renaming it is what frees ``file``/``line`` for the *test source*
        location, so every directive must honour the option -- not only the
        field registration.
        """
        return getattr(self.app.config, "tr_file_option", "file")

    def source_location_fields(self, case: Any) -> dict[str, Any]:
        """Need fields for the ``<testcase>`` file/line attributes.

        The parser reports ``"unknown"``/``-1`` when the attributes are absent,
        which is the norm for pytest: its default ``junit_family = xunit2``
        filters them out. Those sentinels become ``None``, so the fields are
        null -- never a fake location, and never ``""`` -- as the converter
        writes them.
        """
        file_field = getattr(self.app.config, "tr_source_file_option", "case_file")
        line_field = getattr(self.app.config, "tr_source_line_option", "case_line")

        source_line = case.get("line", -1)

        return {
            file_field: _case_source_file(case),
            line_field: None if source_line in (-1, None, "") else str(source_line),
        }

    def deterministic_case_id_for(self, case: dict[str, Any]) -> str | None:
        """Deterministic ID for ``case``, or ``None`` if the option is off."""
        if not getattr(self.app.config, "tr_deterministic_case_ids", False):
            return None

        return deterministic_case_id(
            classname=case.get("classname", ""),
            name=case.get("name", ""),
            file=case.get("file", ""),
            prefix=self.app.config.tr_case[1],
        )

    def refuse(self, subtype: str, message: str) -> list[nodes.Node]:
        """Warn ``message`` as ``test_reports.<subtype>`` and return the error box."""
        warn(self, subtype, message)
        return [error_node(message)]

    def refuse_option(self, subtype: str, message: str) -> None:
        """Record an option refusal; the first one recorded is the one reported."""
        if self.refusal is None:
            self.refusal = (subtype, message)

    def report_hops(
        self,
        kind: str,
        suite: Mapping[str, Any] | None,
        case: Mapping[str, Any] | None,
    ) -> tuple[NeedSourceHop, ...]:
        """Where this directive's need came from before the page, innermost first.

        These are the ``first`` hops of ``NeedItemSource.from_directive``, which adds the
        page (and an included file) the directive is written on. **Provisional**, as
        Sphinx-Needs' hops are: they reach no ``needs.json``.

        - A test case's ``code`` hop: the test's source file, as the report's ``file``
          gives it (:func:`_case_source_file`, the case's own value, never a report key
          or extra option of the same field name, #2411), with ``/`` for a ``\\`` (a
          report written on Windows; the need's field keeps the value as given), and no
          hop where the report gives none. ``root`` is ``None``: the path is relative to
          the test run's root (pytest's rootdir), which this build does not know. Its
          ``start_line`` is the case's ``line`` where the reader knows what the report
          counts it from (``line_base_known``: a line-base mark, a plain pytest report,
          a Google Test case, or an explicit ``tr_line_base``; #2381) and it is a line of
          the file, counted from 1; for a pytest test, the line of its first decorator,
          or of its ``def``. No ``end_line``: no report gives one. A line of a producer
          the reader does not recognise is no hop's, as the need's ``case_line`` keeps
          it as the report wrote it. ``language`` is the language's name, as a code
          hop records it, by the file's suffix (:func:`_source_language`), and for a
          suffix sphinx-codelinks traces the name it gives (``python``, ``cpp``, ...);
          ``None`` for a suffix it does not know: the report does not say what language
          the test is written in.
        - The ``report`` hop: the report file, under the source directory
          (:func:`_report_physical`), its own suffix as ``language`` (``".xml"``,
          ``".json"``). Its semantic location is the element in the report, outermost
          first, one entry per kind (the vocabulary is open):

          - ``"suite"``: a test suite's name, one entry per level from the top-level
            suite down to the suite itself, or to the suite the case is directly in (a
            ``test-suite`` and a ``test-case``);
          - ``"scope"``: the test case's ``classname``;
          - ``"case"``: the test case's name, without its parameter, which is the
            ``("parameter", ...)`` extra where the name carries one (``test_x[3]``)
            or the report gives one (Google Test's ``value_param`` / ``type_param``):
            the need's ``case_parameter``, one rule for both
            (:func:`~ub_test_reports.identity.case_name_and_parameter`).

          A suite or a classname the report does not give (the parsers' ``"unknown"``)
          has no entry; a case always has one (JUnit requires its ``name``), its name as
          the parser gives it, a placeholder too. A ``test-file``'s report hop is the
          whole file: its semantic location is ``None``, as a ``file`` hop's is.

        :param kind: ``file``, ``suite`` or ``case``: the key of :data:`DIRECTIVE_FIELDS`.
        :param suite: The suite as the report gives it, for ``suite`` and ``case``: the
            suite itself, or the one the case is directly in.
        :param case: The test case as the report gives it, for ``case``.
        """
        hops: list[NeedSourceHop] = []
        semantic: list[NeedSourceSemantic] = []
        if suite is not None:
            chain = _suite_chain(self.results or [], suite) or [suite]
            semantic.extend(
                NeedSourceSemantic(kind="suite", name=name)
                for level in chain
                if (name := _given(level.get("name"))) is not None
            )
        if case is not None:
            if (source_file := _case_source_file(case)) is not None:
                hops.append(
                    NeedSourceHop(
                        kind="code",
                        physical=NeedSourcePhysical(
                            path=source_file.replace("\\", "/"),
                            start_line=_case_source_line(case),
                        ),
                        language=_source_language(source_file),
                    )
                )
            if (classname := _given(case.get("classname"))) is not None:
                semantic.append(NeedSourceSemantic(kind="scope", name=classname))
            name, parameter = case_name_and_parameter(case)
            semantic.append(
                NeedSourceSemantic(
                    kind="case",
                    name=name,
                    extras=() if parameter is None else (("parameter", parameter),),
                )
            )
        hops.append(
            NeedSourceHop(
                kind="report",
                physical=_report_physical(self.env.srcdir, self.test_file),
                semantic=tuple(semantic) or None,
                language=os.path.splitext(self.test_file)[1] or None,
            )
        )
        return tuple(hops)

    def create_report_need(
        self,
        kind: str,
        own: Mapping[str, Any],
        report_fields: Mapping[str, Any],
        suite: Mapping[str, Any] | None = None,
        case: Mapping[str, Any] | None = None,
    ) -> list[nodes.Node]:
        """Create this directive's need through Sphinx-Needs' ``create_need``.

        :param kind: ``file``, ``suite`` or ``case``: the key of
            :data:`DIRECTIVE_FIELDS`.
        :param own: The values of the fields the directive sets itself, exactly the
            names :data:`DIRECTIVE_FIELDS` lists for ``kind``.
        :param report_fields: The fields whose names configuration chooses (the
            report path, the source location, the extra options) and the report's own
            further values. A name also in ``own`` is refused, never an override: the
            configuration check keeps ``tr_extra_options`` from naming one, and a report
            value of such a name refuses the need.
        :param suite: The suite as the report gives it, for ``suite`` and ``case``
            (the suite itself, or the one the case is directly in), and
        :param case: the test case as the report gives it, for ``case``: what the
            ``code`` and ``report`` hops are built from (:meth:`report_hops`).
        :return: The need's nodes.
        :raises InvalidNeedException: What ``create_need`` raises, and for a name in
            both mappings.
        """
        if (kind == "case") != (case is not None) or (kind == "file") != (
            suite is None
        ):
            raise AssertionError(
                f"a {kind} need is given suite={suite!r}, case={case!r}"
            )
        if own.keys() != DIRECTIVE_FIELDS[kind]:
            raise AssertionError(
                f"the {kind} directive sets {sorted(own)}, "
                f"DIRECTIVE_FIELDS lists {sorted(DIRECTIVE_FIELDS[kind])}"
            )
        if clashing := sorted(own.keys() & report_fields.keys()):
            raise InvalidNeedException(
                "invalid_kwargs",
                f"{clashing!r} given by the report or the configuration, and set by "
                f"the directive itself",
            )
        values = {**own, **report_fields}
        need_id, title, content = (
            values.pop("id"),
            values.pop("title"),
            values.pop("content"),
        )
        need_type = values.pop("type")
        # each name where the project's schema puts it: a link type to the links, any
        # other name to the fields (a report value or a property target may be either)
        schema = SphinxNeedsData(self.env).get_schema()
        link_names = set(schema.iter_link_field_names())
        # the names add_need took as its own keywords and create_need takes as
        # arguments, unless the project declares a field of the name
        declared = {
            *link_names,
            *schema.iter_core_field_names(),
            *schema.iter_extra_field_names(),
        }
        arguments = {
            name: values.pop(name)
            for name in _CREATION_ARGUMENTS
            if name in values and name not in declared
        }
        # a declared full_title (an extra option always is) is the field, and still the
        # full title a generated id is derived from, as add_need took it
        if "full_title" in values:
            arguments["full_title"] = values["full_title"]
        # the line the directive is written on, resolved through the state machine (a
        # need a test-report generates: the test-report's own line), and where the need
        # came from: the report (and the test's file), then the page
        source = NeedItemSource.from_directive(
            self, first=self.report_hops(kind, suite, case)
        )
        _, created = create_need(
            self.app,
            self.state,
            source,
            need_type,
            title,
            id=need_id,
            content=content,
            doctype=arguments.get("doctype"),
            # the option's string, as add_need took and recorded it
            jinja_content=arguments.get("jinja_content"),
            full_title=arguments.get("full_title"),
            allow_type_coercion=arguments.get("allow_type_coercion", True),
            fields={k: v for k, v in values.items() if k not in link_names},
            links={k: v for k, v in values.items() if k in link_names},
        )
        return created

    def need_refused(self, error: InvalidNeedException) -> list[nodes.Node]:
        """Report sphinx-needs' refusal of this directive's need, and return the box.

        An id the directive did not author -- generated, because no ``:id:`` was written --
        gets the way out added. An expansion hands its directives the ids it minted as
        options, so theirs count as authored: the expansion's own collisions are its
        ``duplicate_id`` warnings, and this is another directive holding the id.
        """
        # sphinx-needs' own `need` directive's shape, without its `[duplicate_id]`-style
        # tag, which would read like a subtype of this family.
        message = f"Need could not be created: {error.message}"
        if "id" not in self.options:
            message = message.rstrip(".") + "; give the directive an :id: of its own"
        return self.refuse("need", message)

    def collect_extra_options(self) -> None:
        """Collect any extra options and their values that were specified in the directive.

        docutils lowercases an option's name before it looks it up, so a configured name is
        registered and read in lower case, and stored under the name it was configured with
        -- the need field's name. myst-parser hands a name over as written, so an extra
        option written in another case is first keyed by its lower case
        (:class:`ExtraOptionSpec` let it through); written twice in two cases, the one in
        lower case, else the first written, keeps its value and the other is reported.
        """
        tr_extra_options = getattr(self.app.config, "tr_extra_options", [])
        self.extra_options = {}

        if tr_extra_options:
            registered = {option_name.lower() for option_name in tr_extra_options}
            #: each extra option written, by its lower case: every spelling written
            spellings: dict[str, list[str]] = {}
            for written in self.options:
                if (lowered := written.lower()) in registered:
                    spellings.setdefault(lowered, []).append(written)
            for lowered, written in spellings.items():
                kept = lowered if lowered in written else written[0]
                for repeat in written:
                    if repeat != kept:
                        self.options.pop(repeat)
                        warn(
                            self,
                            "option_invalid",
                            f"Option '{repeat}' repeats option '{kept}' (option names "
                            "are matched ignoring case); it is ignored",
                        )
                if kept != lowered:
                    self.options[lowered] = self.options.pop(kept)
            for option_name in tr_extra_options:
                if option_name.lower() in self.options:
                    self.extra_options[option_name] = self.options[option_name.lower()]

    def load_test_file(self) -> list[dict[str, Any]] | None:
        """
        Loads the defined test_file under self.test_file.

        ``prepare_basic_options`` must be called first

        :return: the parsed report, or ``None`` when it does not exist or cannot be read
            -- that is warned here, and ``report_error`` holds the warning's text for the
            directive's error box.
        """
        if not self.test_file:
            # `prepare_basic_options` has recorded this refusal; a directive reports it
            # before reading. Said here too for a caller that did not.
            self.report_error = "Option test_file must be set."
            warn(self, "option_missing", self.report_error)
            return None

        test_path = pathlib.Path(self.test_file)
        if not test_path.is_absolute():
            root_path = pathlib.Path(self.app.config.tr_rootdir)
            test_path = root_path / test_path
        self.test_file = str(test_path)
        # The page depends on the report, read or not: an edited report re-reads the
        # page, and so does one that is created or fixed (Sphinx re-reads a page whose
        # dependency is missing on every build). The path that is opened, made absolute:
        # Sphinx reads a relative one against the source directory, which `tr_rootdir`
        # need not be.
        self.env.note_dependency(os.path.abspath(self.test_file))
        if not test_path.exists():
            self.report_error = f"Test file not found: {self.test_file}"
            warn(self, "report_missing", self.report_error)
            return None

        if self.test_file not in self.app.testreport_data:
            try:
                if os.path.splitext(self.test_file)[1] == ".json":
                    mapping = next(iter(self.app.config.tr_json_mapping.values()))
                    parsed = JsonParser(self.test_file, json_mapping=mapping).parse()
                else:
                    # `line_base_known` for the code hop's line (`_case_source_line`)
                    parsed = JUnitParser(
                        self.test_file, line_base=self.app.config.tr_line_base
                    ).parse(line_base_known=True)
                self.app.testreport_data[self.test_file] = parsed
            except ReportReadError as error:
                # Nothing is cached: every directive reading this report says so itself.
                self.report_error = str(error)
                warn(self, "report_unreadable", self.report_error)
                return None

        self.results = self.app.testreport_data[self.test_file]
        return self.results

    def prepare_basic_options(self) -> None:
        """
        Reads and checks the needed basic data like name, id, links, status, ...

        A ``:collapse:`` that is not true or false and a missing ``:file:`` are recorded in
        ``refusal`` rather than raised; the directive reports it.

        :return: None
        """
        self.docname = self.state.document.settings.env.docname

        self.test_name = self.arguments[0]
        self.test_content = "\n".join(self.content)
        if self.name != "test-report":
            self.need_type = self.app.tr_types[self.name][0]
            hashed_id = _fallback_id(
                self.need_type,
                self.test_name,
                self.test_content,
                NeedsSphinxConfig(self.app.config),
            )

            self.test_id = self.options.get(
                "id",
                hashed_id,
            )
        else:
            self.test_id = self.options.get("id", "")

        if not self.test_id:
            raise SphinxError("ID must be set for test-report.")

        self.test_file = self.options.get("file", "")
        self.test_file_given = self.test_file[:]

        self.test_links = self.options.get("links", "")
        self.test_tags = self.options.get("tags", "")
        self.test_status = self.options.get("status")

        self.collapse = str(self.options.get("collapse", ""))

        if isinstance(self.collapse, str) and len(self.collapse) > 0:
            if self.collapse.upper() in ["TRUE", 1, "YES"]:
                self.collapse = True
            elif self.collapse.upper() in ["FALSE", 0, "NO"]:
                self.collapse = False
            else:
                self.refuse_option(
                    "option_invalid", "collapse attribute must be true or false"
                )
                self.collapse = getattr(self.app.config, "needs_collapse_details", True)
        else:
            self.collapse = getattr(self.app.config, "needs_collapse_details", True)

        # After `:collapse:`, the order the two used to raise in.
        if not self.test_file:
            self.refuse_option("option_missing", "Option test_file must be set.")

        # Also collect any extra options while we're at it
        self.collect_extra_options()

    def _apply_property_links(self, properties: dict[str, str]) -> None:
        """Map JUnit <properties> values to sphinx-needs link fields via tr_property_link_types."""
        tr_property_link_types = getattr(self.app.config, "tr_property_link_types", {})
        for prop_name, link_field in tr_property_link_types.items():
            prop_value = properties.get(prop_name, "")
            if prop_value:
                link_ids = ";".join(
                    id_val.strip() for id_val in prop_value.split(",") if id_val.strip()
                )
                if link_field == "links":
                    existing = self.test_links
                else:
                    existing = self.extra_options.get(link_field, "")
                merged = existing + ";" + link_ids if existing else link_ids
                if link_field == "links":
                    self.test_links = merged
                else:
                    self.extra_options[link_field] = merged
