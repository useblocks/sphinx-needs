"""Module to control access to sphinx-needs data,
which is stored in the Sphinx environment.
"""

from __future__ import annotations

import weakref
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import (
    TYPE_CHECKING,
    Any,
    Final,
    Literal,
    NewType,
    TypedDict,
)

from sphinx.util.logging import getLogger

from sphinx_needs.logging import log_warning
from sphinx_needs.views import NeedsView

if TYPE_CHECKING:
    from typing import NotRequired

    from docutils.statemachine import StringList
    from sphinx.application import Sphinx
    from sphinx.environment import BuildEnvironment

    from sphinx_needs.need_item import NeedItem
    from sphinx_needs.needs_schema import (
        FieldFunctionArray,
        FieldLiteralValue,
        FieldsSchema,
        LinksFunctionArray,
        LinksLiteralValue,
    )
    from sphinx_needs.nodes import Need
    from sphinx_needs.schema.config import SchemasRootType
    from sphinx_needs.services.manager import ServiceManager


LOGGER = getLogger(__name__)

ENV_DATA_VERSION: Final = 49
"""Version of the data stored in the environment.

Bumped whenever the shape of that data changes, so that Sphinx re-reads instead of
handing a pickled doctree to code that no longer understands it.
``tests/test_env_data_fingerprint.py`` fails when the shape changes without a bump. A
change of what the stored values mean, or of what is rendered from them (versions 8, 10
to 12, 15, 17, 19 to 25, 27, 29, 30, 32, 35, 38, 40, 41, 45, 46 and 47), leaves the
shape as it was, so that test cannot see it, and the bump is needed all the same.

Version 7 adds the resolved needflow presentation options to :class:`NeedsFlowType`.
They are read while the diagram is rendered, i.e. from the doctree, so an unbumped
rebuild over an existing ``_build`` keeps the old doctrees and ends with a ``KeyError``
rather than re-reading the document.

Version 8 changes the HTML a needtable renders to (the markup contract in
``design/needstable-contract.md``). The table is built at ``doctree-resolved``, so an
unbumped rebuild over an existing ``_build`` writes no page whose source did not change
and leaves DataTables-era markup on disk for the new client-side script to meet.

Version 9 adds ``extend_priority`` to :class:`NeedsExtendType`. The extends are sorted
by it when the needs are post-processed, from the pickled environment, so an unbumped
rebuild over an existing ``_build`` meets extends recorded without the key and ends
with a ``KeyError`` rather than re-reading the documents that hold them.

Version 10 changes no stored shape: it changes what the stored values mean. The dynamic
functions and variants are computed in dependency order, so the same sources give other
values (a chain's value, an empty cycle), and an unbumped rebuild over an existing
``_build`` writes them to ``needs.json`` but re-writes only the pages whose sources
changed, leaving the old values on every other page. The bump makes an upgraded build
re-read and re-write every page.

Version 11 changes what the stored values mean again: a field with a ``derive`` rule is
computed by it, and the inline calls read the needs differently (a link to no need is
skipped by ``check_linked_values`` and a ``links_only`` ``calc_sum``, ``copy`` with
``upper`` or ``lower`` cases each item of a list, ``calc_sum``'s filter may name
``needs``), so the same sources give other values. As for version 10, an unbumped
rebuild over an existing ``_build`` would leave the old values on the pages whose
sources did not change.

Version 12 changes what the stored values mean again: a rule with the ``join`` role,
which 9.0.0 refused as reserved and left empty, now computes, and ``links_from_match``,
an unknown function in 9.0.0, now links; the configuration does not change, so without
the bump an upgraded build would keep the empty values on the pages whose sources did
not change.

Version 13 adds the names of the derived fields to every stored need (a slot of
:class:`~sphinx_needs.need_item.NeedItem`, which ``need[name] = value`` reads to refuse
one). An unbumped rebuild over an existing ``_build`` unpickles needs without it, and
the first write into one ends with an ``AttributeError`` rather than re-reading the
documents.

Version 14 adds the hops to every ``NeedItemSource*`` class (where a need's text came
from, :mod:`sphinx_needs._need_source`) and changes the fields those slotted dataclasses
store. They pickle their fields by position, so an unbumped rebuild over an existing
``_build`` unpickles every source of an unchanged document with its values in the wrong
fields: a directive's old ``docname`` is read as its hops, and an API need's
``dict_repr`` as its hops, leaving the need without its location keys, so the first
``need["docname"]`` of it ends with an ``AttributeError`` rather than re-reading the
documents.

Version 15 changes what the stored values mean again: ``c.is_a('req')``, which 9.1.0
did not know (an invalid filter, and a ``where`` refused as ``needs.derive_invalid``),
now selects the needs of a type and of the types inheriting from it, and a derived
field reading it computes. The configuration does not change, so without the bump an
upgraded build would keep the empty selections and values on the pages whose sources
did not change.

Version 16 records, at read time, what an incremental build needs to re-write the pages
that show a need which changed: the category of every view (``needtable``,
``needflow``, ...) in the documents' categories, and the needs each document's need
roles reference (``_needs_role_refs``). An environment pickled before it has neither,
so its incremental builds would find no page to re-write; the bump re-reads every
document once instead.

Version 17 changes what the stored values mean again: a hidden need is located as a
visible need in the same place is. As the first child of its container (an ``only``, a
``note``, a parent need's content, a function's body) its ``sections``, ``signature``
and ``parent_needs``, empty in 9.1.0, are now its place's, and after another need its
``parent_needs`` names the need enclosing it, if any, and no longer the need before it.
The sources do not change, so without the bump an upgraded build would keep the old
values, and the back links built from them, on the pages whose sources did not change.

Version 18 stores every need's source as one class,
:class:`~sphinx_needs.need_item.NeedItemSource` (its hops, the given ``lineno``,
``lineno_content``, ``parser_lineno`` and ``is_import``), where versions 14 to 17
stored one of five ``NeedItemSource*`` classes, each with its own fields. The five names
now resolve to factory functions, so an old environment happens to fail to unpickle
(``NEWOBJ class argument must be a type``) and is read again; the bump makes that the
rule rather than an accident of how the names are kept, since a slotted dataclass
pickles its fields by position and any class found under an old name would take the
old fields into the wrong slots.

Version 19 changes what the stored values mean again: a ``copy`` or ``collect``
declared on a link type, which 9.1.0 refused (``needs.derive_invalid``, the link type
empty), now computes a chain's far ends as links, with back links, and ``summary`` on
a link type's entry, a key 9.1.0 did not read, now leaves the link type out of a
needflow without ``:link_types:``. The configuration does not change, so without the
bump an upgraded build would keep the empty link lists and the old diagrams on the
pages whose sources did not change.

Version 20 is the same case for a link type need types alone declare: ``summary`` on a
need type's entry of it, which version 19 ignored (a ``needs.config`` finding), now
makes it a summary, left out of a needflow without ``:link_types:``. The configuration
does not change, so without the bump an upgraded build would keep the old diagrams on
the pages whose sources did not change.

Version 21 changes what the stored values mean again: a need written in an include's
slice (``:start-line:``, ``:start-after:``) records the line it is written on in its
file as its ``lineno``, and its file hop that line where the file holds its text there,
where version 20 stored the line in the slice and, mostly, no hop line (#2428). The
sources do not change, so without the bump an upgraded build would keep the slice's
lines on the pages whose sources did not change.

Version 22 is the same case for a need in a docstring autodoc reads: its ``code`` hop
records the language ``python`` and the in-file qualified name in sphinx-codelinks'
Python kinds (``class Shape > method area``), and the file of the definition whose
docstring holds the need, where version 21 stored the suffix ``.py``, one ``py:docstring`` entry
with the dotted name, and, for a member inherited from another module, the documenting
module's file. The sources do not change, so without the bump an upgraded build would
keep the old hops on the pages whose sources did not change.

Version 23 is the same case for four more facts on the hops: a need in a nested
reStructuredText include records a ``file`` hop for each file it was included through,
a need created on its page (``NeedItemSource.on_page``, ``add_need``) its page's file,
an external need its sections on the other site on its ``external`` hop, and the entity
of a docstring's ``code`` hop its qualified name (``qualified_name``), none of which
version 22 stored. The sources do not change, so without the bump an upgraded build
would keep the old hops on the pages whose sources did not change.

Version 24 changes what stored values mean in doctrees an extension builds by hand: the
legacy ``sections``, ``signature`` and ``parent_needs`` are written from the one walk
that finds the placement hop's semantic location, which reads the need's real place. A
``desc_signature`` outside any ``desc``, or one the need is placed in, gives no
``signature``, nor does a ``desc_name`` holding an empty text node, and a need whose
target an extension dropped keeps its ``sections`` and its nearest enclosing need as
parent, where version 23 stored what the older walk read there. A doctree of Sphinx's or
docutils' own gives the same values. The sources do not change, so without the bump an
upgraded build would keep the old values on the pages whose sources did not change.

Version 25 changes what the stored values mean again: a need a ``needimport`` or a
``needservice`` creates records the line its directive is written on in its file as its
``lineno``, and the parser's line as ``parser_lineno``, where version 24 stored the
parser's line as its ``lineno``, shifted by ``rst_prolog`` and by every line an include
above the directive, or the include it is written in, inserts (#1349). The sources do
not change, so without the bump an upgraded build would keep the parser's lines on the
pages whose sources did not change.

Version 26 adds a field to every stored need source: ``NeedItemSource.upstream``, the hops
a need read from a ``needs.json`` of the experimental format 2a1 was recorded with in the
project that wrote it (empty for every other need). A source pickled by version 25 has no
such field.

Version 27 changes what the stored values mean, and what is rendered from them, in four
ways: a needsequence names its participants as needflow's PlantUML engine names a need
(an id holding ``::`` or ``-`` no longer makes the diagram a syntax error, and a
receiver that sends no message is shown by its id); a variant's default item may hold
``::``; an ``id_prefix`` no longer rewrites an id of the file that is one end of a
longer ``::``-joined id in a need's content; and a one-word ``needextend`` argument
holding ``(``, ``=``, ``'`` or ``"`` is stored as a filter. Each is decided when a
document is read or its diagrams are resolved, so without the bump an upgraded build
would keep the old values and diagrams on the pages whose sources did not change.

Version 28 adds two slots to every stored need (:class:`~sphinx_needs.need_item.NeedItem`):
its namespace, a tuple of segments, and its local id, read from its id where it is created
(``needs_namespaced_ids``, ``design/namespaced-ids.md``). A need pickled by version 27 or
before has neither, so its first ``need.id_local`` would end with an ``AttributeError``
rather than re-reading the documents; every project re-reads its sources once after
upgrading.

Version 29 changes what a stored value means: a link to the empty part of a need,
``ID.`` (a dead link, as no need has that part), keeps its ``.`` in the filter string
each stored :class:`~sphinx_needs.need_item.NeedLink` caches (and the stored order of a
link list, which sorts by that string, moves with it), and in what is written to
``needs.json``. Version 28 cached ``ID``, so the link was reported and filtered as one to
the need. The shape is unchanged, so without the bump an upgraded build would report and
filter ``ID`` from the links it unpickles for the documents whose sources did not change,
while ``needs.json`` says ``ID.``.

Version 30 changes what a stored value means: the text of a need part written
``(id) text`` (:class:`~sphinx_needs.need_item.NeedPartData` ``content``) no longer keeps
the white space at its ends, so ``(p1) first`` stores ``first`` where version 29 stored
``" first"``. It is decided when a document is read, and the shape is unchanged, so
without the bump an upgraded build would keep the spaced texts of the documents whose
sources did not change, in filters, labels and ``needs.json``, beside the stripped texts
of those it re-reads.

Version 31 adds an attribute to the environment, ``_needs_external_needs_loaded``: the ids
of the needs ``needs_external_needs`` loaded, which the next build removes before it
loads its sources again (:attr:`SphinxNeedsData.external_needs_loaded`). An environment
pickled by version 30 has none, so the external needs it holds would stay beside those
the next build loads, under an id its sources no longer give.

Version 32 changes what the stored values mean again: a derived field's ``from``
(``copy`` and ``content_links``) and the ``need_id`` of ``links_from_content`` given a need
part's address ``ID.part`` read the part's need, where version 31 failed the read and left
the field empty; and ``include_parts`` beside a derived ``links`` rule's ``join``, refused
(``needs.derive_invalid``) and so empty, now links the needs and parts that match. The
configuration does not change, so without the bump an upgraded build would keep the empty
values on the pages whose sources did not change.

Version 33 adds a field to every stored need part,
:class:`~sphinx_needs.need_item.NeedPartData` ``origin`` (``"content"`` or ``"stated"``),
and changes what the stored parts mean: an imported need, and one created with ``parts``
on a page, keeps the parts it is given that its content does not mark (each whose id is
one word), after its content's, where version 32 kept its content's alone, each text on
one line (each run of white space holding a line break, LF, VT, FF, CR, NEL, LS or PS,
one space), and shows them in a block after its content. A part pickled by version 32
has no ``origin``, and the documents whose sources did not change would keep their needs
without the parts their records state.

Version 34 adds ``show_parts`` to :class:`NeedsFlowType`, the attributes of every needflow
node stored in a doctree. A needflow is drawn from the doctree when its page is written,
so an unbumped rebuild over an existing ``_build`` would hand the drawing a node pickled
without the key, and end with a ``KeyError`` rather than re-reading the document.

Version 35 changes what the needs a ``needimport`` stores mean: the directive reads the
draft ``needs.json`` format ``"2a2"`` and refuses a ``"2a1"`` file, where version 34 read
``"2a1"`` and refused ``"2a2"``, and a draft's link to the empty part (``{"id": "B",
"part": ""}``) is the dead link ``B.``, where version 34 read it as a live link to ``B``.
A needimport's file is read when its page is, and the shape is unchanged, so without the
bump an upgraded build would keep, on the pages whose sources and files did not change,
the needs of a ``"2a1"`` file it no longer reads, no need of a ``"2a2"`` file, and the
live link.

Version 36 appends ``line`` and ``arrow`` to
:class:`~sphinx_needs.needs_schema.LinkDisplayConfig`, the display of every link type the
schema stores, and changes what its ``color`` means: a needflow draws it, and the built-in
link types ``links`` and ``parent_needs`` no longer hold ``#000000`` and ``#333333``. A
slotted dataclass pickles its fields by position, so a display pickled by version 35 would
be loaded into the new shape without the two fields, and the fingerprint fence requires the
bump; the first build re-reads every document either way, the merged ``needs_links``
having changed.

Version 37 adds a field to every stored link type
(:class:`~sphinx_needs.needs_schema.LinkSchema`): ``points_to``, where the linked need
stands, as the link type's entry gives it (``"upstream"`` unless given), and, on a need
type's declaration of a link type, as the type's entry or an ancestor's gives it. A
schema pickled by version 36 has no such field.

Version 38 changes what the stored values mean again: a ``needextend``'s ``:+style:``
joins the need's ``style`` and each appended text with ``", "``, over the parts that are
not empty, a computed part by the text it resolves to (blanks alone being empty), where
version 37 joined them with a blank (``red`` and ``green_bar`` gave ``red green_bar``,
one token that names no class) and kept the blank of an empty append. The sources do
not change, so without the bump an upgraded build would keep the old classes, on the
cards and in the diagrams, on the pages whose sources did not change.

Version 39 adds the typed counts of the need types to the stored schema
(:class:`~sphinx_needs.needs_schema.FieldsSchema`): a slot ``_typed_counts``, each need
type's :class:`~sphinx_needs.needs_schema.TypedCountSchema` by its direction, link type and
need type, the ``from`` of a ``back_links`` entry and the ``to`` of a ``links`` entry. A
schema pickled by version 38 has no such slot. Nothing a need stores changes.

Version 40 changes what the needs a ``needimport`` stores mean (#1320): no need directive,
nor any other generative directive, written in an imported need's content is run, whatever
``needs_import_restrict_content`` says, so a need written inside another is made once,
from its own record, where version 39 made it again from its parent's text and refused the
record as a duplicate (or, the record sorting first, refused the text); and an imported
need keeps the ``parent_needs`` its record names when the same ``needimport`` creates that
parent, where version 39 replaced it by the need the directive stands in, or none. A
needimport's file is read when its page is, and the shape is unchanged (the kept parent
is a node attribute, read when the document is), so without the bump an upgraded build
would keep, on the pages whose sources and files did not change, the children made from
their parents' text and the parents their records name dropped.

Version 41 changes what the stored values mean again: a ``needextend``'s options are
applied in the order they are written (#2641), where version 40 applied them last written
first, so two or three of ``:x:``, ``:+x:`` and ``:-x:`` on one field gave the value of the
reverse spelling (``:+tags: z`` then ``:-tags:`` kept ``z``). Each needextend's
``modifications`` and ``list_modifications`` are stored in the order they are applied in,
which is now the order written; the shape is unchanged, so without the bump an upgraded
build would keep, on the pages whose sources did not change, the values of the old order.
The first build after upgrading reads every document again.

Version 42 changes both the shape and what the stored values mean: a need has at most one
parent (#2661). :class:`~sphinx_needs.need_item.NeedItem` gains a slot ``_nested_in``, the
need it is written in, which ``analyse_need_locations`` sets and a ``needextend`` reads to
keep that parent; a need pickled by version 41 has no such slot. A ``:parent_needs:``
written on a need directive is kept, where version 41 dropped it, and a need given more
than one parent keeps the first, so without the bump an upgraded build would keep, on the
pages whose sources did not change, the dropped parents and the second ones.
The first build after upgrading reads every document again.

Version 43 changes both the shape and what the stored values mean: the stored needs are
the needs as read, always. Each build post-processes a working copy of them, so nothing
a ``needextend``, a dynamic function, a back link or a ``needs-before-*`` callback writes
is stored, and the lock (``_needs_is_post_processed``), the view (``_needs_view``) and
the ``needs_warnings`` mark (``_needs_warnings_executed``) are no longer kept on the
environment (:class:`_NeedsBuildState`). A version 42 environment pickled by the second
build of one application holds the needs of the documents that build did not read as the
first build post-processed them: loaded as needs as read, they would be post-processed
once more until each document is read again.

Version 44 changes the shape: :class:`~sphinx_needs.need_item.NeedItemSource` gains a
field ``upstream_origins``, after ``upstream``, aligned with it: per upstream hop, the
entry of the file's origins table the hop holds (the unreleased draft ``"2a3"``), or
``None``. A slotted dataclass pickles its fields by position, so an unbumped rebuild over
an existing ``_build`` would unpickle EVERY ``NeedItemSource``, imported or not, with the
old ``dict_repr`` in the new slot and ``dict_repr`` itself unset, and reading
``dict_repr`` would raise: every build over an old environment would fail. The first
build after upgrading reads every document again.

Version 45 changes what the stored values mean: a ``needextend`` counts as a modification
of a need, in its ``is_modified`` and ``modifications``, only when it applied at least one
option to it (#2123), where version 44 counted every extend that matched the need. The
counts are computed when the needs are post-processed and the shape is unchanged, so
without the bump an upgraded build would keep, on the pages whose sources did not change,
the old counts (a ``need_count``, a needtable column, a filter, the ``debug`` layout),
while ``needs.json`` gave the new ones. The first build after upgrading reads every
document again.

Version 46 changes what stored values mean: the ``Need`` node of a need written in an
included file, stored in the environment for ``needextract`` and in its page's doctree,
names that file as its source (absolute), where version 45 named the including page
with the included file's line (#2122); so does the node of a need in any other text
docutils attributes to a source of its own, such as a docstring autodoc reads, named as
Sphinx names its own warnings there. The sources do not change, so without the bump
an upgraded build would keep the old location, and the warnings located at the node, on
the pages it does not read again.

Version 47 changes what the stored values mean again: a value that opens a dynamic
function, a variant or a variant data reference (``[[``, ``<<``, ``<{``) and does not close
it is kept as the text written (#2120), where version 46 applied the text after the opener
as if it were closed (``[[copy("id")`` stored the call, ``a << b`` a variant). The shape is
unchanged, so without the bump an upgraded build would keep, on the pages whose sources did
not change, the calls and variants it stored for such values. The first build after
upgrading reads every document again.

Version 48 changes both the shape and what the stored values mean. It records the
need-template inputs the documents were read with
(``_needs_template_inputs_read_with``: the template folder and the comparable render
context), a change of which re-reads the templated documents, and the templates a
``needimport`` looked for and did not find (``_needs_template_probes``), which re-read
its document once they exist. A need whose template cannot be rendered is stored (it was
not), an undefined name and an unresolved field in a template are reported when the
document is read, an imported record's ``template`` and ``jinja_content`` are not
applied, and a need inside ``{eval-rst}`` on a MyST page is stored with the doctype
``.rst``. Every such need is created when its document is read, so without the bump an
upgraded build would keep the old needs of the documents that did not change. The first
build after upgrading reads every document again.

Version 49 changes the shape: :class:`~sphinx_needs.need_item.NeedItemSource` gains a
field ``upstream_content_rendered``, after ``upstream_origins``: whether the record a need was read
from, in a file of the draft ``"2a2"``, says that its content was made by rendering. A
slotted dataclass pickles its fields by position, so an unbumped rebuild over an existing
``_build`` would unpickle every ``NeedItemSource`` with the old ``dict_repr`` in the new slot
and ``dict_repr`` itself unset, as for version 44, and the needs imported by the pages it
does not read again would not hold what their records say. The first build after upgrading
reads every document again.
"""


