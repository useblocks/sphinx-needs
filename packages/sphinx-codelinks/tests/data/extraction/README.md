# Declarative extraction-test fixtures

Marker extraction (comment → one-line need / need-id-reference / multi-line need /
Doxygen block / function definition) is tested declaratively: each case is a **fixture** (the input) plus a **snapshot**
(the captured expected output). This keeps the inputs language-agnostic and the
expected output reviewable, and lets us cover the whole language matrix without a
bespoke test function per case. The Doxygen plan (the needs a project's Doxygen
comments yield) is tested the same way, from `doxygen_mint.yaml`, whose cases are
projects rather than files ([below](#the-doxygen-plan-doxygen_mintyaml)).

## Shared with ubCode

The YAML files of this directory that ubCode's `sync_codelinks_expected.py`
names in `SHARED_FIXTURES` are copied byte for byte into ubCode
(`rust/ubc_codelinks/tests/fixtures/extraction/`), and ubCode takes their
snapshots in `tests/__snapshots__/test_extraction_fixtures/` as the expected
output of its parity test: an extraction case's two, and a `doxygen_mint.yaml`
case's one plan. A change to a case or a snapshot is therefore a
contract change, which the ubCode side re-syncs. useblocks/ubcode#3014 points
that tooling at this repository; ubCode's harness writes the production shape
below itself and compares it with these snapshots as parsed JSON.

## Fixture format

Each `*.yaml` file in this directory is a map of `case_name → case`:

```yaml
default_oneliner_cpp:
  lang: cpp                 # cpp | c | cpp_header | python | csharp | rust | yaml | go | jsonc | bash | powershell | typescript | tsx | js | vhdl | swift
  config: default          # "default", or an inline config block (see below)
  source: |
    // @My Title, IMPL_1, impl, [REQ_1]
    void f() {}

custom_brackets_c:
  lang: c
  config:
    start_sequence: "[["
    end_sequence: "]]"
    field_split_char: ","
    needs_fields:
      - {name: title, type: str}
      - {name: id, type: str}
      - {name: type, type: str, default: impl}
      - {name: links, type: "list[str]", default: []}
    need_id_markers: ["@need-ids:"]   # optional; default ["@need-ids:"]
  source: |
    /* [[A Title, ID_1, impl, [REQ_1]]] */
```

- `config: default` uses the built-in `OneLineCommentStyle` default
  (`@` / newline / `,` with fields `title, id, type(default "impl"), links(list)`).
- Field `type` is `str` or `list[str]`.
- `config.multiline_needs` (optional): the multi-line need markers and markups,
  `{start_sequence, end_sequence, default_markup, markups}` (defaults `@need`,
  `@endneed`, `rst`, `{rst: ".rst", md: ".md"}`).
- `config.doxygen_needs` (optional): the `[analyse.doxygen_needs]` table as
  `ubproject.toml` writes it (`convert_doxygen_needs_config`); only its
  `trace_commands` (a string `"x"`, or `{command, link}`) and its `implementation`
  table matter to the extraction: with `implementation` set, the function definitions
  of the files `implementation.files` matches are recorded (`code-definition`, below).
  Without it the table's defaults apply: no trace command, no definition.
- `extract` (optional): which extractors to run — a subset of
  `[oneline, need_refs, multiline, doxygen]` (default: the first three; `doxygen`, the
  Doxygen pass of `get_doxygen_needs`, runs only when listed). `[doxygen_mint]` marks a
  case of the Doxygen plan, which only `doxygen_mint.yaml` holds and which the
  extraction test does not run. Narrow it to keep a case
  focused: a need-reference case sets `extract: [need_refs]` so the `@`-prefixed
  `@need-ids:` marker isn't also parsed as a one-line need. In a `doxygen` case a
  reference marker leaves a block's body only when `need_refs` is listed too, as
  `get_need_id_refs` decides in a project; the one-line parser, when listed, skips every
  comment of a Doxygen run and every region marker (a plain comment holding `@{` or `@}`
  alone).
- `engine` (optional): `treesitter` (default) sees every comment; `libclang`
  evaluates the preprocessor and excludes markers in inactive `#if`/`#ifdef`
  branches. libclang cases are skipped when the `clang` bindings are unavailable.
  Under `libclang` the Doxygen pass still reads the tree-sitter parse of the file as
  written and attaches through it (so a `doxygen-block` carries its `scope` where the
  markers carry none), but reads a run only when libclang kept a comment starting at the
  run's first comment's row and character column, and counts a region marker in the
  group regions only when libclang kept it; the multi-line rows claimed in a libclang
  comment, and the one-line parser's skip, cross between the two by the same start (the
  `cpp_libclang_*` cases of `doxygen_needs.yaml`).
- `line_endings` (optional): `lf` (default), `crlf` or `cr`. The `source` is
  written with that line ending, and the case is also run with LF endings and
  must produce the same output.
- `defines` (optional, libclang only): preprocessor defines, e.g.
  `["VARIANT_A=1", "PROTOCOL_VERSION=3"]`.
- `target` (optional, libclang only): the `[preprocessor] target` setting, the triple a
  file is read for when its build names none (`preproc_target.yaml`).
- `truth` (optional): for each marker id, the entity the marker belongs to by
  compiler ground truth or by an attachment rule — `{id, outcome, node_kind?,
  entity_kind, qualified_name, start, mechanism?, compiler}`. The extraction harness ignores it;
  `tests/test_entity_truth.py` compares every marker's `scope` with it.
  `entities.yaml` holds the cases that carry it and documents each key and how the
  truth was measured.

## Snapshots: the production shape

Each case has two snapshots under `tests/__snapshots__/test_extraction_fixtures/`,
one per output production produces:

- **marked content** (`…].json`): `SourceAnalyse.dump_marked_content`'s
  payload — the flat list `all_marked_content` holds, sorted by
  `(filepath, source_map.start.row, source_map.start.column, kind)`, one
  `Metadata.to_dict()` (`analyse/models.py`) per entry.
- **warnings** (`…][warnings].json`): the `AnalyseWarning.__dict__` records of
  `SourceAnalyse.warnings`. Production reports them apart from the
  marked content (the `src-trace` directive as `codelinks.oneline` build
  warnings, `codelinks analyse` through `logger.warning`), so they are a
  separate snapshot.

Three deviations from production output, all deliberate:

- `filepath` and `file_path` are relative to the test's `tmp_path` and
  `/`-separated (`_relative_filepath`, `Path.as_posix()`); production writes an
  absolute path, which differs per run and per machine.
- `tagged_scope_type`, the last key of every marked-content entry, is
  test-only: the associated node's tree-sitter kind (e.g.
  `"function_definition"`) or `null`, so a wrong scope cannot pass on matching
  text, and one construct can be compared across languages.
