Configuration
=============

.. page-summary::

   Every key sphinx-mounts reads from ``ubproject.toml`` and ``conf.py`` -- what a mount
   entry accepts, how its paths resolve, which files it discovers, how it is wired into a
   toctree, how variants gate sources and whole mounts -- and every warning it can emit.

sphinx-mounts is configured through a **declarative TOML file** that lives
alongside ``conf.py``. The TOML file is the primary, language-agnostic
config target; ``conf.py`` only points at it.

The default file name is ``ubproject.toml`` — a convention shared with
other useblocks tooling (`Sphinx-Needs`_, `sphinx-codelinks`_) so that
one declarative file can describe a documentation project's setup to
every downstream consumer. See :ref:`related-projects` for the full
list.

Why a TOML file (and not just ``conf.py``)?
-------------------------------------------

A Sphinx ``conf.py`` is executable Python — and a TOML-able mapping has
no business living inside it. Just to read the mapping out, a tool has
to install every extension ``conf.py`` imports, get ``sys.path`` right
so those imports resolve, spin up a Python interpreter, and evaluate
arbitrary code. That works for ``sphinx-build`` itself but is a heavy
lift for everything else: IDE plugins, language servers, linters,
indexers, build-system integrations, CI gates, and any tool written in
a language other than Python.

A TOML file is the opposite:

