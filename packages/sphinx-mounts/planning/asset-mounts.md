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
| `assets` | array of tables | The mount's assets, each a table with the two keys `src` and `at`. Absent or empty: the mount has none. |

| Asset key | Type | Meaning |
| --- | --- | --- |
| `src` | string | The asset on disk, anchored and normalised like a `files` entry (§3): relative to the directory of the TOML file that declares the mounts array, `..` collapsed by string, symlinks kept. The **spelling** says what it names, never the disk, exactly as for `path_check_allow` (§4): written with a trailing `/` (on Windows a trailing `\` too), a **folder**, every file at any depth below which is an asset; otherwise exactly one **file**. |
| `at` | string | Where the asset appears, **relative to the mount's `mount_at`** (to the project root when `mount_at` is absent), `/`-separated. A folder asset's `at` names the folder, a file asset's the file. One trailing `/` is allowed and stripped; it does not make a file asset a folder. |

`at` is compared as written: no case folding and no Unicode normalisation, on any
platform, as Sphinx joins a directive's path as written. Two `at` values name one
place only when they are the same string once one trailing `/` is stripped. The
docname part of a mounted path (§14.2 step 2) is NFC, as every docname is (§4.1,
§6), so below a page directory whose name is not ASCII an `at` matches only when it
is written NFC.

Both tables can be written either way TOML allows (`assets = [{ src = …, at = … }]`,
or `[[source.mounts.assets]]` tables after the mount's own), and read the same.

### 14.2 The lookup

For a document **of the mount** (a mounted docname, §6 — never a host document,
and never a document of another mount), a **relative** path argument of one of the
references of §14.3 is resolved in this order:

1. **Beside the page, lexically.** The reference is joined to the directory of the
   document's **recorded** path (§3) and `.` and `..` are collapsed **by string**,
   symlinks kept, exactly as §3 records paths: a `..` after a directory link means
   the link's own parent, never its target's. If a file **exists** at that path,
   that is the answer, and no asset is consulted. For an image whose argument ends
   in `.*` (Sphinx's candidate selection), a file exists there when the pattern
   matches at least one file there. A link is judged by its target, so a dangling
   one does not exist.
2. **Its mounted path.** Otherwise the reference is joined to the document's
   docname directory (the docname without its last segment) and normalised
   lexically, `.` and `..` collapsed by string. If the result does not lie
   strictly below `mount_at` (for a root mount: if it climbs above the project
   root), the reference is **not** an asset lookup and keeps the answer of step 1.
   Otherwise the part below `mount_at` is the reference's **mounted path**.
3. **The longest asset.** Among the mount's assets, the candidates are a file
   asset whose `at` equals the mounted path, and a folder asset whose `at` equals
   it or is a parent of it, by whole segments (`data` is a parent of `data/x.txt`,
   never of `data-old/x.txt`). The candidate with the **longest** `at` wins. A
   file asset answers its `src`; a folder asset answers its `src` joined with the
   rest of the mounted path below its `at`. With no candidate, the reference keeps
   the answer of step 1.

A reference is split into segments on `/`, and on Windows on `\` too. `?` and `#`
are ordinary file-name characters here, as they are to Sphinx, which opens the path
as written: `img/logo.png?v=2` names a file of that name.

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

Step 1 holds for every reference of §14.3 in every mounted document, whether or
not its mount declares assets: it is how a mounted page's relative reference is
resolved, and the lookup only adds steps 2 and 3 to it.

### 14.3 Which references are looked up

This table is **closed**: both readers look up exactly these references, and no
other, whatever resolves it.

| Reference | reStructuredText | MyST |
| --- | --- | --- |
| an included file | `include` | `{include}`, MyST's own directive (its `:relative-images:` and `:relative-docs:` options: below) |
| a literal include and its diff | `literalinclude` (its argument and `:diff:`) | `{literalinclude}` |
| an image | `image`, `figure`, and the translated name `figure_language_filename` derives | `{image}`, `{figure}`, the inline `![alt](path)` |
| a download | the `download` role | the `{download}` role, and a `path:` link (`[text](path:files/a.pdf)`), which MyST makes a download before anything is resolved |
| a diagram file | the file argument of `graphviz`, `uml` (sphinxcontrib-plantuml), `mermaid` (sphinxcontrib-mermaid) | the same directives |
| a needs file and a report template | sphinx-needs' `needimport` (a local path) and `needreport` (`:template:`) | the same directives |

**Not looked up**, in either reader:

- the `:file:` option of `csv-table` and of `raw`, which docutils resolves itself
  against the file being read;
- a MyST link without a scheme (`[text](doxygen/index.html)`) and a `project:`
  link. How MyST classifies such a link — a document, a download, or a
  cross-reference — is outside this version: the lookup never answers it, so a
  plain link to an asset keeps the answer it has without assets (Sphinx warns
  `myst.xref_missing`), and never becomes a silent copy into `_downloads/`. A
  plain link reaches a copied asset in the HTML output by its mounted path
  (§14.5), as a link to any file in the output does;
- the references MyST's `{include}` rewrites under `:relative-images:` or
  `:relative-docs:`, which are rewritten against the snippet's **physical**
  directory before any reader resolves them, so the last paragraph of §14.2 does
  not hold for them. This version specifies nothing for them, and the corpus has
  no case;
- any reference with a scheme (`https://…`) or a `data:` URI;
- the reference of any directive or role not in the table, even where it resolves
  its path through `BuildEnvironment.relfn2path`. This reader closes the table **per
  call**, not per calling extension: it looks a reference up for a call made while a
  function the table names is running, and not for a call made from the content
  that function parses or from an event it emits. So an unlisted directive or role
  in an included MyST snippet, or in the content of an imported need, is not looked
  up, while a table entry there is; an `include-read` listener is not looked up,
  under `include` and MyST's `{include}` alike. Code that runs inside a table
  function's call without parsing content or emitting an event is inside it: a
  wrapper another extension put around a table function before this reader's own
  wrap has its calls looked up, as the function's own are. Sphinx's translated-name
  probe for an image (`figure_language_filename`) is looked up only where it serves
  the table's image and `graphviz` rows; probing for any other caller, it is not.

**When the lookup cannot be reached.** This reader looks a reference up from inside
the build, and a row of the table can stop reaching the lookup in three ways:
another extension replaces the environment's path resolution without delegating to
what it replaced; it registers its own directive under a table directive's name
(`override=True`), or disconnects one of the collectors that resolve images and
downloads, so the function the table names is no longer what runs; or a plugin
the project loads no longer has the function the table names. Then that row's
references resolve as they would without assets, so each one an asset alone would
answer is reported missing by its directive, and the reader says why, once per
build however many causes it finds: `mounts.asset_lookup_unreachable`, naming what
it found in the lookup's place, the directive's registered class, or the function
it could not find. It is reported only for a project with a contributing mount that
declares assets, and only about an extension **loaded in that project's
application** — one merely installed in the same Python environment is never
imported, wrapped or reported. ubCode resolves every row in its own code and has no
such report.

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

The `html` and `dirhtml` builders — by builder **name**, so a builder of another
name copies nothing even where it derives from them — copy the assets of every
mount that contributes to the build (§14.8): a file asset to
`<outdir>/<mount_at>/<at>`, and each file below a folder asset to the same place
joined with its path below `src` (`<outdir>/<at>` and below for a root mount) —
whether or not a page references it, so a plain link to a Doxygen page or a PDF
resolves.

**The copy agrees with the lookup.** Within one mount, a file is copied to an
output path only from the asset §14.2 step 3 would answer for that mounted path.
A folder asset's `at` **shadows** the files of every folder asset of the same mount
whose `at` is shorter, at and below it; a file asset's `at` shadows that one path
only, since step 3 answers a file asset for its own `at` and for nothing below it.
A shadowed path is copied from the inner asset or not at all: a file the inner
folder asset does not hold is not copied from the outer one, exactly as the lookup
does not fall back to it. A file an outer folder asset holds **below** a file
asset's `at` is not shadowed: its output path lies below the file asset's, and the
two collide (§14.6 rule 2).

- A file link is copied as the bytes of the file it names, as a regular file. A
  directory link below a folder asset is not descended (as §9 descends none for a
  folder's identity), and what is behind it is not copied.
- Below a folder asset every file is copied, hidden ones included: no ignore file,
  hidden-entry rule or exclusion pattern applies to an asset.
- A destination that already holds the same bytes, compared byte for byte, is not
  rewritten, so an incremental build leaves it, and its modification time, alone;
  one whose bytes differ is rewritten.
- Copying happens once the build has written its pages, and only when the build
  raised no exception. A warning never prevents it, whatever the build driver
  later makes of the warning count (`--fail-on-warning`, ubCode's `deny`); on
  Sphinx 7.x, `-W` without `--keep-going` raises at the first warning, and then
  nothing is copied.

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
mount's `mount_at`, the folder expansion and the shadowing of §14.5 are applied:

1. **Two assets of one mount with the same `at`** (§14.1: one trailing `/`
   stripped). This makes the lookup ambiguous, so it is refused in **every**
   builder, at configuration time.
2. **Two assets** whose output paths collide, file by file for a folder asset:
   two assets of different mounts, or, within one mount, a file asset whose `at`
   lies above another asset's, or a file asset with a file of an outer folder
   asset below its `at` (shadowing settles every other overlap within a mount).
3. **An asset and a page**: an asset whose output path collides with the output
   file the builder writes for a document — `<docname>.html` for `html`; for
   `dirhtml` `<docname>/index.html`, or `<docname>.html` for a docname whose last
   segment is `index`.
4. **An asset in a builder folder**: an asset whose output path lies below the
   builder's own `_static/`, `_images/`, `_downloads/` or `_sources/` folder, or
   is or lies below the doctree directory when that is inside the output directory
   (`sphinx-build` without `-d` puts it at `<outdir>/.doctrees`).
5. **An asset that holds or reads the build**: a folder asset whose resolved `src`
   is, or holds, the output directory or the doctree directory, which would copy
   earlier output into the output, more of it on every build; and any asset whose
   resolved `src` lies inside either, which would copy one build's output into the
   next.

Rules 2 to 5 are about what is copied, so they are judged only by a builder that
copies (§14.5), with that builder's page paths; a build with any other builder
builds the project. A folder asset's files are those on disk when the build
starts. A collision **stops the build** before any document is read and names
both claimants (`AssetCollisionError`, a hard error, not a warning). Only mounts
that contribute to the build take part (§14.8).

### 14.7 Malformed, unknown and missing entries

A configuration this reader cannot interpret is refused (`MountConfigError`,
naming the mount and the asset's position in its `assets`), like every other
malformed mount entry:

- `assets` that is not an array of tables;
- an asset table without `src` or without `at`;
- `src` or `at` that is not a string;
- `src` or `at` written with `*` or `?`, judged as written, exactly as a
  `path_check_allow` entry is (§9: `[` and `{` are ordinary file-name characters);
- `at` that is empty, starts with `/`, holds a `\`, or has an empty, `.` or `..`
  segment once its one trailing `/` is stripped (`a//b`, `a/./b`, `../x`, `data//`);
- `src` written as a folder that names an existing file, or written as a file that
  names an existing directory, each judged through a link — the messages
  `path_check_allow` gives (§4);
- two assets of one mount with the same `at` (§14.6 rule 1).

**An unknown key in an asset table is reported and ignored**
(`mounts.unknown_key`, naming `assets[M].<key>` of the mount), and the asset is
read without it — the posture of §4 for a mount entry, for §4's reason: a later
asset key must not abort every build on a reader that predates it.

**A `src` that names nothing on disk** is not malformed (§3: existence is not
normalisation). It is reported as `mounts.missing_asset`, naming the mount, the
asset and its path rendered as §3 renders paths, and **that asset** is dropped —
not looked up, not copied, shadowing nothing — while the rest of the mount, its
documents and its other assets, is mounted. Not a whole-mount skip (§7): an asset
is no document, so dropping it leaves no sibling page dangling, and each reference
to it is reported by its own directive. Judged through a link, so a dangling link
names nothing. Checked on every build, when the mounts are discovered.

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
- **Where a need comes from.** The source location sphinx-needs records for a need
  defined in an included asset snippet is not covered here; it belongs to
  sphinx-needs' own contract.

### 14.9 Release coupling

`assets` **never changes the document set or its names**, which is §4's test, so
it is not release-coupled: it may ship in one reader first. That is a judgement,
not a free pass. A reader without the key builds a different project, and says
so, but not of everything:

- **Reported**: the key itself (`mounts.unknown_key`, ubCode's
  `config.mount_unknown_key`); every `include`, `literalinclude`, image, download,
  diagram file and needs file it cannot find; every dependency outside the bundle.
- **Not reported**: a plain link to a file only the copy put in the output, which
  dangles in the published site; and an image whose translated name
  (`figure_language_filename`) only an asset provides, which falls back to the
  untranslated image in silence.
- **Lost, loudly**: the needs defined inside an included asset snippet, and the
  links into them. The build of the older reader still exits 0 without `-W`, with
  a needs.json that lacks them.

The judgement is that a loss announced by an error-level report on the include
itself is acceptable for a key that changes no docname: the author learns of it on
the first build, where a gating or renaming key would publish a different project
with nothing to say. A project should not lean on assets until every reader it runs
has the key.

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
| `assets` | array of tables | `[]` | Either mode. Files and folders the mount's documents use that are never documents, each `{ src = "...", at = "..." }`: `src` anchored like `files` (§3), a folder when **written** with a trailing `/` (as for `path_check_allow`), and `at` the place relative to `mount_at` where a relative reference of a document of the mount finds it when no file exists beside the page, and where the `html` and `dirhtml` builders copy it (§14). An unknown key in an asset table is reported and ignored, as on a mount entry. Never changes the document set, so it is not release-coupled (above). |
```

### 2.3 §3 step 1, and §7.1

§3 step 1, first sentence, becomes:

```markdown
**Step 1 — anchor.** A relative `dir`, `files`, `files_root` or asset `src` (§14) entry is made absolute against:
```

and step 2's first sentence names it too ("Every `dir`, every `files` entry, every
`files_root` and every asset `src` is then normalised **lexically**"). §3's last bullet
of consequences ("a relative reference in the file is looked up beside the listed path")
gains: "for every mounted document, as §14.2 step 1 states, `..` collapsed by string".

§7.1, two new rows, in alphabetical place:

```markdown
| `mounts.asset_lookup_unreachable` | a contributing mount declares assets, and a row of §14.3's table cannot reach the lookup: another extension replaced the environment's path resolution without delegating, re-registered a table directive or disconnected an asset collector, or a plugin loaded in the application lacks the function the table names (§14.3) | reported once per build; the rows concerned go on resolving without assets |
| `mounts.missing_asset` | an asset's `src` names nothing on disk, judging a symlink by its target (§14.7) | that asset dropped: not looked up, not copied; the rest of the mount is mounted |
```

the `mounts.unknown_key` row's condition becomes:

```markdown
| `mounts.unknown_key` | a mount entry, an asset table of one (§14.7) or a `variant_sources` entry carries an unmodelled key (§4), or the `[variants]` table does (§12.6) | reported only; the key is ignored |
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

### 2.6 §11: three new rows

Appended to the table. The corpus cites them by their first column.

```markdown
| A malformed `assets` entry (§14.7) | Hard `MountConfigError`, naming the mount and the asset; the build stops. | Reported (`config.mount_invalid`, at `source.mounts.N.assets.M`) and **that asset is dropped**; the mount and its other assets stand. | The posture of the invalid-`mount_at` row, for the same reason. Both readers fail closed: the asset is neither looked up nor copied, so a reference to it is reported by its directive in both. Corpus cases `an-asset-src-with-a-glob-is-refused` to `a-gated-off-mounts-malformed-asset-is-still-refused`. |
| An asset collision (§14.6) | The build stops (`AssetCollisionError`) before any document is read, naming both claimants. | Reported (`config.mount_asset_collision`) and the later claimant is dropped: a page wins over an asset; between assets of different mounts, the earlier mount; within one mount, the earlier asset; an asset under a builder folder is dropped; of a folder asset only the colliding file is dropped. | ubCode has no configuration-time hard stop, so a collision follows its report-and-drop posture, choosing the claimant §7 would choose for docnames (the host, then the earlier mount). Both readers refuse to let one file silently overwrite another, and both apply §14.5's shadowing first, so a lookup and a copy never disagree. Corpus cases `two-assets-of-one-mount-at-one-at-are-refused` and the collision cases after it. |
| A `?` or `#` in an image reference (§14.2) | An ordinary file-name character: `img/logo#1.png` is looked up as that file. | The image argument is cut at the first `?` or `#` before it is resolved (`clean_local_image_uri`), as ubCode does for every image, so `img/logo#1.png` is looked up as `img/logo`. | ubCode treats an image argument as a URI everywhere, and the lookup inherits that; changing it is a change to every image, not to assets. Downloads and the other rows keep the character in both readers. A **candidate for convergence**. Corpus case `a-hash-in-an-image-reference-is-a-file-name-character`. |
```

Every other point of §14 is **parity**, to be held by the corpus with no marker: the lookup
and its lexical step 1, the closed table of §14.3 (ubCode implements every row, including
`needimport` and `needreport :template:`, and none of the "not looked up" ones), confinement,
which builders copy (ubCode's `ubc build html` is its `html`; `ubc build pdf` copies nothing),
the shadowing, an unknown key in an asset table (`config.mount_unknown_key`, at
`source.mounts.N.assets.M.<key>`, the asset kept), the missing asset
(`config.mount_asset_missing`, a warning, that asset dropped), release coupling and the
interactions. `mounts.asset_lookup_unreachable` needs no row: it reports a fault in how this
reader reaches its own lookup, which ubCode, resolving each row in its own code, cannot have,
and no case can build it.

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
| 4 | Output: copy each asset; collisions are errors? | `html` and `dirhtml` copy everything the lookup would answer; every collision stops the build; `singlehtml` and every other builder copy nothing (§14.5, §14.6). | Copying for another builder adds files and changes no answer; relaxing a collision into an ordering rule only lets build a configuration that was refused. |
| 5 | Why the Bazel manifest, and can one generated `ubproject.toml` serve both the sandbox and the IDE? | Outside the contract: nothing in §14 depends on where the file comes from. | — |

On question 5, one constraint the contract already fixes is worth telling the reporter: the
mounts array is taken **whole** from the nearest file that declares it (§1 rule 6), so a
generated file layered over a hand-written one with `extend` has to carry the whole array —
each mount with its assets — not just the assets. Every `src` is anchored at the file that
declares the array (§3), so a file generated into a different directory from the one it
describes must write paths relative to itself.

Three more decisions in section 2 are defaults of the same kind:

- `at` is compared as written, with no case folding or Unicode normalisation (§14.1).
  Normalising later only lets match a reference that fails to match today.
- MyST's link classification, and the references its `{include}` rewrites under
  `:relative-images:` / `:relative-docs:`, are out of this version (§14.3). Looking them up
  later only answers a link that has no file today.
- `?` and `#` are file-name characters for the lookup (§14.2), which is what Sphinx does;
  ubCode's image handling cuts at them, declared in §11.

## 4. What was verified, and where

Measured against Sphinx **7.4.7** (`.venvs/sphinx-7`, the floor, with MyST-Parser 4.0.1) and
**9.2.0** (`.venv`, the newest the workspace installs, with MyST-Parser 5.2.0),
sphinxcontrib-plantuml 0.31, sphinxcontrib-mermaid 2.1.1, and the sphinx-needs in this tree.
The probes are under the session scratchpad (`sn2699/exp/`, `sn2699/proto/`, `sn2699/proto2/`);
the prototype override (`sn2699/proto2/ext/assetproto2.py`) is the one section 5 describes,
built with sphinx-mounts against a bundle reached through a directory link.

**Who calls `relfn2path`.** Every caller, by grep and by a probe extension that wrapped the
method and logged each call while building a page with every directive below:

| Caller | 7.4.7 | 9.2.0 |
| --- | --- | --- |
| `include` (`sphinx/directives/other.py`, `Include.run`) | :421 | :413 |
| `literalinclude` argument and `:diff:` (`sphinx/directives/code.py`, `LiteralInclude.run`) | :429, :424 | :463, :455 |
| `image` / `figure`, plain and `.*`, and the translated name (`sphinx/environment/collectors/asset.py`, `ImageCollector.process_doc`) | :62, :67, :79 | :70, :75, :87 |
| the `download` role and MyST's `path:` link (`asset.py`, `DownloadFileCollector.process_doc`) | :131 | :159 |
| `figure_language_filename` probing (`sphinx/util/i18n.py`, `search_image_for_language`) | :280 | :339 |
| `graphviz` file argument (`sphinx/ext/graphviz.py`, `Graphviz.run`) | :138 | :145 |
| `uml` (sphinxcontrib-plantuml `plantuml.py`, `UmlDirective.run`) | :128 | :128 |
| `mermaid` (sphinxcontrib-mermaid 2.1.1 `__init__.py`, `Mermaid.get_mm_code`, a helper `Mermaid.run` calls) | :116 | :116 |
| `needimport`, `needreport :template:` (`packages/sphinx-needs/src/sphinx_needs/directives/needimport.py`, `needreport.py`; `NeedimportDirective.run` is wrapped twice, by `@measure_time` and by `_refusing`, so the function that calls is not the class attribute) | :180, :182 | :180, :182 |
| MyST `{include}` (`myst_parser/mocking.py`, `MockIncludeDirective.run`) | :391 | :532 |
| MyST plain and `project:` links (`myst_parser/mdit_to_docutils/sphinx_.py`, `render_link_unknown`, `render_link_project`) — **not admitted** | :143, :88 | :147, :93 |

Not callers: `csv-table :file:` (Sphinx's `CSVTable` in `sphinx/directives/patches.py` only
rewrites a `/`-rooted path; a relative one goes to docutils, which resolves it against
`current_source`; the probe logged no call), `raw :file:` (docutils), and sphinx-needs'
`needuml` / `needarch`, which take no file argument at all. MyST's `{image}`, `{figure}`,
`{literalinclude}`, `{download}` and inline `![alt](path)` reach the Sphinx callers above
(measured for `{literalinclude}`, the inline image, `{download}` and a `path:` link).

**How the callers are recognised, measured.** The first prototype matched its caller's frame
against the code objects of the table's functions, and missed three rows on both versions:
`needimport` and `needreport` (decorated, so the class attribute's code is a wrapper's) and
`mermaid` (the call is in a helper). The second, `sn2699/proto2/`, uses the flags section 5
describes, and was built on 7.4.7 with MyST 4.0.1 and on 9.2.0 with MyST 5.2.0, each with
`-j 1` and `-j 2` and the `dummy` builder: one reST page with every reST row and one MyST page
with every MyST row, assets mounted beside a bundle, and two callers the table does not name: a
`probefile` directive, directly on both pages, inside the MyST `{include}`d snippet and inside the
content of the imported need; and a `proberole` role, on the reST page, inside the snippet and
inside the imported need. Each lookup was logged with the flag that admitted it:

| Row | Admitted by | Reference, looked up among assets |
| --- | --- | --- |
| `include` | `Include.run` | `snippets/inc.rst` |
| MyST `{include}` | `MockIncludeDirective.run` | `snippets/inc.md` |
| `literalinclude` and `:diff:`, and MyST `{literalinclude}` | `LiteralInclude.run` | `snippets/x.txt`, `snippets/y.txt`; and `snippets/w.txt` and `snippets/z.txt`, written inside the MyST snippet and inside the imported need |
| `image`, MyST `{image}` and `![alt](path)`, with `language = "de"` | `ImageCollector.process_doc` | `img/a.de.png` and `img/b.de.png`, the probes of `search_image_for_language` inside the collector's extent |
| `download`, MyST `{download}` and a `path:` link | `DownloadFileCollector.process_doc` | `snippets/x.txt` |
| `graphviz` | `Graphviz.run` | `snippets/g.de.dot` (its probe) and `snippets/g.dot` |
| `uml` | `UmlDirective.run` | `snippets/u.de.puml` and `snippets/u.puml` |
| `mermaid` | `Mermaid.get_mm_code` | `snippets/m.de.mmd` and `snippets/m.mmd` |
| `needimport` | `NeedimportDirective.run` | `snippets/needs.json` |
| `needreport :template:` | `NeedReportDirective.run` | `snippets/report.rst` |

Not looked up, as intended: the MyST plain link `doxygen/index.html` (unflagged, and inside the
snippet under MyST's `nested_render_text`), and every `probefile` and `proberole` call — direct,
inside the snippet, inside the imported need (under `RSTState.nested_parse` and `Inliner.parse`).
The four runs logged the same lookups; the one difference is that on 9.2.0 (docutils 0.22) the
page's own top-level `probefile` is unflagged where on 7.4.7 (docutils 0.21) it sits in a
section's `nested_parse`, not looked up either way. Every build exited 0, and `_downloads/` was
empty. With a later override that does not delegate (`PROTO_HOSTILE=1`), every table reference
fell back to the class method and the probe of section 5 reported the replacement on all four
runs; with one that delegates and is never removed (`PROTO_HOSTILE=chain`), every row was still
looked up and nothing was reported, and on a second, incremental build the earlier build's
partial, carried inside the other override through `environment.pickle`, answered nothing.

The review's probe (`sn2699/probe-review/flags/`), against the prototype as revised for the three
points above, on the same two versions and both `-j` values: an `include-read` listener's call is
suspended under `include` and under MyST's `{include}` alike (it was answered under `{include}`
before `EventManager.emit` was suspended); a wrapper around `LiteralInclude.run` installed at
`setup` has its call answered, and one around `Graphviz.run` installed after ours does not;
re-registering `literalinclude` with a class of its own (`override=True`) is reported once, naming
that class; a build whose configuration loads neither sphinxcontrib-plantuml nor
sphinxcontrib-mermaid, both installed, ends with neither module imported and nothing reported; and
the displacing override above is reported once per build although `env-updated` and
`build-finished` both check. The prototype's own case gave the same lookups as before, with no
report, on all four runs.

**Why MyST's plain links are excluded.** With an override that answers every caller, a page's
`[API](doxygen/index.html)` stops being an unresolved cross-reference (`myst.xref_missing`) and
becomes `<a class="reference download internal" href="_downloads/<hash>/index.html">`: MyST's
`render_link_unknown` sees a file, makes a download, and one file is copied into `_downloads/`
with no warning. With the admitted-caller set of section 5 the same page keeps its
`myst.xref_missing` warning and `#doxygen/index.html` link, and `_downloads/` holds nothing, on
both versions, serially and with `-j 2`.

**How `include` resolves.** In both versions `Include.run` (and MyST's
`MockIncludeDirective.run`) call `relfn2path` with no docname, so `env.docname` — the document
being read — is used at every depth. Measured: a page `sub/page.rst` including
`../snips/a.rst`, which includes `nested.rst`, got `sub/nested.rst`, not `snips/nested.rst`,
serially and with `-j 2`, on both versions. ubCode states and implements the same rule
(`resolve_include_path`, section 6). That is why §14.2 looks up a reference in an included
snippet from the including document.

**What `relfn2path` returns for a mounted document, and step 1.** It joins the reference to the
directory of `doc2path(docname, base=False)`, which for a mounted document is the recorded
absolute path (`mounter.py`: `_MountAwareProject` stores absolute paths in
`_docname_to_path`). 7.4.7 `normpath`s the join, which collapses `..` by string, and returns it
as both halves of its answer. 9.2.0 `resolve()`s the join (`environment/__init__.py:475`),
which follows a directory link **before** collapsing `..`, and returns a srcdir-relative
climbing form beside it (`_relative_path`). Measured on a bundle `dir = "../bundle"` where
`bundle` links to `cache/gen` and a page writes `.. literalinclude:: ../beside.txt`, with a
different `beside.txt` at the case root and in `cache/`: 7.4.7 includes the case root's,
9.2.0 includes `cache/`'s. With the prototype override both include the case root's, which is
what §3's recording and §14.2 step 1 say.

**What a missing include does.** docutils reports
`CRITICAL: Problems with "include" directive path` on both versions (§14.9).

**`singlehtml`, `dirhtml`, `text`.** `SingleFileHTMLBuilder.get_target_uri` returns
`#document-<docname>` for every document (`sphinx/builders/singlehtml.py`, both versions); the
builder writes the root document's page, `objects.inv` and `.buildinfo` and nothing else outside
`_static/`. `dirhtml` writes `<docname>/index.html`, or `<docname>.html` for a docname ending in
`index`: `DirectoryHTMLBuilder.get_outfilename` in 7.4.7; in 9.2.0 `DirectoryHTMLBuilder.get_output_path`,
to which the inherited `get_outfilename` delegates, so `get_outfilename` answers for both builders on
both versions. The `text` builder writes `<docname>.txt` and has no
`get_outfilename`.

**`copyfile` differs between the versions.** `sphinx.util.osutil.copyfile` compares with
`filecmp.cmp(..., shallow=False)` in both, but on a destination with different bytes 7.4.7
overwrites (an INFO `misc.copy_overwrite`) while 9.2.0 **refuses** without `force=True` (a
WARNING `misc.copy_overwrite`, nothing copied). The keyword differs too
(`__overwrite_warning__` against `force`). Section 5 uses a helper of its own with the same
byte comparison.

## 5. Implementation notes: sphinx-mounts

**Where the lookup hooks in.** Sphinx has no extension point for `relfn2path`: no event is
emitted in it, in either version, and every caller of section 4 calls `self.env.relfn2path`
directly. The reporter's extension replaces the method on the **class** for the length of a
build, which leaks into every other project built in the same process and into any other
extension doing the same. The proposal is an **instance** override, installed by
sphinx-mounts whenever the project has a live mount (step 1 of §14.2 applies to every mounted
page, assets or not), and told which calls to answer by **flags the table's callers set**,
never by inspecting the call stack:

- **Install** at `env-before-read-docs` — emitted on every build, after `find_files` has settled
  the document set and before any document is read, and before a parallel read forks.
  `previous = env.__dict__.get("relfn2path")` (another extension's instance override, or `None`
  for the class's own method, looked up on the class at each call, so a class patch made later
  is still reached); while `previous` is itself one of ours, a partial an earlier build in the
  same process left behind, it is replaced by that partial's own `previous`, so a long-lived
  process (sphinx-autobuild) does not grow the chain. Then
  `env.relfn2path = functools.partial(_relfn2path_with_assets, env, assets, previous)`. A
  function is a non-data descriptor, so an entry in the instance `__dict__` shadows the class
  attribute for every caller of section 4, and nothing else in the process sees it.
- **Flag the table's callers.** One `contextvars.ContextVar` holds a stack of flags; the override
  answers a call only when the flag on top is **admit**. Every wrapper below pushes its flag on
  entry and resets it in a `finally`, so a directive that raises (a missing include) leaves the
  stack as it found it (measured: the next unlisted directive and role on the page were not
  admitted). sphinx-mounts sets the flags from the callers' side, at `env-before-read-docs`, after
  every extension's `setup`, and idempotently. It touches only what the application **loaded**:
  Sphinx's and docutils' own rows always, a plugin's rows only when its extension is in
  `app.extensions` (`sphinx.ext.graphviz`, `sphinxcontrib.plantuml`, `sphinxcontrib.mermaid`,
  `sphinx_needs`, `myst_parser`), whose modules that extension's `setup` has already imported.
  It never imports a module to wrap it, so a plugin merely installed beside the project is
  neither loaded nor reported.
  - it wraps each function of section 4's table, on its class, with `functools.wraps` so
    `__wrapped__` and the name survive, in a wrapper that pushes **admit** for the length of the
    call: `sphinx.directives.other.Include.run`, `sphinx.directives.code.LiteralInclude.run`,
    `sphinx.ext.graphviz.Graphviz.run`, `sphinxcontrib.plantuml.UmlDirective.run`,
    `sphinxcontrib.mermaid.Mermaid.get_mm_code` (the helper that calls, so the wrap sits at the
    call point), `sphinx_needs.directives.needimport.NeedimportDirective.run` and
    `needreport.NeedReportDirective.run`, and `myst_parser.mocking.MockIncludeDirective.run`. The
    class attribute is wrapped as it is found, so `NeedimportDirective.run` is wrapped outside
    whatever decorators it carries (`@measure_time`, `_refusing`), and a later replacement of an
    admitted function is wrapped in turn at the next build. Before wrapping, the attribute's whole
    `__wrapped__` chain is walked (with a guard against a cycle); a wrapper of ours with the same
    flag found anywhere in it means the attribute is not wrapped again, so another extension that
    wraps over ours between two builds in one process does not get a second wrap of ours inside it;
  - the two collectors are reached through their listeners, because `ImageCollector` and
    `DownloadFileCollector` connected their **bound** `process_doc` while the built-in extensions
    loaded, before sphinx-mounts, so wrapping the class reaches nothing: each `doctree-read`
    entry in `app.events.listeners` whose handler is bound to one of them is replaced in place
    by `entry._replace(handler=<wrapper>)`, keeping its id, priority and position (measured on
    7.4.7 and 9.2.0: `EventListener` is a `NamedTuple` there in both). That is a private Sphinx
    name, so it lives in `mounter.py` with its comment, as the package's `AGENTS.md` requires;
  - it wraps the entry points that parse **nested content**, and the one that runs other
    extensions' listeners, in a wrapper that pushes **suspend**: docutils' `misc.Include.run`
    (which Sphinx's `include` calls), `RSTState.nested_parse` and `Inliner.parse`, MyST's
    `DocutilsRenderer.nested_render_text`, and Sphinx's `EventManager.emit` (through which
    `app.emit` and `emit_firstresult` go). So a table entry that parses content — a MyST
    `{include}`, imported need content — admits its own call and not the unlisted directives and
    roles in that content, while a table entry inside the content pushes **admit** again and is
    answered; and a listener a table entry triggers — `include-read`, which Sphinx emits under `include` from
    inside docutils' `Include.run` (its patched `insert_input`), and `MockIncludeDirective.run`
    emits directly under MyST's `{include}` —
    is suspended in both syntaxes. The collectors still answer: their own listener wrappers push
    **admit** above the **suspend** of the `doctree-read` emit;
  - `search_image_for_language` is not wrapped. Its two callers, the image collector and
    `graphviz`, are table entries, so its probe is answered inside their extent; called by
    anything else it is unflagged and gets the class method's answer.

  The wrappers are left in place for the life of the process. Outside a build of a project with
  a live mount nothing reads the flag, so they change no answer anywhere else. A flag stack is
  per thread and per process, so a forked parallel reader starts with an empty one. A function
  of the table that a loaded plugin no longer has is not wrapped. Its row then resolves as
  without assets, and the build reports it (**Detect** below). Each row is pinned by a suite test
  on every supported version. What the flags cannot tell apart is code that runs within a table
  function's call without parsing or emitting: a wrapper another extension installed around
  `LiteralInclude.run` at its `setup`, before ours, runs inside our admit and its own
  `relfn2path` call is answered from assets (measured), while one installed after ours runs
  outside it and is not. §14.3 states this as "closed per call".
- **Answer.** For an admitted call, a mounted document (its docname in `project._doc_roots`) and
  a relative reference, the override answers §14.2 itself: step 1 lexically (the recorded
  directory, `os.path.join`, `os.path.normpath`; for `.*`, a `glob` there), then steps 2 and 3.
  Everything else goes to `previous`, under a pushed **suspend**, so that an older partial of ours
  that another extension's override still holds further down the chain passes the call through
  rather than answering it with an earlier build's assets. The answer for a file — step 1's or an asset's — is built
  **directly from that file**, never routed back through Sphinx's join, which on 9.x would
  follow a directory link in the page's recorded directory before collapsing `..` and name the
  wrong file: the absolute half is the file `Path.resolve()`d where the running Sphinx resolves
  (`sphinx.version_info >= (8, 1)`, the version §9 records as the first to store resolved
  dependencies; 9.2.0 measured) and `os.path.normpath`ed before it; the srcdir-relative half is
  derived from it as that version derives it (`_relative_path(abs, srcdir).as_posix()` from 8.1,
  `canon_path(abs)` before, which for a mounted document is the absolute path, as 7.4.7's own
  answer is). The private `_relative_path` and `canon_path` uses live in `mounter.py`, as the
  package's `AGENTS.md` requires. On Sphinx 8.1 and later this changes the answer for a `..`
  reference from a mounted page whose recorded directory crosses a directory link, from the
  link target's parent to the link's own parent — a user-visible change, owed a changelog entry,
  that makes those versions agree with 7.x and with §3's recording. It does **not** make them
  agree with ubCode as it is today: its image `stat` and its include `canonicalize` follow the
  link too, and section 6 lists them as changes ubCode owes.
- **Record.** It records each file the lookup answered in a per-document environment attribute
  (purged at `env-purge-doc`, merged at `env-merge-info`, as `_UNWIRED_ENTRIES_ATTR` is), which
  is what §14.4 needs: the confinement check sees only files, so the lookup has to say which
  files it answered for which document.
- **Detect** a lookup the table cannot reach (§14.3, `mounts.asset_lookup_unreachable`), only when
  a contributing mount declares assets, at `env-updated` and again at `build-finished`, before
  removing: if `env.__dict__["relfn2path"]` is not ours, the override pushes **probe** and calls
  `env.relfn2path` once with a reference no file has, for a found document. Our override, reached
  under **probe**, marks the probe reached and delegates. If the mark is not set (or the call
  raises), a later override replaced ours without delegating, and the warning names its type
  (for a `functools.partial`, its `func`'s qualified name). The install reports, under the same
  subtype, two more causes. One is each function of the table that a loaded plugin lacks. The
  other is each table directive whose registered class — what
  `docutils.parsers.rst.directives._directives` holds for `include`, `literalinclude`, `graphviz`,
  `uml`, `mermaid`, `needimport` and `needreport` (MyST's `{include}` resolves `include` there too)
  — no longer leads to our wrapper: its function's whole `__wrapped__` chain is walked, so a
  subclass that inherits the wrapped function passes and a class registered with `override=True`
  that does not, fails. A collector whose `doctree-read` listener is gone is reported too. The
  report is made **once per build**: the install, `env-updated` and `build-finished` share one
  flag on the environment, reset at the install, and whichever finds a cause first reports every
  cause it found then; `build-finished` checks only if `env-updated` did not already remove our
  override. A delegating
  override installed after ours is reached by the table's calls with the flag still on top, so
  every row is still answered, and nothing is reported; one installed and removed again while
  documents are read is not seen. Measured with the prototype on both versions and both `-j`
  values (section 4).
- **Remove** at `env-updated` (every document read, before the environment is pickled), and once
  more at `build-finished`, so a build that fails between the two leaves nothing behind. Both
  removals act only if `env.__dict__["relfn2path"]` is still **ours** (a `functools.partial`
  whose `func` is `_relfn2path_with_assets`): then `previous` is put back, or the entry deleted
  when `previous` is `None`; another extension's override installed after ours is left alone.
  `BuildEnvironment.__getstate__` copies `__dict__` (7.4.7 :275, 9.2.0 :242), so the removal is
  what keeps `environment.pickle` free of sphinx-mounts names, the discipline
  `_MountAwareProject.__getstate__` already follows — with one exception it cannot help: a
  delegating override of another extension that is still installed holds our partial, and the
  pickle carries it inside theirs. That partial holds only the environment, a tuple of plain
  values and its own `previous`; it is inert on the next build, which passes every call through
  it under **suspend** (measured: an incremental second build with such an override gave the
  first build's lookups and no others). Measured with the prototype on both
  versions: after removal `environment.pickle` holds no `functools.partial`; with `-j 2` each
  worker pickles its environment with the partial in it (`Builder._read_parallel`), and that
  round trip works because the partial holds only the environment, a tuple of plain values and
  `previous` — no code object and no flag: holding code objects in the partial, as the first
  prototype did, made `-j 2` fail on 9.2.0 ("Sphinx parallel build error").

**Configuration** (`config.py`). An `AssetConfig` frozen, slotted dataclass (`src: Path`, the
recorded path; `at: str`, its one trailing `/` stripped; `folder: bool`, from the spelling) and
`MountConfig.assets: tuple[AssetConfig, ...] = ()`, parsed in `MountConfig.from_dict` for a
TOML table and a `conf.py` mapping alike; an unknown key in an asset table goes through the
helper that reports `mounts.unknown_key` for a mount entry, naming `assets[M].<key>`. The
spelling helpers are `path_check_allow`'s: `_refuse_allow_spelling` for the glob (applied to
`at` too), `_is_folder_spelling` for the trailing separator, and the disk-kind check of
`_check_allow_entries` for the F5 refusal. The duplicate-`at` check of §14.6 rule 1 belongs
here too, since it needs no disk.

**Discovery** (`mounter.py`). `_attach_mount` checks each asset's `src` exists
(`mounts.missing_asset`, through `_mount_problem`, which already sends a gated mount's report
to the debug log) and records the mount's live assets where the lookup and the copy find
them: either on `DocRoot` (one more field, which the confinement check reads already) or in a
per-mount table on `_MountAwareProject`, excluded from its `__getstate__` like its other
fields.

**Collisions and copying** (`extension.py`). Rules 2 to 5 of §14.6 run at
`env-before-read-docs` when `app.builder.name` is `html` or `dirhtml`: each mount's folder
assets are expanded once (file links followed, directory links not descended, nothing filtered)
into an output plan with §14.5's shadowing applied — a mounted path goes to the asset the lookup
would answer, or nowhere — and the plan is compared across mounts, with every document's output
file (`app.builder.get_outfilename(docname)`, which on 9.2.0 delegates to the `get_output_path`
`dirhtml` overrides), with the four folders and, when it lies inside the output directory, the
doctree directory (rule 4), and every asset's resolved `src` with `app.outdir` and `app.doctreedir`
in both directions (rule 5); a collision raises
`AssetCollisionError`. Making it a subclass of `MountConfigError` keeps the conformance runner's
refusal tuple as it is. The plan is copied at `build-finished` when its `exception` is `None`,
with a helper of our own — `filecmp.cmp(src, dest, shallow=False)`, which reads both files and
compares their bytes, as Sphinx's `copyfile` does, so a regenerated asset with the same size and
a fixed modification time (a Nix store, a reproducible archive) is still rewritten;
`shutil.copyfile`; then the times copied — rather than `sphinx.util.osutil.copyfile`, whose
overwrite behaviour and keyword differ between the supported versions (section 4). Reading an
unchanged Doxygen tree twice per build is the price of that promise.

**Confinement** (`extension.py`, `_on_check_path_confinement`). One more acceptance test, after
`path_check_allow` and before the identity set: the dependency, resolved, is one the lookup
recorded for this document, and it passes §14.4 against the asset that answered it (equal to
a file asset's resolved `src`; under a folder asset's resolved `src`, or in its file-link
targets, through `BundleTargets.in_allowed_folder`).

**Environment version.** The per-document lookup record is a new environment attribute and
`_MountAwareProject` gains state, so `env_version` goes from 4 to 5 with a note in the style of
the existing ones.

**Tests.** The corpus cases (section 7) and, for what the corpus cannot express, suite tests in a
new `tests/test_assets.py`, each on every supported Sphinx:

- `test_lookup_under_a_linked_bundle_root` — the bundle reached through a directory link, an
  asset and a `..` reference whose lexical and physical answers differ: the asset's own bytes
  and the lexical file, on 9.x as on 7.x (M1's shape);
- `test_each_admitted_caller_is_looked_up[<row>]` — one parametrised case per row of §14.3,
  each an asset only the lookup can answer, so a row that stops being looked up turns red
  instead of quietly reporting a missing file. The ids, one per row of section 4's proof table
  and each run on every supported version, serially and with `-j 2`: `include`,
  `myst-include`, `literalinclude`, `literalinclude-diff`, `myst-literalinclude`, `image`,
  `image-language-probe`, `myst-image`, `myst-inline-image`, `download`, `myst-download`,
  `myst-path-link`, `graphviz`, `graphviz-language-probe`, `uml`, `mermaid`, `needimport`,
  `needreport-template`. The corpus runs `include`, `literalinclude`, `image` and `download` as
  well; the suite holds every row because the corpus builds no MyST page and installs no diagram
  plugin. This test is a precondition for merging: it is the only thing that catches a decorator,
  a helper or a renamed function between a row and the lookup;
- `test_a_table_entry_inside_nested_content_is_looked_up` — a `literalinclude` inside a MyST
  `{include}`d snippet and inside imported need content is answered;
- `test_nested_content_in_an_admitted_extent_is_not_looked_up` — an unlisted directive and an
  unlisted role, from a test extension, inside the same two places get the class method's answer;
- `test_an_event_listener_inside_a_table_entry_is_not_looked_up[include|myst-include]` — an
  `include-read` listener's own `relfn2path` call gets the class method's answer in both syntaxes;
- `test_a_wrapper_installed_before_ours_is_looked_up` — pins §14.3's "closed per call": a test
  extension's wrapper around `LiteralInclude.run`, installed at its `setup`, has its call answered,
  and one installed after ours does not;
- `test_a_myst_link_is_never_looked_up` — a plain and a `project:` link to an asset keep
  `myst.xref_missing`, and `_downloads/` stays empty;
- `test_an_unlisted_caller_is_not_looked_up` — the same test extension's directive and role on a
  page, and a call of `search_image_for_language` from it, get the class method's answer;
- `test_override_chains_and_leaves_others_alone` — a second instance override installed before
  ours is called for every other reference; one installed after ours that delegates still sees
  every row looked up, reports nothing and survives both removals; and on an incremental second
  build, with that override still holding our first partial, the lookups are the first build's;
- `test_a_displacing_override_is_reported` — one installed after ours that does not delegate is
  named by `mounts.asset_lookup_unreachable`, exactly once although `env-updated` and
  `build-finished` both check, and the references resolve without assets;
- `test_a_missing_table_function_is_reported` — with a loaded plugin's function deleted by the
  test, `mounts.asset_lookup_unreachable` names it, and a project without assets reports nothing;
- `test_a_reregistered_table_directive_is_reported` — `literalinclude` re-registered with a class
  of its own (`override=True`) is named; one re-registered with a subclass of `LiteralInclude` that
  inherits `run` is looked up and not reported;
- `test_a_disconnected_collector_is_reported` — the image collector's listener disconnected by the
  test is named;
- `test_an_unloaded_plugin_is_neither_imported_nor_reported` — a project that does not load
  sphinxcontrib-mermaid, with it installed (and with its function deleted), builds with the module
  absent from `sys.modules` and nothing reported;
- `test_a_rewrap_between_builds_is_not_wrapped_twice` — two builds in one process with a test
  extension wrapping `LiteralInclude.run` over ours in between: the chain holds one wrapper of ours,
  and every row is looked up once per reference;
- `test_override_is_gone_after_the_build` — absent from `env.__dict__` and from
  `environment.pickle`, serially and with `-j 2`, and a second application built in the same
  process without assets sees the class method; built twice in one process with assets, the
  chain holds one partial of ours;
- `test_an_unchanged_copy_is_left_alone` and `test_a_changed_copy_with_the_same_mtime_is_rewritten`;
- `test_a_folder_asset_holding_the_output_is_refused`, `test_an_asset_from_inside_the_output_is_refused`
  and `test_an_asset_into_the_doctree_directory_is_refused` (§14.6 rules 4 and 5, about the output
  and doctree directories the corpus runner chooses for itself);
- `test_an_included_asset_snippet_defines_a_need`, which sphinx-needs then holds.

## 6. Implementation notes: ubCode

Read at `useblocks/ubcode@84424eeb` (`origin/main`), read-only. ubCode has no single
`relfn2path`. Every place that resolves a §14.3 reference against a document needs the
lookup, and needs the host document's mount and docname (`MountTable::docname_with_origin_rank`,
`rust/ubc_needs/src/file.rs`) and that mount's resolved assets threaded in. They are:

1. **Included files.** `ubc_ast::resolve_include_path` (`rust/ubc_ast/src/includes/include.rs`)
   is the one function for `include` and `literalinclude` (and `raw :file:`, which must not take
   the lookup). It already resolves against the top-level host document at every depth, as
   Sphinx does. It takes `(argument, src_dir, host_file)` and knows nothing of mounts. Its call
   sites: the index's `PrefetchProvider::resolve` (`rust/ubc_parser_ctrl/src/include_prefetch.rs`),
   `rust/ubc_parser_ctrl/src/process_file.rs:3417`, the editor's provider
   (`rust/ubc_lsp/src/ext/include.rs`), and `select_report_template`
   (`rust/ubc_parser_ctrl/src/report_template.rs:189`, its call at :196), which is `needreport
   :template:`.
2. **Images and downloads.** `resolve_local_image_path`, `resolve_local_image_source` and
   `resolve_local_image_glob`, and the per-build `GlobImageMemo` built on them
   (`rust/ubc_parser_ctrl/src/image_uri.rs`). Their callers: the site image and download tables
   (`resolve_site_images`, `resolve_site_downloads`, `page_download_pairs` in
   `rust/ubc_build_html/src/lib.rs`), the render (`resolve_image_href`, `resolve_download_href`,
   `make_image_resolver` in `rust/ubc_build_html/src/page.rs`), the build IR
   (`rust/ubc_build_ir/src/walk.rs`) and the PDF builder (`rust/ubc_build_pdf/src/lib.rs:2282`).
   They take `(clean, doc_dir, srcdir)`; the `.*` branch needs the "a match beside the page" test
   of §14.2 step 1. A download produced by a MyST **plain** link that `link_scheme.rs` classifies
   as a download by its extension (`LinkRef::Download`, `rust/ubc_parser_md/src/link_scheme.rs`)
   must **not** take the lookup (§14.3); the `{download}` role and a `path:` link (the same
   enum's `LinkTarget::Path` arm) must.
3. **Diagram files.** `ubc_sphinx::image::ImageType::new`, which resolves the file form of the
   diagram directives (the containment registry's "diagram-file resolver"). Its call sites:
   `rust/ubc_parser_ctrl/src/process_file.rs:3736`, `rust/ubc_sphinx/src/diagram_assets.rs:194`,
   `rust/ubc_build_pdf/src/lib.rs:2190`, and the editor's `rust/ubc_lsp/src/ext/rst/hover.rs:348`
   and `rust/ubc_lsp/src/ext/rst/completions.rs:1427`.
4. **Needs files.** `needimport`'s local path is resolved by `make_local_path`
   (`rust/ubc_needs/src/file.rs:3175`, called at :2189 and :2194). It takes the lookup like the
   rest, so an asset needs.json imports the same needs in both readers. Implemented, not
   declared: a needs file only Sphinx finds is the divergence in which needs exist that this
   whole feature is meant to remove.

**Step 1 is lexical** (§14.2). The image path joins `doc_dir` and the argument and then
`stat`s, and the include path `canonicalize`s: both follow a directory link before a `..`
after it, so both must collapse `..` by string (`normalize_path_to`, as the recorded paths
already are) before touching the disk, for a mounted document.

`image_uri::containment_consumers()` is the registry of every surface that turns a URI into a
file it opens, and its comment says registering a new one is a human act: the lookup is a
change to each consumer's resolution, and the wire-form property gate
(`rust/ubc_build_html/tests/wire_form_property.rs`) should drive it. The image argument's `?` /
`#` cut (`clean_local_image_uri`) stays, declared in §11.

**Configuration** (`rust/ubc_config/src/mounts.rs`). `MountConfig` (the schema struct, whose
doc comments are published as JSON-schema descriptions: user-facing only) gains `assets`;
`MountR` gains the resolved list, validated in `resolve_mount` with `config.mount_invalid` at
`source.mounts.N.assets.M` and the asset dropped (§11 row), the spelling read as
`PathCheckAllowR` reads it, an unknown key reported as `config.mount_unknown_key` at
`source.mounts.N.assets.M.<key>` with the asset kept. Serialising the resolved list puts it into
the configuration hash the cache directory is keyed by, so a project that adds assets gets a
fresh cache; a project without them computes what it computes today, except where step 1's
lexical `..` changes an answer, which is a semantics change for `CACHE_VERSION` to weigh with
its ledger note.

**Confinement** (`rust/ubc_parser_ctrl/src/mount_escape.rs`, `mount_path_escapes`). The check
is per reference there, but §14.4 is per (document, file): collect the files the document's
lookups answered first, then accept an asset reference or a dependency whose resolved path is
one of them and passes §14.4 — the folder half is the `path_check_allow` folder rule the module
already has (`allowed_folders`, `resolved_folders`, the folder's file-link targets in the
identity set).

**Copying** (`rust/ubc_build_html/src/lib.rs`). Beside `copy_referenced_assets` (the `_images/`
and `_downloads/` families) and `stream_content_assets`, a third family: every live mount's
assets with §14.5's shadowing applied, through the projection's `write_compared`
(`rust/ubc_build_html/src/projection.rs`), which already leaves an unchanged destination alone.
The collision check needs the page set (`<docname>.html`, as `lib.rs` writes it), the builder
folders and the output directory, which rule 5 compares with every asset's resolved `src` both
ways (ubCode has no doctree directory, so rule 4's second half has nothing to guard); its posture is the §11 row: report
`config.mount_asset_collision` and drop the later claimant. `ubc build pdf` copies nothing.

**Release.** Not coupled (§14.9): ubCode can ship `assets` before or after sphinx-mounts, and
until it does it reports `config.mount_unknown_key` and most references the key would answer.

## 7. The corpus schema extension, and the cases

### 7.1 The new fields

Worded as they are to be pasted into the corpus header's rules:

```text
#   - `builder` (optional) is the builder the case is built with; absent, `dummy`. A case
#     naming one is about what the build writes, and states `copied` unless it refuses. A
#     runner whose tool has no such builder SKIPS the case, saying why, as it skips a
#     symlink it cannot create; ubCode's `html` is `ubc build html`
#   - in `expect`:
#       dependencies - optional: for each listed docname (host or mounted), every EXISTING
#                    file the document reads through a reference of the contract's table
#                    14.3 -- an include, a literalinclude, an image, a download, a diagram
#                    file, a needs file, a report template; the list is exhaustive -- each
#                    RESOLVED (symlinks followed) and relative to the resolved `host/`,
#                    `/`-separated, sorted by code point; `[]` for none. A docname not
#                    listed is not compared
#       copied     - required when `builder` is given and the case does not refuse, absent
#                    otherwise: every file below the output directory except the output
#                    file of each document, what is below the builder's own `_static/`,
#                    `_images/`, `_downloads/` and `_sources/`, and the other files the
#                    builder writes itself (each runner lists its builder's), keyed by its
#                    path relative to the output directory, `/`-separated, each mapped to
#                    the file whose bytes it holds, as recorded (section 3) and relative to
#                    `host/`. `{}`: nothing copied
```

`findings` stays a multiset of classes; the two new classes are in section 2.7. A collision is
a refusal for this reader (`refused = true`), as a malformed entry is, because the build stops
before any document is read; ubCode's answers are its `divergent` markers.

### 7.2 What the runner gains

In `tests/test_mount_mapping_conformance.py`, when the cases move:

- `EXPECTED_CASE_COUNT` up by the number of cases moved (68 today); `"assets"` last in
  `SECTIONS`; the two classes in `CLASSES`; `builder` in `_CASE_KEYS`; `dependencies` and
  `copied` in `_EXPECT_KEYS` (and so in `_MARKER_KEYS`);
- `_check_case` / `_check_expectation`: `builder` one of the builders the runner knows;
  `copied` present exactly when `builder` is and the expectation does not refuse; each
  `dependencies` list sorted and unique, of a listed docname;
- `_run`: build with `case.get("builder", "dummy")`; read `dependencies` from
  `app.env.dependencies[docname]`, each joined to `srcdir`, resolved, kept if it is a file, and
  rendered relative to the resolved `host/`; read `copied` by walking the output directory and
  leaving out
  - each document's output file, computed per builder rather than through a method only some
    builders have: `html` and `dirhtml` through `app.builder.get_outfilename(docname)` (on 9.2.0 it delegates
    to `get_output_path`), `singlehtml` the root document's `<root_doc>.html` only, `text`
    `<docname>.txt`, a builder that has no `get_outfilename`;
  - the four builder folders;
  - the builder's own files: `html` `genindex.html`, `search.html`, `searchindex.js`,
    `objects.inv`, `.buildinfo`; `dirhtml` `genindex/index.html` and `search/index.html` in place
    of the first two; `singlehtml` `objects.inv` and `.buildinfo`; `text` nothing;

  then check each listed file holds the bytes of its source;
- `_problems`: compare `dependencies` for the listed docnames, and `copied`, when the expectation
  states them.

The cases were checked for structure with the runner's own `_check_case`, its key sets patched
as above, `copied` checked present exactly for the builder cases that do not refuse, every
`ubcode` marker matched against section 2.6, and no clash with a live case name.

### 7.3 The cases

[`asset_mounts_cases.toml`](asset_mounts_cases.toml), 68 cases in one new section, `assets`:

| Rule | Cases |
| --- | --- |
| §14.1 shape | `a-file-asset-is-found-by-its-mounted-path`, `a-folder-asset-is-found-below-its-mounted-path`, `a-folder-asset-at-may-end-with-a-slash`, `assets-may-be-written-as-an-array-of-tables`, `assets-in-the-deprecated-location-are-read`, `assets-on-a-file-list-mount` |
| §14.2 lookup | `a-root-mount-looks-up-below-the-project-root`, `a-file-beside-the-page-wins-over-an-asset`, `the-longest-asset-at-wins`, `the-reference-is-joined-to-the-page-directory`, `a-file-list-page-looks-up-from-its-docname-directory`, `a-rooted-reference-is-not-looked-up`, `a-climb-above-mount-at-is-not-looked-up`, `only-the-pages-own-mount-sees-its-assets`, `a-host-page-does-not-look-up-assets`, `a-wildcard-image-with-a-candidate-beside-the-page-stays-there`, `a-wildcard-image-with-no-candidate-beside-the-page-is-looked-up`, `the-longest-asset-decides-even-when-its-file-is-missing`, `a-hash-in-an-image-reference-is-a-file-name-character` |
| §14.3 references | `an-asset-snippet-is-included`, `a-reference-in-an-included-asset-resolves-against-the-page`, `an-image-is-looked-up`, `a-download-is-looked-up` (and `literalinclude` throughout) |
| §14.4 confinement | `a-file-asset-is-found-by-its-mounted-path` (at `path_check = "error"`), `the-asset-file-by-its-physical-path-still-escapes`, `a-staged-folder-asset-is-inside`, `a-lookup-through-a-directory-link-in-a-folder-asset-escapes` |
| §14.5 output | `html-copies-every-asset-whether-referenced-or-not`, `dirhtml-copies-as-html-does`, `singlehtml-copies-nothing`, `a-builder-outside-the-html-family-copies-nothing`, `an-asset-with-a-source-suffix-is-not-a-document`, `copying-a-folder-asset-follows-its-file-links`, `copying-a-folder-asset-does-not-enter-its-directory-links`, `a-folder-asset-is-copied-unfiltered`, `a-root-mount-asset-is-copied-below-the-output-root`, `the-longest-asset-at-also-decides-the-copy`, `a-shadowed-path-is-not-copied-from-the-outer-folder` |
| §14.6 collisions | `two-assets-of-one-mount-at-one-at-are-refused`, `two-mounts-assets-at-one-output-path-are-refused`, `a-file-asset-above-another-asset-of-its-mount-collides`, `a-folder-file-below-a-file-asset-collides`, `an-asset-at-a-pages-output-path-is-refused`, `a-file-below-a-folder-asset-at-a-pages-output-path-is-refused`, `an-asset-file-where-dirhtml-needs-a-folder-is-refused`, `an-asset-in-a-builder-folder-is-refused`, `a-page-beside-a-folder-asset-of-its-name-is-no-collision`, `an-output-collision-is-not-judged-where-nothing-is-copied` |
| §14.7 malformed, unknown and missing | `an-asset-src-with-a-glob-is-refused`, `an-at-with-a-glob-is-refused`, `an-absolute-at-is-refused`, `an-at-with-a-dot-dot-segment-is-refused`, `an-at-with-a-dot-segment-is-refused`, `an-empty-at-is-refused`, `an-at-with-an-empty-segment-is-refused`, `an-at-with-a-backslash-is-refused`, `an-asset-written-as-a-folder-naming-a-file-is-refused`, `an-asset-written-as-a-file-naming-a-directory-is-refused`, `an-asset-without-at-is-refused`, `an-asset-without-src-is-refused`, `a-gated-off-mounts-malformed-asset-is-still-refused`, `assets-that-are-not-an-array-of-tables-are-refused`, `an-unknown-key-in-an-asset-is-reported-and-ignored`, `an-asset-naming-nothing-is-reported-and-dropped`, `an-asset-through-a-dangling-link-is-missing` |
| §14.8 interactions | `a-walked-file-declared-as-an-asset-stays-a-document`, `a-gated-off-mount-copies-nothing`, `a-skipped-mount-copies-nothing`, `a-gated-off-mounts-missing-asset-is-not-reported` |
| §14.9 release coupling | none: an older reader is not something a case can build |
| §14.3 when the lookup cannot be reached | none: it needs another extension or a broken plugin, which the suite builds (section 5) |

Thirteen cases carry a `ubcode` marker for the malformed row, seven for the collision row and one
for the `?`/`#` row; `an-asset-file-where-dirhtml-needs-a-folder-is-refused` names a builder
ubCode does not have and is skipped there. `assets-that-are-not-an-array-of-tables-are-refused`
carries no marker on the expectation that ubCode's typed schema refuses a wrongly typed key at
parse, as §1 rule 6 says it does for the types it reads; its runner will say if it does not.

### 7.4 Held for the step 1 decision

The case below tests §14.2 step 1 for every mounted page, assets or not: it declares no asset,
and on Sphinx 9.2.0 the reader fails it today, so it is a behaviour-change case rather than an
asset case. Whether step 1 is lexical for every mounted page, and whether that belongs in #2699
at all, is a question held for the maintainers (the review's S2), so the case is kept here,
verbatim and out of the cases file, until that is settled: into the `links` section with the
step 1 change, or dropped with it.

```toml
[[case]]
name = "step-one-collapses-dot-dot-before-following-a-link"
section = "assets"
why = "step 1 joins the reference to the page's recorded directory and collapses .. by string, so below a linked bundle root ../ is the link's own parent, never its target's (sections 3, 14.2)"
toml = '''
[[source.mounts]]
dir = "../bundle"
mount_at = "api"
'''
tree = { "cache/gen/page.rst" = "Page\n====\n\n.. literalinclude:: ../beside.txt\n", "beside.txt" = "lexical\n", "cache/beside.txt" = "physical\n", "bundle" = { link = "cache/gen" } }
[case.expect]
docnames = ["api/page", "index"]
paths = { "api/page" = "../bundle/page.rst" }
dependencies = { "api/page" = ["../beside.txt"] }
findings = ["path_escape"]
```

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
- **Not release-coupled** (§14.9), as a judgement: `assets` changes neither the document set nor
  its names, and what a reader without it loses is announced on the build that loses it, except
  for plain links to copied files and translated images, which §14.9 lists.
- **The closed list of references** (§14.3): the reStructuredText rows are what goes through
  `relfn2path` in 7.4.7 and 9.2.0, measured; the MyST rows are the directive and role forms that
  reach those same Sphinx callers, plus the inline image and the `path:` link, which reach them
  too and are a download or an image before anything is resolved. MyST's link classification and
  its `{include}` rewriting options are out of this version, and the sphinx-mounts override
  answers only calls the table's functions flag, so their callers are never answered (measured: no
  `_downloads/` copy, the `myst.xref_missing` warning kept).
- **Step 1 is lexical for every mounted page** (§14.2), and sphinx-mounts makes Sphinx 8.1 and
  later agree by answering step 1 itself — a behaviour change there for a `..` that crosses a
  directory link, owed a changelog entry.
- **Shadowing, not refusal, within one mount** (§14.5, §14.6): an inner `at` hides an outer folder
  asset's files in the copy exactly as in the lookup, so the two never disagree — a folder's `at`
  at and below it, a file's `at` that one path only. Refused within a mount: an identical `at`, a
  file asset above another asset, and a file asset with an outer folder's file below it.
- **An unknown key in an asset table is reported and ignored** (§14.7), as on a mount entry.
- **Confinement is per (document, file)** (§14.4). Sphinx records files, not spellings, so for a
  document that reaches one file both through the lookup and by its physical path the reader
  cannot tell the two references apart. The contract states the granularity, and asks ubCode,
  which could tell them apart, to use the same one.
- **Additions to the malformed list**: an `at` with a `\`, with `*` or `?`, or with an empty
  segment (`a//b`, and `data//`, since only one trailing `/` is stripped), so every `at` has one
  spelling and none is read as a pattern.
- **Output collisions are judged only by a builder that copies** (§14.6), while two assets of one
  mount with the same `at` are refused everywhere: the first is about outputs, the second makes
  the lookup itself ambiguous. A copying builder also refuses an asset that holds, reads from or
  is copied into the output or doctree directory.
- **Declaring an asset removes nothing from the document set** (§14.8), which is what makes
  "assets do not change the document set" true and keeps the key out of §4's coupling rule.
- **Which files a folder asset holds**: every file below it, unfiltered, file links followed,
  directory links not descended — §9's rule for a `path_check_allow` folder, so the lookup, the
  confinement check and the copy see one set.
- **The copy compares bytes**, as Sphinx's `copyfile` does, and runs whenever the build raised no
  exception, whatever its warnings.
- **Builders are chosen by name** (§14.5): an HTML builder of another name copies nothing.
- **Where it hooks in** (section 5): an instance override, rather than the class patch the
  reporter's extension uses, that chains to whatever was bound before it and removes itself only if
  still its own, installed at `env-before-read-docs` and removed at `env-updated` and
  `build-finished`; and it answers a call only when the table's own functions have flagged it,
  wrapped where they are (their class, the collectors' listeners, mermaid's helper), never by
  reading the call stack, which a decorator, a helper or another extension's delegating override
  defeats.
- **A lookup that cannot be reached is reported** (§14.3), as `mounts.asset_lookup_unreachable`,
  once per build, rather than left to show up only as missing-file reports: a later override that
  does not delegate, a table directive re-registered over ours, a disconnected collector, or a
  table function a loaded plugin no longer has would otherwise silently undo the assets of those
  rows. Only extensions the application loaded are wrapped or reported.
- **The table is closed per call** (§14.3): a call made while a table function runs is looked up,
  one made from content it parses or an event it emits is not. A third party's wrapper around a
  table function installed before ours is inside the call; telling it apart would take reading the
  call stack, which the flags were chosen to avoid.
