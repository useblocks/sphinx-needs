"""Needs from Doxygen comments: the plan, the needs a codelinks project's sources yield.

The twin of ubCode's ``ubc_codelinks::doxygen::plan``, held to the shared corpus
``tests/data/extraction/doxygen_mint.yaml``. :func:`plan` is pure: it takes the records
the extraction made of every file of the project (its **universe**: every file its
``source_discover`` finds, as a ``src-trace`` without ``:file:`` or ``:directory:``
would), the ``[analyse.doxygen_needs]`` table and the need types' prefixes, and gives
the exact needs to create, each with the file, row and column it is created at (its
**site**), and the findings about them. It reads no file and no other needs, so a
derived ID, a pairing and a group's members are functions of the project's sources,
never of how the directives slice them, nor of the order files are discovered in.

What is planned:

- one need per Doxygen group (``groups`` configured), created from its first block of
  the command ``defgroup``, else from its first ``addtogroup`` or ``weakgroup`` block,
  typed by the first rule that names the kind ``group`` and whose selectors match, else
  by ``groups``; none for a group such a rule skips;
- one need per documented entity and per documented file, typed by the first rule
  whose selectors match (:class:`_Rules`: the file, the kind, the groups it is in,
  nested groups included), none for a comment whose first matching rule skips (it is
  then, for the plan, as if it were a plain comment);
- for C and C++ (``implementation`` configured), one need per function definition that
  implements documented declarations (:func:`~sphinx_codelinks.analyse.pairing.choose`),
  which takes over the definition's own documentation;
- every ID derived from the entity, without ordinals (:func:`sanitise`, the ladder of
  :func:`_separate`), and those the ladder cannot separate reported, not created;
- the links: trace commands by their configured link type, membership in groups,
  implementation; a membership or implementation link to a planned need that is not
  created (its ID is the ladder's residual collision, or its type is not declared), or
  to a group a rule skips, is left out;
- the tags that say what each need is (``tags``): its entity kind, ``declaration`` or
  ``definition`` for a function-like entity, ``implementation`` for an implementation
  need;
- a finding for each glob key (``rules[].files``, ``implementation.files``) that
  selects no file of the universe.

Creating the planned needs (the ``src-trace`` directive) is not done here.
"""

from __future__ import annotations

import re
import string
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Generic, TypeVar

from sphinx_codelinks.analyse.doxygen import DEFINITION_KINDS
from sphinx_codelinks.analyse.entity import CodeScope
from sphinx_codelinks.analyse.models import CodeDefinition, DoxygenBlock, SourceMap
from sphinx_codelinks.analyse.pairing import choose
from sphinx_codelinks.analyse.references import _relative_posix
from sphinx_codelinks.config import (
    DOXYGEN_UNSELECTED_KINDS,
    DoxygenGroupsConfig,
    DoxygenIdCase,
    DoxygenNeedsConfig,
    DoxygenRule,
    edit_distance,
    field_tags,
    template_pieces,
    usable_field,
)
from sphinx_codelinks.source_discover.source_discover import GitignoreGlobs

DOCTYPE = ".rst"
"""The markup of every planned need's content: reStructuredText."""

DUPLICATE_GROUP = "doxygen_duplicate_group"
"""The finding about a group defined by a second ``@defgroup``."""

DUPLICATE_ID = "doxygen_duplicate_id"
"""The finding about a derived ID the ladder cannot separate from another need's."""

GLOB_UNMATCHED = "doxygen_glob_unmatched"
"""The finding about a glob key that selects no file of the universe. It concerns the
configuration, not a file: its ``path`` is ``""`` and its ``row`` 0."""

GROUP_UNMATCHED = "doxygen_group_unmatched"
"""The finding about a rule's group name that is no Doxygen group of the universe. It
concerns the configuration, as :data:`GLOB_UNMATCHED` does."""

NEAREST_GROUP_DISTANCE = 2
"""How many single-character edits apart a rule's unknown group name may be from the
group a :data:`GROUP_UNMATCHED` finding suggests."""

DUPLICATE_SITES_SHOWN = 5
"""How many of the needs holding a duplicate ID its message lists; the rest are
counted."""

DECLARATION_TAG = "declaration"
"""The tag of a function-like entity's need whose entity has no body."""

DEFINITION_TAG = "definition"
"""The tag of a function-like entity's need whose entity has a body, and of an
implementation need."""

IMPLEMENTATION_TAG = "implementation"
"""The tag of an implementation need."""


class Origin(Enum):
    """What a planned need is made from; needs on one site are listed in this order."""

    GROUP = "group"
    """A Doxygen group's blocks."""
    DOXYGEN = "doxygen"
    """A block documenting an entity or a file."""
    IMPLEMENTATION = "implementation"
    """A C or C++ function definition that implements documented declarations."""


_ORIGIN_RANK = {origin: rank for rank, origin in enumerate(Origin)}


@dataclass(frozen=True)
class Site:
    """Where a planned need is created: a file of the universe, a row and a column."""

    path: str
    """The file, relative to ``src_dir``, ``/``-separated."""
    row: int
    """0-based."""
    column: int
    """0-based, in characters."""


@dataclass(frozen=True)
class PlannedNeed:
    """One need the plan creates."""

    id: str
    type: str
    title: str
    """Plain text, never markup."""
    content: str
    """reStructuredText (:data:`DOCTYPE`), ``""`` when there is none."""
    links: Mapping[str, tuple[str, ...]]
    """Each link type the need links by, in code-point order, mapped to the need IDs it
    links to, each once, in the order they first appear."""
    origin: Origin
    site: Site
    entity: CodeScope | None
    """The entity the need documents or implements: for an entity need its block's
    ``scope``, for an implementation need its documenting block's when it has one
    (``mechanism`` ``doc_comment``), else its definition's (``definition``); ``None``
    for a group or file need."""
    source_map: SourceMap
    """The span of the record the need is made from: its first block's, its
    definition's."""
    tags: tuple[str, ...] = ()
    """What the need is: its entity kind (``file``, ``group``), then ``declaration`` or
    ``definition`` for a function-like entity, then ``implementation`` for an
    implementation need; none with ``tags = false``."""
    content_row: int | None = None
    """The 0-based row the content's lines are counted from, for a warning about the
    content (only ``embed:rst`` can give one): so that the body's first line is the
    first row of the comment it comes from, whatever the declaration before it, and an
    implementation need's comment rather than its definition. ``None``: the site's row.
    Not part of the shared shape."""
    doctype: str = DOCTYPE
    fields: Mapping[str, str] = field(default_factory=dict)
    """The need fields its ``fields`` tables give it (:func:`_fields_and_tags`), in
    code-point order of their names; ``tags`` is never one (it is in :attr:`tags`)."""

    def to_dict(self) -> dict[str, Any]:
        """The need in the shape the shared corpus snapshots; ``fields`` only when the
        need has one."""
        shape: dict[str, Any] = {
            "id": self.id,
            "type": self.type,
            "title": self.title,
            "content": self.content,
            "links": {link: list(ids) for link, ids in self.links.items()},
            "tags": list(self.tags),
        }
        if self.fields:
            shape["fields"] = dict(self.fields)
        shape.update(
            {
                "origin": self.origin.value,
                "site": {
                    "path": self.site.path,
                    "row": self.site.row,
                    "column": self.site.column,
                },
                "entity": self.entity,
            }
        )
        return shape


