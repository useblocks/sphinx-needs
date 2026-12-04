.. _doxygen_needs:

Needs from Doxygen comments
===========================

A project that already writes Doxygen comments gets needs from them -- without running Doxygen, without reading its
XML, and without writing a single codelinks marker. The ``src-trace`` directive creates:

- one need per documented entity (a function, a class, a namespace, …) and per documented file,
- one need per Doxygen group, when ``groups`` is configured, with each member linking to its group,
- and, for C and C++, one need per function definition that implements a documented declaration, when
  ``implementation`` is configured -- documented or not, so a header's detailed design and the ``.c`` file's units are
  traced to each other without touching the ``.c`` file.

Trace commands such as ``@satisfies REQ_1`` become typed links of those needs, so the only thing to add to existing
comments is the trace information that is missing. Each need's content is the comment converted to
reStructuredText -- the entity's declaration as a code block, the parameters, the return value, the notes and warnings
-- so the needs read as API documentation.

If you know Doxygen, `doxysphinx <https://github.com/boschglobal/doxysphinx>`_ or
`Breathe <https://breathe.readthedocs.io/>`_: those render Doxygen's output inside Sphinx; this feature makes
traceable needs of the comments themselves, which Sphinx-Needs can link, filter, count and validate. The same
configuration is read by ubCode, which shows the same needs in the editor, so one ``ubproject.toml`` serves both.

.. contents:: On this page
   :local:
   :depth: 2

Five minutes: a header and its implementation
---------------------------------------------

The example is a battery management system's contactor driver: a header documents a group and a function, and the
source implements the function without a single comment of its own.

#. **Declare the need types and link types** your needs will have, as for any need:

   .. code-block:: toml
      :caption: docs/ubproject.toml

      [[needs.types]]
      directive = "dd"
      title = "Detailed design"
      prefix = "DD_"

      [[needs.types]]
      directive = "unit"
      title = "Software unit"
      prefix = "UNIT_"

      [[needs.types]]
      directive = "swgroup"
      title = "Software group"
      prefix = "GRP_"

      [needs.links.satisfies]
      outgoing = "satisfies"
      incoming = "satisfied_by"

      [needs.links.implements]
      outgoing = "implements"
      incoming = "implemented_by"

      [needs.links.member_of]
      outgoing = "member_of"
      incoming = "contains"

#. **Point a codelinks project at the sources and switch the Doxygen needs on.** Two keys make needs, from two
   things:

   - ``type`` is the type of the needs made from **comments**; ``rules`` can change it for some of them (by file,
     kind or group, :ref:`doxygen_needs_config`), which this example does not need.
   - ``implementation`` makes needs from **definitions**: one for each function definition in ``src/`` that
     implements a documented declaration, whether or not the definition has a comment of its own. A definition's own
     comment gives that need its title, text and links, and makes no other need; only a rule that names the kind
     ``implementation`` changes its type (:ref:`doxygen_needs_implementation`).

   ``groups`` makes needs of the Doxygen groups. ``get_oneline_needs = false`` turns the one-line needs off: a project
   that writes no codelinks markers wants none, and with them on, a plain comment that happens to look like one (lwIP's
   ``/* @todo: …, e.g. … */``) warns that it is no valid one-line need.

   .. code-block:: toml
      :caption: docs/ubproject.toml

      [codelinks.projects.firmware.source_discover]
      src_dir = "../firmware"
      comment_type = "cpp"

      [codelinks.projects.firmware.analyse]
      get_oneline_needs = false
      get_need_id_refs = false
      get_doxygen_needs = true

      [codelinks.projects.firmware.analyse.doxygen_needs]
      type = "dd"
      trace_commands = ["satisfies"]

      [codelinks.projects.firmware.analyse.doxygen_needs.groups]
      type = "swgroup"
      link = "member_of"

      [codelinks.projects.firmware.analyse.doxygen_needs.implementation]
      type = "unit"
      link = "implements"
      files = ["src/"]

#. **Keep the comments you have.** These are the sources, as they would be without codelinks:

   .. literalinclude:: ../../tests/doc_test/doxygen_example/firmware/include/bms_cell_protection.h
      :language: c
      :caption: firmware/include/bms_cell_protection.h

   .. literalinclude:: ../../tests/doc_test/doxygen_example/firmware/include/bms_contactor.h
      :language: c
      :caption: firmware/include/bms_contactor.h

   .. literalinclude:: ../../tests/doc_test/doxygen_example/firmware/src/bms_contactor.c
      :language: c
      :caption: firmware/src/bms_contactor.c

#. **Trace the project** from a page, as for any codelinks project:

   .. code-block:: rst

      .. src-trace::
         :project: firmware

The build creates exactly four needs. This page traces the same sources (as the project ``doxygen_example``, with
the two requirements they name defined beside it), so here they are as the build renders them:

.. req:: The contactor actuator
   :id: ARCH_CONTACTOR_ACTUATOR

   The architecture element the contactor group satisfies.

.. req:: De-energise the contactor within 10 ms
   :id: SWREQ_CONTACTOR_DEENERGISE

   The software requirement the open function satisfies.

.. src-trace::
   :project: doxygen_example

What happened:

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Need
     - Type
     - Where it comes from
   * - ``GRP_BMS_CELL_PROTECTION``
     - ``swgroup``
     - The ``@defgroup`` of the first header; its title is the group's.
   * - ``GRP_BMS_CONTACTOR``
     - ``swgroup``
     - The second header's ``@defgroup``: its ``@ingroup`` is a ``member_of`` link, its ``@satisfies`` a
       ``satisfies`` link, its text the content.
   * - ``DD_BMS_CONTACTOR_OPEN``
     - ``dd``
     - The function's comment: ``@brief`` is the title, the declaration and the rest of the comment the content,
       ``@satisfies`` a link, and the ``@{ … @}`` region around it makes it a member of the group.
   * - ``UNIT_BMS_CONTACTOR_OPEN``
     - ``unit``
     - The definition in the ``.c`` file that implements the declaration, linked to it by ``implements``. It has no
       comment, so its title is its name.

``drive_coils`` creates nothing: it is undocumented, and no documented declaration pairs with it.

**See what is not implemented yet.** A documented declaration no definition implements has no incoming
``implements`` link, and every need carries tags that say what it is (:ref:`doxygen_needs_tags`), so a filter lists
them. The incoming links of a link type are the field ``<link type>_back`` (``implements_back``): Sphinx-Needs and
ubCode name it after the link type's key in ``[needs.links]``, whatever that table's ``incoming`` says, which is only
the label shown beside them (``implemented_by`` here is no field a filter can name):

.. code-block:: rst

   .. needtable::
      :filter: type == "dd" and "declaration" in tags and not implements_back
      :columns: id, title

Here every declaration is implemented, so this table of the example's design needs shows who implements each:

.. needtable::
   :filter: type == "dd"
   :columns: id, title, implements_back as "Implemented by"
   :style: table

The rest of this page goes through each part on its own; the keys are listed in :ref:`doxygen_needs_config`.

Which comments become needs
---------------------------

