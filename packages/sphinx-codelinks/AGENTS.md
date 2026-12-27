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
declares it as a **runtime** dependency with a tight floor (`sphinx-needs>=9.4.0,<10`,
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
                        #   preproc-compile-command-filter.md: the libclang engine's rule table
                        #   data-entities.md: where a C or C++ marker above a macro, typedef or variable goes

src/sphinx_codelinks/   # Main source code
├── __init__.py         # `__version__` (public, in `__all__`) and the Sphinx `setup()`, imported
│                       #   on first access: importing the package loads no Sphinx (test_lean_imports.py)
├── cmd.py              # CLI commands using Typer
├── config.py           # Configuration dataclasses + TypedDicts, and the TOML loader, `load_codelinks_table`
├── logger.py           # Logging utilities
├── needextend_write.py # Write RST files with Sphinx-Needs directives (`write rst`, deprecated)
├── analyse/            # Code analysis module
│   ├── analyse.py      # Main analysis orchestration
│   ├── id_list.py      # The ID-list grammar: the need ids after a reference marker
│   ├── entity.py       # What a marker is attached to: entity kinds, trivia, wrappers, `describe_entity`, `semantic` and `render_semantic`
│   ├── models.py       # dataclasses/TypedDicts/Enums for analysis results
│   ├── multiline_parser.py # Multi-line needs: comment runs, prefixes stripped by comment kind, the block grammar
│   ├── oneline_parser.py # One-line comment parser
│   ├── projects.py     # Project-specific analyzers (C++, Python, etc.)
│   ├── references.py   # `NeedIdRef`: an @need-ids reference as plain, JSON-able data
│   ├── utils.py        # Analysis utilities, including the git-root helpers
│   └── preproc/        # the OPTIONAL libclang engine -- see below (toolchain.py: a sysroot derived from the compiler's path; specs.py: the `--specs` files it reads)
├── source_discover/    # Source file discovery
│   ├── config.py       # Discovery configuration
│   └── source_discover.py # File discovery logic
└── sphinx_extension/   # Sphinx extension components
    ├── source_tracing.py # Main Sphinx extension setup
    ├── html_wrapper.py  # HTML output wrapper for traced source
    ├── string_links.py  # The URL fields' needs_string_links entries
    ├── need_id_refs.py  # Keep @need-ids records in the env; attach them to needs
    ├── rediscovery.py   # Scope fingerprints, config-only scan, the env-get-outdated/env-updated handlers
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

### libclang is optional, and 56 tests depend on it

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

**Both runs are green, and only the first tested the engine.** The four modules that need
it carry `pytest.importorskip("clang.cindex")`, so a run without the group skips politely
rather than failing — which means a task or a CI line that quietly lost the group would
look like a pass. (CI is fenced: the Extensions cell asserts `import clang.cindex` right
after its sync.) If you are changing anything under `analyse/preproc/`, check that nothing
skipped.

The summary prints **26 skipped**, not 56: three of the four guards are module-level
`pytest.importorskip`, which pytest reports as one skip per module and never collects the
tests inside. 56 is how many test cases stop running.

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

`load_codelinks_table` in `config.py` is ub-project's `load_project` +
`ProjectChain.check_types` + `merge` + `select_table`, and both readers call it; `src/`
imports no `tomllib`. It follows the file's top-level `extend` from the path AS GIVEN (both
readers pass it unresolved, so a symlinked file's `extend` joins at the link's directory, as
ubCode's), holds every file of the chain to `CODELINKS_KEY_TYPES` on its own (ubCode's
per-file typed read: a base's wrong-typed value is refused even where the child replaces
it; raised as `CodeLinksKeyTypeError`, which the Sphinx hook lets stop the build -- the
fatal route a wrong-typed key always took there -- while every other `ProjectConfigError`,
`codelinks` not a table included, is the warning of a file it cannot use), and takes `[codelinks]` WHOLE from the nearest file that has one (ub-project's
`MERGE_RULES`). It returns a `CodeLinksTable`: the chain's files, the raw table (or `None`)
and its `origin` and `directory` (`MergedProject.directory`, with the caller's
`named_directory` for a table the named file sets). Relative paths are anchored with
ub-project's `anchor` where they are used, never in the loader: the CLI at
`table.directory` (the config's own directory as given, or the base's), and the Sphinx hook
sets `src_trace_config_from_toml` to the origin's path for an inherited table -- before the
table's own keys, so a `config_from_toml` inside the table still wins -- so `config_base_dir`,
the one use-site anchor, needs no second input and a table that moves to another file of
the chain re-reads the environment (the confval is `rebuild="env"`). Never re-implement the
chain walk, the merge or the per-file types here: they are ub-project's. (`click` is no
longer a dependency and `typer` is no longer capped — the changelog's 2.0.0 entry says why.)

