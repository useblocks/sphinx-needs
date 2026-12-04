# AGENTS.md — packages/sphinx-codelinks

The delta for this package. Everything repository-level — the workspace layout, the
commands, the lock, lint/format/type-check configuration, the release recipe, the pull
request requirements and the commit-message convention — is in the ROOT
[`AGENTS.md`](../../AGENTS.md), and this file does not repeat it. What is here is what an
agent has to know that is true of sphinx-codelinks and not of the workspace.

## Project Overview

sphinx-codelinks is a Sphinx extension that provides fast source code traceability for
sphinx-needs. It:

- **analyses source code** — scans C, C++, C#, Python, Rust, Go, TypeScript/JavaScript,
  YAML, JSON, Bash, PowerShell, VHDL and Swift files for special comment markers, with
  tree-sitter;
- **creates needs from them** — turns discovered markers into sphinx-needs items;
- **traces sources** — links documentation to exact source lines, and generates a
  syntax-highlighted HTML page per traced file with line anchors;
- **has a CLI** — `codelinks analyse`, `codelinks discover` and `codelinks write rst`,
  for use outside a Sphinx build.

It is the only member of this workspace whose `src/` imports `sphinx_needs`, and it
declares it as a **runtime** dependency with a tight floor (`sphinx-needs>=9.3.0,<10`,
which `check_workspace.py` check (4) enforces against the sibling's current version, and
`propagate_floors.py` moves at each sphinx-needs release).

## Package structure

```text
pyproject.toml          # `[project]`, `[project.urls]`, `[build-system]` and nothing else:
                        #   ruff, ty, pytest and the dependency groups are the ROOT's
.readthedocs.yaml       # this package's RTD project; every path in it is relative to the
                        #   REPOSITORY root, not to the file
README.md · LICENSE
design/                 # import-commit-map.txt: old hash -> new hash for the 2026-09 import

src/sphinx_codelinks/   # Main source code
├── __init__.py         # `__version__` (public, in `__all__`) and the Sphinx `setup()`
├── cmd.py              # CLI commands using Typer
├── config.py           # Configuration dataclasses + TypedDicts, and the TOML loader, `load_codelinks_table`
├── logger.py           # Logging utilities
├── needextend_write.py # Write RST files with Sphinx-Needs directives (`write rst`, deprecated)
├── analyse/            # Code analysis module
│   ├── analyse.py      # Main analysis orchestration
│   ├── doxygen.py      # Doxygen needs: the pass over a file's comments -- runs and their cuts, claims, a block split at its section commands, attachment (a block after code on its row placed on the entity after it, a later Python string on nothing, `doxygen_unparsed` before code the parser could not read), merge, the same entity in separate preprocessor arms read once (`conditional_arms`, from the directive lines `cpp_lexer.py` finds; `separate_arms`: each in an arm the other is not in; a nameless entity never one with another), the `@{ … @}` regions, records (a C# member's signature, a declaration without its comments), warnings (the lines that would be one-line needs, `oneline_rows`, while one-line needs are on), under `[preprocessor]` the kept-comment gate, the data entities and members of C and C++ (`data_target`: macros, typedefs, variables, a parent's members, listed by `_resolve_members`), the conditional groups (`conditional_groups`) and the recovery copy that reads each one breaking the parse by one arm and blanks the decorator macros read from the code tokens of the text the tree parsed (`misread_heads`, `member_decorators` in class bodies, `recovery_copy`, `decorator_spans`) and the insides of function bodies (`function_bodies`); placed through by `analyse.py`'s `_recovered`, per block by `_arbitrate`: the copy's reading where the two differ and the copy's is `sound` (no `ERROR` node, `tree_depth` equal to the text's `cpp_lexer.BraceDepth`), else W2's `_reading` order, and `doxygen_doubtful` where neither is sound -- a block's lines (a `*` leader with a space or a tab; a continued line comment one line per row), and a C or C++ file's function definitions (`extract_definitions`, defaulted or deleted out of class included)
│   ├── doxygen_grammar.py # Doxygen needs: what a line holds -- named and symbol commands, code spans, the command table
│   ├── doxygen_rst.py  # Doxygen needs: `parse` (one block's commands, title, body as escaped reStructuredText; a list after an item nested in it; a code line's tabs expanded), `parse_sections` (a block split at its section commands), `without_xml` (C# XML documentation written as the Doxygen commands that mean the same), `resembled_trace` (an unknown command that resembles a trace command), `members_rubric` (a documented parent's members), `without_comments` and `declaration_text`
│   ├── doxygen_plan.py # Doxygen needs: `plan`, the pure project-level step from the records to the needs to create (IDs: a destructor's `_dtor`, the ladder regrouped over every derived ID before each step, at most `MAX_PASSES` passes; types by file, kind and group, implementation needs by rules naming the kind `implementation`, titles, contents, links, tags, `fields` tables merged table then rule and kept only for the fields `usable_field` lets through, the `scope_link` to the nearest documented class by the names of the entity's `semantic` path, sites) and their findings (a glob key that selects no file among them, a rule's group name no comment knows); held to `doxygen_mint.yaml`
│   ├── pairing.py      # Which definitions a declaration pairs with (`choose`, ubCode's `pairing` rule)
│   ├── id_list.py      # The need-ID list grammar of reference markers and trace commands, and a trace list's continuation and its closing `]`
│   ├── cpp_lexer.py    # The comment-aware C/C++ lexer, a port of ubCode's `parse::active_arms` (`walk`, `directive_keyword`, `directive_end`, the conditional operand): the directive lines (`directives`), the code tokens (`code_tokens`) the Doxygen pass reads arms and misread heads from, and the lexical brace depth (`BraceDepth`) the recovery copy's readings are judged by; held to ubCode's cases in `tests/test_cpp_lexer.py`
│   ├── entity.py       # What a marker is attached to: entity kinds, trivia, wrappers, `describe_entity`, `semantic` and `render_semantic`
│   ├── models.py       # dataclasses/TypedDicts/Enums for analysis results
│   ├── multiline_parser.py # Multi-line needs: comment runs, prefixes stripped by comment kind, the block grammar
│   ├── oneline_parser.py # One-line comment parser
│   ├── projects.py     # Project-specific analyzers (C++, Python, etc.)
│   ├── references.py   # `NeedIdRef`: an @need-ids reference as plain, JSON-able data
│   ├── utils.py        # Analysis utilities, including the git-root helpers
│   └── preproc/        # the OPTIONAL libclang engine -- see below
├── source_discover/    # Source file discovery
│   ├── config.py       # Discovery configuration
│   └── source_discover.py # File discovery logic; `IncludeGlobs`, the include patterns matched in memory as the walk matches them (on a path's UTF-8 bytes, as `globset` does; a `\` next to `**` a separator where the platform's is, `BACKSLASH_SEPARATES`, a parameter of both readers), and `GitignoreGlobs`, the two Doxygen glob keys' `.gitignore` reading (the file, else its nearest matched directory, decides)
└── sphinx_extension/   # Sphinx extension components
    ├── source_tracing.py # Main Sphinx extension setup
    ├── html_wrapper.py  # HTML output wrapper for traced source
    ├── string_links.py  # The URL fields' needs_string_links entries
    ├── need_id_refs.py  # Keep @need-ids records in the env; attach them to needs
    ├── rediscovery.py   # Scope fingerprints, config-only scan, the env-get-outdated/env-updated handlers
    ├── doxygen_mint.py  # Doxygen needs in a build: each project's plan once per build and process, its findings once per project (a configuration finding without a location), why a `:file:` is not discovered
    ├── project_analysis.py # Analysis preparation, URLs and records, shared by directive and scan
    ├── debug.py         # Debug utilities
    ├── ub_sct.css       # CSS for source tracing UI
    └── directives/      # Custom Sphinx directives

tests/                  # Test suite -- `tests/__init__.py` is why this path is NOT in the
├── __init__.py         #   root `testpaths` (see the root AGENTS.md)
├── conftest.py         # Pytest fixtures and configuration
├── test_*.py           # the test modules
├── __snapshots__/      # Syrupy snapshot test fixtures
├── data/               # Test data and fixtures
└── doc_test/           # minimal Sphinx projects for the integration tests

docs/                   # Documentation source (RST) -- conf.py sits IN the source dir,
├── conf.py             #   so `sphinx-build docs docs/_build/html` needs no `-c`
├── ubproject.toml      # this docs project's own needs + codelinks configuration
├── changelog.rst       # `bump.py` stamps this path; do not move it
├── index.rst · basics/ · components/ · development/ · _static/
```

