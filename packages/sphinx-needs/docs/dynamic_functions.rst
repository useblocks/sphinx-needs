========================
Delayed field evaluation
========================

.. page-summary::

   How to compute a need field's value after all needs are collected -- with a derive rule, an inline
   dynamic function, or a variant -- which to choose, the built-in functions, registering your own,
   and the order the values are computed in.

Sphinx-needs offers the possibility to delay the evaluation of certain need field values until all needs have been collected, and thus can be based on this data.

There are three mechanisms to achieve this, and which one to use depends on what the value depends on:

.. list-table::
   :header-rows: 1
   :widths: 22 30 48

   * - mechanism
     - written as
     - use it when
   * - a :ref:`declared derive rule <needs_derive>` (recommended)
     - in the configuration: ``[needs.fields.<name>] derive = {…}``, or under ``[needs.links.<name>]``
     - a field is computed the same way on every need:
       a roll-up over links or back links, a lookup, a hash, a filtered link list.
   * - an :ref:`inline dynamic function <dynamic_functions>`
     - ``[[…]]`` in a need's option, the :ref:`ndf` role in its content
     - the value is a one-off: only some needs compute it, or different needs compute it differently;
       or it calls your own Python function (:ref:`needs_functions`), ``echo`` or ``test``;
       or no kind expresses the computation yet.
   * - a :ref:`variant <needs_variant_support>`
     - ``<<…>>``, or a :ref:`variant data reference <needs_variant_data_references>` ``<{ var.* }>``
     - the value depends on which build you are making (its variant data):
       a different axis from derivation, as a derived field's rule does not vary from build to build.

