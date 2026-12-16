# needs.json format "2a3" — a draft, UNRELEASED

This document is the specification of the **draft** needs.json format `"2a3"`, the third
alpha of format 2, as far as it is built: its first slice, the envelope's `origins` table —
what a writer puts in it of its own facts, what it copies from the files it read, and what a
reader keeps of it.

## In plain words

**The problem.** Needs travel through chains of projects: A writes a needs.json, B imports
it and writes its own, C imports B's. Along the chain a need does not say which repository
and commit its source lives in. The only trace in earlier formats is a full URL in a link
field (sphinx-codelinks' `remote-url`), written need by need on the needs that carry one.

**The idea.** A file says where each PROJECT comes from once, in an `origins` table of its
envelope, and each step of a need's source names its project's entry by key: an upstream
step by its `origin`, a step of the writer's own build, which states none, the writer's own
entry under its `project.name`. A writer that names its project puts in its own entry (its
project; the repository its source directory is in, where one is found: the commit, the
branch, the remote and whether the clone is shallow; and where the source directory sits in
that repository), and copies, as it held it, every entry that a step of a need it writes
names — an upstream file's own entry and the entries that file copied in turn — under a new
key (`fw~2`) only where two different entries would take one key. So the last file of a
chain still holds the entry of every project its needs came through that wrote one, each
stated once however many needs point at it.

**What this slice does not do.** It writes, copies and reads the table. No link field
changes yet: a later slice composes a need's links from the table, so that they need not be
stored on every need.

Its executable half is this package's own corpus,
[`tests/fixtures/needs_json_2a3_draft_conformance.toml`](../tests/fixtures/needs_json_2a3_draft_conformance.toml),
run by `tests/test_draft_2a3_conformance.py` over four layers: `document` (rule 12, and the
`"2a2"` cases carried over), `git-config` (rules 6 and 16), `entry` (rules 5 to 7 and 17 on
what rule 15 read, and rule 15's last sentence) and `copy` (rules 10, 13, 14 and 20 to 24).
The rest of rule 15, reading a work tree's files, is pinned per tool against real
repositories (Sphinx-Needs: `packages/sphinx-needs/tests/test_git_files.py`). The pure
rules are `ub_needs_exchange._origins`, a PRIVATE module: nothing in this package imports
it, nothing is exported from the package for it, and `Version._origins` is a private
accessor. No release of any consumer reaches either, so a later release may rename them.
ubCode vendors a copy of the corpus at each slice.

Status: describes the implementation as it is (ub-needs-exchange, unreleased).

**Status: UNRELEASED.** `"2a3"` is built in five slices (the origins table and its copy; composition and the link
fields; roots beyond `srcdir`; `ns`; the per-type schema block). No release reads or writes it: no value of
`needs_json_format_version` / `[needs] json_format_version` and no public `drafts` name reaches it until the last
slice turns it on in both tools at once, and until then this package's surface for it is private and reached by no
released code. That slice retires the NAME `"2a2"` (accepted and ignored in `drafts`, a configuration warning naming
`"2a3"`); the `"2a2"` FILE stays readable for one more minor of ub-needs-exchange, so that an installed sphinx-needs
that writes `"2a2"` does not refuse its own files on an upgrade of this package. This document describes slice 1.
Everything `v2a2-draft.md` says holds for `"2a3"` with `"2a2"` read as `"2a3"`, except where this document adds to
it, and where rule 25 amends its §4.

## 2.8 The origins table

```json
"origins": {
  "fw": {
    "project": {"name": "fw", "version": "1.0"},
    "repositories": {
      "github.com/example-org/example-firmware": {
        "git": {"commit": "2f9e42e713d962a64610f7baa8e438d7edc55c81", "branch": "main",
                "remote": {"host": "github.com", "path": "example-org/example-firmware"},
                "shallow": false}
      }
    },
    "roots": {"srcdir": {"repo": "github.com/example-org/example-firmware", "repo_path": "docs"}}
  },
  "sys": {"project": {"name": "sys", "version": "2.0"}, "roots": {"srcdir": {}}},
  "top": {
    "project": {"name": "top", "version": "3.0"},
    "repositories": {
      "gitlab.example.com/example-group/example-top": {
        "git": {"commit": "0123456789abcdef0123456789abcdef01234567",
                "remote": {"host": "gitlab.example.com", "path": "example-group/example-top"}, "dirty": true}
      }
    },
    "roots": {"srcdir": {"repo": "gitlab.example.com/example-group/example-top", "repo_path": "."}}
  }
}
```

(The writer `top` was told `commit`, `remote`, `dirty`, `repo_path` and `git = false`; `fw` and `sys` are copied.)

An envelope key, written immediately before `needs`: an object of exactly the **origins** the file's written hops
name. A hop's `origin` (§4) names a key; a hop with no `origin` names the writer's own entry, keyed by the envelope's
`project.name`. A key a hop names may be absent from the table: nothing is then known of that origin.

### The shape

1. **O-T1** `origins` holds exactly the keys that the file's hops name and that have an entry. A file with none —
   a file written without `source`, a file that writes no record, a writer whose hops name no entry — writes no
   `origins` (never `{}`). A key is a non-empty string.
2. **O-T2** A writer writes the keys in code point order (the same as UTF-8 byte order).
3. **O-K** A key is the writer's: an upstream project's name, an unnamed upstream file's label as written (rule 10),
   or either with a suffix `~2`, `~3`, … that the writer added (rule 22). It is stable only for an unchanged written
   set: adding or removing a record can change the key of an unrelated upstream's hops. `~` is legal in a project
   name and nothing is reserved; a key means only "the entry under this key in this file". A file of one need
   (`needs_id/<id>.json`) carries its own table and its own keys.
4. **O-E1** An entry is an object. `project` (required): the envelope `project` of the file that wrote the entry, as
   that file wrote it (`{"name"?, "version"}`).
5. **O-E2** Rules 5 to 7 describe the entry a writer makes of its OWN facts (rules 14 to 17); an entry it copies is
   written as read, whatever it holds (rules 11 and 24). `repositories` (optional): an object, repository key ->
   `{"git": <git block>}`; in this draft at most one, the work tree the writer's source directory is in. Its key is
   `"<host>/<path>"` of the remote (rule 6), or, with no remote, the name of the root it was found for (`"srcdir"`).
   The git block has the document IR's names, in its order: `commit` (required: the full lowercase hex id, 40 or 64
   digits), `branch` (the checked-out branch's name; absent for a detached HEAD; never `"HEAD"` or empty), `remote`
   (`{"host", "path"}`, rule 6: the `origin` remote only; absent when there is none or it does not reduce), `dirty`
   and `shallow` (booleans; absent when not known).
6. **O-E3 The remote reduction.** A URL `u` reduces to `{"host", "path"}` or to nothing. Every case change is ASCII
   only (`A`-`Z` to `a`-`z`); nothing is trimmed, normalised or percent-decoded.
   1. If `u` holds a character U+0000 to U+0020 or U+007F anywhere: nothing.
   2. **URL form**, when `u` contains `://`: the scheme is the text before the first `://`; when it is `file`
      (ASCII-case-insensitive): nothing. The rest (after that `://`) must contain a `/`, else nothing; the
      authority is the rest before its first `/`, the path the rest after it. The host is the authority after its
      last `@` (all of it when it has no `@`), cut before its first `:` (the port).
   3. **scp form**, otherwise: `u` must contain a `:`, else nothing; the authority is the text before the first
      `:`, the path the text after it. The host is the authority after its last `@`; a host holding `/` is nothing.
   4. A path holding `@` anywhere (its query and fragment included): nothing.
   5. The host loses every trailing `.`, and is ASCII-lowercased. It must then be non-empty, made only of ASCII
      letters, digits, `.` and `-`, and contain a `.`; else nothing. (So `localhost`, an ssh alias — `myalias.`
      included —, an IPv6 literal and a host with any non-ASCII character give nothing; an IPv4 literal reduces.)
   6. The path is cut before its first `?` or `#`; loses every leading and trailing `/`; loses one trailing `.git`
      (case-sensitive) when it ends so; then loses every trailing `/`. It must be non-empty, none of its
      `/`-separated segments may be empty or `..`, and its first segment may not start with `~` (a path relative to
      a user's home); else nothing. The path is otherwise kept as it is (case, `%20`).
7. **O-R** `roots` (required): an object, root name -> `{"repo": <a key of repositories>, "repo_path": <the root's
   place in it>}`, or `{}` for a root in no repository; this draft has one root, `srcdir`. `repo` names a repository
   of the same entry. `repo_path` is `.` for the repository's root, else `/`-separated segments none of which is
   empty, `.` or `..`; absent only when not known.
8. **O-S1** Nothing in an entry is a URL to a repository, a scheme, a user, a credential or a port.
9. **O-S2** Nothing in an entry is an absolute path or a `file:` value, a timestamp, the build machine's host name or
   the build machine's user name. (`remote.host` names the repository's server; `remote.path` is the repository's
   path there, which on a forge often begins with an account name.)
10. **O-S3** Every upstream `origin` a writer WRITES — a hop's and a table key — is the written form `w(k)` of the
    key `k` it holds: `k` itself when `k` holds no `://`. Otherwise the scheme is the text before the first `://`
    and the rest the text after it; the rest is cut before its first `?` or `#`; the authority is the rest before its
    first `/` (all of it when it has none) and the path the rest after that `/` (empty when it has none). Then:
    - scheme `file` (ASCII-case-insensitive): `/` followed by the path (the authority, empty or a host, is dropped)
      is written relative to the writer's RESOLVED source directory (an absolute path, `/`-separated). Both are first
      normalised — split at `/`, empty and `.` segments dropped, each `..` removing the segment before it (none above
      the root) — and only then is a first segment of an ASCII letter and `:` a drive (compared
      ASCII-case-insensitively: two drives equal so, `C:` and `c:`, are one shared segment). When only one of the two
      has a drive, or the drives differ, `w(k)` is the path's last segment (`.` when it has none); else drop the
      leading segments the two share, and join with `/` one `..` per remaining segment of the source directory
      followed by the remaining segments of the path (`.` when nothing remains);
    - any other scheme: the authority loses everything up to and including its last `@` (the userinfo; an `@` in the
      path is kept). When what remains of the authority holds a `:` and the text after its first `:` is not made of
      ASCII digits only (an empty text is) — a password that was not percent-encoded, or an IPv6 literal —, `w(k)`
      is the FALLBACK: take what remains of the label after the `?`/`#` cut above; cut it through its LAST `@`
      (anywhere in it); take its last NON-EMPTY `/`-separated segment; `w(k)` is that segment when it holds no `:`,
      else (or when there is none) the literal text `url`. So `https://u:p/a@host` is written `host`,
      `https://u:p/ss@github.com/x/needs.json?sig=S` is written `needs.json`, `https://user:secret` is written `url`,
      and an IPv6 authority's label (`https://[::1]/x/needs.json`) is written as its last segment, `needs.json`: the
      host is lost and nothing leaks. Otherwise `w(k)` is the scheme, `://`, what remains of the authority, and, when
      the rest held a `/`, that `/` and the path. So, outside the fallback, a token held in the label's PATH (after
      the authority) is written as given: `https://h.example.org/x-access-token:SECRET@/needs.json`, or a capability
      URL `https://h.example.org/s/<token>/needs.json`, is written whole; only userinfo, query and fragment are cut.

    The writer's own key is its `project.name`, as it is.
11. Any other key of an entry, at any depth, is kept by a reader and copied by a writer as it is.

### Reading (this package)

12. For a `"2a3"` version, the package hands on the envelope's `origins` entries whose key is non-empty and whose
    value is an object, in the file's order, each the document's own object; nothing inside an entry is checked. For
    format 1, for `"2a2"` (whose `origins` key, if any, is an unknown envelope key), for a `"2a3"` file without the
    key and for `"origins": {}` there are none. `origins` that is not an object is not read (`origins_not_object`,
    path `origins`); an entry whose key is empty or whose value is not an object is dropped (`origin_invalid`, path
    `origins.<key>`). Both are the version's findings, after `project_invalid` and before the records'.

### What a reader holds (O-HOLD)

13. For each record it reads, a reader holds, for each of the record's hops: for a hop that states `origin: o`, the
    entry `origins[o]` if the table has it; for a hop that states none (filled with the file's `project.name`, or,
    where the file names none, with the source as the reader names it — §4), the entry `origins[project.name]` when
    the file names a project, else nothing — never an entry looked up by the source label. A record of format 1 or of
    `"2a2"` holds nothing. A reader therefore keeps, per hop, whether its `origin` was stated or filled, and keeps
    each held entry with its keys in the file's order.

### The writer's own entry (O-ENTRY)

14. A writer that names its project writes its own entry, under `project.name`, when a hop it writes has no
    `origin`; one that names none writes none.
15. Its `project` is its envelope's. Its facts come from the work tree its source directory is in, found by walking
    up from the RESOLVED source directory to the first directory holding an entry `.git` of any kind (a directory,
    or a file `gitdir: <path>`, a relative path resolved against that directory; any other `.git`, symbolic links
    followed — a dangling link, a link loop, a FIFO, a socket — names no git directory, so no repository, never an
    enclosing one's); the common directory is the one `<git dir>/commondir` names when that file is present and not
    blank, else the git directory. They are read from files, never by
    running `git`, and the environment (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`) is ignored: `commit` from
    `HEAD` (a sha, or `ref: <ref>` resolved as a file in the git directory, then the common directory, then
    `packed-refs`; the file is looked up by `<ref>` as written, never normalised, so `refs/heads/main/` and
    `refs/heads/main/.` name no file where `main` is one); `branch` from `HEAD`'s `ref: refs/heads/<name>`, none
    for any other `HEAD`, none when `<name>` is empty or `HEAD`, and none when its bytes are not UTF-8 (as rule 16
    gives no remote for such a url); `remote` from the common directory's `config` by rule 16, reduced by rule 6;
    `shallow` = the common directory holds a file `shallow`; `repo_path` = the resolved source directory relative
    to the resolved work tree, none when its bytes are not UTF-8 (so the `srcdir` root has no `repo_path`, rule
    7). `dirty` is not read. No work tree, or a `HEAD` that resolves to no commit: no repository. An unreadable file or
    directory, or a path that cannot be resolved, counts as absent, never as an error: a path whose `stat` fails
    (one under a directory that cannot be searched) is not there, and a file whose bytes cannot be read is no such
    file, except a loose ref that cannot be read, which gives no commit (as git); a relative `gitdir:` or
    `commondir` path must name a directory as joined to the directory it is relative to, tested before any
    resolution, so one through a missing directory or a regular file followed by `..` names none; a `gitdir:` path
    that cannot be resolved names no git directory; a `commondir` that does not name a directory (it cannot be
    resolved, it is missing, it passes through a file, it lies under a directory that cannot be searched) or that
    cannot be read names no common directory; either way, no repository. Only the walk's test of `.git` is by
    `lstat` alone, so a `.git` that `lstat` finds stops the walk whatever can be read in it or through it (rule 18).
16. **O-G The remote in `config`.** The file is read as bytes; every byte this rule names is ASCII, and any other
    byte is an ordinary character. A UTF-8 byte order mark (`EF BB BF`) at the very start is skipped. A CR followed
    by LF is read as one LF; the end of the file counts as an LF, each time it is read. **Whitespace** is space, tab
    and CR (not LF, not vertical tab, not form feed).
    1. **Items.** Between items, whitespace and LF are skipped. An item starts with `;` or `#` (a comment, to the
       end of the line), with `[` (a header, 2), or with an ASCII letter (a key, 3). Anything else gives no remote.
    2. **A header** is `[`, a name of ASCII letters, digits, `-` and `.`, then either `]` (the old form; its name
       must not be empty) or one or more whitespace characters, `"`, a subsection, `"` and `]` at once (the extended
       form; its name may be empty: `[ "x"]` is a section with an empty name and the subsection `x`, never
       `remote`). In the subsection `\` followed by any character but LF stands for that character; an LF before
       the closing `"` gives no remote. Anything else (an empty name in the old form, a character outside the name's
       alphabet, no whitespace before `"`, anything between the closing `"` and `]`, an LF before `]`) gives no
       remote. The header's section is **`origin`** when, old form, the name ASCII-lowercased is `remote.origin`,
       or, extended form, the name ASCII-lowercased is `remote` and the subsection is exactly `origin`
       (case-sensitive). After `]`, the same line goes on as between items (a key or a comment may follow the header
       on its line).
    3. **A key** is an ASCII letter followed by ASCII letters, digits and `-`, compared ASCII-case-insensitively.
       Spaces and tabs after it are skipped; then an LF ends a key with no value, and `=` starts its value (4);
       anything else gives no remote (so `url ; c` does, and so does a key holding a byte that is not ASCII).
    4. **A value** runs from after the `=` to the end of its line, read character by character with a flag *quoted*
       (off at the start):
       - an LF ends it (with *quoted* on: no remote);
       - after an unquoted `;` or `#` the rest of the line is a comment;
       - unquoted whitespace is dropped while the value is still empty, and otherwise kept as read; but a run of
         unquoted whitespace is CUT only when the next character read is the LF that ends the value or the `;` or
         `#` that starts a comment — any other character read after the run, a `"` or a `\` included, keeps it;
       - `"` toggles *quoted* and is not kept;
       - `\` followed by an LF continues the value on the next line; followed by `"` or `\` it stands for that
         character, by `t` for a tab, by `n` for an LF, by `b` for U+0008, and by any other character it gives no
         remote; an escaped character is never cut as whitespace;
       - every other character, and whitespace inside quotes, is kept.
    5. A key before the first header is skipped. (This rule is ours; git reports the key as an error and reads on,
       to the same url.)
    6. **The url.** Take, in file order, the values of the keys `url` in `origin` sections (any number of sections,
       either form). An empty value resets the list: the url is the first value after the last empty one, or the
       first value when none is empty. When there is none — no such key, or the last value is empty — there is no
       remote.
    7. A key with no value is skipped, `url` included, in every section (ours; rule 18). Any line, anywhere in the
       file, that breaks 1 to 4 gives no remote.
    8. The url's bytes are decoded as UTF-8; bytes that are not UTF-8 give no remote. The url is then reduced by
       rule 6. `url.<base>.insteadOf` is not applied.

    This is what `git remote get-url origin` prints on git 2.46 and later (measured on git 2.50.1), before
    `insteadOf`, for the repository's own config file, except where rule 18 says. Git before 2.46 differs twice
    (measured on git 2.41.0): it writes each unquoted whitespace character inside a value as a space, and it reads an
    empty `url` as a url (the first `url` is printed, empty or not) rather than as a reset.
17. **Told wins, key by key.** The configuration `[needs.json_origin]` (Sphinx-Needs `needs_json_origin`) may set
    `git`, `commit`, `branch`, `remote`, `repo_path`, `dirty`, `shallow`. A valid told value replaces the read one;
    `git = false` reads nothing. Valid: `git`, `dirty`, `shallow` a boolean, or the text `"true"` or `"false"`
    exactly; `commit` 40 or 64 lowercase hex digits; `branch` a non-empty string, not `HEAD`; `remote` a string that
    reduces by rule 6 (written reduced, never raw); `repo_path` `.` or `/`-separated segments none of which is
    empty, `.` or `..`. A told value that is not valid is a configuration warning (`json_origin_invalid`, at the
    key) and is not told; an unknown key is a warning (`json_origin_unknown_key`); told facts with no `commit` (read
    or told) are a warning (`json_origin_no_commit`, at the key `commit`) and write no repository.
18. **Documented gaps**, the same in both tools. The reader does not mirror git's corner cases: unusual input gives
    no repository (a wrong repository is worse than none), the same on every platform and for every git version;
    the differences from git listed below are what is still measured against git 2.50.1, and are to be narrowed
    that way. The gaps: `url.<base>.insteadOf` is not applied (`git remote get-url` applies
    it); `include.path` and `includeIf` are not followed; the global and system configuration and `config.worktree`
    are not read; a repository on the `reftable` ref backend has no loose or packed ref, so no commit and no
    repository (a warning says why); `GIT_DIR`, `GIT_WORK_TREE` and `GIT_COMMON_DIR` are ignored; with
    `core.worktree` set, the directory holding `.git` is taken as the work tree; a `HEAD` that is a symbolic ref to an
    annotated tag gives the tag object's id as `commit` (written as read, not refused); a url whose bytes are not
    UTF-8 gives no remote where git prints one. **A file git refuses for a value it reads — a key with no value, a
    value that is not the boolean or number git expects, or a key under an empty subsection where git needs a
    name — in any section, is still read by this reader** (so: a `url`, `pushurl`, `fetch`, `branch.<name>.merge`,
    `branch.<name>.remote`, `url.<base>.insteadOf` or `include.path` with no value; `remote.origin.prune = maybe`,
    `core.bare = maybe`, `core.repositoryformatversion = x`; `[branch ""]` with a key). A NUL byte ends a url for git
    (`…/a<NUL>b/c.git` is `…/a` to it); this reader keeps the NUL, and rule 6 then gives no remote. A remote whose
    name begins with `/` is ignored by git, with a warning, and by this reader, which reads only `origin`: the url
    is the same. Thirteen more differences from git 2.50.1, measured, are the same in both tools and are not
    followed: a `.git` that is neither a directory nor a regular file, symbolic links followed (a dangling link, a
    link loop, a FIFO), stops the walk of rule 15, so no repository, where git walks past it to an enclosing
    repository (git 2.54.0 and later refuse a link loop and a FIFO, and still walk past a dangling link); a `HEAD`
    that is a symbolic link (to `refs/heads/main`, say) gives no repository, whatever it names, on every platform
    (git: the branch it names); a symbolic ref under `refs/heads` (`HEAD` naming `refs/heads/a`, whose file is
    `ref: refs/heads/main`) resolves to no commit, so no repository (git follows the chain); an empty or otherwise
    unusable `.git` directory — one that cannot be read, or whose `HEAD` is missing, unreadable, a directory, or
    neither a sha nor `ref: …` — stops the walk of rule 15, so no repository (git walks on to an enclosing
    repository); a `commondir` that names no directory, or that cannot be read, gives no repository here (rule 15),
    where git refuses the repository or walks on to an enclosing one; a `commondir` through a regular file then
    `..`: no repository here; git reads the repository; a `commondir` that is a dangling symbolic link: absent here
    (the git directory is the common one); git refuses; a `.git` directory git takes for no git
    directory (no `objects/`, or no `refs/`, in its common directory) whose `HEAD` gives a commit is a repository to
    this reader, its commit and remote read as rule 15 says (git walks on); `core.bare = true` in a work tree is
    read as a work tree (git refuses `--show-toplevel`); a source directory inside a `.git` directory (`<repo>/.git`
    or `<repo>/.git/docs`) is in the repository `<repo>`, with that `repo_path` (`.git`, `.git/docs`), where git
    gives the commit but refuses `--show-toplevel`; a source directory inside a BARE repository nested in a work
    tree (`<repo>/bare.git/docs`, or `<repo>/bare.git` itself) is in the enclosing work tree's repository, with the
    `repo_path` through the bare directory (`bare.git/docs`), where git gives the bare repository's commit; an
    unreadable `config`, or a common directory that is there but cannot itself be searched under a `HEAD` that is a
    sha, gives a repository with no remote (rule 15: an unreadable file is no such file), where git refuses the
    repository; and a `refs/heads` that cannot be searched, with the ref in `packed-refs`, gives the
    packed commit (rule 15: a path whose `stat` fails is not there), where git finds no commit. Hand-made files
    beyond these (a NUL inside a valid `gitdir:` or `HEAD`, ref names git refuses, a `.git` file over git's size
    limit) are not followed either; the list is what was measured, not a complete one.
19. The key changes no cache: Sphinx-Needs declares `needs_json_origin` with no rebuild; ubCode removes
    `needs.json_origin` from its configuration hash, as it removes `json_format_version`. A dotted
    `-D needs_json_origin.<key>=<value>` wins over the same table set in `ubproject.toml`. Documented gaps: on
    Sphinx 7.4 the `-b needs` route writes no `needs.json` for a build that reads nothing, so it keeps the previous
    entry after a commit that changed no page (`needs_build_json`, written at `build-finished`, is not affected); a
    project that sets `needs_json_origin` both in `conf.py` and in `ubproject.toml` under `needs_from_toml` gets
    `conf.py`'s keys over the TOML's.

### The copy (O-COPY)

20. A writer copies the entries, and only the entries, that the hops of the records it WRITES name and it holds (13):
    a record it does not write copies nothing, an entry only unwritten records name is not copied, and a file
    written without `source` copies nothing and writes no `origins`.
21. Each upstream hop's key is first replaced by its written form (rule 10).
22. **Keys.** The writer's own key (`project.name`, when it names one) is used from the start. Take the pairs
    (written key, held entry or NOTHING) of the written records' upstream hops, records in the order written (by id,
    code point order), each record's hops innermost first. In two passes over that order — first the pairs with an
    entry, then those without — give each distinct pair a key: its own key `o` when `o` is unused or used by an equal
    value, else the first of `o~2`, `o~3`, … that is unused or used by an equal value.
