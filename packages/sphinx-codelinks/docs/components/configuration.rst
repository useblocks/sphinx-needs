.. _configuration:

Configuration
=============

The configuration for ``CodeLinks`` takes place in the project's :external+sphinx:ref:`conf.py file <build-config>`.

Each source code project may have different configurations because of its programming language or its locations.
Therefore, based on such considerations, there are **global options** and **project-specific options** for ``CodeLinks``.

.. attention:: It is highly recommended to set the configuration options in a TOML file, which can be used for both the Sphinx extension and the CLI application. The default file name is ``ubproject.toml``, the shared ubCode project file.

If the configurations are set in ``conf.py``,  the options start with the prefix ``src_trace_``.

Sphinx Configuration
--------------------

By default, **Sphinx-CodeLinks** loads its configuration from the shared ``ubproject.toml`` file, which is looked up next to :file:`conf.py`.

.. _`src_trace_config_from_toml`:

src_trace_config_from_toml
~~~~~~~~~~~~~~~~~~~~~~~~~~

Specifies the path to a `TOML file <https://toml.io>`__ containing **Sphinx-CodeLinks** configuration options. This allows you to maintain configuration in a separate file for better organization.

**Type:** ``str`` (relative to the directory where conf.py is located; an absolute path also works)
**Default:** ``"ubproject.toml"``

.. code-block:: python

   # In conf.py
   src_trace_config_from_toml = "ubproject.toml"

When using a TOML configuration file:

- Configuration options are placed under a ``[codelinks]`` section
- The ``src_trace_`` prefix is omitted in the TOML file
- TOML configuration overrides settings in :file:`conf.py`
- A value given on the command line with ``-D`` (``sphinx-build -D src_trace_set_local_url=0``) overrides both.
  ``src_trace_projects`` can only come from :file:`conf.py` or the TOML -- the dotted ``-D`` form is not supported --
  and Sphinx refuses ``-D src_trace_outdir`` as well, so a TOML ``outdir`` stands

.. note:: ``ubproject.toml`` is the shared ubCode project file, which other useblocks tools (e.g. Sphinx-Needs via ``needs_from_toml`` or the ubCode checker in VS Code) read as well. Keeping the ``[codelinks]`` configuration in this file makes all tools aware of the configured projects. The default is the value ``ubproject.toml`` exactly -- left unset, or written in :file:`conf.py` as that string: that file may be absent or have no ``[codelinks]`` section, and both are silent -- the configuration from :file:`conf.py` is then used. Any other value, ``./ubproject.toml`` or an absolute path to the same file included, is an explicit file: missing or without the ``[codelinks]`` section, it warns. A file that exists but cannot be read or parsed warns either way, as any configured file did at 1.4.0. These warnings are of type ``codelinks.config``, so ``suppress_warnings = ["codelinks.config"]`` silences them.

.. caution:: Relative paths specified in the TOML file are resolved relative to the directory containing the TOML file, not the Sphinx project root.

.. _`set_local_url`:

Global Options
--------------

set_local_url
~~~~~~~~~~~~~

Enables the generation of local file system links to source code locations. When enabled, Sphinx Directive **src-trace** will add a custom field, which contains the local path to the source file, to generated needs.

The source files the local links name are copied into the HTML output directory (``<outdir>/<src_dir name>/<path>``), each with a syntax-highlighted page beside it (``<file>.html``) that the links point at, whose ``[docs]`` links lead back to the needs. What to copy and page is kept in the build environment, and every HTML build (``singlehtml`` writes none: Sphinx collects no extra pages for it, so its local links are dead, as before) writes from it each copy and page its output lacks or holds out of date -- whether or not the documents tracing the files are read again, and under ``-j N`` too -- so a cleaned output directory, or a second HTML builder sharing the doctrees (``html`` and ``dirhtml``), gets them back. An unchanged build rewrites no copy or page; a copy carries its source's modification time and is written again when the source's size or modification time differs from it, and a page is written again when its source changed, a document tracing it -- now or before -- was read again, added or removed, or the output lacks it (Sphinx 7.4 writes nothing at all on a build with nothing out of date). Only HTML builders write them (``singlehtml`` excepted, as above): a LaTeX build leaves no copies in its output. A copy whose source can no longer be read when the pages are written (removed since its document was read) is skipped with a ``codelinks.source_page`` warning, as is a second source copied to the same place (two projects whose source directories share a name: the first one recorded is paged).

**Type:** ``bool``
**Default:** ``False``

.. code-block:: toml

   [codelinks]
   set_local_url = true

local_url_field
~~~~~~~~~~~~~~~

Specifies the custom field name used for local source code links.

**Type:** ``str``
**Default:** ``"local-url"``
**Required when:** :ref:`set_local_url` is ``True``

.. code-block:: toml

   [codelinks]
   local_url_field = "local-url"

.. _`set_remote_url`:

set_remote_url
~~~~~~~~~~~~~~

Enables the generation of remote repository links to source code locations. When enabled, Sphinx Directive **src-trace** will add a custom field, which contains the URL to the remote repository (e.g., GitHub, GitLab) where the source file is hosted, to needs.

**Type:** ``bool``
**Default:** ``False``

.. code-block:: toml

   [codelinks]
   set_remote_url = true

remote_url_field
~~~~~~~~~~~~~~~~

Specifies the custom field name used for remote source code links.

**Type:** ``str``
**Default:** ``"remote-url"``
**Required when:** :ref:`set_remote_url` is ``True``

.. code-block:: toml

   [codelinks]
   remote_url_field = "remote-url"

outdir
~~~~~~

Specifies the output directory for generated artifacts such as the extracted markers.

**Type:** ``str``
**Default:** ``"./output"``

.. code-block:: toml

   [codelinks]
   outdir = "output"

Project-Specific Options
------------------------

Project-specific options are configured within the ``projects`` section, allowing different settings for :ref:`SourceDiscover <discover>` and :ref:`SourceAnalyse <analyse>`.

projects
~~~~~~~~

Defines configuration for individual source code projects. Each project is identified by a unique name (key) and contains its own set of configuration options (value).

**Type:** ``dict[str, dict]``
**Default:** ``{}``

.. code-block:: toml

   [codelinks.projects.my_project]
   # Configuration for "my_project"

   [codelinks.projects.another_project]
   # Configuration for "another_project"

remote_url_pattern
~~~~~~~~~~~~~~~~~~

Defines the URL pattern for Sphinx Directive ``src-trace`` to generate links to remote source code repositories (e.g., GitHub, GitLab). This pattern uses placeholders that are dynamically replaced with actual values.

