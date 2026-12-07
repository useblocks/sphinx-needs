# The `ubproject.toml` reading contract

This document is the **normative** specification of how the parts of `ubproject.toml`
that more than one tool reads are read: finding and loading the file, selecting a table,
anchoring a relative path, the `[variants]` table and its `[needs]` fallback, the
variant-data merge, and following `extend` -- the chain of files a project inherits from,
and how it is merged (§11).

It exists because the file is read by five readers in two languages — sphinx-needs,
sphinx-mounts, sphinx-codelinks, sphinx-test-reports and ubCode — and a rule that is only
written down in one of them is a rule the others will diverge from. The Python half of the
contract is this package; the executable half is the corpus
[`tests/fixtures/ubproject_reading_conformance.toml`](../tests/fixtures/ubproject_reading_conformance.toml),
which this repository holds canonically and ubCode is to vendor (its reader does not read
`[variants]` yet).

Audience: implementers of a second reader, and anyone changing this package.

Status: describes the implementation as it is. When behaviour changes, this document, the
corpus and the tests change in the same commit. Every rule names the test that enforces it;
"corpus: `name`" means the conformance case of that name, run by
`tests/test_conformance.py::test_case`.

## 1. Scope, and what is deliberately out

1. This package provides **mechanisms and no policy.** Discovery (walk up, or read a Sphinx
   `confdir`), whether a finding is worth a warning, and how a command line (`-D` in Sphinx,
   `-c` in ubCode) interacts with the file are each consumer's decision — with one
   exception, the variant data file, whose override every reader applies alike (§6.8):
   which values of a command line are such an override stays the consumer's.
   Enforced by: the API itself — no function takes a logger, a Sphinx object or a
   command line, and the one override `read_variants` takes is a file, or `NO_DATA_FILE`; §6 findings are
   returned (`tests/test_variants.py::TestDiagnostics`).
2. The variant-**condition** grammar (`var.edition == 'pro'`) is not here. It has its own
   corpus, `packages/sphinx-mounts/tests/fixtures/variant_condition_conformance.toml`.
3. The package imports **the standard library, plus the TOML 1.1 backport `tomli` below
   Python 3.15, and nothing else**: no Sphinx, no docutils, no workspace member.
   Enforced by: `tests/test_imports.py::test_no_sphinx_docutils_or_sibling_is_imported`,
   `tests/test_imports.py::test_only_the_standard_library_is_imported`,
   `tests/test_imports.py::test_only_the_declared_distributions_are_admitted`, and CI's
   `toolchain-free` job, which runs this suite where Sphinx is not installed, and again
   on Python 3.15, where `tomli` is not.
4. Every hard failure is an `ProjectConfigError` whose message names the file (or the dotted
   path inside the data) and the rule broken. Nothing else is raised for a problem with
   the file's bytes, syntax or values. Nesting deeper than a few hundred levels is out of
   contract -- each reader has its own limit -- but past this package's it is still a
   `ProjectConfigError`, as is a path holding a NUL.
   Enforced by: `tests/test_variants.py::TestRefusals`, `tests/test_project.py::TestLoadToml`,
   `tests/test_project.py::test_loads_toml_refuses_what_load_toml_refuses`,
   `tests/test_variant_data.py::TestValidate::test_invalid_shapes_name_the_path_and_the_rule`.
5. **Following `extend` is in scope** (§11): the chain of files, its refusals, ubCode's merge
   rule for each table the sphinx-needs family reads, and where each merged value came
   from. Which tables a consumer reads, whether it follows `extend` at all under a prefix
   (§11.6), and what it says about a finding stay the consumer's. A table §11.3 does not
   list is merged by a generic rule, outside this contract.
   Enforced by: `tests/test_extend.py`; corpus: the `extend-*` cases.

## 2. Finding the file — `find_project_config`

1. The search starts at the given directory, made absolute **without** resolving symlinks,
   and moves up one parent at a time. The first directory holding a *file* of the given
   name (default `ubproject.toml`) ends it successfully; a directory of that name is not
   the file.
   Enforced by: `tests/test_project.py::TestFindProjectConfig::test_finds_the_file_in_the_starting_directory`,
   `…::test_walks_up_to_the_repository_root`,
   `…::test_a_directory_named_like_the_file_is_not_the_file`,
   `…::test_a_relative_start_is_searched_from_the_working_directory`,
   `…::test_an_explicit_filename_is_searched_for`,
   `…::test_a_symlinked_start_walks_the_link_s_parents`.
2. The search never passes the **project boundary**: the nearest ancestor holding `.git`
   (a directory or a file); only when no ancestor holds `.git`, the nearest ancestor
   holding `pyproject.toml`; with neither, the filesystem root. The boundary directory
   itself is still searched.
   Enforced by: `…::test_stops_at_a_nested_repository_without_the_file`,
   `…::test_stops_at_the_distribution_root_without_a_repository`,
   `…::test_the_file_at_the_distribution_root_is_still_found`,
   `…::test_the_file_wins_over_the_marker_in_one_directory`.