The switch :ref:`get_doxygen_needs` reads the Doxygen comments of these languages:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - ``comment_type``
     - Doxygen comments
   * - ``cpp`` (C and C++)
     - ``///``, ``//!``, ``/** */`` and ``/*! */``, and their member forms ``///<``, ``//!<``, ``/**<``, ``/*!<``
   * - ``cs``
     - ``///`` and ``/** */``
   * - ``python``
     - a docstring whose first line starts with ``!`` (``"""!``), and a run of ``##`` comments (not ``###``)
   * - ``vhdl``
     - ``--!`` comments

Consecutive ``///`` lines are one comment, and so are consecutive ``//!`` lines; a ``////`` line or a plain ``//``
line ends them. A plain Python docstring is not read: Doxygen shows such a docstring as it is, without reading
commands in it.

What a comment becomes depends on what it documents:

- **A function, method, class, struct, union, enum, namespace, interface, …** -- the entity below the comment, or,
  for a member form (``///<``), the one before it on the same line -- gets a need. The entity is the one
  :ref:`attachment` names, the same a one-line need is attached to. Any other Doxygen comment after code on its line
  documents the entity after it, as Doxygen reads it: ``void a(void); /** @brief Doc of b. */`` documents ``b`` on the
  next line, and a comment after a class's or a namespace's ``{`` documents the first entity inside; a comment after a
  macro's value is the macro's, see below. A Python docstring
  is never such a comment: it documents its own function, class or module wherever it stands on its row, also on the
  ``def`` row itself (``def f(): """! @brief Doc of f."""``). A comment before
  a ``friend`` documents the function it declares or defines, named in its namespace, as Doxygen documents a friend;
  a friend class is no entity. Several comments on one entity are one need, and so is one entity documented in
  separate branches of a file's conditionals (the same name, kind and parameter types), each in a branch the other is
  not in: two branches of one ``#if`` … ``#elif`` … ``#else``, or branches of two different ``#if`` (lwIP's
  ``mem_init`` under ``#if MEM_LIBC_MALLOC`` and again under ``#if MEM_USE_POOLS``). The first comment makes the need,
  and the later ones' trace commands (their members' too) and ``@ingroup`` groups join it after its own; their text
  is not read, and a later one's ``@need_id`` that is not the first's is not read either and warns
  ``codelinks.doxygen_need_id``. An entity without a name (an anonymous enum given an ``@need_id``) is never one
  entity with another, in a branch or not. Two documentations of one entity in one branch, one deeper inside the
  other's branch, or one outside every conditional, collide (see :ref:`doxygen_needs_ids`).
- **A macro, a typedef, a variable** (C and C++) -- a documented ``#define`` (object-like or function-like), a
  ``typedef`` or ``using`` alias (a function-pointer typedef included), a global or namespace variable (an ``extern``
  declaration, a definition, a constant) -- gets a need of kind ``macro``, ``typedef`` or ``variable``. A macro is
  named by its name alone, the others by their namespaces too. ``typedef struct {…} status_t;`` (or ``union``,
  ``enum``) is one entity, the struct ``status_t``, named after the typedef. A type nested in a class is an entity of
  its own kind. A comment after a macro's value on its row is the macro's: a ``/**< … */`` there documents the macro,
  and any other (``#define C 30 /** Doc. */``) documents nothing. A ``//`` comment there is part of the value to the
  parser: the macro's declaration ends before it, and a ``///<`` or ``//!<`` there documents nothing and warns
  ``codelinks.doxygen_unattached``, so write ``/**<``. Nothing inside a function's body is documented this way.
- **A member** -- a data member of a struct, union or class (and a type alias in a class), an enumerator of an enum
  -- gets no need of its own: when its parent is documented, the parent's need lists it (see
  :ref:`doxygen_needs_body`), and a trace command in the member's comment becomes a link of the parent's need. A
  member's comment holding ``@ingroup`` or ``@need_id``, or one whose parent is not documented, makes no need, and
  warns ``codelinks.doxygen_unattached`` when it holds a trace, group or ID command.
- **A file**: a comment with ``@file`` (or, in Python, ``@package``), and a Python module's ``"""!`` docstring, get a
  need for the file. Only a body's first statement is a docstring: a later ``"""!`` string documents nothing.
- **A group**: a comment with ``@defgroup``, ``@addtogroup`` or ``@weakgroup`` gets a group need, when ``groups`` is
  configured (see :ref:`doxygen_needs_groups`).
- **One comment holding several of these** (``@file``, a group command, or a structural command such as ``@class``)
  is read as one comment per command: each runs from its command to the next one, so the text, ``@ingroup`` and trace
  commands after ``@defgroup ip4 IPv4`` belong to ``ip4``, and the text before the first command belongs to the first.
  lwIP writes ``@file`` and several ``@defgroup`` in one comment; each becomes its own need, and a group is never a
  member of itself.
- **Nothing else.** A comment above a forward declaration (``struct x;``), an anonymous enum (without
  ``@need_id``), a VHDL port, signal or process, a Python or C# variable, a member-group comment (``@name``), and a
  comment holding only ``@{`` or ``@}`` get no need. Such a comment that holds a trace, group or ID command warns
  ``codelinks.doxygen_unattached``, since those commands are then lost.
- **A comment before code that could not be parsed**, or inside a declaration the parser could not read, makes no
  need and warns ``codelinks.doxygen_unparsed``, whatever it holds: a K&R definition in a ``.c`` file (read with the
  C++ grammar), a struct whose fields are macros without ``;``, a variable declared with macros
  (``PRIVILEGED_DATA STATIC List_t x;``). Conditional code that breaks the parse is read again first (see
  :ref:`doxygen_needs_recovery`): this warning is for what stays unread.
- **A structural command** decides what its comment documents. ``@class``, ``@struct``, ``@union``, ``@enum``,
  ``@namespace``, ``@interface``, ``@def``, ``@typedef`` or ``@var`` naming the entity below the comment
  (``/** @class Foo */`` directly above ``class Foo``) is read as a comment on that entity. Any other structural
  command -- one naming another entity (``@class Other``), ``@fn`` (even above its own function), and ``@page``,
  ``@example``, ``@concept``, ``@property``, ``@module``, ``@requirement`` and the like -- makes the comment, from its
  first line or the section command before it, document nothing, even right above an entity, and warns
  ``codelinks.doxygen_unsupported_block`` ("documents an entity named elsewhere"): that entity gets no need, and its
  members are listed nowhere. nlohmann/json's ``iter_impl`` loses its need so, through a line of prose,
  ``@requirement The class satisfies the following concept requirements:``. Write the comment above the entity
  without the command; for prose, write a heading (``@par Requirements``) or escape the command
  (``\@requirement``).

.. important::

   With the switch on, a one-line need written inside a Doxygen comment is no longer read: its lines are Doxygen
   commands, and nothing tells ``@param a, b`` from a marker. While one-line needs are on, each line that would have
   been one (and does not start with a command) warns ``codelinks.doxygen_oneline_ignored`` at its line, so none is
   lost silently. Move such a marker to a plain comment; a plain comment keeps its one-line needs. Need-ID references are still read everywhere, Doxygen comments included. With the switch
   off, Doxygen comments are read by the one-line parser like any comment, so the start sequence matters where
   Doxygen comments and one-line needs live in the same files (see :ref:`doxygen_needs_trace`).

.. _doxygen_needs_skip:

Leaving comments out: ``skip``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A rule with ``skip = true`` makes no need of the comments it selects. Almost every real header starts with a
``@file`` comment, which would otherwise be a need of ``type`` that nothing implements, and so a row of the
not-implemented list below:

.. code-block:: toml

   [codelinks.projects.firmware.analyse.doxygen_needs]
   type = "dd"
   rules = [{ kinds = ["file"], skip = true }, { files = ["src/"], type = "unit" }]

The first rule that matches a comment decides, whether it types or skips, and a rule without ``files`` selects every
file (without ``kinds``, every kind). So a catch-all ``{ skip = true }`` after the rules that type keeps only what
they select. Only functions:

.. code-block:: toml

   rules = [{ kinds = ["function"], type = "dd" }, { skip = true }]

The data entities -- macros, typedefs and variables -- are kinds like any other, so a project that wants functions
and types as needs but not its macros skips them, or gives them a type of their own:

.. code-block:: toml

   rules = [{ kinds = ["macro"], skip = true }, { kinds = ["typedef", "variable"], type = "ddata" }]

A skipped comment is still a Doxygen comment: the one-line parser does not read it, its ``@{`` and ``@}`` still
shape the group regions, and its warnings (``codelinks.doxygen_empty_trace`` and the others) are still given. But for
the needs it is as if it were a plain comment:

- it makes no need, and its trace commands and ``@ingroup`` make no link; a trace command that is also a reference
  marker still writes its URL into the referenced need (the soft link, :ref:`doxygen_needs_trace`);
- a definition that implements only skipped declarations gets no implementation need, as if they were undocumented;
- a skipped comment on a definition documents nothing: a definition that implements a documented declaration still
  gets its implementation need, with the title, content and links of an undocumented one (only a rule that names the
  kind ``implementation`` skips that need, :ref:`doxygen_needs_implementation`).

A rule selects a group's need only when its ``kinds`` names ``group`` (:ref:`doxygen_needs_group_types`), and an
implementation need only when it names ``implementation``, so a catch-all ``{ skip = true }`` leaves both alone;
``{ kinds = ["group"], skip = true }`` makes no group need, as leaving ``groups`` out does. A skipping rule gives no
``type``, ``id_template`` or ``fields``; one that does is a configuration error.

.. _doxygen_needs_group_types:

Need types from groups
~~~~~~~~~~~~~~~~~~~~~~

The Doxygen groups of a project usually say what its parts are: a ``drivers`` group, a ``hal`` group, an
``app`` group. A rule's ``groups`` gives each part's needs their own type, with no new marker in the code:

.. code-block:: toml

   [codelinks.projects.firmware.analyse.doxygen_needs]
   type = "dd"
   rules = [
       { groups = ["drivers"], type = "driver_dd" },
       { kinds = ["group"], groups = ["drivers"], type = "driver_module" },
   ]

   [codelinks.projects.firmware.analyse.doxygen_needs.groups]
   type = "swgroup"
   link = "member_of"

- **A comment** is selected when its entity (or file) is a member of a listed group -- by its ``@ingroup``, else by
  the ``@{ … @}`` region it stands in, exactly the membership its ``member_of`` link shows -- or of a group nested in
  one at any depth: with ``@defgroup adc ADC`` ``@ingroup drivers``, a function in ``adc`` is a ``driver_dd`` too.
- **A group's own need** is selected only by a rule whose ``kinds`` names ``group``: the group of that name, and every
  group nested in it, become ``driver_module`` needs here; the other groups keep ``groups.type``, which stays the
  default for every group need (a rule that leaves out ``type`` or ``id_template`` falls back to ``groups``', not to
  the table's). The ``files`` of such a rule are matched against the file of the comment the group need is made from,
  and its ``id_template`` takes ``{prefix}`` and ``{name}``, as ``groups.id_template`` does.
- **Skipping a group**: ``{ kinds = ["group"], groups = ["internal"], skip = true }`` makes no need of ``internal`` and
  of the groups nested in it, and the membership links to them are left out (a member keeps its links to its other
  groups); its members still belong to it for the rules after it.
- **Every rule decides alone, in order.** The first rule whose ``files``, ``kinds`` and ``groups`` all match a comment
  (or a group) decides, as for any rule, so put the narrower group first. A rule's ``groups`` also works without
  ``groups`` configured: membership is the comments', and ``groups`` only decides whether groups become needs.
- **A misspelt group name** selects nothing, and so would change types and IDs without a word: a name of a rule's
  ``groups`` that no comment of the project defines (``@defgroup``, ``@addtogroup``, ``@weakgroup``) or names in an
  ``@ingroup`` warns ``codelinks.doxygen_group_unmatched`` once per build, naming the key, the name and a group at
  most two edits away, a swap of two adjacent characters being one (``bms_superviser``: did you mean
  ``bms_supervisor``?).

A need's type never decides membership: the groups come from the comments' names, and the types, prefixes and IDs are
derived after them, so nothing here depends on itself.

.. _doxygen_needs_tags:

What a need is: tags
~~~~~~~~~~~~~~~~~~~~

Every need made from the comments carries tags that say what it is, so a filter can tell a function from a file or a
group without a type of its own for each:

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Need
     - ``tags``
   * - A documented function, method, constructor, destructor or operator without a body (a prototype)
     - its kind, ``declaration`` (``["function", "declaration"]``)
   * - The same with a body (a ``static inline`` header function, a method defined in its class, a ``.c``
       function's own comment)
     - its kind, ``definition``
   * - Any other entity (a class, a struct, an enum, a namespace, a macro, a typedef, a variable, …)
     - its kind (``["class"]``, ``["macro"]``)
   * - A file, a group
     - ``["file"]``, ``["group"]``
   * - An implementation need
     - its definition's kind, ``definition``, ``implementation``

The kinds are the words of a rule's ``kinds``. So ``type == "dd" and "declaration" in tags and not implements_back``
lists the declarations nothing implements, and no ``@file`` comment, struct, macro or inline function among them.
The tags are the need's ``tags``: a project's ``tags`` default does not apply to a need that carries them, and a
project that constrains ``tags`` to its own words (``[needs.fields.tags.schema.items] enum``) gets a schema violation
for each such need until it allows them. ``tags = false`` in ``[analyse.doxygen_needs]`` creates the needs without
them, so both apply as to any need. Tags of your own come from a ``fields`` table's ``tags`` (below): they are added
after the kind tags, also with ``tags = false``.

.. _doxygen_needs_fields:

Fields: ASIL and the like
~~~~~~~~~~~~~~~~~~~~~~~~~

A need type says what a need is; a property such as its safety integrity level is a field. ``fields`` tables give the
needs made from the comments fields, as text, without a need type for each value:

.. code-block:: toml
   :caption: docs/ubproject.toml

   [needs.fields.asil]
   description = "ASIL of the element"
   schema = { type = "string", enum = ["QM", "A", "B", "C", "D"] }

   [codelinks.projects.firmware.analyse.doxygen_needs]
   type = "dd"
   fields = { asil = "QM", status = "draft" }
   rules = [
       { groups = ["bms_supervisor"], fields = { asil = "D", tags = "safety" } },
       { kinds = ["implementation"], groups = ["bms_supervisor"], fields = { asil = "D" } },
   ]

   [codelinks.projects.firmware.analyse.doxygen_needs.implementation]
   type = "unit"
   link = "implements"
   fields = { asil = "QM" }

Every design need is ``asil = "QM"`` and ``status = "draft"``; those of the ``bms_supervisor`` group (and of the groups
nested in it) are ``asil = "D"`` and tagged ``safety``, and so are the units that implement them, so
``asil == "D"`` lists the safety-relevant design and code alike, with no second need type to name in every filter.

- **Which table.** ``fields`` of ``[analyse.doxygen_needs]`` reaches every need made from a comment (entities and
  files), ``groups.fields`` every group need, ``implementation.fields`` every implementation need. The first rule that
  selects a need (the rule that gives its type) merges its own ``fields`` over that table key by key: a key it gives
  replaces the table's value, the others stay.
- **Which fields.** ``status`` and ``tags``, and any field the needs configuration declares (``[needs.fields]``, or a
  ``needs_extra_options`` entry) as text: with no schema ``type``, or ``type = "string"``. ``id``, ``title``, ``type``
  and ``content`` come from the comment, the name and the table, so a ``fields`` table that sets one is a
  configuration error. A link type is no field (links come from trace commands), and a field the needs configuration
  does not declare, or declares as a number, a boolean or a list, is warned about at configuration time
  (``codelinks.config``) and left out; the needs are made without it.
- **Values are text, as written**: never read for a dynamic function or a variant. The field's other schema rules
  (``enum``, ``pattern``) are checked as for any need, by the schema validation of the needs.
- **Tags** are text too: ``tags = "safety, asil_d"`` (split at ``,`` and ``;``) adds those tags after the kind tags,
  each once; a rule's ``tags`` replaces the table's, as any key does.

.. _doxygen_needs_ids:

IDs and titles
~~~~~~~~~~~~~~

A need's ID is ``id_template``, by default ``{prefix}{name}``: the need type's ``prefix``, then the entity's qualified
name, in upper case (``id_case``). Everything that is not an ASCII letter or digit becomes one ``_``, and operators
are spelled out:

.. list-table::
   :header-rows: 1
   :widths: 55 45

   * - Documented (prefix ``DD_``)
     - IDs
   * - ``ns::Widget::draw``
     - ``DD_NS_WIDGET_DRAW``
   * - ``Vec::operator==`` and ``Vec::operator!=``
     - ``DD_VEC_OPERATOR_EQ_EQ``, ``DD_VEC_OPERATOR_NOT_EQ``
   * - ``void f();`` and ``void f(int);`` in one header
     - ``DD_F``, ``DD_F__INT``
   * - ``Widget::Widget()`` and ``Widget::~Widget()``
     - ``DD_WIDGET_WIDGET``, ``DD_WIDGET_WIDGET_DTOR``
   * - ``put(int)`` and ``put(int*)``
     - ``DD_PUT__INT``, ``DD_PUT__INT_PTR``
   * - ``clamp`` in ``x/util.h`` and in ``y/util.h``
     - ``DD_CLAMP__X``, ``DD_CLAMP__Y``
   * - ``static void init(void)`` documented in ``a.c`` (prefix ``UNIT_``)
     - ``UNIT_INIT__A``, whether or not another file has one

- **A destructor** is spelled with ``_dtor`` after its name (``Motor::~Motor`` gives ``DD_MOTOR_MOTOR_DTOR``), so it
  never reads as its constructor; its implementation need's ID too.
- **Names that collide are told apart** by ``__`` and what differs between them, tried in this order: the file, the
  parameter types, the parameter types with ``*``, ``&`` and ``&&`` spelled ``ptr``, ``ref`` and ``rref`` (so
  ``put(int)`` and ``put(int*)`` part), the kind (``function``, ``method``, ``constructor``, ``file``, ``group``, …; an
  implementation need's is its definition's), the file's extension, its directory (``DD_F__INT``: the file did not tell
  the two apart, the parameter types did). The steps go on for the needs still equal, and an ID a step makes that
  another need holds climbs the steps again with it. C# overloads part by their parameter types too. A ``static``
  function (or one in an unnamed namespace) always carries its file, since its name is unique only there, and keeps
  that ID when an ID the steps make meets it: the other need climbs on (two such IDs that meet each other climb
  together). A file need's name is its path; a group need's its group's name.
- **What cannot be told apart is not created.** Two needs whose IDs still collide -- two Python or VHDL entities of
  one name in one file, which have no parameter types to tell them apart, or ``Reset`` and ``reset`` in upper case --
  are both left out, and each warns
  ``codelinks.doxygen_duplicate_id`` at its comment, naming the first five sites of the ID and counting the rest; the
  implementation and membership links to them are dropped, so that warning is the only message. Give each one
  ``@need_id`` (below).
- **Short names.** Sphinx-Needs checks every ID against ``needs_id_regex``, by default ``^[A-Z0-9_]{5,}``: at
  least five characters. ``void f();`` with the prefix ``DD_`` gives ``DD_F``, four characters, so the need is refused
  with Sphinx-Needs' ``invalid_id`` reason (``codelinks.doxygen_need``). The IDs on this page assume a laxer
  ``needs_id_regex``; give short names a longer prefix or ``id_template``, or ``@need_id``.
- **Templates.** ``id_template`` takes ``{prefix}``, ``{name}``, ``{file}`` (the file's name without its extension)
  and ``{path}`` (its path below ``src_dir``); write another prefix as the template's own text:
  ``id_template = "SWDD_{name}"``. A rule can give some files another template (see :ref:`doxygen_needs_config`).
- **When an ID changes.** A derived ID changes when the entity is renamed or moves to another class or namespace, when
  its file is renamed and the ID uses the file, and when another entity with the same name appears or goes (adding
  ``f(double)`` beside a lone ``f(int)`` renames ``DD_F`` to ``DD_F__INT``). Adding, removing or reordering other
  entities changes no ID. A derived ID also follows how the code is read, so a version of codelinks that reads code
  better can rename it: a method once read as a function of its namespace and then named in its class turns
  ``DD_START`` into ``DD_MBED_TIMERBASE_START``. Pin every need that you link to by hand with ``@need_id``.

The title is, in this order, the first that is not empty: a group's title (``@defgroup name Title``); the first
``@brief`` (or ``@short``); the first sentence of the comment's first paragraph; the entity's qualified name (a file
need's file name, a group's name). It is plain text: ``@c x`` gives ``x``, and it is never evaluated, so a C++
attribute in a brief (``[[nodiscard]]``) stays as written instead of being read as a dynamic function. A
``@copydoc``, ``@copybrief`` or ``@copydetails`` ends the brief, so it never reaches the title (below).

.. _doxygen_needs_need_id:

Pinning an ID: ``@need_id``
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``@need_id DD_CONTACTOR_OPEN`` (or ``@need_id{DD_CONTACTOR_OPEN}``) gives the comment's need that ID, as written,
whatever the entity's name and whatever other needs appear. It takes one ID; a missing one, a second word, or a second
``@need_id`` warns ``codelinks.doxygen_need_id``. On a group's comment it pins the group need's ID, on a documented
definition the implementation need's.

A project that also runs Doxygen declares the command as an alias that expands to nothing,
``ALIASES += "need_id{1}="``, and writes ``@need_id{DD_X}``. ``\requirement`` is not used for this: in Doxygen it
defines a requirement of its own.

.. _doxygen_needs_body:

The content
~~~~~~~~~~~

A need's content starts with the entity's declaration as a code block in the file's language (``c`` for a ``.c``
file, ``cpp`` for every other C or C++ file, headers included), unless ``declaration = false``. The declaration is one
line, without the comments written inside it (a parameter's ``// mode`` comment included); a VHDL entity's stops before
its ``is`` (``entity motor``). An object-like macro's declaration is its whole definition, value included
(``#define LIMIT 10``), a function-like macro's stops after its parameters (``#define MAX(a, b)``: the replacement is
its body); a typedef's or a variable's is the whole declaration, every braced body in it written ``{ ... }``
(``typedef struct { ... } status_t;``, ``const int table[] = { ... };``). Then comes the comment, converted to
reStructuredText. Prose is escaped, so ``*ptr``,
``buffer_size_`` and ``|x|`` stay text. A code block's tabs become spaces, to stops every 8 columns, and a ``///`` line
ending in ``\`` (a macro in an example) keeps the next line as a line of its own. The conversion is a reference, not
something to learn:

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Doxygen
     - reStructuredText
   * - Prose, ``@details``
     - A paragraph
   * - The first ``@brief``, ``@short``
     - The title, not in the content
   * - ``@param[in] a,b text``
     - An item under the rubric *Parameters*: the names as literals, ``(in)``, then the text
   * - ``@tparam``, ``@retval``, ``@throw`` / ``@throws`` / ``@exception``
     - Items under *Template parameters*, *Return values*, *Exceptions*
   * - ``@return``, ``@returns``, ``@result``
     - The rubric *Returns*, then the paragraph
   * - ``@see``, ``@sa``
     - ``.. seealso::``
   * - ``@note``, ``@warning``, ``@attention``, ``@important``
     - The admonition of that name
   * - ``@remark``, ``@pre``, ``@post``, ``@invariant``, ``@since``, ``@deprecated``, ``@todo``, ``@bug``, ``@test``
     - An admonition titled Remark, Precondition, Postcondition, Invariant, Since, Deprecated, To do, Bug, Test
   * - ``@par Title``
     - The rubric *Title*, then the paragraph
   * - ``@author``, ``@version``, ``@date``, ``@copyright``
     - A field
   * - ``-``, ``*``, ``+``, ``-#``, ``1.`` list items, ``@li``, ``@arg``
     - A list, one level; a list right after a parameter, template parameter, return value or exception (blank lines
       between them do not count) is that item's list, written inside its description
   * - ``@copydoc``, ``@copybrief``, ``@copydetails`` *name*
     - ``.. seealso::`` holding *name* as a literal; nothing is copied, and the text after it on its line starts a new
       paragraph
   * - ``@code{.py} … @endcode``, Markdown fences
     - ``.. code-block::`` in the language the extension or fence names, else the file's
   * - ``@verbatim … @endverbatim``; ``@dot``, ``@msc``, ``@startuml``, ``@mermaid``
     - A literal block
   * - ``@verbatim embed:rst … @endverbatim``
     - The lines as reStructuredText, as Breathe reads them: the one way to write reStructuredText in a comment
   * - ``@f$ x @f$``, ``@f[ … @f]``
     - ``:math:`` and ``.. math::``
   * - ``@c``, ``@p``, a code span; ``@a``, ``@e``, ``@em``; ``@b``
     - An inline literal; emphasis; strong
   * - ``@ref name "text"``, ``@link target text @endlink``
     - The text, or for ``@ref name`` alone the name as a literal (no link)
   * - ``@internal``, ``@cond``, ``@htmlonly`` and the other ``*only`` commands
     - Left out, as Doxygen does by default
   * - ``@if``, ``@ifnot``, ``@elseif``, ``@else``, ``@endif``
     - The commands left out, every branch kept
   * - C# ``<param name="x">``, ``<typeparam>``, ``<returns>``, ``<exception cref="E">``
     - As ``@param x``, ``@tparam``, ``@return``, ``@throws E``
   * - C# ``<remarks>``, ``<example>``; ``<code>``
     - A paragraph; a code block
   * - C# ``<c>``, ``<see cref="X"/>``, ``<seealso cref="X"/>``, ``<see langword="null"/>``, ``<paramref name="x"/>``,
       ``<typeparamref name="T"/>``
     - An inline literal of the text, or of the attribute's value
   * - Any other C# XML tag (``<summary>``, ``<para>``, ``<list>``, …)
     - Left out, its text kept: the summary is the paragraph whose first sentence is the title

**Members.** A documented struct's, union's or class's need ends with its documented data members (and type
aliases) under the rubric *Members*, an enum's with its documented enumerators under *Enumerators*, in source order:
each an item with the member's declaration as a literal (``uint16_t max_rpm``, ``MS_RUN = 2``), then the first sentence
or ``@brief`` of its comment, and the rest of its comment indented below it. The rubric is named after the documented
parent itself: a struct that lists the enumerators of an anonymous enum inside it still lists them under *Members*.
Whether written before the member or after it on its line (``///<``), both comments of one member are one item. A
member comment on the row of its parent's head (``enum colour { RED, ///< Red.``, ``struct point { int x; ///< X.``)
documents the member before it on that row, never the parent. A ``///<`` or ``//!<`` comment after a
member (or after a field, a macro or a function declaration) goes on in the comments right below it that stand alone
on their rows and start with the same marker, one per row; a blank row, another marker or code ends it. A member of an
anonymous struct or union is listed in the nearest documented struct, union or class around it, by the path of the
named members it lies in (``b.ISR``). Undocumented members, methods and nested types are not listed (a method and a
nested type are needs of their own).

Any other Doxygen command is written as a literal, ``@x``, and the rest of its line as text; a name Doxygen does not
know (``@frobnicate``) is text. An unknown name of at least four characters that resembles a trace command -- at most
two edits from it, or sharing its first five characters, such as ``@satisfy`` for ``satisfies`` -- is text too, but
warns ``codelinks.doxygen_unknown_command``, naming the command it resembles. An edit is a character inserted,
deleted or replaced, or two adjacent characters swapped (``@stasifies`` is two edits from ``satisfies``); every
did-you-mean of Doxygen needs counts edits this way. A code or verbatim region without its
end command runs to the end of the comment and warns ``codelinks.doxygen_unterminated``.

.. _doxygen_needs_groups:

Groups
------

With ``groups`` configured, each Doxygen group is a need of ``groups.type``, and each member links to it with
``groups.link`` (its incoming side lists the members on the group need):

- **The group need** is made from the group's first ``@defgroup``, else from its first ``@addtogroup`` or
  ``@weakgroup``, in the order of the files' paths: its title and ``@need_id`` are that comment's, its content is every
  comment's text, its trace links are every comment's. A second ``@defgroup`` of the same name warns
  ``codelinks.doxygen_duplicate_group`` and adds its text to the group. Of every later comment only the body is
  added: its own title (its command's, else its ``@brief`` or first sentence) is not part of the group need.
- **Members.** An entity, a file or a group belongs to the groups its ``@ingroup`` names, else to the group whose
  region it stands in: a region runs from a ``@{`` in the group's own comment (or the first ``@{`` after a group
  comment without one) to its ``@}``, in the same file, in a Doxygen comment or a plain ``//@{`` / ``/*@}*/``.
  Regions nest. A ``@name`` comment's ``@{`` opens a member group, which is no group need. A ``@}`` that closes no
  region, or a ``@{`` left open at the end of the file, warns ``codelinks.doxygen_region``.
- **A group no comment of the project defines** is still linked, to the ID ``groups.id_template`` gives its name; the
  group may be defined in another project or by hand, and if no need has that ID, Sphinx-Needs reports the dead link.

Without ``groups``, groups make no needs and members no links.

.. _doxygen_needs_scope_link:

Classes and their members: ``scope_link``
-----------------------------------------

A class need lists its documented data members in its content, but its methods and nested types are needs of their
own. ``scope_link`` names a link type from each of them to the need of the nearest documented class, struct, union or
interface around its entity, so the class need shows its members' needs through the back link:

.. code-block:: toml

   [needs.links.member_of_class]
   outgoing = "member of class"
   incoming = "class members"

   [codelinks.projects.firmware.analyse.doxygen_needs]
   type = "dd"
   scope_link = "member_of_class"

- The class is found by name: the entity's qualified name less its own last part, then less the next, and so on, in
  the same language, so a method documented where it is defined (``double geo::Shape::area() const {…}`` in a
  ``.cpp``) links to the class need its header makes.
- A nested class links to the class around it, and its methods to it; a method of an undocumented nested class links
  to the next documented class around it.
- Only the needs of documented entities link: an implementation need links to its declaration
  (``implementation.link``), a file or group need to nothing, and a namespace is never linked to.
- A class name two needs share (their IDs collide) is linked to by neither.
- Unset (the default), no need gets such a link. A link type ``[needs.links]`` does not declare is warned about at
  configuration time (``codelinks.config``), and the links are left out. C, C++, C# and Python alike.

.. _doxygen_needs_trace:

Trace commands, and the soft link
---------------------------------

``trace_commands`` names the commands whose IDs become links: ``"satisfies"`` reads ``@satisfies REQ_1`` (or
``\satisfies REQ_1``) as a ``satisfies`` link of the comment's need, and ``{ command = "verifies", link = "tests" }``
reads ``@verifies`` as a ``tests`` link. The IDs are read as a reference marker's are (:ref:`need_id_lists`):
``@satisfies [REQ_1, REQ_2]``, ``@satisfies REQ_1 (short description)`` and ``@satisfies{REQ_1}``, and a list left
open in brackets continues on the next lines, up to its ``]``. After the ``]`` that closes a list in brackets, the rest
of the row is text, on the command's row as on a later one: ``@satisfies [REQ_1] for the fast path`` links ``REQ_1``
and keeps ``for the fast path`` as text. Brackets do not nest: the first ``]`` closes the list, but not one inside a
parenthesised description. Text that follows a list on its row -- after its ``]``, after a brace list's ``}``, or a
command word that ends it -- starts a new paragraph of the content: it never joins the title or the ``@brief``
(``@brief Stops it. @satisfies [REQ_1] at once`` is titled "Stops it").

