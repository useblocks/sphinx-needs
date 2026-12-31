# AGENTS.md

Guidance for AI coding agents working on this repository. It is a
[uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/). Each distribution
lives under `packages/<distribution-name>/`, and the repository's own tooling is a further,
virtual member in `tools/`. The root is a project named `sphinx-needs-workspace` that is
**never built and never published** (`[tool.uv] package = false`, no `[build-system]`): it
exists to depend on every member, to own the dependency groups they share, and to hold
repository-level policy. **Assume the working directory is the
repository root**; every command below is written for it.

Each package has its own `AGENTS.md` with the detail for that package — start with
[`packages/sphinx-needs/AGENTS.md`](packages/sphinx-needs/AGENTS.md), which carries the
extension's architecture. The `CLAUDE.md` next to each `AGENTS.md` is a one-line shim that
imports it (Claude Code reads `CLAUDE.md`, not `AGENTS.md`): edit the `AGENTS.md`, never
the shim.

## Where things are

| what you are changing | where it lives |
|---|---|
| sphinx-needs' behaviour | `packages/sphinx-needs/src/sphinx_needs/` |
| its tests | `packages/sphinx-needs/tests/` |
| its documentation | `packages/sphinx-needs/docs/` (changelog: `docs/changelog.rst`) |
| sphinx-mounts' behaviour, tests, documentation | `packages/sphinx-mounts/{src/sphinx_mounts,tests,docs}/` — start at [`packages/sphinx-mounts/AGENTS.md`](packages/sphinx-mounts/AGENTS.md) |
| sphinx-codelinks' behaviour, tests, documentation | `packages/sphinx-codelinks/{src/sphinx_codelinks,tests,docs}/` — start at [`packages/sphinx-codelinks/AGENTS.md`](packages/sphinx-codelinks/AGENTS.md) |
| sphinx-test-reports' behaviour (the Sphinx extension), tests, documentation | `packages/sphinx-test-reports/{src/sphinx_test_reports,tests,docs}/` — start at [`packages/sphinx-test-reports/AGENTS.md`](packages/sphinx-test-reports/AGENTS.md); its `docs/` are ub-test-reports' too |
| ub-test-reports' behaviour (the converter, the pytest plugin, the parsers, the `[test_reports]` model — no Sphinx), tests | `packages/ub-test-reports/{src/ub_test_reports,tests}/` — start at [`packages/ub-test-reports/AGENTS.md`](packages/ub-test-reports/AGENTS.md) |
| how every tool reads `ubproject.toml` — finding, anchoring, `[variants]`, the variant-data merge | `packages/ub-project/{src/ub_project,tests,design}/` — start at [`packages/ub-project/AGENTS.md`](packages/ub-project/AGENTS.md) |
| how a needs.json is read — the envelope, `format_version`, selecting a version, the records and their findings (the record of the format) | `packages/ub-needs-exchange/{src/ub_needs_exchange,tests,design}/` — start at [`packages/ub-needs-exchange/AGENTS.md`](packages/ub-needs-exchange/AGENTS.md); sphinx-needs' `needimport` and `needs_external_needs` read through it, while the writer, the builder's `needs_file` and the readers' ingest policies are still sphinx-needs' (`needsfile.py`, `api/need.py`) |
| sphinx-ai-index's behaviour (the `ai_docs_index.json` every docs site here publishes, and the `page-summary` directive), tests, the JSON contract | `packages/sphinx-ai-index/{src/sphinx_ai_index,tests,design}/` — start at [`packages/sphinx-ai-index/AGENTS.md`](packages/sphinx-ai-index/AGENTS.md) |
| sphinx-ub-directives' behaviour (directive presets, declared template directives and `ub-template`, configured in `conf.py` or `ubproject.toml`), tests, documentation, the contract | `packages/sphinx-ub-directives/{src/sphinx_ub_directives,tests,docs,design}/` — start at [`packages/sphinx-ub-directives/AGENTS.md`](packages/sphinx-ub-directives/AGENTS.md) |
| the fixtures, helpers and renderer resolution three suites share | `packages/sphinx-needs-testkit/` — a member this repository never publishes, installed through the root's `test` group and loaded by each suite's `tests/conftest.py` as a pytest plugin |
| the conformance corpora | `packages/sphinx-needs/tests/conformance/` (needflow) and `packages/sphinx-mounts/tests/fixtures/variant_condition_conformance.toml` (variant conditions), whose repository of record is ubCode, and `packages/ub-project/tests/fixtures/ubproject_reading_conformance.toml` (reading `ubproject.toml`) and `packages/sphinx-needs/tests/fixtures/derive_conformance.toml` (declared derived fields: each case a project, run by `tests/test_derive_conformance.py`) and `packages/sphinx-needs/tests/fixtures/field_declaration_conformance.toml` (fields per need type: each case a project, run by `tests/test_field_declaration_conformance.py`; both runners share `sphinx_needs_testkit.conformance`) and `packages/sphinx-needs/tests/fixtures/filter_conformance.toml` (the portable filter language: each case a project and its filter strings, run by `tests/test_filter_conformance.py`, which asserts the answer, the tier, and the fast path against `eval` need by need) and `packages/sphinx-needs/tests/fixtures/need_templates_conformance.toml` (need templates -- `:template:`, `:pre_template:`, `:post_template:`, `:jinja_content:` -- each case a project with its `.need` files, run by `tests/test_need_templates_conformance.py`) and `packages/sphinx-needs/tests/fixtures/parts_conformance.toml` (need parts: each case a project, run by `tests/test_parts_conformance.py`; its prose half is `packages/sphinx-needs/design/parts-contract.md`) and `packages/sphinx-needs/tests/fixtures/stylesheet_conformance.toml` (what a style class means for a diagram node: each case a project, run by `tests/test_stylesheet_conformance.py`) and `packages/sphinx-needs/tests/fixtures/link_look_conformance.toml` (how a diagram draws the edges of a link type: each case a project, run by `tests/test_link_look_conformance.py`) and `packages/sphinx-needs/tests/fixtures/resolved_model_conformance.toml` (what a configuration resolves to per need type: each case a project and its model, run by `tests/test_resolved_model_conformance.py`) and `packages/ub-needs-exchange/tests/fixtures/needs_json_reading_conformance.toml` (reading a needs.json) and `packages/ub-needs-exchange/tests/fixtures/need_id_conformance.toml` (the need-id grammar: splitting an id at `::`) and `packages/sphinx-mounts/tests/fixtures/mount_mapping_conformance.toml` (the mount mapping: each case a `ubproject.toml` and a file tree, run by that package's `tests/test_mount_mapping_conformance.py`; its prose half is `packages/sphinx-mounts/design/mapping-contract.md`, whose section 11 rows its `ubcode` markers cite), and `packages/sphinx-ub-directives/tests/fixtures/directive_presets_conformance.toml` (directive presets) and `packages/sphinx-ub-directives/tests/fixtures/template_directives_conformance.toml` (template directives: each case a project, run by that package's `tests/test_*_conformance.py`), whose record is THIS repository and which ubCode is to vendor — all shared byte-for-byte; beside them `packages/ub-needs-exchange/tests/fixtures/needs_json_2a2_draft_conformance.toml` (reading the draft needs.json `2a2`, run by that package's `tests/test_draft_conformance.py`), which is NOT shared: its header says it is that package's own until the draft's shape settles; do not reformat any of them (`.gitattributes` plus the yamlfmt and taplo excludes protect them) |
| a package's metadata, dependencies and extras | `packages/<pkg>/pyproject.toml` |
| dependency groups (`test`, `benchmark`, `sphinx-7/8/9`, `typing`) | the root `pyproject.toml` — they are shared, and a group cannot be composed across the root/member boundary |
| lint, format, type-check, pytest and task configuration | the root `pyproject.toml` |
| the lock | the root `uv.lock` — one lock for the whole workspace |
| hooks | the root `.pre-commit-config.yaml` — one config; anything triggered by `uv.lock` has to live here |
| the repository's own tooling | `tools/` — the workspace fences and the release plan |
| the PlantUML renderer | `vendor/plantuml/` — `pin.toml` (version + sha256, the one place either is written), the committed `plantuml-<version>.jar` it names, and a `README.md`. `uv run poe verify-plantuml` fences the two against each other |
| the useblocks look of the furo docs sites | `docs-theme/` — a local Sphinx extension, `ub_docs_theme.py`, with the `static/ub-furo.css` and `templates/side-github.html` it adds to a furo build; a directory, not a package, and its `README.md` says why. Each furo site's `docs/conf.py` loads it from the checkout when the directory is there (an sdist has none, and falls back to plain furo); a rule only one site needs stays in that site's own `_static/` |
| CI | `.github/workflows/`, and `.github/scripts/` for the four scripts that must run *inside* a CI environment |
| the docker image | `docker/` — a repository-level deliverable, like the workflows |
| Read the Docs | sphinx-needs: `.readthedocs.yml`, and it stays at the root under that exact name — the configuration path applies to every version, so moving it makes older tags unbuildable. sphinx-mounts: `packages/sphinx-mounts/.readthedocs.yaml`, sphinx-codelinks: `packages/sphinx-codelinks/.readthedocs.yaml`, sphinx-test-reports: `packages/sphinx-test-reports/.readthedocs.yaml`, and sphinx-ub-directives: `packages/sphinx-ub-directives/.readthedocs.yaml`, each of which its own RTD project points at; every path inside those is relative to the REPOSITORY root, not to the file. ub-test-reports has no RTD project: it is documented on sphinx-test-reports' site, whose yaml installs it from the checkout first. ub-project has no docs site. sphinx-ai-index has no RTD project either: every `sphinx-*` site LOADS it, and each site's yaml pip-installs `packages/sphinx-ai-index` from the checkout before the package it documents, and lists it in its `post_checkout` skip filter. The runtime libraries are installed the same way: every yaml installs from the checkout, ahead of the package it documents, each workspace library that package (or sphinx-needs, where it is installed too) depends on at runtime -- `packages/ub-project`, and `packages/ub-needs-exchange` beside sphinx-needs -- and lists it in the same filter, since pip would otherwise take the release from PyPI and the build breaks the day the tree uses a name the release lacks. Every yaml whose site loads `docs-theme/` lists that directory in the same filter: RTD checks out the whole repository, so the `conf.py` finds it, but a pull request touching only it would otherwise skip the preview |

**`tools/` is the workspace's tooling — a virtual member, never released, whose manifest
declares the tooling's dependencies; `.github/scripts/` keeps only the checks that must
execute inside a specific CI environment.** The distinction is
what each script *inspects*. `tools/src/sn_tools/` holds the ones that read the manifests
before any environment exists — `check_workspace.py`, `release_plan.py`,
`propagate_floors.py` — plus `import_check.py`, which builds a member's wheel and imports
it in a throwaway environment outside every project one. They are run by path, never
imported (`uv run --no-project --with packaging python tools/src/sn_tools/<script>.py` in
CI for the two CI runs that way — `check_workspace.py` and `release_plan.py` — so a manifest
mistake is named rather than reported as a failed sync; `propagate_floors.py` is the release
engineer's, and CI never runs it). `.github/scripts/` keeps
`check_sphinx_cell.py` (it imports the cell's own sphinx), `check_typing_floor.py` (it runs
inside `.venvs/typing`), and `extract_benchmark_data.py` and `check_benchmark_regression.py`
(they run inside the benchmark job, and the CPU model the first records and the second
matches durations on is that runner's) — none of which could move without dragging a member into every matrix cell. `scripts/smoke_needs.py`
stays too: its whole point is to run outside every project environment.

The member is `[tool.uv] package = false`. That makes it **invisible to uv's workspace
selectors**: `uv build --all-packages` skips it, `uv build --package
sphinx-needs-workspace-tools` is refused ("is missing a `build-system`"), the lock records
`source = { virtual = "tools" }`, and `uv sync` installs its *dependencies* without
installing it (`import sn_tools` fails, which is correct — the tooling is run by path). So
nothing in this repository's workflows can build it.

**It is not a build prohibition**: `uv build tools/` (likewise `cd tools && uv build`) does not go through the selector at all
— with no `[build-system]`, PEP 517 says the default backend applies, uv runs
`setuptools.build_meta:__legacy__`, and a real sdist and wheel come out. Two things make the
member unreleasable, and neither is `package = false`:
`tools/src/sn_tools/release_plan.py` refuses a tag that names a virtual member — and since a
tag is the only thing that starts the release workflow, that is the fence, not a
belt-and-braces extra — and the manifest carries `Private :: Do Not Upload`, which PyPI
rejects on upload, for the by-hand path.

**`packages/ub-project` is a library every extension will depend on, and it depends on
nothing but the standard library**, plus `tomli` (its TOML 1.1 backport) below Python 3.15:
no Sphinx, fenced by its own `tests/test_imports.py` and by CI's `toolchain-free` job, which
runs its suite where Sphinx is not installed, and again on 3.15, where `tomli` is not. Its
contract is its conformance corpus (ubCode is to vendor it) plus `design/reading-contract.md`;
it decides no policy — discovery, warnings and `-D` stay with each consumer. sphinx-needs,
sphinx-mounts, sphinx-codelinks and ub-test-reports depend on it, so each release of it
re-floors all of them (`propagate_floors.py`).

**`packages/ub-needs-exchange` is the record of the needs.json format, and it depends on
nothing at all**: its reader, its contract (`design/exchange-contract.md`) and its
conformance corpus (ubCode is to vendor it), standard library only and fenced the same way.
CI's `toolchain-free` job runs its suite beside ub-test-reports' and ub-project's, and is
its only cell. It reads; what a project makes of a record — the ten-field table,
`id_prefix`, coercion — stays in sphinx-needs. sphinx-needs depends on it at runtime, so a
sphinx-needs release needs the tree's version of it on PyPI first, and each release of it
re-floors sphinx-needs.

**`packages/sphinx-ai-index` writes a file ubCode reads**: `ai_docs_index.json`, the page
index every `sphinx-*` docs site here publishes and ubCode's documentation search builds its
catalog from. That JSON is a contract whose other half lives in ubCode, and it is pinned in
`packages/sphinx-ai-index/design/json-contract.md` — a change to what the extension writes,
or to when, starts there. Every extension's `docs` extra depends on it, and
`release_plan.py` counts extras as edges: each release of it re-floors them all
(`propagate_floors.py`), and while it sits on a version PyPI does not have, none of them can
be released — so it is bumped in a release pull request that tags at once, never left on a
dev version.

**Naming: `sphinx-*` is a Sphinx extension; `ub-*` is a useblocks package that is not one**
— a tool (such as `ub-test-reports`, import `ub_test_reports`) or a library (such as
`ub-project`, import `ub_project`, or `ub-needs-exchange`, import `ub_needs_exchange`). The name does not say which of the two a `ub-*` package is; its README and
classifiers do. A `ub-*` library says in its README's first line that it is a library for
the sphinx-needs family which the extensions pull in, and carries no `Framework :: Sphinx`
classifier; a `ub-*` tool says it is a tool for the family, and carries none either. Their
poe tasks keep the whole name (`test-ub-project`, `test-ub-test-reports`): only `sphinx-` is
dropped.

## Commands

```bash
uv sync --frozen                      # every member, plus the shared test tooling
uv run poe                            # list every task with its help
uv run poe test-needs -k <expr>       # trailing words are appended to the task's command
uv run poe test-mounts                # the sphinx-mounts suite (bazel tests deselected)
uv run poe test-codelinks             # the sphinx-codelinks suite (adds the libclang group)
uv run poe test-reports               # the sphinx-test-reports suite
uv run poe test-ub-test-reports       # the ub-test-reports suite (no Sphinx needed)
uv run poe test-ub-needs-exchange     # the ub-needs-exchange suite, its corpus included (no Sphinx)
uv run poe test-ai-index              # the sphinx-ai-index suite (no renderer, no network)
uv run poe test-ub-directives         # the sphinx-ub-directives suite, both its corpora included
uv run poe lint                       # every prek hook over the whole tree
uv run poe typecheck                  # ty over every package, against the oldest supported sphinx
uv run poe typecheck-js-needs         # tsc over the vendored needstable.js (needs node)
uv run poe docs-needs                 # the furo docs build
uv run poe docs-mounts                # the sphinx-mounts docs build
uv run poe docs-codelinks             # the sphinx-codelinks docs build
uv run poe docs-reports               # the sphinx-test-reports docs build (renders; needs java + dot)
uv run poe docs-ub-directives         # the sphinx-ub-directives docs build
uv run poe smoke-needs                # build the wheel and test the built package (siblings from the tree)
uv run poe smoke-needs-published      # the same with ub-project & co. as PUBLISHED: the pre-release check
uv run poe verify-plantuml            # the committed PlantUML jar is the one its pin names
uv run poe fetch-plantuml             # download it -- a bump step; otherwise a hash check
uv run poe check-workspace            # the manifests agree with each other (Lint runs it)
uv run poe release-plan               # what is pending, in what order (advice; exits 0)
uv run poe bump <dist> --bump minor   # stamp a release: version, literals, floors, lock, changelog
uv run poe import-check-needs         # import the wheel against PyPI-resolved dependencies
uv run poe import-check-ub-test-reports  # the same for ub-test-reports (with its pytest extra)
uv run poe import-check-codelinks     # the same for sphinx-codelinks (with its libclang extra)
uv run poe import-check-ai-index      # the same for sphinx-ai-index
uv run poe import-check-ub-needs-exchange  # the same for ub-needs-exchange
uv run --frozen --no-sync pytest tools/tests -q   # the tooling's own tests
UV_PYTHON=3.12 uv run --no-sync poe test-needs-sphinx8   # one CI matrix cell
```

**The root `.python-version` decides which interpreter a bare `uv sync` uses**, and it says
`3.13`. It has to say something, because the default environment's sphinx follows the
interpreter: below Python 3.12 the lock resolves sphinx 8.2, so on such a machine `test-needs`
would quietly be a second sphinx-8 run and CI's "newest sphinx" canary would fail locally.
With the file there, none of that depends on the machine — uv downloads 3.13 if it does not
have it. pyenv reads the same file (asdf and mise only with their legacy / idiomatic
version-file setting enabled), so a pyenv user runs `pyenv install 3.13` once; until then
every pyenv shim reports the version as missing inside this repository. `UV_PYTHON=…`
**overrides** the file (measured: the environment variable wins for both `uv sync` and
`uv run`), which is how the per-cell commands above pick their interpreter, and how CI's
matrix cells do — `setup-uv`'s `python-version` input is documented as setting `UV_PYTHON`.
CI's Lint job (and the monthly `prek-update` and `uv-update` jobs) deliberately pass no
such input, so they run on the pin, and Lint asserts the series it got equals the file.

The machine needs `java` and graphviz's `dot` on `PATH` — the tests that render do not skip
without them, so install graphviz as CI does (`apt-get install graphviz`). Rendering in the
sphinx-needs suite is opt in: a `test_app` build draws no diagram unless its parameter dict
says `"plantuml": True`, so most of the suite runs without `java` at all, and the tests that do
render fail loudly without it. `docs-needs` and the sphinx-mounts suite still need a renderer.
**The PlantUML jar is committed**, once, at `vendor/plantuml/plantuml-<version>.jar` — the
version `vendor/plantuml/pin.toml` names — so a checkout renders and **nothing has to reach the
network**: not a CI job, not a Read the Docs build, not an offline machine, and not a sandboxed
session whose allowlist this repository cannot set. `uv run poe verify-plantuml` checks the file
against the pin (one sha256 of 30 MB, well under a second including `uv` and `poe` startup) and
is what CI's Lint job runs; `uv run poe fetch-plantuml` downloads the jar the pin names, which
is a **bump** step and otherwise the same hash check. **You will rarely run either by hand**:
every task that renders declares `fetch-plantuml` through `deps` — the sphinx-needs suites,
`docs-needs*`, `benchmark-needs` and the sphinx-mounts suites. The two SUITES resolve the jar
for themselves through the shared test layer; `docs-needs*` and `benchmark-needs` keep their
own hand-written copies of the same three-route chain in `packages/sphinx-needs/docs/conf.py`
and `packages/sphinx-needs/performance/performance_test.py`, and have to: a docs build and a
benchmark must not import a test-only member. `test-mounts-bazel` is the one task that still
needs `uses = { PLANTUML_JAR = "fetch-plantuml" }`, because its build runs in a Bazel sandbox
that cannot see `vendor/` — and `lint` declares `verify-plantuml`. `smoke-needs`,
`smoke-needs-published`, `test-needs-js` and the sphinx-mounts docs render nothing and declare
neither.

Both suites resolve a renderer through ONE function in the shared test layer, and **both
assert rather than skip** when it finds none: `PLANTUML_JAR` (an explicit choice, and an error when it names no file) →
the committed jar under `vendor/plantuml/` → a `plantuml` executable on `PATH` (`plantumlc`
first on Windows, whose chocolatey `plantuml` shim is a non-blocking `javaw` launcher). So
`PLANTUML_JAR=/any/plantuml.jar uv run poe test-mounts` still works and points both suites at
one renderer — as does an offline machine with `plantuml` installed from its package manager.
**To bump PlantUML**, edit `version` and `sha256` in `vendor/plantuml/pin.toml`, run
`uv run poe fetch-plantuml`, `git rm` the old jar and `git add` the new one, and edit
`ARG PLANTUML_VERSION` in `docker/Dockerfile` (a Dockerfile cannot read TOML; the duplication
is declared there), then re-run the renderer-heavy suites — `vendor/plantuml/README.md` has
the recipe, including the `http.postBuffer` a 30 MB push over HTTPS needs. An sdist carries
neither the jar nor the pin — `vendor/` is outside the directory flit builds the tarball from
— so a docs build out of the tarball takes the `PLANTUML_JAR` or `plantuml`-on-`PATH` route,
and a packager who runs the suite does so from a repository snapshot, where the jar, the pin
and the testkit all are. The sdist is ≈7.4 MB rather than 28.

**sphinx-test-reports is the two cases at once**: its SUITE needs neither renderer (no test
document carries a rendering directive, and the dead 8.6 MB jar its tests used to carry left
with the import; ub-test-reports' suite needs none either), while `docs-reports` DOES render — three `needflow` directives — so it needs
`java` and `dot`, and its `.readthedocs.yaml` keeps `apt_packages` where both SIBLING
extensions' have none. (sphinx-needs' own docs render too, and more: 48 needflow
directives.)

**sphinx-codelinks needs NEITHER renderer**: nothing in that package draws a diagram, its
docs build installs no `apt_packages` and its CI cell asks for graphviz only because it
shares a cell with sphinx-mounts. What it does need is `git` on `PATH` — its suite builds
real repositories and a real `git worktree` — and, for the tests behind the optional
preprocessor-aware C/C++ engine, the `libclang` wheel: a root dependency group,
`codelinks-libclang`, which every `test-codelinks*` task adds for you. Without it those
tests SKIP rather than fail, so a run that lacked it looks green.
`bazel` (or `bazelisk`) is the other optional binary — without it the `bazel`-marked tests
skip, and `test-mounts` deselects them anyway. The browser tests (`-m jstest`, which
`test-needs` excludes) additionally need a browser, and it is not a package: `uv run poe
install-browser` (`playwright install chromium`) fetches one per machine into
`~/.cache/ms-playwright` — `~/Library/Caches/ms-playwright` on macOS, or wherever
`PLAYWRIGHT_BROWSERS_PATH` points, which some prepared images set — measured at ~274 MiB
downloaded, 554 MB on disk, 27 s. It comes from `cdn.playwright.dev` and nothing else on
linux-x64, macOS and Windows: chromium and chrome-headless-shell are Chrome-for-Testing
builds there, and the driver pins that one host for them (`cftUrl` in its `coreBundle.js`),
so the three-mirror `PLAYWRIGHT_CDN_MIRRORS` list — where
`playwright.download.prss.microsoft.com` lives — is only consulted for the linux-arm64
build. A sandbox must allow `cdn.playwright.dev`; once the cache is warm nothing is
fetched, and `uv run poe test-needs-js --browser-channel chrome` drives a Chrome already on
the machine and downloads nothing.

**A browser already on the machine is not necessarily the browser playwright will look
for.** It resolves one exact path, `<cache>/chromium-<revision>/…`, with the revision that
the *pinned* playwright names in its `driver/package/browsers.json`; an image that baked in
a different revision leaves `test-needs-js` erroring `Executable doesn't exist at …`, which
reads like a missing install rather than a mismatch. `uv run poe install-browser` is the
answer; it fetches only what the pin names.

`docs-needs` needs `docs.python.org` and `www.sphinx-doc.org` for intersphinx (and
`api.github.com` for the GitHub-service example, whose warning is suppressed): behind a
proxy that blocks the first two, `-nW` turns the unresolved references into dozens of errors
that look like a docs regression. `docs-codelinks` adds one host to that list,
`sphinx-needs.readthedocs.io`, and one requirement no other build has: it reads the git
directory's `config` and `HEAD` to turn every traced source line into a blob link, so a
checkout with no `origin` fails it under `-nW` (a linked worktree is fine — that is what
`_git_dir`/`_git_common_dir` in `analyse/utils.py` are for). The suite runs on four workers in CI (`-n 4`; pytest-xdist is in the `test` group) and can
locally: the `-n auto` race the suite used to document was on a jar copied into every test
project, and since #1870 the jar is one file at a fixed path that nothing copies (measured at
`-n 4` and `-n auto`: no failure, no flake). What still holds is that plantuml is load-sensitive
across PROCESSES you start yourself: a docs or wheel build running alongside the suite has failed a
zero-warnings assertion, so do not overlap those. The four large extension suites (sphinx-mounts,
sphinx-codelinks, sphinx-test-reports, ub-test-reports) run at `-n 4` in CI too and take it locally
(`uv run poe test-codelinks -n 4`); what breaks under it is a test writing at a fixed path inside the
checkout, which the Extensions cell's last step fails on.

Rough runtimes on a CI-class machine, so you can decide what to background: `lint` 15 s ·
`typecheck` seconds once `.venvs/typing` exists (the first run creates it) ·
`smoke-needs` and `smoke-needs-published` 7–8 s each (the first builds the siblings'
wheels, the second resolves them from the index) · `test-needs-js` 3 s once the browser is
installed (9 s cold) · `docs-needs` under 2 min · `test-needs` 7–8 min serial ·
`test-mounts` 1–3 min · `docs-mounts` seconds · `benchmark-needs` 4 min.
`docs-needs` runs with `--keep-going`, so it prints every warning
and then exits 1 — do not read a full log as success. CI runs only `benchmark-needs`'
`_time` and `_memory` subsets, so a benchmark that stops working elsewhere in the
directory goes unseen until the task is run locally (#1840 was red for months that way).

**Naming rule:** a task that acts on the whole repository is bare (`lint`); a task that
acts on one package ends in that package's short name — the distribution name minus its
`sphinx-` prefix (`test-needs`, `docs-needs`, `test-mounts`, `docs-mounts`). `typecheck` is
bare because it checks every package out of one configuration and one environment.

ty reads the root `[tool.ty]` from any directory in the tree, because it walks up for a
`pyproject.toml` and the package has no `[tool.ty]` of its own — so
`cd packages/sphinx-needs && ty check`, `ty check packages/sphinx-needs` and an editor
opened anywhere all give the gate's result. `ty` itself lives only in the `typing`
environment — `.venvs/typing/bin/ty`, created by the first `uv run poe typecheck` —
not in `.venv` and not on `PATH`.

**Some tests are gated to one interpreter** — `grep -rn 'skipif.*version_info' packages/*/tests`
finds them (today: the schema snapshot test, Python 3.12 only). A default run skips them
silently, so anything touching test infrastructure or a package path has to be run on the
gating interpreter too: `UV_PYTHON=3.12 uv run --no-sync poe test-needs-sphinx9 tests/schema`.

Package tasks run with the package as their working directory, so **a path you pass to
one is relative to `packages/sphinx-needs`** — `uv run poe test-needs tests/test_basic_doc.py`,
not the repository-relative path. (`testpaths` is only honoured when pytest is invoked from
the rootdir, so the tasks carry `--ignore=performance` instead of naming `tests`: a path in
the task's own command would be *added* to yours rather than replaced by it.)

**A bare `pytest` at the root collects sphinx-needs' suite and the tooling's — not
sphinx-mounts', sphinx-codelinks', sphinx-test-reports', ub-test-reports', ub-project's, ub-needs-exchange's or sphinx-ub-directives'.** Their `tests` directories are deliberately
absent from `testpaths`: every package ships a `tests/__init__.py`, so under
`--import-mode=importlib` every `conftest.py` resolves to the module name `tests.conftest`
and a rootdir-invoked pytest refuses the second outright — listing one there collects
*nothing*, rather than more. Run those suites through `poe test-mounts`,
`poe test-codelinks`, `poe test-reports`, `poe test-ub-test-reports`, `poe test-ub-project`, `poe test-ub-needs-exchange` and `poe test-ub-directives` (which cd into the package), the way CI does
with an explicit path.
The Lint job's "Check a bare root pytest still collects" step is what keeps the list
honest.

`uv sync` with no arguments is enough: the root's default `dev` group includes the shared
`test` group, and the root depends on every member. The `sphinx-7`, `sphinx-8`, `sphinx-9`
and `typing` groups are the workspace's one test matrix and one type-checking floor, and all
four sit in the ONE `[tool.uv] conflicts` set in the root `pyproject.toml`, qualified with
`package = "sphinx-needs-workspace"`. That set is also the alignment fence: a member whose own
sphinx range excludes one of those pins makes `uv lock` fail rather than quietly skip a cell.
The root's name exists for exactly this — in a workspace uv requires a `package =` on every
conflict entry, and a nameless root has none to give.

Extras are the member's, but `--extra` resolves against the root, so the root re-exports each
one (`docs = ["sphinx-needs[docs]"]`). A new extra on a member needs a line there too.

## Incantations that do NOT work here

```bash
uv sync --all-groups             # always fails: the sphinx matrix groups are conflicting
uv sync --package sphinx-needs   # makes the MEMBER the project, so none of the root's groups
                                 #   are installed -- no pytest, no poe, no prek
cd packages/sphinx-needs && uv sync         # same effect: installs the member and nothing
                                 #   else. The test tooling is the root's; sync from the root
cd packages/sphinx-needs && uv run pytest   # testpaths is ignored when cwd != rootdir;
                                 #   collects performance/ and errors. Pass `tests`, or
                                 #   `--ignore=performance` as the poe tasks do
uv build                         # at the root, setuptools tries a flat-layout build of the
                                 #   whole repository and fails. Name the package
                                 #   (`uv build packages/sphinx-needs`) or use
                                 #   `uv build --all-packages`, which skips the root
uv pip install|uninstall …       # NOT project-scoped: it targets the activated virtualenv,
                                 #   whatever UV_PROJECT_ENVIRONMENT says. Pass --python
```

**The sdist's contents come from `[tool.flit.sdist]`, not from git.** `uv build` runs
`flit_core.buildapi`, which never consults git: measured, the sdist built in a worktree and
the one built in a `git clone --depth 1` of it have identical entry lists *and* identical
entry sizes. So the `include`/`exclude` table in `packages/sphinx-needs/pyproject.toml` is
the whole story, and it now says `docs/` alone: `tests/` and `performance/` stopped shipping
when the suite moved its fixtures into `packages/sphinx-needs-testkit`, a private member no
index carries and no tarball can, which made the shipped suite unrunnable rather than merely
large (1380 files / 7.72 MB before, 817 / 7.37 MB after — the count, not the bytes: test rst
compresses to nothing). A packager who runs the suite does so from a repository snapshot,
where the jar, the pin and the testkit all are. `uv run poe smoke-needs` asserts both
directions on every run — `docs/` present, `tests/` and `performance/` absent — plus that
nothing a docs build left behind is there. (Until flit 4 this was a worktree hazard rather
than a manifest one: `flit build --use-vcs` tested `.git` for a *directory*, and in a
worktree it is a file, so the sdist silently fell back to the module alone — no warning, a
tenth of the size. Nothing runs `flit` directly any more.)

**sphinx-test-reports is the one member built with hatchling**, because its wheel ships a
second top-level package (the old-name aliases) and flit drops it silently; its sdist's
contents are `[tool.hatch.build.targets.sdist]` in its manifest, and its `AGENTS.md` has
the fence.

## Releasing a package

Every distribution under `packages/` releases independently — with one exception, the
shared test layer, which declares the classifier `Private :: Do Not Upload` and which
`release_plan.py` therefore refuses a tag for, exactly as it refuses one naming the virtual
tooling member. One workflow,
`.github/workflows/release.yaml`, serves all of them, and the tag says which:
`<dist>-v<version>`. It publishes with PyPI trusted publishing (OIDC), so the
workflow holds no API token, and every one of its checks fails closed.

0. **What is pending, and in what order**: `uv run poe release-plan`. Per publishable
   member it prints the last release tag, what PyPI has, the commits since that tag that
   touched the member's *shipped* code, and — for each dependant — which gate would stop a
   release of it, or the version the compat cell would install from PyPI. Then a suggested
   sequence with the commands. It is advice and exits 0 whatever it finds; the fences are
   still the plan job and the compat cell. For a member with an intra-workspace dependency,
   `uv run python tools/src/sn_tools/import_check.py <dist>` (for sphinx-needs,
   `uv run poe import-check-needs`) installs its freshly built wheel into a throwaway
   environment *outside* this project — so uv resolves the wheel's own dependencies from
   PyPI and every sibling arrives *as published* — and imports every module of it, with
   `--expect-prefix` asserting the imports come from that environment rather than the
   checkout. A missing symbol is named in seconds rather than six minutes into a red compat
   cell.
1. **Release pull request**, from `master` with a clean tree:
   ```bash
   uv run poe bump <dist> --bump {patch|minor|major}    # or --to X.Y.Z; --dry-run to preview
   ```
   One command for every mechanical edit, printed step by step with the file it wrote:

   - `[project] version` in `packages/<dist>/pyproject.toml`;
   - `__version__` in `packages/<dist>/src/<module>/__init__.py` — it is stamped into every
     generated `needs.json`, so it is a literal rather than an `importlib.metadata` lookup,
     and `uv run poe check-workspace` fails when the two disagree;
   - for sphinx-needs only, the `NEEDS_VERSION` fallback in `.github/workflows/docker.yaml`,
     which becomes `sphinx-needs-v<version>`: it is used as a git ref, and only the runs
     with no tag of their own read it. Nothing fences this one;
   - every dependant's floor, when a member declares `<dist>` at runtime;
   - `uv.lock`;
   - the changelog entry in `packages/<dist>/docs/changelog.rst` — the `release:<version>`
     label, the heading, `:Released:` in that file's own date format, and the
     `:Full Changelog:` compare link where that file's newest entry has one. Both
     conventions in this repository are honoured: a `sphinx-mounts`-style `Unreleased`
     section is converted in place, keeping its bullets; a `sphinx-needs`-style entry is
     inserted above the newest one, empty.

   **By hand: the summary paragraph** under the new heading. `bump` deliberately writes no
   prose — a placeholder in a changelog is a thing that ships — and it does not commit, tag
   or push. It refuses to run if any file it would rewrite is dirty (`uv.lock` excepted:
   `uv lock` derives it, and guarding it would make releasing two members in one pull
   request impossible).

   *What `bump` runs, for the by-hand path:*
   ```bash
   uv version --package <dist> --bump {patch|minor|major} --no-sync
   uv run python tools/src/sn_tools/propagate_floors.py <dist>   # only if a member depends on <dist>
   uv lock
   ```
   `--no-sync` is not optional. `--frozen` leaves `uv.lock` claiming the old version, and
   the `uv-lock` hook then fails a release pull request for a reason that has nothing to do
   with the release; a bare `uv version --bump` creates and syncs `.venv` and re-resolves
   from cold, which reorders `resolution-markers` and stops the diff being readable.
2. **Write the summary paragraph** for the entry `bump` stamped, and check the rest of it:
   `:Released: DD.MM.YYYY` for sphinx-needs, `:Released: YYYY-MM-DD` for sphinx-mounts, and
   the compare link `…/compare/<previous tag>...<dist>-v<version>` — whose previous half is
   a bare tag for a sphinx-needs release that follows one from before the monorepo move. The
   compare link 404s in Docs-Linkcheck until the tag exists; that is expected and not a
   required check.
3. **Check it locally**: `uv run poe lint` (which now runs `check-workspace`) and
   `uv run poe smoke-needs`. `smoke-needs` builds the workspace siblings sphinx-needs
   depends on from the tree, so for a sphinx-needs release the pre-release check is
   `uv run poe smoke-needs-published` (CI's informational job of the same name runs it on
   every pull request): the wheel with every sibling as PyPI has it, where red means a
   sibling release is owed first -- and the release workflow would refuse to publish anyway.
4. **Merge**, then push the tag from `master`:
   ```bash
   git tag <dist>-v<version> && git push origin <dist>-v<version>
   ```
5. The workflow does the rest: validate the tag, build, resolve the built wheel against
   PyPI alone, run the member's suite against its dependencies *as published*, publish, and
   create the GitHub Release titled `<dist> v<version>`. For sphinx-needs it then pushes a
   second, bare `<version>` tag, which is what keeps Read the Docs' `stable`, every
   `git+…@<version>` pin and every existing inbound link working — prefixed tags are not
   PEP 440 and RTD drops what it cannot parse.

**If a job goes red after the publish succeeded** — the GitHub Release step, say — use
**Re-run failed jobs** (`gh run rerun <id> --failed`), never *Re-run all jobs*: a partial
re-run keeps `plan`'s outputs and `build`'s artifact, while a full one fails at `plan`
because the version is on PyPI by then. A red `publish` is the other case and needs nothing
special: nothing was uploaded, so fix the cause and re-run the workflow from the same tag.

**Rehearsing**: `gh workflow run release.yaml -f tag=<dist>-v<version>` runs `plan` and
`build` against `master` and stops there — the publish job is `if: github.event_name ==
'push'`, so a dispatch never publishes. In a rehearsal the "already on PyPI" check becomes
a notice, so the current version is a valid thing to rehearse with.

Never run `uv publish` with its default `dist/*` glob: in a workspace it uploads every
artefact in the directory. Build with `uv build --package <dist> --no-sources -o dist/<dist>`
and publish `dist/<dist>/*`, which is what `release.yaml` and `poe build-needs` both do.

## History after the directory move

Files moved in 2026-09, so `git log <path>` — which is what GitHub's per-file *History*
button runs — shows only the commits since. Use `git log --follow <path>` for the full
history (`git blame` follows renames on its own and needs nothing), and
`git log --first-parent` to read the mainline -- squash merges, plus the one merge commit
the sphinx-mounts import landed as.

**The imported packages' files are the opposite case and need no `--follow`.**
sphinx-mounts', sphinx-codelinks' and sphinx-test-reports' histories were imported in
2026-09, and sphinx-ai-index's in 2026-10, through `git filter-repo`, which rewrote the
paths in every historical commit, so from this repository's point of view those files were
always at `packages/sphinx-mounts/`, `packages/sphinx-codelinks/`,
`packages/sphinx-test-reports/` and `packages/sphinx-ai-index/` — a plain `git log <path>`
(and GitHub's per-file *History* button) shows the whole thing.
`packages/<dist>/design/import-commit-map.txt` maps every hash the old repository had to its
hash here, for each of them. sphinx-test-reports' map
also records the one way its import is NOT byte-for-byte faithful: three PlantUML jar blobs
were stripped from its history.

To rebase a pull request opened before the move, use
`git rebase -X find-renames=15% origin/master`, and never `git rebase --apply`, `git am`
or a downloaded `.patch` — those do no rename detection at all. The full recipe is in the
move's pull request.

## Pull request requirements

1. **Description**: a meaningful description or link explaining the change
2. **Tests**: test cases for new functionality or bug fixes
3. **Documentation**: update the docs if behaviour changes or options are added
4. **Changelog**: update `packages/sphinx-needs/docs/changelog.rst`
5. **Code quality**: `uv run poe lint` and `uv run poe typecheck` pass

**The uv lock is updated by a job, not by dependabot.** The monthly `UV update` workflow
(`.github/workflows/uv-update.yaml`) runs `uv lock --upgrade` and opens a pull request,
labelled `pkg: workspace` by the job itself (the labeler skips lock-only changes). It
moves the LOCK and nothing else — it asserts that no manifest changed — and it resolves each
`[tool.uv] conflicts` split separately; `.github/dependabot.yml` says why dependabot could
not. The body carries every package uv's lock diff reported, whether `prek run --all-files`
was clean, and a **held-back list**: the direct dependencies a manifest range holds back. CI
reviews the lock; a human reads the other two. The held-back list is where a cap or a series
that should move gets a pull request of its own (#1943 is the shape), never a rider on the
update. The hooks line is where a `ty` bump that changed diagnostics shows up red; ty has no
pull request of its own any more, so fix it with `# ty: ignore[…]` comments added *and
removed* (`error-on-warning` makes an unused suppression an error), never by loosening
`[tool.ty]`. `github-actions` and the security alerts stay with dependabot.

## Issues and labels

Every issue and pull request carries one or more `pkg:` labels naming what it concerns:
`pkg: <package>` (today `pkg: sphinx-needs`, `pkg: sphinx-mounts`,
`pkg: sphinx-codelinks`, `pkg: sphinx-test-reports`, `pkg: sphinx-needs-testkit`, `pkg: ub-test-reports`, `pkg: ub-project`, `pkg: ub-needs-exchange`, `pkg: sphinx-ai-index` and `pkg: sphinx-ub-directives`) or `pkg: workspace` for the repository
itself — workflows, CI, release, docker, tooling, the workspace root. Pull requests get
theirs automatically from the paths they touch (`.github/labeler.yml`); the issue forms
set it from their "Package" dropdown (`.github/issue-labeler.yml`). **An issue created
without a form — `gh issue create`, the API, a blank web issue — gets no label from
anywhere, so pass it yourself**, together with the kind (`bug`, `enhancement`,
`documentation`): `gh issue create --label 'pkg: sphinx-needs' --label bug --title …
--body-file …`. Templates never constrain the API; they only shape the web "New issue"
page and the interactive `gh issue create` prompt. Triage adds the label to whatever
arrives without one.
