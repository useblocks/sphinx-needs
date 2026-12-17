"""The mount mapping, held to the shared conformance corpus.

``tests/fixtures/mount_mapping_conformance.toml`` is the executable form of
``design/mapping-contract.md``: each case is a ``ubproject.toml`` and a file tree, and
what the contract says the two produce -- the document set, the path each mounted
document is recorded at, and the diagnostics, by reader-neutral class. This repository
is its repository of record and ubCode is to vendor it, so every case is a statement
both readers are held to, and every declared divergence of the contract's §11 table that
a case exercises is recorded on that case as data, citing its row.

Each case is built for real, in its own temporary directory: real files and real
symlinks, a real Sphinx application with the ``dummy`` builder, so the document set is
what ``_MountAwareProject.discover`` found, the recorded paths are what Sphinx reads, and
the diagnostics are the build's own warning and status streams -- nothing here
re-implements the mapping. Asserted:

* each case's outcome: whether the configuration is refused, the sorted docnames, the
  recorded path of every mounted docname (and that no other docname is mounted), the
  findings as a multiset of classes, and, for each docname a case lists under
  ``dependencies``, the files it reads through a reference, resolved;
* a case marked ``divergent`` for sphinx-mounts FAILS against its expectation and PASSES
  against what the marker says this reader does instead, so a fix cannot leave its
  marker behind;
* every ``divergent`` row for ubCode names a row of the contract's §11 table, word for
  word;
* the number of cases, so that a trimmed corpus is a red test rather than reduced
  coverage;
* the shape of every case, and that the header's class table is this runner's.
"""

from __future__ import annotations

import os
import re
import tempfile
import tomllib
from collections import Counter, defaultdict
from collections.abc import Mapping
from io import StringIO
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Any, NamedTuple

import pytest
from docutils.parsers.rst.directives import misc, tables
from sphinx.directives.code import LiteralInclude

from sphinx_mounts.api import mounted_docnames
from sphinx_mounts.config import MountConfigError, TomlConfigError, VariantRuleError
from sphinx_needs_testkit import build_warnings

TESTS_DIR = Path(__file__).parent
CORPUS_PATH = TESTS_DIR / "fixtures" / "mount_mapping_conformance.toml"
CONTRACT_PATH = TESTS_DIR.parent / "design" / "mapping-contract.md"

#: The number of ``[[case]]`` rows the corpus carries.
#:
#: Raising it is the normal consequence of adding a case; lowering it needs a reason in
#: the commit message, and ubCode's vendored copy has to follow either way.
EXPECTED_CASE_COUNT = 163

#: The sections, in the order the corpus gives them.
SECTIONS = (
    "locations",
    "anchoring",
    "shape",
    "dir",
    "files",
    "files-root",
    "derivation",
    "collisions",
    "links",
    "confinement",
    "gating",
)

#: Each class of finding, with sphinx-mounts' code for it, as the header's table writes
#: it: ``(a refusal)`` for a class this reader never reports because it refuses the
#: configuration instead, ``-`` for one it has no report for. ubCode's codes are in the
#: corpus header only: this runner checks the header names this table's codes.
CLASSES: dict[str, str] = {
    "missing_path": "mounts.missing_path",
    "docname_conflict": "mounts.docname_conflict",
    "deprecated_location": "mounts.deprecated_location",
    "unknown_key": "mounts.unknown_key",
    "ignored_option": "mounts.ignored_option",
    "unknown_suffix": "mounts.unknown_suffix",
    "empty_docname": "mounts.empty_docname",
    "mount_at_occupied": "mounts.mount_at_occupied",
    "path_escape": "mounts.path_escape",
    "walk_error": "mounts.walk_error",
    "mount_gated": "mounts.mount_gated",
    "gate_unevaluable": "mounts.variant_rule_unevaluable",
    "invalid_mount": "(a refusal)",
    "invalid_condition": "(a refusal)",
    "mount_overlap": "-",
}

#: sphinx-mounts' code to its class.
_CLASS_OF = {code: name for name, code in CLASSES.items() if code.startswith("mounts.")}