- **Static**: a parser reads keys and values; nothing is executed.
- **Universal**: TOML parsers exist in every common language (TypeScript,
  Rust, Go, Java, C#, ...). An editor plugin written in TypeScript can
  read the exact same mount mapping that ``sphinx-build`` reads, without
  shelling out to Python.
- **Composable**: the same ``ubproject.toml`` can carry sections owned by
  different tools (``[needs]`` for `Sphinx-Needs`_, ``[codelinks]`` for
  `sphinx-codelinks`_, ``[[source.mounts]]`` for sphinx-mounts, etc.). The
  project has one source of truth.
- **Diffable & reviewable**: a structured TOML diff is easier to review
  than a Python diff that may include expressions and side-effects.
- **Cacheable**: a content hash of the file is a stable cache key
  (mtime can serve as a fast proxy where the build system preserves
  it), so downstream tools can skip work when nothing has changed.
  ``conf.py`` evaluation depends on interpreter state, the surrounding
  environment, and which extensions are installed, so its result is
  not safely cacheable as a value — every consumer re-evaluates from
  scratch. In larger projects this dominates wall time on otherwise
  no-op rebuilds.

For a side-by-side comparison with the generic, driver-based
``sphinx-collections`` extension that solves a superset of the same
problem, see :ref:`vs-sphinx-collections` in the motivation page.

.. _writing-a-second-reader:

.. admonition:: Writing a second reader?
   :class: tip

   "Declarative TOML so any language can read the mapping" is only a real
   promise if the mapping is written down. `design/mapping-contract.md
   <https://github.com/useblocks/sphinx-needs/blob/master/packages/sphinx-mounts/design/mapping-contract.md>`__
   in the repository is the normative specification: per-key types and
   defaults, path anchoring and resolution, the pattern dialect, docname
   derivation including suffix iteration order, every collision tie-break,
   and the warning subtypes declared as a stable contract. This page is
   the user-facing guide; that document is the one to implement against.

The conf.py-side configuration
------------------------------

Add the extension and (optionally) point at the TOML file:

.. code-block:: python

   # conf.py
   extensions = ["sphinx_mounts"]

   # Default — can be omitted.
   sources_from_toml = "ubproject.toml"

.. _sources-from-toml:

``sources_from_toml``
~~~~~~~~~~~~~~~~~~~~~

Type: ``str | None``

Default: ``"ubproject.toml"``

Rebuild trigger: ``env``

Path (relative to ``confdir``) of the TOML file this extension reads.

.. warning::

   Setting it to ``None`` disables **everything** this extension reads from
   TOML — not only :ref:`the mounts array <where-mounts-live>` but also
   :ref:`variant rules <variant-sources>`. With no rules read, nothing is
   gated and every file is published. Name that coupling to yourself before
   reaching for ``None``: it fails **open**, and the content a rule existed
   to withhold is exactly what gets published.

   With TOML loading off, the extension falls back to a ``mounts = [...]``
   value in ``conf.py`` (see :ref:`conf-py-fallback`). There is no
   ``conf.py`` equivalent for variant rules; they live in the shared file
   by design, because a second tool has to be able to read them.

Another extension may set it too, in a ``config-inited`` handler connected at a
priority below 400 (where this extension reads the file): an integration that
computes its own ``config.mounts`` can write ``config.sources_from_toml = None``
there, so a stale ``ubproject.toml`` cannot replace the list it computed.
``config-inited`` always runs after ``conf.py`` and ``-D``, so such a write
wins, in this key or the deprecated :ref:`mounts_from_toml
<mounts-from-toml>`, exactly as it wins when it overwrites the key you wrote.
It is never a warning and never a configuration error; when it overrules a
value of the other key, an INFO line names that key and value. Which file is
read:

.. list-table::
   :header-rows: 1
   :widths: 30 30 40

   * - ``conf.py`` or ``-D`` writes
     - another extension sets
     - the file read, and what is reported
   * - nothing
     - nothing
     - ``ubproject.toml``
   * - ``sources_from_toml``
     - nothing
     - that value
   * - ``mounts_from_toml``
     - nothing
     - that value; ``mounts.deprecated_confval``
   * - both, the same value
     - nothing
     - that value; ``mounts.deprecated_confval``
   * - both, different values
     - nothing
     - a configuration error: keep exactly one
   * - anything
     - the key you wrote
     - the extension's value (an ordinary overwrite);
       ``mounts.deprecated_confval`` still fires if you wrote
       ``mounts_from_toml``
   * - one or both keys
     - the other key
     - the extension's value; an INFO line names the overruled key, and
       ``mounts.deprecated_confval`` still fires if you wrote
       ``mounts_from_toml``
   * - anything
     - both keys, different values
     - the extension's ``sources_from_toml``; an INFO line names the
       overruled ``mounts_from_toml``

.. _toml-extend:

A file that extends another: ``extend``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The file may name one base in a top-level ``extend`` key, relative to its own
directory, and the base may extend a further file. sphinx-mounts reads the file
and every file it extends, through the shared ``ub-project`` package, and
merges them the way `ubCode`_ does, the nearer file winning:

.. code-block:: toml

   # docs/ubproject.toml
   extend = "../shared/ubproject.toml"

   [[source.variant_sources]]
   if = "var.edition == 'pro'"
   files = ["reference/pro/**/*.rst"]

- ``[[source.mounts]]`` and ``[[source.variant_sources]]`` are each taken
  **whole** from the nearest file that declares them. A file that declares one
  mount does not keep the three its base declares, and ``mounts = []`` in it
  switches the base's off. The deprecated top-level ``[[mounts]]`` is the same
  setting under its old name: the nearest file declaring **either** spelling
  wins, so a file can replace a base's ``[[mounts]]`` with ``[[source.mounts]]``.
  A file that declares **both** stops the build, naming it, even when a nearer
  file replaces its array.
- ``[source] dir`` and ``[project] srcdir`` are read key by key: a key the file
  does not set comes from its base.
- ``[variants]`` is read across the chain: ``data`` is deep-merged, the nearest
  file's value winning, and the nearest ``data_file`` is read.
- A relative path is resolved at the directory of the **file that wrote it**: a
  mount ``dir`` or ``files`` entry, ``[source] dir``, ``[project] srcdir`` and
  ``[variants] data_file`` alike. With neither ``[source] dir`` nor
  ``[project] srcdir`` set, rule globs are anchored at the directory of the
  file that declares the rules (see :ref:`variant-layout`).

A base that is missing or not valid TOML, an ``extend`` that is not one path to
a file, and a file extended twice (a cycle) stop the build with a
``TomlConfigError`` naming the files, exactly as a malformed ``ubproject.toml``
does. So does a key of the wrong type in **any** file of the chain -- ``[source]``
or ``[project]`` that is not a table, ``mounts`` or ``variant_sources`` that is
not an array, ``dir`` or ``srcdir`` that is not a string -- even where a nearer
file replaces it, as ubCode reads every file before it merges them. Messages
about a mount, a rule or a key name the file it came from.

A ``ubproject.toml`` that is a symbolic link follows ``extend`` from the
directory of the **link**, as ubCode does; its own relative paths are still
resolved at the directory of the file it links to, as they always were.

.. _mounts-from-toml:

``mounts_from_toml``
~~~~~~~~~~~~~~~~~~~~

.. deprecated:: 0.2.0

   Renamed to :ref:`sources-from-toml`. The old name still works and reads
   exactly the same file; writing it in ``conf.py`` or with ``-D`` emits a
   ``mounts.deprecated_confval`` warning.

   The rename is not cosmetic. This extension now also reads
   :ref:`variant rules <variant-sources>` out of the same file, and a
   project with **no mounts at all** may want only those — which should not
   require setting a confval whose name says otherwise.

   Setting both names explicitly, to different values, is a hard
   configuration error rather than a precedence puzzle: which file is read
   has to be readable off ``conf.py``. Setting only the old one is
   honoured.

   "Explicitly" means written in ``conf.py`` or given with ``-D``. A value
   another extension sets wins over both, is never reported as a warning and
   is never one side of the conflict; see the table under
   :ref:`sources-from-toml`. Releases 0.2.0 to 0.5.0 ignored it, so an
   extension that switched the TOML off with
   ``config.mounts_from_toml = None`` had its mounts replaced by the file's.

   If you cannot migrate yet and build with ``-W``:

   .. code-block:: python

      # conf.py
      suppress_warnings = ["mounts.deprecated_confval"]

.. _mount-semantics:

What "mount" means here
-----------------------

The name borrows from Linux ``mount(8)``, but the semantics differ in
ways worth being explicit about — assumptions carried over from the
operating-system meaning will lead you astray.

**``mount_at`` is a docname prefix, not a host filesystem path.** A
Linux mount target must already exist as a directory. In
sphinx-mounts, ``mount_at`` lives in Sphinx's *docname namespace*;
the host project does **not** need — and usually does not have — a
real directory at ``<srcdir>/<mount_at>/`` on disk. The mount adds
docnames of the form ``<mount_at>/<tail>``; whether or not a
directory exists at that path inside ``srcdir`` is irrelevant to
discovery.

**Mounting never shadows anything.** On Linux, mounting onto a
non-empty directory hides the original contents until you unmount.
In sphinx-mounts, a mount that would produce a docname already
provided by the host project (or by an earlier mount) is **skipped
entirely** with a ``docname conflict`` warning — the colliding file
*and* its siblings, so the host project stays completely untouched.
The same applies when two files of the *same* mount land on one
docname, which happens in both modes: two listed files sharing a
basename (file-list mode flattens the namespace), or two files
differing only in registered suffix such as ``index.rst`` beside
``index.md``. Nothing is silently hidden in either case; conflicts have
to be resolved by the author (rename one side, drop an entry from
``files``, narrow a directory mount's ``include`` / ``exclude``, or move
the host file). The warning names both contributing paths, how many files
the skip drops, and the remedy that applies to that mount's mode. See
:ref:`warnings-and-errors` for how to suppress or escalate it.

**There is no "unmount".** The mount mapping is read once per
``sphinx-build`` invocation and has no runtime lifecycle. Removing a
mount from ``ubproject.toml`` simply means the next build sees the
host project without those docnames; nothing is moved, copied, or
restored on disk.

**Sources are read in place.** No copy, no symlink, no staging step.
The "mount" is purely a view assembled inside Sphinx's docname
graph; the on-disk source tree is untouched. See
:ref:`vs-sphinx-collections` for the contrast with extensions that
materialize a staging tree.

The TOML schema
---------------

``ubproject.toml`` declares a ``[[source.mounts]]`` array of tables (see
:ref:`where-mounts-live`, and note that the old top-level ``[[mounts]]``
spelling is deprecated).
Each table is one mount entry, and is in one of two **mutually
exclusive** modes:

- **Directory mode** — the mount is a whole external tree. Use the
  ``dir`` key.
- **File-list mode** — the mount is a hand-picked set of individual
  files (possibly just one). Use the ``files`` key.

A single mount table must set ``dir`` *or* ``files``, never both
and never neither.

.. code-block:: toml

   # ubproject.toml

   # Directory mode: walk an entire tree.
   [[source.mounts]]
   dir = "/abs/path/to/bazel-bin/docs/api-foo"
   mount_at = "_generated/api-foo"

   [[source.mounts]]
   dir = "../shared-bundles/api-bar"
   mount_at = "_generated/api-bar"
   include = ["**/*.rst"]                # optional allowlist
   exclude = ["internal/**", "draft.rst"]
   gitignore = false                     # opt out of the bundle's .gitignore

   # File-list mode: cherry-pick individual files.
   [[source.mounts]]
   files = [
     "/abs/path/to/release-notes/2026-q1.md",
     "/abs/path/to/release-notes/2026-q2.md",
   ]
   mount_at = "_generated/release-notes"

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - Key
     - Required
     - Description
   * - ``mount_at``
     - no
     - Docname prefix at which the mount appears. For example
       ``_generated/api-foo`` makes the file ``<dir>/index.rst``
       available as docname ``_generated/api-foo/index``. Must be
       relative (no leading slash, no ``..``). When omitted, the
       bundle mounts at the host project root — a bundle file
       ``tutorial.rst`` becomes docname ``tutorial``. See
       :ref:`root-mount` below. Like ``attach_to``, ``entry_doc`` and
       the docname taken from each file's name, it is Unicode-normalised
       (NFC), as Sphinx normalises every host docname, so an accented
       name matches however your editor or filesystem encoded it.
   * - ``dir``
     - one of
     - **Directory mode.** Filesystem path to a directory containing
       source files. May be absolute, or relative to the
       :ref:`path anchor <path-anchoring>`. The directory must exist
       at build time. Any file extension registered with Sphinx via
       :confval:`sphinx:source_suffix` is discovered — ``.rst`` by
       default, ``.md`` when ``myst_parser`` is loaded, and anything
       else a parser extension registers. See :ref:`source-formats`
       below. Mutually exclusive with ``files``.
   * - ``files``
     - one of
     - **File-list mode.** Array of paths to individual source files.
       May be absolute, or relative to the
       :ref:`path anchor <path-anchoring>`. Each listed file should
       exist at build time and have an extension Sphinx knows about;
       a file that does not exist or has an unrecognised extension
       makes the **whole mount skipped** with a warning (the user
       explicitly asked for the files, so a silent skip would be wrong
       — see :ref:`warnings-and-errors`).
       Each file's *basename* (minus the matched suffix) becomes the
       docname tail under ``mount_at`` — subdirectories in the file
       paths are ignored, the result is a flat namespace — unless
       ``files_root`` is set. May contain a single file. Mutually
       exclusive with ``dir``.
   * - ``files_root``
     - no
     - File-list mode only. A directory every listed file lies under.
       When set, each file's docname tail is its path **relative to
       files_root** (minus the matched suffix), so the files keep their
       tree's structure; the list is still the exact selection. It is
       also the mount's bundle root for :ref:`path confinement
       <path-confinement>`. Same :ref:`path anchoring <path-anchoring>`
       as ``files``. A listed file outside it, or the key on a ``dir``
       mount, stops the build. See :ref:`files-root`.
   * - ``include``
     - no
     - Array of gitignore-style allowlist patterns evaluated relative
       to ``dir``. If non-empty, *only* files matching at least
       one pattern are discovered; everything else is filtered out.
       Defaults to ``[]``, which disables the allowlist entirely —
       every file the walker yields is offered to Sphinx, still
       subject to ``exclude``, the ``gitignore`` filter, and
       Sphinx's own ``source_suffix``. The user-visible set of
       mounted docs is therefore the same as
       ``include = ["**/*.*"]`` would produce (a registered source
       suffix always contains a dot), but ``[]`` is a no-op that
       skips the override step rather than an equivalent pattern.
       Only meaningful in directory mode. Aligns with
       sphinx-codelinks' ``source_discover.include``.
   * - ``exclude``
     - no
     - Array of gitignore-style exclusion patterns evaluated relative
       to ``dir``. Matching files are skipped after the ``include``
       allowlist runs. Defaults to ``[]``. Only meaningful in
       directory mode — in file-list mode the list itself is the
       filter. Aligns with sphinx-codelinks'
       ``source_discover.exclude``. See :ref:`file-discovery` below.
   * - ``gitignore``
     - no
     - Whether ``.gitignore`` and ``.ignore`` files *inside* the
       mounted tree filter the walk. Defaults to ``true``. Set to
       ``false`` to mount a sibling repository whose own
       ``.gitignore`` excludes content you nevertheless want to
       publish (release notes that have been gitignored away,
       generated trees served from a cache, etc.). Parent
       ``.gitignore`` files are never consulted regardless of this
       setting. Aligns with sphinx-codelinks'
       ``source_discover.gitignore``.
   * - ``attach_to``
     - no
     - Docname whose toctree should receive the mount entry — usually a
       host doc, but another mount's document works too (see
       :ref:`nested-mounts`). When set, the extension wires
       ``{mount_at}/{entry_doc}`` into that doc's toctree automatically.
       See :ref:`toctree-integration` below.
   * - ``toctree_index``
     - no
     - 0-based index selecting *which* toctree in ``attach_to`` to
       extend, in document order. Defaults to ``0`` (the first
       toctree). Ignored unless ``attach_to`` is set.
   * - ``entry_doc``
     - no
     - Mount-relative docname of the entry file to wire into the host
       toctree. Defaults to ``"index"``.
   * - ``attach_each``
     - no
     - File-list mode only. When ``true``, ``attach_to`` wires *every*
       listed file into the host toctree (in ``files`` order) instead of
       just ``entry_doc`` — so a set of loose files needs no index doc to
       stitch them together. Requires ``attach_to``, is mutually exclusive
       with ``entry_doc``, and is rejected in directory mode. Defaults to
       ``false``. See :ref:`attach-each` below.
   * - ``strict_mount_at``
     - no
     - Whether to fail the build if the host project has a directory
       at ``<srcdir>/<mount_at>/``. Defaults to ``false``. See
       :ref:`strict-mount-at` for the trade-off and when to enable it.
       Incompatible with a root mount (``mount_at`` omitted).
   * - ``path_check``
     - no
     - How to react when a directive inside a mounted doc references a
       file outside the bundle root. One of ``"warn"`` (default),
       ``"error"``, or ``"off"``. See :ref:`path-confinement` below.
   * - ``path_check_allow``
     - no
     - Array of **files**, and of **folders** written with a trailing ``/``,
       outside the bundle root that the mount's documents may reference
       anyway — a package's ``BUILD`` file shown beside its documentation, or
       a generated folder. Same :ref:`path anchoring <path-anchoring>` as
       ``files``. Either mode. A glob, a file entry naming a directory or a
       folder entry naming a file stops the build. See
       :ref:`path-check-allow` below.
   * - ``if``
     - no
     - A condition over the variant map. When it is **false** for the
       current build variant the **whole mount** is gated off: it
       contributes no documents and wires nothing. Same grammar as a
       :ref:`variant rule <variant-sources>`'s ``if``, evaluated by the
       same machinery. Works in both mount modes. See
       :ref:`mount-gating` below.

.. _root-mount:

Mounting at the host project root
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Omitting ``mount_at`` mounts the bundle at the host's project root.
The common shape is pulling an entire directory of RST into the host
project as-is, with no prefix renaming:

.. code-block:: toml

   [[source.mounts]]
   dir = "./api"
   # mount_at omitted — files under ./api appear as bare docnames
   # (e.g. ./api/tutorial.rst → docname "tutorial").

The host project is responsible for ensuring no docname collides with
its own files. If a bundle file would shadow a host doc, sphinx-mounts
skips the **whole mount** and emits a ``docname conflict`` warning at
build time — see :ref:`warnings-and-errors`.

.. _strict-mount-at:

Strict mode: rejecting a pre-existing host directory
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Recall from :ref:`mount-semantics` that ``mount_at`` is a docname
prefix, not a host filesystem path — the host project typically has
no real directory at ``<srcdir>/<mount_at>/`` on disk, and that is
the expected case. A host directory accidentally sitting at the
mount point is usually a misconfiguration: either the mount is
aimed at the wrong prefix, or the host directory is stale and
forgotten.

The default per-docname collision check catches this *only* when
the host directory actually contains source files that would
shadow mounted ones; an empty host directory at ``mount_at``, or
one holding only non-source siblings (assets, ``.gitkeep``,
READMEs), passes silently. That permissiveness is sometimes useful
— a host may legitimately stage assets under a prefix it intends
to share with mounted content — but in tightly-disciplined
projects, the silent-pass case is the wrong default.

Set ``strict_mount_at = true`` on a mount to make any host
directory at ``<srcdir>/<mount_at>/`` skip the whole mount with a
``mount_at_occupied`` warning (see :ref:`warnings-and-errors`):

.. code-block:: toml

   [[source.mounts]]
   dir = "/path/to/bundle"
   mount_at = "_generated/api-foo"
   strict_mount_at = true

The check fires before any file discovery, with a message naming
the offending host path, and nothing of the mount is attached —
an occupied mount point means the bundle cannot be added without
modifying the host, so the only clean reaction is to skip it. Only
the leaf path is inspected; a host directory at a *parent* of
``mount_at`` (e.g. ``_generated/``) is fine — the mount slots a
virtual subdirectory under a real host section dir, which is a normal
pattern. The flag is mode-agnostic: file-list mounts honour it the
same way directory mounts do, since both share the ``mount_at``
docname prefix.

``strict_mount_at = true`` paired with a root mount (``mount_at``
omitted) is rejected at config validation — the host srcdir always
exists, so the check would have no meaningful failure mode and the
combination is almost certainly a configuration mistake.

.. _toctree-integration:

Toctree integration
-------------------

Without ``attach_to``, the host project is responsible for referencing
mounted documents itself — typically by listing them in a ``toctree``
directive. That works, but creates a chicken-and-egg problem: if the
mount is ever absent (a developer hasn't run the upstream build, a CI
job hasn't fetched the bundle), the static toctree entry becomes an
unresolved reference and the build fails.

``attach_to`` solves this by letting the extension wire the entry in *at
build time*, only when the mount is actually present:

.. code-block:: toml

   [[source.mounts]]
   dir = "/path/to/bazel-bin/docs/api-foo"
   mount_at = "_generated/api-foo"
   attach_to = "index"          # extend the toctree in index.rst

With this config, the host's ``index.rst`` can declare an empty (or
shorter) toctree:

.. code-block:: rst

   Host project
   ============

   .. toctree::
      :maxdepth: 2

The extension appends ``_generated/api-foo/index`` to that toctree
during the build. When the mount's entry doc is absent — the bundle was
never built, or its directory is empty — nothing is appended and the host
builds cleanly with whatever was already in the toctree.

That holds on **incremental** builds too, in both directions: a bundle
that appears is wired in on the very build it appears, and a bundle that
disappears is unwired on the build it disappears. Neither needs
``sphinx-build -E``. See :ref:`incremental-rebuilds` for the mechanism and
its one caveat.

.. _nested-mounts:

Attaching one mount into another
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``attach_to`` names a docname, and a *mounted* docname is a perfectly
good one. So a mount can be wired into another mount's toctree, which
lets an outer bundle act as the section index for a family of inner
bundles without the host project having to know about any of them:

.. code-block:: toml

   [[source.mounts]]
   dir = "../bundles/api"           # provides _generated/api/index
   mount_at = "_generated/api"
   attach_to = "index"              # ...wired into the HOST index

   [[source.mounts]]
   dir = "../bundles/api-foo"
   mount_at = "_generated/api/foo"
   attach_to = "_generated/api/index"   # ...wired into the OUTER MOUNT

Two things to keep in mind. Declaration order does not matter for
wiring — the injection happens while each document is read, not while
the config is parsed — but it *does* decide which mount wins a
:ref:`docname conflict <mount-semantics>`, since the first provider of a
docname keeps it.

.. warning::

   If the outer mount is skipped or absent — the normal state of a bundle
   whose upstream build has not run — the inner mount's ``attach_to`` target
   does not exist. The inner bundle is still mounted, just not referenced
   from anywhere, and that costs **N + 1 warnings**: one
   ``mounts.attach_to_missing``, plus one ``toc.not_included`` for *every*
   file of the inner bundle. Under ``sphinx-build -W`` a composed-mounts
   layout therefore fails whenever the outer bundle is missing.

   Unlike the out-of-range ``toctree_index`` case, the extension cannot
   collapse this to a single warning by marking the docs as orphans: Sphinx
   emits the ``toc.not_included`` warnings inside ``check_consistency()``
   *before* it fires the ``env-check-consistency`` event this extension
   listens on, so by the time the missing target is known the warnings have
   already been reported. (The ``toctree_index`` path can do it because it
   runs during the read phase.) Either add ``:orphan:`` to the inner
   bundle's files, or expect N + 1 warnings while the outer bundle is
   absent.

Picking a specific toctree
~~~~~~~~~~~~~~~~~~~~~~~~~~

A host doc may have several ``toctree`` directives — for example, a
top-level navigation toctree plus per-section sub-toctrees. Use
``toctree_index`` (0-based, document order) to pick the right one:

.. code-block:: toml

   [[source.mounts]]
   dir = "/path/to/api-foo"
   mount_at = "_generated/api-foo"
   attach_to = "index"
   toctree_index = 1            # extend the second toctree in index.rst

If ``toctree_index`` exceeds the number of toctrees actually present in
``attach_to``, a ``mounts.toctree_index`` warning is emitted and the mount
is left unwired — the host doc is never restructured to fit an index the
author did not write. Its documents are marked as orphans so the single
warning is not joined by one "not included in any toctree" per file — on
an incremental build that re-reads only a bundle page too. Use
``sphinx-build -W`` to make the misconfiguration fail the build; see
:ref:`warnings-and-errors`.

If ``attach_to`` is set but the doc contains **no** toctree at all, the
extension adds one at the **end** of the first top-level section and
populates it with the entry. Appending at the end (rather than the
start) keeps the host doc self-contained: any prose, directives, or
subsections the author wrote stay first, and the auto-injected mount
references are always placed below them. This makes a freshly
scaffolded host project work end-to-end without a hand-written
toctree, while still leaving the author in control of the page's
content prefix.

Choosing the mount-side entry file
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The default entry is the mount's ``index.rst``. If the mount has a
different entry point (say ``overview.rst``), set ``entry_doc``:

.. code-block:: toml

   [[source.mounts]]
   dir = "../shared-bundles/api-bar"
   mount_at = "_generated/api-bar"
   attach_to = "index"
   entry_doc = "overview"

The resulting docname inserted into the toctree is then
``_generated/api-bar/overview``.

.. _attach-each:

Attaching every file: mounts without an entry doc
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``attach_to`` normally wires a single entry doc into the host toctree,
and that entry doc's own toctree is expected to reach the rest of the
bundle. That fits a directory bundle with a natural ``index``, but not
a hand-picked set of *loose* files with no index — those files would be
orphaned (Sphinx warns, and the build fails under ``-W``) unless you
author an ``index`` just to list them.

``attach_each`` removes that requirement. On a **file-list** mount it
makes ``attach_to`` append *every* listed file to the host toctree, in
``files`` order:

.. code-block:: toml

   [[source.mounts]]
   files = [
     "../fragments/note-one.rst",
     "../fragments/note-two.rst",
   ]
   mount_at = "_generated/fragments"
   attach_to = "index"
   attach_each = true

Both files become direct entries in ``attach_to``'s toctree
(``_generated/fragments/note-one`` and ``_generated/fragments/note-two``);
no index doc is needed and nothing is orphaned. Three constraints are
enforced at config validation:

- **File-list mode only.** A directory mount already has a natural entry
  doc (its ``index``) and would otherwise attach an unbounded, flat list
  of every walked file; ``attach_each`` on a ``dir`` mount is rejected.
- **Requires ``attach_to``.** Without a host toctree to attach into, the
  flag has nothing to do.
- **Mutually exclusive with ``entry_doc``.** ``attach_each`` attaches all
  files, so a single entry doc is meaningless; setting both is an error.

.. _files-root:

Keeping a file list's tree: ``files_root``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A file-list mount names each file by its basename, so the listed paths'
directories are dropped. That suits a handful of unrelated files, but not an
explicit subset of a structured tree — the exact files a build system declares
as a documentation target, say — whose pages refer to each other by their
paths. ``files_root`` keeps the structure:

.. code-block:: toml

   [[source.mounts]]
   files_root = "/workspace/docs"
   files = [
     "/workspace/docs/index.rst",
     "/workspace/docs/guide/intro.rst",
   ]
   mount_at = "component"

mounts ``component/index`` and ``component/guide/intro``. Without
``files_root`` the second would be ``component/intro``.

- **The list is still the selection.** Nothing is walked: an unlisted file
  under ``files_root`` is not mounted, each listed file is reported on its own
  if it is missing, and the order of ``files`` is the order of the mount's
  documents — the order :ref:`attach_each <attach-each>` wires them in.
- **Every listed file must lie under it**, as written: the comparison is on
  the paths after :ref:`anchoring <path-anchoring>` and ``..`` collapsing, and
  never follows a symlink. A build system that stages each file as a link into
  a cache is therefore fine — the docname is the path the file is *listed*
  under, wherever it points. A file outside ``files_root`` stops the build,
  naming every such file.
- **It is the bundle root.** :ref:`Path confinement <path-confinement>`
  checks references against ``files_root`` itself, so a page may include
  ``../snippets/example.py`` from a directory under ``files_root`` that holds
  no listed page. The listed files' own directories still count too, which
  matters only for a file behind a directory symlink inside ``files_root``:
  the files beside it are where the link points.
- **Directory mode does not take it**: a walked tree's docnames are already its
  paths below ``dir``, so ``files_root`` on a ``dir`` mount stops the build.
- Collisions follow the usual rules; with the tree kept, two listed files share
  a docname only when they differ in nothing but a registered suffix.

`ubCode`_ reads ``files_root`` too. It changes docnames, so a reader that does
not know it would name the same files differently: use it once both tools you
build with support it.

.. _where-mounts-live:

Where the mounts array lives: ``[[source.mounts]]``
---------------------------------------------------

Declare the array of tables under ``[source]``:

.. code-block:: toml

   # ubproject.toml
   [[source.mounts]]
   dir = "../shared-bundles/api-bar"
   mount_at = "_generated/api-bar"

``[source]`` is the table that owns source *discovery* in the
``ubproject.toml`` vocabulary shared with sibling tooling, which is what a
mount is, and namespacing keeps the file's root from growing into a flat
bag of keys.

.. deprecated:: 0.2.0

   The original top-level ``[[mounts]]`` spelling still loads, identically
   — same keys, same :ref:`path anchoring <path-anchoring>`, same
   validation, same :ref:`conf.py fallback <conf-py-fallback>` semantics —
   but it now emits a ``mounts.deprecated_location`` warning. **Migrating
   is a rename of the table header and nothing else:**

   .. code-block:: diff

      -[[mounts]]
      +[[source.mounts]]
       dir = "../shared-bundles/api-bar"
       mount_at = "_generated/api-bar"

   The reason is not aesthetics. Other tools read this same file, and they
   honour only ``[[source.mounts]]``. Two readers disagreeing about which
   tables count is precisely the divergence the
   :ref:`mapping contract <writing-a-second-reader>` exists to prevent — an
   editor showing a page the build does not, or the reverse.

   If you cannot migrate yet, and especially if you build with ``-W`` (where
   any new warning is a hard failure), suppress just this one:

   .. code-block:: python

      # conf.py
      suppress_warnings = ["mounts.deprecated_location"]

   That leaves every other mount warning escalating as before. Removal of
   the top-level spelling is not scheduled here.

.. warning::

   Declaring **both** in one file is a hard configuration error naming
   both locations. Picking a winner (or merging the two) would make the
   effective mount list depend on a precedence rule that nobody reading
   the file can see. Across an :ref:`extend <toml-extend>` chain the two
   spellings are one setting: the nearest file declaring either is read, and
   both in any one file of the chain is this error, naming that file.

.. note::

   ``[source]`` keys other than ``mounts`` are **not** read by
   sphinx-mounts, and a mount does not inherit anything from them — with one
   exception, ``follow_links`` (see :ref:`follow-links`), which every reader
   of the file applies to every directory mount's walk. In
   particular ``[source].include`` / ``[source].exclude`` (owned by other
   tools) are a different pattern dialect from a mount's own
   ``include`` / ``exclude`` — see :ref:`file-discovery`. Nesting the
   array inside ``[source]`` is a naming decision, not an inheritance
   one.

.. _conf-py-fallback:

Fallback: ``mounts`` in ``conf.py``
-----------------------------------

If the TOML file is not present (or ``sources_from_toml`` is set to
``None``), the extension reads the ``mounts`` value from ``conf.py``
instead. This is the legacy code path; it is retained for projects that
cannot adopt a TOML file yet.

.. code-block:: python

   # conf.py (legacy)
   mounts = [
       {
           "dir": "/abs/path/to/bazel-bin/docs/api-foo",
           "mount_at": "_generated/api-foo",
       },
       {
           "dir": "../shared-bundles/api-bar",
           "mount_at": "_generated/api-bar",
           "exclude": ("internal/**", "draft.rst"),
       },
   ]

The precise rule is that the TOML wins when it **declares mounts** — not
merely when the file exists:

- The TOML declares a mounts array (in either
  :ref:`location <where-mounts-live>`) → the TOML wins and ``conf.py``'s
  ``mounts`` is ignored.
- The TOML declares an **empty** array (``mounts = []``) → that is still a
  declaration, and a deliberate one: the project has no mounts, and
  ``conf.py``'s list is switched off.
- The TOML declares no mounts key at all → ``conf.py``'s ``mounts`` still
  applies. This is the common case for a ``ubproject.toml`` that exists
  only to configure *other* tools, and it means adding such a file to a
  project never silently disables its mounts.

.. _path-anchoring:

How relative paths in ``dir`` / ``files`` are resolved
------------------------------------------------------

Relative paths -- in ``files_root`` too -- are anchored to the *file that declared the mount*,
never to the current working directory of the build:

- Mounts declared in ``ubproject.toml`` anchor to the **directory
  containing the TOML file** that declares them -- for mounts inherited
  through :ref:`extend <toml-extend>`, the base file's own directory.
  So a path like ``../shared-bundles/x``
  inside ``docs/configs/mounts.toml`` resolves to
  ``docs/shared-bundles/x``, regardless of where ``conf.py`` lives or
  where ``sphinx-build`` is invoked from. Moving the TOML as a unit
  keeps its paths meaningful, and a TOML in a subdirectory of confdir
  does not silently re-anchor.
- Mounts declared in the legacy ``conf.py`` fallback anchor to
  ``confdir`` (the directory that holds ``conf.py``). This matches
  Sphinx's own conventions for ``conf.py``-relative paths.

Once anchored, **every** ``dir``, ``files`` and ``files_root`` path is normalised
*lexically*: made absolute and ``..`` segments collapsed, but symlinks
**kept**. That applies to paths that were already absolute too. The result
is the path a mounted page is recorded at -- what Sphinx reads it through,
what its warnings name, and what a tool computing the page's path relative
to the source directory sees (sphinx-needs' ``c.source.path``, for one). A
mount configured as ``../bazel-bin/gen`` records its pages as
``../bazel-bin/gen/<page>.rst``, the same on every machine, and the same
path `ubCode`_ computes, rather than the execroot path the ``bazel-bin``
link happens to point at.

Symlinks are followed only where a mount is *compared*, never recorded:
:ref:`path confinement <path-confinement>` resolves the bundle root and the
references it checks, which is what makes a bundle reached through a
symlink -- the canonical Bazel case -- confined correctly; and a mount whose
resolved root moves between two builds (``bazel-bin`` switched to another
build configuration) is re-read whole, even where the other configuration's
files are older than the last build.

In file-list mode a listed symlink keeps its own name: its docname comes
from the name you listed, and a relative reference in it is looked up beside
that listed path, among the files staged with it.

Up to 0.5.0 paths were recorded resolved (symlinks followed), so a mounted
page's path, and every message about a mount, named the link's target.

A path-resolution rule that surprises is worse than one that is verbose,
so prefer absolute paths (or the TOML-anchored form) when a project is
bundled across unusual directory layouts.

.. note::

   Because the anchored, absolute paths are what the extension hands to
   Sphinx as the ``mounts`` config value, **relocating or renaming the
   checkout changes that value and forces a full environment rebuild**,
   even when nothing about the project actually changed. That is the same
   mechanism that makes editing ``ubproject.toml`` correctly invalidate the
   cache, so it is a deliberate trade rather than an oversight. Editing
   only *comments* in the TOML changes nothing and correctly rebuilds
   nothing.

``sources_from_toml`` itself is documented as a path relative to
``confdir``, and that is how it should be used. It does also accept an
absolute path, and a relative one may climb out of ``confdir`` with
``..``; neither is rejected. Keep in mind that the TOML's own directory
then becomes the anchor for the mount paths inside it, which is easy to
lose track of once the file lives outside the documentation tree.

.. _source-formats:

Source formats: RST, Markdown, and anything Sphinx knows about
--------------------------------------------------------------

sphinx-mounts does not parse files itself — it only attaches them to
the project. File discovery iterates whatever extensions Sphinx has
registered in :confval:`sphinx:source_suffix`. By default that's
``.rst``; loading additional parser extensions in the host project's
``conf.py`` is all that's needed to mount other formats:

.. code-block:: python

   # conf.py
   extensions = ["sphinx_mounts", "myst_parser"]

With ``myst_parser`` enabled, a mount may contain Markdown files:

.. code-block:: toml

   # ubproject.toml
   [[source.mounts]]
   dir = "../shared-bundles/release-notes"
   mount_at = "_generated/release-notes"

.. code-block:: text

   ../shared-bundles/release-notes/
   ├── index.md
   └── 2026-q2.md

Sphinx then reads those ``.md`` files in place — same docname
namespace, same ``attach_to`` wiring, same incremental rebuilds. The
same mechanism extends to any other parser-backed extension a project
chooses to add (e.g. ``rst2myst``, ``sphinxcontrib-jupyter``,
project-specific custom parsers).

.. _file-discovery:

File discovery
--------------

Directory mounts are walked with `ignore-python
<https://pypi.org/project/ignore-python/>`__, the Python binding for the
Rust ``ignore`` crate that also drives `sphinx-codelinks`_ and `ubCode`_.
A single, well-tested library means an editor preview and the build see
the same set of mounted docs — no glob-syntax drift between tools.

Walk policy used by sphinx-mounts:

- ``.gitignore`` and ``.ignore`` files *inside* the mounted tree are
  honoured when the per-mount ``gitignore`` flag is ``true`` (the
  default). Set ``gitignore = false`` on a mount whose source is a
  sibling repository whose own ``.gitignore`` excludes content you
  still want to publish — release notes that have been gitignored
  out of the repo, build artefacts mounted from a cache, etc. Note
  that ``.gitignore`` only takes effect when the mounted tree is
  itself a git repository (per the Rust crate's contract).
- Parent directories are **not** scanned for ignore files,
  regardless of the ``gitignore`` setting. This matters for the
  canonical Bazel layout — the workspace's root ``.gitignore``
  typically excludes ``bazel-bin/``, but a mount rooted at
  ``bazel-bin/docs/`` must still see every generated file.
- The user's global git config and ``.git/info/exclude`` are **not**
  consulted, so builds are reproducible across machines.
- Directory symlinks are **not** descended unless
  :ref:`follow_links <follow-links>` is on; a file symlink is mounted either
  way.
- Hidden entries (dotfiles, ``.git/``) are skipped. File-list mode has no
  walker, so it has no such rule — but a listed file whose whole name is a
  suffix (``.rst``) would have no docname at all, and is rejected with
  ``mounts.empty_docname``.
- ``include`` entries are added as positive gitignore-style overrides
  (allowlist): if non-empty, only files matching at least one
  pattern reach Sphinx. ``exclude`` entries are added as negated
  overrides (``!pattern``). Both lists are evaluated relative to
  ``dir``. Patterns like ``**/*.rst``, ``internal/**``, or
  ``draft.rst`` work as you would expect from a ``.gitignore`` file.

Both keys, and ``gitignore``, are read **only in directory mode**. A
file-list mount has no walker — the ``files`` list *is* the selection — so
setting ``include`` or ``exclude`` on one has no effect at all, and is
reported as ``mounts.ignored_option``. To filter a tree, use ``dir``.

The override list is **last-match-wins**, which is the one place the
gitignore intuition misleads: a broad ``exclude`` beats a narrow
``include`` regardless of the order the keys appear in the TOML, because
all ``include`` patterns are added before any ``exclude`` pattern. So

.. code-block:: toml

   [[source.mounts]]
   dir = "../bundle"
   mount_at = "_g/b"
   include = ["keep.rst"]
   exclude = ["**/*.rst"]

mounts **nothing**. To keep one file out of a broad exclude, narrow the
exclude rather than trying to out-specify it with an include.

.. _follow-links:

Following directory symlinks: ``[source] follow_links``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The walk does not descend into a symbolic link to a directory, so a bundle
whose ``index`` lists ``linked/page`` -- ``linked`` a link to a directory
elsewhere -- loses the page, and its toctree reports a missing document.
Turn following on in the same ``[source]`` table the mounts live in:

.. code-block:: toml

   [source]
   follow_links = true

   [[source.mounts]]
   dir = "../bundle"
   mount_at = "ext"

``ext/linked/page`` is then mounted, **recorded at the path through the
link** (``../bundle/linked/page.rst``), as every mounted path is
(:ref:`path-anchoring`). It applies to every directory mount; a file-list
mount is not walked.

- It is the same ``[source] follow_links`` `ubCode`_ applies to its own
  walks, mounts included, so both read one file the same way. Across an
  :ref:`extend <toml-extend>` chain the nearest file setting it wins.
- Only a link the walk would enter is followed: a hidden one, a gitignored
  one, or one ``exclude`` or the host's ``exclude_patterns`` drop is not,
  and is never reported. The ignore files that count are those inside the
  mount -- in the mount root and the directories below it on the way to the
  link -- never one above the mount root. A ``.gitignore`` counts only in a
  repository, and one whose ``.git`` (or ``.jj``) is above the mount root is
  one: the bundle's own ``.gitignore`` then decides. A
  ``bazel-*`` pattern in ``exclude_patterns`` therefore also keeps the walk
  out of an output base behind such a link.
- :ref:`Path confinement <path-confinement>` follows the same links: a page
  reached through one may reference the files beside it, wherever the link
  points. A file behind a link the walk did not follow is not part of the
  bundle.
- A link **back into the host or the bundle** -- to the host's source
  directory, to the mount root, or to a directory above either -- is not
  followed, whatever its name: it would publish the host's pages, or the
  bundle's own, a second time under the mount. It is reported as
  ``mounts.walk_error`` naming the mount and the link, and the rest of the
  mount is mounted.
- A **loop** -- a link to a directory it is inside -- is reported the same
  way, once, and the looped part is skipped; a loop the walk would not enter
  anyway (hidden, excluded, or named by an ignore file inside the mount) is
  not reported.
- A **dangling** link -- its target gone, as a build system's convenience
  link is after a clean -- is skipped without a word.
- A link to any other directory is followed for every link that reaches it,
  so two links to one tree mount it twice; point links at the trees you
  mean to publish.
- Only the host's source directory, the mount root and the directories
  above them are guarded, so a link into a **subdirectory** of the host's
  source directory, or to **another mount's root**, publishes those pages a
  second time under the link, in both readers; exclude such a link.
- Repointing a followed link re-reads the pages behind it on the next build,
  even when the new target's files are older than the last build.
- Off (the default), a skipped directory link is noted in the ``-v`` log and
  nothing is reported.

**Mounts declared in conf.py** use the confval instead:

.. code-block:: python

   # conf.py
   mounts_follow_links = True

When the ``ubproject.toml`` describes the walk -- it declares the mounts, or
``follow_links`` itself -- the file wins, ``false`` when it does not set the
key, and a ``mounts_follow_links`` written to something else is ignored and
reported as ``mounts.follow_links_conflict``: other tools reading the file
cannot see ``conf.py``. Changing the setting either way rebuilds the
environment.

.. _host-exclude-patterns:

The host's ``exclude_patterns`` apply to directory mounts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The host's :confval:`sphinx:exclude_patterns` apply inside every directory
mount, matched against each file's path **relative to the mount root**
(``<tail><suffix>``): a file whose path there, or any directory above it,
matches one is not mounted, exactly as Sphinx drops a host file. One written
pattern means the same thing in the host and in every bundle, as in ubCode:

.. code-block:: python

   # conf.py
   exclude_patterns = [
       "_build",
       "**/internals/**",  # no internals/ page of any bundle, nor of the host below the top level
       "drafts",           # drafts/ at the host root and at every mount root
   ]

A pattern written against the logical path, such as ``ext/drafts`` for a
mount at ``mount_at = "ext"``, does **not** reach that mount: below the mount
root the file is ``drafts/...``. That is what lets a host make room for a
bundle that sits inside its own source directory -- ``exclude_patterns =
["parent/**"]`` beside ``{"dir": "parent", "mount_at": "parent"}`` keeps the
host walk from claiming the bundle's files, and the mount still publishes all
of them. `ubCode`_ does not read ``conf.py``: it needs the same pattern in
``ubproject.toml``'s ``[source] exclude``, and only that glob (not an ignore
file) makes it name the files by the mount as well. Without it, ubCode names
them by the host and reports the mount (``config.mount_overlap``).
A leading ``**/`` also matches at a mount's top level, so
``**/internals/**`` drops a bundle's top-level ``internals/`` too, although
Sphinx's own walk keeps a top-level ``internals/`` of the host (it does not
expand a leading ``**/``). Add ``internals/**`` to drop the host's as well.

If the patterns remove **every** file a mount would contribute, the mount is
reported as ``mounts.host_excluded``, naming it, one pattern that matched,
and whether that pattern is yours or one of Sphinx's built-in exclusions:
a host pattern is not the way to switch a bundle off. A mount that keeps at
least one file is not reported, and neither is a mount gated off by its
``if``.

A toctree that still references a removed page reports ``toc.excluded``
only when one of the host's patterns also matches the page's **logical**
path with the first registered suffix, ``<mount_at>/<tail><first
source_suffix>`` -- that is the one string Sphinx's toctree tests. With the
patterns above and a mount at ``mount_at = "ext"``, a reference to
``ext/internals/arch`` reads ``toc.excluded``.
A reference to a page removed by a directory pattern (``drafts``), by a
pattern for another suffix, or by a pattern the logical path does not match
reads ``toc.not_readable``, as a reference to a page that was never there
does -- and as it does for a host page in the same situations.

The patterns that apply are your ``exclude_patterns`` and Sphinx's built-in
ones (such as ``**/_sources``). ``templates_path`` and the builder's static
and extra paths (``html_static_path``, ``html_extra_path``) do **not**: they
name directories of the host, not exclusions, so a bundle's own
``templates/`` or ``_static/`` pages are mounted even when the host lists a
directory of that name. The patterns a false
:ref:`variant rule <variant-sources>` adds for the host are **not** applied
as host exclusions to mounts: a rule reaches a mount through its own
exclusion, anchored at the mount's ``dir``, and is reported as the rule's.