## The two facts that are workspace-specific

### libclang is optional, and 921 tests depend on it

The preprocessor-aware C/C++ engine (`analyse/preproc/`) needs `clang.cindex`, which comes
from the `libclang` wheel. It is optional at runtime — the member's `libclang` extra — and
`analyse/preproc/__init__.py` imports the loader **eagerly**, so importing anything under
that package without the wheel raises.

In this workspace the wheel is the root dependency group **`codelinks-libclang`**, not part
of `test`: it is 23 MiB and 81 MB on disk, and every cell of every package would otherwise
pay for it. Every `test-codelinks*` poe task adds the group, and so does CI's Extensions
cell.

**`test-codelinks` syncs the group into the DEFAULT `.venv`.** It has no
`UV_PROJECT_ENVIRONMENT` of its own, unlike its three `-sphinx7/8/9` siblings, so the wheel
lands in the environment every other command uses — and the next plain `uv sync --frozen`
prunes it out again (`Uninstalled 1 package: - libclang==18.1.1`). So the two results only
appear either side of that sync, and this is the sequence that shows both:

```bash
uv run poe test-codelinks                                            # every test runs, none skipped
uv sync --frozen                                                     # removes libclang again
uv run --frozen --no-sync pytest packages/sphinx-codelinks/tests     # green, the libclang tests skipped
```

**Both runs are green, and only the first tested the engine.** The sixteen modules that need
it carry `pytest.importorskip("clang.cindex")`, so a run without the group skips politely
rather than failing — which means a task or a CI line that quietly lost the group would
look like a pass. (CI is fenced: the Extensions cell asserts `import clang.cindex` right
after its sync.) If you are changing anything under `analyse/preproc/`, check that nothing
skipped.

The summary prints **310 skipped**, not 921: nine of the sixteen guards are module-level
`pytest.importorskip`, which pytest reports as one skip per module and never collects the
tests inside; the other seven skip test by test (the `engine: libclang` cases of the shared
extraction corpus among them). 921 is how many test cases stop running (measured: 5263
passed with the group, 4342 passed and 310 skipped without it).

**clang's builtin headers ship with the engine.** The `libclang` wheel has none, so
`analyse/preproc/clang_resource/` carries clang's 30 portable builtin headers (`include/`),
their licence and a `manifest.toml` pinning the LLVM tag and each file's sha256, and
`analyse/preproc/builtin_headers.py` passes that directory as `-resource-dir`. They follow
the `libclang` the suite is locked to: when that moves to a new major, re-fetch them with
`python tools/src/sn_tools/clang_headers.py --tag llvmorg-<version>` (`--verify` checks
them offline; `tests/test_builtin_headers.py` fails on any byte that differs). They are
package data, so the wheel and the sdist carry them, and `.gitattributes` keeps their
bytes from any line-ending conversion.

### It reads `ubproject.toml` through `ub-project`

`load_codelinks_table` in `config.py` is ub-project's `load_toml` + `select_table`, and both
readers call it; `src/` imports no `tomllib`. It returns raw values: relative paths are
anchored with ub-project's `anchor` where they are used, never in the loader. (`click` is no
longer a dependency and `typer` is no longer capped — the changelog's 2.0.0 entry says why.)

## Documentation

`uv run poe docs-codelinks` (and `docs-codelinks-clean`). `-nW --keep-going`, no renderer:
these docs draw no diagrams, so unlike `docs-needs` there is no `dot`, `java` or plantuml
to install. They DO need two things a normal checkout has and a stripped one may not:

- **a git remote and a readable git directory.** `src-trace` turns every traced source line
  into a blob link at the current rev, read out of the git directory's `config` and `HEAD`.
  Worktrees are handled (`_git_dir` / `_git_common_dir` in `analyse/utils.py`); a checkout
  with no `origin` is not, and the build fails under `-nW` with five
  `[codelinks.git_remote]` warnings.
- **network for intersphinx** to `sphinx-needs.readthedocs.io` and `www.sphinx-doc.org`.

These docs are the one end-to-end exercise of the extension — `src-trace` runs over four
projects of this package's own source — which is why CI builds them on every pull request
(`Docs codelinks` in `ci.yaml`).

## Code Style Guidelines

Formatting, linting and type checking are the ROOT's — one ruff configuration, one ty
configuration, one prek config (`uv run poe lint`, `uv run poe typecheck`). The root's
`[tool.ruff.lint.per-file-ignores]` carries this package's one entry
(`packages/sphinx-codelinks/tests/*`: `E402` for the `importorskip` guard pattern, `SIM300`
for a deliberate assert order). What is specific to this package:

- **Type annotations**: complete annotations on every function signature. Configuration
  and data structures are stdlib `@dataclass`, `TypedDict` and `Enum` — **there is no
  pydantic in this package** (`grep -rn pydantic src/` is empty, and it is not a
  dependency); a `TypedDict` describes the TOML shape and a `@dataclass` the loaded object.
- **Docstrings**: Sphinx-style (`:param:`, `:return:`, `:raises:`). No types in the
  docstring — they belong in the annotations.
- **Immutability**: prefer immutable structures; `@dataclass(frozen=True)` where it fits.
- **Pure functions** where possible.
- **Error handling**: descriptive exceptions, custom types where they help.

### Docstring Example

```python
def form_https_url(
    git_url: str, rev: str, project_path: Path, filepath: Path, lineno: int
) -> str | None:
    """Build the blob URL for one traced source line.

    :param git_url: The remote URL, in any form giturlparse accepts.
    :param rev: The commit the link should point at.
    :param project_path: The root `filepath` is made relative to.
    :param filepath: The traced file, ABSOLUTE and under `project_path`.
    :param lineno: The line to anchor on.
    :return: The URL, or the unchanged `git_url` if the host is unsupported.
    """
    ...
```

## Testing Guidelines

`uv run poe test-codelinks` (trailing arguments go to pytest), and
`test-codelinks-sphinx7/8/9` for one matrix cell each. Snapshots:
`uv run poe test-codelinks --snapshot-update`.

**No `--` before the pytest arguments.** poe appends trailing words to the task's command
verbatim and forwards a `--` along with them, and pytest then reads `--snapshot-update` as
a file path: `poe test-codelinks -- --collect-only -q` collects **0 items**, where
`poe test-codelinks --collect-only -q` collects the whole suite.

### Test Structure

- Tests use `pytest` with fixtures from `conftest.py`, which also loads the workspace's
  shared test layer, `packages/sphinx-needs-testkit` — the doctree snapshot extension and
  the warning normalisation a build assertion goes through both come from there rather than
  from a copy here, so a warning means the same thing in this suite as in the other two
- Snapshot testing uses `syrupy` for complex output comparisons
- Test data is in `tests/data/`
- Sphinx integration tests use real Sphinx projects in `tests/doc_test/`
- `tests/test_analyse_utils.py` builds real `git init` repositories and a real
  `git worktree`, so `git` must be on PATH

### Writing Tests

1. For code analysis tests, create test data in `tests/data/` with source files
2. Use `syrupy` for comparing complex analysis outputs (JSON, doctrees, etc.)
3. For Sphinx integration, create minimal projects in `tests/doc_test/`
4. Use parametrized tests for testing multiple language parsers

### Test Best Practices

- **Test coverage**: write tests for all new functionality and bug fixes
- **Isolation**: each test independent of every other's state
- **Descriptive names**: the function name says what is tested
- **Snapshot testing**: `assert snapshot == result` for complex outputs
- **Parametrization**: `@pytest.mark.parametrize` for multiple scenarios
- **Fixtures**: reusable ones in `conftest.py`
- **No CWD assumptions.** The suite must pass both from `packages/sphinx-codelinks` and
  from the repository root, because CI runs it from the root. A test that resolves a
  relative path against the CWD passes in one and fails in the other — that was
  `test_form_https_url` until the import fixed it.

### Example Test Pattern

```python
from pathlib import Path

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.config import SourceAnalyseConfig


def test_analyse_cpp_file(tmp_path: Path, snapshot) -> None:
    """One C++ file with one one-line marker produces one need."""
    # Arrange. The DEFAULT one-line style is `@` to end-of-line with comma-separated
    # fields in the order title, id, type, links -- `[[...]]` in tests/data/dcdc is a
    # configured `OneLineCommentStyle`, not the default. Each extractor is opt-in:
    # `get_oneline_needs` is False unless asked for. And `SourceAnalyse` does NOT discover
    # files -- `src_files` is what it reads, and `SourceDiscover` is what fills that list
    # in the CLI and in the extension
    source = tmp_path / "demo.cpp"
    source.write_text("// @the demo function, IMPL_demo, impl\nvoid demo() {}\n")
    config = SourceAnalyseConfig(
        src_files=[source], src_dir=tmp_path, get_oneline_needs=True
    )

    # Act
    analyse = SourceAnalyse(config)
    analyse.git_remote_url = None   # a tmp_path is not a repository
    analyse.git_commit_rev = None
    analyse.run()

    # Assert
    assert analyse.all_marked_content == snapshot
```

## Architecture Overview

### Analysis Pipeline

The code analysis follows a multi-stage pipeline:

```text
Source Files → Discovery → Parsing → Analysis → Results (JSON) → RST Generation
```

1. **Discovery** (`source_discover/`): Scan directories for source files matching patterns
2. **Parsing** (`analyse/oneline_parser.py`): Use tree-sitter to parse source code AST
3. **Analysis** (`analyse/analyse.py`, `analyse/projects.py`): Extract markers and metadata
4. **Output** (`needextend_write.py`): Generate RST with Sphinx-Needs directives

### Sphinx Integration Flow

The Sphinx extension hooks into multiple build events to provide source tracing:

```mermaid
flowchart TB
    subgraph init["Initialization (config-inited)"]
        setup["setup() in __init__.py"]
        load_toml["load_config_from_toml()"]
        sn_options["update_sn_extra_options()"]
        str_links["register_string_links()"]
        sn_types["update_sn_types()"]
        check_config["check_sphinx_configuration()"]
    end

    subgraph prepare["Build Preparation"]
        builder_init["builder_inited: Copy CSS assets"]
        env_prepare["env-before-read-docs: prepare_env()"]
    end

    subgraph generate["Page Generation (html-collect-pages)"]
        gen_pages["generate_code_page()"]
        html_wrap["html_wrapper()"]
    end

    subgraph context["Page Context (html-page-context)"]
        add_css["add_custom_css()"]
    end

    subgraph finish["Build Finished"]
        timing["debug.process_timing()"]
    end

    setup --> load_toml --> sn_options --> str_links --> sn_types --> check_config
    check_config --> builder_init --> env_prepare
    env_prepare --> gen_pages --> html_wrap
    html_wrap --> add_css --> timing

    style load_toml fill:#e1f5fe
    style gen_pages fill:#e1f5fe
    style html_wrap fill:#e1f5fe
```

#### Event Handlers

The extension connects to these Sphinx events (in execution order):

