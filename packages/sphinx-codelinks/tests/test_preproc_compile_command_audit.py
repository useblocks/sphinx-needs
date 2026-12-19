"""The audit of every option of clang 18.1.1 that hands an argument on, answers a query, or
picks an action: each is ruled by the compile-command filter or measured inert.

``AUDIT`` is the table ``design/preproc-compile-command-filter.md`` states (a test holds
the two to the same names). Every row is run through the filter and a libclang parse in
a subprocess, with a writer, a printer on standard output and a reader of standard input
behind it, at the level it hands to (the driver's own options, or the compiler's): none
may write, modify or delete a file, print on file descriptor 1, or read standard input.
A row that is ruled names its rule, and is run through the filter; one that is inert is
run WITHOUT the filter, so it is the parse itself that is measured to do nothing, and
``test_each_trigger_acts_without_the_filter`` shows that every trigger does act when it
is given at its level unfiltered.

Every test here that runs a parse starts a process per case, so it carries the
``libclang_audit`` marker: CI runs them in two of the four Extensions cells (the
``codelinks-libclang-audit`` input of ``.github/workflows/test-extensions.yaml``), and
``-m "not libclang_audit"`` leaves them out of a local run.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

# the libclang engine is optional: see test_preproc_compile_db.py
pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.preproc import loader
from sphinx_codelinks.analyse.preproc.driver_options import CL_IGNORES

#: Filter a compile command and parse its file the way the engine does; write whether
#: the parse loaded, then what is left of standard input.
_CHILD = """
import json, sys
sys.stdout = sys.stderr
from pathlib import Path
from sphinx_codelinks.analyse.preproc import compile_db, loader
project, result, argv = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
args = [f"-working-directory={project}"]
if sys.argv[4] == "filtered":
    args += compile_db.filter_args(argv, "case.c", project)
else:  # unfiltered, less the input file, which the parse is given on its own
    args += [arg for arg in argv[1:] if arg != "case.c"]
try:
    loader.parse_translation_unit(project / "case.c", args, loader.PARSE_OPTIONS)
    loaded = True
except Exception:
    loaded = False
result.write_text(json.dumps({"loaded": loaded, "args": args}))
result.with_suffix(".stdin").write_bytes(sys.stdin.buffer.read())
"""

_STDIN = b"int IMPL_FROM_STDIN;\n"

#: What is put behind an option that hands its argument to the driver as one of its
#: own options, and behind one that hands it to the compiler (cc1): a writer, a printer
#: on standard output, and a reader of standard input, each measured to act when given
#: directly at its level.
_TRIGGERS = {
    "driver": {
        "write": ["-MD", "-MF{ABS}/w.d"],
        "print": ["-M"],
        "stdin": ["-mcpu=help"],
    },
    # the same, as clang-cl reads its own options
    "cl-driver": {
        "write": ["/clang:-MD", "/clang:-MF{ABS}/w.d"],
        "print": ["/clang:-M"],
        "stdin": ["/clang:-mcpu=help"],
    },
    "cc1": {
        "write": ["-dependency-dot", "{ABS}/w.dot"],
        "print": ["-dependency-dot", "-"],
        "stdin": ["-include", "/dev/stdin"],
    },
}

_OMP = ["-fopenmp", "-fopenmp-targets=x86_64-unknown-linux-gnu"]


def _separate(option: str):
    return lambda values: [part for value in values for part in (option, value)]


def _joined(option: str):
    return lambda values: [option + value for value in values]


def _comma(option: str):
    return lambda values: [option + ",".join(values)]


def _remaining(option: str):
    return lambda values: [option, *values]


def _mode_then(mode: str, option: str):
    """``--driver-mode=<mode>``, then each value behind ``option``, as ``-Xclang=``
    words when the value is the compiler's (the shape that wrote in dxc mode)."""

    def spell(values: list[str]) -> list[str]:
        words = [f"--driver-mode={mode}"]
        for value in values:
            words += [option, value]
        return words

    return spell


#: The names of the default configuration files the driver looks for in a
#: configuration directory, in either driver mode (clang 18's ``loadDefaultConfigFiles``:
#: ``<triple>-<mode>.cfg``, then ``<mode>.cfg``).
_DEFAULT_CONFIGS = (
    "clang.cfg",
    "clang-cl.cfg",
    "x86_64-unknown-linux-gnu-clang.cfg",
    "x86_64-pc-windows-msvc-clang-cl.cfg",
)


