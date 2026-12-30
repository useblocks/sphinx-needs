.. _config:

Configuration
=============

.. page-summary::

   Every ``needs_*`` option of ``conf.py`` or a ``ubproject.toml`` file -- need types, fields and link
   types, IDs, variants, diagrams, tables, layouts, imports, ``needs.json`` export, constraints and
   schema validation -- plus the warnings a build can emit and how to keep incremental builds working.

All root configurations take place in your project's :external+sphinx:ref:`conf.py file <build-config>`.

Activation
----------

Add **sphinx_needs** to your extensions.

.. code-block:: python

   extensions = ["sphinx_needs",]

Available sphinx-needs options are then listed below, that can be added to your **conf.py** file.

.. versionadded:: 4.1.0

   Configuration can also be specified via a `toml file <https://toml.io>`__.
   See :ref:`needs_from_toml` for more details.

.. _config-warnings:

Build Warnings
--------------

sphinx-needs is designed to be durable and only except when absolutely necessary.
Any non-fatal issues during the build are logged as Sphinx warnings.

If you wish to "fail-fast" during a build, see the `--fail-on-warning <https://www.sphinx-doc.org/en/master/man/sphinx-build.html#cmdoption-sphinx-build-W>`__ command-line option
(in sphinx 8.1 ``--exception-on-warning``).

You can also use this in conjunction with the `suppress_warnings <https://www.sphinx-doc.org/en/master/usage/configuration.html#confval-suppress_warnings>`__ configuration option,
to suppress specific warnings.

Find below a list of all warnings, which can be suppressed:

.. need-warnings::

.. _`inc_build`:

Incremental build support
-------------------------

Sphinx does not use its incremental build feature, if you assign functions directly to Sphinx options.
To avoid this, please use the :ref:`Sphinx-Needs API <api_configuration>` to register functions directly.

This would allow Sphinx to perform incremental builds which are much faster as compared to full builds.

**Example configuration**

.. code-block:: python

   # conf.py

   # Defining one or more functions in conf.py is fine
   def my_custom_warning(need, log):
       # some checks
       return False

   def my_dynamic_function(app, need, needs):
       return "some text"

   # This assignment will deactivate incremental build support inside Sphinx
   needs_warnings = {
      'my_warning_no_inc_build': my_custom_warning
   }

   # Better, register the function via Sphinx-Needs API
   from sphinx_needs.api.configuration import add_warning, add_dynamic_function
   def setup(app):
      add_warning(app, 'my_warning', my_custom_warning)
      add_dynamic_function(app, my_dynamic_function)

.. hint::

   You are free to use e.g. ``needs_warnings`` and ``add_warning()`` together in a **conf.py** file.
   **Sphinx-Needs** creates internally a final list of elements defined by config-var and api-call.

   However, you should not use the same ``id`` in a config-var and the related api-call, as this would create
   the related element twice.

Options
-------

All configuration options starts with the prefix ``needs_`` for **Sphinx-Needs**.

.. _`needs_from_toml`:

needs_from_toml
~~~~~~~~~~~~~~~

.. versionadded:: 4.1.0

This configuration takes the (relative) path to a `toml file <https://toml.io>`__ which contains some or all of the needs configuration (configuration in the toml will override that in the :file:`conf.py`).
The file is read as `TOML 1.1 <https://toml.io/en/v1.1.0>`__ (ub-project 1.3.0, which Sphinx-Needs 9.3.0 requires); sphinx-mounts reads it so from 0.4.0.
Taplo-based editor tooling may still flag the syntax TOML 1.1 adds.

.. code-block:: python

   needs_from_toml = "ubproject.toml"

Configuration in the toml can contain any of the options below, under a ``[needs]`` section,
but with the ``needs_`` prefix removed.
For example:

.. code-block:: toml

   [needs]
   id_required = true
   id_length = 3
   types = [
      {directive="req", title="Requirement", prefix="R_", color="#BFD8D2", style="node"},
      {directive="spec", title="Specification", prefix="S_", color="#FEDCD2", style="node"},
   ]

The exception is :ref:`needs_functions`, because it holds Python callables, which a toml file cannot hold:
a ``functions`` key in the toml is ignored, with a warning.

To specify a different `root table path <https://toml.io/en/v1.1.0#table>`__ to read from in the toml file, use the ``needs_from_toml_table`` option.
For example to read from a ``[tool.needs]`` table:

.. code-block:: python

   needs_from_toml_table = ["tool"]

A relative path given in the toml file for an option that names a file or folder sphinx-needs reads or writes —
:ref:`needs_file`, :ref:`needs_css`, :ref:`needs_template_folder`, :ref:`needs_variant_data_file`,
the ``json_path`` of :ref:`needs_external_needs`, :ref:`needs_schema_definitions_from_json` and :ref:`needs_schema_debug_path` —
is resolved relative to the directory containing the toml file, not the one containing the :file:`conf.py` file.

.. _`needs_from_toml_extend`:

**A file that extends another.** A top-level ``extend`` key names one base file, relative to the file that declares it,
and the base may extend a further file, as in `ubCode <https://ubcode.useblocks.com/>`__:

.. code-block:: toml

   # ubproject.toml
   extend = "../shared/base.toml"   # the need types, links and fields live there

   [needs]
   build_json = true

Sphinx-Needs reads the whole chain, through `ub-project <https://pypi.org/project/ub-project/>`__, and merges it as ubCode does:
each ``[needs]`` key is taken whole from the nearest file that sets it, so a project's ``types`` replace its base's ``types``
rather than adding to them, and a key the project does not set is the base's;
``variant_data`` and ``[variants] data`` are merged key by key at every level, and the nearest ``data_file`` wins.
A relative path is resolved at the directory of the file that sets it, the base's own directory for a path the base sets.
For a :file:`ubproject.toml` that is a symlink, ``extend`` is followed from the directory of the link, as ubCode follows it,
while a relative path the file itself sets is resolved, as before, at the directory of the file the link points to.
Each file's keys are held to their types once merged, not file by file:
a base's value of the wrong type that the project replaces is not reported, where ubCode refuses it
(the ``variant_data`` and ``variant_data_file`` keys and the ``[variants]`` table excepted, which are checked in every file).
A cycle, a missing or invalid base, and an ``extend`` that is not one path naming a file are each reported
as an ``Error loading 'needs_from_toml' file`` warning (``needs.config``), and nothing of the file is read, as for an unreadable file.
With :ref:`needs_from_toml_table <needs_from_toml>` set, ``extend`` is **not** followed,
since ubCode's ``extend`` is a top-level key of a ``ubproject.toml``;
a top-level ``extend``, or one in the prefixed table, is then reported once as a ``needs.config`` warning.

.. _`needs_from_toml_variants`:

Variant data: the ``[variants]`` table
++++++++++++++++++++++++++++++++++++++

.. versionadded:: 9.0.0

The variant data of :ref:`needs_variant_data` and :ref:`needs_variant_data_file` has a table of its own in the toml file,
``[variants]``, which other tools reading the same file share:

.. code-block:: toml

   [variants]
   data_file = "variants/base.json"  # a JSON file, relative to this file's directory
   [variants.data]                   # deep-merged over the file: these values win
   edition = "pro"

``data`` is the inline table (:ref:`needs_variant_data`) and ``data_file`` the file (:ref:`needs_variant_data_file`);
either may be given alone. Any other key in ``[variants]`` is ignored and reported as a ``needs.variants_unknown_key`` warning.
A toml file may hold ``[variants]`` and no ``[needs]`` table at all: it is read,
and even an empty ``[variants]`` stops the warning a toml file without a ``[needs]`` table otherwise gets.

**The legacy location.** Before ``[variants]`` existed, the same two values were read from the ``[needs]`` table,
as ``variant_data`` and ``variant_data_file``, and they still are.
A build with ``-v`` says, for each key, when the data comes from there.
A later release will deprecate the legacy location, so move the two keys when convenient:

.. code-block:: toml

   # the legacy location
   [needs]
   variant_data_file = "variants/base.json"
   [needs.variant_data]
   edition = "pro"

   # the same data in [variants]
   [variants]
   data_file = "variants/base.json"
   [variants.data]
   edition = "pro"

**One location is read, whole.** When ``[variants]`` holds ``data`` or ``data_file``, both values come from ``[variants]``:
a ``variant_data`` or ``variant_data_file`` left in ``[needs]`` is ignored, with one ``needs.variant_data_location`` warning per key.
A file from one table is never merged under an inline table from the other.

**conf.py and -D, key by key.** As for every other option, the toml overrides :file:`conf.py` one key at a time:
a ``needs_variant_data`` in :file:`conf.py` still applies when the location read sets no inline table,
and a ``needs_variant_data_file`` when it sets no file; the file is then loaded and the inline table merged over it, as usual.

**-D needs_variant_data_file swaps the file, never the table.**
``-D needs_variant_data_file=...`` replaces the data file of the location read, ``[variants]`` or ``[needs]``,
without opening the toml's own file, and that location's inline table is still merged over it,
so a project on the legacy location keeps its ``[needs.variant_data]``.
It never decides the location: the location, the refusals and the warnings are those of the toml as written,
and with neither location declared the override file is the whole of the toml's variant data
(a :file:`conf.py` ``needs_variant_data`` still merges over it, key by key as above).
A relative path is resolved against the :file:`conf.py` directory, and an empty value, ``-D needs_variant_data_file=``, means no file:
the toml's file is replaced by none, also without being opened, and the location's inline table is used without a file.

**With needs_from_toml_table**, the prefix applies to both tables:
with ``needs_from_toml_table = ["tool"]`` they are ``[tool.needs]`` and ``[tool.variants]``,
which is what lets the configuration live in a :file:`pyproject.toml`, whose top level is reserved for other uses.
A top-level ``[variants]`` is then someone else's table, and is not read.

.. code-block:: toml

   # pyproject.toml, with needs_from_toml = "pyproject.toml" and needs_from_toml_table = ["tool"]
   [tool.needs]
   id_required = true

   [tool.variants.data]
   edition = "pro"

A ``variants`` key that is not a table, an inline table that is not valid variant data,
a ``data_file`` that is not one non-empty path, or a data file that is missing
or does not hold valid variant data fails the build, naming the toml file and the table.
So does a ``variant_data`` that is not a table, or a ``variant_data_file`` that is not a string,
in the ``[needs]`` table that ``[variants]`` makes ignored, as ubCode refuses it.
Both warnings above can be suppressed on their own, see :ref:`config-warnings`.

.. note::

   `ubCode <https://ubcode.useblocks.com/>`__ reads ``[variants]`` from 0.37.0,
   and `sphinx-mounts <https://sphinx-mounts.useblocks.com/>`__ from 0.3.0.
   A project that is also checked by an earlier ubCode, or built with an earlier sphinx-mounts,
   keeps its variant data in ``[needs]`` until it moves to a release of that tool that reads ``[variants]``.

.. _`needs_include_needs`:

needs_include_needs
~~~~~~~~~~~~~~~~~~~

Set this option to False, if no needs should be documented inside the generated documentation.

Default: **True**

.. code-block:: python

   needs_include_needs = False

.. _`needs_directive_name`:

needs_directive_name
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.3.0

Whether a need type's bare directive, ``.. <directive>::``, is its need when another directive has the same name,
from another extension (such as sphinx-design's ``step``) or a Sphinx domain (such as ``py:data``, which a bare
``.. data::`` runs).
Every need type is also written ``.. need:<directive>::``, which is always its need (:ref:`need_qualified`).