## Documentation

`uv run poe docs-codelinks` (and `docs-codelinks-clean`). `-nW --keep-going`, no renderer:
these docs draw no diagrams, so unlike `docs-needs` there is no `dot`, `java` or plantuml
to install. They DO need two things a normal checkout has and a stripped one may not:

- **a git remote and a readable git directory.** `src-trace` turns every traced source line
  into a blob link at the current rev, read out of the git directory's `config` and `HEAD`.
  Worktrees are handled (`_git_dir` / `_git_common_dir` in `analyse/utils.py`); a checkout
  with no `origin` is not, and the build fails under `-nW` with five
  `[codelinks.git_remote]` warnings. Every git file is read through `_read_git_text` and
  every kind probe is `os.path`'s (never pathlib's, which re-raise `EACCES` below Python
  3.14); a file that is there and cannot be read raises `GitUnreadable`, which
  `read_git_state` warns about once per analysis, and `SourceAnalyse`'s `git_states` memo
  (`rediscovery.git_states`, reset at `env-before-read-docs`) makes it once per project per
  build.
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
    :return: The URL, or ``None`` if no link is derived for the host.
    """
    ...
```

## Testing Guidelines

`uv run poe test-codelinks` (trailing arguments go to pytest), and
`test-codelinks-sphinx7/8/9` for one matrix cell each. Snapshots:
`uv run poe test-codelinks --snapshot-update`. `uv run poe test-codelinks -m "not libclang_audit"`
leaves out the libclang audit (1240 cases, a Python process each, about half of the suite's time at `-n 4`), as
CI's sphinx-7 and sphinx-8 Extensions cells do (`codelinks-libclang-audit` in `test-extensions.yaml`).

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
| `env-before-read-docs` | `prepare_env()`                | Initialize timing and debug filters; keep the documents to be read   |
| `env-get-outdated`     | `find_outdated_scopes()`       | Re-read documents whose scope's files, or skipped needs' owners, changed |
| `env-purge-doc`        | `purge_doc()`                  | Drop a re-read document's `@need-ids` records, scopes and source pages |
| `env-merge-info`       | `merge_info()`                 | Take over the records, scopes and source pages a `-j N` worker read, and its header units |
| `env-updated`          | `find_affected_documents()`    | Scan config-only projects; return documents whose needs' refs changed |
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

6. **`@need-ids` references: a record, a store, an attach.** The record is `NeedIdRef` (`analyse/references.py`): plain data with a root-relative POSIX path and its `root`, round-tripping through JSON — the exchange seam, so a pre-analysed input file can later produce the same records, for the remote half (`local_url` is build-local; `from_dict` ignores unknown keys and checks the invariants). `src-trace` turns its analysis' references into records for projects past the gate, `need_id_refs_marker_fields()` (marker → field: a marker table's `field`, else the project's `ref_url_field`; empty when nothing is attached), and keeps them on the env attribute `codelinks_need_id_refs`, keyed by the host document (purged and merged with it). `attach_need_id_refs()` (`sphinx_extension/need_id_refs.py`) takes records, needs and the project → marker → field and project → root mappings from configuration, and nothing else, gives each record the field of its `marker`, dedupes on `(root, path, lineno, need_id)` within a field — the root from the `roots` mapping, configuration like `fields`, never in the record; where two projects trace one file under two roots each keeps its link, but equal texts are one entry and a local link gives way to a remote one — writes nothing where `holds_urls(need type, field)` says the field is no list of strings on the need's type, and reports the pair, resolves ids through `resolve_need_id()` alone, and runs at sphinx-needs' `needs-before-post-processing` — after every need is read, before `needextend`, so a user's extend of the field wins. Never attach at `needs-before-sealing`, never through the extends store, never on `_source`.

   **Rediscovery and config-only mode: two more stores, two more handlers** (`sphinx_extension/rediscovery.py`). Each directive records its scope and a fingerprint of the discovered files (POSIX path, mtime, size — no parsing) in `codelinks_src_trace_scopes`, keyed by host document like the records; the `env-get-outdated` handler re-walks every scope and returns the documents whose fingerprint changed, because a file ADDED to a scope is a dependency of nothing -- and those whose `ScopeRecord.pending` no longer holds, for the same reason: a file a C/C++ parse did not find (`analyse/pending.py`, #2584), which a config-only scan and a header unit record keep too -- and those whose `ScopeRecord.toolchains` would be derived differently now: a toolchain installed, removed or moved beside a compiler an entry names (`analyse/preproc/toolchain.py`), which changes a parse's arguments and nothing on any dependency's list, and which a config-only scan keeps too. The scope store is also the ownership rule: a gated project no scope names is config-only, and the `env-updated` handler (main process, after every read and merge — the one point where ownership is exact) scans its whole `src_dir` through the directive's own discovery, preparation and record builder into `codelinks_config_only_refs`, keyed by project (never purged or merged; cleared when `env.config_status != CONFIG_OK`; re-analysed only when the fingerprint changes). Discovery never traces build output: `builder_inited` (every builder, every build) writes `.ignore` (`*`) at the root of the output and doctree directories, which the `ignore` walker honours whenever `gitignore` is on, git repository or not — so the source copies, Sphinx's `_downloads/` copies and sibling builders' trees all stay out; and `exclude=build_output_dirs(app, parents=not gitignore)`, passed by all three callers, skips the output and doctree directories always and, for `gitignore = false` projects only, each one's parent when it lies strictly inside `app.srcdir` (sibling builders' `_build/<builder>`). Nor a file that resolves outside the project's `src_dir`, the root every record and copy is relative to (#2062): `discover_scope` passes `src_dir` to `SourceDiscover` as its `boundary` (a `:directory:` scope's own directory is narrower), which drops such a file with a `codelinks.outside_src_dir` warning once per scope read — never from the `env-get-outdated` re-walk (`warn=False`), or a re-read scope warns twice; a config-only project, walked every build, warns every build — and `project_analysis.configured_git_root`, the one function both the analysis and the attach's `project_root` call, ignores a `git_root` that `config.git_root_problem` rejects (it does not contain `src_dir`; `codelinks analyse` applies the same check). The scan never creates needs. `effective_refs()` is the one list of records: the `env-get-outdated` handler takes it first (the previous build's), the `env-updated` handler compares it after the scan and returns the documents holding a need whose references changed (else, after a re-analysis, the root document) — Sphinx writes them without reading them and pickles the environment, which it does only when that list or the read set is non-empty — and the one attach call uses it. Never move the scan to `env-before-read-docs`: a build that reads nothing does not pickle what was stored there.

   **One-line parser warnings are reported by the directive, at the source line** (`report_oneline_warnings` in `directives/src_trace.py`, right after the analysis): one subtype, `codelinks.oneline`, for every kind, the kind leading the message (a need Sphinx-Needs refuses in `render_needs` too, its `InvalidNeedException` type leading), located like the `need_id_ref` and `duplicate_need` warnings. The config-only scan reports none of them (it creates no needs; ubCode's config-only pass ignores them too) except `codelinks.id_list_changed`, the migration aid of the ID-list grammar, which is about the references it does attach (`report_analyse_warning` in `rediscovery.py` types every one), and the CLI prints them to the console. On a one-character start sequence a line without the field separator, where more than one field is required, is not a marker (`oneline_parser`, ubCode's rule). These docs trace this package's own sources, docstrings included, on an `@` style under `-nW`: a docstring or comment line that starts with `@` and holds a comma is a marker, and a malformed one fails the docs build.

   **The source copies and pages are build state** (`SourcePage`, `sphinx_extension/project_analysis.py`: the analysed file's absolute path, the copy's outdir-relative POSIX target, and `(line, docname, need id)` anchors). The directive records one per file a created need or a local reference URL names, in `codelinks_source_pages` keyed by host document (purged and merged like the records); a config-only project's ride in its `ConfigOnlyScan.pages` (default `()`, so an older pickle loads). `setup()` declares `"env_version"` (1 since the page records, 2 since the code hop, 3 since its qualified name, 4 since the reference-marker matching rule and the marker fields, 5 since the libclang engine applies a compilation database as the build does, 6 since it passes clang's builtin headers, 7 since it leaves an entry's `--` out, 8 since it reads the target an entry declares, 9 since a file whose target it cannot read is read as written, 10 since a header is read through every compilation-database entry that includes it, and the environment keeps what each entry contributes in `codelinks_header_units`, 11 since a header no entry includes leaves out only the arms its `[preprocessor]` table decides, 12 since the target decision each unit records carries the system headers its parse was given, the `[preprocessor] sysroot` setting for a cross target, 13 since a file outside every compilation-database entry is read in the language its suffix names, a `.c` file as C with `c_std` and a header in `header_language`, 14 since a scope record, a config-only scan and a header unit record keep where the files their parses did not find would have been found, 15 since the compile-command filter keeps behind `-Xclang`, `-Xpreprocessor` and `-Wp,` only what changes what is read, reads a `--config` file in its place through the same rules, and leaves out `-include-pch`, the driver's queries and the modules family, 16 since a header unit read as written keeps where its lexical closure looked for a file and found none, except on a line its own parse found a file for, and where its parse found none, 17 since the host check reads a Linux triple with no environment as `gnu` and an entry's `-isysroot` no longer keeps the `[preprocessor] sysroot` setting out of a parse for a target for which libclang reads the setting's sysroot beside the `-isysroot`, asked of libclang by an in-memory probe, 18 since an entry of a bare-metal GNU toolchain whose compiler is named with a directory and that has no `[preprocessor] sysroot` setting reads the C library beside its compiler (`analyse/preproc/toolchain.py`, `sysroot_source` `compiler`), and a scope record and a config-only scan keep what each compiler derived (`toolchains`), which `_scope_changed` derives again, 19 since a Doxygen command line in a C, C++, C# or Go `/**`, `/*!`, `///` or `//!` comment is a `doxygen_tag` warning rather than a need (`is_doxygen_comment`, `analyse/entity.py`), 20 since such an entry's `--specs=NAME` words are read from the toolchain, for an Arm EABI one only, in the places GCC 13.2 searches (`analyse/preproc/specs.py`: a spec file that changes no header, or changes them only in `nano.specs`' way, lets it derive, and `nano.specs` adds `include/newlib-nano` first), and a scope record and a config-only scan keep what each spec file gave (`spec_files`), which `_scope_changed` reads again, 21 since a reference marker's ids are read by the ID-list grammar (`analyse/id_list.py`: `[`, `]` separate like `,` and whitespace, a `( … )` or `{ … }` span is dropped, braces right after the marker hold the ids), 22 since the git root of a `src_dir` that is itself a work tree's root is that work tree, not an enclosing repository's, 23 since a marker before a C++ `friend` declaration or definition of a function with a plain name is attached to that function, named in its namespace, and before a qualified friend or one the grammar misreads still to the class around it (`friend_declaration` in `WRAPPER_TYPES` and `_cpp_friend_wraps`, `analyse/entity.py`), 24 since a `*` then a tab is a block comment's line leader, so a multi-line need behind such leaders is a need rather than a `multiline_need_header` refusal (`_LEADER`, `analyse/multiline_parser.py`), 25 since a C or C++ marker above or trailing a macro, a `typedef` or `using` alias, a variable outside every function body or a type nested in a class is attached to that data entity rather than to nothing or the namespace or class around it (`cpp_data_target`, `analyse/entity.py`; `design/data-entities.md`), 26 since a C or C++ marker directly above an `#if`, `#ifdef` or `#ifndef` that wraps one declaration is attached to that declaration rather than to nothing (`cpp_wrapped_item`, `analyse/entity.py`; `design/above-a-conditional.md`), 27 since a function prototype whose only unread part is one bare identifier between its parameters and the `;` (`void f(int a) EXPORT;`) counts as such a declaration (`_cpp_items`, `analyse/entity.py`), 28 since a marker directly above a stray `#endif` or `#else` is no longer attached across it to the declaration of the `#if` after it (`across_conditional`, `analyse/utils.py`), 29 since a link names the repository its file is in, one nested below `src_dir` included, rather than the project's (`SourceAnalyse.repository`, #2735)) so that Sphinx discards an older environment (one full read after an upgrade); bump it when a stored record changes shape, or when the same sources would now be extracted differently (records of unchanged documents, and config-only scans of unchanged files, are otherwise kept). Nothing is copied at read time: `generate_code_page` copies and pages the union (`effective_pages()`, the selection `effective_refs()` makes, one page per target with every record's anchors) on every HTML build where it is not up to date — a copy (`shutil.copyfile`, then `os.utime` to the source's times — not `copy2`, whose read-only mode would make the copy unwritable) when missing or its size or mtime differs from the source's; a page when its copy was written, its `get_outfilename` file is missing, or a document that records it now (an anchor) or did before (its target) was purged this build (`rediscovery.purged_documents` / `purged_targets`, kept by `purge_doc` before it pops the store: `env-purge-doc` fires for every document read, added, changed or removed) — resolving each `[docs]` link with `app.builder.get_relative_uri` — so a cleaned output, a second builder on shared doctrees and `-j N` all get their pages, and a non-HTML builder writes no copies. Never reintroduce a module-level registry: a worker's entries never come back, and a build that does not read the document never refills it.

   **One one-line need per id** (`SourceTracingDirective.defined_elsewhere`): before `create_need` the directive looks the id up in `get_needs_mutable()` -- the marker's id, or the one sphinx-needs would generate (`would_be_id`: Sphinx-Needs' public `generate_need_id`, the derivation `create_need` uses) -- and an existing need owns it: another directive's, a hand-written or an imported one; the directive skips the marker with one `codelinks.duplicate_need` warning. Whichever definition is read first keeps the id: codelinks never takes an existing id over, and a hand-written need read later is refused by sphinx-needs itself. Never let codelinks win over an existing need, with one exception: a need of a document this build has yet to read is the previous build's and is replaced (`rediscovery.is_unread`: the documents `env-before-read-docs` names, each leaving when it is purged -- a module-level `WeakKeyDictionary`, never pickled, inherited by `-j N` workers, where it is empty because the main process purges every document before forking), which makes a serial build agree with a fresh one on the earlier-sorting owner. Each skip is kept in the scope record's `deferred` (`(need id, owner)`; default `()`, so an older pickle loads), and `find_outdated_scopes` returns the skipping document when an owner is changed, removed or re-read for its scope, so the need moves. Across `-j N` workers sphinx-needs' merge keeps the first and warns `needs.duplicate_id`.

   **Multi-line needs are records, rendered through `ingest_need_record`** (`render_needs` and `ingest_multiline` in `directives/src_trace.py`). They join the one-line needs in ONE list, sorted as the analysis sorts one-line needs (a block by its open line), and take the same id, one-need-per-id, URL and source-page steps; a block's URLs and `[docs]` anchor are its open line. Each block is one `ingest_need_record` call: the record limited to the need directive's options and the project's extra and link fields (`multiline_record`, which also converts `jinja_content` and refuses an empty `id`), its content in the markup its `doctype` names, anchored at the body's source line through `content_source`, the need recorded at the directive like a one-line need. `needimport`'s two exceptions apply: a block rendered through a template (its own, or the project's default or predicate) and a markup no parser claims are parsed as the page's markup, the second warned once per directive and markup. Never pass a block's options to the record unfiltered: `ingest_need_record` takes needs.json values, a block holds directive strings, and a key such as `parts` crashes `generate_need` (#2165). Every warning about a block's own content or options, the analyser's included, is `codelinks.multiline_need`; a skipped duplicate is `codelinks.duplicate_need`, as for one-line needs; the unclaimed-markup warning sits at the directive. The fallback re-ingests in the PAGE's suffix so the body keeps its `content_source` anchor.

   **Every need records its code hop** (`code_hop` and `SourceTracingDirective._need_source` in `directives/src_trace.py`). One-line and multi-line needs alike are created with `NeedItemSource.from_directive(self, first=(<code hop>,))`, so `lineno` is the directive's written line and the page (and an included file) follow the hop. The hop is `kind="code"`, `origin=None`; `physical` is the analysed file under the `"srcdir"` root (`_code_physical`, Sphinx-Needs' private `physical_for` recomputed here because `src/` imports no private Sphinx-Needs name, and `tests/test_source_hops.py` holds the two equal) with the marker's 1-based lines (a one-line need's row + 1 for both, a multi-line need's `source.start.line` / `source.end.line`); `semantic` is `scope.semantic` as given, each part's `kind` and `name` plus a `trait` extra, `None` without a named entity; `language` is `scope.language`, else `scope_language(comment_type, path)`. The kinds describe and are read with `language`; a code hop's identity is `name_chain(semantic, language)` (names, the `trait`, Python's `<locals>` implied by the kinds), never the parts' `(name, extras)` alone. `mechanism` and the entity's own `scope.start` / `scope.end` are not on the hop (additive later). `lineno_content` and `parser_lineno` stay the directive's own line, through the public constructor: a body parsed at the page without a `content_source` is the marker's, not the directive's content, and `from_directive` would anchor it after the directive's block, a line the page may not have. Hops are provisional and reach no needs.json; an incremental build compares a need's source without its lines, so a marker that only moves adds no re-write (its URL fields, which name the line, still do). `env_version` was 2 when the hop landed: bump it again when the stored source changes shape.

7. **A link names the repository its FILE is in** (#2735). A submodule, a nested clone or a linked work tree below `src_dir` is a repository of its own; the rule is the user's page, `nested_repositories` in `docs/components/configuration.rst`. `SourceAnalyse.repository` is the one place that is decided, for every link and for a multi-line record's `source`, and `SourceAnalyse.fill_pattern` the one place a `remote_url_pattern` is filled, `codelinks analyse`'s and the build's (`url_context` only says whether the project's pattern fills at all). `GitStates` (`analyse/utils.py`), the memo `rediscovery.git_states` keeps per build, looks at each directory once and reads each nested repository once, silently: the warning belongs to a link left out, once per project and nested repository. The project's OWN look-up (`find_git_root`, `read_git_state`) is another thing: it stops at any `.git` directory and warns when it reads, where the nested one asks git's own test of the directory (`_is_git_directory`) and stops at any `.git` file. `git_root`, `project_path` and `git_commit_rev` are the PROJECT's: its root names a file in messages, orders references and decides what a project file is. Never form a link from them; `tests/test_nested_repositories.py` holds other modules to that.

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
- the TOML loader is `load_codelinks_table` (ub-project's `load_project` + `check_types` + `merge` + `select_table`),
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
  `NeedIdRefs`, `MultilineNeed`)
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
   (`source_discover/config.py`); `default_exclude_for_comment_type` if it needs one. A
   further spelling of a member (`csharp` for `cs`) goes in `COMMENT_TYPE_ALIASES` alone:
   the two configuration objects resolve it, so no table is keyed by one.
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
