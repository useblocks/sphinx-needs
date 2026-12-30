# needs.json format "2a3" — a draft, UNRELEASED

This document is the specification of the **draft** needs.json format `"2a3"`, the third
alpha of format 2, as far as it is built: the envelope's `origins` table — what a writer puts
in it of its own facts, what it copies from the files it read, and what a reader keeps of it —
and the root each step of a need's source is written under.

## In plain words

**The problem.** Needs travel through chains of projects: A writes a needs.json, B imports
it and writes its own, C imports B's. Along the chain a need does not say which repository
and commit its source lives in. The only trace in earlier formats is a full URL in a link
field (sphinx-codelinks' `remote-url`), written need by need on the needs that carry one.

**The idea.** A file says where each PROJECT comes from once, in an `origins` table of its
envelope, and each step of a need's source names its project's entry by key: an upstream
step by its `origin`, a step of the writer's own build, which states none, the writer's own
entry under its `project.name`. A writer that names its project puts in its own entry (its
project; and, only where its configuration asks for git facts with `git = true` (rule 17),
the repository its source directory is in, where one is found: the commit, the branch, the
remote and whether the clone is shallow; where the source directory sits in that
repository; and every other repository and root that a step it writes names, below), and
copies, as it held it, every entry that a step of a need it writes names — an upstream file's own
entry and the entries that file copied in turn — under a new key (`fw~2`) only where two different
entries would take one key. So the last file of a
chain still holds the entry of every project its needs came through that wrote one, each
stated once however many needs point at it.

**The second problem, and its idea.** With git facts on, every step was a path relative to the
source directory, so a file in a submodule, a second repository or a nested clone read as a path
in the wrong repository, or in no commit. So the writer asks, for each file, which work tree it is
really in: a step in another work tree whose remote is known is written under a root that names
that repository (`git:<host>/<path>`), and one it cannot name as `local`, a path that holds on the
writing machine only, or as before where the source directory's own root names no repository
(rules 27 to 32). A step names the repository its file was read to be in, or none, never another
one (told facts are taken at their word); with git facts off, and in memory, nothing changes.

**What these slices do not do.** They write, copy and read the table, and choose the root and the
path of a step as its file is written; they name no mount and no code-links project, and nothing
can be told about another work tree. A need's remote
link stays a field stored on the need: composing it from the table was measured and not
done (see [Considered and not done](#considered-and-not-done)). One field is no longer
written: the writing project's own local-link field, which holds sphinx-codelinks' local
link, a path into that project's own html output, dead for every reader of the file. A
field of any other name is written as any other field is, so a local link copied from an
upstream file in format 1 or `"2a2"` is still written wherever it sits in a field that is
not the writer's own local-link field (rule 26). A reader that composes the local link
from the table is a later slice.

Its executable half is this package's own corpus,
[`tests/fixtures/needs_json_2a3_draft_conformance.toml`](../tests/fixtures/needs_json_2a3_draft_conformance.toml),
run by `tests/test_draft_2a3_conformance.py` over six layers: `document` (rule 12, and the
`"2a2"` cases carried over), `git-config` (rules 6 and 16, and what rule 15.8 reads of the
configuration files), `entry` (rules 5 to 7 and 17 on what rule 15 read), `decision` (rule
17: whether the work tree is read at all), `copy` (rules 10, 13, 14 and 20 to 24) and `root`
(rules 24, 27, 28, 30 and 31 on what rules 29 and 15 found for each file). The
rest of rule 15, reading a work tree's files, and rule 29, finding the one a file is in, are pinned per
tool against real repositories (Sphinx-Needs: `packages/sphinx-needs/tests/test_git_files.py`,
each unusual construction beside its control, `test_git_checkouts.py`, the ordinary
checkouts the rule must keep, and `test_needs_json_2a3_roots.py`, the files of a project that
spans several repositories). The pure
rules are `ub_needs_exchange._origins`, a PRIVATE module: nothing in this package imports
it, nothing is exported from the package for it, and `Version._origins` is a private
accessor. No release of any consumer reaches either, so a later release may rename them.
ubCode vendors a copy of the corpus at each slice.

Status: describes the implementation as it is (ub-needs-exchange, unreleased).

**Status: UNRELEASED.** `"2a3"` is built in five slices (the origins table and its copy; the reader's rule, the
opt-in for git facts, no local link in the file; roots beyond `srcdir`; `ns`; the per-type schema block). No release reads or writes it: no value of
`needs_json_format_version` / `[needs] json_format_version` and no public `drafts` name reaches it until the last
slice turns it on in both tools at once, and until then this package's surface for it is private and reached by no
released code. That slice retires the NAME `"2a2"` (accepted and ignored in `drafts`, a configuration warning naming
`"2a3"`); the `"2a2"` FILE stays readable for one more minor of ub-needs-exchange, so that an installed sphinx-needs
that writes `"2a2"` does not refuse its own files on an upgrade of this package. This document describes slices 1 to
3: the table and its copy, the reader's rule (rules 15 to 18), git facts on request (rule 17), no local link in the
file (rule 26) and the roots (rules 27 to 32).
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
   `{"git": <git block>}`; the repository of the work tree the writer's source directory is in, and each further
   repository a written hop's root names (rule 31). Its key is
   `"<host>/<path>"` of the remote (rule 6), or, with no remote, the name of the root it was found for (`"srcdir"`).
   The git block has the document IR's names, in its order: `commit` (required: the full lowercase hex id, 40 or 64
   digits), `branch` (the checked-out branch's name; absent for a detached HEAD; never `"HEAD"` or empty), `remote`
   (`{"host", "path"}`, rule 6: the `origin` remote only; absent when there is none or it does not reduce), `dirty`
   and `shallow` (booleans; absent when not known). In a further repository's block `branch` and `shallow` are
   absent, too, where the work trees that share its key differ in them (rule 31).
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
   place in it>}`, or `{}` for a root that names no repository; its names are rule 27's; `srcdir` is always there.
   `repo` names a repository
   of the same entry. `repo_path` is `.` for the repository's root, else `/`-separated segments none of which is
   empty, `.` or `..`; absent only when not known.
8. **O-S1** Nothing in an entry is a URL to a repository, a scheme, a user, a credential or a port (a root name's
   `git:` is not a scheme).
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

    **10a. O-S4** Every `physical.url` a writer WRITES on a hop whose kind is not `external` — a hop of its own build
    or one it copies — is `w(u)` of the url `u` it holds, as rule 10 says it for a scheme other than `file`; a
    `file:` url, and a text with no `://`, is written as held (it may hold a path of the building machine: rule 9 is
    about the table). The `url` of an `external` hop is the link to the need's page, its fragment the anchor, and is
    written as held. Rule 24 writes no `origin` on a hop of the writer's own build; where an extension states one
    there, it is written in the same form. So no user, password, query or fragment of an address a file was fetched
    from stands in the file, whoever made the hop. As in rule 10, a token in the PATH does; and of an address that no
    file is fetched from as it is meant, a piece of the login can: a password that is empty or all digits up to an
    unencoded `/`, `?` or `#` reads as a port (`http://user:12/cret@h/x` is written whole), and so does no `:` at all
    before a `/` (`http://CORP/user:pw@h/x`); and a login in front of the scheme is kept (`user:pw@http://h/x?q=1` is
    written `user:pw@http://h/x`). A project whose NAME holds `://` is read as an address too: `"2a2"` writes such a
    name reduced where it is an `origin`; in `"2a3"` a hop of the writer's own build that states it is written reduced
    while the table's key is the name, so a project that re-exports the file gives that hop a key of no entry.

    Enforced by:
    `packages/sphinx-needs/tests/test_source_address.py::test_a_draft_file_holds_the_reduced_address`,
    `test_a_file_url_is_written_as_given`, and `test_the_reduction_is_the_next_draft_s_rule` (Sphinx-Needs' own copy
    of the rule, held equal to `written_origin`).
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
15. Its `project` is its envelope's. When told `git = true` (rule 17), and only then, its facts come from the work
    tree its source directory is in, and those of every further repository it names from the work tree a hop's file is
    in (rules 29 to 31), read from FILES by
    the one rule below, never by running `git`; the environment (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`) is
    ignored. `commit` from `HEAD` (15.5): a sha, or `ref: refs/heads/<name>` resolved as a file in the COMMON
    directory, then through the common directory's `packed-refs`, never from a linked work tree's own git directory,
    where git never reads a branch (a `<name>` that could leave the ref directory is no repository, 15.5); `branch` =
    `<name>`, none for a sha, none when `<name>` is `HEAD`, and none when its bytes are
    not UTF-8 (as rule 16 gives no remote for such a url); `remote` by rule 16, reduced by rule 6; `shallow` = the
    common directory holds a file `shallow`; `repo_path` = the resolved start relative to the work tree's root (15.9),
    none when its bytes are not UTF-8 (so the `srcdir` root has no `repo_path`, rule 7). `dirty` is not read. No work
    tree, or a `HEAD` that resolves to no commit: no repository.

    **The one rule.** The reader does not mirror git's corner cases: anything unusual gives NO repository, the same on
    every platform and for every git version, because a wrong repository is worse than none. Every test of a path is
    one of three calls: **lstat** (Python `os.lstat`; Rust `fs::symlink_metadata`), **stat** (`os.stat`;
    `fs::metadata`; links followed) and **read** (`open(path, "rb").read()`; `fs::read`; links followed); never a call
    that answers a boolean (`os.path.isdir` / `isfile` / `exists` / `lexists` / `islink`, `pathlib.Path.is_*`,
    `Path::is_dir` / `is_file` / `exists` / `is_symlink`), each of which turns an error into "not there". A call that
    fails is **absent** when the error is "not found" or "not a directory" (Python `FileNotFoundError`,
    `NotADirectoryError`; Rust `ErrorKind::NotFound`, `ErrorKind::NotADirectory`), and an **error** otherwise (a path
    holding a NUL byte included). **An error gives no repository**, at every step. Two calls more: the start is
    resolved (15.1), and a directory is listed (Python `os.listdir`; Rust `fs::read_dir`) to spell `repo_path` (15.9).
    Nothing is stripped at the START of a `.git` file, `commondir`, `HEAD`, a loose ref or `packed-refs` (`config`
    and `config.worktree` are read by rule 16's grammar). A `.git` file and `commondir` lose every LF (0x0A) and CR
    (0x0D) at their end, and nothing else: the rest is a path, byte for byte, a blank at either end included (15.2,
    15.4). `HEAD` and a loose ref lose space, tab, CR and LF at their end (15.5). `packed-refs` loses nothing (15.5).
    No repository carries no reason, except the one of 15.10. The findings of 15.10 and 16.9 are given for the source
    directory's work tree alone, never for another a file is in.

    1. **The start** must be a non-empty absolute path whose TEXT, split at `/` (and also at `\` on Windows), has no
       segment that is exactly `..`, tested before it is resolved (a test of text both tools implement alike:
       Python's `PurePath.parts` and Rust's `Path::components()` disagree on a verbatim Windows path such as
       `\\?\C:\a/../b`); it is then resolved strictly (Python
       `os.path.realpath(start, strict=True)`; Rust `fs::canonicalize`, then `dunce`'s simplification), and the result
       must **stat** as a directory. Any failure, absent included: no repository; no fallback to the path as given,
       never the working directory. Why `..` is refused: platforms resolve `<regular file>/..` differently (macOS
       folds it, CPython's strict resolution answers by release: 3.13 refuses it, 3.10 to 3.12 fold it), so two
       readers could differ; no product hands the reader such a start (Sphinx's `app.srcdir` is absolute and
       resolved; ubCode folds `srcdir` lexically). A `.` segment is not refused (it changes no answer).
    2. **The walk.** For each directory D from the resolved start up to the file-system root: D but the start is
       **lstat**ed, and an error, or a device other than the start's (`st_dev`; on Windows the volume), ends the walk
       with no repository (a file-system boundary, where git's discovery stops too). Then `D/.git` is **lstat**ed:
       absent, the next directory up (after 15.7 on D); an error, no repository; found, D is the work tree's **root**.
       Past the file-system root: no repository. The `.git` found is **stat**ed: any failure, absent included, is no
       repository; a directory is the git directory; a regular file is **read**, and its bytes must start with
       `gitdir: ` -- the six letters, the colon and ONE space (any other start, such as `gitdir:` with no space, a
       tab or a second space after it, a leading blank or line, a byte order mark or another case: no repository).
       The rest, every LF and CR at its end dropped, is the path, byte for byte (empty: no repository), joined to the
       root as written (an absolute path stands alone); it must **stat** as a directory (any failure: no repository)
       and is the git directory. Anything else: no repository.
    3. **Every other path** -- the git directory's `commondir` and `HEAD`, the common directory, its `objects`,
       `refs`, `config`, `shallow`, `packed-refs`, `reftable`, a loose ref and every directory on its way,
       `config.worktree`, the directory `core.worktree` names and the root it is compared with, and those of 15.7 and
       15.9 -- is tested by the call this
       rule names for it; absent means "not there", with the consequence given here (no `commondir`: the git directory
       is the common one; no loose ref: `packed-refs`; no `packed-refs`: no commit; no `shallow`: not shallow; no
       `config`: nothing set, no remote; no `config.worktree`: an empty file); an error is no repository. **Every file
       read** -- `config`, `config.worktree`, `shallow`, `packed-refs`, a loose ref -- is first **stat**ed, links
       followed, and must be a REGULAR file, then **read**: absent, the consequence above; anything else that is there
       (a FIFO, a device, a socket, a directory) is no repository, and is never opened (a FIFO would block a read, a
       device might never end one).
    4. **Files that must be files.** `<git dir>/HEAD` is **lstat**ed and must be a regular file (a link, a directory,
       anything else, absent included: no repository), then **read**. `<git dir>/commondir` is **lstat**ed: absent,
       the git directory is the common one and the work tree is the **main** one; a regular file, it is **read**,
       every LF and CR at its end dropped and nothing else, and the work tree is a **linked** one: empty, the git
       directory is the common one; else the rest is the path, byte for byte, which, joined to the git directory as
       written, must **stat** as a directory (any failure: no repository); anything else, a link included: no
       repository. Every other file is read through links, by 15.3's test of a file read.
    5. **`HEAD` names a branch or a commit.** `HEAD`, space, tab, CR and LF dropped at its end (a blank or a line end
       at its start is kept), is 40 or 64 lowercase hex digits, or `ref:`, optional spaces and tabs, `refs/heads/`
       and a name; anything else (a ref outside `refs/heads/`, a tag included): no repository. **The name** (after
       `refs/heads/`), split at `/`, must have no empty, `.` or `..` segment, and it must hold no `\`, `:` or NUL
       byte; else no repository. Why: the loose ref is a path joined to the common directory, so
       `ref: refs/heads/../../../../other/.git/refs/heads/main` read another repository's loose ref and wrote its sha
       as the commit, where git finds none (git refuses every such name: `git check-ref-format`); `\` is a separator
       on Windows, and `:` a drive or a stream there. The rest of git's ref-name rules are not taken (rule 18). The
       loose ref is the whole `refs/heads/<name>` joined to the common directory ONCE, never segment by segment
       (which on Windows turns a segment such as `D:x` into a drive-relative path). A loose ref
       that is there must hold such a sha, read the same way (a symbolic ref: no repository). Only where there is no
       loose ref is `packed-refs` read. It is split
       at LF (0x0A) alone and NO CR (0x0D) is dropped (no other line break, no white space stripped: a line that ends
       in CR names no ref, as git reads it); a line that starts with `#` or `^` is skipped; a line NAMES the ref when
       its bytes after its first space are exactly the ref's bytes, and its bytes before that space must then be such
       a sha (else no repository). So the line is `<sha>`, one space, the ref: nothing before, nothing after. No line
       names it: no commit. Two or more lines name it: no repository, whatever their shas, wherever they sit (git
       may read either line, or neither where a `sorted` header does not match the file; which depends on the file's
       other lines, so a reader that took any one could name another commit than git's). A line names the ref only by
       its whole name: a line whose name merely holds or ends in the ref
       (`refs/heads/x/refs/heads/main`) is not a second line naming `refs/heads/main`. git writes no such file, but
       keeps one: `git pack-refs` rewrites both lines, adjacent, under a `sorted` header.
    6. **The common directory is a repository's.** `<common>/objects` and `<common>/refs` must **stat** as
       directories; otherwise no repository.
    7. **No git directory on the way.** For each directory D from the resolved start up to, not including, the root:
       when **lstat** finds `D/HEAD`, `D/objects` and `D/refs` are **stat**ed (both; an error is no repository), and
       when both are directories: no repository. This catches a start inside a `.git` directory and a bare repository
       nested in the work tree.
    8. **The work tree is the root.** When the common `config`'s last `extensions.worktreeConfig` is `true`, the
       **work-tree configuration** is the common `config`, then `<git dir>/config.worktree`, for a main and a linked
       work tree alike. Without it (unset, or `false`), it is the common `config` for a main work tree and NOTHING for
       a linked one (git ignores the common `core.bare` and `core.worktree` in a linked work tree only without the
       extension). `config.worktree` is read only under the extension. Each file is read with rule 16's
       grammar (16.10), starting outside any section; one that breaks 16.1 to 16.4 is no repository.
       `extensions.worktreeConfig` (the common `config`'s last) set to anything but `true` or `false`
       (ASCII-case-insensitive; a key with no value included): no repository. The last `core.bare`, if set, must be
       `false` (ASCII-case-insensitive; a key with no value is not): else no repository. The last `core.worktree`, if
       set, must have a value which, joined to the git directory as written, **stat**s as a directory that is the
       SAME FILE as the root: identity, never a path's text (Python `os.path.samestat` of the two `stat` results, which
       is what `os.path.samefile` compares; Rust equal `(dev, ino)` on Unix, equal (volume serial number, file index)
       on Windows); else no repository.
    9. **`repo_path`'s spelling.** For each segment of the start relative to the root, the parent is listed (a failure:
       no repository); a segment that is not an entry of the listing (on a case-insensitive file system, a spelling
       of another case) is replaced by the one entry that **lstat**s as the same file (an entry whose `lstat` fails is
       not it; none, or more than one: no repository). So `repo_path` is the spelling the file system stores, however
       the start was spelled: where a file system stores a name decomposed (Unicode NFD), the stored, decomposed
       spelling, which differs from the composed one git prints on macOS (`core.precomposeUnicode`) -- a known
       choice.
    10. **The reason.** Where every test above passed and `HEAD` resolves to no commit, and `<common>/reftable`
        **stat**s as a directory: no repository, with the reason that the repository keeps its refs in the reftable
        format, which is not read (a configuration warning). Anywhere else, no repository carries no reason.

    Every failure gives no repository, so the order of these tests changes no answer, but for two things: the reason
    of 15.10, given only after every other test, and a call not made (15.7 stats only where `D/HEAD` is there;
    `config.worktree` is read only when selected).

    Enforced by: `packages/sphinx-needs/tests/test_git_files.py::test_the_reader_makes_no_call_that_answers_a_boolean`
    (the three calls), and, per test: 15.1
    `test_git_files.py::test_a_start_that_does_not_resolve_strictly_gives_no_repository`,
    `test_a_start_through_a_link_to_a_missing_directory_gives_no_repository`,
    `test_an_empty_or_relative_start_gives_no_repository`, `test_a_start_that_is_a_file_gives_no_repository`,
    `test_a_start_holding_a_parent_segment_gives_no_repository`,
    `test_a_backslash_is_no_separator_of_a_start_on_posix`, `test_a_segment_holding_two_dots_is_no_parent_segment`,
    `test_a_windows_start_is_split_at_both_separators`;
    15.2 `test_a_start_whose_git_cannot_be_examined_gives_no_repository`,
    `test_a_git_that_is_neither_a_directory_nor_a_file_stops_the_walk`,
    `test_a_dangling_git_through_the_stand_in_stops_the_walk`, `test_a_git_whose_path_is_too_long_gives_no_repository`,
    `test_the_walk_stops_at_a_file_system_boundary`, `test_a_git_file_is_parsed_as_git_parses_it`,
    `test_a_git_file_with_no_path_never_reads_the_root_as_the_git_directory`,
    `test_a_git_file_s_blank_is_part_of_its_path_through_the_stand_in`,
    `test_a_separate_git_dir_ending_in_a_blank_is_read`, `test_a_submodule_at_a_path_ending_in_a_blank_is_read`,
    `test_a_git_file_path_ending_in_a_blank_through_the_stand_in`; 15.3 `test_an_unreadable_config_gives_no_repository`,
    `test_a_common_directory_that_cannot_be_searched_gives_no_repository`,
    `test_an_unsearchable_refs_directory_gives_no_repository`,
    `test_a_file_read_that_is_no_regular_file_gives_no_repository`,
    `test_a_real_fifo_where_a_file_is_read_gives_no_repository`,
    `test_a_real_directory_where_a_file_is_read_gives_no_repository`,
    `test_a_file_read_through_a_link_to_a_regular_file_still_reads`; 15.4
    `test_a_commondir_that_is_a_dangling_link_gives_no_repository`,
    `test_a_commondir_that_is_a_link_to_a_file_gives_no_repository`,
    `test_a_blank_commondir_is_a_linked_work_tree`, `test_a_commondir_is_parsed_as_git_parses_it`,
    `test_a_commondir_in_a_main_git_directory_is_parsed_as_git_parses_it`,
    `test_a_commondir_s_blank_is_part_of_its_path_through_the_stand_in`,
    `test_a_linked_work_tree_s_own_head_a_link_gives_no_repository`,
    `test_a_head_that_is_a_link_under_a_git_file_gives_no_repository`; 15.5
    `test_a_head_naming_no_branch_and_no_commit_gives_no_repository`,
    `test_a_head_naming_a_branch_is_read_however_spaced`,
    `test_head_and_a_loose_ref_lose_blanks_at_their_end_only`,
    `test_a_branch_is_read_from_the_common_directory_only`,
    `test_packed_refs_name_a_branch_by_its_whole_name`,
    `test_a_packed_refs_line_is_exactly_a_sha_a_space_and_the_ref`,
    `test_packed_refs_naming_the_branch_twice_give_no_repository`,
    `test_packed_refs_naming_the_branch_on_lines_apart_give_no_repository`,
    `test_a_packed_line_names_only_the_ref_that_is_its_whole_name`,
    `test_a_line_naming_the_branch_with_no_sha_still_counts`,
    `test_a_line_naming_the_branch_in_another_case_is_another_ref`,
    `test_a_branch_name_is_read_only_where_it_cannot_leave_the_directory`,
    `test_a_branch_name_cannot_lead_to_another_repository`,
    `test_a_loose_ref_is_looked_up_by_its_name_as_written`; 15.6
    `test_a_git_directory_with_no_objects_or_no_refs_gives_no_repository`; 15.7
    `test_a_source_directory_inside_a_git_directory_gives_no_repository`,
    `test_a_source_directory_in_a_bare_repository_gives_no_repository`,
    `test_a_git_directory_of_links_on_the_way_gives_no_repository`,
    `test_a_directory_with_head_and_objects_but_no_refs_is_on_the_way`,
    `test_test_7_examines_refs_where_there_is_no_objects`; 15.8
    `test_core_bare_other_than_false_gives_no_repository`,
    `test_core_worktree_naming_another_directory_gives_no_repository`,
    `test_core_worktree_naming_a_missing_directory_gives_no_repository`,
    `test_core_worktree_through_a_link_names_the_root`,
    `test_config_worktree_naming_another_work_tree_gives_no_repository`,
    `test_a_linked_work_tree_s_own_core_worktree_is_joined_to_its_git_directory`, the corpus's `git-config` cases
    `core-bare-true-is-refused`, `worktree-config-yes-is-refused`, `the-last-worktree-config-counts`,
    `a-linked-work-tree-ignores-the-common-core-bare`,
    `a-linked-work-tree-under-the-extension-reads-the-common-core-worktree`,
    `a-linked-work-tree-under-the-extension-is-refused-for-a-common-core-bare`, and the linked work trees plain git
    commands make, `test_git_checkouts.py::test_a_linked_work_tree_takes_the_common_core_worktree_under_the_extension`,
    `test_a_bare_repository_s_linked_work_tree_under_the_extension_gives_no_repository`; 15.9
    `test_git_files.py::test_repo_path_is_spelled_as_the_file_system_stores_it`; the stripping
    `test_only_space_tab_cr_and_lf_are_stripped`, `test_the_reader_splits_and_strips_at_no_unicode_white_space`; 15.10
    `test_a_head_link_in_a_reftable_repository_gives_no_reason`, and given once by a build that writes two files,
    `test_needs_json_2a3.py::test_a_build_that_writes_two_files_gives_the_reftable_reason_once`. The ordinary
    checkouts it keeps:
    `packages/sphinx-needs/tests/test_git_checkouts.py::test_an_ordinary_checkout_keeps_its_repository`.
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
    7. A key with no value is skipped, `url` included, in every section (ours; rule 18), but for the keys of 10. Any
       line, anywhere in the file, that breaks 1 to 4 gives no remote.
    8. The url's bytes are decoded as UTF-8; bytes that are not UTF-8 give no remote. The url is then reduced by
       rule 6. `url.<base>.insteadOf` is not applied: 9 says when it leaves the remote out.
    9. **The work tree's remote.** For a work tree, 6 reads the items of the common `config` followed by those of
       `config.worktree` where rule 15.8 reads it, as one sequence. There is then **no remote** (never no repository)
       when either file holds a section named `include` or `includeIf` (ASCII-case-insensitive, with or without a
       subsection) with a `path` key that has a value; or when an `insteadOf` key with a value, in a `url` section
       with a subsection (`url.<base>`) of either file, is a byte prefix of the url's bytes (an empty value is one).
       The reader opens no file outside the git directory and evaluates no condition; `pushInsteadOf` is not read.
       The cause is handed to the writer (rule 17), an include named before an `insteadOf`: an include whether or not
       rule 16 gives a url (none, or one that is not UTF-8, 8), since the included file may hold the remote; an
       `insteadOf` only where it gives one, since there is nothing else for it to rewrite.
    10. **What else one parse gives** (rule 15.8): every `worktree` and `bare` key of a section `core` with no
        subsection, and every `worktreeConfig` key of a section `extensions` with no subsection, a key with no value
        included (unlike 7); the last of each counts. The old form `[a.b]` is the section `a` and the subsection `b`
        (lowercased, as its whole name is); the extended form `[a "s"]` the section `a` (lowercased) and the
        subsection `s` as written.

    This is what `git remote get-url origin` prints on git 2.46 and later (measured on git 2.50.1), before
    `insteadOf`, for the repository's own config file, except where rule 18 says. Git before 2.46 differs twice
    (measured on git 2.41.0): it writes each unquoted whitespace character inside a value as a space, and it reads an
    empty `url` as a url (the first `url` is printed, empty or not) rather than as a reset.

    Enforced by: the corpus's `git-config` layer (`an-include-leaves-the-remote-out`,
    `an-includeif-leaves-the-remote-out`, `an-insteadof-prefix-of-the-url-leaves-the-remote-out`,
    `an-insteadof-that-is-not-a-prefix-keeps-the-remote`, `an-insteadof-that-is-not-utf8-is-compared-byte-for-byte`,
    `a-pushinsteadof-keeps-the-remote`,
    `the-url-is-read-on-into-config-worktree`, `config-worktree-starts-outside-any-section`,
    `actions-checkout-v6-writes-includeif`, `gitlab-runner-writes-an-include`, and, with no url,
    `include-is-not-applied`, `an-include-with-no-url-is-still-the-cause`, `an-includeif-with-no-url-is-the-cause`,
    `an-include-beside-a-url-that-is-not-utf8-is-the-cause`, `an-include-with-no-url-in-config-worktree-is-the-cause`,
    `an-include-with-no-url-in-an-unselected-config-worktree-is-no-cause`, `an-insteadof-with-no-url-is-no-cause`,
    `an-insteadof-beside-a-url-that-is-not-utf8-is-no-cause`,
    `an-include-section-with-no-path-and-no-url-is-no-cause`, among its cases), and
    `packages/sphinx-needs/tests/test_git_files.py::test_an_include_leaves_the_remote_out`,
    `test_an_insteadof_prefix_of_the_url_leaves_the_remote_out`,
    `test_the_url_is_read_from_config_worktree_when_it_is_selected`.
17. **Told wins, key by key.** The configuration `[needs.json_origin]` (Sphinx-Needs `needs_json_origin`) may set
    `git`, `commit`, `branch`, `remote`, `repo_path`, `dirty`, `shallow`. A valid told value replaces the read one;
    only a valid told `git = true` reads the work tree (rule 15). Nothing told, `git = false`, a `git` that is not
    valid, and any other key told without it read nothing: told keys imply nothing, so a told `commit` alone is that
    commit, with no branch, remote, `shallow` or `repo_path` read. Where nothing is read, no reason of 15.10 and no
    `json_origin_remote_unsure` is given. Each tool decides this in ONE pure function (Python
    `ub_needs_exchange._origins.reads_the_work_tree`, Rust `origins::reads_the_work_tree`), which the writer asks
    before it reads and `own_entry` asks before it uses what was read, so the two cannot differ. Valid: `git`,
    `dirty`, `shallow` a boolean, or the text `"true"` or `"false"` exactly; `commit` 40 or 64 lowercase hex digits; `branch` a non-empty string, not `HEAD`; `remote` a string that
    reduces by rule 6 (written reduced, never raw); `repo_path` `.` or `/`-separated segments none of which is
    empty, `.` or `..`. A told value that is not valid is a configuration warning (`json_origin_invalid`, at the
    key) and is not told; an unknown key is a warning (`json_origin_unknown_key`); told facts with no `commit` (read
    or told) are a warning (`json_origin_no_commit`, at the key `commit`) and write no repository. A cause rule 16.9
    handed for the source directory's work tree, where it was read, with no valid `remote` told, is a warning
    (`json_origin_remote_unsure`, at the key `remote`) that names the cause and the way out in both spellings of the
    table: tell `remote` (`needs_json_origin` in `conf.py`, `[needs.json_origin]` in `ubproject.toml`). What it says
    of the cause: for an
    include where rule 16 gives no url (none, or one that is not UTF-8), that the configuration has no origin url
    that can be read and includes another file, which may hold it; for an include beside a url, that the
    configuration includes another file; for an `insteadOf`, that it rewrites the origin url. The contract fixes
    that content, not one string: each tool keeps its own prefix and order. The source directory's
    repository is still written, keyed by its root (rule 5). A told value is about the source directory's repository
    alone, never read into another work tree; another work tree whose own name is the key of that repository (rule 31),
    at its commit, told or read, is written under that repository's entry as it stands. In Sphinx-Needs each finding is
    a `needs.config` warning, given once per build however many files the build writes, so a build run with `-W` fails
    on it.

    Enforced by: the corpus's `decision` layer (nothing told, `true`, `"true"`, `false`, `"false"`, `"True"`,
    `"TRUE"`, `" true"`, `"true "`, `1`, `""`, a told `commit` alone, `git = true` beside other keys), its `entry`
    cases `a-read-with-nothing-told-is-not-used`, `a-told-commit-alone-reads-nothing`,
    `a-left-out-remote-with-nothing-told-is-no-finding`,
    `a-boolean-text-other-than-true-or-false-is-not-told`, `a-remote-left-out-for-an-include-is-a-finding`,
    `an-include-with-no-url-is-a-finding`, `a-told-remote-silences-the-finding`,
    `a-told-remote-silences-the-finding-for-an-include-with-no-url`,
    `an-invalid-told-remote-does-not-silence-the-finding`, `git-false-reads-nothing-and-finds-nothing`, and
    `packages/sphinx-needs/tests/test_needs_json_2a3.py::test_nothing_told_reads_nothing`,
    `test_a_told_commit_alone_reads_nothing`, `test_a_told_git_that_is_not_a_boolean_reads_nothing`,
    `test_a_told_git_true_reads_the_work_tree`, `test_a_told_git_false_reads_nothing`,
    `test_a_file_that_needs_no_own_entry_reads_no_work_tree`, `test_a_remote_left_out_is_one_warning`,
    `test_an_include_with_no_url_is_one_warning`, `test_a_build_that_writes_two_files_warns_once`,
    `test_a_told_remote_silences_the_warning`.