.. list-table::
   :header-rows: 1
   :widths: 15 55 30

   * - Value
     - bare ``.. step::``
     - ``.. need:step::``
   * - unset (default)
     - as ``"claim"``, and the clash is one ``needs.directive_name_clash`` warning
     - the need
   * - ``"claim"``
     - the need, over the other directive (not over a ``std`` or primary-domain directive, see below)
     - the need
   * - ``"yield"``
     - the other directive (docutils' own included, such as ``image``); the need where no other directive has the name
     - the need
   * - ``"qualified"``
     - never the need
     - the need

Unset behaves as ``"claim"``, which is what a need type has always done.
A need type's own ``directive_name`` (its :ref:`needs_types` entry) wins over this option for that type.
Any other value is a ``needs.config`` warning, and is ignored.

.. code-block:: toml

   [needs]
   directive_name = "yield"

   # sphinx-design's step stays sphinx-design's; the need type is written `.. need:step::`
   [needs.types.step]
   title = "Step"
   prefix = "ST_"

**The clash warning.** While neither this option nor the type's ``directive_name`` is given,
a need type that takes the name of another directive is one warning when its directive is registered::

   WARNING: need type 'step': the directive name 'step' is also the directive sphinx_design.steps.StepDirective; a bare '.. step::' is the need. Set needs_directive_name (or the type's directive_name) to 'claim' to keep it so, or to 'yield' to leave the bare name to the other directive and write '.. need:step::' for the need [needs.directive_name_clash]

It replaces Sphinx's own ``directive 'step' is already registered and will not be overridden [app.add_directive]``,
which said the opposite of what happens: the need does take the name.
A project that suppresses ``app.add_directive`` (or ``app``) gets neither,
and ``needs.directive_name_clash`` in ``suppress_warnings`` silences this one alone.
A need type named as a directive of the ``std`` domain or of the ``primary_domain`` (``glossary``, ``data``)
was never usable bare, as Sphinx looks a domain up first, and nothing said so; it is now reported the same way
(``a bare '.. data::' runs it``). Giving the option, any value, says the clash is meant, and it is not reported.

**When "another directive has the name" is decided.** When the need type's directive is registered:
at ``config-inited`` (priority 500) for a configured type,
and at the :func:`~sphinx_needs.api.configuration.add_need_type` call for a type an extension adds
(at its documented time, a ``config-inited`` handler).
By then every extension's ``setup()`` has run, so a directive registered in ``setup()``,
such as sphinx-design's ``step``, is seen whatever the order of ``extensions``.
A directive registered after that is not seen, and replaces the bare need whatever the value, as it did before:
one a ``config-inited`` handler registers after sphinx-needs' has run
(a priority above 500, or 500 in an extension listed after ``sphinx_needs`` in ``extensions``,
as sphinx-design's ``sd_custom_directives`` are),
or one registered at ``builder-inited`` or later.
Sphinx warns about it (``app.add_directive``) only when it is registered without ``override=True``.
A directive of docutils that Sphinx does not register itself (``image``, ``role``, ``raw``, ``table``, ...) is the
other directive under ``"yield"``, but is not reported while the option is unset: Sphinx's warning never saw it,
and a need type of that name takes it silently, as before.

.. _`needs_id_length`:

needs_id_length
~~~~~~~~~~~~~~~

This option defines the length of an automated generated ID (the length of the prefix does not count).

Default: **5**

.. code-block:: python

   needs_id_length = 3

.. _`needs_types`:

needs_types
~~~~~~~~~~~

The option allows the setup of own need types like bugs, user_stories and more.

By default it is set to:

.. code-block:: python

   needs_types = [dict(directive="req", title="Requirement", prefix="R_", color="#BFD8D2", style="node"),
                  dict(directive="spec", title="Specification", prefix="S_", color="#FEDCD2", style="node"),
                  dict(directive="impl", title="Implementation", prefix="I_", color="#DF744A", style="node"),
                  dict(directive="test", title="Test Case", prefix="T_", color="#DCB239", style="node"),
                  # Kept for backwards compatibility
                  dict(directive="need", title="Need", prefix="N_", color="#9856a5", style="node")
              ]

``needs_types`` is a list of dictionaries where each dictionary must contain the following items:

* **directive**: Name of the directive. For instance, you can use "req" via ``.. req::`` in documents
* **title**: Title, used as human readable name in lists
* **prefix**: A prefix for generated IDs, to easily identify that an ID belongs to a specific type. Can also be ""
* **color**: A color as hex value. Used in diagrams and some days maybe in other representations as well. Can also be ""
* **style**: A plantuml node type, like node, artifact, frame, storage or database. See `plantuml documentation <http://plantuml.com/deployment-diagram>`__ for more.
* **inherits**, **fields**, **links** (optional): the fields and link types the type declares anew for its needs, see :ref:`needs_types_fields`.
* **id_regex** (optional): a regular expression the id of every need of the type matches, beside :ref:`needs_id_regex` (below).
* **directive_name** (optional): ``"claim"``, ``"yield"`` or ``"qualified"``, whether a bare ``.. <directive>::`` is the
  type's need where another directive has the name too; it wins over :ref:`needs_directive_name` for this type.

Every need type is also written ``.. need:<directive>::`` (:ref:`need_qualified`), so a ``directive`` cannot have a ``:``:
such an entry is a ``needs.config`` warning, and is ignored.

A type's ``id_regex`` is matched as :ref:`needs_id_regex` is, where it is: it accepts an id whose local id
matches, or which matches as a whole, where :ref:`needs_namespaced_ids` is on (:ref:`namespaced_ids`; so it
cannot refuse a namespace then), with Python's ``re.match``,
so it is anchored at the start of the id and open at its end (``"REQ_"`` accepts ``REQ_001`` and refuses ``XREQ_001``;
end it with ``$`` to anchor the end too), on an id given in the need or generated from the type's ``prefix``,
and never on a need :ref:`needimport` imports or :ref:`needs_external_needs` loads.
The id of a need matches :ref:`needs_id_regex`, its type's ``id_regex``, and that of every type its type inherits from
(through ``inherits``): a type narrows the ids of the type it inherits from, never widens them.
A need whose id does not match is not created, as for :ref:`needs_id_regex`, one ``needs.create_need`` warning
naming the pattern and the type that gives it::

   Need could not be created: Given ID 'XYZ_S01' does not match the id_regex 'REQ_' of need type 'req', which need type 'safety_req' inherits

To report such ids and keep the needs instead, use a schema rule with a ``pattern`` on ``id``.
A pattern that is not a regular expression is one ``needs.type_conflict`` warning, and is ignored::

   needs_types['req'] has an id_regex 'REQ_[' that is not a regular expression (unterminated character set at position 4); the key is ignored

A configured ``needs_types`` replaces the default types once one of its entries gives a ``title`` or a ``prefix``.
An entry naming a default type (``req``, ``spec``, ``impl``, ``test`` or ``need``) with neither of the two
is that type, narrowed: it takes the ``title``, ``prefix``, ``color`` and ``style`` it leaves out,
and its own ``inherits``, ``fields`` and ``links`` apply.
A ``needs_types`` made only of such entries keeps every default type, in the order above, each narrowed by its entry,
which is how a default type gets a field declaration or a rule of its own:

.. code-block:: toml

   [needs.fields.linked]
   schema = { type = "integer" }

   # the default type req, counting its links; spec, impl, test and need are kept
   [needs.types.req.fields.linked]
   derive = { kind = "count", over = "links" }

Beside an entry giving a ``title`` or a ``prefix``, the list given is the project's need types, as without such entries:
an entry naming a default type with neither is that default, filled, at its own position, and the other defaults do not exist.
A bare entry is filled from the default type, never from another entry naming the same directive:
in a list naming the directive twice, the later entry is used, as for any directive declared twice (and reported).

.. _needs_types_extension:

An entry naming a need type an extension adds (with :func:`~sphinx_needs.api.configuration.add_need_type`,
such as sphinx-test-reports' ``testfile``, ``testsuite`` and ``testcase``) narrows that type, as one naming a default type does,
with or without a ``title`` and a ``prefix``: the keys the entry gives win,
the ``title``, ``prefix``, ``color`` and ``style`` it leaves out are the extension's,
and its ``inherits``, ``fields``, ``links``, ``back_links`` and ``id_regex`` apply to the type's needs
as on any type the project declares, a ``severity`` included.
When the extension adds the type does not matter, even when that is after the configuration is read.
The entry only narrows: its declaration of a field the extension declares starts from the extension's,
as a type's declaration starts from the field's own (:ref:`needs_types_fields`),
so one that would widen it -- loosen a ``schema`` keyword, make it ``nullable`` where the extension does not --
is a ``needs.type_widening`` warning, and one giving it another type a ``needs.type_conflict``;
that field's entry is ignored, and the type keeps the extension's declaration.
A bare entry declares no type: beside it the default types are kept, as beside a bare entry naming a default type.
An entry giving a ``title`` and a ``prefix`` declares the project's types, as any such entry does:

.. code-block:: toml

   # sphinx-test-reports' testcase, with a link type its needs alone carry
   [needs.types.testcase.links.evidence_for]
   derive = { kind = "links", join = { field = "case_name", equals = "case_name" }, where = "type == 'test'" }

   # the project's own test needs give the case_name the join reads, a field the extension
   # declares on its test cases alone: this entry declares it on test too
   [needs.types.test.fields.case_name]

A bare entry naming no default type and no type an extension adds is ignored, with a ``needs.config`` warning
given once the schema is built (no earlier: the extension may add its type late)::

   needs_types['epic'] has no 'title' and no 'prefix'; the entry is ignored: it names no need type an extension registers, and to attach a rule to a type the project does not declare, use `derive_by_type` on the field or link type

The need types of the configured :ref:`GitHub services <github_service>` are not narrowed this way:
an entry for one with a ``title`` and a ``prefix`` is the project's own type, which replaces the service's,
and a bare one is ignored, with the warning above saying it names a GitHub service's need type;
:ref:`derive_by_type <needs_derive_by_type>` gives such a type a rule.

Every one of these items is stored on, or decides, the needs of the type,
so an incremental build after a change to ``needs_types`` re-reads every document, as one after a change to :ref:`needs_fields` does,
and so does one after a change to a need type added by an extension (below),
or after a built-in :ref:`GitHub service <github_service>` is configured or removed in :ref:`needs_services`.

.. versionchanged:: 9.1.0

   ``needs_types`` can also be a dictionary keyed by directive name, and is validated when the configuration is read.
   An entry naming a default type with neither ``title`` nor ``prefix`` narrows that type,
   and a ``needs_types`` made only of such entries keeps the default types.

.. versionchanged:: 9.2.0

   An entry naming a need type an extension adds narrows that type (:ref:`narrowing an extension's type <needs_types_extension>`),
   rather than being ignored (an entry with neither ``title`` nor ``prefix``)
   or stopping the build when the extension adds its type (one with both).

   A change to ``needs_types`` re-reads every document.
   Before, the needs of the documents an incremental build did not re-read kept what the previous need types gave them,
   such as a ``derive`` rule that had been removed.

Instead of a list, ``needs_types`` can be a dictionary from each directive name to the other items of its type:

.. code-block:: python

   needs_types = {
       "req": {"title": "Requirement", "prefix": "R_", "color": "#BFD8D2", "style": "node"},
       "spec": {"title": "Specification", "prefix": "S_", "color": "#FEDCD2", "style": "node"},
   }

In a :ref:`needs_from_toml` file, the list is an array of ``[[needs.types]]`` tables,
and the dictionary one ``[needs.types.<directive>]`` table per type:

.. code-block:: toml

   [needs.types.req]
   title = "Requirement"
   prefix = "R_"
   color = "#BFD8D2"

   [needs.types.spec]
   title = "Specification"
   prefix = "S_"
   color = "#FEDCD2"

is the same as

.. code-block:: toml

   [[needs.types]]
   directive = "req"
   title = "Requirement"
   prefix = "R_"
   color = "#BFD8D2"

   [[needs.types]]
   directive = "spec"
   title = "Specification"
   prefix = "S_"
   color = "#FEDCD2"

The two shapes are equivalent, and the types keep the order they are given in both
(the order of the legends, of :ref:`needreport`, and the default type of :ref:`needservice`);
an entry of either shape may declare fields anew for its type (:ref:`needs_types_fields`).

The need types added by extensions (with :func:`~sphinx_needs.api.configuration.add_need_type`)
and by the configured :ref:`GitHub services <github_service>` are not part of the option's value:
they follow the configured types wherever the types are read,
and :func:`~sphinx_needs.api.configuration.get_need_types` lists them all.
A configured type narrows one of its directive an extension adds (above), and replaces a service's.
An incremental build after a change to a type added by an extension re-reads every document,
as one after a change to ``needs_types`` does, although the option's value is unchanged.

The value is validated when the configuration is read.
A value that is neither a list nor a dictionary stops the build with an error.
Otherwise each problem is a ``needs.config`` warning, and the build goes on without what cannot be used:

* an entry that is not a dictionary is ignored;
* an entry that names no directive is ignored: in the list, a ``directive`` that is missing or not a non-empty string; in the dictionary, an empty key.
  A ``directive`` inside a dictionary entry that differs from its key is reported, and the key is used;
* an entry whose ``title`` or ``prefix`` is missing or not a string is ignored: its type does not exist;
  but an entry giving neither that names a default type narrows that type (above),
  and one giving neither that names no default type narrows the type an extension adds under its name,
  or else declares nothing (it is then reported once the schema is built, above); either way, on its own it does not replace the default types;
* a ``color`` or ``style`` that is not a string, an ``inherits`` that is not a non-empty string,
  and a ``fields`` or ``links`` that is not a dictionary, are ignored, and the type kept;
* a key other than ``directive``, ``title``, ``prefix``, ``color``, ``style``, ``inherits``, ``fields`` and ``links`` is ignored, and the type kept;
* a directive declared more than once in the list: the last entry is used, at its own position, and one warning names every entry that declares it.

``prefix`` and ``color`` may be ``""``.

.. note::

   ``color`` can also be an empty string. This makes sense, if the PlantUMl configuration is mostly provided by using
   :ref:`needs_flow_configs` and the used colors shall not get overwritten by type specific values.

.. warning::

   If a need type shall contain :ref:`need_part` and later be printed via :ref:`needflow`,
   the chosen ``PlantUML`` node type must support nested elements for
   this type.

   Types who support nested elements are for instance: ``node``, ``package``, ``frame``.
   **Not supporting** elements are for instance ``usecase``, ``actor``.

   Please take a look into the  `PlantUML Manual <https://plantuml.com/>`_ for more details.

.. _`needs_types_fields`:

Fields per need type
++++++++++++++++++++

.. versionadded:: 9.1.0

A need type may declare fields and link types anew for its needs, in its entry:

* ``fields``: a dictionary from the name of a field -- one of :ref:`needs_fields`, a field an extension or a service registers,
  or a core field such as ``status``,
  or a name nothing else declares, a field of this type's needs alone (below) -- to the type's declaration of it;
* ``links``: a dictionary from the name of a link type -- one of :ref:`needs_links`, or ``links``,
  or a name nothing else declares, a link type of this type's needs alone -- to the type's declaration of it;
* ``back_links``: a dictionary from the name of a link type ``l`` to how many links of ``l`` point to a need of the type,
  its back links ``<l>_back``, and how many of them come from needs of a given type (its ``from``, below);
* ``inherits``: the directive name of one other need type, whose declarations this type starts from;
  a filter's ``c.is_a`` follows it (:ref:`filter_is_a`).

A declaration in ``fields`` may carry these keys, each as :ref:`needs_fields` takes it:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - key
     - the type's
   * - ``description``
     - description of the field
   * - ``schema``
     - schema of the field: only the keywords it changes, the others are kept
   * - ``nullable``
     - ``false`` where the field is nullable; never ``true`` where it is not
   * - ``default``
     - default value
   * - ``predicates``
     - ``(match expression, value)`` pairs, in place of the field's (an empty list: none)
   * - ``derive``
     - rule computing the field on the type's needs and on those of the types inheriting from it (below;
       ``derive_by_type`` is the spelling for a type no entry declares, :ref:`needs_derive_by_type`)
   * - ``severity``
     - severity a need failing the declaration -- its ``schema`` keywords, its ``nullable = false`` -- is reported at:
       ``"violation"`` (the default), ``"warning"`` or ``"info"`` (below)

and a declaration in ``links`` these, as :ref:`needs_links` takes them:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - key
     - the type's
   * - ``description``
     - description of the link type
   * - ``schema``
     - schema of the link list (``maxItems``, ``minItems``, ...): only the keywords it changes
   * - ``default``
     - default links
   * - ``predicates``
     - ``(match expression, links)`` pairs, in place of the link type's (an empty list: none)
   * - ``derive``
     - rule computing the links of the type's needs and of those of the types inheriting from it (below;
       ``derive_by_type`` is the spelling for a type no entry declares, :ref:`needs_derive_by_type`)
   * - ``target_types``
     - need types the links of the type's needs may point to (a listed type or one inheriting from it): within those it inherits (the subtypes of a listed type included), never others (below)
   * - ``severity``
     - severity a need whose links fail the ``schema`` is reported at: ``"violation"`` (the default), ``"warning"`` or ``"info"`` (below)
   * - ``points_to``
     - where the linked need stands for the links written on the type's needs, ``"upstream"``, ``"downstream"`` or ``"peer"`` (:ref:`needs_links`): any value, whatever the declaration before it gives (below)
   * - ``incoming``, ``outgoing``
     - the labels of the links, on every need type: set by the root declaration of a link type declared on need types alone (below)
   * - ``copy``
     - whether the links are copied into ``links``: likewise
   * - ``allow_dead_links``
     - whether a link to no need is allowed: likewise
   * - ``summary``
     - whether the link type is a summary (:ref:`needs_derive_summary`): likewise
   * - ``color``, ``line``, ``arrow``, ``style``, ``style_part``, ``style_start``, ``style_end``
     - how a :ref:`needflow` draws the links (see :ref:`links_look` and :ref:`links_style`): likewise
   * - ``to``
     - how many of the links of the type's needs point to needs of a given type: a typed count per need type
       (see **Typed counts** below; new in 9.5.0)

A link type's ``incoming``, ``outgoing``, ``copy``, ``allow_dead_links``, ``summary``, ``color``, ``line``, ``arrow`` and ``style*`` are the same on every need type:
the first declaration of a link type declared on need types alone without a declaring ancestor sets them,
and its other declarations may repeat them (below).
On any other link type a declaration giving them, even with the link type's own value, is one ``needs.config`` warning,
those keys ignored and the rest of the declaration used::

   needs_types['spec'].links['blocks'] sets 'incoming' and 'copy', which a need type gives only a link type declared on need types alone; 'blocks' keeps its own on every need type and the keys are ignored

Anything else in a declaration -- a ``parse_variants``, ``parse_dynamic_functions`` or ``parse_conditions``, a ``derive_by_type`` --
is fixed for every need type: it is reported as a ``needs.config`` warning and ignored.
A ``derive`` is the field's (or link type's) :ref:`derive_by_type <needs_derive_by_type>` entry for the type,
and for each type inheriting from it that gives no ``derive`` of its own,
with what a ``derive_by_type`` entry brings: a field :ref:`needs_fields` declares is then derived on every need type,
closed to authors there too, and a need of a type without a rule holds what :ref:`needs_derive_by_type` says.
Beside a ``derive_by_type`` entry for the same type, it is one ``needs.config`` warning, and the ``derive_by_type`` entry is used for that type alone:
the types inheriting from it, without a rule of their own, still read the entry's rule::

   needs_types['story'].fields['total'] sets 'derive', and needs_fields['total'].derive_by_type['story'] another rule for the same type; the need type's rule is ignored for it (the need types inheriting from it still read it)

The ``needs.derive_invalid`` warnings of such a rule name the entry it came from (``needs_types['task'].fields['total'].derive: ...``).

.. code-block:: toml

   [needs.fields.asil]
   nullable = true
   schema = { type = "string", enum = ["QM", "A", "B", "C", "D"] }

   [needs.types.req]
   title = "Requirement"
   prefix = "R_"

   [needs.types.req.fields.asil]
   description = "The ASIL a requirement is developed to"
   nullable = false
   default = "QM"

   [needs.types.safety_req]
   title = "Safety requirement"
   prefix = "SR_"
   inherits = "req"

   [needs.types.safety_req.fields.asil]
   schema = { enum = ["A", "B", "C", "D"] }
   default = "A"

   [needs.types.safety_req.links.links]
   schema = { maxItems = 3 }

Here a ``req`` must have an ``asil`` (``QM`` unless it says), a ``safety_req`` one of ``A`` to ``D`` (``A`` unless it says),
and a ``safety_req`` links to three needs at most; the needs of every other type read ``asil`` and ``links`` as declared for all.
In :file:`conf.py`, the same entries are ``needs_types = {"safety_req": {"title": ..., "inherits": "req", "fields": {"asil": {...}}}, ...}``,
and in the list shape ``dict(directive="safety_req", title=..., inherits="req", fields={"asil": {...}})``.
In a TOML file of the list shape, a ``[needs.types.fields.asil]`` table after the ``[[needs.types]]`` tables belongs to the last of them.

For a walkthrough with diagrams, see :ref:`need_types_howto`.

**Narrowing.**
A type's declaration of a field starts from the field's own declaration, takes the declarations of its ancestors from the root down,
then its own; a key it leaves out, and a schema keyword, is kept from the declaration before it.
Each declaration must narrow the one before it, so that a need of the type is valid wherever a need of its parent, or of any type, is:
a schema keyword only becomes stricter (an ``enum`` a subset, a ``minimum`` higher, a ``maxItems`` lower, ...), none is dropped,
``nullable`` only changes from ``true`` to ``false``,
and a default -- the type's own, or the one it keeps -- is valid against the narrowed schema
(so an ``enum`` that leaves out the field's default needs a ``default`` inside it).
The empty value of its type (``[]``, ``""``, ``0``, ``0.0``, ``false``), kept from the field's global declaration -- the empty list of a link type and of ``tags`` among them -- is no default,
as ``None`` is not one: a ``minItems`` (``minLength``, ``minimum``, ``const``) needs no ``default``, and makes a need of the type without a value fail validation.
An ancestor that sets ``default = []`` itself sets a default, which a child's ``minItems`` must admit.
A link type's ``target_types`` narrows too.
A declaration accepts each type it lists and every type inheriting from one of them,
and it may accept only types that the declaration before it accepts.
Say ``hw_test`` inherits ``test``, and ``test`` gives ``verifies`` the target types ``["req"]``.
Then ``hw_test`` may give ``["safety_req"]``, because a ``safety_req`` inherits ``req`` and so is accepted already.
It may not give ``["spec"]`` or ``["req", "spec"]``: a ``spec`` is not accepted for a ``test``, so that widens.
A declaration that gives no ``target_types``, or names no need type in it, keeps the target types before it;
where no declaration before it gives any, the links may point to any type.
A ``severity`` may be raised, never lowered below one a declaration before it gives
(``info`` is below ``warning``, below ``violation``);
where none gives one, a declaration is free to give any
(``Child 'severity' 'info' is lower than parent 'severity' 'warning'.``).
A ``points_to`` is not narrowed: a declaration may give any value, and the type's needs, and those of the types inheriting from it that give none, read it;
a type that gives none, and none of whose ancestors gives one, reads the link type's own (:ref:`needs_links`), else ``"upstream"``.
It is one value per need type and link type, so a need type whose links of one link type point up to one need type and down to another cannot be described.
A declaration that widens is ignored as a whole, its other keys included, and the type keeps the declaration before it;
each reason is one ``needs.type_widening`` warning, such as::

   needs_types['spec'].fields['x'] widens the field: Child 'enum' values ['A', 'B', 'C'] are not a subset of parent 'enum' values ['A', 'B'].

naming the parent where the declaration before it is the parent's (``... widens the field as need type 'req' declares it: ...``).

**inherits.**
A type has one parent, given before or after it in ``needs_types``, or added by an extension or a service.
A type with no declaration of its own of a field reads its parent's.
An ``inherits`` naming no need type, or on a cycle, is ignored, and the type stays, without a parent;
each is one ``needs.type_inherits`` warning, every type on a cycle reported::

   Need type 'a' inherits 'b' on a cycle (a -> b -> a); its inherits is ignored.
   Need type 'e' inherits 'nope', which is not a need type; its inherits is ignored.

The parent each type resolves to, and every declaration it reads in the end, can be printed with
:func:`~sphinx_needs.api.get_resolved_model` (:ref:`api_resolved_model`).

**Fields declared on need types alone.**
A ``fields`` entry naming a field that nothing else declares -- no :ref:`needs_fields` entry, no core field, no link type,
no field an extension or a service registers, nor a link type's back links, ``<l>_back`` -- declares a field of the types that declare it:
by their own entry or an ancestor's, and an entry that changes nothing (``[needs.types.spec.fields.x]`` with no key) declares the field as it is.
Every type that declares it agrees on its type, its items' type, and whether it is derived; each is free in the rest.
The first declaration of a type none of whose ancestors declares the field -- in the order the types are resolved
(a parent before its children; the members of a broken ``inherits`` cycle in the walk's order,
up from the first type given that is on the cycle or inherits into it, the last reached first:
``a`` inheriting ``b`` inheriting ``a``, ``a`` given first, resolves ``b``, then ``a``;
with ``c`` inheriting ``a`` given before both, the walk starts at ``c``, and resolves ``b``, then ``a``, then ``c``) --
that gives a ``schema`` ``type`` sets them, so the order of ``needs_types`` decides which of two such declarations is refused;
the first declaration of an array field gives its items' type too (``schema = { type = "array", items = { type = "string" } }``).
Such a declaration that gives no type (or no items' type) takes the agreed one, a child narrows its parent's as for any field,
and a field no such declaration gives a type is refused on every entry, and does not exist.
A declaration of another type, or derived where the field is not (or the other way round), is one ``needs.type_conflict`` warning::

   needs_types['spec'].fields['x'] cannot be declared with type 'string' (items None): its type is 'integer' (items None) on every need type, as need type 'req' declares it; the entry is ignored

and the entry is ignored, and does not declare the field, so a child's entry under it is a declaration of its own
(refused too if its type or derivation is not the agreed one; an empty one takes the agreed type);
an entry that cannot be used for another reason -- it widens, or its default cannot be used -- declares its field all the same, as it was.
A field so declared whose name is close to that of a core field an author sets, a registered field or a link type
(``difflib.get_close_matches``, cutoff 0.8) is likely misspelt, and is one ``needs.type_near_name`` warning,
declared all the same (:ref:`need_types_misspelt`)::

   needs_types['req'].fields['asl'] declares a field of need types 'req' alone; did you mean 'asil'?

The field is declared once for all, nullable and without a default, which each declaring type narrows:
one that declares it not nullable, with no default, requires it on its own needs alone.
On a need of a type that does not declare it, the field holds ``None``, a derived one too.
A value set for it in a need is ignored, as one ``needs.undeclared_for_type`` warning::

   Field 'x' is not declared on need type 'spec' and cannot be set in need 'S_001'; the value '4' is ignored

and a need imported by :ref:`needimport` or from :ref:`needs_external_needs` drops it with the same warning, a derived one too
(on a type that declares a derived field, its value from outside is kept, as data);
a value equal to the one the need then holds -- ``None``, which a needs.json carries for every field -- is dropped silently.
A :ref:`needextend` setting, appending to or deleting it is refused on the needs of the type,
one ``needs.needextend`` warning for each needextend, need type and option::

   Option 'x' does not support extend operations on need type 'spec'; it does not extend 3 needs (S_001, S_002, S_003).

The field is a field of the project: its value enters the :ref:`fingerprint <needs_derive>` of a need where it is not ``None``,
on a declaring need (its type's default too), never on a need of another type.
The :ref:`needs.json <needs_builder_format>` carries it on every need, ``null`` on the needs of the other types,
and its schema once, nullable, with no default, and the description ``Declared by need types 'req', 'spec'``,
which names the declarations without a declaring ancestor that are not refused, not the types declaring it by inheritance.
A ``derive`` makes it derived on every type that declares it (a child inheriting its parent's rule), and a derived one takes no ``enum``.

.. _needs_types_extension_fields:

**Fields an extension declares on need types alone.**
An extension declares a field on its own need types alone with
:func:`add_field(name, description, types=[...]) <sphinx_needs.api.configuration.add_field>`,
as sphinx-test-reports declares ``case_name`` on its test cases.
The field is then declared as one the types' entries declare, absent on every other type in the same way
(``None``, and a value set there one ``needs.undeclared_for_type`` warning), but its declaration is the extension's:
its schema, ``nullable`` and default, which a declaring type's entry narrows, as for any field.
A need type of the project that carries the field names it in its entry, which declares it there too
(an empty entry declares it as the extension does)::

   [needs.types.test.fields.case_name]

A :ref:`needs_fields` entry of the same name is the field instead, on every need type, as for any field an extension registers.
A need type ``types`` names that nothing declares by the time the schema is built is one ``needs.config`` warning,
the field declared on the others::

   Field 'points' (from add_field) is declared on need types 'story' and 'epic' alone, but 'epic' is no need type; the field is declared on the others

The :ref:`needs.json <needs_builder_format>` schema carries the extension's declaration, its description included,
nullable where the extension's is not: the needs of the other types hold ``null``.

**Link types declared on need types alone.**
A ``links`` entry naming a link type that nothing else declares -- no :ref:`needs_links` or :ref:`needs_extra_links` entry,
not ``links`` or ``parent_needs``, no field, one declared on need types alone included, nor a link type's back links, ``<l>_back`` --
declares a link type of the types that declare it, as a ``fields`` entry declares a field:
by their own entry or an ancestor's, an empty entry included.
Its back links are named ``<name>_back`` on every need, so one whose back links would have the name of a field or a link type
is refused on every entry, one ``needs.type_conflict`` warning each, and does not exist::

   needs_types['spec'].links['x'] declares 'x', whose back links would be 'x_back', which is a field; the entry is ignored

Every type that declares it agrees on its shape: whether it is derived, and the keys a :ref:`needs_links` entry gives a link type
for every need type -- ``incoming``, ``outgoing``, ``copy``, ``allow_dead_links``, ``summary``, ``color``, ``line``, ``arrow``, ``style``, ``style_part``, ``style_start`` and ``style_end``.
The first declaration of a type none of whose ancestors declares it, in the order the types are resolved (as for a field), sets them,
an empty one too: the keys it gives, the defaults of a ``needs_links`` entry for the others
(``incoming`` is ``"<name> incoming"``, ``outgoing`` the name, ``copy`` and ``allow_dead_links`` are ``false``,
and ``summary`` is ``false``, or ``true`` where a ``copy`` or ``collect`` computes the link type:
a derived one, in the ``derive`` of a declaration not refused for another key),
and derived if it gives a ``derive``.
Beside such a ``copy`` or ``collect``, ``summary = false`` is refused in any declaration, the first included
(``needs.derive_invalid``): the key is ignored and the declaration used, as on a :ref:`needs_links` entry.
A value is compared as written (``DASHED`` is another value than ``dashed``), an empty one too
(a later need type writing ``line = ""`` beside a first ``dashed`` is refused), with one exception:
a ``color`` of ``#000000``, the colour every link type had before a :ref:`needflow` drew it,
with blanks around it or none, agrees with a first declaration that gives no colour or an empty one,
and leaves the colour unset (before 9.4.0 such a ``#000000`` was refused where it had blanks around it,
or the first declaration's ``color`` was empty).
Every other declaration may repeat a value, and no more: one that gives another value -- of a key the first declaration leaves out too --
or is derived where the link type is not (or the other way round), is one ``needs.type_conflict`` warning::

   needs_types['b'].links['rel'] cannot be declared with incoming 'related from': its incoming is 'rel incoming' on every need type, as need type 'a' declares it; the entry is ignored

and the entry is ignored: one of a type without a declaring ancestor does not declare the link type
(a child's entry under it is a declaration of its own), a child's still declares it, through its parent.
A name close to that of a field or link type declared elsewhere is one ``needs.type_near_name`` warning,
as for a field (``needs_types['req'].links['verifes'] declares a link type of need types 'req' alone; did you mean 'verifies'?``).
On a need of a type that does not declare it, the link type holds ``[]``, no links -- where a field holds ``None``:
a list of links is never ``None``, a needs.json carries every link type on every need, and an empty one is no links.
A link set for it in a need is ignored, as one ``needs.undeclared_for_type`` warning::

   Link type 'verifies' is not declared on need type 'spec' and cannot be set in need 'S_001'; the value 'R_001' is ignored

a need imported by :ref:`needimport` or from :ref:`needs_external_needs` drops its links with the same warning, a derived link type's too
(silently where they are ``[]``; on a declaring type a derived link type's are kept, as data),
and a :ref:`needextend` is refused on the needs of the type, one ``needs.needextend`` warning for each needextend, need type and option::

   Option 'verifies' does not support extend operations on need type 'spec'; it does not extend 1 need (S_001).

Its back links, ``<name>_back``, are on every need, as for any link type.
``target_types`` is not part of its shape: each root declaration (one of a type without a declaring ancestor) gives its own
(a ``test`` may verify a ``req`` while a ``review`` verifies a ``spec``), and the types inheriting from it narrow that one.
Nor is ``points_to``: each declaration gives its own, a child that gives none reads its parent's,
and a root that gives none is ``"upstream"`` -- not the first declaration's value: the link type has none of its own.
With ``copy`` the links of the declaring needs are copied into ``links``, and a need of another type copies none;
``copy`` beside a ``derive`` is reported as on a ``needs_links`` entry (``needs.derive_invalid``), and nothing is copied.
``copy = true`` is deprecated here as on a ``needs_links`` entry, one ``needs.deprecated`` warning per declaration writing it
(``needs_types['req'].links['verifies'] sets 'copy = true', ...``): a :ref:`union <needs_derive_union>` declared
the same way replaces it.
A derived one is derived on every type that declares it (a child inheriting its parent's rule), and holds ``[]`` on the others.
These link types come after the :ref:`needs_links` and :ref:`needs_extra_links` ones, in the order their first declarations are resolved:
in a need's links, a :ref:`needflow` legend, a :ref:`needreport`.
The :ref:`needs.json <needs_builder_format>` declares each once, with the description ``Declared by need types 'req', 'test'``,
naming the declarations without a declaring ancestor that are not refused.
A name one type declares under ``fields`` and another under ``links``, neither declared otherwise,
is a field when a declaration of a type without a declaring ancestor gives it a ``schema`` ``type``, and the ``links`` entries are refused, as below;
otherwise the ``fields`` entries are refused, and the ``links`` entries declare the link type.

**What cannot be declared.**
A declaration that cannot be applied is ignored as a whole, as one ``needs.type_conflict`` warning, such as::

   needs_types['spec'].links['x'] declares 'x', which is a field, not a link type; the entry is ignored

when it names no field of its table (a link type or a link type's back links (``links_back``) under ``fields``,
a field or a link type's back links under ``links``, an empty name,
or under ``fields`` a name no need type gives a ``schema`` ``type``, above),
changes the field's type, which is the same on every need type
(``... cannot be declared with type 'integer' (items None): its type is 'string' (items None) on every need type; the entry is ignored``),
or carries a ``schema``, ``default`` or ``predicates`` that cannot be used (a value of another type, a default of ``title``, which takes none).
A link type's back links are computed on every need, so an entry naming them, in either table, declares nothing,
and the back links are computed as without it; how many there must be is a ``back_links`` entry (below)::

   needs_types['spec'].links['links_back'] declares 'links_back', which is a link type's back links, whose count a need type declares under 'back_links' (needs_types['spec'].back_links['links']); the entry is ignored

**Incoming links.**
A ``back_links`` entry, ``[needs.types.<t>.back_links.<l>]``, declares how many links of the link type ``l``
point to a need of the type, its back links ``<l>_back``: ``schema = { minItems = 1 }`` says "every ``<t>`` is the target of at least one ``l`` link",
``maxItems = 1`` "of one at most".
``l`` is any link type, one ``<t>`` declares or not (the links come from needs of other types);
an entry naming no link type is one ``needs.type_conflict`` warning, and is ignored,
naming the link type it is close to, if any (``needs_types['req'].back_links['implemnts'] counts the back links of 'implemnts', which is not a link type; the entry is ignored; did you mean 'implements'?``).
It takes a ``description``, a ``schema`` of ``minItems`` and ``maxItems`` alone (each a non-negative integer), a ``severity``,
and the typed counts of ``from`` (below);
any other key, or another schema keyword, is one ``needs.type_conflict`` warning, and the entry is ignored as a whole::

   needs_types['req'].back_links['satisfies'] sets 'default', but a need type declares only the description, schema (minItems, maxItems), severity and typed counts ('from') of a link type's back links ('satisfies_back'); the entry is ignored
   needs_types['req'].back_links['satisfies'] gives the schema 'uniqueItems', but the schema of a link type's back links ('satisfies_back') takes only 'minItems' and 'maxItems'; the entry is ignored

The count is the length of the need's ``<l>_back``: every link of ``l`` to it, whatever the type of the need it comes from,
a link that need's ``target_types`` refuses included -- as ``minItems`` counts the outgoing links.
"At least one ``test``" among sources of several types is a typed count (below).
It holds for the declaring type and every type inheriting from it, which may narrow it as any declaration
(a ``minItems`` not lower, a ``maxItems`` not higher, a ``severity`` not lower than one an ancestor gives; ``needs.type_widening`` otherwise).
It is checked by the :ref:`schema validation <schema_validation>` once every link is final,
and a need failing it is a ``link_fail`` of the field ``<l>_back`` at that need, at the entry's ``severity`` (``violation`` by default):

.. code-block:: text

   ERROR: Need 'REQ_1' has schema violations:
     Severity:       violation
     Field:          satisfies_back
     Need path:      REQ_1
     Schema path:    links > schema > properties > satisfies_back > minItems
     Schema message: [] has less than 1 item [sn_schema_violation.link_fail]

So :ref:`needs_schema_validation_enabled` ``= False`` switches it off.
A need from :ref:`needs_external_needs` is not counted: its own project's links to it are not loaded here,
so its count would be partial; a need :ref:`needimport` imports is this project's, and is.
A link to a part of the need (``<id>.<part>``) counts for the need, and so does a link to a part the need lacks:
that link is a dead link where it is written (``needs.link_outgoing``), and still one of the need's back links.
The :ref:`needs.json <needs_builder_format>` writes nothing new: the back links are in it as before.

**Typed counts.**

.. versionadded:: 9.5.0

A count can take only the links whose need at the other end is of a given type.
A ``back_links`` entry may hold a table ``from``, and a ``links`` entry a table ``to``:
each key is a need type ``s``, and each value a count, which takes a ``description``,
a ``schema`` of ``minItems`` and ``maxItems`` alone (each a non-negative integer) and a ``severity``, as a ``back_links`` entry does:

.. code-block:: toml

   # every requirement is satisfied by at least one specification
   [needs.types.req.back_links.satisfies.from.spec]
   schema = { minItems = 1 }

   # every architecture element is verified by a unit test, and (at warning) by an integration test
   [needs.types.arch.back_links.verifies.from.unit_test]
   schema = { minItems = 1 }

   [needs.types.arch.back_links.verifies.from.integration_test]
   schema = { minItems = 1 }
   severity = "warning"

   # the outgoing mirror: every specification satisfies at least one requirement
   [needs.types.spec.links.satisfies.to.req]
   schema = { minItems = 1 }

``from.<s>`` counts the back links of ``l``, as the total above counts them, whose *source* is a need of type ``s``
or of a type inheriting from ``s``: it counts source needs, and one source counts once, whatever it writes.
``to.<s>`` counts the links of ``l`` the need holds whose *target* is an existing need of type ``s`` or of a type inheriting from ``s``:
it counts links, as the :ref:`needs.json <needs_builder_format>` writes them, de-duplicated,
so ``R_1, R_1`` is one link, while ``R_1`` and ``R_1.p`` are two links to one requirement, which ``to.req`` with ``maxItems = 1`` reports.
A link to a part of such a need counts, and so does a link to a part it lacks; a link to no need (a dead link) counts in no ``to``,
and neither does a link to a need of another type (which ``target_types`` may refuse apart).
A ``to`` on a derived link type, or on one a ``copy`` or ``collect`` computes, counts the computed links, as its total does.
The type at the other end is read with this project's ``inherits``, so a count keyed by a subtype counts no need of its parent type.
An entry may hold typed counts and no total.
A ``links`` entry holding only ``to`` is still an entry of its link type: for a link type declared on need types alone,
it declares that link type on its need type, as any entry does.

Each count is checked on its own, apart from the total, on the needs of the type and of the types inheriting from it,
by the :ref:`schema validation <schema_validation>` once every link is final.
A need failing it is a ``link_fail`` of the field ``<l>_back`` (a ``from`` count) or ``<l>`` (a ``to`` count), at the count's ``severity``
(``violation`` by default), one per count and keyword, whose message lists the links counted and names the type:

.. code-block:: text

   ERROR: Need 'REQ_1' has schema violations:
     Severity:       violation
     Field:          satisfies_back
     Need path:      REQ_1
     Schema path:    links > schema > properties > satisfies_back > from > spec > minItems
     Schema message: [] has less than 1 item from need type 'spec' (or a type inheriting from it) [sn_schema_violation.link_fail]

A count takes its own ``severity``, never its entry's: beside a total at ``warning``, a count that gives none reports at ``violation``.
``schema_violations.json`` names the type in the finding's ``details``: ``source_type`` for a ``from`` count, ``target_type`` for a ``to`` count.
A typed count is never checked on a need from :ref:`needs_external_needs`, ``from`` and ``to`` alike --
unlike the outgoing total, which is -- as such a need's links mostly point into its own project, which is not loaded here.
So "every requirement of project A is satisfied in project B" is no typed count while A's requirements are external needs in B;
a need :ref:`needimport` imports is this project's, and is checked.
Nothing a need stores changes, nor anything the :ref:`needs.json <needs_builder_format>` writes: the links counted are computed where the count is checked.

A type inherits every typed count of the types it inherits from, and may narrow one per key
(a ``minItems`` not lower, a ``maxItems`` not higher, a ``severity`` not lower than one an ancestor gives):
a count widening the one it inherits is one ``needs.type_widening`` warning, that count's declaration is ignored and the inherited one holds.
An entry may add counts, and none removes one; an entry ignored as a whole (above, a widening of its total included) declares none.
Inside ``from`` or ``to`` a count stands or falls alone: a key that is no need type, a count that is not a table,
a key other than ``description``, ``schema`` and ``severity``, another schema keyword, or a value not of its shape
is one ``needs.type_conflict`` warning, and that count is ignored, the entry's total and its other counts standing::

   needs_types['req'].back_links['satisfies'].from['specs'] counts the links from need type 'specs', which is not a need type; the count is ignored; did you mean 'spec'?
   needs_types['req'].back_links['satisfies'].from['test'] sets 'severty', but a typed count takes only a description, a schema (minItems, maxItems) and a severity; the count is ignored

A ``from`` or ``to`` that is not a table is one ``needs.config`` warning, the key ignored and the rest of the entry used.
So a ``severity`` that is none of the three costs the total its key (the entry stands, at ``violation``) and a count the whole count.
A count whose ``minItems`` is above its ``maxItems`` is kept, as the total is: no need can meet it, and no warning says so.

Two things a typed count does not say.
A count that depends on a field's value ("verified by a passed test") stays a schema rule (:ref:`network_back_validation`).
"A ``spec`` or a ``review``", two types neither of which inherits from the other, has no spelling: a parent type both inherit from says it
(``from.<parent>``).

Sphinx-Needs 9.4 reads a ``back_links`` entry holding ``from`` as one with an unknown key: it ignores the whole entry, its total included,
with one ``needs.type_conflict`` warning. It ignores only the ``to`` of a ``links`` entry, with one ``needs.config`` warning,
and still checks that entry's total. Either way it checks no typed count, so a project that uses them requires Sphinx-Needs 9.5.0.

A name belongs to one declaration, and the back links of a link type ``l`` claim ``l_back``.
Where two declarations claim one name, the back links of ``links`` and ``parent_needs`` win over any other declaration,
a global one (:ref:`needs_fields`, :ref:`needs_links` and the others, an extension's or a service's) wins over a need type's,
and between two global ones a name declared outright wins over back links, so the link type whose back links collide is refused (:ref:`needs_links`),
and a link type that is itself refused claims no name: of ``x``, ``x_back`` and ``x_back_back``, ``x_back`` is refused and ``x`` kept;
between two link types need types declare alone, back links win: of ``x`` and ``x_back``, the entries of ``x_back`` are refused.
A link type refused for its back links leaves its own name to a need type's field,
unless that name is the back links of a link type that remains (as ``x_back`` in the chain above, or ``links_back``).
A core field may be declared like any other: ``status`` takes a default and an ``enum``.
A :ref:`derived <needs_derive>` field or link type (one with ``derive`` or ``derive_by_type``) takes only a ``description``,
a narrower ``schema``, (a field) ``nullable``, and a ``severity``: its rules give its value, so a ``default`` or ``predicates`` is refused,
and so is a link type's ``target_types`` in this release,
and so is a ``schema`` adding an ``enum`` to a field that has none, as its rules are checked against the field's own declaration
(a derived field declared on need types alone takes none).

**Severity.**
A need failing its type's declaration -- a value outside its ``schema``, a link count outside ``minItems`` and ``maxItems`` --
is reported by the :ref:`schema validation <schema_validation>` as a ``violation`` (``sn_schema_violation.field_fail``, ``.link_fail``),
and a need without a field its type declares ``nullable = false``, with no default, is not created (``needs.create_need``).
A declaration's ``severity`` changes that for every constraint of the declaration as the type has it, its ancestors' and the field's own included:
at ``"warning"`` or ``"info"`` the failure is reported as ``sn_schema_warning.*`` or ``sn_schema_info.*`` (a warning, not an error;
both are logged at Sphinx's ``WARNING`` level, as a schema rule's are, so a ``-W`` build fails on either unless ``suppress_warnings`` names it),
and a need without a value of a field not nullable is created, the field ``None``, and reported at that severity
(``Field 'x' is not nullable, but no value or default was given.``, schema path ``fields > nullable``).
It is then checked by the schema validation alone, so :ref:`needs_schema_validation_enabled` ``= False`` silences it.
The :ref:`needs.json <needs_builder_format>` writes such a field nullable, with a ``null`` default, as a need may hold ``null`` of it:
its ``needs_schema`` is one block for every need type, so the field is nullable there as a whole,
while one every need type declares not nullable at ``violation`` is written as it is declared.
A type inheriting a declaration keeps its severity (see **Narrowing**).
A :ref:`needs_fields` or :ref:`needs_links` entry takes no ``severity``: what it declares fails as a ``violation`` where no need type gives one,
and a ``severity`` there is one ``needs.config`` warning, and ignored::

   needs_fields['asil'] sets 'severity', which is declared on a need type's entry ([needs.types.<type>.fields.asil]); it is ignored here

A lowered severity is reported as the type whose entry gave it declares it, which may be an ancestor further up
than the nearest type with an entry of the field (``... widens the field as need type 'req' declares it: Child 'severity' 'info' is lower than parent 'severity' 'warning'.``).

**The value of a need.**
A field a need of the type does not set takes the first matching predicate of the type's declaration
(the field's own, unless the type declares ``predicates``), else the type's default, else the field's default;
a value set in the need wins over all of them.
In :file:`conf.py`, ``"default": None`` gives a nullable field no default on the type (its needs leave it unset),
and is refused (``needs.type_conflict``) on a field that is not nullable.
A :ref:`needextend` deleting a field (``:-x:``) empties it as the need's type declares it:
``None`` where the field is nullable on that type, else the empty value of the field's type.
A default a type declares is not the one a :ref:`fingerprint <needs_derive>` compares against:
a need's value equal to its type's default enters the fingerprint, unless it equals the field's own default too.
Nor is it in the :ref:`needs.json <needs_builder_format>`, whose ``needs_schema`` is the schema every need type shares:
no need type's narrowing is in it (its ``enum``, its default, a field it makes not nullable at the default severity),
the ``default`` it gives a field, which :ref:`needs_json_remove_defaults` compares against, is never a need type's,
and a reader that has only the file checks less than the project that wrote it did.

The warnings of these declarations, given when the schema is built, name an entry by its directive in either shape
(``needs_types['spec']``), while those given when the configuration is read name an entry of the list by its position
(``needs_types entry 2 ('spec')``).
An entry an extension adds to ``needs_types`` once the configuration is read has the shape of its ``inherits``,
``fields`` and ``links`` checked when the schema is built, with the same ``needs.config`` warnings;
once the schema is built it is complete, and nothing declares a field later.

The executable half of this section is a conformance corpus,
``packages/sphinx-needs/tests/fixtures/field_declaration_conformance.toml`` in the sphinx-needs repository:
one project per rule, with the values its needs hold and the warnings it gives,
which sphinx-needs' test suite runs and ubCode vendors and is held to.

.. _`needs_fields`:

needs_fields
~~~~~~~~~~~~~

.. versionadded:: 7.0.0

This setting allows you to customise the fields that can be used for each need;
how they are defined, processed, and validated.

``needs_fields`` must be a dictionary, where each key is the name of the field, and the value is another dictionary defining the field.

Fields can either "specialize" existing core fields or define completely new ones.
A core field a need computes, such as ``type_name`` or ``docname``, takes no entry:
one naming it is ignored, with a ``needs.config`` warning,
``needs_fields entry 'type_name' names the core field 'type_name', which a project cannot declare; the entry is ignored``.

For new fields the following can be defined:

- ``description``: A description of the field (optional).
    This will be output in the schema of the :ref:`needs.json <needs_builder_format>`, and can be used by other tools.
- ``schema``: A schema definition for the field (optional).
    This uses the same format as :ref:`needs_schema_definitions` and :ref:`needs_schema_definitions_from_json`.
    If specified, a value of another ``type`` is refused:
    given in a need (its directive, a :ref:`needimport` or :ref:`needs_external_needs`), the need is not created;
    from a :ref:`needextend` or a dynamic function, the value alone is refused, with a warning;
    as a ``default`` or in ``predicates``, it is refused when the configuration is read.
    The other constraints are checked by the schema validation, see :ref:`schema_validation` for more details.
    By default the field schema will be ``{"type": "string"}``.
- ``nullable``: If set to ``True``, the field can be set to ``None`` (optional), e.g. if no value is specifically given and no default applies,
    If ``False``, the field must have a value (either explicitly set or via default/predicates), otherwise the need is invalid and will not be created
    (unless a need type's entry gives the field a ``severity`` below ``violation``, which reports it instead: :ref:`needs_types_fields`).
- ``predicates``: A list of ``(match expression, value)`` tuples (optional).
    If specified, these will be evaluated in order for any need that does not explicitly set the field, with the first match setting the field value.
- ``default``: A default value for the field (optional).
    If specified, this value will be used for any need that does not explicitly set the field and does not match any predicates.
- ``parse_variants``: If set to ``True``, the field will support :ref:`variant options <needs_variant_support>` and :ref:`variant data references <needs_variant_data_references>`.
    Default: ``False``.
- ``parse_dynamic_functions``: If set to ``True``, the field will support :ref:`dynamic_functions`.
    Default: the value of :ref:`needs_parse_dynamic_functions` (``True``).
- ``derive``: A rule computing the field for every need (optional), which makes it a :ref:`derived field <needs_derive>`:
    a table naming a ``kind`` and the kind's roles;
    with ``derive_by_type`` beside it, for every need of a type ``derive_by_type`` does not list.
    A derived field cannot be set in a need or by a ``needextend``, and takes no ``default`` or ``predicates``.
    *New in version 9.0.0.*
- ``derive_by_type``: Rules per need type (optional), which make it a :ref:`derived field <needs_derive>` too,
    the spelling of a ``derive`` for a need type the project does not declare, such as a GitHub service's,
    and an older one of a ``derive`` in a need type's own entry (:ref:`needs_derive_by_type`):
    a table of need type (the directive name, as ``type`` holds it) to a rule, as ``derive`` takes one,
    overriding ``derive`` on that type.
    A need of a type without a rule holds the ``default`` (a literal, given only without ``derive``),
    else ``None``, or the empty value of the field's type when it is not nullable.
    The field is derived on every need type, see :ref:`needs_derive_by_type`.
    *New in version 9.0.0.*

Any other key in an entry, such as a misspelt ``derive``, is ignored and the entry kept,
one ``needs.config`` warning per key, naming the entry, the key and the keys an entry has
(a ``name``, left from a :ref:`needs_extra_options` entry, is accepted where it repeats the entry's name,
and reported where it gives another, ``needs_fields['level'] gives 'name' = 'lvl', which differs from the entry's name 'level'; it is ignored``)::

   needs_fields['total'] has an unknown key 'dervie'; known keys are default, derive, derive_by_type, description, nullable, parse_dynamic_functions, parse_variants, predicates, schema; the key is ignored

A keyword the ``schema`` of the field's type does not have (``enmu``, or ``minimum`` on a ``string``),
at the top of the schema or in its ``items`` or ``contains``, is dropped and the rest of the schema kept,
one ``needs.config`` warning per keyword::

   needs_fields['asil'].schema has an unknown keyword 'enmu'; known keywords of a schema of type 'string' are const, enum, format, maxLength, minLength, pattern, type; the keyword is ignored

The same holds for a core field's entry, whose ``type`` it may leave out,
and for the schema of a field an extension or a service registers (``add_field['x'].schema ...``).
Such a keyword stopped the build until this release.
A need type's own entry is checked apart: a declaration there with an unknown key or keyword
is reported as described in :ref:`needs_types_fields`.

A need type may declare a field anew for its needs, narrowing it, or declare one no ``needs_fields`` entry declares,
for the needs of the types that declare it alone: see :ref:`needs_types_fields`.

A field named as a link type's back links, ``<name>_back``, is kept, and the link type is refused (:ref:`needs_links`);
but a field named ``links_back`` or ``parent_needs_back``, the back links of the link types every project has,
is ignored, one ``needs.config`` warning, as it is when an extension or a service registers it.

.. _needs_option_name_case:

A directive option matches a field or link type **ignoring case**, in reStructuredText and in MyST alike,
and the value is stored under the name as declared:
a field declared ``Owner`` is set by ``:Owner:``, ``:owner:`` or ``:OWNER:`` on a need directive, a :ref:`needextend` or a :ref:`needservice`,
and is ``Owner`` in the :ref:`needs.json <needs_builder_format>`, in filters and in table columns; MyST's ``:Status:`` sets ``status``.
(docutils lowercases the name of every reStructuredText option, which made a field or link type declared with capitals unreachable from it.)
An option written exactly as a name matches it first, so nothing set before changes;
where MyST writes one name twice in two cases, that option -- or else the first written -- keeps its value,
and the other is ignored with a warning (``needs.directive``; ``needs.needextend`` on a :ref:`needextend`).
Two names equal ignoring case cannot be told apart, so they are a configuration error that stops the build:
two fields (``Owner`` and ``owner``), a field and a core field (``Status``), a field and a link type,
two link types, a link type or field and a link type's back links (``Tests_Back`` beside the link type ``tests``),
or one of these and an option a directive reads itself (``Strict`` and needextend's ``strict``).
Names spelt alike keep what they always did: an entry of a core field's own name specialises it.

docutils also reads a reStructuredText option's name as inline markup, and may read a name ending in ``_`` as a hyperlink reference:
``:a_:`` reaches a directive as the option ``a``, so a field or link type named ``a_`` is not set by it
(``a___`` or ``a._`` are read as written).
Each field or link type whose name ends in ``_`` is therefore one ``needs.option_name_underscore`` warning, naming its declaration;
the name is declared all the same, the escaped option ``:a\_:`` and MyST's ``:a_:`` set it,
and a need card shows it as written.
Rename it, or add ``"needs.option_name_underscore"`` to ``suppress_warnings`` to silence these warnings alone.

For example:

.. code-block:: python

   needs_fields = {
       "introduced": {
           "description": "Date when the need was introduced",
           "schema": {
               "type": "string",
               "format": "date",
           },
           "nullable": False,
       },
       "cost": {
             "description": "Approximated cost in Euros",
             "schema": {
                "type": "number",
                "minimum": 0,
             },
             "predicates": [
                ('"high" in tags', 10000),
                ('"medium" in tags', 5000),
             ],
             "default": 0,
       },
   }

These fields would then be available to set in need directives, such as:

.. code-block:: rst

   .. req:: My Requirement
      :id: REQ_001
      :status: open
      :introduced: 2024-01-15
      :cost: 1500.50

.. note::

   To filter on these fields in ``needlist``, ``needtable``, etc. you
   must use the :ref:`filter` option.


Core field specialization
+++++++++++++++++++++++++

The following core fields can be specialized:

.. need-core-fields::

Specialization allows you to redefine the description and tighten the schema of these fields:
Schemas will inherit any constraints defined in the core schema that are not redefined, and redefinitions must be not weaken the constraints of the original schema (this is intended to obey the `Liskov substitution principle <https://en.wikipedia.org/wiki/Liskov_substitution_principle>`__).
For example, you could redefine the ``status`` and ``tags`` fields to only allow certain values:

.. code-block:: python

   needs_fields = {
       "status": {
           "schema": {
               # inherits "type": "string" from core schema
               # adds tighter constraint on allowed values
               "enum": ["open", "in progress", "done", "closed"],
           },
           # adds tighter constraint on nullability,
           # i.e. the status must always be set
           "nullable": False,
       },
         "tags": {
            "schema": {
                  # inherits "type": "array" from core schema
                  "items": {
                     # inherits "type": "string" from core schema
                     # adds tighter constraint on allowed item values
                     "enum": ["important", "complex", "external", "internal"],
                  },
                  # adds tighter constraint on array length
                  "minItems": 1,
            },
         },
   }

The following would be invalid specializations:

.. code-block:: python

   needs_fields = {
       "title": {
           "schema": {
               # invalid: core schema allows only strings
               "type": "number",
           },
       },
       "tags": {
           "schema": {
               "items": {
                   # invalid: core schema allows only string
                   "type": "number",
               },
           },
       },
   }

.. _`needs_fields_defaults`:

Default values
++++++++++++++

Default values either must match the type defined in the schema for the field, or can be :ref:`dynamic values <dynamic_functions>`, that resolve to a value of the correct type.

For ``predicates``, the match expression is a string, using Python syntax, that will be evaluated against data from each need (before the resolution of defaults or dynamic functions etc):

- ``id`` (``str``)
- ``type`` (``str``)
- ``title`` (``str``)
- ``tags`` (``tuple[str, ...]``)
- ``status`` (``str | None``)
- ``docname`` (``str | None``)
- ``is_external`` (``bool``)
- ``is_import`` (``bool``)
- :ref:`needs_fields`
- :ref:`needs_links` (``tuple[str, ...]``)
- :ref:`needs_variant_data` (via the ``var`` namespace)

An expression that cannot be evaluated, such as one naming something not in this list, is reported as a ``needs.config`` warning and then skipped, so that the remaining predicates and the ``default`` apply just as they would for an expression that did not match.
The ``c.source`` facets of a filter (:ref:`filter_source`) are not in it, as a predicate is evaluated while the need is created,
with no check context: ``c.source.path`` there is reported as
``name 'c' is not defined; the c.source facets are not available in a field predicate``.

For example:

.. code-block:: python

   needs_fields = {
       "field1": {
         "schema": {"type": "string"},
         "predicates": [
            # if status is "done", set to "value1"
            ("status == 'done'", "value1"),
            # else if status is "ongoing", set to a dynamic value
            ("status == 'ongoing'", '[[copy("yyy")]]'),
         ],
         # the base default is a dynamic value
         "default": '[[copy("xxx")]]',
       },
   }

Derived fields
++++++++++++++

A ``derive`` or ``derive_by_type`` table in a field's entry, or in a :ref:`needs_links` entry,
makes the field or link type **derived**: a rule computes its value for every need, and an author does not write it.
The kinds, their roles and how a rule is computed are described in :ref:`needs_derive`.

.. _`needs_links`:

needs_links
~~~~~~~~~~~

.. versionadded:: 7.0.0

Allows the definition of additional link types as a dictionary mapping link name to configuration.
A link type's name is matched by a directive option ignoring case, as a field's is,
and two names equal ignoring case are a configuration error (:ref:`option names and case <needs_option_name_case>`).

Each configured link can define:

- ``description`` (optional): A description of the link type.
- ``schema`` (optional): A schema definition for the links.
    This uses the same format as :ref:`needs_schema_definitions` and :ref:`needs_schema_definitions_from_json`,
    for a list of need IDs, with keywords such as the number of links (``minItems``, ``maxItems``),
    the IDs (``items``, with ``pattern``, ``minLength`` or ``maxLength``),
    and ``contains`` with ``minContains`` or ``maxContains``
    (``minContains`` is 1 unless given, so give ``minContains = 0`` beside a ``maxContains`` that allows no match).
    The links are validated against it by the schema validation, see :ref:`schema_validation` for more details.
    By default the link schema will be ``{"type": "array", "items": {"type": "string"}}``.
- ``predicates`` (optional): A list of ``(match expression, value)`` tuples.
    If specified, these will be evaluated in order for any need that does not explicitly set the field, with the first match setting the field value.
- ``default`` (optional): A default value for the field.
    If specified, this value will be used for any need that does not explicitly set the field and does not match any predicates.
- ``parse_variants``: If set to ``True``, the field will support :ref:`variant options <needs_variant_support>` and :ref:`variant data references <needs_variant_data_references>`.
    Default: ``False``.
- ``parse_dynamic_functions``: If set to ``True``, the field will support :ref:`dynamic_functions`.
    Default: the value of :ref:`needs_parse_dynamic_functions` (``True``).
- ``parse_conditions``: If set to ``False``, the ``[condition]`` bracket syntax will not be parsed for this link type.
    Default: ``True``. *New in version 8.0.0.*
- ``derive`` (optional): A rule computing the links of every need, which makes the link type :ref:`derived <needs_derive>`:
    a table naming the kind ``links``, ``content_links`` or ``union`` (:ref:`needs_derive_union`),
    or ``copy`` or ``collect``, a path through other links (:ref:`needs_derive_link_chain`), and its roles;
    with ``derive_by_type`` beside it, of every need of a type ``derive_by_type`` does not list.
    A derived link type cannot be set in a need or by a ``needextend``, and takes no ``default`` or ``predicates``.
    *New in version 9.0.0.*
- ``derive_by_type`` (optional): Rules per need type, which make the link type :ref:`derived <needs_derive>` too,
    the spelling of a ``derive`` for a need type the project does not declare, such as a GitHub service's,
    and an older one of a ``derive`` in a need type's own entry (:ref:`needs_derive_by_type`):
    a table of need type (the directive name) to a rule, as ``derive`` takes one, overriding ``derive`` on that type.
    A need of a type without a rule holds the ``default`` (a literal, given only without ``derive``), else no links.
    See :ref:`needs_derive_by_type`.
    *New in version 9.0.0.*
- ``incoming`` (optional): Incoming text, to use for incoming links. E.g. "is blocked by". Default: "<name> incoming".
- ``outgoing`` (optional): Outgoing text, to use for outgoing links. E.g. "blocks". Default: "<name>".
- ``copy`` (optional): True/False. If True, the links will be copied also to the common link-list (link type ``links``).
  Default: False.
  Nothing is copied into a :ref:`derived <needs_derive>` ``links``, nor from a derived link type
  (``copy`` is not available on one in this release), and the ``copy`` is reported.

  .. deprecated:: 9.1.0

     ``copy = true`` is removed in 10.0. Until then the links are still copied,
     and each declaration writing it is one ``needs.deprecated`` warning::

        needs_links['blocks'] sets 'copy = true', which is deprecated and will be removed in sphinx-needs 10.0; declare a link type deriving the union instead, e.g. derive = {kind = "union", fields = ["links", "blocks"]}, and read it where the copies in links were read

     Declare a link type deriving the :ref:`union <needs_derive_union>` of ``links`` and the copying link types instead,
     and read it where ``links`` was read for the copies (a needflow's ``:link_types:``, a filter, a needtable column).
     Before:

     .. code-block:: toml

        [needs.links.blocks]
        copy = true

     After:

     .. code-block:: toml

        [needs.links.blocks]

        [needs.links.all_links]
        derive = { kind = "union", fields = ["links", "blocks"] }

     ``links`` then holds only the links written in it, and ``all_links`` what ``links`` held with the copies,
     with four differences: a link a :ref:`needextend` adds to ``blocks`` is in ``all_links``, where it was not copied;
     a need from :ref:`needimport` or :ref:`needs_external_needs` keeps the ``all_links`` of its needs.json, where its
     ``blocks`` were copied; a dead link of ``blocks`` is reported once, under ``blocks`` and as it allows dead links,
     where the copy reported it under ``links`` too;
     and a ``blocks`` filled by one of your own :ref:`functions <needs_functions>`, or by a call whose filter cannot be
     read (a ``links_from_filter`` whose filter names ``needs``), is read by a union computed after it,
     among your own functions in need-id order, so a built-in function or rule reading ``all_links`` in the link
     fields' step cannot wait for it, and is reported (``needs.derive_scope``).
     The readers that take only ``links`` (:ref:`needs_derive_union`) read no union in this release:
     a project that relies on them keeps ``copy`` until 10.0, and the warning with it
     (``suppress_warnings = ["needs.deprecated"]`` silences it, and every other deprecation).
- ``allow_dead_links`` (optional): True/False. If True, dead links are allowed and do not throw a warning.
  See :ref:`allow_dead_links` for details. Default: False.
- ``summary`` (optional): True/False. Default: False.
  Set it for a link type whose links are shortcuts across the trace rather than steps in it,
  such as a test result linked straight to the requirements it covers, three links up
  (:ref:`needs_derive_summary` explains when to use it).
  Such a link type works as any other wherever it is named:
  a :ref:`filter <filter_string>` (``"REQ_1" in covers``), a :ref:`needtable` column, a rule's ``over`` or ``field``,
  a :ref:`needflow`'s ``:link_types:``, a :ref:`schema rule <network_validation>`;
  and a need holds its links and back links (``<name>_back``) and shows them, as usual.
  The views that take every link type leave it out:
  a :ref:`needflow` without ``:link_types:`` neither draws it nor walks it from ``:root_id:``.
  The schema of the :ref:`needs.json <needs_builder_format>` marks it, and its back links, ``"summary": true``,
  so that a tool reading the file can leave it out too.
  A :ref:`union <needs_derive_union>` cannot name it as a member (``needs.derive_invalid``).
  A link type a ``copy`` or ``collect`` rule computes is a summary whether or not it says so
  (:ref:`needs_derive_link_chain`), and ``summary = false`` beside such a rule is refused (``needs.derive_invalid``).
  ``copy = true`` beside ``summary = true`` would copy every summary link into ``links``, which every view reads:
  it is a ``needs.config`` warning, and nothing is copied.
  With every link type a summary, a :ref:`needflow` without ``:link_types:`` draws none,
  its ``needs_flow_link_types`` fallback included.
  It is a link type's on every need type: on a link type declared here, a need type's entry (:ref:`needs_types_fields`)
  does not give it, and one that does is a ``needs.config`` warning, the key ignored;
  a link type declared on need types alone takes it from the first need type's entry declaring it,
  which the others may repeat (:ref:`needs_types_fields`);
  a rule (``derive``, ``derive_by_type``) does not give it, where it is no role (``needs.derive_invalid``).
  A value that is not a boolean is a ``needs.config`` warning, and ignored.
  *New in version 9.2.0.*
- ``points_to`` (optional): Where the linked need stands against the need the link is written on: first, after it, or neither.
  ``"upstream"`` (the default): the linked need comes first, and the need the link is written on is derived from it,
  refines it, verifies it or depends on it.
  A specification written ``:satisfies: REQ_1`` points upstream to the requirement ``REQ_1``,
  and a task written ``:depends_on: TASK_1`` points upstream to the task ``TASK_1``.
  ``"downstream"``: the linked need comes after: it is derived from the need the link is written on, or depends on it.
  A requirement written ``:satisfied_by: COMP_1`` points downstream to the component ``COMP_1``.
  ``"peer"``: neither comes first. A specification written ``:related: SPEC_2`` names the specification ``SPEC_2`` as a peer.
  Usually the need that comes first is the one of the higher level, a requirement above its specification,
  but which comes first is what counts: ``depends_on`` between two tasks is ``"upstream"``.

  .. code-block:: toml

     [needs.links.satisfied_by]
     outgoing = "is satisfied by"
     points_to = "downstream"

  A need type's entry may give its own value, for the links written on its needs (:ref:`needs_types_fields`):
  the need type's own, else the nearest one along ``inherits``, else the link type's, else ``"upstream"``.
  So one link type can point upstream from a specification and downstream from a requirement:

  .. code-block:: toml

     [needs.types.spec.links.links]
     target_types = ["req"]
     points_to = "upstream"      # a specification's links point up to the requirements it refines

     [needs.types.req.links.links]
     target_types = ["spec"]
     points_to = "downstream"    # a requirement's links point down to its specifications

  It does not say that only one end is affected by a change: a change at either end can call for a review of the other.
  It has nothing to do with dead links, or with the order in which needs are written.
  sphinx-needs checks and keeps it and does not act on it: it is there for impact analysis.
  No link, check, view or exported file changes with it: it is not in the :ref:`needs.json <needs_builder_format>`.
  A program reads a need type's value with ``FieldsSchema.points_to(need_type, link_type)``
  (:class:`~sphinx_needs.needs_schema.FieldsSchema`).
  A core link type (``links``, ``parent_needs``) is ``"upstream"`` unless its entry here, or a need type's, gives it:
  a requirement written ``:parent_needs: REQ_1`` (or written inside ``REQ_1``) points upstream to its parent,
  the requirement ``REQ_1`` (:ref:`need_parent_needs`).
  It is accepted beside any rule (``derive``, ``derive_by_type``); a rule itself does not give it, where it is no role (``needs.derive_invalid``).
  On a summary link type (``summary = true``, or one a ``copy`` or ``collect`` computes) or a :ref:`union <needs_derive_union>`,
  here or on a need type's entry, it is kept and means nothing: impact analysis does not follow such a link type,
  and follows the link types a computed one is computed from.
  A value that is none of the three names is a ``needs.config`` warning, and ignored
  (on a need type's entry the type then reads as if it were not written)::

     needs_links['satisfied_by'] has a 'points_to' that is not one of 'upstream', 'downstream' and 'peer' (got 'up'); the key is ignored

  What it cannot say: it is one value per need type and link type,
  so a need type whose links of one link type point up to one need type and down to another cannot be described,
  nor can one link type written both ways between needs of the same type (a requirement refining another requirement).
  Such a project gives each direction a link type of its own.

  *New in version 9.4.0.*
- ``target_types`` (optional): The need types the links may point to, a list of directive names, such as ``["req"]``.
  A link to a need of a listed type, or of a type inheriting from one (``inherits``, transitively), is accepted;
  each other link is reported, and kept, one ``needs.link_target_type`` warning at the need it is set in::

     index.rst:12: WARNING: Need 'T_002' link 'S_001' in field 'verifies': target need type 'spec' is not one of 'req' (or a type inheriting from it) [needs.link_target_type]

  naming the need type whose :ref:`needs_types` entry gives the target types, where one does (``..., as need type 'test' declares it``).
  It restricts the outgoing links alone, and only their target's type.
  It follows ``inherits``, unlike a :ref:`filter <filter_string>` (``type == 'req'``) and a schema rule's ``const``,
  which compare the type name literally.
  Since a subtype is accepted, ``inherits`` reads as "is a":
  a type that inherits another only to reuse its fields is accepted wherever its parent is.
  "A ``req``, but not a ``safety_req``", or anything about the target's other fields, takes a :ref:`schema rule <network_validation>`.
  It is checked once every link is final (after the :ref:`needextend` directives, defaults, predicates and dynamic functions),
  whether or not the :ref:`schema validation <schema_validation>` runs.
  A dead link is not checked, ``allow_dead_links`` or not: it is left to the dead-link warning (which ``allow_dead_links`` silences),
  and a link to a part its target lacks is a dead link.
  A link to a :ref:`need part <need_part>` is checked by the type of the need owning the part,
  and a link to a need from :ref:`needimport` or :ref:`needs_external_needs` by that need's type.
  The links of an imported need are reported at its ``needimport``,
  and those of a need from :ref:`needs_external_needs` as ``needs.external_link_target_type``, with its URL and no place in a document.
  While another link type copies into ``links`` (``copy``), ``links`` holds links written in it and links copied into it,
  so its own ``target_types`` would not say one thing: for now ``target_types`` on ``links`` is refused beside such a link type,
  one ``needs.config`` warning per declaration (the ``needs_links`` entry, a need type's entry), and ignored until ``copy`` is replaced::

     needs_links['links'] has a 'target_types', but 'verifies' copies into links (copy = true); the key is ignored until copy is replaced

  The copying link type's own ``target_types`` still holds.
  ``copy`` on ``links`` itself, or on a derived link type, copies nothing, and refuses nothing.
  ``target_types`` and the link type's ``schema`` count (``minItems``, ``maxItems``) are checked apart.
  The count is every link the need holds, a link ``target_types`` refuses and a dead link included,
  so a ``test`` whose only link is a ``spec`` satisfies ``minItems = 1``.
  It is checked by the :ref:`schema validation <schema_validation>`, and switched off with it
  (:ref:`needs_schema_validation_enabled` ``= False``),
  and reported as ``sn_schema_violation.link_fail``, with no place in a document;
  so one refused link over a ``maxItems`` is reported twice, once by each.
  "At least one ``req``" among links that may point to several types
  takes a schema rule's ``contains`` with ``minContains`` (:ref:`schema_link_count_constraints`).
  A link written twice is one link, and reported once.
  A value that is not a non-empty list of names is one ``needs.config`` warning, and ignored.
  The names that are no need type (a title, a typo) are one ``needs.config`` warning per declaration, naming them, and are ignored.
  A ``target_types`` naming no need type at all is ignored:
  the links keep the target types of the declaration before it, and are unrestricted where none gives any.
  A :ref:`derived <needs_derive>` link type takes none in this release: beside ``derive`` or ``derive_by_type`` it is reported (``needs.derive_invalid``) and ignored.
  A need type may narrow it for its needs, see :ref:`needs_types_fields`.
  *New in version 9.1.0.*
- ``color`` (optional): The colour a :ref:`needflow` draws the link type's edges to needs in: ``#`` and three or six
  hex digits, such as ``"#00AA00"``. Unset by default: the engine's own colour. See :ref:`links_look`.
- ``line`` (optional): The line a :ref:`needflow` draws the link type's edges to needs with: ``solid``, ``dashed``,
  ``dotted`` or ``thick``. See :ref:`links_look`.
- ``arrow`` (optional): The heads a :ref:`needflow` draws on the link type's edges: ``normal``, ``none``, ``both``,
  ``circle`` or ``diamond``. See :ref:`links_look`.
- ``style`` (optional): A plantuml style description, e.g. "#FFCC00". Used for :ref:`needflow`. See :ref:`links_style`.
- ``style_part`` (optional): Same as ``style``, for a link to a :ref:`need part <need_part>`: the edge to the part's
  node, or the edge to the part's need in a needflow that draws needs alone (:ref:`needflow_need_parts`).
  See :ref:`links_style`.
- ``style_start`` (optional): See :ref:`needflow_style_start`.
- ``style_end`` (optional): See :ref:`needflow_style_start`.

Any other key in an entry, such as a misspelt ``target_types``, and a keyword the ``schema`` of a link type
(or its ``items`` or ``contains``) does not have, such as ``uniqueItems``, is reported and ignored as in a
:ref:`needs_fields` entry, one ``needs.config`` warning per key
(an ``option``, left from a :ref:`needs_extra_links` entry, is accepted where it repeats the entry's name, and reported where it gives another)::

   needs_links['verifies'] has an unknown key 'target_type'; known keys are allow_dead_links, arrow, color, copy, default, derive, derive_by_type, description, incoming, line, outgoing, parse_conditions, parse_dynamic_functions, parse_variants, points_to, predicates, schema, style, style_end, style_part, style_start, summary, target_types; the key is ignored
   needs_links['verifies'].schema has an unknown keyword 'uniqueItems'; known keywords of a link type's schema are contains, items, maxContains, maxItems, minContains, minItems, type; the keyword is ignored

A need type may declare a link type anew for its needs, narrowing it: see :ref:`needs_types_fields`.
A link type the need types that have it declare alone, with its labels, ``copy`` and dead links, needs no entry here (:ref:`needs_types_fields`).

Configuration example:

.. code-block:: python

   needs_links = {
       "checks": {},
       "triggers": {
           "description": "Links to needs that are triggered by this need",
           "predicates": [
               ('"urgent" in tags', ["ID999", "ID998"]),
           ],
           "default": ["ID123"],
           "incoming": "is triggered by",
           "outgoing": "triggers",
           "copy": False,
           "allow_dead_links": True,
           "style": "#00AA00",
           "style_part": "#00AA00",
           "style_start": "-",
           "style_end": "--o",
       },
   }

The above example configuration allows the following usage:

.. syntax-example::

   .. req:: My requirement
      :id: EXTRA_REQ_001

   .. test:: Test of requirements
      :id: EXTRA_TEST_001
      :checks: EXTRA_REQ_001, DEAD_LINK_NOT_ALLOWED
      :triggers: DEAD_LINK

Link types with name **links** and **parent_needs** are added by default.
You are free to overwrite the default config by defining your own type with name **links** or **parent_needs**.
This type will be used as default configuration for all links.

The back links of a link type are named ``<name>_back`` on every need.
A link type whose back links would have the name of a field -- of :ref:`needs_fields` or :ref:`needs_extra_options`,
or one an extension or a service registers -- or of another link type, one not refused itself, is refused, one ``needs.config`` warning naming both::

   needs_links entry 'x' declares the link type 'x', whose back links would be 'x_back', which is a field (from needs_fields); the link type is ignored

and does not exist: the need directive has no option of its name, its needs have no back links,
and neither the needs.json, a :ref:`needflow` nor a :ref:`needtable` knows it; the field (or link type) ``x_back`` keeps its values.
A link type that is itself refused claims no name: of the link types ``x``, ``x_back`` and ``x_back_back``,
``x_back`` is refused and ``x`` kept, its back links named ``x_back``.
The back links of ``links`` and ``parent_needs`` yield to nothing: a link type, or a field, named ``links_back`` or ``parent_needs_back`` is ignored instead,
one ``needs.config`` warning.

Default values
++++++++++++++

.. versionadded:: 7.0.0

A link type's ``default`` and ``predicates`` are given, and evaluated, as a field's are:
see :ref:`needs_fields_defaults` for the values they take and the data a match expression reads.

For example:

.. code-block:: python

   needs_links = {
       "custom_link": {
           "predicates": [
               # if status is "done", set to ["ID123"]
               ("status == 'done'", ["ID123"]),
               # else if status is "ongoing", set to a dynamic value
               ("status == 'ongoing'", '[[copy("yyy")]]'),
           ],
           # the base default is a dynamic value
           "default": '[[copy("xxx")]]',
       },
   }

.. _`allow_dead_links`:

allow_dead_links
++++++++++++++++

.. versionadded:: 0.6.3

By setting ``allow_dead_links`` to ``True``, referenced, but not found needs do not throw a warning.
Instead the same text gets printed as log message on level ``INFO``.

Filtering
^^^^^^^^^

Need objects have the two attributes ``has_dead_links`` and ``has_forbidden_dead_links``.
``has_dead_links`` gets set to ``True``, if any dead link was found in the need.
And ``has_forbidden_dead_links`` is set to ``True`` only, if dead links were not allowed
(so ``allow_dead_links`` was set to ``False`` for at least one link type with dead links).
A :ref:`union <needs_derive_union>` its rule computed counts only through its members:
its dead links are forbidden where a member holding them does not allow dead links, as they are drawn.

HTML style
^^^^^^^^^^

Also dead links get specific CSS attributes on the HTML output:
``needs_dead_link`` for all found dead links and an additional ``forbidden`` for link_types
with ``allow_dead_links`` not set or set to ``False``.

By default not allowed dead links will be shown in red , allowed ones in gray (see above example).

.. _`links_look`:

line / arrow / color
++++++++++++++++++++

.. versionadded:: 9.4.0

How a :ref:`needflow` draws the edges of a link type, on PlantUML and on Graphviz alike:

.. code-block:: toml

   [needs.links.verifies]
   line = "dashed"
   arrow = "diamond"
   color = "#00AA00"

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   - * key
     * values
     * unset
   - * ``line``
     * ``solid``, ``dashed``, ``dotted``, ``thick``
     * what ``style``, ``style_start`` and ``style_end`` say (below), else the engine's own line
   - * ``arrow``
     * ``normal``, ``none``, ``both``, ``circle``, ``diamond``
     * what ``style_start`` and ``style_end`` say: by default a ``normal`` head at the target
   - * ``color``
     * ``#`` and three or six hex digits, in either case, such as ``#0A0`` or ``#00aa00``
     * what ``style`` says, else the engine's own colour

A word is read whatever its case, and a value with blanks (spaces, tabs, line breaks) around it as without them.
An empty value, or one of blanks alone, is unset, with no warning.
``line`` and ``color`` draw the edges to needs; ``arrow`` draws the heads of every edge of the link type,
an edge to a :ref:`need part <need_part>` included, whose line and colour stay what ``style_part`` and the ends draw.
The built-in link types ``links`` and ``parent_needs`` have no colour of their own,
so a link type that sets no colour, in ``color`` or in ``style``, is drawn in the engine's own colour,
and ``#000000`` is a colour like any other: black.
The same values hold for a link type declared in ``[needs.links.<name>]``, in :ref:`needs_extra_links`,
or on need types alone (:ref:`needs_types_fields`), where they are the same on every need type.

What each engine is given:

.. list-table::
   :header-rows: 1

   - * value
     * PlantUML
     * Graphviz
   - * ``line = "solid"``
     * ``-->``
     * ``style="solid"``
   - * ``line = "dashed"``
     * ``-[dashed]->``
     * ``style="dashed"``
   - * ``line = "dotted"``
     * ``-[dotted]->``
     * ``style="dotted"``
   - * ``line = "thick"``
     * ``-[bold]->``
     * ``style="bold"``
   - * ``arrow = "normal"``
     * ``-->``: a head at the target
     * ``arrowhead=vee``
   - * ``arrow = "none"``
     * ``--``: no head
     * ``arrowhead=none``
   - * ``arrow = "both"``
     * ``<-->``: a head at each end
     * ``dir=both, arrowtail=vee, arrowhead=vee``
   - * ``arrow = "circle"``
     * ``--0``: a hollow circle at the target
     * ``arrowhead=odot``
   - * ``arrow = "diamond"``
     * ``--o``: a hollow diamond at the target
     * ``arrowhead=odiamond``
   - * ``color = "#00AA00"``
     * ``-[#00AA00]->``: the line and its heads
     * ``color="#00AA00"``

Together, ``line = "dashed"``, ``arrow = "circle"`` and ``color = "#AA0000"`` are ``-[dashed,#AA0000]-0`` on PlantUML.

**The keys that hold PlantUML syntax.**
A link type's :ref:`style <links_style>`, :ref:`style_start and style_end <needflow_style_start>` are written as they
are for PlantUML and translated for Graphviz, as before. They are also read as the three values above,
where the link type does not set them:

.. list-table::
   :header-rows: 1
   :widths: 50 50

   - * written
     * read as
   - * the last of ``solid``, ``dashed``, ``dotted`` and ``bold`` among the comma-separated words of ``style``
     * that ``line``, ``bold`` as ``thick``
   - * no such word, and a ``.`` in ``style_start`` or ``style_end``
     * ``line = "dashed"``: PlantUML draws a ``.`` of an arrow in the dash pattern of ``dashed``
   - * the last word of ``style`` that is ``#`` and three or six hex digits
     * that ``color``
   - * ``style_start`` followed by ``style_end``, ending in ``>``, ``-`` or ``.``, ``o``, ``0`` (zero)
     * ``arrow`` ``normal``, ``none``, ``diamond``, ``circle``; when it starts with ``<``, ``normal`` is ``both``
       and any other head is read as nothing
   - * ``style_part``
     * nothing: it draws the edges to need parts, as before

So the default ``-`` and ``->`` read as ``arrow = "normal"``, ``style_end = "-o"`` as ``arrow = "diamond"``,
and ``style = "dashed,#00AA00"`` as ``line = "dashed"`` and ``color = "#00AA00"``.
Of two line words or two colours, the last is read, as PlantUML and Graphviz draw the last:
``style = "dashed,dotted"`` is dotted.
A colour token the reading does not accept (``#00AA00FF``, ``#red``) written after a usable one
is what both engines draw; it is not read.
This reading is pinned, engine-free, by the conformance corpus ``tests/fixtures/link_look_conformance.toml``,
which other tools reading a Sphinx-Needs configuration share.

A key that is set changes its own property, on either engine, and nothing else an engine drew:
``line`` takes the place of the line words of ``style``, ``color`` of its colours (the words starting with ``#``),
``arrow`` of the heads of ``style_start`` and ``style_end``.
There is one exception: ``arrow`` takes the place of ``style_start`` and ``style_end`` whole, but for the line they drew,
so a direction, a length or a colour written in them goes with them.
And on PlantUML a ``line`` or a ``color`` is written in the arrow's brackets,
and PlantUML loses the whole diagram where they come before the arrow's first line character, and in some other places
(:ref:`needflow_style_start`).
So ``line = "dashed"`` beside ``style = "dotted,#AA0000"`` is drawn ``-[#AA0000,dashed]->`` on PlantUML,
and ``arrow = "none"`` beside ``style_start = "<-"`` and ``style_end = "down-->"`` is ``--``.
``line`` names the whole stroke: beside a ``thickness=N`` of ``style``, PlantUML draws a ``dashed``, ``dotted`` or
``thick`` line at that word's own width (``solid`` writes no word, so the width stays).
The line ``style_start`` and ``style_end`` draw stays: a ``.`` there is a dashed line on PlantUML,
so ``arrow = "diamond"`` beside ``style_start = "<."`` and ``style_end = ".>"`` is ``-[dashed]-o``
where nothing else sets the line, on an edge to a need and on an edge to a part alike,
the ``dashed`` written first, before a ``thickness=N`` it would otherwise reset
(Graphviz never drew that ``.``: it draws the line ``style`` gives, with ``arrow`` or without);
and where an edge's line is ``solid`` (``line = "solid"``, or ``solid`` the last line word of its ``style``),
PlantUML is given a ``.`` there as ``-``, as nothing in the brackets could make that arrow solid.
Where nothing takes their place, they are written exactly as they were,
but for a ``solid`` and a blank or an empty piece in ``style`` (:ref:`links_style`),
and some brackets written where PlantUML takes none (:ref:`needflow_style_start`).

A ``line``, ``arrow`` or ``color`` that is none of the values above, and not empty (``wavy``, ``bold``, ``red``,
``#00AA00FF``, a number), is one ``needs.config`` warning, with no location, and is unset, as if it were not written::

   the value 'wavy' of key 'line' of link type 'verifies' in 'needs_links' is not usable (accepted: one of solid, dashed, dotted, thick); the key is unset

The ``color`` of a link type was accepted whatever it held before 9.4.0, and drawn by no engine;
a build with ``-W`` whose ``color`` is not a hex colour now fails on that warning.
Correct the value, or add ``needs.config`` to ``suppress_warnings``, which silences every warning about the configuration.

.. _`links_style`:

style / style_part
++++++++++++++++++

The style string can contain the following comma separated information:

* **color**: ``#`` and three or six hex digits, such as ``#ffcc00``.
  A colour name is not one: PlantUML refuses ``red`` there, and the whole diagram is lost;
  ``#red`` is drawn red by PlantUML and black by Graphviz.
* **line style**: dotted, dashed, bold. A ``solid`` is drawn as the default line:
  PlantUML refuses the word, so it is not written for PlantUML,
  and where it is the last line word no line word is, so that the line drawn is the last word's.

Of two line words or two colours, PlantUML and Graphviz draw the last.
PlantUML refuses a blank around a token or an empty piece inside its brackets, and loses the whole diagram,
so such a value is given to PlantUML trimmed, its empty pieces left out:
``dotted, #AA0000`` is written ``-[dotted,#AA0000]->``, and ``dotted,`` is written ``-[dotted]->``.
A no-break space is not a blank there: a value with one around a token keeps it, and still loses the diagram.

Valid configuration examples are:

* ``#ffcc00``
* ``dashed``
* ``dotted,#ff0000``

An empty string uses the default plantuml settings.
A value that is not a string (a number, ``None``, a list) in :ref:`needs_links` or ``needs_extra_links``
(or their ``ubproject.toml`` tables) is a ``needs.config`` warning, and gives no line and no colour:
Graphviz draws the default line;
PlantUML is given nothing for ``0``, ``False``, ``None`` and an empty list or mapping, as for an empty string,
and the text of any other in the brackets, as before (``-[3]->``, ``-[True]->``, ``-[['dashed']]->``),
each of which loses the diagram.
A need type's declaration of the link type (the ``links`` of a ``needs_types`` entry) ignores such a key instead,
with its own ``needs.config`` warning, and the key's default stands.
The line and colour of ``style`` are read as the link type's ``line`` and ``color``, which take their place where set
(:ref:`links_look`).

.. _`needflow_style_start`:

style_start / style_end
+++++++++++++++++++++++

These two options can define the arrow type, line type and line length.

See `Plantuml documentation page <https://plantuml.com/en/component-diagram>`_ for details about supported formats.

Here are some examples:

.. list-table::
   :header-rows: 1

   - * description
     * style_start
     * style_end
   - * default
     * ``-``
     * ``->``
   - * reverse
     * ``<-``
     * ``-``
   - * Both sides, dotted line
     * ``<.``
     * ``.>``
   - * Deeper level / longer line
     * ``--``
     * ``->``

PlantUML loses the whole diagram where an arrow's brackets come before its first line character
(``-``, ``.``, ``=`` or ``~``): right after the source name, a blank or a head (``[dotted]->``, ``<[dotted]->``);
and it loses it in some other places too, named below.
So where ``style_start`` holds no line character
and a ``style`` (or a :ref:`line or color <links_look>`) is written in brackets,
they are written right after the first line character of ``style_start`` followed by ``style_end``:
``style_start = ""`` and ``style_end = "->"`` beside ``style = "dotted"`` are ``-[dotted]>``,
``style_start = "<"`` and ``style_end = "->"`` are ``<-[dotted]>``,
and so are ``style_start = ""`` and ``style_end = "<->"``,
each drawn with the heads, the direction and the length it has without the brackets.
But where ``style_start`` or ``style_end`` holds brackets of its own (``-[hidden]->``, ``-[norank]->``, ``-[#0000FF]->``),
they are written as before, as PlantUML keeps only the first of two groups and the moved brackets would draw the hidden
link, or lose the layout or the colour: ``style_start = "<"`` and ``style_end = "-[norank]->"`` are
``<[dotted]-[norank]->``, which loses the diagram, and ``style_start = ""`` and ``style_end = "-[hidden]->"`` are
``-[dotted][hidden]->``, drawn with the link visible.
Where ``style_start`` holds a line character, the brackets are written right after it, as before,
so the diagram is still lost for ``style_start = "-0"`` and ``style_end = "->"`` (``-0[dotted]->``),
for ``"-left-"`` and ``">"`` (``-left-[dotted]>``),
and for the default ``"-"`` with ``"-up->"``, ``"-0->"`` or ``"-left->"``
(``-[dotted]-up->``, ``-[dotted]-0->``, ``-[dotted]-left->``).
Write the direction word or the ``0`` at the very start of ``style_end``, with no line character before it:
``"-"`` and ``"left->"`` are ``-[dotted]left->``, drawn as ``-left->`` is,
and ``"-"`` and ``"0->"`` are ``-[dotted]0->``, drawn as ``-0->`` is.
Where ``style_start`` holds no line character, the diagram is still lost
for a ``style_end`` with a second line character before a direction word,
or before a ``0`` with more of the arrow after it:
``style_start = "<"`` and ``style_end = "--up->"`` are ``<-[dotted]-up->``.
Write the direction word in ``style_start`` instead:
``"<--up"`` and ``"->"`` are ``<--up[dotted]->``, drawn as ``<--up->`` is;
a ``0`` has no such way out (``"<--0"`` and ``"->"`` are ``<--0[dotted]->``, which is lost).
A pair with no line character at all (``>``, ``<``) loses the diagram with brackets and without them.
A ``style_start`` or ``style_end`` that is not a string, in :ref:`needs_links` or ``needs_extra_links``
(or their ``ubproject.toml`` tables), is a ``needs.config`` warning, and is read as an empty string;
a need type's declaration of the link type ignores it, with its own warning, and the default stands.

Use ``style_start`` and ``style_end`` like this:

.. code-block:: python

   needs_links = {
       "tests": {
           "incoming": "is tested by",
           "outgoing": "tests",
           "copy": False,
           "style_start": "<-",
           "style_end": "down-->",
           "style": "#00AA00",
           "style_part": "dotted,#00AA00",
       },
   }

.. note::

   Some plantuml diagrams have restrictions in the order of color (``style``)
   and orientation (``left``, ``right``, ``up`` and ``down``). We suggest to set the orientation
   in ``style_end`` like in the example above, as this is more often supported.

.. _`needs_variant_data`:

needs_variant_data
~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.2.0

Provides structured variant data accessible under the ``var`` namespace in :ref:`filter expressions <filter_string>`.
This replaces the flat :ref:`needs_filter_data` option with a namespaced, nested data structure
that avoids collisions with need field names.

The dot-access syntax (``var.build.debug``) is more readable than dictionary-style access (``var["build"]["debug"]``)
and mirrors `Jinja2 template syntax <https://jinja.palletsprojects.com/en/latest/templates/#variables>`__,
which Sphinx users are already familiar with.

Configuration example:

.. code-block:: python

   needs_variant_data = {
       "cpu": "arm",
       "debug": True,
       "build": {
           "optimization": 2,
           "features": ["feature_a", "feature_b"],
       },
   }

The data is then available in filter expressions via the ``var`` namespace:

.. code-block:: rst

   .. needtable::
      :filter: var.cpu == "arm" and var.build.debug == True

   .. needlist::
      :filter: "feature_a" in var.build.features

**Allowed data shape:**

- Top-level must be a dictionary with string keys.
- Intermediate nodes: dictionaries only.
- Leaf values: ``str``, ``bool``, ``int``, ``float``, or uniform lists of these types.
- Arrays must be uniform (all elements the same scalar type).
- No ``None`` values, no dictionaries inside arrays.

Accessing a missing key raises an ``AttributeError``, which helps catch typos in filter expressions.

The ``var`` namespace can also be referenced directly within need field values using the
:ref:`<{ ... }> syntax <needs_variant_data_references>`.

Default: ``{}``

In a :ref:`toml file <needs_from_toml>` the inline table is ``data`` in the :ref:`[variants] table <needs_from_toml_variants>`.

.. seealso::

   :ref:`needs_variant_data_file` for loading variant data from a JSON file.

.. _`needs_variant_data_file`:

needs_variant_data_file
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.2.0

.. versionchanged:: 8.4.0
   The file is loaded while the configuration is being initialised, rather than
   once document reading starts.

Path to a JSON file containing variant data. The file is loaded and its contents
are made available under the ``var`` namespace, just like :ref:`needs_variant_data`.

If both ``needs_variant_data_file`` and ``needs_variant_data`` are set, the file is loaded first
and the inline dictionary is deep-merged on top (inline values win on conflict).

The path is resolved relative to the Sphinx ``confdir`` (the directory containing ``conf.py``).
In a :ref:`toml file <needs_from_toml>` the file is ``data_file`` in the :ref:`[variants] table <needs_from_toml_variants>`,
and it is resolved relative to the directory containing the toml file.

The file is read during configuration initialisation (a file named in the toml file is read
twice there: once when the toml file is read, and once when the variant data is resolved),
so a missing file or one whose contents are not valid variant data fails the build before
any document is read. The merged result becomes the value of :ref:`needs_variant_data`, which means it is
also what Sphinx compares between builds: editing the file changes the configuration and
re-reads every document, while leaving it alone no longer does.

Configuration example:

.. code-block:: python

   needs_variant_data_file = "variants/arm_debug.json"

Where ``variants/arm_debug.json`` contains:

.. code-block:: json

   {
     "cpu": "arm",
     "debug": true,
     "build": {
       "optimization": 2,
       "features": ["feature_a", "feature_b"]
     }
   }

This is particularly useful for switching configurations at build time:

.. code-block:: bash

   sphinx-build -D needs_variant_data_file=variants/x86_release.json docs/ _build/

Default: ``None``

.. _`needs_allow_unsafe_filters`:

needs_allow_unsafe_filters
~~~~~~~~~~~~~~~~~~~~~~~~~~

Allow unsafe filter for :ref:`filter_func`. Default is ``False``.

If set to True, the filtered results will keep all fields as they are returned by the dynamic functions.
Fields can be added or existing fields can even be manipulated.
A field with a :ref:`derive <needs_derive>` rule cannot be manipulated, whatever this option says:
``need[name] = value`` on one raises ``KeyError``, and the build fails.

.. note:: Keep in mind this only affects the filter results, original needs as displayed somewhere else are not modified.

If set to False, the filter results contains the original need fields and any manipulations of need fields are lost.

.. code-block:: python

   needs_allow_unsafe_filters = True

.. _`needs_filter_max_time`:

needs_filter_max_time
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 4.0.0

If set, warn if any :ref:`filter processing <filter>` call takes longer than the given time in seconds.

.. _`needs_derive_max_links_per_need`:

needs_derive_max_links_per_need
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.1.0

Default: ``100``

How many links per need of the project a link type may compute before it is reported:
when the lists a ``links`` or ``content_links`` rule computes (:ref:`needs_derive`),
or the :ref:`links_from_filter`, :ref:`links_from_content <links_content>` and :ref:`links_from_match` calls of a link type without one,
hold more links in all than this value times the needs of the project,
the warning ``needs.derive_dense`` names the link type once (see :ref:`needs_derive_cost`).
Written links, those a :ref:`needextend` adds and back links are not counted;
the needs of the project are every need, external and imported ones too, but not need parts.

``0`` (or less) never warns, and ``suppress_warnings = ["needs.derive_dense"]`` silences it.
Unlike :ref:`needs_filter_max_time` it counts rather than times, so every build of the same project warns alike.

.. code-block:: toml

   [needs]
   derive_max_links_per_need = 500

.. _`needs_views_max_items`:

needs_views_max_items
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.4.0

The maximum number of items a view directive shows, when it does not set its own ``max_items`` option.

It applies to :ref:`needlist`, :ref:`needtable` and :ref:`needflow`, which count needs (and the need parts their
filter selects, :ref:`needs_views_include_parts`),
and to :ref:`needsequence`, which counts messages.
The limit is applied after filtering and sorting, so a view keeps the first items it would otherwise have shown,
and reports how many it is hiding.
A truncated view says so in the page and emits a ``needs.max_items`` warning,
so that a build does not have to be read page by page to find it;
a project that caps deliberately can silence the warning with
``suppress_warnings = ["needs.max_items"]``.

A value of ``0`` means that nothing is limited.
A single view can opt out of a project-wide limit again with ``:max_items: 0``.

.. code-block:: python

   needs_views_max_items = 50

Default: :need_config_default:`views_max_items`

.. _`needs_views_include_parts`:

needs_views_include_parts
~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.4.0

Whether a view's filter is tested on the :ref:`need parts <need_part>` beside the needs.
The views are :ref:`needtable`, :ref:`needlist`, :ref:`needflow`, :ref:`needgantt`,
a content line of :ref:`needpie` and a cell of :ref:`needbar` (with the scope of either chart,
:ref:`needpie_scope`), and :ref:`need_count`; their filter is the ``:filter:`` option, ``:status:``, ``:tags:`` and
``:types:``, :ref:`filter_code` and a :ref:`filter function <filter_func>`.

* ``True``: the filter is tested on every need and every need part, and a part that passes is an item of the view
  of its own: a row, a line, a node inside its need, a gantt element, a count of one.
* ``False``: the filter is tested on the needs alone, so ``is_part`` selects nothing, and a view shows a need's parts
  only where it asks: a needtable with :ref:`show_parts <needtable_show_parts>` lists the parts of each need it
  lists, under it, and a needflow with :ref:`show_parts <needflow_show_parts>` draws each need it draws with its
  parts inside it, under every value, though what a filter that reads ``needs`` itself selects can still differ by
  value (:ref:`needflow_show_parts`).
  A filter that tests each need on its own selects the needs it selects under ``True``, in the same
  order. A :ref:`needflow` draws a link to a part of a need it shows as an edge to that need, in the link
  type's ``style_part`` (dotted by default), labelled with the part's id: the links of one need, of one link type,
  to parts of one need are one edge, naming the parts in the need's order (:ref:`needflow_need_parts`).
  Filter code and a filter function are handed needs alone, and their
  result is matched to them, so a part the code builds itself is dropped (kept with
  :ref:`needs_allow_unsafe_filters`).

**Unset (the default), it is** ``True`` **in 9.x, and** ``False`` **from 10.0**: from 10.0 a view lists needs, not
need parts, unless it asks (a needtable and a needflow can, each with ``:show_parts:``). Set it either way to keep a project's views
through that release:

.. code-block:: python

   needs_views_include_parts = True

or in ``ubproject.toml``:

.. code-block:: toml

   [needs]
   views_include_parts = true

While it is unset, a place reports ``needs.views_include_parts``, once, where it is written, as its result
decides:

* each view, chart line or cell and :ref:`need_count` whose result holds a need part, saying how many need parts its
  filter selects (a chart line, a cell or a count: how many it counts). The number is taken before any ``max_items``
  cap, as the filter selects it: a capped view whose parts fall beyond the cap changes too, as its needs move up
  into the window or the total its notice gives shrinks. A needtable with ``:show_parts:`` counts the parts it lists
  on rows of their own, those whose need is not a row; one whose matched parts are each listed under their need is
  not reported.
* each :ref:`needflow` that from 10.0 draws links to parts of its needs as edges to the parts' needs, where today it
  draws no edge for them or an edge to the part, saying how many: the links of the needs its ``max_items`` window
  keeps once it holds needs alone (with the parts its filter selects, in one report, where it selects any). A
  needflow with :ref:`show_parts <needflow_show_parts>` is not reported: it draws the same whatever the value, but
  where its filter reads ``needs`` itself, which the report sees in no view (below).

Setting the value either way silences it (``True`` keeps the views as they are, ``False`` selects needs alone now),
as does ``suppress_warnings = ["needs.views_include_parts"]``. :ref:`needextract`, which never shows a part, is not
reported.

The report sees what a place's result holds, and no more. It cannot see a view whose filter string, filter code or
filter function reads ``needs`` itself (how many needs there are, say, or which parts some need has), nor a chart's
``:filter-func:``: such a place can change at 10.0 without a report, and a needflow among them can be reported with
a number of links it does not then draw. And it can report a place whose output does not change: filter code or a
filter function that builds parts itself, with :ref:`needs_allow_unsafe_filters`; a ``:need_count:`` ratio whose
two halves both hold parts and give the same percentage without them; or a needflow drawn by the graphviz engine
whose filter selects parts of a need it does not show, as graphviz draws no part without its need, nor a link to
one (the plantuml engine draws those links, so there it changes).

It does not reach a filter that is not a view's: :ref:`links_from_filter`, :ref:`links_from_match` and a derived
``links`` rule (:ref:`needs_derive`), which test parts where they are given ``include_parts``, and every other
dynamic function, :ref:`needextend`, :ref:`needs_warnings`, :ref:`needs_constraints`, :ref:`needs_builder_filter`,
the ``filter()`` of :ref:`needuml <needuml_jinja_filter>`, predicates and variants, which test needs alone. So the
``needs.json`` a build writes is the same whatever the value says. Changing it re-reads no document.

.. _`needs_hidden_needs`:

needs_hidden_needs
~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.4.0

How a need with :ref:`hide <need_hide>` set is read and drawn.

* Unset (the default): a need hidden when it is created is not read, and is drawn nowhere. Its content is not
  parsed, so it has none of the parts its content marks, no need written inside it exists, and it has no anchor
  (:ref:`need_hide` lists what it loses). The content of a hidden need :ref:`needimport` creates is still looked
  through for a need written in it that the file does not hold, which is reported
  (:ref:`hidden imported needs <needimport_nested_hidden>`).
* ``"collapsed"``: a hidden need is read as a visible need is read, however ``hide`` was set (the ``:hide:``
  option, a field default or predicate, :ref:`needimport`'s ``:hide:``, a record's ``hide``, a :ref:`list2need`
  item, a need another extension creates). What is drawn is decided when a page is written, from the need's
  ``hide`` once every :ref:`needextend` is applied:

  * in a builder writing HTML (``html``, ``dirhtml``, ``singlehtml``, ``epub``): its card, inside a closed
    disclosure whose summary is the card's header (type, title and id). The need's own anchor is outside the
    disclosure, so a link to the need lands on it closed; a link to something inside it (a part, a need nested
    in it, a label) opens it, in a browser that opens a ``<details>`` holding the target of a link;
  * in every other builder (``latex``, ``text``, ``man``, ``texinfo``, ``gettext``, and any other), which has no
    disclosure: its card, written as a visible need's card is. What such a builder writes for the project is
    what it writes for the same project with the ``hide`` taken off, but for the output of a hidden need's
    pre and post templates, which is not drawn, and for whatever reads ``hide`` itself (:ref:`need_hide`).

Any other value is reported as ``needs.config`` (a value that is not a string gets Sphinx's own type warning
too), and read as unset.

.. code-block:: python

   needs_hidden_needs = "collapsed"

or in ``ubproject.toml``:

.. code-block:: toml

   [needs]
   hidden_needs = "collapsed"

Setting the value, or changing it, re-reads every document.

.. _`needs_uml_process_max_time`:

needs_uml_process_max_time
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 4.0.0

If set, warn if any :ref:`needuml` or :ref:`needarch` jinja content rendering takes longer than the given time in seconds.

.. _`needs_flow_engine`:

needs_flow_engine
~~~~~~~~~~~~~~~~~

.. versionadded:: 3.0.0

Select between the rendering engines for :ref:`needflow` diagrams,

* ``plantuml``: Use `PlantUML <https://plantuml.com/>`__ to render the diagrams (default).
* ``graphviz``: Use `Graphviz <https://graphviz.org>`__ to render the diagrams.

Any other value is reported as a ``needs.config`` warning, once for the project,
and every diagram is drawn with the default engine.

.. _`needs_flow_direction`:

needs_flow_direction
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.4.0

The direction :ref:`needflow` diagrams flow in by default:
``down`` (the default), ``up``, ``right`` or ``left``.

.. code-block:: python

   needs_flow_direction = "right"

A diagram overrides it with :ref:`needflow_direction`;
only a diagram that does not set the option consults this value.

.. _`needs_flow_legends`:

needs_flow_legends
~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.4.0

Named legend configurations that a diagram selects by name with
:ref:`show_legend <needflow_show_legend>`.

.. code-block:: python

   needs_flow_legends = {
       "beside": {"parts": ["types", "links"], "placement": "external"},
   }

Default value: ``{}``.

``parts`` is a **list** of the sections to describe -- ``types``, ``links`` or both --
**in the order they are shown**; it defaults to ``["types"]``.

Order is contract, not an artefact of how the list happens to be written:
``["links", "types"]`` puts the link table first and keeps it there on every engine,
so a reader scanning two diagrams finds the same section in the same place.

Only a list is accepted.
A bare string such as ``"both"`` is reported and ignored --
a single name cannot express an order,
and a second accepted spelling would have to keep meaning the same thing
in every tool that reads this configuration.

``placement`` is a *preference*, not a demand:

``internal``
   Draw the legend inside the picture where the engine can,
   and beside it where the engine cannot.
``external``
   Draw the legend beside the picture, as a document table.
   The table looks the same on every engine, its text is selectable and searchable,
   and it can describe link types -- which no in-diagram legend ever could.

Unset, ``placement`` takes **the engine's own default placement**.
There is no single right answer to write down here:
both engines in Sphinx-Needs can draw a legend of need types inside the picture and
always have, so unset means ``internal`` for them,
while an engine with no legend construct at all has only the external table to fall
back on and unset means ``external`` for it.
Naming the engine's default, rather than a fixed value, is what keeps one contract
across the tools that read this key.

An engine that cannot draw the legend asked for inside the picture substitutes the
external one without warning.
Both engines here draw an in-image legend of need types, and neither can describe link
types that way, so a legend whose ``parts`` include ``links`` is always drawn beside the
diagram however it was placed.

That substitution is silent by design.
The two legends carry identical information and differ only in where they sit,
so it is a cosmetic one,
and a warning about it would be unactionable on a project whose other engine can never
satisfy the preference.

An entry that cannot be used is reported as a ``needs.config`` warning, once for the
project, and the rest of the configuration is still read.

.. _`needs_flow_show_legend`:

needs_flow_show_legend
~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.4.0

Which entry of :ref:`needs_flow_legends` a diagram gets
when it asks for a legend without naming one.

.. code-block:: python

   needs_flow_show_legend = "beside"

Default value: ``""``.

This selects *which* legend, never *whether* one is drawn:
a diagram still has to ask, with :ref:`show_legend <needflow_show_legend>`.
There is deliberately no project-wide way of putting a legend on every diagram --
a legend describes one picture, and the decision belongs with that picture.

A diagram that names its own legend overrides this;
a diagram whose name is not defined falls back to it, having said so.
If this value names nothing either,
that is reported once for the build and the engine's own legend is drawn.

.. _`needs_flow_show_links`:

needs_flow_show_links
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.3.11

.. versionchanged:: 8.4.0
   Accepts a value as well as a boolean.

What :ref:`needflow` diagrams label their connections with by default:
``none`` (the default), ``outgoing``, ``incoming`` or ``type``.

.. code-block:: python

   needs_flow_show_links = "outgoing"

Default value: ``False``, i.e. ``none``.

``True`` and ``False`` are also accepted, and mean ``outgoing`` and ``none``, which is
what they have always meant.
The same goes for any other non-string value: this option was declared a boolean for
years, so a truthy one such as ``1`` still draws labels.
A *string* that is not one of the four values is a mistake rather than a truth value, so
it warns and falls back to ``none`` -- which is the one input whose behaviour changes,
since it used to draw labels.

A diagram overrides it with :ref:`show_link_names <needflow_show_link_names>`,
including turning labels off again with ``none``.

.. note::

   Every enumerated ``needs_flow_*`` value -- this one, :ref:`needs_flow_direction`
   and :ref:`needs_flow_engine` -- is matched without regard to case or surrounding
   whitespace, exactly as the matching directive option is.

.. _`needs_flow_link_types`:

needs_flow_link_types
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.3.11

.. code-block:: python

   needs_flow_link_types = ['links', 'blocks', 'tests']

Default value: ``['links']``

This setting does not change what a :ref:`needflow` draws, with either engine. A needflow
without :ref:`needflow_link_types` draws every link type but the summary ones
(``summary = true`` in :ref:`needs_links`), whatever this setting lists; the setting is read
only when that set is empty -- when every link type is a summary -- and then leaves the
summaries out as well, so the needflow draws no link. To choose the link types a needflow
draws, give it :ref:`needflow_link_types`.

.. _`needs_flow_configs`:

needs_flow_configs
~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.5.2

``needs_flow_configs`` must be a dictionary which can store multiple `PlantUML configurations <https://plantuml.com/>`_.
These configs can then be selected when using :ref:`needflow`.

.. code-block:: python

   needs_flow_configs = {
      'my_config': """
          skinparam monochrome true
          skinparam componentStyle uml2
      """,
      'another_config': """
          skinparam class {
              BackgroundColor PaleGreen
              ArrowColor SeaGreen
              BorderColor SpringGreen
          }
      """
   }

This configurations can then be used like this:

.. syntax-example::

   .. needflow::
      :tags: flow_example
      :types: spec
      :config: lefttoright,my_config

Multiple configurations can be used by separating them with a comma,
these will be applied in the order they are defined.

See :ref:`needflow config option <needflow_config>` for more details and already available configurations.

.. _`needs_graphviz_styles`:

needs_graphviz_styles
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 3.0.0

This must be a dictionary which can store multiple `Graphviz configurations <https://graphviz.org>`__.
These configs can then be selected when using :ref:`needflow` and the engine is set to ``graphviz``.

Each configuration maps an element type -- ``root``, ``graph``, ``node`` or ``edge`` --
to a mapping of the attributes to set on it.
An element type holding anything else is reported as a ``needs.needflow`` warning
and ignored, rather than failing the build.

.. code-block:: python

   needs_graphviz_styles = {
       "my_config": {
           "graph": {
               "rankdir": "LR",
               "bgcolor": "transparent",
           },
           "node": {
               "fontname": "sans-serif",
               "fontsize": 12,
           },
           "edge": {
               "color": "#57ACDC",
               "fontsize": 10,
           },
       }
   }

This configurations can then be used like this:

.. code-block:: restructuredtext

   .. needflow::
       :engine: graphviz
       :config: lefttoright,my_config

Multiple configurations can be used by separating them with a comma,
these will be merged in the order they are defined.
For example ``my_config1,my_config2`` would be the same as ``my_config3``:

.. code-block:: python

   needs_graphviz_styles = {
       "my_config1": {
           "graph": {
               "rankdir": "LR",
           }
       },
       "my_config2": {
           "graph": {
               "bgcolor": "transparent",
           }
       }
       "my_config3": {
           "graph": {
               "rankdir": "LR",
               "bgcolor": "transparent",
           }
       }
   }

.. _`needs_styles`:

needs_styles
~~~~~~~~~~~~

.. versionadded:: 9.4.0

What a style class means in a diagram.
A need's :ref:`style <need_style>` names classes, separated by commas;
an entry of ``needs_styles`` gives a class a ``node`` look,
which :ref:`needflow` draws on both engines,
and ``flow()`` draws in :ref:`needuml` and :ref:`needarch` (:ref:`needuml_jinja_flow`).

.. code-block:: toml

   # ubproject.toml
   [needs.styles.database]
   node = { shape = "cylinder" }

   [needs.styles.open_req]
   node = { fill = "#ffdddd", border = "#cc0000", text = "#660000" }

.. code-block:: python

   # conf.py
   needs_styles = {
       "database": {"node": {"shape": "cylinder"}},
       "open_req": {"node": {"fill": "#ffdddd", "border": "#cc0000", "text": "#660000"}},
   }

Default value: ``{}``.

A need with ``:style: database`` is then drawn as a cylinder, and one with ``:style: open_req, database`` as a
cylinder filled light red, outlined and lettered dark red.
The need's ``style`` counts wherever its value came from, for example: the option, a field default or a need
type's default, a predicate, a dynamic function, the ``:style:`` of a :ref:`needextend`, a variant where ``style``
is a variant option (:ref:`needs_variant_options`), an imported record's own ``style`` or the ``:style:`` of the
:ref:`needimport` that brings it in.
A failed constraint's style is part of the need's ``style`` too (:ref:`needs_constraint_failed_options`):
appended last, or replacing it under ``force_style``, so its class is read like any other and, appended, wins
unless the list names it earlier.
The classes of a ``style`` are its comma-separated names, each trimmed of blanks; a name written twice counts where
it first stands, and a token that is no class name (``a b``, ``9x``) is ignored.
A blank is one of six characters: space, tab, line feed, carriage return, form feed, vertical tab.
Nothing else is trimmed: a no-break space beside a class name inside the list (``a,`` then a no-break space and
``b``) makes that token no class name, ignored as ``a b`` is.
The two ends of a ``:style:`` option or a field default are trimmed before the list is read, a no-break space
included.
Property by property, the **last** class of the list that sets a property wins: ``:style: a, b`` takes ``b``'s fill
where both set one, and ``a``'s text where only ``a`` sets it.
A class with no entry gives nothing, so a class used only by your CSS changes no diagram.
The :ref:`built-in styles <styles>` (``red``, ``green_bar``, ...) carry no node look:
a need with ``:style: red`` is drawn as it was, unless ``needs_styles`` has an entry ``red``,
which then applies as any other.
How each property is weighed against the need type's ``color`` and ``style`` and against a needflow's
``:border_color:`` and ``:highlight:`` is in :ref:`needflow_styles`.

The ``node`` look takes four properties, each optional:

``fill``, ``text``, ``border``
   The fill, the text colour and the border colour, each a **colour**: ``#`` and three or six hex digits, in either
   case (``#f00``, ``#FF0000``), blanks around it trimmed (a no-break space beside it makes it no colour).
   Nothing else is a colour here: not a hex without its ``#``, which Graphviz draws black;
   not four or eight digits (an alpha), and on four PlantUML draws no diagram at all;
   not a colour name, and not a colour function.
``shape``
   One of ten names, matched ignoring case and blanks around it:

   .. list-table::
      :header-rows: 1

      - * shape
        * PlantUML
        * Graphviz
        * PlantUML, a need that has parts or child needs, and ``flow()``
      - * ``rectangle``
        * ``rectangle``
        * ``rectangle``
        * ``rectangle``
      - * ``rounded``
        * ``card``: a rectangle, its corners no rounder than a ``rectangle``'s
        * ``box``, rounded
        * ``card``: a rectangle, a rule under its label when something is drawn inside
      - * ``circle``
        * ``usecase`` (an ellipse)
        * ``circle``
        * ``rectangle``
      - * ``ellipse``
        * ``usecase``
        * ``ellipse``
        * ``rectangle``
      - * ``diamond``
        * ``rectangle``, with one ``needs.needflow`` warning for the project
        * ``diamond``
        * ``rectangle``
      - * ``hexagon``
        * ``hexagon``
        * ``hexagon``
        * ``hexagon``
      - * ``cylinder``
        * ``database``
        * ``cylinder``
        * ``database``
      - * ``document``
        * ``file``: a page with a folded corner
        * ``note``: a page with a folded corner
        * ``file``
      - * ``folder``
        * ``folder``
        * ``folder``
        * ``folder``
      - * ``box3d``
        * ``node``
        * ``box3d``
        * ``node``

   PlantUML has no diamond, and loses the whole diagram when a ``usecase`` holds a block.
   Hence the last column: PlantUML opens a block for a need that has parts or child needs, even when none of them
   is drawn, and a ``circle``, ``ellipse`` or ``diamond`` is a rectangle there.
   ``flow()`` cannot know whether its template writes a block after it, so it draws a shape as that column says.
   Graphviz draws a need as a cluster only when something is drawn inside it: a rectangle with the need's fill,
   text and border but not its shape; otherwise the need is drawn with its shape.
   A :ref:`need part <need_part>` drawn inside its need takes the need's fill, text and border, and is a rectangle
   on both engines.
   The keywords of a need type's ``style`` (``database``, ``node``, ...) are not shape names.

The entries are read once, as the configuration is: each problem is one ``needs.config`` warning naming the
class, the target, the property and the value, and saying what is accepted.
A property whose value cannot be used is unset, and the entry's other properties are kept;
so is an unknown property (``border_width``).
A target other than ``node`` (``card``, ``row``, ``edge``) is reported and ignored: this version draws node
looks alone.
An entry whose name is no class name (a letter or ``_``, then letters, digits, ``_`` or ``-``), or that is no
mapping, is reported and ignored, and a ``needs_styles`` that is no mapping is reported and read as empty.
A project that writes no entry is told nothing and draws what it drew.

Not drawn by this version: the look of a need on its page, of a :ref:`needtable` row, of an edge;
a class in a legend; :ref:`needsequence` participants and :ref:`needgantt` bars; the colour of a needflow's
:ref:`needflow_highlight`, which stays red; and a border's width or line style.

A :ref:`needextend`'s ``:+style:`` adds its classes after a comma and a blank, so the need's classes and the
appended ones each keep their look (``before`` and ``plus`` give ``before, plus``); an empty ``:+style:`` adds no
class and no comma.

.. _`needs_report_template`:

needs_report_template
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 1.0.1

You can customise the layout of :ref:`needreport` with a template of your own.
Set ``needs_report_template`` to the path of the template file:

.. code-block:: python

   needs_report_template = "/needs_templates/report_template.need"

Finding the template
++++++++++++++++++++

``needs_report_template`` is resolved relative to the **source directory** — the directory
Sphinx reads the documents from, which is also the directory holding ``conf.py`` unless
``sphinx-build -c`` separates the two. A leading ``/`` is stripped before that join, so
``"/needs_templates/report_template.need"`` and ``"needs_templates/report_template.need"``
name the same file.

A POSIX-style absolute path is therefore **not** read from where it points. It is stripped
and joined onto the source directory like any other value, which normally ends in a
``Could not load needs report template file ...`` warning naming a path that does not
exist.

On Windows a drive-letter path such as ``D:\templates\report.need`` is an exception: it
is not a relative path, so joining it onto the source directory replaces it, and the file
is read from where it points. The rebase above applies to POSIX-style absolute values.

The first of the following that is set provides the template:

#. the ``:template:`` option of an individual :ref:`needreport` directive
   (see :ref:`template <needreport_template_option>`), resolved relative to the document
   the directive is written in;
#. ``needs_report_template``, resolved relative to the source directory as described
   above;
#. otherwise the packaged default template shown below.

.. note::

   The file extension is not checked, so any is accepted; ``.rst``, ``.need`` and ``.txt``
   are the conventional ones. Prefer ``.need`` or ``.txt``: a template named ``.rst`` and
   placed inside the source directory is also read by Sphinx as a document in its own
   right, and its unrendered Jinja source then produces a cascade of parse warnings.
   To keep the ``.rst`` extension, exclude the template from the build:

   .. code-block:: python

      exclude_patterns = ["needs_templates/*.rst"]

The packaged default template
+++++++++++++++++++++++++++++

If you do not set ``needs_report_template``, this template, shipped with Sphinx-Needs,
is used:

.. literalinclude:: ../src/sphinx_needs/directives/needreport_template.rst
   :language: jinja
   :caption: packages/sphinx-needs/src/sphinx_needs/directives/needreport_template.rst

.. note::

   ``dropdown`` is provided neither by Sphinx nor by Sphinx-Needs. It comes from an
   extension that supplies one, for example
   `sphinx-design <https://sphinx-design.readthedocs.io>`__. If no loaded extension
   provides it, the report is rendered with ``admonition`` instead and a
   ``needs.needreport`` warning says so. To choose the directive yourself — and to
   silence that warning — name one through :ref:`needs_render_context`:

   .. code-block:: python

      needs_render_context = {
          "report_directive": "admonition",
      }

   A value set that way is always used exactly as given, ``"dropdown"`` included: an
   explicit choice is never substituted, so a project that asks for ``dropdown``
   without a provider keeps failing as it did before.

   The substitution is decided on the **rendered** report, and is made only when it
   changes it. A template of your own that never renders a ``dropdown`` — because it
   writes its own directive, or shadows ``report_directive`` with a ``{% set %}`` — is
   left alone and warns about nothing. A template with ``.. dropdown::`` hardcoded in it
   is also left alone: re-rendering cannot reach a name the template does not read from
   the context, so nothing would be fixed, and that report keeps the errors it gets
   today. Should the substituted render fail where the default one succeeded, the
   default is kept and nothing is reported — the fallback can leave a report as it was,
   never lose it.

   The decision is a textual scan of the rendered report, so it has no notion of
   reStructuredText block context: a report that merely *shows* ``.. dropdown::`` as
   example markup — inside a literal block, say — while producing it through
   ``report_directive`` is treated as though it used it, and the example shown will
   name ``admonition`` instead.

.. _`needs_report_template_context`:

Template context
++++++++++++++++

Templates are rendered with `MiniJinja <https://github.com/mitsuhiko/minijinja>`__, which
implements a large subset of `Jinja <https://jinja.palletsprojects.com/>`__ but is not
identical to it, so a template written strictly against the Jinja documentation may still
fail here.

The following five names are passed to every template, and are all **reserved**:
:ref:`needs_render_context` is merged over them, so an entry of the same name replaces the
value described below. That is the intended way to set ``report_directive``; doing it to
any of the other four is reported as a ``needs.needreport`` warning.

``types``
   The :ref:`needs_types` configuration, as a list of dictionaries, plus any types
   registered by a loaded service or extension.

``links``
   The :ref:`needs_links` configuration, as a list of dictionaries carrying the keys
   ``option``, ``incoming``, ``outgoing``, ``copy`` and ``allow_dead_links``.

``options``
   The names of the configured :ref:`needs_fields`, as a list of strings, plus any
   fields registered by a loaded service or extension.

``report_directive``
   The name of the directive each section of the packaged template is wrapped in.
   ``dropdown``, unless :ref:`needs_render_context` names another one, or nothing
   provides ``dropdown`` and substituting ``admonition`` changes what the report
   renders — see the note above.

``usage``
   A dictionary with the keys ``needs_amount`` and ``needs_types``, the latter holding one
   entry per directive name in :ref:`needs_types`.

   .. warning::

      Only the **keys** of ``usage["needs_types"]`` carry information. Every number in
      ``usage`` — ``needs_amount`` included — is permanently ``0``, and is kept only for
      backwards compatibility: the directive runs while the documents are still being
      read, so no correct count exists yet at that point. A template that prints one of
      these values reports ``0`` however many needs the project has.

      Real counts come from the :ref:`need_count` role, which is evaluated once every
      document has been read. That is why the packaged template above reads ``usage`` for
      its type *names* only, and emits one role per name.

      Such counts cover the whole project: needs from every document, needs pulled in by
      :ref:`needs_external_needs`, and :ref:`need parts <need_part>`, which each count as
      a need of their parent's type.

.. _`needs_diagram_template`:

needs_diagram_template
~~~~~~~~~~~~~~~~~~~~~~

This option allows to control the content of diagram elements which get automatically generated by using
``.. needflow::`` / :ref:`needflow` (when using the ``plantuml`` engine).

This function is based on `plantuml <http://plantuml.com>`__, so that each
`supported style <http://plantuml.com/creole>`_ can be used.

The rendered template is used inside the following plantuml syntax and must care about leaving the final string
valid:

.. code-block:: python

   'node "YOUR_TEMPLATE" as need_id [[need_link]]'

By default the following template is used:

.. code-block:: jinja

   {%- if is_need -%}
   <size:12>{{type_name}}</size>\\n**{{title|wordwrap(15, wrapstring='**\\\\n**')}}**\\n<size:10>{{id}}</size>
   {%- else -%}
   <size:12>{{type_name}} (part)</size>\\n**{{content|wordwrap(15, wrapstring='**\\\\n**')}}**\\n<size:10>{{id_parent}}.**{{id}}**</size>
   {%- endif -%}

Displaying ports in a needflow
++++++++++++++++++++++++++++++

The PlantUML ``portin`` and ``portout`` styles can show interface ports inside
a containing need. Define a need type for the container and each direction of
port, then use ``needs_diagram_template`` to keep the port labels compact. The
example defines the complete ``needs_types`` list; add these entries to your
existing list if the project also uses other need types:

.. code-block:: python

   # conf.py
   needs_types = [
       {
           "directive": "block",
           "title": "Block",
           "prefix": "B_",
           "color": "#BFD8D2",
           "style": "node",
       },
       {
           "directive": "inport",
           "title": "Input Port",
           "prefix": "IP_",
           "color": "#FEDCD2",
           "style": "portin",
       },
       {
           "directive": "outport",
           "title": "Output Port",
           "prefix": "OP_",
           "color": "#DF744A",
           "style": "portout",
       },
   ]

   needs_diagram_template = """
   {%- if type in ["inport", "outport"] -%}
   {{ title }}
   {%- elif is_need -%}
   <size:12>{{type_name}}</size>\\n**{{title|wordwrap(15, wrapstring='**\\\\n**')}}**\\n<size:10>{{id}}</size>
   {%- else -%}
   <size:12>{{type_name}} (part)</size>\\n**{{content|wordwrap(15, wrapstring='**\\\\n**')}}**\\n<size:10>{{id_parent}}.**{{id}}**</size>
   {%- endif -%}
   """

Nest the port needs in the containing block and include all three needs in the
same ``needflow``:

.. code-block:: rst

   .. block:: Controller
      :id: CONTROLLER
      :tags: controller_ports

      .. inport:: Sensor input
         :id: SENSOR_INPUT
         :tags: controller_ports

      .. outport:: Actuator command
         :id: ACTUATOR_COMMAND
         :tags: controller_ports

   .. needflow::
      :tags: controller_ports
      :engine: plantuml

The nested directives set the parent-child relationship that makes PlantUML
place the ports inside ``CONTROLLER``. The compact template applies only to the
two port directives; all other need types retain the default diagram label.

.. note::

   ``portin`` and ``portout`` are PlantUML-specific styles. Use the PlantUML
   :ref:`needflow engine <needflow_engine>` for this layout.

.. _`needs_id_required`:

needs_id_required
~~~~~~~~~~~~~~~~~

.. versionadded:: 0.1.19

Forces the user to set an ID for each need, which gets defined.

So no ID is autogenerated any more, if this option is set to True:

.. code-block:: python

   needs_id_required = True

By default this option is set to **False**.

**Example**:

.. code-block:: rst

   .. With needs_id_required = True

   .. req:: Working Requirement
      :id: R_001

   .. req:: **Not working**, because :id: is not set.


   .. With needs_id_required = False

   .. req:: This works now!

.. _`needs_id_from_title`:

needs_id_from_title
~~~~~~~~~~~~~~~~~~~

Generates needs ID from title. By default, this setting is set to **False**.

When no need ID is given by the user, and ``needs_id_from_title`` is set to **True**, then a need ID
will be calculated based on the current need directive prefix, title, and a hashed value from title.

.. syntax-example::

   .. req:: Group big short

The calculated need ID will be: ``R_GROUP_BIG_SHORT_{hashed value}``, if the need ID length doesn't
exceed the setting from :ref:`needs_id_length`.

.. note::

   The user needs to ensure the uniqueness of the given title, and also match the settings of
   :ref:`needs_id_length` and :ref:`needs_id_regex`.

.. _`needs_parse_dynamic_functions`:

needs_parse_dynamic_functions
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 7.0.0

Sets the global default for whether :ref:`dynamic_functions` (``[[...]]``) are parsed in extra fields and link fields.

When ``True`` (the default), all extra fields and links will have dynamic function
parsing enabled unless explicitly set to ``False`` per-field/link via
:ref:`needs_fields` or :ref:`needs_links`.

.. code-block:: python

   # Disable dynamic function parsing globally
   needs_parse_dynamic_functions = False

   # Then opt-in per field
   needs_fields = {
       "my_field": {
           "parse_dynamic_functions": True,
       },
   }

By default this option is set to **True** for backward compatibility.
In a future major release, the default will change to ``False``.

.. _`needs_title_optional`:

needs_title_optional
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.2.3

Normally a title is required to follow the need directive as follows:

.. code-block:: rst

   .. req:: This is the required title
       :id: R_9999

By default this option is set to **False**.

When this option is set to **True**, a title does not need to be provided, but
either some content or an ``:id:`` element will be required.  If a title is not
provided and no ID is provided, then an ID will be generated based on the
content of the requirement.

It is important to note in these scenarios that titles will not be available
in other directives such as needtable, needlist, needflow.

A title can be auto-generated for a requirement by either setting
:ref:`needs_title_from_content` to **True** or providing the flag
``:title_from_content:`` as follows:

The resulting requirement would have the title derived from the first
sentence of the requirement.

.. syntax-example::

   .. req::
      :title_from_content:

      This will be my title.  Anything after the first sentence will not be
      part of the title.

.. _`needs_title_from_content`:

needs_title_from_content
~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.2.3

This setting defaults to **False**. When set to **True** and a need does
not provide a title, then a title will be generated using the first sentence
in the content of the requirement.  The length of the title will adhere to the needs_max_title_length_
setting (which is not limited by default).

.. note::

   When using this setting be sure to exercise caution that special formatting
   that you would not want in the title (bulleted lists, nested directives, etc.)
   do not appear in the first sentence.

If a title is specified for an individual requirement, then that title
will be used over the generated title.

.. syntax-example::

   .. req::
      :id: R_ERROR_LOGGING

      The tool must have error logging.
      All critical errors must be written to the console.

.. _`needs_max_title_length`:

needs_max_title_length
~~~~~~~~~~~~~~~~~~~~~~

This option is used in conjunction with auto-generated titles as controlled by
needs_title_from_content_ and :ref:`title_from_content`. By default, there is no
limit to the length of a title.

If you provide a maximum length and the generated title exceeds that limit,
then we use an elided version of the title.

When generating a requirement ID from the title, the full generated title will
still be used.

Example:

.. req::
   :title_from_content:

   This is a requirement with a very long title that will need to be
   shortened to prevent our titles from being too long.
   Additional content can be provided in the requirement and not be part
   of the title.

.. _`needs_show_link_type`:

needs_show_link_type
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.1.27

This option mostly affects the roles :ref:`role_need_outgoing` and :ref:`role_need_incoming` by showing
the *type* beside the ID of the linked need.

Can be combined with **needs_show_link_title**.

Activate it by setting it on True in your **conf.py**:

.. code-block:: python

   needs_show_link_type = True

.. _`needs_show_link_title`:

needs_show_link_title
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.1.27

This option mostly affects the roles :ref:`role_need_outgoing` and :ref:`role_need_incoming` by showing
the *title* beside the ID of the linked need.

Can be combined with **needs_show_link_type**.

Activate it by setting it on True in your **conf.py**:

.. code-block:: python

   needs_show_link_title = True

.. _`needs_show_link_id`:

needs_show_link_id
~~~~~~~~~~~~~~~~~~

.. versionadded:: 1.0.3

This option mostly affects the roles :ref:`role_need_outgoing` and :ref:`role_need_incoming` by showing
the *ID*  of the linked need.

Can be combined with :ref:`needs_show_link_type` and :ref:`needs_show_link_title`.

.. code-block:: python

   needs_show_link_id = True

.. _`needs_file`:

needs_file
~~~~~~~~~~

.. versionadded:: 0.1.30

Defines the location of a JSON file, which is used by the builder :ref:`needs_builder` as input source.
Default value: *needs.json*.

.. _`needs_css`:

needs_css
~~~~~~~~~

.. versionadded:: 0.1.42

Defines the location of a CSS file, which will be added during documentation build.

If path is relative, **Sphinx-Needs** will search for related file in its own CSS-folder only!
Currently supported CSS files:

* **blank.css** : CSS file with empty styles
* **modern.css**: modern styles for a need (default)
* **dark.css**: styles for dark page backgrounds

Use it like this:

.. code-block:: python

   needs_css = "blank.css"

To provide your own CSS file, the path must be absolute. Example:

.. code-block:: python

   import os

   conf_py_folder = os.path.dirname(__file__)
   needs_css =  os.path.join(conf_py_folder, "my_styles.css")

See :ref:`styles_css` for available CSS selectors and more.

.. _`needs_role_need_template`:

needs_role_need_template
~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.1.48

.. versionchanged:: 8.3.0

   The template is now rendered with `Jinja <https://jinja.palletsprojects.com/>`_
   instead of Python's ``str.format``.  Replace ``{field}`` placeholders with
   ``{{ field }}``.  The old ``str.format`` syntax is still supported for now
   but is deprecated and emits a ``needs.deprecated`` warning.

Provides a way of changing the text representation of a referenced need.

If you use the role :ref:`role_need`, **Sphinx-Needs** will create a text representation of the referenced need.
By default a referenced need is described by the following string:

.. code-block:: jinja

   {{ title }} ({{ id }})

By using ``needs_role_need_template`` this representation can be easily adjusted to own requirements.

Here are some ideas, how it could be used inside the **conf.py** file:

.. code-block:: python

   needs_role_need_template = "[{{ id }}]: {{ title }}"
   needs_role_need_template = "-{{ id }}-"
   needs_role_need_template = "{{ type }}: {{ title }} ({{ status }})"
   needs_role_need_template = "{{ title }} ({{ tags }})"
   needs_role_need_template = "[{{ id }}] {{ title }} ({{ status }}) {{ type_name }}/{{ type }} - {{ tags }} - {{ links }} - {{ links_back }} - {{ content }}"
   needs_role_need_template = "{% if type == 'spec' %}[SPEC] {{ title }}{% else %}[{{ type | upper }}] {{ title }}{% endif %}"

``needs_role_need_template`` must be a Jinja string, which supports the following variables:

* id or id_complete
* id_parent
* id_part
* type (short version)
* type_name (long, human readable version)
* title
* status
* tags, joined by ";"
* links, joined by ";"
* links_back, joined by ";"
* content
* is_need
* is_part

To access the same values via an object, use ``need`` (for example ``{{ need.type }}``).

Jinja filters and control structures are supported.
Please see https://jinja.palletsprojects.com/ for syntax and features.

RST-attributes like ``**bold**`` are **not** supported.

.. _`needs_role_need_max_title_length`:

needs_role_need_max_title_length
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.3.14

Defines the maximum length of need title that is shown in need references.

By default, need titles that are longer than 30 characters are shortened when
shown in :ref:`role_need` text representation and "..." is added at end. By
using ``needs_role_need_max_title_length``, it is possible to change this
maximum length.

If set to -1 the title will never be shortened.

.. code-block:: python

   # conf.py
   needs_role_need_max_title_length = 45

.. _`needs_table_style`:

needs_table_style
~~~~~~~~~~~~~~~~~

.. versionadded:: 0.2.0

Defines the default style for each table. Can be overridden for specific tables by setting parameter
:ref:`needtable_style` of directive :ref:`needtable`.

.. code-block:: python

   # conf.py
   needs_table_style = "datatables"

Default value: ``"datatables"``

Supported values:

* **table**: a plain Sphinx table.
* **datatables**: the interactive table -- sorting, search, pagination, column
  visibility, copy and CSV download, added in the browser by a small script that ships
  with Sphinx-Needs. See :ref:`style <needtable_style>` for what it does and does not do.

.. versionchanged:: 9.0.0

   ``datatables`` used to name the bundled `DataTables <https://datatables.net>`__
   package. It now names Sphinx-Needs' own interactive table, which needs no third-party
   JavaScript; the configuration value and the ``NEEDS_DATATABLES`` CSS class are
   unchanged, so no project has to be edited.

.. _`needs_table_page_size`:

needs_table_page_size
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.0.0

How many rows a page of an :ref:`interactive table <needtable_style>` holds. Can be
overridden for a single table with :ref:`page_size <needtable_page_size>`.

.. code-block:: python

   # conf.py
   needs_table_page_size = 25

Default value: ``10``

Must be a positive whole number. A need and its parts count as one row, so that a page
never splits a need from its parts.

.. _`needs_table_page_sizes`:

needs_table_page_sizes
~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.0.0

The page sizes an :ref:`interactive table <needtable_style>` offers the reader, in the
order they are offered. ``0`` means "All".

.. code-block:: python

   # conf.py
   needs_table_page_sizes = [10, 25, 50, 0]

Default value: ``[10, 25, 50, 0]``

Must be a non-empty list of whole numbers that are not negative. If
:ref:`needs_table_page_size` (or a table's own :ref:`page_size <needtable_page_size>`) is
not among them, it is added, so the control can always show the size in use.

.. _`needs_table_columns`:

needs_table_columns
~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.2.0

Defines the default columns for each table. Can be overridden for specific tables by setting parameter
:ref:`needtable_columns` of directive :ref:`needtable`.

.. code-block:: python

   # conf.py
   needs_table_columns = "title;status;tags"

Default value: ``"id;title;status;type;outgoing;tags"``

Supported values:

* id
* title
* status
* type
* tags
* incoming
* outgoing

.. _`needs_id_regex`:

needs_id_regex
~~~~~~~~~~~~~~

.. versionadded:: 0.2.0

Defines a regular expression used to validate all manually set IDs and to generate valid IDs for needs
without a given ID.

Default value: ``^[A-Z0-9_]{5,}``

The pattern is matched with Python's ``re.match``, so it is anchored at the start of the id only:
the default accepts an id whose first five characters are upper-case ASCII letters, digits or underscores,
whatever follows them (``REQ_001``, ``REQ_001_draft``), and refuses ``R_1`` and ``req_001``.
End a pattern with ``$`` to anchor its end too.

An id should not hold a ``.``. The first ``.`` of a link, and of a :ref:`role_need` reference, separates a
:ref:`need part <need_part>` from its need, so a need whose id holds one (``REQ_001.1``, which the default
pattern accepts) cannot be linked or referenced.

With :ref:`needs_namespaced_ids` on (it is off by default until 10.0), it accepts an id whose local id
matches, or which matches as a whole (:ref:`namespaced_ids`), as does a need type's ``id_regex``: with the
default pattern, ``nc::REQ_00001`` is accepted through its local id ``REQ_00001``, ``REQ_1::A`` as a whole (its
local id ``A`` does not match), and ``nc::req`` is refused. For an id that is not namespaced the two are one test.
Because the local id is tried first, a pattern cannot refuse a namespace: ``^(?!.*::)[A-Z_]+``, written to
refuse every id holding ``::``, accepts ``nc::REQ_1`` through its local id ``REQ_1``. With the switch off the
pattern sees the whole id and refuses ``nc::REQ_1``.
It applies to the needs defined in this project's sources. It is not
applied to imported needs (:ref:`needimport`) or to external needs
(:ref:`needs_external_needs`): their ids are the data of the project that wrote them, and an
``id_prefix`` may not match any pattern of this project.

A need type may add a pattern of its own, the ``id_regex`` of its :ref:`needs_types` entry:
the id of a need of that type matches both, and the ``id_regex`` of every type it inherits from.

.. warning::

   An automatically generated ID of needs without a manually given ID must match
   the default value of needs_id_regex only.

   If you change the regular expression, you should also set :ref:`needs_id_required`
   so that authors are forced to set an valid ID.

.. _`needs_namespaced_ids`:

needs_namespaced_ids
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.3.0

Read a namespace out of every need id that holds ``::``: ``nc::m2::REQ_1`` is the local id ``REQ_1`` in the
namespace ``nc::m2`` (:ref:`namespaced_ids`). It applies to every need of the build, whichever way it was
created: written in a document, generated, imported with :ref:`needimport` or loaded with
:ref:`needs_external_needs`. The id itself is unchanged: it is the need's key, its anchor and its
``needs.json`` id, and a link names it whole.

Default value: ``False``. **The default becomes** ``True`` **in 10.0**: set it either way to keep a project's
reading through that release.

Turn it on to read namespaces:

.. code-block:: python

   needs_namespaced_ids = True

or in ``ubproject.toml``:

.. code-block:: toml

   [needs]
   namespaced_ids = true

With it on, the id patterns accept an id whose local id matches (:ref:`needs_id_regex`), an id the project writes
or generates that holds ``::`` but does not split cleanly is reported as ``needs.id_namespace``, and a dead link
naming a bare id can be hinted with its namespaced id. Keep it off (``False``) in a project whose ids hold ``::``
for another reason (a C++ name, say). Off, every need is in no namespace, ``c.id.ns`` is ``""`` and ``c.id.local``
the whole id (:ref:`filter_namespace`), the id patterns read the whole id, and no id is warned or hinted. Off, a
filter string reading ``c.id.ns``, ``c.id.local`` or ``c.in_namespace()`` is reported as
``needs.namespaced_ids_off``, once per place it is written (once per build where the place gives no location),
as what it reads means nothing then.
Changing it re-reads every document. The value is not experimental; the filter names and attributes it feeds are.

.. _`needs_functions`:

needs_functions
~~~~~~~~~~~~~~~

.. versionadded:: 0.3.0

Used to register own dynamic functions.

Must be a list of :py:class:`.DynamicFunction`.

Default value: ``[]``

Assigning a function to this option deactivates the incremental build feature of Sphinx (:ref:`inc_build`).
How to register a function, by this option or, better, with
:py:func:`~sphinx_needs.api.configuration.add_dynamic_function` in ``setup()``, is described in
:ref:`dynamic_functions_registration`; what a function can do, in :ref:`dynamic_functions`.
A function that declares what it reads (:ref:`dynamic_functions_reads`) is computed in order, like a built-in
one; one that does not is computed after the built-in functions of its step.

.. _`needs_part_prefix`:

needs_part_prefix
~~~~~~~~~~~~~~~~~

.. versionadded:: 0.3.6

String used as prefix for :ref:`need_part` output in :ref:`tables <needtable_show_parts>`.

Default value: ``u'\u2192\u00a0'``

The default value contains an arrow right and a non breaking space.

.. code-block:: python

   needs_part_prefix = u'\u2192\u00a0'

See :ref:`needtable_show_parts` for an example output.

.. _`needs_warnings`:

needs_warnings
~~~~~~~~~~~~~~

.. versionadded:: 0.5.0

``needs_warnings`` allows the definition of warnings which all needs must avoid during a Sphinx build.

A raised warning will print a sphinx-warning during build time.

Use ``-W`` in your Sphinx build command to stop the whole build, if a warning is raised.
This will handle **all warnings** as exceptions.

.. code-block:: python

   def my_custom_warning_check(need, log):
       if need["status"] == "open":
           log.info(f"{need['id']} status must not be 'open'.")
           return True
       return False


   needs_warnings = {
     # req need must not have an empty status field
     'req_with_no_status': "type == 'req' and not status",

     # status must be open or closed
     'invalid_status' : "status not in ['open', 'closed']",

     # user defined filter code function
     'type_match': my_custom_warning_check,
   }

``needs_warnings`` must be a dictionary.
The **dictionary key** is used as identifier and gets printed in log outputs.
The **value** must be a valid filter string or a custom defined filter code function and defines a *not allowed behavior*.

So use the filter string or filter code function to define how needs are not allowed to be configured/used.
The defined filter code function must return ``True`` or ``False``.

.. warning::

   Assigning a function to a Sphinx option will deactivate the incremental build feature of Sphinx.
   Please use the :ref:`Sphinx-Needs API <api_configuration>` and read :ref:`inc_build` for details.

Example output:

.. code-block:: text

   ...
   looking for now-outdated files... none found
   pickling environment... done
   checking consistency... WARNING: Sphinx-Needs warnings were raised. See console / log output for details.

   Checking Sphinx-Needs warnings
     type_check: passed
     invalid_status: failed
         failed needs: 11 (STYLE_005, EX_ROW_1, EX_ROW_3, copy_2, clv_1, clv_2, clv_3, clv_4, clv_5, T_C3893, R_AD4A0)
         used filter: status not in ["open", "in progress", "closed", "done"] and status is not None

     type_match: failed
         failed needs: 1 (TC_001)
         used filter: <function my_custom_warning_check at 0x7faf3fbcd1f0>
   done
   ...

Due to the nature of Sphinx logging, a sphinx-warning may be printed wherever in the log.

.. _`needs_warnings_always_warn`:

needs_warnings_always_warn
~~~~~~~~~~~~~~~~~~~~~~~~~~

If set to ``True``, will allow you to log :ref:`needs_warnings` not passed into a given file if using your Sphinx build
command with ``-w``.

Default: ``False``.

For example, set this option to True:

.. code-block:: python

   needs_warnings_always_warn = True

Using Sphinx build command ``sphinx-build -M html {srcdir} {outdir} -w error.log``, all the :ref:`needs_warnings` not passed will be
logged into a **error.log** file as you specified.

If you use ``sphinx-build -M html {srcdir} {outdir} -W -w error.log``, the first :ref:`needs_warnings` not passed will stop the build and
be logged into the file error.log.

.. _`needs_layouts`:

needs_layouts
~~~~~~~~~~~~~

.. versionadded:: 0.5.0

You can use ``needs_layouts`` to define custom grid-based layouts with custom data.

Please read :ref:`layouts_styles` for a lot more detailed information.

The layouts added by extensions (with :func:`~sphinx_needs.api.configuration.add_need_layout`)
and the configured :ref:`GitHub services' <github_service>` ``github`` layout are not part of the option's value,
and a configured layout replaces one of its name added by either.

``needs_layouts`` must be a dictionary and each key represents a layout. A layout must define the used grid-system and
a layout-structure.

Example:

.. code-block:: python

   needs_layouts = {
       'my_layout': {
           'grid': 'simple',
           'layout': {
               'head': ['my custom head'],
               'meta': ['my first meta line',
                        'my second meta line']
           }
       }
   }

.. note::

   **Sphinx-Needs** provides some default layouts. These layouts cannot be overwritten.
   See :ref:`layout list <layouts>` for more information.

.. _`needs_card_layouts`:

needs_card_layouts
~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.4.0

``needs_card_layouts`` describes layouts declaratively, as a dictionary of *card
specifications*, and is the recommended way to adjust how needs are rendered.
Each specification is compiled into a :ref:`needs_layouts` entry of the same name, so a
card can be used wherever a layout name is accepted.

Please read :ref:`card_layouts` for the full specification vocabulary.

Example:

.. code-block:: python

   needs_card_layouts = {
       'my_card': {
           'meta': {'include': ['status', 'tags']},
           'footer': ['id', 'type'],
           'collapse': 'closed',
       }
   }

A specification that cannot be compiled, or whose name is already taken by a built-in
layout or a ``needs_layouts`` entry, is reported as a ``needs.card_layout`` warning and
skipped; the rest of the build is unaffected.

.. _`needs_default_layout`:

needs_default_layout
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.5.0

``needs_default_layout`` defines the layout to use by default.

The name of the layout must have been provided by **Sphinx-Needs** or by user via
configuration :ref:`needs_layouts`.

Default value of ``needs_default_layout`` is ``clean``.

.. code-block:: python

   needs_default_layout = 'my_own_layout'

An empty value, or a name no layout defines (a card of :ref:`needs_card_layouts` that was
skipped among them), is reported as one ``needs.config`` warning, on the builds that check
the needs' layout names (see :ref:`need_layout`), and ``clean`` is used in its place. This
default is used in place of a layout a need names that is not defined.

.. versionchanged:: 9.4.0

   Such a value ended the build at the first need drawn with it, and went unreported in a
   project whose every need names a layout of its own.

.. _`needs_default_style`:

needs_default_style
~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.5.0

The value of ``needs_default_style`` is used as default value for each need which does not define its own
style information via ``:style:`` option.

See :ref:`styles` for a list of default style names.

.. code-block:: python

   needs_default_style = 'yellow_border'

A combination of multiple styles is possible:

.. code-block:: python

   needs_default_style = 'blue, green_border'

Custom values can be set as well, if your projects provides the needed CSS-files for it.

.. _`needs_template_folder`:

needs_template_folder
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.5.2

``needs_template_folder`` allows the definition of your own **Sphinx-Needs** template folder.
By default this is ``needs_templates/``.
From ``conf.py`` a relative folder is relative to the source directory; from
``ubproject.toml`` (``[needs] template_folder``) it is relative to the directory of that file,
as every path in it is.

A template the folder does not hold is reported (``needs.template_missing``) at each need naming
it, which is created with that template's output empty. Changing the folder re-reads the
documents with a templated need on the next build.

Read also :ref:`need_template option description <need_template>` for information of how to use templates.

.. _`needs_duration_option`:

needs_duration_option
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.5.5

Used to define option to store ``duration`` information for :ref:`needgantt`.

See also :ref:`needgantt_duration_option`, which overrides this value for specific ``needgantt`` charts.

Default: :ref:`need_duration`

.. _`needs_completion_option`:

needs_completion_option
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.5.5

Used to define option to store ``completion`` information for :ref:`needgantt`.

See also :ref:`needgantt_completion_option`, which overrides this value for specific ``needgantt`` charts.

Default: :ref:`need_completion`

.. _`needs_services`:

needs_services
~~~~~~~~~~~~~~

.. versionadded:: 0.6.0

Takes extra configuration options for :ref:`services`:

.. code-block:: python

   needs_services = {
       'jira': {
           'url': 'my_jira_server.com',
       },
       'git': {
           'url': 'my_git_server.com',
       },
       'my_service': {
           'class': MyServiceClass,
           'class_init': {},
           'config_1': 'value_x',
       }
   }

Each key-value-pair in ``needs_services`` describes a service specific configuration.

The built-in :ref:`GitHub services <github_service>` (``github-issues``, ``github-prs`` and ``github-commits``)
are registered only when this option names them, with a mapping of their options (``{}`` will do):
each then adds its fields, its need type and the ``github`` layout,
and a project that names none of them has none of these.
A built-in named with a value that is not a mapping is reported as a ``needs.config`` warning,
and that service is not registered.
The built-in services are decided once, by sphinx-needs' own ``config-inited`` handler at priority 12:
one named later, by an extension's handler above 12, is not registered,
so name it in :file:`conf.py`, the :ref:`needs_from_toml` file, or a ``config-inited`` handler at priority 11 or below.
An incremental build after a built-in service is configured or removed re-reads every document.

.. code-block:: python

   needs_services = {"github-issues": {}}

Own services can be registered by setting ``class``, together with ``class_init``, as
additional options.

The class is a Python type, so it can be set only here in :file:`conf.py`, or registered by
an extension through the API: in a :ref:`needs_from_toml` file a service's table holds its
options only. Note that the file's ``services`` table replaces the whole
``needs_services`` of :file:`conf.py`, as every key it sets does. A ``class`` that is not
callable or has no ``options``, or a ``class_init`` that is not a mapping, is reported as
a ``needs.config`` warning and that service is not registered.

Config options are service specific and are described by :ref:`services`.

See also :ref:`needservice`.

.. _`needs_service_all_data`:

needs_service_all_data
~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.6.0

If set to ``True``, data for options which are unknown, is added as string to the need content.
If ``False``, unknown option data is not shown anywhere.

Default: ``False``.

.. code-block:: python

   needs_service_all_data = True

.. _`needs_import_keys`:

needs_import_keys
~~~~~~~~~~~~~~~~~

.. versionadded:: 4.2.0

For use with the :ref:`needimport` directive, mapping keys to file paths, see :ref:`needimport-keys`.

.. _`needs_import_parse_by_doctype`:

needs_import_parse_by_doctype
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.0.0

If ``True``, :ref:`needimport` parses each imported need's content in the markup its
``doctype`` names, rather than in the markup of the importing page; the directive's
:ref:`parse_by_doctype <needimport_parse_by_doctype>` option overrides it for one import.
Default: ``False``.

A ``doctype`` this project cannot parse is reported once per directive per ``doctype``
as a ``needs.import_doctype`` warning, and that content is parsed in the page's markup, as
before. To keep a ``-W`` build green while you register the suffix, add
``"needs.import_doctype"`` to ``suppress_warnings``.

.. code-block:: python

   needs_import_parse_by_doctype = True

.. _`needs_import_restrict_content`:

needs_import_restrict_content
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.3.0

If ``True``, the content of every need :ref:`needimport` creates is parsed with docutils'
file insertion and raw markup switched off (its ``file_insertion_enabled`` and
``raw_enabled`` settings), in whichever markup it is parsed. Default: ``False``.

Without it, an imported need's content is parsed as if it had been written on the
importing page: an ``include`` in a record of the ``needs.json`` reads a file of the machine
that builds the importing project, and a ``raw`` block writes its markup into the output.

With it, in that content and in the text a ``template``, ``pre_template`` or
``post_template`` renders for the need:

- ``include``, ``literalinclude``, ``csv-table`` with ``:file:`` or ``:url:``, and the ``raw``
  directive and role (with content, ``:file:`` or ``:url:``) do not run, and each is
  reported by docutils' own warning on the importing page, such as
  ``"include" directive disabled.``; in MyST content, the same holds for ``{include}``,
  ``{literalinclude}``, ``{raw}``, ``{csv-table}`` and an ``{eval-rst}`` block holding any
  of them;
- MyST's HTML blocks and inline HTML, which myst-parser does not switch off, are removed,
  with one ``needs.import_restrict`` warning per imported need. A raw node whose text is exactly what myst-parser writes for a
  hard line break or a task-list checkbox is kept, and so are ``<s>`` and ``</s>`` as a
  matched pair within one paragraph (strikethrough); any other raw markup is removed.

The same holds for the project's own template files when they render for an imported need:
an ``include`` or a ``raw`` in a ``template``, ``pre_template`` or ``post_template`` file
does not run for it (it still runs for a need written in the project). The needs written
in the project are untouched, and so is the ``needs.json`` the directive reads. A
``needimport``, a need directive or any other generative directive in that content does not
run with the option off either (:ref:`needimport_nested`). External
needs (:ref:`needs_external_needs`) render no content.

It narrows what imported content can do. It does not make a ``needs.json`` from a source
you do not trust harmless to import: import only files you trust. With it on, a record can
still:

- have Python evaluated: every filter string is a Python expression, so a ``:filter:``
  option of a directive in the content, a ``filter()`` call in a ``needuml``, and the filter
  of a dynamic function, in the content or in a field value, are evaluated as any filter
  is; so is the expression of ``ifconfig`` (``sphinx.ext.ifconfig``); and, where the
  project enables MyST's ``substitution`` extension, ``{{ … }}`` in MyST content is
  evaluated by Jinja;
- name a file to a directive that reads it without consulting docutils' switch, such as
  ``graphviz``, ``uml`` (sphinxcontrib-plantuml), ``mermaid`` (sphinxcontrib-mermaid) and
  ``data-viewer`` (sphinx-data-viewer), or write a diagram whose PlantUML text
  ``!include``\ s a file, which PlantUML reads when it draws the diagram;
- have a file copied into the output: images and figures (MyST's ``![](…)`` too) and the
  ``download`` role name a file that is copied when the output is written;
- write a link with a ``javascript:`` target, or a ``meta`` directive, into the page;
- run a directive that reads the importing project, such as :ref:`needtable`.

It is off by default in 9.x, and is planned to be on by default in a later release.

.. code-block:: python

   needs_import_restrict_content = True

or, in ``ubproject.toml``:

.. code-block:: toml

   [needs]
   import_restrict_content = true

.. _`needs_external_needs`:

needs_external_needs
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.7.0

Allows to reference and use external needs without having their representation in your own documentation.
(Unlike :ref:`needimport`, which creates need-objects from a local ``needs.json`` only).

.. code-block:: python

   needs_external_needs = [
     {
       'base_url': 'http://mydocs/my_project',
       'json_url':  'http://mydocs/my_project/needs.json',
       'version': '1.0',
       'id_prefix': 'ext_',
       'css_class': 'external_link',
     },
     {
       'base_url': 'http://mydocs/another_project/',
       'json_path':  'my_folder/needs.json',
       'version': '2.5',
       'id_prefix': 'other_',
       'css_class': 'project_x',
     },
     {
       'base_url': '<relative_path_from_my_build_html_to_my_project>/<relative_path_to_another_project_build_html>',
       'json_path':  'my_folder/needs.json',
       'version': '2.5',
       'id_prefix': 'ext_',
       'css_class': 'project_x',
     },
     {
       "base_url": "http://my_company.com/docs/v1/",
       "target_url": "issue/{{need['id']}}",
       "json_path": "needs_test.json",
       "id_prefix": "ext_need_id_",
     },
     {
       "base_url": "http://my_company.com/docs/v1/",
       "target_url": "issue/{{need['type']|upper()}}",
       "json_path": "needs_test.json",
       "id_prefix": "ext_need_type_",
     },
     {
       "base_url": "http://my_company.com/docs/v1/",
       "target_url": "issue/fixed_string",
       "json_path": "needs_test.json",
       "id_prefix": "ext_string_",
     },
   ]

.. note::

   External needs support :ref:`conditional links <need_conditional_links>`.
   Link strings in the JSON file can contain conditions,
   e.g. ``"links": ["REQ_001[status==\"open\"]"]``,
   and these conditions will be evaluated against the target needs during the build.

``needs_external_needs`` must be a list of dictionary elements and each dictionary must/can have the following
keys:

:base_url: Base url which is used to calculate the final, specific need url. Normally the path under which the ``index.html`` is provided.
  Base url supports also relative path, which starts from project build html folder (normally where ``index.html`` is located).
:target_url: Allows to config the final calculated need url. (*optional*)
  |br| If provided, ``target_url`` will be appended to ``base_url`` as the final calculate need url, e.g. ``base_url/target_url``,
  unless it renders an absolute URL (``scheme://…`` or ``//…``, such as ``"{{need['remote_url']}}"`` rendering
  ``https://github.com/…``), which is used as it is; ``base_url`` may then be ``""``. A render with a scheme but no
  ``//``, such as ``req:REQ_1``, is appended as before.
  If no ``target_url`` is given, the external need url uses the default calculated ``base_url``.
  A ``:need:`` reference to a part of an external need links the part's anchor, ``#<id>.<part>``, on the default url,
  where ``<id>`` is the id in the ``needs.json``, without the ``id_prefix`` (or the ``namespace``); a ``target_url`` url is linked as it is,
  unless its fragment is that id (``…#{{need['id']}}``).
  |br| The ``target_url`` supports Jinja context ``{{need[]}}``, ``need option`` used as key, e.g ``{{need['id']}}`` or ``{{need['type']}}``.
:json_url: An url, which can be used to download the ``needs.json`` (or similar) file.
  |br| A user and a password in it are hidden in the build log and in warnings, where its query is kept; a
  ``needs.json`` this project writes holds neither them nor the query: see
  :ref:`what is published of a URL <needimport_address>`. A user and a password in the ``base_url`` are not hidden: it
  is the link the pages carry.
:json_path: The path to a ``needs.json`` file located inside your documentation project. Can not be used together with
  ``json_url``. |br| The value must be a relative path, which is relative to the project configuration folder
  (where the **conf.py** is stored). (Since version ``0.7.1``)
:version: Defines the version to use inside the ``needs.json`` file (*optional*).
:id_prefix: Prefix as string, which will be added, as written, to all id of external needs. Needed, if there is the risk that
  needs from different projects may have the same id (*optional*).
  |br| The ids of the file are its namespace, and the prefix is that namespace's name: a link field, or an id written
  in the content, that names a need of the file gets the prefix (a link given as a string that holds a dynamic
  function or a variant is left as written); a reference to an id the file does **not** contain is
  left as it is, and may resolve to a need of this project. This project references the external needs by their
  prefixed ids. The content is opaque markup, so every whole-word occurrence of a file id in it is rewritten, inside
  code blocks and file names too, but for one that is one end of a longer ``::``-joined id (``REQ_1`` in
  ``other::REQ_1`` or ``REQ_1::x``; a ``::`` followed (or preceded) by anything but a letter, a digit, ``_`` or ``-``
  joins nothing). Each id of the file is tested on its own, so a shorter file id inside a longer one that is left as
  it is may be rewritten (``x::REQ_1.SUB_2`` becomes ``x::REQ_1.EXT_SUB_2`` with the file ids ``REQ_1.SUB_2`` and
  ``SUB_2`` and the prefix ``EXT_``).
:namespace: Puts the needs of the source into a :ref:`namespace <namespaced_ids>` (*optional*; since ``9.4.0``):
  ``"SUP"`` gives the file's ``REQ_1`` the id ``SUP::REQ_1`` and its ``nc::REQ_2`` the id ``SUP::nc::REQ_2``, and
  ``"sup::m2"`` gives ``sup::m2::REQ_1``. It is ``id_prefix`` with the text ``SUP::``, with the namespace checked,
  and everything said of ``id_prefix`` above applies. The source's configuration is refused, and the build stops, as
  for a missing ``base_url``, when it gives both ``namespace`` and ``id_prefix`` (an empty ``id_prefix`` too), an empty ``namespace``, or one that
  is not a namespace (one or more segments joined by ``::``, each one or more ASCII letters, ASCII digits, ``_`` or
  ``-``: not ``SUP::``, not ``a b``); the message names the source by its index and says what to write.
  |br| The ids are read as a namespace only with :ref:`needs_namespaced_ids` on; with it off (the default in 9.x) the
  prefix is added all the same, and the source gives one ``needs.namespaced_ids_off`` warning saying the ids are
  plain. With it on, a need whose id cannot be joined to a namespace (one starting with ``:``, or holding ``::`` but
  not a namespaced id, such as ``a::::b``) is added as ``SUP::a::::b``, a plain id outside the namespace that the
  file's links still reach, and the source gives one ``needs.import_namespace`` warning naming how many there are and
  the first five.
  |br| **A sphinx-needs older than 9.4.0 ignores the key without a word**: the needs arrive with the ids of the file,
  not in the namespace the key names, and the links between them still resolve. In ``conf.py``,
  ``needs_extensions = {"sphinx_needs": "9.4"}`` makes such a version stop the build instead.
:css_class: A class name as string, which gets set in link representations like :ref:`needtable`.
  The related CSS class definition must be done by the user, e.g. by :ref:`own_css`.
  (*optional*) (*default*: ``external_link``)
:allow_type_coercion: 
  Allows to enable or disable type coercion of fields for each need, and parsing of dynamic functions.
  For example if the ``tags`` need field is provided as a string like ``"tag1,tag2,[[func()]]"``, it will be parsed only if this option is set to ``True``,
  otherwise will fail.
  (*optional*) (*default*: ``True``)

Each source is read as a ``needimport`` reads its file: the key of a need in the file is
its id (a differing ``id`` in the need is reported and ignored), and :ref:`needs_id_regex`
is not applied. A source that cannot be obtained or read -- a missing ``json_path``, a
failed download, a file that is not valid JSON, or one without the version asked for -- is
one ``needs.external_needs`` warning, and adds no need; the build goes on. When two sources
define the same id, the first one listed keeps it and the other is warned about
(``needs.load_external_need``). A need of this project with the id of an external need
replaces the external need, with a ``needs.create_need`` warning naming where it came from.

.. _`needs_needextend_strict`:

needs_needextend_strict
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 1.0.3

``needs_needextend_strict`` allows you to deactivate or activate
the :ref:`strict <needextend_strict>` option behaviour for all :ref:`needextend` directives.

.. _`needs_table_classes`:

needs_table_classes
~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.7.2

Allows to define custom CSS classes which get set for the HTML tables of  ``need`` and ``needtable``.
This may be needed to avoid custom table handling of some specific Sphinx theme like ReadTheDocs.

.. code-block:: python

   needs_table_classes = ['my_custom_class', 'another_class']

These classes are not set for needtables using the ``table`` style, which is using the normal Sphinx table layout
and therefore must be handled by themes.

.. _`needs_builder_filter`:

needs_builder_filter
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.7.2

Defines a :ref:`filter_string` used to filter needs for the builder :ref:`needs_builder`.

Default is ``'is_external==False'``, so all locally defined need objects are taken into account.
Need objects imported via :ref:`needs_external_needs` get sorted out.

.. code-block:: python

   needs_builder_filter = 'status=="open"'

.. _`needs_string_links`:

needs_string_links
~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.7.4

Transforms a given option value to a link.

Helpful e.g. to generate a link to a ticket system based on the given ticket number only.

.. code-block:: python

   needs_string_links = {
       'custom_name': {
           'regex': "...",
           'link_url' : "...",
           'link_name': '...'
           'options': ['status', '...']
       }
   }

All four keys are required.

:regex: Must be a valid regular expression. Named capture groups are supported.
   An already-compiled ``re.Pattern`` is also accepted, and keeps its flags; a *bytes*
   pattern is not, as it could never match a field value.
:link_url: The final url as string. Supports Jinja.
:link_name: The final link name as string. Supports Jinja.
:options: List of option names, for which the regex shall be checked.
   A tuple, set or frozenset is also accepted; the names are only ever
   membership-tested, so their order does not matter. A bare string is **not** a
   valid spelling of a single name.

``link_name`` and ``link_url`` are rendered with `MiniJinja <https://github.com/mitsuhiko/minijinja>`__,
which implements a subset of the Jinja2 syntax; most notably, not every Jinja2 filter exists.
All named capture group values get injected, so that parts of the option-value can be reused for
link name and url. Unnamed groups are not available to the templates.

**Example**:

.. code-block:: python

   # conf.py

   needs_string_links = {
       # Adds link to the Sphinx-Needs configuration page
       'config_link': {
           'regex': r'^(?P<value>\w+)$',
           'link_url': 'https://sphinx-needs.readthedocs.io/en/latest/configuration.html#{{value | replace("_", "-")}}',
           'link_name': 'Sphinx-Needs docs for {{value | replace("_", "-") }}',
           'options': ['config']
       },
       # Links to the related github issue
       'github_link': {
           'regex': r'^(?P<value>\w+)$',
           'link_url': 'https://github.com/useblocks/sphinx-needs/issues/{{value}}',
           'link_name': 'GitHub #{{value}}',
           'options': ['github']
       }
   }

.. syntax-example::

   .. spec:: Use needs_string_links
      :id: EXAMPLE_STRING_LINKS
      :config: needs_string_links
      :github: 404,652

      Replaces the string from ``:config:`` and ``:github:`` with a link to the related website.

.. note:: You must define the options specified under :ref:`needs_string_links` inside :ref:`needs_fields` as well.

Values are split into items
+++++++++++++++++++++++++++

A field named in any entry's ``options`` has its value **split on ``,`` and ``;``**, and each item
is stripped and then linked on its own. This is how a field can hold several ticket numbers, as in
the ``:github: 404,652`` example above.

The splitting applies to every field named in ``options``, whether or not the regular expression
ends up matching anything, and there is **no way to escape a separator**: a value such as
``https://example.com/a,b`` is split into two items, of which only the first is linked. If a field
may hold a literal ``,`` or ``;``, do not name it in ``options``.

Items that are empty once stripped are dropped, so ``AB-1, , AB-2`` is two items. Rendered items
are joined with ``;``, which means the separators in the output do not necessarily match the ones
in the source value.

The first entry naming a field wins
+++++++++++++++++++++++++++++++++++

Only the **first** entry whose ``options`` names the field is ever consulted -- entries are tried
in the order they are declared, and there is **no fallthrough**. If that entry's regular expression
does not match, the value renders as plain text even when a later entry would have matched it. To
apply different patterns to one field, combine them into a single regular expression with ``|``.

A value that matches no entry renders as plain text, silently. This is the intended fallback, not
an error.

The regular expression is searched, not anchored
++++++++++++++++++++++++++++++++++++++++++++++++

The pattern is applied with Python's ``re.Pattern.search()``, so it is unanchored. On a match, the
**whole item** is replaced by the rendered link -- any text around the match is discarded. Anchor
the pattern with ``^`` and ``$`` unless you intend the entire value to be replaced.

Interaction with needs_render_context
+++++++++++++++++++++++++++++++++++++

:ref:`needs_render_context` is merged **over** the named capture groups, so a context key shadows a
capture group of the same name. As the examples above use ``value`` as their group name, a
``needs_render_context`` entry called ``value`` will silently rewrite every such link in the
project. Keys that do not collide are simply available to both templates as extra variables.

Where string links are applied
++++++++++++++++++++++++++++++

String links are applied in the need's meta area (and therefore in :ref:`needextract` too) and in
:ref:`needtable` cells. For a field holding a list, each element is linked individually.

They are **not** applied to the ``ID`` column of a needtable, nor to its link-type columns, which
keep their references to the needs themselves; nor do they appear in ``needs.json``, which always
holds the raw value.

Invalid configurations
++++++++++++++++++++++

.. versionchanged:: 8.4.0

   The configuration is validated once, when it is loaded.

An entry that cannot be used -- a missing key, a regular expression that does not compile, a
template that does not parse, ``options`` that is none of the accepted collection spellings
(a bare string and a mapping are the two that get rejected) -- is reported as a
``needs.string_link`` warning naming the entry, and skipped. The build continues and every other
entry still applies. Previously such an entry aborted the build the moment the first need was
rendered.

The same subtype reports the cases that used to pass in silence -- an unknown key inside an
entry, an ``options`` entry naming a field that is registered nowhere, an empty ``options`` --
none of which skips the entry.

A template can still fail while it is *rendered* -- an unknown filter, for instance, only fails
then -- which is reported as a ``needs.layout`` warning; the value renders as plain text. Every
render-time failure uses that subtype, on every surface.

The two subtypes therefore divide as follows, and both take a Sphinx ``suppress_warnings`` entry:

:``needs.string_link``: the configuration is unusable, or contains something that can never
   apply. Emitted once per problem when the configuration is loaded.
:``needs.layout``: a template failed while rendering a particular value. Emitted per value, and
   shared with the other layout-rendering warnings.

.. code-block:: python

   suppress_warnings = ["needs.string_link", "needs.layout"]

.. note::

   A configuration mistake that was previously silent -- or that crashed the build -- is now a
   warning, and a warning fails a ``-W`` build. So a project that passed with ``-W`` before
   8.4.0 can start failing on a ``needs_string_links`` it never changed. The same applies to
   render-time failures the list-field fix newly reaches: a template that fails on a **list**
   field is now reported (as ``needs.layout``), where the meta area used to swallow it.

.. _`needs_build_json`:

needs_build_json
~~~~~~~~~~~~~~~~

.. versionadded:: 0.7.6

Builds a ``needs.json`` file during other builds, like ``html``.

This allows to have one single Sphinx-Build for two output formats, which may save some time.

All other ``needs.json`` related configuration values, like :ref:`needs_file`,
:ref:`needs_build_json_per_id` and :ref:`needs_json_remove_defaults`
are taken into account.

Default: False

Example:

.. code-block:: python

   needs_build_json = True

.. hint::

   The created ``needs.json`` file gets stored in the ``outdir`` of the current builder.
   So if ``html`` is used as builder, the final location is e.g. ``_build/html/needs.json``.

   See :ref:`this section <needs_builder_format>`, for an explanation of the output format.

.. _`needs_json_format_version`:

needs_json_format_version
~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 9.3.0

.. versionchanged:: 9.4.0

   ``"2a2"`` replaces ``"2a1"``: a need's parts are a section of its record, in the need's order, and a link to
   the empty part stays the dead link it is. ``"2a1"`` is an unknown value now.

The format the ``needs.json`` files are written in: by the :ref:`needs builder <needs_builder>`, by
:ref:`needs_build_json`, and by the :ref:`needs_id builder <needs_id_builder>` and :ref:`needs_build_json_per_id`.

- ``1`` (the default): the format described in :ref:`needs_builder_format`, unchanged.
- ``"2a2"``: the second draft of format version 2, :ref:`needs_builder_format_draft`. Each need carries
  the places its text came through -- the file and the lines of its directive, the files it was
  included through, the needs.json it was imported from, the docstring it was written in -- and
  keeps them when another project imports it; and its parts, in the order the need holds them.

Set it in ``conf.py``, in ``ubproject.toml``, or on the command line, where
``sphinx-build -D needs_json_format_version=2a2`` writes a ``"2a2"`` file for one build; a build whose value differs
from the previous build's reads the project again. The text ``"1"``, which is what
``-D needs_json_format_version=1`` gives, is format 1 too (as a value it differs from the unset integer, so a
build that sets it after one that left the option unset reads the project again); any other value is reported as a
``needs.config`` warning, and the file is written in format 1. That includes ``"2a1"``, the first draft, which
``"2a2"`` replaces: its warning names ``"2a2"``, and the file is written in format 1 until the project sets
``"2a2"``.

.. attention:: **Experimental.**

   A ``"2a2"`` file is readable only by the release of Sphinx-Needs that wrote it: the draft may
   change, or be replaced by the next one, in any release. Each build that writes such a file says
   so in one ``needs.beta`` warning (silence it with ``suppress_warnings = ["needs.beta"]``); a build
   that writes no ``needs.json`` is not warned. Sphinx-Needs 9.0.0 to 9.3.0 refuse such a file with
   a warning, as ubCode 0.40.0 does, and Sphinx-Needs 8.5.0 aborts the build on it (see
   :ref:`needs_builder_format_draft`); ubCode 0.41.0 reads it, as Sphinx-Needs 9.4.0 does.
   Use it to try the format, not for a file another project relies on.

Of the other ``needs.json`` options, under ``"2a2"``:

- :ref:`needs_json_exclude_fields` leaves out a field or a link type it names, the ``content``
  (``doctype`` its key; ``rendered`` names a field of the project, never the key of the ``content``),
  ``parts``, the need's parts (which leaving out the ``content`` keeps), and
  ``source``, the need's source; a key of format 1 that
  the source carries in ``"2a2"`` -- ``docname``, ``lineno``, ``sections``, ``section_name``,
  ``signature``, ``external_url``, ``is_import``, ``is_external`` -- is reported, once, as having
  no key of its own (exclude ``source`` instead);
- :ref:`needs_builder_filter`, :ref:`needs_reproducible_json` and
  :ref:`needs_json_include_link_conditions` work as in format 1;
- :ref:`needs_json_remove_defaults` and :ref:`needs_file` are ignored, each with one warning: a
  ``"2a2"`` file writes every default (and leaves out a ``null``) and carries no schema, and has no
  versions to accumulate.

Default: :need_config_default:`json_format_version`

.. code-block:: python

   needs_json_format_version = "2a2"

.. code-block:: toml

   [needs]
   json_format_version = "2a2"

.. _`needs_reproducible_json`:

needs_reproducible_json
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 2.0.0

Setting ``needs_reproducible_json = True`` will ensure the ``needs.json`` output is reproducible,
e.g. by removing timestamps from the output.

.. _`needs_json_exclude_fields`:

needs_json_exclude_fields
~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 3.0.0

Setting ``needs_json_exclude_fields = ["key1", "key2"]`` will exclude the given fields from all needs in the ``needs.json`` output.

Default: :need_config_default:`json_exclude_fields`

.. _`needs_json_remove_defaults`:

needs_json_remove_defaults
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 2.1.0

Setting ``needs_json_remove_defaults = True`` will remove all need fields with default from ``needs.json``, greatly reducing its size.

The defaults can be retrieved from the ``needs_schema`` now also output in the JSON file (see :ref:`this section <needs_builder_format>` for the format).
A value is left out exactly where it equals the ``default`` its field's entry in that ``needs_schema`` carries,
as a JSON value of the same type (``1.0`` is not ``1``, ``[1.0]`` not ``[1]``):
never a need type's default, which the ``needs_schema`` does not carry (:ref:`needs_types_fields`).
A need holding its type's default, its own type's or one it inherits, writes it wherever it differs from that ``default``.
So a reader that restores a left-out value from the file's ``needs_schema``, as :ref:`needimport` does,
gets the same needs from the file as from the same file written in full.

Default: :need_config_default:`json_remove_defaults`

.. _`needs_json_include_link_conditions`:

needs_json_include_link_conditions
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 8.0.0

When ``True`` (the default), outgoing link fields in the ``needs.json`` output include
any conditions attached to the link, for example ``NEED-1[status=="open"]``.

When ``False``, only the target need ID is written, for example ``NEED-1``.

This option only affects outgoing link fields. Backlink fields (e.g. ``links_back``)
never carry conditions, so they are unaffected by this setting.

Default: :need_config_default:`json_include_link_conditions`

.. _`needs_build_json_per_id`:

needs_build_json_per_id
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 2.0.0

Builds list json files for each need. The name of each file is the ``id`` of the need, encoded as below.
This option works like :ref:`needs_build_json`.

An id is written into its file name as it is, but for the characters a file name cannot hold on every system:
``<`` ``>`` ``:`` ``"`` ``/`` ``\`` ``|`` ``?`` ``*`` and the control characters U+0000 to U+001F are each written as
``%`` and the two upper-case hex digits of the character's code point, and so is ``%`` itself, so two ids never share
a name. The need ``SUPPLIER::REQ_1`` is written to ``SUPPLIER%3A%3AREQ_1.json``, ``REQ_1`` to ``REQ_1.json``.

Default: False

Example:

.. code-block:: python

   needs_build_json_per_id = False

.. hint:: The created single json file per need, located in :ref:`needs_build_json_per_id_path` folder, e.g ``_build/needs_id/abc_432.json``

.. _`needs_build_json_per_id_path`:

needs_build_json_per_id_path
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 2.0.0

This option sets the location of the set of ``needs.json`` for every needs-id.

Default value: ``needs_id``

Example:

.. code-block:: python

   needs_build_json_per_id_path = "needs_id"

.. hint:: The created ``needs_id`` folder gets stored in the ``outdir`` of the current builder. The final location is e.g. ``_build/needs_id``

.. _`needs_build_needumls`:

needs_build_needumls
~~~~~~~~~~~~~~~~~~~~

Exports :ref:`needuml` data during each build.

This option works like :ref:`needs_build_json`. But the value of :ref:`needs_build_needumls` should be a string,
not a boolean. Default value of is: ``""``.

This value of this option shall be a **relative folder path**, which specifies and creates the relative folder in the
``outdir`` of the current builder.

Example:

.. code-block:: python

   needs_build_needumls = "my_needumls"

As a result, all the :ref:`needuml` data will be exported into folder in the ``outdir`` of the current builder, e.g. ``_build/html/my_needumls/``.

.. _`needs_permalink_file`:

needs_permalink_file
~~~~~~~~~~~~~~~~~~~~

The option specifies the name of the permalink html file,
which will be copied to the html build directory during build.

The permalink web site will load a ``needs.json`` file as specified
by :ref:`needs_permalink_data` and re-direct the web browser to the html document
of the need, which is specified by appending the need ID as a query
parameter, e.g., ``http://localhost:8000/permalink.html?id=REQ_4711``.

Example:

.. code-block:: python

   needs_permalink_file = "my_permalink.html"

Results in a file ``my_permalink.html`` in the
html build directory.
If this directory is served on ``localhost:8000``, then the file will be
available at ``http://localhost:8000/my_permalink.html``.

Default value: ``permalink.html``

.. _`needs_permalink_data`:

needs_permalink_data
~~~~~~~~~~~~~~~~~~~~

This options sets the location of a ``needs.json`` file.
This file is used to create permanent links for needs as described
in :ref:`needs_permalink_file`.

The path can be a relative path (relative to the permalink html file),
an absolute path (on the web server) or an URL.

Default value: ``needs.json``

.. _`needs_constraints`:

needs_constraints
~~~~~~~~~~~~~~~~~

.. versionadded:: 1.0.1

.. code-block:: python

   needs_constraints = {

       "critical": {
           "check_0": "'critical' in tags",
           "check_1": "'security_req' in links",
           "severity": "CRITICAL"
       },

       "security": {
           "check_0": "'security' in tags",
           "severity": "HIGH"
       },

       "team": {
           "check_0": "author == \"Bob\"",
           "severity": "LOW"
       },

   }

needs_constraints needs to be enabled by adding "constraints" to :ref:`needs_fields`

needs_constraints contains a dictionary which contains dictionaries describing a single constraint. A single constraint's name serves as the key for the inner dictionary.
Inside there are (multiple) checks and a severity. Each check describes an executable constraint which allows to set conditions the specific need has to fulfill.
Depending on the severity, different behaviours in case of failure can be configured. See :ref:`needs_constraint_failed_options`

Each need now contains additional attributes named "constraints_passed" and "constraints_results".

constraints_passed is a bool showing if ALL constraints of a corresponding need were passed.

constraints_results is a dictionary similar in structure to needs_constraints above. Instead of executable python statements, inner values contain a bool describing if check_0, check_1 ... passed successfully.

A check whose filter fails on a need -- it is not Python, names what the need does not have, raises while it is
evaluated, or is a constant -- is reported once for the check, as a ``needs.filter`` warning naming the constraint,
the check and the first need it fails on (``… (from constraint 'critical', check 'check_0', first on need
'REQ_1')``). It is not evaluated on a need it fails on: it neither passes nor fails there, runs no ``on_fail``
action, and is left out of that need's constraints_results. So a need none of whose checks could be evaluated reads
``constraints_passed: True``: treat the warning as an error to fix, not as a passed check.

.. versionadded:: 2.0.0

   The ``"error_message"`` key can contain a string, with Jinja templating, which will be displayed if the constraint fails, and saved on the need as ``constraints_error``:

   .. code-block:: python

      needs_constraints = {

          "critical": {
              "check_0": "'critical' in tags",
              "severity": "CRITICAL",
              "error_message": "need {{id}} does not fulfill CRITICAL constraint, because tags are {{tags}}"
          }

      }

.. code-block:: rst

   .. req::
       :id: SECURITY_REQ

       This is a requirement describing security processes.

   .. req::
       :tags: critical
       :links: SECURITY_REQ
       :constraints: critical

       Example of a successful constraint.

   .. req::
       :id: FAIL_01
       :author: "Alice"
       :constraints: team

       Example of a failed constraint with medium severity. Note the style from :ref:`needs_constraint_failed_options`

.. req::
   :id: SECURITY_REQ

   This is a requirement describing security processes.

.. req::
   :tags: critical
   :links: SECURITY_REQ
   :constraints: critical

   Example of a successful constraint.

.. req::
   :id: FAIL_01
   :author: "Alice"
   :constraints: team

   Example of a failed constraint with medium severity. Note the style from :ref:`needs_constraint_failed_options`

.. _`needs_constraint_failed_options`:

needs_constraint_failed_options
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

   needs_constraint_failed_options = {
       "CRITICAL": {
           "on_fail": ["warn"],
           "style": ["red_bar"],
           "force_style": True
       },

       "HIGH": {
           "on_fail": ["warn"],
           "style": ["orange_bar"],
           "force_style": True
       },

       "MEDIUM": {
           "on_fail": ["warn"],
           "style": ["yellow_bar"],
           "force_style": False
       },

       "LOW": {
           "on_fail": [],
           "style": ["yellow_bar"],
           "force_style": False
       }
   }

needs_constraint_failed_options must be a dictionary which stores what to do if a certain constraint fails.
Dictionary keys correspond to the severity set when creating a constraint.
Each entry describes in an "on_fail" action what to do:

- "break" breaks the build process and raises a NeedsConstraintFailed Exception when a constraint is not met.
- "warn" creates a warning in the sphinx.logger if a constraint is not met. Use -W in your Sphinx build command
  to stop the whole build, if a warning is raised. This will handle all warnings as exceptions.

"style" sets the style of the failed object see :ref:`styles` for available styles. **Please be aware of conflicting styles!**

If "force style" is set, all other styles are removed and just the constraint_failed style remains.

.. _`needs_variants`:

needs_variants
~~~~~~~~~~~~~~

.. versionadded:: 1.0.2

``needs_variants`` configuration option must be a dictionary which has pre-defined variants assigned to
"filter strings". The filter string defines which variant a need belongs in the current situations.

For example, in ``conf.py``:

.. code-block:: python

   needs_variants = {
     "var_a": "'var_a' in build_tags"  # filter_string
     "var_b": "assignee == 'me'"
   }

The dictionary consists of key-value pairs where the key is a string used as a reference to the value.
The value is a string which consists of a Python-supported "filter string".

Default: ``{}``

.. _`needs_render_context`:

needs_render_context
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 1.0.3

This option allows you to use custom data as context when rendering `Jinja <https://jinja.palletsprojects.com/>`__ templates or strings.

Configuration example:

.. code-block:: python

   def custom_defined_func():
       return "my_tag"

   needs_render_context = {
       "custom_data_1": "Project_X",
       "custom_data_2": custom_defined_func(),
       "custom_data_3": True,
       "custom_data_4": [("Daniel", 811982), ("Marco", 234232)],
   }

The``needs_render_context`` configuration option must be a dictionary.
The dictionary consists of key-value pairs where the key is a string used as reference to the value.
The value can be any data type (string, integer, list, dict, etc.)

.. warning::

   The value can also be a custom defined function,
   however, this will deactivate the caching and incremental build feature of Sphinx.

.. note::

   :ref:`needreport` reserves the five names ``types``, ``links``, ``options``, ``usage``
   and ``report_directive`` in its own templates, and ``needs_render_context`` is merged
   **over** them. ``report_directive`` is meant to be set this way; the other four are
   reported as a ``needs.needreport`` warning. See
   :ref:`needs_report_template_context`.

The data passed via needs_render_context will be available as variable(s) when rendering Jinja templates or strings.
You can use the data passed via needs_render_context as shown below:

.. syntax-example::

   .. req:: Need with jinja_content enabled
      :id: JINJA1D8913
      :jinja_content: true

      Need with alias {{ custom_data_1 }} and ``jinja_content`` option set to {{ custom_data_3 }}.

      {{ custom_data_2 }}
      {% for author in custom_data_4 %}

      * {{ author[0] }}

        + {{ author[1] }}

      {% endfor %}

.. _`needs_debug_measurement`:

needs_debug_measurement
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 1.3.0

Activates :ref:`runtime_debugging`, which measures the execution time of different functions and creates a helpful
JSON and HTML report.

See :ref:`runtime_debugging` for details.

To activate it, set it to ``True``::

  needs_debug_measurement = True

.. _`needs_debug_filters`:

needs_debug_filters
~~~~~~~~~~~~~~~~~~~

.. versionadded:: 4.0.0

.. versionchanged:: 9.1.0
   Each record says which tier answered the filter (``tier``), and for ``eval`` why (``fallback_reason``).

If set to ``True``, all calls to :ref:`filter processing <filter>` will be logged to a ``debug_filters.jsonl`` file in the build output directory,
appending a single-line JSON for each filter call.
The calls logged are those of the directives taking the :ref:`filter options <filter_options>`
(:ref:`needlist`, :ref:`needtable`, :ref:`needflow`, ...); a :ref:`need_count`, a :ref:`needextend`
or a filter in the configuration writes no record. A record holds:

- ``origin``, ``source`` and ``line``: the directive and where it is written;
- ``filter``: the directive's filter, its ``:status:``, ``:tags:`` and ``:types:`` joined to its ``:filter:`` with ``and``;
- ``needs_count`` and ``runtime``: how many needs it selected, and in how many seconds;
- ``tier``: which of the :ref:`three tiers <filter_string_performance>` answered the ``:filter:``:
  ``"index"`` (from the indexes, a directive with no ``:filter:`` included), ``"fast"`` (the portable filter language)
  or ``"eval"`` (Python's ``eval``), or ``"refused"`` for a filter that is a constant
  (see :ref:`filter_string`), which no tier answers and which selects nothing;
- ``fallback_reason``, for ``"eval"`` only: the construct that kept the string out of the portable language, a short
  name that stays the same across releases --
  ``subscript``, ``comprehension``, ``arithmetic``, ``literal`` (a literal where the language has none, ``1 == 1``),
  ``call:<function>`` (a call of a function the language lacks, or of one of its own in a shape it lacks: ``call:any``,
  ``call:len``; a method of a ``var.`` value or of ``c`` is named by its chain, ``call:var.build.strip``,
  ``call:c.in_namespace``), ``call`` (a call of anything else, ``x()()``), ``method:<name>`` (``method:strip``),
  ``attribute:<root>`` (a dotted name not under ``var.``), ``name:<name>`` (``needs``, ``current_need``, ``c``,
  ``var``, ``search`` or a ``__dunder__`` name as a value), ``not`` (a ``not`` as an operand, ``(not x) == y``),
  ``compare:<shape>`` (``compare:name-in-name``, ``compare:list``, ``compare:ordering``, ``compare:is``,
  ``compare:chained``, ``compare:in``), the kind of any other expression (``ifexp``, ``fstring``, ``lambda``,
  ``tuple``, ...), and ``filter-code`` and ``filter-func`` for a directive's :ref:`filter code <filter_code>` and
  :ref:`filter_func`. ``syntax`` names a string that is no Python expression, but no record carries it today: such a
  filter stops the build before its record is written.

.. _`needs_schema_validation_enabled`:

needs_schema_validation_enabled
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.1.1

Enable schema validation for needs, ``True`` by default.

See :ref:`schema_validation` for detailed documentation.

.. _`needs_schema_definitions`:

needs_schema_definitions
~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.0.0

Defines validation schemas for needs using a definition format derived from JSON Schema.
Schemas can be used to validate need fields, enforce constraints, and ensure data consistency.

Default value: ``{}``

.. code-block:: python

   needs_schema_definitions = {
       "$defs": {
           "type-spec": {
               "properties": {"type": {"const": "spec"}}
           },
           "safe-need": {
               "properties": {"asil": {"enum": ["A", "B", "C", "D"]}},
               "required": ["asil"]
           }
       },
       "schemas": [
           {
               "id": "unique-id-validation",
               "severity": "warning",
               "message": "ID must be uppercase",
               "validate": {
                   "local": {
                       "properties": {
                           "id": {"pattern": "^[A-Z0-9_]+$"}
                       }
                   }
               }
           },
           {
               "id": "safe-spec",
               "validate": {
                   "local": {
                       "allOf": [
                           {"$ref": "#/$defs/type-spec"},
                           {"$ref": "#/$defs/safe-need"}
                       ]
                   }
               }
           }
       ]
   }

See :ref:`schema_validation` for detailed documentation.

.. _`needs_schema_definitions_from_json`:

needs_schema_definitions_from_json
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.0.0

Path to a JSON file containing schema definitions. This is the recommended approach for
defining schemas as it provides better IDE support and maintainability.

Default value: ``None``

.. code-block:: python

   needs_schema_definitions_from_json = "schemas.json"

The JSON file should contain the same structure as :ref:`needs_schema_definitions`:

.. _`needs_schema_debug_active`:

needs_schema_debug_active
~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.0.0

Activates debug mode for schema validation. When enabled, the validation dumps JSON files,
schema files, and validation messages to help troubleshoot schema validation issues.

Default value: ``False``

.. code-block:: python

   needs_schema_debug_active = True

Debug files are written to the directory specified by :ref:`needs_schema_debug_path`.

.. _`needs_schema_debug_path`:

needs_schema_debug_path
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.0.0

Directory path where schema debug files are stored when :ref:`needs_schema_debug_active` is
enabled.

If the path is relative, it will be resolved relative to the ``conf.py`` directory.

Default value: ``"schema_debug"``

.. code-block:: python

   needs_schema_debug_path = "debug/schemas"

.. _`needs_schema_debug_ignore`:

needs_schema_debug_ignore
~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 6.0.0

List of validation scenarios to ignore when dumping debug information. This helps reduce
noise in debug output by filtering out irrelevant validations.

Default value::

  [
     "field_success",
     "link_success",
     "select_success",
     "select_fail",
     "local_success",
     "network_local_success"
  ]

.. code-block:: python

   needs_schema_debug_ignore = [
       "field_success",
       "local_success",
       "network_local_success"
   ]

To write all scenarios, set it to an empty list: ``[]``.

Available scenarios that can be ignored:

- ``cfg_schema_error``: The user provided schema is invalid
- ``field_success``: Global field validation was successful
- ``field_fail``: Global field validation failed
- ``link_success``: Global extra link validations was successful
- ``link_fail``: Global extra link validation failed
- ``select_success``: Successful select validation
- ``select_fail``: Failed select validation
- ``local_success``: Successful local validation
- ``local_fail``: Need local validation failed
- ``network_missing_target``: An outgoing link target cannot be resolved
- ``network_contains_too_few``: minContains or minItems validation failed for the given link_schema link type
- ``network_contains_too_many``: maxContains or maxItems validation failed for the given link_schema link type
- ``network_items_fail``: items validation failed for the given link_schema link type
- ``network_local_success``: Successful network local validation
- ``network_local_fail``: Need does not validate against the local schema in a network context
- ``network_max_nest_level``: The maximum nesting level of network links was exceeded

The debug information is written to the directory specified by :ref:`needs_schema_debug_path`.
The ``_success`` scenarios exist to analyze why a validation was successful and how the
final need and schema looks like.

.. note::

   For large need counts, the debug output can become very large.
   Writing debug output also affects the validation performance negatively.

Deprecated Options
------------------

.. _`needs_filter_data`:

needs_filter_data
~~~~~~~~~~~~~~~~~

.. deprecated:: 8.2.0

   Use :ref:`needs_variant_data` and :ref:`needs_variant_data_file` instead.
   These provide a dedicated ``var`` namespace that avoids collisions with need field names
   and supports nested structured data.

This option allows to use custom data inside a :ref:`filter_string`.

Configuration example:

.. code-block:: python

   def custom_defined_func():
       return "my_tag"

   needs_filter_data = {
       "current_variant": "project_x",
       "sphinx_tag": custom_defined_func(),
   }

The defined ``needs_filter_data`` must be a dictionary. Its values can be a string variable or a custom defined
function. The function gets executed during config loading and must return a string.

The value of ``needs_filter_data`` will be available as data inside :ref:`filter_string` and can be very powerful
together with internal needs information to filter needs.

.. _`needs_extra_options`:

needs_extra_options
~~~~~~~~~~~~~~~~~~~

.. deprecated:: 7.0.0

   Use :ref:`needs_fields` instead.

The option allows the addition of extra options that you can specify on
needs.

You can set ``needs_extra_options`` as a list inside **conf.py** as follows:

.. code-block:: python

   needs_extra_options = ['introduced', 'updated', 'impacts']

And use it like:

.. code-block:: rst

   .. req:: My Requirement
      :status: open
      :introduced: Yes
      :updated: 2018/03/26
      :tags: important;complex;
      :impacts: really everything

.. note::

   To filter on these options in ``needlist``, ``needtable``, etc. you
   must use the :ref:`filter` option.

.. dropdown:: Show example

   **conf.py**

   .. code-block:: python

      needs_extra_options = ["my_extra_option",  "another_option"]

   **index.rst**

   .. code-block:: rst

      .. req:: My requirement with custom options
         :id: xyz_123
         :status: open
         :my_extra_option: A new option
         :another_option: filter_me

         Some content

      .. needlist::
         :filter: "filter_me" in another_option

   **Result**

   .. req:: My requirement with custom options
      :id: xyz_123
      :status: open
      :my_extra_option: A new option
      :another_option: filter_me

      Some content

   .. needlist::
      :filter: "filter_me" in another_option

.. versionadded:: 4.1.0

   Values in the list can also be dictionaries, with keys:

   * ``name``: The name of the option (required).
   * ``description``: A description of the option (optional).
       This will be output in the schema of the :ref:`needs.json <needs_builder_format>`,
       and can be used by other tools.

   For example:

   .. code-block:: python

      needs_extra_options = [
          "my_extra_option",
          {"name": "my_other_option", "description": "This is a description of the option"}
      ]

.. versionadded:: 6.0.0

   The ``needs_extra_options`` can now contain schema information for each option:

   .. code-block:: python

      needs_extra_options = [
          {
              "name": "efforts",
              "description": "Efforts in days",
              "schema": {
                  "type": "integer",
                  "minimum": 0,
              },
          }
      ]

   The same fields for the :ref:`supported_data_types` as in the :ref:`schema_validation`
   are accepted. If ``schema`` is given, ``type`` is required. All the other keys can also
   be defined via :ref:`needs_schema_definitions` or in the file passed via
   :ref:`needs_schema_definitions_from_json`. If specified via :ref:`needs_fields`,
   the constraints are applied to *all* usages of the option.

.. versionadded:: 9.0.0

   A dictionary entry can carry a ``derive`` rule, or ``derive_by_type`` rules, which make the option a
   :ref:`derived field <needs_derive>`, as on a :ref:`needs_fields` entry.

A dictionary entry is read for ``name``, ``description``, ``schema``, ``derive`` and ``derive_by_type`` alone.
Any other key, such as ``nullable`` or ``default``, which only a :ref:`needs_fields` entry reads,
is reported and ignored as in a :ref:`needs_fields` entry, one ``needs.config`` warning per key
(``needs_extra_options['efforts'] has an unknown key 'nullable'; ...``), and so is a keyword its ``schema`` does not have.

.. _`needs_global_options`:
.. _`global_option_filters`:

needs_global_options
~~~~~~~~~~~~~~~~~~~~

.. deprecated:: 7.0.0

   Use :ref:`needs_fields` and :ref:`needs_links` instead.
   A field's or link type's ``default`` or ``predicates`` set in more than one place is taken from a need type's own
   declaration (:ref:`needs_types_fields`) first, then from the field's :ref:`needs_fields` entry or the link type's
   :ref:`needs_links` (or :ref:`needs_extra_links`) entry, then from ``needs_global_options``,
   whose value for a key that entry sets too is ignored with a ``needs.config`` warning.

.. versionchanged:: 5.1.0

   The format of the global options was change to be more explicit.

   Unknown keys are also no longer accepted,
   these should also be set in the :ref:`needs_fields` list.

   .. dropdown:: Comparison to old format

      .. code-block:: python
         :caption: Old format

         needs_global_options = {
             "field1": "a",
             "field2": ("a", 'status == "done"'),
             "field3": ("a", 'status == "done"', "b"),
             "field4": [
                 ("a", 'status == "done"'),
                 ("b", 'status == "ongoing"'),
                 ("c", 'status == "other"', "d"),
             ],
         }

      .. code-block:: python
         :caption: New format

         needs_global_options = {
             "field1": {"default": "a"},
             "field2": {"predicates": [('status == "done"', "a")]},
             "field3": {
                 "predicates": [('status == "done"', "a")],
                 "default": "b",
             },
             "field4": {
                 "predicates": [
                     ('status == "done"', "a"),
                     ('status == "ongoing"', "b"),
                     ('status == "other"', "c"),
                 ],
                 "default": "d",
             },
         }

This configuration allows for global defaults to be set for all needs,
for any of the following fields:

- any :ref:`needs_fields` key
- any :ref:`needs_links` field
- ``status``
- ``layout``
- ``style``
- ``tags``
- ``constraints``

Defaults will be used if the field is not set specifically by the user and thus has a "empty" value.

.. code-block:: python

   needs_fields = {"option1": {}}
   needs_global_options = {
      "tags": {"default": ["tag1", "tag2"]},
      "option1": {"default": "new value"},
   }

To set a default based on a one or more predicates, use the ``predicates`` key.
These predicates are a list of ``(match expression, value)``, evaluated in order, with the first match set as the default value.

A match expression is a string, using Python syntax, that will be evaluated against data from each need (before the resolution of defaults or dynamic functions etc):

- ``id`` (``str``)
- ``type`` (``str``)
- ``title`` (``str``)
- ``tags`` (``tuple[str, ...]``)
- ``status`` (``str | None``)
- ``docname`` (``str | None``)
- ``is_external`` (``bool``)
- ``is_import`` (``bool``)
- :ref:`needs_fields`
- :ref:`needs_links` (``tuple[str, ...]``)
- :ref:`needs_variant_data` (via the ``var`` namespace)

If no predicates match, the ``default`` value is used (if present).

.. code-block:: python

   needs_fields = {"option1": {}}
   needs_global_options = {
      "option1": {
      # if field is unset:
         "predicates": [
            # if status is "done", set to "value1"
            ("status == 'done'", "value1"),
            # else if status is "ongoing", set to "value2"
            ("status == 'ongoing'", "value2"),
         ]
         # else, set to "value3"
         "default": "value3",
      }
   }

.. tip::

   You can combine global options with :ref:`dynamic_functions` to automate data handling.

   .. code-block:: python

      needs_fields = {"option1": {}}
      needs_global_options = {
              "option1": {"default": '[[copy("id")]]'}
      }

.. _`needs_statuses`:

needs_statuses
~~~~~~~~~~~~~~

.. deprecated:: 7.0.0

   Use :ref:`needs_fields` instead.

Defines a set of valid statuses, which are allowed to be used inside documentation.
If we detect a status not defined, an error is thrown and the build stops.
The checks are case sensitive.

Activate it by setting it like this:

.. code-block:: python

   needs_statuses = [
       dict(name="open", description="Nothing done yet"),
       dict(name="in progress", description="Someone is working on it"),
       dict(name="implemented", description="Work is done and implemented"),
   ]

If parameter is not set or set to *False*, no checks will be performed.

Default value: *[]*.

.. _`needs_tags`:

needs_tags
~~~~~~~~~~

.. deprecated:: 7.0.0

   Use :ref:`needs_fields` instead.

Defines a set of valid tags, which are allowed to be used inside documentation.
If we detect a tag not defined, an error is thrown and the build stops.
The checks are case sensitive.

Activate it by setting it like this:

.. code-block:: python

   needs_tags = [
       dict(name="new", description="new needs"),
       dict(name="security", description="tag for security needs"),
   ]

If parameter is not set or set to *[]*, no checks will be performed.

Default value: *[]*.

.. _`needs_variant_options`:

needs_variant_options
~~~~~~~~~~~~~~~~~~~~~

.. deprecated:: 7.0.0

   Use :ref:`needs_fields` instead.

.. versionadded:: 1.0.2

``needs_variant_options`` must be a list which consists of the options to apply :ref:`variants handling <needs_variant_support>`.
You can specify the names of the options you want to check for variants.

for example, in ``conf.py``:

.. code-block:: python

   needs_variant_options = ["author", "status"]

From the example above, we apply variants handling to only the options specified.

Default: ``[]``

.. note::

   You must ensure the options ``needs_variant_options`` are one of:

   - ``status``
   - ``layout``
   - ``style``
   - :ref:`needs_fields`

.. _`needs_report_dead_links`:

needs_report_dead_links
~~~~~~~~~~~~~~~~~~~~~~~

.. deprecated:: 2.1.0

   Instead add ``needs.link_outgoing`` to the `suppress_warnings <https://www.sphinx-doc.org/en/master/usage/configuration.html#confval-suppress_warnings>`__ list::

     suppress_warnings = ["needs.link_outgoing"]

Deactivate/activate log messages of disallowed outgoing dead links. If set to ``False``, then deactivate.

Default value is ``True``.

Configuration example:

.. code-block:: python

   needs_report_dead_links = False

.. _`needs_extra_links`:

needs_extra_links
~~~~~~~~~~~~~~~~~

.. deprecated:: 7.0.0
   Use :ref:`needs_links` instead.

Allows the definition of additional link types as a list.

Each configured link should define:

- ``option``: The name of the option. Example "blocks".
- ``predicates`` (optional): A list of ``(match expression, value)`` tuples.
    If specified, these will be evaluated in order for any need that does not explicitly set the field, with the first match setting the field value.
- ``default`` (optional): A default value for the field.
    If specified, this value will be used for any need that does not explicitly set the field and does not match any predicates.
- ``parse_variants``: If set to ``True``, the field will support :ref:`variant options <needs_variant_support>` and :ref:`variant data references <needs_variant_data_references>`.
    Default: ``False``.
- ``parse_dynamic_functions``: If set to ``True``, the field will support :ref:`dynamic_functions`.
    Default: the value of :ref:`needs_parse_dynamic_functions` (``True``).
- ``parse_conditions``: If set to ``False``, the ``[condition]`` bracket syntax will not be parsed for this link type.
    Default: ``True``. *New in version 8.0.0.*
- ``incoming`` (optional): Incoming text, to use for incoming links. E.g. "is blocked by".
- ``outgoing`` (optional): Outgoing text, to use for outgoing links. E.g. "blocks".
- ``copy`` (optional): True/False. If True, the links will be copied also to the common link-list (link type ``links``).
  Default: False. Deprecated since 9.1.0 and removed in 10.0, as on :ref:`needs_links`: a :ref:`union <needs_derive_union>` replaces it.
- ``allow_dead_links`` (optional): True/False. If True, dead links are allowed and do not throw a warning.
  See :ref:`allow_dead_links` for details. Default: False.
- ``target_types`` (optional): The need types the links may point to, as for :ref:`needs_links`.
- ``color``, ``line``, ``arrow`` (optional): How a :ref:`needflow` draws the link type's edges, as for
  :ref:`needs_links`. See :ref:`links_look`.
- ``style`` (optional): A plantuml style description, e.g. "#FFCC00". Used for :ref:`needflow`. See :ref:`links_style`.
- ``style_part`` (optional): Same as ``style``, for a link to a :ref:`need part <need_part>`: the edge to the part's
  node, or the edge to the part's need in a needflow that draws needs alone (:ref:`needflow_need_parts`).
  See :ref:`links_style`.

The back links of a link type are named ``<option>_back``, and one whose back links would have the name of a field
or of another link type is refused, one ``needs.config`` warning, as for :ref:`needs_links`.
Any other key in an entry, and a keyword its ``schema`` does not have, is reported and ignored as for :ref:`needs_links`
(``needs_extra_links['blocks'] has an unknown key ...``).

Configuration example:

.. code-block:: python

   needs_extra_links = [
      {
         "option": "checks",
      },
      {
         "option": "triggers",
         "predicates": [
            ('"urgent" in tags', ["ID999", "ID998"]),
         ],
         "default": ["ID123"],
         "incoming": "is triggered by",
         "outgoing": "triggers",
         "copy": False,
         "allow_dead_links": True,
         "style": "#00AA00",
         "style_part": "#00AA00",
         "style_start": "-",
         "style_end": "--o",
      }
   ]