3. Inside a repository, a `pyproject.toml` on the way up does **not** end the search: it
   marks a Python distribution (a `docs/` dependency set, a workspace member), not the
   project.
   Enforced by: `…::test_a_pyproject_toml_beside_conf_py_does_not_end_the_search`,
   `…::test_walks_past_a_workspace_member_pyproject_toml`.
4. A fruitless search calls `report` exactly once, naming the start and the boundary that
   ended it; a successful one never calls it.
   Enforced by: `…::test_a_fruitless_search_reports_where_it_ended`,
   `…::test_a_fruitless_search_reports_the_distribution_root`,
   `…::test_a_successful_search_reports_nothing`,
   `…::test_an_explicit_filename_that_is_absent_is_reported`.

Whether a consumer walks at all is its own decision (§1.1). The walk is test-reports'
existing behaviour, moved here unchanged.

## 3. Loading — `load_toml`, `loads_toml`

1. The file is parsed as UTF-8 TOML 1.1. Invalid TOML, bytes that are not UTF-8, a
   missing file, a directory and an unreadable file are each an `ProjectConfigError` naming
   the file.
   Enforced by: `tests/test_project.py::TestLoadToml` (all six tests, including
   `test_a_non_utf8_file_names_the_file`), and
   `tests/test_project.py::TestLoadsToml::test_toml_1_1_is_read` for TOML 1.1.
2. `loads_toml(text, source)` parses a text the same way; invalid TOML is an
   `ProjectConfigError` naming *source*.
   Enforced by: `tests/test_project.py::TestLoadsToml`.

## 4. Selecting a table — `select_table`

1. A table path is dotted (`"tool.acme.needs"`) or a sequence of keys (for a key that
   itself contains a dot). An empty path or an empty segment is the caller's mistake
   (`ValueError`), not the file's.
   Enforced by: `tests/test_project.py::TestSelectTable::test_a_dotted_path`,
   `…::test_a_sequence_path_can_hold_a_dotted_key`,
   `…::test_a_malformed_path_is_the_callers_mistake`.
2. A segment that is **absent** makes the whole path absent (`None`). A segment that is
   present but **not a table** is an `ProjectConfigError` naming the dotted path so far — never
   read as absent. A path is spelled as TOML spells it: a segment that is not a bare key
   is quoted by the rule in §7.2 (`tool."acme.docs".needs`), in messages and in diagnostic
   paths.
   Enforced by: `…::test_an_absent_table_is_none`,
   `…::test_a_segment_that_is_not_a_table_is_an_error`,
   `…::test_the_last_segment_not_a_table_is_an_error`; corpus:
   `prefix-segment-not-a-table`.

## 5. Anchoring — `anchor`

1. A relative path read from the file is anchored at **the directory of the file that
   declared it** — not a consumer's `confdir`, not the working directory.
   Enforced by: `tests/test_project.py::TestAnchor::test_a_relative_value_is_joined_onto_the_base`,
   `tests/test_variants.py::TestAnchoring::test_a_relative_data_file_is_anchored_at_the_toml_directory`;
   corpus: `relative-file-anchors-at-the-toml-directory`,
   `legacy-relative-file-anchors-at-the-toml-directory`.
2. Anchoring **joins** and does nothing else: symlinks are not resolved and `..` is not
   folded away. Whether to normalise is the consumer's decision (mounts resolves, for
   symlink confinement; test-reports keeps the form it was handed).
   Enforced by: `tests/test_project.py::TestAnchor::test_a_symlinked_base_is_not_resolved`,
   `tests/test_project.py::TestAnchor::test_a_parent_segment_is_kept`,
   `tests/test_variants.py::TestAnchoring::test_a_symlinked_toml_directory_is_not_resolved`;
   corpus: `relative-file-with-parent-segment-is-joined`.
3. An absolute path is returned untouched — a `..` in it is kept, and a symlink in it is
   not resolved.
   Enforced by: `tests/test_project.py::TestAnchor::test_an_absolute_value_is_untouched`,
   `tests/test_project.py::TestAnchor::test_an_absolute_value_with_a_parent_segment_is_untouched`,
   `tests/test_project.py::TestAnchor::test_an_absolute_value_through_a_symlink_is_untouched`;
   corpus: `absolute-file-is-untouched`.

## 6. The `[variants]` table — `read_variants`

```toml
[variants]
data_file = "variants.json"   # ONE path, a string
[variants.data]               # an inline table, deep-merged over the file
edition = "pro"
```

1. **Keys.** `[variants]` defines exactly two keys: `data`, a table, and `data_file`, one
   non-empty path string. A list of paths is refused, not read as its first entry.
   Enforced by: `tests/test_variants.py::TestRefusals` (`data-not-a-table`,
   `data-file-a-list`, `data-file-empty`); corpus: `data-not-a-table`,
   `data-file-is-one-string-not-a-list`, `data-file-empty-string`.