Prefer a declared rule where it fits.
It is declared once, instead of repeated in every need;
it is checked when the build starts, before any document is read, so a typo is reported at once (``needs.derive_invalid``);
it is closed to authors, so no stale value written in a need overrides it (``needs.derive_authored``);
`ubCode <https://ubcode.useblocks.com/>`__ computes the same values from its phase-2 release, but for the differences its documentation lists;
and the schema in :ref:`needs.json <needs_builder_format>` marks the field ``"readOnly": true``.
A rule applies to every need of the project, or, declared in a need type's own entry, to the needs of that type
(a need of another type uses ``derive`` if given, else holds the field's default; see :ref:`needs_derive_by_type`);
a rule's ``where`` narrows the candidates it reads, not the needs that carry the field.

Derived fields
==============

A :ref:`derived field <needs_derive>` declares a computation once, in :ref:`needs_fields` or :ref:`needs_links`,
for every need of the project, where a built-in call computes a value for the one need it is written in;
a :ref:`table on that page <dynamic_functions_derived>` maps each built-in call to the kind of rule it spells.

.. toctree::
   :maxdepth: 1

   derived_fields

.. _dynamic_functions:

Dynamic functions
=================

Dynamic functions provide a mechanism to specify need fields or content that are calculated at build time, based on other fields or needs.

We do this by giving an author the possibility to set a function call to a predefined function, which calculates the final value **after all needs have been collected**.

For instance, you can use the feature if the status of a requirement depends on linked test cases and their status.
Or if you will request specific data from an external server like JIRA.

To refer to a dynamic function, you can use the following syntax:

- In a need directive option, wrap the function call in double square brackets: ``[[function_name(arg)]]``
- In a need content, use the :ref:`ndf` role: ``:ndf:`function_name(arg)```

.. syntax-example:: Dynamic function example

   .. req:: my test requirement
      :id: df_1
      :status: open
      :tags: test;[[copy("status")]]

      This need has id :ndf:`copy("id")` and status :ndf:`copy("status")`.

The ``[[...]]`` syntax applies to directive **options** only; the following are supported:

- ``status``
- ``tags``
- ``style``
- ``layout``
- ``constraints``
- :ref:`extra fields <needs_fields>`
- :ref:`needs_links`

Inside a need's **content**, the :ref:`ndf` role is the way to call a dynamic function.

.. versionchanged:: 9.0.0

   The ``[[...]]`` syntax is no longer interpreted in a need's content, where it is now
   plain text as in any other Sphinx document; use the :ref:`ndf` role instead.

.. versionchanged:: 9.5.0

   A ``[[`` with no ``]]`` anywhere after it opens no function: it is text, and the value
   is kept as written, with one ``needs.unclosed_function`` warning where it is written
   (``:status: [[copy("id")`` is the text ``[[copy("id")``, where it was applied as if
   closed), in a need's option, a ``needextend``, a field's ``default`` and
   ``predicates``, a ``needs.json`` record and the API alike.
   This holds in a string or array field, and in a link field for an opener at the start of
   an item (after the start of an item, a link's text is read as a link, as before).
   A boolean, integer or number value is a function only if it ends with the closer, as
   before: an unclosed one is refused as a value that does not convert, with no such
   warning.
   There is no escape syntax: for literal text, turn the parsing off for the field
   (``parse_dynamic_functions: False`` in its declaration in :ref:`needs_fields` or :ref:`needs_links`),
   or add ``"needs.unclosed_function"`` to ``suppress_warnings``.
   Text that was refused before, such as ``:status: see [[note``, now creates its need with
   this warning; a ``default`` or ``predicates`` refused before is now set.

.. _dynamic_functions_need_arguments:

An argument can be a field of the need the call is in, written ``need.<field>``:
``:summary: [[copy("summary", need.parent)]]`` copies ``summary`` from the need whose id the need's ``parent`` holds.
Where such an argument selects what the call reads
(the need of :ref:`copy <copy>` or :ref:`links_from_content <links_content>`,
the field of ``copy``, :ref:`calc_sum <calc_sum>` or :ref:`check_linked_values <check_linked_values>`,
a ``filter``, or ``links_only``),
its field must be final before the call is computed (see :ref:`needs_processing_order`):
written in the need or by a ``needextend``, or a link field read from any field that is not one.
Otherwise the call is not run, its field holds what a field on a cycle holds
(:ref:`needs_derive_cycle`), and ``needs.derive_scope`` says so (:ref:`needs_derive_scope`).
If the field is unset or empty, the call fails (``needs.dynamic_function``):
``copy`` does not read the need it is in instead.
Any other argument (such as ``check_linked_values``' ``result`` or ``search_value``, or ``copy``'s ``upper``)
is a value: its field is read like any other, after it is computed, and is ``None`` when unset
(``""`` for an untyped extra option).

.. versionchanged:: 9.0.0

   ``need.<field>`` arguments are accepted in field and link values, a ``needextend``'s included;
   a need that used one in its own field was not created,
   and a ``needextend`` value that used one was dropped with a ``needs.needextend`` warning.

Built-in functions
-------------------

The following functions are available by default.

.. note::

   The parameters ``app``, ``need`` and ``needs`` of the following functions are set automatically.
   So is ``reads``, the keyword-only parameter of :ref:`copy <copy>`, :ref:`check_linked_values <check_linked_values>`,
   :ref:`calc_sum <calc_sum>` and :ref:`links_from_match` through which they report the reads that cannot be ordered
   (see :ref:`needs_derive_scope`). It is reserved: do not give it in a call (doing so fails the call).

test
~~~~
.. autofunction:: sphinx_needs.functions.common.test

.. _echo:

echo
~~~~
.. autofunction:: sphinx_needs.functions.common.echo

.. _copy:

copy
~~~~
.. autofunction:: sphinx_needs.functions.common.copy

.. _check_linked_values:

check_linked_values
~~~~~~~~~~~~~~~~~~~
.. autofunction:: sphinx_needs.functions.common.check_linked_values


.. _calc_sum:

calc_sum
~~~~~~~~

.. autofunction:: sphinx_needs.functions.common.calc_sum

.. _links_content:

links_from_content
~~~~~~~~~~~~~~~~~~

.. autofunction:: sphinx_needs.functions.common.links_from_content

.. _links_from_filter:

links_from_filter
~~~~~~~~~~~~~~~~~

.. autofunction:: sphinx_needs.functions.common.links_from_filter

.. _links_from_match:

links_from_match
~~~~~~~~~~~~~~~~

.. autofunction:: sphinx_needs.functions.common.links_from_match


Develop own functions
---------------------

.. _dynamic_functions_registration:

Registration
~~~~~~~~~~~~

You must register every dynamic function by using the :ref:`needs_functions` configuration parameter,
inside your **conf.py** file, to add a :py:class:`.DynamicFunction`:

.. code-block:: python

   def my_own_function(app, need, needs):
       return "Awesome"

   needs_functions = [my_own_function]

A function is registered, and called in a need, by its ``__name__``.
An entry that is not callable, or has no ``__name__`` (such as a ``functools.partial``),
is ignored with a ``needs.config`` warning;
register a callable without a ``__name__`` with :py:func:`~sphinx_needs.api.configuration.add_dynamic_function`,
giving its ``name``.

.. warning::

   Assigning a function to a Sphinx option will deactivate the incremental build feature of Sphinx.
   Please use the :ref:`Sphinx-Needs API <api_configuration>` and read :ref:`inc_build` for details.

   **Recommended:** You can use the following approach we used in our **conf.py** file to register dynamic functions:

   .. code-block:: python

      from sphinx_needs.api import add_dynamic_function

      def my_function(app, need, needs, *args, **kwargs):
          # Do magic here
          return "some data"

      def setup(app):
          add_dynamic_function(app, my_function)

.. _dynamic_functions_reads:

Declaring what a function reads
+++++++++++++++++++++++++++++++

.. versionadded:: 9.1.0

A function of your own reads what it likes, so it is computed after every built-in function of its step
(:ref:`needs_processing_order`), and a built-in function, or a derive rule, reading a value it computes
reads it before it is computed (reported, see :ref:`needs_derive_scope`).
Declare what the function reads, and it is computed like a built-in function instead:
after the values it declares, and before the values that read it.
:py:func:`~sphinx_needs.api.configuration.reads` declares it, by the parameters whose argument names a field
-- ``own``, read on the call's own need, and ``every``, read on every need:

.. code-block:: python

   from sphinx_needs.api import reads

   @reads(own="test_option", every="target_option")
   def my_link(app, need, needs, test_option, target_option):
       value = need.get(test_option)
       return [other["id"] for other in needs.values() if value and other.get(target_option) == value]

   needs_functions = [my_link]

Each call ``[[my_link("references", "id")]]`` then reads ``references`` on its own need and ``id`` on every need,
and is computed after them; a ``links_from_filter``, a ``links`` or ``union`` :ref:`derive rule <needs_derive>`,
or any other built-in function reading the links it computes holds them, where it read them empty.
Each of ``own`` and ``every`` is a parameter's name or a tuple of names; the arguments of a ``*args`` parameter
are each a field name.
``@reads()`` declares a function that reads no computed value. A field nothing computes need not be declared.
A field the function reads by a name written in its code, not given to it as an argument, cannot be declared yet:
such a function declares nothing, and is computed after the built-in functions (its reads are reported as it runs).
For a function you do not own, give the declaration where you register it:
``add_dynamic_function(app, their_function, reads=reads(own="option"))``,
which wins over a declaration the function carries.
The names are checked against the function's parameters when it is registered:
one that is not a parameter after ``app``, ``need`` and ``needs`` is one ``needs.config`` warning,
and the function declares nothing.
A wrapper made with :py:func:`functools.wraps` carries the declaration of the function it wraps.
An extension that also supports an older Sphinx-Needs imports ``reads`` where it exists
(sphinx-test-reports declares its ``tr_link`` so).

A declared call is ordered as a built-in call is:
a read of the field the call computes itself is a :ref:`cycle <needs_derive_cycle>`,
and a read of a value computed in a later step (a field that is not a link field, read from a link field)
is not run (:ref:`needs_derive_scope`).
A call whose argument of a declared parameter is not a field name written in the call
-- a ``need.<field>``, a number, or no argument at all -- cannot be declared:
it is reported once per function, as a ``needs.config`` warning,
and such calls are computed after the built-in functions, as calls of a function that declares nothing.
A ``need.<field>`` :ref:`argument <dynamic_functions_need_arguments>` of any other parameter is data,
a read of its own need: one computed in the same step is waited for
(the call's own field as its argument is a cycle).
As the function runs, every read of a value computed in its own step that its declaration does not name
is reported (:ref:`needs_derive_scope`), whether that value was computed yet or not:
declare it, or the call is not ordered after it.
A value of an earlier step is final, and need not be declared.
A read is what the function's code reads through ``need[...]`` or ``need.get(...)``, or a filter it evaluates:
``dict(need)`` and ``{**need}`` read every field of the need, a computed one among them.

.. _needs_processing_order:

Processing order
~~~~~~~~~~~~~~~~

.. versionchanged:: 9.0.0

   The ``[[…]]``, ``<<…>>`` and ``<{…}>`` are computed in dependency order,
   instead of need by need in the order the needs were read.

Once every document has been read, and before any page is written, the needs are post-processed in this fixed order:

1. The :ref:`needextend` directives are applied, sorted by :ref:`extend priority <needextend_extend_priority>` (lower first),
   then by document name and then by line.
   Each filter sees the needs as written, before any extend is applied (:ref:`needextend_as_written`),
   so it never sees the change of another extend, nor the value of a ``[[…]]``, ``<<…>>`` or ``<{…}>``;
   a filter that names a field such a value is computed for is reported (:ref:`needs_derive_scope`).
   A ``needextend`` may itself set a field it can modify to a ``[[…]]`` or ``<<…>>``,
   which is then computed like one written in the need; until it is, the field holds what is written in it
   besides calls: an array the items written before a call was appended to them, any other field its empty value.
2. The ``[[…]]``, ``<<…>>`` and ``<{…}>`` of the :ref:`link fields <needs_links>` are computed,
   with the rules of the :ref:`derived link types <needs_derive>` (``links``, ``content_links``, ``union``),
   each after the link fields it reads, and those that call your own :ref:`functions <needs_functions>` last
   (but for a function that declares what it reads, ordered like a built-in one: :ref:`dynamic_functions_reads`).
3. The back links are built from the links of steps 1 and 2, each back link list in :ref:`need-id order <needs_id_order>`.
4. Every other ``[[…]]``, ``<<…>>`` and ``<{…}>`` is computed, with the rules of the
   :ref:`derived fields <needs_derive>`, each after every value it reads
   (a field of its own need or of another need, a field of a linked need, a back link),
   and those that call your own functions last, unless the function declares what it reads.
   Then the rules of the kind ``hash`` or ``fingerprint``, and those with ``after = "derived"``, are computed,
   each after the values it reads;
   a ``[[…]]`` of step 4 that reads one of their fields is not run (:ref:`needs_derive_scope`).
5. Link conditions are checked, against the computed values and the complete back links,
   and links to unknown needs are reported.
   Then the link lists are sorted for the output, and constraints are checked (:ref:`needs_constraints`).
   Then the needs are frozen, and :ref:`schema validation <schema_validation>`, every page,
   and the :ref:`needs_warnings` checks at the end of the build see their final values.

So the value of a field does not depend on the order of the documents, on the documents an incremental build re-read,
on ``-j``, on the order of the options in a directive, or on the order the fields are declared in.
A chain gives the chained value:

.. code-block:: rst

   .. req:: A
      :id: REQ_A
      :status: [[copy("status", "REQ_B")]]

   .. req:: B
      :id: REQ_B
      :status: [[copy("status", "REQ_C")]]

   .. req:: C
      :id: REQ_C
      :status: done

``REQ_A`` and ``REQ_B`` are ``done`` in every build.

Before the five steps above, each need is created as its document is read
(a need from a needs.json, by :ref:`needimport` or :ref:`needs_external_needs`, as it is loaded):
a field or link type it does not set takes its default, as its need type declares it (:ref:`needs_types_fields`),
and the links of a link type with ``copy`` are copied into ``links``,
so the links a ``needextend`` adds to such a link type are not copied
(``copy = true`` is deprecated: a :ref:`union <needs_derive_union>`, computed in step 2, holds them, a ``needextend``'s too).
The whole path of a need's values:

.. mermaid::
   :alt: A need's values, from what it sets, through its defaults and copied links when it is created, then needextend, the link fields, the back links, every other field, and the checks, to the frozen needs that schema validation sees

   flowchart LR
     subgraph created["When a need is created"]
       direction TB
       written["What the need sets:<br/>its directive's options, or its needs.json record"]
       defaults["Each field and link type it does not set takes its default:<br/>the first matching predicate, else the default,<br/>as its need type declares them"]
       copied["copy (deprecated): the links of a link type with copy = true<br/>are copied into links"]
     end
     subgraph post["Post-processing"]
       direction TB
       extend["needextend (step 1)"]
       link_fields["The link fields (step 2):<br/>their [[…]], #lt;#lt;…#gt;#gt; and #lt;{…}#gt;,<br/>and the rules of derived link types"]
       back["The back links are built,<br/>and the dead-link flags set (step 3)"]
       other_fields["Every other field (step 4):<br/>its [[…]], #lt;#lt;…#gt;#gt; and #lt;{…}#gt;, and the rules of derived fields,<br/>then the hash, fingerprint and after = derived rules"]
       checks["Link conditions, links to unknown needs reported,<br/>constraints (step 5)"]
     end
     frozen(["The needs are frozen:<br/>schema validation, every page, needs_warnings"])
     written --> defaults --> copied
     extend --> link_fields --> back --> other_fields --> checks
     created --> post --> frozen

What each built-in function reads, and so is computed after:

=====================================  ==============================================================================
call                                   reads
=====================================  ==============================================================================
``copy("x")``                          ``x`` of its own need (a back link too, such as ``links_back``)
``copy("x", "ID")``                    ``x`` of the need ``ID``
``copy("x", filter=…)``                ``x`` of the match with the lowest id; ``current_need`` is its own need
``copy("x", "ID", filter=…)``          ``x`` of the lowest-id match, else of ``ID``; ``current_need`` is ``ID``
``calc_sum("x")``                      ``x`` of every need, its own included
``calc_sum("x", filter=…)``            ``x`` of every need the filter keeps
``calc_sum("x", links_only=True)``     its own ``links``, and ``x`` (and the filter's fields) of each linked need
``check_linked_values(…, "x", …)``     its own ``links``, and ``x`` (and the filter's fields) of every linked need
``links_from_content()``               the need's content
``links_from_content(filter=…)``       the filter's fields of each need the content references
``links_from_filter(filter)``          the filter's fields of every need; ``current_need`` is its own need
``links_from_match("x", "y")``         ``y`` of its own need, and ``x`` (and the filter's fields) of every need
``<<[cond]:a, b>>``                    the fields of its own need that any of its conditions names, evaluated or not
=====================================  ==============================================================================

And what each :ref:`derive rule <needs_derive>` reads:

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - rule
     - reads
   * - ``copy``, ``field = "x"``
     - ``x`` of its own need
   * - ``copy``, ``field = "x"``, ``from = "ID"``
     - ``x`` of the need ``ID``
   * - ``copy``, ``sum``, ``count``, ``min``, ``max``, ``any``, ``all`` or ``collect``, ``over = "<t>"``
     - its own ``<t>`` (or ``<t>_back``), and ``field`` and the names of ``where`` and ``test``
       on each need it names
   * - ``min`` or ``max`` with ``transitive = true``
     - ``field`` and the names of ``where`` on every need ``over`` reaches (and on its own, with ``include_self``)
   * - ``hash``, ``fields = [...]``
     - the listed fields of its own need, after every other rule
   * - ``fingerprint``
     - every name it includes (less ``exclude``) of its own need, after every other rule
   * - ``links``, ``where = …``
     - the names of ``where`` on every need (and part)
   * - ``links`` or ``copy``, ``join = { field = "x", equals = "y" }``
     - ``y`` of its own need, and ``x`` (``copy``'s ``field`` too, and the names of ``where``) on every need
   * - ``content_links``
     - the need's content (or that of the need ``from`` names), and the names of ``where`` on each need it references
   * - ``union``, ``fields = [...]``
     - the listed link types of its own need, each computed before it

A ``filter`` that names only values final before its step is evaluated before the step, so its matches are known:
values nothing computes, and, in step 4, the link fields and back links of steps 2 and 3.
One that names a value computed in the same step makes every need a candidate, and the call is computed after
that field and ``x`` on every need.
A filter reads the needs themselves, so only these rules order what it reads;
the check at run time (:ref:`needs_derive_scope`) sees a filter's reads in a step with a call computed after
the built-in functions, the only step where a filter can read a value not computed yet.

.. _needs_id_order:

The needs of a set are read in need-id order, comparing ids as strings, by code point
(``REQ_10``, ``REQ_2``, ``REQ_9``), where a sorted link list, of step 5 and of ``needs.json``,
is in natural order (``REQ_2``, ``REQ_9``, ``REQ_10``):
the candidates of a ``calc_sum`` or a ``filter``, those of a rule's ``join`` and of a ``links`` rule,
and a back link list.
A link list is read in the order it is written, followed by the links a ``needextend`` added;
a link written twice is read twice, so a ``calc_sum`` with ``links_only`` adds its value twice.
The link lists are sorted, and a link written twice kept once, only in step 5.

A ``check_linked_values``, or a ``calc_sum`` with ``links_only``, in a link field
of a need whose ``links`` are computed too (``:links: REQ_1, [[copy("links", "REQ_2")]]``)
cannot know in step 2 which needs those links will name,
the written ones included,
so it reads ``x`` and the filter's fields as on every need, not only on the linked ones:
it is computed after each link field of step 2 that computes one of them, on any need;
it is not run when one is a back link, a dead-link flag, or a field computed in step 4 on any need
(:ref:`needs_derive_scope`);
and a field no need computes is read as written.

Your own functions that do not :ref:`declare what they read <dynamic_functions_reads>`
run after every built-in function of their step, in :ref:`need-id order <needs_id_order>`, then by field.
They read the values the built-in functions computed
(but for a call whose filter cannot be read, which runs among them, see below);
a built-in function that reads a field such a function computes, through an argument or a filter,
reads it before it is computed, and one of your functions reading what one after it computes reads it too
early: both are reported as they happen (:ref:`needs_derive_scope`), and keep the value they computed.
A function that declares what it reads is computed like a built-in one instead,
after what it declares and before the values that read it.
A function of your own in a link field, such as sphinx-test-reports' ``tr_link`` (which declares its reads),
runs in step 2, so its links are in the back links of step 3
(its nearest built-in form is :ref:`links_from_match`: see :ref:`needs_derive_join`).
A :ref:`union <needs_derive_union>` over a link type an undeclared function computes is computed among your
functions, right after the last one filling a member of it, in that order:
your functions after it read it complete, those before it read it empty (reported as they run),
and a built-in function reading it in step 2 is not run, and reported.
A ``filter`` that names ``needs``, or reads ``current_need`` by a key that is not written out,
cannot be ordered either: its call runs with your own functions.
``calc_sum``'s filter may name ``needs`` (every need, as in the filter of a view),
but such a filter is evaluated on every need for every need it is tested on,
and only Sphinx-Needs evaluates it: rather declare a flag on each need and filter on the flag
(a derived ``any`` over the links the filter would search, see :ref:`needs_derive`).

.. _needs_derive_cycle:

Cycles
++++++

A value that reads itself, directly or through other computed values, cannot be computed.
No field on such a cycle is computed.
A link or array field keeps the items written in it and loses the computed ones
(``:links: LIT_1, [[copy("links")]]`` keeps ``LIT_1``);
any other field, and a list with nothing written, is left empty
(``None``, or for a field that is not nullable ``""``, ``0``, ``False`` or ``[]``).
Each field on the cycle is reported as ``needs.derive_cycle``, once per field, naming the needs:

.. code-block:: text

   index.rst:4: WARNING: dynamic function 'copy' for option 'summary' is on a cycle:
   'summary' on 2 needs (CYC_A, CYC_B); the field is left empty [needs.derive_cycle]

A value computed from a field on a cycle is computed from the value it holds, and is not reported.
A result takes the type of the field holding it, as an authored value does:
an integer a call returns, or a variant gives, is a float in a ``number`` field (``3.0``),
and stays an integer in an ``integer`` field.
A field whose call fails, or returns a result the field cannot hold, holds the same as a field on a cycle
(``LIT_1, [[copy("hours")]]`` in a link field keeps ``LIT_1``), and the call is reported as ``needs.dynamic_function``.
A sum over every need includes the need that holds it,
so ``:hours: [[calc_sum("hours")]]`` reads its own value and is a cycle;
sum into another field, or give a ``filter`` that excludes the need.
A ``filter`` that names a computed field makes every need a candidate,
so it can make a cycle that the filter itself would have excluded; the message then names the filter.
So do a need's own computed links, for a ``check_linked_values`` or ``links_only`` sum in a link field
(see :ref:`needs_processing_order`); the message then names the links.
Filter on a value that is not computed, or break the cycle.
A filter on values that are not computed but keeps the need itself, such as ``type == 'req'`` in a ``req``,
is a cycle too, and its message names the filter.
A variant whose condition reads the field it sets, such as ``:status: <<[status == "open"]:open, closed>>``,
is a cycle too.

.. _needs_derive_scope:

Reads that cannot be ordered
++++++++++++++++++++++++++++

These reads are reported as ``needs.derive_scope``:

- a ``[[…]]`` or ``<<…>>`` of a link field that reads a computed field that is not a link field, a back link,
  or ``has_dead_links`` or ``has_forbidden_dead_links``,
  all of which are final only after step 2 (they are computed, or set with the back links, after it):
  the call is not run (a variant's condition is not evaluated),
  and the field keeps only the links written in it
  (a ``check_linked_values`` or ``links_only`` sum whose need computes its ``links`` too
  reads such a field on any need, see :ref:`needs_processing_order`);
- a ``need.<field>`` :ref:`argument <dynamic_functions_need_arguments>` that selects what the call reads,
  while the field is computed in the same step: the call is not run,
  and its field keeps the items written in it (a link or array field) or is left empty;
- a ``needextend`` filter that names a field a ``[[…]]``, ``<<…>>`` or ``<{…}>`` computes:
  the filter sees the value from before it is computed, once for each ``needextend`` carrying it;
- a built-in function or rule of step 2 that reads a :ref:`union <needs_derive_union>`
  over a link type your own function, or a call whose filter cannot be read, computes,
  or such a call computed before the union whose filter names it:
  the union is computed after them, right after the last one filling a member of it,
  so the call is not run, and its field keeps the links written in it -- a rule's is left empty,
  and a ``links`` rule is reported on every need computing it;
- a built-in function or rule that reads a value your own function (one that does not
  :ref:`declare what it reads <dynamic_functions_reads>`), or a call whose filter cannot be read, computes,
  before it is computed: through an argument, or through its filter or ``where``;
- your own function, or a call whose filter cannot be read, that reads a value computed after it:
  by such a call later in the step, a union computed after them, or a later step;
- a function that declares what it reads, reading a value computed in its own step that its declaration does not
  name, computed yet or not.

A field whose call is not run reads nothing, so it is on no cycle; a value computed from it reads what it holds.
The last three are found as the calls run, and change no value: the reader computes what it computed before,
from what it read, and is told.
The built-in functions note each field they read through an argument, and while your own function runs,
or a filter or ``where`` of a built-in function or rule is evaluated in a step with a call computed after the
built-in functions, every read of a need's field is seen: a read of a value not computed yet at that moment
is reported with its cause (a filter whose ``and`` stops before the value reads nothing).
Each reader is one warning per cause, naming the needs it read
-- your own function once for all its calls computing a field, a built-in call or rule once for every need it
computes the field on:

.. code-block:: text

   index.rst:4: WARNING: derive rule 'links' for option 'via' on 4 needs (REQ_1, REQ_2, SPEC_1 and 1 more)
   read 'blocks' on need 'SPEC_1' before it was computed: it is computed by your own function
   'my_links', which runs after the built-in functions [needs.derive_scope]

Declare what the function reads (:ref:`dynamic_functions_reads`), and the readers wait for it.
Should the cause be neither your own function, nor a call whose filter cannot be read,
nor a union computed after them, nor a later step,
the order itself missed the read, and the message asks you to report it.

Move the read to a value that is final earlier,
or write "set X when computed Y says so" as a ``[[…]]`` on X instead of as a ``needextend``.
A ``predicates`` entry of :ref:`needs_fields` that names a computed field is not reported yet.
To silence either warning, add its type to Sphinx's ``suppress_warnings``:

.. code-block:: python

   suppress_warnings = ["needs.derive_cycle", "needs.derive_scope"]

.. _needs_variant_support:

Variant functions
=================

.. versionadded:: 1.0.2

Needs variants add support for variants handling on need options. |br|
The support for variants options introduce new ideologies on how to set values for need fields.

To implement variants options, you can set a need field to a variant definition or multiple variant definitions.
A variant definition can look like ``var_a:open`` or ``['name' in tags]:assigned``.

.. important::

   To use variants options, you must enable the feature for a need field by setting the
   :ref:`needs_fields` or :ref:`needs_links` configuration parameter's ``parse_variants`` option to ``True`` for the specific field.

A variant definition has two parts: the **rule or key** and the **value**.
For example, if we specify a variant definition as ``var_a:open``, then ``var_a`` is the key and ``open`` is the value.
On the other hand, if we specify a variant definition as ``['name' in tags]:assigned``, then ``['name' in tags]`` is the rule
and ``assigned`` is the value.

Rules for specifying variant definitions
----------------------------------------

* Variants must be wrapped in ``<<`` and ``>>`` symbols, like ``<<var_a:open>>``.
* Variants gets checked from left to right.
* When evaluating a variant definition, we use data from the current need object,
  `Sphinx-Tags <https://www.sphinx-doc.org/en/master/man/sphinx-build.html#cmdoption-sphinx-build-t>`_,
  and :ref:`needs_variant_data` as the context for filtering.
  Sphinx tags are injected under the name ``build_tags`` as a set of strings.
* You can set a *need option* to multiple variant definitions by separating each definition with either
  the ``,`` symbol, like ``var_a:open, ['name' in tags]:assigned``.|br|
  With multiple variant definitions, we set the first matching variant as the *need option's* value.
* When you set a *need option* to multiple variant definitions, you can specify the last definition as
  a default "variant-free" option which we can use if no variant definition matches.
  Example; In this multi-variant definitions, ``[status in tags]:added, var_a:changed, unknown``,
  *unknown* will be used if none of the other variant definitions are True.
* If you prefer your variant definitions to use rules instead of keys, then you should put your filter string
  inside square brackets like this: ``['name' in tags]:assigned``.
* Blanks around a key are ignored, before its ``:`` as after it, so ``<<var_a :open>>`` is ``<<var_a:open>>``.
  Inside square brackets blanks are kept, so ``[ var_a ]:open`` does not name ``var_a``.
* For multi-variant definitions, you can mix both rule and variant-named options like this:
  ``[author["test"][0:4] == 'me']:Me, var_a:Variant A, Unknown``

.. versionchanged:: 9.5.0

   A ``<<`` with no ``>>`` anywhere after it opens no variant: it is text, and the value is
   kept as written, with one ``needs.unclosed_function`` warning where it is written.
   ``a << b`` is the text ``a << b``, where the ``<<`` ate the text after it; in an array
   field, and in a link field where the ``<<`` starts an item, a ``,`` after it ends the item.
   A boolean, integer or number value is refused as before, with no such warning.
   There is no escape syntax: for literal text, turn the parsing off for the field
   (no ``parse_variants`` in its declaration in :ref:`needs_fields` or :ref:`needs_links`),
   or add ``"needs.unclosed_function"`` to ``suppress_warnings``.

To implement variants options, you must configure the following in your ``conf.py`` file:

* :ref:`needs_fields` and/or :ref:`needs_links` with the ``parse_variants`` option set to ``True`` for the specific field.
* :ref:`needs_variants`

Use Cases
---------

There are various use cases for variants options support.

Use Case 1
~~~~~~~~~~

In this example, you set the :ref:`needs_variants` configuration that comprises pre-defined variants assigned to
"filter strings".
You can then use the keys in your ``needs_variants`` as references when defining variants for a *need option*.

For example, in your ``conf.py``:

.. code-block:: python

   needs_fields = {
       "status": {
           "parse_variants": True,
       },
   }

   needs_variants = {
     "var_a": "'var_a' in build_tags"  # filter_string, check for Sphinx tags
     "var_b": "assignee == 'me'"
   }

In your ``.rst`` file:

.. code-block:: rst

   .. req:: Example
      :id: VA_001
      :status: <<var_a:open, var_b:closed, unknown>>

From the above example, if a *need option* has variants defined, then we get the filter string
from the ``needs_variants`` configuration and evaluate it.
If a variant definition is true, then we set the *need option* to the value of the variant definition.

Use Case 2
~~~~~~~~~~

In this example, you can use the filter string directly in the *need option's* variant definition.

For example, in your ``.rst`` file:

.. code-block:: rst

   .. req:: Example
      :id: VA_002
      :status: <<['var_a' in tags]:open, [assignee == 'me']:closed, unknown>>

From the above example, we evaluate the filter string in our variant definition without referring to :ref:`needs_variants`.
If a variant definition is true, then we set the *need option* to the value of the variant definition.

Use Case 3
~~~~~~~~~~

In this example, you can use defined tags (via the `-t <https://www.sphinx-doc.org/en/master/man/sphinx-build.html#cmdoption-sphinx-build-t>`_
command-line option or within conf.py, see `here <https://www.sphinx-doc.org/en/master/usage/configuration.html#conf-tags>`_)
in the *need option's* variant definition.

First of all, define your Sphinx-Tags using either the ``-t`` command-line ``sphinx-build`` option:

.. code-block:: bash

   sphinx-build -b html -t tag_a . _build

or using the special object named ``tags`` which is available in your Sphinx config file (``conf.py`` file):

.. code-block:: python

   tags.add("tag_b")   # Add "tag_b" which is set to True

In your ``.rst`` file:

.. code-block:: rst

   .. req:: Example
      :id: VA_003
      :status: <<['tag_a' in build_tags and 'tag_b' in build_tags]:open, closed>>

From the above example, if a tag is defined, the plugin can access it in the filter context when handling variants.
If a variant definition is true, then we set the *need option* to the value of the variant definition.

.. note:: Undefined tags are false and defined tags are true.

Below is an implementation of variants for need options:

.. syntax-example::

   .. req:: Variant options
      :id: VA_004
      :status: <<['variants' in tags and not collapse]:enabled, disabled>>
      :tags: variants;support
      :collapse:

      Variants for need options in action

.. _needs_variant_data_references:

Variant data references
=======================

.. versionadded:: 8.2.0

In addition to :ref:`variant functions <needs_variant_support>` (``<<...>>``),
you can inject values directly from :ref:`needs_variant_data` into a need field
using the ``<{ ... }>`` syntax.
The referenced value is looked up and substituted into the field value.

.. important::

   This feature uses the same enablement as variant functions:
   you must set the :ref:`needs_fields` or :ref:`needs_links` configuration
   parameter's ``parse_variants`` option to ``True`` for the specific field.

Rules for variant data references
---------------------------------

* References must be wrapped in ``<{`` and ``}>`` symbols, like ``<{ var.cpu }>``.
* The reference must be a dotted path rooted at the ``var`` namespace, which
  exposes the :ref:`needs_variant_data`,
  via key lookup via dot notation (``var.build.optimization``).
* Accessing a missing key, or a path that does not resolve to a leaf value will emit a warning.
* The resolved value is type-validated against the schema of the field
  (or, for array fields, against the schema of the array items).
  A warning is emitted if the type does not match.
* References can be used for scalar, string, array, and link fields.
* For string fields, a reference can be embedded within surrounding text, and the
  parts are joined with spaces.
  For non-string scalar fields, the reference must make up the entire value, so
  that the resolved value keeps its native type (e.g. an integer).

.. versionchanged:: 9.5.0

   A ``<{`` with no ``}>`` anywhere after it opens no reference: it is text, and the value is
   kept as written, with one ``needs.unclosed_function`` warning where it is written
   (``<{ var.x`` was looked up as if closed); a closed reference is read as before.
   A boolean, integer or number value is refused as before, with no such warning.
   There is no escape syntax: for literal text, turn the parsing off for the field
   (no ``parse_variants`` in its declaration in :ref:`needs_fields` or :ref:`needs_links`),
   or add ``"needs.unclosed_function"`` to ``suppress_warnings``.

Use Cases
---------

In your ``conf.py``, enable ``parse_variants`` for the fields you want to use
references in, and define the :ref:`needs_variant_data`:

.. code-block:: python

   needs_variant_data = {
       "platform": "arm",
       "build": {"opt_level": 2},
   }

   needs_fields = {
       "arch": {
           "schema": {"type": "string"},
           "parse_variants": True,
       },
       "opt": {
           "schema": {"type": "integer"},
           "parse_variants": True,
       },
   }

In your ``.rst`` file, reference the variant data within field values:

.. code-block:: rst

   .. req:: Example
      :id: VD_001
      :arch: <{ var.platform }>
      :opt: <{ var.build.opt_level }>

In the example above, ``arch`` resolves to the string ``"arm"`` and ``opt``
resolves to the integer ``2``.

A reference can also be embedded within a larger string value:

.. code-block:: rst

   .. req:: Example
      :id: VD_002
      :arch: platform is <{ var.platform }>

Here ``arch`` resolves to ``"platform is arm"``.
