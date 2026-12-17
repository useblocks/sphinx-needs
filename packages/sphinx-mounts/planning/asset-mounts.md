# Asset mounts: the proposed contract (sphinx-needs#2699)

Status: **planning**. The contract text and the shared conformance cases are written;
the implementation in both readers is held until the reporter has answered the questions
in our reply on the issue.
Nothing here is normative yet:
[`design/mapping-contract.md`](../design/mapping-contract.md) describes the reader as it is,
and this file describes what it is to become.

When the feature is implemented, the sphinx-mounts pull request does all of this in one commit,
and ubCode then vendors the corpus and implements its half (section 6):

- pastes section 2 below into `design/mapping-contract.md`, word for word, except where
  the implementation measured something the text has to say differently;
- moves every case of [`asset_mounts_cases.toml`](asset_mounts_cases.toml), unchanged and in
  its order, to the end of `tests/fixtures/mount_mapping_conformance.toml`, with the header
  and runner changes of section 7;
- deletes this directory, and its file's lines in `.pre-commit-config.yaml` (the taplo exclude) and
  `.gitattributes`, which protect the cases meanwhile as the corpus is protected.

The issue asks for a way to say, in `ubproject.toml`, that a mount has files its pages use
but that must never become pages: images, `literalinclude` sources, `.rst` snippets for
`include`, downloads, and generated HTML trees such as Doxygen output that pages link to.
They usually sit outside the mount root (another Bazel package, `bazel-out`, an external
repository), so today a directive cannot find them, `path_check` reports them, and nothing
copies them into the output. The reporter's own extension (`score_mounts`) does it with a
class-level patch of `BuildEnvironment.relfn2path` and private names. Our reply on the issue
says we want it as a key both readers implement, so that ubCode sees the same files:
without it, the needs inside an included snippet are never indexed there.

## 1. Contents

1. Contents
2. The proposed contract text, as it is to be pasted
3. The open questions from the issue, the default each takes, and how it widens
4. What was verified, and where
5. Implementation notes: sphinx-mounts
6. Implementation notes: ubCode
7. The corpus schema extension, and the cases
8. Decisions this draft took

## 2. The proposed contract text

### 2.1 A new §14

Numbered 14 so that no existing number moves.

````markdown
## 14. Asset mounts (`assets` on a mount entry)

A mount's **assets** are files its documents use and that are never documents
themselves: an image, a `literalinclude` source, a snippet for `include`, a
download, a generated HTML tree its pages link to. They usually live outside the
mount root, where a build system produced them. This section specifies how a
document of the mount finds them by the path they have **in the mount**, how the
confinement check of §9 treats what it finds, and how the HTML builders copy them
into the output.

An asset is not discovered by any walk, so nothing in §5 to §8 applies to it: it
has no docname, no host exclusion pattern or ignore file removes it, and no
variant rule (§12) gates it.

### 14.1 Shape

One optional key on a mount entry, in either location (§1) and either mode:

| Key | Type | Meaning |
| --- | --- | --- |
| `assets` | array of tables | The mount's assets, each a table of exactly two keys, `src` and `at`. Absent or empty: the mount has none. |