@dataclass(frozen=True)
class PlanFinding:
    """Something wrong with the planned needs, at a site."""

    code: str
    """:data:`DUPLICATE_GROUP` or :data:`DUPLICATE_ID`."""
    path: str
    row: int
    """0-based."""
    message: str

    def to_dict(self) -> dict[str, Any]:
        """The finding in the shape the shared corpus snapshots."""
        return {
            "code": self.code,
            "path": self.path,
            "row": self.row,
            "msg": self.message,
        }


@dataclass(frozen=True)
class Plan:
    """The needs a universe yields, and the findings about them."""

    needs: tuple[PlannedNeed, ...]
    """Sorted by site path, row and column, then origin."""
    findings: tuple[PlanFinding, ...]
    """Sorted by path, row, code and message."""

    def to_dict(self) -> dict[str, Any]:
        """The plan in the shape the shared corpus snapshots."""
        return {
            "needs": [need.to_dict() for need in self.needs],
            "findings": [finding.to_dict() for finding in self.findings],
        }

    def sited_in(self, paths: Collection[str]) -> list[PlannedNeed]:
        """The planned needs whose site file is one of ``paths``: those a ``src-trace``
        that discovered ``paths`` creates."""
        return [need for need in self.needs if need.site.path in paths]


@dataclass(frozen=True)
class UniverseFile:
    """One file of the universe, as the plan reads it."""

    path: str
    """Relative to ``src_dir``, ``/``-separated."""
    blocks: Sequence[DoxygenBlock] = ()
    """Its Doxygen records."""
    definitions: Sequence[CodeDefinition] = ()
    """Its function definitions."""


def universe_files(
    blocks: Iterable[DoxygenBlock],
    definitions: Iterable[CodeDefinition],
    src_dir: Path,
    paths: Iterable[Path] = (),
) -> list[UniverseFile]:
    """The analysis' records, grouped by file, each file by its path relative to
    ``src_dir``: what :func:`plan` takes.

    :param paths: Every file of the universe, also those without a record, so that the
        plan can tell a glob key that selects no file of the project.
    """
    by_path: dict[str, tuple[list[DoxygenBlock], list[CodeDefinition]]] = defaultdict(
        lambda: ([], [])
    )
    for path in paths:
        by_path.setdefault(_relative_posix(path, src_dir), ([], []))
    for block in blocks:
        by_path[_relative_posix(block.filepath, src_dir)][0].append(block)
    for definition in definitions:
        by_path[_relative_posix(definition.filepath, src_dir)][1].append(definition)
    return [
        UniverseFile(path, tuple(found_blocks), tuple(found_definitions))
        for path, (found_blocks, found_definitions) in sorted(by_path.items())
    ]


# ---------------------------------------------------------------------------------------
# IDs

_OPERATOR_WORDS = {
    "+": "plus",
    "-": "minus",
    "*": "star",
    "/": "slash",
    "%": "percent",
    "^": "caret",
    "&": "amp",
    "|": "pipe",
    "~": "tilde",
    "!": "not",
    "=": "eq",
    "<": "lt",
    ">": "gt",
    ",": "comma",
    "(": "lparen",
    ")": "rparen",
    "[": "lbracket",
    "]": "rbracket",
}

_OPERATOR = re.compile(r"(?<![A-Za-z0-9_])operator( *)([-+*/%^&|~!=<>,()\[\]]+)")
"""An ``operator`` no ASCII letter, digit or ``_`` precedes, the spaces after it, and the
run of operator characters after those."""

_NOT_ALNUM = re.compile(r"[^A-Za-z0-9]+")

_DESTRUCTOR = re.compile(r"(?<![A-Za-z0-9_])~([A-Za-z_][A-Za-z0-9_]*)")
"""A destructor's ``~``: no ASCII letter, digit or ``_`` before it, an ASCII letter or
``_`` after it, and the name it starts."""

_TO_UPPER = str.maketrans(string.ascii_lowercase, string.ascii_uppercase)
_TO_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


# @Derive need IDs from names, IMPL_DOXYGEN_IDS_1, impl, [FE_DOXYGEN_NEEDS]
def sanitise(text: str) -> str:
    """``text`` as the ASCII letters, digits and single ``_`` of a derived ID.

    First every ``operator`` that no ASCII letter, digit or ``_`` precedes and that is
    followed, after optional spaces, by operator characters has each of them spelled as
    ``_<word>_`` (:data:`_OPERATOR_WORDS`: ``==`` is ``_eq__eq_``); then every run of
    characters that are not ASCII letters or digits is one ``_``, and a leading and a
    trailing ``_`` are dropped. So ``Vec::operator==`` is ``Vec_operator_eq_eq``, and the
    result never holds ``__``.
    """
    spelled = _OPERATOR.sub(
        lambda found: (
            "operator"
            + found.group(1)
            + "".join(f"_{_OPERATOR_WORDS[char]}_" for char in found.group(2))
        ),
        text,
    )
    return _NOT_ALNUM.sub("_", spelled).strip("_")


def spell_destructor(name: str) -> str:
    """``name`` with each destructor's ``~`` spelled, before :func:`sanitise`: a ``~``
    that starts the name or follows a character that is no ASCII letter, digit or ``_``,
    and is followed by an ASCII letter or ``_``, is left out, and ``_dtor`` is written
    after the run of ASCII letters, digits and ``_`` that follows it. So
    ``Motor::~Motor`` is ``Motor::Motor_dtor``, never the constructor's
    ``Motor::Motor``; ``operator~`` is no destructor (its ``~`` follows a letter)."""
    return _DESTRUCTOR.sub(r"\1_dtor", name)


