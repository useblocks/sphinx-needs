.. _changelog:

Changelog
=========

Unreleased
----------

- ‼️ On Sphinx 8.2 and later, a relative reference from a mounted page is resolved beside the
  page's recorded path, ``..`` collapsed by string
  (`sphinx-needs#2716 <https://github.com/useblocks/sphinx-needs/issues/2716>`__), as the page
  itself is recorded and as ubCode resolves it. Sphinx 8.2 resolves the join itself, so below a
  directory link -- a bundle root such as ``bazel-bin``, or a directory a followed walk entered
  -- ``../x.txt`` used to mean the link target's parent: another file could be included, and a
  reference that stays in the bundle was reported as an escape. It now means the link's own
  parent, for ``include``, ``literalinclude``, images, downloads, ``graphviz``, ``uml``,
  ``mermaid``, ``needimport`` and ``needreport :template:``; the file is still read through the
  link. Host pages, ``/``-rooted references and other directives keep Sphinx's own answer.
  Sphinx 7.4 to 8.1 already resolved this way and see no change. On Sphinx 8.2 and later, another
  extension that keeps these references from reaching sphinx-mounts is reported
  (``mounts.reference_lookup_unreachable``).
- ‼️ A file symlink inside a bundle that points out of it is no longer reported as an escape
  (``mounts.path_escape``): it is exactly what a staged bundle is made of, and the two cannot
  be told apart. ubCode applies the same rule.
- ‼️ A file of an ``extend`` chain that declares the mounts array in both spellings,
  ``[[source.mounts]]`` and the deprecated top-level ``[[mounts]]``, stops the build naming
  that file even when a nearer file replaces its array, as ubCode refuses it. Only the file
  the array was taken from used to be checked.
- ‼️ A mount records its paths as written -- anchored, ``..`` collapsed, symlinks kept --
  rather than resolved (`sphinx-needs#2450 <https://github.com/useblocks/sphinx-needs/issues/2450>`__),
  as ubCode does. A page mounted from ``dir = "../bazel-bin/gen"`` is now at
  ``../bazel-bin/gen/page.rst`` relative to the source directory, on every machine, where it
  used to be at wherever the link pointed: that is the path Sphinx reads it through and
  reports in warnings, and the one sphinx-needs records as a need's source (``c.source.path``),
  so a filter on it selects the same needs in both tools. In file-list mode a listed symlink
  keeps its listed name as its docname, and its relative references are looked up beside it.
  Symlinks are still followed to confine references to the bundle, and a mount whose resolved
  root moves between builds (``bazel-bin`` switched to another configuration) is re-read
  whole. The build environment version changes, so the first build after upgrading reads
  everything.
- ✨ ``files_root`` on a file-list mount keeps the listed files' tree
  (`sphinx-needs#1976 <https://github.com/useblocks/sphinx-needs/issues/1976>`__): with
  ``files_root = "docs"``, the listed ``docs/guide/intro.rst`` mounts as
  ``<mount_at>/guide/intro`` rather than ``<mount_at>/intro``, while the list stays the exact
  selection and nothing is walked. Every listed file must lie under it, compared on the paths
  as written and never through a symlink, so a build system that stages each file as a link
  is named by where it is listed; a file outside it, or the key on a ``dir`` mount, stops the
  build. ``files_root`` is also a bundle root for ``path_check``, beside the listed files'
  directories, so a page may include a file from a directory under it that holds no listed
  page, and a reference the flat list accepted stays accepted. It changes docnames,
  so ubCode reads it in the same release. See :ref:`files-root`.
- ✨ ``path_check_allow`` names files, and folders, outside a mount's bundle root that its
  documents may reference anyway
  (`sphinx-needs#1858 <https://github.com/useblocks/sphinx-needs/issues/1858>`__,
  `sphinx-needs#2700 <https://github.com/useblocks/sphinx-needs/issues/2700>`__): a page
  that shows its package's ``BUILD`` file, or embeds a generated Doxygen tree, no longer
  needs a copy, or ``path_check = "off"`` for the whole mount. An entry ending with ``/``
  (on Windows also ``\``) names a folder and allows every file below it, at any depth; any
  other entry names one file, and an unlisted neighbour is still an escape. Entries are
  anchored like ``files`` and compared resolved, as the check compares: a file entry may
  name a symlink or its target, and a folder of file symlinks staged into another tree, such
  as a Bazel tree artifact, allows their targets. An entry written with ``*`` or ``?``, one
  without the ``/`` naming a directory, or one with it naming a file stops the build
  (``[`` and ``{`` are literal). The ``mounts.path_escape`` message names the key. See
  :ref:`path-check-allow`.
- ✨ Directory mounts can follow directory symlinks
  (`sphinx-needs#1975 <https://github.com/useblocks/sphinx-needs/issues/1975>`__, its
  second half): ``[source] follow_links = true`` in ``ubproject.toml`` -- the key ubCode's
  walks already read -- or ``mounts_follow_links = True`` in ``conf.py`` for mounts declared
  there. A page behind a link is recorded at the path through it, and its references to the
  files beside it pass ``path_check``; a link the walk does not follow (hidden, gitignored,
  excluded, or dropped by the host's ``exclude_patterns``, which is then not followed at
  all) legitimises nothing. Off by default, and unchanged when off. Where
  the file declares the mounts it wins, and a ``mounts_follow_links`` set to something else
  is reported (``mounts.follow_links_conflict``). A link back to the host's source
  directory, to the mount root or above either is not followed, whatever its name, a loop is
  not either, and both are reported as ``mounts.walk_error`` naming the mount and the link, as is a
  directory the walk cannot read; that part is skipped and the rest of the mount is
  mounted, instead of the error stopping the build. A dangling link is skipped without a
  word. See :ref:`follow-links`.
- ✨ A public Python API says which mount provided which document:
  ``sphinx_mounts.mounted_docnames(app_or_env)`` maps each mount's index (its position in
  the mounts array, as in every ``mounts[N]`` warning) to the docnames it provided to the
  current build, and ``sphinx_mounts.mount_index(app_or_env, docname)`` gives the index for
  one docname, or ``None``. A gated-off or skipped mount provided nothing. An integration
  that attributes pages to bundles no longer has to read the project's private
  ``_mount_entry_docnames``, which may change in any release. See :ref:`python-api`.
- 👌 Every path in a mount warning or error is printed relative to the directory holding
  ``conf.py``, climbing out of it with ``..`` where needed -- ``mounts[0] (dir=../bundles/api)``
  -- rather than absolute (`sphinx-needs#1854 <https://github.com/useblocks/sphinx-needs/issues/1854>`__):
  the mount's label, a missing or unusable file, both claimants of a docname, an escaping
  reference with its bundle root, and the TOML file a mounts array or a mount ``if`` is read
  from. One defect now prints one message on every checkout, with ``/`` as the separator on
  Windows too, and a pasted warning does not carry the machine's layout. A path is absolute
  only where no relative form exists (another drive, on Windows). A TOML file that cannot be read or holds a wrongly typed key, and the
  variant-rule refusals, still name their paths in full.
- 🐛 Mounted docnames are NFC-normalised, as Sphinx normalises every host docname
  (`sphinx-needs#1855 <https://github.com/useblocks/sphinx-needs/issues/1855>`__):
  ``mount_at``, ``attach_to`` and ``entry_doc``, and the part of a docname taken from a
  bundle file's name. A value or a filename written in a decomposed form (NFD, which macOS
  and many editors produce for an accented letter) used to give a page that rendered
  correctly and that no ``:doc:`` role or toctree entry could reach; two ``mount_at``
  values differing only in that form are now one prefix for the collision check. The file
  read is still the one on disk. This matches ubCode, which already normalised them.
