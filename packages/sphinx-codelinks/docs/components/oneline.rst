.. _oneline:

One Line Comment Style
======================

Many users have raised concerns about the complexity of defining ``Sphinx-Needs`` need items with RST in source code.
Therefore, ``CodeLinks`` provides a customizable one-line comment style pattern to define ``need items``
to simplify the effort required to create a need in source code.

:ref:`Here <oneline_comment_style>` is the default one-line comment style.
A project reads one-line needs unless it sets :ref:`get_oneline_needs = false <get_oneline_needs>`.

**Additional examples and use cases:**

For more comprehensive examples and advanced configurations, see the `test cases <https://github.com/useblocks/sphinx-needs/tree/master/packages/sphinx-codelinks/tests>`__.

Start and End sequences
-----------------------

To have a better understanding of the syntax of a one-line comment, we will break it down as follows:

**start_sequence** defines the characters where the one-line comment starts.
**end_sequence** defines the characters where the one-line comment ends.

The text between **start_sequence** and **end_sequence** contains the fields of a ``need item``.

When **end_sequence** is the end of the line (``\n``, the default), the marker runs to the end of the
line, so nothing alphanumeric may precede its **start_sequence** on the line: comment decoration
(``//``, ``#``, ``*``, ...), whitespace, punctuation and marks may. Otherwise the start sequence is part
of prose (``// see @author, ...``) and the line is no marker. A marker with an explicit
**end_sequence** (``[[ ... ]]``) delimits itself and may stand anywhere on the line.

.. _oneline_alphanumeric:

*Alphanumeric*, here and in every rule of this page, is a letter or a number of any script: a character
whose Unicode general category is L* or N*, which is what Python's ``str.isalnum`` tests. A combining
mark (U+093E, say) or a circled letter (``Ⓐ``) is neither, so it may precede the start sequence. The
classification follows the Unicode tables of the Python that runs the build, so a character those tables
do not yet assign is not alphanumeric.

field_split_char
----------------

Since there are always multiple fields for a need,

**field_split_char** defines the character to split the text into multiple ``pieces/fields``.

needs_fields
------------

Each field in a need may have different data types.
It could be a string if it is a field for ``id`` or ``title``. On the other hand,
it could be a list of strings as well, if the field requires a list of strings to represent ``links``.

This is where **needs_fields** comes in.

**needs_fields** contains the fields that are required for needs:

Each need field defines its:

- name
- data type (Optional)
- default value (Optional)

The examples in the following sections use :ref:`the default <oneline_comment_style>` to
explain the syntax of the one-line comment.

DataType
~~~~~~~~

By default, a field has the data type of ``str``.

For example, if the field definition is as follows:

.. code-block:: python

   {
       "name": "title
   }

It's equivalent to:

.. code-block:: python

   {
       "name": "title",
       "type": "str"
   }

If the field is expected to have a list of strings, it shall be defined as the following:

.. code-block:: python

   {
       "name": "links",
       "type": "list[str]"
   }

When the field has data type ``list[str]``:

- the strings must be given within ``[`` and ``]`` brackets
- ``,`` shall be used as the separator.

For example, with the following **needs_fields** configuration:

.. _`fields_config`:

.. tabs::

   .. code-tab:: python

      needs_fields = [
         {"name": "title"},
         {"name": "id"},
         {"name": "type", "default": "impl"},
         {"name": "links", "type": "list[str]", "default": []},
      ],

   .. code-tab:: toml

      needs_fields = [
         { name = "title" },
         { name = "id" },
         { name = "type", default = "impl" },
         { name = "links", type = "list[str]", default = [] },
      ]

the one-line comment shall be defined as follows:

.. tabs::

   .. code-tab:: c

      // @ title, id_123, implementation, [link1, link2]

   .. code-tab:: rst

       .. implementation:: title
           :id: id_123
           :links: link1, link2

Default value
~~~~~~~~~~~~~

The value mapped to the key ``default`` in a need field definition is the default value of a need field
when it is not given in the need definition.

For example, with the following needs_fields definition,

.. tabs::

   .. code-tab:: python

      needs_fields = [
         {
            "name": "title"
         },
         {
            "name": "type",
            "default": "implementation"
         },
      ]

   .. code-tab:: toml

      needs_fields = [
         { name = "title" },
         { name = "type", default = "implementation" }
      ]

the following need definition in source code is equivalent to RST shown below:

.. tabs::

   .. code-tab:: c

      // @ title here and default is used for type

   .. code-tab:: rst

      .. implementation:: title here and default is used for type

Positional Fields
~~~~~~~~~~~~~~~~~

All of the fields defined in ``needs_fields`` are positional fields.
This means the ``order of needs_fields`` determines ``the position of the field`` in the one-line comment.

For example, with the mentioned :ref:`needs_fields definition <fields_config>`

field ``title`` is the first element in the list, so the string of the title must be
the first field in the one-line comment.

.. tabs::

   .. code-tab:: c

      // @ this is title, this is id, this_type, [link1, link2]

   .. code-tab:: rst

      .. this_type:: this is title
         :id: this is id
         :links: link1, link2

.. note:: A field without a default value cannot follow a field that has a default value set.

Escaping Characters
~~~~~~~~~~~~~~~~~~~

If the value of the field contains characters that are ``field_split_char`` or angular brackets ``[`` and ``]``,

a leading character ``\`` must be used to escape them.

For example, with the mentioned :ref:`needs_fields definition <fields_config>`,
``,`` is escaped with ``\`` and is not considered as a separator.

.. tabs::

   .. code-tab:: c

      // @ title\, 3, IMPL_3 , impl, []

   .. code-tab:: rst

      .. impl:: title, 3
         :id: IMPL_3

The other example shows the angular brackets ``[`` and ``]`` and comma being escaped:

.. tabs::

   .. code-tab:: c

      // @ title 3, IMPL_3 , impl, [\[SPEC\,_1\]]

   .. code-tab:: rst

      .. impl:: title 3
         :id: IMPL_3
         :links: [SPEC,_1]

To have a backslash ``\`` as a literal in the value, use ``\\`` as shown in the following:

.. tabs::

   .. code-tab:: c

      // @ title\\ 3, IMPL_3 , impl, [\[SPEC\,_1\]]

   .. code-tab:: rst

      .. impl:: title\ 3
         :id: IMPL_3
         :links: [SPEC,_1]

.. caution:: Field values can never contain any newline characters ``\r`` or ``\n``.

.. _`oneline_invalid`:

Invalid markers
---------------

A line that starts like a marker but does not fit the style creates no need, and is
reported as one of these kinds, the kind leading the message:

- ``too_few_fields`` -- fewer fields than the style requires (the fields with no default):
  ``1 given fields, minimum is 2``;
- ``too_many_fields`` -- more fields than ``needs_fields`` defines:
  ``5 given fields, maximum is 4``;
- ``missing_square_brackets`` -- a ``list[str]`` field given without ``[`` and ``]``;
- ``not_start_or_end_with_square_brackets`` -- a ``list[str]`` field whose brackets are not
  its first and last characters, such as ``[REQ_1];``;
- ``newline_in_field`` -- a field holding a newline (not produced from a source file,
  which is parsed one line at a time);
- ``docstring_tag`` -- a line of a Python docstring (any bare string statement directly in
  a module, class or function body; never a ``#`` comment) with nothing
  :ref:`alphanumeric <oneline_alphanumeric>` before its start sequence, which is
  directly followed by a docstring tag such as ``param``,
  ``return`` or ``raises`` in the Epydoc field shape ``:|[ \t]+[^ \t:]+:`` -- ``:``
  directly, or spaces or tabs, one word without space, tab or ``:``, and ``:``
  (``@return: text``, ``@param a: text``):
  ``'@param' is a docstring tag, not a one-line need; use a start sequence that docstrings
  do not contain``. A start sequence the docstrings also use cannot tell a need from
  documentation, so choose another one, ``[[`` for example.
- ``jsdoc_tag`` -- a line of a JSDoc comment (a block comment opened by exactly ``/**``,
  under ``comment_type = "ts"``) is a ``jsdoc_tag`` warning, and never a need, when all
  hold: the one-line start sequence is ``@`` (JSDoc's own sigil -- with any other start
  sequence the check does not run, so ``[[param a, b]]`` is the marker its author wrote);
  nothing alphanumeric precedes the ``@`` on the line; a tag of the shared list
  (``param``, ``returns``, ``deprecated``, ``link``, ...) directly follows it and ends at
  a space, a tab, ``{``, ``}`` or the line end (``@param{number} a``, ``{@link Foo}``);
  and the one-line parser would otherwise have read the line as a marker or warned about
  it: ``'@param' is a JSDoc tag, not a one-line need; use a start sequence that JSDoc
  comments do not contain``. A tag line the one-line parser would have ignored
  (``@param a the augend``, ``@returns the sum``) stays silent. Under the default ``@``, a
  JSDoc comment's tag lines are read by the one-line parser like any other line: one that
  it would turn into a marker (a comma, say) is a ``jsdoc_tag`` warning instead; choose a
  start sequence other than ``@``, ``[[`` or ``@@`` for example, and the check never runs:
  a JSDoc line is then read as any other line, a marker only where it holds that start
  sequence. Under ``[[``, ECMAScript's internal-slot notation in a JSDoc line is read as a
  marker: ``[[Prototype]]`` alone is a ``too_few_fields`` warning, and
  ``[[Prototype]], [[Extensible]]`` a need.
- ``doxygen_tag`` -- a line of a Doxygen comment (in C, C++, C# and Go, under
  ``comment_type`` ``cpp``, ``cs`` (or ``csharp``) and ``go``, a block comment opened by ``/**`` or ``/*!``
  or a line comment opened by ``///`` or ``//!``; in VHDL, under
  ``comment_type = "vhdl"``, a line comment opened by ``--!``) is a ``doxygen_tag``
  warning, and never a need, under the
  same rule as ``jsdoc_tag``, with Doxygen's special commands as the Doxygen 1.19.0 manual
  lists them (``param``, ``brief``, ``return``, ``see``, the requirements commands
  ``requirement``, ``satisfies`` and ``verifies``, ...) as the list and a command that ends
  at a space, a tab, ``[``, ``{`` or the line end (``@param[in] clk``, ``@code{.vhd}``):
  ``'@param' is a Doxygen tag, not a one-line need; use a start sequence that Doxygen
  comments do not contain``. So in ``/** @param a First operand, the augend */`` the
  ``@param`` line is that warning rather than a need with the id ``the augend``, while
  ``/// @Real Need, IMPL_1, impl`` (``Real`` is no command) is a need. A ``//`` or
  ``/* */`` comment is no Doxygen comment (Go's own documentation comment, ``//``,
  included), and neither is a ``////``, a ``/***`` or an empty ``/**/`` comment; in VHDL a
  ``--`` comment is none, and neither is a ``--!!`` comment (commented-out code, as
  ``////`` is beside ``///``).
- ``swift_attribute`` -- a line of any Swift comment (``//``, ``///``, ``/* */``, ``/** */``,
  under ``comment_type = "swift"``) is a ``swift_attribute`` warning, and never a need, when
  all hold: the one-line start sequence is ``@`` (the sigil of Swift's attributes); nothing
  alphanumeric precedes the ``@`` on the line; an identifier (an ASCII letter or ``_``, then
  ASCII letters, digits and ``_``) directly follows it, and ``(`` directly follows that, with
  no space between; and the one-line parser would otherwise have read the line as a marker
  or warned about it. That is the shape of a commented-out attribute
  (``// @available(iOS 15, macOS 12, *)``), of a DocC directive
  (``/// @Available(Swift, introduced: 6.3)``) and of an attribute-shaped example in
  documentation (``/// @Flag(name: [.short, .long])``), which the default style would
  otherwise split at their commas into needs: ``'@available' is a Swift attribute, not a
  one-line need; use a start sequence that Swift attributes do not contain``. A line the
  one-line parser would have ignored (``// @objc(handle:)``, which holds no comma) stays
  silent, and ``// @MainActor`` has no parenthesis. The rule reads the shape alone, so
  under ``@`` a Swift marker whose title opens with a name and ``(`` is withheld too
  (``// @Title(draft), IMPL_1, impl``); write a space before the parenthesis, or choose
  another start sequence, under which the check never runs.

A line with nothing between the start and end sequences is not a marker. Under
``comment_type = "powershell"``, neither is a line whose first start sequence is directly
followed by ``{`` or ``(``, and it is no warning either: with the default ``@`` that is
PowerShell's hashtable or array literal (``@{ Name = 'a' }``, ``@(1, 2)``), which
commented-out code and ``.EXAMPLE`` help hold at the start of a line. So in a PowerShell
file a title cannot start with ``(`` or ``{``: ``# @(Draft) Login, ID_1, impl`` is dropped
without a warning. A marker that
fits the style but whose need Sphinx-Needs refuses -- an id that does not match
``needs_id_regex``, say -- is reported too, with the Sphinx-Needs reason leading the
message: ``invalid_id: one-line need could not be created: Given ID 'b' does not match
configured regex '^[A-Z0-9_]{5,}'``.

In a build, the ``src-trace`` directive reports each at the marker's file and line, relative
to the git root (else the source directory), as a ``codelinks.oneline`` warning:

.. code-block:: text

   src/x.cpp:3: WARNING: too_few_fields: 1 given fields, minimum is 2 [codelinks.oneline]

The build goes on, without that need; with ``-W`` it fails. One entry,
``suppress_warnings = ["codelinks.oneline"]``, silences them all, and a project that writes no
one-line needs can switch them off with :ref:`get_oneline_needs = false <get_oneline_needs>`:
then none is reported by a build or by ``codelinks analyse``. A project that no
``src-trace`` directive traces creates no needs, and reports none. A file that two
directives' scopes share is analysed by each, and each reports its markers. ``codelinks
analyse`` prints the parser's kinds to the console; it creates no needs, so a need
Sphinx-Needs refuses is reported by a build only.

.. _oneline_doc_tags:

**A one-character start sequence without the field separator is not a marker.** When the
start sequence is a single character -- the default ``@`` -- and the text after it holds no
``field_split_char``, while the style requires more than one field, the line is left alone:
no need and no warning. That is what keeps documentation tags quiet on the default style:

.. code-block:: c

   /**
    * @brief Does a, IMPL_1
    * @param x the value
    * @return nothing
    */

``@param x the value`` and ``@return nothing`` are not markers. ``@brief Does a, IMPL_1``
has the separator: in this ``/**`` comment, a Doxygen comment, it is a ``doxygen_tag``
warning (see above); in a ``/* */`` comment it is the need ``IMPL_1`` titled
``brief Does a``. A tag line that does contain a comma, and that no tag rule above covers,
is read as a marker, and warns if it does not fit the style, or if it fits but
Sphinx-Needs refuses the need -- an id that does not match ``needs_id_regex``, say.
A multi-character start sequence such as ``[[`` is specific enough to be a marker on its
own, so ``[[ only-title ]]`` on a style requiring two fields warns ``too_few_fields``.