#: The tools a ``divergent`` marker may name; this runner is the first's.
TOOLS = ("sphinx-mounts", "ubcode")
THIS_TOOL = "sphinx-mounts"

#: The source suffixes a case registers when it names none.
DEFAULT_SUFFIXES = (".rst",)

#: The root document the runner writes, unless the case's tree gives one.
HOST_INDEX = ("host/index.rst", "Host\n====\n")

_CASE_KEYS = {
    "name",
    "section",
    "why",
    "toml",
    "tree",
    "source_suffix",
    "divergent",
    "expect",
}
_EXPECT_KEYS = {"refused", "docnames", "paths", "findings", "dependencies"}
_MARKER_KEYS = {
    "sphinx-mounts": {"issue", *_EXPECT_KEYS},
    "ubcode": {"row", *_EXPECT_KEYS},
}

#: A ``[mounts.<subtype>]`` record, in the warning or the status stream.
_CODE = re.compile(r"\[(mounts\.[a-z_]+)\]$")

#: The configuration errors this reader stops a build with.
_REFUSALS = (MountConfigError, TomlConfigError, VariantRuleError)


def _corpus() -> list[dict[str, Any]]:
    return tomllib.loads(CORPUS_PATH.read_text(encoding="utf-8"))["case"]


CASES = _corpus()


def _section_11_points() -> list[str]:
    """The first column of every row of the contract's §11 table."""
    text = CONTRACT_PATH.read_text(encoding="utf-8")
    section = text.split("\n## 11. ", 1)[1].split("\n## 12. ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")]
    # the header row and its rule are the first two
    return [row.split(" | ", 1)[0].removeprefix("| ").strip() for row in rows[2:]]


def _can_symlink() -> bool:
    """Whether this platform lets an unprivileged process create a symlink."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.symlink("target", Path(tmp) / "link")
        except OSError:
            return False
    return True


CAN_SYMLINK = _can_symlink()


# --- the corpus's own shape ------------------------------------------------------------


def test_the_corpus_still_has_every_case() -> None:
    assert len(CASES) == EXPECTED_CASE_COUNT, (
        f"{CORPUS_PATH.name} carries {len(CASES)} cases, expected "
        f"{EXPECTED_CASE_COUNT}. Adding a case means raising EXPECTED_CASE_COUNT; "
        "anything else means cases were lost."
    )


def test_every_case_name_is_unique() -> None:
    names = Counter(case["name"] for case in CASES)
    assert [name for name, count in names.items() if count > 1] == []


def test_every_case_is_in_a_known_section_in_order() -> None:
    """Every case names a section of the header's list, the cases of a section are
    together, and the sections come in the header's order."""
    seen = [case["section"] for case in CASES]
    assert set(seen) <= set(SECTIONS), sorted(set(seen) - set(SECTIONS))
    assert seen == sorted(seen, key=SECTIONS.index)


def _check_expectation(name: str, expect: Mapping[str, Any]) -> None:
    """One expectation -- a case's, or what a marker says a tool answers -- is well
    formed: a refusal states nothing else; otherwise the docnames are sorted and unique,
    every recorded path is of a listed docname, and every finding is a class."""
    assert set(expect) <= _EXPECT_KEYS, (name, sorted(set(expect) - _EXPECT_KEYS))
    if expect.get("refused"):
        assert expect["refused"] is True, name
        assert set(expect) <= {"refused", "findings"}, name
        assert expect.get("findings", []) == [], name
        return
    docnames = expect["docnames"]
    assert docnames == sorted(set(docnames)), name
    assert all(isinstance(d, str) and d for d in docnames), name
    paths = expect["paths"]
    assert set(paths) <= set(docnames), (name, sorted(set(paths) - set(docnames)))
    for recorded in paths.values():
        assert isinstance(recorded, str) and "\\" not in recorded, name
        assert not PurePosixPath(recorded).is_absolute(), name
    findings = expect["findings"]
    assert findings == sorted(findings), name
    assert set(findings) <= set(CLASSES), (name, sorted(set(findings) - set(CLASSES)))
    dependencies = expect.get("dependencies", {})
    assert set(dependencies) <= set(docnames), (
        name,
        sorted(set(dependencies) - set(docnames)),
    )
    for files in dependencies.values():
        assert files == sorted(set(files)), name
        assert all(isinstance(f, str) and f and "\\" not in f for f in files), name
        assert not any(PurePosixPath(f).is_absolute() for f in files), name


