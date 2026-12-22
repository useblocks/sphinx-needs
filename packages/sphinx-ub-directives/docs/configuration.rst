Configuration
=============

There are two ways to configure the extension, and they say the same things:

- in the project's ``ubproject.toml``
  (the file ``needs_from_toml`` names when sphinx-needs is loaded with it,
  otherwise the one found from the directory of ``conf.py`` upwards),
  with the files it inherits from through ``extend``;
- in ``conf.py``, with four configuration values.

.. important::

   ubCode reads only ``ubproject.toml``.
   To get the same result in ubCode, configure in ``ubproject.toml``;
   what you set only in ``conf.py`` is seen by a Sphinx build alone.

The settings are read when the configuration loads;
a change to any of them re-reads every document.
A preset based on a need type needs sphinx-needs 9.3 or later.

.. list-table::
   :header-rows: 1
   :widths: 35 30 35

   * - ``ubproject.toml``
     - ``conf.py``
     - What it is
   * - ``[parse.directive_presets.<name>]``
     - ``ub_directive_presets`` (dict)
     - Directive presets: :doc:`presets`.
   * - ``[parse.directive_templates.<name>]``
     - ``ub_directive_templates`` (dict)
     - Declared template directives: :ref:`templates_declared`.
   * - ``[parse.template_contexts.<name>]``
     - ``ub_template_contexts`` (dict)
     - Data for templates: :ref:`templates_contexts`.
   * - ``[parse] ub_template_enabled``
     - ``ub_template_enabled`` (bool)
     - ``true`` switches the ``ub-template`` directive on (default ``false``): :ref:`templates_ub_template`.

Each ``conf.py`` value has the same shape as its table, keyed by entry name:

.. code-block:: python

   ub_directive_presets = {
       "callout": {"base": "note", "append_options": {"class": "callout"}},
   }
   ub_template_contexts = {
       "team": {"lead": "Ada", "members": ["Bob", "Cy"]},
       "reqs": {"file": "data/reqs.json"},
   }

**Which wins.** A key that ``ubproject.toml`` sets under ``[parse]`` (even as an empty table)
replaces the ``conf.py`` value of that key whole: the entries are not merged.
A key the file does not set is taken from ``conf.py``,
so one project can keep its presets in the file and its contexts in ``conf.py``.
On the command line, ``-D ub_template_enabled=0`` (or ``=1``) wins over both;
the three tables cannot be given on the command line.

**What a value may be.** Exactly what ``ubproject.toml`` could hold:
dicts with string keys, lists (a tuple is read as a list), strings, booleans,
integers in the signed 64-bit range, floats, and dates and times.
A subclass of one of these (an ``IntEnum``, a ``Markup`` string) is read as its plain value.
Anything else (``None``, a set, a path, a function or any other Python object)
stops the build with a configuration error naming the setting and the key,
such as ``ub_template_contexts['site']['data']['owner']``.
Contexts are data only, as in ``ubproject.toml``.

Paths in these tables (a template, a context file) are relative to the **source directory**,
like an ``include``, and may not leave it.

**A file that extends another.** A top-level ``extend`` key in ``ubproject.toml`` names one base file,
relative to the file that declares it, and the base may extend a further file, as in ubCode:

.. code-block:: toml

   # ubproject.toml
   extend = "../shared/base.toml"   # the presets and templates the projects share live there

   [parse]
   ub_template_enabled = true

The extension reads the whole chain, through `ub-project <https://pypi.org/project/ub-project/>`__,
and merges it as ubCode does: each ``[parse]`` key is taken whole from the nearest file that sets it,
so a project's ``[parse.directive_presets]`` replace its base's presets rather than adding to them,
and a key the project does not set is the base's.
A finding about an inherited table is reported in the file that sets it.
Paths in these tables stay relative to the source directory, whichever file sets them.
A symlinked ``ubproject.toml`` follows ``extend`` from the link's own directory, as ubCode does.
A cycle, a missing or invalid base, an ``extend`` that is not one path naming a file,
and a key of the wrong type in any file of the chain (even one the project replaces)
stop the build with a configuration error naming the file, as a file that cannot be read does.
The ``conf.py`` values give way to the keys any file of the chain sets, as described above.

Every warning this extension emits has the type ``ub_directives``,
so ``suppress_warnings = ["ub_directives.<code>"]`` silences one code.
