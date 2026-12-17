Bazel integration
=================

.. page-summary::

   How to mount the RST files a Bazel rule generates into ``bazel-bin`` into a Sphinx
   project with ``ubproject.toml``; build it hermetically, from a sandbox or from staged
   per-file links; mount exactly a target's sources with their tree; show a BUILD file;
   follow directory links; keep generated trees out of the host's walk; drive the mounts
   from an extension; troubleshoot each warning; and generate that file from the build
   system's own configuration.

This walk-through shows a Bazel workspace that emits RST files via a
``genrule`` and a Sphinx project that mounts the resulting
``bazel-bin/docs/`` directory — declaratively, via ``ubproject.toml``.

The Bazel workspace
-------------------

``MODULE.bazel``:

.. code-block:: python

   module(name = "my_docs", version = "0.0.0")

``BUILD.bazel``:

.. code-block:: python

   genrule(
       name = "gen_tutorial",
       outs = ["docs/tutorial.rst"],
       cmd = """cat > $@ <<'EOF'
   Tutorial
   --------

   Hello from Bazel.
   EOF
   """,
   )

   filegroup(
       name = "generated_docs",
       srcs = [":gen_tutorial"],
       visibility = ["//visibility:public"],
   )

After ``bazel build //:generated_docs``, the file lives at
``<workspace>/bazel-bin/docs/tutorial.rst``.

The Sphinx project
------------------

The Sphinx project sits under ``<workspace>/sphinx_project/`` and ships
two files: a minimal ``conf.py`` and the declarative ``ubproject.toml``.

``conf.py``:

.. code-block:: python

   extensions = ["sphinx_mounts"]

``ubproject.toml``:

.. code-block:: toml

   # Relative to confdir (sphinx_project/), so ../bazel-bin/docs
   # resolves to <workspace>/bazel-bin/docs.
   [[source.mounts]]
   dir = "../bazel-bin/docs"
   mount_at = "_bazel"

``index.rst``:

.. code-block:: rst

   My docs
   =======

   .. toctree::

      _bazel/tutorial