def _check_case(case: Mapping[str, Any]) -> None:
    """One case says why, what it builds and what it expects; every key is one the
    header defines, of its own shape; its tree writes only inside its case directory.

    :raises AssertionError: Naming the case, for the first thing that is malformed.
    """
    name = case.get("name", "<unnamed>")
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), name
    assert set(case) <= _CASE_KEYS, (name, sorted(set(case) - _CASE_KEYS))
    assert {"section", "why", "toml", "expect"} <= set(case), name
    assert case["why"] and "\n" not in case["why"], name
    assert isinstance(case["toml"], str), name
    tomllib.loads(case["toml"])  # a case's own TOML is valid TOML
    for relative, entry in case.get("tree", {}).items():
        _inside(relative)
        assert relative != "host/ubproject.toml", name
        if isinstance(entry, dict):
            assert entry in ({"dir": True},) or set(entry) == {"link"}, name
        else:
            assert isinstance(entry, str), name
    suffixes = case.get("source_suffix", list(DEFAULT_SUFFIXES))
    assert suffixes and len(suffixes) == len(set(suffixes)), name
    assert all(s.startswith(".") for s in suffixes), name
    expect = case["expect"]
    assert {"docnames", "paths", "findings"} <= set(expect) or expect.get("refused"), (
        name
    )
    _check_expectation(name, expect)
    for tool, marker in case.get("divergent", {}).items():
        assert tool in TOOLS, (name, tool)
        assert set(marker) <= _MARKER_KEYS[tool], (name, tool)
        answer = _answer(expect, marker)
        assert answer != dict(expect), f"{name}: the {tool} marker changes nothing"
        _check_expectation(f"{name} ({tool})", answer)


def test_every_case_has_a_complete_expectation() -> None:
    """Every case is well formed (collection already refused one that is not: this
    names every malformed case at once rather than the first)."""
    malformed = []
    for case in CASES:
        try:
            _check_case(case)
        except (AssertionError, KeyError, tomllib.TOMLDecodeError) as error:
            malformed.append(f"{case.get('name')}: {error!r}")
    assert malformed == []


def test_every_marker_cites_its_reason() -> None:
    """A ``ubcode`` marker cites a row of the contract's §11 table word for word; a
    ``sphinx-mounts`` marker names the issue tracking it, or says it is not filed yet."""
    points = _section_11_points()
    assert len(points) > 20, "the §11 table was not found"
    for case in CASES:
        marker = case.get("divergent", {})
        if "ubcode" in marker:
            assert marker["ubcode"].get("row") in points, (
                case["name"],
                marker["ubcode"].get("row"),
            )
        if THIS_TOOL in marker:
            assert re.fullmatch(
                r"sphinx-needs#\d+|not filed yet", marker[THIS_TOOL].get("issue", "")
            ), case["name"]


def test_the_header_lists_every_class_and_section() -> None:
    """The header's class table names this runner's classes and sphinx-mounts' codes,
    row for row, and its list of sections is this runner's, in order."""
    header = CORPUS_PATH.read_text(encoding="utf-8").split("\n[[case]]", 1)[0]
    rows = re.findall(
        r"^#\s{5}([a-z_]+)\s{2,}(\S+(?: \S+)*?)\s{2,}(\S+)$", header, re.MULTILINE
    )
    listed = {cls: ours for cls, ours, _theirs in rows if cls != "class"}
    assert len(listed) == len(rows) - 1, "a class is listed twice"
    assert set(listed) == set(CLASSES)
    for cls, code in CLASSES.items():
        assert listed[cls] == code, cls
    prose = " ".join(line.removeprefix("#").strip() for line in header.splitlines())
    assert f"Sections, in this order: {', '.join(SECTIONS)}." in prose
    assert "THIS copy is CANONICAL" in header
    assert "packages/sphinx-mounts/tests/fixtures/mount_mapping_conformance.toml" in (
        header
    )


