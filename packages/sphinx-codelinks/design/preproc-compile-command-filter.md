# The compile-command filter of the libclang engine

`analyse/preproc/compile_db.py` turns each `compile_commands.json` entry into the arguments of
one libclang parse: `-working-directory=<entry directory>` first, then
`filter_args(argv, file, directory)`; `loader.parse_translation_unit` puts `--no-default-config`
before them all. The parse only reads, and fd 1 and fd 0 are a language server's protocol
channel. Measured with libclang 18.1.1 (the `libclang` wheel this workspace locks), in the driver
modes the filter models: `gcc`, `g++` and `cpp` (the GNU mode) and `cl` (clang-cl). Any other
`--driver-mode=` (`dxc`, `flang`, an unknown value) is left out, and that entry is read in the GNU
mode. What is claimed comes in three levels.

1. **Guaranteed**, for every option this note audits (the table under [Audit](#audit): every
   option of clang 18.1.1's `Options.td` that hands an argument on to another stage or re-reads it
   as options, the driver's immediate queries of `Driver::HandleImmediateArgs`, and its actions)
   and every route measured before (the acceptance rows of
   `tests/test_preproc_compile_command_filter.py` and the reviewed routes of
   `tests/test_preproc_compile_command_audit.py`, each red against the filter it replaced), in the
   modelled modes: with a writer and a printer on fd 1 behind it at the level it hands to, the
   parse writes, modifies or deletes no file and prints nothing on fd 1.
2. **Hardening, not a guarantee**, on POSIX only: the parse does not read standard input or wait on
   a pipe for an option of the entry. The path rules G1 and G2 (below) leave out an option that
   names one; they cannot make it a guarantee, because a source file or a header can `#include`
   such a path itself. On Windows they do not apply (see [Path rules](#path-rules)).
3. **Out**: anything the source text asks for. A `#include` written in a source or header file is
   the repository's own text and is read as named (a FIFO or a device included that way is read,
   or waited on, as the build would). Also out: an option no row names, another libclang, and the
   driver modes the filter does not model.

This note is the contract a port copies: the tables are data at the top of `compile_db.py`,
`cc1_options.py` and `driver_options.py`, and every rule that lives in control flow is stated
under [Control flow](#control-flow).

## One dispatch

Every word read as an option is read by one function, `_filter`, whatever led to it being read
so: the command line, a configuration file, the value clang-cl reads after an option it ignores,
the values of `/clang:`. The one value of `-Xarch_<arch>` and `-Xopenmp-target` is one word, read by
`_driver_value` with the same tables (see *Driver values*): left out when it hands an argument on
(a carrier among them), when the drop rules leave it out, or when it is a `--driver-mode=`; a
`-Wp,` value goes through the splitter; else it is kept with its option. A carrier is
recognised in one place, `_carrier_at` (`-Xclang <v>`, `-Xclang=<v>`, `-Xpreprocessor <v>`), so a
carrier behind any pass-through option (`-Xlinker -Xclang -Xclang <writer>` in clang-cl mode,
`-mllvm -Xclang=<writer>`) is read as the same carrier, and goes through the same allowlist.
`test_a_carrier_behind_any_pass_through_option_writes_and_prints_nothing` runs every pass-through
option, in every carrier spelling (`-Xclang v`, `-Xclang=v`, `-Xpreprocessor`, `-Wp,`, and
`/clang:` and `-clang:`, joined and as a pair), in both modes, with a writer and a printer on fd 1;
`test_a_carrier_behind_any_option_clang_cl_ignores_writes_and_prints_nothing` does the same behind
each of the 132 options clang-cl ignores.

## Driver mode

clang reads the mode from the command line only: the last `--driver-mode=` among ALL its words,
whatever option precedes it (`Driver::getDriverMode` scans every word, so the value of
`-Xlinker` or `-mllvm` sets it too), and from no configuration file; the program name is libclang's own. Of the values clang 18 accepts
(`gcc`, `g++`, `cpp`, `cl`, `flang`, `dxc`; any other refuses the compile), the filter models
`gcc`, `g++`, `cpp` and `cl`. It takes the last `--driver-mode=` word of the entry: a modelled one
is the mode, any other gives the GNU mode. Every `--driver-mode=` word is then left out wherever it
is (with the option whose value it is), and a mode other than `gcc` is put first again, so the
parse runs in exactly the mode the filter read the entry in. Nothing else sets the mode
(`Driver::getDriverMode` reads only `--driver-mode=` and the program name).

## Units and seams

clang reads each of these as a command line of its own, a **unit**: the entry's command line, each
configuration file (with the `@` files and nested `--config=` files read inside it, in their place)
and the `/clang:` values. An option still waiting for its separate value at the end of a unit is
left out: clang refuses that compile ("argument to '-D' is missing") rather than give it the next
unit's first word. Measured with clang 18 at each seam:

| seam | clang 18 | filter |
|---|---|---|
| an `@file` inside a configuration file | read in place: a trailing `-D` takes the configuration file's next word | the same (`at-file-seam`) |
| a nested `--config=` | read in place: the same | the same (`nested-config-seam`) |
| the end of one configuration file, before the next | a trailing option is an error | left out |
| the end of a configuration file, before the command line | a trailing option is an error | left out |
| the end of the command line | libclang appends the source after it: the trailing option would take it | left out |
| the end of the `/clang:` values | each is one driver argument; a trailing option is an error | left out |

## Driver-level rules

These apply to every unit, to the value of `-Xarch_<arch>`, `-Xopenmp-target` and
`-Xopenmp-target=<triple>` (one argument, which the driver reads as one of its own), and to the
values of clang-cl's `/clang:<v>` and `-clang:<v>`.

| group | left out | why |
|---|---|---|
| outputs | `-c`, `-o <v>` | an output |
| dependency options | `-M`, `-MM`, `-MD`, `-MMD`, `-MG`, `-MP`, `-MV`, `-MF <v>`, `-MT <v>`, `-MQ <v>`, `-MJ <v>` (and `-MF…`, `-MT…`, `-MQ…`, `-MJ…` joined, with a non-empty value), `--dependencies`, `--user-dependencies`, `--print-missing-file-dependencies`, `--write-dependencies`, `--write-user-dependencies` | a dependency file or a compilation-database fragment written, or the rule printed on fd 1 |
| configuration | `--config <v>`, `--config=…` naming no directory or a file not read (see [Configuration files](#configuration-files)); `--config-user-dir=…`, `--config-system-dir=…` | clang applies the options of the file (or of a default file in the directory) unseen by the filter |
| working directory (G0) | `-working-directory <v>`, `-working-directory=…` of the entry | the engine sets its own; another would move where every relative path, a writer's included, lands |
| driver mode | every `--driver-mode=…` (see [Driver mode](#driver-mode)) | the modelled mode is put first again |
| driver writers | `-gen-cdb-fragment-path <v>`, `-diagnostic-log-file <v>` | write a cdb fragment (a relative directory lands under the entry's directory) / a diagnostic log |
| precompiled header | `-include-pch <v>` | a binary AST file of the repository the parse would deserialise |
| driver queries | every `-print-…` and `--print-…` (`--print-file-name <v>`, `--print-prog-name <v>` with their value), `--autocomplete=…`, `--help`, `--help-hidden`, `-help`, `--version`, `-dumpversion`, `-dumpmachine`, `-mcpu=help`, `-mtune=help` | the measured ones print on fd 1 and refuse the parse; `-mcpu=help`, `-mtune=help` and `-print-supported-cpus` read the translation unit from fd 0. The prefixes also catch `-print-ivar-layout`, an Objective-C code-generation flag that prints nothing |
| clang-cl printers | `/showIncludes…`, `-showIncludes…`, `/?`, `-?`, `/help`, `/HELP`, `-HELP` | print on fd 1 |
| actions | `-emit-interface-stubs`, `-rewrite-objc`, `-rewrite-legacy-objc` | the driver plans several jobs and creates a temporary file (the parse is refused); `-rewrite-legacy-objc` was measured not to here, and is left out with its sibling |
| modules family | `-fmodules`, `-fmodules-…`, `-fmodule-…` (`-fmodule-implementation-of <v>`, `-fmodule-feature <v>`, `-fmodules-user-build-path <v>` with their value), `-fcxx-modules`, `-fimplicit-module-maps`, `-fimplicit-modules`, `-fprebuilt-module-path=…`, `-fprebuilt-implicit-modules`, `-fapinotes-modules`, `-fbuild-session-…`, `-fbuiltin-module-map` | a module cache written (in the user's cache directory with no path) and old modules pruned from it; read with textual inclusion instead, which can make a macro visible that the modular build hid, or hide one. The `-fmodule-` prefix also catches `-fmodule-header`, `-fmodule-private` and `-fmodule-file-deps` |
| the input, `--` | the entry's own file; `--` and everything after it in the unit | |
| a trailing option | an option waiting for its separate value at the end of a unit | see [Units and seams](#units-and-seams) |
| in clang-cl mode | an option the GNU driver takes a separate value for and clang-cl does not know, alone: every pass-through option but `-Xclang` and `-mllvm`, `-Xpreprocessor`, `-include`, `-imacros`, `--include`, `--imacros`, `-isystem`, `-iquote`, `-idirafter`, `-isysroot`, and the 132 others of `CL_IGNORES` (kept: `-I`, `-x`, `/FI`, `-FI`) | clang-cl ignores it and reads the argument after it as one of its own options, which goes through the one dispatch |

`-march=help` (refused on x86-64, nothing printed, fd 0 not read), `--no-default-config` and the
`-fno-` forms of the modules family are kept.

**Separate values** (`driver_options.py`, generated): an option of the driver that takes the
argument after it as its value takes it, and that argument is never read as an option. The sets are
derived, not written: for every `Separate` and `JoinedOrSeparate` name of clang 18.1.1's
`Options.td`, `clang -### -c x.c <name>` (with `--driver-mode=cl` for clang-cl) was run, and a name
is kept in `GNU_TAKES_A_VALUE` (163 names) or `CL_TAKES_A_VALUE` (67) when the driver reports its
value missing; `CL_IGNORES` holds the 132 GNU ones clang-cl reports as unknown. A `--` or a
`--driver-mode=` value is left out with its option, whichever table the option is in: a
pass-through option, a driver option of these sets, or one of `_KEEP_WITH_VALUE` (`-I
--driver-mode=cl` leaves both words out; `-I --` is joined, `-I--`).

**Input-valued options** (`_INPUT_VALUED`, clang-cl mode): `/Tp <v>`, `/Tc <v>`, `-Tp <v>`,
`-Tc <v>` and their joined forms take an input file of the language they name; measured, they are
the only options of either mode whose value clang 18's driver reads as an input. When `<v>` is the
entry's own file (as the input rule matches it), the pair becomes `/TP` (`/TC`), the language for
every input, in its place: libclang appends the source itself, so the pair would make the source a
second input and the parse refused, and `/TP` is the same for an entry whose one input is its source,
wherever later arguments (the resource directory, a target) put it. A `<v>` naming another file
stays with its option.

### Driver values

- `-Xarch_<arch> <v>`, `-Xopenmp-target <v>`, `-Xopenmp-target=<t> <v>`: `<v>` is one argument.
  It is left out with its option when the rules above leave it out (even one that takes a value:
  the argument after the pair is not its value, and is read on its own: `-Xarch_host -MF -DX`
  keeps `-DX`), or when it hands an argument on itself; a `-Wp,` value keeps what the splitter
  keeps. Else the pair is kept.
- `/clang:<v>`, `-clang:<v>` are collected in the GNU mode too (only clang-cl reads them, and the
  GNU driver takes them for inputs; collecting them in both modes keeps one rule): the values, in order, are
  one unit, filtered as a GNU command line, and each kept one is passed on as `/clang:<kept>`,
  after the entry's other arguments, where clang-cl puts them.

## Path rules

Three rules over what the parse is given, whatever the option. They are stated without knowing the
option, so a new option, a carrier or a joined spelling cannot route round them.

- **G0**: the entry's own `-working-directory` (separate or joined) is left out; the engine's comes
  first, and is the only one.
G1 and G2 apply on POSIX only (`PATH_RULES = os.name == "posix"`, one module-level switch). On
Windows every folder holds the reserved device names (`con`, `aux`, `nul`, `prn`, `com1`, …), so a
suffix of an ordinary word (`-Ithird_party/silicon` ends in `con`) would name the console, and the
null device has no identity to compare; keeping standard input unread is hardening, not a guarantee,
so it is not attempted there. G0 and every rule of level 1 apply everywhere.

- **G1**: for every kept argument, its candidate path values are every suffix of the word (the word
  itself, the part after its first `=`, the part from a path separator, the part after the option's
  letters: `-Iinc`), each taken against the entry's directory when relative. If a candidate names an
  existing path that is neither a regular file nor a directory, symbolic links followed (standard
  input, `/proc/self/fd/0`, a FIFO, a device), the argument is left out with the group it stands in
  (an option and its separate value, a carried pair). The null device is exempt and kept
  (`--sysroot=/dev/null`, `-isysroot /dev/null`, `-include /dev/null`: it reads as empty): it is
  identified by its `(st_dev, st_ino)`, those of `os.devnull` taken once when the module is
  imported, so a link to it is exempt and another character device (`/dev/zero`) is not.
- **G2**: a forced read (`-include`, `-imacros`, `--include`, `--imacros`, `/FI`, `-FI`, separate,
  joined, carried or in a `-Wp,` list) whose value N is relative is left out with its group when any
  directory D, the entry's directory or one a candidate of any kept argument names, has a D/N that
  exists and is special in G1's sense (`-include stdin` with `-I/dev`).

**Options whose value is text, never a path** (`_TEXT_VALUED_SEPARATE`, `_TEXT_VALUED_JOINED` and, in
clang-cl mode only, `_CL_TEXT_VALUED_SEPARATE`, `_CL_TEXT_VALUED_JOINED`): G1 and G2's directory scan do not
look at the value of an option that only defines or undefines a macro, since the parse never opens it, and
a project that defines a device name (`-DTTY=/dev/tty`) keeps its macro.

| option | spellings |
|---|---|
| define a macro | `-D<v>`, `-D <v>`, `--define-macro=<v>`, `--define-macro <v>`; clang-cl `/D<v>`, `/D <v>` |
| undefine a macro | `-U<v>`, `-U <v>`, `--undefine-macro=<v>`, `--undefine-macro <v>`; clang-cl `/U<v>`, `/U <v>` |

The same spellings are exempt behind a carrier (`-Xclang -D -Xclang X=/dev/tty`, `-Xclang -DX=/dev/tty`), in
a `-Wp,` list (`-Wp,-DX=/dev/tty`) and in a `/clang:` value (`/clang:-DX=/dev/tty`). Considered and left
out: the prefix maps (`-ffile-prefix-map=`, `-fmacro-prefix-map=`, `-fdebug-prefix-map=`,
`-fcoverage-prefix-map=`) and `-fdebug-compilation-dir=`, `-fcoverage-compilation-dir=`, whose values are
also never opened but name directories or `<old>=<new>` prefixes, which G1 keeps (a directory is not
special, and no suffix of `<old>=<new>` is `<old>`); `-mllvm`, `-Xlinker` and `-Wa,` values, handed on to
another tool: they stay under G1, since a tool given one may open it, and no build naming a device in one
is known.

**What "every suffix" costs.** A kept word is left out by accident only when one of its suffixes names an
existing special file: an absolute device path inside the word (`/dev/…`, `/proc/…/fd/…`) or a relative
name that resolves to a FIFO, socket or device under the entry's directory. The text-valued options above
are the measured case of the first; any other word that ends in such a path is left out, and the
`#if` arm it selects is read as without it.

Each `stat` is memoised for one read of a database (`_kind`, and the candidates of a word per
directory, `_word_paths`), since most arguments repeat across its entries: `load_entries` clears
both (`clear_path_checks`) each time it reads a database, so a long-lived process sees a FIFO
made since its last read.

**Not covered** (hardening, level 2): a directory the driver derives from two options
(`-iprefix /` with `-iwithprefix dev` makes `/dev` an include directory; `--sysroot` with a
suffix, `--sysroot=/` with `-isystem =dev`), the default system directories, and what headers include.

## Carriers

`-Xclang <v>`, `-Xclang=<v>` (an alias of the pair, recognised where the carrier is: [One dispatch](#one-dispatch)) and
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
  pair it is left out; with `--` in it, it is left out with that pair (`-Xclang -D -Xclang --` → nothing);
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
know it) found at an option's place on the command line (not as an option's value, not behind
`/clang:`, which clang-cl does not honour there) name a configuration file. Read as clang 18.1.1
reads it (`config_file.py`, whose docstring states the grammar):

- only a `<v>` with a directory separator; relative, against the entry's directory (clang takes
  its working directory, which is the entry's when a build runs it). A bare name is left out;
- a UTF-16 file with a byte order mark is decoded, a UTF-8 mark is skipped; any other file is
  decoded as UTF-8 with `surrogateescape`, so a byte that is not UTF-8 (a Latin-1 comment) is kept
  as it is and handed to libclang as the same byte: the file is not dropped (`cfg-binary`);
- whitespace between lines is skipped, and a line starting with `#` is a comment; `\` before
  a line end joins the next line; each line is split as `TokenizeGNUCommandLine` splits it
  (backslash escapes, `"` and `'` quotes, an unterminated quote ending the word);
- `<CFGDIR>` becomes the file's directory (`ExpandBasePaths`: path-append semantics);
- `@<f>` (relative: against the file's directory) and `--config=<path>` (always appended to the
  file's directory, an absolute one included, as clang 18 does) are read in place, recursively;
  a nested `--config=<name>` without a directory, a missing nested file and a file nested in
  itself make the configuration file one clang would not read;
- a file (nested or not) that is not a regular file, over 1 MiB or nested deeper than 16 is not
  read.

**One budget per entry** (`Budget`): every file read for the entry, nested or not, counts toward
`MAX_FILES` (256), and every word, `@` and `--config=` words included, toward `MAX_WORDS`
(100 000). The budget is not refunded: when a cap is passed, the configuration file named on the
command line that was being read is left out whole (its nested files included, not a prefix of
it), and so is every later configuration file of the entry; those read before are kept. So a fan of
30 files each naming the next 30 levels down returns at once rather than reading 30⁶ files. The
words of a file are cached for the process per (path, `st_mtime_ns`, size), so a configuration file
shared by every entry is read once, and an edited one is read again.

A file not read is left out, where clang would refuse the compile. Each file read is a unit (see
[Units and seams](#units-and-seams)): an option waiting for its value at its end is left out,
since clang does not give it the next file's or the command line's first word. It is filtered with
the command line's driver mode, through the one dispatch, with `-working-directory` (G0),
`--driver-mode=` (clang reads the mode from the command line only) and `--config` left out inside
it (clang 18 ignores a separate `--config` in a file; a joined one is the nested inclusion above).
The kept options of every file, in the command line's order, come before the command line's own,
as clang puts them (measured: `--config=a.cfg -UX` with `-DX=1` in the file leaves `X` undefined,
`-DX --config=a.cfg` with `-UX` in it defines `X`); their `/clang:` values come before the command
line's. The path rules see the kept options of both.

## Control flow

`filter_args`, in order:

1. Every argument before the first that starts with `-` is left out (the compiler, a launcher,
   an `@file`, and clang-cl `/…` options written first).
2. The driver mode is read (see [Driver mode](#driver-mode)).
3. The command line is one unit for `_filter`, which collects the configuration files and the
   `/clang:` values; each configuration file read is a unit; the `/clang:` values (the files'
   first) are a unit, filtered in the GNU mode. In `_filter`, argument by argument, the first that
   applies:
   1. `--` ends the unit: it and everything after it are left out.
   2. `--driver-mode=…`: left out.
   3. `/clang:<v>`, `-clang:<v>`: `<v>` is put aside (see *Driver values*).
   4. In clang-cl mode, an option clang-cl ignores (the last row of the driver table) is left out
      alone.
   5. `--config` naming a file by a path, on the command line: put aside to be read.
   6. A carrier (`_carrier_at`): the pair rules above.
   7. Another pass-through option (`passes_next_argument`: `-Xlinker`, `-mllvm`, `-Xassembler`,
      `-Xanalyzer`, `-Xcuda-*`, `-z`, `-Xoffload-linker*`, `-Xarch_<arch>`, `-Xopenmp-target*`):
      at the end of the unit it is left out; with a `--` or a `--driver-mode=` value both are left
      out; `-Xarch_`/`-Xopenmp-target` values follow *Driver values*; any other value is kept
      verbatim.
   8. In clang-cl mode, an input-valued option whose value is the entry's file: `/TP` or `/TC` in
      its place (see *Input-valued options*).
   9. The drop rules, in this order: with a value (`-o`, `-MF`, `--config`, `-working-directory`,
      …: two arguments), exact or by prefix (one), joined `-MF…`/`-MT…`/`-MQ…`/`-MJ…` with a
      non-empty value, then the input: a word not starting with `-` whose file name is the entry's
      file's (`other/a.c` too).
   10. `-Wp,…`: the splitter.
   11. `-I`, `-include`, `-isystem`, `-iquote`, `-idirafter`, `-isysroot`, `-x`
      (`_KEEP_WITH_VALUE`): the separate value is kept verbatim, never taken for the input; a
      `--` value is joined to its option (`-I--`), which the driver reads the same; at the end of
      the unit the option is left out.
   12. Another option that takes a separate value in the mode (`driver_options.py`): kept with its
      value; with a `--` or a `--driver-mode=` value both are left out; at the end of the unit it
      is left out.
   13. Anything else is kept.
4. On POSIX, G1, then G2 over every kept group (see [Path rules](#path-rules)).
5. The modelled mode first when it is not `gcc`; then the configuration files' kept options, the
   command line's, and the kept `/clang:` values, each as `/clang:<kept>`.

Known edges:

- An option that takes a separate value whose value has the input's file name keeps it as its
  value, as the driver does (`-include a.c` with `a.c` the input includes it and reads it again);
  only a word read as an argument of its own is taken for the input. The exceptions are the
  input-valued `/Tp` and `/Tc` (see *Input-valued options*).
- **`x.h.pch` beside a forced `-include x.h`.** The driver looks for `x.h.pch` (and `x.h.gch`)
  beside a driver `-include` and loads it in place of the header, as the build's compile does;
  measured with this libclang, a valid one is loaded, a stale one is read silently, and garbage
  makes the parse refused. The sound rule is to rewrite EVERY driver forced `-include` to the
  carried form (`-Xclang -include -Xclang x.h`, which the driver does not look beside), in argv
  order, ahead of the entry's own carried values; it is not built.

`--no-default-config` is put first in every parse by `loader.parse_translation_unit`: the
pinned libclang was measured to read no default configuration file from the working directory,
the entry's directory, the user's and the system's configuration directories or its own; this
keeps it so for one built with configuration directories, and it changes nothing measured. The
loader encodes every argument as UTF-8 with `surrogateescape`, so a configuration file's bytes
reach libclang unchanged.

## Audit

Every option of clang 18.1.1 that hands an argument on to another stage or re-reads it as
options, in each driver mode where the driver knows it or reads its value, and every driver mode
the filter does not model: each with a writer (`-MD -MF <abs>` at the driver, `-dependency-dot
<abs>` at cc1), a printer (`-M`, `-dependency-dot -`) and a reader of fd 0 (`-mcpu=help`,
`-include /dev/stdin`) behind it, at the level its value goes to (clang-cl's own options as
`/clang:…`). A ruled row is run through the filter; an **inert** row is run WITHOUT it, so it is
the parse itself that does nothing, and the control test shows each trigger acting when given
unfiltered at its level. In clang-cl mode the GNU driver's pass-through options are unknown, so
their value is read as an option (`ignored by clang-cl`); `-Xflang` in the GNU mode and the
`-Xmicrosoft-…` options in clang-cl mode are unknown the same way, and the filter already reads the
argument after them on its own (`bare-option rules`). `test_the_design_note_lists_every_audited_option`
holds this table and the test's to the same names.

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
| `-b` | gnu | inert |
| `-Zlinker-input` | gnu | inert |
| `-T` | gnu | inert |
| `-dumpdir` | gnu | inert |
| `-Xmicrosoft-visualc-tools-root` | gnu | inert |
| `-Xmicrosoft-visualc-tools-version` | gnu | inert |
| `-Xmicrosoft-windows-sdk-version` | gnu | inert |
| `--driver-mode=dxc` | gnu | driver mode left out (GNU mode) |
| `--driver-mode=flang` | gnu | driver mode left out (GNU mode) |
| `--driver-mode=<unknown>` | gnu | driver mode left out (GNU mode) |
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
| `-b` | cl | ignored by clang-cl: left out alone |
| `-Zlinker-input` | cl | ignored by clang-cl: left out alone |
| `-T` | cl | ignored by clang-cl: left out alone |
| `-dumpdir` | cl | ignored by clang-cl: left out alone |
| `--driver-mode=dxc` | cl | driver mode left out (GNU mode) |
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