- The warnings are sorted by `(file_path, lineno, type, sub_type, msg)`:
  production reports them in tree-sitter capture order, which differs between
  two runs of the same input.

A need and a need-id-reference entry (shown together for brevity, not the
output of one case):

```json
[
  {
    "filepath": "case.cpp",
    "remote_url": null,
    "source_map": {"start": {"row": 0, "column": 4}, "end": {"row": 0, "column": 35}},
    "tagged_scope": "void f() {}",
    "scope": {"kind": "function_definition", "start": 2, "end": 2, "language": "cpp", "entity_kind": "function", "qualified_name": "f", "semantic": [{"kind": "function", "name": "f"}], "mechanism": "leading"},
    "need": {"title": "My Title", "id": "IMPL_1", "type": "impl", "links": ["REQ_1"]},
    "type": "need",
    "tagged_scope_type": "function_definition"
  },
  {
    "filepath": "case.cpp",
    "remote_url": null,
    "source_map": {"start": {"row": 0, "column": 14}, "end": {"row": 0, "column": 33}},
    "tagged_scope": "void f() {}",
    "scope": {"kind": "function_definition", "start": 2, "end": 2, "language": "cpp", "entity_kind": "function", "qualified_name": "f", "semantic": [{"kind": "function", "name": "f"}], "mechanism": "leading"},
    "need_ids": ["REQ_1", "REQ_2", "REQ_3"],
    "marker": "@need-ids:",
    "type": "need-id-refs",
    "tagged_scope_type": "function_definition"
  }
]
```

and a `warnings` snapshot, for a case that emits one:

```json
[
  {"file_path": "case.cpp", "lineno": 1, "msg": "5 given fields, maximum is 4", "type": "need", "sub_type": "too_many_fields"}
]
```

The fields of a marked-content entry, as `Metadata.to_dict()` writes them:

- `remote_url` — always `null`: the harness sets `git_remote_url` and
  `git_commit_rev` to `None` before `run()`.