def spell_pointers(signature: str) -> str:
    """``signature`` with every ``&&`` spelled `` rref ``, then every ``&`` `` ref `` and
    every ``*`` `` ptr ``: the spelled-signature step of the ladder, so ``put(int)`` and
    ``put(int*)`` sanitise apart (``int``, ``int_ptr``)."""
    return signature.replace("&&", " rref ").replace("&", " ref ").replace("*", " ptr ")


def _cased(text: str, id_case: DoxygenIdCase) -> str:
    """``text`` in ``id_case``, ASCII letters only."""
    if id_case == DoxygenIdCase.upper:
        return text.translate(_TO_UPPER)
    if id_case == DoxygenIdCase.lower:
        return text.translate(_TO_LOWER)
    return text


def _file_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _stem(path: str) -> str:
    """The file's name without its last extension: up to its last ``.`` when that is
    not its first character, else the whole name (``a.tar.gz``: ``a.tar``; ``.h``:
    ``.h``; ``a.``: ``a``)."""
    name = _file_name(path)
    dot = name.rfind(".")
    return name[:dot] if dot > 0 else name


def _extension(path: str) -> str:
    """The file's last extension: after its last ``.`` when that is not its first
    character, else none (``""``)."""
    name = _file_name(path)
    dot = name.rfind(".")
    return name[dot + 1 :] if dot > 0 else ""


def _directory(path: str) -> str:
    """The directory part of the path, ``""`` at the root."""
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _expand(template: str, values: Mapping[str, str]) -> str:
    """``template`` with each placeholder replaced by its value; a placeholder without
    one is written as it stands (validation refuses it before a plan is made)."""
    return "".join(
        values.get(piece.text, f"{{{piece.text}}}") if piece.placeholder else piece.text
        for piece in template_pieces(template)
    )


# ---------------------------------------------------------------------------------------
# What a need is drafted from


@dataclass(eq=False)
class _Draft:
    """A need before its ID is final. Compared by identity: a link names a draft."""

    origin: Origin
    type: str
    template: str
    """The ID template, for a need without an explicit ID."""
    name: str
    """``{name}``, before :func:`sanitise`."""
    kind: str
    """The ladder's kind: the entity's kind, ``file`` or ``group``; an implementation
    need's is its definition's entity kind."""
    site: Site
    signature: str | None
    internal: bool
    """Whether its name is unique within its file only (C and C++ internal linkage)."""
    explicit_id: str | None
    """The ``@need_id`` it is given, used as written."""
    title: str
    content: str
    entity: CodeScope | None
    source_map: SourceMap
    tags: tuple[str, ...] = ()
    content_row: int | None = None
    fields: Mapping[str, str] = field(default_factory=dict)
    links: list[tuple[str, _Draft | str]] = field(default_factory=list)
    """``(link type, target)`` in first-appearance order; a target is a planned need or
    a need ID."""
    id: str = ""

    def order(self) -> tuple[str, int, int, int, str]:
        return (
            self.site.path,
            self.site.row,
            self.site.column,
            _ORIGIN_RANK[self.origin],
            self.id,
        )


R = TypeVar("R", DoxygenBlock, CodeDefinition)


@dataclass(frozen=True)
class _Located(Generic[R]):
    """A record and the file it is in."""

    path: str
    record: R

    @property
    def site(self) -> Site:
        start = self.record.source_map["start"]
        return Site(self.path, start["row"], start["column"])


@dataclass(frozen=True)
class _Pair:
    """A definition that implements documented declarations."""

    definition: _Located[CodeDefinition]
    """The definition, the first of its file with its name and pairing signature."""
    declarations: list[int]
    """The declarations it implements, by index into the universe's blocks, in universe
    order."""
    own: int | None
    """The block documenting the definition, by the same index, if any."""


def _content(
    declaration: str | None, language: str | None, body: str, *, with_declaration: bool
) -> str:
    """A need's content: with ``with_declaration`` and a declaration, the declaration as
    a code block of ``language``, then the body; one blank line between."""
    parts = []
    if with_declaration and declaration:
        parts.append(f".. code-block:: {language}\n\n   {declaration}")
    if body:
        parts.append(body)
    return "\n\n".join(parts)


def _content_row(
    row: int, declaration: str | None, body: str, *, with_declaration: bool
) -> int:
    """The row a need's content is counted from (:attr:`PlannedNeed.content_row`): the
    comment's first ``row``, less the lines the declaration's code block and the blank
    line after it take before the body (never before the file's first row)."""
    if with_declaration and declaration and body:
        return max(row - 4, 0)
    return row


def _pairing_signature(signature: str | None, scope: CodeScope) -> str | None:
    """The signature a record pairs by: none in a C file, where functions have no
    overloads."""
    return None if scope["language"] == "c" else signature


def _same_node(scope: CodeScope) -> tuple[str, int, int, str | None]:
    """What tells one entity node of a file from another: its kind, lines and name."""
    return (scope["kind"], scope["start"], scope["end"], scope["qualified_name"])


GROUP_KIND = "group"
"""The rule kind of a group's need."""

IMPLEMENTATION_KIND = "implementation"
"""The rule kind of an implementation need."""


class _Rules:
    """The rules of the needs made from comments: whether a comment (or a group) makes
    one, and the type and ID template of its need."""

    def __init__(self, config: DoxygenNeedsConfig) -> None:
        self._rules = [
            (
                rule,
                None if rule.files is None else GitignoreGlobs(rule.files),
                None if rule.groups is None else frozenset(rule.groups),
            )
            for rule in config.rules
        ]
        self.by_groups = any(rule.groups is not None for rule in config.rules)
        """Whether a rule selects by group, so that the groups a comment is in matter."""

    def first(
        self, path: str, kind: str, groups: Collection[str] = ()
    ) -> DoxygenRule | None:
        """The first rule whose selectors all match: the file ``path``, the kind
        ``kind`` (an entity's, ``file``, ``group`` or ``implementation``) and, for a
        rule with ``groups``, one of the names in ``groups`` (every group the comment's
        entity or file is in, nested groups included; for a group, its own name and
        every group it is nested in; for an implementation need, every group of a
        declaration it implements). A rule without ``files`` selects every file, one
        without ``groups`` whatever the groups, one without ``kinds`` every kind but
        ``group`` and ``implementation`` (:data:`DOXYGEN_UNSELECTED_KINDS`)."""
        for rule, files, names in self._rules:
            if rule.kinds is None:
                if kind in DOXYGEN_UNSELECTED_KINDS:
                    continue
            elif kind not in rule.kinds:
                continue
            if files is not None and not files.selects(path):
                continue
            if names is not None and names.isdisjoint(groups):
                continue
            return rule
        return None


