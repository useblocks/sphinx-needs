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

.. _`src_trace_config_extend`:

**A file that extends another.** A top-level ``extend`` key names one base file, relative to the file that declares it,
and the base may extend a further file, as in `ubCode <https://ubcode.useblocks.com/>`__:

.. code-block:: toml

   # ubproject.toml
   extend = "../shared/ubproject.toml"   # the [codelinks] table lives there

   [needs]
   build_json = true

**Sphinx-CodeLinks** and ``codelinks analyse`` read the whole chain, through `ub-project <https://pypi.org/project/ub-project/>`__,
and take the ``[codelinks]`` table as ubCode does: **whole**, from the nearest file of the chain that has one.
``extend`` is joined onto the directory the file is named in: for a symlinked ``ubproject.toml``, the link's directory, not its target's.
A file's ``[codelinks]`` therefore replaces its base's entirely -- a key or a project only the base sets is not inherited.
The table's relative paths (``src_dir``, ``git_root`` and the preprocessor paths) are resolved at the directory of the file
the table came from, the base's own directory for a table only the base has;
for such a table :ref:`src_trace_config_from_toml` is set to that base's path.
``outdir`` is unchanged: it is relative to the working directory of ``codelinks analyse``, wherever the table is.
Every file of the chain is held, on its own, to the type of each ``[codelinks]`` key (``set_local_url`` a boolean,
``outdir`` a string, ``projects`` a table, ...), as ubCode reads every file before it merges them:
a key of the wrong type stops the build, naming the file that sets it, as it does in a project without ``extend`` --
a base's value included, even where the project's own table replaces it (``codelinks analyse``: a usage error).
A cycle, a missing or invalid base, and an ``extend`` that is not one path naming a file
are reported as a file that cannot be read is: a ``codelinks.config`` warning (the default file included) and nothing of the file is read,
or a usage error of ``codelinks analyse``.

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

With both :ref:`set_local_url` and :ref:`set_remote_url` on, it names another field than ``remote_url_field``. When the
two names are the same, the remote URL is written to that field and the local URL is not (created needs and references
alike), with one ``codelinks.config`` warning naming both settings: at configuration time in a Sphinx build, once in
``codelinks analyse``. With only one of the two kinds on, the names may be the same.

.. _`set_remote_url`:

set_remote_url
~~~~~~~~~~~~~~

Enables the generation of remote repository links to source code locations. When enabled, Sphinx Directive **src-trace** will add a custom field, which contains the URL to the remote repository (e.g., GitHub, GitLab) where the source file is hosted, to needs.

The links are always the project's :ref:`remote_url_pattern <remote_url_pattern>` filled in: the Sphinx build never derives one from the git remote's URL, whatever its host. ``codelinks analyse`` fills the pattern too while this is on; see :ref:`remote_url_in_analyse` for what it writes while it is off.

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

With :ref:`set_local_url` on too, the same name as ``local_url_field`` keeps the remote URL only: see
``local_url_field``.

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

.. _`remote_url_pattern`:

remote_url_pattern
~~~~~~~~~~~~~~~~~~

Defines the URL pattern of a project's links to its source code in a remote repository: Sphinx Directive ``src-trace`` and the references attached during the build form theirs from it, and so does ``codelinks analyse`` while :ref:`set_remote_url` is on (see :ref:`remote_url_in_analyse`). This pattern uses placeholders that are dynamically replaced with actual values.

**Type:** ``str``
**Default:** Not set
**Required when:** :ref:`set_remote_url` is ``True``

**Available placeholders:**

- ``{commit}`` - Git commit hash
- ``{path}`` - Relative path to the source file
- ``{line}`` - Line number in the source file: text in a created need's link (``3``, or ``3-L5`` for a marker
  spanning lines 3 to 5), a number in a reference's link and in ``codelinks analyse``