18. **Documented gaps**, the same in every reader of this contract: where the reader still answers otherwise than
    git (measured against git 2.50.1). None of the gaps of the reader of a work tree, those listed first, can name
    another commit or work tree than the one git names, where git names one; the first can name a remote git would
    not print, and a branch name git refuses (below) names a commit where git names none. The gaps of rule 26 and
    of the roots follow them; among the latter, told facts are taken at their word.
    - The global and system configuration are not read: an `insteadOf` or an include there can make git use another
      url, so the remote may be one git would not print; never another commit or work tree (git reads `core.bare` and
      `core.worktree` from the repository's own configuration only).
    - `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR` and every other variable are ignored: the repository is the one the
      source directory is in.
    - A repository on the `reftable` ref backend has no loose or packed ref: no commit, no repository, and the reason
      (15.10); for a work tree other than the source directory's, no root and no reason.
    - A value git refuses (a key with no value, or a value that is not the boolean or number git expects, in any
      section but `core.bare`, `core.worktree` and `extensions.worktreeConfig`; a key under an empty subsection where
      git needs a name), an `extensions.*` key git does not know, and a repository owned by another user
      (`safe.directory`) are read: git refuses the same repository. So are an `[include]` whose `path` is empty (git:
      "bad config line"; here a repository with no remote, 16.9); an EMPTY `commondir` (no byte at all) in a git
      directory that holds `objects/` and `refs/` itself, a main `.git` (git fails to read the file; here the git
      directory is the common one, as git reads it for a `commondir` that holds a line end alone -- in a linked work
      tree's git directory, which holds neither, both refuse it, 15.6); and a loose ref that is a dangling link while
      its branch is in `packed-refs` (absent here, 15.3, so the packed commit is read; git finds no commit).
    - A remote whose name begins with `/` is ignored by git, with a warning, and by this reader, which reads only
      `origin`: the url is the same.
    - Includes are not followed and their conditions not evaluated, and `insteadOf` is not applied: no remote where
      git prints one (16.9), with one warning where the source directory's work tree is read (`git = true`, rule 17);
      for another work tree, no root and no warning. An include is
      warned of with no url too: where the configuration's only `origin` url is in the included file, the warning
      says so; where the configuration includes a file for another reason and names no `origin` (a clone whose one
      remote has another name), it is a false alarm, and the way out still works.
    - No repository where git gives one: a `.git` that `lstat` finds and that does not lead to a directory or a
      regular file (a dangling link, where git walks on to an enclosing repository; a link loop or a FIFO, which git
      walks past before 2.54.0 and refuses from it); a `HEAD` that is a symbolic link, which git writes under
      `core.preferSymlinkRefs = true`, off by default and deprecated (15.4: `HEAD` must be a regular file; git reads
      the branch it names); a symbolic ref under `refs/heads` (git follows it); an empty or
      otherwise unusable `.git` directory (git walks on); a `commondir` naming no directory (git refuses, or walks on);
      a `commondir` through a regular file then `..` (git reads it); a `.git` directory whose common directory has no
      `objects/` or no `refs/` (git walks on); a start inside a `.git` directory or in a bare repository nested in a
      work tree (git gives that repository's commit); a `HEAD` naming a tag or any ref outside `refs/heads/` (git
      prints the ref's object); a `.git` path too long to examine (git walks on); `core.bare` set to `no`, `0`, `off`
      or an empty value, and `extensions.worktreeConfig` set to `1`, `yes`, an empty value or no value (git reads each
      as a boolean; 15.8 takes `true` and `false` alone, which are what git writes); a directory between the start
      and the root holding entries named `HEAD`, `objects` and `refs` for another reason (git reads the enclosing
      repository unless `HEAD` is a valid one; 15.7 takes any kind of `HEAD` entry, so that a bare repository nested
      in the work tree whose `HEAD` is a link is still caught); anything but a regular file where a file is read
      (15.3: a directory or a link loop at `shallow`, or at the loose ref of a packed branch, where git reads the
      repository); and, in `HEAD` or a loose ref, a CR or an LF between `ref:` and the name (git skips its own white
      space there), a sha followed by a space and more, or by a line end and another line (git reads the sha, as it
      reads `FETCH_HEAD`), and a sha in upper case (git reads it; 15.5 takes lowercase hex digits alone); a
      `packed-refs` line naming the branch with no sha, beside a line naming it with one (git reads the good line
      under a `sorted` header, and with or without one where the bad line's first word is forty characters long,
      measured with forty `g`); and a
      directory between the root and the start that cannot be listed (15.9; git reads the repository).
    - A branch name git refuses that cannot leave the ref directory (`.x`, `a.lock`, `a..b`: 15.5 takes only the
      rules that keep a name inside it) is read: its loose ref's commit is written under that name, where git
      resolves `HEAD` to nothing.
    - Files read through a link (15.3): a loose ref or `packed-refs` that is a symbolic link leads git and this reader
      alike to the file it names, another repository's loose ref included (measured: that repository's commit). The
      NAME `HEAD` gives cannot leave the common directory (15.5); a link can, as in git, and a repository tool's git
      directory of links needs one. The `.git` file, `commondir` and `core.worktree` name directories by design.
    - Windows (argued from the platform's path rules, not measured): every path joined from a file's contents (a
      `.git` file's path, `commondir`, `core.worktree`) has its `..` folded lexically by the platform, so a path
      through a regular file then `..` is read there where it gives no repository elsewhere (refusing `..` in such a
      path would refuse every submodule, `gitdir: ../.git/modules/x`); a
      segment of a branch name ending in `.` is trimmed by the platform (`a./b`, which git creates, opens
      `a/b`), so a sibling branch's loose ref can be read; a device name (`NUL`, `CON`) is no regular file (15.3: no
      repository); and file identity (15.8, 15.9) rests on the volume and the file index the platform reports, not
      measured there.
    - Hand-made files beyond these (a NUL inside a valid `gitdir:`, a `.git` file over git's size limit) are not
      followed either; the list is what was measured, not a complete one.

    Two gaps of rule 26 (the local link), the same in both tools, are recorded here too:

    - A reference field (a project's `ref_url_field`, `code_url` by default, and a marker table's `field`) holds the
      LOCAL link where the local link is on and no remote link is made (with the local link off it holds no value),
      and is written as any field is: Sphinx-Needs a relative path in a
      list, ubCode a `file://` value. Neither tool can tell which values of such a field are local without a second
      channel (the kind is per traced project, and a list can mix them), and leaving out ubCode's `file:` values
      alone would make the two tools write different files for one configuration. The arc that makes the URL fields
      computed, read-only fields, or the slice that composes the local link on read, closes it.
    - A writer leaves out ONE field: its own project's local-link field (Sphinx-Needs: the name its
      sphinx-codelinks named; ubCode: its own `local_url_field`). A field of any other name is written as any other
      field is, so a local link copied from an upstream file in format 1 or `"2a2"` (no `"2a3"` file carries one)
      is written wherever it sits in a field that is not the writer's own local-link field. For example, a field of
      the upstream's name that the project declares itself, or that an extension registers (sphinx-codelinks'
      remote-link field named `local-url`, beside a local-link field of another name). A project with no field of
      that name drops the value on import (`needs.unknown_import_keys`).

    The gaps of the roots (rules 27 to 32):

    - A root names the work tree a file is in, not that the file is in its commit: an ignored, untracked or changed
      file is written like any other (a docstring of a package installed below a directory that is itself a clone,
      such as a package manager's, gets that clone's root).
    - A `srcdir` path keeps the spelling it has, so one that goes through a link, or whose source directory is one,
      does not name the file: the repository is right, and the path may be in no commit or be another file's.
    - A file in a work tree with no remote that reduces (none, a local one, one that 16.9 leaves out) names no
      repository (30.3), with no warning. So does one in every submodule that `actions/checkout` v6 or v7 itself
      fetches with its default credentials, since it writes an `includeIf` into each one's configuration (v4 and v5:
      one with a `git@github.com:` url, for an `insteadOf`); `persist-credentials: false` on that step keeps the
      remote. (The action's source was read, and configurations as it describes them were read by this
      reader; the action itself was not run.)
    - A file of the source directory's work tree is written as one in none where the walk does not find that tree: a
      file that does not exist when the needs.json is written (a docstring read out of a zip archive), one inside a git
      directory or inside a directory that holds `HEAD`, `objects` and `refs`, one below a directory with an unusual
      `.git`, one on a file system of its own.
    - With `git = true`, a commit told and no work tree found for the source directory, only files below it keep
      `srcdir`: a project built from a copy of its whole repository without `.git` that tells all its facts leaves
      `git` out. One built from a copy of its docs alone keeps it: a file of the checkout the docs were copied from is
      then named, where that checkout is at the told commit and its own remote is read and is the one told (rule 31).
      16.9 leaves the remote out of a checkout that `actions/checkout` v6 or v7 made with its default credentials;
      `persist-credentials: false` keeps it.
    - A file in another work tree whose name is the key of the source directory's repository (rule 31), at its commit, is
      written under an entry whose `branch`, `dirty` and `shallow` are the source directory's, not that work tree's.
      Where the source directory's own remote is left out or absent, its key is `srcdir`, and a second checkout with a
      remote is a repository of its own in the entry.
    - The choice is made per written file (rule 31): a need can be `local` in `needs.json` and have a `git:` root in its
      per-id file, and the own entries of one build's files can differ, so a reader of several of them can hold
      several.
    - Told facts are taken at their word: where they do not describe the source directory's repository, a `srcdir` path
      composes into the one they name.
    - A root's name comes from that clone's own `origin`: a fork or a mirror gives another name.
    - The two tools can differ on a file with a hard link beside it whose path is spelled in another case or
      normalization than the stored one: one writes it by 30.3, the other under the `git:` root.
    - A test report's code hops keep no root.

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
    order of rules 4 to 7, and in it the keys of `repositories` and of `roots` in code point order; a copied entry
    keeps its file's order.

    Enforced by: the corpus's `copy` case `an-entry-with-several-repositories-and-roots-keeps-its-order`, its `root` case
    `two-trees-of-two-names-are-written-in-code-point-order`, and
    `packages/ub-needs-exchange/tests/test_draft_2a3_conformance.py::test_the_order_of_a_finished_entry_is_compared`.
25. **Amends `v2a2-draft.md` §4.** A writer that re-exports a need copies the hops it read as it holds them, except
    `origin`, which it writes by rules 21 to 24 — a stated origin may be rewritten and re-keyed in the file it writes —
    and `physical.url`, which it writes by rule 10a.
    A reader still never changes a stated origin of a hop it holds.

### The link fields, and what is not in this draft (slices 1 to 3)

26. No source URL pattern in an entry (a need's remote link stays a field stored on the need: see
    [Considered and not done](#considered-and-not-done)), and no `dirty` read from the work
    tree. Of sphinx-codelinks' two link fields, the REMOTE-link field (`remote-url` by default) is written as before;
    the LOCAL-link field (`local-url` by default), a path into the writing project's own html output, is NOT written
    by a `"2a3"` writer, on any record it writes: its own needs' and those it copies from an upstream file alike.
    - Which field. Sphinx-Needs: the field sphinx-codelinks registers as its local-link field
      (`src_trace_local_url_field`, registered only where `src_trace_set_local_url` is on), which sphinx-codelinks
      names to Sphinx-Needs by a PRIVATE call beside that registration (`update_sn_extra_options`, at
      `config-inited`), looked up rather than assumed, so that a Sphinx-Needs without the call (9.4.0) is left
      alone. The call stores the name on the Sphinx application (never module state, never `Config`, which is
      pickled), both draft writers (`NeedsBuilder._finish_draft`, `NeedsIdBuilder.finish`) hand it to the writer,
      and Sphinx-Needs reads no sphinx-codelinks setting. ubCode: `[codelinks] local_url_field`, where
      `[codelinks] set_local_url` is on, as resolved (empty where `[codelinks]` refused it as a core field: nothing
      is left out). Neither registered: nothing is left out.
    - How. The field is left out of the record's `fields` alone, as a `null` value is, and never through the
      exclusion set (`json_exclude_fields`), whose names `source`, `content`, `doctype` and `parts` also leave out
      record keys and the `origins` table: a local-link field named `source` keeps every hop and the table. Every
      value of the field is left out, authored, imported or traced.
    - Where the two fields are one (`remote_url_field` names the same field as `local_url_field`, both links on):
      both tools warn once, keep the REMOTE link in that field and write the local link nowhere (Sphinx-Needs since
      sphinx-needs#2719, whose sphinx-codelinks warns `codelinks.config`; ubCode with ubcode#5623), and neither
      names a local-link field, so a `"2a3"` writer writes that field, holding the remote link.
    - Format 1 and `"2a2"` write the field as before, and its value in the build (pages, filters, needs tables) does
      not change. A project with no field of that name drops an upstream value of it on import
      (`needs.unknown_import_keys`), so that warning no longer names the field for a `"2a3"` upstream.
    - Gaps (rule 18): the reference fields, which hold the local link where the local link is on and no remote
      link is made; and every field that is not the writer's own local-link field, which is written as any other
      field is, a local link copied from a format 1 or `"2a2"` upstream included.

    Enforced by: `packages/sphinx-needs/tests/test_needs_json_2a3.py::test_a_2a3_file_carries_no_local_link` (the
    `needs` builder, `needs_build_json`, the per-id files), `test_an_authored_local_link_is_left_out`,
    `test_an_external_need_carries_no_local_link`,
    `test_a_chain_copies_no_local_link` (imported values, a url-shaped one too, and, as they are, the gap rows of a
    field that is not the writer's own local-link field), `test_one_field_for_both_links_holds_the_remote_link`,
    `test_a_project_without_the_field_is_not_told_of_a_2a3_local_link`,
    `test_a_local_link_field_named_source_keeps_every_hop`, `test_format_1_and_2a2_keep_the_local_link`,
    `test_a_second_application_keeps_its_own_field_of_that_name`, `test_a_reference_field_still_holds_a_local_link`
    (the gap, as it is), and
    `packages/sphinx-codelinks/tests/test_local_link_field.py::test_the_local_link_field_is_named_to_sphinx_needs`,
    `test_a_sphinx_needs_without_the_call_is_left_alone`.

### The roots (O-ROOT)

27. **Names.** A root is named `srcdir`, `local`, or `git:<host>/<path>`, where `<host>` and `<path>` are the reduced
    remote (rules 6 and 16) of a work tree other than the source directory's.

    Enforced by: the corpus's `root` layer (`a-file-of-a-second-tree`, `two-names-that-differ-in-case-only`,
    `a-name-that-differs-from-the-source-repository-s-in-case-only`), and
    `packages/sphinx-needs/tests/test_needs_json_2a3_roots.py::test_each_step_is_written_under_the_root_of_its_file_s_repository`.
28. **When.** Only a writer that writes its own entry (rule 14) and reads the work tree (rule 17: a valid told
    `git = true`) writes a root other than `srcdir` on a hop of its own build. Any other writes its hops and its entry
    exactly as rules 1 to 26 say. Rules 29 to 31 apply to the hops of the writer's own build (those that state no
    `origin`) that have the root `srcdir` and a `path`; every other hop, an upstream's among them, is written as held.
    The choice is made when the file is written: what the build holds of a need, and every filter over it, is
    unchanged.

    Enforced by: `a-writer-that-reads-no-work-tree-writes-no-other-root`, `an-unnamed-project-writes-no-other-root`,
    `an-upstream-hop-is-written-as-held`, `a-hop-with-no-path-is-written-as-held`,
    `a-hop-with-a-path-and-no-root-is-written-as-held`, `a-hop-with-another-root-is-written-as-held`, and
    `packages/sphinx-needs/tests/test_needs_json_2a3_roots.py::test_without_git_facts_nothing_moves`,
    `test_format_1_and_2a2_have_no_other_root`, `test_an_unnamed_project_writes_its_steps_as_held`,
    `test_a_re_exported_step_is_written_as_the_upstream_wrote_it`,
    `test_only_a_step_with_the_root_srcdir_and_a_path_is_rooted`,
    `test_the_lines_and_every_other_part_of_a_step_are_kept`, `test_the_sibling_extensions_steps_are_rooted_too`,
    `test_what_the_build_holds_is_the_same_with_git_facts_on`, `test_the_hop_a_need_holds_is_never_replaced`; for the
    name, `test_needs_json_2a3.py::test_an_empty_project_name_is_no_name`.
29. **Which work tree a file is in.** The file is the source directory, spelled as it was when the hop's path was made
    relative to it (NOT resolved), joined with the hop's path, each `..` folded by text, then resolved strictly, links
    followed, its last segment included; a failure: it is in no work tree. Its work tree is found by the walk of rule
    15.2 from the resolved file's directory: the **root** is the first directory where `.git` is found, whether or not
    the rest of rule 15 then gives a repository; a walk that ends without one, or that 15.7 stops, finds no work tree.
    A path that names a directory is treated as a file's: the walk starts from the directory that holds it.
    A file is **in the source directory's work tree** when
    1. both walks find a root and the two are the same file (15.8's identity, never the text of a path); or
    2. neither finds one, and the source directory is the resolved file's directory or one of its ancestors (the same
       identity).

    Enforced by:
    `packages/sphinx-needs/tests/test_needs_json_2a3_roots.py::test_a_link_leads_to_the_work_tree_of_the_file_it_names`,
    `test_a_step_is_joined_to_the_source_directory_as_it_is_given`, `test_a_file_that_no_longer_exists_is_local`,
    `test_a_path_that_cannot_be_examined_is_in_no_work_tree`,
    `test_an_unusual_git_is_the_file_s_root_and_gives_no_repository`,
    `test_what_the_walk_stops_at_is_no_work_tree`, `test_a_file_spelled_in_another_case`,
    `test_two_roots_of_one_file_number_on_two_devices_are_two_work_trees`,
    `test_a_file_below_a_source_directory_in_no_work_tree`,
    `test_a_file_below_a_source_directory_that_is_a_link_in_no_work_tree`,
    `test_a_path_that_names_a_directory_is_looked_for_from_the_one_that_holds_it`,
    `test_a_file_is_not_the_source_directory_s_where_one_walk_finds_a_root`, `test_told_facts_with_no_git`,
    `test_told_facts_where_the_source_directory_s_work_tree_gives_no_repository`; and what it costs,
    `test_a_tree_is_read_once_and_a_directory_listed_once`, `test_a_directory_in_another_case_is_compared_once`,
    `test_a_source_tree_file_reads_no_facts`, `test_a_writer_remembers_and_the_next_one_reads_again`.
30. **The root a hop is written with**, the first that applies:
    1. the file is in the source directory's work tree: `srcdir`, the path unchanged;
    2. the file's work tree gives a repository by the whole of rule 15 with that tree's ROOT as the start, its remote
       reduces (rules 6 and 16, 16.9 included), the name this gives is not ambiguous (31), and the path can be spelled:
       that name. The path is the resolved file relative to the work tree's root, `/`-separated, every segment, the
       file's own name included, spelled as its parent directory lists it (15.9): a segment that is an entry of the
       listing stands as it is; one that is not is spelled as the one entry that is the same file, and with none, or
       more than one, the path cannot be spelled. Nor can it where a listing fails, or where the bytes are not UTF-8;
    3. otherwise `local`, the path unchanged, where the writer's `srcdir` root has a `repo`; `srcdir`, unchanged, where
       it has none (a reader composes nothing from either).

    Enforced by: `a-file-of-the-source-tree`, `a-tree-with-no-remote-is-local`,
    `a-tree-whose-remote-does-not-reduce-is-local`, `a-tree-whose-remote-is-left-out-for-an-include-is-local`,
    `a-tree-whose-remote-is-left-out-for-an-insteadof-is-local`, `a-path-that-cannot-be-spelled-is-local`,
    `two-files-of-one-tree-one-not-spelled`, `a-file-in-no-tree-is-local`,
    `a-file-in-no-tree-keeps-srcdir-where-srcdir-names-no-repository`,
    `two-ambiguous-trees-where-srcdir-names-no-repository`, and
    `packages/sphinx-needs/tests/test_needs_json_2a3_roots.py::test_every_step_that_composes_names_its_file_s_repository`,
    `test_a_file_whose_path_cannot_be_spelled`, `test_a_file_with_a_hard_link_beside_it_is_spelled_as_stored`,
    `test_a_file_spelled_in_another_case`, `test_a_source_directory_in_no_repository`,
    `test_a_project_in_one_work_tree_is_written_as_before`; and that another work tree's findings are given nowhere
    (rule 15), `test_a_finding_of_another_work_tree_is_no_warning`.
31. **The entry, and ambiguous names.** Taken over ONE written file, and there over every work tree, other than the
    source directory's, that a hop's file is in and that meets the first two conditions of 30.2 (it gives a
    repository, and its remote, 16.9 included, reduces), whether or not that file's path can be spelled:
    - The commits of a name are those of every such work tree that has it and, where `<host>/<path>` is the key of the
      source directory's own repository, that repository's `commit` as its entry holds it, read or told. A name is
      **ambiguous** when its commits are not all one. No hop is written with an ambiguous name (30.3 applies to it).
      The writer gives one configuration warning per name and build, `json_origin_root_ambiguous`, naming the root,
      the reason (that repository is found at more than one commit, a told one counted) and what to do: check it out at
      one commit.
    - Every other name a hop is written with has `roots[name]` = `{"repo": "<host>/<path>", "repo_path": "."}`.
      Where `<host>/<path>` is the key of the source directory's own repository (a second checkout of it, at its
      commit), `repositories["<host>/<path>"]` is the block that repository has, unchanged: its `branch`, `dirty` and
      `shallow`, read or told, are never dropped or merged for another checkout. For any other name it is the git
      block rule 15 reads for that work tree (`commit`, `branch`, `remote`, `shallow`); where several work trees share
      the name, and so the commit, `branch` is written only where every one of them has it and all are equal, and
      `shallow` likewise.
    - `roots.local` is `{}`, written when 30.3 gives a hop `local`. No root or repository is written that no hop names,
      but for `srcdir` and its own.

    Enforced by: `two-trees-one-name-two-commits`, `two-trees-one-name-two-commits-beside-another-name`,
    `two-ambiguous-names-are-two-findings`, `three-trees-of-one-name-the-odd-one-first`,
    `three-trees-of-one-name-the-odd-one-in-the-middle`, `three-trees-of-one-name-the-odd-one-last`,
    `two-commits-the-second-tree-s-file-not-spelled`, `two-commits-neither-tree-s-file-spelled`,
    `one-name-the-second-tree-with-no-commit`, `one-name-two-commits-the-second-s-remote-left-out`,
    `a-second-checkout-of-the-source-repository-at-another-commit`,
    `a-second-checkout-of-the-source-repository-at-its-commit`,
    `a-second-checkout-of-the-source-repository-on-another-branch-and-shallow`,
    `a-second-checkout-of-the-source-repository-at-its-commit-not-spelled`,
    `a-second-checkout-of-the-source-repository-at-another-commit-not-spelled`,
    `a-second-checkout-of-the-source-repository-at-its-commit-beside-an-ambiguous-name`,
    `two-further-checkouts-of-the-source-repository-one-at-another-commit`,
    `two-further-checkouts-of-the-source-repository-at-its-commit`,
    `two-further-checkouts-of-the-source-repository-at-one-other-commit`,
    `a-told-commit-that-equals-a-second-checkout-s`, `a-told-commit-that-is-not-a-second-checkout-s`,
    `a-told-remote-that-equals-another-tree-s`, `a-source-repository-with-no-remote-and-a-tree-at-its-commit`,
    `two-trees-one-name-one-commit`, `two-trees-one-commit-two-branches`, `two-trees-one-commit-main-and-detached`,
    `two-trees-one-commit-detached-and-main`, `three-trees-one-commit-the-odd-branch-last`,
    `two-trees-one-commit-one-shallow`, `two-trees-one-commit-one-with-no-shallow`, `two-shallow-trees-one-commit`,
    `a-tree-whose-file-is-not-spelled-counts-for-the-branch`, `two-files-of-one-tree`,
    `a-named-tree-beside-a-source-directory-in-no-repository`,
    `a-source-repository-with-no-remote-beside-a-named-tree`, `no-hop-writes-the-entry-as-it-was`, and
    `packages/ub-needs-exchange/tests/test_draft_2a3_conformance.py::test_the_order_of_the_hops_changes_nothing`,
    `packages/sphinx-needs/tests/test_needs_json_2a3_roots.py::test_needs_build_json_and_the_per_id_files_are_judged_file_by_file`,
    `test_a_file_s_entry_leaves_nothing_in_the_next_file_s`, `test_a_linked_work_tree_as_the_source_directory_s`,
    `test_a_staged_docs_directory_beside_the_checkout_it_was_copied_from`,
    `test_a_told_commit_is_the_one_a_second_checkout_is_compared_with`,
    `test_an_ambiguous_name_where_the_source_directory_has_no_repository`, `test_the_warning_names_no_path`.
32. **What a reader does with a root.** Nothing is composed from a hop whose root the entry does not list, or lists
    without a `repo` or without a `repo_path`, or whose path, joined to that `repo_path` with each `..` folded, leaves
    the repository; the root's NAME decides nothing for a reader. A `local` path holds on the writing machine only. A
    reader hands every root on as written (rule 25). No reader composes anything in this slice.

    Enforced by:
    `packages/sphinx-needs/tests/test_needs_json_2a3_roots.py::test_every_step_that_composes_names_its_file_s_repository`
    (composing by this rule), `test_a_re_exported_step_is_written_as_the_upstream_wrote_it` (handing on).

## Considered and not done

What was measured or argued and ruled out, so that nobody repeats it or overturns it unknowingly.

- **The reduction of an address (rules 10 and 10a) as one function of this package that Sphinx-Needs calls.**
  Sphinx-Needs would then need a release of this package that no release is yet, and its fix for a published password
  could not ship alone. So Sphinx-Needs has a copy, and a test there holds the two equal. What would reopen it: the
  release that makes these rules public.

- **Composing remote links from the table, so that a writer need not store them on each need.** It is sound only
  when a reader fills the record while it reads it: filled there, the stored and the composed files gave the same
  needs in every buildable construction, in both tools; filled after a need is made, most constructions differ (1 or
  2 of 7 the same), because predicates, defaults and an import's filter read the value earlier. It buys file bytes
  only: the two URL fields were 20.1 % of a 3,600-need code-traced file raw and 29.3 % gzipped, and nothing in a
  reader's memory or views changes. It costs a `null` that means "no link" (a link deleted downstream comes back
  otherwise), a field name and a restricted pattern grammar in the table, a new interface between sphinx-codelinks
  and Sphinx-Needs, and a clash with leaving out defaults once a schema block exists. So a remote link stays a
  stored field. What would reopen it: file size becoming a measured problem for a code-traced project.
- **Git facts implied by sphinx-codelinks' `set_remote_url`.** That setting publishes the traced code's repository
  through a pattern its author chose; the table publishes the source directory's checkout (its `origin` remote and
  its branch), which need not be the same repository. Git facts answer to their own key (`needs_json_origin.git`)
  only.