def _type_and_template(
    rule: DoxygenRule | None, need_type: str, template: str
) -> tuple[str, str]:
    """The type and ID template ``rule`` gives, each falling back to ``need_type`` and
    ``template`` (the table's, or ``groups``')."""
    if rule is None:
        return need_type, template
    return (
        rule.type if rule.type is not None else need_type,
        rule.id_template if rule.id_template is not None else template,
    )


def _fields_and_tags(
    base: Mapping[str, str],
    rule: DoxygenRule | None,
    kind_tags: tuple[str, ...],
    declared: Mapping[str, str | None],
) -> tuple[dict[str, str], tuple[str, ...]]:
    """A need's fields and tags. The fields: the table ``base`` (the table's own,
    ``groups``' or ``implementation``'s), then the first matching ``rule``'s
    ``fields`` over it key by key; each key that does not reach the needs left out
    (:func:`usable_field`, ``declared`` the needs configuration's fields); in
    code-point order of the names. ``tags`` is no field of them: ``kind_tags`` (the
    kind tags, none with ``tags = false``) then the tags of its value
    (:func:`~sphinx_codelinks.config.field_tags`), each tag once, in order."""
    merged = dict(base)
    if rule is not None and rule.fields is not None:
        merged.update(rule.fields)
    fields = {
        name: merged[name]
        for name in sorted(merged)
        if name != "tags" and usable_field(name, declared)
    }
    tags = list(kind_tags)
    for tag in field_tags(merged.get("tags", "")):
        if tag not in tags:
            tags.append(tag)
    return fields, tuple(tags)


def _entity_tags(kind: str, block: DoxygenBlock) -> tuple[str, ...]:
    """An entity or file need's tags: its kind, then for a function-like entity
    ``definition`` when the entity has a body, else ``declaration``."""
    if block.block == "entity" and kind in DEFINITION_KINDS:
        return (kind, DEFINITION_TAG if block.definition else DECLARATION_TAG)
    return (kind,)


SCOPE_KINDS = frozenset({"class", "struct", "union", "interface"})
"""The entity kinds whose need a member's need links to with ``scope_link``."""


def _semantic_names(
    entity: CodeScope | None,
) -> tuple[str | None, tuple[str, ...]] | None:
    """An entity's language and the names of its ``semantic`` path; ``None`` without
    one."""
    semantic = entity.get("semantic") if entity is not None else None
    if entity is None or not semantic:
        return None
    return entity["language"], tuple(part["name"] for part in semantic)


def _kind_and_name(located: _Located[DoxygenBlock]) -> tuple[str, str, str | None]:
    """An entity or file block's kind (the entity's, or ``file``), ``{name}`` (the
    entity's qualified name, or the file's path) and scope language."""
    block = located.record
    scope = block.scope
    if block.block == "entity" and scope is not None:
        return (
            scope["entity_kind"] or "",
            scope["qualified_name"] or "",
            scope["language"],
        )
    return "file", located.path, None


# ---------------------------------------------------------------------------------------
# The plan


# @Plan the needs of a project's Doxygen comments, IMPL_DOXYGEN_PLAN_1, impl, [FE_DOXYGEN_NEEDS]
def plan(
    universe: Iterable[UniverseFile],
    config: DoxygenNeedsConfig,
    prefixes: Mapping[str, str],
    fields: Mapping[str, str | None] | None = None,
) -> Plan:
    """The needs a project's universe yields, and the findings about them.

    :param universe: Every file of the project with its Doxygen records and function
        definitions, in any order (:func:`universe_files`).
    :param config: The ``[analyse.doxygen_needs]`` table, as validation accepted it.
    :param prefixes: Each declared need type mapped to its ``prefix``; a type not in it
        fills ``{prefix}`` with nothing.
    :param fields: Each declared need field that is no link type, mapped to its schema
        ``type`` (``None`` when it gives none): the ``fields`` keys besides ``status``
        and ``tags`` that reach the needs (:func:`~sphinx_codelinks.config.
        usable_field`). ``None``: none.
    :return: The planned needs, sorted by site, then origin; the findings, sorted.
    """
    planner = _Planner(universe, config, prefixes, fields or {})
    return planner.plan()


def _duplicate_message(need_id: str, holding: list[_Draft], sites: str) -> str:
    """The finding of a derived ID that other needs hold too: how many of its holders
    derived it and how many were given it by ``@need_id`` (named only when some were),
    and where they are."""
    derived = sum(1 for draft in holding if draft.explicit_id is None)
    pinned = len(holding) - derived
    if pinned:
        held = (
            f"derived for {derived} {'entity' if derived == 1 else 'entities'} and "
            f"given by '@need_id' to {pinned}"
        )
        advice = "give each derived one '@need_id'"
    else:
        held = f"derived for {derived} entities"
        advice = "give each one '@need_id'"
    return (
        f"Doxygen need ID '{need_id}' is {held} ({sites}); this one is not created, "
        f"and the implementation and membership links to it are dropped; {advice}"
    )