Two things deliberately do **not** apply:

- **A file-list mount** is an explicit request for the files it names, so
  the host's patterns do not remove any of them. To filter a tree, use
  ``dir``.
- **include_patterns** is not applied to mounts. A mount is its own
  inclusion: a host that narrows :confval:`sphinx:include_patterns` to its
  own pages would otherwise lose every mount it did not also list there.

.. _docname-derivation:

How a docname is derived
~~~~~~~~~~~~~~~~~~~~~~~~

A file's docname is ``mount_at`` plus a *tail*, and the tail is the file's
path with one matched source suffix removed:

- **Directory mode**: the tail is the file's path relative to ``dir``, so
  the bundle's directory structure is preserved.
- **File-list mode**: the tail is the file's *basename*. Subdirectories in
  the listed paths are dropped, giving a flat namespace under
  ``mount_at`` — which is why two listed files with the same basename
  collide.
- **File-list mode with** ``files_root``: the tail is the file's path
  relative to ``files_root``, as listed — see :ref:`files-root`.

The suffix removed is the **first** entry of
:confval:`sphinx:source_suffix` that the filename ends with, in the order
the parsers registered them — not the longest match. That is exactly what
Sphinx core does for the host ``srcdir``, so mounted and host files behave
alike, but it does mean a multi-dot suffix can be partly stripped: with
``source_suffix`` ordered ``.rst``, ``.txt``, ``.rst.txt``, the file
``a.rst.txt`` becomes the docname tail ``a.rst`` because ``.txt`` matched
first. If a project registers overlapping suffixes, register the longer
ones first.