- `source_map` — `{"start": {"row", "column"}, "end": {"row", "column"}}`,
  0-indexed; a column counts the characters before it on its line. A one-line
  need starts at its title. A reference spans the trimmed text after its marker, up
  to the next marker on the line (a closing `*/` left out), whatever ids that text
  holds: it starts at a `(description)` or a `{Type}` before the first id, and ends
  after one that follows the last.
- `tagged_scope` — the full text of the declaration `find_associated_scope`
  associates with the marker, or `null`.
- `scope` (a need and a reference; a multi-line need carries it as `source.scope`) —
  that declaration, named, or `null` exactly when `tagged_scope` is: `kind` (its
  tree-sitter kind), `start` and `end` (its 1-based first and last lines),
  `language` (the file's language, by its name, as editors' language identifiers
  spell it; the comment type gives the family and the grammar, the suffix picks `c`
  among C and C++ and `javascript` among the `ts` type's files, and the comment type
  alone names any other suffix: `c` for a `.c` file, `cpp` for any other C or C++
  file, a `.h` and a `.C` included; `csharp`; `javascript` for `.js`, `.jsx`, `.mjs`
  and `.cjs` in any case, `typescript` for the rest of the `ts` comment type, `.tsx`
  included; else the comment type — `python`, `rust`, `go`, `yaml`, `jsonc`, `bash`,
  `powershell`, `vhdl`, `swift`;
  so `lang: csharp` records `csharp`, `typescript` and `tsx` record `typescript`, and
  `js` records `javascript`), `entity_kind` (`function`, `method`, `class`,
  `namespace`, …, `key` or `item` in a data file; `null` if it cannot be named),
  `qualified_name` (the name within the file, qualified by its containers —
  `ns::Widget::draw`, `Shape.area`, `<Widget as Shape>::area`; `null` if it has
  none, and always in a data file), `semantic` (that name's parts, outermost first
  and the entity last, each `{kind, name}` plus `trait` on a Rust trait impl's
  `impl`; `null` exactly when `qualified_name` is) and `mechanism` (`doc_comment`,
  `leading`, `trailing` or `enclosing`: how the marker was attached; `definition` on a
  `code-definition`, which no comment attached).
  `analyse/entity.py` is the naming; its `render_semantic` joins the parts by the
  `language`'s rule, and `tests/test_entity_truth.py` asserts, for every scope of
  every case, that the join is `qualified_name`. Kinds describe, names identify:
  two parts lists name the same entity when their name chains (`name_chain`: every
  key but `kind`, and in Python a `<locals>` link where the rendering writes one)
  are equal, whatever their kinds; the `rule_name_chain_*` cases of `entities.yaml`
  pin a method defined in its class and out of line (equal chains, different
  kinds), two trait impls' methods (chains that differ by `trait`), a nested class's
  method and a function in a method (chains that differ by `<locals>`), and impls in
  in-file modules (whose chains start with the module's, as a free function's do).
- `type` — `"need"`, `"need-id-refs"`, `"multiline-need"`, `"doxygen-block"` or
  `"code-definition"`; a need's own `type` (e.g. `"impl"`) is inside `need`.