class _Planner:
    """One :func:`plan` call's state."""

    def __init__(
        self,
        universe: Iterable[UniverseFile],
        config: DoxygenNeedsConfig,
        prefixes: Mapping[str, str],
        fields: Mapping[str, str | None],
    ) -> None:
        self.config = config
        self.prefixes = prefixes
        self.declared_fields = fields
        self.rules = _Rules(config)
        self.links: dict[str, str] = {}
        for trace in config.trace_commands:
            self.links.setdefault(trace.command, trace.link)
        files = sorted(universe, key=lambda file: file.path)
        # universe order: by path, then row, then column
        self.blocks = sorted(
            (_Located(file.path, block) for file in files for block in file.blocks),
            key=lambda located: (
                located.path,
                located.record.source_map["start"]["row"],
                located.record.source_map["start"]["column"],
            ),
        )
        self.definitions = sorted(
            (
                _Located(file.path, definition)
                for file in files
                for definition in file.definitions
            ),
            key=lambda located: (
                located.path,
                located.record.source_map["start"]["row"],
                located.record.source_map["start"]["column"],
            ),
        )
        self.paths = [file.path for file in files]
        """Every file of the universe, with or without records."""
        self.drafts: list[_Draft] = []
        self.findings: list[PlanFinding] = []
        self.groups: dict[str, _Draft] = {}
        self.skipped_groups: set[str] = set()
        """The groups a rule skips: no need, and no membership link to them."""
        self.group_blocks = _group_blocks(self.blocks)
        self.parents = {
            name: _group_parents(name, blocks)
            for name, blocks in self.group_blocks.items()
        }
        self._nesting: dict[str, frozenset[str]] = {}
        # the entity and file blocks a rule skips, by index into ``blocks``: they make
        # no need, are no documented declaration and document no definition
        self.skipped = {
            index
            for index, located in enumerate(self.blocks)
            if located.record.block != "group"
            and (rule := self._rule_of(located)) is not None
            and rule.skip
        }

    def _nested_in(self, name: str) -> frozenset[str]:
        """``name`` and every group it is nested in: the groups its blocks name as
        parents, theirs, and so on (a membership cycle ends where it closes)."""
        known = self._nesting.get(name)
        if known is not None:
            return known
        found: dict[str, None] = {}
        pending = [name]
        while pending:
            group = pending.pop()
            if group in found:
                continue
            found[group] = None
            pending.extend(self.parents.get(group, ()))
        nested = frozenset(found)
        self._nesting[name] = nested
        return nested

    def _groups_of(self, block: DoxygenBlock) -> frozenset[str]:
        """Every group the entity or file of ``block`` is in: those it is a member of
        (:meth:`_member_of`) and every group they are nested in."""
        if not self.rules.by_groups:
            return frozenset()
        return frozenset().union(
            *(self._nested_in(name) for name in self._member_of(block))
        )

    def _rule_of(self, located: _Located[DoxygenBlock]) -> DoxygenRule | None:
        """The first rule that selects an entity or file block."""
        return self.rules.first(
            located.path,
            _kind_and_name(located)[0],
            self._groups_of(located.record),
        )

    def plan(self) -> Plan:
        self._glob_findings()
        self._group_findings()
        if self.config.groups is not None:
            self._plan_groups(self.config.groups)
        paired = [(pair, self._implementation_rule(pair)) for pair in self._pair()]
        # a definition's own block is its implementation need's, also when a rule skips
        # that need: the skipped definition then makes no need at all
        consumed = {pair.own for pair, _ in paired if pair.own is not None}
        pairs = [(pair, rule) for pair, rule in paired if rule is None or not rule.skip]
        drafted = self._plan_documented(consumed)
        if self.config.scope_link:
            self._scope_links(drafted, self.config.scope_link)
        self._plan_implementations(pairs, drafted)
        suppressed = self._assign_ids()
        needs = [
            self._planned(draft, suppressed)
            for draft in sorted(self.drafts, key=_Draft.order)
            if draft not in suppressed
        ]
        findings = sorted(
            self.findings,
            key=lambda finding: (
                finding.path,
                finding.row,
                finding.code,
                finding.message,
            ),
        )
        return Plan(tuple(needs), tuple(findings))

    # --- the configuration ---------------------------------------------------------

    def _glob_findings(self) -> None:
        """A finding for each glob key that selects no file of the universe (none for an
        empty universe): ``rules[].files`` in rule order, then ``implementation.files``.
        It concerns the configuration: ``path`` ``""``, ``row`` 0."""
        if not self.paths:
            return
        keys = [
            (f"doxygen_needs.rules[{index}].files", rule.files)
            for index, rule in enumerate(self.config.rules)
            if rule.files is not None
        ]
        if self.config.implementation is not None:
            keys.append(
                ("doxygen_needs.implementation.files", self.config.implementation.files)
            )
        for key, patterns in keys:
            globs = GitignoreGlobs(patterns)
            if not any(globs.selects(path) for path in self.paths):
                self.findings.append(
                    PlanFinding(
                        GLOB_UNMATCHED,
                        "",
                        0,
                        f"`{key}` selects none of the project's files (its patterns "
                        "are matched like .gitignore lines against each file's path "
                        "below src_dir)",
                    )
                )

    def _group_findings(self) -> None:
        """A finding for each group name of a rule's ``groups`` that is no Doxygen group
        of the universe: no block defines it (``@defgroup``, ``@addtogroup``,
        ``@weakgroup``) or names it in an ``@ingroup`` (none for an empty universe).
        Rule by rule, each rule's names in their order, each once; suggesting the
        group the fewest edits apart (:func:`~sphinx_codelinks.config.edit_distance`),
        at most :data:`NEAREST_GROUP_DISTANCE`, the first in code-point order of
        several. It concerns the configuration: ``path`` ``""``, ``row`` 0."""
        if not self.paths:
            return
        known = set(self.group_blocks)
        known.update(name for located in self.blocks for name in located.record.ingroup)
        for index, rule in enumerate(self.config.rules):
            for name in dict.fromkeys(rule.groups or ()):
                if name in known:
                    continue
                near = _nearest(name, known, NEAREST_GROUP_DISTANCE)
                self.findings.append(
                    PlanFinding(
                        GROUP_UNMATCHED,
                        "",
                        0,
                        f"`doxygen_needs.rules[{index}].groups` names `{name}`, which "
                        "is no Doxygen group of the project"
                        + (f"; did you mean `{near}`?" if near is not None else ""),
                    )
                )

    # --- links ------------------------------------------------------------------------

    def _trace_links(
        self, located: _Located[DoxygenBlock]
    ) -> list[tuple[str, _Draft | str]]:
        """A block's trace commands as links, in source order; a command the table does
        not configure (a record read with another table) links nothing."""
        return [
            (self.links[trace["command"]], need_id)
            for trace in located.record.traces
            if trace["command"] in self.links
            for need_id in trace["ids"]
        ]

    def _membership(self, names: Iterable[str]) -> list[tuple[str, _Draft | str]]:
        """Links to the groups ``names`` (none without ``groups``), but to a group a
        rule skips."""
        groups = self.config.groups
        if groups is None:
            return []
        return [
            (groups.link, self._group_target(name, groups))
            for name in names
            if name not in self.skipped_groups
        ]

    def _member_of(self, block: DoxygenBlock) -> list[str]:
        """The groups a block's entity or file is a member of: its ``ingroup`` names,
        else the group of the region it stands in."""
        if block.ingroup:
            return list(block.ingroup)
        return [block.region_group] if block.region_group is not None else []

    def _group_target(self, name: str, groups: DoxygenGroupsConfig) -> _Draft | str:
        """The group need a membership link names: the universe's need of the group, or,
        for a group no block of the universe names, the ID ``groups.id_template``
        derives from the name."""
        draft = self.groups.get(name)
        if draft is not None:
            return draft
        expanded = _expand(
            groups.id_template,
            {
                "prefix": self.prefixes.get(groups.type, ""),
                "name": sanitise(name) or "group",
            },
        )
        return _cased(expanded, self.config.id_case)

    # --- groups -----------------------------------------------------------------------

    def _plan_groups(self, groups: DoxygenGroupsConfig) -> None:
        """One need per named group a rule does not skip: its site its first block of
        the command ``defgroup``, else its first block; its type and ID template the
        first rule's that names the kind ``group`` and selects the site's file and the
        group (by its name or a group it is nested in), each falling back to ``groups``';
        its title and ``@need_id`` the site block's; its content every block's body; its
        traces every block's; its parents every block's ``ingroup``, else the site
        block's region. A later ``@defgroup`` is a finding."""
        for name, blocks in self.group_blocks.items():
            first = _group_site(blocks)
            rule = self.rules.first(first.path, GROUP_KIND, self._nested_in(name))
            if rule is not None and rule.skip:
                self.skipped_groups.add(name)
        for name, blocks in self.group_blocks.items():
            if name in self.skipped_groups:
                continue
            defining = _defining(blocks)
            first = _group_site(blocks)
            rule = self.rules.first(first.path, GROUP_KIND, self._nested_in(name))
            need_type, template = _type_and_template(
                rule, groups.type, groups.id_template
            )
            fields, tags = _fields_and_tags(
                groups.fields,
                rule,
                (GROUP_KIND,) if self.config.tags else (),
                self.declared_fields,
            )
            for later in defining[1:]:
                self.findings.append(
                    PlanFinding(
                        DUPLICATE_GROUP,
                        later.path,
                        later.site.row,
                        f"group '{name}' is already defined at {first.path}:"
                        f"{first.site.row + 1}; this definition's documentation is "
                        "added to it",
                    )
                )
            record = first.record
            draft = _Draft(
                Origin.GROUP,
                need_type,
                template,
                name,
                GROUP_KIND,
                first.site,
                None,
                internal=False,
                explicit_id=record.need_id,
                title=record.title,
                content="\n\n".join(
                    located.record.body for located in blocks if located.record.body
                ),
                entity=None,
                source_map=record.source_map,
                tags=tags,
                fields=fields,
            )
            for located in blocks:
                draft.links.extend(self._trace_links(located))
            self.groups[name] = draft
            self.drafts.append(draft)
        for name, draft in self.groups.items():
            draft.links.extend(self._membership(self.parents[name]))

    # --- pairing ----------------------------------------------------------------------

    def _pair(self) -> list[_Pair]:
        """The definitions that implement documented declarations, in universe order.

        Definitions of one file with one name and pairing signature (a conditional's
        arms) are one definition, sited at the first. Each documented declaration pairs
        with the definitions :func:`~sphinx_codelinks.analyse.pairing.choose` picks
        among those of its qualified name, an ``internal`` definition only in its own
        file. A definition is documented when an entity block of its file is attached to
        its first node.
        """
        if self.config.implementation is None:
            return []
        grouped: dict[tuple[str, str, str | None], _Located[CodeDefinition]] = {}
        for located in self.definitions:
            record = located.record
            key = (
                located.path,
                record.scope["qualified_name"] or "",
                _pairing_signature(record.signature, record.scope),
            )
            grouped.setdefault(key, located)
        definitions = list(grouped.values())
        by_name: dict[str, list[int]] = {}
        for position, located in enumerate(definitions):
            name = located.record.scope["qualified_name"] or ""
            by_name.setdefault(name, []).append(position)
        implemented: dict[int, list[int]] = {}
        for index, located in enumerate(self.blocks):
            block = located.record
            scope = block.scope
            if (
                block.block != "entity"
                or index in self.skipped
                or block.definition
                or scope is None
                or scope["language"] not in ("c", "cpp")
                or scope["entity_kind"] not in DEFINITION_KINDS
                or scope["qualified_name"] is None
            ):
                continue
            candidates = [
                position
                for position in by_name.get(scope["qualified_name"], ())
                if definitions[position].record.linkage != "internal"
                or definitions[position].path == located.path
            ]
            chosen = choose(
                located.path,
                _pairing_signature(block.signature, scope),
                [
                    (
                        definitions[position].path,
                        _pairing_signature(
                            definitions[position].record.signature,
                            definitions[position].record.scope,
                        ),
                    )
                    for position in candidates
                ],
            )
            for chosen_index in chosen:
                implemented.setdefault(candidates[chosen_index], []).append(index)
        documented = {
            (located.path, *_same_node(located.record.scope)): index
            for index, located in enumerate(self.blocks)
            if located.record.block == "entity"
            and index not in self.skipped
            and located.record.definition
            and located.record.scope is not None
        }
        return [
            _Pair(
                located,
                implemented[position],
                documented.get((located.path, *_same_node(located.record.scope))),
            )
            for position, located in enumerate(definitions)
            if position in implemented
        ]

    # --- entity and file needs --------------------------------------------------------

    def _plan_documented(self, consumed: set[int]) -> dict[int, _Draft]:
        """One need per entity and file block no implementation need takes over and no
        rule skips.

        :return: Each drafted need by its block's index into :attr:`blocks`.
        """
        drafted: dict[int, _Draft] = {}
        for index, located in enumerate(self.blocks):
            block = located.record
            if block.block == "group" or index in consumed or index in self.skipped:
                continue
            scope = block.scope
            kind, name, language = _kind_and_name(located)
            rule = self._rule_of(located)
            need_type, template = _type_and_template(
                rule, self.config.type or "", self.config.id_template
            )
            fields, tags = _fields_and_tags(
                self.config.fields,
                rule,
                _entity_tags(kind, block) if self.config.tags else (),
                self.declared_fields,
            )
            draft = _Draft(
                Origin.DOXYGEN,
                need_type,
                template,
                name,
                kind,
                located.site,
                block.signature,
                internal=block.linkage == "internal",
                explicit_id=block.need_id,
                title=block.title,
                content=_content(
                    block.declaration,
                    language,
                    block.body,
                    with_declaration=self.config.declaration,
                ),
                entity=scope,
                source_map=block.source_map,
                tags=tags,
                fields=fields,
                content_row=_content_row(
                    located.site.row,
                    block.declaration,
                    block.body,
                    with_declaration=self.config.declaration,
                ),
            )
            draft.links.extend(self._trace_links(located))
            draft.links.extend(self._membership(self._member_of(block)))
            drafted[index] = draft
            self.drafts.append(draft)
        return drafted

    # @A member need links to its class need, IMPL_DOXYGEN_SCOPE_LINK_1, impl, [FE_DOXYGEN_NEEDS]
    def _scope_links(self, drafted: Mapping[int, _Draft], link: str) -> None:
        """With ``scope_link``, the link from each entity need to the need of the
        nearest documented class, struct, union or interface around its entity: of the
        names of its entity's ``semantic`` path, the longest proper prefix that is, in
        the same language, the path of exactly one entity need of one of
        :data:`SCOPE_KINDS` (by names alone: a qualifier written in a definition,
        ``ns::A::f``, has no kind of its own). A path two such needs share (a collision)
        links neither, and the search goes on outward."""
        by_path: dict[tuple[str | None, tuple[str, ...]], list[_Draft]] = {}
        for draft in drafted.values():
            path = _semantic_names(draft.entity)
            if path is not None and draft.kind in SCOPE_KINDS:
                by_path.setdefault(path, []).append(draft)
        for draft in drafted.values():
            path = _semantic_names(draft.entity)
            if path is None:
                continue
            language, names = path
            for depth in range(len(names) - 1, 0, -1):
                found = by_path.get((language, names[:depth]))
                if found is not None and len(found) == 1:
                    draft.links.append((link, found[0]))
                    break

    # --- implementation needs ---------------------------------------------------------

    def _implementation_rule(self, pair: _Pair) -> DoxygenRule | None:
        """The first rule that selects the implementation need of ``pair``: by the kind
        ``implementation``, the definition's file, and the groups of the declarations
        it implements (each one's, nested groups included)."""
        groups = frozenset().union(
            *(self._groups_of(self.blocks[index].record) for index in pair.declarations)
        )
        return self.rules.first(pair.definition.path, IMPLEMENTATION_KIND, groups)

    def _plan_implementations(
        self,
        pairs: list[tuple[_Pair, DoxygenRule | None]],
        drafted: dict[int, _Draft],
    ) -> None:
        """One need per definition that implements documented declarations and no rule
        skips (``pairs``, each with the first rule that selects it), taking over the
        definition's own block when it has one: its type and ID template the rule's,
        each falling back to ``implementation``'s, its fields ``implementation``'s with
        the rule's over them."""
        implementation = self.config.implementation
        if implementation is None:
            return
        for pair, rule in pairs:
            located = pair.definition
            definition = located.record
            name = definition.scope["qualified_name"] or ""
            own = self.blocks[pair.own] if pair.own is not None else None
            block = own.record if own is not None else None
            if block is not None and block.title_from != "name":
                title = block.title
            else:
                title = _expand(
                    implementation.title,
                    {
                        "name": name,
                        "file": _stem(located.path),
                        "title": self.blocks[pair.declarations[0]].record.title,
                    },
                )
            need_type, template = _type_and_template(
                rule, implementation.type, implementation.id_template
            )
            fields, tags = _fields_and_tags(
                implementation.fields,
                rule,
                (
                    definition.scope["entity_kind"] or "",
                    DEFINITION_TAG,
                    IMPLEMENTATION_TAG,
                )
                if self.config.tags
                else (),
                self.declared_fields,
            )
            draft = _Draft(
                Origin.IMPLEMENTATION,
                need_type,
                template,
                name,
                definition.scope["entity_kind"] or "implementation",
                located.site,
                definition.signature,
                internal=definition.linkage == "internal",
                explicit_id=block.need_id if block is not None else None,
                title=title,
                content=_content(
                    definition.declaration,
                    definition.scope["language"],
                    block.body if block is not None else "",
                    with_declaration=self.config.declaration,
                ),
                entity=block.scope if block is not None else definition.scope,
                source_map=definition.source_map,
                tags=tags,
                fields=fields,
                content_row=located.site.row
                if own is None or block is None
                else _content_row(
                    own.site.row,
                    definition.declaration,
                    block.body,
                    with_declaration=self.config.declaration,
                ),
            )
            draft.links.extend(
                (implementation.link, drafted[index]) for index in pair.declarations
            )
            if own is not None:
                draft.links.extend(self._trace_links(own))
                draft.links.extend(self._membership(self._member_of(own.record)))
            self.drafts.append(draft)

    # --- IDs --------------------------------------------------------------------------

    def _candidate(self, draft: _Draft) -> str:
        """A need's ID before the ladder: its template expanded (``{name}`` with each
        destructor's ``~`` spelled, :func:`spell_destructor`) and cased, and for a name
        unique within its file only, ``__`` and its file."""
        id_case = self.config.id_case
        path = draft.site.path
        file = sanitise(_stem(path))
        expanded = _expand(
            draft.template,
            {
                "prefix": self.prefixes.get(draft.type, ""),
                "name": sanitise(spell_destructor(draft.name)) or draft.kind,
                "file": file,
                "path": sanitise(path),
            },
        )
        candidate = _cased(expanded, id_case)
        if draft.internal and file:
            candidate += f"__{_cased(file, id_case)}"
        return candidate

    def _assign_ids(self) -> set[_Draft]:
        """Every need's ID: an explicit one as written, a derived one through the
        ladder (:func:`_separate`). The derived needs whose ID another need holds too are
        not created, each with a finding.

        :return: The needs not created.
        """
        derived = []
        for draft in self.drafts:
            if draft.explicit_id is not None:
                draft.id = draft.explicit_id
            else:
                draft.id = self._candidate(draft)
                derived.append(draft)
        _separate(derived, self.config.id_case)
        holders: dict[str, list[_Draft]] = defaultdict(list)
        for draft in self.drafts:
            holders[draft.id].append(draft)
        suppressed = set()
        listed: dict[str, str] = {}
        for draft in derived:
            holding = holders[draft.id]
            if len(holding) < 2:
                continue
            suppressed.add(draft)
            sites = listed.get(draft.id)
            if sites is None:
                sites = listed[draft.id] = _sites(holding)
            self.findings.append(
                PlanFinding(
                    DUPLICATE_ID,
                    draft.site.path,
                    draft.site.row,
                    _duplicate_message(draft.id, holding, sites),
                )
            )
        return suppressed

    def _planned(self, draft: _Draft, suppressed: set[_Draft]) -> PlannedNeed:
        """The need of a draft whose ID is final: its links resolved to IDs, each once
        per link type. A link to a planned need that is not created is left out: one
        ``suppressed`` (the ladder's residual collision), or one whose type is not
        declared (not a key of the prefixes), which the creation refuses."""
        links: dict[str, list[str]] = {}
        for link, target in draft.links:
            if isinstance(target, _Draft):
                if target in suppressed or target.type not in self.prefixes:
                    continue
                target_id = target.id
            else:
                target_id = target
            ids = links.setdefault(link, [])
            if target_id not in ids:
                ids.append(target_id)
        return PlannedNeed(
            id=draft.id,
            type=draft.type,
            title=draft.title,
            content=draft.content,
            links={link: tuple(links[link]) for link in sorted(links)},
            origin=draft.origin,
            site=draft.site,
            entity=draft.entity,
            source_map=draft.source_map,
            tags=draft.tags,
            content_row=draft.content_row,
            fields=draft.fields,
        )