.. code-block:: c

   /**
    * @brief Stop the motor at once.
    * @satisfies [REQ_STOP,
    *             REQ_STOP_TIME]
    */
   void motor_stop(void);

A list ends before a word that starts with ``@`` or ``\``, inside brackets too: such a word is a command, never an
ID, so a mistyped second command (``@satisfies REQ_1 @satisfy REQ_2``) is read as one and warned
(``codelinks.doxygen_unknown_command``), not swallowed as the ID ``@satisfy``. Only the brace form keeps such words as
IDs (``@satisfies{REQ_1,@x}``); a sigil inside a word (``user@host``) or a parenthesised description starts no word. A
list missing its ``]`` ends before the next blank line, before the next line that starts with a command, or before
such a word, and warns ``codelinks.doxygen_unclosed_list`` at its command, so the text after it stays text. A trace
command with no ID warns ``codelinks.doxygen_empty_trace``. A link type that ``[needs.links]`` does not declare is
warned about at configuration time, and its links are left out of the needs.

**The soft link stays selectable.** Without Doxygen needs, the same command can be a :ref:`reference marker
<need_id_refs_in_build>`: the referenced need gets the comment's URL in a field, and no need is created on the code
side. The two switches are independent, so a project chooses either, or both:

.. list-table::
   :header-rows: 1
   :widths: 22 38 40

   * - ``get_doxygen_needs``
     - ``get_need_id_refs`` with the command among ``need_id_refs.markers``
     - What ``@satisfies REQ_1`` does
   * - off
     - on
     - The soft link: the comment's URL in ``REQ_1``'s reference field
   * - off
     - off
     - Nothing
   * - on
     - off
     - A ``satisfies`` link from the comment's need to ``REQ_1``
   * - on
     - on
     - Both: the typed link, and the URL in ``REQ_1``'s field

