# The directives contract: presets, declared templates, `ub-template`

This document is the **normative** specification of three directive mechanisms that a
project declares in `ubproject.toml`, and that two implementations read: this package
(the Sphinx half) and ubCode. It is re-derived from the measured behaviour of both
(the `ubdir` recon), not transcribed from either implementation's notes.

- **Directive presets** (`[parse.directive_presets.<name>]`, §3): a directive name that is
  an existing directive with preset options, or project-wide defaults for an existing one.
- **Declared template directives** (`[parse.directive_templates.<name>]`, §5): a directive
  of the project's own whose output is a Jinja template, with a closed signature.
- **`ub-template`** (§6): the generic template directive, switched on by
  `[parse] ub_template_enabled`.

Both template forms read **template contexts** (`[parse.template_contexts.<name>]`, §4)
and the variant data as `var`.

The executable half of the contract is two corpora, both canonical in THIS repository and
vendored by ubCode:
[`tests/fixtures/directive_presets_conformance.toml`](../tests/fixtures/directive_presets_conformance.toml)
and
[`tests/fixtures/template_directives_conformance.toml`](../tests/fixtures/template_directives_conformance.toml).
Beside them, two small tables are the executable half of two rules of §7.10:
[`tests/fixtures/output_targets.toml`](../tests/fixtures/output_targets.toml), the paths a
template's output may name, and
[`tests/fixtures/authored_targets.toml`](../tests/fixtures/authored_targets.toml), when a
path stands whole in a text.
"corpus: `name`" below means the case of that name, run by
`tests/test_presets_conformance.py` or `tests/test_templates_conformance.py`; "test:"
means a unit test of this package.

Status: describes the contract both implementations are held to. When behaviour changes,
this document, the corpora and the tests change in the same commit, and the pull request
says that ubCode owes a re-vendor.

## 1. The parity promise

1. **What is promised: the rendered text and the needs data.** A project built by both
   implementations gives, for every use of a preset or a template directive, the same
   expansion text (templates), the same needs with the same field values and types
   (`sections` included), and the same findings by code.
2. **What is never promised: diagnostic locations.** A conforming implementation reports
   every finding about a use at a position inside that use (the directive's first line at
   least), and a render error names the template and the line the engine reports.
   Implementations may be more precise: ubCode reports the body line, the rendered line
   and the template line; the Sphinx half reports everything a use produces (its needs,
   the problems in its rendered text, its own findings) at the directive's line as written
   (mapped through an `include` or an earlier use), in every page and template markup, and
   a render error's message names the template and its line. Messages and severities are
   not part of the contract either. Sphinx half enforced by: test
   `test_locations.py::test_a_use_reports_at_its_directive_line`,
   `…::test_a_need_nested_in_output_is_at_the_directive_line`,
   `…::test_own_warnings_after_an_include_carry_the_real_line`,
   `…::test_own_warnings_after_a_template_use_carry_the_real_line`.
3. **How findings are compared: by code and attribution.** A finding is its contract code
   (§8), plus the `ubproject.toml` path a configuration finding is reported at, or the
   directive a finding at a use is attributed to. The corpora compare findings as a
   multiset of these, never by line.
4. **Each tool's page form is its own.** The two tools render through different writers
   and node vocabularies, so pages are never compared across tools. What a corpus case
   may pin instead is an `equivalent` page: the same page written without the mechanism
   (the base written out, the output written out), which must give the same products as
   the case's page WITHIN each implementation.

Enforced by: every case of both corpora (expansions, needs, findings); the `equivalent`
cases (corpus: `identity-note-rst`, `host-content-continues-in-the-last-section`, …).

## 2. Reading the configuration

1. **One project.** The tables are read from the project's `ubproject.toml`: the file
   sphinx-needs reads (`needs_from_toml`) when it is set, else the one
   `ub_project.find_project_config` finds from the Sphinx `confdir`. (A Sphinx build also
   reads the same settings from `conf.py`, outside the parity promise: §2.5.) Its
   top-level `extend` chain is followed as ubCode follows it, through ub-project
   (`load_project`, then `ProjectChain.merge` with ubCode's rules: its reading contract
   §11): `[parse]` is merged key by key, each key taken WHOLE from the nearest file that
   sets it -- `directive_presets`, `directive_templates`, `template_contexts` and
   `ub_template_enabled` included, so a child's `[parse.directive_presets]` replaces the
   base's table rather than adding to it -- while `parsers` and `extensions` merge by
   entry, each entry whole. The file is handed to ub-project as named, never resolved, so
   a symlinked file's `extend` is followed from the link's own directory, as ubCode
   follows it. Every file of the chain is held to the types of the keys this half reads on
   its own (`ProjectChain.check_types`: `[parse]` a table, the three tables tables,
   `ub_template_enabled` a boolean), as ubCode reads each file before it merges any, so a
   value of the wrong type in a base is refused even where a nearer file replaces it, and
   the refusal names that file. Where each key came from is the file that set it (its
   origin) -- a base as the chain reached it, the named file as it was named, a `..`
   kept -- which is where a configuration finding about it is reported; paths in the
   tables stay anchored at the source root whichever file sets them (§2.4). A chain that
   cannot be followed (a cycle, a missing or invalid base) is a configuration error, as an
   unreadable file is. Without sphinx-needs, `var` is ub-project's `read_project_variants`
   over the same chain (§4.6). The corpora have no `extend` case: ub-project's corpus
   holds the chain and its merge.
   Enforced by: test `test_config.py::test_a_preset_declared_in_a_base_registers`,
   `…::test_a_child_s_presets_replace_the_base_s_whole`,
   `…::test_each_source_names_the_file_that_set_it`,
   `…::test_a_base_s_template_paths_stay_relative_to_the_source_directory`,
   `…::test_a_base_s_variant_data_file_is_anchored_at_the_base`,
   `…::test_a_chain_that_cannot_be_read_is_a_config_error`,
   `…::test_templates_and_contexts_from_a_base_name_the_base`,
   `…::test_a_named_path_with_a_parent_segment_is_shown_as_given`,
   `…::test_a_symlinked_file_follows_extend_from_the_link_s_directory`,
   `…::test_a_symlink_then_a_parent_segment_reads_the_file_the_system_reads`,
   `test_confpy.py::test_a_key_a_base_sets_replaces_the_conf_py_value`.
2. **When.** The tables are read at `config-inited` into the confval
   `ub_directives_resolved` (registered `rebuild="env"`), so a change to them re-reads
   every document. Presets, then declared templates, are registered after every
   extension's `config-inited` (need types, sphinx-design) and before any document is
   read: with sphinx-needs loaded at `env-before-read-docs`, after sphinx-needs builds that
   build's schema (§3.5); without it at `builder-inited`.
   Enforced by: test `test_config.py::test_the_tables_are_a_rebuild_env_confval`,
   `test_presets.py::test_a_presets_options_follow_the_new_config_on_an_incremental_build`.
3. **Keys.** `[parse.directive_presets.<name>]`, `[parse.directive_templates.<name>]`,
   `[parse.template_contexts.<name>]`, and the bool `[parse] ub_template_enabled`
   (default `false`). There is no top-level `[directives]` table and no alias for any
   earlier name.