Bundle discipline
-----------------

Each mount should be a *self-contained* tree of source files: relative
``:doc:`` and ``:ref:`` references only, no ``..`` escapes, no reliance
on host project labels or substitutions. This guarantees the bundle is
reusable across host projects and that the IDE/language-server view of
the project matches the build view.

**dir** must not contain the host ``srcdir``. Nothing detects this, and
no collision warning can fire — the docnames differ, because every host page
simply gains a second docname under ``mount_at``. The symptom is the whole
host project appearing twice in the output. Point ``dir`` at the bundle, not
at an ancestor of the documentation tree.

**Single attachment point.** This rule applies to both directory and
file-list mounts: the extension auto-wires *only* the ``entry_doc``
into the host toctree (see :ref:`toctree-integration`). The mount's
*entry doc* is therefore responsible for making every other doc in
the bundle reachable, typically via its own ``toctree`` directive.
For a directory mount this is usually the mount's ``index.rst`` /
``index.md`` listing its siblings; for a file-list mount, one of the
listed files plays the same role and explicitly references the
others. If a doc inside the mount is not reachable from the entry
doc, Sphinx will warn about an orphan; that warning is the contract,
not the extension's job to suppress. The one exception is a file-list
mount with :ref:`attach_each <attach-each>`, which attaches every listed
file directly and so needs no entry doc to reach them.

