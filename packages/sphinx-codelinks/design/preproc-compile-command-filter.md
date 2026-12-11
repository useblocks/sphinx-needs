# The compile-command filter of the libclang engine

`analyse/preproc/compile_db.py` turns each `compile_commands.json` entry into the arguments of
one libclang parse: `-working-directory=<entry directory>` first, then `filter_args(argv, file)`.
The parse only reads. **No argument passed on may make it write, modify or delete a file, print
on file descriptor 1, or read standard input** (fd 1 and fd 0 are a language server's protocol
channel). What the filter leaves out is a table of data at the top of `compile_db.py`, one
comment per group; this note is that table in one place, for a port to copy row for row.

The writers, printers and stdin readers it closes were measured on libclang 18.1.1 (the
`libclang` wheel this workspace locks), each route passed on through the filter at its
previous revision. `tests/test_preproc_compile_command_filter.py` runs every one of them through
the real engine in a subprocess and asserts nothing written, deleted or printed.

## Rule table

Driver arguments (the entry's own, and the value of an `-Xarch_<arch>`, which the driver reads
as one of its own):

| group | left out | why |
|---|---|---|
| outputs | `-c`, `-o <v>` | an output |
| dependency options | `-M`, `-MM`, `-MD`, `-MMD`, `-MG`, `-MP`, `-MV`, `-MF <v>`, `-MT <v>`, `-MQ <v>`, `-MJ <v>` (and `-MF…`, `-MT…`, `-MQ…`, `-MJ…` joined), `--dependencies`, `--user-dependencies`, `--print-missing-file-dependencies`, `--write-dependencies`, `--write-user-dependencies` | a dependency file or a compilation-database fragment written, or the rule printed on fd 1 |
| configuration file | `--config <v>`, `--config=…` | clang applies every option in the file, unseen by the filter |
| driver writers | `-gen-cdb-fragment-path <v>`, `-diagnostic-log-file <v>` | write a cdb fragment / a diagnostic log |
| driver queries | every `-print-…` and `--print-…` (`--print-file-name <v>`, `--print-prog-name <v>` with their value), `--help`, `--help-hidden`, `-help`, `--version`, `-dumpversion`, `-dumpmachine`, `-mcpu=help`, `-mtune=help` | print on fd 1 (the parse refused); `-mcpu=help`, `-mtune=help` and `-print-supported-cpus` read the translation unit from fd 0 |
| modules family | `-fmodules`, `-fmodules-…`, `-fmodule-…` (`-fmodule-implementation-of <v>`, `-fmodule-feature <v>`, `-fmodules-user-build-path <v>` with their value), `-fcxx-modules`, `-fimplicit-module-maps`, `-fimplicit-modules`, `-fprebuilt-module-path=…`, `-fprebuilt-implicit-modules`, `-fapinotes-modules`, `-fbuild-session-…`, `-fbuiltin-module-map` | a module cache written (in the user's cache directory with no path) and old modules pruned from it; read with textual inclusion instead |
| `-Wp,<values>` | the whole argument, unless every non-empty value is kept by the carrier allowlist below (a value-taking one followed by its value) | each value reaches the compiler |
| `-Xarch_<arch> <v>` | the pair, when `<v>` is left out by the rows above or is itself a pass-through option | the driver reads `<v>` as its own |
| the input, `--` | the entry's own file; `--` and everything after it | |

`-march=help` (refused on x86-64, nothing printed, fd 0 not read) and the `-fno-` forms of the
modules family are kept.

Carriers: `-Xclang <v>` and `-Xpreprocessor <v>` hand `<v>` to the compiler unread. Behind them,
**an allowlist**: `<v>` is kept only when it changes what the parse reads.

| kind | kept carried values |
|---|---|
| alone | `-fms-extensions`, `-fms-compatibility`, `-fdeclspec`, `-fblocks`, `-fchar8_t` and the `-fno-` form of each; `-nobuiltininc` |
| joined value | `-D…`, `-U…`, `-I…`, `-isystem…`, `-iquote…`, `-idirafter…`, `-isysroot…`, `-iprefix…`, `-iwithprefix…`, `-iwithprefixbefore…`, `-include…`, `-imacros…`, `-x…`, `-std=…`, `-fms-compatibility-version=…`, `-fgnuc-version=…` (longest first; not `-include-pch…`, `-isystem-after…`) |
| value in the next pair of the same carrier | `-D`, `-U`, `-I`, `-isystem`, `-iquote`, `-idirafter`, `-isysroot`, `-iprefix`, `-iwithprefix`, `-iwithprefixbefore`, `-internal-isystem`, `-internal-externc-isystem`, `-include`, `-imacros`, `-x`, `-target-feature`, `-resource-dir` |

Reading the pairs:

- a kept value-taking option keeps exactly the next pair of the same carrier, whatever its value;
  with no such pair it is left out;
- any other carried option is left out with its carrier, and with the next pair of the same
  carrier when that holds a word that is no option, or `-` (its value: a file, a plugin, fd 1);
- a carrier with no value, or with `--`, is left out.

The allowlist fails closed: a carried option that changes what is read but is not listed is left
out, and its `#if` arm is read as without it (measured: `-Xclang -undef`,
`-Xclang -fno-signed-char`). Nothing reports it.

Pass-through options other than these carriers (`-Xlinker`, `-mllvm`, `-Xassembler`, ...) keep
their value verbatim: none of their values reached by a parse was measured to write or print.

## Shared fixture

There is no corpus of filter cases shared with ubCode: the rule table above and the unit tests
are the contract. A TOML corpus of `argv` in, arguments out (one case per row of the table), read
by both suites, would let the port be held to it the way the extraction fixtures are.