- **No repository for a configuration that can only change the remote** (an include, an `insteadOf`, a url that is
  not text). No such trigger can move the commit, the branch, the work tree or `repo_path` (measured: git reads
  `core.bare` and `core.worktree` without includes), and no repository would be written for every default
  `actions/checkout` v6 or v7 build and every GitLab runner build from 18.6. Such a configuration gives no remote at
  most (16.9), which for a work tree other than the source directory's is no root (30.3). (Every sparse checkout
  has another trigger, `extensions.worktreeConfig`, which git writes: refusing it would drop every sparse
  checkout too, so `config.worktree` is read instead, 15.8.)
- **A public way to mark a field local to the build** (an `add_field` keyword) instead of sphinx-codelinks' private
  call (rule 26): a public API for a draft format. It may come with the final format 2.
- **Sphinx-Needs reading sphinx-codelinks' `src_trace_local_url_field` by name** (rule 26): a coupling to another
  extension's setting that Sphinx-Needs has nowhere else.
- **Leaving out every `file:`-scheme value instead of a named field** (rule 26): Sphinx-Needs' local links are
  relative paths, not `file:` URLs, so the two tools would leave out different things.
- **Leaving out a reference field's values by their `file:` scheme** (rule 18's gap): ubCode could, Sphinx-Needs
  could not (its local values are relative paths, in a list that can mix them with remote ones), so the two tools
  would write different files for one configuration. Closed where a writer knows which values are local (the URL
  fields as computed fields, or the local link composed on read).
