# The needs.json exchange contract

This document is the **normative** specification of the needs exchange file,
`needs.json`, as it is read: the envelope, the selection of a version, the records a
version holds, the schema defaults merged under them, and the findings reported on the way.

## In plain words

**The problem.** A needs.json is how one project hands its needs to another tool or to
another project: sphinx-needs' `needs` builder writes one, and its `needimport` directive
and `needs_external_needs` option read one into another project; ubCode writes and reads
the same file. When several programs read one file, a rule written down in only one of
them is a rule the others drift from, and the same file can give different needs in
different tools.

**The idea.** This document is the one record of how the file is READ. It says which of
its versions is read, what each need's record holds, which of the file's own defaults fill
it, and what refuses the file or is only reported; and, in its last section, how a need id
splits into a namespace and a local id. A file holds a project's needs by version, each
need a record under its id:

```json
{
  "format_version": 1,
  "project": "demo",
  "created": "2026-01-01T00:00:00",
  "current_version": "1.0",
  "versions": {"1.0": {"needs": {"REQ_1": {"id": "REQ_1", "type": "req", "title": "…"}}}}
}
```

With no version asked for, a reader reads the records of `current_version`, here `1.0`.
The rules come with a conformance corpus: a file of cases, each a needs.json and what a
reader must make of it. The tests of this package, `ub-needs-exchange`, run every case, and
ubCode runs a copy of the corpus.

**What it does not do.** It does not specify how a file is written: sphinx-needs' writer
(`NeedsList`) is not part of this package yet, and only what a reader, or another feature,
depends on in a writer's output is written down here. Nor does it decide what a project
makes of a record: which keys it keeps, how a value becomes the project's field, a prefix
added to ids, whether a finding is worth a warning. Those are each reader's own, as §11
lists them. The draft of the next format, `"2a2"`, has a document of its own,
[`v2a2-draft.md`](v2a2-draft.md).

It exists because the file is written by two writers (sphinx-needs' `needs` builder and
ubCode) and read for its records by six readers in two languages (sphinx-needs' `needimport`
and `needs_external_needs`, which read through this package; ubCode's import, external,
config-free and diff readers), and a rule that is only written down in one of them is a rule
the others will diverge from. (sphinx-needs has a seventh: the `needs` builder's
`needs_file`, see §13.) The
Python half of the contract is this package; the executable half is the corpus
[`tests/fixtures/needs_json_reading_conformance.toml`](../tests/fixtures/needs_json_reading_conformance.toml),
which this repository holds canonically and ubCode vendors.

Audience: implementers of a second reader, and anyone changing this package.

Status: describes the implementation as it is (version 1.2.0, and the changes its changelog
lists as unreleased). When behaviour changes, this document, the corpus and the tests
change in the same commit. Every rule names what
enforces it: "corpus: `name`" is the conformance case of that name, run by
`tests/test_conformance.py::test_case` (and, from a file, `::test_case_read_from_a_file`);
`test_reader.py::…` is a unit test, for what the corpus cannot state (messages, bytes,
object identity). A rule marked **(not pinned)** has neither.

## 1. Scope, and what is deliberately out

1. This package reads the **document**: the text, the envelope, a version, its records.
   It provides **mechanisms and no policy**: which of a record's keys a project takes, how
   a value is coerced to a project's field, which ids are accepted, the prefix a reader
   adds, how a record becomes a need, and whether a finding is worth a warning are each
   consumer's decision (§11).
   Enforced by: the API itself — no function takes a logger, a project or a configuration.
2. The package imports **the standard library and nothing else**: no Sphinx, no docutils,
   no `jsonschema`, no `requests`, no workspace member.
   Enforced by: `tests/test_imports.py::test_no_toolchain_validator_or_sibling_is_imported`,
   `tests/test_imports.py::test_only_the_standard_library_is_imported`, and CI's
   `toolchain-free` job, which runs this suite where Sphinx is not installed.
3. A file **no record can be read from** is refused: one `ExchangeError` with a `code`
   (§8.1) and a `message`, and nothing else is raised for a problem with the file's bytes,
   syntax or values. A file that is read but carries something worth knowing gives
   `Diagnostic` values (§8.2) — a `code`, a `path` and a `message` — returned, never
   logged. Codes and paths are the contract; messages are not.
   Enforced by: every corpus case (a refusal states only its code; a read states its
   findings as code + path); `test_reader.py::test_parse_refuses_bytes_that_are_not_utf8`,
   `…::test_a_document_nested_too_deep_is_invalid_json`,
   `…::test_an_integer_of_too_many_digits_is_invalid_json`,
   `…::test_a_value_read_but_too_deep_to_show_is_named`,
   `…::test_a_value_is_named_where_the_caller_left_no_room_to_show_it`.
4. How a file is obtained — a path, a URL, a cache, a revalidation window — is each
   reader's own. The package reads text (`parse`) or a local file (`load`).