- the payload — `need` (the `OneLineNeed.need` dict as is), `need_ids` and
  `marker` (one record for all the ids of a marker, not one per id, read by the
  ID-list grammar of `analyse/id_list.py`, ubCode's `markers::id_list`), or a
  multi-line need's `need`, `markup` and `source` (below).

A multi-line need (`"type": "multiline-need"`, the cases of `multiline_needs.yaml`)
carries `need` (`type`, `title`, the options in the order written as directive
strings, `content`, `doctype`), `markup` (the resolved tag) and `source`: here
always `project` `""`, `path` `case.<ext>` with `root` `"src_dir"` and `commit` `null`, the
`start`/`end`/`content_start` positions (1-based `line`, 0-based character
`col`; `content_start` `null` without a body), `option_lines` and `scope`
(the object above, or `null`). Its refusals and notes are warning records
with `type` `"multiline-need"` and a `multiline_need_*` `sub_type`.

A Doxygen block (`"type": "doxygen-block"`, the cases of `doxygen_needs.yaml`) is a
block that documents an entity, the file or a group, and carries no `tagged_scope`
(a need per documented entity would otherwise carry every entity's whole text). Its
keys, in this order:

```json
{
  "filepath": "case.h",
  "remote_url": null,
  "source_map": {"start": {"row": 10, "column": 3}, "end": {"row": 17, "column": 40}},
  "block": "entity",
  "title": "De-energise both coil channels within 10 ms of the open command",
  "title_from": "brief",
  "body": "Both channels are written in the same call, …",
  "declaration": "uint32_t bms_contactor_open(uint32_t now_ms);",
  "signature": "(uint32_t)",
  "definition": false,
  "linkage": "external",
  "need_id": null,
  "traces": [{"command": "satisfies", "ids": ["SWREQ_CONTACTOR_DEENERGISE"], "row": 17}],
  "ingroup": [],
  "group": null,
  "region_group": null,
  "scope": {"kind": "declaration", "start": 20, "end": 20, "language": "cpp", "entity_kind": "function", "qualified_name": "bms_contactor_open", "semantic": [{"kind": "function", "name": "bms_contactor_open"}], "mechanism": "doc_comment"},
  "type": "doxygen-block",
  "tagged_scope_type": "declaration"
}
```

- `source_map` — 0-based: the block's first line (after the comment's prefix and what
  a Doxygen block strips beyond it: a member comment's `<`, a docstring's `!`, a `##`
  run's second `#`) to one past the last character of its last line that holds one;
  for blocks merged on one entity, from the earlier's first line to the later's last. A
  comment holding two or more section commands (`@file`, a group command, a structural
  command) is one block per section, each starting at its command (the first at the
  comment's first line), so it is one record per section that yields one.
- `block` — `entity`, `file` or `group`; a file or group block has `scope`,
  `declaration`, `signature` and `linkage` `null` and `definition` `false`.
- `title` (plain text, never markup) and `title_from` — `group`, `brief`,
  `sentence` or `name`; `body` — the rest as reStructuredText, `""` when nothing is left;
  a documented struct's, union's, class's or enum's body ends with its documented members
  under `.. rubric:: Members` (`Enumerators` when the documented parent is an enum,
  `u5_…`), one item per member block (the `z1_…` cases); a member of an anonymous struct
  or union is listed in the nearest documented record around it, its head the path of
  the named fields it lies in (`b.ISR`, `w7_…`), a trailing `///<` or `//!<` comment
  takes the comments of the same marker standing alone on the rows right below it
  (`w5_…`), and a member comment on its parent's head row documents the member before
  it there, never the parent (`u1_…`).
- `declaration` (the entity's declaration on one line, the comments inside it left out,
  a VHDL entity's up to its first `is`; `null` past 500 characters), `signature` (a C or
  C++ function's normalised parameter types; a C# member's parameter modifiers and types,
  `(ref Frame, int)`; else `null`), `definition` (whether the entity's node has a body,
  or is a C or C++ function defaulted or deleted outside any class body) and `linkage`
  (`external` or `internal` in C and C++, else `null`).
- `need_id`, `traces` (each trace command that names an ID: `command` as configured,
  `ids`, 0-based `row`; a list ends before a word starting with `@` or `\`, `w10_…`, and
  a bracketed one at its first `]`, the rest of the row text that starts a paragraph of
  the `body`, never the title, `u7_…`, `t4_…`; an entity documented in separate `#if`
  branches (each in a branch the other is not in: sibling branches, or branches of two
  conditionals, `t3_…`) lists the first one's traces, then each later one's and its
  members', `w6_…`, but an entity without a qualified name is never one with another,
  `u2_…`; the branches are read from the directive lines a comment-aware lexer
  finds, never in a comment or a literal, `u3_…`), `ingroup` (every `@ingroup`'s names,
  repeats kept, the later branches' after the first's), `group`
  (`{command, name, title}` of a group block's first group command, else `null`) and
  `region_group` (the group of the innermost module region the block stands in, on every
  record kind: the `@{ … @}` regions run over the file's blocks, whatever each yields,
  and its region markers, in source order; a member region (`@name`) is passed over, a
  block's own `@{` does not hold it, and outside every module region it is `null`).
- `scope` — the documented entity, the object above (where `tests/test_entity_truth.py`
  finds it), `null` for a file or group block; `tagged_scope_type` is its `kind`. Under
  `engine: libclang` too: the entity comes from the tree-sitter parse of the file as
  written, every arm of it. In C and C++ a data entity the marker layer has no entity for
  is documented too: a macro (`kind` `preproc_def` or `preproc_function_def`,
  `entity_kind` `macro`, named by its name alone, `end` its last line holding a
  character), a typedef or alias (`typedef`, or the `struct`, `union`, `class` or `enum`
  a typedef with a body names), a variable (`variable`), a type nested in a class; its
  `declaration` writes braced bodies `{ ... }` (a function-like macro's stops after its
  parameters, an object-like macro's before a `//` comment in its value), its `signature`
  is `null`. A data member's or enumerator's block is no record: its parent's lists it,
  its trace commands joining the parent's `traces`. A `///<` or `//!<` in a macro's value
  is no comment to the parser: it warns `doxygen_unattached` (`w9_…`).
- Code the parser cannot digest: when a C or C++ file's parse holds an error, or the
  file holds decorator macros (read from its code tokens as the tree parsed them: between
  `class`, `struct` or `union` and the name, a macro line before a `class`, or before a
  member in a class body; `w1_…`, `u4_…`, `t2_decorators_in_a_class_body`), the file has
  a recovery copy: each conditional group touching an error read by one arm (never an
  `#if 0` beside another, always the first `#if 1`, else the longest; the `z2_…` cases),
  the decorators and the insides of function bodies blanked in place. Of a block's two
  readings, the copy's is taken where they document different things and the copy's is
  sound: its node holds no `ERROR` node and the copy's tree nests it in as many brace
  scopes as the copy's text has `{` open there (`t2_…`); else the file's reading stays
  where its node, and a member's parent, hold no error, and any other is read in the copy
  when the copy reads it better (an entity or member beats nothing, one holding no error
  beats one holding an error; the `w2_…` cases). Where the readings differ and neither is
  sound, the file's stays and warns `doxygen_doubtful`. The definitions are taken
  likewise, one per place one starts (`doxygen_mint.yaml`'s `t1_…`); every position stays
  the file's.

A function definition (`"type": "code-definition"`, the `cpp_definitions` to
`cpp_libclang_definitions_*` cases of `doxygen_needs.yaml`) is a C or C++
`function_definition` node with a `body`, or defaulted or deleted outside any class body
(`X::~X() = default;`), that the entity layer names as a `function`,
`method`, `constructor`, `destructor` or `operator` with a qualified name (named as a
marker's scope is, by the whole file: namespaces the file's own macros open included),
in source order. It is recorded only with `implementation` configured, for each file
`implementation.files` matches (by its path relative to `src_dir`, as a
`source_discover.include` pattern matches), whether or not a comment documents it and
whether or not the file has comments; every arm of every conditional, under
`engine: libclang` too. A `= default` or `= delete` function in a class body is the
class's declaration, and none. Its keys, in this order:

```json
{
  "filepath": "case.c",
  "remote_url": null,
  "source_map": {"start": {"row": 7, "column": 0}, "end": {"row": 11, "column": 1}},
  "signature": "(uint32_t)",
  "linkage": "external",
  "declaration": "uint32_t bms_contactor_open(uint32_t now_ms)",
  "scope": {"kind": "function_definition", "start": 8, "end": 12, "language": "c", "entity_kind": "function", "qualified_name": "bms_contactor_open", "semantic": [{"kind": "function", "name": "bms_contactor_open"}], "mechanism": "definition"},
  "type": "code-definition",
  "tagged_scope_type": "function_definition"
}
```

- `source_map` — the node's: its first character to one past its last (0-based rows,
  columns in characters), from the node itself even when a `template_declaration` holds
  it.
- `signature`, `linkage` (`external` or `internal`, never `null`) and `declaration` — as
  a Doxygen block's (the declaration starts at a `template_declaration` that holds the
  node, and ends at its body or its `field_initializer_list`).
- `scope` — the definition, `mechanism` `definition`. A block documenting the same node
  has the same `scope` but for its `mechanism`: that is how the plan finds a definition's
  own documentation.

A warning record has `file_path`, `lineno`, `msg`, `type` (the
`MarkedContentType` being parsed: `"need"` from the one-line parser,
`"multiline-need"` from the multi-line one, `"doxygen-block"` from the Doxygen pass) and
`sub_type` (the kind, e.g. `"too_many_fields"`; the Doxygen pass's are
`doxygen_unattached`, `doxygen_unsupported_block`, `doxygen_empty_trace`,
`doxygen_need_id`, `doxygen_group_name`, `doxygen_region`, `doxygen_unterminated`,
`doxygen_unparsed`, `doxygen_unclosed_list`, `doxygen_unknown_command` (a near miss
counts a swap of two adjacent characters as one edit, `u6_…`), `doxygen_oneline_ignored`,
only in a case whose `extract` lists `oneline`, and `doxygen_doubtful`).
No `SourceComment` or tree-sitter node object is snapshotted: production's
`to_dict()` drops the comment and writes the scope as its text and its `scope` object.

Two entries on one row are listed in source order, so a case may put two
on a row (#2150). Entries starting at the same position are possible only
with overlapping markers (not refused today), or when a reference or a multi-line need
starts a Doxygen block's first line; they are listed by the rank of their `type`:
references (0), then one-line needs (1), then multi-line needs (2), then Doxygen blocks
(3), then definitions (4); two references from one comment keep the marker order of the
configuration.

## The Doxygen plan: `doxygen_mint.yaml`

A case of `doxygen_mint.yaml` is a project, not a file, and its snapshot is the plan of
the project's Doxygen needs (section 5 of the design both tools are built from, ubCode's
`rust/ubc_codelinks/design/doxygen-needs.md`). Every case of the file, and no case of
another file, has `extract: [doxygen_mint]`, and a case has these keys:

```yaml
header_source_pair:
  lang: cpp                 # the comment type, as LANG_MAP names it: cpp | csharp | python | vhdl
  config:
    needs_types: {dd: DD_, unit: UNIT_, swgroup: GRP_}   # each declared need type -> its prefix
    needs_fields: {asil: null}   # optional: each declared need field -> its schema type (null: none)
    doxygen_needs:          # the [analyse.doxygen_needs] table, as ubproject.toml writes it
      type: dd
      implementation: {type: unit, link: implements}
  extract: [doxygen_mint]
  files:                    # the universe: path relative to src_dir -> the file's text
    include/api.h: |
      /** @brief Opens. */
      void open(void);
    src/api.c: |
      void open(void) {}
```

How a case is read (`_mint` in `tests/test_extraction_fixtures.py`):

1. There is no `source`. Each entry of `files` is written, as exact bytes, at its path
   below the case's root, which is `src_dir`.
2. Every one of those files, and nothing else (no discovery), is analysed together as
   the project's universe: the comment type `lang` names (`LANG_MAP`'s comment type; a
   `cpp` case's files are C or C++ whatever their extension, a `.c` file's scope language
   `c`), the tree-sitter engine, `get_doxygen_needs` on with `config.doxygen_needs`,
   and every other extractor off (no one-line needs, no references, no multi-line needs).
3. The plan is made of the records the analysis gives (each file's `doxygen-block` and
   `code-definition` records, by its path relative to `src_dir`, `/`-separated; every file
   of `files` is a file of the universe, one without a record too), the table,
   and `config.needs_types` as the need types' prefixes: a type it does not list fills
   `{prefix}` with nothing. The plan holds every need of every type the table names, and
   every link type, declared or not (not creating those needs, and dropping those links,
   is the needs' creation's); but a membership or implementation link to a planned need
   whose type `config.needs_types` does not list is left out, since that need is not
   created. A comment whose first matching rule has `skip: true` is, for the plan, a
   plain comment: no need, no documented declaration, no documentation of a definition.
   A rule selects by file (`files`, `.gitignore` lines), by kind (`kinds`; only a rule
   naming `group` selects a group's need, only one naming `implementation` an
   implementation need) and by group (`groups`: a member of a listed group, nested groups
   included; for an implementation need, a declaration it implements); a group a rule
   skips makes no need, and the membership links to it are left out; an implementation
   need a rule skips is not made, and the definition's comment makes no need either.
   `config.needs_fields` is the needs configuration's declared fields: a `fields` key
   reaches a need when it is `status` or `tags`, or a field listed there with `null` or
   `string` (the `v1_…` cases).
4. The universe is analysed and planned once more with its files in the reverse order,
   and the two plans must be equal: neither the order files are discovered in nor the
   order records reach the plan changes it.
5. The snapshot is the plan, one JSON object per case
   (`tests/__snapshots__/test_extraction_fixtures/test_doxygen_mint_fixture[doxygen_mint-<case>].json`;
   there is no warnings snapshot: the extraction's warnings are `doxygen_needs.yaml`'s):

```json
{
  "needs": [
    {
      "id": "UNIT_OPEN",
      "type": "unit",
      "title": "open",
      "content": ".. code-block:: c\n\n   void open(void)",
      "links": {"implements": ["DD_OPEN"]},
      "tags": ["function", "definition", "implementation"],
      "origin": "implementation",
      "site": {"path": "src/api.c", "row": 0, "column": 0},
      "entity": {"kind": "function_definition", "start": 1, "end": 1, "language": "c", "entity_kind": "function", "qualified_name": "open", "semantic": [{"kind": "function", "name": "open"}], "mechanism": "definition"}
    }
  ],
  "findings": [
    {"code": "doxygen_duplicate_id", "path": "api.h", "row": 0, "msg": "Doxygen need ID 'DD_RESET' is derived for 2 entities (api.h:1, api.h:3); this one is not created, and the implementation and membership links to it are dropped; give each one '@need_id'"}
  ]
}
```

- `needs` — each need the plan creates, sorted by `site` path (code-point order), row and
  column, then `origin` in the order `group`, `doxygen`, `implementation`. A need the plan
  does not create (a derived ID another need holds too) is not listed; its finding is.
- `id`, `type`, `title` (plain text) and `content` (reStructuredText, `""` when there is
  none; every planned need's doctype is `.rst`).
- `links` — each link type, in code-point order, mapped to the IDs it links to, each once,
  in the order they first appear: implementation links, then trace commands in source
  order (a group's from all its blocks, in universe order), then membership, then the
  `scope_link` to the nearest documented class around the entity (the `t5_…` cases); a link type
  with no ID is left out, and a membership or implementation link to a need that is not
  created (one the plan does not create, or one of a type `config.needs_types` does not
  list), or to a group a rule skips, is left out.
- `tags` — what the need is: its kind (an entity's `entity_kind`, `file`, `group`), then
  for a `function`, `method`, `constructor`, `destructor` or `operator` `definition` when
  its entity has a body, else `declaration`, and for an implementation need its
  definition's kind, `definition` and `implementation`; `[]` with `tags: false`; then the
  tags of its `fields` tables' `tags` value (split at `,` and `;`, blanks around each
  part removed, empty parts left out), each tag once.
- `fields` — only when the need has one: each field its `fields` tables give it (the
  table's own, `groups`' or `implementation`'s, then the first matching rule's over it
  key by key), but `tags` and each key that does not reach the needs, in code-point order
  of the names.
- `origin` — `group`, `doxygen` (an entity's or a file's documentation) or
  `implementation`.
- `site` — where the need is created: an entity or file need at its block's first line, a
  group need at its first defining block's, an implementation need at its definition's;
  `path` relative to `src_dir`, `row` 0-based, `column` 0-based in characters.
- `entity` — the entity the need documents or implements, a record's `scope` object as
  above: an entity need's block's; an implementation need's documenting block's
  (`mechanism` `doc_comment`) when its definition has one, else its definition's
  (`definition`); `null` for a group or file need.
- `findings` — sorted by `path`, `row`, `code`, then `msg`: `doxygen_duplicate_group` at a
  second `@defgroup` of a name, `doxygen_duplicate_id` at each derived need whose ID
  another need holds after the ladder (`row` 0-based; a line in `msg` 1-based; the message
  lists the first five sites and counts the rest), `doxygen_glob_unmatched` for each
  `rules[].files` or `implementation.files` that selects no file of the universe, and
  `doxygen_group_unmatched` for each name of a rule's `groups` that no block of the
  universe defines or names in an `@ingroup`, findings about the configuration: `path`
  `""`, `row` 0.

## Portability

One committed snapshot holds on Linux, macOS and Windows:

- The root `.gitattributes` checks this directory and `tests/__snapshots__/`
  out with LF on every platform, because ubCode copies their bytes.
- The harness writes each case's `source` (and a libclang case's
  `compile_commands.json`) as exact bytes (`_write_exact`): `Path.write_text`
  would turn every `\n` into `\r\n` on Windows. The `line_endings.yaml` cases
  pin that CRLF and a lone CR extract as LF does.
- Paths are `/`-separated (see above).

A value that still differed per platform would fail the Windows CI cell.

## Running / updating

```bash
# run the declarative extraction tests
python -m pytest tests/test_extraction_fixtures.py

# review + accept snapshot changes after editing fixtures or the extractor
python -m pytest tests/test_extraction_fixtures.py --snapshot-update
```

Adding a case is just a new entry in a `*.yaml` file here, then
`--snapshot-update` to capture its two snapshots (review the diff before
committing).