4. **Path anchoring: the source root.** Template and context paths are anchored at the
   project's SOURCE ROOT (the Sphinx `srcdir`), as content is, like `.. include::` —
   a named exception to ub-project's reading contract §5.1, which anchors a path at the
   directory of the file that declared it. A leading `/` is the source root too.
   **The path rule**, for every name (`:file:`, a declared `template`, a context `file`, an
   `include` / `import` / `extends` name): a name is `/`-separated, and a `\` anywhere
   refuses it (a missing file); a `..` applies only after a component that exists as a
   directory — one that follows a component that does not exist as a directory (missing,
   or a file) makes the name a missing file, ON EVERY PLATFORM (Windows would fold
   `missing/..` away lexically; the rule is decided by walking the components), and a
   `..` that stays inside the root through existing directories is fine; a name holding `:` (it reads as a drive or a URL
   scheme) or NUL (never a path) is outside the root — `template_outside_root`, or
   `template_context_invalid` for a context file, or a render error for an include; a name
   that resolves to a directory is a missing template (`template_missing`), or an invalid
   context; then a path whose real path (symlinks resolved) is outside the source root is
   refused, and never read.
   Enforced by: corpus `include-is-from-the-source-root`, `context-refused-outside-the-root`,
   `declared-template-outside-the-root`, `ub-template-file-outside-the-root`,
   `lx-template-path-with-dot-dot-inside-the-root`, `lx-context-path-with-dot-dot-inside-the-root`,
   `lx-include-path-dot-dot-inside-the-root`, `lx-ub-template-file-with-dot-dot-inside-the-root`,
   `lx-ub-template-file-with-dot-dot-through-an-existing-directory`,
   `lx-template-path-with-a-backslash`, `lx-context-path-with-a-backslash`, `lx-include-path-backslash`,
   `v1-path-template-colon`, `v1-path-file-colon`, `v1-path-context-colon`, `v1-path-include-colon`,
   `v1-path-nul-in-a-template-path`, `v1-path-file-trailing-dotdot-to-a-dir`,
   `v1-path-template-trailing-dotdot-to-a-dir`, `v1-path-context-trailing-dotdot-to-a-dir`.

5. **Sphinx only: `conf.py`.** This section is OUTSIDE the parity promise (§1): ubCode
   reads `ubproject.toml` only, so a project that wants the guarantee keeps these settings
   in the file. A Sphinx build also reads four confvals, each `rebuild="env"`, each exactly
   the table or key of the same meaning, with the same entry shape
   (`[parse.directive_presets.x]` is `ub_directive_presets = {"x": {...}}`):

   | `ubproject.toml` | `conf.py` |
   |---|---|
   | `[parse.directive_presets.<name>]` | `ub_directive_presets` (dict) |
   | `[parse.directive_templates.<name>]` | `ub_directive_templates` (dict) |
   | `[parse.template_contexts.<name>]` | `ub_template_contexts` (dict) |
   | `[parse] ub_template_enabled` | `ub_template_enabled` (bool) |

   - **Precedence, per key.** A key the project's `[parse]` table SETS — in any file of its
     `extend` chain (§2.1), an empty table included — replaces the `conf.py` value of that key WHOLE: no entry merge (sphinx-needs'
     per-key rule). A key the file does not set stays with `conf.py`, so a project may keep
     presets in the file and contexts in `conf.py`. On the command line, `-D` can switch
     `ub_template_enabled` (it keeps its value over the file's); the three tables cannot be
     given on the command line (Sphinx ignores a whole-dict `-D`, and writes a dotted
     `-D ub_directive_presets.x=…` into the `conf.py` dict as a string: lost when the file
     sets the key, else an entry that is not a table -- sphinx-needs' shape). Setting a key
     in both is not reported.
     Enforced by: test `test_confpy.py::test_a_toml_key_wins_whole_over_conf_py`,
     `…::test_a_key_the_toml_does_not_set_stays_with_conf_py`,
     `…::test_an_empty_toml_table_still_wins`, `…::test_a_dash_d_override_beats_the_toml`,
     `…::test_a_dotted_dash_d_cannot_give_a_table_entry`,
     `…::test_a_key_a_base_sets_replaces_the_conf_py_value`,
     and the three `…_in_conf_py_alone` tests.
   - **Values.** A `conf.py` value must be one TOML could have written: a dict with `str`
     keys (its insertion order is the file order), a list or a tuple (read as a list), a
     `str`, a `bool`, an `int` in the signed 64-bit range, a `float`, a `datetime.date`,
     `time` or `datetime`. Anything else — `None`, a set, bytes, a path, a function, any
     other object, a non-`str` key, an integer outside that range, a top-level value that
     is not a dict, a `ub_template_enabled` that is not a bool — is a `ConfigError` naming
     the confval and the key path (`ub_template_contexts['site']['data']['owner']`). The
     converted value is EXACTLY its base type, read through the base type's own method:
     a subclass (an `IntEnum` or `(int, Enum)` member, a `(str, Enum)` member, a `Markup`,
     a `float` with its own `repr`, a `dict`, `list` or `datetime` subclass) is its plain
     value, so neither its `__str__`, `__float__` nor `repr` can change it; the 64-bit
     bound is checked by comparison. The confval is set to the converted value. It is then
     handled EXACTLY as the same TOML: every rendering and every finding (a non-finite
     float or a date in a context, a bad entry) is the same.
     Enforced by: test `test_confpy.py::test_a_value_toml_could_not_have_written_is_refused`,
     `…::test_a_tuple_is_a_list`, `…::test_the_i64_bounds_themselves_are_accepted`,
     `…::test_a_conf_py_context_is_checked_as_the_toml_one`,
     `…::test_a_conf_py_subclass_renders_as_its_toml_twin`,
     `…::test_a_subclass_value_comes_back_as_its_exact_base_type`,
     `…::test_an_int_subclass_past_the_bound_is_refused_promptly`.
   - **Locations.** A load-time finding is located at its table's source: the file of the
     chain that set it (§2.1), or `conf.py`, at the LAST line that assigns the confval (plain, annotated, augmented, a
     method call or an item; never a longer name it prefixes). Template and context paths
     stay anchored at the SOURCE ROOT (§2.4), whatever the source.
     Enforced by: test `test_confpy.py::test_a_bad_preset_is_located_at_its_source`,
     `…::test_a_conf_py_finding_is_at_the_assigning_line`,
     `…::test_a_reserved_var_context_in_conf_py_is_located_there`,
     `…::test_a_replaced_self_preset_from_conf_py_is_located_there`,
     `test_config.py::test_each_source_names_the_file_that_set_it`.
   - **Rebuild.** A change to a confval re-reads every document.
     Enforced by: test `test_confpy.py::test_the_confvals_re_read_every_document`,
     `…::test_editing_a_confval_re_reads_the_page`.

## 3. Directive presets

### 3.1 The entry

```toml
[parse.directive_presets.req-draft]
base = "req"                         # required: the directive it is
description = "A requirement that starts as a draft"
argument = "Untitled requirement"    # the argument of a use that writes none
options = { status = "draft" }       # defaults: a written value replaces one
append_options = { class = "x" }     # class options only: preset tokens go first
force_options = { collapse = true }  # a use cannot change these
```

1. **Scalars.** A value is a TOML string, boolean, integer or float, converted to option
   TEXT: a string as written; `true` → `""` for a flag option, else `"true"`; `false` for a
   flag is refused, else `"false"`; an integer → its decimal text; a float → the shortest
   decimal text that reads back as the same float, with no exponent and `.0` appended when
   it is integral (`1.0` → `"1.0"`, `0.25` → `"0.25"`, `1e-7` → `"0.0000001"`, `1e16` →
   `"10000000000000000.0"`). An array, table or
   date-time is `directive_preset_invalid_value`. `description` and `argument` equal to
   `""` (after stripping, for `argument`) are unset.
   Enforced by: corpus `flag-default`, `number-is-its-decimal-text`, `float-is-its-decimal-text`,
   `true-for-a-non-flag-is-the-text-true`, `refused-flag-switched-off`,
   `refused-array-value`, `refused-table-argument`, `description-and-empty-argument`.
2. **Unknown keys** of an entry are each `directive_preset_unknown_key`, and the preset is
   KEPT. Enforced by: corpus `unknown-key-keeps-the-preset`.
3. **Shape.** An entry that is not a table, a `base` or `description` that is not a
   string, or an option table that is not a table is `directive_preset_invalid_value` at the
   entry. `[parse] directive_presets` itself must be a table of entries.
   Enforced by: corpus `refused-entry-not-a-table`, `refused-base-not-a-string`,
   `refused-description-not-a-string`, `refused-options-not-a-table`.

### 3.2 Resolution (once per build; each failure one finding at its path; the preset is left out)

1. **Names compare case-insensitively.** Two entries whose names differ only in case are
   one name: ONE `directive_preset_name_taken` at the later spelling in sorted (code point)
   order, whatever order the file writes them in, and the first is used. A use is looked up
   case-insensitively, as every directive is.
   Enforced by: corpus `refused-case-duplicate-names`,
   `refused-case-duplicate-names-lower-written-first`, `use-is-case-insensitive`.
2. A missing or blank `base` is `directive_preset_unknown_base` at the entry.
   Enforced by: corpus `refused-missing-base`, `refused-blank-base`.
3. A **self-preset** is an entry whose name equals its base (case-insensitively): it gives
   that directive project-wide defaults. It is of the directive its name resolves to:
   a domain's (`py:function`, `need:req`), and, for a need type's BARE name, the need
   only where the bare name is the need's (and then it has the need type as its base, with
   every need-type check of 3.3) -- where the type's `directive_name` leaves it to another
   directive (`yield`), or a `std` or primary-domain directive has it (any value), it is
   that directive's, and where no directive has it (`qualified`) it is
   `directive_preset_unknown_base` at `….base`. A self-preset of one spelling of a need
   type is not one of the other (`req` and `need:req`).
   Enforced by: corpus `self-preset-gives-project-defaults`, `self-preset-of-a-need-type`,
   `refused-identity-option-in-a-self-preset-of-a-need-type`,
   `self-preset-of-a-qualified-need-type`, `self-preset-of-a-bare-name-another-directive-has`,
   `refused-self-preset-of-a-bare-name-no-directive-has`;
   tests `test_presets.py::test_a_self_preset_of_a_need_type_s_bare_name`,
   `…::test_a_self_preset_of_a_domain_directive_applies`.
4. A base naming another (accepted, non-self) preset is `directive_preset_base_is_preset`:
   presets do not chain. Enforced by: corpus `refused-base-is-preset`.
5. **The base** is the need type of that name (case-insensitively; need types are lower
   case, see 3.2.6), written bare or qualified (`need:<type>`, sphinx-needs' `need` domain),
   whatever the type's `directive_name` makes of its bare directive (a self-preset
   excepted, 3.2.3), else the directive registered under that name (docutils, Sphinx, any
   domain, any loaded extension). Nothing found is `directive_preset_unknown_base` at
   `….base`, and so is a TEMPLATE directive (`ub-template`, or a declared one), which is no
   preset base. Enforced by: corpus `refused-unknown-base`, `base-is-case-insensitive`,
   `identity-confval-rst`, `px-preset-of-ub-template`, `px-preset-of-ub-template-generates-a-need`,
   `px-preset-of-ub-template-switched-off`, `px-preset-of-a-declared-template`,
   `qualified-need-type-base`, `nonself-bare-base-of-a-yielding-need-type`,
   `nonself-bare-base-of-a-yielding-need-type-step`, `nonself-bare-base-of-a-qualified-need-type`.
6. **A need type spelled with upper-case letters is refused as a base**
   (`directive_preset_unknown_base`, saying why): a Sphinx build registers such a type
   verbatim but looks every directive up in lower case, so the type is unusable there, and
   a preset would make it usable under another name only. The corpora use lower-case need
   types only. Enforced by: test `test_presets.py::test_a_capitalised_need_type_is_refused_as_a_base`.
   *Sphinx half:* a need type is no preset base on a sphinx-needs older than 9.2 (no
   public `resolve_need_option`): `directive_preset_unknown_base`, saying "need-type
   presets need sphinx-needs 9.2 or later"; every other preset and template works.
   Enforced by: test `test_presets.py::test_need_type_presets_need_resolve_need_option`.
7. A new (non-self) name that is already a directive — built in, a need type (bare or
   `need:`-qualified), any loaded extension's — is `directive_preset_name_taken` at the entry.
   **A new name starting with `need:`** (compared ignoring case, as names are; the colon
   included, so `needle` is free) that is not already a directive is
   `directive_preset_name_taken` too, whatever follows the prefix: whether or not a need
   type of that name exists, and (Sphinx half) whether or not sphinx-needs is loaded.
   `need:<type>` is always the need type's qualified directive, so a preset `need:x` would
   be silently replaced the day a need type `x` is added; the prefix is kept for need
   types (and declared templates are held to the same, 5.1). A self-preset `need:<type>`
   (3.2.3) is not new and is unaffected, and so is a preset of another name whose base is
   `need:<type>` (3.2.5).
   **Order.** These are the LAST checks of 3.2, the "already a directive" one first, then
   the prefix: a `need:<type>` whose type exists is refused as already a directive (with
   the self-preset hint), and only a `need:` name no directive has is refused for its
   prefix (`'need:draft' starts with 'need:', which is kept for need types (need:<type>);
   a preset cannot take that name`). An entry already refused by 3.2.1-3.2.6 (a base
   naming nothing, say) is that one finding only. A refused `need:` name is no preset, so a
   base naming it is no chain (3.2.4): it is resolved as any base is (3.2.5), the need type
   where one of that name exists, else `directive_preset_unknown_base`.
   Enforced by: corpus `refused-name-taken`, `refused-name-taken-by-a-need-type`,
   `refused-name-taken-by-a-qualified-need-type`, `refused-name-need-prefix-no-such-type`,
   `refused-name-need-prefix-cased`, `refused-name-need-prefix-after-the-base`,
   `refused-base-names-a-reserved-preset-name`, `allowed-name-need-without-colon`,
   `self-preset-of-a-qualified-need-type`, `self-preset-of-a-qualified-need-type-cased`;
   tests `test_presets.py::test_a_qualified_name_is_taken`,
   `…::test_a_need_name_is_taken_before_it_is_reserved`,
   `…::test_a_need_prefixed_name_is_reserved_without_sphinx_needs`.

### 3.3 Option checks (every problem reported; the preset is left out if any)

The tables are checked in the order `options`, `append_options`, `force_options`, keys
sorted; the path is `….<name>.<table>.<key>`.

1. A key already seen in an earlier table is `directive_preset_option_conflict` (at the
   later one); for a need-type base, a key naming the same option as an earlier one (3.3.3).
   Enforced by: corpus `refused-option-in-two-verbs`,
   `px-need-option-keys-equal-ignoring-case-conflict`.
2. An identity option — the base's `name`, or a need's `id` — is
   `directive_preset_identity_option`. Enforced by: corpus `refused-identity-option-name`,
   `refused-identity-option-id`, `refused-identity-option-in-a-self-preset-of-a-need-type`.
3. A key the base does not take is `directive_preset_unknown_option`.
   - **A need-type base** takes exactly the options its need type's directive MATCHES: the
     directive's own options and every field and link of the project -- global ones, the
     ones declared on that type (inherited ones included), and one declared on ANOTHER type
     alone, which the directive matches and then ignores (sphinx-needs warns,
     `needs.undeclared_for_type`), so a preset setting it is accepted and its uses make the
     need without that value, as a hand-written use does; and a DERIVED field, which the
     directive matches and replaces by its derived value (`needs.derive_authored`). A key matches as the directive
     matches a written option -- exactly first, then ignoring case -- and names the option
     by its DECLARED name (`STATUS` is `status`; `priority` is a declared `Priority`). A key
     and an option written at a use that name the same option are ONE option (3.4.2: a
     default yields to the written value, a forced value replaces it and is reported);
     `append_options` keeps its own rule (3.3.4).
   - **Any other base**: keys compare as written, so a key with capitals (`CLASS`) is no
     option of it (a docutils option name is lower case).
   Enforced by: corpus `refused-unknown-option`, `refused-unknown-need-option`,
   `px-need-option-key-in-capitals-is-the-option`, `px-option-key-in-capitals-on-a-docutils-base`,
   `px-declared-field-in-capitals-by-a-lower-case-key`, `px-declared-field-in-capitals-by-its-own-key`,
   `px-written-option-beats-a-default-in-another-case-rst`, `…-md`,
   `px-forced-option-beats-a-written-one-in-another-case-rst`, `…-md`,
   `need-type-own-field-through-options`, `need-type-own-field-forced`,
   `need-type-own-link-through-options`, `need-type-own-link-forced`,
   `need-type-own-link-appended`, `need-type-own-field-on-another-type-is-taken-as-the-directive-takes-it`,
   `need-type-derived-field-through-options`.
4. An `append_options` key other than `class` or `class-*` is
   `directive_preset_append_not_list`. Enforced by: corpus `refused-append-to-a-scalar`.
5. A value the base's option rejects is `directive_preset_invalid_value`. The Sphinx half
   runs the base's own option converter; ubCode runs its own validators, which check at
   least what the converter checks and may check more (an implementation MAY refuse at
   load a value the base would refuse at every use: corpus `refused-wrong-field-type` and
   `refused-bad-line-spec` are ubCode's). Enforced by: corpus `refused-flag-given-a-value`,
   `refused-outside-the-choices`, `refused-bad-measure`, `refused-bad-integer`,
   `refused-bad-table-widths`, `refused-bad-highlight-threshold`.
6. `argument` for a base that takes none is `directive_preset_argument_not_accepted`.
   Enforced by: corpus `refused-argument-for-a-base-without-one`.
7. Every problem of an entry is reported, and a refused entry costs only that entry.
   Enforced by: corpus `every-problem-of-an-entry-is-reported`,
   `a-refused-preset-costs-only-its-entry`.

### 3.4 A use

1. **A use is its base with the options merged in**: it renders, is checked and is
   indexed exactly as the base written with those options. A need-type base gives the
   need that type. The output carries no trace of the preset.
   Enforced by: every `identity-*` and `options-*` corpus case (the `equivalent` page).
2. **Precedence**, highest first: a forced value; what the use writes (for an appended
   option, the preset's tokens first, then the written ones); the preset's default; the
   base's own defaults (a field's `default`, `needs.global_options`).
   Enforced by: corpus `default-option-yields-to-the-written-one`,
   `precedence-over-a-field-default`, `appended-class-goes-first-rst`,
   `appended-class-alone`, `forced-need-option`.
3. **The default argument** fills a use written without one, even for a base that
   requires one; a written argument replaces it whole.
   Enforced by: corpus `default-argument-fills-an-absent-one-rst`,
   `written-argument-replaces-the-default`, `default-argument-of-a-need-is-its-title`.
4. **A forced option** a use writes is reported (`preset_forced_option`, attributed to the
   preset) and the preset's value is used; the written value is never converted, so a
   value the base would reject is reported as forced, not as an error.
   Enforced by: corpus `forced-option-wins-and-is-reported-rst`,
   `forced-option-value-is-never-converted`, `forced-option-not-written-is-quiet`.
5. **A preset of a directive that also has a self-preset is the ORIGINAL directive**:
   it does not take the self-preset's values, whatever the order of registration.
   Enforced by: corpus `preset-of-a-self-preset-base-takes-the-original`.
6. A default flag cannot be switched off by a use (there is no `:no-<option>:`).
7. The bases are snapshotted when the presets are registered (Sphinx: §2.2, §3.5).
   An extension that registers a preset's name AFTER that drops the preset -- a
   self-preset's defaults are not applied, a new name is the other extension's directive;
   the Sphinx half warns once (`ub_directives.preset_base_replaced`, Sphinx only), in both
   registration modes. Enforced by: test
   `test_presets.py::test_a_self_preset_whose_base_is_replaced_later_warns`,
   `…::test_a_preset_replaced_by_a_later_extension_warns`.

### 3.5 The Sphinx half (informative: how this package meets §3)

- **Two registration modes**, each before any document is read:
  - **without sphinx-needs**, presets then declared templates register at
    `builder-inited`;
  - **with sphinx-needs**, at `env-before-read-docs` priority 600 (presets) and 610
    (declared templates) -- after sphinx-needs' `create_schema` (priority 500), the first
    point at which its schema is THIS build's (missing before it on a fresh build, the
    previous build's on an incremental one).

  In both, the replaced-preset check (3.4.7) runs at `env-before-read-docs` priority 700.
  So an extension's directive registered after `builder-inited` (at `env-before-read-docs`,
  below 600) is a preset base, or takes a new preset name, only when sphinx-needs is loaded.
- **Coupling to sphinx-needs: its public API only** (`sphinx_needs.api`), plus the
  confvals `needs_from_toml` and `needs_variant_data`, read by name. The need types are
  `get_need_types(app)`; a directive is a need's when its name, in lower case as Sphinx
  looks it up, is one of them. A need type's options are asked through ONE private helper,
  `_need_option(app, need_type, name) -> declared name | None`, whose body is
  `resolve_need_option(app, need_type, name)` (sphinx-needs 9.2): it answers as the need
  directive matches a written option, and only inside a build, from `env-before-read-docs`
  above 500 to sphinx-needs' `build-finished`. `run()` resolves each written option the
  same way, so a written `:priority:` and a preset's `Priority` are one option. Enforced
  by: test `test_presets.py::test_a_need_type_option_is_never_read_from_an_earlier_schema`.
- Each accepted preset is a subclass of the base's class, registered with
  `app.add_directive(name, cls, override=<self-preset>)`, every base class snapshotted
  before the first registration (3.4.5). A self-preset of a domain's directive is
  registered with `app.add_directive_to_domain(domain, local name, cls, override=True)`
  AND given to the build's instance of the domain (its `directives`, its cache of what it
  served for the name dropped): the instance was made from the registry before the
  presets are registered, so the registry alone never reached a use.
- With a default argument, `required_arguments = 0` and `optional_arguments =
  max(1, required + optional)` of the base: docutils (and MyST) check the argument count
  BEFORE `run()`.
- `option_spec` is a subclass of `type(base.option_spec)` that maps the forced keys to
  `unchanged` and defers every other lookup to the base's mapping, so sphinx-needs'
  `DummyOptionSpec` keeps accepting any key (a plain `dict` copy of it is empty, and turns
  every need option into an "unknown option" error).
- `run()` merges the options as §3.4 says (options are already converted there, so an
  appended class is the preset's converted tokens plus the written list), sets
  `self.name` to the base, and calls the base's `run()`.
- The forced-option warning is located at the directive's mapped line, as
  `get_location()` would give it (a plain docutils directive has no `get_location()`).
- MyST drops an unknown option with a warning, and reads a flag's value leniently, where
  docutils refuses the directive: a refusal at a use is compared by code, never by "the
  directive rendered nothing".

## 4. Template contexts and `var`

1. **An entry** `[parse.template_contexts.<name>]` is a table whose ONLY key is a string
   `file` (the file form: a JSON or TOML file under the source root, §2.4) or any other
   table (inline data). Enforced by: corpus `declared-sees-every-context`,
   `needs-from-a-json-file`.
2. **The data model** is ub-project's variant-data shape rule (reading contract §8.1),
   extended to arrays of tables: string keys; values that are strings, booleans, integers
   or floats; arrays that are empty, hold scalars of ONE exact type, or hold only tables;
   and tables of the same shape. A null, a date-time, a float that is not finite (TOML's
   `inf`, `nan`), an integer outside the signed 64-bit range, a string holding a lone
   surrogate, an array of mixed scalars (`[1, 1.5]` and `[1, true]` are mixed), an array
   of arrays, and data nested deeper than 64 levels (a file's top table is level 1, each
   nested table or array one more) are `template_context_invalid`, as is a file whose top
   level is not a table. The JSON number `-0` is unspecified.
   Enforced by: corpus `context-refused-json-null`, `context-refused-toml-inf`,
   `context-refused-toml-nan`, `context-refused-json-integer-beyond-i64`,
   `context-refused-json-integer-below-i64`, `context-integer-at-the-i64-bounds`,
   `context-refused-lone-surrogate`, `context-refused-deeper-than-64-levels`,
   `context-at-64-levels-is-data`,
   `context-refused-toml-datetime`, `context-refused-inline-datetime`,
   `context-refused-mixed-array`, `context-refused-int-float-array`,
   `context-refused-array-of-arrays`, `context-refused-not-a-mapping`,
   `context-array-of-tables`, `context-values-keep-their-types`.
3. **Formats: JSON and TOML 1.1 only** (by extension, `.json` and `.toml`); there are no YAML
   contexts in v0.1, so a `.yaml` or `.yml` file is `template_context_invalid` saying so,
   and so is any other extension, a missing file, and a file that does not parse. The
   extension is read case-insensitively (`c.JSON` is JSON).
   Enforced by: corpus `context-file-extension-is-case-insensitive`,
   `context-refused-yaml-file`, `context-refused-yml-file`,
   `context-refused-other-extension`, `context-refused-missing-file`,
   `context-refused-invalid-json`, `dx-toml-1-1-trailing-comma-in-inline-table`,
   `dx-toml-1-1-newline-in-inline-table`, `dx-toml-1-1-escape-e`, `dx-toml-1-1-x-escape`;
   test `test_templates.py::test_a_context_file_that_is_not_toml_is_refused_with_the_parsers_words`.
4. **Map order is FILE order.** A mapping iterates in the order its data writes it, for a
   file and an inline table alike; a mapping a template builds keeps insertion order; only
   `dictsort` sorts. The one carve-out is `var` (§4.6), which iterates in SORTED key order,
   recursively. A TOML table defined implicitly before its own header has an unspecified
   position (no case depends on it). Enforced by: corpus `map-order-is-file-order-json-file`,
   `map-order-is-file-order-toml-file`, `map-order-is-file-order-inline`,
   `map-order-literal-and-dictsort`.
5. **Context data is the engine's own data.** It reaches a template as engine-native
   values: read-only (a method that would change it — `pop`, `append`, `clear` — is a
   render error, and no render changes the data another sees), iterated in file order,
   and printed as the engine prints its values (`{{ rows }}` is `[1, 'a']`).
   Enforced by: corpus `context-is-read-only`, `dialect-values-render-pythonically`,
   `context-data-prints-as-the-engine-prints`.

   *The Sphinx half (informative):* minijinja-py hands a Python `dict` or `list` to a
   template as a Python object — printed as Python's `repr`, with Python's own `items()`
   (a `dict_items`), `pop()` and `append()` — and freezing it into a `MappingProxyType`
   keeps the `repr` and guards only the top level (`pop()` is refused, a nested list's
   `append()` is not). Measured on 3.0.5, the `repr` matches the engine's own printing
   for most data (`{'a': [1, 2]}` both ways), but not for every value (a float in a map
   is `1e+20` against the engine's `1e20`), and `items()` and mutation differ for all of
   it. So the context is written into the template as one line of `{% set %}` statements
   of literals in front of it: JSON is minijinja's literal syntax once null is excluded,
   which the data model guarantees, and one line moves no template line.
6. **`var`** is in every template context: the project's merged variant data (the map
   `.. if::` evaluates against — reading contract §8), read-only, by attribute or by key.
   A key it does not define is undefined, and undefined is an error (`is defined` tests
   it). On the Sphinx side it is `app.config.needs_variant_data` when sphinx-needs is
   loaded, else `ub_project.read_project_variants(...).data` over the project's `extend`
   chain (§2.1), a relative `data_file` the named file sets anchored beside it as named,
   a base's beside the base; variant data ub-project refuses is then a configuration
   error, as sphinx-needs refuses it when loaded, never an empty `var`. The data file is a
   dependency.
   `var` iterates in SORTED key order, recursively (the carve-out from §4.4: ubCode's
   variant map is sorted, and is part of every project's configuration hash).
   `var` is validated by ub-project's own shape rule, not by §4.2's bounds: variant data
   nested deeper than 64 levels, and an integer beyond the signed 64-bit range in it, are
   unspecified, and no case holds either.
   Enforced by: corpus `vx-var-iterates-in-sorted-order`,
   `vx-var-from-a-data-file-iterates-in-sorted-order`, `vx-var-prints-as-a-map`,
   `vx-var-data-file-and-inline-merge-is-sorted`.
   Enforced by: corpus `var-is-the-variant-data`, `var-merges-the-data-file`,
   `var-missing-key-is-undefined`, `var-is-defined-test`, `ub-template-sees-var`;
   test `test_config.py::test_variant_data_ub_project_refuses_is_a_config_error`,
   `…::test_a_symlinked_file_without_extend_anchors_its_data_file_as_before`,
   `…::test_with_sphinx_needs_the_variant_data_is_not_this_reader_s`.
7. **`var` is reserved.** A context NAMED `var` is `template_context_reserved` at
   `parse.template_contexts.var` and is not read; for `ub-template`, whose context keys
   are top-level variables, a named context or `:ctx:` with a top-level `var` key is
   `template_context_invalid`. Enforced by: corpus `context-named-var-is-reserved`,
   `ub-template-context-with-a-var-key-is-refused`, `ub-template-ctx-refused-var-key`.
8. **The engine's own names.** For `ub-template`, a top-level `loop` or `self` key (names
   the engine gives a template, which a context would shadow) is `template_context_invalid`
   like `var`; a top-level key no template can name — `true`, `false`, `none`, `True`,
   `False`, `None`, `in` — is skipped, not an error. Any other key, ASCII or not, is a
   variable. Enforced by: corpus `ub-template-context-with-a-reserved-key-is-refused-loop`,
   `…-self`, `ub-template-literal-named-keys-are-unreachable`,
   `ub-template-non-ascii-context-key-is-engine-data`.

## 5. Declared template directives

### 5.1 The declaration

```toml
[parse.directive_templates.req-row]
template = "_templates/req_row.rst.j2"   # under the source root; or body = "…"
markup = "rst"                            # "rst" | "md"; default from the file name
description = "One requirement row"
argument = { required = true, description = "Requirement id" }
content = false                           # whether it takes a body