@pytest.mark.parametrize("relative", ["../x.rst", "/x.rst", "a/../../x.rst", "C:/x"])
def test_a_case_cannot_write_outside_its_directory(relative: str) -> None:
    with pytest.raises(AssertionError, match="outside the case directory"):
        _inside(relative)


# --- running a case --------------------------------------------------------------------


class Outcome(NamedTuple):
    """What the build answered, in the shape of an expectation."""

    refused: bool
    docnames: list[str]
    paths: dict[str, str]
    findings: list[str]
    #: Every docname's dependencies, as the corpus states them; compared only for the
    #: docnames a case lists.
    dependencies: dict[str, list[str]]


def _inside(relative: str) -> Path:
    """The case-directory path for *relative*, refusing one that would land outside it."""
    posix = PurePosixPath(relative)
    if posix.is_absolute() or ".." in posix.parts or ":" in relative or not relative:
        msg = f"{relative!r} is outside the case directory"
        raise AssertionError(msg)
    return Path(*posix.parts)


def _conf_py(suffixes: list[str]) -> str:
    """The host's ``conf.py``: this reader, and the case's suffixes in their order."""
    registered = ", ".join(f"{s!r}: 'restructuredtext'" for s in suffixes)
    return f'extensions = ["sphinx_mounts"]\nsource_suffix = {{{registered}}}\n'


def _make_links(links: list[tuple[Path, str]]) -> None:
    """Create each ``(path, target)`` link as Windows needs it, where POSIX does not
    care: the target with the platform's separator (Windows resolves no ``/`` in a
    relative link target, so ``../cache/x.rst`` would dangle), and a link to a
    directory made as a directory link (a file link to one cannot be entered).

    Links whose targets exist are made first, round by round, so a link to a link
    knows its kind; what is left at the end dangles, and is made as a file link.
    """
    pending = list(links)
    while pending:
        ready = [(p, t) for p, t in pending if (p.parent / t).exists()] or pending
        for path, target in ready:
            path.symlink_to(
                str(PurePath(target)),
                target_is_directory=(path.parent / target).is_dir(),
            )
            pending.remove((path, target))


def test_links_are_made_as_windows_needs_them(tmp_path, monkeypatch) -> None:
    """The runner's links on Windows (sphinx-needs#2634's Windows cell): a relative
    target with the platform's separator, and a link to a directory made as a
    directory link -- with ``/`` and as a file link, every case whose outcome
    goes through a link failed there (``missing_path``, links not followed).
    Driven with ``PureWindowsPath`` and a recording ``symlink_to`` on any platform."""
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "x.rst").write_text("", encoding="utf-8")
    (tmp_path / "sibling").mkdir()
    (tmp_path / "bundle").mkdir()
    made: dict[str, tuple[str, bool]] = {}

    def record(self: Path, target: str, target_is_directory: bool = False) -> None:
        made[self.name] = (target, target_is_directory)

    monkeypatch.setitem(globals(), "PurePath", PureWindowsPath)
    monkeypatch.setattr(Path, "symlink_to", record)
    bundle = tmp_path / "bundle"
    _make_links(
        [
            (bundle / "x.rst", "../cache/x.rst"),
            (bundle / "linked", "../sibling"),
            (bundle / "gone", "../nowhere"),
        ]
    )
    assert made == {
        "x.rst": ("..\\cache\\x.rst", False),
        "linked": ("..\\sibling", True),
        "gone": ("..\\nowhere", False),
    }