| Event                  | Handler                        | Purpose                                                              |
| ---------------------- | ------------------------------ | -------------------------------------------------------------------- |
| `config-inited`        | `load_config_from_toml()`      | Load configuration from TOML file if specified                       |
| `config-inited`        | `update_sn_extra_options()`    | Register sphinx-needs extra options (project, file, directory, URLs) |
| `config-inited`        | `register_string_links()`      | Add the URL fields' `needs_string_links` entries (before 551)        |
| `config-inited`        | `update_sn_types()`            | Add `srctrace` need type to sphinx-needs                             |
| `config-inited`        | `check_sphinx_configuration()` | Validate configuration and raise errors                              |
| `builder-inited`       | `builder_inited()`             | Copy CSS assets to output directory                                  |
| `env-before-read-docs` | `prepare_env()`                | Initialize timing and debug filters; keep the documents to be read; forget the last build's Doxygen plans |
| `env-get-outdated`     | `find_outdated_scopes()`       | Re-read documents whose scope's files, or skipped needs' owners, changed |
| `env-purge-doc`        | `purge_doc()`                  | Drop a re-read document's `@need-ids` records, scopes and source pages |
| `env-merge-info`       | `merge_info()`                 | Take over the records, scopes and source pages a `-j N` worker read, and its header units |
| `env-updated`          | `find_affected_documents()`    | Scan config-only projects; return documents whose needs' refs changed |
| `env-updated`          | `report_plan_findings()`       | Report the Doxygen plans' findings of the documents read, once per project |
| `needs-before-post-processing` | `attach_on_post_processing()` | Attach `@need-ids` references to the needs they name     |
| `html-collect-pages`   | `generate_code_page()`         | Copy and page each recorded source file the output lacks or holds stale |
| `html-page-context`    | `add_custom_css()`             | Inject custom CSS for source tracing UI                              |
| `build-finished`       | `debug.process_timing()`       | Output timing measurements if enabled                                |

#### Key Integration Points

1. **sphinx-needs Dependency**: The extension requires sphinx-needs and checks for its presence in `setup()`. It adds extra options (`project`, `file`, `directory`, URL fields) and a custom need type (`srctrace`).

2. **TOML Configuration**: Configuration can be loaded from a TOML file specified in `conf.py` via `src_trace_config_from_toml`. The TOML is parsed and values are set on the Sphinx config object, except a key given with `-D` — `src_trace_projects` and `src_trace_outdir` excepted (`NOT_OVERRIDABLE_FROM_D`): Sphinx refuses a `-D` for both yet keeps it in `config.overrides`.

3. **Source Page Generation**: The `generate_code_page()` function copies each recorded source file into the output and yields `(pagename, context, template)` for its page, allowing Sphinx to generate standalone HTML pages with syntax-highlighted source code and line-number anchors.

4. **CSS Injection**: Custom CSS (`ub_sct.css`) is copied to `_static/source_tracing/` and added only to pages that contain traced source code.

