# The compile-command filter of the libclang engine

`analyse/preproc/compile_db.py` turns each `compile_commands.json` entry into the arguments of
one libclang parse: `-working-directory=<entry directory>` first, then
`filter_args(argv, file, directory)`; `loader.parse_translation_unit` puts `--no-default-config`
before them all. The parse only reads, and fd 1 and fd 0 are a language server's protocol
channel. What is claimed, and what the tests measure, with libclang 18.1.1 (the `libclang` wheel
this workspace locks), in clang's GNU and clang-cl driver modes:

- **every option this note audits** (the table under [Audit](#audit): every option of clang
  18.1.1's `Options.td` that hands an argument on to another stage or re-reads it as options, the
  driver's immediate queries of `Driver::HandleImmediateArgs`, and its actions), with a writer, a
  printer on fd 1 and a reader of fd 0 behind it at the level it hands to, makes the parse write,
  modify or delete no file, print nothing on fd 1 and leave fd 0 unread
  (`tests/test_preproc_compile_command_audit.py`);
- **every route measured to do so** before (the acceptance rows of
  `tests/test_preproc_compile_command_filter.py`, each red against the filter it replaced) does
  so no more.

Not claimed: an option no row names, another libclang, and a `#include` written in a source or
header file, which is the repository's own text and is read as named (a FIFO or a device included
that way is read, or waited on, as the build would).

This note is the contract a port copies: the tables are data at the top of `compile_db.py` (and
`cc1_options.py`), and every rule that lives in control flow is stated under
[Control flow](#control-flow).

## Driver-level rules

These apply to an entry's own arguments, to the value of `-Xarch_<arch>`, `-Xopenmp-target` and
`-Xopenmp-target=<triple>` (one argument, which the driver reads as one of its own), and to the
values of clang-cl's `/clang:<v>` and `-clang:<v>` (read as one command line of their own).

| group | left out | why |
|---|---|---|
| outputs | `-c`, `-o <v>` | an output |
| dependency options | `-M`, `-MM`, `-MD`, `-MMD`, `-MG`, `-MP`, `-MV`, `-MF <v>`, `-MT <v>`, `-MQ <v>`, `-MJ <v>` (and `-MF…`, `-MT…`, `-MQ…`, `-MJ…` joined, with a non-empty value), `--dependencies`, `--user-dependencies`, `--print-missing-file-dependencies`, `--write-dependencies`, `--write-user-dependencies` | a dependency file or a compilation-database fragment written, or the rule printed on fd 1 |
| configuration | `--config <v>`, `--config=…` naming no directory or a file not read (see [Configuration files](#configuration-files)); `--config-user-dir=…`, `--config-system-dir=…` | clang applies the options of the file (or of a default file in the directory) unseen by the filter |
| driver writers | `-gen-cdb-fragment-path <v>`, `-diagnostic-log-file <v>` | write a cdb fragment (a relative directory lands under the entry's directory) / a diagnostic log |
| precompiled header | `-include-pch <v>` | a binary AST file of the repository the parse would deserialise |
| driver queries | every `-print-…` and `--print-…` (`--print-file-name <v>`, `--print-prog-name <v>` with their value), `--autocomplete=…`, `--help`, `--help-hidden`, `-help`, `--version`, `-dumpversion`, `-dumpmachine`, `-mcpu=help`, `-mtune=help` | the measured ones print on fd 1 and refuse the parse; `-mcpu=help`, `-mtune=help` and `-print-supported-cpus` read the translation unit from fd 0. The prefixes also catch `-print-ivar-layout`, an Objective-C code-generation flag that prints nothing |
| clang-cl printers | `/showIncludes…`, `-showIncludes…`, `/?`, `-?`, `/help`, `/HELP`, `-HELP` | print on fd 1 |
| actions | `-emit-interface-stubs`, `-rewrite-objc`, `-rewrite-legacy-objc` | the driver plans several jobs and creates a temporary file (the parse is refused); `-rewrite-legacy-objc` was measured not to here, and is left out with its sibling |
| modules family | `-fmodules`, `-fmodules-…`, `-fmodule-…` (`-fmodule-implementation-of <v>`, `-fmodule-feature <v>`, `-fmodules-user-build-path <v>` with their value), `-fcxx-modules`, `-fimplicit-module-maps`, `-fimplicit-modules`, `-fprebuilt-module-path=…`, `-fprebuilt-implicit-modules`, `-fapinotes-modules`, `-fbuild-session-…`, `-fbuiltin-module-map` | a module cache written (in the user's cache directory with no path) and old modules pruned from it; read with textual inclusion instead, which can make a macro visible that the modular build hid, or hide one. The `-fmodule-` prefix also catches `-fmodule-header`, `-fmodule-private` and `-fmodule-file-deps` |
| forced reads of no regular file | `-include <v>`, `-imacros <v>`, `--include <v>`, `--imacros <v>`, `/FI <v>`, `-FI <v>` and their joined forms (`-include<v>`, `--include=<v>`, `/FI<v>`), when `<v>` exists and is not a regular file or a directory | standard input (`/dev/stdin`, `/proc/self/fd/0`, `/dev/fd/0`), a FIFO (the parse would block), a device, also through a symbolic link |
| the input, `--` | the entry's own file; `--` and everything after it | |
| in clang-cl mode | an option the GNU driver takes a separate value for and clang-cl does not know, alone: every pass-through option but `-Xclang` and `-mllvm`, `-Xpreprocessor`, `-include`, `-imacros`, `--include`, `--imacros`, `-isystem`, `-iquote`, `-idirafter`, `-isysroot` (kept: `-I`, `-x`, `/FI`, `-FI`) | clang-cl ignores it and reads the argument after it as one of its own options, which then goes through these rules |

`-march=help` (refused on x86-64, nothing printed, fd 0 not read), `--no-default-config` and the
`-fno-` forms of the modules family are kept. A forced read is looked up as the parse looks it up:
an absolute value as it is; a relative one against the entry's directory, then each directory an
`-I`, `-iquote`, `-isystem` or `-idirafter` of the entry names (joined or separate, bare, carried
or in a `-Wp,` list), the first that exists deciding; a missing one is kept (the parse reports
it).

### Driver values

- `-Xarch_<arch> <v>`, `-Xopenmp-target <v>`, `-Xopenmp-target=<t> <v>`: `<v>` is one argument.
  It is left out with its option when the rules above leave it out (even one that takes a value:
  the argument after the pair is not its value, and is read on its own: `-Xarch_host -MF -DX`
  keeps `-DX`), when it hands an argument on itself, or when it is a forced read of no regular
  file; a `-Wp,` value keeps what the splitter keeps. Else the pair is kept.
- `/clang:<v>`, `-clang:<v>` (in either mode; only clang-cl reads them): the values, in order, are
  filtered as one GNU command line and each kept one is passed on as `/clang:<kept>`, after the
  entry's other arguments, where clang-cl puts them.
- The driver mode is the last `--driver-mode=` of the arguments; libclang is never told the
  compiler's name, so a `clang-cl` name alone does not put the parse in clang-cl mode.

## Carriers

`-Xclang <v>`, `-Xclang=<v>` (an alias, written as the pair before anything else is read) and
`-Xpreprocessor <v>` hand `<v>` to the compiler (cc1) unread, and a `-Wp,<v1>,<v2>,…` hands it
each value. Behind them **an allowlist**: a value is kept only when it changes what the parse
reads.

| kind | kept carried values |
|---|---|
| alone | `-fms-extensions`, `-fms-compatibility`, `-fdeclspec`, `-fblocks`, `-fchar8_t` and the `-fno-` form of each; `-fopenmp`, `-undef`, `-fno-signed-char`, `-fsigned-wchar`, `-fno-signed-wchar`, `-fdeprecated-macro`, `-fno-deprecated-macro`, `-ffreestanding`, `-fgnu89-inline`, `-fno-rtti`, `-fexceptions`, `-fcxx-exceptions`, `-nostdsysteminc`, `-nostdinc++`, `-nobuiltininc` |
| joined value (non-empty) | `-D…`, `-U…`, `-I…`, `-isystem…`, `-iquote…`, `-idirafter…`, `-isysroot…`, `-iprefix…`, `-iwithprefix…`, `-iwithprefixbefore…`, `-include…`, `-imacros…`, `-x…`, `-std=…`, `-fms-compatibility-version=…`, `-fgnuc-version=…`, `-fopenmp-version=…`, `-fwchar-type=…`; never `-include-pch…` or `-isystem-after…` |
| value in the next pair of the same carrier | `-D`, `-U`, `-I`, `-isystem`, `-iquote`, `-idirafter`, `-isysroot`, `-iprefix`, `-iwithprefix`, `-iwithprefixbefore`, `-internal-isystem`, `-internal-externc-isystem`, `-include`, `-imacros`, `-x`, `-target-cpu`, `-target-feature`, `-resource-dir` |

`-fsigned-char`, `-frtti`, `-fno-exceptions` and `-fno-cxx-exceptions` are not cc1 options: a
compile given one behind `-Xclang` is refused, and so is the parse, so they are left out.

Reading the pairs (`_carry`):

- a carrier with no value, or with `--`, is left out;
- a kept option that takes a value keeps exactly the next pair of the same carrier: without such a
  pair it is left out; with `--` in it, or a forced read of no regular file, it is left out with
  that pair (`-Xclang -D -Xclang --` → nothing);
- any other option is left out with its carrier, and with the next pair of the same carrier when
  it takes a value, whatever that value looks like (`-Xclang -plugin-arg-p -Xclang -DX` defines
  nothing, as the compile does; `-Xclang -mllvm -Xclang -x86-asm-syntax=intel` passes nothing on).
  The options that take a value are `CC1_TAKES_A_VALUE` in `cc1_options.py` and every
  `-plugin-arg-<name>`; that set is derived from clang 18.1.1's `Options.td` (every `Separate` and
  `JoinedOrSeparate` name kept when `clang -cc1` given it last says its value "is missing").

The `-Wp,` splitter (`_wp_split`): a list whose first non-empty value is `-MD` or `-MMD` is the
driver's dependency request, which discards the other values (measured: `-Wp,-MD,dep.d,-DX` does
not define `X`), and is left out whole, as are `-Wp,` alone and a list with no non-empty value.
Otherwise each non-empty value is read as a carried one: kept with its value where it takes one,
else left out with the value it takes (`-MF,f`, `-MT,t`, `-MQ,t`, `-MD,f`, `-MMD,f`, a
`CC1_TAKES_A_VALUE` option). All kept: the argument as written; some: a `-Wp,` of the kept
values, in order (`-Wp,-DX,-MF,dep.d` → `-Wp,-DX`); none: left out.

The allowlist fails closed: a carried option that changes what is read but is not listed is
left out, and its `#if` arm is read as without it. Nothing reports it.

## Configuration files

`--config=<v>` and `--config <v>` (the separate form only in the GNU mode: clang-cl does not
know it) found at an option's place on the command line (not as a pass-through option's value,
not behind `/clang:`, which clang-cl does not honour there) name a configuration file. Read as
clang 18.1.1 reads it (`config_file.py`, whose docstring states the grammar):

- only a `<v>` with a directory separator; relative, against the entry's directory (clang takes
  its working directory, which is the entry's when a build runs it). A bare name is left out;
- a UTF-16 file with a byte order mark is decoded, a UTF-8 mark is skipped;
- whitespace between lines is skipped, and a line starting with `#` is a comment; `\` before
  a line end joins the next line; each line is split as `TokenizeGNUCommandLine` splits it
  (backslash escapes, `"` and `'` quotes, an unterminated quote ending the word);
- `<CFGDIR>` becomes the file's directory (`ExpandBasePaths`: path-append semantics);
- `@<f>` (relative: against the file's directory) and `--config=<path>` (always appended to the
  file's directory, an absolute one included, as clang 18 does) are read in place, recursively;
  a nested `--config=<name>` without a directory, a missing nested file and a file nested in
  itself make the configuration file one clang would not read;
- a file (nested or not) that is not a regular file, over 1 MiB, nested deeper than 16, or
  more than 100 000 words, or not UTF-8, is not read.

A file not read is left out, where clang would refuse the compile. Each file read is a command
line of its own (clang parses each on its own: a carrier at its end takes nothing from the
command line), without `-working-directory` (the engine's, after it, decides) and
`--driver-mode=` (clang reads the mode from the command line only), filtered with the command
line's driver mode and with `--config` left out inside it (clang 18 ignores a separate
`--config` in a file; a joined one is the nested inclusion above). The kept options of every file,
in the command line's order, come before the command line's own, as clang puts them (measured:
`--config=a.cfg -UX` with `-DX=1` in the file leaves `X` undefined, `-DX --config=a.cfg` with
`-UX` in it defines `X`); their `/clang:` values come before the command line's. The forced reads
of either are looked up through the include folders of both.

## Control flow

`filter_args`, in order:

1. Every argument before the first that starts with `-` is left out (the compiler, a launcher,
   an `@file`, and clang-cl `/…` options written first).
2. Each `-Xclang=<v>` becomes `-Xclang <v>`, except as the value of a pass-through option.
3. Then, argument by argument, the first that applies:
   1. `--` ends the options: it and everything after it are left out.
   2. `/clang:<v>`, `-clang:<v>`: `<v>` is put aside (see *Driver values*).
   3. In clang-cl mode, an option clang-cl ignores (the last row of the driver table) is left out
      alone.
   4. `--config` naming a file by a path: read (see [Configuration files](#configuration-files)).
   5. `-Xclang`, `-Xpreprocessor`: the pair rules above.
   6. Another pass-through option (`passes_next_argument`: `-Xlinker`, `-mllvm`, `-Xassembler`,
      `-Xanalyzer`, `-Xcuda-*`, `-z`, `-Xoffload-linker*`, `-Xarch_<arch>`, `-Xopenmp-target*`):
      at the end, with no value, it is passed on alone; with a `--` value both are left out;
      `-Xarch_`/`-Xopenmp-target` values follow *Driver values*; any other value is kept
      verbatim.
   7. The drop rules, in this order: with a value (`-o`, `-MF`, `--config`, …: two arguments),
      exact or by prefix (one), joined `-MF…`/`-MT…`/`-MQ…`/`-MJ…` with a non-empty value, then the
      input: a word not starting with `-` whose file name is the entry's file's (`other/a.c`
      too).
   8. `-Wp,…`: the splitter.
   9. A joined forced read of no regular file; a separate one with its value.
   10. `-I`, `-include`, `-isystem`, `-iquote`, `-idirafter`, `-isysroot`, `-x`
      (`_KEEP_WITH_VALUE`): the separate value is kept verbatim, never taken for the input; a
      `--` value is joined to its option (`-I--`), which the driver reads the same.
   11. Anything else is kept.
4. The configuration files' kept options are put first; the kept `/clang:` values follow
   everything, filtered as one GNU command line.

Known edges, unchanged: an option that takes a separate value and is not in `_KEEP_WITH_VALUE`
(`-imacros`, `-D`, `-iprefix`, …) whose value has the input's file name loses that value as the
input, and the option is left dangling; a pass-through option at the end is passed on alone; in
both cases the source libclang appends becomes its value, as a compile given the same words would
read them.

`--no-default-config` is put first in every parse by `loader.parse_translation_unit`: the
pinned libclang was measured to read no default configuration file from the working directory,
the entry's directory, the user's and the system's configuration directories or its own; this
keeps it so for one built with configuration directories, and it changes nothing measured.

## Audit

Every option of clang 18.1.1 that hands an argument on to another stage or re-reads it as
options, in each driver mode where the driver knows it or reads its value: each with a writer
(`-MD -MF <abs>` at the driver, `-dependency-dot <abs>` at cc1), a printer (`-M`,
`-dependency-dot -`) and a reader of fd 0 (`-mcpu=help`, `-include /dev/stdin`) behind it, at the
level its value goes to (clang-cl's own options as `/clang:…`). A ruled row is run through the
filter; an **inert** row is run WITHOUT it, so it is the parse itself that does nothing, and the
control test shows each trigger acting when given unfiltered at its level. In clang-cl mode the
GNU driver's pass-through options are unknown, so their value is read as an option
(`ignored by clang-cl`); `-Xflang` in the GNU mode and the `-Xmicrosoft-…` options in clang-cl
mode are unknown the same way, and the filter already reads the argument after them on its own
(`bare-option rules`). `test_the_design_note_lists_every_audited_option` holds this table and the
test's to the same names.

| option | mode | ruling |
|---|---|---|
| `-Xclang` | gnu | carrier allowlist |
| `-Xclang=` | gnu | carrier allowlist (alias) |
| `-Xpreprocessor` | gnu | carrier allowlist |
| `-Wp,` | gnu | -Wp, splitter (carrier allowlist) |
| `-Xarch_host` | gnu | driver-value rules |
| `-Xarch_device` | gnu | driver-value rules |
| `-Xopenmp-target` | gnu | driver-value rules |
| `-Xopenmp-target=<triple>` | gnu | driver-value rules |
| `/clang:` | gnu | clang-cl pass-through rules |
| `--config=` | gnu | read in its place, filtered |
| `--config` | gnu | read in its place, filtered |
| `--config-user-dir=` | gnu | dropped (--config-user-dir= prefix) |
| `--config-system-dir=` | gnu | dropped (--config-system-dir= prefix) |
| `-Xanalyzer` | gnu | inert |
| `-Xassembler` | gnu | inert |
| `-Wa,` | gnu | inert |
| `-Xlinker` | gnu | inert |
| `--for-linker` | gnu | inert |
| `--for-linker=` | gnu | inert |
| `-Wl,` | gnu | inert |
| `-z` | gnu | inert |
| `-Xoffload-linker` | gnu | inert |
| `-Xoffload-linker-<triple>` | gnu | inert |
| `-Xcuda-fatbinary` | gnu | inert |
| `-Xcuda-ptxas` | gnu | inert |
| `-Xflang` | gnu | bare-option rules (unknown here) |
| `-mllvm` | gnu | inert |
| `-mllvm=` | gnu | inert |
| `-mmlir` | gnu | inert |
| `-Xmicrosoft-windows-sdk-root` | gnu | inert |
| `-Xflang` | cl | inert |
| `-mmlir` | cl | inert |
| `-Xpreprocessor` | cl | ignored by clang-cl: left out alone |
| `-Wp,` | cl | inert |
| `-Xarch_host` | cl | ignored by clang-cl: left out alone |
| `-Xopenmp-target` | cl | ignored by clang-cl: left out alone |
| `-Xanalyzer` | cl | ignored by clang-cl: left out alone |
| `-Xassembler` | cl | ignored by clang-cl: left out alone |
| `-Xlinker` | cl | ignored by clang-cl: left out alone |
| `-z` | cl | ignored by clang-cl: left out alone |
| `-Xoffload-linker` | cl | ignored by clang-cl: left out alone |
| `-Xcuda-ptxas` | cl | ignored by clang-cl: left out alone |
| `-Xclang` | cl | carrier allowlist |
| `-Xclang=` | cl | carrier allowlist (alias) |
| `/clang:` | cl | clang-cl pass-through rules |
| `-clang:` | cl | clang-cl pass-through rules |
| `-mllvm` | cl | inert |
| `-mllvm=` | cl | inert |
| `/link` | cl | inert |
| `--config=` | cl | read in its place, filtered |
| `--config` | cl | ignored by clang-cl: dropped with its value |
| `--config-user-dir=` | cl | dropped (--config-user-dir= prefix) |
| `--config-system-dir=` | cl | dropped (--config-system-dir= prefix) |
| `-Xmicrosoft-windows-sdk-root` | cl | bare-option rules (unknown here) |

| option | mode | ruling |
|---|---|---|
| `-dumpmachine` | gnu | dropped (exact) |
| `-dumpversion` | gnu | dropped (exact) |
| `--print-diagnostic-categories` | gnu | dropped (--print- prefix) |
| `-help` | gnu | dropped (exact) |
| `--help` | gnu | dropped (exact) |
| `--help-hidden` | gnu | dropped (exact) |
| `--version` | gnu | dropped (exact) |
| `-v` | gnu | inert (standard error only) |
| `-###` | gnu | inert (standard error only; the parse is refused) |
| `-print-supported-cpus` | gnu | dropped (-print- prefix) |
| `-print-supported-extensions` | gnu | dropped (-print- prefix) |
| `-print-resource-dir` | gnu | dropped (-print- prefix) |
| `-print-search-dirs` | gnu | dropped (-print- prefix) |
| `-print-runtime-dir` | gnu | dropped (-print- prefix) |
| `-print-diagnostic-options` | gnu | dropped (-print- prefix) |
| `-print-file-name=libc.so` | gnu | dropped (-print- prefix) |
| `-print-prog-name=ld` | gnu | dropped (-print- prefix) |
| `--autocomplete=-fsyn` | gnu | dropped (--autocomplete= prefix) |
| `-print-libgcc-file-name` | gnu | dropped (-print- prefix) |
| `-print-multi-lib` | gnu | dropped (-print- prefix) |
| `-print-multi-flags-experimental` | gnu | dropped (-print- prefix) |
| `-print-multi-directory` | gnu | dropped (-print- prefix) |
| `-print-target-triple` | gnu | dropped (-print- prefix) |
| `-print-effective-triple` | gnu | dropped (-print- prefix) |
| `-print-targets` | gnu | dropped (-print- prefix) |
| `-mcpu=help` | gnu | dropped (exact) |
| `-mtune=help` | gnu | dropped (exact) |
| `/?` | cl | dropped (exact) |
| `-?` | cl | dropped (exact) |
| `/help` | cl | dropped (exact) |
| `/HELP` | cl | dropped (exact) |
| `/showIncludes` | cl | dropped (/showIncludes prefix) |
| `/showIncludes:user` | cl | dropped (/showIncludes prefix) |
| `-showIncludes` | cl | dropped (-showIncludes prefix) |
| `/d1reportAllClassLayout` | cl | inert (an -Xclang -fdump-record-layouts) |
| `-E` | gnu | inert |
| `-S` | gnu | inert |
| `-emit-llvm` | gnu | inert |
| `-emit-ast` | gnu | inert |
| `-emit-interface-stubs` | gnu | dropped (exact) |
| `-emit-merged-ifs` | gnu | inert |
| `-extract-api` | gnu | inert |
| `-fdriver-only` | gnu | inert |
| `-fsyntax-only` | gnu | inert |
| `-verify-pch` | gnu | inert |
| `-module-file-info` | gnu | inert |
| `-rewrite-objc` | gnu | dropped (exact) |
| `-rewrite-legacy-objc` | gnu | dropped (exact) |
| `--precompile` | gnu | inert |
| `--analyze` | gnu | inert |
| `-` | gnu | inert |
| `/dev/stdin` | gnu | inert |
| `-` | cl | inert |
| `/dev/stdin` | cl | inert |

## Shared fixture

There is no corpus of filter cases shared with ubCode: this note and the unit tests are the
contract. A TOML corpus of `argv` in, arguments out (one case per row), read by both suites, would
let the port be held to it the way the extraction fixtures are.