[parse.directive_templates.req-row.options]
owner = { required = true, description = "Who owns it" }
status = { choices = ["open", "closed"], default = "open" }
draft = { flag = true }
```

1. A declaration is refused at load (`directive_template_invalid` at its entry) and ignored
   when its name, in any case, is already a directive (built in, a need type, bare or
   `need:`-qualified, a preset, `ub-template`) — and a preset named like a declaration is
   refused the same way (`directive_preset_name_taken`); when its name starts with `need:`
   (in any case; the prefix is kept for need types, as for a preset, 3.2.7, and checked
   just after "already a directive"); when an option NAME has upper-case letters (a page
   writes option names in lower case: docutils lower-cases them); when a flag is
   `required = true`; when it
   differs only in case from another declaration (the later in sorted (code point) order
   is refused, whatever the file order); when it gives both or neither of `template` and
   `body`; when `markup` is not `"rst"` or `"md"`; when `markup` contradicts its template
   file's name; or when a field has the wrong shape: `template`, `body`, `markup` and
   `description` are strings, `argument` is a table (`required` a bool, `description` a
   string), `content` is a bool, `options` is a table of tables, and in each option
   `default` is a string, `choices` an array of strings, `required` and `flag` bools and
   `description` a string. A wrong shape is never a failure of the whole configuration.
   An unknown key of the declaration, of its `argument` or of an option is
   `directive_template_unknown_key` at that key, and the declaration is KEPT.
   Enforced by: corpus `declaration-refused-builtin-name`,
   `declaration-refused-builtin-name-in-capitals`, `declaration-refused-need-type-name`,
   `declaration-refused-qualified-need-type-name`, `declaration-refused-need-prefix-no-such-type`,
   `declaration-refused-need-prefix-cased`, `declared-name-need-without-colon`,
   `declaration-refused-case-duplicate`, `declaration-refused-template-and-body`,
   `declaration-refused-neither`, `declaration-refused-bad-markup`,
   `declaration-refused-markup-contradicts-the-file`,
   `declaration-refused-builtin-keeps-the-builtin`,
   `declaration-refused-case-duplicate-lower-written-first`,
   `declaration-refused-default-not-a-string`,
   `declaration-refused-choices-not-an-array-of-strings`,
   `declaration-refused-content-not-a-bool`, `declaration-refused-flag-not-a-bool`,
   `declaration-refused-argument-not-a-table`, `declaration-unknown-key-is-reported`,
   `declaration-unknown-option-key-is-reported`.
2. **Markup** is `markup`, else the template file's name (`*.rst.j2`, `*.md.j2`; also
   `.rst.jinja`, `.md.jinja`), else reStructuredText.
   Enforced by: corpus `declared-markup-from-a-jinja-suffix`, `md-template-in-an-md-page`,
   `ub-template-file-rst-jinja-suffix-is-rst` (for `:file:`, §6.3).
3. **Order.** `options` is a mapping in the order the declaration writes its options, and
   `contexts` in the order `ubproject.toml` writes the contexts.
   Enforced by: corpus `declared-options-iterate-in-declaration-order`,
   `declared-contexts-iterate-in-file-order`.

### 5.2 What the template sees — exactly this

- `argument`: the use's argument, or none;
- `options`: every declared option — the written value, else its `default`, else none; a
  flag is `true` or `false`;
- `body`: the use's body text, when `content` is true;
- `contexts`: every context (§4), by name;
- `var` (§4.6).

Enforced by: corpus `declared-file-template`, `declared-options-surface`,
`declared-content-is-body`, `declared-sees-every-context`, `declared-env-is-unavailable`.

### 5.3 The closed signature

An option that is not declared, a missing required option or argument, a value outside
`choices`, a flag written with a value, an argument to a directive that declares none, or
a body on a directive without `content` is `template_signature` at the use, which renders
nothing. A `default` satisfies `required`, and a `default` outside `choices` is
`template_signature` at a use that does not write the option. Written reStructuredText
option names compare case-insensitively (docutils lower-cases them); MyST option names
compare as written. (ubCode's RST parser keeps an option name's case everywhere else, and
keeps the first of an option written twice where docutils refuses the directive: a
registered difference, so no case writes an RST option name with capitals outside the ones
that pin this rule, nor any option twice.) Enforced by: corpus
`sx-option-name-in-capitals-in-a-use-rst`, `sx-option-name-in-capitals-in-a-use-md`,
`sx-required-option-with-a-default`, `sx-default-outside-the-choices`,
`sx-required-flag-is-refused`, `sx-declared-option-name-in-capitals`,
`sx-declaration-named-like-a-preset`, `sx-declaration-named-ub-template`, Enforced by: corpus `signature-undeclared-option`,
`signature-missing-required-option`, `signature-bad-choice`, `signature-missing-argument`,
`signature-argument-not-declared`, `signature-unexpected-body`,
`signature-flag-given-a-value`.

## 6. `ub-template`

1. **The switch.** `[parse] ub_template_enabled = true` turns it on; off (the default) a
   use is `template_switched_off` and renders nothing.
   Enforced by: corpus `ub-template-is-off-by-default`, `ub-template-switched-off-explicitly`.
2. **The context**: the named context's keys (the optional argument names it;
   `template_context_unknown` when no context has that name — the argument `var` names
   none, §4.7), overridden by `:ctx:` (an inline JSON object under §4.2), plus `var`.
   Enforced by: corpus `ub-template-named-context`, `ub-template-argument-var-is-not-a-context`, `ub-template-ctx-overrides-the-named-context`,
   `ub-template-unknown-context`, `ub-template-ctx-refused-invalid-json`,
   `ub-template-ctx-refused-not-an-object`, `ub-template-ctx-refused-null-value`.
3. **The template**: the body, or `:file:` (relative to the page, or to the source root
   with a leading `/`; `template_missing`, `template_outside_root`). A `:file:` and a body
   together is `template_option_invalid`, and the file is rendered. A `:file:` named
   `*.rst.j2` / `*.md.j2` is that markup; any other template is the page's.
   Enforced by: corpus `ub-template-file-relative-to-the-page`,
   `ub-template-file-relative-to-a-subdirectory-page`,
   `ub-template-file-from-the-source-root`, `ub-template-file-missing`,
   `ub-template-file-outside-the-root`, `ub-template-file-and-body`,
   `ub-template-file-of-the-other-markup`.
4. `:raw: <format>` emits the output as raw content of that format, unparsed. The format
   is read as docutils' `raw` directive reads its argument, lower-cased with its whitespace
   collapsed (`:raw: HTML` is `html`), before the template renders; an empty `:raw:` is
   `template_option_invalid`. `:debug:` also shows the rendered text as a literal block
   after the output. Enforced by: corpus `ub-template-raw`,
   `ub-template-raw-needs-a-format`, `ub-template-raw-format-is-normalised`,
   `ub-template-debug`.

## 7. Rendering, and joining the page (both template forms)

1. **The dialect** is minijinja 3.x, configured identically on both sides — these and only
   these differences from the engine's bare defaults:
   - undefined is strict (`is defined` tests it); no autoescaping; the standard delimiters;
     one trailing newline of a template dropped;
   - `length` and `count` of an undefined value are a render error, as minijinja's own
     filters make them under strict undefined: minijinja-py 3.1.0 replaces both with
     filters that skip the check (they answer `0`), so the Sphinx half restores the refusal
     until a minijinja-py release fixes
     [minijinja#1028](https://github.com/mitsuhiko/minijinja/issues/1028), and ubCode's
     engine refuses it natively;
   - `debug()` removed; Python-compatible methods on values (`pycompat`);
   - `break` / `continue` (minijinja's `loop_controls`);
   - `filesizeformat`, `urlencode`, `truncate`, `pluralize`, `striptags`, `joiner()`,
     `cycler()` (minijinja-contrib's, and minijinja's `urlencode`): present on both sides
     (ubCode enables them; none adds a dependency);
   - `wordwrap` with a positional width (`|wordwrap(7)`) as well as `width=`;
   - Unicode identifiers (minijinja's `unicode` feature: `{% set größe = 2 %}`), which
     minijinja-py compiles and ubCode enables;
   - no clock, randomness or I/O: `now`, `random`, `lipsum`, `datetimeformat` are unknown.
   The Python-only string methods ubCode's docs once listed (`center`, `ljust`, `rjust`,
   `zfill`, `expandtabs`) do not exist on either side.
   Enforced by: corpus `dialect-*` (one case per name above, and
   `dialect-undefined-length-is-an-error`), `render-error-debug-is-removed`,
   `render-error-undefined-attribute-test`.
2. **`env` is unavailable.** A template that names `env` as a free variable is
   `template_context_unavailable` (sphinx-jinja2 handed a template the live build
   environment; neither implementation has one to give), unless a context defines `env`,
   which is then ordinary data.
   Enforced by: corpus `ub-template-env-is-unavailable`, `declared-env-is-unavailable`,
   `ub-template-context-may-define-env`.
3. **Includes** (`include`, `import`, `extends`) name files relative to the source root,
   under §2.4's path rule; one that would leave it, or that names no file, is not read (a
   render error). Templates are read as UTF-8 (a byte-order mark stays in the output), and
   a context FILE that starts with one does not parse (`template_context_invalid`).
   Enforced by: corpus `include-is-from-the-source-root`,
   `include-outside-the-root-is-an-error`.
4. **Recursion** is minijinja's default limit on both sides; no corpus case pins it.
5. **Limits are bounds, not semantics.** A template that stays under them renders
   identically on both sides; one that exceeds a limit is non-conforming, and an
   implementation reports it as a limit finding and renders nothing — but WHICH templates
   exceed a limit, how fast that is said, and how much memory is used first are
   implementation-defined. The corpus pins only "an output over 1 MiB is refused"
   (`template_output_limit`), which both sides check after the render. The Sphinx half
   bounds a render by fuel and checks the output after it. Since minijinja 3.1, fuel is
   also a memory bound: a render is charged for the bytes it makes, writes or scans (one
   unit per 64) and the items it visits (one per two), as well as for its instructions, so
   the Sphinx half's 10M fuel holds a render to roughly 640 MB. The corpus's heaviest
   render takes 48,762 fuel on 3.1.0, 205 times under that. The Sphinx half has no cap of
   its own on intermediate values, and NO live output cap: a minijinja-py `finalizer`
   changes how every value it sees prints (measured on 3.0.5 and 3.1.0: `1.0` prints `1`,
   and `[1.0, 2.5]` prints `[1, 2.5]`), which would break §7.1. ubCode's limits, and their
   codes (`template_compute_limit` and the rest), are its own, and never pinned. An
   implementation may also bound what all templates of one page write together; it then
   reports each use it leaves empty.
   Enforced by: corpus `output-over-1-mib-is-refused`, `output-of-1-mib-is-rendered`.
6. **The per-page breaker.** In one page, once a template has hit a limit with three
   different inputs, its later uses there with yet other inputs are not rendered
   (`template_disabled`); a use with inputs that already failed reports its limit again.
   A use's input is its template and its context AS WRITTEN, the keys §4.8 skips included.
   An input-keyed render memo is NOT required (it is ubCode's optimisation); determinism
   is. Enforced by: corpus `breaker-disables-a-runaway-template-for-the-page`,
   `fx-breaker-counts-inputs-differing-only-in-a-literal-named-key`.
7. **A render error** (undefined, syntax, unknown filter) is `template_render_error`, and
   the use renders nothing; the rest of the page renders.
   Enforced by: corpus `render-error-undefined`, `render-error-syntax`,
   `var-missing-key-is-undefined`.
8. **No section title in template output** (v0.1). Output may not contain a section
   title — in either markup, from any template kind (`ub-template`, a declared template, a
   `:file:` or an inline body, same- or cross-markup), at any depth inside the output (in
   a `note`, a need's body or a list item the output writes, or any nested construct) —
   wherever the directive sits (at the top of a section, under `only` or `.. if::`, in a
   need's body). A use whose output contains one is `template_heading`, reported at the
   use, and the use renders nothing. A rubric is not a section, and stays allowed; so is
   title-like text in a literal body (a `code-block`). Each tool detects it structurally,
   before anything is inserted. The output is otherwise parsed on its own, as body content
   that stands where the directive stands, so a generated need's `sections` is the host
   section that contains the directive, on both sides, by construction. *On its own*: what
   the output leaves open ends with it. A list at its end and the page's own list after the
   use are two lists (a `#.` of the page starts at 1 again), and output that ends in `::`
   takes none of the page's text as its literal block. *Where the directive stands*: a
   directive in the output that asks what it stands in is answered as if it were written on
   the page. A directive of another extension inside the output (sphinx-jinja2's
   `.. jinja::`, say) that writes headings when it runs is outside this contract, like any
   third-party directive (§7.10). Headings in template output are deferred to a later version with a
   section-model design of their own (three rounds of rules about where output headings
   may nest each found a new divergence in the needs' `sections`).
   Enforced by: corpus `host-content-continues-in-the-last-section`,
   `host-content-continues-in-the-last-section-md`, `template-heading-is-refused-rst`,
   `template-heading-is-refused-md`, `template-heading-cross-markup`,
   `template-heading-inside-a-note-in-the-output-rst`, `…-md`,
   `template-heading-in-a-list-item-md`, `template-heading-under-only-around-the-directive`,
   `template-heading-under-if-around-the-directive`, `template-heading-in-a-need-body`,
   `heading-level-enclosing-style-is-refused`, `heading-level-same-style-is-refused`,
   `heading-level-is-refused-md`, `heading-in-output-inside-a-body-element-rst`, `…-md`,
   `ub-template-heading-joins-the-page`, `rst-template-with-a-heading-in-an-md-page`,
   `md-template-with-a-heading-in-an-rst-page`, `template-heading-inside-a-block-quote-in-the-output`,
   `template-heading-in-eval-rst-in-md-output` (python_only: ubCode has no `{eval-rst}`),
   `transition-in-a-block-quote-in-the-output-is-allowed`, `rubric-in-output-is-allowed-rst`, `…-md`,
   `target-and-paragraph-in-output-are-allowed`,
   `title-like-text-in-a-code-block-of-the-output-is-allowed`,
   `output-without-a-heading-stays-in-the-host-section`,
   `output-a-list-ends-with-the-output`; test `test_output_joins.py`.

   *The Sphinx half (informative):* on a reStructuredText page the output is parsed while
   the directive runs, by a nested parse into the page's OWN node with the titles setting of
   the page there, and what it added is taken off again and returned. Into a node of its own
   it would not do: docutils' `topic`, `sidebar` and `contents` and sphinx-design's grids
   and tabs look at the node they are parsed into, and a transition asks whether titles may
   stand there. docutils 0.22 hands the node such a parse ends in to every parser above; since
   output holds no section, each is put back to the node it was at. (In a use inside `only`, docutils from 0.22 on takes that for no place of a
   title, so a transition there is refused; docutils 0.21 keeps it.) On a Markdown page it
   is MyST's nested render. The inert first parse (§7.9) runs on EVERY output. In
   reStructuredText, an inert directive parses its body as markup unless the directive is
   one with a literal body (`code-block`, `math`, `raw`, diagrams, …) or a name no loaded
   extension registers, every nested body is parsed as if titles were allowed there, and a
   heading is a `section` node (structure, never a message's text: a transition is none). In Markdown, every heading token counts, in a list item or a block quote
   too, and the bodies of directive fences are scanned the same way.
9. **Cross-markup output** (a template of the other markup) is parsed in the TEMPLATE's
   markup, with no heading (§7.8). Cross-markup reStructuredText output is parsed
   undecorated (no `rst_prolog`/`rst_epilog`). Cross-markup output may not hold a
   construct that registers in the whole document — a substitution definition, a
   footnote (numbered by hand, auto-numbered, or a MyST `[^1]` footnote) or a citation —
   which is `template_markup_construct`, and the use renders nothing. Markdown output that
   starts with front matter (a `---` block) is `template_markup_construct` too, in a page
   of either markup: front matter belongs to a whole document.
   Enforced by: corpus `rst-template-in-an-md-page`,
   `rst-template-with-a-heading-in-an-md-page`, `md-template-in-an-rst-page`,
   `md-template-in-an-md-page`, `cross-markup-substitution-is-refused`,
   `cross-markup-auto-numbered-footnote-is-refused`,
   `cross-markup-manually-numbered-footnote-is-refused`,
   `cross-markup-myst-footnote-is-refused`, `cross-markup-citation-is-refused`,
   `front-matter-in-md-output-is-refused-in-an-md-page`,
   `front-matter-in-md-output-is-refused-in-an-rst-page`.
10. **Depth 1, only declared inputs, and only files of the page's root.**
    Output may not hold a directive that expands a template (`template_nested_expansion`)
    or one that reads content outside the template's declared inputs
    (`template_output_reads_file`). Such a directive renders nothing and is reported; **the rest of the output renders**. The reads-a-file list is
    normative — these and only these:

    | directive | refused when |
    |---|---|
    | `autoattribute`, `autoclass`, `autodata`, `autodecorator`, `autoexception`, `autofunction`, `automethod`, `automodule`, `autoproperty` | always |
    | `csv-table`, `raw` | with `:file:` or `:url:` |
    | `graphviz`, `mermaid`, `plantuml`, `uml` | with an argument (a file) |
    | `include`, `literalinclude`, `needimport`, `needservice`, `src-trace` | always |
    | `needreport` | with `:template:` |
    | the sphinx-test-reports directives the project configures | always |
    | a need directive (any need type) | with `:template:`, `:pre_template:`, `:post_template:` or `:jinja_content:`, in any case (the need directive matches its options ignoring case, and MyST keeps a written `:Template:`) |
    | `ub-template`, every declared template directive | always (`template_nested_expansion`) |

    **A preset is refused exactly when its base, written with the preset's merged options
    (written ∪ default ∪ forced), would be**: a preset of `include` is refused, and so is a
    preset of `csv-table` that defaults `:file:`, or of a need type that defaults
    `:template:`. The test-reports names are the ones the project configures (with
    sphinx-test-reports loaded, its `tr_file`, `tr_suite` and `tr_case`), else its defaults.
    The Sphinx half also refuses a LOCALIZED name of a listed directive (docutils'
    `language`), which ubCode has no notion of (test
    `test_templates.py::test_a_localized_name_of_a_reading_directive_is_refused`).
    Enforced by: corpus `output-reads-file-preset-of-include`,
    `output-reads-file-preset-with-a-default-file`,
    `output-reads-file-need-preset-with-a-default-template`,
    `output-reads-file-test-file`, `…-test-suite`, `…-test-case`, `…-test-report`,
    `…-test-results`, `…-test-env`, `rx-need-template-option-in-capitals`,
    `rx-need-pre-template-option-in-capitals`, `rx-need-template-option-in-capitals-md`,
    `rx-need-jinja-content-option-in-capitals-md`, `rx-need-post-template-option-in-capitals-md`.

    The property behind the list: a directive that reads content the template did not
    declare. An inline diagram is taken to read none, though its own language may name a file
    (`image=` in Graphviz draws a picture into the diagram, `\input` in raw LaTeX reads a
    text): neither tool looks into it, and that is not refused. An `image` and a `figure` put
    no file's text into the page, but the build COPIES the file they name into the site, so what they name is
    held to the rule below, as a download is. A third-party directive neither tool knows is the
    project's responsibility: ubCode never runs one, and the Sphinx half additionally
    warns when such a directive notes a dependency while it runs from output
    (`ub_directives.template_reads_dependency`, Sphinx only, never in the corpus). A need
    template that sphinx-needs renders for a need of the output is no such file: output cannot
    name one, so it is the project's default, and what it writes is held to this rule.
    Enforced by (the backstop): test `test_templates.py::test_a_third_party_directive_noting_a_dependency_is_reported`.

    *The Sphinx half (informative):* refusal happens during the real parse of the output,
    at the directive LOOKUP (docutils', and Sphinx's own for the directives of a domain,
    `need:req` among them; test
    `test_templates.py::test_a_directive_of_a_domain_in_output_is_a_directive_of_the_output`):
    output is parsed synchronously, in every combination of the page's and the template's
    markup, under a context variable, so a lookup is in output exactly when the variable is
    set, whatever source and line the text carries (a cell of a `csv-table` and the body of
    a need with a template carry their own). Output of the other markup is first parsed with every directive
    inert, to look for a heading without side effects (§7.9).
    Enforced by: corpus `output-reads-file-*` (one per row), `output-nested-*`,
    `output-allows-*` (the allowed twins).
    **Only files of the page's root.** An image, a figure, a download and a video name a
    file that the build publishes, and in template output the name may come from data. Such
    a target may name only a file of the page's root; one that leaves it is
    `template_output_reads_file`, reported at the use and naming the target as the page's
    node holds it: one finding for each reference, and one for a substitution that the output
    defines, at its definition, however often it is used. A refused image is left out, with
    its figure (caption and all), and with the link around it when the link holds nothing
    else; a refused video is left out; a refused download keeps its text,
    as text. The rest of the output renders.

    **The rule.** *The target, as the page's node holds it, with `/` and `\` both
    separators, folded as text, lies in the page's root. If it holds a `..`, then in
    addition the file the system reaches by it is the one the folded path names, or really
    lies inside the root.*

    - *As the node holds it*: after the markup's own reading, and decoded no further. `%2e`
      is part of a name in reStructuredText and in a Markdown image, and a `.` in a Markdown
      link, whose reading decodes it; a glob, a `#` and a `?` are judged as they stand.
    - *Folded as text*: `.` and empty segments say nothing, and a `..` takes the segment
      before it away, whether or not that folder exists. The bases are folded in the same
      way (`sphinx-build ../docs`). Whole segments are compared, WITH the case of their
      letters on every platform: where the file system ignores case, a path that leaves the
      root and returns in another spelling is refused.
    - A target that starts with two separators (`//x`, `\\host\share`), or with a drive
      letter (`C:/x`, `C:x`, `/C:/x`), is outside, on every platform. ONE leading `\` is one
      leading `/`. A target that holds a NUL is outside: no file has such a name.
    - A relative target counts from the folder of the PAGE, also in text the page includes;
      one with a leading `/` from the source directory, also on a mounted page.
    - *The file the system reaches by it*: outside Windows a `\` is part of a name to the
      system, so a target that holds one names two files, one with `\` as a separator and one
      with `\` as a letter. Both have to be inside: `x\y/../../a.png` folds to `a.png` in the
      page's folder, and reaches the folder above it.
    - One place may have two spellings, through a link and not (`/tmp/w` and
      `/private/tmp/w`), and a mount may use the one and the source directory the other. The
      target is folded over the bases (the page's folder, the source directory, the root) as
      they are written, and over the same bases with their links resolved; inside by either
      is inside. The target's own segments are never resolved for it.
    - *Really lies inside*: a link the project placed in the root is part of it, wherever it
      points, so a staged tree (a tree of links into a cache) keeps its pictures, `../img/x`
      included. `link/../x` is another matter: a system that follows the link first (POSIX)
      reaches a file beside the link's TARGET, which the folded text does not name. Windows
      folds the `..` before it looks at the disk, so the same target reaches `x` there. On
      Windows, where no file's name holds a colon, a drive letter at the start of any
      segment is outside too.

    **The page's root** is the source directory; for a page a mount provides (sphinx-mounts,
    `[[source.mounts]]`), it is the mount's root set instead (the mapping contract's §9:
    `dir`; or `files_root` and the folder of each listed file), as declared, together with the
    files and the folders the mount's `path_check_allow` names, whatever its `path_check` is.
    The source directory is not part of it: `/_static/logo.png` from a mounted page is
    refused unless `path_check_allow` names it. The Sphinx half asks
    `sphinx_mounts.api.document_roots`; a sphinx-mounts without it leaves a page outside the
    source directory with the folder the page is in as its root.

    *One folder more, in the Sphinx half:* while the project loads
    `matplotlib.sphinxext.plot_directive`, the folder its `plot` directive draws into,
    `plot_directive` beside the doctrees, is a root of every page, a mounted one too. The
    output did not name that picture: `plot` drew it, and wrote its path. A file in the folder
    that the output names itself is allowed as well, since the folder holds only what the
    project's own `plot` directives wrote (the pictures and their scripts); a `..` out of it
    is not, and a link in it is judged as in any root (`link/../x` is outside).
    - *Not covered,* and refused: `plot` whose code is in a file outside the folder of
      `conf.py`: a script there, a mounted page, a Markdown file from outside that a page
      includes; or a build with `-c`. There matplotlib folds
      `plot_directive` away and draws into another folder; and, on Windows, a build folder on
      another drive, where it writes an absolute path. The ways out: a script file inside the
      folder of `conf.py`, or the `plot` on the page itself.
    - *Any other extension that draws into a folder outside the source directory and names
      the file by its path is held to the rule*: sphinxcontrib-typer's `typer` with
      `:convert-png:`, say, which draws into the output folder. The way out: use the directive
      on the page itself, or have it draw into the source directory.
    - *Why there is no general exception:* the nodes do not say whether a directive drew the
      file or the output named it, and a search for the path in the rendered text can be got
      around, since the markup rewrites paths.

    **What the page's author wrote is the author's choice.** A target that stands WHOLE in
    the text the author wrote in the directive for the template to print or to be -- the
    body of a declared template directive, the text of an inline `ub-template` -- is not
    refused, wherever in that use's output it stands. It is the target AS THE PAGE'S NODE
    HOLDS IT that is looked for in the text as it is written: where the markup rewrites a
    path (`%20` in a Markdown link, a backslash escape in reStructuredText) the two differ,
    and the path is judged. Two ways to write one that stands: without the escape (in
    Markdown `[x](<../secret file.txt>)`), or beside the reference, in a comment,
    say -- any place in the text counts where it stands whole. One rewriting is followed: the
    path of a Markdown image in a file that a page includes with `:relative-images:`, which
    myst-parser writes anew for the page, is compared after the same rewriting of the author's
    (`assets/a.png` and `./assets/a.png` in `../README.md` are both `../assets/a.png`).
    Whole: before it is the text's start,
    white space or one of `` ` " ' ( < [ { : ``, and after it the text's end, white space or
    one of `` ` " ' ) > ] } # `` (white space is Unicode's `White_Space`, which U+001C to
    U+001F are not); so `../a.png.bak` in the text allows no `../a.png`. An
    argument, an option and `:ctx:` are data, and a template file or a declaration's `body`
    is the template's own text: a path in one of them is judged.

    **Not judged:** a target that names no file: one that holds `://`, and an image's `data:`
    (a DOWNLOAD's `data:` is a path); an image's `:target:`, a link nothing copies; and a
    substitution that the page, not the output, defines (a MyST substitution of the page or
    the project is text its author wrote, as above).

    Enforced by: `tests/fixtures/output_targets.toml`, the table of paths behind the first
    sentence of the rule, and `tests/fixtures/authored_targets.toml`, the table behind
    *whole*, which ubCode vendors too; corpus `output-names-file-*` and
    `output-may-name-*`; the second sentence, with real links,
    `tests/test_output_targets.py`; the published files, `tests/test_output_files.py`, and those of
    `plot`, `tests/test_output_plots.py`.

    *The Sphinx half (informative):* the NODES of the output are judged, which covers every
    markup and directive that makes one, as soon as they are parsed: after every nested
    parse inside the output, and once it is parsed. A check once the page is read would come
    too late: sphinx-needs copies a need's node while it creates the need, and `needextract`
    publishes the files of the copy. What the page holds before the first transform runs is
    then judged, or the page's own; so is what a transform of a priority
    below 0 makes, or of 0 in an extension loaded earlier. A
    picture that a later transform makes is judged at priority 9 (at 10 Sphinx takes the line
    of every image away) and at `doctree-read`, before Sphinx's collectors, by its place: IF
    it carries the place of a use it is taken for output, also when it is the page's own
    image, in the table row of the use, that the transform built again; one that carries no
    place is not seen, nor is an image that a transform of priority 9 makes in an extension
    loaded later. sphinxcontrib-video registers its
    files while its directive runs, so a `video`, and a preset of it, is judged from its
    arguments and `:poster:` before that; any other extension that copies a file without
    such a node is the project's responsibility, like the directives above, and so is a
    directive that creates a need (sphinx-needs' `create_need`) with content of another
    markup, which a parser of its own reads.
11. **Dependencies.** Every template, context and `:file:` a use reads — including a
    missing or refused one — is a dependency of the page, so creating or editing it
    re-reads the page. Enforced by: test `test_templates.py::test_every_input_is_a_dependency`.

## 8. Codes

The corpus spells every code bare. ubCode carries them under its own prefixes; the Sphinx
half reports each as the warning type `ub_directives` with the code as its subtype
(`[ub_directives.<code>]`), so `suppress_warnings = ["ub_directives.<code>"]` silences one.

| corpus code | ubCode | when |
|---|---|---|
| `directive_preset_unknown_base` | `config.directive_preset_unknown_base` | §3.2.2, 3.2.5, 3.2.6 |
| `directive_preset_base_is_preset` | `config.directive_preset_base_is_preset` | §3.2.4 |
| `directive_preset_name_taken` | `config.directive_preset_name_taken` | §3.2.1, 3.2.7 |
| `directive_preset_unknown_option` | `config.directive_preset_unknown_option` | §3.3.3 |
| `directive_preset_invalid_value` | `config.directive_preset_invalid_value` | §3.1, 3.3.5 |
| `directive_preset_option_conflict` | `config.directive_preset_option_conflict` | §3.3.1 |
| `directive_preset_append_not_list` | `config.directive_preset_append_not_list` | §3.3.4 |
| `directive_preset_argument_not_accepted` | `config.directive_preset_argument_not_accepted` | §3.3.6 |
| `directive_preset_identity_option` | `config.directive_preset_identity_option` | §3.3.2 |
| `directive_preset_unknown_key` | `config.directive_preset_unknown_key` | §3.1.2 |
| `preset_forced_option` | `directive.preset_forced_option` | §3.4.4 |
| `directive_template_invalid` | `config.directive_template_invalid` | §5.1 |
| `template_context_reserved` | `config.template_context_reserved` | §4.7 |
| `template_switched_off` | `template.switched_off` | §6.1 |
| `template_signature` | `template.signature` | §5.3 |
| `template_option_invalid` | `template.option_invalid` | §6.3, 6.4 |
| `template_context_unknown` | `template.context_unknown` | §6.2 |
| `template_context_invalid` | `template.context_invalid` | §4.2, 4.3, 4.7, 6.2 |
| `template_context_unavailable` | `template.context_unavailable` | §7.2 |
| `template_missing` | `template.template_missing` | §6.3 |
| `template_outside_root` | `template.template_outside_root` | §2.4 |
| `template_render_error` | `template.render_error` | §7.3, 7.7 |
| `template_output_limit` | `template.output_limit` | §7.5 |
| `template_disabled` | `template.template_disabled` | §7.6 |
| `template_nested_expansion` | `template.nested_expansion` | §7.10 |
| `template_output_reads_file` | `template.output_reads_file` | §7.10: a directive that reads a file; a file outside the page's root |
| `template_heading` | `template.heading` | §7.8 |
| `template_markup_construct` | `template.markup_construct` | §7.9 |
| `directive_template_unknown_key` | `config.directive_template_unknown_key` | §5.1 |

The rule behind the template rows: a ubCode code `template.<sub>` is the corpus code
`<sub>` when `<sub>` already starts with `template_`, else `template_<sub>`. The codes
never in a corpus: ubCode's `template.value_limit`, `template.compute_limit`,
`template.cancelled` (§7.5), and the Sphinx half's `template_reads_dependency` (§7.10), `preset_base_replaced` (§3.4.7) and
`template_markup_unsupported` (a Markdown template in a project that does not load
myst-parser).

## 9. The corpora

1. Both corpora, and the tables `output_targets.toml` and `authored_targets.toml` (§7.10),
   are canonical here; ubCode vendors each byte-for-byte with a provenance block prepended, pinned by a digest
   and a case-count fence
   (`rust/ubc_parser_ctrl/tests/conformance/mod.rs`). A change to a corpus is a change to
   this contract and owes ubCode a re-vendor.
2. Their bytes are protected: `.gitattributes` pins LF, and the taplo and yamlfmt hooks
   exclude them.
3. Each runner pins its case COUNT, the uniqueness of names, a complete expectation per
   case and the header's "canonical" line. Enforced by:
   `tests/test_presets_conformance.py::test_the_corpus_still_has_every_case`,
   `…::test_every_case_has_a_complete_expectation`,
   `…::test_the_corpus_header_records_where_it_is_canonical`, and the same three in
   `tests/test_templates_conformance.py`.
4. **The engine version is part of the template corpus.** Its header records the
   minijinja version it was recorded against. A lock check alone is not enough — the two
   sides compile different FEATURES of one version — so the dialect cases are the feature
   check, and the version check is `tools/check_minijinja_version.py` (and
   `tests/test_minijinja_version.py`): the monorepo's locked minijinja equals the
   version the header records. ubCode's runner records its own `Cargo.lock` version.
   Moving the engine is therefore one lockstep change, made here first: the lock moves,
   and the header and every expansion the new version renders differently are
   re-recorded in the same commit; ubCode then re-vendors the corpus from that commit and
   locks the same version. A point release counts: minijinja 3 has changed rendered text
   in its point and minor releases, so the packages' range (`>=3.1.0,<4`) is a floor for
   users, and the LOCK is what the corpus is held to.
5. **Registered general-parser differences.** These are not part of this contract, and no case
   depends on them. In each, ubCode's parser differs from docutils or myst-parser for any
   page, hand-written or generated:
   - RST option names written with capitals, beyond the cases that pin §5.3's case-insensitive
     match;
   - an option written twice;
   - a TAB in Markdown text, which ubCode expands to spaces and myst-parser keeps.

   So no case writes a tab in a Markdown page, a Markdown template or Markdown output.