5. **String links are configuration, never read-time state**: the URL fields' `needs_string_links` entries are added once at `config-inited` (`sphinx_extension/string_links.py`), before sphinx-needs compiles them at priority 551. A directive must not write into `env.config`: a `-j N` worker's write never reaches the main process, and the next build sees a changed configuration. So nothing per-project or per-read goes into an entry — `remote-url` holds the full URL (the project's `remote_url_pattern` filled in) and its entry is an identity link.

6. **`@need-ids` references: a record, a store, an attach.** The record is `NeedIdRef` (`analyse/references.py`): plain data with a root-relative POSIX path and its `root`, round-tripping through JSON — the exchange seam, so a pre-analysed input file can later produce the same records, for the remote half (`local_url` is build-local; `from_dict` ignores unknown keys and checks the invariants). `src-trace` turns its analysis' references into records for projects past the gate, `need_id_refs_marker_fields()` (marker → field: a marker table's `field`, else the project's `ref_url_field`; empty when nothing is attached), and keeps them on the env attribute `codelinks_need_id_refs`, keyed by the host document (purged and merged with it). `attach_need_id_refs()` (`sphinx_extension/need_id_refs.py`) takes records, needs and the project → marker → field and project → root mappings from configuration, and nothing else, gives each record the field of its `marker`, dedupes on `(root, path, lineno, need_id)` within a field — the root from the `roots` mapping, configuration like `fields`, never in the record — resolves ids through `resolve_need_id()` alone, and runs at sphinx-needs' `needs-before-post-processing` — after every need is read, before `needextend`, so a user's extend of the field wins. Never attach at `needs-before-sealing`, never through the extends store, never on `_source`.

   **Rediscovery and config-only mode: two more stores, two more handlers** (`sphinx_extension/rediscovery.py`). Each directive records its scope and a fingerprint of the discovered files (POSIX path, mtime, size — no parsing) in `codelinks_src_trace_scopes`, keyed by host document like the records; the `env-get-outdated` handler re-walks every scope and returns the documents whose fingerprint changed, because a file ADDED to a scope is a dependency of nothing. The scope store is also the ownership rule: a gated project no scope names is config-only, and the `env-updated` handler (main process, after every read and merge — the one point where ownership is exact) scans its whole `src_dir` through the directive's own discovery, preparation and record builder into `codelinks_config_only_refs`, keyed by project (never purged or merged; cleared when `env.config_status != CONFIG_OK`; re-analysed only when the fingerprint changes). Discovery never traces build output: `builder_inited` (every builder, every build) writes `.ignore` (`*`) at the root of the output and doctree directories, which the `ignore` walker honours whenever `gitignore` is on, git repository or not — so the source copies, Sphinx's `_downloads/` copies and sibling builders' trees all stay out; and `exclude=build_output_dirs(app, parents=not gitignore)`, passed by all three callers, skips the output and doctree directories always and, for `gitignore = false` projects only, each one's parent when it lies strictly inside `app.srcdir` (sibling builders' `_build/<builder>`). Nor a file that resolves outside the project's `src_dir`, the root every record and copy is relative to (#2062): `discover_scope` passes `src_dir` to `SourceDiscover` as its `boundary` (a `:directory:` scope's own directory is narrower), which drops such a file with a `codelinks.outside_src_dir` warning once per scope read — never from the `env-get-outdated` re-walk (`warn=False`), or a re-read scope warns twice; a config-only project, walked every build, warns every build — and `project_analysis.configured_git_root`, the one function both the analysis and the attach's `project_root` call, ignores a `git_root` that `config.git_root_problem` rejects (it does not contain `src_dir`; `codelinks analyse` applies the same check). The scan never creates needs. `effective_refs()` is the one list of records: the `env-get-outdated` handler takes it first (the previous build's), the `env-updated` handler compares it after the scan and returns the documents holding a need whose references changed (else, after a re-analysis, the root document) — Sphinx writes them without reading them and pickles the environment, which it does only when that list or the read set is non-empty — and the one attach call uses it. Never move the scan to `env-before-read-docs`: a build that reads nothing does not pickle what was stored there.

   **One-line parser warnings are reported by the directive, at the source line** (`report_oneline_warnings` in `directives/src_trace.py`, right after the analysis): one subtype, `codelinks.oneline`, for every kind, the kind leading the message (a need Sphinx-Needs refuses in `render_needs` too, its `InvalidNeedException` type leading), located like the `need_id_ref` and `duplicate_need` warnings. The config-only scan reports none (it creates no needs; ubCode's config-only pass ignores them too), and the CLI prints them to the console. On a one-character start sequence a line without the field separator, where more than one field is required, is not a marker (`oneline_parser`, ubCode's rule). These docs trace this package's own sources, docstrings included, on an `@` style under `-nW`: a docstring or comment line that starts with `@` and holds a comma is a marker, and a malformed one fails the docs build. The Doxygen pass's warnings are reported by the same function, each under its own code (`codelinks.doxygen_unattached` and its siblings), the code leading the message.

   **The source copies and pages are build state** (`SourcePage`, `sphinx_extension/project_analysis.py`: the analysed file's absolute path, the copy's outdir-relative POSIX target, and `(line, docname, need id)` anchors). The directive records one per file a created need or a local reference URL names, in `codelinks_source_pages` keyed by host document (purged and merged like the records); a config-only project's ride in its `ConfigOnlyScan.pages` (default `()`, so an older pickle loads). `setup()` declares `"env_version"` (1 since the page records, 2 since the code hop, 3 since its qualified name, 4 since the reference-marker matching rule and the marker fields, 5 since the libclang engine applies a compilation database as the build does, 6 since it passes clang's builtin headers, 7 since it leaves an entry's `--` out, 8 since it reads the target an entry declares, 9 since a file whose target it cannot read is read as written, 10 since a header is read through every compilation-database entry that includes it, and the environment keeps what each entry contributes in `codelinks_header_units`, 11 since a header no entry includes leaves out only the arms its `[preprocessor]` table decides, 12 since a reference marker's ids are read by the ID-list grammar of `analyse/id_list.py` and the analyse configuration carries the Doxygen-needs keys, with which a Doxygen comment is read for Doxygen blocks and no longer for one-line needs, and a directive of a project with them on creates the needs planned from the Doxygen comments of the whole project and records its scope and the plan's findings (`ScopeRecord.findings`), and an explicit `get_oneline_needs = false` is honoured (#1889); it covers rounds two and three of the feature too, unreleased with it: a `*`-and-tab leader, C# XML documentation, copy commands, nested item lists, unclosed trace lists and the three new extraction warnings; then a comment split at its section commands, a comment after code documenting the next entity, the same entity in sibling preprocessor arms read once, declarations without their comments, continued line comments, tabs in code, only a real docstring read, friends and defaulted definitions, C# signatures, `doxygen_unparsed` and the destructor and pointer ID rules; then package Z: C and C++ macros, typedefs and variables as Doxygen blocks of their own, a documented parent listing its members, conditional code the parser cannot digest read from a recovery copy, and `doxygen_unparsed` inside a broken declaration; then package W: decorator macros in declaration heads blanked in the copy, the copy read per comment and per definition, a member comment's continuation lines, the later `#if` branches' trace commands and groups, members of anonymous records, a `///<` in a macro's value warned, and a trace list ended by a command word; then package V: `fields` tables on the planned needs, rules for implementation needs and a rule's unknown group name; then package U: a member comment on its owner's head row, nameless entities in sibling arms, the directive lines read by the comment-aware lexer, misread heads read from the code tokens, the members' rubric named after the parent, one edit distance and the text after a closed bracket list; then package T: the copy's sound reading taken over the file's (comments and definitions), decorators in class bodies and function bodies blanked in the copy, `doxygen_doubtful`, one entity in separate conditionals, prose after a trace list in the body and `scope_link`, so the same sources are extracted differently within the one version) so that Sphinx discards an older environment (one full read after an upgrade); bump it when a stored record changes shape, or when the same sources would now be extracted differently (records of unchanged documents, and config-only scans of unchanged files, are otherwise kept). Nothing is copied at read time: `generate_code_page` copies and pages the union (`effective_pages()`, the selection `effective_refs()` makes, one page per target with every record's anchors) on every HTML build where it is not up to date — a copy (`shutil.copyfile`, then `os.utime` to the source's times — not `copy2`, whose read-only mode would make the copy unwritable) when missing or its size or mtime differs from the source's; a page when its copy was written, its `get_outfilename` file is missing, or a document that records it now (an anchor) or did before (its target) was purged this build (`rediscovery.purged_documents` / `purged_targets`, kept by `purge_doc` before it pops the store: `env-purge-doc` fires for every document read, added, changed or removed) — resolving each `[docs]` link with `app.builder.get_relative_uri` — so a cleaned output, a second builder on shared doctrees and `-j N` all get their pages, and a non-HTML builder writes no copies. Never reintroduce a module-level registry: a worker's entries never come back, and a build that does not read the document never refills it.

   **One one-line need per id** (`SourceTracingDirective.defined_elsewhere`): before `create_need` the directive looks the id up in `get_needs_mutable()` -- the marker's id, or the one sphinx-needs would generate (`would_be_id`: Sphinx-Needs' public `generate_need_id`, the derivation `create_need` uses) -- and an existing need owns it: another directive's, a hand-written or an imported one; the directive skips the marker with one `codelinks.duplicate_need` warning. Whichever definition is read first keeps the id: codelinks never takes an existing id over, and a hand-written need read later is refused by sphinx-needs itself. Never let codelinks win over an existing need, with one exception: a need of a document this build has yet to read is the previous build's and is replaced (`rediscovery.is_unread`: the documents `env-before-read-docs` names, each leaving when it is purged -- a module-level `WeakKeyDictionary`, never pickled, inherited by `-j N` workers, where it is empty because the main process purges every document before forking), which makes a serial build agree with a fresh one on the earlier-sorting owner. Each skip is kept in the scope record's `deferred` (`(need id, owner)`; default `()`, so an older pickle loads), and `find_outdated_scopes` returns the skipping document when an owner is changed, removed or re-read for its scope, so the need moves. Across `-j N` workers sphinx-needs' merge keeps the first and warns `needs.duplicate_id`.

   **Doxygen needs: one plan per project, build and process** (`sphinx_extension/doxygen_mint.py`, `SourceTracingDirective.doxygen_plan` and `render_doxygen_needs` in `directives/src_trace.py`). With `get_doxygen_needs` on, the needs come from `analyse/doxygen_plan.py::plan`, a pure function of the project's **universe** -- every file `discover_scope(src_dir, …, "directory", "./")` finds, whatever the directive's own scope -- so an ID, a pairing and a group's members never depend on how directives slice the project. `project_plan` computes it once per project and build in a process (`_PLANS`, a `WeakKeyDictionary` keyed by the environment, emptied by `reset_plans` at `env-before-read-docs`; never pickled, and a `-j N` worker starts from the main process' empty one, so each reading process plans a project at most once): it keeps the `Plan`, never the analysis (its records hold tree-sitter nodes). A directive whose scope is the universe lends its own analysis; any other directive's plan comes from a second analysis of the universe with every log record suppressed (`sphinx.util.logging.suppress_logging`, a builtin-header memo of its own), since each file's warnings are the directives' that discover it, and with `get_oneline_needs` off (it changes nothing the plan reads; the multi-line pass and the reference markers do change a Doxygen block and stay as configured). Each directive creates `plan.sited_in(<its discovered paths relative to src_dir>)` after its one-line and multi-line needs, in plan order, each as a multi-line need is created (`_ingest_record` → `ingest_need_record`, content `.rst` anchored at the comment's first line, the template and unclaimed-markup exceptions alike), with `defined_elsewhere` (kind `Doxygen need`), the URL fields and source-page anchors at `site.row + 1`, and a code hop from `source_map` and `entity` (`doxygen_hop`); a link type the schema lacks is dropped; a type `NeedsSphinxConfig.types` lacks creates nothing and warns `codelinks.doxygen_unknown_type` once per directive and type, at the directive; a need Sphinx-Needs refuses warns `codelinks.doxygen_need` at its site. Every file the universe's analysis read outside the universe is `note_dependency`'d, and a second `ScopeRecord` of the whole project (`"directory"`, `"./"`, the universe's fingerprint) is appended when the directive's own differs, so `find_outdated_scopes` re-reads the document when a file is edited, added or removed anywhere in the project; the universe's own files are not noted one by one (the fingerprint holds each one's modification time and size; review T-9). A `:file:` the universe does not hold makes no Doxygen needs and warns `codelinks.doxygen_undiscovered` once, at the directive, with `undiscovered_reason`. Each planned need is created with `allow_type_coercion=False` (`_ingest_record(literal=True)`), so a title's `[[…]]` is never a dynamic function, with its kind tags (`PlannedNeed.tags`, none with `tags = false`, so a project's `tags` default applies then), and with its content anchored at `PlannedNeed.content_row` (the body's first line at the first row of the comment it comes from; twin-only, not in the corpus shape); content parsed as the page's markup warns `codelinks.doxygen_markup`, not `codelinks.doxygen_need`. The plan's findings ride the directive's own `ScopeRecord.findings` (`(code, location, message)`, default `()`), and `report_plan_findings` (`env-updated`, main process, after the merge) reports those of the documents read this build once per project -- never at read time, where two `-j N` workers would each report them. A mistake in a project's `[analyse.doxygen_needs]` table never raises: `convert_doxygen_needs_config` keeps the structure's (an unknown key, a missing required key, a value of another shape) as `DoxygenNeedsConfig.structure_findings`, `DoxygenNeedsConfig.findings` adds the type and rule checks while the switch is on, each a `DoxygenConfigFinding` at its key path; `check_project_configuration` leaves them out (`check_fields_configuration(doxygen=False)`), `check_sphinx_configuration` warns each as `codelinks.config` at `codelinks.projects.<name>.analyse.<path>` (`doxygen_config_findings`), and the project is refused (`doxygen_needs_refused`): its directives warn once each and return nothing, and `need_id_refs_marker_fields` gives it no field, so the config-only scan skips it too. `codelinks analyse` still exits with them. Every other invalid project configuration still stops the build at `config-inited`. The plan leaves out a membership or implementation link to a planned need that is not created -- its ID the ladder's residual collision, or its type not a key of the prefixes (the build's declared types) -- and a rule with `skip` makes the comments it selects plain comments for the plan (no need, no documented declaration, no documentation of a definition). A rule selects by `files` (`GitignoreGlobs`), `kinds` and `groups` (membership by name, nested groups included, computed before any type, so nothing depends on itself); only a rule whose `kinds` names `group` selects a group's need, and a group it skips makes no need and takes the membership links to it along. A glob key that selects no universe file is the plan finding `doxygen_glob_unmatched` with an empty path, reported once per project without a location, and so is a rule's group name no block of the universe defines or names in an `@ingroup` (`doxygen_group_unmatched`). Only a rule naming the kind `implementation` selects an implementation need (by the definition's file and the groups of the declarations it implements; `skip` drops it and its definition's comment), so no rule written before it changes one. The `fields` tables reach the planned needs (`PlannedNeed.fields`, in the shared shape only when non-empty) through `usable_field`: `status`, `tags` (added to the kind tags) and the fields `declared_need_fields` reads from `needs_fields` / `needs_extra_options` with no schema type or `string`; `cross_validate` warns of the others (`codelinks.config`), and `render_doxygen_needs` sets the fields as written (`literal`).

   **Multi-line needs are records, rendered through `ingest_need_record`** (`render_needs` and `ingest_multiline` in `directives/src_trace.py`). They join the one-line needs in ONE list, sorted as the analysis sorts one-line needs (a block by its open line), and take the same id, one-need-per-id, URL and source-page steps; a block's URLs and `[docs]` anchor are its open line. Each block is one `ingest_need_record` call: the record limited to the need directive's options and the project's extra and link fields (`multiline_record`, which also converts `jinja_content` and refuses an empty `id`), its content in the markup its `doctype` names, anchored at the body's source line through `content_source`, the need recorded at the directive like a one-line need. `needimport`'s two exceptions apply: a block rendered through a template (its own, or the project's default or predicate) and a markup no parser claims are parsed as the page's markup, the second warned once per directive and markup. Never pass a block's options to the record unfiltered: `ingest_need_record` takes needs.json values, a block holds directive strings, and a key such as `parts` crashes `generate_need` (#2165). Every warning about a block's own content or options, the analyser's included, is `codelinks.multiline_need`; a skipped duplicate is `codelinks.duplicate_need`, as for one-line needs; the unclaimed-markup warning sits at the directive. The fallback re-ingests in the PAGE's suffix so the body keeps its `content_source` anchor.

   **Every need records its code hop** (`code_hop` and `SourceTracingDirective._need_source` in `directives/src_trace.py`). One-line and multi-line needs alike are created with `NeedItemSource.from_directive(self, first=(<code hop>,))`, so `lineno` is the directive's written line and the page (and an included file) follow the hop. The hop is `kind="code"`, `origin=None`; `physical` is the analysed file under the `"srcdir"` root (`_code_physical`, Sphinx-Needs' private `physical_for` recomputed here because `src/` imports no private Sphinx-Needs name, and `tests/test_source_hops.py` holds the two equal) with the marker's 1-based lines (a one-line need's row + 1 for both, a multi-line need's `source.start.line` / `source.end.line`); `semantic` is `scope.semantic` as given, each part's `kind` and `name` plus a `trait` extra, `None` without a named entity; `language` is `scope.language`, else `scope_language(comment_type, path)`. The kinds describe and are read with `language`; a code hop's identity is `name_chain(semantic, language)` (names, the `trait`, Python's `<locals>` implied by the kinds), never the parts' `(name, extras)` alone. `mechanism` and the entity's own `scope.start` / `scope.end` are not on the hop (additive later). `lineno_content` and `parser_lineno` stay the directive's own line, through the public constructor: a body parsed at the page without a `content_source` is the marker's, not the directive's content, and `from_directive` would anchor it after the directive's block, a line the page may not have. Hops are provisional and reach no needs.json; an incremental build compares a need's source without its lines, so a marker that only moves adds no re-write (its URL fields, which name the line, still do). `env_version` was 2 when the hop landed: bump it again when the stored source changes shape.