- 🐛 When ``attach_to`` names the root document, a sidebar that draws the global toctree
  now follows the rewiring on the next build of the same Sphinx application: an unwired
  bundle no longer stays in the navigation with a "toctree contains reference to
  non-existing document" warning per page, and a newly wired one is no longer missing
  (`sphinx-needs#1856 <https://github.com/useblocks/sphinx-needs/issues/1856>`__). Sphinx
  caches that document's doctree for the global toctree and never refreshes it, so only a
  process that builds more than once was affected -- a test harness, or an editor or
  server driving Sphinx in process; a ``sphinx-build`` run was not. Filed as a Sphinx 7.4
  failure, it depended on the theme's sidebar, not on the Sphinx version.
- 🐛 A mount left unwired by an out-of-range ``toctree_index`` keeps its documents
  marked as orphans on an incremental build that re-reads only a bundle page. The
  mark was set while the ``attach_to`` document was read, and lost when the entry
  document was re-read on its own, so that build warned "document isn't included in
  any toctree" against the bundle file -- failing ``-W`` with the wrong cause -- where
  only ``mounts.toctree_index`` is documented.
- 🐛 ``mounts_from_toml`` set by another extension -- ``config.mounts_from_toml = None`` in a
  ``config-inited`` handler that runs before this one, to stop ``ubproject.toml`` replacing
  the mounts it computed -- is honoured again. Since 0.2.0 only a value written in
  ``conf.py`` or with ``-D`` counted as set, so the default file was read and its mounts
  silently replaced the extension's. A value another extension sets at ``config-inited``,
  in either key, now wins over what ``conf.py`` and ``-D`` wrote -- that handler runs after
  both, as it does when it overwrites the same key -- and the canonical
  ``sources_from_toml`` wins when it sets both. It is never a warning (no
  ``mounts.deprecated_confval``, since the author did not write the key) and never one
  side of the "Keep exactly one" error; an INFO line names the key and value it overruled.