.. _path-confinement:

Path confinement: keeping file references inside the bundle
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Directives that reference files — ``literalinclude``, ``include``,
``image``, ``figure``, ``csv-table`` (``:file:``), ``raw`` (``:file:``),
``graphviz``, and diagram extensions like ``uml`` (sphinxcontrib-plantuml)
and ``mermaid`` (sphinxcontrib-mermaid) — resolve **relative paths**
against the document's own location. For a mounted doc, that location is
the bundle on disk, so a relative reference resolves *inside the bundle*,
exactly as it would when the bundle is built standalone. That location is
the page's path as recorded, through any directory symlink, and ``..`` is
collapsed against it before the file is opened, so a ``..`` after a directory
symlink means the symlink's own parent on every Sphinx version -- where Sphinx
8.2 and later, left to themselves, climb from the symlink's target. That holds
for ``include``, ``literalinclude``, ``image``, ``figure``, the ``download``
role, ``graphviz``, ``uml``, ``mermaid``, ``needimport`` and ``needreport``
(and their MyST forms); a host page, a reference starting with ``/`` and any
other directive keep Sphinx's own answer.

**What the bundle root is.** In directory mode it is ``dir`` — one root.
In file-list mode with :ref:`files_root <files-root>` it is ``files_root`` —
a directory you named, as ``dir`` is — plus the rule below for any listed file
whose directory resolves outside it (one behind a directory symlink).
Otherwise a file-list mount has one root **per listed file**: the parent
directory of each entry in ``files``, with duplicates collapsed (several
entries in one directory contribute one root) and ``files`` order preserved.
A reference is inside the bundle when it is under **any** of them.

That union is deliberately bounded on both sides:

- It is wide enough to fix the asymmetry a per-*document* rule had. A mount
  listing ``rn/index.rst`` and ``rn/notes/2026-q1.rst`` has the roots
  ``rn/`` and ``rn/notes/``, so ``notes/2026-q1.rst`` may reference
  ``../shared.txt`` — that file is under ``rn/``, a directory the mount
  named. Confining each document to its own parent instead made the verdict
  depend on how deep a file happened to sit: the reference *down* from
  ``index.rst`` into ``notes/`` passed while the mirror-image reference *up*
  from ``notes/2026-q1.rst`` was rejected.
- It is narrow enough that it can never admit a directory you did not name.
  In particular it is **not** the common ancestor of the listed files. An
  ancestor is driven arbitrarily wide by the ``files`` list itself: two
  entries in sibling subtrees would make their shared parent the root, and
  two entries on unrelated filesystem branches would make it ``/`` — at
  which point ``path_check`` permits every file on the machine.

So listing files from unrelated trees widens the bundle by exactly those
trees' directories, and nothing else.

Bundle roots are always **resolved** (symlinks followed) before
comparison, and so are the references being checked, so a bundle reached
through a symlinked directory is not an escape. This is what makes the
Bazel layout work, where ``bazel-bin`` is itself a symlink. Warnings
still name the mount by the path you configured, relative to ``confdir``
(``../bazel-bin/...``); an escape message also prints the resolved form of
the reference and of the root it was compared with, where those differ.

**A bundle whose files are symlinks is not an escape either.** A build
system that stages a bundle -- Bazel's sandbox and runfiles trees, its
external repositories, generated data under ``bazel-out`` -- makes the
mount root a real directory of per-file symlinks into a cache or an
execroot with a different spelling, so every reference resolves into that
other tree. A reference that resolves to the target of one of the bundle's
own files *is* that file, wherever it lives, and is accepted. The bundle's
own files are every file symlink under its root -- hidden, ignored or
excluded alike, as a real file under the root passes whatever the filters
say -- and, for a directory mount, every file behind a directory symlink
:ref:`follow_links <follow-links>` followed. A directory symlink the walk
did not follow brings in nothing. The check only looks for a mount that
has a reference outside its root.

Three reference shapes escape the bundle root:

- A **leading slash** (``/foo``) is "absolute from the source root" — for
  a mounted doc that is the **host** ``srcdir``, not the bundle. The same
  bundle would then read a different file in every host project.
- A path that **climbs out** with ``..`` (e.g. ``../../foo``) resolves to
  a location above the bundle root.
- A file reached through a **directory symlink inside the bundle whose
  target is outside it**. The path written in the directive looks perfectly
  local; only its resolved form reveals the escape, which is why the warning
  says so explicitly. When :ref:`follow_links <follow-links>` followed the
  link, what is behind it is part of the bundle, and this is not an
  escape.

A **file** symlink inside the bundle that points out of it is *not* reported:
it is exactly what a staged bundle is made of, and the two cannot be told
apart. Up to 0.5.0 it was reported, which made every staged
bundle fail the check.

Either way the bundle is no longer self-contained, and the outside file is
dragged into the host build — for asset directives Sphinx even copies it
into the host's ``_images`` / ``_downloads`` output, where it can collide
with the host project's own files.

``path_check`` controls the reaction, per mount:

.. code-block:: toml

   [[source.mounts]]
   dir = "/path/to/bundle"
   mount_at = "_generated/api-foo"
   path_check = "error"   # opt in to a hard stop without -W

- ``"warn"`` (default): log a ``mounts.path_escape`` warning naming the doc,
  the recorded and resolved paths, and the mount's bundle root(s). Like every
  other mount warning it is suppressible, and ``sphinx-build -W`` escalates it
  to a build failure — which is how a CI job turns it into a gate.
- ``"error"``: abort the build immediately instead. Use it where a hard stop
  is wanted without ``-W``.
- ``"off"``: disable the check for this mount.

To let a bundle reference one particular file, or the files of one folder,
outside it without relaxing the check for everything else, list them in
:ref:`path_check_allow <path-check-allow>`.

``"warn"`` is the default because it is what the rest of this extension does:
:ref:`warnings-and-errors` states the doctrine that every mount-specific
problem is a typed, suppressible warning which ``-W`` turns into a failure,
and an escaping reference is a mount-specific problem like any other. A hard
default also could not deliver the guarantee it implied — see the second limit
below.

The check is directive-agnostic: it inspects the files Sphinx records as
dependencies of each mounted doc, so it covers every file-referencing
directive — including ones from third-party extensions — without
enumerating them.

Two limits are worth knowing, because both follow from *where* in the
build the check runs (``env-check-consistency``) and neither is a bug you
can configure away.

**It detects, it does not prevent.** By the time the check runs, the
offending doc has already been read and parsed, and its doctree and the
environment have been written to disk. For content directives
(``include``, ``literalinclude``, ``csv-table``, ``raw``) the outside
text is therefore already inside ``.doctrees``. What a *failing* build
prevents — ``path_check = "error"``, or the default under ``-W`` — is the
*output*: it stops before the write phase, so no escaped asset is copied into
``_images`` / ``_downloads`` and no HTML ships. Treat ``path_check`` as a gate
on what gets published, not as a sandbox on what gets read.

**It is not evaluated on a build that reads nothing.** Sphinx runs the
consistency checks only when at least one document was read
(``if updated_docnames:`` in its builder), so an unchanged re-run prints
``no targets are out of date`` and skips them. What that means for a second
build depends on the mode:

- With the default ``"warn"``, a re-run over an untouched tree is
  **silent** — it reports success for a project the previous run flagged. So
  make the *first* build the CI gate, and use ``-E`` (or a clean output
  directory) if a run has to be self-contained. The same applies under
  ``-W``: the escalation only fires on a build that actually re-read the doc.
- With ``path_check = "error"`` there is nothing to slip through: the raised
  error propagates out of the build, and Sphinx deletes the cached
  environment on its way out. Every subsequent run therefore starts from a
  fresh environment, reads everything, and fires the check again. The failure
  is sticky until it is fixed. That is the one thing ``"error"`` buys over
  the default plus ``-W``.

This is also why a hard *default* was the wrong choice: it read as a standing
invariant and never was one.

A build where only the *host* changed does still fire the check for every
mounted doc, in both modes, because dependencies persist in the environment
and the bundle roots are recomputed on each build.

.. note::

   ``path_check`` is about references that *leave* the bundle. It says
   nothing about a much likelier collision *inside* one: two bundles (or a
   bundle and the host) that both ship ``diagram.png`` produce
   ``_images/diagram.png`` and ``_images/diagram1.png``, and which side
   gets the unsuffixed name depends on the order Sphinx reads the
   documents. That order follows the docnames, so **renaming or adding a
   mount can change the published asset URL of a page that has nothing to
   do with it**. Sphinx assigns those names, not sphinx-mounts, so there
   is nothing to configure here — but give bundles distinctive asset names
   (or a per-bundle asset subdirectory) if anything deep-links to
   ``_images``.

.. _path-check-allow:

Allowing files and folders outside the bundle: ``path_check_allow``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A bundle sometimes means to show a file from outside it — a package's
``BUILD`` file, a shared schema, a page of generated API documentation — and
the alternatives are a copy kept in step by hand, or ``path_check = "off"`` for
the whole mount. ``path_check_allow`` names the files, or the folders that hold
them, instead:

.. code-block:: toml

   [[source.mounts]]
   dir = "docs"
   mount_at = "guide"
   path_check = "error"
   path_check_allow = ["src/example/BUILD", "build/api/"]

A reference to ``src/example/BUILD`` now passes, and so does a reference to
any file below ``build/api/``, at any depth; a reference to the neighbour
``src/example/OTHER``, or to a file beside ``build/api/``, is still an escape.

- **The trailing** ``/`` **decides.** An entry ending with ``/`` names a
  folder, and allows every file below it; on Windows a trailing ``\`` does
  too. Any other entry names exactly one file. Mix the two in one list as you
  need. What an entry is comes from how you wrote it, never from what is on
  disk: an entry without the ``/`` that names an existing directory (or a link
  to one) stops the build and says to add the ``/``, and an entry with the
  ``/`` that names an existing file (or a link to one) stops it too.
