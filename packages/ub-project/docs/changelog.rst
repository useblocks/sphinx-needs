.. _changelog:

Changelog
=========

.. _`release:1.4.0`:

1.4.0
-----

:Released: 2026-12-07

A project file that ``extend``\ s another is read with the file it inherits from, as
ubCode reads it (`sphinx-needs#2469 <https://github.com/useblocks/sphinx-needs/issues/2469>`__):
``load_project`` follows the chain, ``ProjectChain.merge()`` folds it, table by table, and
``read_project_variants`` reads the variant data across it. Without ``extend``, a
wrong-typed ``[needs] variant_data`` or ``variant_data_file`` beside a ``[variants]`` table
that is read is now a ``ProjectConfigError``, where it was a finding, and so are three
failures that escaped as other exceptions.
Sphinx-Needs 9.4.0, sphinx-mounts 0.5.0, sphinx-codelinks 2.3.0, sphinx-ub-directives 0.3.0
and ub-test-reports 2.1.0 require this release.

- **load_project follows extend.** ``load_project(path)`` reads the file and every file its
  top-level ``extend`` names, each joined onto the directory of the file that declares it
  and normalised lexically; a cycle, a missing or invalid base, and an ``extend`` that is
  not one path naming a file are each a ``ProjectConfigError``.
- **One merge, ubCode's.** ``ProjectChain.merge()`` folds the chain into one document with
  ubCode's rule for each table the sphinx-needs family reads (``MERGE_RULES``: ``[needs]``
  key by key with every key whole, ``variant_data`` and ``[variants] data`` deep,
  ``[source] extend_exclude`` and ``extend_include`` chained, ``[codelinks]`` whole,
  ``[test_reports]`` entries folded key by key, and so on), and records the file each value
  came from, so that a relative path is anchored at the directory of the file that set it
  (``MergedProject.origin``, ``MergedProject.anchor``).
- **Variant data across the chain.** ``read_project_variants(chain)`` is ``read_variants``
  over the merged document: the location is chosen once, a base's data file is anchored at
  the base's directory, and every file is held to the types of the variant keys.
  ``read_variants`` keeps its signature; what it refuses changes as the next bullet says.
- **Behaviour change: the location not read is held to its types.** A ``[needs]
  variant_data`` that is not a table, or a ``[needs] variant_data_file`` that is not a
  string, beside a ``[variants]`` table that is read is now a ``ProjectConfigError`` from
  ``read_variants`` and ``read_project_variants`` alike, as ubCode refuses it; it used to
  be ignored with a ``variant_data_location`` finding (reading contract section 6.4).
- **Per-file types for every consumer.** ``ProjectChain.check_types(table, types)`` holds
  every file of a chain, on its own, to the top-level types of the keys a consumer reads,
  as ubCode's typed reading does before it merges: a base's wrong-typed value is refused
  even where a nearer file replaces it, naming the base. ``read_project_variants`` uses it
  for the four variant keys.
- **A consumer's own directory for the named file.** ``MergedProject.directory`` and
  ``.anchor``, and ``read_project_variants``, take ``named_directory``: the named file's
  values are anchored there, a base's at the base's directory. A consumer passes the named
  file unresolved, so that ``extend`` is followed from a symlink's own directory as in
  ubCode, and keeps anchoring the named file's paths where it always did.
- **Every refusal is a ProjectConfigError.** ``load_toml``, ``loads_toml`` and
  ``load_project`` also wrap a path the system refuses (a NUL in it, shown escaped), an
  integer past Python's conversion limit, which escaped as ``ValueError``, and nesting
  deeper than the parser can follow, which escaped as ``RecursionError``.
- **The named file is the one the system reads.** ``load_project`` names the file it is
  given lexically, as ubCode does, unless a ``..`` after a symlink makes that another
  file (``conf/link/../ubproject.toml``): then it keeps the file the system reads, so a
  project without ``extend`` reads exactly what it always read.
- **check_types reads an integer as a float**, as ubCode's typed parse does.
- **The contract and the corpus.** The reading contract gains section 11; the conformance
  corpus gains 24 ``extend-*`` cases in its existing vocabulary and two refusals of a
  wrong-typed ``[needs]`` key beside ``[variants]``; every case is now read with its
  ``extend`` chain followed, and every case without one by ``read_variants`` too. ubCode
  vendors the corpus with these cases.

.. _`release:1.3.0`:

1.3.0
-----

:Released: 2026-11-19

``ubproject.toml`` is read as TOML 1.1, and ``loads_toml`` parses TOML text that does not
come from a file of its own exactly as ``load_toml`` parses a file. Below Python 3.15 the
package now depends on ``tomli`` 2.4 or later, its first dependency. Sphinx-Needs 9.3.0,
sphinx-mounts 0.4.0, sphinx-codelinks 2.2.0 and sphinx-ub-directives 0.2.0 require this
release.

- **TOML 1.1.** ``load_toml`` reads ``ubproject.toml`` as TOML 1.1, so the file may break an
  inline table over several lines or end it with a trailing comma, use the ``\e`` and
  ``\xHH`` escapes, and write a time or a datetime without seconds; valid TOML 1.0 reads as
  before, pathological nesting aside (reading contract section 2.4). Below Python 3.15 that
  takes ``tomli`` 2.4 or later, the standard library reader's TOML 1.1 backport, which the
  package now depends on there and only there (``tomllib`` reads TOML 1.1 from 3.15, so the
  dependency goes when 3.14 is dropped). The reading contract says TOML 1.1 (section 3.1)
  and no longer names one reader's nesting limit (section 2.4); the conformance corpus is
  unchanged
  (`sphinx-needs#2476 <https://github.com/useblocks/sphinx-needs/pull/2476>`__).