class NeedsPartType(TypedDict, total=False):
    """Data for a single need part."""

    id: str
    """ID of the part"""
    content: str
    """Content of the part."""

    # note back links for each type are also set dynamically in post_process_needs_data
    # (-> build_backlinks, between the two strata of resolve_functions)


class CoreFieldParameters(TypedDict):
    """Parameters for core fields."""

    description: str
    """Description of the field."""
    schema: dict[str, Any]
    """JSON schema for the field."""
    add_to_field_schema: NotRequired[bool]
    """Whether to add the field to the field schema (False if not present)."""
    allow_default: NotRequired[bool]
    """Whether the field allows custom default values to be set (False if not present).
    """
    allow_extend: NotRequired[bool]
    """Whether field can be modified by needextend (False if not present)."""
    allow_df: NotRequired[bool]
    """Whether dynamic functions are allowed for this field (False if not present)."""
    allow_variants: NotRequired[bool]
    """Whether variant options are allowed for this field (False if not present)."""
    deprecate_df: NotRequired[bool]
    """Whether dynamic functions are deprecated for this field (False if not present)."""
    show_in_layout: NotRequired[bool]
    """Whether to show the field in the rendered layout of the need by default (False if not present)."""
    exclude_external: NotRequired[bool]
    """Whether field should be excluded when loading external needs (False if not present)."""
    exclude_import: NotRequired[bool]
    """Whether field should be excluded when importing needs (False if not present)."""
    exclude_json: NotRequired[bool]
    """Whether field should be part of the default exclusions from the JSON representation (False if not present)."""