The pattern is filled by Python's ``str.format``, so a format specification applies (``{commit:.7}`` is the commit's
first seven characters) and ``{{`` and ``}}`` are literal braces. A pattern that cannot be filled -- one with any other
placeholder (``{rev}``, ``{end_line}``, ``{}``), an unbalanced brace, or a specification the values do not take
(``{commit:d}``; ``{line:d}``, since a created need's line is text), or one that formats the line as a number and as
text differently (``{line:03}``, which a need's link and a reference's would disagree on) -- is warned about when the
configuration is
read, for every project that sets one, whether or not :ref:`set_remote_url` is on: one ``codelinks.remote_url_pattern``
warning per unknown placeholder, naming the project and the placeholder, or one naming the pattern and the error.
Such a project's remote links are left out: its needs get no remote URL, and its references fall back to the local
URL when :ref:`set_local_url` is on, as without a commit (but not when ``local_url_field`` shares the remote field's
name: see ``local_url_field``). ``codelinks analyse`` warns the same way and writes the
project's records with ``remote_url`` ``null``.

.. code-block:: toml

   [codelinks.projects.my_project]
   remote_url_pattern = "https://github.com/user/repo/blob/{commit}/{path}#L{line}"

The pattern links to one repository, the one the project's ``src_dir`` is in. A file of another repository nested below
``src_dir``, such as a submodule, gets no remote link from it, with one ``codelinks.nested_repository`` warning:
:ref:`nested_repositories` says how to link it.

**Common patterns:**

- **GitHub:** ``https://github.com/user/repo/blob/{commit}/{path}#L{line}``
- **GitLab:** ``https://gitlab.com/user/repo/-/blob/{commit}/{path}#L{line}``
- **Bitbucket:** ``https://bitbucket.org/user/repo/src/{commit}/{path}#lines-{line}``

A pattern containing ``,`` or ``;`` -- gitweb's ``?p=repo.git;a=blob;f={path};hb={commit}``, for one -- is not supported for rendering: Sphinx-Needs splits a string-linked value on those characters, so the link would render as several broken ones. The build warns about such a pattern (``codelinks.remote_url_pattern``, which ``suppress_warnings`` can silence); ``needs.json`` still holds the whole URL.

Each need a ``src-trace`` directive creates holds, in :ref:`remote_url_field <set_remote_url>`, its own project's pattern filled in for its marker -- a full URL, which is also the value in ``needs.json``.

.. note:: This option integrates with :external+needs:ref:`need_string_links<needs_string_links>` to automatically generate clickable links in the documentation: the field's link points at the URL, and is named by the part after the commit (``src/main.cpp#L3``), or by the whole URL when the pattern has no commit in its path.

.. _`remote_url_in_analyse`:

The ``remote_url`` of ``codelinks analyse``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Each record ``codelinks analyse`` writes to ``marked_content.json`` has a ``remote_url``:

- With :ref:`set_remote_url` on and a ``remote_url_pattern`` for the project, it is that pattern filled in for the
  record's line, exactly as the Sphinx build fills it, for any host; ``null`` outside a git repository, in one
  without a commit or whose commit cannot be read (see :ref:`git_root`), and for a pattern that cannot be filled (see
  :ref:`remote_url_pattern <remote_url_pattern>`), which derives no link from the remote either.
  A file of another repository nested below ``src_dir`` has ``null`` too (see :ref:`nested_repositories`).
- Otherwise it is derived from the URL of the ``origin`` remote of the repository the file is in, which may be one
  nested below ``src_dir`` (:ref:`nested_repositories`) -- unless the project's
  ``remote_url_pattern`` cannot be filled, which leaves its links out (``null``) with remote URLs off too --, for these
  hosts only (in any letter case), each link pointing at the remote's own host:

  - **GitHub:** ``github.com`` -- ``https://github.com/<owner>/<repo>/blob/<commit>/<path>#L<line>``;
  - **GitLab:** ``gitlab.com``, and a self-hosted GitLab whose host name's first label is ``gitlab``
    (``gitlab.example.com``; the port of an ``https`` remote is kept unless it is ``443``, an ``ssh`` or ``git``
    one's is not) -- ``https://<host>/<group>/<subgroups>/<repo>/-/blob/<commit>/<path>#L<line>``.

  The remote URL has to be an ``https``, ``ssh`` (``ssh://``, ``git+ssh://``, ``ssh+git://`` or ``user@host:path``) or
  ``git://`` URL whose path is the owner (or group) and the repository; its scheme, host and port are read in any
  letter case. No link is derived from a remote with any other scheme -- ``http://``, with or without user information
  in it, among them --, a github.com remote that names a port (other than an ``https`` remote's ``443``), a port that
  is not a number from 0 to 65535, a ``host:path`` remote that names no user, a path whose owner, group or repository
  name holds a character other than letters, digits, ``.``, ``_``, ``-`` and ``~``, a ``user@host:path`` remote whose
  path starts with digits the URL parser takes for a port (``git@gitlab.com:12345/r.git``), or a URL whose host cannot
  be read at all (``https://[gitlab.example.com]/...``): for those, ``remote_url`` is ``null`` and the analysis warns
  once per project (``codelinks.git_host``) that the remote URL's form is not one a link is derived from, naming the
  host where it can. No part of the remote URL's user information -- a user name or a token,
  ``https://oauth2:<token>@host/...`` -- is ever written into ``remote_url`` or a warning: a link is formed from the
  host and the path alone.

  For any other host -- Bitbucket, Azure DevOps (``dev.azure.com``, ``*.visualstudio.com``, or a ``/_git/`` path on
  any host but github.com and gitlab.com), a GitLab whose host name's first label is not ``gitlab``, any other
  server -- no link is derived either: ``remote_url`` is ``null``, and the analysis warns once per project
  (``codelinks.git_host``), naming the host.

  Without a commit, or outside a git repository, ``remote_url`` is ``null``.

To link any of those, where it is the project's own repository, turn :ref:`set_remote_url` on and write the project a
``remote_url_pattern`` for its host: the web address of one line of one file at one commit, with ``{commit}``,
``{path}`` (the file's path from the repository root, POSIX) and ``{line}`` where the commit, the path and the line
number go. ``set_remote_url`` is one switch for all projects, and a Sphinx build then asks each of them for a pattern.
For a repository nested below ``src_dir`` the warning is one per repository and names its directory. The pattern for
another repository belongs to a project of its own (:ref:`nested_repositories`), as this project's gives its files no
link; a linked work tree of the project's own repository is linked by this project's.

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

Discovery never descends into a ``.git`` directory -- the repository's own, when ``src_dir`` is at or above its root,
or a nested repository's --, whatever ``gitignore``, ``include`` and ``exclude`` say: git never counts one as part of
its work tree. So a file git keeps there is not traced, and one this user may not read stops nothing (the git reading
warns about it once, see :ref:`git_root`). One case still stops discovery: a ``.git`` file that cannot be read (a
linked worktree's or a submodule's) above ``src_dir``, that is for a ``src_dir`` below that work tree's root, while
``gitignore`` is on (the ignore rules are looked up through it).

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
   - Every other ``comment_type`` (``cpp``, ``python``, ``rust``, ``go``, ``yaml``, ``jsonc``, ``bash``, ``powershell``, ``vhdl``, ``swift``, ``cs`` (or ``csharp``), ...) defaults ``exclude`` to ``[]`` — no default exclusion at all.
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
**Supported values:** ``"cpp"``, ``"python"``, ``"cs"``, ``"ts"``, ``"yaml"``, ``"rust"``, ``"go"``, ``"jsonc"``, ``"bash"``, ``"powershell"``, ``"vhdl"``, ``"swift"``; and ``"csharp"``, the same as ``"cs"``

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
     - ``"cs"`` or ``"csharp"``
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

``"csharp"`` is how ubCode spells C#: a ``ubproject.toml`` that uses it is read by both tools, with the same result
as ``"cs"``. Any other spelling (``"c#"``, ``"CS"``) is refused.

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

When set to ``false``, all ignore files are disregarded and every matching file is processed (a ``.git`` directory
is still never walked, see ``src_dir``).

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
**Default:** ``True``

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   get_need_id_refs = true

.. _`get_oneline_needs`:

get_oneline_needs
^^^^^^^^^^^^^^^^^

Enables the extraction of one-line needs directly from source code comments. When enabled, **SourceAnalyse** will parse comments for simplified :ref:`one-line patterns <oneline>` that represent needs, allowing them to be processed without requiring full RST syntax.

One-line needs are read unless the project sets ``get_oneline_needs = false``. That value, in :file:`ubproject.toml` or in :file:`conf.py`, counts everywhere the project is read: ``codelinks analyse``, a build's ``src-trace`` directives, and the scan of a project no directive traces. With it

- no one-line need is read, and none of the :ref:`one-line parser's warnings <oneline_invalid>` (``codelinks.oneline``) is given, nor any other warning about a one-line marker (``codelinks.duplicate_need``, ``codelinks.marker_above_conditional``);
- multi-line needs and ``@need-ids:`` references are read as before;
- the rules of :ref:`oneline_comment_style` are not checked (the required fields, a field named twice, the order of defaults, the type of a value), while an unknown key in that table, or a value the style cannot be built from (``needs_fields = "x"``), is still an error;
- its start and end sequences are no markers of the project, so a reference marker or a multi-line word may be the same text.

Set it in a project that traces its documentation comments by reference markers alone: with the default start sequence ``@``, a line such as ``@param a, b`` can otherwise be read as a one-line need, or warned about.

A project that reads none of the three (``get_need_id_refs`` and ``get_oneline_needs`` ``false``, ``get_multiline_needs`` not set) traces nothing, without a warning: ``codelinks analyse``, and a build with a ``src-trace`` directive for it, count ``0 markers``.

In the Python API, a ``SourceAnalyseConfig()`` built directly has one-line needs off unless ``get_oneline_needs=True`` is passed, and its ``check_fields_configuration()`` then reports no clash with a one-line sequence.

**Type:** ``bool``
**Default:** ``True``

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   get_oneline_needs = false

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

.. _`git_root`:

git_root
^^^^^^^^

Specifies an explicit path to the Git repository root directory. This option is particularly useful in environments where the standard Git root auto-detection fails, such as:

- **Bazel builds**: Where the execution path differs from the standard repository layout
- **Deeply nested configurations**: Where ``conf.py`` is located in a deep subdirectory far from the repository root
- **Custom build systems**: Where the working directory is different from the source repository

When not set, **Sphinx-CodeLinks** takes the nearest directory holding a ``.git`` directory, or a ``.git`` file naming
one, starting at ``src_dir`` itself and going up. A ``src_dir`` that is the root of a work tree inside another
repository's -- a submodule, a nested repository, a linked worktree placed inside the main checkout -- so links with
that work tree's own commit and paths relative to it, not the enclosing repository's. The setting and this search
name the repository ``src_dir`` is in; a file in a repository nested below ``src_dir`` is linked to that one, see
:ref:`nested_repositories`.

The commit is read from the files of the git directory -- ``HEAD``, the ref it names or ``packed-refs``, and a
worktree's ``commondir`` -- never by running ``git``. A file that is there and cannot be read (one the user running the
build may not read, a directory where a file belongs, a directory that cannot be searched) is one warning for the
project, naming the file and the error: ``codelinks.git_head`` for the git directory, a ``.git`` file, ``commondir``
and ``HEAD``, ``codelinks.git_ref`` for the ref. The project then gets no remote links, and its references fall back
to the local URL when :ref:`set_local_url` is on (unless ``local_url_field`` shares the remote field's name: see
``local_url_field``). That warning, and ``git root is not found`` when no repository is
above ``src_dir``, is made once per project in a Sphinx build, however many ``src-trace`` directives trace it (under
``-j N``, once per reading process that analyses it), and once per project by ``codelinks analyse``. An unreadable
``config`` alone is warned about (``codelinks.git_config``) and the links are still written, since they need only the
commit.

It must be ``src_dir`` or a directory above it, since the project's source paths are relative to it;
otherwise it is ignored with a ``codelinks.git_root`` warning and the repository root is
detected from ``src_dir``, as when it is not set.

**Type:** ``str`` (path)
**Default:** Not set (auto-detection)

.. code-block:: toml

   [codelinks.projects.my_project.analyse]
   git_root = "/absolute/path/to/repo"

.. note:: When ``git_root`` is explicitly set (and contains ``src_dir``), **Sphinx-CodeLinks** will use this path directly for the repository ``src_dir`` is in, without attempting auto-detection. Ensure the path points to a valid Git repository containing a ``.git`` directory. A repository nested below ``src_dir`` is still its own (see :ref:`nested_repositories`).

.. _`nested_repositories`:

Repositories nested below ``src_dir``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A git submodule, a clone placed inside the checkout, or a linked work tree (``git worktree add``) below ``src_dir`` is a
repository of its own, with its own commit. The remote link of a traced file names the repository the file is in:

- **Which repository that is.** The nearest directory at or above the file's own, below ``src_dir``, that git takes for
  the root of one, so in a submodule of a submodule the inner one. It holds a ``.git`` file, or a ``.git`` directory that
  passes git's own test: a ``HEAD`` that names a ref (``refs/...``) or a commit, and the directories ``objects`` and
  ``refs``, looked for in the common directory where a ``commondir`` file names one. Any other ``.git`` directory, an
  empty one for example, is walked past, as git does, and the files keep the links of the repository around it. A part
  that is there and cannot be looked at or read counts as there, since git may accept it when another user runs it. A
  file reached through a symbolic link is where the link points. :ref:`git_root <git_root>` says which repository
  ``src_dir`` itself is in, and changes nothing for one nested below it. The search for that one, at ``src_dir`` and
  above, differs: it stops at any ``.git`` directory, and goes on past a ``.git`` file that names no directory.
- **A link from** :ref:`remote_url_pattern <remote_url_pattern>`. The pattern links to the commits of one repository, the
  project's own. A file of another repository nested below ``src_dir`` gets no remote link from it: its needs have no
  remote URL, its references fall back to the local URL when :ref:`set_local_url` is on (unless ``local_url_field``
  shares the remote field's name), and ``codelinks analyse`` writes ``null``. A second clone of the same remote counts as
  another repository, since its commit is its own. A linked work tree of the project's own repository does not: its files
  are linked, with the work tree's commit and their path in it.
- **A link derived from the remote** (:ref:`remote_url_in_analyse`). It is formed from the nested repository's own
  ``origin``, its commit, and the file's path from its root.
- **A nested repository without a commit**, or whose commit cannot be read (a ``.git`` file that is no git file or names
  no git directory, an unreadable ``HEAD``, a text that is no commit), gives its files no remote link of either kind, never the
  enclosing repository's. The project's other files keep theirs.

Each nested repository whose files lose a link is one warning for the project, however many files and directives there
are (under ``-j N``, once per reading process that analyses it). The warning names the repository's directory and says
why: ``codelinks.git_head`` or ``codelinks.git_ref`` for one that gives no commit, else ``codelinks.nested_repository``
for one whose commits the pattern does not link to. Where ``codelinks analyse`` derives the link from the remote, it is
``codelinks.git_remote`` or ``codelinks.git_config`` for one without a remote URL, and ``codelinks.git_host`` for one
whose remote is of a host, or a form, no link is derived for. Nothing is said about a nested repository no marker is
found in, and a build says nothing while remote links are off, or for a project for which no git root is found
(``codelinks.git_root``).

An incremental build keeps the links of the files it does not analyse again: after a directory became a repository,
stopped being one or was repaired, build once with ``-E``.

**To link the files of a nested repository**, trace it as a project of its own, with its own ``remote_url_pattern``, and
exclude it, and any symbolic link into it, from the project around it. For a submodule at ``vendor/lib``, with this file in ``docs/``:

.. code-block:: toml

   [codelinks]
   set_remote_url = true

   [codelinks.projects.firmware]
   remote_url_pattern = "https://github.com/acme/fw/blob/{commit}/{path}#L{line}"

   [codelinks.projects.firmware.source_discover]
   src_dir = ".."
   exclude = ["vendor/lib/**"]
   comment_type = "cpp"

   [codelinks.projects.lib]
   remote_url_pattern = "https://github.com/acme/lib/blob/{commit}/{path}#L{line}"

   [codelinks.projects.lib.source_discover]
   src_dir = "../vendor/lib"
   comment_type = "cpp"

The patterns of ``exclude`` are relative to the project's own ``src_dir``, while ``src_dir`` is relative to the
configuration file; the absolute path the warning prints excludes nothing. With local URLs on, excluding the directory
also saves the output a second copy and page of its files, made for the project that has no remote link for them.

One-line and multi-line needs are created by a directive, so the new project needs a ``src-trace`` of its own
(``:project: lib``); references are attached without one.

**To leave them without a link**, silence that warning alone, in :file:`conf.py`:

.. code-block:: python

   suppress_warnings = ["codelinks.nested_repository"]

A nested repository that gives no commit still warns, with its own code.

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
  How a marker is found on a line is described in :ref:`need_id_refs_matching`.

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

When ``get_multiline_needs`` is on, both words take part in the check that no two markers of a project are the same (as the ``@need-ids:`` markers do, and the one-line style's sequences while one-line needs are on); with it off they are no markers of the project, and a ``@need`` reference marker, say, stays valid. The check is for equality: the default one-line start ``@`` is a prefix of ``@need``, and what keeps the two apart is that :ref:`a block's lines are never read as one-line needs <multiline_needs>`.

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
- ``std`` (``str``) - The standard of a file read on the fallback path (``c++17``,
  ``c++20``, ``gnu++17``, ``c11``). **Default:** ``"c++17"``. A C++ standard (``c++…``,
  ``gnu++…``) is the one a file read as C++ is read with, and each file is read in the
  language its suffix names: a ``.c`` file as C with ``c_std``, a ``.h`` header in
  ``header_language``. A C standard (any other value: ``c17``, ``gnu11``) reads every file
  on the fallback path as C with it, a ``.cpp`` file included, and ``c_std`` and
  ``header_language`` then change nothing. A file a ``compile_commands.json`` entry lists,
  and a header an entry includes, is read with the entry's own ``-x`` and ``-std``
  instead; see :ref:`preprocessor_language`.
- ``c_std`` (``str``) - The C standard (``c17``, ``c11``, ``gnu99``) a file on the
  fallback path is read with when it is read as C beside a C++ ``std``: a ``.c`` file,
  and a header when ``header_language`` is ``"c"``. **Default:** ``"c17"``. Like ``std``,
  it is passed as ``-std=`` as written (``""`` is not unset).
- ``header_language`` (``str``) - ``"c"`` or ``"c++"``: the language of a file on the
  fallback path whose suffix names none, beside a C++ ``std`` -- a ``.h`` header, and a
  ``.ci`` or ``.ihl`` file. ``"c"`` reads it with ``c_std``, ``"c++"`` with ``std``.
  **Default:** ``"c++"``. A ``.hpp``, ``.hh``, ``.hxx`` or ``.H`` header is read as C++
  whatever it says; any other value is a configuration error.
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
- ``sysroot`` (``str``) - The system root of the cross toolchain the build uses, where
  its C library's headers are (the output of ``arm-none-eabi-gcc -print-sysroot``; on
  Debian and Ubuntu that prints an empty line, and the directory is
  ``/usr/lib/arm-none-eabi``).
  Relative paths resolve against the TOML config file. It is passed as ``--sysroot`` to
  every parse read for a target other than the machine the analysis runs on (an entry's
  ``--target`` or compiler's name, or ``target`` for a file no entry applies to and a
  header no entry includes), unless the file's ``compile_commands.json`` entry names its
  own system headers (``--sysroot``, ``-nostdinc``, ``--no-standard-includes``,
  ``-nostdlibinc``, and ``-isysroot`` unless libclang reads the setting's sysroot beside
  it for the target, which it does for ``arm-none-eabi``, ``aarch64-none-elf``,
  ``riscv64-unknown-elf``, GNU and musl Linux, MinGW and FreeBSD, and does not for macOS, iOS,
  Cygwin or generic ELF, nor for a target it cannot answer for); an entry's ``-isystem``
  directories are still searched first, and its ``-isysroot`` still places its
  ``=``-prefixed directories. One sysroot serves every cross target of a project. It gives the
  C library's headers; for a bare-metal target, a GNU toolchain's C++ standard headers
  (``<vector>``, ``<cstdint>``) are still not found (not in full when the entry passes
  ``-stdlib=libstdc++``), and an ``#if`` on what they define is read as without them. A directory that does not exist is passed all the same, with no
  warning. If omitted or empty (``""``), an entry of a bare-metal GNU toolchain
  (``arm-none-eabi-gcc``, ``-g++``, ``-c++`` or ``-cpp``; not a ``clang`` driver) whose
  compiler is named with a directory, never through ``PATH``, with nothing but
  ``ccache``, ``sccache`` or ``distcc`` before it, and no word after it, each judged on
  its own, also as another option's value, selecting other headers (no word starting
  with ``-specs``, ``-B``, ``-iwithprefix`` or ``-no-canonical-prefixes``, no response
  file, ``@file``, and no long option outside ``--std``, ``--param``, ``--coverage``,
  ``--pedantic``, ``--pedantic-errors``, ``--sysroot`` and ``--target``; a
  ``--specs=NAME`` or ``-specs=NAME`` word counts only for an Arm EABI toolchain and when
  its spec file ships with the toolchain and changes no header but in ``nano.specs``'
  way), whose target comes from the compiler's name (not
  from the entry's own ``--target``), is one the loaded libclang reads as bare metal
  (``arm-none-eabi``, ``riscv64-unknown-elf``; not ``x86_64-elf`` or ``msp430-elf``) and
  is not the machine itself, and that names no system headers of its own (``--sysroot``,
  ``-nostdinc``), is given
  the C library beside its compiler: ``<bin>/../<triple>`` (Arm's GNU toolchain) or
  ``<bin>/../lib/<triple>`` (Debian, Ubuntu), the first that holds ``include/stdio.h``;
  run with ``-v`` to see each one derived, and set ``sysroot`` to override it; see
  :ref:`preprocessor_sysroot_derived`. Any other such parse finds no C library for a
  bare-metal target and, on a Linux machine, the machine's own ``/usr/include``
  for a Linux one (``aarch64-linux-gnu``), the wrong C library, of which a header can
  then be missing too (``<bits/libc-header-start.h>`` on an x86-64 Ubuntu machine); a
  Linux cross or MinGW toolchain is not derived for; see :ref:`preprocessor_sysroot`.