- **No patterns.** An entry written with ``*`` or ``?`` stops the build: a
  pattern admits whatever it matches, which a list nobody re-reads can widen
  without anyone noticing. A folder entry admits exactly the folder you named.
  ``[`` and ``{`` are ordinary file-name characters — ``app/[slug]/BUILD``
  names that file — and the entry is judged as you wrote it, so a checkout
  whose own path holds one of these characters is fine. In ``conf.py`` an entry
  built as an absolute path (from ``__file__``, say) is written with the
  checkout's path in it, so there a ``*`` or ``?`` in that path stops the
  build: write the entry relative.
- **Anchored like** ``files``: relative to the ``ubproject.toml`` that declares
  the mount, or to ``confdir`` in ``conf.py``. A ``pathlib.Path`` cannot keep a
  trailing ``/``, so in ``conf.py`` write a folder entry as a string.
- **Compared as the rest of the check compares**: a file entry and a reference
  that resolve to the same file match, so an entry may name a symlink or its
  target. Only the resolved files are compared: a reference spelled
  ``src/link/../BUILD``, through a directory link elsewhere, is the file beside
  the link's target, not ``src/BUILD``. A folder entry is resolved as a bundle
  root is, and compared by whole path components, so ``build/api-old/`` is not
  below ``build/api/``; a file reached through a directory link inside the
  folder that points out of it is not below it either.
- **A staged folder works.** When the folder is a directory of file symlinks
  into another tree — a Bazel tree artifact in the sandbox — a reference to one
  of its files resolves out of it, and is still allowed: the target of one of
  the folder's own file links counts as below the folder, as a staged bundle's
  own files do (:ref:`bazel-staged-bundles`).
- **However wide.** A folder that holds the bundle, the host's source
  directory or ``confdir`` is allowed as written; it is your choice, and
  nothing is reported.
- An entry that does not exist is not reported — it may be generated later in
  the build — and neither is an entry nothing references.
- With ``path_check = "off"`` there is nothing to allow.
- ``path_check_allow`` never changes which pages are built, and copies nothing
  to the output beyond what the directives themselves copy.

`ubCode`_ honours the key too, folders included. A tool that does not know it
yet keeps reporting those references as escapes, but builds the same pages, so
the key is safe to adopt before every tool has it.

.. _needs-file-references:

File references from Sphinx-Needs directives
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

`Sphinx-Needs <https://sphinx-needs.readthedocs.io/>`__ contributes three
doc-relative file references, and they do not all behave alike. The example
project's ``showcase/needs`` bundle exercises all three, one page per
directive.

.. list-table::
   :widths: 26 22 26 26
   :header-rows: 1

   * - Reference
     - Resolved by
     - Sphinx dependency
     - Covered by ``path_check``
   * - ``needimport:: needs.json``
     - Sphinx ``relfn2path``
     - yes
     - yes
   * - ``needreport`` ``:template:``
     - Sphinx ``relfn2path``
     - no
     - no
   * - ``needuml`` / ``needarch`` PlantUML ``!include``
     - the PlantUML process
     - no
     - no

Only ``needimport`` records its file as a dependency, so only it is visible to
``path_check`` and to Sphinx's incremental rebuild. For the other two, keep
references bundle-relative by convention, and be aware that editing the
referenced file alone does not mark the page outdated — touch the ``.rst`` or
build with ``-E``.

The ``!include`` case has one further requirement. PlantUML resolves it in its
own working directory, which Sphinx-Needs must derive from the document's
**physical** source file; deriving it from the logical docname yields a
directory that does not exist for a mounted document, and the build fails with
the misleading ``plantuml command '...' cannot be run``. That needs
**sphinx-needs > 8.3.0** (see
`sphinx-needs#1749 <https://github.com/useblocks/sphinx-needs/issues/1749>`__).

One packaging note, unrelated to mounting: a ``needreport`` template is Jinja
*input*, not a document, yet conventionally carries an ``.rst`` suffix — so a
directory mount would walk it and publish an orphan page of unrendered Jinja.
List it under ``exclude``:

.. code-block:: toml

   [[source.mounts]]
   dir = "../showcase/needs"
   mount_at = "_generated/showcase/needs"
   exclude = ["report-template.rst"]

Files whose suffix is outside ``source_suffix`` — ``.puml``, ``.json`` — need no
exclude, since discovery never picks them up.

.. _variant-sources:

Variant-gated source selection: ``[[source.variant_sources]]``
--------------------------------------------------------------

sphinx-mounts is also the Sphinx-side reader for
``[[source.variant_sources]]`` — the shared ``ubproject.toml`` key that
decides **which files are part of the build for the current variant**. A
project with no mounts at all can install sphinx-mounts purely to have
``sphinx-build`` narrow its document set per variant, exactly as
`ubCode`_ does.

Each rule pairs a condition with a set of globs:

.. code-block:: toml

   # ubproject.toml
   [variants.data]
   edition = "basic"

   [[source.variant_sources]]
   if = "var.edition == 'pro'"
   files = ["reference/pro/**/*.rst"]

   [[source.variant_sources]]
   if = "'networking' in var.build.features"
   files = ["chapters/networking.rst", "specs/net/**"]

The rule, in one sentence:

   Every rule whose condition is **false** excludes its ``files``; a file
   no false rule matches is unaffected.

Equivalently, a file is in the build unless some rule matching it is false
— an AND over the conditions of every rule matching that file. Several
rules may name one file. **Order does not matter**, and rules only ever
*narrow*: they never pull in a file that discovery would not have found.

A removed file is not read at all. It produces no page, has no document
name, declares no needs, and nothing in it reaches search, ``objects.inv``
or cross-references. That is the difference from Sphinx-Needs' ``if``
*directive*, which gates content *within* a document that still exists.

Where the variant data comes from
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The conditions are evaluated against a merged **variant map**, declared in the
``[variants]`` table of ``ubproject.toml`` — a table of its own, which every
tool reading the file shares:

.. code-block:: toml

   [variants]
   data_file = "variants.json"      # a JSON object, loaded first

   [variants.data]                  # merged on top; wins on conflict
   edition = "basic"

``data_file`` is one path to a JSON file holding an object; ``data`` is an
inline table deep-merged over it, and either may be given alone. Sphinx-Needs
documents the same table from its side, including how it combines with
``conf.py`` and ``-D``:
https://sphinx-needs.readthedocs.io/en/latest/configuration.html#needs-from-toml-variants

**The legacy location is still read.** Before ``[variants]`` existed, the same
two values lived in the ``[needs]`` table, as ``variant_data_file`` and
``variant_data``:

.. code-block:: toml

   # the legacy location, still read
   [needs]
   variant_data_file = "variants.json"

   [needs.variant_data]
   edition = "basic"

**One location is read, whole.** When ``[variants]`` holds ``data`` or
``data_file``, both values come from ``[variants]``, and a ``variant_data`` or
``variant_data_file`` left in ``[needs]`` is ignored: a file from one table is
never merged under an inline table from the other. Only the top-level tables
are read — ``needs_from_toml_table`` is a Sphinx-Needs option, and its prefix
does not apply here.

sphinx-mounts reads that map through the shared ``ub-project`` package rather
than depending on Sphinx-Needs, so the rules work whether or not Sphinx-Needs is
installed. When it *is* installed, its own resolved map is used instead, so the
two tools cannot disagree about which documents exist.

**What is reported, and when.** Only when Sphinx-Needs is not installed, or is
installed but not in ``extensions``: when it is loaded, it reports on the file it
reads, and a second report would be noise.

- Both locations set: one ``mounts.variant_data_location`` warning per ignored
  ``[needs]`` key.
- A key in ``[variants]`` other than ``data`` and ``data_file``: a
  ``mounts.unknown_key`` warning, and the key is ignored.
- Data read from the legacy location: one line per key with
  ``sphinx-build -v``, and no warning.

Both warnings fail a ``-W`` build, and each can be suppressed on its own (see
:ref:`suppressing-mount-warnings`). A ``variants`` or ``needs`` key that is not
a table, a ``data`` that is not a table, a ``data_file`` that is not one
non-empty path, or a data file that is missing or does not hold valid variant
data fails the build (``mounts.variant_data_unreadable``) whenever sphinx-mounts
reads the variant data — that is, when the file declares a variant-gating key and
Sphinx-Needs is not loaded or resolved an empty map.

.. note::

   The reader takes the map from Sphinx-Needs whenever Sphinx-Needs is
   **installed**, so that the two tools cannot disagree — reading the file
   itself is for the case where nothing else computes one.

   A project that installs Sphinx-Needs but never points it at this file (no
   ``needs_from_toml``), or points it at another file, is therefore
   **refused**, not merely warned about, when this file declares variant data
   in either location: the map would be empty, every rule would report an
   unknown key and exclude, and the whole gated document set would disappear.
   The message names the one-line fix. A project that supplies a non-empty map
   from ``conf.py`` or ``-D`` instead is unaffected; an EMPTY ``conf.py`` map
   beside a non-empty ``[variants]`` is refused on a Sphinx-Needs before 9.0.0
   (it never read the table), as below.

   The same holds for a Sphinx-Needs that **is** pointed at this file but did
   not read its ``[variants]`` table: a release before 9.0.0 does not read it, a
   later one does not when it could not load the file's ``[needs]`` table (its
   ``needs.config`` warning says why), and any release whose
   ``needs_from_toml_table`` sends it to ``[<prefix>.variants]`` reads that one
   instead. It resolves an empty map where the file yields a non-empty one, and
   the build is refused with a message naming the cause and the fix — upgrade
   Sphinx-Needs and fix any ``[needs]`` error it reports, or keep the two keys in
   ``[needs]`` until you can; or move the table under the prefix. When
   Sphinx-Needs is pointed at this file, a key overridden with ``-D``
   (``needs_variant_data_file`` or ``variant_data_file``, ``needs_variant_data``
   or ``variant_data``) is removed from both locations before the check reads
   the file, exactly as Sphinx-Needs removes it; an override therefore cannot
   make this check fire. Because the key is removed as Sphinx-Needs 9.0 removes
   it, on an older Sphinx-Needs an override of ``variant_data`` or
   ``needs_variant_data`` also drops a ``[variants.data]`` that release never
   read. A file Sphinx-Needs is not reading keeps every declaration.

   One mid-migration shape is not caught: **both** locations set, and a
   Sphinx-Needs before 9.0.0 pointed at the file. Both tools then use
   ``[needs]``, and ``[variants]`` is lost with no more than the per-rule
   warnings — unless a ``-D`` empties the ``[needs]`` map, in which case the
   check above reads ``[variants]`` and refuses. Finish the move, or require
   Sphinx-Needs 9.0.0 or later.

   The sibling corner has no diagnostic and is worth knowing about:
   :ref:`sources-from-toml` and ``needs_from_toml`` may point at **different
   files**, in which case the rules come from one and the variant map from the
   other. Point both at the same file unless you mean otherwise.

**Two anchors, and they are different on purpose.** A relative data file:

- declared in ``ubproject.toml`` — ``[variants] data_file``, or the legacy
  ``[needs] variant_data_file`` — resolves against **the directory holding
  that TOML file** (so the file stays self-describing when it moves as a
  unit — the same rule mount paths follow, see :ref:`path-anchoring`);
- declared in ``conf.py`` as ``needs_variant_data_file``, or overridden with
  ``sphinx-build -D``, resolves against **confdir**.

.. note::

   On Sphinx-Needs 8.3.1 and earlier, a ``-D needs_variant_data_file=…``
   override reaches sphinx-mounts but is **not** applied by Sphinx-Needs'
   own ``if`` directives, because that release resolves the variant map
   later in the build than the override is read. A project on that version
   can therefore have the two tools disagree about the map when — and only
   when — the file is overridden from the command line. This is a
   Sphinx-Needs-side limitation that sphinx-mounts neither creates nor
   fixes; upgrading Sphinx-Needs resolves it.

What the globs mean
~~~~~~~~~~~~~~~~~~~

``files`` patterns are anchored at the project's source root and use the
same dialect as the corresponding ``[source]`` key in ubCode. Two
consequences are worth knowing before writing a rule.

**A pattern with no path separator matches by file name, at every depth.**
``files = ["internal.rst"]`` gates *every* ``internal.rst`` in the project
— and in every mounted tree — not one file. Give a pattern a path
(``reference/internal.rst``) to gate one place.

**A pattern that carries a separator is root-anchored**, which is the
opposite of the intuition the rule above creates. ``pro/**`` gates nothing
unless ``pro/`` sits at the source root.

.. note::

   **Variant rules do not gate a file-list mount** — one declared with
   ``files = [...]`` rather than ``dir`` — in *either* reader, under any rule
   spelling. A file-list mount's entries are an explicit request for named
   files and bypass pattern matching entirely, so there is nothing for a rule
   to narrow. Use a **directory mount** for a bundle that has to be gateable.

   It is stated here rather than reported per build because ubCode is silent
   about it too, and a diagnostic only one reader emits is itself a difference
   between the two.

Four spellings are **refused**, and each refusal fails the whole
configuration rather than skipping its rule:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Spelling
     - Why
   * - ``{a,b}`` alternation
     - Alternation for one engine, three literal characters for another.
       Write one pattern per alternative.
   * - a ``..`` climb
     - Gate files inside the project; gate an external tree from the mount
       that contributes it.
   * - an absolute path
     - Rule globs are relative to the folder holding ``ubproject.toml``.
   * - ``?`` beside a path separator
     - ``?`` may cross a separator in one engine and never does in another,
       so the pattern has no faithful spelling for every reader. Write the
       segment out in full, or use ``**``.

Refusing rather than skipping is deliberate. Skipping a rule leaves every
file it names in the build — **including the files its other, perfectly
valid patterns name** — behind a diagnostic the project could suppress.
For a key whose only purpose is keeping content out of a build, failing
open is the one outcome that must not be possible.

The condition
~~~~~~~~~~~~~

``if`` holds a Python-*like* expression over the variant map. It supports
comparisons (``== != < <= > >=``), membership (``in`` / ``not in``, with a
list literal on the right), ``is None`` / ``is not None``,
``.startswith(…)`` / ``.endswith(…)``, ``and`` / ``or`` / ``not`` with
parentheses, nested ``var.*`` access, and the literals ``True`` / ``False``.

Nothing is executed to evaluate it: the expression is parsed, checked
against that grammar, and then **interpreted** over the variant map. There
is no namespace object, no builtins, and no ``eval`` anywhere in the
extension.

.. important::

   **The grammar and its semantics are those of the other reader, not
   Python's.** The same ``if`` string decides which files two tools build, so
   where the two could disagree this one follows the other rather than
   CPython. The differences are small in number and consequential in effect:

   ``var.debug == 0`` is **false** when ``debug = false``, where Python says
   true — and ``var.debug != 0`` is **true**, where Python says false. A value
   is only ever compared with a value of the same kind: an integer against an
   integer or a float, a string against a string, a boolean against a boolean.
   Any other pairing is simply *false* rather than coerced.

   A few forms are **evaluation errors** rather than values, and an evaluation
   error excludes the rule's files: an ordering comparison against anything
   that is not a number (``var.debug > 0``), a list on either side of ``==``
   (``var.tags == var.build.features``), a wrongly-typed literal in a
   membership test (``2 in var.tags``), and ``'key' in var.some_table``.

   **Spelling matters too**, and this is the part most likely to catch you.
   A condition is accepted only if the other reader's own grammar can derive
   it: sphinx-mounts recognises the raw text with a port of that grammar
   before it parses anything, so a spelling only one of the two tools accepts
   is refused rather than guessed at.

   In practice that means ``not(x)``, ``x and(y)``, ``in['pro']``,
   ``var . name``, ``.upper( )``, ``.startswith( 'x' )``, a **trailing comma**
   in a list (``['pro',]``), a tuple (``('pro','x')``), a ``# comment``,
   a doubled ``not not``, parentheses around an *operand* (``var.count == (2)``),
   a non-ASCII field name, and numerals written as ``0x2`` / ``0b10`` / ``2_0``
   / ``.5`` are all configuration errors. That list is illustrative, not
   exhaustive — the rule is the grammar, not the list.

   Whitespace *is* free wherever that grammar allows it: ``var.count>=2``,
   ``[ 'a' , 'b' ]``, extra spaces, tabs, ``2.``, ``2e1``, ``-2`` and
   ``not (not (x))`` are all fine.

   String escapes are read that reader's way: ``\n``, ``\t``, ``\r``, ``\b``,
   ``\f``, ``\v``, ``\a``, ``\0``, ``\\``, ``\'`` and ``\"`` are decoded and
   everything else keeps its backslash, so ``'a\x41b'`` is six characters
   rather than four.

   The full tables are in `design/mapping-contract.md
   <https://github.com/useblocks/sphinx-needs/blob/master/packages/sphinx-mounts/design/mapping-contract.md>`__
   §12.5. If the two engines ever move to Python's semantics, they move
   together.

Two narrowings, both configuration errors:

**The condition must be a boolean.** A bare field (``var.debug``) is
refused — write ``var.debug == False``. So is a bare ``.upper()`` /
``.lower()`` call, which returns a string. A bare ``.startswith(…)`` /
``.endswith(…)`` **is** accepted, because it returns a boolean.

**Every field reference must be rooted at** ``var``. ``var.edition ==
'pro'`` is fine; a prefix-less ``edition == 'pro'`` is a configuration
error, as is any other bare name — ``build_tags`` included, which belongs
to ``only`` rather than to a variant condition. A field segment starting
with an underscore (``var._x``) is also refused here — ubCode instead
evaluates it, fails on the unknown key, and warns while excluding the
rule's files, so both tools keep the files out of the build and only the
severity differs.

Both narrowings exist because the same string is read by more than one
tool, and a form the two would evaluate differently is one rule string
producing two document sets.

.. note::

   The boolean literals are Python's ``True`` and ``False``, not TOML's
   ``true`` and ``false``: ``if`` holds an *expression*, not a TOML value,
   so a lower-case spelling is read as a **field name**. The error message
   says so and suggests the right spelling.

A condition that cannot be **evaluated** — an unknown ``var.*`` key is the
common case — is reported as ``mounts.variant_rule_unevaluable`` and the
rule's files are **excluded**. That is the safe direction for a rule whose
purpose is keeping content out.

.. admonition:: The grammar is a two-engine contract, expressed as data
   :class: tip

   ``tests/fixtures/variant_condition_conformance.toml`` in the repository
   is a vendored copy of ubCode's conformance corpus: 46 conditions with
   their verdicts and truth values, and the test suite runs every row. It is
   the shared **test-vector set**.

   It is not the whole grammar, and a reader implementing only it lands on
   Python's semantics — which are not these. The **contract** is
   ``design/mapping-contract.md`` §12.5: the accept-set, the lexical rules and
   the comparison semantics as tables, each mirrored on the other reader's
   shipped engine. A prose summary of a grammar is exactly the thing that turns
   out to be imprecise in the corner that matters, which is why both live as
   tables and as a 209-row parity suite.

Toctrees, and the ``-W`` posture
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``toctree`` entry naming a document this variant excluded would normally
warn — Sphinx is right that the document is missing. In a 150% model a
shared index listing every edition's pages is the normal shape, so
sphinx-mounts **reclassifies** those references: the record is reworded to
name the rule that removed the document, downgraded to INFO, and carries
``[mounts.variant_excluded_reference]``.

Three cases are covered: an explicit entry naming a rule-excluded host
document, an explicit entry naming a document under a narrowed mount, and
a ``:glob:`` entry whose only matches were excluded.

It is a downgrade, never a suppression. The record is still printed,
because it is the only place left where a rule that removed more than you
meant is visible — the file itself is gone from search, ``objects.inv``,
cross-references and the page tree. And it is exact: a reference to a
document **no rule mentions** still warns and still fails ``-W``, so a
genuine typo cannot hide behind this.

With that in place, ``sphinx-build -W`` on a correctly configured variant
build exits 0 — serially, under ``-j``, and under
``--exception-on-warning``.

.. warning::

   **A gating flip leaves the excluded page on disk.** Sphinx does not
   delete output for documents that have left the build, so after flipping
   a variant in a warm build directory the gated page is still there,
   still live, still reachable by URL — absent only from navigation,
   ``objects.inv`` and search. A per-variant CI that publishes
   ``_build/html`` from a shared directory **will ship it**.

   Build each variant into its **own** doctree and output directory, or
   run ``sphinx-build -E`` with a clean ``outdir``, whenever variants share
   a checkout. This is upstream Sphinx behaviour rather than anything this
   feature introduces, and it is the single most important operational
   consequence of using variant rules.

.. _variant-layout:

Where the rules may be anchored
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A rule glob is anchored at the project's **source root**; a Sphinx
``exclude_patterns`` entry is anchored at ``srcdir``. sphinx-mounts
supports the layouts where those two coincide, which is the default:
``ubproject.toml`` beside ``conf.py``, with ``srcdir`` equal to
``confdir``.

When they differ — ``conf.py`` in ``docs/`` and the sources in
``docs/source/``, say — either move ``ubproject.toml`` beside the source
directory, or declare that directory as the source root in the file you
already have:

.. code-block:: toml

   # docs/ubproject.toml
   [source]
   dir = "source"

.. warning::

   ``dir`` is a **string**, not an array: it names one source root, and the
   sibling tools reading this file reject any other shape. And it is *their*
   **discovery root** as well, so choose a value that is right for them too —
   widening it to the repository root to satisfy a Sphinx-side check would
   make them index the whole repository.

   The deprecated ``[project] srcdir`` is honoured as the anchor when
   ``[source] dir`` is unset, with the same precedence the sibling tools use.

   An empty ``dir = ""`` counts as unset here, so ``[project] srcdir`` or the
   file's own directory applies; ubCode reads it as the directory of the file
   that sets it, a known difference.

   In a file that :ref:`extends <toml-extend>` another, each of the two keys is
   resolved at the directory of the file that sets it; with neither set, the
   source root is the directory of the file that declares the rules. Rules kept
   in a shared base in another directory therefore need ``[source] dir`` in the
   file that extends it.

Without one of those, the configuration is refused with a message naming both
directories and both remedies. Silently gating a root that happens to coincide
is the failure the whole key exists to prevent. A source root that is also a
**mount** root is not a layout problem: that one is reached through the
mount's own walk.

A rule that would remove the root document
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A rule that is **false for the current variant** and whose pattern would
exclude ``root_doc`` is a hard configuration error. The root document is
what the navigation tree and the document ordering are built from, so a
build without it is not a smaller site — it is a build Sphinx aborts, with
a message blaming the source directory for something that is really an
exclusion.

Note the difference between this refusal and the glob-dialect ones above.
This one is variant-*dependent*: a rule matching the root document is
perfectly legal while its condition holds, so ``files = ["**"]`` with a
true condition is a valid "this whole tree, this variant only". A refused
glob spelling is variant-*independent* — it is unusable in every variant,
so it is refused before any condition is evaluated, and you fix it once.

.. _mount-gating:

Gating a whole mount: ``if`` on a mount entry
---------------------------------------------

The second variant-gating key, and the blunter of the two. A
:ref:`variant rule <variant-sources>` narrows a *file set* by glob; an ``if``
on a mount entry removes a **whole bundle**.

.. code-block:: toml

   # ubproject.toml
   [variants.data]
   edition = "basic"

   [[source.mounts]]
   dir = "../bundles/reference-pro"
   mount_at = "reference/pro"
   attach_to = "index"
   if = "var.edition == 'pro'"        # gated off for edition = "basic"

   [[source.mounts]]
   dir = "../bundles/reference-basic"
   mount_at = "reference/basic"
   attach_to = "index"
   if = "var.edition == 'basic'"      # this one is built

Note the two **distinct** ``mount_at`` prefixes. Pointing both bundles at one
prefix works and is a natural thing to reach for, but it costs the gated
bundle's attribution — see :ref:`mount-gating-contest` below before writing it.

The rule, in one sentence:

   A mount whose ``if`` is **false** for the current variant contributes
   nothing — no documents, no toctree wiring, and no diagnostics of its own.

The bundle is out of the build, not merely unwired. Its ``attach_to`` is a
no-op, its pages have no docnames, and every problem a live mount could have
had — an absent bundle root, a contested docname, an occupied ``mount_at`` —
is hypothetical and goes unreported. Those are all warnings, so reporting
them would fail ``sphinx-build -W`` on a project whose only sin is gating a
bundle its CI has not checked out.

The condition is the **same grammar** as a variant rule's ``if``, read by the
same validator and evaluated over the same
:ref:`variant map <variant-sources>` — everything that page says about the
grammar, its departures from Python, and where the map comes from applies
here unchanged. A condition outside the grammar is a configuration error, and
the message lists every offender from **both** keys at once.

Both mount modes are gated
~~~~~~~~~~~~~~~~~~~~~~~~~~

``if`` gates a ``files`` mount exactly as it gates a ``dir`` one.

.. note::

   That is the opposite of what :ref:`variant rules <variant-sources>` do, and
   the difference is worth reading twice. **No rule narrows a file-list
   mount**, in either tool — a ``files`` mount's entries are an explicit
   request for named files and bypass pattern matching entirely — and this key
   does not change that. What it adds is the ability to drop such a mount
   *whole*, which needs no pattern matching at all.

A project with no rules can still gate mounts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Nothing else has to be declared: a ``[[source.mounts]]`` array and a variant
map are enough.

The layout restriction that applies to :ref:`rule globs <variant-sources>` —
``ubproject.toml`` beside the source directory, or ``[source] dir`` naming it —
does **not** apply to a mount ``if``, because there is no glob to anchor. A
project whose ``conf.py`` lives in ``docs/`` and whose sources live in
``docs/source/`` can gate mounts without declaring anything extra.

Every failure keeps the bundle out
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :widths: 45 55
   :header-rows: 1

   * - What happened
     - What you get
   * - the condition is **false**
     - the mount is gated off; ``mounts.mount_gated`` (INFO)
   * - the condition is **outside the grammar**, or is not a string
     - the whole configuration is refused, listing every offending rule
       *and* mount condition at once
   * - the condition **cannot be evaluated** — an unknown ``var.*`` key is
       the usual cause
     - the mount is gated off; ``mounts.variant_rule_unevaluable``
   * - the condition is declared where **nothing evaluates** it — any of
       four routes: ``sources_from_toml = None``; no ``ubproject.toml``;
       variant data that could not be read; or a mount that reached the
       parser without passing this reader at all, through a
       ``config-inited`` handler between priorities 450 and 500 or a
       ``MountConfig`` built with the internal gate field set
     - the mount is gated off; ``mounts.mount_gate_unevaluable``, with a
       remedy naming that route

A gating key that published a bundle whose condition it could not evaluate
would be doing the one thing the key exists to prevent, so every row ends with
the bundle out.

A gated mount is always reported
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``mounts.mount_gated`` fires once per gated-off mount **whether or not
anything in the project references the bundle**:

.. code-block:: text

   sphinx-mounts: [[source.mounts]][0] (if = "var.edition == 'pro'") is false
   for this variant, so the whole mount is gated off — it contributes no
   documents, wires nothing into a host toctree, and toctree references to its
   pages are downgraded. [mounts.mount_gated]

A variant rule names a glob you wrote beside the files it removed. A mount
``if`` can remove hundreds of pages that live in another repository, and if
nothing in the host happens to reference them there is no other signal at all.

It is an **INFO** record rather than a warning, because gating is what you
asked for: ``sphinx-build -W`` passes on a correctly gated build, in either
variant, serially and under ``-j`` — unless a gated mount's docname is
contested, which is the one exception and has its own section
(:ref:`mount-gating-contest`).

Toctrees, and the ``-W`` posture
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``toctree`` entry naming a page in a gated bundle is reworded to name the
mount and its condition, downgraded to INFO, and carries
``[mounts.variant_excluded_reference]`` — exactly as a
:ref:`rule-excluded reference <variant-sources>` is. It is a downgrade, never
a suppression, and it is exact: a reference to a document no rule and no gate
explains still warns and still fails ``-W``.

The exception is a **contested** gated mount, below.

.. _mount-gating-contest:

When two mounts share a ``mount_at``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Pointing a pro bundle and a basic bundle at the *same* ``mount_at``, with
mutually exclusive conditions, is a natural thing to write. It works — exactly
one of them is built — but it has a cost worth knowing before you choose it.

Both bundles almost certainly contain an ``index``, so both would supply the
same docname. The gated bundle therefore hits the ordinary
:ref:`docname collision <warnings-and-errors>` rule, which skips a **whole**
mount rather than one file, and its attribution comes out **empty** — not just
for the contested page but for its uncontested siblings too. A ``toctree``
entry naming one of those siblings is then an ordinary
``toc.not_readable`` warning, and ``sphinx-build -W`` fails in that variant.

The build says so. The ``mounts.mount_gated`` record names the contested
docname:

.. code-block:: text

   sphinx-mounts: [[source.mounts]][0] (if = "var.edition == 'pro'") is false
   for this variant, so the whole mount is gated off — … Attribution
   suppressed: docname(s) contested by the live build (first:
   'reference/index'), so toctree references into this bundle are reported as
   ordinary missing-document warnings rather than downgraded.
   [mounts.mount_gated]

**Give each bundle its own** ``mount_at`` **and the cost disappears**: nothing
is contested, every gated page is attributed, and ``-W`` passes in both
variants. If you need one shared prefix, keep the host's shared index to pages
that exist in every variant.

Why not just drop the contested docname and keep the siblings? Because whether
the gated mount would have supplied those siblings in the variant where it is
live depends on which mounts are live *there* — and if the contest is
permanent (the host owns the docname, say), the mount is skipped in every
variant and those siblings exist in none of them. Attributing a page that no
variant builds is a phantom, and a phantom silences a genuine warning. The
conservative direction is taken on purpose.

.. warning::

   **The stale-output caveat of** :ref:`variant-sources` **applies here, and
   matters more.** Sphinx does not delete output for documents that have left
   the build, so flipping a gate in a warm output directory leaves a whole
   bundle's pages on disk — live, URL-reachable, and absent only from
   navigation, ``objects.inv`` and search. Build each variant into its own
   doctree and output directory, or use ``-E`` with a clean ``outdir``.

Limitations
~~~~~~~~~~~

- **A ``conf.py``-declared** ``MountConfig`` **instance cannot carry**
  ``if``. It is a Python keyword, so no dataclass field can be named for it.
  A ``conf.py`` mount written as a plain ``dict`` is read like any TOML table,
  and TOML is the primary config target.
- **A gated-off mount that provides** ``root_doc`` **is not guarded.** The
  root-document refusal runs at configuration time and cannot know what a
  mount will produce, so gating a root mount that supplies the project's
  ``index`` leaves Sphinx to abort with a message blaming the source
  directory. The same limitation applies to a rule-narrowed mount.
- **A gated mount whose docname the host or a live mount also provides
  attributes nothing**, including its other pages, so a toctree reference into
  such a bundle warns rather than being downgraded and ``-W`` fails in that
  variant. See :ref:`mount-gating-contest` for the whole story and the
  one-line fix.
- **The same is true of every other whole-mount skip**: an occupied
  ``strict_mount_at``, a bundle root that is not on disk, a listed file with no
  registered suffix. The absent-root one is worth knowing about, because gating
  a bundle your CI has not checked out is a perfectly normal reason to gate —
  its pages are absent, the absence itself is not reported, and a reference to
  them warns genuinely. The ``mounts.mount_gated`` record names the skip in
  every case, so the warning is always traceable back to the gate.

.. warning::

   **This key requires a matching** `ubCode`_, **and vice versa.** Neither tool
   can detect the other's version at build time, so the release notes are the
   mechanism. A reader too old for the key reports it as an unknown key and
   **builds the bundle anyway** — under ``sphinx-build -W`` that is a failed
   build, and without it a published bundle you gated. The two tools ship the
   key in coordinated releases for exactly that reason.

.. _warnings-and-errors:

Warnings and errors
-------------------

sphinx-mounts distinguishes two classes of problems:

**Hard errors — the configuration is unreadable.** Malformed TOML, wrong
types and contradictory options are reported as ``Extension error``
messages and abort the build. sphinx-mounts cannot proceed at all when the
configuration is uninterpretable, so these errors are deliberately *not*
suppressible.

An unknown *key* is the exception, and deliberately so: it is reported as
``mounts.unknown_key`` and ignored. A ``ubproject.toml`` is shared with
tools on independent release cadences, so a key this reader does not model
is routine — and aborting on it would take down every build of the project
on every older sphinx-mounts, including builds the key would not have
changed. A misspelled key is still a mistake, which is why it is reported
rather than passed over in silence.

**Paths in messages are relative to confdir.** Every path a mount warning
or error names -- the mount's ``dir`` or ``files`` in its label
(``mounts[0] (dir=../bundles/api)``), a missing or unusable file, both
claimants of a docname, an escaping reference and its bundle root, the
TOML file a mounts array or a mount ``if`` is read from -- is printed
relative to the directory holding ``conf.py``, climbing out of it with
``..`` where needed, with ``/`` as the separator on every platform, and
absolute only where no relative form exists (a path on another drive, on
Windows). Two kinds of message still print a
path in full: a TOML file that cannot be read, or holds a key of the wrong
type, is named as the shared ``ub-project`` reader names it; and the
refusals of :ref:`variant rules <variant-sources>`
(``mounts.variant_glob_dialect``, ``mounts.variant_layout``, a malformed
``[[source.variant_sources]]``) name their files and directories as
resolved. So one defect prints one message on
every checkout and CI runner, and a pasted warning does not carry your
machine's layout. Where Sphinx itself locates a message, at the start of the
line, it keeps the document's absolute path (see
:ref:`diagnostic-locations`).

**Warnings — mount-specific problems.** Everything that affects a single
mount is reported as a warning, the build continues with the **whole
mount skipped** (so the host project is left completely untouched — no
partial mounts, no orphaned siblings, no dangling toctree references),
and the first provider of a docname wins. Every such warning carries the
warning ``type`` ``mounts`` with a per-problem ``subtype``, so it can be
identified as coming from sphinx-mounts, suppressed selectively (or all
at once), and escalated to a failed build:

.. list-table::
   :widths: 30 70
   :header-rows: 1

   * - Warning type
     - Meaning
   * - ``mounts.attach_to_missing``
     - ``attach_to`` references a docname that does not exist
   * - ``mounts.deprecated_confval``
     - ``mounts_from_toml`` is written in ``conf.py`` or with ``-D``; it is honoured, and renaming
       it to :ref:`sources-from-toml` is the whole migration
   * - ``mounts.deprecated_location``
     - the mounts array is declared as top-level ``[[mounts]]`` rather than
       ``[[source.mounts]]``; it still loads, identically
   * - ``mounts.docname_conflict``
     - a mount would shadow a docname already provided by the host
       project or an earlier mount, **or** two of the mount's own files
       map to one docname; the whole mount is skipped
   * - ``mounts.empty_docname``
     - a file-list entry's name is nothing but a registered suffix (e.g. a
       file called ``.rst``), so it has no docname; the whole mount is
       skipped
   * - ``mounts.follow_links_conflict``
     - ``mounts_follow_links`` is set in ``conf.py`` to something other than
       what the ``ubproject.toml`` describing the mounts says (its
       ``[source] follow_links``, ``false`` when unset); the file wins. See
       :ref:`follow-links`
   * - ``mounts.host_excluded``
     - the host's ``exclude_patterns`` remove every file a directory mount
       would contribute; nothing of it is mounted
   * - ``mounts.ignored_option``
     - a file-list mount sets ``include`` or ``exclude``, which only
       directory mounts read; the keys have no effect
   * - ``mounts.missing_path``
     - a configured ``dir`` / ``files`` path does not exist on disk, or
       exists but is the wrong kind -- a ``dir`` that is a file, a listed
       file that is a directory -- and the message says which; the whole
       mount is skipped. A symlink is judged by its target, so a dangling
       one does not exist
   * - ``mounts.mount_at_occupied``
     - ``strict_mount_at`` is set and the host already has a directory
       at the mount point; the whole mount is skipped
   * - ``mounts.mount_gate_unevaluable``
     - a mount declares :ref:`if <mount-gating>` and **nothing evaluates
       it** — ``sources_from_toml = None``, no ``ubproject.toml``,
       unreadable variant data, or a mount that reached the parser
       without passing this extension's reader; the whole mount is gated
       **off**
   * - ``mounts.path_escape``
     - a mounted doc references a file outside its bundle root (the default
       ``path_check = "warn"``; ``"error"`` aborts instead of warning)
   * - ``mounts.reference_lookup_unreachable``
     - Sphinx 8.2 or later only: a relative reference from a mounted page cannot be
       resolved beside the page's recorded path, because another extension replaced
       Sphinx's ``relfn2path`` without delegating, registered a class of its own
       (not a subclass of Sphinx's or the plugin's) for one of the directives that
       resolve such a reference, or disconnected Sphinx's image or download
       collector, or because a loaded plugin lacks the function sphinx-mounts wraps;
       reported once per build, and those references resolve as Sphinx resolves
       them
   * - ``mounts.toctree_index``
     - ``toctree_index`` exceeds the number of toctrees in the
       ``attach_to`` document; the mount is left unwired and its docs are
       marked as orphans, so no ``toc.not_included`` follows
   * - ``mounts.unknown_key``
     - a mount entry or a :ref:`variant rule <variant-sources>` carries a
       key this reader does not model, or the ``[variants]`` table does; the
       key is ignored and the rest of the entry is honoured
   * - ``mounts.unknown_suffix``
     - a file-list entry has no extension registered in
       ``source_suffix``; the whole mount is skipped
   * - ``mounts.variant_data_location``
     - Sphinx-Needs is not installed or not in ``extensions``, and
       ``ubproject.toml`` sets the variant
       data both in ``[variants]`` and in the legacy ``[needs]`` keys;
       ``[variants]`` is read, and each ignored ``[needs]`` key is reported
   * - ``mounts.variant_rule_dropped``
     - a variant rule lists no files, so it gates nothing; the rule is
       dropped and the document set is unchanged
   * - ``mounts.variant_rule_unevaluable``
     - a variant rule's or a mount's condition could not be evaluated
       against the variant data (an unknown ``var.*`` key is the usual
       cause); the rule's files, or the whole mount, are **excluded**
   * - ``mounts.walk_error``
     - part of a directory mount's tree is not walked — while
       :ref:`following links <follow-links>`, a link back to the host's
       source directory, to the mount root or above either, or a loop; or an
       unreadable directory; that part is skipped and **the rest of the
       mount is mounted**

Four codes name a *hard* failure rather than a warning, so they cannot be
suppressed and appear only in an ``Extension error`` message:
``mounts.variant_glob_dialect`` (a rule glob spelling no reader can share),
``mounts.variant_layout`` (rules declared where no glob can be anchored),
``mounts.variant_root_doc`` (a false rule would remove the root document)
and ``mounts.variant_data_unreadable`` (there is no usable variant map: the
variant data sphinx-mounts reads is malformed — a ``variants`` or ``needs`` key,
or a key inside them, of the wrong type, or a data file that is missing or not
valid variant data — and nothing else will stop the build for it; or
Sphinx-Needs is installed and resolved an empty map for a file that declares
variant data, because it was never pointed at this file, reads another one, or
did not read ``[variants]``; or ``needs_variant_data_file`` is not a path at all). Two more mark an **INFO** record rather than a
warning: ``mounts.variant_excluded_reference``, the :ref:`downgraded toctree
reference <variant-sources>`, and ``mounts.mount_gated``, the record of a
:ref:`gated-off mount <mount-gating>`.

.. _suppressing-mount-warnings:

Suppressing and escalating mount warnings
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Mount warnings are regular Sphinx warnings, so the standard Sphinx
mechanisms apply. Suppress one problem (or all of them) in ``conf.py``
via :confval:`suppress_warnings <sphinx:suppress_warnings>`:

.. code-block:: python

   suppress_warnings = [
       "mounts",                  # every sphinx-mounts warning
       "mounts.docname_conflict", # …or just this one problem
   ]

Sphinx matches warning types exactly (``type``, ``type.*``, or
``type.subtype``). Listing ``"mounts"`` silences every sphinx-mounts
warning at once, while ``"mounts.docname_conflict"`` silences only that
one; individual subtypes and the whole extension can be mixed freely.

To turn any mount problem into a hard build failure instead, build with
``sphinx-build -W`` (warnings as errors) — the warning then fails the
build exactly where the problem occurs. This is the escalation path for
users who want mount conflicts or missing bundles to break CI rather
than degrade the docs.