23. **Equal** means equal as JSON values: objects with the same keys, in any order, and equal values; arrays of equal
    elements in order; strings of the same code points; `true`, `false`, `null` each only itself; an integer (a JSON
    number with no `.`, `e` or `E`) only the same integer, a float only the same float, and never an integer a float
    (`1` is not `1.0`; `1.0` is `1e0`). NOTHING is equal only to NOTHING. Equality is never decided on the text as
    written. Negative zero (`-0`, `-0.0`) is out of contract in this draft: whether it compares equal to zero, and
    whether a copied `-0` is written as `0` or `-0.0`, is not defined (the exchange contract is not amended by this
    draft).
24. Each upstream hop is written with its pair's key as `origin`; a hop of the writer's own build writes no
    `origin`. A key with an entry is written when a written hop names it; the writer's own entry when a written hop
    has no `origin`. Under each key is written the entry of the first pair that took it (in rule 22's order), as that
    file held it: the same JSON value with its keys in that file's order at every depth (the same value, not
    necessarily the same bytes). A key used only by NOTHING is not written. The writer's own entry is written in the
    order of rules 4 to 7.
25. **Amends `v2a2-draft.md` §4.** A writer that re-exports a need copies the hops it read as it holds them, except
    `origin`, which it writes by rules 21 to 24 — a stated origin may be rewritten and re-keyed in the file it writes.
    A reader still never changes a stated origin of a hop it holds.

### Not in this draft (slice 1)

26. No source URL pattern (a repository's `remote_url_pattern` comes with composition), no root but `srcdir`, no
    `dirty` read from the work tree, and no change to any field: `remote-url` and `local-url` are written as before.
