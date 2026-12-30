Integration with Sphinx
=======================

.. page-summary::

   How sphinx-mounts hooks into Sphinx's build -- its event handlers, the project subclass,
   what it keeps in the environment cache, how a mounted file's docname is derived -- and
   the Python API an extension uses to ask which mount provided a document.

This page goes a layer below :doc:`usage` and documents how
sphinx-mounts plugs into Sphinx's build pipeline, how docnames are
derived from mount configuration, and the discipline mounted source
trees should follow to stay reusable.

Event handlers
--------------

The extension registers these event handlers in ``setup()``, beside
the variant reader's. Sphinx
event priority is "lower number runs earlier"; the default is 500.

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Event
     - Priority
     - Purpose
   * - ``config-inited``
     - 400
     - ``_on_load_toml`` resolves ``sources_from_toml`` against ``confdir``
       and replaces ``config.mounts`` with the array parsed from the TOML
       (paths anchored to the TOML's own directory). Runs before
       validation so the validator sees the final list.
   * - ``config-inited``
     - 500
     - ``_on_config_inited`` runs ``parse_mounts`` on ``config.mounts``,
       resolves relative paths against ``confdir`` (for legacy
       ``conf.py``-declared mounts) and caches the validated tuple of
       ``MountConfig`` instances on the application object. It validates
       *shape*, not existence: a path that resolves but is not on disk is
       not an error here, so a build whose upstream bundle has not been
       produced yet can still proceed. Existence is checked later, at
       ``discover()`` time, as a ``mounts.missing_path`` warning.
   * - ``builder-inited``
     - default
     - ``_on_builder_inited`` replaces ``app.project`` with a
       ``_MountAwareProject`` subclass that carries the parsed mount
       list. The build environment is repointed at the new project so
       the subsequent ``env.find_files`` → ``project.discover()`` call
       runs through it.
   * - ``env-get-outdated``
     - default
     - ``_on_env_get_outdated`` reports an ``attach_to`` document as
       outdated when the set of entries its mount would wire differs from
       the signature the previous build left on the environment. Without
       it, ``_on_doctree_read`` below never gets a chance to fix wiring
       that went stale because a *bundle* changed — the host doc's own
       mtime does not move. See :ref:`incremental-rebuilds`.
   * - ``doctree-read``
     - **400**
     - ``_on_doctree_read`` extends or creates a toctree in any host
       doc whose docname matches a mount's ``attach_to`` field. See
       :ref:`toctree-integration` for the full rules, and the note
       below for why the priority is non-default.
   * - ``env-check-consistency``
     - default
     - ``_on_check_consistency`` emits a warning if a mount's
       ``attach_to`` does not resolve to a real docname after every
       doc has been read.
   * - ``env-check-consistency``
     - default
     - ``_on_check_path_confinement`` resolves every dependency Sphinx
       recorded for each mounted doc and requires it to stay under that
       mount's bundle root, reacting as the mount's ``path_check`` says.
       This is the handler behind the whole feature; see
       :ref:`path-confinement` for what it can and cannot catch.
   * - ``html-page-context``
     - **100**
     - ``_on_html_page_context`` gives a mounted page the
       ``page_source_suffix`` and ``sourcename`` a host page at the same
       docname would have. See :ref:`logical-source-names`, which also says
       why it runs before the default priority.
   * - ``html-collect-pages``
     - default
     - ``_on_html_collect_pages`` names each mounted page by its logical
       file name in the search index before it is written, and adds no
       page. See :ref:`logical-source-names`.

.. _doctree-read-priority:

Why ``doctree-read`` runs at priority 400
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Sphinx ships an environment collector — ``TocTreeCollector`` — that
also subscribes to ``doctree-read``. Its
``process_doc(app, doctree)`` populates ``app.env.included`` from the
toctrees it finds in the doctree, and ``app.env.included`` is what
Sphinx's later ``check_consistency`` step uses to emit the
``toc.not_included`` warning ("document isn't included in any
toctree"). The collector runs at the default priority of 500.

If ``_on_doctree_read`` also ran at 500, listener order would be
decided by registration order: ``TocTreeCollector`` is connected
during Sphinx app initialisation (before extensions load), and our
extension's ``setup()`` runs later — so the collector would handle
each doctree *first* and our toctree mutation would land after
``env.included`` was already populated from the unmodified node. A
build run with ``sphinx-build -W`` would then flag every entry doc
``attach_to`` injected as not-included, even though the mutated
toctree node visibly contains it.

Registering at priority **400** places our handler ahead of every
default-priority listener. The collector sees the mutated toctree,
``env.included`` reflects every injected entry, and the consistency
check passes cleanly — even with warnings-as-errors. The fix is the
small reason ``attach_to`` works under ``-W`` and the
``tests/example/`` end-to-end test runs green.

The mount-aware project
-----------------------

:class:`sphinx.project.Project` is the in-memory model of "which
docnames exist and where do they live on disk". sphinx-mounts
subclasses it:

.. code-block:: python

   class _MountAwareProject(Project):
       def discover(self, exclude_paths=(), include_paths=("**",)):
           docs = super().discover(exclude_paths, include_paths)
           self._doc_roots = {}
           self._mount_entry_docnames = {}
           for index, mount in enumerate(self._mounts):
               if _enforce_strict_mount_at(Path(self.srcdir), mount, index):
                   self._mount_entry_docnames[index] = []
                   continue
               added = _attach_mount(self, mount, index)
               docs.update(added)
               self._mount_entry_docnames[index] = added
           return docs

After ``super().discover()`` populates docnames from the host
``srcdir``, every configured mount is walked and its files are
registered with **absolute** filesystem paths in the project's
``_docname_to_path`` dictionary.

Two side tables are rebuilt on the way, and both are rebuilt *from
scratch* on every call, which is why nothing from a previous build can
leak forward:

- ``_doc_roots`` maps each mounted docname to its bundle root, that
  mount's ``path_check`` mode, and a label naming the mount — everything
  :ref:`path-confinement` needs.
- ``_mount_entry_docnames`` records, per mount, the docnames it actually
  produced. The toctree wiring reads it to gate itself on what exists
  (a skipped mount must not inject a dangling reference), and the
  ``env-get-outdated`` handler compares it across builds.

The mount index is passed down so every warning can name the mount by its
position in the config list plus its source path, rather than leaving the
reader to count TOML blocks.

Neither table is carried in the environment pickle: ``__getstate__``
empties them, along with the parsed mount list, precisely because
``discover()`` recreates all three. See :ref:`env-and-caching`.

The absolute-path trick
~~~~~~~~~~~~~~~~~~~~~~~

Sphinx resolves a docname to a path with
``project.doc2path(docname, absolute=True)``, which internally
computes:

.. code-block:: python

   srcdir / self._docname_to_path[docname]

The relevant detail is :class:`pathlib.Path`'s ``__truediv__``
behaviour:

.. code-block:: pycon

   >>> from pathlib import Path
   >>> Path("/some/srcdir") / Path("/abs/external/file.rst")
   PosixPath('/abs/external/file.rst')

When the right operand is absolute, the left operand is *discarded*.
So storing an absolute external path in ``_docname_to_path`` causes
Sphinx to read from that external location transparently, without any
copy, symlink, or staging step. This single observation is the entire
mechanism that lets sphinx-mounts work without touching any other part
of Sphinx.

.. note::

   The extension intentionally writes to private (single-underscore)
   attributes on :class:`sphinx.project.Project` —
   ``_docname_to_path`` and ``_path_to_docname``. The use is gated to
   one module (``src/sphinx_mounts/mounter.py``) and is documented in
   code with a pointer at the upstream class. If Sphinx ever changes
   this contract, the breakage will be local.

.. _diagnostic-locations:

Diagnostic locations are absolute
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The absolute path in ``_docname_to_path`` has a payoff beyond reading
the file: every warning or error Sphinx emits for a mounted document
is **located at that absolute path**, with a line number — never at a
host-relative path or a bare docname. An editor's problem matcher, a
terminal's Ctrl+click, or a CI annotation can therefore jump straight
to the offending line in the *real* source file. A path relative to
the host ``srcdir`` would be useless to a tool that does not already
know ``srcdir`` — for instance an editor that has the bundle open on
its own.

The mechanism is entirely Sphinx's; sphinx-mounts adds nothing:

- For docutils / RST messages (a short title underline, a directive
  that cannot read its ``:file:``), the location is taken from the
  parsed node's ``source``, which Sphinx sets to ``doc2path(docname)``
  — the stored absolute path. ``sphinx.util.logging.get_node_location``
  formats it with ``os.path.abspath``.
- For reference messages (a ``:doc:`` to a missing document), the
  location is a ``(docname, line)`` pair that Sphinx resolves through
  ``env.doc2path(docname)`` — again the stored absolute path.

Because the path comes from Sphinx core and not from any individual
directive, the behaviour is uniform across docutils-native directives
(``include``, ``csv-table``, ``raw``), Sphinx core (``image``,
``figure``, ``literalinclude``, cross-references), a Sphinx-bundled
extension (``sphinx.ext.graphviz``), and third-party extensions
(``sphinxcontrib.plantuml``, ``sphinxcontrib.mermaid``). Every one of
these is exercised in ``tests/test_warning_locations.py``.

.. note::

   One nuance: the location *prefix* of every message is absolute, but
   the asset path printed inside the *body* of an "image file not
   readable" / "download file not readable" message is rendered
   relative to ``srcdir`` (e.g. ``../bundle/missing.png``). That is a
   stock display choice in Sphinx's asset collector, not something the
   mount controls — the location prefix that tooling jumps to is still
   the absolute path of the referencing document.

.. _logical-source-names:

Source names and edit links are logical
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Reading a file is not the only thing Sphinx does with
``doc2path(docname, base=False)``: the HTML builder also slices it by the
docname's length to get the page's source suffix, and the search index
records it as the page's file name. Both assume a path relative to
``srcdir``, which a mounted page does not have. So for a mounted page the
extension replaces what those consumers see with the **logical** name, the
docname plus the source suffix its file matched:

- ``page_source_suffix`` and ``sourcename`` in the page context, computed
  as Sphinx computes them for a host page, honouring ``html_copy_source``
  and ``html_sourcelink_suffix``. The "show source" copy is therefore
  ``_sources/<mount_at>/<page><suffix>.txt``, beside the host's own;
- the file name in ``searchindex.js``, which used to publish the build
  machine's absolute path.

This runs in an ``html-page-context`` handler at priority 100, before themes
that read the suffix in their own handler at the default priority (the
pydata and book themes build their edit button there); a theme reading it in
its template sees it either way. The ``html``, ``dirhtml`` and serialising
(``json``, ``pickle``) builders are covered; ``singlehtml`` has no per-page
source name.

**An edit link points at the logical location.** A theme's "edit this page"
button joins its repository settings to ``pagename + page_source_suffix``, so
a mounted page links to ``<doc_path>/<mount_at>/<page><suffix>`` in the
host's repository. That file exists there only when the bundle physically
sits at ``<srcdir>/<mount_at>`` -- which a mounted bundle usually does not,
since reading it from elsewhere is the point. Where the bundle lives
elsewhere (a build-output directory, another repository), hide the button for
those pages or point it somewhere else with your theme's own options.

Physical consumers are unaffected: the stored path stays absolute, so images,
``literalinclude`` and every other file reference in a mounted page still
resolve next to the real file, and diagnostics still name it
(:ref:`diagnostic-locations`).

.. _env-and-caching:

What ends up in the environment cache
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

There are **two** places this extension touches Sphinx internals, and the
second is easy to miss. The first is the documented one above:
``Project._docname_to_path`` / ``_path_to_docname``. The second is
``environment.pickle``.

``BuildEnvironment.__getstate__`` clears only its own unpickleable fields,
so ``env.project`` is serialised — and for a project with mounts that is a
``_MountAwareProject``, this extension's own subclass. Two consequences:

- **The class reference is in the cache**, so restoring a
  ``.doctrees`` directory imports it by name. ``setup()`` therefore
  declares an ``env_version``; Sphinx folds every extension's value into
  what it compares when deciding whether a cache is current, so a change
  to what this extension stores invalidates stale caches instead of being
  restored into a shape their writer never produced.
- **Nothing else of the mount state is stored.** ``__getstate__`` empties
  the parsed mount list, ``_doc_roots`` and ``_mount_entry_docnames``,
  because ``discover()`` rebuilds all three on every build. Restoring them
  would only add cache weight and pin the private layout of the config
  dataclasses.

The one thing that *is* deliberately persisted is the toctree-wiring
signature the ``env-get-outdated`` handler compares across builds — a
small mapping of mount index to wired docnames. It has to survive between
builds; that is the whole point of it. See :ref:`incremental-rebuilds`.

Dropping ``sphinx_mounts`` from ``extensions`` is safe: the missing
``env_version`` changes the comparison, Sphinx reports the environment as
not current and starts a fresh one.

.. _docname-mapping:

Docname mapping
---------------

A *docname* is the canonical identifier Sphinx uses for a document.
It is a forward-slash-separated path **without** the source suffix.
``mount_at`` is the prefix the mount contributes; the docname tail
depends on the mount mode.

Directory mode
~~~~~~~~~~~~~~

For each file under ``dir`` whose extension matches the project's
``source_suffix``:

.. code-block:: text

   docname_tail = relative_path_under_dir (POSIX-style)
                  with the matched suffix stripped
   docname      = f"{mount_at}/{docname_tail}"

Worked examples, assuming ``mount_at = "_generated/api-foo"`` and a
project whose ``source_suffix`` is ``{".rst": ..., ".md": ...}``:

.. list-table::
   :header-rows: 1
   :widths: 50 50

   * - Source file (under ``dir``)
     - Resulting docname
   * - ``index.rst``
     - ``_generated/api-foo/index``
   * - ``intro.rst``
     - ``_generated/api-foo/intro``
   * - ``sub/details.rst``
     - ``_generated/api-foo/sub/details``
   * - ``guides/v2/migration.md``
     - ``_generated/api-foo/guides/v2/migration``
   * - ``unknown_extension.txt``
     - *(skipped silently)*

Subdirectories under ``dir`` are preserved in the docname, so the
on-disk layout and the docname tree mirror each other.

File-list mode
~~~~~~~~~~~~~~

For each path in the ``files`` list:

.. code-block:: text

   docname_tail = basename(file) with the matched suffix stripped
   docname      = f"{mount_at}/{docname_tail}"

The file's parent directories are deliberately discarded — file-list
mode is for cherry-picking individual documents, and a flat namespace
under ``mount_at`` is what the user is asking for. Two files with the
same basename would collide on docname: the whole mount is then skipped
with a ``docname conflict`` warning, so the host project stays
untouched (see :ref:`warnings-and-errors`).

Worked examples, again with ``mount_at = "_generated/notes"``:

.. list-table::
   :header-rows: 1
   :widths: 50 50

   * - Listed file
     - Resulting docname
   * - ``/abs/path/release-notes/2026-q1.md``
     - ``_generated/notes/2026-q1``
   * - ``/abs/path/release-notes/q1/recap.md``
     - ``_generated/notes/recap``
   * - ``../another/dir/intro.rst``
     - ``_generated/notes/intro``

With :ref:`files_root <files-root>` set, the parent directories below it
are kept instead:

.. code-block:: text

   docname_tail = path of file relative to files_root (POSIX-style)
                  with the matched suffix stripped

so with ``files_root = "/abs/path/release-notes"`` the second example above
becomes ``_generated/notes/q1/recap``. The comparison and the tail use the
paths as listed, never a symlink's target.

Unlike directory mode, a listed file with an extension that does not
match ``source_suffix`` makes the **whole mount skipped with a
warning**, not silently ignored — the user asked for that file by name,
so a silent skip would be wrong (see :ref:`warnings-and-errors`).

Suffix handling
~~~~~~~~~~~~~~~

Suffix matching iterates whatever Sphinx has registered in
:confval:`sphinx:source_suffix`:

- ``.rst`` is the default.
- ``.md`` is registered when ``myst_parser`` is loaded; mounting
  Markdown bundles "just works" once the host enables the parser.
- Matching is a full-string suffix comparison, and the suffix removed is
  the **first** registered entry the filename ends with — in registration
  order, not the longest match. This is what Sphinx core does for the host
  ``srcdir``, so mounted and host files derive docnames identically, but
  it means overlapping suffixes are order-sensitive: with
  ``source_suffix`` ordered ``.rst``, ``.txt``, ``.rst.txt``, the file
  ``a.rst.txt`` yields the docname tail ``a.rst``, because ``.txt``
  matched first. Register longer suffixes before the shorter ones they
  end with. See :ref:`docname-derivation`.
- Two files in one mount that differ *only* in registered suffix — say
  ``index.rst`` beside ``index.md`` — land on the same docname. That is a
  ``docname conflict`` and the whole mount is skipped, as with any other
  collision.
- Any parser extension a project plugs in is honoured the same way.
  See :ref:`source-formats`.

Cross-document references
-------------------------

Inside the mount
~~~~~~~~~~~~~~~~

Once a file is mounted, its docname is indistinguishable from any
other docname in the project. ``:doc:`` and ``:ref:`` work as usual.
Within a bundle, the recommended form is **relative** docname
references:

.. code-block:: rst

   See the :doc:`details` page for the calling convention.

When this directive lives in ``intro.rst`` inside the bundle, the
unqualified ``details`` resolves to the sibling ``details`` docname
in the same directory — independently of the ``mount_at`` prefix
the host project happens to use.

From the host into the mount
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The host project references mounted docs by their full docname
(``mount_at`` prefix + tail). This is what a ``toctree`` entry, an
explicit ``:doc:`` link, or an ``attach_to`` injection produces:

.. code-block:: rst

   .. toctree::

      _generated/api-foo/index

   The :doc:`_generated/api-foo/details` page shows the parameters.

.. _anti-pattern-back-references:

Anti-pattern: mounted sources linking back to the host
------------------------------------------------------

A mounted document **can** reference host project docnames or labels.
Sphinx will resolve those references the same way it resolves any
others, because by the time resolution runs there is only one docname
space. **You should not do this.**

A bundle that references back into the host project becomes coupled
to that host:

- **Circular dependency.** The host depends on the bundle for content;
  the bundle now depends on the host's structure for its own
  cross-references to resolve. Any time either side moves a doc or
  renames a label, the other side breaks.
- **Non-portable bundles.** A bundle that mentions
  ``:doc:`/guides/installation``` works in one host project and 404s
  in every other. The bundle has effectively become host-specific
  documentation that happens to live in another tree.
- **Maintenance noise.** The bundle author can no longer review their
  own RST in isolation; they need to know what every host that
  consumes the bundle calls its own docs.
- **IDE confusion.** Tools that resolve cross-references against the
  ``ubproject.toml`` of whichever project is open will succeed in one
  workspace and fail in another, even though the source on disk is
  identical.

The correct mental model is **strictly one-way** linking:

.. code-block:: text

      ┌──────────────────────────┐
      │       host project       │
      │   (index.rst, guides/,   │
      │    toctrees, refs)       │
      └────────────┬─────────────┘
                   │  links DOWN
                   ▼
      ┌──────────────────────────┐
      │   mounted source tree    │
      │  (self-contained, only   │
      │  uses relative :doc:/    │
      │  :ref: within itself)    │
      └──────────────────────────┘

Treat the bundle as a *library* of documentation:

- A library publishes its API docs as a stand-alone artefact.
- Consumers (host projects) link to that library's docs.
- The library never references the consumer back.

Concretely, when authoring a mounted bundle:

- Use only **relative** ``:doc:`` references that stay inside the
  bundle.
- Use only ``:ref:`` labels defined inside the bundle.
- Do not include ``..`` segments or anchored docnames that walk out
  of the bundle's directory.
- Do not rely on substitutions, ``:rst-prolog:``, ``:rst-epilog:``,
  or other implicit context provided by the host's ``conf.py``.

The payoff is that the bundle can be:

- Developed and tested in isolation (e.g. with its own minimal
  ``conf.py``).
- Reused unchanged across multiple host projects.
- Versioned independently of any single host.
- Rendered by the host's IDE / language server consistently with the
  full build, because nothing in the bundle depends on host-specific
  context.

sphinx-mounts does not yet enforce these constraints with a linter;
following them is part of the same :ref:`bundle discipline
<file-discovery>` the extension expects.

.. _python-api:

Python API
----------

An extension or a build integration sometimes has to know which mount provided a
document — to tag each page with the bundle it came from, or to tell mounted pages
from the host's own. Two functions answer that, and a third says which directories a
mounted page is confined to, so an integration does not have to
read this extension's private state, which can change in any release:

.. code-block:: python

   from sphinx_mounts import mount_index, mounted_docnames

   def tag_pages(app, env):
       for index, docnames in mounted_docnames(env).items():
           for docname in docnames:
               ...  # docname came from the mount at position `index`
       return []

   def setup(app):
       app.connect("env-updated", tag_pages)

A mount is named by its **index**: its position in the mounts array as the build
read it (``[[source.mounts]]``, or ``mounts`` in ``conf.py``), the same ``N`` every
``mounts[N]`` warning names. An integration that writes that array keeps its own
list in the same order and indexes into it.

.. py:function:: sphinx_mounts.mounted_docnames(source)

   The docnames each mount provided to the current build, as a read-only mapping
   from mount index to a tuple of docnames.

   Every mount has an entry, in array order. A mount that provided nothing maps
   to an empty tuple: one :ref:`gated off <mount-gating>` by its ``if``, one
   skipped as a whole (an absent root, a docname conflict, and the other
   whole-mount skips under :ref:`warnings-and-errors`), and one whose tree holds
   no source file. A mount's docnames are in its enumeration order: sorted by
   path in directory mode, the order of ``files`` in file-list mode. A project
   that declares no mounts gives an empty mapping.

   :param source: the :class:`~sphinx.application.Sphinx` application, or its
      :class:`~sphinx.environment.BuildEnvironment`; both answer the same.

.. py:function:: sphinx_mounts.mount_index(source, docname)

   The index of the mount that provided ``docname`` to the current build, or
   ``None`` for a page of the host source directory, a docname the build does
   not have, and a page of a gated-off mount.

   :param source: the application, or its build environment.
   :param docname: any docname.

.. py:function:: sphinx_mounts.api.document_roots(source, docname)

   The directories the mount that provided ``docname`` is confined to: the root set
   ``path_check`` compares each reference with (:ref:`path-check-allow`), whatever the
   mount's ``path_check`` is. For an extension that has to say whether a file a page names
   belongs to the page's bundle.

   Gives ``None`` for a page of the host source directory, a docname the build does not
   have, and a page of a gated-off mount; else a frozen value with three tuples of
   absolute paths:

   ``roots``
      ``dir``; or ``files_root``, when it is set, and the directory of each listed file.
   ``allowed_files``, ``allowed_folders``
      The files and the folders the mount's ``path_check_allow`` names.

   The paths are as declared: ``..`` collapsed and symlinks kept, spelled as the page's own
   path (``env.doc2path(docname)``) is. Resolve both sides to compare real locations, as
   ``path_check`` does; a bundle's own files that are symlinks out of it are not listed.

   **Provisional:** a later release may add a field, and will not change or remove one.

   :param source: the application, or its build environment.
   :param docname: any docname.

All three answer for the build in progress, on a fresh and an incremental build alike:
mounts are discovered when Sphinx looks for source files at the start of each
build's read phase, so the answer is current from the ``env-get-outdated`` event
onwards — ``env-before-read-docs``, ``doctree-read``, ``env-updated``,
``env-check-consistency`` and after the build. Earlier, at ``config-inited`` or
``builder-inited``, it is empty (or, in an application that builds more than once,
the previous build's).