def _nearest(name: str, known: Collection[str], distance: int) -> str | None:
    """The name of ``known`` the fewest edits from ``name`` (:func:`~sphinx_codelinks.
    config.edit_distance`), at most ``distance``, the first in code-point order of
    several; ``None`` when none is that close."""
    best: tuple[int, str] | None = None
    for candidate in sorted(known):
        apart = edit_distance(name, candidate)
        if apart <= distance and (best is None or apart < best[0]):
            best = (apart, candidate)
    return best[1] if best is not None else None


def _sites(holding: Sequence[_Draft]) -> str:
    """The sites of the needs holding one ID, in plan order, as ``{path}:{line}`` joined
    by ``, ``: the first :data:`DUPLICATE_SITES_SHOWN`, then ``and {k} more`` for the
    rest, so that ``N`` needs of one ID make ``N`` messages of bounded length."""
    ordered = sorted(holding, key=_Draft.order)
    shown = [
        f"{holder.site.path}:{holder.site.row + 1}"
        for holder in ordered[:DUPLICATE_SITES_SHOWN]
    ]
    if len(ordered) > DUPLICATE_SITES_SHOWN:
        shown.append(f"and {len(ordered) - DUPLICATE_SITES_SHOWN} more")
    return ", ".join(shown)


def _group_blocks(
    blocks: Sequence[_Located[DoxygenBlock]],
) -> dict[str, list[_Located[DoxygenBlock]]]:
    """Each named group's blocks, in universe order, the groups in the order their
    first block comes (a group command that names none makes no group)."""
    by_name: dict[str, list[_Located[DoxygenBlock]]] = {}
    for located in blocks:
        group = located.record.group
        if located.record.block == "group" and group is not None and group["name"]:
            by_name.setdefault(group["name"], []).append(located)
    return by_name


