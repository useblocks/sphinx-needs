.. _needextend:

needextend
==========

.. page-summary::

   How to change existing needs in bulk with ``needextend``: selecting them by ID or filter, replacing,
   appending to or deleting an option, the order the directives are applied in, and how a modified need
   is marked.

.. versionadded:: 0.7.0

``needextend`` allows to modify existing needs. It doesn't provide any output, as the modifications
get presented at the original location of the changing need, for example:

.. code-block:: rst

   .. needextend:: <filter_string>
      :option: new value
      :+option: additional value
      :-option:

The following modifications are supported:

* ``option``: replaces the value of an option
* ``+option``: add new value to an existing value of an option.
* ``-option``: delete a complete option.

The argument of ``needextend`` will be taken as, by order of priority:

- a single need ID, if it is enclosed by ``<>``,
- a :ref:`filter_string` if it is enclosed by ``""``,
- a :ref:`filter_string`, if it is a single word (no spaces) holding any of the four characters ``(``, ``=``,
  ``'`` and ``"``, such as ``c.this_doc()`` or ``status=="open"``,
- a single need ID, if it is any other single word, such as ``REQ_001`` or ``nc::REQ_001``,
- a :ref:`filter_string` otherwise.

The rule reads the argument alone, not the needs. A one-word argument naming an existing need whose ID holds ``(``,
``=``, ``'`` or ``"`` (such as ``REQ_001(A)``, which the default :ref:`needs_id_regex` accepts) is a filter: write it
``<REQ_001(A)>``. And a filter that is a single word holding none of the four, such as ``is_external``, or a
comparison without ``=``, such as ``priority>3``, is read as an ID: write it ``"is_external"`` or ``"priority>3"``.
A need part's address (``ID.part``) as the ID is refused, as an ID naming no need is: a part has no fields, so extend
its need.

``needextend`` can modify the ``status``, ``tags``, ``style``, ``layout``, ``hide`` and ``collapse`` options,
and every :ref:`extra field <needs_fields>` and :ref:`link option <needs_links>`, whatever its type;
``+option`` works on string and list options only.
A string option takes the appended text after a blank, but ``style``, a comma-separated list of classes, takes it
after a comma and a blank (``:style: red`` and ``:+style: green_bar`` give ``red, green_bar``), and an empty
``:+style:``, or a computed part that resolves to nothing or to blanks alone, adds no comma.
Also, you can add links or delete tags.

The ``needextend`` directives are applied in :ref:`extend-priority <needextend_extend_priority>` order (lower first),
then in document-name and line order,
and a filter sees the needs as written, not the changes of the other ones
(see :ref:`below <needextend_as_written>` and :ref:`needs_processing_order`).

The options of one ``needextend`` are applied in the order they are written:
``:+tags: z`` followed by ``:-tags:`` leaves no tags, and ``:-tags:`` followed by ``:+tags: z`` leaves ``z``.

.. versionchanged:: 9.5.0

   The options of one ``needextend`` used to be applied last written first.

A need has at most one parent (:ref:`need_parent_needs`), and ``needextend`` keeps it so.
On a need written inside another, ``:parent_needs:``, ``:+parent_needs:`` and ``:-parent_needs:`` cannot change
its parent, the need it is written in: each that would is ignored, and is one ``needs.parent_needs`` warning.
On a need written in no need, ``:parent_needs:`` replaces its parent with the first id it gives,
``:+parent_needs:`` sets one only where the need has none (else it is ignored, with the warning,
unless it names the parent the need has; onto a computed parent it is decided once that is computed),
and ``:-parent_needs:`` deletes it; an id beyond the first is ignored, with the warning.
A need of :ref:`needs_external_needs` is extended as any other field of it is, with no warning.

.. versionchanged:: 9.5.0

   A ``needextend`` used to replace, append to or delete the parent of a nested need,
   and to give a need several parents.

.. syntax-example::

   .. req:: needextend Example 1
      :id: extend_test_001
      :status: open
      :author: Foo
      :tags: tag_1, tag_2

      This requirement got modified.

      | Status was **open**, now it is :ndf:`copy('status')`.
      | Also author got changed from **Foo** to :ndf:`copy('author')`.
      | And a tag was added.
      | Finally all links got removed.

   .. req:: needextend Example 2
      :id: extend_test_002
      :tags: extend_example
      :status: open

      Contents

   .. needextend:: extend_test_001
      :status: closed
      :+author: and me

   .. needextend:: <extend_test_001>
      :+tags: new_tag

   .. needextend:: id == "extend_test_002"
      :status: New status

   .. needextend:: ""extend_example" in tags"
      :+tags: other

Options
-------

.. _needextend_strict:

strict
~~~~~~
The purpose of the ``:strict:`` option is to handle whether an exception gets thrown or a warning log message gets written, if there is no need object to match the ``needextend's`` required argument (e.g. an ID).

If you set the ``:strict:`` option value to ``true``,
``needextend`` raises an exception because the given ID does not exist, and the build stops.

If you set  the ``:strict:`` option value to ``false``,
``needextend`` logs an warning-level message in the console, and the build continues.

Allowed values:

* true or
* false

Default: false

.. note::

    We have a configuration (conf.py) option called :ref:`needs_needextend_strict`
    that deactivates or activates the ``:strict:`` option behaviour for all ``needextend`` directives in a project.

.. _needextend_extend_priority:

extend_priority
~~~~~~~~~~~~~~~

.. versionadded:: 9.0.0

The ``needextend`` directives of a project are applied one after the other,
sorted by ``:extend_priority:``, then by document name, then by line.
A lower priority is applied first, as for Sphinx's event handlers:
where two ``needextend`` directives set the same option, the one with the higher priority is applied last and its value is kept,
and ``+option`` values are appended in ascending priority.

Allowed values: an integer of 0 or more.
An invalid value is reported as ``needs.needextend``, and that ``needextend`` is not applied.

Default: 500, so a project that never sets the option keeps applying its ``needextend`` directives
in document-name and line order.

.. syntax-example::

   .. req:: needextend Example 7
      :id: extend_test_007
      :status: open

   .. needextend:: extend_test_007
      :extend_priority: 600
      :status: late
      :+tags: applied_second

   .. needextend:: extend_test_007
      :extend_priority: 400
      :status: early
      :+tags: applied_first

The status of ``extend_test_007`` ends as ``late``, and its tags as ``applied_first, applied_second``,
whatever the order and the files the two ``needextend`` directives are written in.

``:extend_priority:`` orders the modifications; it never changes what a filter matches
(see :ref:`below <needextend_as_written>`).
Like ``:strict:``, it is an option of the directive itself,
so a :ref:`field <needs_fields>` named ``extend_priority`` or ``strict`` cannot be replaced by a ``needextend``;
``+extend_priority`` and ``-extend_priority`` still modify such a field.

.. _needextend_as_written:

Filters see the needs as written
--------------------------------

.. versionchanged:: 9.0.0

   A filter used to be evaluated when its ``needextend`` was applied,
   against the needs as the ``needextend`` directives applied before it had left them.
   A filter naming a field that a ``[[…]]``, ``<<…>>`` or ``<{…}>`` computes
   is now reported as ``needs.derive_scope``.

Every filter is evaluated against the needs as written, before any ``needextend`` is applied,
and its ``needextend`` modifies the needs it matched there.
So no ``needextend`` changes which needs another one's filter matches,
whatever order they are applied in, whatever their priorities and whatever the names of their files:
a filter on a field that a ``needextend`` modifies matches the needs written with the value it names.
For a need ``REQ_1`` written with ``:status: open``:

.. code-block:: rst

   .. needextend:: REQ_1
      :status: closed

   .. needextend:: status == "open"
      :+tags: written_open

``REQ_1`` ends closed and tagged ``written_open``:
the filter matches it as written, although the ``needextend`` applied before it closed it.
An ID argument names its need whatever the other ``needextend`` directives change.
To react to what another ``needextend`` set, write the value as a derivation:
a ``[[…]]`` or ``<<…>>`` sees the needs after every ``needextend`` is applied (:ref:`needs_processing_order`),
where a second ``needextend`` whose filter names the changed field matches the needs as written.
A filter sees no value a ``[[…]]``, ``<<…>>`` or ``<{…}>`` computes,
as those are computed after every ``needextend`` (:ref:`needs_processing_order`),
so a ``needextend`` whose filter names a field that one computes, on any need, is reported as ``needs.derive_scope``.

A filter is evaluated once in each document it is written in, however many ``needextend`` directives there carry it.
A filter that cannot be evaluated is reported for each of them as ``needs.needextend``, and none of them modifies a need;
a warning the filter gives for a need it cannot be evaluated on (``needs.filter``) is reported once,
at the first of them to be applied.

Extending needs in current page
-------------------------------

.. versionadded:: 5.0.0

The ``c.this_doc()`` function is made available,
to filter for needs only in the same document as the ``needextend``.

The following example would set the status of all needs in the current document,
which do not have the status set explicitly, to ``open``.

.. syntax-example::

   .. needextend:: c.this_doc() and status is None
      :status: open

To address all needs in the current document, use this syntax:

.. syntax-example::

   .. needextend:: "c.this_doc()"
      :status: open

See also, :ref:`filter_current_page` and :ref:`needs_fields` for setting a default option value for all needs.

Changing links
--------------
Options containing links get handled in two steps:

1. Options for the need are set as above.
2. The referenced need get updated as well and incoming links may get deleted, added or replaced.

.. syntax-example::

   .. req:: needextend Example 3
      :id: extend_test_003

      Had no outgoing links.
      Got an outgoing link ``extend_test_004``.

   .. req:: needextend Example 4
      :id: extend_test_004

      Had no links.
      Got an incoming links ``extend_test_003`` and ``extend_test_006``.

   .. req:: needextend Example 5
      :id: extend_test_005
      :links: extend_test_003, extend_test_004

      Had the two links: ``extend_test_003`` and ``extend_test_004``.
      Both got deleted.

   .. req:: needextend Example 6
      :id: extend_test_006
      :links: extend_test_003

      Had the link ``extend_test_003``, got another one ``extend_test_004``.

   .. needextend:: extend_test_003
      :links: extend_test_004

   .. needextend:: extend_test_005
      :-links:

   .. needextend:: extend_test_006
      :+links: extend_test_004

   .. Same as above, so it should not do anything.
   
   .. But it applies its option, so it raises the modified-counter by one.

   .. needextend:: extend_test_006
      :+links: extend_test_004

.. _needextend_modifications:

Monitoring modifications
------------------------
All needs have this two internal parameters:

* ``is_modified``: A boolean value. Defaults to ``False``
* ``modifications``: A number. Defaults to ``0``.

A ``needextend`` counts as a modification of a need when it applies at least one of its options to that need;
whether the value changes is not considered.
Then ``is_modified`` is ``True``, and ``modifications`` is increased by one: +1 for each such ``needextend``.
So an extend setting the value the need already has counts, as does the second ``:+links: extend_test_004`` above.
An extend that applies nothing to a need does not count:
one written with no options,
one whose every option is skipped with a warning
(for example a value that cannot be converted, a function that cannot be parsed, or an unknown option),
or one whose every option is refused on the need, with a warning
(a field its need type does not allow to extend, a parent the need cannot take).

.. versionchanged:: 9.5.0

   Every ``needextend`` matching a need counted as a modification of it,
   even one that applied none of its options to it.

To see these values, use ``:layout: debug`` on the need or by :ref:`own_layouts`.

Also filtering for these values is supported:

.. syntax-example::

   We have :need_count:`is_modified` modified needs.

   .. needtable::
      :filter: "needextend" in title
      :columns: id, title, status, is_modified, modifications
      :style: table