Why this matters: an IDE plugin or build-system query tool can read the
same ``ubproject.toml`` to learn that ``_bazel/*`` lives under
``bazel-bin/docs/`` — without having to evaluate ``conf.py``.

Running the build
-----------------

.. code-block:: bash

   bazel build //:generated_docs
   sphinx-build -b html sphinx_project/ sphinx_project/_build/html

The Sphinx build reads ``bazel-bin/docs/tutorial.rst`` directly from the
Bazel output location. Nothing is copied into the Sphinx source tree.

Hermetic builds
---------------

For hermetic CI, point sphinx-mounts at a path that Bazel writes
deterministically — typically the ``bazel-bin`` symlink under the
workspace, or a path captured from ``$(bazel info bazel-bin)``. The
example test in ``tests/test_bazel.py`` uses a per-test
``--output_base`` to fully isolate Bazel state from the user's other
caches.

The ``bazel-bin`` / ``bazel-out`` symlinks Bazel maintains at the
workspace root are themselves portable: they sit at the same
*workspace-relative* path on every platform (Linux, macOS, Windows
under WSL or msys2), and the actual output directory they point to
is an implementation detail managed by Bazel. That means a relative
TOML entry such as ``dir = "../bazel-bin/docs"`` resolves to a
valid path on every developer machine and CI runner — and
:ref:`path-anchoring` ensures it stays anchored to the TOML's own
directory, so the file is genuinely **checked-in-able**. There is no
need to generate the TOML per-machine or per-OS; one
version-controlled ``ubproject.toml`` is enough.

When the mount *list itself* needs to be dynamic — assembled across
repositories, gated by Bazel ``select()`` choices, or emitted by a
configuration repo — pair sphinx-mounts with `needs-config-writer`_.
It can populate ``ubproject.toml`` with the ``[[source.mounts]]`` section
(among others) from Python-side configuration at build time. The
generated TOML is then the artefact sphinx-mounts and `ubCode`_ both
consume, exactly as if it had been hand-written. See `Generating
ubproject.toml from a build-system config`_ below for the full
pipeline shape.

.. _bazel-howto:

Tasks in a Bazel integration
----------------------------

The walk-through above is the smallest shape. A real integration -- several
bundles, generated trees under ``bazel-out``, a build that runs inside an
action's sandbox, an extension of your own computing the mounts -- meets the
tasks below. Each says what to write and what sphinx-mounts then does; the
configuration reference sections it links state the rules in full.

.. _bazel-generated-trees:

Mount a generated tree
~~~~~~~~~~~~~~~~~~~~~~

Point ``dir`` at the tree through the convenience link Bazel keeps at the
workspace root, written relative to the ``ubproject.toml``:

.. code-block:: toml

   [[source.mounts]]
   dir = "../bazel-bin/docs"           # a target of this workspace
   mount_at = "api"

   [[source.mounts]]
   dir = "../bazel-bin/external/my_dep/docs"   # a target of an external repository
   mount_at = "dep"

Outputs of a target in an external repository are under
``bazel-bin/external/<repository>/``, ``<repository>`` being its canonical
name. Every page is **recorded at the path you wrote**, through the link:
``../bazel-bin/docs/tutorial.rst``, not wherever ``bazel-bin`` points on
this machine (:ref:`path-anchoring`). So the paths Sphinx and Sphinx-Needs
report for a page, and the paths in sphinx-mounts' own messages, are the same
on every checkout. Switching ``bazel-bin`` to another build configuration
re-reads the pages behind it on the next build, even where the new files are
older than the last build (:ref:`incremental-rebuilds`).

A link that does not resolve -- the tree is not built yet, or ``bazel clean``
removed it -- is reported as ``mounts.missing_path`` and that mount is skipped
whole; the rest of the build goes on. Run ``bazel build`` first.

.. _bazel-staged-bundles:

Build inside a sandbox, from runfiles, or from a staged tree
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When ``sphinx-build`` runs as a Bazel action, or reads a runfiles tree, the
bundle's directory holds one symlink per declared file, each pointing into the
execroot or a cache. Write the mount as you see it from the action and leave
the links alone:

.. code-block:: toml

   [[source.mounts]]
   dir = "../components/motor/docs"   # inside the sandbox: a tree of per-file links
   mount_at = "motor"

A reference from such a page -- an ``image``, an ``include``, a
``literalinclude`` -- resolves into the other tree, yet
:ref:`path_check <path-confinement>` accepts it: a file that is the target of
one of the bundle's own file links is the bundle's own file, however the
reference spells it. Nothing has to be done to the root.

In particular, do **not** canonicalise the mount root -- resolve one of its
files and climb back to the directory it really sits in -- to keep the check
quiet. That root is the directory the links point into: for a bundle that
lives in the workspace, the live source tree rather than the declared inputs.
The walk then mounts every file there, declared or not, and a sandboxed build
reads files Bazel never staged for it. Up to 0.5.0 the staged links
themselves were reported as escapes, which is what made that workaround look
necessary; it no longer is.

.. _bazel-files-root:

Mount exactly a target's ``srcs``, keeping their tree
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``dir`` mount publishes every source file under the root. To publish
exactly the files a target declares, list them, and name the directory their
paths are relative to with :ref:`files_root <files-root>`, so pages keep the
paths they refer to each other by:

.. code-block:: toml

   [[source.mounts]]
   files_root = "../components/motor/docs"
   files = [
     "../components/motor/docs/index.rst",
     "../components/motor/docs/guide/setup.rst",
   ]
   mount_at = "motor"

This mounts ``motor/index`` and ``motor/guide/setup``; an unlisted file under
``files_root`` is not mounted. A listed file may be a staged link: it is named
where it is listed, never where it points, and so is the test that it lies
under ``files_root``. A listed file outside ``files_root`` stops the build,
naming it. A page may reference any file under ``files_root``, a
``snippets/`` directory with no listed page included.

`ubCode`_ reads ``files_root`` too. It changes docnames, so use it once every
tool you build the project with supports it.

.. _bazel-path-check-allow:

Show a ``BUILD`` file in the docs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A component's guide often shows its own ``BUILD.bazel``, which sits outside
the documentation bundle. Name that one file with
:ref:`path_check_allow <path-check-allow>` rather than switching the check off
for the whole mount:

.. code-block:: toml

   [[source.mounts]]
   dir = "../components/motor/docs"
   mount_at = "motor"
   path_check_allow = ["../components/motor/BUILD.bazel"]

.. code-block:: rst

   .. literalinclude:: ../BUILD.bazel
      :language: python

The entry is one file, anchored like ``dir``: a reference to a neighbour of
it is still reported. An entry written with ``*`` or ``?``, or naming a
directory without a trailing ``/``, stops the build. An entry that does not
exist yet is not reported.

.. _bazel-path-check-allow-folder:

Show generated documentation from another target
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A guide that embeds pages a different rule generates -- a Doxygen run's HTML or
XML tree, say -- references files outside the bundle, and hundreds of them,
whose names change whenever the API does. Listing them one by one is not an
option. Name the folder instead, with a trailing ``/``:

.. code-block:: toml

   [[source.mounts]]
   dir = "../components/motor/docs"
   mount_at = "motor"
   path_check_allow = ["../bazel-bin/components/motor/doxygen/"]

.. code-block:: rst

   .. literalinclude:: ../../../bazel-bin/components/motor/doxygen/xml/index.xml
      :language: xml

Every file at any depth below that folder may now be referenced; a file beside
it, or in its parent, is still reported. The trailing ``/`` is what makes the
entry a folder: without it the entry names one file, and naming a directory
that way stops the build with a message telling you to add the ``/``.

Inside the sandbox, the folder is a tree artifact: a real directory whose files
are symlinks into the execroot, so every reference to one of them resolves out
of the folder. That is still allowed -- the target of one of the folder's own
file links counts as below the folder, exactly as a
:ref:`staged bundle's <bazel-staged-bundles>` own files do -- and nothing has
to be done to the folder. A directory link inside the folder that points out
of it does not bring what is behind it in: that is still an escape.

A folder entry relaxes the check and nothing else: it builds no page from the
folder, and copies nothing to the output beyond what the directives that
reference its files copy themselves.

.. _bazel-follow-links:

Directory links inside a generated tree
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The walk does not descend into a directory symlink unless you ask it to, so a
generated tree that links a shared directory in loses those pages. Turn on
:ref:`follow_links <follow-links>`, for every directory mount of the file:

.. code-block:: toml

   [source]
   follow_links = true

A page behind a link is mounted, and recorded, at the path through the link,
and its references to the files beside it pass the path check. A ``..`` in such
a page climbs from the link's own place in the tree, not from its target, so
``.. literalinclude:: ../shared.txt`` from a page below ``bundle/linked/``
names ``bundle/shared.txt`` on every Sphinx version -- for the directives
:ref:`path-confinement` lists as resolved this way; another extension's own
directive climbs from the target on Sphinx 8.2 and later. Not every link
is followed, and what is skipped is reported:

- a link back into the host's source directory or into the mount -- to either
  root or a directory above it -- would publish those pages a second time, and
  a link to a directory it is inside would never end; each is skipped and
  reported as ``mounts.walk_error``, naming the link, and the rest of the mount
  is mounted;
- a dangling link is skipped without a word;
- a link the walk would not enter anyway -- hidden, gitignored, or dropped by
  the mount's ``exclude`` or the host's ``exclude_patterns`` -- is not
  followed and not reported.

Mounts declared in ``conf.py`` use the ``mounts_follow_links`` confval
instead. Where ``ubproject.toml`` describes the mounts, the file decides, and
a ``mounts_follow_links`` written in ``conf.py`` to something else is reported
as ``mounts.follow_links_conflict`` and ignored.

.. _bazel-exclusions:

Keep generated trees out of the host's walk
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Two kinds of pattern, read in two places:

- The host's ``exclude_patterns`` in ``conf.py`` are relative to the source
  directory. When that directory is the workspace root, keep Sphinx out of the
  convenience links with ``exclude_patterns = ["bazel-*"]``. They also reach
  every directory mount, but matched **below each mount root**
  (:ref:`host-exclude-patterns`): ``drafts`` drops a ``drafts/`` at the top of
  every bundle, and a pattern written with a mount's ``mount_at`` in front
  reaches nothing. A mount the host patterns empty entirely is reported as
  ``mounts.host_excluded``.
- A mount's own ``exclude`` (and ``include``) in ``ubproject.toml`` narrows
  that one bundle, relative to its ``dir`` (:ref:`file-discovery`).

A bundle whose directory lies **inside** the host's source directory is found
twice -- by Sphinx's own walk under its path, and by the mount under
``mount_at`` -- and nothing reports it. Keep it out of the host walk with a
pattern relative to the source directory; matched below the mount root, the
same pattern does not touch the mount:

.. code-block:: python

   # conf.py -- beside [[source.mounts]] dir = "generated", mount_at = "api"
   exclude_patterns = ["generated/**"]

`ubCode`_ does not read ``conf.py``. Without a pattern of its own it
publishes such a file once, under the host's name (``generated/page``), and
reports the mount (``config.mount_overlap``). Give it the same exclusion in
``ubproject.toml``, and both tools publish the file once, as ``api/page``:

.. code-block:: toml

   [source]
   exclude = ["generated/**"]

Only a glob in ``[source] exclude`` (or ``extend_exclude``) counts for
ubCode here; a ``.gitignore`` entry for the directory does not.

.. _bazel-edit-links:

Edit and source links of mounted pages
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A mounted page presents a **logical** source name, its docname plus the suffix
its file matched (``motor/guide/setup.rst``), wherever Sphinx shows one: the
"show source" copy, the search index, and the ``page_source_suffix`` a
theme's "edit this page" button is built from (:ref:`logical-source-names`).
That button therefore points at ``<mount_at>/<page><suffix>`` in the host's
repository, which exists only when the bundle sits at
``<srcdir>/<mount_at>``. For a bundle under ``bazel-bin`` or in another
repository it does not resolve, so hide the button for mounted pages with
your theme's options. Images, includes and every other file reference still
resolve beside the real file.

.. _bazel-driving-mounts:

Compute the mounts in your own extension
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An integration that assembles the mount list itself -- from a Bazel-generated
manifest, say -- sets ``config.mounts`` in a ``config-inited`` handler that
runs before sphinx-mounts reads the TOML (priority 400), and switches the TOML
off there, so a stale ``ubproject.toml`` cannot replace the list:

.. code-block:: python

   # my_integration.py, listed in extensions beside sphinx_mounts
   def _set_mounts(app, config):
       config.mounts = [
           {"dir": bundle_dir, "mount_at": name}
           for name, bundle_dir in read_bundle_manifest(app.confdir)  # your own
       ]
       config.sources_from_toml = None

   def setup(app):
       app.connect("config-inited", _set_mounts, priority=300)
       return {"parallel_read_safe": True, "parallel_write_safe": True}

A value set there wins over the one ``conf.py`` or ``-D`` wrote, in
:ref:`sources_from_toml <sources-from-toml>` or the deprecated
:ref:`mounts_from_toml <mounts-from-toml>`; it is never a warning, and an INFO
line names a value it overrules. Releases 0.2.0 to 0.5.0 ignored
``mounts_from_toml = None`` set this way. ``None`` turns off **everything**
read from the file, variant rules included, and the walk then follows
``mounts_follow_links``. Relative paths in ``config.mounts`` are relative to
the directory holding ``conf.py`` (:ref:`conf-py-fallback`).

To learn which pages a mount produced -- to tag each with its component --
ask the :ref:`Python API <python-api>`, never this extension's private state:

.. code-block:: python

   from sphinx_mounts import mount_index, mounted_docnames

   def _tag(app, env):
       for index, docnames in mounted_docnames(env).items():
           ...  # index is the mount's position in config.mounts
       return []

   def setup(app):
       app.connect("env-updated", _tag)

``mount_index(env, docname)`` answers the other way round, ``None`` for a
host page.

.. _bazel-troubleshooting:

Troubleshooting
~~~~~~~~~~~~~~~

A message about a mount names it as ``mounts[N] (dir=...)``, ``N`` its position
in the array, and prints paths relative to the directory holding ``conf.py``. The full
list of codes is under :ref:`warnings-and-errors`.

``mounts.missing_path``
   The ``dir`` or a listed file is not on disk, or is the wrong kind (a ``dir``
   that is a file, a listed file that is a directory); the message says which.
   A dangling link counts as not on disk. The whole mount is skipped. Build the
   target first, or check the path against the TOML's own directory, which is
   what it is relative to.

``mounts.path_escape``
   A page references a file outside its bundle: a ``..`` climb out of the root,
   a path with a leading ``/`` (the host's source directory), or a file reached
   through a directory link the walk did not follow. The message prints the
   reference and the root, resolved where that differs. Keep the file inside
   the bundle, name it -- or its folder, with a trailing ``/`` -- in
   :ref:`path_check_allow <path-check-allow>`, follow
   the link (:ref:`follow-links`), or relax the mount with ``path_check``.
   Staged per-file links are never the cause.

``mounts.walk_error``
   While following directory links, a link pointed back into the host or the
   bundle, or formed a loop, or a directory could not be read. That part is
   skipped and the rest mounted. Remove the link, or exclude it with the
   mount's ``exclude`` or the host's ``exclude_patterns``.

``mounts.host_excluded``
   The host's ``exclude_patterns`` remove every file of a directory mount.
   The message names one pattern that matched, and whether it is yours or one
   of Sphinx's built-in exclusions. A host pattern is matched below each mount
   root: narrow it, or drop the mount rather than excluding it.

``mounts.follow_links_conflict``
   ``conf.py`` writes ``mounts_follow_links`` while ``ubproject.toml``, which
   describes the mounts, says otherwise; the file's ``[source] follow_links``
   is used. Set it there and drop the confval.

To fail CI on any of them, build with ``-W``; to silence one, list its code in
``suppress_warnings`` (:ref:`suppressing-mount-warnings`).

Relation to ``bazel-drives-sphinx``
-----------------------------------

The `bazel-drives-sphinx`_ project tackles the same goal — letting
Bazel decide what ends up in a Sphinx build — but at a different
point on the spectrum. There, Bazel rules act as the source of truth:
each component declares its RST files (and, for `Sphinx-Needs`_
setups, its ``needs.json`` artifacts) as Bazel labels, ``cfg_bazel``
generates per-project ``docs_html``, ``docs_needs`` and ``docs_schema``
targets, and ``sphinx-build`` is invoked as the final rendering step
on the assembled tree. Bazel features such as tag-driven variant
selection, cross-project needs imports, and per-target caching all
flow through.

sphinx-mounts is the lighter take on the same idea. The contract has
only two parts:

1. Bazel runs first and localizes every generated file under
   ``bazel-bin/`` (or ``bazel-out/``) at deterministic relative paths.
2. ``sphinx-mounts`` mounts that directory at a ``mount_at`` prefix —
   Sphinx then reads each file *in place*, with no staging step and no
   per-file Bazel rule on the Sphinx side.

The build system stays in control of the dependency graph; Sphinx
focuses on rendering. The same setup would work with Buck2, Pants,
Make, or any script that lands files under a known path — nothing in
``ubproject.toml`` references Bazel concepts.

.. note::

   A full, browsable reference example of this pattern (Bazel-driven
   bundles + a host project + ``attach_to`` wiring) lives at
   `tests/example/
   <https://github.com/useblocks/sphinx-needs/tree/master/packages/sphinx-mounts/tests/example>`__
   in the repository. Every file is checked in (no pytest
   bootstrapping); the README there walks through the layout, the
   ``bazel build`` step, and the ``sphinx-build`` step. The pytest
   binding ``tests/test_example.py`` runs the whole pipeline
   end-to-end.

A further difference is who owns the documentation *structure*. Under
sphinx-mounts the host RST files — ``index.rst`` and every toctree —
are hand-written by the documentation author. The extension attaches
mount entries to existing toctrees via ``attach_to`` (see
:ref:`toctree-integration`) at build time, on the parsed doctree, and
never rewrites the RST on disk. Anything that reads the source tree
— editors, version control, ``grep`` — sees exactly what the author
wrote.

``bazel-drives-sphinx`` sits at the opposite end of this axis: it is
fundamentally file-based and can potentially *destructure* a project
to suit the build graph. Files such as ``index.rst`` and their
toctrees may be generated by Bazel rules, so the shape of the
rendered documentation becomes a function of the build configuration
rather than of an authored hierarchy. That is the right trade-off
when the build system is also the system of record for variant
assembly and cross-project imports, but it costs authorial control
over structure.

A useful side effect of "files live in place" is that IDE features
keep working: the generated tree sits at a stable filesystem path that
editors and the `ubCode`_ language server can open directly, and they
consult the same ``ubproject.toml`` Sphinx does, so cross-references
resolve identically at edit time and at build time.

Pick whichever is right for the scale of the project.
``bazel-drives-sphinx`` is the reference when you need fine-grained,
per-file Bazel rule collection across many projects, Bazel-managed
cross-project needs imports, and tag-driven variants. sphinx-mounts is
the reference when "run a Bazel build, then point Sphinx at
``bazel-bin/``" is enough.

Generating ``ubproject.toml`` from a build-system config
--------------------------------------------------------

For workspaces where the *list of mounts itself* is dynamic — assembled
across several repositories, gated by Bazel ``select()`` choices, or
emitted by a configuration repository — hand-writing ``ubproject.toml``
quickly becomes a maintenance burden. `needs-config-writer`_ closes
that loop: it is a Sphinx extension whose job is to *emit* a
``ubproject.toml`` from a Python-side configuration (whatever
``conf.py`` and its imports assemble at build time, including values
pulled in from Bazel-generated config files such as those described
above for ``bazel-drives-sphinx``).

A typical pipeline looks like:

1. A Bazel rule assembles the dynamic configuration — including the
   set of mount entries that should appear in this build — and
   exposes it to Sphinx (e.g. via a generated config module that
   ``conf.py`` imports).
2. A first Sphinx pass runs with `needs-config-writer`_ enabled. The
   extension writes a static ``ubproject.toml`` (including its
   ``[[source.mounts]]`` section) next to ``conf.py``.
3. A second Sphinx pass — the actual documentation build — runs
   ``sphinx-mounts``, which reads the now-static ``ubproject.toml``
   exactly like a hand-written one. The same file is what
   `ubCode`_ and other static readers see; editor and build see
   the same shape.

The advantage over feeding Python directly into ``mounts = [...]`` in
``conf.py`` is that the generated TOML can be checked into version
control (or surfaced as a Bazel output) and consumed by any tool that
can read TOML — without anyone having to evaluate ``conf.py``. That is
the same "declarative is primary" property that motivates
``ubproject.toml`` in the first place, extended to projects where the
mount list is itself a build-system artefact.

``needs-config-writer`` is primarily oriented at the Sphinx-Needs
config sections today, but the same mechanism can populate any TOML
section the project needs — including ``[[source.mounts]]``. See its
`motivation
<https://needs-config-writer.useblocks.com/motivation.html>`__ for the
distributed-build use case in detail.