The reference marker needs URL generation on, as every reference does (see :ref:`codelinks_doxygen`).

**The soft link alone, and one-line needs.** With ``get_doxygen_needs`` off, Doxygen comments are read by the
one-line parser like any comment, and with the default start sequence ``@`` a Doxygen line that holds a comma
(``@param[in] t Time, in ms.``) is read as a one-line need, malformed, and warned ``codelinks.oneline``. A project
that writes no one-line needs sets :ref:`get_oneline_needs <get_oneline_needs>` to ``false``, and no comment is read
for them; one that writes them in the same files gives them a start sequence no Doxygen command starts with
(``start_sequence = "@@"``). With ``get_doxygen_needs`` on, a Doxygen comment is never read for one-line needs.

.. _doxygen_needs_implementation:

Implementation needs, and what is not implemented yet
-----------------------------------------------------

With ``implementation`` configured, in a ``cpp`` project, each function definition in ``implementation.files`` that
implements documented declarations gets a need of ``implementation.type``, which links to each of their needs with
``implementation.link``:

- **Pairing.** A documented declaration (of a function, method, constructor, destructor or operator, with no body)
  is implemented by the definitions of its qualified name with the same parameter types; when there are none, by
  those where either side's parameter types are unknown; and when some of those are in the declaration's own file, by
  those only. In a ``.c`` file parameter types are not compared, since C has no overloads. A ``static`` definition
  implements only declarations in its own file. The definitions of one name and parameter types in one file -- the
  branches of a conditional -- are one definition, at the first. A defaulted or deleted definition outside its class
  (``Inverter::~Inverter() = default;``) is a definition too, and a documented ``friend`` declaration is a documented
  declaration of the function in its namespace.