- **Refusing `..` in paths read from files** (a `.git` file's path, `commondir`, `core.worktree`; rule 15): every
  submodule writes one (`gitdir: ../.git/modules/x`). Only the start, which no product hands with a `..`, is tested
  (15.1).
- **Taking git's whole `check-ref-format`** (rule 15.5): only the rules that let a name leave the ref directory are
  taken (an empty, `.` or `..` segment; `\`, `:`, NUL); git's "a segment ending in `.`" is not, since git creates
  such names (`a./b`).
- **Following no link in a loose ref or `packed-refs`** (rule 18): git follows such a link, and a repository tool's
  git directory of links needs it (15.3 reads files through links on purpose).
- **A prefix table in the entry instead of roots** (rules 27 to 31): no hop would change, but a reader that ignores the
  table is silently wrong, and every path keeps the writer's directory layout.
- **`mount:` and `codelinks:` roots, a name for a work tree with no remote, and telling the facts of another work tree**
  (rule 27): a later slice, for sandboxed builds.
- **Recording every path as written, through links** (rule 30): below another work tree's root there is no such path, and
  Sphinx 8.2 and later resolve an included file's path before Sphinx-Needs sees it.
- **A commit in an ambiguous name** (`...@<commit>`, rule 31): the name would change with every commit.
- **Never naming a second checkout of the source directory's repository, whatever its commit** (rule 31): built first,
  and changed. Its warning had no way out, since no change of the project's commits could silence it, and a docs
  directory staged beside the checkout its code is traced from is an ordinary project. The commit decides, as it does
  for every other repository.