def _defining(blocks: Sequence[_Located[DoxygenBlock]]) -> list[_Located[DoxygenBlock]]:
    """A group's ``@defgroup`` blocks."""
    return [
        located
        for located in blocks
        if located.record.group is not None
        and located.record.group["command"] == "defgroup"
    ]


def _group_site(blocks: Sequence[_Located[DoxygenBlock]]) -> _Located[DoxygenBlock]:
    """The block a group's need is made from: its first ``@defgroup`` block, else its
    first block."""
    defining = _defining(blocks)
    return defining[0] if defining else blocks[0]


def _group_parents(name: str, blocks: Sequence[_Located[DoxygenBlock]]) -> list[str]:
    """The groups the group ``name`` is a member of: every block's ``ingroup`` names, the
    blocks in universe order, else the region group of the block its need is made from;
    never the group itself."""
    parents = [parent for located in blocks for parent in located.record.ingroup]
    if not parents:
        region_group = _group_site(blocks).record.region_group
        parents = [region_group] if region_group is not None else []
    return [parent for parent in parents if parent != name]


# The ladder's steps, in order: each gives a need's value, which ``__`` and the value
# append to its ID when the step tells two needs of one ID apart. The spelled signature
# comes after the plain one, so an ID the plain one already gives (``__CONST_T`` for
# ``f(const T&)`` beside ``f(int)``) stays.
_LADDER = (
    lambda draft: sanitise(_stem(draft.site.path)),
    lambda draft: sanitise(draft.signature or ""),
    lambda draft: sanitise(spell_pointers(draft.signature or "")),
    lambda draft: draft.kind,
    lambda draft: sanitise(_extension(draft.site.path)),
    lambda draft: sanitise(_directory(draft.site.path)),
)