### Key Components

#### Configuration (`config.py`)

Stdlib dataclasses, `TypedDict`s and `Enum`s — no pydantic, and no third-party validation
library. Each configuration object comes in a pair: a `…ConfigType` `TypedDict` describing
the shape a TOML file may carry, and a `@dataclass` holding the loaded, validated object.

- `SourceAnalyseConfig` (`config.py:422`): the analysis configuration — the source
  directory, the marker styles, the need fields
- `CodeLinksConfig` / `CodeLinksProjectConfigType`: the top level, one entry per traced
  project
- `OneLineCommentStyle`, `NeedIdRefsConfig`, `MultilineNeedsConfig`, `PreprocessorConfig`: the
  per-feature blocks
- validation is `jsonschema`'s `validate(instance=…, schema=…)` per field, against a
  schema each config class returns from its own `get_schema`, collected by its
  `check_schema` and `check_*` methods into a list of error strings — not raised
- the TOML loader is `load_codelinks_table` (ub-project's `load_toml` + `select_table`),
  which both `load_config_from_toml`s — the Sphinx hook in `sphinx_extension/source_tracing.py`
  and the CLI's in `cmd.py` — call

#### Source Discovery (`source_discover/`)

- `SourceDiscover` (`source_discover.py:32`): walks `src_dir`, filters by `include` /
  `exclude` and by the extension table `COMMENT_FILETYPE`, and exposes `source_paths`
- `.gitignore` rules are honoured through the **`ignore-python`** dependency (not
  `gitignore-parser`), when the `gitignore` field of `SourceDiscoverConfig` is set
- `CommentType` (`source_discover/config.py:25`) is the language enum the rest of the
  pipeline dispatches on

#### Code Analysis (`analyse/`)

- **`analyse.py`**: Main orchestrator that coordinates analysis across all source files
- **`projects.py`**: `AnalyseProjects`, the CLI's: it runs one `SourceAnalyse` per
  configured project and dumps the markers; the Sphinx extension does not use it. There is
  no per-language class — the language is a `CommentType` value
- **`oneline_parser.py`**: Tree-sitter based parser for extracting comment markers
- **`models.py`**: `@dataclass` / `TypedDict` / `Enum` results — `SourceComment`,
  `SourceFile`, `Position`, `SourceMap`, and the `Metadata` hierarchy (`OneLineNeed`,
  `NeedIdRefs`, `MultilineNeed`, `DoxygenBlock`)
- **`utils.py`**: Helper functions for path handling, marker extraction

#### Tree-sitter Integration

- Uses tree-sitter parsers for each supported language
- Extracts comments from AST nodes
- Parses the one-line marker syntax inside a comment. The default `OneLineCommentStyle`
  is `@` to end of line, comma-separated, fields `title, id, type, links` -- start and end
  sequences, the split character and the field list are all configurable per project, and
  `tests/data/dcdc` uses a `[[…]]` style to show that. Plus need-ID references and multi-line
  needs (`@need` … `@endneed`)
- Maintains line number information for source tracing

#### Sphinx Extension (`sphinx_extension/`)

- **`source_tracing.py`**: Main extension setup with `setup()` function
- **`html_wrapper.py`**: Wraps source code blocks with tracing metadata
- **`debug.py`**: Debug utilities for development
- Hooks into Sphinx build events to inject source tracing information

### CLI Interface

The CLI uses Typer. `analyse` and `discover` are commands on `app`; `write` is a
sub-app (`write_app`, added with `app.add_typer(…, name="write")`), so its formats are
SUB-COMMANDS rather than a positional argument:

- `codelinks analyse <config.toml> [--project …]`: analyse the configured projects and
  write the extracted markers as JSON
- `codelinks discover <src_dir>`: list the source files discovery would feed to `analyse`
- `codelinks write rst <markers.json> --outpath <file.rst>`: generate the needextend RST
  from that JSON

## Key Files

- `pyproject.toml` - Project configuration, dependencies, and tool settings
- `src/sphinx_codelinks/__init__.py` - Package entry point with `setup()` for Sphinx
- `src/sphinx_codelinks/cmd.py` - CLI commands and argument parsing
- `src/sphinx_codelinks/config.py` - configuration dataclasses and the TOML schema
- `src/sphinx_codelinks/analyse/analyse.py` - Main analysis orchestration
- `src/sphinx_codelinks/analyse/projects.py` - Language-specific analyzers
- `src/sphinx_codelinks/analyse/oneline_parser.py` - Tree-sitter comment parser
- `src/sphinx_codelinks/sphinx_extension/source_tracing.py` - Sphinx extension setup
- `tests/conftest.py` - Pytest fixtures and test configuration

## Debugging

- `uv run poe test-codelinks --pdb` drops into the debugger on a failure (no `--` — see
  Testing Guidelines above for why it breaks the passthrough)
- `-v` for verbose output, `--log-cli-level=DEBUG` for logging
- the docs task already passes `-T`, so a docs failure prints a full traceback
- `sphinx_extension/debug.py` holds the development helpers (`measure_time`, the timing
  report emitted on `build-finished`)

## Common Patterns

### Adding Support for a New Language

A language is a `CommentType` member and a set of table entries — there is no analyzer
class and no registry object to subclass. The PowerShell (#2506), VHDL (#2508) and Swift
commits are worked examples. Every new source site carries an `@… IMPL_<LANG>_n, impl,
[FE_<LANG>]` marker: these docs trace this package's own source under `-nW`, so the
feature must exist in `docs/components/features.rst` from the first commit that adds one.

1. **The grammar**: add it to `[project] dependencies` in `pyproject.toml`, its floor the
   version tested, and re-lock at the workspace root with the `uv` the lock was written
   with (`.venv/bin/uv lock`: an older `uv` on `PATH` rewrites the lock's `revision` and
   hundreds of lines). The diff is the new package and two lines.
2. **Discovery**: the member in `CommentType` and its extensions in `COMMENT_FILETYPE`
   (`source_discover/config.py`); `default_exclude_for_comment_type` if it needs one.
3. **Comments** (`analyse/utils.py`): a query naming the grammar's comment node kinds, as
   ONE pattern where there are several (`[(a) (b)] @comment`), and a branch in
   `init_tree_sitter`; add the feature to the `IMPL_LANG_1` marker. Measure whether the
   grammar puts comment nodes inside string literals (PowerShell's and Swift's do): if so,
   capture the strings as `@string` and their interpolations as `@string_code`, and
   `captured_comments` leaves the string content out. Query captures come back in no set
   order; compare them sorted in a test.
4. **Entities** (`analyse/entity.py`): `ENTITY_NODE_TYPES` — required, even with no
   namer yet: `test_every_comment_type_is_wired` checks every member is there — and, where
   they apply, `ENTITY_PREDICATES`, `TRIVIA_TYPES`, `WRAPPER_TYPES`,
   `FIRST_ENTITY_WRAPPER_TYPES` and `FIRST_ITEM_WRAPPER_TYPES`; the doc-comment openings
   (`_DOC_LINE_OPENINGS`, `_DOC_BLOCK_OPENINGS`); a describer in `_DESCRIBERS` (and a
   branch in `render_semantic` unless the language joins with `.`). `COMMENT_TYPES` and
   `ENTITY_HEAD_TYPES` are language-GLOBAL: a node kind added there changes every grammar
   that has it, so check the name against every installed grammar
   (`Language.id_for_node_kind(name, True)`) and add only kinds no other grammar has.
5. **Attachment** (`analyse/utils.py`, `associate` and its helpers): what the generic
   rules miss for the grammar's shapes — a shebang that is no comment node
   (`_is_file_header`), comments placed beside a body (`find_next_scope`,
   `_entity_on_row`), rule 7 for a conditional-compilation directive.
6. **Tag rules**, if the language's documentation syntax shares the default `@` start
   sequence (`jsdoc_tag`, `doxygen_tag`, `swift_attribute`): a function in
   `analyse/oneline_parser.py`, a branch in `SourceAnalyse.extract_oneline_need`, an entry
   in `_TAG_NAMES`, and a `WarningSubTypeEnum` member — its value is in the shared
   snapshots, so ubCode mirrors it.
7. **Multi-line needs**: the comment-kind table in `analyse/multiline_parser.py`, and
   `LINE_DELIMITERS` for a new line-comment delimiter.
8. **Tests**: `LANG_MAP` (`test_extraction_fixtures.py`) and `_LANGUAGES`
   (`test_entity_truth.py`); the two sorted schema-error strings (`test_source_discover.py`,
   `test_src_trace.py`) and `test_comment_filetype`; a case in
   `tests/data/discover_fixtures.json`; the `lang` enum and the `scope.language` list in
   `tests/data/extraction/README.md`; cases in the EXISTING shared YAML files of
   `tests/data/extraction/` (a new file fails ubCode's sync until it lists it), with
   `truth` in `entities.yaml`, then `--snapshot-update` and a review of every new snapshot;
   unit tests beside the precedents' in `test_analyse_utils.py`, `test_entity.py`,
   `test_oneline_parser.py` and `test_analyse.py`. A shared case should parse without a
   syntax error (tree-sitter cores recover from one differently): Swift's are fenced by
   `test_a_swift_case_parses_without_an_error`.
9. **Docs**: the feature and its faults (`components/features.rst`); `comment_type`'s
   supported values, the language table and the `exclude` note
   (`components/configuration.rst`); the language list, the `language` table, the kinds,
   the names, the rules and the entity list (`components/analyse.rst`); a tag rule in
   `components/oneline.rst`; an `Unreleased` entry in `docs/changelog.rst`; the language
   list at the top of this file.

### Adding a New Marker Type

1. Update marker regex patterns in `config.py` or analyzer
2. Update `models.py` if new fields are needed
3. Update parsing logic in `oneline_parser.py`
4. Update RST generation in `needextend_write.py` if needed
5. Add tests with new marker examples

### Adding a CLI Command

The CLI is `codelinks analyse`, `codelinks discover` and `codelinks write rst` —
`write` is a Typer sub-app (`write_app`), the other two are commands on `app`.

1. Add the function in `cmd.py` under `@app.command(no_args_is_help=True)` (or
   `@write_app.command("<name>", …)` for a `write` subcommand):

   ```python
   @app.command(no_args_is_help=True)
   def new_command(
       arg: Annotated[Path, typer.Argument(..., help="Description")],
   ) -> None:
       """Command description."""
   ```

2. Add tests in `tests/test_cmd.py` (typer's `CliRunner`, in-process)
3. Update documentation in `docs/components/cli.rst`

### Adding Configuration Options

1. Add the field to the relevant `@dataclass` in `config.py` (`SourceAnalyseConfig` for
   analysis options) **and** to its `…ConfigType` `TypedDict`, which is what the TOML
   schema is built from — the pair has to stay in step
2. Add the field's schema to the class's `get_schema`, and any cross-field rule to a
   `check_…` method beside the existing ones — they return error strings rather than
   raising
3. Update TOML configuration examples in `docs/` and `tests/data/configs/`
4. Add tests for the new configuration option
5. Document in `docs/components/configuration.rst`

## Reference Documentation

- [Sphinx Documentation](https://www.sphinx-doc.org/) · [Repository](https://github.com/sphinx-doc/sphinx)
- [Sphinx-Needs Documentation](https://sphinx-needs.readthedocs.io/) · [Repository](https://github.com/useblocks/sphinx-needs)
- [tree-sitter Documentation](https://tree-sitter.github.io/tree-sitter/) · [Repository](https://github.com/tree-sitter/tree-sitter)
- [pytest Documentation](https://docs.pytest.org/) · [Repository](https://github.com/pytest-dev/pytest)
- [Typer Documentation](https://typer.tiangolo.com/) · [Repository](https://github.com/fastapi/typer)