- **The need** is the definition's: its ID is ``implementation.id_template``, its title ``implementation.title``
  (``{name}``, ``{file}`` or ``{title}``, the first declaration's title), its content the definition's head as a code
  block, its site the definition's line, its fields ``implementation.fields`` (:ref:`doxygen_needs_fields`). A
  documented definition gives the need its comment's title, text, trace links and groups, and its ``@need_id``; that
  comment makes no need of its own. A documented definition that implements no documented declaration is an ordinary
  entity need.
- **Rules for implementation needs.** Only a rule whose ``kinds`` names ``implementation`` selects an implementation
  need, so no rule without ``kinds`` changes one. Its ``files`` match the definition's file, its ``groups`` every group
  of a declaration the definition implements (nested groups included); its ``type``, ``id_template`` (with the
  placeholders of ``implementation.id_template``) and ``fields`` replace ``implementation``'s, and with ``skip = true``
  the definition makes no need at all, its own comment included (its declarations are then not implemented). So the
  units of safety-relevant design get a type of their own:
  ``{ kinds = ["implementation"], groups = ["bms_supervisor"], type = "safety_unit" }``.
- **Not implemented yet.** A documented declaration that no definition implements has no incoming link:
  ``type == "dd" and "declaration" in tags and not implements_back`` lists them (``implements_back`` is the incoming
  side of a link type named ``implements``: the field is always the link type's key and ``_back``, whatever its
  ``incoming`` label), in a ``needtable`` or any filter. ``"declaration" in tags``
  (:ref:`doxygen_needs_tags`) keeps a ``@file`` comment, a struct or an inline header function, which nothing
  implements either, out of the list; with ``tags = false``, skip what you do not want listed
  (:ref:`doxygen_needs_skip`).
- **Coverage follows trace commands, not needs.** ubCode's coverage report credits a function for the trace commands
  of its documentation (a skipped comment's give none, but for its soft link), never for its need, so a function
  whose comment holds no trace command is not traced even when it has a need, and an implementation need adds
  nothing.

Pairing reads the code as written, without a compiler, so it trusts three things, each of which can fail:

- the qualified name: after ``using namespace ns;``, ``C::m`` is not ``ns::C::m``, and a namespace opened by a macro of
  another header is not seen;
- the parameter types as written: ``f(size_t)`` and ``f(unsigned long)`` do not pair, since typedefs are not resolved,
  and neither do types qualified otherwise in the declaration than in the definition: ``_lookup(SPIName)`` declared in
  ``class SPI`` and ``SPI::_lookup(SPI::SPIName)`` defined, or ``attach(std::chrono::microseconds)`` and
  ``attach(microseconds)`` after a ``using``. No warning says so, and the declaration reads as not implemented: spell
  the types alike in both;
- every branch of every ``#if``: a definition the preprocessor would skip still implements, under ``[preprocessor]``
  too.

``implementation.files`` defaults to every file. Definitions are read only while ``implementation`` is configured, and
only in those files, files without comments included.

Which directive creates which need
----------------------------------

The needs are planned from the whole project at once -- every file its ``source_discover`` finds, as a ``src-trace``
without ``:file:`` or ``:directory:`` would find them -- so an ID, a pairing and a group's members never depend on how
the directives slice the project. Each ``src-trace`` of the project then creates the planned needs whose file it
discovers itself:

- an entity or file need belongs to the file of its comment, a group need to the file of the comment it is made from,
  and an implementation need to the file of its definition;
- a header traced by one directive and its source by another, as in ``design.rst`` (``:directory: include``) and
  ``units.rst`` (``:directory: src``), give each page its own needs, linked to each other;
- a need may link to a need no directive creates -- a ``.c`` file traced without its header leaves its implementation
  needs' links dead -- and Sphinx-Needs reports a dead link as for any link;
- two directives that discover the same file create its needs once: the document read first keeps them, and the other
  warns ``codelinks.duplicate_need`` for each, as for one-line needs. When the first goes or stops tracing the file,
  the other is read again and creates them;
- a ``:file:`` is traced as written, but a file ``source_discover`` does not find -- one its ``exclude`` or
  ``include`` leaves out, a ``.gitignore`` ignores, or of another file type -- is no file of the project, so its
  comments make no Doxygen needs (its one-line needs and warnings are the directive's as before): the directive warns
  ``codelinks.doxygen_undiscovered`` once, naming the file and why.

**Incremental builds.** Since every directive of the project reads the whole project, every document holding one of
its directives records the project's files with their modification times and sizes: an edit, a new file or a deleted
file anywhere in the project reads all those documents again (an unchanged project reads none).
Turning ``get_doxygen_needs`` on or off, or changing its table, is a configuration change, which reads every document.

**Cost.** The project is analysed once per build to plan its needs. When the first of its directives read traces the
whole project, that directive's own analysis serves, so a project traced by one directive without ``:file:`` or
``:directory:`` is analysed once, as without Doxygen needs; otherwise planning costs one more analysis of the project.
Under ``-j N``, each process that reads a document of the project plans it once. The plan's warnings are reported once
per project in each build that reads a document holding one of its directives, after the reading.

.. _doxygen_needs_recovery:

Conditional code the parser cannot read
---------------------------------------

C and C++ code with ``#if`` in the middle of a construct -- braces opened in one ``#if`` and closed in another
(lwIP's ``udp_disconnect``), an ``#ifdef`` in a class head (mbed's ``DigitalIn``) or in a constructor's initializer
list (mbed's ``I2C``), ``extern "C" {`` opened and closed by two ``#ifdef __cplusplus`` -- is no C++ to the parser,
which reads every branch at once; whole classes and every function after them can be lost, or read in the wrong
scope. So is a declaration head with a macro in it -- an export macro between ``class`` and the name
(``class MYLIB_API Widget {…}``, also in a ``struct`` or ``union``), a macro alone on the line before a class head, a
call-like macro before a declaration (``DEPRECATED("use g") void f(void);``) -- which the parser reads as a function
definition or a statement; a decorator macro in a class body (``MBED_DEPRECATED_SINCE("…", "…")`` above a method); and
a macro the grammar cannot read in a function body (nlohmann/json's ``JSON_TRY`` / ``JSON_CATCH``), which can break
the class around it.

The ``#if`` lines are found as the compiler finds them: a ``#`` (or ``%:``) starts one only where nothing but blank
space, comments and ``\``-newlines stand before it on its line, never inside a comment, a string, a character literal
or a raw string, so a code example in a comment holds no ``#else``. The macros are read from the code as written --
never from how the parser happened to recover, nor from the length of names -- and an invocation of a namespace
macro the file defines itself (``NLOHMANN_JSON_NAMESPACE_BEGIN``) is a namespace, never such a macro:

- ``class``, ``struct`` or ``union`` (not after ``enum``), then two or more words that are no keyword, each with a
  parenthesised argument list or none, the last one without, then ``:``, ``final`` or a ``{`` that opens a class body
  (one holding a ``;``, an access label such as ``public:`` or a function body, not the values of
  ``struct S s {1, 2};``): every word but the last is a macro, the last is the name
  (``class MYLIB_API Widget : public Base {``, ``struct API ALIGNED(8) Point {``, ``class API Fin final {``);
- or a macro (a word that is no keyword, with or without arguments) that starts its line and ends before the line of a
  ``class``, comments between them allowed, the ``class`` followed by its name and ``:``, ``final`` or ``{``, or by
  macros as above. A macro line before ``struct`` or ``union`` is not such a head: in C it comes with macros in the
  body and after it (lwIP's ``PACK_STRUCT_BEGIN`` … ``} PACK_STRUCT_STRUCT;``) that no blanking turns into a struct;
- in a class body, a macro that starts its line: with an argument list that ends its line, before any member
  (``MBED_DEPRECATED_SINCE("6.0", "…")`` above ``int read_ms() const;``); alone on its line, before a keyword or such a
  macro (``JSON_HEDLEY_RETURNS_NON_NULL`` above ``static T* create();``); or followed by a ``:`` that ends its line, an
  access label (``JSON_PRIVATE_UNLESS_TESTED:``). A macro alone on its line before another word, or with a member
  comment on its line, is a member written as a macro (FreeRTOS' ``listFIRST_LIST_ITEM_INTEGRITY_CHECK_VALUE``), never
  such a macro.

Such a file is read again, in a copy that one configuration of the compiler would see:

- a file whose parse holds an error, or that has such a macro, gets a copy, and only the conditionals that touch an
  error change in it: a conditional whose lines hold one, or whose ``#if`` the parse read as a construct that holds
  one;
- each such conditional is read by one branch: the one with the most lines (the first of them on a tie), which holds
  the most code -- so ``#if EXTERNAL_HEADERS`` / ``#include …`` / ``#else`` / *the header* reads the header. A branch
  ``#if 0`` (or ``#elif 0``) opens is never read while the conditional has another branch, and the first branch
  ``#if 1`` (or ``#elif 1``) opens is always read; only the literal counts, the condition read without its comments
  (``#if 0 // old`` counts, ``#if (0)`` does not). Under :ref:`[preprocessor] <doxygen_needs_preprocessor>` it is the
  branch libclang compiled, when one of its comments shows which;
- the other branches and the ``#if``, ``#elif``, ``#else`` and ``#endif`` lines (a line continued with ``\`` too, a
  comment on it too) are left out, in place, and so is each macro above (with its arguments), and the inside of every
  function body -- a ``{`` that follows a ``)`` or a function's ``const``, ``volatile``, ``noexcept``, ``override``,
  ``final`` or ``mutable``, and is no class body -- which documents nothing. Every line and column stays where it is;
  an entity read in the copy has the copy's declaration, without the macros.

.. _doxygen_needs_recovery_reading:

**Which reading is taken.** Each comment of such a file is read twice: by the file's parse and by the copy's. When
the two document different things -- another qualified name, another kind, a member instead of an entity, another
member -- the copy's reading is taken when it is *sound*: the code it documents holds no parse error (a node the parser
only inserted, as in ``f(T x = {})``, does not count), and the copy's parse nests it in as many braces as the copy's
text has open there. The text's braces are its ``{`` and ``}`` outside comments, literals and ``#`` lines, an
invocation of the file's own namespace macro counting as the brace it opens or closes; the parse's are the namespace,
``extern "C"``, class, struct, union, enum and function bodies, compound statements and initializer lists around the
code. So a method that the file's parse reads as a function of the namespace, its class head split by an ``#ifdef``,
is named in its class (mbed's ``DigitalIn::is_connected``, the members of nlohmann/json's ``basic_json``), and members
that the file's parse reads as global variables are listed in their struct (lwIP's ``struct pbuf``, whose last member
is a macro without ``;``). A reading that the copy's error recovery makes up -- a struct read into the one before it --
is not sound, and the file's reading stays (lwIP's ``pbuf_rom``). Where the two readings agree, or the copy's is not
sound, a reading of the file whose code holds no error stays, and any other is read in the copy when the copy reads
it better (an entity beats nothing, an entity whose code holds no error beats one whose code holds one), and as before
otherwise. When the two readings document different things and neither is sound, the file's reading is kept and the
comment warns ``codelinks.doxygen_doubtful``, naming both.

The function definitions are read the same way, one per place a definition starts: the copy's where the file's holds
an error, or names another function and the copy's is sound; else the file's; and a definition only one of the two
reads is kept. So a ``.cpp`` file wrapped in an outer ``#if`` whose constructors hold an ``#if`` in their initializer
lists (mbed's ``I2C.cpp``) keeps every definition after them, named in its namespace, and each implements its
declaration.

Whatever still cannot be read keeps its ``codelinks.doxygen_unparsed`` warning: a comment in a head with macros whose
class the copy cannot read either (the member comments in its body too), a call-like macro followed by another macro
(``DEPRECATED("x") MYLIB_API void f(void);``), or a member written as a macro, for example.

One-line needs, references and multi-line needs are read from the file as before, and so are the group regions. A
branch that is left out of the copy is not lost: its comments and definitions are read from the file, as without the
copy.

.. _doxygen_needs_preprocessor:

Under ``[preprocessor]``
------------------------

With :ref:`[preprocessor] <preprocessor_config>`, the comments are read from the file as written, and only those of
the branches the preprocessor compiles become needs (see :ref:`preprocessor_doxygen`): a declaration documented in an
``#ifdef VARIANT_A`` branch and again in its ``#else`` branch has one need, the compiled branch's. Without
``[preprocessor]`` both are read, and the first branch's comment makes the one need of the entity they declare.
Definitions are read in every branch.

Languages
---------

The same commands are read in every language. In C#, XML documentation reads as the Doxygen commands that mean the
same (``<param>`` a parameter, ``<returns>`` the return value, ``<see cref="X"/>`` the literal ``X``, the content
table above), and any other tag is left out with its text kept, so ``/// <summary>Adds one pulse.</summary>`` is
titled "Adds one pulse". A C# member's parameter types are its signature, so documented overloads part by them.
``comment_type`` reads C# as ``cs`` or ``csharp``.
In Python, ``"""!`` and ``##`` comments are read, a module's ``"""!`` docstring documents the module (a file need), a
plain docstring is not read, and only a body's first statement is a docstring. In VHDL, ``--!`` comments document the design elements that have a kind (see
:ref:`attachment`): an entity, an architecture, a package, a function or procedure, a type, a component; a port, a
signal or a process has none, so a comment on one makes no need. Implementation needs exist only in C and C++, the only
languages that split a declaration from its definition. Macros, typedefs and variables, and the member lists, are C and
C++ only: a C# field or enum member, a Python module variable and a VHDL signal, constant or port make no need, and
their comments list nowhere.

.. _doxygen_needs_reference:

Reference: warnings and limits
------------------------------

**Warnings.** Every warning is ``codelinks.<code>``, so ``suppress_warnings = ["codelinks.doxygen_region"]`` silences
one kind. The extraction's are reported by each directive whose scope holds the file, at the comment's line, and lead
with their code:

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * - Code
     - Cause
     - Fix
   * - ``doxygen_unattached``
     - A comment holding a trace, group or ID command documents nothing that becomes a need (a forward declaration,
       a member of an undocumented class, struct, union or enum, a member's ``@ingroup`` or ``@need_id``, a comment
       inside a body
       or alone after a member, a VHDL port); a ``///<`` or ``//!<`` after a macro's value, which the parser reads as
       part of the value, whatever it holds
     - Move the commands to a comment of an entity, the file or a group
   * - ``doxygen_unparsed``
     - A comment documents nothing because the code right after it (for a ``///<``, the code before it on its line),
       or the declaration around it, could not be parsed, and the recovery copy did not help (a K&R definition in a
       ``.c`` file, macros where the grammar expects code outside a function body, a member written as a macro)
     - Move the comment above code that parses, or give the code a form the grammar reads
   * - ``doxygen_unsupported_block``
     - A structural command other than ``@class``, ``@struct``, ``@union``, ``@enum``, ``@namespace``, ``@interface``,
       ``@def``, ``@typedef`` or ``@var`` naming the entity below: one naming another entity, ``@fn``, or a command
       such as ``@requirement`` or ``@example`` used as prose. The comment documents nothing, even right above its
       entity, which gets no need and lists no members
     - Write the comment above the entity without the command; for prose, write ``@par Requirements`` or
       ``\@requirement``
   * - ``doxygen_empty_trace``
     - A trace command names no ID
     - Name the ID, or remove the command
   * - ``doxygen_need_id``
     - ``@need_id`` names no ID, more than one, or is given twice; or a later branch of an ``#if`` gives the entity
       another ID than the first branch, which is not read
     - Give one ID, once, in the first branch
   * - ``doxygen_group_name``
     - ``@defgroup``, ``@addtogroup``, ``@weakgroup`` or ``@ingroup`` names no group
     - Name the group
   * - ``doxygen_region``
     - A ``@}`` closes no region, or a ``@{`` is not closed in its file
     - Pair them in one file (under ``[preprocessor]``, in one branch)
   * - ``doxygen_unterminated``
     - ``@code``, ``@verbatim``, a fence or another region has no end in its comment
     - Add the end command
   * - ``doxygen_unclosed_list``
     - A trace command's list opened with ``[`` continues past its line without its ``]``; it ends before the next
       blank line, command, reference marker or word that starts with ``@`` or ``\``
     - Close the list
   * - ``doxygen_unknown_command``
     - An unknown command resembles a trace command (``@satisfy`` for ``satisfies``); it is read as text
     - Spell the trace command as configured
   * - ``doxygen_oneline_ignored``
     - With one-line needs on, a line of a Doxygen comment holds a one-line need, which is not read there
     - Move the marker to a plain comment
   * - ``doxygen_doubtful``
     - The file's parse and its recovery copy read the code after the comment as two different things, and neither
       reading is sound (:ref:`which reading is taken <doxygen_needs_recovery_reading>`): the file's reading is kept;
       the message names both
     - Fix the nearby construct the grammar cannot read, often a macro without ``;`` or a missing ``}`` a few lines
       above (lwIP's ``LWIP_PBUF_CUSTOM_DATA`` before ``};``); or pin the need with ``@need_id``, so its ID no
       longer depends on the reading

The plan's are reported once per project, after every document is read, at the comment's line:

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * - Code
     - Cause
     - Fix
   * - ``doxygen_duplicate_id``
     - Derived IDs that nothing tells apart, or a derived ID equal to a ``@need_id`` (the message counts both); those
       derived needs are not created, and the implementation and membership links to them are dropped
     - Give each derived one ``@need_id``
   * - ``doxygen_duplicate_group``
     - A second ``@defgroup`` of one name; its text is added to the group
     - Use ``@addtogroup`` for the later ones
   * - ``doxygen_glob_unmatched``
     - A ``rules[].files`` or ``implementation.files`` selects no file of the project; reported about the project's
       configuration, without a location
     - Fix the patterns (they are ``.gitignore`` lines below ``src_dir``)
   * - ``doxygen_group_unmatched``
     - A name of a rule's ``groups`` that no comment of the project defines or names in an ``@ingroup``, so the rule
       selects nothing by it; reported about the project's configuration, without a location, with the close group
       when there is one
     - Fix the name

Creating the needs, each directive reports:

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * - Code
     - Cause
     - Fix
   * - ``doxygen_unknown_type``
     - A need type ``[needs.types]`` does not declare; none of its needs is created, and the implementation and
       membership links to them are dropped. Once per directive and type, at the directive
     - Declare the type, or change the key that names it
   * - ``doxygen_need``
     - Sphinx-Needs refuses a need, an ID ``needs_id_regex`` rejects for example; the reason's type leads the message
     - Change the template, ``id_case``, or the ``@need_id``
   * - ``doxygen_markup``
     - The project parses no reStructuredText (MyST pages only), so the needs' content was parsed as the page's
       markup; once per directive, at the directive
     - Add ``.rst`` to ``source_suffix`` with the reStructuredText parser
   * - ``doxygen_undiscovered``
     - A ``:file:`` that ``source_discover`` does not find (excluded, ignored, another file type) makes no Doxygen
       needs; once per directive, at the directive
     - Let discovery find the file, or trace another
   * - ``duplicate_need``
     - The need's ID is defined already, by another directive's need, a hand-written or an imported one; the need is
       not created again
     - Narrow one directive's scope, or give the comment ``@need_id``

At configuration time, ``codelinks.config`` warns of a need type or link type of the table that the needs
configuration does not declare, of a type's ``prefix`` that cannot be part of an ID, and of a ``comment_type``
without Doxygen comments, of a ``doxygen_needs`` table while ``get_doxygen_needs`` is not set at all (the table is
then not read), and of each key of a ``fields`` table that is a link type, a field the needs configuration does not
declare, or one it declares as other than text (each is left out of the needs). It also warns of each mistake in
the table -- a key a table does not know (naming the closest key and every valid one), a required key missing, a value
of the wrong type, a kind that is no kind (naming the nearest one), a glob entry that selects nothing (empty, a ``#``
comment, a bare ``!``), a ``fields`` table that sets ``id``, ``title``, ``type`` or ``content``, any of the checks of
:ref:`doxygen_needs_config` -- at the key's full path (``codelinks.projects.<name>.analyse.doxygen_needs.<key>``);
the build goes on, but the project is not traced, and each of its ``src-trace`` directives says so. A link to a need
that does not exist is Sphinx-Needs' ``needs.link_outgoing``.

**Limits.**

- A member makes no need of its own, and only a documented parent lists it; a member's ``@ingroup`` and ``@need_id``
  are not read. A comment on a member of an undocumented class, struct, union or enum documents nothing, and says so
  only when it holds a trace, group or ID command (``codelinks.doxygen_unattached``): in an undocumented
  ``class serializer``, ``/// the output of the serializer`` above ``int o;`` makes no need, silently. Document the
  class.
- Pairing compares parameter types as written: a definition that qualifies a type otherwise than its declaration
  (``SPI::_lookup(SPI::SPIName)`` for ``static int *_lookup(SPIName)``) is not paired, without a message, and the
  declaration reads as not implemented. Spell the types alike (:ref:`doxygen_needs_implementation`).
- A derived ID follows how the code is read, so a newer version that reads the code better can rename derived IDs
  (``DD_START`` becoming ``DD_MBED_TIMERBASE_START`` once its method is named in its class). Pin every need you link
  to by hand with ``@need_id``.
- One entity documented in separate branches of a file's conditionals is one need made from the first comment: its
  title and text are the first comment's, and the later comments' text is dropped without a message (their trace
  commands and groups do join). lwIP's ``mem_init`` takes its title from the first branch's stub, "mem_init is not
  used when using pools instead of a heap or using C library malloc()". Put the real description on the first
  branch.
- An anonymous enum (``enum { A, B };``) without ``@need_id`` and a forward declaration (``struct x;``) are no
  entities. A ``//`` comment after a macro's value is part of the value to the parser: a ``///<`` or ``//!<`` there
  documents nothing and warns ``codelinks.doxygen_unattached``; write ``/**< … */``.
- A macro or variable whose declaration the grammar cannot read (``PRIVILEGED_DATA STATIC List_t x;``) makes no need
  and warns ``codelinks.doxygen_unparsed``: its name cannot be trusted.
- Macros, typedefs, variables and members are read in C and C++ only (not C# fields or enum members, Python module
  variables, VHDL signals, constants or ports). They never pair with an implementation: an ``extern`` variable and its
  definition are two needs when both are documented.
- A macro documented twice in one branch, or once outside every conditional and once inside one, is two entities of
  one name: their IDs collide (``codelinks.doxygen_duplicate_id``), as for any entity.
- Signature-less languages (Python, VHDL) cannot tell entities of one name apart: two of them in one file warn
  ``doxygen_duplicate_id`` and neither is created; give each ``@need_id``.
- Conditional code that breaks the parse is read by one branch (:ref:`doxygen_needs_recovery`): the branch with the
  most lines (never an ``#if 0`` beside another branch, always an ``#if 1``), which may not be the one the project
  compiles (without ``[preprocessor]``), and a branch the copy leaves out is read from the file as written, as its
  parse reads it. Code the parser cannot read for another reason is not recovered: macros where the grammar expects
  code outside a function body (but the macros named there); a macro line before a ``struct`` or ``union``, as lwIP's
  ``PACK_STRUCT_BEGIN``; a macro after a class's name, ``class Foo Q_DECL_FINAL : public Bar``, read as the name; a
  decorated class with an empty body, ``class API Empty {};``, which C++ reads as a variable; a macro between a
  ``template <…>`` header and its declaration (mbed's ``template <typename F> MBED_FORCEINLINE``). A comment that the
  file's parse reads cleanly but wrongly keeps that reading where the copy's reading is not sound either (and warns
  ``codelinks.doxygen_doubtful`` when both document something).
- A source file that is not UTF-8 text (Latin-1, for example) is skipped whole, as by every codelinks reader: its
  comments make no needs, and the analysis warns ``codelinks.not_text`` once, naming the file. Convert it to UTF-8.
- One ``\defgroup`` per function, as FreeRTOS writes its API (each function's documentation in a group of its own,
  ``\defgroup xQueueCreateStatic``), makes a group need per function, and the function's own comment, which then holds
  little more than its name or the header's, makes a poor need. Leave ``groups`` unset, or give such groups' needs
  the function's type with a rule naming the kind ``group`` and skip the function comments, or skip the groups
  (``{ kinds = ["group"], skip = true }``).
- IDs are told apart within one codelinks project: a C ``f`` and a Python ``f`` in two projects both become ``DD_F``
  and collide as two needs of one ID. Give each project its own prefix (``id_template = "{prefix}PY_{name}"``) when
  several projects, or languages, document entities of the same names.
- An ``@addtogroup`` comment's own ``@brief`` or first sentence is not part of the group need; only its body is added.
- ``rules[].files`` and ``implementation.files`` are read as the lines of a ``.gitignore`` file against a file's
  path relative to ``src_dir``: ``*`` does not cross a ``/`` (``src/*.c`` does not match ``src/x/a.c``, while
  ``src/*`` matches the directory ``src/x`` and so selects the files below it), a pattern without ``/`` matches at any
  depth (``util.c`` matches ``src/util.c``, ``source`` every ``source`` directory), a leading ``/`` anchors at
  ``src_dir``, a pattern that matches a directory selects everything below it (``drivers/source/``), ``!`` leaves
  out what it matches (``["src/**", "!src/test/**"]``), and a file's own last matching pattern decides before its
  directories'. ubCode reads these two keys the same way; ``source_discover.include`` keeps its own reading, where a
  directory pattern selects no file. A ``\`` escapes the next character, but on Windows one right after ``**``
  separates path parts, as ``/`` does (``**\*.h`` reads as ``**/*.h`` there, and as no file elsewhere), since the glob
  library reads it so on Windows, in ``source_discover.include`` too: write ``/`` between path parts.
- ``\ref``, ``\image``, ``\include``, ``\snippet`` and the other commands that read elsewhere are not resolved, and
  ``\copydoc`` and its kind are a see-also, not a copy; Markdown emphasis, headings and tables, lists nested deeper
  than an item's list, and HTML outside C#, stay text; Doxygen's ``ALIASES`` are not read, except a trace command's
  brace form; ``\cond`` is always left out and every ``\if`` branch kept; mixed ``///`` and ``//!`` lines are two
  comments.
- A warning about the content can come only from ``embed:rst``, since everything else is escaped; it is reported in the
  source file, its body counted from the first line of the comment it comes from (an implementation need's comment,
  not its definition), so it lands in the comment, near the line it is about; the exact line is out of reach while a
  need's content takes one starting line.
- Needs exist only through ``src-trace``: a project no directive traces creates none.