**Type:** ``str``
**Default:** Not set
**Required when:** :ref:`set_remote_url` is ``True``

**Available placeholders:**

- ``{commit}`` - Git commit hash
- ``{path}`` - Relative path to the source file
- ``{line}`` - Line number in the source file

.. code-block:: toml

   [codelinks.projects.my_project]
   remote_url_pattern = "https://github.com/user/repo/blob/{commit}/{path}#L{line}"

**Common patterns:**

- **GitHub:** ``https://github.com/user/repo/blob/{commit}/{path}#L{line}``
- **GitLab:** ``https://gitlab.com/user/repo/-/blob/{commit}/{path}#L{line}``
- **Bitbucket:** ``https://bitbucket.org/user/repo/src/{commit}/{path}#lines-{line}``

A pattern containing ``,`` or ``;`` -- gitweb's ``?p=repo.git;a=blob;f={path};hb={commit}``, for one -- is not supported for rendering: Sphinx-Needs splits a string-linked value on those characters, so the link would render as several broken ones. The build warns about such a pattern (``codelinks.remote_url_pattern``, which ``suppress_warnings`` can silence); ``needs.json`` still holds the whole URL.

Each need a ``src-trace`` directive creates holds, in :ref:`remote_url_field <set_remote_url>`, its own project's pattern filled in for its marker -- a full URL, which is also the value in ``needs.json``.

.. note:: This option integrates with :external+needs:ref:`need_string_links<needs_string_links>` to automatically generate clickable links in the documentation: the field's link points at the URL, and is named by the part after the commit (``src/main.cpp#L3``), or by the whole URL when the pattern has no commit in its path.

.. _`ref_url_field`:

ref_url_field
~~~~~~~~~~~~~

Names the need field the project's ``@need-ids:`` references are attached to during the build (see :ref:`need_id_refs_in_build`); an empty string switches the attach off for the project's marker strings. A marker given as a table in :ref:`analyse.need_id_refs <need_id_refs_config>` names its own field, which overrides ``ref_url_field`` for that marker's references.

**Type:** ``str``
**Default:** ``"code_url"``

.. code-block:: toml

   [codelinks.projects.my_project]
   ref_url_field = "code_url"

References are attached only when :ref:`set_remote_url` or :ref:`set_local_url` is on, references are extracted (``get_need_id_refs``, on by default) and at least one marker is configured. The field is registered as a list of strings when at least one marker is a plain string (not when every marker is a table); projects naming the same field share it. Where it is written -- URLs on and a plain-string marker configured -- it must differ from ``local_url_field`` and ``remote_url_field``, and must not name a need link type (``links``, ``parent_needs``, or one ``needs_links`` or ``needs_extra_links`` declares) or a link type's back links (``<link type>_back``): a link holds need ids, never URLs.

.. _`discover_config`:

source_discover
~~~~~~~~~~~~~~~

Configures how **Sphinx-CodeLinks** discovers and processes source files within a project. This option controls which files are analyzed for extracting documentation needs.

**Type:** ``dict``
**Default:** See below

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   src_dir = "./"
   # exclude is omitted here to keep its comment_type-derived default; see
   # the `exclude` field below.
   include = []
   gitignore = true
   follow_links = false
   comment_type = "cpp"

**Configuration fields:**

- ``src_dir`` - Root directory for source file discovery (relative to Sphinx project root or the directory where the TOML config file is located if given)
- ``exclude`` - List of glob patterns to exclude from processing
- ``include`` - List of glob patterns to include (if empty, includes all files)
- ``gitignore`` - Whether to respect ``.gitignore``, ``.ignore``, and related ignore files when discovering files
- ``follow_links`` - Whether to follow symbolic links during file discovery
- ``comment_type`` - Comment style for the programming language

.. _`source_dir`:

src_dir
^^^^^^^

Specifies the root directory for source file discovery. This path is resolved relative to the location of the TOML configuration file.

**Type:** ``str``
**Default:** ``"./"``

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   src_dir = "../src"

**Examples:**

- ``"./"`` - Current directory (relative to config file)
- ``"../src"`` - Parent directory's src folder
- ``"./my_project/source"`` - Subdirectory within current directory

exclude
^^^^^^^

Defines a list of glob patterns for files and directories to exclude from discovery. This is useful for ignoring build artifacts, temporary files, or specific source files that shouldn't be processed.

**Type:** ``list[str]``
**Default:** Derived from ``comment_type`` — see the note below. ``[]`` for every ``comment_type`` except ``ts``, where it is ``["**/node_modules/**", "**/dist/**", "**/build/**", "**/out/**", "**/coverage/**"]``.

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   exclude = [
       "build/**"
       "*.tmp"
       "tests/fixtures/**"
       "vendor/third_party/**"
   ]

**Common exclusion patterns:**

- ``"build/**"`` - Exclude entire build directory
- ``"*.o"`` - Exclude object files
- ``"**/__pycache__/**"`` - Exclude Python cache directories
- ``"node_modules/**"`` - Exclude Node.js dependencies

.. note::

   When ``exclude`` is not set, its default is derived from this project's own :ref:`comment_type <discover_config>`, not applied globally:

   - ``comment_type = "ts"`` (the TypeScript/JavaScript family, which also discovers ``.js``/``.jsx``/``.mjs``/``.cjs`` files) defaults ``exclude`` to ``["**/node_modules/**", "**/dist/**", "**/build/**", "**/out/**", "**/coverage/**"]``. Without this, checked-in bundler/``tsc`` output would be scanned as source alongside the ``.ts`` it was generated from, producing duplicate need ids for the same marker.
   - Every other ``comment_type`` (``cpp``, ``python``, ``rust``, ``go``, ``yaml``, ``jsonc``, ``bash``, ``powershell``, ``vhdl``, ``swift``, ``cs``, ...) defaults ``exclude`` to ``[]`` — no default exclusion at all.
     A Swift project's build output (SwiftPM's ``.build/``, Xcode's ``DerivedData/``) and vendored dependencies (``Pods/``, ``Carthage/``) are usually gitignored, which :ref:`gitignore <discover_config>` honours; where they are not, add them to ``exclude``.

   ``**/lib/**`` is deliberately **not** in the ``ts`` default: it is ambiguous even within the JS/TS ecosystem, since many packages use ``lib/`` for hand-written source rather than as a ``tsc`` ``outDir`` — and it is common hand-written C/C++ library source outside that ecosystem entirely. If your ``ts`` project's ``outDir`` is ``lib``, add ``"**/lib/**"`` to your own ``exclude`` explicitly.

   ``build/`` and ``out/`` are excluded wherever they occur, so a hand-written ``src/build/`` or ``src/out/`` is not analysed: set ``exclude`` explicitly (``[]``, or a list without that name) when a project keeps sources under those names. The default knows only these five names, so a ``tsc`` ``declarationDir`` or ``outDir`` elsewhere (``types/``, ``lib/``) is the project's to add: a ``declarationDir`` duplicates every marker a JSDoc comment holds, an ``outDir`` every marker. For a ``:directory:`` scope of the ``src-trace`` directive the patterns are matched relative to that directory, so a scope at or inside an excluded directory analyses it.

   Setting ``exclude`` explicitly — including to ``[]`` — replaces the derived default outright rather than adding to it, and does so regardless of ``comment_type``.

   This is resolved identically whether the project is loaded through the Sphinx extension or through the ``discover``/``analyse`` CLI commands: passing ``-e``/``--excludes`` to ``discover`` behaves the same way — omit it to get the ``comment_type``-derived default, or pass it (one or more times) to replace that default outright.

include
^^^^^^^

Defines a list of glob patterns for files to explicitly include in discovery. When specified, only files matching these patterns will be processed, regardless of other filtering rules.

**Type:** ``list[str]``
**Default:** ``[]`` (include all files)

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   include = [
       "src/**/*.cpp",
       "src/**/*.h",
       "include/**/*.hpp"
   ]