def _materialise(case: Mapping[str, Any], root: Path) -> Path:
    """Write the case into *root*: its tree, its ``ubproject.toml``, the runner's
    ``conf.py`` and, unless the tree gives one, the root document. Returns ``host/``."""
    tree = dict(case.get("tree", {}))
    tree.setdefault(*HOST_INDEX)
    # directories and files first, links last, so a link may name anything in the tree
    links: list[tuple[Path, str]] = []
    for relative, entry in tree.items():
        target = root / _inside(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        if entry == {"dir": True}:
            target.mkdir(exist_ok=True)
        elif isinstance(entry, dict):
            links.append((target, entry["link"]))
        else:
            target.write_text(entry, encoding="utf-8")
    _make_links(links)
    host = root / "host"
    host.mkdir(exist_ok=True)
    (host / "ubproject.toml").write_text(case["toml"], encoding="utf-8")
    suffixes = case.get("source_suffix", list(DEFAULT_SUFFIXES))
    (host / "conf.py").write_text(_conf_py(suffixes), encoding="utf-8")
    return host


def _codes(text: str) -> list[str]:
    """Every ``[mounts.<subtype>]`` a stream's records end with."""
    return [
        match[1] for line in text.splitlines() if (match := _CODE.search(line.rstrip()))
    ]


class _Reads(NamedTuple):
    """What ``env.dependencies`` does not say about the table's references, per docname:
    the ``:diff:`` file a ``literalinclude`` reads, which Sphinx records nowhere, and
    the files a ``csv-table`` or ``raw`` ``:file:`` reads, which docutils records though
    they are no reference of the table."""

    diff: dict[str, set[Path]]
    outside: dict[str, set[Path]]


def _record_reads(monkeypatch: pytest.MonkeyPatch) -> _Reads:
    """Instrument the three directives for one build.

    The ``literalinclude`` probe is a plain function, no ``functools.wraps``: sphinx-mounts
    then wraps it in turn, so its own ``relfn2path`` call for ``:diff:`` is made inside
    the table entry and answered as Sphinx's own call for it is.
    """
    reads = _Reads(defaultdict(set), defaultdict(set))
    original_run = LiteralInclude.run

    def literalinclude_run(self: LiteralInclude) -> Any:
        if "diff" in self.options:
            _rel, absolute = self.env.relfn2path(self.options["diff"])
            reads.diff[self.env.docname].add(Path(absolute).resolve())
        return original_run(self)

    monkeypatch.setattr(LiteralInclude, "run", literalinclude_run)
    for owner in (tables.CSVTable, misc.Raw):

        def run(self: Any, _original: Any = owner.run) -> Any:
            settings = self.state.document.settings
            before = set(settings.record_dependencies.list)
            try:
                return _original(self)
            finally:
                added = set(settings.record_dependencies.list) - before
                # docutils records a path relative to the working directory
                docname = settings.env.docname
                reads.outside[docname].update(Path(a).resolve() for a in added)

        monkeypatch.setattr(owner, "run", run)
    return reads


def _run(
    case: Mapping[str, Any],
    root: Path,
    make_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Outcome:
    """Build the case and read off its outcome."""
    host = _materialise(case, root)
    reads = _record_reads(monkeypatch)
    status, warning = StringIO(), StringIO()
    try:
        app = make_app(
            "dummy",
            srcdir=host,
            builddir=root / "_build",
            freshenv=True,
            status=status,
            warning=warning,
        )
        app.build()
    except _REFUSALS:
        return Outcome(True, [], {}, [], {})
    unknown: list[str] = []
    findings: list[str] = []
    records = [*build_warnings(app), *status.getvalue().splitlines()]
    for code in _codes("\n".join(records)):
        if code in _CLASS_OF:
            findings.append(_CLASS_OF[code])
        else:
            unknown.append(code)
    # a record of this reader that is no class of the corpus is a case provoking more
    # than it pins: a broken case, not a finding to ignore
    assert unknown == [], f"the build reported codes no class names: {unknown}"
    mounted = {d for docnames in mounted_docnames(app).values() for d in docnames}
    paths = {
        docname: Path(
            os.path.relpath(app.project.doc2path(docname, absolute=True), host)
        ).as_posix()
        for docname in mounted
    }
    return Outcome(
        False,
        sorted(app.env.found_docs),
        paths,
        sorted(findings),
        _dependencies(app, host, reads),
    )


def _dependencies(app: Any, host: Path, reads: _Reads) -> dict[str, list[str]]:
    """Every document's dependencies as the corpus defines them: the files it reads
    through a reference of the contract's table 3.1. Read from the build environment's
    recorded dependencies (Sphinx records them relative to the source directory,
    absolute, or climbing, depending on its version), each joined to the source
    directory and RESOLVED, plus a ``literalinclude``'s ``:diff:`` file and less a
    ``csv-table`` or ``raw`` ``:file:`` (:class:`_Reads`); kept if it is a file, and
    rendered relative to the resolved ``host/``, ``/``-separated and sorted. (A file a
    page reads both through the table and through ``:file:`` would be left out: no case
    does that.)"""
    srcdir = Path(app.srcdir)
    root = host.resolve()
    found: dict[str, list[str]] = {}
    for docname in set(app.env.dependencies) | set(reads.diff):
        deps = app.env.dependencies.get(docname, ())
        files = {(srcdir / dep).resolve() for dep in deps} | reads.diff[docname]
        files -= reads.outside[docname]
        found[docname] = sorted(
            Path(os.path.relpath(f, root)).as_posix() for f in files if f.is_file()
        )
    return found


def _answer(expect: Mapping[str, Any], marker: Mapping[str, Any]) -> dict[str, Any]:
    """The expectation a marker states: the case's, with the marker's keys in place of
    its own. A refusal replaces everything; a marker answering where the case refuses
    states the whole answer."""
    overrides = {k: v for k, v in marker.items() if k in _EXPECT_KEYS}
    if overrides.get("refused"):
        return dict(overrides)
    if expect.get("refused"):
        return {"findings": [], **overrides}
    return {**expect, **overrides}


def _problems(expect: Mapping[str, Any], outcome: Outcome) -> list[str]:
    """Where *outcome* differs from *expect*, one line per difference."""
    refused = bool(expect.get("refused"))
    if refused or outcome.refused:
        if refused != outcome.refused:
            return [f"refused is {outcome.refused}, expected {refused}"]
        return []
    problems = []
    if outcome.docnames != expect["docnames"]:
        problems.append(f"docnames {outcome.docnames}, expected {expect['docnames']}")
    if outcome.paths != expect["paths"]:
        problems.append(f"paths {outcome.paths}, expected {expect['paths']}")
    if outcome.findings != expect["findings"]:
        problems.append(f"findings {outcome.findings}, expected {expect['findings']}")
    for docname, files in expect.get("dependencies", {}).items():
        found = outcome.dependencies.get(docname, [])
        if found != files:
            problems.append(f"dependencies of {docname} {found}, expected {files}")
    return problems


def _params() -> list[Any]:
    """One parameter per case. A malformed case fails COLLECTION, loudly, rather than
    running as a case that pins less than it says."""
    params = []
    for case in CASES:
        _check_case(case)
        marks = []
        if not CAN_SYMLINK and any(
            isinstance(entry, dict) and "link" in entry
            for entry in case.get("tree", {}).values()
        ):
            marks.append(
                pytest.mark.skip(reason="this platform cannot create a symlink")
            )
        params.append(pytest.param(case, id=case["name"], marks=marks))
    return params


@pytest.mark.parametrize("case", _params())
def test_case(
    case: dict[str, Any],
    tmp_path: Path,
    make_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The case's expectation holds -- or, for a case marked for this reader, fails, and
    what the marker says this reader answers instead holds."""
    outcome = _run(case, tmp_path, make_app, monkeypatch)
    problems = _problems(case["expect"], outcome)
    marker = case.get("divergent", {}).get(THIS_TOOL)
    if marker is None:
        assert problems == [], "\n".join(problems)
        return
    assert problems, (
        f"{case['name']} now answers what the contract says: remove its "
        f"{THIS_TOOL} marker ({marker['issue']})"
    )
    instead = _problems(_answer(case["expect"], marker), outcome)
    assert instead == [], "a second deviation:\n" + "\n".join(instead)