5. The **writer** (`NeedsList` in sphinx-needs' `needsfile.py`) is not here yet; §10 describes the one property of its output another feature depends on.

## 2. The text — `parse`, `load`

1. The file is UTF-8 JSON whose top level is an object. Text that is not JSON is
   `invalid_json`; a top level of any other JSON type is `not_an_object`.
   A byte order mark is not JSON: text that starts with U+FEFF is `invalid_json`, given as
   text, as UTF-8 bytes or in a file, and so are UTF-16 bytes.
   Enforced by: corpus: `not-json`, `top-level-array`, `top-level-string`,
   `a-byte-order-mark-is-not-json`, `unicode-text-is-read`;
   `test_reader.py::test_a_byte_order_mark_is_invalid_json`,
   `…::test_utf16_bytes_are_invalid_json`.
2. A key written twice in one object keeps its last value, at every level — a record of
   `needs`, a version of `versions`, a key of the envelope.
   Enforced by: corpus: `a-duplicated-key-keeps-its-last-value` (a record of `needs`),
   and for the envelope `a-duplicated-envelope-key-keeps-its-last-value`;
   `test_reader.py::test_a_duplicated_key_keeps_its_last_value` (`versions`, the envelope).
3. `parse` takes text or bytes; bytes are decoded as UTF-8, and bytes that are not UTF-8
   are `invalid_json`. `load` reads a file as UTF-8; a file that cannot be read (absent, a
   directory, unreadable) or is not UTF-8 is `invalid_json`.
   Enforced by: `test_reader.py::test_parse_reads_utf8_bytes`,
   `…::test_parse_refuses_bytes_that_are_not_utf8`, `…::test_load_reads_utf8`,
   `…::test_load_of_a_missing_file_is_invalid_json`,
   `…::test_load_of_a_file_that_is_not_utf8_is_invalid_json`; every corpus case through
   `test_case_read_from_a_file`.
4. Out of contract **(not pinned)**: pathological input, and what is not JSON but Python's
   `json` accepts. Pathological input is a document nested deeper than about 100 levels, an
   integer beyond 64 bits, and a number beyond the range of a float (`1e400`). This reader
   reads the last two (the number as an infinity; an integer of as many digits as its
   interpreter converts), and reads nesting as deep as its interpreter's JSON parser does,
   which differs between Python versions (a value that it reads and cannot show in a
   message is named there as nested too deep); a document beyond either limit is
   `invalid_json`.
   What is not JSON: the three constants `NaN`, `Infinity` and `-Infinity`, and lone
   surrogate escapes (`"\ud800"`), which this reader reads. A strict reader may refuse a
   file with any of these, or read it differently. A file meant for every reader carries none of
   them.

## 3. The envelope

```json
{
  "format_version": 1,
  "project": "demo",
  "created": "2026-01-01T00:00:00",
  "current_version": "1.0",
  "versions": {"1.0": {"needs": {"REQ_1": {"id": "REQ_1", "type": "req", "title": "…"}}}}
}
```

1. **`format_version`**: the format the file is written in. Absent, the file is format 1 —
   every file written before the key existed is — and so is a file that says `1`. Format 1
   is the only format this reader reads. A file of any other format is **refused**, whatever
   else its envelope holds (`format_version_unsupported`): an integer above 1, such as `2`,
   or a pre-release of a format — a string of a format number of 1 or more, `a`, `b` or
   `rc`, and a pre-release number of 1 or more, each written in the digits `0`–`9`
   without leading zeros: `"2a1"`, `"2b1"`, `"2rc1"`.
   A later format is not read as this one, even when its envelope could be: what its
   records mean is not this contract's. Any other value is not a format version and refuses
   the file too (`format_version_invalid`): any other string, even `"1"` or `"2.0"`; `0`
   or a negative number; any number written with a fraction or an exponent, even `1.0` or
   `1e0`; `true`; `null`. It is checked before anything else in the envelope, so a file of
   a later format that has no `versions` is refused for its format, not for the envelope
   it lacks. No format-1 writer writes the key yet. (On opt-in only, the reader also reads
   the draft `"2a2"`, an experimental format with a contract and a corpus of its own:
   [`v2a2-draft.md`](v2a2-draft.md). Without the opt-in, which this contract's corpus
   never asks for, `"2a2"` is refused as above; `"2a1"`, the draft it replaces, is
   refused with or without it.)
   Enforced by: corpus: `format-version-1`, `format-version-absent-is-1`,
   `format-version-above-1-is-refused`, `format-version-a-pre-release-is-refused`,
   `format-version-a-release-candidate-is-refused`,
   `format-version-a-pre-release-of-1-is-refused`,
   `format-version-a-pre-release-of-many-digits-is-refused`,
   `format-version-of-many-digits-is-refused`,
   `a-later-format-is-refused-before-its-shape-is-read`,
   `a-later-integer-format-is-refused-before-its-shape-is-read`,
   `format-version-is-checked-whatever-version-is-asked-for`, `format-version-a-string`,
   `format-version-a-string-of-no-pre-release-form`,
   `format-version-a-pre-release-with-a-leading-zero-is-invalid`,
   `format-version-a-pre-release-numbered-0-is-invalid`,
   `format-version-a-pre-release-without-a-number-is-invalid`,
   `format-version-a-format-number-with-a-leading-zero-is-invalid`,
   `format-version-a-pre-release-in-upper-case-is-invalid`,
   `format-version-a-pre-release-of-another-segment-is-invalid`,
   `format-version-a-pre-release-with-whitespace-is-invalid`,
   `format-version-a-pre-release-in-other-digits-is-invalid`, `format-version-zero`,
   `format-version-negative`, `format-version-a-fraction`,
   `format-version-a-fraction-above-1-is-invalid`, `format-version-a-boolean`,
   `format-version-null`, `format-version-is-checked-first`;
   `test_reader.py::test_a_later_format_version_refuses_the_file`,
   `…::test_a_format_version_that_is_not_a_positive_integer_refuses_the_file` (the
   messages).
2. **`versions`**, an object: each key a version's name, each value a version (§5).
   Absent or not an object, the file is refused (`versions_missing`).
   Enforced by: corpus: `versions-absent`, `versions-not-an-object`.
3. **`current_version`**, a string: the name of the version read when none is asked for
   (§4).
4. **`project`**, **`created`** and **`creator`** are informative: the reader reads none of
   them. Every other key of the envelope is ignored too, with no finding — so a later
   writer can add one without breaking a reader of this contract.
   Enforced by: corpus: `unknown-envelope-keys-are-ignored`.

## 4. Selecting a version — `Document.select_version`

1. A version **asked for** by name is read. It need not be `current_version`, and the file
   need not have a `current_version` at all. A name that is not a key of `versions` is
   `version_not_found`.
   Enforced by: corpus: `requested-version-is-read`,
   `requested-version-needs-no-current-version`, `requested-version-not-in-the-file`.
2. With none asked for, **`current_version`** is read. Absent, not a string, or empty is
   `current_version_missing` — with one exception: an empty `current_version` names the
   version called `""` when the file has one (sphinx-needs writes exactly that for a
   project whose `version` is unset). A `current_version` naming no version of the file,
   an empty `versions` included, is `version_not_found`.
   Enforced by: corpus: `current-version-is-read`,
   `empty-current-version-names-the-empty-version`, `current-version-absent`,
   `current-version-empty-and-no-empty-version`, `current-version-a-number`,
   `current-version-not-in-the-file`, `versions-empty`.
3. The selected version must be an object with a `needs` object; otherwise the file is
   `needs_missing`. Only the selected version is checked: another version's faults are
   neither a refusal nor a finding.
   Enforced by: corpus: `needs-absent`, `needs-not-an-object`, `version-not-an-object`,
   `only-the-selected-version-is-checked`.

## 5. A version

1. **`needs`**, an object: each key a need's id, each value its record (§6).
2. **`needs_schema`**, a JSON schema of one need, whose `properties` carry the defaults
   (§7). Optional.
3. **`needs_defaults_removed`**: `true` says the writer left out every value equal to its
   default, to be restored from `needs_schema` (§7.3). Any other value, or none, says
   nothing was left out.
4. **`needs_amount`**, **`created`** and **`creator`** are informative: not read, and a
   `needs_amount` that disagrees with `needs` is not a finding. Every other key of a version
   is ignored too.
   Enforced by: corpus: `needs-amount-is-not-checked`, `unknown-envelope-keys-are-ignored`.

## 6. A record — `Version.records`

1. **A value of `needs` that is not an object is not a record**: it is skipped and
   reported (`record_not_object`, path `versions.<version>.needs.<key>`); the other records
   are read.
   Enforced by: corpus: `record-not-an-object-is-skipped`,
   `record-values-of-every-other-type-are-skipped`; `test_reader.py::test_a_record_that_is_not_an_object_is_skipped` (the message).
2. **The key is the need's id.** A record's `fields["id"]` is always its key. A record
   without an `id` gets the key; one whose `id` differs from the key — another string, a
   number, `null` — is reported (`id_mismatch`, path `versions.<version>.needs.<key>.id`)
   and the stated `id` is ignored.
   Enforced by: corpus: `id-equal-to-the-key`, `id-absent-is-the-key`,
   `id-other-than-the-key`, `id-a-number`, `id-null`,
   `id-mismatch-names-the-version-it-is-in`; `test_reader.py::test_the_key_is_the_id` (the messages).
3. **The legacy `description` is the `content`** when the record has no `content` key at
   all, once its schema defaults are merged (§7): the key is renamed, not copied. A record
   with a `content` key keeps both, whatever the `content`'s value — `""`, `null`, `0`,
   `false`, `[]` and `{}` included. The absence of the key is what identifies a record
   written before 4.0: sphinx-needs before 4.0.0 wrote the content as `description` (§9)
   and, unless told otherwise, no `content`; every later writer, ubCode's included, writes
   `content` on every record, or leaves it to its `needs_schema` default, which the merge
   restores before this rule looks — unless it is told to leave `content` out
   (sphinx-needs' `needs_json_exclude_fields`, ubCode's `json_exclude_fields` or
   `ubc build needs --no-content`). A record written that way has no `content` key
   either, and reads as a pre-4.0 one: its `description`, a field of that name included,
   is taken as its content. So a project's own field or link type named `description`
   reads back as written, beside an empty `content` too, unless its file leaves `content`
   out; and a hand-written record with an empty `content` and a `description` keeps both:
   its `content` stays empty, and its `description` is a key like any other (§6.4).
   A reader that asks for the records without the defaults
   (`records(apply_schema_defaults=False)`, §7.2) gets the mapping the merged record
   would get: where the version's schema gives `content` a default, no record's
   `description` is renamed, though the record handed out has no `content` key.
   Enforced by: corpus: `description-is-the-content`,
   `an-empty-content-keeps-the-description`, `a-null-content-keeps-the-description`,
   `a-false-content-keeps-the-description`, `a-zero-content-keeps-the-description`,
   `an-empty-array-content-keeps-the-description`,
   `an-empty-object-content-keeps-the-description`,
   `content-wins-over-description`,
   `a-content-default-keeps-the-description`,
   `a-modern-record-keeps-an-empty-content-and-its-description`;
   `test_reader.py::test_map_legacy_keys_in_place`,
   `…::test_map_legacy_keys_keeps_a_description_beside_any_content`,
   `…::test_a_record_with_a_falsy_content_keeps_its_description` (the `null`),
   `…::test_without_the_defaults_a_content_default_still_keeps_the_description`.
4. **Every other key is handed on as written**, known or not — `parts`, `links_back`,
   `type_name`, a key no project defines. Which keys a reading project takes, and what it
   checks of their values (sphinx-needs refuses `parts` that is not a mapping of mappings,
   a missing or non-string `title`, a non-string `type` or `content`), is the ingest
   layer's (§11).
   Enforced by: corpus: `record-keys-are-carried-verbatim`, `parts-are-carried-verbatim`.
5. Records are handed out **in the file's order**.
   Enforced by: corpus: `records-keep-the-file-order`, `empty-needs-is-read`.
6. Each record's `fields` is a new object, but its **values are the document's own** — a
   list or object value, and a default, is the same object in every record it fills. A
   reader replaces a value rather than changing it in place. (Copying them would cost more
   than reading the file: about a second for twenty thousand needs.)
   Enforced by: `test_reader.py::test_records_do_not_alter_the_document`,
   `…::test_a_default_is_one_object_in_every_record`.

## 7. Schema defaults

1. A version's defaults are the `default` of each property of `needs_schema.properties`
   that has one. Of a property only `default` is read: its `field_type` (`core`, `links`,
   `backlinks`, `extra`, or anything else), its `type`, `readOnly` and the rest decide
   nothing here. A `needs_schema` or `properties` that is not an object, and a property
   that is not an object, give no defaults and no finding.
   A link type's property, and its back links' (`<l>_back`), may carry `"summary": true`:
   the writer's mark of a summary link type, whose links are shortcuts across the trace
   rather than steps in it (sphinx-needs' `summary` on a link type). A reader passes it through with the
   rest of the version (`Version.data`) and decides nothing by it; a consumer that walks
   every link type as edges leaves such a link type out.
   Enforced by: corpus: `only-default-is-read-from-a-property`,
   `a-schema-that-is-not-an-object-merges-nothing`,
   `schema-properties-not-an-object-merge-nothing`,
   `a-property-that-is-not-an-object-is-ignored`;
   `test_reader.py::test_a_summary_marker_is_passed_through`.
2. The defaults are **merged under each record**: a default fills a field the record does
   not have, a stated value wins, and a property without a default adds nothing. A default
   is any JSON value, `null` included; a default for `id` never replaces the key (§6.2).
   They are merged whether or not `needs_defaults_removed` is set. A reader may ask for
   the records without them (`records(apply_schema_defaults=False)`).
   Enforced by: corpus: `schema-defaults-are-merged-under-each-record`,
   `schema-defaults-are-merged-without-defaults-removed`,
   `a-default-of-any-json-type-is-merged`, `a-schema-default-does-not-replace-the-key`,
   `without-a-schema-nothing-is-merged`; `test_reader.py::test_a_null_default_is_merged`,
   `…::test_schema_defaults_can_be_left_out`.
3. A version whose `needs_defaults_removed` is `true` and which has **no `needs_schema`
   key** is read and reported (`defaults_removed_without_schema`, path
   `versions.<version>.needs_defaults_removed`): its defaults are gone and nothing here can
   restore them; the reading project's own defaults are the reader's fallback. A
   `needs_schema` key of any value, `null` included, counts as present.
   Enforced by: corpus: `defaults-removed-without-a-schema`,
   `defaults-removed-false-without-a-schema`, `defaults-removed-not-a-boolean`,
   `defaults-removed-with-a-schema-that-is-not-an-object`;
   `test_reader.py::test_defaults_removed_without_a_schema` (the message).
4. **The writer's half of the merge.** A writer that leaves defaults out
   (`needs_defaults_removed`) leaves out a value exactly where it equals the `default` its
   field's property carries in the version's own `needs_schema`, as a JSON value of the
   same type (`1.0` is not `1`, `[1.0]` not `[1]`): never a need type's default, which
   `needs_schema` does not carry. A version whose `needs_defaults_removed` is not `true`
   leaves nothing out. A need holding its type's default, its own type's or one
   it inherits, writes it wherever it differs from that `default`. A reader restores a
   left-out value from the version's own `needs_schema` (2.), not from the reading
   project's declarations, which fill only a field to which the schema gives no default.
   So a version read with its defaults left out gives the same records as the same version
   written in full.
   Enforced by: sphinx-needs' field-declaration corpus,
   `packages/sphinx-needs/tests/fixtures/field_declaration_conformance.toml`:
   `defaults-left-out-equal-the-field-default` (the writer),
   `defaults-left-out-restored-from-the-file` (the reader).

## 8. Refusals and findings

### 8.1 Error codes (`ExchangeError.code`): no record can be read

| code | when |
|---|---|
| `invalid_json` | the text is not JSON; bytes or a file that are not UTF-8; a file that cannot be read (§2); a document nested deeper, or an integer of more digits, than the interpreter reads (§2.4) |
| `not_an_object` | the top level is not a JSON object (§2) |
| `format_version_invalid` | `format_version` is present, and is neither an integer of 1 or more nor a pre-release string (§3.1) |
| `format_version_unsupported` | `format_version` names a format other than 1: an integer above 1, or a pre-release string such as `"2a1"` (§3.1) |
| `versions_missing` | `versions` is absent or not an object (§3.2) |
| `current_version_missing` | none asked for, and `current_version` is absent, not a string, or empty with no `""` version (§4.2) |
| `version_not_found` | the version asked for, or the current one, is not a key of `versions` (§4) |
| `needs_missing` | the selected version is not an object, or has no `needs` object (§4.3) |

They are checked in that order, so a file is refused for the first rule it breaks; the
two `format_version` codes are one check, and a value is one or the other.
Enforced by: corpus: `format-version-is-checked-first`,
`versions-are-checked-before-current-version`.

### 8.2 Diagnostic codes (`Diagnostic.code`): read, and reported

| code | path | when |
|---|---|---|
| `record_not_object` | `versions.<version>.needs.<key>` | a value of `needs` is not an object (§6.1) |
| `defaults_removed_without_schema` | `versions.<version>.needs_defaults_removed` | §7.3 |
| `id_mismatch` | `versions.<version>.needs.<key>.id` | §6.2 |

The first two are the version's (`Version.diagnostics`), the last each record's
(`Record.diagnostics`); a reader reports both, and the corpus compares them together, as
a multiset.
Enforced by: corpus: `every-finding-of-a-file-is-reported`.

### 8.3 Paths

**A path** is the keys from the top-level object down to what was found, each spelled
   as the file spells it, joined by `.`. A key that itself contains a `.` (a version named
   `1.0`) is not escaped, so a path names its place for a person rather than
   unambiguously for a program **(the form is pinned by every corpus case with a finding;
   its ambiguity is known)**.

## 9. What v1 must still read

sphinx-needs' changelog dates the shapes: `needs_schema` (with the defaults it lets a
writer remove) arrived in 3.0.0; `creator`, and `content` in place of `description`, in
4.0.0 (#1311, #1312). Every writer before 4.0.0 wrote the content as `description` on
every record — by default it wrote no `content` and its `needs_schema` had no `content`
property (3.0.0 wrote both when `needs_json_exclude_fields` was set without `content`) — so
a record with no `content` key is read as one of those, and its `description` is its
content (§6.3); every writer since writes `content`, or its `needs_schema` default, unless
told to leave it out.

1. **The pre-3.0 shape**, which most of sphinx-needs' own fixtures have: no `creator`, no
   `needs_schema`, no `needs_defaults_removed`, `description` where `content` is meant,
   and commonly `created` at both levels and a `needs_amount`.
   Enforced by: corpus: `a-pre-3-0-file`.
2. **The 3.x shape**: a `needs_schema` (with `field_type` on each property) and
   `needs_defaults_removed`, but no `creator`, and `description` where `content` is meant —
   a schema `description` default is merged under each record and then mapped (§6.3, §7) —
   and, in the large export ubCode's tests carry, no `created` either and the legacy
   `full_title` on every record.
   Enforced by: corpus: `a-3-x-file`.
3. **The 4.x shape** sphinx-needs writes today: `creator`, `created`, `needs_schema`,
   `needs_defaults_removed`, `needs_amount`.
   Enforced by: corpus: `a-4-x-file`.

## 10. The value serialisation another feature reads

sphinx-needs' `hash` derive kind (`_rule_hash` in `sphinx_needs/functions/common.py`)
digests a need's fields "each value as `needs.json` writes it", so the WRITER's value
model is a contract another feature depends on, and the writer that moves here later must
keep it byte-stable. Today the writer is `NeedsList.write_json` / `dump_json`
(`sphinx_needs/needsfile.py`, the two `json.dump(s)(self.needs_list, …, sort_keys=True)`
calls): keys sorted, Python's default separators (`", "` and `": "`), non-ASCII escaped
(`ensure_ascii=True`), numbers as Python writes them (`3.0`, `1e+16`), link lists sorted.
The hash itself serialises the values it reads as one compact JSON array
(`separators=(",", ":")`, `ensure_ascii=False`) and takes its SHA-256, so it depends on
the values and their types, not on the file's bytes. sphinx-needs'
`tests/__snapshots__/test_needs_builder.ambr` pins the written bytes **(not pinned
here: the writer is a later slice)**.

## 11. What the package does not decide

As `ub-project`'s contract says of discovery, each of these stays with each consumer:

- **which of a record's keys a project takes**: sphinx-needs' ten-field table (the core
  fields `needimport` keeps and `needs_external_needs` drops, and the reverse), its
  unknown-keys warnings, and ubCode's equivalents;
- **coercion** of a value to a project's field type, and the per-record checks of
  `title`, `type`, `content`, `id` and `parts` (sphinx-needs' `_record_params`);
- **`needs_id_regex`** (sphinx-needs applies it to neither reader);
- **`id_prefix`**, and **the file's ids as its namespace**: the ids a file contains are
  its own, and a reference to one of them — a link, or the id written in a need's
  `content` — names that need of the file, whether a reader takes the need or not; a
  reference to an id the file does not contain names something outside it. A reader that
  adds a prefix therefore rewrites every reference to one of the file's ids, and no other
  (a link given as a string holding a dynamic function or a variant is left for the
  reader to resolve first), and the reading project references those needs by their
  prefixed ids. `content` is opaque markup: every whole-word occurrence of a file id in it,
  but for one that is an end of a longer `::`-joined id, is such a reference, inside code
  blocks and file names too **(not pinned here: the
  ingest layer, pinned by sphinx-needs' `tests/test_exchange_readers.py`)**;
- **`:ids:`, `:filter:`, `:tags:`**, duplicates across sources, and where a need is
  recorded (`docname`, `lineno`);
- **whether a finding is worth a warning**, and its wording.

One kind of key is decided here all the same, because getting it wrong changes a need in
transit:

- **the producer-presentation keys**: `template`, `pre_template`, `post_template`,
  `jinja_content`, `pre_content` and `post_content`. The producer writes them as
  PROVENANCE of its own rendering: `content` is already the rendered body (with `doctype`,
  the markup it is written in, a complete and final description of it), `pre_content` and
  `post_content` the rendered decorations of the producer's page, and the four others name
  templates that are files of the PRODUCING project. They are null (`jinja_content` false) on a
  record whose producer imported the need, as its importer does not apply a record's template
  names: null is "not rendered by a template of the producer", never "no template ever". They
  are format 1's: a draft record leaves all six out (`v2a2-draft.md`, the projection), its
  content being the rendered text there too, so a reader loses no instruction by it; the
  fact that a `template` or `jinja_content` made the content is kept there as
  `content.rendered`, which names no template. No reader derives that mark from a format-1
  record's `template` or `jinja_content`. The
  document layer reads the six as any key (corpus case
  `producer-presentation-keys-are-read-as-data`). A consumer never applies
  them again: it never renders `content` as a template, never applies a record's template
  names from its own template folder, and never drops a record because it has no such
  template. Which of them a consumer KEEPS is its ingest policy: sphinx-needs' `needimport`
  keeps none of `template` and `jinja_content`, keeps a record's `pre_template` /
  `post_template` only where the importer has that template (deprecated; it stops in
  10.0), and never imports `pre_content` / `post_content`; `needs_external_needs` keeps none
  of the six.

## 12. Divergences from ubCode

ubCode is to be held to this contract through the corpus. A behaviour ubCode diverges from
deliberately is a row of its `design/divergence-register.md`, and a reading-corpus case
it diverges on carries `divergent = { ubcode = "design/divergence-register.md#…" }`. **No
case carries one today.** The register is the record of what differs deliberately. The
list below says only where each subject of its rows about the file belongs in this
contract, with examples and not every row (read at ubCode `701fd102a7`):

- **reading the text** (§2) — a number or a nesting beyond what one of the two readers
  holds. A positive integer beyond 64 bits as the `format_version` is refused by both,
  under different codes; a number beyond the range of a float (`1e400`) as a need's value
  is read by this reader as an infinity where ubCode refuses the file; and a document
  nested 128 levels deep or more is refused by ubCode and read by this reader, as deep as
  its interpreter reads. All three are out of contract (§2.4), and no corpus case holds
  any of them;
- **remote sources** — their revalidation, and whether a finding shows the user name and
  the password of a source's URL (how a file is obtained and what a message says: out of
  scope, §1.4 and §11);
- **what the export carries** — such as the `created` stamp, the dead-link flags, a link
  target written twice with different conditions, a `number` written `1.0` beside a schema
  default of `1`, and a link type's back links on a need's parts when the export leaves
  that key out (the writer, a later slice);
- **what an import makes of a record** — such as `:id_prefix:` at resolution, the type a
  value is converted to, a condition on an imported need's `parent_needs`, content parsed
  in its `doctype`, and the winner of a duplicate id (the ingest layer, §11);
- **the drafts** of the next format — each has a document of its own (for `"2a2"`,
  [`v2a2-draft.md`](v2a2-draft.md)), and none of their rows is about this contract.

Where a reader of ubCode's differs from a document-layer rule and no row registers it, the
corpus case is the specification, and ubCode's runner for that reader names the case in a
list of its own until ubCode follows. One reader does today: `ubc diff` refuses a version
whose `needs_schema` is absent, is not an object or has no `properties` object, which
this contract reads (§5, §7.1).

## 13. For consumers

sphinx-needs' two readers of a needs.json read it through this package — `needimport` (a
directive's file or URL) and `needs_external_needs` (each configured source) — and report each
refusal as one warning that refuses that source (`needs.needimport`,
`needs.external_needs`) and each finding as a warning naming the source and the path. What
it then does with each record is its own (§11). `sphinx_needs.exchange`, where 9.0.0
shipped this reader, is a deprecated alias of this package until sphinx-needs 10.0.
The `needs` builder's `needs_file` (`NeedsList.load_json`) and `check_needs_file` still read the file with `json.load`; they move with the writer, a later slice.

## 14. The grammar of a need id — `need_id`

An id may name a **namespace** before a **local id**, separated by `::`: `nc::m2::REQ_1`
is the local id `REQ_1` in the namespace `nc::m2`. This section is the one statement of
how an id splits; the module `ub_needs_exchange.need_id` is its Python half and the only
module of the package that knows the separator, and the corpus
[`tests/fixtures/need_id_conformance.toml`](../tests/fixtures/need_id_conformance.toml) —
held canonically here, which ubCode vendors like the reading corpus — is its
executable half, run by `tests/test_need_id_conformance.py` (`::test_split`,
`::test_namespace`, `::test_join`, `::test_prefix`, and the laws below). Corpus names in
this section are cases of that file.

1. **The separator** is the two ASCII characters `::`. Nothing else separates: not a
   single `:`, not a `.`, not a fullwidth colon.
   Enforced by: corpus: `split-a-single-colon`, `split-a-dot-is-not-a-separator`,
   `split-a-fullwidth-colon-pair-is-not-a-separator`;
   `tests/test_need_id_fence.py::test_no_other_module_spells_the_separator`.
2. **A segment** is one or more characters, each an ASCII letter (`A`–`Z`, `a`–`z`), an
   ASCII digit (`0`–`9`), `_` or `-`, in any position — a digit first, or `_` or `-` alone,
   included. Segments are case-sensitive: `NC` and `nc` are different namespaces. Nothing
   else is a segment: not a non-ASCII letter or digit, not a space, not a `.`, not a
   control character. (`is_segment`.)
   Enforced by: corpus: `split-a-digit-first-segment`, `split-an-underscore-only-segment`,
   `split-a-hyphen-only-segment`, `split-an-upper-case-namespace`,
   `split-a-lower-case-namespace`, `split-a-segment-of-a-non-ascii-letter`,
   `split-a-segment-of-a-non-ascii-digit`, `split-a-segment-of-the-kelvin-sign`,
   `split-a-segment-ending-in-a-line-feed`, `split-a-segment-holding-a-nul`,
   `split-a-segment-holding-a-caret`, `split-a-segment-holding-a-slash`,
   `namespace-a-backtick`.
3. **A namespace** is a sequence of zero or more segments; as text, the segments joined by
   `::`, and the empty namespace is the empty text. Its text is parsed by cutting it at
   every `::`; every piece must be a segment, and the empty text is the empty namespace
   (`parse_namespace`, `format_namespace`).
   Enforced by: corpus: every `namespace-` case.
4. **Splitting an id** (`split_id`). Find the LAST occurrence of `::` in the id. None: the
   id is plain — the empty namespace, and the id is its own local id. Otherwise let
   `head` be the text before that occurrence and `local` the text after it. The id is
   **namespaced** if and only if `local` is not empty and `head`, cut at every `::` from
   the left, gives only segments; its namespace is those segments, its local id `local`.
   The local id is otherwise unrestricted: it may hold `.`, `[`, a space, a single `:`,
   any character — though, being what follows the LAST `::`, it never holds `::` and
   never starts with `:`. A run of colons is read by the same rule: `a:::b` has its last
   `::` at offset 2, so `head` is `a:` and the id does not split cleanly.
   Enforced by: corpus: `split-one-segment`, `split-two-segments`,
   `split-eight-segments`, `split-a-local-id-holding-a-dot`,
   `split-a-local-id-holding-a-single-colon`, `split-a-2000-character-id`,
   `split-three-colons-between-segments`; the cut from the left:
   `split-five-colons-between-segments`, `split-three-colons-then-a-namespace`.
5. **An id that does not split cleanly** — it holds `::` and is not namespaced — is a
   plain id: the empty namespace, and the whole id as its local id. It has a **problem**
   (`id_problem`), exactly one of these classes, the first that applies in this order:

   | class | when |
   |---|---|
   | `empty_local` | nothing follows the last `::` |
   | `empty_segment` | `head` is empty, or has an empty piece |
   | `segment_character` | a piece of `head` holds a character that is not in a segment |

   The order is by class, not by piece: `a.b::::c` (a bad first piece, an empty second
   one) is `empty_segment`.
   Enforced by: corpus: every `split-` case with a `problem`, among them
   `split-empty-local-wins-over-segment-character`,
   `split-empty-segment-wins-over-an-earlier-bad-character`.
6. **Splitting never fails**, whatever the text: the empty text is a plain id, and no
   text raises. An id is never refused for not splitting cleanly; what that costs, if
   anything, is the consumer's (9.).
   Enforced by: corpus: `split-the-empty-text`;
   `test_need_id_conformance.py::test_join_undoes_split` (every text of the corpus),
   `test_need_id.py::test_splitting_never_raises`.
7. **Joining** (`join_id`) is the inverse of splitting. The empty namespace gives the local
   id unchanged, whatever it holds. A non-empty namespace needs every segment to be a
   segment, and a local id that is not empty, holds no `::` and does not start with `:`;
   otherwise it is refused (`ValueError`). Two laws hold: `join_id(*split_id(x)) == x` for
   every text `x`; and `split_id(join_id(ns, local)) == (ns, local)` wherever `join_id`
   accepts a non-empty `ns`, and for the empty namespace wherever `local` itself splits to
   the empty namespace (`join_id((), "nc::X")` is `nc::X`, which splits to `nc` and `X`).
   Enforced by: corpus: every `join-` case;
   `test_need_id_conformance.py::test_join_undoes_split`, `…::test_split_undoes_join`,
   `…::test_join_refuses_what_would_not_split_back`.
8. **An id, not a link target.** A link target is not an id. A consumer first strips the
   target's `[condition]`, then splits the rest at its FIRST `.` into an id and a part,
   and only then splits that id's namespace at its LAST `::`, as above **(not pinned
   here: this package parses no link)**.
9. **The package splits nothing on its own.** A reader hands out a record's `id` as
   written — its key (§6.2), `::` and all — and no record, finding or path of §1–§13
   depends on this section. Whether and how a project reads a namespace out of an id is
   the consumer's.
   Enforced by: `test_reader.py::test_an_id_holding_the_separator_is_read_as_written`
   (`nc::REQ_1`, which splits cleanly, and three ids that do not).
10. **The prefix of a namespace** (`namespace_prefix`) is the text that, put before an id,
    joins the id to the namespace: the namespace's text followed by `::` (`SUP::`,
    `sup::m2::`), and the empty text for the empty namespace. Every segment must be a
    segment, as for joining (7.); otherwise it is refused (`ValueError`). It never looks
    at an id. Two laws hold, for every namespace `ns` it accepts and every text `x`, with
    `(xns, xlocal) = split_id(x)`: where `join_id(ns + xns, xlocal)` is accepted, it
    equals `namespace_prefix(ns) + x` — `SUP::` before `nc::REQ_1` is `SUP::nc::REQ_1`, in
    the namespace `SUP::nc`; and where it is refused (only under a non-empty namespace,
    and then exactly when `x` is empty, starts with `:`, or holds `::` and does not split
    cleanly), `namespace_prefix(ns) + x` is a plain id (5.), outside the namespace —
    `SUP::a::::b`, `SUP:::X`, `SUP::`. The package decides nothing about an id left
    outside: whether it is accepted, warned about or refused is the consumer's (9.).
    Enforced by: corpus: every `prefix-` case, among them `prefix-a-namespaced-id`,
    `prefix-an-id-with-an-empty-segment`, `prefix-an-id-starting-with-a-colon`,
    `prefix-the-empty-id`; `test_need_id_conformance.py::test_prefix`,
    `…::test_the_prefix_joins_what_join_accepts` (both laws, every text and namespace of
    the corpus), `…::test_the_prefix_refuses_exactly_what_join_refuses`;
    `test_need_id.py::test_the_prefix_laws_over_every_short_text` (both laws, and when
    joining is refused, over every text of five characters up to a length of eight).

| id | namespace | local id | problem |
|---|---|---|---|
| `REQ_1` | — | `REQ_1` | — |
| `nc::REQ_1` | `nc` | `REQ_1` | — |
| `nc::m2::REQ_1` | `nc`, `m2` | `REQ_1` | — |
| `2024::REQ_5` | `2024` | `REQ_5` | — |
| `nc::` | — | `nc::` | `empty_local` |
| `::X` | — | `::X` | `empty_segment` |
| `a::::b` | — | `a::::b` | `empty_segment` |
| `a:::b` | — | `a:::b` | `segment_character` |
| `std::vector<int>::size` | — | `std::vector<int>::size` | `segment_character` |