- 🐛 A mounted page's source suffix and source name are its logical ones, ``docname +
  suffix``, as a host page's are
  (`sphinx-needs#1974 <https://github.com/useblocks/sphinx-needs/issues/1974>`__). Sphinx
  sliced the absolute path the page is read from by the docname's length, so themes that
  build an edit URL from ``page_source_suffix`` (the pydata theme's edit button) produced a
  garbage URL, and the "show source" copy landed in a directory chain under ``_sources/``
  named after the build machine's path. The search index named a mounted page by that
  absolute path too, publishing it with the site; it now names it by the logical file name.
  An edit link points at ``<mount_at>/<page><suffix>`` in the host's repository, which
  exists only when the bundle sits there.
- 🐛 The host's ``exclude_patterns`` apply to directory mounts
  (`sphinx-needs#1975 <https://github.com/useblocks/sphinx-needs/issues/1975>`__), matched
  against each file's path relative to the mount root, as ubCode does: a file whose path
  there, or a directory above it, matches one is no longer mounted, as a host file is
  dropped. ``exclude_patterns = ["**/internals/**"]`` used to keep every bundle's
  ``internals/`` pages, each reported ``toc.not_included``. A pattern written against the
  logical ``<mount_at>/...`` path does not reach the mount, so ``parent/**`` that keeps the
  host walk off a bundle at ``<srcdir>/parent`` mounted at ``parent`` leaves that mount
  whole. Patterns that remove every file of a mount are reported as
  ``mounts.host_excluded``. A toctree that still references a removed page reports
  ``toc.excluded`` when a pattern also matches its logical path with the first source
  suffix, and ``toc.not_readable`` otherwise, as for a host page. A ``files`` mount is an
  explicit request and is not filtered, the patterns a false variant rule adds for the host
  are not applied to mounts as host exclusions, and neither ``templates_path`` nor the
  builder's asset paths (``html_static_path``, ``html_extra_path``) nor
  ``include_patterns`` is applied to mounts.
- 🐛 A bundle whose files are symlinks into another tree is no longer reported as escaping
  its root (`sphinx-needs#1852 <https://github.com/useblocks/sphinx-needs/issues/1852>`__).
  A build system that stages a bundle -- Bazel's sandbox and runfiles trees, its external
  repositories, generated data under ``bazel-out`` -- makes the mount root a directory of
  per-file symlinks into a cache, so every image or ``literalinclude`` resolved outside the
  root and ``path_check`` reported it (``"error"`` stopped the build). A reference that
  resolves to the target of one of the bundle's own files -- any file symlink under the root,
  hidden or excluded alike, exactly as a real file under the root passes -- is now accepted,
  and nothing is walked for it unless a reference is outside the root. A
  reference no file of the bundle points at is still an escape, and so is one reached only
  through a symlinked directory pointing out of the bundle that the walk does not follow
  (following is off, or the link is one the walk skips).
- 🐛 A mount path that exists but is the wrong kind -- a ``dir`` that is a file, a ``files``
  entry that is a directory -- is reported as "exists but is not a directory" or "exists but
  is not a file" rather than "does not exist"
  (`sphinx-needs#1853 <https://github.com/useblocks/sphinx-needs/issues/1853>`__), so the
  message points at the configuration rather than at a generator that has not run. It is
  still ``mounts.missing_path``, and a dangling symlink still does not exist.

.. _`release:0.5.0`:

0.5.0
-----

:Released: 2026-12-07

A ``ubproject.toml`` that ``extend``\ s another is read with the files it inherits from,
through ub-project, as ubCode reads it
(`sphinx-needs#2469 <https://github.com/useblocks/sphinx-needs/issues/2469>`__): mounts,
rules and variant data kept in a shared base are no longer ignored, and a relative path is
resolved at the directory of the file that wrote it. Two refusals are new, also without
``extend`` (the ‼️ entries): a ``source`` or ``project`` that is not a table, or a
``[project] srcdir`` that is not a string beside ``[source] dir``, stops the build, naming
the file, where it was ignored; and where sphinx-mounts reads the variant data itself, so
does wrong-typed variant data, where it was a warning. It requires ub-project 1.4.0
(``>=1.4.0,<2``).

- ✨ The file ``sources_from_toml`` names is read with every file its top-level ``extend``
  names, through ub-project, and merged by ubCode's rule: ``[[source.mounts]]`` and
  ``[[source.variant_sources]]`` are each taken whole from the nearest file that declares
  them, ``[source] dir`` and ``[project] srcdir`` key by key, and ``[variants]`` across the
  chain. Mounts, rules and variant data kept in a shared base used to be silently ignored.
- ✨ A relative path is resolved at the directory of the file that wrote it -- a mount's
  ``dir`` and ``files``, ``[source] dir``, ``[project] srcdir`` and ``[variants] data_file``
  -- and with no source root set, rule globs are anchored at the directory of the file that
  declares the rules. Messages about a mount or a rule name that file.
- ✨ The deprecated top-level ``[[mounts]]`` and ``[[source.mounts]]`` are one setting across
  the chain: the nearest file declaring either wins, so a file can replace a base's
  ``[[mounts]]`` with ``[[source.mounts]]``. Both in one file is still refused.
- ✨ A ``ubproject.toml`` that is a symbolic link follows ``extend`` from the link's own
  directory, as ubCode does; its own relative paths still resolve at the file it links to.
- A base that is missing or not valid TOML, or an ``extend`` cycle, stops the build with a
  ``TomlConfigError`` naming the files, as a malformed ``ubproject.toml`` does.
- ‼️ Every file of the chain, and a file without ``extend``, is held to the types of the keys
  sphinx-mounts reads, as ubCode holds them, naming the file. Newly refused, also without
  ``extend``: a ``source`` or ``project`` that is not a table (it used to be ignored), and a
  ``[project] srcdir`` that is not a string while ``[source] dir`` is set (it used to be
  unread). A value of the wrong type in a base is refused even where a nearer file replaces
  it.
- ‼️ When this extension reads the variant data itself, a ``[needs] variant_data`` or
  ``variant_data_file`` of the wrong type beside a ``[variants]`` table stops the build
  (``mounts.variant_data_unreadable``), as in ubCode, where it was a
  ``mounts.variant_data_location`` warning. It follows ub-project, which now holds the
  location it does not read to its types.

.. _`release:0.4.0`:

0.4.0
-----

:Released: 2026-11-19

``ubproject.toml`` is read as TOML 1.1, through ub-project, as every other tool in the
family reads it, and a file that is not UTF-8 is reported by name. Nothing changes in how
files are mounted or gated. It requires ub-project 1.3.0 (``>=1.3.0,<2``).

- ✨ ``ubproject.toml`` (or the file ``sources_from_toml`` names) is read as TOML 1.1, so it
  may break an inline table over several lines or end one with a trailing comma, use the
  ``\e`` and ``\xHH`` escapes, and write a time or a datetime without seconds. Both of the
  extension's readers of the file -- the mounts and the variant sources -- now parse it
  through ub-project's ``load_toml``, as every other tool in the family does, so the file is
  read one way. A malformed file is still a ``TomlConfigError`` starting
  ``sphinx-mounts: failed to parse TOML config <path>:``, now followed by ub-project's
  ``invalid TOML:`` and the parser's message
  (`#2476 <https://github.com/useblocks/sphinx-needs/pull/2476>`__).
- 🐛 A ``ubproject.toml`` that is not UTF-8 stops the build with a ``TomlConfigError`` naming
  the file (``not valid UTF-8 TOML``), instead of a raw ``UnicodeDecodeError`` traceback
  (`#2476 <https://github.com/useblocks/sphinx-needs/pull/2476>`__).
- **sphinx-design 0.8.0 or newer** is now required by the ``docs`` extra (previously
  0.6.1), for the ``steps`` the docs now write a procedure in
  (`#2519 <https://github.com/useblocks/sphinx-needs/pull/2519>`__).

.. _`release:0.3.1`:

0.3.1
-----

:Released: 2026-11-04

A packaging release beside Sphinx-Needs 9.2.0: nothing changes in how files are mounted or
gated. The package ships ``py.typed``, so a type checker reads its annotations, the ``docs``
extra moves to a furo that supports Sphinx 9, and it requires ub-project 1.2.0 (``>=1.2.0,<2``),
the release Sphinx-Needs 9.2.0 reads its variant data through.

- sphinx-mounts ships a ``py.typed`` marker (:pep:`561`) and the ``Typing :: Typed``
  classifier, so a type checker reads its annotations instead of treating the package as
  untyped (`#2241 <https://github.com/useblocks/sphinx-needs/pull/2241>`__).
- **furo 2025.12.19 or newer** is now required by the ``docs`` extra (previously 2024.5.6),
  the first release of that theme that supports Sphinx 9: every earlier one caps Sphinx
  below 9.0. It is the floor Sphinx-Needs' ``theme-furo`` extra already declares.

.. _`release:0.3.0`:

0.3.0
-----

:Released: 2026-10-14

.. note::

   **Variant data from** ``[variants]``: sphinx-mounts now reads the variant data from the
   ``[variants]`` table of ``ubproject.toml`` that every tool shares, through ub-project,
   which becomes a dependency (`#2000 <https://github.com/useblocks/sphinx-needs/pull/2000>`__).
   ``[needs] variant_data*`` keeps working, but a project whose data is only in
   ``[variants]`` and whose Sphinx-Needs reads the file needs **Sphinx-Needs 9.0.0**, or
   the build is refused rather than silently excluding the gated content. Python 3.11 is
   supported again; docutils 0.21 is the new floor.

- **sphinx-mounts now lives in the Sphinx-Needs repository**, as
  `packages/sphinx-mounts <https://github.com/useblocks/sphinx-needs/tree/master/packages/sphinx-mounts>`__,
  and 0.3.0 is its first release from there
  (`#1850 <https://github.com/useblocks/sphinx-needs/pull/1850>`__). The whole of
  ``useblocks/sphinx-mounts``' history came with it, rewritten so that every historical
  commit already places its files under that directory, and
  ``packages/sphinx-mounts/design/import-commit-map.txt`` maps every old hash to its new
  one. Issues and pull requests are opened at https://github.com/useblocks/sphinx-needs,
  where issues about this package carry the ``pkg: sphinx-mounts`` label. Release tags are
  prefixed: ``sphinx-mounts-v0.3.0`` rather than ``0.3.0``, and the six earlier releases
  are tagged the same way there. The distribution and import names are unchanged.
- **Python 3.11 is supported again**: the floor moves down from 3.12 to 3.11, so
  sphinx-mounts can be used from the same environment as the other useblocks Sphinx
  extensions. The CI matrix runs the floor against Sphinx 7.4, 8 and 9 (9.0.x is the last
  series that installs on 3.11), on Linux and Windows.
- **docutils 0.21 or newer is now required** (previously whatever Sphinx accepted, which is
  0.20 for Sphinx 7.4 through 9.0). Under docutils 0.20 the ``image`` and ``figure``
  directives do not record their own line, so a warning about an unreadable image or figure
  can point at the wrong line, or at none. The requirement has no upper bound: Sphinx caps
  docutils per series itself.
- **The variant data is read from** ``[variants]``, the table of ``ubproject.toml``
  every tool reading the file shares (:ref:`variant-sources`); the legacy
  ``[needs] variant_data`` and ``variant_data_file`` keys are still read, and when both
  locations are set ``[variants]`` wins, whole. What changes for a project that declares
  its variant data only in ``[variants]``:

  - with Sphinx-Needs not installed, or installed but not in ``extensions``, its gated
    content is now built — before, the table was not read, every rule reported an
    unknown key, and the gated files and mounts were silently excluded;
  - with Sphinx-Needs installed but never pointed at the file, or pointed at another
    file, the build is refused (``mounts.variant_data_unreadable``), as it already was
    for ``[needs]``;
  - **new refusal:** with a Sphinx-Needs pointed at the file that did not read
    ``[variants]`` — a release before 9.0.0, a later one that could not load the file's
    ``[needs]`` table (see its ``needs.config`` warning), or one whose
    ``needs_from_toml_table`` sends it to ``[<prefix>.variants]`` — the build is refused
    rather than silently excluding the gated content. Upgrade Sphinx-Needs and fix any
    ``[needs]`` error it reports, keep the keys in ``[needs]`` until you can, or move
    the table under the prefix. This also covers an empty ``conf.py`` map beside a
    non-empty ``[variants]`` on a Sphinx-Needs before 9.0.0. When Sphinx-Needs is
    pointed at the file, a key overridden with ``-D`` (``needs_variant_data_file`` or
    ``variant_data_file``, ``needs_variant_data`` or ``variant_data``) is removed from
    both locations before the check, exactly as Sphinx-Needs removes it, so an
    override cannot trigger the refusal; on an older Sphinx-Needs an override of
    ``variant_data`` or ``needs_variant_data`` also drops a ``[variants.data]`` that
    release never read. Not caught: both locations set with a Sphinx-Needs before
    9.0.0, where both tools use ``[needs]`` — unless a ``-D`` empties the ``[needs]``
    map.

  Well-formed ``[needs]`` projects build exactly as before in every installation.
- **Two new warnings, reported only when Sphinx-Needs is not installed, or installed but
  not in** ``extensions`` (when it is loaded, it reports on its own file):
  ``mounts.variant_data_location`` when both locations are set, one per ignored
  ``[needs]`` key, and ``mounts.unknown_key`` for an unknown key in ``[variants]``. The
  first fails a ``-W`` build that passed before (both locations set used to read
  ``[needs]`` silently). The second does so only when the data is in ``[needs]`` and
  ``[variants]`` holds nothing but unknown keys; a project with data in ``[variants]``
  already failed ``-W`` before, on ``mounts.variant_rule_unevaluable``. Suppress them with
  ``suppress_warnings = ["mounts.variant_data_location"]`` or
  ``["mounts.unknown_key"]``. Data read from the legacy location is one line with ``-v``,
  not a warning.
- **The variant data is read by** ``ub-project``, the shared reader of
  ``ubproject.toml``, which is now a dependency (``ub-project>=1.1.0,<2``);
  sphinx-mounts' private copy of the variant-data functions and its
  ``VariantDataError`` are gone. What that changes:

  - newly refused when sphinx-mounts reads the variant data (Sphinx-Needs not loaded,
    or loaded with an empty map): a ``variants`` key that is not a table,
    a malformed ``[variants]`` table (a ``data_file`` that is missing, empty, or not
    valid variant data), and a ``needs`` key that is not a table while a variant-gating
    key is declared — each was silently read as no data before;
  - **less strict:** a malformed ``[needs] variant_data`` or ``variant_data_file``
    shape is no longer refused by a build that does not use it — one that declares no
    variant-gating key, or one where Sphinx-Needs supplies a non-empty map (for
    instance from ``conf.py``). Sphinx-Needs, when pointed at the file, still refuses
    it;
  - the messages for unreadable variant data are ``ub-project``'s, and name the TOML
    file and table: a directory is reported as a directory rather than as missing,
    ``variant_data_file = ""`` is refused as empty rather than read as the TOML's
    own directory, a JSON integer too large to convert is a clean
    ``mounts.variant_data_unreadable`` refusal rather than a raw handler traceback,
    and — with Sphinx-Needs not loaded — a ``[needs] variant_data`` or
    ``variant_data_file`` of the wrong type is ``mounts.variant_data_unreadable``
    rather than a ``TomlConfigError``;
  - a ``needs_variant_data_file`` that is not a path at all (Sphinx-Needs 8.3.1 copies
    the TOML's ``variant_data_file`` into it unvalidated) is refused as
    ``mounts.variant_data_unreadable``, naming the value, rather than failing with a raw
    handler traceback;
  - a data file named in ``ubproject.toml`` that is missing or malformed, with
    Sphinx-Needs installed but not reading that file, is now reported as the read error
    itself — still a refusal, and the message still names the one-line
    ``needs_from_toml`` fix.

- **On Sphinx 7.4 with** ``show_warning_types = True`` **the** ``[mounts.*]`` **type of a
  warning is shown once**, not twice (`#2091
  <https://github.com/useblocks/sphinx-needs/issues/2091>`__). Before Sphinx 8,
  sphinx-mounts appends the type to its warnings itself, as Sphinx 8 does by default; it
  also did so when ``show_warning_types`` had Sphinx 7.4 append it, so the line ended in
  ``[mounts.missing_path] [mounts.missing_path]``. It is now appended only where Sphinx
  does not append it.

.. _`release:0.2.0`:

0.2.0
-----

:Released: 2026-08-27

.. note::

   **Cache invalidation:** the extension now declares an ``env_version``, so
   the first build after upgrading discards its cached build environment and
   re-reads every document once. No action is required.

   It is at ``3`` rather than ``1`` because both variant-gating keys —
   :ref:`variant rules <variant-sources>` and :ref:`if on a mount entry
   <mount-gating>` — change *which docnames a project produces*, and an
   environment written before those readers existed describes a document set
   this version would not have built. The second bump also covers a new field
   in the pickled shape of the mount-aware project.

- **sphinx-mounts now reads** :ref:`[[source.variant_sources]] <variant-sources>`,
  the shared ``ubproject.toml`` key that decides which files are part of the
  build for the current build variant. Every rule whose ``if`` condition is
  false excludes its ``files``; a file no false rule matches is unaffected.
  Rules only ever narrow, and their order does not matter.

  Host files leave through ``exclude_patterns``, and files in a **directory**
  mount leave through that mount's own walk, so a rule reaches a bundle without
  knowing where it is mounted. A gating flip converges on the build where it
  happened, in both directions, without ``sphinx-build -E``.

  **No rule narrows a file-list mount** — one declared with ``files = [...]``
  rather than ``dir`` — under any rule spelling, and neither does ubCode's: a
  file-list mount's entries are an explicit request for named files and bypass
  pattern matching entirely. Use a directory mount for a bundle whose *file
  set* has to be narrowable by a rule.

  That is a statement about rules. A **whole-mount** ``if`` (below) gates a
  file-list mount exactly as it gates a directory one, in both tools. The two
  questions have opposite answers; per-file rule gating of a file-list mount
  stays unsupported.

  **A project with no mounts at all can install sphinx-mounts purely for
  this**, to have ``sphinx-build`` narrow its document set per variant exactly
  as `ubCode`_ does. Before this release the same ``ubproject.toml`` gave the
  two tools different document sets.

  The variant map is computed here rather than depended on: the JSON file named
  by ``variant_data_file`` is deep-merged under the inline
  ``[needs.variant_data]`` table, unconditionally. That is a no-op when
  Sphinx-Needs has already resolved, supplies the merge it has not performed
  yet on 8.3.1 and earlier, and is the whole computation when Sphinx-Needs is
  not installed — so the rules work with or without it, and the two tools
  cannot disagree about which documents exist.

  ``if`` conditions are **interpreted, never evaluated**: there is no ``eval``,
  no ``exec`` and no namespace object anywhere in the extension.

  **The condition grammar and its semantics are ubCode's, not Python's**, and
  deliberately so — the same string decides which files two tools build, so
  matching CPython where the two disagree would mean one rule string and two
  document sets. ``var.debug == 0`` is **false** when ``debug = false`` (Python
  says true), its twin ``var.debug != 0`` is **true**, a handful of forms are
  evaluation errors rather than values (``var.debug > 0``,
  ``var.tags == var.build.features``, ``2 in var.tags``, ``'k' in var.table``),
  and spellings ubCode's lexer has no token for are configuration errors here
  too — ``not(x)``, ``x and(y)``, ``in['a']``, ``var . name``, ``.upper( )``,
  a trailing comma in a list, a tuple, and ``0x2`` / ``0b10`` / ``2_0`` / ``.5``.
  Whitespace stays free where that grammar allows it (``var.count>=2``,
  ``[ 'a' , 'b' ]``). Both tables are published in
  ``design/mapping-contract.md`` §12.5 and pinned by a 209-row parity suite,
  alongside the vendored 103-row conformance corpus the test suite still runs in
  full.

  Six categories of glob spelling refuse the whole configuration rather than
  skipping their rule — an **empty** pattern, one ending in a **path
  separator**, ``{a,b}`` alternation, a ``..`` climb, an absolute path, and
  ``?`` beside a separator — plus a cap on how many ``**`` components one
  pattern may carry. Skipping a rule leaves every file it names in the build,
  including the files its valid patterns name; an empty pattern selected
  *nothing* on one arm and an entire mounted bundle on the other. A rule that
  is false for this variant and would remove ``root_doc`` is refused too, so
  Sphinx's own "unable to load the master document" abort — which blames the
  source directory for an exclusion — is not reachable through a rule that
  names a host document, whatever suffix it carries. (A root document provided
  by a *mount* is not covered: the guard runs at configuration time and cannot
  know what a mount will produce.)

  See :ref:`variant-sources`, and in particular the **stale-output caveat**:
  Sphinx does not delete output for documents that have left the build, so
  build each variant into its own doctree and output directory, or use ``-E``
  with a clean ``outdir``.

- **sphinx-mounts now reads** :ref:`if on a [[source.mounts]] entry
  <mount-gating>`, the shared ``ubproject.toml`` key that gates a **whole
  mounted bundle** for the current build variant. When the condition is false,
  the mount contributes nothing: no documents, no toctree wiring, and no
  diagnostics of its own.

  It is the same condition grammar as ``[[source.variant_sources]]``, through
  the same validator and the same interpreter — one grammar, both keys, and one
  configuration error listing every offender from either. What the two keys do
  differs: a rule narrows a file set by glob, an ``if`` removes a bundle.

  **Both mount modes are gated**, ``dir`` and ``files`` alike, because dropping
  a whole bundle touches neither ``include`` nor ``exclude``. Note the contrast
  with the rule key above: no rule narrows a file-list mount in either tool, and
  that limitation is unchanged.

  **A project with no rules at all can gate mounts**, and it may live in any
  layout — the ``[source] dir`` refusal that applies to rule globs does not
  apply here, because a mount ``if`` anchors nothing.

  Every failure keeps the bundle **out**: a false condition gates it, a
  condition outside the grammar refuses the whole configuration, a condition
  that cannot be evaluated gates it with a warning, and so does a condition this
  reader never gets to evaluate — ``sources_from_toml = None``, or a
  ``ubproject.toml`` that is not there, with the mount declared in ``conf.py``.
  A gating key that publishes what it could not evaluate is the one outcome that
  must not be possible.

  **A gated-off mount is reported even when nothing references it**, as an INFO
  record carrying ``[mounts.mount_gated]``. A rule names a glob you wrote beside
  the files it removed; a mount ``if`` can remove hundreds of pages that live in
  another repository, so without the record "where did my pages go" is
  answerable only by re-reading ``ubproject.toml``. It is INFO rather than a
  warning because gating is what you asked for — ``sphinx-build -W`` passes on a
  correctly gated build, in both variants, serially and under ``-j``.

  **The exception is a gated mount whose discovery takes a whole-mount skip**,
  because then there is nothing to downgrade. The shape you are most likely to
  reach for is pointing two bundles at the *same* ``mount_at`` with mutually
  exclusive conditions: both would supply the same ``index``, so the gated one
  hits the ordinary docname-collision rule, its whole attribution is dropped,
  and a toctree entry naming one of its other pages warns and fails ``-W``.
  Giving each bundle its own ``mount_at`` removes that cost entirely — see
  :ref:`mount-gating-contest`. An occupied ``strict_mount_at`` and a bundle
  root that is not on disk do the same thing. In every case the
  ``mounts.mount_gated`` record says which skip it was, so the warning is
  traceable back to the gate rather than arriving as a bare
  ``toc.not_readable``.

  A ``toctree`` entry naming a page in a gated bundle is reworded to name the
  mount and its condition and downgraded to INFO, exactly as a rule-excluded
  reference already is.

  A ``conf.py``-declared ``MountConfig`` *instance* cannot carry ``if`` —
  it is a Python keyword, so no dataclass field can be named for it. A
  ``conf.py`` mount written as a plain ``dict`` is read like any TOML table.

  .. warning::

     **This key requires a matching ubCode**, and vice versa. Neither tool can
     detect the other's version while it builds, so these release notes are the
     only mechanism there is.

     A reader too old for the key reports it as an unknown key and **builds the
     bundle anyway** — which under ``sphinx-build -W`` is a failed build, and
     without it is a published bundle you gated. The two tools ship the key in
     coordinated releases for that reason.

     One older combination is a **hard stop** rather than a degradation: the
     deprecated top-level ``[[mounts]]`` spelling carrying ``if``, read by
     sphinx-mounts 0.1.4, aborts the build with ``MountConfigError: Unknown
     mount keys: ['if']`` and exit code 2. That is fail-closed — nothing is
     published — but it is not survivable, so migrate the table header to
     ``[[source.mounts]]`` before adopting the key.

- New ``sources_from_toml`` config value, replacing ``mounts_from_toml``
  (which still works). Same default, same semantics, and the same file. The
  rename is because the extension now reads more than mounts out of that file,
  and a project that wants only variant rules should not have to set a confval
  whose name says otherwise. Setting it to ``None`` disables **everything**
  read from TOML, variant rules included — a coupling worth knowing, because
  it fails open.

.. warning::

   **Behavior change, not opt-in:** a ``toctree`` entry naming a document a
   variant rule excluded is no longer a warning. It is reworded to name the
   rule that removed the document, downgraded to **INFO**, and carries
   ``[mounts.variant_excluded_reference]``. The same applies to a ``:glob:``
   entry whose only matches were excluded, and to an entry under a narrowed
   mount.

   Without it, ``sphinx-build -W`` failed a correctly configured variant build:
   in a 150% model a shared index listing every edition's pages is the normal
   shape. It is a downgrade rather than a suppression — the record is still
   printed, because it is the only place left where a rule that removed more
   than you meant is visible — and it is exact: a reference to a document **no
   rule mentions** still warns and still fails ``-W``. "Exact" means the
   attributed set is rebuilt with the same inputs and the same post-filters
   Sphinx's own discovery uses, including the builder's asset paths, so a name
   that was never a document in any variant cannot get into it.

.. warning::

   **Behavior change, not opt-in:** an unknown key on a mount entry is now
   reported as ``mounts.unknown_key`` and ignored, where it previously aborted
   the build. The same applies to a ``variant_sources`` entry.

   A ``ubproject.toml`` is shared with tools on independent release cadences,
   so a key this reader does not model is routine, and aborting on it takes
   down every build of the project on every older sphinx-mounts. It matters
   most for a key that has not been introduced yet: a reader that mounts a
   bundle while ignoring a key saying *not to* would publish content the author
   gated, and the way that window never opens is for the tolerant path to ship
   no later than the release that makes ``[[source.mounts]]`` readable — which
   is this one.

   If you relied on the abort to catch typos, note the key is still reported;
   it is the severity that changed.

.. warning::

   **Deprecation:** declaring the mounts array as top-level ``[[mounts]]`` now
   emits a ``mounts.deprecated_location`` warning. Use ``[[source.mounts]]``
   instead — migrating is a rename of the table header and nothing else:

   .. code-block:: diff

      -[[mounts]]
      +[[source.mounts]]
       dir = "../shared-bundles/api-bar"

   The old spelling still loads, with identical keys, anchoring and
   validation; only the diagnostic is new. It matters because other tools read
   this same file and recognise only ``[[source.mounts]]``, and two readers
   disagreeing about which tables count means one file describing two
   different projects.

   Note this **will fail a** ``sphinx-build -W`` **build** until you migrate.
   If you cannot yet, suppress just this one and keep ``-W`` for everything
   else::

      suppress_warnings = ["mounts.deprecated_location"]

   Removal of the top-level spelling is not scheduled in this release.

.. warning::

   **Behavior change:** ``path_check`` now defaults to ``"warn"`` instead of
   ``"error"``. A reference that escapes a mount's bundle root is reported as a
   ``mounts.path_escape`` warning and the build continues, where it previously
   aborted the build.

   To keep hard failures, do either of:

   - build with ``sphinx-build -W`` (recommended for CI — it escalates *every*
     mount warning, not just this one); or
   - set ``path_check = "error"`` explicitly on the mounts that want it. That
     mode is otherwise unchanged.

   Rationale: every other mount-specific problem in this extension is a typed,
   suppressible warning that ``-W`` escalates, and
   ``sphinx_mounts.logging`` states that as the doctrine — an escaping
   reference is no different. The hard default also promised more than its
   placement can deliver: the check runs from ``env-check-consistency``, which
   Sphinx skips entirely on a build that reads no document, so it was never a
   standing invariant.

- ``attach_to`` wiring now tracks bundles appearing and disappearing across
  **incremental** builds, in both directions and without ``sphinx-build -E``.
  Previously the wiring went stale and never recovered: a bundle whose entry
  doc was removed left a dead link in the output plus a repeating "toctree
  contains reference to non-existing document" warning on every later build
  (a failure under ``-W``), and a bundle whose entry doc appeared was
  rendered but silently missing from the navigation. Only a full rebuild
  cleared either state, which contradicted the documented promise that a host
  project stays buildable as its mounts come and go. Only documents named by
  an ``attach_to`` are re-read, and only when that mount's contribution
  actually changed. See :ref:`incremental-rebuilds`.

- Two files of the **same** mount that map to one docname are now reported as
  a ``mounts.docname_conflict`` instead of silently overwriting each other.
  This affected both modes — two listed files sharing a basename (file-list
  mode is a flat namespace), and two files differing only in registered
  suffix such as ``index.rst`` beside ``index.md`` — and in both cases a
  document disappeared from the build with no diagnostic at all, where core
  Sphinx reports "multiple files found for the document" for the same
  situation in the host source directory. The warning names both contributing
  paths.

- Every ``docname conflict`` message now states how many files the whole-mount
  skip drops, and which knob resolves it. One colliding filename removing a
  whole bundle is a large consequence to report in a single line of a long
  build log. The remedy is mode-dependent: a file-list mount is told to drop
  an entry from ``files``, since ``include`` / ``exclude`` would have no
  effect there.

- ``include`` or ``exclude`` on a **file-list** mount is now reported as
  ``mounts.ignored_option``. Those keys are patterns for the directory
  walker, and a file-list mount has none, so they were silently doing
  nothing — the only contradictory key combination in the extension that was
  neither rejected nor reported.

- A file-list mount's ``path_check`` **roots are now the union of its listed
  files' directories**, so a reference is in-bundle when it sits under any
  directory the mount named. Each document was previously confined to its own
  file's parent, which made the verdict depend on how deep a file sat in the
  tree — a reference from ``index.rst`` down into ``notes/`` passed, while the
  mirror-image reference from ``notes/2026-q1.rst`` up to a shared
  ``../shared.txt`` was rejected as leaving "the bundle root", in the same
  mount and the same tree. The union fixes that without ever admitting a
  directory that was not named: notably it is *not* the common ancestor of the
  listed files, which the ``files`` list could drive arbitrarily wide — up to
  the filesystem root for entries on unrelated branches, silently permitting
  every file on the machine.

.. note::

   **For projects that suppressed** ``mounts.path_escape``: the false positive
   described above (a reference between two files of the same file-list mount)
   used to be reported with the *same* subtype as a genuine escape, so
   silencing one silenced both. With the false positive gone, a project that
   suppressed the subtype to quiet it will start seeing the genuine escapes it
   was hiding. That is the intended outcome; review the suppression.

- The ``path_check`` containment comparison now applies the platform's path
  case normalisation, which folds on **Windows only** — on POSIX, macOS
  included, it is the identity function. Resolving a path does not fold case,
  so on Windows a bundle configured as ``C:/x/Bundle`` whose real directory is
  ``bundle`` could have a perfectly legitimate in-bundle reference rejected as
  an escape. On macOS the comparison stays case-sensitive even though the
  default filesystem is not, so a reference's written case must match the
  bundle root's own spelling there.

- A ``path_check = "error"`` failure is now attributed to this extension —
  the report reads ``Extension error (sphinx_mounts)`` instead of a bare
  ``Extension error`` — and the human-readable message is logged before the
  build aborts, so the line explaining what to fix is not buried inside a
  crash report that invites the user to open an issue against Sphinx.

- The ``mounts.path_escape`` message now prints the recorded dependency
  alongside its resolved form, names the mount that owns the bundle root, and
  states that a symlink pointing out of the bundle is an escape too. The old
  advice — avoid a leading ``/`` and ``..`` climbing — described nothing the
  author had written when the escape ran through a symlink.

- A listed file whose whole name is a source suffix (a file called ``.rst``)
  is now rejected with ``mounts.empty_docname`` and the usual whole-mount
  skip. It previously produced a docname that was just the mount prefix with
  a trailing slash — or, for a root mount, the empty string, which wrote a
  dotfile page at the very root of the site — with no diagnostic.

- ``mount_at``, ``attach_to`` and ``entry_doc`` now **reject** an interior
  empty segment (``a//b``), a ``.`` segment (``a/./b``, or a bare ``.``), and
  leading or trailing whitespace, as configuration errors. All were previously
  accepted verbatim, because only surrounding slashes were trimmed. A docname
  is matched literally rather than resolved as a filesystem path, so each
  produced something no host document can match, and the mount was accepted
  and then silently unreferenceable.

  A bare ``mount_at = "."`` was worse than unreferenceable: written to mean
  "the project root", it produced the docname ``./index`` alongside the host
  project's own ``index``, so two distinct docnames resolved to one output
  file and the mounted page was overwritten with no diagnostic at all. Omit
  ``mount_at`` for a root mount.

- Trailing slashes are now **also** normalised away on ``entry_doc``
  (``index/`` is ``index``), as they always were on ``mount_at`` and
  ``attach_to``. Previously ``entry_doc = "index/"`` mounted the bundle and
  then never wired it into the host toctree, reported only as a
  ``toc.not_included`` against the bundle's own file — nowhere near the
  setting responsible.

- ✨ The mounts array is now declared as ``[[source.mounts]]``, and the
  top-level ``[[mounts]]`` spelling is **deprecated**. ``[source]`` is the
  table that owns source discovery in the shared ``ubproject.toml``
  vocabulary. Declaring both in one file remains a hard configuration error
  naming both locations. See :ref:`where-mounts-live`.

- The extension no longer serialises its own configuration objects into
  ``environment.pickle``. The parsed mount list, per-document bundle roots
  and per-mount docname lists are rebuilt on every build, so keeping them in
  the cache only added weight and pinned the private layout of internal
  classes. ``setup()`` also declares an ``env_version`` now, so a future
  change to what the extension stores in the environment invalidates stale
  caches instead of being restored into a shape their writer never produced.

- Documentation corrections, several of which contradicted the
  implementation:

  - An out-of-range ``toctree_index`` is a warning, not an
    ``ExtensionError``; the page previously said both.
  - The TOML-versus-``conf.py`` rule is that the TOML wins when it
    **declares mounts**, not merely when the file exists — so a
    ``ubproject.toml`` present for other tools leaves ``conf.py`` in charge,
    while an explicitly empty array is a deliberate override.
  - ``dir`` and ``files`` paths are always resolved, symlinks included, even
    when already absolute. Diagnostics therefore name the resolved location.
  - A multi-dot suffix strips the **first** match in ``source_suffix``
    registration order, not the longest; register longer suffixes first.
  - The ``include`` / ``exclude`` override list is last-match-wins, so a
    broad ``exclude`` beats a narrow ``include`` regardless of key order.
  - ``path_check`` detects rather than prevents, and is skipped entirely on a
    build that reads no document. Both are now stated outright.
  - The in-bundle asset-name collision hazard is documented next to
    ``path_check``: two bundles shipping ``diagram.png`` get one plain and
    one numbered ``_images`` name, decided by document read order.
  - ``attach_to`` may point at a **mounted** document, composing one mount
    into another. This worked but was undocumented.
  - ``integration.rst`` lists all seven event handlers (it claimed five and
    omitted the one behind ``path_check``), no longer claims that
    ``config-inited`` checks path existence, and its illustrative
    ``discover()`` snippet matches the real signature.
  - The renderer binaries ``dot`` and ``plantuml`` are documented as a test
    prerequisite; the ``pyproject.toml`` comment claiming otherwise was
    stale.

- ✨ New for implementers of a second reader: ``design/mapping-contract.md``
  is the normative specification of the mount mapping — per-key types and
  defaults, path anchoring and resolution, the pattern dialect (and how it
  differs from the same-named ``[source]`` keys owned by other tools),
  docname derivation, every collision tie-break, and the warning subtypes
  declared as a stable contract.

- ``design/mapping-contract.md`` also records, in a new §11, the divergences
  declared by ubCode as the contract's first second reader — what each tool
  does at every such point, and why the difference was chosen — so a project
  built by both can predict where they disagree. §9's case-folding note is
  corrected in the same change: the fold is Windows-only, so on macOS the
  containment comparison is case-sensitive even though the default filesystem
  is not.

.. _`release:0.1.4`:

0.1.4
-----

:Released: 2026-08-11

.. note::

   **Breaking behavior change:** problems that previously failed the build
   outright — a ``docname conflict``, a ``strict_mount_at`` violation, an
   out-of-range ``toctree_index``, a missing ``dir``/``files`` path, or a
   file with an unrecognised suffix — are now **warnings**. The affected
   **whole mount** is skipped — nothing of it is mounted, so the host
   project stays completely untouched (no partial mounts, no orphaned
   docs, no dangling toctree references) — and the build continues. To
   keep treating any of them as a hard failure, build with
   ``sphinx-build -W`` (warnings as errors).

- Expected configuration problems are now reported through Sphinx's
  warning/error machinery instead of as ``ValueError`` tracebacks (`issue
  #25 <https://github.com/useblocks/sphinx-mounts/issues/25>`__):

  - **Hard errors** (unreadable configuration — malformed TOML, wrong
    types, unknown keys) abort the build as an ``Extension error`` issued
    by :class:`sphinx.errors.ExtensionError` (attributed to this extension
    via its ``modname``). They are deliberately not suppressible:
    sphinx-mounts cannot proceed at all.
  - **Mount-specific problems** are warnings and each skips the **whole
    mount**: a ``docname conflict``, a missing ``dir``/``files`` path, a
    file with an unregistered suffix, and a ``strict_mount_at`` violation
    all drop the entire mount with exactly one warning — the build then
    emits *no* further warnings (no ``toc.not_included`` orphans, no
    ``toc.circular`` toctree noise), proving the host was left untouched.
    An out-of-range ``toctree_index`` skips only the toctree wiring and
    marks the mount's docs as orphans (no ``toc.not_included`` follows),
    and the existing ``attach_to``/``path_check`` warnings are typed too.
    Each
    warning names the offending mount by its config index and source path
    (e.g. ``mounts[0] (dir=/abs/path/to/bundle)``) and carries a
    ``mounts.<subtype>`` type, so users can suppress one problem
    (``"mounts.docname_conflict"``) or all of them at once
    (``"mounts"``) via
    :confval:`suppress_warnings <sphinx:suppress_warnings>` and escalate
    it to a build failure with ``sphinx-build -W``. See
    :ref:`warnings-and-errors`.

- The example project (``tests/example/docs``) gained a **warning
  showcase**: its ``ubproject.toml`` ends with one commented-out
  ``[[mounts]]`` block per warning the extension can emit, each with a
  comment explaining why it fires, backed by the demo bundles in
  ``tests/example/warnings/bundles/``. Uncomment a block and rebuild to
  see that warning in isolation; with all blocks commented the example
  builds warning-clean. See the "Warning showcase" section in
  ``tests/example/docs/ubproject.toml``.

.. _`release:0.1.3`:

0.1.3
-----

:Released: 2026-08-06

- Mounted paths are now registered with the same type the running Sphinx uses
  for its own documents — ``str`` on Sphinx 7.4, ``pathlib.Path`` from Sphinx
  8.0 on. Sphinx changed the type it keeps in ``Project._docname_to_path`` /
  ``_path_to_docname`` in 8.0, and each version reads those maps back assuming
  its own type, so no single stored type is correct across the supported
  range. Storing ``Path`` unconditionally crashed every HTML build with a
  mount on Sphinx 7.4 (``TypeError: 'PosixPath' object is not subscriptable``,
  raised while writing output); storing ``str`` unconditionally would instead
  make ``env.path2doc()`` silently return the absolute path minus its suffix
  rather than the docname on Sphinx 8.0+, which surfaces as spurious
  "document isn't included in any toctree" warnings for mounted documents
  pulled in via ``include::``. See `issue #21
  <https://github.com/useblocks/sphinx-mounts/issues/21>`__.

- Documented how `Sphinx-Needs <https://sphinx-needs.readthedocs.io/>`__
  directives resolve file paths inside a mounted bundle, and which of those
  references ``path_check`` and Sphinx's incremental rebuild can see — see
  :ref:`needs-file-references`. No behaviour change in the extension itself.

  The example project gained a ``showcase/needs`` bundle covering all three
  doc-relative references (``needimport``, ``needreport`` ``:template:``, and
  the PlantUML ``!include`` shared by ``needuml`` / ``needarch``), one page per
  directive, plus matching non-Bazel tests in
  ``tests/test_path_directives.py``. The example's host project also reads its
  Sphinx-Needs options from the ``[needs]`` table of the same
  ``ubproject.toml`` that declares the mounts, demonstrating the shared-TOML
  convention end to end.

.. _`release:0.1.2`:

0.1.2
-----

:Released: 2026-07-29

- New per-mount ``attach_each`` option (file-list mode only). With
  ``attach_to`` set, ``attach_each = true`` wires *every* listed file into
  the host toctree — in ``files`` order — instead of only ``entry_doc``, so
  a hand-picked set of loose files can be mounted without authoring an
  ``index`` doc to stitch them together (and without the orphan warnings
  that would otherwise fail a ``-W`` build). Requires ``attach_to``, is
  mutually exclusive with ``entry_doc``, and is rejected in directory mode;
  all three are enforced at config validation. See :ref:`attach-each`.

.. _`release:0.1.1`:

0.1.1
-----

:Released: 2026-06-14

- Added per-mount ``path_check`` option (``"error"`` default / ``"warn"`` /
  ``"off"``). Directives inside a mounted bundle that reference a file
  outside the bundle root (a leading-slash path, or one that climbs out
  with ``..``) now fail the build by default, keeping bundles
  self-contained. Set ``path_check = "warn"`` or ``"off"`` to relax it.
- Documented and added regression tests confirming that build diagnostics
  (warnings and errors) for mounted documents are emitted with the
  **absolute** path of the external source file plus a line number — so an
  editor's problem matcher, a terminal Ctrl+click, or a CI annotation can
  jump straight to the real source. Covered across docutils-native directives,
  Sphinx core, and third-party extensions (``sphinxcontrib.plantuml`` /
  ``sphinxcontrib.mermaid``). See :ref:`diagnostic-locations`.
- Added regression tests confirming Sphinx's incremental rebuild re-reads
  mounted documents when their content changes. Two paths are covered: a
  file-list-mounted doc whose own source is edited, and a mounted doc whose
  *referenced* file changes while the doc itself is untouched — the latter
  across every file-referencing directive (``literalinclude``, ``include``,
  ``csv-table :file:``, ``raw :file:``, ``image``, ``figure``, ``graphviz``,
  ``uml``, ``mermaid``). Detection needs no extension code: it rides on the
  absolute external paths recorded in ``Project._docname_to_path`` and
  ``env.dependencies``, which Sphinx stats on each rebuild.
- The CI test matrix now exercises Sphinx 8 on Python 3.12, alongside the
  existing Sphinx 7 and Sphinx 9 cells. The matrix previously covered only
  the lower (``>=7.4``) and upper (``<10``) bounds of the supported Sphinx
  range, leaving Sphinx 8 in the middle untested; all three major versions
  are now verified on every CI run.

.. _`release:0.1.0`:

0.1.0
-----

:Released: 2026-05-21

Initial release of **sphinx-mounts** — a Sphinx extension that mounts external
RST source trees into a Sphinx build *without copying or symlinking the
files*. Sources stay where they live (a Bazel ``bazel-bin/`` output tree, a
sibling repository, a generated cache directory) and are made visible to
Sphinx at a configured docname prefix.

Mount-aware project
...................

- Mount-aware :class:`sphinx.project.Project` subclass that injects external
  docnames at ``builder-inited`` time. Sphinx's reader opens the absolute
  external path directly: storing absolute paths in
  ``Project._docname_to_path`` means that when Sphinx later computes
  ``srcdir / stored_path`` the absolute right operand wins and the external
  file is read in place.
- Discovery iterates whatever Sphinx has registered in
  :confval:`sphinx:source_suffix`, so any format with a parser extension
  is supported: ``.rst`` by default, ``.md`` when ``myst_parser`` is
  loaded, plus anything else a project plugs in. See
  :ref:`source-formats`.
- Two mount modes, mutually exclusive per mount: **directory mode**
  (``dir = "..."`` walks a tree) and **file-list mode**
  (``files = [...]`` cherry-picks individual files, possibly just one).
  File-list basenames become flat docname tails under ``mount_at``;
  every listed file must have an extension Sphinx knows about.
- ``mount_at`` is now optional. When omitted, the bundle mounts at the
  host project root — a bundle file ``tutorial.rst`` becomes docname
  ``tutorial``. Useful when you want to pull a whole directory in as
  a source bundle with no prefix renaming.
- New per-mount ``strict_mount_at`` boolean (default ``false``) makes
  a host directory at ``<srcdir>/<mount_at>/`` a build error before
  file discovery. The default per-docname collision check stays the
  only gate when ``strict_mount_at`` is left off; the new flag is for
  tightly-disciplined projects that want any host directory at the
  mount point to fail loudly rather than pass silently. Rejected at
  config validation when combined with a root mount, since the host
  srcdir always exists. See :ref:`strict-mount-at`.
- Relative paths declared in ``ubproject.toml`` are anchored to the
  **TOML file's own directory** (not to ``confdir``). The TOML is
  therefore self-describing — placing it in a subdirectory of confdir
  no longer silently re-anchors its paths. ``conf.py``-declared mounts
  still anchor to ``confdir`` as before. See :ref:`path-anchoring`.
- Directory mounts are now walked with `ignore-python
  <https://pypi.org/project/ignore-python/>`__ — the same Rust ``ignore``
  crate binding that drives `sphinx-codelinks`_ and `ubCode`_. In-bundle
  ``.gitignore`` and ``.ignore`` files are respected by default; parent
  directories are *not* scanned (so mounts under a host-gitignored
  path such as ``bazel-bin/`` still discover their files). See
  :ref:`file-discovery`.
- Per-mount ``include`` / ``exclude`` lists replace the earlier
  ``exclude_patterns`` field, aligning with sphinx-codelinks'
  ``source_discover`` schema (``include`` allowlist, ``exclude``
  denylist, both gitignore-style). A new per-mount ``gitignore``
  boolean (default ``true``) lets a project opt out of honouring a
  sibling repository's ``.gitignore`` when mounting it.
- Bazel integration test fixture and ``tox -e bazel`` environment.

Declarative TOML config
.......................

- New ``mounts_from_toml`` config value (default ``"ubproject.toml"``) names
  a TOML file relative to ``confdir``. The TOML file is the **primary**
  config target, so IDE plugins, language servers, and other non-Python
  tooling can read the mount mapping without evaluating ``conf.py``. Schema
  is a top-level ``[[mounts]]`` array of tables. See :doc:`configuration`
  for the rationale.
- ``mounts = [...]`` in ``conf.py`` continues to work as a fallback when no
  TOML file is present, or when ``mounts_from_toml`` is set to ``None``. If
  both are present, the TOML file wins.

Toctree integration
...................

- New ``attach_to`` per-mount option auto-wires the mount's entry doc into a
  host toctree at build time, so the host doc can stay buildable when the
  mount is absent. ``toctree_index`` (0-based) picks *which* toctree in the
  host doc to extend; an out-of-range index fails the build loudly with an
  ``ExtensionError``. ``entry_doc`` (default ``"index"``) selects which file
  inside the mount is wired in.
- If ``attach_to`` is set and the host doc contains no toctree, the
  extension adds one **at the end of the first top-level section**. The
  host keeps full control of its content prefix; injected references are
  always at the bottom. See :ref:`toctree-integration`.