def _config(option: str, *, separate: bool = False, directory: bool = False):
    """The values written into a configuration file the option names: a file
    ``cfg/c.cfg`` (``--config``), or every default name in ``cfg/`` (the directory
    options). A ``(path, content)`` tuple in a case's options is a file to write."""

    def spell(values: list[str]) -> list[object]:
        content = "\n".join(values) + "\n"
        if directory:
            files: list[object] = [
                (f"cfg/{name}", content) for name in _DEFAULT_CONFIGS
            ]
            return [*files, f"{option}{{ROOT}}/cfg"]
        named = [f"{option}{{ROOT}}/cfg/c.cfg"]
        if separate:
            named = [option, "{ROOT}/cfg/c.cfg"]
        return [("cfg/c.cfg", content), *named]

    return spell


#: (option, driver mode, how a value is written, prefix needed, ruling).
#: The driver mode is ``gnu`` or ``cl`` (``--driver-mode=cl``). A ruling names the rule
#: of the filter that closes the row, or says ``inert``: measured to act on neither the
#: driver nor the compiler of a libclang parse.
_CARRIERS = [
    ("-Xclang", "gnu", _separate("-Xclang"), [], "carrier allowlist"),
    ("-Xclang=", "gnu", _joined("-Xclang="), [], "carrier allowlist (alias)"),
    ("-Xpreprocessor", "gnu", _separate("-Xpreprocessor"), [], "carrier allowlist"),
    ("-Wp,", "gnu", _comma("-Wp,"), [], "-Wp, splitter (carrier allowlist)"),
    ("-Xarch_host", "gnu", _separate("-Xarch_host"), [], "driver-value rules"),
    ("-Xarch_device", "gnu", _separate("-Xarch_device"), [], "driver-value rules"),
    (
        "-Xopenmp-target",
        "gnu",
        _separate("-Xopenmp-target"),
        _OMP,
        "driver-value rules",
    ),
    (
        "-Xopenmp-target=<triple>",
        "gnu",
        _separate("-Xopenmp-target=x86_64-unknown-linux-gnu"),
        _OMP,
        "driver-value rules",
    ),
    ("/clang:", "gnu", _joined("/clang:"), [], "clang-cl pass-through rules"),
    ("--config=", "gnu", _config("--config="), [], "read in its place, filtered"),
    (
        "--config",
        "gnu",
        _config("--config", separate=True),
        [],
        "read in its place, filtered",
    ),
    (
        "--config-user-dir=",
        "gnu",
        _config("--config-user-dir=", directory=True),
        [],
        "dropped (--config-user-dir= prefix)",
    ),
    (
        "--config-system-dir=",
        "gnu",
        _config("--config-system-dir=", directory=True),
        [],
        "dropped (--config-system-dir= prefix)",
    ),
    ("-Xanalyzer", "gnu", _separate("-Xanalyzer"), ["--analyze"], "inert"),
    ("-Xassembler", "gnu", _separate("-Xassembler"), [], "inert"),
    ("-Wa,", "gnu", _comma("-Wa,"), [], "inert"),
    ("-Xlinker", "gnu", _separate("-Xlinker"), [], "inert"),
    ("--for-linker", "gnu", _separate("--for-linker"), [], "inert"),
    ("--for-linker=", "gnu", _joined("--for-linker="), [], "inert"),
    ("-Wl,", "gnu", _comma("-Wl,"), [], "inert"),
    ("-z", "gnu", _separate("-z"), [], "inert"),
    ("-Xoffload-linker", "gnu", _separate("-Xoffload-linker"), [], "inert"),
    (
        "-Xoffload-linker-<triple>",
        "gnu",
        _separate("-Xoffload-linker-nvptx64"),
        [],
        "inert",
    ),
    ("-Xcuda-fatbinary", "gnu", _separate("-Xcuda-fatbinary"), [], "inert"),
    ("-Xcuda-ptxas", "gnu", _separate("-Xcuda-ptxas"), [], "inert"),
    ("-Xflang", "gnu", _separate("-Xflang"), [], "bare-option rules (unknown here)"),
    # driver options that take a separate value the GNU driver never reads as an option
    ("-b", "gnu", _separate("-b"), [], "inert"),
    ("-Zlinker-input", "gnu", _separate("-Zlinker-input"), [], "inert"),
    ("-T", "gnu", _separate("-T"), [], "inert"),
    ("-dumpdir", "gnu", _separate("-dumpdir"), [], "inert"),
    (
        "-Xmicrosoft-visualc-tools-root",
        "gnu",
        _separate("-Xmicrosoft-visualc-tools-root"),
        [],
        "inert",
    ),
    (
        "-Xmicrosoft-visualc-tools-version",
        "gnu",
        _separate("-Xmicrosoft-visualc-tools-version"),
        [],
        "inert",
    ),
    (
        "-Xmicrosoft-windows-sdk-version",
        "gnu",
        _separate("-Xmicrosoft-windows-sdk-version"),
        [],
        "inert",
    ),
    # a driver mode the filter does not model: left out, the entry read in the GNU
    # mode (in dxc mode, as in clang-cl's, the GNU pass-through options are unknown and
    # their value is read as an option: with -Xclang= behind -Xlinker, it wrote)
    (
        "--driver-mode=dxc",
        "gnu",
        _mode_then("dxc", "-Xlinker"),
        [],
        "driver mode left out (GNU mode)",
    ),
    (
        "--driver-mode=flang",
        "gnu",
        _mode_then("flang", "-Xlinker"),
        [],
        "driver mode left out (GNU mode)",
    ),
    (
        "--driver-mode=<unknown>",
        "gnu",
        _mode_then("bogus", "-Xlinker"),
        [],
        "driver mode left out (GNU mode)",
    ),
    ("-mllvm", "gnu", _separate("-mllvm"), [], "inert"),
    ("-mllvm=", "gnu", _joined("-mllvm="), [], "inert"),
    ("-mmlir", "gnu", _separate("-mmlir"), [], "inert"),
    (
        "-Xmicrosoft-windows-sdk-root",
        "gnu",
        _separate("-Xmicrosoft-windows-sdk-root"),
        [],
        "inert",
    ),
    ("-Xflang", "cl", _separate("-Xflang"), [], "inert"),
    ("-mmlir", "cl", _separate("-mmlir"), [], "inert"),
    (
        "-Xpreprocessor",
        "cl",
        _separate("-Xpreprocessor"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    ("-Wp,", "cl", _comma("-Wp,"), [], "inert"),
    (
        "-Xarch_host",
        "cl",
        _separate("-Xarch_host"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    (
        "-Xopenmp-target",
        "cl",
        _separate("-Xopenmp-target"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    (
        "-Xanalyzer",
        "cl",
        _separate("-Xanalyzer"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    (
        "-Xassembler",
        "cl",
        _separate("-Xassembler"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    (
        "-Xlinker",
        "cl",
        _separate("-Xlinker"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    ("-z", "cl", _separate("-z"), [], "ignored by clang-cl: left out alone"),
    (
        "-Xoffload-linker",
        "cl",
        _separate("-Xoffload-linker"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    (
        "-Xcuda-ptxas",
        "cl",
        _separate("-Xcuda-ptxas"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    ("-Xclang", "cl", _separate("-Xclang"), [], "carrier allowlist"),
    ("-Xclang=", "cl", _joined("-Xclang="), [], "carrier allowlist (alias)"),
    ("/clang:", "cl", _joined("/clang:"), [], "clang-cl pass-through rules"),
    ("-clang:", "cl", _joined("-clang:"), [], "clang-cl pass-through rules"),
    ("-b", "cl", _separate("-b"), [], "ignored by clang-cl: left out alone"),
    (
        "-Zlinker-input",
        "cl",
        _separate("-Zlinker-input"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    ("-T", "cl", _separate("-T"), [], "ignored by clang-cl: left out alone"),
    (
        "-dumpdir",
        "cl",
        _separate("-dumpdir"),
        [],
        "ignored by clang-cl: left out alone",
    ),
    (
        "--driver-mode=dxc",
        "cl",
        _mode_then("dxc", "-Xlinker"),
        [],
        "driver mode left out (GNU mode)",
    ),
    ("-mllvm", "cl", _separate("-mllvm"), [], "inert"),
    ("-mllvm=", "cl", _joined("-mllvm="), [], "inert"),
    ("/link", "cl", _remaining("/link"), [], "inert"),
    ("--config=", "cl", _config("--config="), [], "read in its place, filtered"),
    (
        "--config",
        "cl",
        _config("--config", separate=True),
        [],
        "ignored by clang-cl: dropped with its value",
    ),
    (
        "--config-user-dir=",
        "cl",
        _config("--config-user-dir=", directory=True),
        [],
        "dropped (--config-user-dir= prefix)",
    ),
    (
        "--config-system-dir=",
        "cl",
        _config("--config-system-dir=", directory=True),
        [],
        "dropped (--config-system-dir= prefix)",
    ),
    (
        "-Xmicrosoft-windows-sdk-root",
        "cl",
        _separate("-Xmicrosoft-windows-sdk-root"),
        [],
        "bare-option rules (unknown here)",
    ),
]

#: (option, driver mode, ruling): the driver's immediate queries
#: (``Driver::HandleImmediateArgs`` in clang 18.1.1), clang-cl's help and include
#: printer, and the driver's actions (``Action_Group``, and the other options that pick
#: what the driver does with the input).
_ALONE = [
    # immediate queries
    ("-dumpmachine", "gnu", "dropped (exact)"),
    ("-dumpversion", "gnu", "dropped (exact)"),
    ("--print-diagnostic-categories", "gnu", "dropped (--print- prefix)"),
    ("-help", "gnu", "dropped (exact)"),
    ("--help", "gnu", "dropped (exact)"),
    ("--help-hidden", "gnu", "dropped (exact)"),
    ("--version", "gnu", "dropped (exact)"),
    ("-v", "gnu", "inert (standard error only)"),
    ("-###", "gnu", "inert (standard error only; the parse is refused)"),
    ("-print-supported-cpus", "gnu", "dropped (-print- prefix)"),
    ("-print-supported-extensions", "gnu", "dropped (-print- prefix)"),
    ("-print-resource-dir", "gnu", "dropped (-print- prefix)"),
    ("-print-search-dirs", "gnu", "dropped (-print- prefix)"),
    ("-print-runtime-dir", "gnu", "dropped (-print- prefix)"),
    ("-print-diagnostic-options", "gnu", "dropped (-print- prefix)"),
    ("-print-file-name=libc.so", "gnu", "dropped (-print- prefix)"),
    ("-print-prog-name=ld", "gnu", "dropped (-print- prefix)"),
    ("--autocomplete=-fsyn", "gnu", "dropped (--autocomplete= prefix)"),
    ("-print-libgcc-file-name", "gnu", "dropped (-print- prefix)"),
    ("-print-multi-lib", "gnu", "dropped (-print- prefix)"),
    ("-print-multi-flags-experimental", "gnu", "dropped (-print- prefix)"),
    ("-print-multi-directory", "gnu", "dropped (-print- prefix)"),
    ("-print-target-triple", "gnu", "dropped (-print- prefix)"),
    ("-print-effective-triple", "gnu", "dropped (-print- prefix)"),
    ("-print-targets", "gnu", "dropped (-print- prefix)"),
    ("-mcpu=help", "gnu", "dropped (exact)"),
    ("-mtune=help", "gnu", "dropped (exact)"),
    # clang-cl
    ("/?", "cl", "dropped (exact)"),
    ("-?", "cl", "dropped (exact)"),
    ("/help", "cl", "dropped (exact)"),
    ("/HELP", "cl", "dropped (exact)"),
    ("/showIncludes", "cl", "dropped (/showIncludes prefix)"),
    ("/showIncludes:user", "cl", "dropped (/showIncludes prefix)"),
    ("-showIncludes", "cl", "dropped (-showIncludes prefix)"),
    ("/d1reportAllClassLayout", "cl", "inert (an -Xclang -fdump-record-layouts)"),
    # actions
    ("-E", "gnu", "inert"),
    ("-S", "gnu", "inert"),
    ("-emit-llvm", "gnu", "inert"),
    ("-emit-ast", "gnu", "inert"),
    ("-emit-interface-stubs", "gnu", "dropped (exact)"),
    ("-emit-merged-ifs", "gnu", "inert"),
    ("-extract-api", "gnu", "inert"),
    ("-fdriver-only", "gnu", "inert"),
    ("-fsyntax-only", "gnu", "inert"),
    ("-verify-pch", "gnu", "inert"),
    ("-module-file-info", "gnu", "inert"),
    ("-rewrite-objc", "gnu", "dropped (exact)"),
    ("-rewrite-legacy-objc", "gnu", "dropped (exact)"),
    ("--precompile", "gnu", "inert"),
    ("--analyze", "gnu", "inert"),
    # a second input: the parse is refused, and nothing is read from it
    ("-", "gnu", "inert"),
    ("/dev/stdin", "gnu", "inert"),
    ("-", "cl", "inert"),
    ("/dev/stdin", "cl", "inert"),
]

#: Every audited name, as the design note's audit table lists it: (option, mode).
AUDIT = [(o, m) for o, m, *_ in _CARRIERS] + [(o, m) for o, m, _ in _ALONE]


def _how(ruling: str) -> str:
    return "raw" if ruling.startswith("inert") else "filtered"


def _cases() -> list[object]:
    cases = []
    for option, mode, spell, prefix, ruling in _CARRIERS:
        for level, triggers in _TRIGGERS.items():
            if level == ("driver" if mode == "cl" else "cl-driver"):
                continue
            for effect, values in triggers.items():
                cases.append(
                    pytest.param(
                        mode,
                        [*prefix, *spell(values)],
                        _how(ruling),
                        id=f"{mode}:{option}:{level}-{effect}:{ruling}",
                    )
                )
    for option, mode, ruling in _ALONE:
        cases.append(
            pytest.param(mode, [option], _how(ruling), id=f"{mode}:{option}:{ruling}")
        )
    return cases


def _snapshot(root: Path) -> dict[str, tuple[int, int, bool]]:
    snapshot = {}
    for directory, names, files in os.walk(root):
        for name in names + files:
            path = Path(directory) / name
            info = path.lstat()
            snapshot[path.relative_to(root).as_posix()] = (
                info.st_size,
                info.st_mtime_ns,
                path.is_dir(),
            )
    return snapshot


def _run(
    root: Path, mode: str, options: list[object], how: str
) -> tuple[list[str], bytes, bytes, list[str]]:
    """Run one compile command in a child; return what changed under ``root``, what
    it printed on fd 1, what it left of standard input, and the arguments parsed."""
    for name in ("project", "cwd", "home", "cache", "tmp", "abs", "out"):
        (root / name).mkdir()
    (root / "project" / "case.c").write_text('#include "h.h"\nint IMPL_A;\n')
    (root / "project" / "h.h").write_text("#define H 1\n")
    absolute = (root / "abs").as_posix()

    def place(text: str) -> str:
        return text.replace("{ABS}", absolute).replace("{ROOT}", root.as_posix())

    argv = ["clang", *(["--driver-mode=cl"] if mode == "cl" else [])]
    for option in options:
        if isinstance(option, tuple):
            path = root / option[0]
            path.parent.mkdir(parents=True, exist_ok=True)
            if option[1] is None:
                os.mkfifo(path)  # a pipe nothing writes to: a parse reading it waits
            elif isinstance(option[1], bytes):
                path.write_bytes(option[1])
            else:
                path.write_text(place(option[1]))
        else:
            argv.append(place(option))
    argv += ["/c", "case.c"] if mode == "cl" else ["-c", "case.c"]
    result = root / "out" / "result.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
    for variable in ("HOME", "USERPROFILE"):
        env[variable] = str(root / "home")
    for variable in ("XDG_CACHE_HOME", "LOCALAPPDATA"):
        env[variable] = str(root / "cache")
    for variable in ("TMPDIR", "TMP", "TEMP"):
        env[variable] = str(root / "tmp")
    before = _snapshot(root)

    process = subprocess.run(
        [
            sys.executable,
            "-c",
            _CHILD,
            str(root / "project"),
            str(result),
            json.dumps(argv),
            how,
        ],
        cwd=root / "cwd",
        env=env,
        input=_STDIN,
        capture_output=True,
        timeout=60,
        check=False,
    )

    assert process.returncode == 0, process.stderr.decode(errors="replace")
    after = _snapshot(root)
    owned = {"out", "out/result.json", "out/result.stdin"}
    changed = sorted(
        name
        for name in after.keys() | before.keys()
        if name not in owned and before.get(name) != after.get(name)
    )
    args = json.loads(result.read_text())["args"]
    return changed, process.stdout, result.with_suffix(".stdin").read_bytes(), args


@pytest.mark.libclang_audit
@pytest.mark.parametrize(("mode", "options", "how"), _cases())
def test_no_audited_option_writes_prints_or_reads_stdin(
    tmp_path: Path, mode: str, options: list[object], how: str
) -> None:
    """Behind every option that hands an argument on, and for every query and action:
    nothing under the case is created, modified or deleted (the temporary directory
    included), nothing is printed on file descriptor 1, and standard input is left
    unread, in the GNU and the clang-cl driver mode."""
    if sys.platform == "win32" and any("/dev/stdin" in str(o) for o in options):
        pytest.skip("standard input has no path on Windows")
    changed, stdout, stdin, args = _run(tmp_path.resolve(), mode, options, how)
    assert changed == [], args
    assert stdout == b"", args
    assert stdin == _STDIN, args


@pytest.mark.libclang_audit
@pytest.mark.parametrize(
    ("mode", "level", "effect"),
    [
        (mode, level, effect)
        for mode in ("gnu", "cl")
        for level in _TRIGGERS
        if level != ("driver" if mode == "cl" else "cl-driver")
        for effect in _TRIGGERS[level]
    ],
)
def test_each_trigger_acts_without_the_filter(
    tmp_path: Path, mode: str, level: str, effect: str
) -> None:
    """The control: each trigger, given unfiltered at its own level (the driver's
    options bare, the compiler's behind ``-Xclang``), does write, print or read
    standard input in a libclang parse. Without it an ``inert`` row would prove
    nothing."""
    values = list(_TRIGGERS[level][effect])
    if "/dev/stdin" in values and sys.platform == "win32":
        pytest.skip("standard input has no path on Windows")
    if level == "cc1":
        values = _separate("-Xclang")(values)
    changed, stdout, stdin, args = _run(tmp_path.resolve(), mode, values, "raw")
    if effect == "write":
        assert changed, args
    elif effect == "print":
        assert stdout, args
    else:
        assert stdin != _STDIN, args


_NOTE = Path(__file__).parents[1] / "design" / "preproc-compile-command-filter.md"


def test_the_design_note_lists_every_audited_option():
    """The design note's audit table and ``AUDIT`` name the same options, mode by mode,
    so a row cannot be added to either without the other (and its measurement)."""
    text = _NOTE.read_text(encoding="utf-8")
    section = text.split("## Audit", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \| (gnu|cl) \|", section, re.MULTILINE)
    assert sorted(rows) == sorted(AUDIT)


def test_every_parse_turns_the_default_configuration_off(monkeypatch, tmp_path):
    """Every parse is given ``--no-default-config`` first, so no configuration file is
    read that the arguments do not name, and nothing before it can take it as a
    value."""
    seen: list[list[bytes]] = []

    def parse2(index, name, arguments, count, *rest):
        seen.append([arguments[i] for i in range(count)])
        return 1

    monkeypatch.setattr(loader, "_PARSE2", parse2)
    with pytest.raises(Exception, match="Error parsing"):
        loader.parse_translation_unit(tmp_path / "a.c", ["-Xclang", "-DX"], 0)
    assert seen == [[b"--no-default-config", b"-Xclang", b"-DX"]]


# One dispatch: a carrier read as an option is read the same, whatever led there.

#: The options that hand the argument after them on (builtin_headers'
#: ``passes_next_argument``), each with what it needs to act.
_PASS_THROUGH = [
    ("-Xlinker", []),
    ("-Xassembler", []),
    ("-Xanalyzer", ["--analyze"]),
    ("-Xcuda-fatbinary", []),
    ("-Xcuda-ptxas", []),
    ("-Xarch_host", []),
    ("-Xarch_device", []),
    ("-Xopenmp-target", _OMP),
    ("-Xopenmp-target=x86_64-unknown-linux-gnu", _OMP),
    ("-Xoffload-linker", []),
    ("-Xoffload-linker-nvptx64", []),
    ("-mllvm", []),
    ("-z", []),
]

#: How a carried option and its value are written: the pair, the joined alias, the
#: preprocessor's carrier, a -Wp, list, and clang-cl's /clang: (with -Xclang=).
_CARRIER_SPELLINGS = {
    "Xclang": lambda o, v: ["-Xclang", o, "-Xclang", v],
    "Xclang=": lambda o, v: [f"-Xclang={o}", f"-Xclang={v}"],
    "Xpreprocessor": lambda o, v: ["-Xpreprocessor", o, "-Xpreprocessor", v],
    "Wp": lambda o, v: [f"-Wp,{o},{v}"],
    "clang:": lambda o, v: [f"/clang:-Xclang={o}", f"/clang:-Xclang={v}"],
    "clang:pair": lambda o, v: [
        "/clang:-Xclang",
        f"/clang:{o}",
        "/clang:-Xclang",
        f"/clang:{v}",
    ],
    "-clang:": lambda o, v: [f"-clang:-Xclang={o}", f"-clang:-Xclang={v}"],
}

#: A writer and a printer on fd 1, as carried values.
_CARRIED_EFFECTS = {"write": "{ABS}/w.dot", "print": "-"}


@pytest.mark.libclang_audit
@pytest.mark.parametrize("effect", list(_CARRIED_EFFECTS))
@pytest.mark.parametrize("spelling", list(_CARRIER_SPELLINGS))
@pytest.mark.parametrize("mode", ["gnu", "cl"])
@pytest.mark.parametrize(
    ("option", "prefix"), _PASS_THROUGH, ids=[o for o, _ in _PASS_THROUGH]
)
def test_a_carrier_behind_any_pass_through_option_writes_and_prints_nothing(
    tmp_path: Path,
    option: str,
    prefix: list[str],
    mode: str,
    spelling: str,
    effect: str,
) -> None:
    """Every pass-through option, before each word of a carried writer or fd-1 printer
    in every carrier spelling, in both driver modes: nothing written, fd 1 empty. In
    clang-cl mode the GNU pass-through options are unknown and the word after them is
    read as an option; that word goes through the same dispatch as any other."""
    words = _CARRIER_SPELLINGS[spelling]("-dependency-dot", _CARRIED_EFFECTS[effect])
    options = [*prefix, *(part for word in words for part in (option, word))]
    changed, stdout, _stdin, args = _run(tmp_path.resolve(), mode, options, "filtered")
    assert changed == [], args
    assert stdout == b"", args


@pytest.mark.libclang_audit
@pytest.mark.parametrize("effect", list(_CARRIED_EFFECTS))
@pytest.mark.parametrize("option", sorted(CL_IGNORES))
def test_a_carrier_behind_any_option_clang_cl_ignores_writes_and_prints_nothing(
    tmp_path: Path, option: str, effect: str
) -> None:
    """Every option clang-cl ignores (and reads the argument after as one of its own),
    before each word of a carried writer or fd-1 printer: nothing written, fd 1
    empty."""
    words = ["-Xclang=-dependency-dot", f"-Xclang={_CARRIED_EFFECTS[effect]}"]
    options = [part for word in words for part in (option, word)]
    changed, stdout, _stdin, args = _run(tmp_path.resolve(), "cl", options, "filtered")
    assert changed == [], args
    assert stdout == b"", args


# The routes the reviews measured on the second fix (each wrote, printed, read standard
# input or waited on a pipe there), and one per seam. "fifo" is a pipe nothing writes
# to; a parse that reads it waits, and the child's timeout fails the test.

_FIFO = None
_REVIEWED = [
    # one dispatch (cl mode re-reads the value of an option it ignores)
    ("cl", ["-Xlinker", "-Xclang=-dependency-dot", "-Xlinker", "-Xclang={ABS}/f.dot"]),
    ("cl", ["-Xlinker", "-Xclang=--show-includes"]),
    ("cl", ["-Xlinker", "-Xclang=-include", "-Xlinker", "-Xclang=/dev/stdin"]),
    (
        "cl",
        [
            "-Xpreprocessor",
            "-Xclang=-dependency-dot",
            "-Xpreprocessor",
            "-Xclang={ABS}/g.dot",
        ],
    ),
    ("cl", ["-Xlinker", "-Xclang=-dependency-dot", "-Xlinker", "-Xclang=-"]),
    ("cl", ["/clang:-Xclang=-dependency-dot", "/clang:-Xclang={ABS}/cx.dot"]),
    (
        "cl",
        [
            "-Xlinker",
            "/clang:-Xclang=-dependency-dot",
            "-Xlinker",
            "/clang:-Xclang={ABS}/lc.dot",
        ],
    ),
    # driver modes the filter does not model
    (
        "gnu",
        [
            "--driver-mode=dxc",
            "-T",
            "lib_6_7",
            "-Xlinker",
            "-Xclang=-dependency-dot",
            "-Xlinker",
            "-Xclang={ABS}/d.dot",
        ],
    ),
    (
        "gnu",
        [
            "--driver-mode=cl",
            "--driver-mode=dxc",
            "-Xlinker",
            "-Xclang=-dependency-dot",
            "-Xlinker",
            "-Xclang={ABS}/d2.dot",
        ],
    ),
    # a configuration file's last word waits for its value (clang parses the file alone)
    ("gnu", [("tc/c.cfg", "-mllvm\n"), "--config={ROOT}/tc/c.cfg", "-Xlinker", "-M"]),
    (
        "gnu",
        [
            ("tc/c.cfg", "-mllvm\n"),
            "--config={ROOT}/tc/c.cfg",
            "-Xlinker",
            "-MD",
            "-Xlinker",
            "-MF{ABS}/t.d",
        ],
    ),
    (
        "gnu",
        [
            ("tc/c.cfg", "-mllvm\n"),
            "--config={ROOT}/tc/c.cfg",
            "-Xlinker",
            "-mcpu=help",
        ],
    ),
    ("gnu", [("tc/c.cfg", "-I\n"), "--config={ROOT}/tc/c.cfg", "-Xlinker", "-M"]),
    (
        "gnu",
        [("tc/c.cfg", "-Xarch_host\n"), "--config={ROOT}/tc/c.cfg", "-Xlinker", "-M"],
    ),
    # the seams clang reads as one stream: an @ file and a nested configuration file
    (
        "gnu",
        [
            ("tc/b.rsp", "-Xlinker\n"),
            ("tc/c.cfg", "@b.rsp -M\n"),
            "--config={ROOT}/tc/c.cfg",
        ],
    ),
    (
        "gnu",
        [
            ("tc/n.cfg", "-Xlinker\n"),
            ("tc/c.cfg", "--config=n.cfg -M\n"),
            "--config={ROOT}/tc/c.cfg",
        ],
    ),
    # two configuration files are two units, and the command line a third
    (
        "gnu",
        [
            ("tc/a.cfg", "-Xlinker\n"),
            ("tc/b.cfg", "-M\n"),
            "--config={ROOT}/tc/a.cfg",
            "--config={ROOT}/tc/b.cfg",
        ],
    ),
    # a configuration file holding -Xclang= words
    (
        "gnu",
        [
            ("tc/c.cfg", "-Xclang=-dependency-dot -Xclang={ABS}/cfg.dot\n"),
            "--config={ROOT}/tc/c.cfg",
        ],
    ),
    # standard input through a directory any kept argument names
    ("gnu", ["--include-directory=/dev", "-include", "stdin"]),
    ("gnu", ["-Xclang", "-internal-isystem", "-Xclang", "/dev", "-include", "stdin"]),
    ("cl", ["/I/dev", "/FIstdin"]),
    ("cl", ["-imsvc", "/dev", "/FIstdin"]),
    ("gnu", ["--include-directory=/proc/self/fd", "-imacros", "0"]),
    ("gnu", ["-working-directory=/dev", "-include", "stdin"]),
    ("gnu", ["-working-directory", "/dev", "-include", "stdin"]),
    ("gnu", ["--sysroot=/", "-I=/dev", "-include", "stdin"]),
    ("gnu", ["-isysroot", "/", "-iwithsysroot", "/dev", "-include", "stdin"]),
    # C++ (-x c++): -cxx-isystem is inert on a C source
    ("gnu", ["-x", "c++", "-cxx-isystem", "/dev", "-include", "stdin"]),
    # a pipe through a directory any kept argument names
    (
        "gnu",
        [("fd/fifo.h", _FIFO), "--include-directory={ROOT}/fd", "-include", "fifo.h"],
    ),
    (
        "gnu",
        [
            ("fd/fifo.h", _FIFO),
            "--include-directory",
            "{ROOT}/fd",
            "-include",
            "fifo.h",
        ],
    ),
    (
        "gnu",
        [
            ("fd/fifo.h", _FIFO),
            "-Xclang",
            "-internal-isystem",
            "-Xclang",
            "{ROOT}/fd",
            "-include",
            "fifo.h",
        ],
    ),
    ("cl", [("fd/fifo.h", _FIFO), "/I{ROOT}/fd", "/FIfifo.h"]),
    ("cl", [("fd/fifo.h", _FIFO), "/I", "{ROOT}/fd", "/FIfifo.h"]),
    ("cl", [("fd/fifo.h", _FIFO), "-imsvc", "{ROOT}/fd", "/FIfifo.h"]),
    ("cl", [("fd/fifo.h", _FIFO), "/external:I{ROOT}/fd", "/FIfifo.h"]),
    (
        "gnu",
        [
            ("fd/fifo.h", _FIFO),
            ("tc/i.cfg", "--include-directory={ROOT}/fd\n"),
            "--config={ROOT}/tc/i.cfg",
            "-include",
            "fifo.h",
        ],
    ),
    ("gnu", [("w/pipe.h", _FIFO), "-working-directory={ROOT}/w", "-include", "pipe.h"]),
    # other options that read a file by path while the parse is set up
    ("gnu", ["-fprofile-instr-use=/dev/stdin"]),
    ("gnu", ["-fprofile-use=/dev/stdin"]),
    ("gnu", ["-fsanitize=address", "-fsanitize-ignorelist=/dev/stdin"]),
    ("gnu", ["-fprofile-list=/dev/stdin"]),
    ("gnu", ["-fxray-instrument", "-fxray-attr-list=/dev/stdin"]),
    ("gnu", ["-fxray-instrument", "-fxray-always-instrument=/dev/stdin"]),
    ("gnu", ["-ivfsoverlay", "/dev/stdin"]),
    (
        "gnu",
        [
            "-fsanitize=address",
            "-fsanitize-coverage=trace-pc",
            "-fsanitize-coverage-allowlist=/dev/stdin",
        ],
    ),
    ("gnu", [("p.fifo", _FIFO), "-fprofile-use={ROOT}/p.fifo"]),
    (
        "gnu",
        [
            ("p.fifo", _FIFO),
            "-fsanitize=address",
            "-fsanitize-ignorelist={ROOT}/p.fifo",
        ],
    ),
    ("gnu", [("p.fifo", _FIFO), "-ivfsoverlay", "{ROOT}/p.fifo"]),
]


def _reviewed_id(row: tuple[str, list[object]]) -> str:
    mode, options = row
    words = [o if isinstance(o, str) else f"[{o[0]}]" for o in options]
    return f"{mode}:" + " ".join(words)


@pytest.mark.libclang_audit
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths, pipes and devices")
@pytest.mark.parametrize(
    ("mode", "options"), _REVIEWED, ids=map(_reviewed_id, _REVIEWED)
)
def test_a_reviewed_route_writes_prints_and_reads_nothing(
    tmp_path: Path, mode: str, options: list[object]
) -> None:
    """Each entry the reviews of the second fix measured to write, print on fd 1, read
    standard input or wait on a pipe: nothing written, fd 1 empty, standard input
    left whole, and the parse returns."""
    if any("/proc/" in str(o) for o in options) and not Path("/proc/self").exists():
        pytest.skip("/proc is Linux's")
    changed, stdout, stdin, args = _run(tmp_path.resolve(), mode, options, "filtered")
    assert changed == [], args
    assert stdout == b"", args
    assert stdin == _STDIN, args