2. **The legacy location** is `[needs] variant_data` (a table) and
   `[needs] variant_data_file` (one path), held to the same types. The `[needs]` table's
   path is a parameter, so a consumer that nests it (`[tool.acme.needs]`) reads it there.
   `[variants]`' path is a parameter too (`variants_table`, default the top level): a
   consumer that prefixes its configuration passes BOTH tables under the prefix
   (`[tool.acme.needs]` and `[tool.acme.variants]`; sphinx-needs will, since a
   `pyproject.toml` cannot carry a top-level `[variants]`), and one that prefixes only
   `[needs]` reads `[variants]` at the top level. A `needs` or `variants` table at the
   other location is someone else's: not read, and not reported. A missing prefix segment
   makes the table absent; one that is not a table is refused (§4.2). The prefix is a
   Python consumer's option (sphinx-needs' `needs_from_toml_table`); ubCode's tables are
   always top-level, so the corpus cases that carry `needs_table` or `variants_table` are
   Python-only (§9.4).
   Enforced by: `tests/test_variants.py::TestPrefix` (including
   `test_prefixed_variants_win_over_the_prefixed_legacy_keys` and
   `test_a_top_level_variants_is_ignored_under_a_prefixed_variants_table`), `TestRefusals`
   (`legacy-data-not-a-table`, `legacy-data-file-not-a-string`); corpus:
   `needs-under-a-dotted-prefix`, `prefix-ignores-a-top-level-needs`,
   `prefix-with-variants-set`, `prefix-with-prefixed-variants`,
   `prefix-ignores-a-top-level-variants`, `legacy-data-not-a-table`.