MAX_PASSES = 6
"""The most passes over the ladder's steps: a pass after the first only climbs with
needs whose suffixed ID met another need's, so an adversarial input cannot loop."""


def _separate(drafts: list[_Draft], id_case: DoxygenIdCase) -> None:
    """Tell apart the derived needs that share an ID, by the ladder's steps in order:
    the file, the signature, the spelled signature, the kind, the extension and the
    directory.

    Before each step every derived need is grouped by its current ID. A step applies to
    a group of two or more only when it gives at least two of them different values; it
    then appends ``__`` and its value (cased; nothing for an empty value) to each of
    them. So a group splits by the new IDs, and a member whose new ID meets another
    need's ID (the ladder's ``__X`` against a static function's ``__X``) forms a group
    with it, which the next steps try to separate. In such a group a need whose ID
    carries its internal-linkage file suffix and no ladder suffix yet is settled: when
    it is the group's only such need, the step appends to the other members alone (it
    still applies when it gives any two members, the settled one included, different
    values), so a static function keeps its ID whatever ladder-made ID meets it; two
    such needs in one group climb with the rest, as any members do. The passes over the
    steps repeat while one applies a step, at most :data:`MAX_PASSES` times, so a group
    formed at the last step climbs again from the first; what no step separates is left
    to the collision check. Within a step every group is read before any ID changes,
    and each step reads only a need's own file, signature and kind, so the outcome does
    not depend on the order of the needs.
    """
    laddered: set[int] = set()
    for _ in range(MAX_PASSES):
        applied = False
        for step in _LADDER:
            by_id: dict[str, list[_Draft]] = defaultdict(list)
            for draft in drafts:
                by_id[draft.id].append(draft)
            appended: list[tuple[_Draft, str]] = []
            for group in by_id.values():
                if len(group) < 2:
                    continue
                values = [step(draft) for draft in group]
                if len(set(values)) < 2:
                    continue
                settled = [
                    draft
                    for draft in group
                    if draft.internal and id(draft) not in laddered
                ]
                appended.extend(
                    (draft, value)
                    for draft, value in zip(group, values, strict=True)
                    if value and (len(settled) != 1 or draft is not settled[0])
                )
                applied = True
            for draft, value in appended:
                draft.id += f"__{_cased(value, id_case)}"
                laddered.add(id(draft))
        if not applied:
            break
