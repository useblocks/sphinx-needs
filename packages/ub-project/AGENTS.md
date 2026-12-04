# AGENTS.md — packages/ub-project

The delta for this package. Everything repository-level — the workspace layout, the
commands, the lock, lint/format/type-check configuration, the release recipe, the pull
request requirements — is in the ROOT [`AGENTS.md`](../../AGENTS.md), and this file does
not repeat it.

## What it is

The shared reader for `ubproject.toml`: finding and loading the file, selecting a table,
anchoring relative paths, following `extend` (the chain of files a project inherits from,
merged with ubCode's rule per table, each value's origin recorded), the `[variants]` table
with its `[needs] variant_data*` fallback, and the one copy of the variant-data merge. Its
consumers will be the four Sphinx extensions in this repository, one pull request each
after its first release, and — through the conformance corpus, which it is to vendor —
ubCode.
[`design/reading-contract.md`](design/reading-contract.md) is the normative specification;
read it before changing behaviour.

## Layout

```text
pyproject.toml            # `[project]` and `[build-system]` ONLY; `tomli` below 3.15 alone
README.rst · LICENSE
src/ub_project/
├── __init__.py           # the public API, re-exported; `__version__`
├── _toml.py              # the one TOML import: `tomllib` from 3.15, `tomli` below
├── project.py            # find / load / select / anchor, and `ProjectConfigError`
├── extend.py             # `load_project`: the `extend` chain, `MERGE_RULES`, origins
├── variants.py           # `read_variants` / `read_project_variants`, `Diagnostic`, the codes
├── variant_data.py       # validate / load / deep_merge / resolve
└── py.typed
tests/
├── test_*.py             # one module per source module, plus the two below
├── test_conformance.py   # runs the corpus and pins its case count
├── test_imports.py       # the import fence: stdlib plus what the manifest declares
└── fixtures/ubproject_reading_conformance.toml
docs/changelog.rst        # the sphinx-mounts convention: an `Unreleased` section
design/reading-contract.md
```

There is no documentation site and no command line: the package has consumers, not users.

## Commands

```bash
uv run poe test-ub-project              # the suite (no sphinx axis: it has no Sphinx)
uv run poe import-check-ub-project      # import every module from the built wheel
uv run poe build-ub-project             # sdist + wheel into dist/ub-project
```

## Rules

- **Standard library only, plus the TOML 1.1 backport below 3.15.** No Sphinx, no
  docutils, no sibling member — not as a dependency and not as an import; `tomli` is the
  one dependency, read only through `_toml.py`, and goes when 3.14 is dropped.
  `tests/test_imports.py` imports every module in a fresh interpreter and fails on anything
  outside the standard library and the distributions the manifest declares for that
  interpreter; CI's `toolchain-free` job runs this suite where Sphinx is not installed, and
  on Python 3.15, where `tomli` is not.
- **Mechanisms, not policy.** Nothing here logs, reads a Sphinx config, handles `-D` or
  `-c`, or decides discovery. Findings are returned as `Diagnostic` values and failures
  raised as `ProjectConfigError`; the consumer decides what either is worth.
- **The corpus is canonical here.** `tests/fixtures/ubproject_reading_conformance.toml` is
  the contract ubCode is to vendor byte-for-byte. Change it only together with the behaviour,
  `design/reading-contract.md` and `EXPECTED_CASE_COUNT`, and say in the pull request that
  ubCode owes a re-vendor. `.gitattributes` and the taplo/yamlfmt excludes protect its
  bytes; never reformat it.
- **Tests build paths with `Path`**, never `"a/b"` literals, and read and write text with
  an explicit `encoding`, so that it holds on Windows too — its consumers' suites run
  there, and ubCode's users are on every platform.
- **The merge rules mirror ubCode's code, not its documentation.** `MERGE_RULES` in
  `extend.py` is one declarative table, each row citing the ubCode `ExtendConfig` impl it
  mirrors; section 11.3 of the contract is its prose. Change a row only after reading
  the Rust, and only together with its test in `tests/test_extend.py::TestMergeRules`.
- **A release re-floors every consumer.** Once the extensions depend on this package, each
  release of it rewrites their `ub-project>=` floor (`propagate_floors.py`) and shows them
  as pending in `poe release-plan`. Batch changes accordingly.