- **The text twin of load_toml.** ``loads_toml(text, source)`` parses TOML that does not come
  from a file of its own -- text read through a consumer's own source tree, say -- exactly as
  ``load_toml`` parses a file: invalid TOML is a ``ProjectConfigError`` naming *source*, with
  the parser's error as its cause. No TOML library name or exception class is part of the
  API.

.. _`release:1.2.0`:

1.2.0
-----

:Released: 2026-11-04

One addition, for a consumer's command line. A variant data file given from outside
``ubproject.toml`` -- sphinx-needs' ``-D needs_variant_data_file`` -- now replaces the data
file of the location read and nothing else: the location, its inline table, the refusals and
the findings stay those of the file as written. Every existing call is unchanged. The
reading contract gains section 6.8 and the conformance corpus twelve cases, none of them
Python-only, so a vendored copy is due a refresh. sphinx-needs 9.2.0 requires this release.

- **A data-file override swaps the file, never the table.** ``read_variants`` takes
  ``data_file_override``, a variant data file from outside the document (a consumer's
  command line). It replaces the data file of the location read, which is then never
  opened, and that location's inline table is still merged over it; the location, the
  refusals and the findings stay those of the document as written, and with neither
  location declared the override is read as ``[variants]``. ``NO_DATA_FILE`` is the
  override that names no file: the location's file is replaced by none, unopened, and its
  inline table is the whole map. The reading contract gains section 6.8, and the
  conformance corpus a ``data_file_override`` case key (``""`` for ``NO_DATA_FILE``) and
  twelve cases (60 to 72, none Python-only), so ubCode owes a re-vendor and a runner that
  passes the key
  (`sphinx-needs#2378 <https://github.com/useblocks/sphinx-needs/issues/2378>`__).
  The default, and every existing call, is unchanged.

- ty's ``unsound-assignment`` rule now checks this package too, as ``unsound-return-statement``
  already did. The two values it flagged in ``project.py`` -- the ``tomllib.load`` result and
  a table narrowed by ``isinstance`` -- are cast to what they are, ``dict[str, object]`` and
  ``Mapping[str, object]``; nothing changes at run time
  (`#1835 <https://github.com/useblocks/sphinx-needs/issues/1835>`__).

.. _`release:1.1.0`:

1.1.0
-----

:Released: 2026-09-30

One addition, for the consumer that is next in line. sphinx-needs is about to read its
variant data through this package, and a sphinx-needs project may keep its configuration
under a prefix (``needs_from_toml_table``); such a project now has a place for
``[variants]`` too. ubCode is unaffected -- it has no prefix -- and the conformance corpus
gains three cases (57 to 60), all Python-only, so a vendored copy is due a refresh but
its runner skips them.

- **``[variants]`` under a consumer's prefix.** ``read_variants`` takes
  ``variants_table``, the path of ``[variants]`` as ``needs_table`` is the path of
  ``[needs]``, so a consumer that nests its configuration (``[tool.acme.needs]`` in a
  ``pyproject.toml``, where a top-level ``[variants]`` is not allowed) reads
  ``[tool.acme.variants]`` beside it; diagnostic paths and messages name the table there.
  The default, and every existing call, is unchanged.

.. _`release:1.0.0`:

1.0.0
-----

:Released: 2026-09-30

The first release, as **1.0.0**: the shared reader for ``ubproject.toml`` across the
sphinx-needs family and ubCode. It has no consumers yet -- sphinx-test-reports,
sphinx-needs, sphinx-mounts and sphinx-codelinks will adopt it one release each, after this one
is published.

- **Find, load, select, anchor.** ``find_project_config`` walks up from a directory to the
  repository root (outside a repository, to the distribution root) and returns the first
  ``ubproject.toml``; ``load_toml`` reads it, reporting every failure as a
  ``ProjectConfigError`` naming the file; ``select_table`` picks a dotted table such as
  ``tool.acme.needs``; ``anchor`` joins a relative path onto the file's directory and
  never resolves it.
- **The** ``[variants]`` **table.** ``read_variants`` reads ``[variants] data`` (an inline
  table) and ``[variants] data_file`` (one path), falling back to the legacy
  ``[needs] variant_data`` and ``[needs] variant_data_file``. The location is chosen whole:
  when both are set, ``[variants]`` is read and each ignored ``[needs]`` key is reported.
  Findings are returned as ``Diagnostic`` values -- ``variant_data_location``,
  ``variant_data_legacy_location`` and ``variants_unknown_key`` -- and never logged, so
  each consumer decides what they are worth.
- **One copy of the variant-data merge.** ``validate_variant_data``,
  ``load_variant_data_file``, ``deep_merge`` and ``resolve_variant_data``, to replace the
  copies in sphinx-needs and sphinx-mounts once they adopt it. ``resolve_variant_data`` always returns a new
  mapping; every value error names the dotted path and every file error names the file,
  each with the rule it broke.
- **Standard library only.** No Sphinx, no docutils and no sibling distribution, so tools
  that run without the documentation toolchain can use it.
- **A conformance corpus**, ``tests/fixtures/ubproject_reading_conformance.toml``: the
  executable half of the reading contract, held canonically here, which ubCode is to
  vendor.
