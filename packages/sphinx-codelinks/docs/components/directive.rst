.. _directive:

Directive
=========

The ``src-trace`` directive creates a need from every :ref:`one-line need <oneline>` in the source
files it traces, unless the project switches them off (:ref:`get_oneline_needs`), and, in a project
that extracts them (:ref:`get_multiline_needs`), from every
:ref:`multi-line need <multiline_needs>`, its body rendered in the markup it declares.

``CodeLinks`` provides ``src-trace`` directive and it can be used in the following ways:

.. code-block:: rst

   .. src-trace::
      :project: project_config
      :file: example.cpp

or

.. code-block:: rst

   .. src-trace::
      :project: project_config
      :directory: ./example

The ``src-trace`` directive has the following options:

* **project**: the project config specified in ``conf.py`` or TOML file to be used for source tracing.
* **file**: the source file to be traced.
* **directory**: the source files in the directory to be traced recursively.

Regarding the **file** and **directory** options:

- They are optional and mutually exclusive.
- The given paths are relative to ``src_dir`` defined in the source tracing configuration.
- If not given, the whole project will be examined.
- A **file** that is not an existing file below ``src_dir`` (a missing path, or a
  directory) traces nothing: the directive warns once (``codelinks.missing_file``) and the
  build goes on, and the directive traces the file once it exists.
- A **directory** that is not an existing directory below ``src_dir`` (a missing path, or a
  file) traces nothing too: the directive warns once (``codelinks.missing_directory``), naming
  the option's value as written, and the directory is traced once it exists with a source
  file in it.
- A ``src_dir`` that does not exist, or is not a directory (a typo, or a folder moved or
  deleted), makes every scope of the project missing: the directive warns once
  (``codelinks.src_dir``), naming ``src_dir`` as it is written and the file it is written
  in, rather than its own ``file`` or ``directory``, and nothing about git. A project no
  directive traces says so too, once per build, when its ``@need-ids`` references are
  scanned (``set_local_url`` or ``set_remote_url`` on), as its scan failing
  (``codelinks.need_id_ref``); with both off nothing is read and nothing is said.
  A ``src_dir`` that exists but holds no source is no problem and says nothing.

Example
-------

With the following configuration for a demo source code project `dcdc <https://github.com/useblocks/sphinx-needs/tree/master/packages/sphinx-codelinks/tests/data/dcdc>`_,

.. code-block:: toml
   :caption: ubproject.toml

   # Configuration for source tracing project "dcdc"
   [codelinks.projects.dcdc]
   remote_url_pattern = "https://github.com/useblocks/sphinx-needs/blob/{commit}/{path}#L{line}" # URL pattern for remote source code

   [codelinks.projects.dcdc.source_discover]
   src_dir = "../tests/data/dcdc" # Relative path from this TOML file to the source directory

   [codelinks.projects.dcdc.analyse]
   get_need_id_refs = false
   get_oneline_needs = true

   [codelinks.projects.dcdc.analyse.oneline_comment_style]
   # Configuration for oneline comment style
   start_sequence = "[["  # Start sequence for oneline comments
   end_sequence = "]]"    # End sequence for the online comments; default is newline character
   field_split_char = "," # Character to split fields in the comment
   # Fields that are defined in the oneline comment style
   needs_fields = [
     { "name" = "id", "type" = "str" },
     { "name" = "title", "type" = "str" },
     { "name" = "type", "type" = "str", "default" = "impl" },
     { "name" = "links", "type" = "list[str]", "default" = [
     ] },
   ]

The file is read by default, without any entry in :file:`conf.py` (see :ref:`src_trace_config_from_toml`).

The ``src-trace`` directive can be used with the **file** option:

.. code-block:: rst

   .. src-trace::
      :project: dcdc
      :file: ./charge/demo_1.cpp

The needs defined in source code are extracted and rendered to:

.. src-trace::
   :project: dcdc
   :file: ./charge/demo_1.cpp

The ``src-trace`` directive can be used with the **directory** option:

.. code-block:: rst

   .. src-trace::
      :project: dcdc
      :directory: ./discharge

The needs defined in source code are extracted and rendered to:

.. src-trace::
   :project: dcdc
   :directory: ./discharge

Multi-line needs
~~~~~~~~~~~~~~~~

With :ref:`get_multiline_needs` on, a project's multi-line needs are rendered too. This project
traces one file holding one block:

.. code-block:: toml
   :caption: ubproject.toml

   [codelinks.projects.multiline]
   remote_url_pattern = "https://github.com/useblocks/sphinx-needs/blob/{commit}/{path}#L{line}"

   [codelinks.projects.multiline.source_discover]
   src_dir = "../tests/data/multiline_needs"
   include = ["rate_limit.cpp"]

   [codelinks.projects.multiline.analyse]
   get_need_id_refs = false
   get_multiline_needs = true

.. literalinclude:: ../../tests/data/multiline_needs/rate_limit.cpp
   :language: c
   :caption: rate_limit.cpp

.. code-block:: rst

   .. src-trace::
      :project: multiline
      :file: rate_limit.cpp

renders the need, its body parsed as reStructuredText -- the bold text, the role linking to the
feature, the list and the literal:

.. src-trace::
   :project: multiline
   :file: rate_limit.cpp

To have a more customized configuration of ``CodeLinks``, please refer to :ref:`configuration <configuration>`.