3. **Declaring.** A location is *declared* when at least one of its two keys is set to a
   value — including `data = {}`. A `[variants]` table holding neither (empty, or only
   unknown keys) declares nothing, so it can never switch a project's `[needs]` data off.
   (TOML has no null; a Python caller's `None` is absent, as it is in `select_table`.)
   Enforced by: `tests/test_variants.py::TestPrecedence::test_an_empty_variants_table_declares_nothing`,
   `…::test_an_empty_inline_table_is_a_declaration`,
   `…::test_a_none_value_declares_nothing`,
   `TestDiagnostics::test_unknown_keys_do_not_declare_variants`; corpus:
   `empty-variants-table-alone`, `empty-variants-table-falls-back`,
   `empty-inline-table-declares-variants`, `unknown-keys-only-fall-back`.
4. **Precedence is whole-location.**

   | declared | read | findings |
   | --- | --- | --- |
   | `[variants]` only | `[variants]` | — |
   | `[needs]` only | `[needs]` | `variant_data_legacy_location` per key read |
   | both | `[variants]` | `variant_data_location` per `[needs]` key ignored |
   | neither | nothing: `{}`, no file | — |

   Both keys always come from ONE table; a `[needs]` file is never merged under a
   `[variants]` inline table, nor the reverse. The ignored location's keys are not
   opened, merged or reported as data, so a missing or malformed data file there is no
   error, nor is an empty `data_file` string; but its table must still be a table (§4.2),
   and its keys are **held to their types** (§6.1, §6.2: `data` / `variant_data` a table,
   `data_file` / `variant_data_file` a string), as ubCode's typed reading refuses a
   wrong-typed key wherever it sits. Both readers, `read_variants` and
   `read_project_variants`, apply that one check.
   Enforced by: `tests/test_variants.py::TestPrecedence` (the whole class),
   `tests/test_variants.py::test_the_location_not_read_is_held_to_its_types`,
   `tests/test_variants.py::test_an_empty_ignored_data_file_is_not_refused`; corpus: the seven
   `neither-location` … `needs-file-and-data` cases, the nine `both-*` cases (every
   combination of keys on each side), `ignored-location-is-not-read`,
   `ignored-legacy-data-file-of-the-wrong-type` and `ignored-legacy-data-of-the-wrong-type`.
5. **`[variants]` is refused if it is not a table.** The name is this contract's; reading
   `variants = [...]` as "no variant data" would be exactly the silent vanishing the table
   exists to end.
   Enforced by: `tests/test_variants.py::TestRefusals` (`variants-not-a-table`),
   `tests/test_variants.py::TestPrefix::test_a_prefixed_variants_table_that_is_not_a_table_is_refused`;
   corpus: `variants-not-a-table`.
6. **Unknown keys inside `[variants]` are tolerated**, each reported as
   `variants_unknown_key`, never an error: several tool versions read this table at once,
   and one that aborted on a key from a newer version would take the whole build down.
   The legacy spelling `variant_data` inside `[variants]` is such an unknown key.
   Enforced by: `tests/test_variants.py::TestDiagnostics::test_an_unknown_key_in_variants_is_reported_not_raised`;
   corpus: `unknown-key-beside-data`, `legacy-spelling-inside-variants-is-unknown`.
7. The result carries `data` (the merged map, §8.4), `data_file` (the anchored file of the
   location read, the override file when there is one (`None` for `NO_DATA_FILE`, §6.8),
   or `None`), `location`
   (`"variants"`, `"needs"` or `None`) and `diagnostics`.
8. **Overrides: a data-file override swaps the file, never the table.** A consumer may take
   one data file from outside the document — sphinx-needs: `-D needs_variant_data_file`,
   its one confval for both locations; ubCode: a `-c` of `variants.data_file` or of
   `needs.variant_data_file` — and pass it as `data_file_override`. Then:

   - it **replaces the data file of the location read**, and the file it replaces is
     never opened;
   - **that location's inline table still applies**, deep-merged over it (§8.4);
   - it **never decides the location**: the location is the one §6.4 chooses from the
     document as written, its replaced `data_file` included — `[variants]` when it
     declares, else `[needs]`; with neither declared it is read as `[variants]` with no
     inline table (`location` `"variants"`);
   - **the refusals and the findings are the document's**: a replaced value is still
     held to its type (§6.1, §6.2), every finding of §7 is reported as it would be
     without the override, and the override itself is never one — it is not a key of
     the document, so it is never reported as ignored (`variant_data_location`);
   - **an override may name no file** (`NO_DATA_FILE`; sphinx-needs: `-D
     needs_variant_data_file=`; ubCode: a `-c` of either key set to `""`): the location's
     data file is then replaced by none — not opened, not validated — and its inline
     table is the whole map, the location, refusals and findings staying the document's;
   - **its own file is opened** and held to §8.2. It is used as given: this package does
     not anchor it, and a relative override is anchored by the consumer by its own
     route's rule (sphinx-needs: the `confdir`; ubCode: where it anchors every `-c`
     path). Its refusal is its own file's, not attributed to the TOML or its table.

   A consumer with two spellings of the override that is given both with different
   values reports a configuration error of its own: this package receives at most one
   override. Every other key of a command line is the consumer's ordinary configuration
   layer. For ubCode this makes the
   two `-c` spellings one value, lifted out of the `-c` layer before the location is
   chosen; a key in a file the project `extend`s stays a declaration of the document --
   the location is chosen once, on the merged document of the chain (§11.5), and the
   override then replaces the data file that document holds, whichever file set it.
   Enforced by: `tests/test_variants.py::TestOverride` (the location, the findings, the
   override used as given, the refusals' wording), `tests/test_variants.py::TestNoDataFile`;
   corpus: the twelve `override-*` cases (the two `override-with-no-file*` for
   `NO_DATA_FILE`), and `extend-data-file-override-with-a-base`.

## 7. Diagnostics

1. Findings are **returned**, never logged, as `Diagnostic(code, path, message, severity)`.
   `code`, `path` and `message` are those of ubCode's `ConfigResolutionDiagnostic`;
   `severity` is this package's. Hard failures are never diagnostics (§1.4).
2. The codes are fixed, and they are the **bare subcodes**. ubCode is to carry them under
   its own `config.` prefix (`config.variant_data_location`), by its convention for
   fine-grained configuration diagnostics (`code` is optional there, and its variant-data
   diagnostics carry none today); the corpus compares the bare subcode, and ubCode's
   runner strips `config.` before comparing.

   | code | severity | `path` | when |
   | --- | --- | --- | --- |
   | `variant_data_location` | warning | the ignored key, e.g. `needs.variant_data_file` | both locations declared; one per ignored `[needs]` key |
   | `variant_data_legacy_location` | info | the key read, e.g. `needs.variant_data` | the data came from `[needs]`; one per key read |
   | `variants_unknown_key` | warning | `variants.<key>` | an unknown key in `[variants]`; one per key |

   `variant_data_legacy_location` is **informational and takes no side**: sphinx-needs
   will warn on it to move its users, ubCode will not because it supports several
   sphinx-needs versions at once. A path under a prefix carries the prefix
   (`tool.acme.needs.variant_data`, `tool.acme.variants.bogus`), and so does every message
   naming the table (`[tool.acme.variants] data must be a table`).

   **Path spelling, for every reader.** A `path` is dotted, one segment per key. A segment
   matching `[A-Za-z0-9_-]+` is written as a TOML bare key; any other is written as a TOML
   basic string with TOML's escapes — `"` and `\` backslash-escaped, control characters as
   `\b \t \n \f \r` or `\uXXXX` — and every other character as itself: `variants."a.b"`,
   `variants."café"`, `tool."acme.docs".needs.variant_data`. A rendered segment is TOML
   that names the same key again. ubCode is to render the same.
   Enforced by: `tests/test_variants.py::TestDiagnostics` (codes, paths, severities;
   `test_a_non_bare_key_is_a_toml_basic_string_in_the_path` for the examples,
   `test_a_rendered_path_reads_back_as_the_same_key` for the escapes),
   `tests/test_variants.py::TestPrefix` (`test_the_unknown_key_path_carries_a_non_bare_prefix`,
   one message test per finding, and `test_the_type_error_names_the_prefixed_variants_table`
   for the `data` and `data_file` type errors and the wrapped resolve error); corpus:
   `unknown-keys-are-rendered-as-toml`, `prefix-unknown-key-path-carries-the-prefix`;
   corpus: every non-refusal case compares codes and paths.
3. Order is stable — unknown keys sorted, then location findings in `variant_data`,
   `variant_data_file` order — but a second reader need not reproduce it: the corpus
   compares findings as a multiset. Message wording is not part of the contract.
   Enforced by: `tests/test_variants.py::TestDiagnostics::test_an_unknown_key_in_variants_is_reported_not_raised`,
   `…::test_both_set_names_every_ignored_key`,
   `…::test_unknown_keys_do_not_declare_variants`.

## 8. Variant data

1. **Shape.** A variant map is a table with string keys whose values are `str`, `bool`,
   `int` or `float`; arrays that are empty or hold scalars of ONE exact type (`[1, true]`
   and `[1, 1.5]` are mixed); or tables of the same shape. Anything else — `null`, a
   date-time, an array of tables or of arrays — is refused, naming the dotted path
   (`var.build.opt`).
   Enforced by: `tests/test_variant_data.py::TestValidate`; corpus: `valid-every-shape`,
   `invalid-mixed-array`, `invalid-bool-int-array`, `invalid-int-float-array`,
   `invalid-array-of-tables`, `invalid-datetime-value`, `invalid-null-in-file`.
2. **The data file** is JSON, UTF-8, holding an object of that shape, validated ON ITS
   OWN before the merge: an inline value cannot rescue an invalid file value. A missing
   file, a directory (reported as one), undecodable content and a non-object are each
   refused, naming the file.
   Enforced by: `tests/test_variant_data.py::TestLoad`; corpus: `missing-data-file`,
   `missing-legacy-data-file`, `invalid-file-not-json`, `invalid-file-not-an-object`,
   `invalid-file-value-overridden-by-valid-inline`.
3. **The merge** (`deep_merge`) recurses only where BOTH sides hold a table under the same
   key; everywhere else the override replaces the base wholesale — an array replaces an
   array, a scalar a table and a table a scalar. `false` is a value, not an absence.
   Neither input is modified. The merge is idempotent:
   `deep_merge(base, deep_merge(base, override)) == deep_merge(base, override)`.
   The result is plain tables (Python: `dict`) at every level the merge builds, whatever
   mapping type came in — an input TOML or JSON can express only as plain tables anyway.
   Enforced by: `tests/test_variant_data.py::TestDeepMerge` (including
   `test_does_not_mutate_either_side` and `test_is_idempotent` over every merge shape);
   corpus: the eight `merge-*` cases.
4. **Resolution** (`resolve_variant_data`) loads the file, validates the inline table, and
   deep-merges the inline table over the file. It always returns a **new** mapping —
   never the caller's inline table, even when there is no file — so a consumer may store
   and change the result without changing its own configuration.
   (Not normative, and not reproducible by a second reader: in this implementation a
   nested value taken whole from one side is that side's object.)
   Enforced by: `tests/test_variant_data.py::TestResolve::test_returns_a_fresh_mapping_with_no_file`,
   `…::test_returns_a_fresh_mapping_with_an_empty_inline_table`,
   `…::test_is_idempotent_over_an_already_merged_inline_map`.

## 9. The corpus

1. `tests/fixtures/ubproject_reading_conformance.toml` is canonical **here**; ubCode is
   to vendor it byte-for-byte with a provenance block prepended. Its header states the
   case format and the rules for every runner. A change to it is a change to this
   contract and owes ubCode a re-vendor.
2. Its bytes are protected: `.gitattributes` pins LF line endings, and the taplo and
   yamlfmt hooks exclude it — taplo, measured, would otherwise rewrap eleven expectation
   lines.
3. `tests/test_conformance.py` runs every case and pins the case COUNT, so a trimmed
   corpus is a red test.
   Enforced by: `tests/test_conformance.py::test_the_corpus_still_has_every_case`,
   `…::test_every_case_has_a_complete_expectation`,
   `…::test_the_corpus_header_records_where_it_is_canonical`.
4. **Rules for every runner** (stated in the header too): a case writes only inside its
   own directory; a case carrying `needs_table` or `variants_table` is Python-only and
   ubCode's runner skips it; a case carrying `data_file_override` is read with that file,
   joined onto the case directory, as the override of §6.8 (`""` is the override that
   names no file, `NO_DATA_FILE`); every case is read with its `extend` chain followed
   (§11: ubCode's runner through its project loader, the Python runner through
   `load_project` and `read_project_variants`; a case without `extend` is read by
   `read_variants` too, which must agree), a base above the child being modelled by
   writing the child below it with `toml_path`; codes compare as the bare
   subcode; integers beyond the signed 64-bit range are
   unspecified. A refusal is compared as a refusal, not by its reason — two rows
   (`data-file-empty-string`, `invalid-file-not-an-object`) would refuse for another
   reason too, and the unit tests pin their actual rule.
   Enforced by: `tests/test_conformance.py::test_a_case_cannot_write_outside_its_directory`,
   `tests/test_conformance.py::test_single_file_case_through_read_variants`.

## 10. For consumers

What a consumer has to do that this package deliberately does not:

1. **Map `""` to `None` before calling.** On the `conf.py` / `-D` route both sphinx-needs
   (`needs_variant_data_file = ""`) and sphinx-mounts read an empty data-file value as "no
   file". This package takes `Path | None` and refuses an empty `data_file` in the TOML
   (§6.1), so a consumer keeps its own route's meaning by mapping `""` to `None` itself.
   For `data_file_override` (§6.8) the consumer maps it to `NO_DATA_FILE`, the override
   that names no file: `None` there is "no override".
2. **Decide what each finding is worth** (§7): warn, log at a verbose level, or drop.
3. **Re-raise `ProjectConfigError` in its own vocabulary** (§1.4): a Sphinx configuration
   error, a non-zero exit.

## 11. Following `extend` -- `load_project`, `ProjectChain.merge`, `read_project_variants`

```toml
extend = "../ubproject.toml"   # ONE path, relative to THIS file's directory

[needs]
id_regex = "^[A-Z]{3,}"        # this file's value wins over the base's
```

A project file may name one base in a top-level `extend` key; the base may extend a
further file, and so on. ubCode reads the chain and folds it, nearest file winning, with a
hand-written rule per table (its `ExtendConfig` impls, `rust/ubc_config/src`); this
section is that behaviour, for the tables the sphinx-needs family reads, as of ubCode
e96caeec. Every `file:line` below is in that tree.

### 11.1 The chain

1. `load_project(path)` reads *path*, then the file its **top-level** `extend` names, then
   that file's, until a file has none. `ProjectChain.files` is nearest first; each
   `ProjectFile` holds the file's path and its own parsed document, `extend` included.
   (`parsing.rs:26-76`, `parse_toml_file_with_extends`.)
   Enforced by: `tests/test_extend.py::TestLoadProject::test_the_chain_is_nearest_first_and_keeps_each_file_s_own_document`;
   corpus: `extend-three-hop-chain`.
2. `extend` is **joined onto the directory of the file that declares it** -- not the named
   file's, not the working directory; an absolute value is kept, and `~` is a directory
   name like any other, never the home directory (ubCode's documentation shows
   `~/.config/...`, which its code does not expand). (`parsing.rs:43-50`, `utils.rs:216-221`.)
   Enforced by: `…::test_extend_is_joined_onto_the_declaring_file_s_directory`,
   `…::test_an_absolute_extend_is_followed`, `…::test_a_tilde_is_not_expanded`;
   corpus: `extend-is-relative-to-the-declaring-file`, `extend-absolute-path`,
   `extend-tilde-is-not-expanded`.
3. Every file of the chain is made absolute and **normalised lexically**: `..` is folded,
   and no symlink is resolved, so a base keeps the name it was reached by. That name is
   the identity a cycle is detected on (11.2) and the directory the base's own relative
   paths are anchored at (11.4). It is the one place this package normalises a path
   (contrast §5.2), because ubCode does (`canonicalize_path(.., false)`, `parsing.rs:50`,
   `:135-150`). (Out of contract: ubCode keeps a `..` when the extended file is itself a
   symlink.)
   Enforced by: `tests/test_extend.py::TestLoadProject::test_a_parent_segment_is_folded_lexically`,
   `…::test_a_symlink_is_not_resolved`; corpus: `extend-path-is-normalised-lexically`.
4. **The named file** is named the same way, with one exception: when its path has a `..`
   and the lexical name is not the file the system opens at that path (a `..` after a
   symlink: `conf/link/../ubproject.toml`, `link` pointing elsewhere), it keeps the
   system's file -- its directory resolved, the file itself left in place -- and its
   `extend` is followed from there. A project without `extend` so reads exactly the file
   it always read; ubCode would read the lexical one, so this case is **out of contract**.
   Enforced by: `…::test_a_parent_segment_in_the_named_path_folds_when_it_is_the_same_file`,
   `…::test_a_named_path_through_a_symlink_and_a_parent_reads_what_the_system_reads`.
5. This package resolves no other path it is handed. **The rule for consumers:** pass the
   named file UNRESOLVED (made absolute, a symlink kept), so that `extend` is followed
   from the link's directory, as ubCode follows it -- one answer for every consumer in a
   build. A consumer that has always anchored the named file's OWN relative paths at the
   resolved file's directory keeps doing so by passing that directory as
   `named_directory` (`MergedProject.directory` / `.anchor`, `read_project_variants`):
   only the named file's values move, a base's are anchored at the base's lexical
   directory either way, and a project without `extend` reads exactly as before.
   Enforced by: `tests/test_extend.py::TestNamedDirectory`,
   `tests/test_variants.py::test_the_named_file_s_data_file_may_anchor_elsewhere`.
6. There is no depth limit. `load_project(path, follow=False)` reads *path* alone.
   Enforced by: `tests/test_extend.py::TestLoadProject::test_there_is_no_depth_limit`,
   `…::test_follow_false_reads_the_named_file_alone`.

### 11.2 Refusals

Each is a `ProjectConfigError` -- never another exception -- and refuses the whole chain:

| input | message names | ubCode |
| --- | --- | --- |
| `extend` not a string (a list of bases included), or `""` | the declaring file and the value | a type error of that file (`top.rs:39`); `""` names the declaring directory, an I/O error |
| `extend` naming a directory | the declaring file, the value and the directory | an I/O error reading it |
| a base that is missing, unreadable, not UTF-8 or not valid TOML (nested too deeply included), or a path the system refuses (a NUL in it, which a TOML escape can write, shown escaped) | the base first, then the declaring file and its value | `ParseError::Io` / `Validation`, naming the base (`parsing.rs:95-104`) |
| a file reached a second time, itself included | `` circular `extend`: <file> is extended again ``, then the chain | `ParseError::CircularExtend` (`parsing.rs:36-38`, `:211-212`) |

Enforced by: `tests/test_extend.py::TestRefusals`; corpus: `extend-missing-base`,
`extend-cycle`, `extend-self`, `extend-not-a-string`, `extend-names-a-directory`,
`extend-empty-string`, `extend-base-invalid-toml`.

### 11.3 The merge -- `ProjectChain.merge`

The chain is folded from the outermost file inwards, each nearer file over what it
inherits (`parsing.rs:60-67`). A key is **set** in a file when the file holds it, whatever
its value -- `[]`, `{}`, `""` and `false` included (ubCode's `Field::Set`, `utils.rs:13-27`).
Five rules, one per value, named by `Merge` and given for the whole document by one
declarative table, `MERGE_RULES`:

- **whole** -- the nearest file that sets the key wins, its value taken whole: an array, or
  a table of entries, is never merged with the base's (`Field::replace_unset`);
- **key by key** -- when the nearest value is a table, each of its keys and the base's by
  its own rule; a nearest value that is not a table is taken whole, and a farther one that
  is not a table ends the merge there, as the pairwise fold does;
- **deep** -- key by key at every level where both sides hold a table, the rule of §8.3;
- **chain** -- arrays concatenated, the outermost file's elements first (ruff's order);
- **not inherited** -- `extend` is absent from the merged document (it has no further base),
  and `virtual` is the named file's own or absent (`top.rs:230-231`).

| key | rule | mirrors |
| --- | --- | --- |
| `extend` | not inherited, dropped | `top.rs:230` |
| `virtual` | not inherited, the named file's | `top.rs:231` |
| `build_tags` | whole | `top.rs:312` |
| `[project]` | key by key, each whole | `project.rs:151-176` |
| `[needs]` | key by key, **each whole** -- `types`, `links`, `fields`, `extra_links`, `external_needs` and every other table or array, by entry never | `needs/input.rs:498-627` (`:571` `types`) |
| `[needs] remote` | whole (a child's table wins wholesale) | `needs/remote.rs:71-79` |
| `[needs] schema` | whole (sphinx-needs' own key; ubCode has none) | -- |
| `[needs] variant_data` | deep | `needs/input.rs:612`, `variants.rs:184-190` |
| `[variants]` | key by key: `data` deep, `data_file` and every unknown key whole | `variants.rs:149-168` |
| `[parse]` | key by key, each whole (`directive_presets`, `directive_templates`, `template_contexts` included) | `parse.rs:1646-1709` |
| `[parse] parsers` | by entry name, each entry whole | `parse.rs:1636-1644` |
| `[parse] extensions` | by entry name, each entry whole; the array spelling `["x"]` is the entries `{ x = true }`, on every side, before the merge | `parse.rs:1312-1331`, `:1622-1633` |
| `[source]` | key by key, each whole (`exclude`, `include`, `dir`, and the arrays `mounts` and `variant_sources`) | `source.rs:215-273` |
| `[source] extend_exclude`, `extend_include` | chain | `source.rs:201-213`, `:252-254` |
| `[codelinks]` | whole: the nearest file's table | `codelinks.rs:1201-1211` |
| `[test_reports]` | key by key, each whole (unknown keys included) | `test_reports.rs:906-961` |
| `[test_reports] file`, `suite`, `case` | key by key when both are tables, each key whole; an array spelling is one value, taken whole | `test_reports.rs:1006-1035` |
| `[test_reports] build`, `build.needs` | key by key, each whole | `test_reports.rs:963-1004` |
| `[test_reports] report_template` | whole, its origin (11.4) its anchoring base; `""` is not set | `test_reports.rs:890-901`, `:939-942` |
| any other table | key by key, one level, each whole | **outside this contract** |

A table the last row covers is merged by ubCode's dominant rule, which ubCode does not
apply everywhere (it merges `[quality.types]` by entry and takes `[needs_json]` whole):
a consumer that reads such a table owns its rule. ubCode reads every file of the chain
against its typed schema BEFORE the fold, so a value of the wrong type in a base is a
refusal there even where a nearer file replaces it; `merge` holds nothing to a type, and
each reader checks the tables it reads with `ProjectChain.check_types` (11.4.5) --
`read_project_variants` checks its four keys in every file (11.5).

Enforced by: `tests/test_extend.py::TestMergeRules` (one test per row, each with the
child's and the base's value), `…::test_the_rules_are_one_declarative_table`.

### 11.4 Origins and anchoring

1. `MergedProject.origins` maps the key path of every value taken whole to the file it
   came from; `MergedProject.origin(key_path)` answers for that value or anything inside
   it, and is `None` for a table merged from several files, a chained array, and an
   absent key. A chained array's `MergedProject.element_origins` names the file of each
   element. `ProjectChain.nearest(key_path)` names the nearest file holding a key path,
   for a message about a merged value.
   Enforced by: `tests/test_extend.py::TestOrigins`,
   `…::TestMergeRules::test_source_chains_extend_exclude_and_extend_include`,
   `tests/test_extend.py::TestNearest`.
2. A relative path read from the merged document is anchored at **its origin's directory**
   -- where ubCode anchors it, since it anchors each file's paths before the fold
   (`parsing.rs:105-113`). `MergedProject.anchor(value, key_path)` is §5's `anchor` with
   that base: joined, never normalised; asking it for a value with no single origin is the
   caller's mistake (`ValueError`).
   Enforced by: `…::TestOrigins::test_anchor_joins_at_the_origin_s_directory`,
   `…::test_anchor_refuses_a_path_with_no_single_origin`; corpus:
   `extend-base-data-file-anchors-at-the-base-directory`,
   `extend-base-data-file-parent-segment-is-joined`.
3. Origins are this package's: ubCode records none (its fold erases them), so the corpus
   compares none. A message about a merged value names its origin, or the nearest file
   that holds it.
4. The merged document is a copy: changing it changes no file's document.
   Enforced by: `…::TestOrigins::test_the_merged_document_is_a_copy`.

5. **Per-file types -- `ProjectChain.check_types(table, types)`.** ubCode reads every file
   of the chain against its typed schema before the fold, so a value of the wrong type is
   refused even where a nearer file replaces it. `check_types` is that check for the keys a
   consumer reads: in each file's OWN document, every table on the way to *table* must be
   a table and each listed key, where present, must have its top-level type (a table, an
   array, a string, a boolean -- which is no integer unless listed -- or a number: `float`
   admits an integer, as ubCode's `f64` does); it
   requires nothing, and the merged value's own validity stays the consumer's. A refusal
   names THE FILE, the table and the key (§7.2 spelling). Each consumer holds the keys it
   reads to it; `read_project_variants` holds the four variant keys (11.5).
   Enforced by: `tests/test_extend.py::TestCheckTypes`.

### 11.5 Variant data across a chain -- `read_project_variants`

`read_project_variants(chain, ...)` applies §6 to the merged document:

1. **The location is chosen once, on the merged document** (`variants.rs:27-42`): a key a
   base sets declares its location exactly as one the named file sets, so a base's
   `[variants]` makes a child's `[needs] variant_data*` ignored, and a child's `[variants]`
   is read whole over a base's legacy keys, which are reported at their own paths.
2. `data` and `variant_data` deep-merge across the chain; the nearest `data_file` (or
   `variant_data_file`) wins whole, is anchored at the directory of the file that set it,
   and a data file a nearer one replaces is never opened. Unknown `[variants]` keys are
   the union of the chain's, each reported once.
3. **The fold comes before resolution** (§8.4): the merged inline table is deep-merged over
   the merged data file, so a base's inline value beats a nearer file's data-file value
   for the same key. This is derived from ubCode's code (the fold, then the choice), not
   from a ubCode test; the corpus pins it.
4. **Every file is held to the types of the four keys on its own**, in both locations
   (§6.4) -- `[variants]` and `[needs]` tables, `data` and `variant_data` tables,
   `data_file` and `variant_data_file` strings -- as ubCode reads every file before it
   merges any: a value a nearer file replaces is still refused. Whether a data file is
   empty, and whether the data is valid, is the merged value's question.
5. A data-file override (§6.8) applies to the merged document. Messages name the file that
   set the value they are about.

Enforced by: `tests/test_variants.py::TestProjectVariants`; corpus: the `extend-*` cases
that are not refusals, and `extend-base-key-of-the-wrong-type`.

### 11.6 A prefix

Only the **top-level** `extend` is a chain: there is no `[tool.acme] extend`. A consumer
that reads its tables under a prefix (§6.2) decides whether to follow the top-level key at
all -- sphinx-needs does not, under `needs_from_toml_table`, and warns when the file has an
`extend` -- and when it does, a prefixed table is merged by the last row of 11.3, outside
this contract. ubCode has no prefix, so no corpus case combines the two.
Enforced by: `tests/test_variants.py::TestProjectVariants::test_the_prefix_reads_the_merged_document`.