NeedsCoreFields: Final[Mapping[str, CoreFieldParameters]] = {
    "id": {"description": "ID of the data.", "schema": {"type": "string"}},
    "docname": {
        "description": "Name of the document where the need is defined (None if external).",
        "schema": {"type": ["string", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
    "lineno": {
        "description": "Line number where the need is defined (None if external).",
        "schema": {"type": ["integer", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
    "lineno_content": {
        "description": "Line number on which the need content starts (None if external).",
        "schema": {"type": ["integer", "null"], "default": None},
        "exclude_json": True,
        "exclude_external": True,
        "exclude_import": True,
    },
    "title": {
        "description": "Title of the need.",
        "schema": {"type": "string"},
        "add_to_field_schema": True,
        "allow_df": True,
        "allow_variants": True,
    },
    "status": {
        "description": "Status of the need.",
        "schema": {"type": ["string", "null"], "default": None},
        "add_to_field_schema": True,
        "show_in_layout": True,
        "allow_default": True,
        "allow_df": True,
        "allow_variants": True,
        "allow_extend": True,
    },
    "tags": {
        "description": "List of tags.",
        "schema": {"type": "array", "items": {"type": "string"}, "default": []},
        "add_to_field_schema": True,
        "show_in_layout": True,
        "allow_default": True,
        "allow_df": True,
        "allow_variants": True,
        "allow_extend": True,
    },
    "collapse": {
        "description": "Hide the meta-data information of the need.",
        "schema": {"type": "boolean", "default": False},
        "add_to_field_schema": True,
        "allow_df": True,
        "allow_variants": True,
        "allow_default": True,
        "exclude_json": True,
        "exclude_external": True,
        "allow_extend": True,
    },
    "hide": {
        "description": "If true, the need is not rendered.",
        "schema": {"type": "boolean", "default": False},
        "add_to_field_schema": True,
        "allow_df": True,
        "allow_variants": True,
        "allow_default": True,
        "exclude_json": True,
        "exclude_external": True,
        "allow_extend": True,
    },
    "layout": {
        "description": "Key of the layout, which is used to render the need.",
        "schema": {"type": ["string", "null"], "default": None},
        "add_to_field_schema": True,
        "show_in_layout": True,
        "allow_default": True,
        "allow_df": True,
        "allow_variants": True,
        "exclude_external": True,
        "allow_extend": True,
    },
    "style": {
        "description": "Comma-separated list of CSS classes (all appended by `needs_style_`).",
        "schema": {"type": ["string", "null"], "default": None},
        "add_to_field_schema": True,
        "show_in_layout": True,
        "exclude_external": True,
        "allow_default": True,
        "allow_df": True,
        "allow_variants": True,
        "allow_extend": True,
    },
    "arch": {
        "description": "Mapping of uml key to uml content.",
        "schema": {
            "type": "object",
            "additionalProperties": {"type": "string"},
            "default": {},
        },
    },
    "is_import": {
        "description": "If true, the need was derived from an import.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
        "exclude_import": True,
    },
    "is_external": {
        "description": "If true, no node is created and need is referencing external url.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
        "exclude_import": True,
    },
    "external_url": {
        "description": "URL of the need, if it is an external need.",
        "schema": {"type": ["string", "null"], "default": None},
        "show_in_layout": True,
        "exclude_external": True,
        "exclude_import": True,
    },
    "external_css": {
        "description": "CSS class name, added to the external reference.",
        "schema": {"type": "string", "default": ""},
        "exclude_external": True,
        "exclude_import": True,
    },
    "type": {
        "description": "Type of the need.",
        "schema": {"type": "string", "default": ""},
        "deprecate_df": True,
    },
    "type_name": {
        "description": "Name of the type.",
        "schema": {"type": "string", "default": ""},
        "exclude_external": True,
        "exclude_import": True,
        "deprecate_df": True,
    },
    "type_prefix": {
        "description": "Prefix of the type.",
        "schema": {"type": "string", "default": ""},
        "exclude_json": True,
        "exclude_external": True,
        "exclude_import": True,
        "deprecate_df": True,
    },
    "type_color": {
        "description": "Hexadecimal color code of the type.",
        "schema": {"type": "string", "default": ""},
        "exclude_json": True,
        "exclude_external": True,
        "exclude_import": True,
        "deprecate_df": True,
    },
    "type_style": {
        "description": "Style of the type.",
        "schema": {"type": "string", "default": ""},
        "exclude_json": True,
        "exclude_external": True,
        "exclude_import": True,
        "deprecate_df": True,
    },
    "is_modified": {
        "description": "Whether a needextend applied at least one option to the need.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
        "exclude_import": True,
    },
    "modifications": {
        "description": "Number of needextend directives that applied at least one option to the need.",
        "schema": {"type": "integer", "default": 0},
        "exclude_external": True,
        "exclude_import": True,
    },
    "is_need": {
        "description": "Whether the need is a need.",
        "schema": {"type": "boolean", "default": True},
        "exclude_external": True,
        "exclude_import": True,
        "exclude_json": True,
    },
    "is_part": {
        "description": "Whether the need is a part.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
        "exclude_import": True,
        "exclude_json": True,
    },
    "parts": {
        "description": "Mapping of parts, a.k.a. sub-needs, IDs to data that overrides the need's data",
        "schema": {
            "type": "object",
            "additionalProperties": {"type": "object"},
            "default": {},
        },
    },
    "id_parent": {
        "description": "<parent ID>, or <self ID> if not a part.",
        "exclude_json": True,
        "schema": {"type": "string", "default": ""},
        "exclude_external": True,
        "exclude_import": True,
    },
    "id_complete": {
        "description": "<parent ID>.<self ID>, or <self ID> if not a part.",
        "exclude_json": True,
        "schema": {"type": "string", "default": ""},
        "exclude_external": True,
        "exclude_import": True,
    },
    "jinja_content": {
        "description": "Whether the content was pre-processed by jinja.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
    },
    "template": {
        "description": "The template key, if the content was created from a jinja template.",
        "schema": {"type": ["string", "null"], "default": None},
        "add_to_field_schema": True,
        "exclude_external": True,
        "allow_default": True,
    },
    "pre_template": {
        "description": "The template key, if the pre_content was created from a jinja template.",
        "schema": {"type": ["string", "null"], "default": None},
        "add_to_field_schema": True,
        "exclude_external": True,
        "allow_default": True,
    },
    "post_template": {
        "description": "The template key, if the post_content was created from a jinja template.",
        "schema": {"type": ["string", "null"], "default": None},
        "add_to_field_schema": True,
        "exclude_external": True,
        "allow_default": True,
    },
    "content": {
        "description": "The main content of the need.",
        "schema": {"type": "string", "default": ""},
    },
    "pre_content": {
        "description": "Additional content before the need.",
        "schema": {"type": ["string", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
    "post_content": {
        "description": "Additional content after the need.",
        "schema": {"type": ["string", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
    "has_dead_links": {
        "description": "True if any links reference need ids that are not found in the need list.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
        "exclude_import": True,
    },
    "has_forbidden_dead_links": {
        "description": "True if any links reference need ids that are not found in the need list, and the link type does not allow dead links.",
        "schema": {"type": "boolean", "default": False},
        "exclude_external": True,
        "exclude_import": True,
    },
    "constraints": {
        "description": "List of constraint names, which are defined for this need.",
        "schema": {"type": "array", "items": {"type": "string"}, "default": []},
        "add_to_field_schema": True,
        "allow_default": True,
        "allow_df": True,
        "allow_variants": True,
        "allow_extend": True,
    },
    "constraints_results": {
        "description": "Mapping of constraint name, to check name, to result, None if not yet checked.",
        "schema": {
            "type": ["object", "null"],
            "additionalProperties": {"type": "object"},
            "default": {},
        },
        "exclude_external": True,
        "exclude_import": True,
    },
    "constraints_passed": {
        "description": "True if all constraints passed, False if any failed, None if not yet checked.",
        "schema": {"type": ["boolean", "null"], "default": True},
        "exclude_external": True,
        "exclude_import": True,
    },
    "constraints_error": {
        "description": "An error message set if any constraint failed, and `error_message` field is set in config.",
        "schema": {"type": ["string", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
    "doctype": {
        "description": "The markup type of the content, denoted by the suffix of the source file, e.g. '.rst'.",
        "schema": {"type": "string", "default": ".rst"},
    },
    "sections": {
        "description": "Sections of the need.",
        "schema": {"type": "array", "items": {"type": "string"}, "default": ()},
        "exclude_import": True,
    },
    "section_name": {
        "description": "Simply the first section.",
        "schema": {"type": ["string", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
    "signature": {
        "description": "Derived from a docutils desc_name node.",
        "schema": {"type": ["string", "null"], "default": None},
        "show_in_layout": True,
        "exclude_import": True,
    },
    "parent_need": {
        "description": "Simply the first parent id.",
        "schema": {"type": ["string", "null"], "default": None},
        "exclude_external": True,
        "exclude_import": True,
    },
}


class NeedsSourceInfoType(TypedDict):
    """Data for the source of a single need."""

    docname: str | None
    """Name of the document where the need is defined (None if external)."""
    lineno: int | None
    """Line number where the need is defined (None if external)."""
    lineno_content: int | None
    """Line number on which the need content starts (None if external)."""
    external_url: str | None
    """URL of the need, if it is an external need."""
    is_import: bool
    """If true, the need was derived from an import."""
    is_external: bool
    """If true, no node is created and need is referencing external url."""


class NeedsContentInfoType(TypedDict):
    """Data for the content of a single need."""

    jinja_content: bool
    """Whether the content was pre-processed by jinja."""
    template: str | None
    """The template key, if the content was created from a jinja template."""
    pre_template: str | None
    """The template key, if the pre_content was created from a jinja template."""
    post_template: str | None
    """The template key, if the post_content was created from a jinja template."""
    doctype: str
    """The markup type of the content, denoted by the suffix of the source file, e.g. '.rst'."""
    content: str
    """The main content of the need."""
    pre_content: str | None
    """Additional content before the need."""
    post_content: str | None
    """Additional content after the need."""


class NeedsInfoType(TypedDict):
    """Data for a single need."""

    # core information
    id: str
    """ID of the data."""
    type: str
    """Type of the need."""

    # meta information
    title: str
    """Title of the need."""
    status: str | None
    tags: list[str]

    # rendering information
    collapse: bool
    """Hide the meta-data information of the need."""
    hide: bool
    """If true, the need is not rendered."""
    layout: str | None
    """Key of the layout, which is used to render the need."""
    style: str | None
    """Comma-separated list of CSS classes (all appended by `needs_style_`)."""

    external_css: str
    """CSS class name, added to the external reference."""

    # type information (initially based on needs_types config)
    type_name: str
    type_prefix: str
    type_color: str
    """Hexadecimal color code of the type."""
    type_style: str

    constraints: list[str]
    """List of constraint names, which are defined for this need."""

    # computed from need content (short for architecture)
    arch: Mapping[str, str]
    """Mapping of uml key to uml content."""

    # additional source information
    # set in analyse_need_locations transform
    sections: tuple[str, ...]
    signature: str | None
    """Derived from a docutils desc_name node."""

    # these default to False and are set with the back links (build_backlinks), between
    # the two strata of resolve_functions, before the other fields are computed
    has_dead_links: bool
    """True if any links reference need ids that are not found in the need list."""
    has_forbidden_dead_links: bool
    """True if any links reference need ids that are not found in the need list,
    and the link type does not allow dead links.
    """


class NeedsInfoComputedType(TypedDict):
    """Data for a single need, that can be computed from existing data.

    These fields are used for convenience in filters.
    """

    is_need: bool
    is_part: bool
    parts: Mapping[str, NeedsPartType]
    """Mapping of parts, a.k.a. sub-needs, IDs to data that overrides the need's data"""
    is_modified: bool
    """Whether a needextend applied at least one option to the need."""
    modifications: int
    """Number of needextend directives that applied at least one option to the need."""
    # additional information required for compatibility with parts
    id_parent: str
    """<parent ID>, or <self ID> if not a part."""
    id_complete: str
    """<parent ID>.<self ID>, or <self ID> if not a part."""
    section_name: str | None
    """Simply the first section."""
    parent_need: str | None
    """Simply the first parent id."""
    # constraints information
    # set in process_need_nodes (-> process_constraints) transform
    constraints_results: Mapping[str, Mapping[str, bool]] | None
    """Mapping of constraint name, to check name, to result, None if not yet checked."""
    constraints_error: str | None
    """An error message set if any constraint failed, and `error_message` field is set in config."""
    constraints_passed: bool | None
    """True if all constraints passed, False if any failed, None if not yet checked."""


class NeedsBaseDataType(TypedDict):
    """A base type for data items collected from directives."""

    docname: str
    """Name of the document where the need is defined."""
    lineno: int
    """Line number where the need is defined."""
    target_id: str
    """ID of the data."""


class NeedsBarType(NeedsBaseDataType):
    """Data for a single (matplotlib) bar diagram.

    The four selection fields are the chart's *scope*: the needs its content
    cells are counted over, see ``filter_common.filter_scope_ids``.
    A chart takes only these four of the filter options, so they are declared
    here rather than inherited from ``NeedsFilteredBaseType``.
    """

    status: list[str]
    """``:status:`` option values, empty if the option was not given."""
    tags: list[str]
    """``:tags:`` option values, empty if the option was not given."""
    types: list[str]
    """``:types:`` option values, empty if the option was not given."""
    filter: str | None
    """``:filter:`` option value, None if the option was not given."""

    error_id: str
    title: str | None
    content: StringList
    """The directive's content: one row of the chart per line."""
    legend: bool
    x_axis_title: str | None
    xlabels: list[str] | None
    """``:xlabels:`` split on ``,``, None if the option was not given."""
    xlabels_rotation: str | None
    y_axis_title: str | None
    ylabels: list[str] | None
    """``:ylabels:`` split on ``,``, None if the option was not given."""
    ylabels_rotation: str | None
    separator: str
    stacked: bool
    show_sum: bool | None
    show_top_sum: bool | None
    sum_rotation: str | None
    transpose: bool
    horizontal: bool
    style: str
    colors: list[str] | None
    """``:colors:`` split on ``,``, None if the option was not given."""
    text_color: str | None


class ExtendType(StrEnum):
    """Enum to represent the type of extend operation."""

    REPLACE = ""
    DELETE = "-"
    APPEND = "+"


class NeedsExtendType(NeedsBaseDataType):
    """Data to modify existing need(s)."""

    filter: str
    """Filter string to select needs to extend."""
    filter_is_id: bool
    """Whether the filter is a single need ID."""
    modifications: list[
        tuple[str, ExtendType, FieldLiteralValue | FieldFunctionArray | None]
    ]
    """List of field modifications (type, field, value)."""
    list_modifications: list[
        tuple[str, ExtendType, LinksLiteralValue | LinksFunctionArray]
    ]
    """List of link field modifications (type, field, value)."""
    strict: bool
    """If ``filter`` conforms to ``needs_id_regex``,
    and is not an existing need ID,
    whether to except the build (otherwise log-info message is written).
    """
    extend_priority: int
    """The order the extend is applied in, lower first, then by ``docname`` and
    ``lineno``; 500 unless the directive sets ``:extend_priority:``.
    """


class NeedsFilteredBaseType(NeedsBaseDataType):
    """A base type for all filtered data."""

    status: list[str]
    tags: list[str]
    types: list[str]
    filter: str | None
    sort_by: str | None
    filter_code: StringList
    """The directive's content: filter code, empty if it has none."""
    filter_func: str | None
    filter_warning: str | None
    """If set, the filter is exported with this ID in the needs.json file."""


class NeedsFilteredDiagramBaseType(NeedsFilteredBaseType):
    """A base type for all filtered diagram data."""

    show_legend: bool
    show_filters: bool
    show_link_names: bool
    """Whether to label edges with the link type.

    .. versionchanged:: 8.4.0
       For :class:`NeedsFlowType` this records only that the option was *given*; what it
       was given is in ``show_link_names_value``, since needflow's widened option cannot
       narrow a key the other diagram directives share.
    """
    link_types: list[str]
    config: str
    config_names: str
    scale: str
    highlight: str
    align: str | None
    debug: bool
    caption: str | None


class NeedsExtractType(NeedsFilteredBaseType):
    """Data to extract needs from a document."""

    layout: str | None
    style: str | None
    show_filters: bool
    filter_arg: str | None


class GraphvizStyleType(TypedDict, total=False):
    """Defines a graphviz style"""

    root: dict[str, str]
    """Root attributes"""
    graph: dict[str, str]
    """Graph attributes"""
    node: dict[str, str]
    """Node attributes"""
    edge: dict[str, str]
    """Edge attributes"""


class NeedsFlowType(NeedsFilteredDiagramBaseType):
    """Data for a single (filtered) flow chart."""

    classes: list[str]
    """List of CSS classes."""

    alt: str | None
    """Alternative text for the diagram in HTML output,
    ``None`` if the option was not given."""

    root_id: str | None
    """need ID to use as a root node."""

    root_direction: Literal["both", "incoming", "outgoing"]
    """Which link directions to include from the root node (if set)."""

    root_depth: int | None
    """How many levels to include from the root node (if set)."""

    border_color: str | None
    """Color of the outline of the needs, specified using the variant syntax."""

    graphviz_style: GraphvizStyleType
    """Graphviz style configuration."""

    max_items: int | None
    """Maximum number of needs to show, ``None`` if the option was not given."""

    direction: Literal["down", "up", "right", "left"] | None
    """The direction to draw the diagram in,
    ``None`` if the option was not given, in which case the configuration is consulted."""

    config_direction: Literal["down", "up", "right", "left"] | None
    """The direction the selected engine configuration sets, if any.

    Detected when the engine configuration is resolved, i.e. while the engine is still
    known, so that the model can honour it without knowing which engine it is for."""

    show_link_names_value: Literal["none", "outgoing", "incoming", "type"] | None
    """What to label edges with, ``None`` if ``show_link_names`` was not given.

    The bare ``show_link_names`` flag of :class:`NeedsFilteredDiagramBaseType` is shared
    with the other diagram directives, which still take it as a flag, so needflow's
    widened value lands beside it rather than changing its type."""

    show_legend_key: str
    """The legend configuration ``show_legend`` named, empty when written bare.

    Whether a legend is shown at all is the ``show_legend`` flag of
    :class:`NeedsFilteredDiagramBaseType`; this only says which one."""

    show_parts: bool
    """Whether each need is drawn with every part it has inside it (``:show_parts:``),
    the result then holding needs alone, whatever ``needs_views_include_parts`` says; a
    filter that reads ``needs`` itself is still handed needs and parts under ``True``
    and needs alone under ``False``, so what it selects can differ by value."""


class NeedsGanttType(NeedsFilteredDiagramBaseType):
    """Data for a single (filtered) gantt chart."""

    starts_with_links: list[str]
    starts_after_links: list[str]
    ends_with_links: list[str]
    milestone_filter: str
    start_date: str | None
    timeline: Literal[None, "daily", "weekly", "monthly"]
    no_color: bool
    duration_option: str
    completion_option: str


class NeedsListType(NeedsFilteredBaseType):
    """Data for a single (filtered) needs list."""

    show_tags: bool
    show_status: bool
    show_filters: bool

    max_items: int | None
    """Maximum number of needs to show, ``None`` if the option was not given."""


class NeedsPieType(NeedsBaseDataType):
    """Data for a single (matplotlib) pie chart.

    The four selection fields are the chart's *scope*: the needs its content
    lines are counted over, see ``filter_common.filter_scope_ids``.
    A chart takes only these four of the filter options, so they are declared
    here rather than inherited from ``NeedsFilteredBaseType``.
    """

    status: list[str]
    """``:status:`` option values, empty if the option was not given."""
    tags: list[str]
    """``:tags:`` option values, empty if the option was not given."""
    types: list[str]
    """``:types:`` option values, empty if the option was not given."""
    filter: str | None
    """``:filter:`` option value, None if the option was not given."""

    title: str
    content: str
    legend: bool
    explode: list[float] | None
    style: str | None
    labels: list[str] | None
    colors: list[str] | None
    text_color: str | None
    shadow: bool
    filter_func: str | None
    filter_warning: str | None


class NeedsSequenceType(NeedsFilteredDiagramBaseType):
    """Data for a single (filtered) sequence diagram."""

    start: str

    max_items: int | None
    """Maximum number of messages to show, ``None`` if the option was not given."""


class NeedsTableType(NeedsFilteredBaseType):
    """Data for a single (filtered) needs table."""

    caption: str | None
    classes: list[str]
    columns: list[tuple[str, str]]
    """List of (name, title)"""
    colwidths: list[int]
    style: str
    style_row: str
    sort: str
    show_filters: bool
    show_parts: bool

    max_items: int | None
    """Maximum number of needs to show, ``None`` if the option was not given."""

    page_size: int | None
    """Rows per page for the interactive style, ``None`` to use ``needs_table_page_size``."""


class NeedsUmlType(NeedsBaseDataType):
    """Data for a single (filtered) uml diagram."""

    caption: str | None
    content: str
    scale: str
    align: str
    config_names: str | None
    config: str
    debug: bool
    extra: dict[str, str]
    key: str | None
    save: str | None
    is_arch: bool
    # set in process_needuml
    content_calculated: str
    process_time: float
    """Time taken to process the diagram."""


NeedsMutable = NewType("NeedsMutable", dict[str, "NeedItem"])
"""A mutable view of the needs, before resolution
"""


_SCHEMA_OF_THIS_BUILD: Final = "_needs_schema_of_this_build"
"""The attribute of the application holding the schema :func:`create_schema
<sphinx_needs.needs.create_schema>` built in this build. It is kept on the application,
not the environment: it is this build's alone and is never pickled, so on an
incremental build it is unset until the schema is built again, while the environment
still holds the previous build's."""


#: (the need type, or ``None`` for the project-wide declaration; the name of the field
#: or link type; ``"default"`` or ``"predicates"``) -> the value as the configuration
#: wrote it: a default as written; for ``"predicates"``, the value of each predicate
#: the declaration holds, as written, in order
AuthoredValues = Mapping[tuple[str | None, str, str], Any]


@dataclass(frozen=True)
class _ModelSources:
    """What the resolved model of a build reads beside its schema, which the schema
    does not hold: kept with the schema on the application, so it is never pickled and
    is this build's alone (:func:`sphinx_needs.api.get_resolved_model`)."""

    parents: Mapping[str, str]
    """The parent of each need type that has one, once ``inherits`` is checked: an
    ``inherits`` naming no need type, or on a cycle, is ignored, its type a root."""
    authored: AuthoredValues
    """The value the configuration wrote for each ``default`` and ``predicates`` the
    schema's builder set, where it set it: a need type's entry is recorded for the type
    and for every type inheriting the declaration it makes; an entry it refused is
    not recorded."""


_MODEL_SOURCES_OF_THIS_BUILD: Final = "_needs_model_sources_of_this_build"
"""The attribute of the application holding this build's :class:`_ModelSources`."""


def _mark_schema_of_this_build(
    app: Sphinx, schema: FieldsSchema, sources: _ModelSources | None = None
) -> None:
    """Record ``schema`` as the one this build built, and ``sources``, what the
    resolved model reads beside it (``create_schema`` calls it)."""
    setattr(app, _SCHEMA_OF_THIS_BUILD, schema)
    setattr(app, _MODEL_SOURCES_OF_THIS_BUILD, sources)


def _forget_schema_of_this_build(app: Sphinx, _exception: Exception | None) -> None:
    """Clear the mark at the end of the build (``build-finished``, after every other
    handler), and again where the next build starts (``env-get-outdated``, for a build
    whose ``build-finished`` handler raised before this one ran): an application built
    again, as a test or an in-process tool does, keeps its environment and that schema
    in memory, and must not answer from them before its next build has built its own."""
    setattr(app, _SCHEMA_OF_THIS_BUILD, None)
    setattr(app, _MODEL_SOURCES_OF_THIS_BUILD, None)


def _schema_of_this_build(app: Sphinx) -> FieldsSchema | None:
    """The schema this build built, or ``None`` before it is built: ``None`` too where
    the environment's schema is still a pickled one from a previous build."""
    schema: FieldsSchema | None = getattr(app, _SCHEMA_OF_THIS_BUILD, None)
    if schema is None or getattr(app.env, "_needs_schema", None) is not schema:
        return None
    return schema


def _model_sources_of_this_build(app: Sphinx) -> _ModelSources | None:
    """What the resolved model reads beside the schema this build built, or ``None``
    where :func:`_schema_of_this_build` is ``None``."""
    if _schema_of_this_build(app) is None:
        return None
    sources: _ModelSources | None = getattr(app, _MODEL_SOURCES_OF_THIS_BUILD, None)
    return sources


@dataclass(slots=True, eq=False)
class _NeedsBuildState:
    """What one build makes of the needs of an environment: kept beside the
    environment (:data:`_BUILD_STATES`), never in it, so that no pickle of the
    environment carries it and no parallel reader sends it back.

    The next build of the application replaces it (``env-get-outdated``, the first event
    of every build), whatever stopped the previous one.
    """

    in_build: bool = False
    """A build is running: set where it starts, cleared by ``release_data_locks``."""
    processing: dict[str, NeedItem] | None = None
    """The working copy while it is post-processed: the needs every read and write of
    :class:`SphinxNeedsData` reaches meanwhile, so that what a ``needs-before-*``
    callback writes through it is this build's, never stored."""
    view: NeedsView | None = None
    """The view of the post-processed working copy (which it holds), once made; dropped
    by a write to the stored needs."""
    warnings_executed: bool = False
    """``needs_warnings`` ran in this build."""


#: the build state of each environment alive in the process, keyed by the environment:
#: an application keeps one environment for all its builds, and a new application has a
#: new one (Sphinx makes or unpickles it when the application is made)
_BUILD_STATES: weakref.WeakKeyDictionary[BuildEnvironment, _NeedsBuildState] = (
    weakref.WeakKeyDictionary()
)


class SphinxNeedsData:
    """Centralised access to sphinx-needs data, stored within the Sphinx environment."""

    def __init__(self, env: BuildEnvironment) -> None:
        self.env = env

    def get_schema(self) -> FieldsSchema:
        """Get the schema for all fields.

        :raises RuntimeError: if the schema has not been initialized yet.
        """
        try:
            return self.env._needs_schema
        except AttributeError:
            raise RuntimeError("Needs schema has not been initialized yet.")

    def _set_schema(self, schema: FieldsSchema) -> None:
        """Set the schema for all fields.

        This should only be called once, during initialization.
        """
        self.env._needs_schema = schema

    def get_resolved_schemas(self) -> list[SchemasRootType]:
        """Get the type-injected user schema definitions, if any.

        These are produced by ``resolve_schemas_config`` from
        ``needs_schema_definitions['schemas']`` and stored on the environment
        rather than mutated back into the config, so Sphinx's config-change
        detection does not see a diff between the in-memory config (loaded
        each build) and the pickled config (saved at end of build).
        """
        return getattr(self.env, "_needs_resolved_schemas", [])

    def _set_resolved_schemas(self, schemas: list[SchemasRootType]) -> None:
        """Store the type-injected user schema definitions on the environment."""
        self.env._needs_resolved_schemas = schemas

    @property
    def _stored_needs(self) -> dict[str, NeedItem]:
        """The needs as read, which Sphinx pickles and no post-processing writes into
        (each build post-processes a working copy of them)."""
        try:
            return self.env._needs_all_needs
        except AttributeError:
            self.env._needs_all_needs = {}
        return self.env._needs_all_needs

    @property
    def _env_needs(self) -> dict[str, NeedItem]:
        """The needs this class reads and writes: the stored needs, or, while a build
        post-processes, its working copy (a callback's write is the build's)."""
        state = _BUILD_STATES.get(self.env)
        if state is not None and state.processing is not None:
            return state.processing
        return self._stored_needs

    def has_need(self, need_id: str) -> bool:
        """Check if a need with the given ID exists."""
        return need_id in self._env_needs

    def find_need(self, need_id: str) -> NeedItem | None:
        """The need of this id, or ``None``: a lookup, which changes nothing, where
        :meth:`get_needs_mutable` hands out the needs to write into and so drops the
        view."""
        return self._env_needs.get(need_id)

    def add_need(self, need: NeedItem) -> None:
        """Add an unprocessed need to the cache.

        This will overwrite any existing need with the same ID.

        .. important:: this should only be called within the read phase,
            before the needs have been fully collected and resolved.
        """
        if self.needs_is_post_processed:
            raise RuntimeError("Needs have already been post-processed and frozen.")
        self._forget_view()
        self._env_needs[need["id"]] = need

    def remove_need(self, need_id: str) -> None:
        """Remove a single need from the cache, if it exists.

        .. important:: this should only be called within the read phase,
            before the needs have been fully collected and resolved.

        While a build post-processes (a ``needs-before-*`` callback's ``del_need``), the
        need is removed from that build's working copy alone, but its node from the
        environment in memory, until its page is read again: the next build of the same
        application that does not remove the need has it without its content, and so
        does a new process over an environment that build pickled. The environment the
        removing build pickled still holds the node when its needs were post-processed
        after the pickle (in the write phase, as by default), so a new process over it
        has the content.
        """
        if self.needs_is_post_processed:
            raise RuntimeError("Needs have already been post-processed and frozen.")
        self._forget_view()
        if need_id in self._env_needs:
            del self._env_needs[need_id]
        self.remove_need_node(need_id)

    def remove_doc(self, docname: str) -> None:
        """Remove all data related to a document from the cache.

        .. important:: this should only be called within the read phase,
            before the needs have been fully collected and resolved.
        """
        if self.needs_is_post_processed:
            raise RuntimeError("Needs have already been post-processed and frozen.")
        self._forget_view()
        for need_id in list(self._env_needs):
            if self._env_needs[need_id].is_in_document(docname):
                del self._env_needs[need_id]
                self.remove_need_node(need_id)
        docs = self.get_or_create_docs()
        for key, value in docs.items():
            docs[key] = [doc for doc in value if doc != docname]
        extends = self.get_or_create_extends()
        for extend_id in list(extends):
            if extends[extend_id]["docname"] == docname:
                del extends[extend_id]
        umls = self.get_or_create_umls()
        for uml_id in list(umls):
            if umls[uml_id]["docname"] == docname:
                del umls[uml_id]
        self.get_or_create_role_refs().pop(docname, None)

    def get_needs_mutable(self) -> NeedsMutable:
        """Get all needs, mapped by ID, to write into.

        These are the needs as read: after the build too, where the resolved needs are
        :meth:`get_needs_view`'s. While a build post-processes (a ``needs-before-*``
        callback), they are that build's working copy. As anything may be written
        into them, the view of the needs is dropped: the next :meth:`get_needs_view`
        post-processes again. Use :meth:`find_need` for a lookup. The mapping must not
        be kept past the read: written once this build has made its view (in the write
        phase, at ``build-finished`` or after the build), it changes the stored needs,
        which later builds start from, and neither this build's view nor its
        ``needs.json``.

        .. important:: this should only be called within the read phase,
            before the needs have been fully collected and resolved.
        """
        if self.needs_is_post_processed:
            raise RuntimeError("Needs have already been post-processed and frozen.")
        self._forget_view()
        return self._env_needs  # ty: ignore[invalid-explicit-return]

    def get_needs_view(self) -> NeedsView:
        """Return a read-only view of all resolved needs.

        .. important:: this should only be called within the write phase,
            after the needs have been fully collected.

        The first call of a build post-processes a working copy of the needs (back
        links, ``needextend``, dynamic functions, constraints) and makes the view of
        it; every later call returns that view. In a build, that locks the needs
        against further modification until the build has finished. The next build
        of the application drops the view, and so does, after the build, a need
        created or removed or a call of :meth:`get_needs_mutable` (a lookup included),
        so the call after it post-processes once more, from the needs as read.
        """
        state = self._build_state()
        if state.view is None:
            from sphinx_needs.directives.need import post_process_needs_data

            # TODO the following code may be good to make access stricter, however,
            # it fails on rebuilds, where e.g. `build-finished` events can be called without the phase having been updated
            # from sphinx.util.build_phase import BuildPhase
            # if self.env.app.phase in (BuildPhase.INITIALIZATION, BuildPhase.READING):
            #     raise RuntimeError(
            #         "Trying to retrieve needs view incorrectly in init/read phase."
            #     )

            post_process_needs_data(self.env.app)
        if state.view is None:
            raise RuntimeError("The needs were not post-processed.")
        return state.view

    def _build_state(self) -> _NeedsBuildState:
        """This build's state of the needs (:class:`_NeedsBuildState`), made on first
        use where no build has started (an application not built yet)."""
        state = _BUILD_STATES.get(self.env)
        if state is None:
            state = _BUILD_STATES[self.env] = _NeedsBuildState()
        return state

    def _forget_view(self) -> None:
        """The stored needs are written: drop the view of the working copy, so that the
        next :meth:`get_needs_view` post-processes them anew. Not while a build
        post-processes, where every write goes to the working copy."""
        state = _BUILD_STATES.get(self.env)
        if state is not None and state.processing is None:
            state.view = None

    def _start_build(self) -> None:
        """A build of the application starts (``env-get-outdated``): forget everything
        the previous one made of the needs -- its working copy, its view, its lock, its
        ``needs_warnings`` mark -- also where it failed before ``release_data_locks``."""
        _BUILD_STATES[self.env] = _NeedsBuildState(in_build=True)

    def _end_build(self) -> None:
        """The build has finished (``release_data_locks``): the needs are unlocked for
        code that runs after it, and the view stays until they are written or the next
        build starts."""
        self._build_state().in_build = False

    def get_or_create_docs(self) -> dict[str, list[str]]:
        """Get mapping of need category to docnames containing the need.

        This is lazily created and cached in the environment.
        """
        try:
            return self.env._needs_all_docs
        except AttributeError:
            self.env._needs_all_docs = {"all": []}
        return self.env._needs_all_docs

    @property
    def needs_is_post_processed(self) -> bool:
        """Whether the needs are locked: this build has post-processed them (it has
        made its view), and has not finished."""
        state = _BUILD_STATES.get(self.env)
        return state is not None and state.in_build and state.view is not None

    @property
    def needs_warnings_executed(self) -> bool:
        """Whether ``needs_warnings`` ran in this build."""
        return self._build_state().warnings_executed

    @needs_warnings_executed.setter
    def needs_warnings_executed(self, value: bool) -> None:
        self._build_state().warnings_executed = value

    @property
    def need_types_read_with(self) -> list[dict[str, Any]] | None:
        """The need types the documents of the environment were read with.

        ``None`` for an environment that has not recorded them: a fresh one, or one
        pickled before they were recorded.
        """
        return getattr(self.env, "_needs_types_read_with", None)

    @need_types_read_with.setter
    def need_types_read_with(self, value: list[dict[str, Any]]) -> None:
        self.env._needs_types_read_with = value

    @property
    def builtin_services_read_with(self) -> tuple[str, ...] | None:
        """The built-in GitHub services configured when the documents of the
        environment were read.

        ``None`` for an environment that has not recorded them: a fresh one, or one
        pickled before they were recorded.
        """
        return getattr(self.env, "_needs_builtin_services_read_with", None)

    @builtin_services_read_with.setter
    def builtin_services_read_with(self, value: tuple[str, ...]) -> None:
        self.env._needs_builtin_services_read_with = value

    @property
    def template_inputs_read_with(self) -> tuple[str, dict[str, Any]] | None:
        """The need-template inputs the documents of the environment were read with:
        the resolved template folder and the comparable ``needs_render_context``.

        ``None`` for an environment that has not recorded them: a fresh one, or one
        pickled before they were recorded.
        """
        return getattr(self.env, "_needs_template_inputs_read_with", None)

    @template_inputs_read_with.setter
    def template_inputs_read_with(self, value: tuple[str, dict[str, Any]]) -> None:
        self.env._needs_template_inputs_read_with = value

    @property
    def template_probes(self) -> dict[str, set[str]]:
        """By document, the need-template files a ``needimport`` of it looked for and
        did not find (a record's pre/post template this project has not): the document
        is re-read once one of them exists. They are not noted as dependencies, which
        Sphinx takes as changed on every build while missing."""
        try:
            return self.env._needs_template_probes
        except AttributeError:
            self.env._needs_template_probes = {}
        return self.env._needs_template_probes

    @property
    def external_needs_loaded(self) -> list[str]:
        """The ids of the needs ``needs_external_needs`` loaded when this environment
        last loaded its sources, which the next build removes before it loads them
        again.

        Empty for a fresh environment. An external need added otherwise, such as through
        :func:`~sphinx_needs.api.need.add_external_need` while a document is read, is
        not one of them, and that step does not remove it.
        """
        return getattr(self.env, "_needs_external_needs_loaded", [])

    @external_needs_loaded.setter
    def external_needs_loaded(self, value: list[str]) -> None:
        self.env._needs_external_needs_loaded = value

    def get_or_create_services(self) -> ServiceManager:
        """Get information about services.

        This is lazily created and cached in the environment.
        """
        from sphinx_needs.services.manager import ServiceManager

        try:
            return self.env.app._needs_services
        except AttributeError:
            self.env.app._needs_services = ServiceManager(self.env.app)
        return self.env.app._needs_services

    def get_or_create_role_refs(self) -> dict[str, set[str]]:
        """Get the ids of the needs each document's need roles reference.

        ``:need:``, ``:need_incoming:`` and ``:need_outgoing:`` record the id of their
        target need (a part's need for a part), read time, per document; an incremental
        build re-writes the documents referencing a need that changed.

        This is lazily created and cached in the environment.
        """
        try:
            return self.env._needs_role_refs
        except AttributeError:
            self.env._needs_role_refs = {}
        return self.env._needs_role_refs

    def get_or_create_extends(self) -> dict[str, NeedsExtendType]:
        """Get all need modifications, mapped by ID.

        This is lazily created and cached in the environment.
        """
        try:
            return self.env._need_all_needextend
        except AttributeError:
            self.env._need_all_needextend = {}
        return self.env._need_all_needextend

    def get_or_create_umls(self) -> dict[str, NeedsUmlType]:
        """Get all need uml diagrams, mapped by ID.

        This is lazily created and cached in the environment.
        """
        try:
            return self.env._needs_all_needumls
        except AttributeError:
            self.env._needs_all_needumls = {}
        return self.env._needs_all_needumls

    @property
    def _needs_all_nodes(self) -> dict[str, Need]:
        try:
            return self.env._needs_all_nodes
        except AttributeError:
            self.env._needs_all_nodes = {}
        return self.env._needs_all_nodes

    def set_need_node(self, need_id: str, node: Need) -> None:
        """Set a need node in the cache."""
        self._needs_all_nodes[need_id] = node.deepcopy()

    def remove_need_node(self, need_id: str) -> None:
        """Remove a need node from the cache, if it exists."""
        if need_id in self._needs_all_nodes:
            del self._needs_all_nodes[need_id]

    def get_need_node(self, need_id: str) -> Need | None:
        """Get a copy of a need node from the cache, if it exists."""
        if need_id in self._needs_all_nodes:
            # We must create a copy of the node, as it may be reused several time
            # (multiple needextract for the same need) and the Sphinx ImageTransformator add location specific
            # uri to some nodes, which are not valid for all locations.
            return self._needs_all_nodes[need_id].deepcopy()
        return None


def merge_data(
    _app: Sphinx, env: BuildEnvironment, docnames: list[str], other: BuildEnvironment
) -> None:
    """
    Performs data merge of parallel executed workers.
    Used only for parallel builds.

    Needs to update env manually for all data Sphinx-Needs collect during read phase
    """
    this_data = SphinxNeedsData(env)
    other_data = SphinxNeedsData(other)

    # Update needs
    needs = this_data._env_needs
    other_needs = other_data._env_needs
    # ids this environment already holds a need for; its own node (or none, for a
    # hidden need) stands
    already_held: list[str] = []
    for other_id, other_need in other_needs.items():
        if (
            other_id in needs
            and needs[other_id]["is_external"]
            and not other_need["is_external"]
        ):
            # the worker created a need of the project with an external need's id,
            # which replaced the external need there (and warned): it does here too
            needs[other_id] = other_need
        elif other_id in needs:
            already_held.append(other_id)
            # warn about a need only if this worker created it: a need of one of the
            # documents it read, and not one it inherited when it was forked
            _docname = other_need["docname"]
            if _docname in docnames or (
                # A need ``add_need`` created with ``docname=None`` cannot say which
                # worker created it. A worker forked after that need's chunk was
                # merged inherited it, and hands back a copy equal to the need held
                # here; a need this worker created under the same id differs from it
                # (#2121), unless the two are equal in every field: such a duplicate
                # is taken for the inherited copy and is not reported. A worker that
                # wrote into the need it inherited hands back a copy that differs, and
                # is reported. Every worker inherits the external needs, which have no
                # docname either: the one held here may since have been replaced by a
                # need of the project (above, from another worker), and the worker's
                # copy of the external need is no duplicate.
                _docname is None
                and not other_need["is_external"]
                and other_need != needs[other_id]
            ):
                message = (
                    f"A need with ID {other_id} already exists, "
                    f"title: {other_need['title']!r}."
                )
                log_warning(
                    LOGGER,
                    message,
                    "duplicate_id",
                    location=(_docname, other_need["lineno"]) if _docname else None,
                )
        else:
            needs[other_id] = other_need

    # The need nodes ``needextract`` copies: for an id this environment already holds,
    # its own node (or none, for a hidden need) stands. The worker's copy is either the
    # same node, inherited when the worker was forked, or the node of a duplicate the
    # loop above dropped, which must not replace the node of the need that was kept
    # (#2087).
    other_nodes = other_data._needs_all_nodes
    for other_id in already_held:
        other_nodes.pop(other_id, None)

    # update other data

    def _merge(name: str, is_complex_dict: bool = False) -> None:
        # Update global needs dict
        if not hasattr(env, name):
            setattr(env, name, {})
        objects = getattr(env, name)
        if hasattr(other, name):
            other_objects = getattr(other, name)
            if isinstance(other_objects, dict) and isinstance(objects, dict):
                if not is_complex_dict:
                    objects.update(other_objects)
                else:
                    for other_key, other_value in other_objects.items():
                        # other_value is a list from here on!
                        if other_key in objects:
                            objects[other_key] = list(
                                set(objects[other_key]) | set(other_value)
                            )
                        else:
                            objects[other_key] = other_value
            elif isinstance(other_objects, list) and isinstance(objects, list):
                objects = list(set(objects) | set(other_objects))
            else:
                raise TypeError(
                    f'Objects to "merge" must be dict or list, '
                    f"not {type(other_objects)} and {type(objects)}"
                )

    _merge("_needs_all_docs", is_complex_dict=True)
    _merge("_needs_all_nodes")
    _merge("_need_all_needextend")
    _merge("_needs_all_needumls")

    # the need roles of the documents the worker read: the worker's copy of every other
    # document's entry is the one this environment holds, inherited at the fork
    role_refs = this_data.get_or_create_role_refs()
    other_role_refs = other_data.get_or_create_role_refs()
    for docname in docnames:
        if docname in other_role_refs:
            role_refs[docname] = other_role_refs[docname]