| Asset key | Type | Meaning |
| --- | --- | --- |
| `src` | string | The asset on disk, anchored and normalised like a `files` entry (§3): relative to the directory of the TOML file that declares the mounts array, `..` collapsed by string, symlinks kept. The **spelling** says what it names, never the disk, exactly as for `path_check_allow` (§4): written with a trailing `/` (on Windows a trailing `\` too), a **folder**, every file at any depth below which is an asset; otherwise exactly one **file**. |
| `at` | string | Where the asset appears, **relative to the mount's `mount_at`** (to the project root when `mount_at` is absent), `/`-separated. A folder asset's `at` names the folder, a file asset's the file. A trailing `/` is allowed and stripped; it does not make a file asset a folder. |

`at` is compared as written: no case folding and no Unicode normalisation, on any
platform, as Sphinx joins a directive's path as written. Two `at` values name one
place only when they are the same string once a trailing `/` is stripped.

Both tables can be written either way TOML allows (`assets = [{ src = …, at = … }]`,
or `[[source.mounts.assets]]` tables after the mount's own), and read the same.

### 14.2 The lookup

For a document **of the mount** (a mounted docname, §6 — never a host document,
and never a document of another mount), a **relative** path argument of one of the
references of §14.3 is resolved in this order:

1. **As today.** The reference is resolved against the document's file, as for any
   document (§3: beside the recorded path). If a file **exists** there, that is
   the answer, and no asset is consulted. For an image whose argument ends in `.*`
   (Sphinx's candidate selection), a file exists there when the pattern matches at
   least one file there. A link is judged by its target, so a dangling one does
   not exist.
2. **Its mounted path.** Otherwise the reference is joined to the document's
   docname directory (the docname without its last segment) and normalised
   lexically, `.` and `..` collapsed by string. If the result does not lie
   strictly below `mount_at` (for a root mount: if it climbs above the project
   root), the reference is **not** an asset lookup and keeps the answer of step 1.
   Otherwise the part below `mount_at` is the reference's **mounted path**.
3. **The longest asset.** Among the mount's assets, the candidates are a file
   asset whose `at` equals the mounted path, and a folder asset whose `at` equals
   it or is a parent of it, by whole `/`-separated segments (`data` is a parent of
   `data/x.txt`, never of `data-old/x.txt`). The candidate with the **longest** `at`
   wins. A file asset answers its `src`; a folder asset answers its `src` joined
   with the rest of the mounted path below its `at`. With no candidate, the
   reference keeps the answer of step 1.

The answer of step 3 is final. If no file is there — a folder asset that holds no
such file — the reference names that missing path and its directive reports it
as it reports any missing file; a shorter asset is not tried, and the answer of
step 1 is not taken back. An image ending in `.*` chooses its candidates below the
winning asset.

A reference written with a leading `/` keeps its meaning — the host source
directory (§9 shape 1) — and is never looked up among assets.

Only the document's **own** mount's assets are consulted. A bundle mounted inside
another (`mount_at = "comp/sub"` beside `mount_at = "comp"`) does not see the
outer bundle's assets, nor the outer the inner's, even where a mounted path would
match.

A reference inside an included file — an included asset snippet among them — is
resolved for the **including document**, as every reference in an included file
already is in both readers (Sphinx's `include` resolves against the document's
directory, never the snippet's, at every depth): so it is looked up from that
document's docname directory, among that document's mount's assets.

### 14.3 Which references are looked up

| Reference | Directive or role |
| --- | --- |
| an included file | `include` |
| a literal include and its diff | `literalinclude` (its argument and `:diff:`) |
| an image | `image`, `figure` (and the translated name `figure_language_filename` derives) |
| a download | the `download` role |
| a diagram file | `graphviz`, `uml` (sphinxcontrib-plantuml), `mermaid` (sphinxcontrib-mermaid) |
| a needs file and a report template | sphinx-needs' `needimport` (a local path) and `needreport` (`:template:`) |

These are the references Sphinx resolves through `BuildEnvironment.relfn2path`,
and this reader looks up exactly what goes through it, so a further extension
whose directive resolves its path there is looked up too. A second reader states
which of its own references it looks up.

**Not looked up**: the `:file:` option of `csv-table` and of `raw`, which docutils
resolves itself against the file being read; and any reference with a scheme
(`https://…`) or a `data:` URI.

### 14.4 Confinement

A dependency of a document is **inside** for §9 when the document reached it
through the lookup (§14.2 step 3) and, resolved, it is:

- for a file asset, the asset's resolved `src`;
- for a folder asset, under the asset's resolved `src`, or the resolved target of
  one of that folder's own **file** symlinks — the rule §9 gives a
  `path_check_allow` folder, so a staged folder (a Bazel tree artifact, a real
  directory of file links into the execroot) holds its links' targets, and a file
  reached through a **directory** link inside the folder, which resolves outside
  it, is still an escape.

The unit is the pair (document, resolved file). A document that reaches an
asset's file only by its physical path — `../../shared/x.txt` written out — is
judged exactly as §9 judges any dependency, so declaring an asset adds no second
way out of a bundle and widens nothing silently. A document that reaches one file
both ways is judged by the lookup, because the dependency a reader records is the
file, not the spelling.

### 14.5 Output

The `html` and `dirhtml` builders copy **every** asset of every mount that
contributes to the build (§14.8): a file asset to `<outdir>/<mount_at>/<at>`, and
each file below a folder asset to the same place joined with its path below
`src` (`<outdir>/<at>` and below for a root mount) — whether or not a page
references it, so a plain link to a Doxygen page or a PDF resolves.

- A file link is copied as the bytes of the file it names, as a regular file. A
  directory link below a folder asset is not descended (as §9 descends none for a
  folder's identity), and what is behind it is not copied.
- Below a folder asset every file is copied, hidden ones included: no ignore file,
  hidden-entry rule or exclusion pattern applies to an asset.
- A destination that already holds the same bytes is not rewritten, so an
  incremental build leaves it, and its modification time, alone.
- Copying happens once the build has written its pages, and only when it
  succeeded.

**Every other builder copies nothing**: `singlehtml`, whose single page inlines
every document, so a relative link written in a mounted page is resolved from the
root page's directory and would not reach the copy anyway (an image or a download
reaches its file through Sphinx's own `_images/` and `_downloads/` copies, in every
builder); `epub`, which packages every file it finds in its output directory; the
serialising builders; and every non-HTML builder.

**An asset never becomes a document**, whatever its suffix: an `.rst` snippet is
declared an asset precisely so that it is not a page.

A copy places the file where the mounted path says. Whether a link written in a
page reaches it is the browser's question and depends on the builder's URL layout:
`dirhtml` writes a docname `api/guide` to `api/guide/index.html`, one directory
deeper than its docname, so a relative link there resolves one level lower —
exactly as it does for a link from that page to any file the author placed in the
output.

### 14.6 Collisions

Two things claiming one output path are refused rather than ordered, because the
loser would be overwritten in silence. Two output paths **collide** when they are
the same path, or when one lies below the other by whole segments — a path cannot
be a file and a folder at once. Compared exactly, segment by segment, after the
mount's `mount_at` and the folder expansion are applied:

1. **Two assets of one mount with the same `at`** (§14.1: a trailing `/`
   stripped). This makes the lookup ambiguous, so it is refused in **every**
   builder, at configuration time.
2. **Two assets** — of one mount or of two — whose output paths collide, file by
   file for a folder asset.
3. **An asset and a page**: an asset whose output path collides with the output
   file the builder writes for a document — `<docname>.html` for `html`; for
   `dirhtml` `<docname>/index.html`, or `<docname>.html` for a docname whose last
   segment is `index`.
4. **An asset in a builder folder**: an asset whose output path lies below the
   builder's own `_static/`, `_images/`, `_downloads/` or `_sources/` folder.

Rules 2 to 4 are about what is copied, so they are judged only by a builder that
copies (§14.5), with that builder's page paths; a build with any other builder
builds the project. A folder asset's files are those on disk when the build
starts. A collision **stops the build** before any document is read and names
both claimants (`AssetCollisionError`, a hard error, not a warning). Only mounts
that contribute to the build take part (§14.8).

### 14.7 Malformed and missing entries

A configuration this reader cannot interpret is refused (`MountConfigError`,
naming the mount and the asset's position in its `assets`), like every other
malformed mount entry:

- `assets` that is not an array of tables;
- an asset table without `src` or without `at`, or with any other key;
- `src` or `at` that is not a string;
- `src` written with `*` or `?`, judged on the entry as written, exactly as a
  `path_check_allow` entry is (§9: `[` and `{` are ordinary file-name characters);
- `at` that is empty, starts with `/`, holds a `\`, or has an empty, `.` or `..`
  segment (`a//b`, `a/./b`, `../x`); a trailing `/` is the one thing stripped;
- `src` written as a folder that names an existing file, or written as a file that
  names an existing directory, each judged through a link — the messages
  `path_check_allow` gives (§4);
- two assets of one mount with the same `at` (§14.6 rule 1).

**An unknown key in an asset table is refused**, unlike one on a mount entry,
which is reported and ignored (§4). The table is new and exactly two keys wide, so
the tolerance argument of §4 — a key one reader does not model is routine across
release cadences — has no key to protect yet; refusing keeps every asset table
readable as written, and a later key can relax it.

**A `src` that names nothing on disk** is not malformed (§3: existence is not
normalisation). It is reported as `mounts.missing_asset`, naming the mount, the
asset and its path rendered as §3 renders paths, and **that asset** is dropped —
not looked up, not copied — while the rest of the mount, its documents and its
other assets, is mounted. Not a whole-mount skip (§7): an asset is no document, so
dropping it leaves no sibling page dangling, and each reference to it is reported
by its own directive. Judged through a link, so a dangling link names nothing.
Checked on every build, when the mounts are discovered.

### 14.8 Interactions

- **A mount that does not contribute** — gated off by its `if` (§13), or skipped
  whole (§7) — contributes no assets either: nothing is looked up, copied or
  judged for collisions. A gated-off mount's `mounts.missing_asset` goes to the
  debug log, as §13.2 says of every report of its own. Its malformed entries are
  still refused: they are configuration errors (§7.1), not reports.
- **The document set does not change.** Declaring an asset removes nothing: a file
  the walk mounts stays a page, and is copied as well if it is also an asset. To
  keep a snippet out of the document set, keep it out of the walk (`exclude`, or a
  place outside `dir`).
- **Invalidation.** `assets` is part of the `mounts` value, which is
  `rebuild="env"`, so changing an asset re-reads every document. A change to an
  asset's file re-reads the documents that depend on it, as for any dependency.

### 14.9 Release coupling

`assets` **never changes the document set or its names**, so under §4 it is not
release-coupled: it may ship in one reader first. A reader without it reports the
key itself (`mounts.unknown_key`, ubCode's `config.mount_unknown_key`) and then
reports every reference the key would have answered — an `include` it cannot
read, an image it cannot find, a dependency outside the bundle — so it
over-reports and never builds less in silence. What it loses is real: the needs
defined inside an included asset snippet, and the links into them, exist in one
reader and not the other. A project should not lean on assets until every reader
it runs has the key; that is advice, not a coupling, because nothing is lost
without a diagnostic.

### 14.10 What this does not promise

- **Output is not deleted.** An asset removed from the configuration, or a file
  gone from a folder asset, leaves its earlier copy in a warm output directory, as
  §12.8 says of documents.
- **A file appearing beside a page later** is not noticed by a reference that
  resolved through the lookup until that document is re-read: the file that did
  not exist was not recorded as a dependency.
- **Not every output path is guarded.** Pages the builder generates (`genindex`,
  `search`, a domain index), its top-level files (`searchindex.js`,
  `objects.inv`, `.buildinfo`) and the files of `html_extra_path` are not in
  §14.6; an asset at one of those paths overwrites, or is overwritten, by the
  order of the writes.
- **No case folding in collisions.** Two output paths that differ only in case
  are two paths here and one file on a case-insensitive file system.
````

### 2.2 The §4 key-table row

Inserted after the `path_check_allow` row:

```markdown
| `assets` | array of tables | `[]` | Either mode. Files and folders the mount's documents use that are never documents, each `{ src = "...", at = "..." }`: `src` anchored like `files` (§3), a folder when **written** with a trailing `/` (as for `path_check_allow`), and `at` the place relative to `mount_at` where a relative reference of a document of the mount finds it when no file exists beside the page, and where the `html` and `dirhtml` builders copy it (§14). Never changes the document set, so it is not release-coupled (above). |
```

### 2.3 §3 step 1, and §7.1

§3 step 1, first sentence, becomes:

```markdown
**Step 1 — anchor.** A relative `dir`, `files`, `files_root` or asset `src` (§14) entry is made absolute against:
```

and step 2's first sentence names it too ("Every `dir`, every `files` entry, every
`files_root` and every asset `src` is then normalised **lexically**").

§7.1, one row, in alphabetical place:

```markdown
| `mounts.missing_asset` | an asset's `src` names nothing on disk, judging a symlink by its target (§14.7) | that asset dropped: not looked up, not copied; the rest of the mount is mounted |
```

and, in the paragraph after the table, after the sentence about the four refusals of §12.4:

```markdown
So is an asset collision (§14.6), which stops the build as `AssetCollisionError`.
```

### 2.4 §9

A paragraph after the one on `path_check_allow` folder entries:

```markdown
A dependency a document reached through its mount's asset lookup is inside too,
for that document: §14.4 gives the rule, which is this section's own — a file
asset is one file, a folder asset is held as a `path_check_allow` folder is — and
the lookup is the only route to it. The same file named by its physical path is
judged as any other dependency.
```

### 2.5 §13.2

After "The bundle is out of the build, not merely unwired.", add:

```markdown
Its assets are not looked up or copied (§14.8).
```

### 2.6 §11: two new rows

Appended to the table. The corpus cites them by their first column.

```markdown
| A malformed `assets` entry (§14.7) | Hard `MountConfigError`, naming the mount and the asset; the build stops. An unknown key in an asset table is malformed. | Reported (`config.mount_invalid`, at `source.mounts.N.assets.M`) and **that asset is dropped**; the mount and its other assets stand. | The posture of the invalid-`mount_at` row, for the same reason. Both readers fail closed: the asset is neither looked up nor copied, so a reference to it is reported by its directive in both. Corpus cases `an-asset-src-with-a-glob-is-refused` to `an-unknown-key-in-an-asset-is-refused`. |
| An asset collision (§14.6) | The build stops (`AssetCollisionError`) before any document is read, naming both claimants. | Reported (`config.mount_asset_collision`) and the later claimant is dropped: a page wins over an asset; between assets, the earlier mount, then the earlier asset of one mount; an asset under a builder folder is dropped; of a folder asset only the colliding file is dropped. | ubCode has no configuration-time hard stop, so a collision follows its report-and-drop posture, choosing the claimant §7 would choose for docnames (the host, then the earlier mount). Both readers refuse to let one file silently overwrite another. Corpus cases `two-assets-of-one-mount-at-one-at-are-refused` and the collision cases after it. |
```

Every other point of §14 is **parity**, to be held by the corpus with no marker: the lookup,
the references of §14.3 (ubCode covers the rows it implements and none of the "not looked up"
ones), confinement, which builders copy (ubCode's `ubc build html` is its `html`; `ubc build
pdf` copies nothing), the missing asset (`config.mount_asset_missing`, a warning, that asset
dropped), release coupling and the interactions.

### 2.7 The corpus header

The class table gains two rows:

```text
#     missing_asset        mounts.missing_asset             config.mount_asset_missing
#     asset_collision      (a refusal)                      config.mount_asset_collision
```

The section list ends `…, confinement, gating, assets.`; "Each `[[case]]` has" gains
`builder        - optional; the builder, see the rules above`; and the rules gain the three
entries of section 7.1 below, worded as they are there.

## 3. The open questions from the issue

Our reply asked five things. The reporter has not answered yet, so each takes the default
that refuses or leaves out the most, and every default can be widened later without a project
that builds today breaking.

| # | Question | Default in section 2 | How it widens compatibly |
| --- | --- | --- | --- |
| 1 | Relative references only, or `/`-rooted ones too? | Relative only (§14.2): a `/`-rooted reference keeps Sphinx's meaning, the host source directory. | Look a `/`-rooted reference up only when nothing exists at the host path. A reference that resolves today still resolves to the same file; only one that fails today could start to resolve. |
| 2 | A trailing `/` on `src` marks a folder? | Yes, exactly as `path_check_allow` (#2700): the spelling decides, never the disk, and the mismatch is refused. | Settled in the reply; nothing to widen. |
| 3 | Does a parent bundle see a child's assets? | No: a page consults its own mount's assets only (§14.2). | Consult other mounts' assets after the own mount found nothing (or an explicit export key). Every lookup that answers today answers the same. |
| 4 | Output: copy each asset; collisions are errors? | `html` and `dirhtml` copy everything; every collision stops the build; `singlehtml` and every other builder copy nothing (§14.5, §14.6). | Copying for another builder adds files and changes no answer; relaxing a collision into an ordering rule only lets build a configuration that was refused. |
| 5 | Why the Bazel manifest, and can one generated `ubproject.toml` serve both the sandbox and the IDE? | Outside the contract: nothing in §14 depends on where the file comes from. | — |

On question 5, one constraint the contract already fixes is worth telling the reporter: the
mounts array is taken **whole** from the nearest file that declares it (§1 rule 6), so a
generated file layered over a hand-written one with `extend` has to carry the whole array —
each mount with its assets — not just the assets. Every `src` is anchored at the file that
declares the array (§3), so a file generated into a different directory from the one it
describes must write paths relative to itself.

Two more decisions in section 2 are defaults of the same kind:

- `at` is compared as written, with no case folding or Unicode normalisation (§14.1).
  Normalising later only lets match a reference that fails to match today.
- An unknown key in an asset table is refused (§14.7), where a mount entry's unknown key is
  reported and ignored. Relaxing it to the §4 posture later lets build a file that was
  refused. Section 8 says why this is the one place the draft does not follow §4.

## 4. What was verified, and where

Measured against Sphinx **7.4.7** (`.venvs/sphinx-7`, the floor) and **9.2.0** (`.venv`,
the newest the workspace installs), sphinxcontrib-plantuml 0.31, sphinxcontrib-mermaid 2.1.1,
and the sphinx-needs in this tree.

**Who calls `relfn2path`.** Every caller, by grep and by a probe extension that wrapped the
method and logged each call while building a page with every directive below:

| Caller | 7.4.7 | 9.2.0 |
| --- | --- | --- |
| `include` (`sphinx/directives/other.py`, `Include.run`) | :421 | :413 |
| `literalinclude` argument and `:diff:` (`sphinx/directives/code.py`) | :429, :424 | :463, :455 |
| `image` / `figure`, plain and `.*`, and the translated name (`sphinx/environment/collectors/asset.py`, `ImageCollector.process_doc`) | :62, :67, :79 | :70, :75, :87 |
| the `download` role (`asset.py`, `DownloadFileCollector.process_doc`) | :131 | :159 |
| `figure_language_filename` probing (`sphinx/util/i18n.py`, `search_image_for_language`) | :280 | :339 |
| `graphviz` file argument (`sphinx/ext/graphviz.py`) | :138 | :145 |
| `uml` (sphinxcontrib-plantuml `plantuml.py`) | :128 | :128 |
| `mermaid` (sphinxcontrib-mermaid `__init__.py`) | :116 | :116 |
| `needimport`, `needreport :template:` (`packages/sphinx-needs/src/sphinx_needs/directives/needimport.py`, `needreport.py`) | :180, :182 | :180, :182 |

Not callers: `csv-table :file:` (Sphinx's `CSVTable` in `sphinx/directives/patches.py` only
rewrites a `/`-rooted path; a relative one goes to docutils, which resolves it against
`current_source`; the probe logged no call), `raw :file:` (docutils), and sphinx-needs'
`needuml` / `needarch`, which take no file argument at all.

**How `include` resolves.** In both versions `Include.run` calls `relfn2path` with no
docname, so `env.docname` — the document being read — is used at every depth. Measured: a
page `sub/page.rst` including `../snips/a.rst`, which includes `nested.rst`, got
`sub/nested.rst`, not `snips/nested.rst`, serially and with `-j 2`, on both versions. ubCode
states and implements the same rule (`resolve_include_path`, section 6). That is why §14.2
looks up a reference in an included snippet from the including document.

**What `relfn2path` returns for a mounted document.** It joins the reference to the
directory of `doc2path(docname, base=False)`, which for a mounted document is the recorded
absolute path (`mounter.py`: `_MountAwareProject` stores absolute paths in
`_docname_to_path`). 7.4.7 returns that joined path `normpath`ed, as both halves of its
answer; 9.2.0 `resolve()`s it and returns a srcdir-relative climbing form beside it
(`_relative_path`). So "as today" in §14.2 is "beside the recorded path", lexically on 7.4
and resolved on 9.2; the existence test of step 1 follows links either way.

**What a missing include does.** docutils reports
`CRITICAL: Problems with "include" directive path` on both versions, so a reader without
`assets` is never silent about a snippet it cannot find (§14.9).

**`singlehtml`.** `SingleFileHTMLBuilder.get_target_uri` returns `#document-<docname>` for
every document (`sphinx/builders/singlehtml.py`, both versions) and the builder writes the
root document's page only, so a relative link in a mounted page is resolved from the root
page's directory. **`dirhtml`** writes `<docname>/index.html`, or `<docname>.html` for a
docname ending in `index` (`DirectoryHTMLBuilder.get_outfilename`, `sphinx/builders/dirhtml.py`).

**`copyfile` differs between the versions.** `sphinx.util.osutil.copyfile` compares with
`filecmp.cmp(..., shallow=False)` in both, but on a destination with different bytes 7.4.7
overwrites (an INFO `misc.copy_overwrite`) while 9.2.0 **refuses** without `force=True` (a
WARNING `misc.copy_overwrite`, nothing copied). The keyword differs too
(`__overwrite_warning__` against `force`). Section 5 recommends not using it.

## 5. Implementation notes: sphinx-mounts

**Where the lookup hooks in.** Sphinx has no extension point for `relfn2path`: no event is
emitted in it, in either version, and every caller of section 4 calls `self.env.relfn2path`
directly. The reporter's extension replaces the method on the **class** for the length of a
build, which leaks into every other project built in the same process and into any other
extension doing the same. The proposal is an **instance** override, installed by
sphinx-mounts:

- At `env-before-read-docs` — emitted on every build, after `find_files` has settled the
  document set and before any document is read, and before a parallel read forks — set
  `env.relfn2path = functools.partial(_relfn2path_with_assets, env)`. A function is a
  non-data descriptor, so an entry in the instance `__dict__` shadows the class attribute
  for every caller of section 4, and nothing else in the process sees it.
- At `env-updated` (every document read, before the environment is pickled), remove it
  again (`env.__dict__.pop("relfn2path", None)`), and once more at `build-finished`, so a
  build that fails between the two leaves nothing behind. `BuildEnvironment.__getstate__`
  copies `__dict__` (7.4.7 :275, 9.2.0 :242), so the removal is what keeps
  `environment.pickle` free of sphinx-mounts names, the discipline `_MountAwareProject.__getstate__`
  already follows. Measured with a probe on both versions: with the override removed at
  `env-updated`, `environment.pickle` holds no reference to it; with `-j 2`, each worker
  pickles its environment with the partial in it (`Builder._read_parallel`), and that round
  trip works because a `functools.partial` of a module-level function pickles by name.
- `_relfn2path_with_assets(env, filename, docname=None)` calls the class's own method first
  and returns its answer unless §14.2 steps 2 and 3 apply: a mounted document (its docname
  in `project._doc_roots`), a relative reference, no file at the physical answer (`.*`:
  `glob` there), a mounted path below `mount_at`, and a winning asset. Then it answers what
  the running Sphinx would answer for a reference written as the asset file's path relative
  to the document's physical directory — by calling the class method again with
  `os.path.relpath(asset_file, doc_dir)` — so the two halves keep the version's own shape
  (lexical on 7.4, resolved on 9.2). `relpath` raises across Windows drives; there, an
  absolute answer is built by hand.
- It records the resolved file in a per-document environment attribute (purged at
  `env-purge-doc`, merged at `env-merge-info`, as `_UNWIRED_ENTRIES_ATTR` is), which is what
  §14.4 needs: the confinement check sees only files, so the lookup has to say which files
  it answered for which document.

Every use of a Sphinx private name stays in `mounter.py`, as the package's `AGENTS.md`
requires; the override shadows a public method and needs none.

**Configuration** (`config.py`). An `AssetConfig` frozen, slotted dataclass (`src: Path`, the
recorded path; `at: str`, the trailing `/` stripped; `folder: bool`, from the spelling) and
`MountConfig.assets: tuple[AssetConfig, ...] = ()`, parsed in `MountConfig.from_dict` for a
TOML table and a `conf.py` mapping alike. The spelling helpers are `path_check_allow`'s:
`_refuse_allow_spelling` for the glob, `_is_folder_spelling` for the trailing separator, and
the disk-kind check of `_check_allow_entries` for the F5 refusal. The duplicate-`at` check of
§14.6 rule 1 belongs here too, since it needs no disk.

**Discovery** (`mounter.py`). `_attach_mount` checks each asset's `src` exists
(`mounts.missing_asset`, through `_mount_problem`, which already sends a gated mount's report
to the debug log) and records the mount's live assets where the lookup and the copy find
them: either on `DocRoot` (one more field, which the confinement check reads already) or in a
per-mount table on `_MountAwareProject`, excluded from its `__getstate__` like its other
fields.

**Collisions and copying** (`extension.py`). Rules 2 to 4 of §14.6 run at
`env-before-read-docs` when `app.builder.name` is `html` or `dirhtml`: the folder assets are
expanded once (file links followed, directory links not descended, nothing filtered) into an
output plan, compared with each other, with every document's output file
(`app.builder.get_outfilename(docname)` for both builders) and with the four folders, and a
collision raises `AssetCollisionError`. Making it a subclass of `MountConfigError` keeps the
conformance runner's refusal tuple as it is. The plan is copied at `build-finished` when its
`exception` is `None`, with a helper of our own — `filecmp.cmp(src, dest)` (its default shallow
test: equal type, size and modification time is taken as equal, which is what keeps an
unchanged Doxygen tree from being read twice per build), `shutil.copyfile`, then the times
copied — rather than `sphinx.util.osutil.copyfile`, whose overwrite behaviour and keyword
differ between the supported versions (section 4).

**Confinement** (`extension.py`, `_on_check_path_confinement`). One more acceptance test, after
`path_check_allow` and before the identity set: the dependency, resolved, is one the lookup
recorded for this document, and it passes §14.4 against the asset that answered it (equal to
a file asset's resolved `src`; under a folder asset's resolved `src`, or in its file-link
targets, through `BundleTargets.in_allowed_folder`).

**Environment version.** The per-document lookup record is a new environment attribute and
`_MountAwareProject` gains state, so `env_version` goes from 4 to 5 with a note in the style of
the existing ones.

**Tests.** The corpus cases (section 7), plus suite tests for what the corpus cannot express:
an incremental build that leaves an unchanged copy's modification time alone and rewrites a
changed one; `-j 2`; the override gone from the environment after a build and from
`environment.pickle`; two applications built in one process, one with assets and one without,
the second seeing the class method; an included asset snippet defining a need, which
sphinx-needs then holds.

## 6. Implementation notes: ubCode

Read at `useblocks/ubcode@84424eeb` (`origin/main`), read-only. ubCode has no single
`relfn2path`; a relative path is resolved in three places, and each needs the lookup:

1. **Included files.** `ubc_ast::resolve_include_path` (`rust/ubc_ast/src/includes/include.rs`)
   is the one function for `include` and `literalinclude` (and `raw :file:`), called by the
   index's `PrefetchProvider::resolve` (`rust/ubc_parser_ctrl/src/include_prefetch.rs`) and the
   editor's provider (`rust/ubc_lsp/src/ext/include.rs`). It already resolves against the
   top-level host document at every depth, as Sphinx does. It takes `(argument, src_dir,
   host_file)` and knows nothing of mounts, so the lookup needs the host document's mount and
   docname (`MountTable::docname_with_origin_rank`, `rust/ubc_needs/src/file.rs`) and that
   mount's resolved assets threaded in, or a wrapper both callers use. `raw :file:` must not
   take the lookup (§14.3).
2. **Images and downloads.** `resolve_local_image_path` and `resolve_local_image_source`, and the
   per-build `GlobImageMemo` built on them (`rust/ubc_parser_ctrl/src/image_uri.rs`), used by the
   site image and download tables (`resolve_site_images`, `resolve_site_downloads` in
   `rust/ubc_build_html/src/lib.rs`), the render (`resolve_image_href`, `resolve_download_href`,
   `make_image_resolver` in `rust/ubc_build_html/src/page.rs`) and the PDF builder
   (`rust/ubc_build_ir/src/walk.rs`). They take `(clean, doc_dir, srcdir)`; the `.*` branch
   needs the "a match beside the page" test of §14.2 step 1.
3. **Diagram files.** `ubc_sphinx::image::ImageType::new`, which resolves the file form of the
   diagram directives (the containment registry's "diagram-file resolver").

`image_uri::containment_consumers()` is the registry of every surface that turns a URI into a
file it opens, and its comment says registering a new one is a human act: the lookup is a
change to each consumer's resolution, and the wire-form property gate
(`rust/ubc_build_html/tests/wire_form_property.rs`) should drive it.

**Configuration** (`rust/ubc_config/src/mounts.rs`). `MountConfig` (the schema struct, whose
doc comments are published as JSON-schema descriptions: user-facing only) gains `assets`;
`MountR` gains the resolved list, validated in `resolve_mount` with `config.mount_invalid` at
`source.mounts.N.assets.M` and the asset dropped (§11 row), the spelling read as
`PathCheckAllowR` reads it. Serialising the resolved list puts it into the configuration hash
the cache directory is keyed by, so a project that adds assets gets a fresh cache; a project
without them computes what it computes today, so no `CACHE_VERSION` bump is owed for that
(the lookup's answers ride `SourceFilesCache`'s dependency edges, which are recomputed for a
new configuration hash).

**Confinement** (`rust/ubc_parser_ctrl/src/mount_escape.rs`, `mount_path_escapes`). The check
is per reference there, but §14.4 is per (document, file): collect the files the document's
lookups answered first, then accept an asset reference or a dependency whose resolved path is
one of them and passes §14.4 — the folder half is the `path_check_allow` folder rule the module
already has (`allowed_folders`, `resolved_folders`, the folder's file-link targets in the
identity set).

**Copying** (`rust/ubc_build_html/src/lib.rs`). Beside `copy_referenced_assets` (the `_images/`
and `_downloads/` families) and `stream_content_assets`, a third family: every live mount's
assets, through the projection's `write_compared` (`rust/ubc_build_html/src/projection.rs`),
which already leaves an unchanged destination alone. The collision check needs the page set
(`<docname>.html`, as `lib.rs` writes it) and the builder folders; its posture is the §11 row:
report `config.mount_asset_collision` and drop the later claimant. `ubc build pdf` copies
nothing.

**Release.** Not coupled (§14.9): ubCode can ship `assets` before or after sphinx-mounts, and
until it does it reports `config.mount_unknown_key` and every reference the key would answer.

## 7. The corpus schema extension, and the cases

### 7.1 The new fields

Worded as they are to be pasted into the corpus header's rules:

```text
#   - `builder` (optional) is the builder the case is built with; absent, `dummy`. A case
#     naming one is about what the build writes, and states `copied`. A runner whose tool
#     has no such builder SKIPS the case, saying why, as it skips a symlink it cannot
#     create; ubCode's `html` is `ubc build html`
#   - in `expect`:
#       dependencies - optional: for each listed docname (host or mounted), every EXISTING
#                    file the document reads through a path reference -- an include, a
#                    literalinclude, an image, a download -- each RESOLVED (symlinks
#                    followed) and relative to the resolved `host/`, `/`-separated, sorted
#                    by code point; `[]` for none. A docname not listed is not compared
#       copied     - required when `builder` is given, absent otherwise: every file below
#                    the output directory except the output file of each document, what is
#                    below the builder's own `_static/`, `_images/`, `_downloads/` and
#                    `_sources/`, and the other files the builder writes itself (each runner
#                    lists its builder's), keyed by its path relative to the output
#                    directory, `/`-separated, each mapped to the file whose bytes it holds,
#                    as recorded (section 3) and relative to `host/`. `{}`: nothing copied
```

`findings` stays a multiset of classes; the two new classes are in section 2.7. A collision is
a refusal for this reader (`refused = true`), as a malformed entry is, because the build stops
before any document is read; ubCode's answers are its `divergent` markers.

### 7.2 What the runner gains

In `tests/test_mount_mapping_conformance.py`, when the cases move:

- `EXPECTED_CASE_COUNT` up by the number of cases moved (58 today); `"assets"` last in
  `SECTIONS`; the two classes in `CLASSES`; `builder` in `_CASE_KEYS`; `dependencies` and
  `copied` in `_EXPECT_KEYS` (and so in `_MARKER_KEYS`);
- `_check_case` / `_check_expectation`: `builder` one of the builders the runner knows;
  `copied` present exactly when `builder` is; each `dependencies` list sorted and unique, of a
  listed docname;
- `_run`: build with `case.get("builder", "dummy")`; read `dependencies` from
  `app.env.dependencies[docname]`, each joined to `srcdir`, resolved, kept if it is a file, and
  rendered relative to the resolved `host/`; read `copied` by walking the output directory and
  leaving out every document's `app.builder.get_outfilename(docname)` (for `singlehtml` the root
  document's), the four builder folders, and the builder's own files (for `html`:
  `genindex.html`, `search.html`, `searchindex.js`, `objects.inv`, `.buildinfo`; `dirhtml`:
  `genindex/index.html` and `search/index.html` in place of the first two; `text`: nothing else),
  then check each listed file holds the bytes of its source;
- `_problems`: compare `dependencies` for the listed docnames, and `copied`, when the expectation
  states them.

The cases were checked for structure with the runner's own `_check_case`, its key sets patched
as above and every `ubcode` marker matched against section 2.6, and with no clash with a live
case name.

### 7.3 The cases

[`asset_mounts_cases.toml`](asset_mounts_cases.toml), 58 cases in one new section, `assets`:

| Rule | Cases |
| --- | --- |
| §14.1 shape | `a-file-asset-is-found-by-its-mounted-path`, `a-folder-asset-is-found-below-its-mounted-path`, `a-folder-asset-at-may-end-with-a-slash`, `assets-may-be-written-as-an-array-of-tables`, `assets-in-the-deprecated-location-are-read`, `assets-on-a-file-list-mount` |
| §14.2 lookup | `a-root-mount-looks-up-below-the-project-root`, `a-file-beside-the-page-wins-over-an-asset`, `the-longest-asset-at-wins`, `the-reference-is-joined-to-the-page-directory`, `a-rooted-reference-is-not-looked-up`, `a-climb-above-mount-at-is-not-looked-up`, `only-the-pages-own-mount-sees-its-assets`, `a-host-page-does-not-look-up-assets`, `a-wildcard-image-with-a-candidate-beside-the-page-stays-there`, `a-wildcard-image-with-no-candidate-beside-the-page-is-looked-up`, `the-longest-asset-decides-even-when-its-file-is-missing` |
| §14.3 references | `an-asset-snippet-is-included`, `a-reference-in-an-included-asset-resolves-against-the-page`, `an-image-is-looked-up`, `a-download-is-looked-up` (and `literalinclude` throughout) |
| §14.4 confinement | `a-file-asset-is-found-by-its-mounted-path` (at `path_check = "error"`), `the-asset-file-by-its-physical-path-still-escapes`, `a-staged-folder-asset-is-inside`, `a-lookup-through-a-directory-link-in-a-folder-asset-escapes` |
| §14.5 output | `html-copies-every-asset-whether-referenced-or-not`, `dirhtml-copies-as-html-does`, `singlehtml-copies-nothing`, `a-builder-outside-the-html-family-copies-nothing`, `an-asset-with-a-source-suffix-is-not-a-document`, `copying-a-folder-asset-follows-its-file-links`, `copying-a-folder-asset-does-not-enter-its-directory-links`, `a-folder-asset-is-copied-unfiltered`, `a-root-mount-asset-is-copied-below-the-output-root` |
| §14.6 collisions | `two-assets-of-one-mount-at-one-at-are-refused`, `two-mounts-assets-at-one-output-path-are-refused`, `an-asset-at-a-pages-output-path-is-refused`, `a-file-below-a-folder-asset-at-a-pages-output-path-is-refused`, `an-asset-file-where-dirhtml-needs-a-folder-is-refused`, `an-asset-in-a-builder-folder-is-refused`, `an-output-collision-is-not-judged-where-nothing-is-copied` |
| §14.7 malformed and missing | `an-asset-src-with-a-glob-is-refused`, `an-absolute-at-is-refused`, `an-at-with-a-dot-dot-segment-is-refused`, `an-at-with-a-dot-segment-is-refused`, `an-empty-at-is-refused`, `an-at-with-an-empty-segment-is-refused`, `an-at-with-a-backslash-is-refused`, `an-asset-written-as-a-folder-naming-a-file-is-refused`, `an-asset-written-as-a-file-naming-a-directory-is-refused`, `an-asset-without-at-is-refused`, `an-asset-without-src-is-refused`, `an-unknown-key-in-an-asset-is-refused`, `assets-that-are-not-an-array-of-tables-are-refused`, `an-asset-naming-nothing-is-reported-and-dropped`, `an-asset-through-a-dangling-link-is-missing` |
| §14.8 interactions | `a-walked-file-declared-as-an-asset-stays-a-document`, `a-gated-off-mount-copies-nothing`, `a-gated-off-mounts-missing-asset-is-not-reported` |
| §14.9 release coupling | none: an older reader is not something a case can build |

Twelve cases carry a `ubcode` marker for the malformed row and five for the collision row;
`an-asset-file-where-dirhtml-needs-a-folder-is-refused` names a builder ubCode does not have and
is skipped there. `assets-that-are-not-an-array-of-tables-are-refused` carries no marker on the
expectation that ubCode's typed schema refuses a wrongly typed key at parse, as §1 rule 6 says
it does for the types it reads; its runner will say if it does not.

## 8. Decisions this draft took

The design rulings left these open, or did not reach them:

- **`singlehtml` copies nothing** (§14.5). Its pages are inlined into the root page and every
  cross-reference is rewritten to `#document-<docname>` (section 4), but a plain relative link is
  not rewritten, so from a mounted page it resolves from the root page's directory and misses
  `<outdir>/<mount_at>/<at>`. Copying would publish files no link written in a mounted page
  reaches; leaving it out is the narrower default, and copying later only adds files.
- **A missing `src` is a warning, `mounts.missing_asset`, and that asset is dropped**, the rest
  of the mount mounted (§14.7). A subtype of its own, not `mounts.missing_path`, because the
  effect differs (one asset, not the whole mount) and §7.1's subtypes are a stable contract a
  user suppresses by.
- **Not release-coupled** (§14.9), because `assets` changes neither the document set nor its
  names, and every reader without it reports both the key and each reference it would have
  answered.
- **The list of references** (§14.3) is what goes through `relfn2path` in 7.4.7 and 9.2.0,
  measured: `include`, `literalinclude` (and `:diff:`), `image` / `figure`, `download`,
  `graphviz`, `uml`, `mermaid`, `needimport`, `needreport :template:`. `csv-table :file:` and
  `raw :file:` are not, and sphinx-needs' `needuml` takes no file.
- **Confinement is per (document, file)** (§14.4). The rulings say a reference reaching an
  asset's file by its physical path is judged as today; Sphinx records files, not spellings, so
  for a document that reaches one file both ways the reader cannot tell the two references apart.
  The contract states the granularity, and asks ubCode, which could tell them apart, to use the
  same one.
- **Additions to the malformed list**: an `at` with a `\` (a separator on one platform and a
  file-name character on another, which ubCode already refuses in docname-shaped values) or with
  an empty segment (`a//b`), so every `at` has one spelling.
- **Output collisions are judged only by a builder that copies** (§14.6), while two assets of one
  mount with the same `at` are refused everywhere: the first is about outputs, the second makes
  the lookup itself ambiguous.
- **Declaring an asset removes nothing from the document set** (§14.8), which is what makes
  "assets do not change the document set" true and keeps the key out of §4's coupling rule.
- **Which files a folder asset holds**: every file below it, unfiltered, file links followed,
  directory links not descended — §9's rule for a `path_check_allow` folder, so the lookup, the
  confinement check and the copy see one set.
- **Where it hooks in** (section 5): an instance override installed at `env-before-read-docs`
  and removed at `env-updated`, rather than the class patch the reporter's extension uses.