**Priority:** When ``include`` patterns are specified, only files matching those patterns
are considered (this overrides ``gitignore`` exclusions for matched files).
``exclude`` patterns are then applied to remove files from that set.

**Common inclusion patterns:**

- ``"**/*.cpp"`` - Include all C++ source files
- ``"**/*.py"`` - Include all Python files
- ``"src/**"`` - Include everything in src directory
- ``"*.{c,h}"`` - Include C source and header files

comment_type
^^^^^^^^^^^^

Specifies the comment syntax style used in the source code files. This determines what file types are discovered and how **Sphinx-CodeLinks** parses comments for documentation extraction.

**Type:** ``str``
**Default:** ``"cpp"``
**Supported values:** ``"cpp"``, ``"python"``, ``"cs"``, ``"ts"``, ``"yaml"``, ``"rust"``, ``"go"``, ``"jsonc"``, ``"bash"``, ``"powershell"``, ``"vhdl"``, ``"swift"``; ``"csharp"`` is read as ``"cs"``, ubCode's spelling of it, so one ``ubproject.toml`` serves both tools

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   comment_type = "python"

**Supported comment styles:**

.. list-table:: Title
   :header-rows: 1
   :widths: 25, 25, 30, 50

   * - Language
     - comment_type
     - Comment Syntax
     - discovered file types
   * - C/C++
     - ``"cpp"``
     - ``//`` (single-line),
       ``/* */`` (multi-line)
     - ``.c``, ``.ci``, ``.h``, ``.cpp``, ``.cc``, ``.cxx``, ``.hpp``, ``.hh``, ``.hxx`` and ``.ihl``
   * - Python
     - ``"python"``
     - ``#`` (single-line),
       ``""" """`` (docstrings)
     - ``.py``
   * - C#
     - ``"cs"``
     - ``//`` (single-line),
       ``/* */`` (multi-line),
       ``///`` (XML doc comments)
     - ``.cs``
   * - TypeScript / JavaScript
     - ``"ts"``
     - ``//`` (single-line),
       ``/* */`` (multi-line),
       ``<!--`` and a line-initial ``-->`` (legacy, each to the end of its line; valid only in classic JavaScript scripts — TypeScript and ES modules reject them)
     - ``.ts``, ``.tsx``, ``.mts``, ``.cts``, ``.js``, ``.jsx``, ``.mjs``
       and ``.cjs``
   * - YAML
     - ``"yaml"``
     - ``#`` (single-line)
     - ``.yaml``, ``.yml``
   * - Rust
     - ``"rust"``
     - ``//`` (single-line),
       ``/* */`` (multi-line),
       ``///`` (doc comments),
       ``//!`` (inner doc comments)
     - ``.rs``
   * - Go
     - ``"go"``
     - ``//`` (single-line),
       ``/* */`` (multi-line)
     - ``.go``
   * - JSON with Comments (JSONC)
     - ``"jsonc"``
     - ``//`` (single-line),
       ``/* */`` (multi-line)
     - ``.jsonc`` (always); ``.json`` only when the file opens with a comment
       (e.g. the mode line ``// -*- mode: jsonc -*-``)
   * - Bash / POSIX shell
     - ``"bash"``
     - ``#`` (single-line)
     - ``.sh``, ``.bash``, ``.zsh``, ``.ksh``
   * - PowerShell
     - ``"powershell"``
     - ``#`` (single-line),
       ``<# #>`` (multi-line)
     - ``.ps1``, ``.psm1``, ``.psd1``
   * - VHDL
     - ``"vhdl"``
     - ``--`` and ``---`` (single-line), ``--!`` (Doxygen; ``--!!`` is a plain comment),
       ``/* */`` (multi-line, VHDL-2008)
     - ``.vhd``, ``.vhdl``
   * - Swift
     - ``"swift"``
     - ``//`` (single-line),
       ``/* */`` (multi-line, nestable),
       ``///`` and ``/** */`` (doc comments)
     - ``.swift``

.. note:: Future versions may support additional programming languages.

gitignore
^^^^^^^^^

Controls whether to respect ignore files when discovering source files.
When enabled, files and directories matched by ignore rules will be automatically
excluded from processing.

**Type:** ``bool``
**Default:** ``true``

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   gitignore = false

**Behavior:**

When set to ``true`` (recommended), the following ignore sources are respected:

- ``.gitignore`` files (including nested ``.gitignore`` files in subdirectories)
- ``.ignore`` files (same syntax as ``.gitignore``, useful for non-git projects) -- including the one
  Sphinx-CodeLinks writes at the root of every builder's output and doctree directories, so that
  nothing any builder writes is traced, wherever the output directory is (other tools that read
  ``.ignore`` files, such as ripgrep and VS Code's search, skip the build output too)
- ``.git/info/exclude``
- Global gitignore (e.g. ``~/.config/git/ignore``)
- Parent directory ignore files

When set to ``false``, all ignore files are disregarded and every matching file is processed.

follow_links
^^^^^^^^^^^^

Controls whether symbolic links are followed during file discovery.
When disabled, symbolic links to directories are not traversed.

**Type:** ``bool``
**Default:** ``false``

.. code-block:: toml

   [codelinks.projects.my_project.source_discover]
   follow_links = true

**Behavior:**

- ``false`` - Symbolic links to directories are skipped (default, safer)
- ``true`` - Symbolic links are followed, discovering files inside linked directories

Either way a file is listed once, under its resolved path, however many links lead to it --
except that two spellings of one file on a case-insensitive file system (a link to
``sub/B.cpp`` beside ``sub/b.cpp``) are still two entries -- and a file whose target lies
outside ``src_dir`` is skipped with a ``codelinks.outside_src_dir`` warning: every traced
file is relative to ``src_dir``.
A symbolic link to a *file* is discovered even with ``follow_links = false`` (ubCode skips
it).

For more information about the usage examples, see :ref:`source discover <discover>`.

.. _`analyse_config`:

analyse
~~~~~~~

Configures how **Sphinx-CodeLinks** analyse source files to extract markers from comments. This option defines how the markers in source code are parsed and extracted.

**Complete Configuration Example:**

.. code-block:: toml

   [codelinks]
   outdir = "output"

   [codelinks.projects.my_project.source_discover]
   src_dir = "./"
   # exclude is omitted here to keep its comment_type-derived default; see
   # the `exclude` field below.
   include = []
   gitignore = true
   follow_links = false
   comment_type = "cpp"

   [codelinks.projects.my_project.analyse]
   get_need_id_refs = true
   get_oneline_needs = true
   get_multiline_needs = true
   # Optional: Explicit Git root for Bazel or deeply nested configs
   # git_root = "/path/to/repo"

   [codelinks.projects.my_project.analyse.oneline_comment_style]
   start_sequence = "@"
   # End sequences is newline by default. Whether it is "\n" or "\r\n" depending on the platform
   end_sequence = "\n"
   field_split_char = ","
   needs_fields = [
       { name = "title", type = "str" },
       { name = "id", type = "str" },
       { name = "type", type = "str", default = "impl" },
       { name = "links", type = "list[str]", default = [] },
   ]

   [codelinks.projects.my_project.analyse.need_id_refs]
   markers = ["@need-ids:"]

   [codelinks.projects.my_project.analyse.multiline_needs]
   start_sequence = "@need"
   end_sequence = "@endneed"
   default_markup = "rst"
   markups = { rst = ".rst", md = ".md" }

get_need_id_refs
^^^^^^^^^^^^^^^^

Enables the extraction of need IDs from source code comments. When enabled, **SourceAnalyse** will parse comments for specific markers that indicate need IDs, allowing them to be extracted for further usages.

**Type:** ``bool``
**Default:** ``False``

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   get_need_id_refs = true

.. _`get_oneline_needs`:

get_oneline_needs
^^^^^^^^^^^^^^^^^

Enables the extraction of one-line needs directly from source code comments. When enabled, **SourceAnalyse** will parse comments for simplified :ref:`one-line patterns <oneline>` that represent needs, allowing them to be processed without requiring full RST syntax.

**Type:** ``bool``
**Default:** ``True`` (``False`` for a ``SourceAnalyseConfig`` built in Python)

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   get_oneline_needs = false

``false`` is honoured by the ``src-trace`` directive and by ``codelinks analyse`` alike: no comment of the project is read for one-line needs (earlier releases read them whatever the key said). A project with one-line needs off and no other extractor on traces nothing, and warns of nothing. Where Doxygen comments and one-line needs live in the same files and :ref:`get_doxygen_needs` is off, the start sequence matters: with the default ``@``, a Doxygen line holding the field separator (``@param a, b``) is read as a one-line need, so set this key to ``false`` when the project writes no one-line needs, or choose a start sequence no Doxygen command starts with (``start_sequence = "@@"``, see :ref:`codelinks_doxygen`).

.. _`get_multiline_needs`:

get_multiline_needs
^^^^^^^^^^^^^^^^^^^

Enables the extraction of :ref:`multi-line needs <multiline_needs>` from source code comments: a need's type, title, options and body written between an ``@need`` line and an ``@endneed`` line. ``codelinks analyse`` writes them to ``marked_content.json``, and the ``src-trace`` directive creates a need from each, its body parsed in its declared markup (:ref:`multiline_needs_rendering`).

**Type:** ``bool``
**Default:** ``False``

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   get_multiline_needs = true

It replaces ``get_rst`` and the ``@rst`` … ``@endrst`` blocks, which were extracted but never rendered. A configuration that still sets ``get_rst = true`` or ``[analyse.marked_rst]`` is refused with a message naming the replacement (``codelinks analyse`` exits with it; a Sphinx build stops at configuration time); ``get_rst = false`` alone asks for nothing: it is ignored, with one warning per project, naming it, that it is no longer read and can be removed (``codelinks.config`` in a Sphinx build, at configuration time; ``codelinks analyse`` warns for each project it analyses).

.. _`get_doxygen_needs`:

get_doxygen_needs
^^^^^^^^^^^^^^^^^

Switches on the needs made from Doxygen comments, as :ref:`analyse.doxygen_needs <doxygen_needs_config>` configures
them. A ``doxygen_needs`` table is not read while this key is off: when the table is there and the key is not set at
all, a Sphinx build warns once per project (``codelinks.config``, naming the project and this key), and so does
``codelinks analyse``; ``get_doxygen_needs = false`` keeps the table unread without the warning.

**Type:** ``bool``
**Default:** ``False``

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   get_doxygen_needs = true

Each documented entity, file and group of the project, and each C or C++ definition of a documented declaration,
becomes a need that the ``src-trace`` directive creates (see :ref:`doxygen_needs`). The Doxygen comments of ``cpp``,
``cs``, ``python`` (``"""!`` docstrings and ``##`` comments) and ``vhdl`` (``--!``) files are read (under
:ref:`[preprocessor] <preprocessor_config>` only those in the branches the preprocessor compiles, see
:ref:`preprocessor_doxygen`); what is wrong in them is reported at its source line, by a Sphinx build as
``codelinks.doxygen_unattached``, ``codelinks.doxygen_unsupported_block``, ``codelinks.doxygen_empty_trace``,
``codelinks.doxygen_need_id``, ``codelinks.doxygen_group_name``, ``codelinks.doxygen_region``,
``codelinks.doxygen_unterminated``, ``codelinks.doxygen_unclosed_list``, ``codelinks.doxygen_unknown_command`` or
``codelinks.doxygen_oneline_ignored`` and by ``codelinks analyse`` on the console. A one-line need written inside a
Doxygen comment is no longer read, since its lines are Doxygen commands: with :ref:`get_oneline_needs
<get_oneline_needs>` on, each such line warns ``codelinks.doxygen_oneline_ignored``; move the marker to a plain
comment.
Need-ID references are read in them as before. ``codelinks analyse`` lists the comments it read
(``"type": "doxygen-block"``) and, with ``implementation`` set, the C and C++ function definitions
(``"type": "code-definition"``); it creates no need.

.. _`git_root`:

git_root
^^^^^^^^

Specifies an explicit path to the Git repository root directory. This option is particularly useful in environments where the standard Git root auto-detection fails, such as:

- **Bazel builds**: Where the execution path differs from the standard repository layout
- **Deeply nested configurations**: Where ``conf.py`` is located in a deep subdirectory far from the repository root
- **Custom build systems**: Where the working directory is different from the source repository

When not set, **Sphinx-CodeLinks** will automatically traverse parent directories to locate the ``.git`` folder.

It must be ``src_dir`` or a directory above it, since every source path is relative to it;
otherwise it is ignored with a ``codelinks.git_root`` warning and the repository root is
detected from ``src_dir``, as when it is not set.

**Type:** ``str`` (path)
**Default:** Not set (auto-detection)

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   git_root = "/absolute/path/to/repo"

.. note:: When ``git_root`` is explicitly set (and contains ``src_dir``), **Sphinx-CodeLinks** will use this path directly without attempting auto-detection. Ensure the path points to a valid Git repository containing a ``.git`` directory.

.. _`oneline_comment_style`:

analyse.oneline_comment_style
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Enables the use of simplified :ref:`one-line comment patterns <oneline>` to represent **Sphinx-Needs** items directly in source code, eliminating the need for embedded RST syntax.

**Type:** ``dict``
**Default:** See below

.. code-block:: toml

   [codelinks.projects.my_project.analyse.oneline_comment_style]
   start_sequence = "@"
   end_sequence = "\n"  # Platform-specific line ending
   field_split_char = ","
   needs_fields = [
         { name = "title", type = "str" },
         { name = "id", type = "str" },
         { name = "type", type = "str", default = "impl" },
         { name = "links", type = "list[str]", default = [] },
   ]

**Configuration fields:**

- ``start_sequence`` - Character(s) that begin a one-line comment pattern
- ``end_sequence`` - Character(s) that end a one-line comment pattern (typically line ending)
- ``field_split_char`` - Character used to separate fields within the comment
- ``needs_fields`` - List of field definitions for extracting need information

A marker that does not fit the style is not a need: the build warns at its source line, as ``codelinks.oneline`` (:ref:`oneline_invalid`).

**Example usage:**

The following one-line comment in source code:

.. code-block:: cpp

   // @Function Bar, IMPL_4, impl, [SPEC_1, SPEC_2]

Is equivalent to this RST directive:

.. code-block:: rst

   .. impl:: Function Bar
      :id: IMPL_4
      :links: SPEC_1, SPEC_2

.. important:: The ``type`` and ``title`` fields must be configured in ``needs_fields`` as they are mandatory for **Sphinx-Needs**.

.. note:: For the TS/JS family (``comment_type = "ts"``), the default ``start_sequence = "@"`` collides with JSDoc tags such as ``@param``, ``@returns``, and ``@deprecated``. Under the default ``@``, a JSDoc comment's tag lines are read by the one-line parser like any other line: one that it would turn into a marker (a comma, say) is a ``jsdoc_tag`` warning instead; choose a start sequence other than ``@``, ``[[`` or ``@@`` for example, and the check never runs: a JSDoc line is then read as any other line, a marker only where it holds that start sequence. Under ``[[``, ECMAScript's internal-slot notation in a JSDoc line is read as a marker: ``[[Prototype]]`` alone is a ``too_few_fields`` warning, and ``[[Prototype]], [[Extensible]]`` a need. ``@`` is the one start sequence the check runs for, being JSDoc's own sigil: a tag line the one-line parser would ignore (``@returns the sum``) stays silent, and under ``[[`` the line ``[[param a, b]]`` is the marker its author wrote. ``@`` also starts TypeScript's ``// @ts-ignore`` and ``// @ts-expect-error`` comments and the decorators quoted inside an ``@example``; with ``@`` as the start sequence a comma on such a line makes a marker.

.. _`need_id_refs_config`:

analyse.need_id_refs
^^^^^^^^^^^^^^^^^^^^

Configuration for Sphinx-Needs ID reference extraction.

**Type:** ``dict``
**Default:** See below

.. code-block:: toml

   [codelinks.projects.my_project.analyse.need_id_refs]
   markers = ["@need-ids:"]

**Configuration fields:**

- ``markers`` (``list[str | table]``) - The markers that identify need ID references. Each entry is either

  - a string: the marker's references go to the project's :ref:`ref_url_field`; or
  - a table ``{ marker = "<text>", field = "<name>" }``: the marker's references go to the field ``<name>`` instead.
    ``field = ""``: the marker's references are not attached, as with ``ref_url_field = ""``; ``codelinks analyse``
    still lists them, and in a build they make no record (so no unknown-need warning either).

  A field per marker lets one tree fill several fields, a requirement's implementations in one and its tests in another:

  .. code-block:: toml

     [codelinks.projects.my_project.analyse.need_id_refs]
     markers = [
       "@need-ids:",
       { marker = "\\satisfies", field = "impl_url" },
       { marker = "\\verifies", field = "test_url" },
     ]

  In ``conf.py`` the table is a dict, ``{"marker": "\\satisfies", "field": "impl_url"}``.
  A table takes exactly the two keys, ``marker`` a non-empty string and ``field`` a string; anything else is a configuration error.
  A table's non-empty ``field`` is checked as :ref:`ref_url_field` is (not a URL field, not a link type or its back links) when URLs are on, and every field a marker can write is registered as a list of strings.
  A marker text may be listed once only, whichever form each entry takes.
  How a marker is found on a line is described in :ref:`need_id_refs_matching`, and how the ids after it are read
  (separated by commas, spaces or brackets; a ``(short description)`` left out; braces right after the marker holding
  them, as a Doxygen alias's arguments do) in :ref:`need_id_lists`.

.. _`multiline_needs_config`:

analyse.multiline_needs
^^^^^^^^^^^^^^^^^^^^^^^

Configuration for :ref:`multi-line need <multiline_needs>` extraction.

**Type:** ``dict``
**Default:** See below

.. code-block:: toml

   [codelinks.projects.my_project.analyse.multiline_needs]
   start_sequence = "@need"
   end_sequence = "@endneed"
   default_markup = "rst"
   markups = { rst = ".rst", md = ".md" }

**Configuration fields:**

- ``start_sequence`` (``str``) - The word that opens a block, at the start of its line
- ``end_sequence`` (``str``) - The word that closes a block, alone on its line; it must differ from ``start_sequence``
- ``default_markup`` (``str``) - The markup of a block whose open line names none (``@need req: …`` rather than ``@need[md] req: …``); it must be a key of ``markups``
- ``markups`` (``dict[str, str]``) - Markup tag → the ``doctype`` suffix the need's body is parsed with. A table given here replaces the default one, so list ``rst`` and ``md`` too when you add a tag (``myst = ".md"``, say). A suffix must not be empty; beyond that the suffixes are not checked here: whether a parser exists for one is decided when the need is rendered

When ``get_multiline_needs`` is on, both words take part in the check that no two markers of a project are the same (as the one-line style's and the ``@need-ids:`` markers do); with it off they are no markers of the project, and a ``@need`` reference marker, say, stays valid. The check is for equality: the default one-line start ``@`` is a prefix of ``@need``, and what keeps the two apart is that :ref:`a block's lines are never read as one-line needs <multiline_needs>`.

.. _`doxygen_needs_config`:

analyse.doxygen_needs
^^^^^^^^^^^^^^^^^^^^^

How needs are made from Doxygen comments while :ref:`get_doxygen_needs` is on: a need for each documented entity and
file, and, when configured, for each Doxygen group and each C or C++ function definition that implements a documented
declaration. The same keys, defaults and checks as ubCode's. :ref:`doxygen_needs` shows them at work.

**Type:** ``dict``
**Default:** See below

.. code-block:: toml

   [codelinks.projects.firmware.analyse.doxygen_needs]
   type = "dd"
   id_template = "{prefix}{name}"
   id_case = "upper"
   declaration = true
   trace_commands = ["satisfies", { command = "verifies", link = "tests" }]
   fields = { asil = "QM" }
   rules = [
       { groups = ["bms_supervisor"], fields = { asil = "D" } },
       { kinds = ["implementation"], groups = ["bms_supervisor"], fields = { asil = "D" } },
   ]

   [codelinks.projects.firmware.analyse.doxygen_needs.groups]
   type = "swgroup"
   link = "member_of"

   [codelinks.projects.firmware.analyse.doxygen_needs.implementation]
   type = "unit"
   link = "implements"
   files = ["src/"]
   fields = { asil = "QM" }

The example makes ``asil`` a field of every need (``[needs.fields.asil]`` declares it): ``D`` for the design of the
``bms_supervisor`` group and the units implementing it, ``QM`` for the rest. That is the worked ASIL case: a field,
not a second need type, so a filter asks ``asil == "D"`` and keeps naming one type.

**Configuration fields:**

- ``type`` (``str``) - The need type of a documented entity's or file's need when no rule in ``rules`` gives one.
  Required while ``get_doxygen_needs`` is on.
- ``id_template`` (``str``, default ``"{prefix}{name}"``) - The ID of such a need, a template (see below) of
  ``{prefix}``, ``{name}``, ``{file}`` and ``{path}``. It must use ``{name}``, and outside its placeholders may hold
  only ASCII letters, digits, ``_`` and ``-``.
- ``id_case`` (``str``, default ``"upper"``) - The case of every derived ID: ``upper``, ``lower``, or ``keep`` (as
  the template and the code spell it).
- ``declaration`` (``bool``, default ``true``) - Whether an entity need's content starts with the entity's
  declaration, as a code block.
- ``trace_commands`` (``list[str | table]``, default ``[]``) - The commands whose need IDs become links of the
  comment's need: ``"satisfies"`` reads ``@satisfies REQ_1`` (or ``\satisfies REQ_1``) as a ``satisfies`` link to
  ``REQ_1``, and ``{ command = "verifies", link = "tests" }`` reads ``@verifies`` as a ``tests`` link. A command is
  written without ``@`` or ``\`` (an ASCII letter, then ASCII letters, digits or ``_``), is listed once, and cannot be
  a Doxygen command that is read for its own meaning, such as ``brief``, ``param`` or ``ingroup``. Its IDs are read
  as a reference marker's are (:ref:`need_id_lists`).
- ``fields`` (``table``, default ``{}``) - Need fields every entity's and file's need gets, each a field name mapped to
  its text, unless the first rule that selects the need gives another value (:ref:`doxygen_needs_fields`). A name is
  ``status``, ``tags`` (its value split at ``,`` and ``;``, added after the kind tags), or a field the needs
  configuration declares (``[needs.fields]``, ``needs_extra_options``) with no schema ``type`` or the type
  ``string``; ``id``, ``title``, ``type`` and ``content`` are refused, and a link type, an undeclared field or one
  declared as other than text is warned about and left out. A value is text as written, never a dynamic function.
- ``rules`` (``list[table]``, default ``[]``) - Rules for the needs made from comments, and, for a rule whose
  ``kinds`` names ``group`` or ``implementation``, for the groups' needs or the implementation needs: the first rule
  whose ``files``, ``kinds`` and ``groups`` all match decides. Its need takes the rule's ``type`` and
  ``id_template``, and for a key the rule leaves out, or when no rule matches, the table's (``groups``' for a group's
  need, ``implementation``'s for an implementation need); its ``fields`` are merged over that table's key by key; a
  rule with ``skip`` makes no need of it (:ref:`doxygen_needs_skip`). A rule's keys:

  - ``files`` (``list[str]``, at least one; unset, every file) - globs read as the lines of a ``.gitignore`` file
    against a file's path relative to ``src_dir``: a pattern without ``/`` (but a trailing one) matches at any depth,
    a leading ``/`` anchors at ``src_dir``, ``*`` stops at ``/``, ``!`` leaves out what it matches, and a pattern that
    matches a directory selects everything below it (``src/``, ``source``, ``drivers/source/``). A file's own
    matching pattern decides before its directories', the last one that matches; so write ``["src/**",
    "!src/gen/**"]`` to leave a directory out of ``src/**`` (``!src/gen/`` does not, since ``src/**`` matches the
    files themselves). A group's need is selected by the file of the comment it is made from, an implementation need
    by the file of its definition. ubCode reads them the same way (``source_discover.include`` keeps its own reading).
    A ``\`` escapes the next character, except that on Windows one right after ``**`` separates path parts, as the
    glob library reads it there; write ``/`` between path parts.
    A list that selects no file of the project warns ``codelinks.doxygen_glob_unmatched`` once per build;
  - ``kinds`` (``list[str]``, at least one; unset, every kind but ``group`` and ``implementation``) - the kinds it
    selects (``function``,
    ``method``, ``constructor``, ``destructor``, ``operator``, ``class``, ``struct``, ``union``, ``enum``,
    ``interface``, ``trait``, ``impl``, ``record``, ``namespace``, ``module``, ``type``, ``macro``, ``typedef``,
    ``variable``, ``property``, ``event``, ``indexer``, ``delegate``, ``test``, ``key``, ``item``; in C and C++ a
    documented ``#define`` is a ``macro``, a ``typedef`` or ``using`` alias a ``typedef``, a global or namespace
    variable a ``variable``, and ``typedef struct {…} name;`` the ``struct`` ``name``), ``file`` for the need of a file's own
    documentation (``@file``), ``group`` for a group's need, and ``implementation`` for an implementation need: only
    a rule that names ``group`` or ``implementation`` selects one, so a catch-all rule leaves those needs alone;
  - ``groups`` (``list[str]``, at least one, each one word; unset, whatever the groups) - Doxygen groups by name:
    the rule selects a comment whose entity or file is a member of one of them (by ``@ingroup``, else by the region
    it stands in), directly or through a group nested in one, a group's need of one of these names or of a group
    nested in one, and an implementation need when a declaration it implements is such a comment (see
    :ref:`doxygen_needs_group_types`). A name that no comment of the project defines or names in an ``@ingroup``
    warns ``codelinks.doxygen_group_unmatched`` once per build;
  - ``type`` and ``id_template`` - what the rule gives, with the rules of the table's keys (a rule that names the
    kind ``group`` takes only ``{prefix}`` and ``{name}`` in its ``id_template``, as ``groups.id_template``);
  - ``fields`` (``table``; unset, the table's alone) - need fields the rule gives its needs, merged key by key over
    the table's ``fields`` (``groups.fields`` for a group's need, ``implementation.fields`` for an implementation
    need), with the rules of the table's ``fields``;
  - ``skip`` (``bool``, default ``false``) - make no need of the comments the rule selects: ``{ kinds = ["file"],
    skip = true }`` leaves every ``@file`` comment out, and ``[{ kinds = ["function"], type = "dd" }, { skip = true
    }]`` keeps only functions. A skipped comment's trace commands make no link (a reference marker's soft link stays),
    a definition that implements only skipped declarations gets no implementation need, and a skipped comment on a
    definition documents nothing. A rule naming ``implementation`` that skips makes no implementation need, and the
    definition's comment makes none either. A rule that skips gives no ``type``, ``id_template`` or ``fields``.

- ``tags`` (``bool``, default ``true``) - Whether each need made from the comments carries tags that say what it is:
  its kind (``function``, ``class``, …, ``file``, ``group``), for a function, method, constructor, destructor or
  operator also ``declaration`` or ``definition`` (whether its entity has a body), and for an implementation need
  its definition's kind, ``definition`` and ``implementation``. They are the need's ``tags``: a project ``tags``
  default does not apply to such a need, and a project that constrains ``tags`` to its own words has to allow them,
  or set this key to ``false`` (see :ref:`doxygen_needs_tags`).
- ``groups`` (table; absent, groups make no needs) - Each Doxygen group (``@defgroup``, ``@addtogroup``,
  ``@weakgroup``) becomes a need, and each member of a group (an entity, a file or a subgroup) links to it:
  ``type`` (required) is the group need's type, ``link`` (required) the link type from a member to its group, and
  ``id_template`` (default ``"{prefix}{name}"``) the group need's ID, a template of ``{prefix}`` and ``{name}`` only,
  and ``fields`` (default ``{}``) the need fields of every group's need, with the rules of the table's ``fields``.
  A comment's groups are those its ``@ingroup`` commands name, else the group whose region it stands in, as Doxygen
  decides: a region runs from a ``@{`` (or ``\{``) to its ``@}`` (or ``\}``) in the same file, and is the group's
  when the ``@{`` is in the group's own comment, or is the first ``@{`` after a group comment without one, with no
  comment documenting an entity or the file between them; the ``@{`` and ``@}`` may stand in Doxygen comments, or in
  plain comments holding nothing else
  (``//@{``, ``/*@}*/``). Regions nest, and a comment stands in the innermost; a group comment stands in the region
  around it, never in its own. A ``@name`` comment's ``@{`` opens a member group, which adds no group, so the
  comments in it keep the region around it. A ``@}`` that closes no region, and a ``@{`` still open at the end of
  the file, warn ``codelinks.doxygen_region`` at their line.
- ``implementation`` (table; absent, definitions make no needs) - Each C or C++ function definition that implements a
  documented declaration becomes a need linking to the declaration's need, whether the definition is documented or
  not; read only with ``comment_type = "cpp"``. ``type`` (required) is its need type, ``link`` (required) the link
  type to each declaration need it implements, ``id_template`` (default ``"{prefix}{name}"``) its ID, ``title``
  (default ``"{name}"``) the title of a definition that is not documented, a template of ``{name}``, ``{file}`` and
  ``{title}``, ``files`` (default ``["**"]``) the globs of the files whose definitions may implement, read as
  ``rules[].files`` is (``.gitignore`` lines: ``source/`` selects every file below a ``source`` directory), and
  ``fields`` (default ``{}``) the need fields of every implementation need, with the rules of the table's ``fields``.
  A rule that names the kind ``implementation`` can give some of them another ``type``, ``id_template`` or
  ``fields``, or ``skip`` them.
- ``scope_link`` (``str``; absent, no such links) - The link type from the need of each documented entity to the need
  of the nearest documented class, struct, union or interface around it, found by its qualified name, so a class need
  lists its methods and nested types through the back link; never to a namespace, and never from an implementation,
  file or group need (see :ref:`doxygen_needs_scope_link`).

**Templates.** A placeholder is a ``{``, then text holding no brace, then a ``}``; every other character, a brace
included, is the template's own text. ``{prefix}`` is the need type's ``prefix``; ``{name}`` the entity's qualified
name, a file need's path, a group's name, or an implementation need's definition's qualified name; ``{file}`` the
file's name without its last extension; ``{path}`` the file's path relative to ``src_dir``; ``{title}`` the title of
the first declaration need an implementation need implements. To use another prefix than the type's, write it as the
template's text: ``id_template = "SWDD_{name}"``.

**Checks.** While ``get_doxygen_needs`` is on, each of these is a finding, in the order of the keys: a value of the
wrong type; ``type`` unset; a need type, link type (``scope_link`` among them), rule ``files`` or ``kinds``,
``implementation.files`` or a trace command's ``link`` that is empty; a template using a placeholder its key does not take, an ID template without
``{name}`` or with other text than ASCII letters, digits, ``_`` and ``-``; a trace command that is no command name, a
reserved Doxygen command, or listed more than once; a kind that is none of those listed (the finding names the kind at
most two edits away, when there is one, an edit being one character inserted, deleted or replaced, or two adjacent
characters swapped: ``functions`` and ``fucntoin`` give ``function``); a rule's ``groups`` empty,
or naming a group name that is not one word; a ``fields`` table that holds an empty name or sets ``id``, ``title``,
``type`` or ``content``, and a rule that skips and gives ``fields``; a glob entry that selects nothing -- one that is
empty or only whitespace, one that starts with ``#`` (a ``.gitignore`` comment; write ``\#`` for a pattern that starts
with ``#``), or a bare ``!`` -- since a list of only such lines would select every file; a glob that does not compile; a
rule with ``skip = true`` that gives a ``type`` or an ``id_template``. Whether the switch is on or off, a key a table
does not know (the finding names the closest key and every valid one), a required key missing, or a nested table or list
of another shape is a finding too. A Sphinx build warns of each finding as ``codelinks.config`` at the key's full path,
``codelinks.projects.<name>.analyse.doxygen_needs.<key>``, and goes on without the project: its ``src-trace`` directives
create nothing, each with one warning that says so. ``codelinks analyse`` exits with the findings. And a Sphinx build
warns (``codelinks.config``, naming the project) of a need type of the table that is not a declared need type (its needs
are not created, the links to them are dropped, and each directive says how many), of a link type that is not a declared
link type (those links are left out of the needs), of a declared type's ``prefix`` that a template uses as ``{prefix}``
though it holds other characters than ASCII letters, digits, ``_`` and ``-``, and of a ``fields`` key that is a link
type (or its back links), a field the needs configuration does not declare, or one it declares with a schema type other
than ``string`` (each is left out of the needs). Both a build and ``codelinks analyse`` warn when the project's
``comment_type`` has no Doxygen comments (only ``cpp``, ``cs``, ``python`` and ``vhdl`` have them), and of
``implementation`` with a ``comment_type`` other than ``cpp``. Once the project's files are known, a build warns once
per project, ``codelinks.doxygen_glob_unmatched``, of each ``rules[].files`` or ``implementation.files`` that selects
none of them, and ``codelinks.doxygen_group_unmatched`` of each name of a rule's ``groups`` that no comment of the
project defines or names in an ``@ingroup``.

.. _`preprocessor_config`:

analyse.preprocessor
^^^^^^^^^^^^^^^^^^^^^

Opts in to the **preprocessor-aware C/C++ engine** (powered by libclang). When this
table is present and ``comment_type`` is ``"cpp"``, **Sphinx-CodeLinks** parses each
C/C++ file as a real translation unit and **drops comments that fall inside inactive
preprocessor branches** (``#if`` / ``#ifdef`` / ``#else`` …), the ones the file's own pass
through the preprocessor skips. Without this table, the
default tree-sitter engine is used, which extracts every comment regardless of
preprocessor conditions.

See :ref:`preprocessor_engine` for the conceptual overview, header handling, and
limitations.

**Type:** ``dict``
**Default:** Not set (the tree-sitter engine is used)

.. important:: The libclang engine requires an optional dependency. Install it with
   ``pip install 'sphinx-codelinks[libclang]'``. The ``libclang`` wheel bundles the
   native library, so no compiler or system toolchain is required.

.. code-block:: toml

   [codelinks.projects.my_project.analyse.preprocessor]
   compile_commands = "build/compile_commands.json"
   defines = ["VARIANT_A", "PLATFORM_LINUX"]
   includes = ["include", "third_party/include"]

**Configuration fields:**

- ``compile_commands`` (``str``) - Path to a ``compile_commands.json`` compilation
  database. Relative paths resolve against the TOML config file. If omitted,
  **Sphinx-CodeLinks** walks up from each source file to find one, stopping at a
  directory containing ``.git``, ``ubproject.toml``, or ``pyproject.toml``, or at the
  filesystem root. Each entry is parsed in its ``directory``, and a compiled source with
  no entry is read through an entry that includes it, or skipped with a warning; see
  :ref:`preprocessor_compile_db`.
- ``defines`` (``list[str]``) - ``-D`` macros used when a file has **no** entry in the
  database and no entry includes it. This is the fallback applied to a header no entry of
  the database includes (headers never appear in a database: one an entry includes is read
  through every entry that includes it, see :ref:`preprocessor_headers`) and to all files
  when no database is found. Of a header no entry includes, only the branches these
  defines (and ``target``) decide are left out, every other one read as written; see
  :ref:`preprocessor_no_includer`.
- ``includes`` (``list[str]``) - ``-I`` include directories used together with
  ``defines`` on the fallback path.
- ``resource_dir`` (``str``) - A clang resource directory, passed to every parse as
  ``-resource-dir``: the directory whose ``include/`` holds clang's builtin headers
  (``stddef.h``, ``stdint.h``, ``limits.h``, ``stdatomic.h`` …). Relative paths resolve
  against the TOML config file. If omitted or empty (``""``), the builtin headers that ship with
  **Sphinx-CodeLinks** are passed, unless a ``compile_commands.json`` entry chooses its
  own (``-resource-dir``, ``-nostdinc``, ``-nobuiltininc``). Set it to the output of
  ``clang -print-resource-dir`` when your code includes compiler intrinsics
  (``immintrin.h``, ``arm_neon.h``), which are not shipped; see
  :ref:`preprocessor_builtin_headers`.
- ``target`` (``str``) - The target to read C/C++ files for when their build names none,
  as a clang target triple (``thumbv7em-none-eabihf``, ``aarch64-unknown-linux-gnu``,
  ``x86_64-pc-windows-msvc``). The target decides which ``#if`` branches on the
  architecture, the operating system and the data model are read (``__arm__``,
  ``_WIN32``, ``__SIZEOF_LONG__``). An entry of the applicable ``compile_commands.json``
  (the explicit one, or the one found upward) that names its own ``--target``, or whose
  compiler's name carries one (``arm-none-eabi-gcc``), is read for that target, never for
  this setting; the setting also applies to headers no entry includes and to files no
  entry applies to (a header an entry includes is read for that entry's target). Of a
  header no entry includes, it decides only the target's identity (architecture,
  operating system, byte order, and whether a data-model macro is defined), and only when
  set; name the build's effective triple. Spaces around it are ignored. If omitted or empty (``""``), those files are read for
  the machine the analysis runs on; a triple the loaded libclang does not model is not
  used, and a file that would take it is read as written, every ``#if`` branch kept; see
  :ref:`preprocessor_target`.
