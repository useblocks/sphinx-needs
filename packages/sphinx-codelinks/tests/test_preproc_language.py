"""The language a file outside every compilation-database entry is read in: the
``[preprocessor]`` settings ``std``, ``c_std`` and ``header_language`` and the file's
suffix (``compile_db.standalone_language``), the twin of useblocks/ubcode#4863.

A file with an entry is read with that entry's own ``-x`` and ``-std``, or the language
clang infers from its suffix. A file without one (no database, a header no entry
includes, a database that cannot be read) is read with the ``[preprocessor]`` table, and
``std`` used to decide its language alone: with the default ``c++17``, every ``.c`` and
``.h`` file was read as C++. The engine lexes comments, so C that C++ rejects (a function
named ``new``) changes nothing it extracts; what the language changes is which arms the
preprocessor reads: ``__cplusplus`` and ``__STDC_VERSION__``, each defined in one
language only, and what a header such as ``<stdbool.h>`` defines in each.

The shared extraction cases of ``tests/data/extraction/preproc_std.yaml`` pin the
markers; these tests pin the rule suffix by suffix, every place it is applied, and the
settings.
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors

pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse import analyse as analyse_module
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import compile_db, libclang_parser
from sphinx_codelinks.config import (
    DEFAULT_C_STD,
    DEFAULT_CPP_STD,
    DEFAULT_HEADER_LANGUAGE,
    PreprocessorConfig,
    SourceAnalyseConfig,
    anchor_preproc_paths,
    convert_analyse_config,
)
from sphinx_codelinks.source_discover.config import COMMENT_FILETYPE, CommentType

from .test_need_id_refs import _build, _json, _project
from .test_preproc_includer import _RecordingLogger

# --- the rule ------------------------------------------------------------------------

#: each suffix the ``cpp`` comment type discovers (in any case), and the ones compilers
#: read as C++ in upper case only, by what it names: ``c`` a C source, ``c++`` a C++
#: source or header, ``header`` no language (the ``header_language`` setting decides)
SUFFIXES: dict[str, str] = {
    ".c": "c",
    ".C": "c++",
    ".cpp": "c++",
    ".CPP": "c++",
    ".cc": "c++",
    ".cxx": "c++",
    ".Cxx": "c++",
    ".hpp": "c++",
    ".HPP": "c++",
    ".hh": "c++",
    ".hxx": "c++",
    ".H": "c++",
    ".h": "header",
    ".ci": "header",
    ".CI": "header",
    ".ihl": "header",
}


def test_every_discovered_suffix_has_a_row() -> None:
    """A suffix the ``cpp`` comment type discovers that this table leaves out would
    be read by a rule no test pins."""
    assert {f".{suffix}" for suffix in COMMENT_FILETYPE["cpp"]} <= set(SUFFIXES)


@pytest.mark.parametrize("header_language", ["c", "c++"])
@pytest.mark.parametrize("std", ["c++17", "c++20", "gnu++17"])
@pytest.mark.parametrize(("suffix", "names"), SUFFIXES.items())
def test_beside_a_cpp_std_the_suffix_decides(
    suffix: str, names: str, std: str, header_language: str
) -> None:
    """With a C++ ``std``: a ``.c`` file is C with ``c_std``; a C++ source or header is
    C++ with ``std``; a file whose suffix names no language is in ``header_language``,
    with ``c_std`` for C and ``std`` for C++."""
    language = header_language if names == "header" else names
    expected = ("c", "gnu99") if language == "c" else ("c++", std)
    assert (
        compile_db.standalone_language(
            Path(f"src/file{suffix}"), std, "gnu99", header_language
        )
        == expected
    )


@pytest.mark.parametrize("header_language", ["c", "c++"])
@pytest.mark.parametrize("std", ["c17", "c11", "gnu99", "iso9899:2011"])
@pytest.mark.parametrize("suffix", list(SUFFIXES))
def test_a_c_std_reads_every_file_as_c_with_it(
    suffix: str, std: str, header_language: str
) -> None:
    """With a C ``std`` (anything but ``c++…`` and ``gnu++…``), every file is C with
    that ``std``, a ``.cpp`` file included, as before: ``c_std`` and
    ``header_language`` change nothing."""
    assert compile_db.standalone_language(
        Path(f"file{suffix}"), std, "c99", header_language
    ) == ("c", std)


def test_the_defaults() -> None:
    """Unset, ``c_std`` is ``c17`` and ``header_language`` is ``c++``: a ``.c`` file is
    C17, a ``.h`` header C++ with the default ``std``, as it was."""
    assert (DEFAULT_CPP_STD, DEFAULT_C_STD, DEFAULT_HEADER_LANGUAGE) == (
        "c++17",
        "c17",
        "c++",
    )
    preproc = PreprocessorConfig()
    assert (preproc.std, preproc.c_std, preproc.header_language) == (
        "c++17",
        "c17",
        "c++",
    )
    assert compile_db.standalone_language(Path("a.c"), "c++17") == ("c", "c17")
    assert compile_db.standalone_language(Path("a.h"), "c++17") == ("c++", "c++17")


def test_only_the_last_suffix_counts() -> None:
    """A name's last suffix is its suffix (``a.c.h`` is a header, ``a.h.c`` a C
    source), and a file without one names no language."""
    assert compile_db.standalone_language(Path("a.c.h"), "c++17", "c17", "c") == (
        "c",
        "c17",
    )
    assert compile_db.standalone_language(Path("a.h.c"), "c++17") == ("c", "c17")
    assert compile_db.standalone_language(Path("a.hpp.h"), "c++17", "c17", "c") == (
        "c",
        "c17",
    )
    assert compile_db.standalone_language(Path("noext"), "c++17", "c17", "c") == (
        "c",
        "c17",
    )


@pytest.mark.parametrize(
    ("name", "preproc", "expected"),
    [
        pytest.param(
            "a.c",
            PreprocessorConfig(defines=["A=1"], includes=[Path("/inc")]),
            ["-x", "c", "-std=c17", "-DA=1", f"-I{Path('/inc')}"],
            id="c_source",
        ),
        pytest.param(
            "a.cpp",
            PreprocessorConfig(defines=["A=1"], includes=[Path("/inc")]),
            ["-x", "c++", "-std=c++17", "-DA=1", f"-I{Path('/inc')}"],
            id="cpp_source",
        ),
        pytest.param(
            "a.h",
            PreprocessorConfig(std="c++20"),
            ["-x", "c++", "-std=c++20"],
            id="header_default",
        ),
        pytest.param(
            "a.h",
            PreprocessorConfig(c_std="gnu11", header_language="c"),
            ["-x", "c", "-std=gnu11"],
            id="header_language_c",
        ),
        pytest.param(
            "a.cpp",
            PreprocessorConfig(std="gnu11", c_std="c99"),
            ["-x", "c", "-std=gnu11"],
            id="c_std_reads_a_cpp_file_as_c",
        ),
    ],
)
def test_defines_to_args_starts_with_the_language(
    name: str, preproc: PreprocessorConfig, expected: list[str]
) -> None:
    """The arguments of a file outside every entry: its language and standard, then
    the ``defines`` and the ``includes``."""
    assert compile_db.defines_to_args(Path(name), preproc) == expected


# --- the settings --------------------------------------------------------------------


def test_the_settings_are_read() -> None:
    cfg = convert_analyse_config(
        {"preprocessor": {"c_std": "gnu11", "header_language": "c"}}
    )
    assert cfg.preprocessor is not None
    assert cfg.preprocessor.c_std == "gnu11"
    assert cfg.preprocessor.header_language == "c"
    default = convert_analyse_config({"preprocessor": {}})
    assert default.preprocessor is not None
    assert default.preprocessor.c_std == "c17"
    assert default.preprocessor.header_language == "c++"


def test_anchoring_the_paths_keeps_the_settings(tmp_path: Path) -> None:
    preproc = PreprocessorConfig(c_std="c11", header_language="c")
    anchored = anchor_preproc_paths(preproc, tmp_path)
    assert (anchored.c_std, anchored.header_language) == ("c11", "c")


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        pytest.param(
            "c_std", 17, r"\[preprocessor\] c_std must be a string", id="c_std"
        ),
        pytest.param(
            "header_language",
            ["c"],
            r"\[preprocessor\] header_language must be a string",
            id="header_language_list",
        ),
        pytest.param(
            "header_language",
            "C",
            r'\[preprocessor\] header_language must be "c" or "c\+\+", got \'C\'',
            id="header_language_upper_case",
        ),
        pytest.param(
            "header_language",
            "cpp",
            r'header_language must be "c" or "c\+\+", got \'cpp\'',
            id="header_language_cpp",
        ),
        pytest.param(
            "header_language",
            "",
            r'header_language must be "c" or "c\+\+", got \'\'',
            id="header_language_empty",
        ),
    ],
)
def test_a_wrong_setting_is_rejected(key: str, value: object, message: str) -> None:
    with pytest.raises(TypeError, match=message):
        convert_analyse_config({"preprocessor": {key: value}})


# --- through the engine --------------------------------------------------------------

#: which language and which C standard a file is read in, one marker each
ARMS = (
    "#ifdef __cplusplus\n// @C++, IMPL_CXX, impl\n#else\n// @C, IMPL_C, impl\n#endif\n"
    "#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201710L\n"
    "// @C17, IMPL_C17, impl\n#endif\n"
)


def _ids(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    files: dict[str, str],
    preproc: PreprocessorConfig,
    analysed: list[str] | None = None,
) -> set[str]:
    """Write ``files`` under ``root`` and run the libclang engine over ``analysed``
    (default: every file); the ids extracted."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    monkeypatch.setattr(analyse_module, "logger", _RecordingLogger())
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / name for name in (analysed or list(files))],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=preproc,
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return {need.need["id"] for need in analyse.oneline_needs}


def _expected(language: str) -> set[str]:
    return {"IMPL_C", "IMPL_C17"} if language == "c" else {"IMPL_CXX"}


@pytest.mark.parametrize("header_language", ["c", "c++"])
@pytest.mark.parametrize(("suffix", "names"), SUFFIXES.items())
def test_a_file_no_database_applies_to(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
    names: str,
    header_language: str,
) -> None:
    """With no database, every file is read in the language its suffix names, with
    the default ``std``: a ``.c`` file as C17, a ``.h`` header in ``header_language``."""
    ids = _ids(
        tmp_path.resolve(),
        monkeypatch,
        {f"case{suffix}": ARMS},
        PreprocessorConfig(header_language=header_language),
    )
    assert ids == _expected(header_language if names == "header" else names)


@pytest.mark.parametrize("suffix", [".c", ".cpp", ".h"])
def test_a_c_std_reads_every_file_as_c(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    """``std = "c11"`` reads a ``.c``, a ``.cpp`` and a ``.h`` file as C11, as before:
    ``c_std`` and ``header_language`` change nothing."""
    ids = _ids(
        tmp_path.resolve(),
        monkeypatch,
        {f"case{suffix}": ARMS},
        PreprocessorConfig(std="c11", c_std="c2x", header_language="c++"),
    )
    assert ids == {"IMPL_C"}


def test_c_std_is_the_standard_of_a_c_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _ids(
        tmp_path.resolve(),
        monkeypatch,
        {"case.c": ARMS},
        PreprocessorConfig(c_std="c99"),
    )
    assert ids == {"IMPL_C"}


def test_c_code_that_cpp_rejects_extracts_alike(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C that C++ rejects (identifiers that are C++ keywords, an implicit conversion
    from ``void *``, a K&R definition, ``_Generic``, more errors than clang's limit)
    extracts the same markers read as C and as C++ (``std = "c++17"`` for a ``.cpp``
    copy): the engine lexes comments, and a syntax error moves no arm. Measured with
    libclang 18.1.1; it pins why only the arms the language selects change."""
    source = (
        "void *malloc(unsigned long size);\n"
        "/* @new, IMPL_NEW, impl */\n"
        "static char *new(int class, int this) { char *p = malloc(class); return p; }\n"
        "/* @K&R, IMPL_KNR, impl */\n"
        "int add(a, b) int a; int b; { return a + b; }\n"
        "#define kind(x) _Generic((x), int: 1, default: 0)\n"
        "/* @generic, IMPL_GENERIC, impl */\n"
        "int k = kind(1);\n"
        + "".join(
            f"int template{i}(int class) {{ char *q = malloc(1); return class; }}\n"
            for i in range(30)
        )
        + "#if 0\n/* @dead, IMPL_DEAD, impl */\n#endif\n/* @last, IMPL_LAST, impl */\n"
    )
    root = tmp_path.resolve()
    as_c = _ids(root / "c", monkeypatch, {"case.c": source}, PreprocessorConfig())
    as_cpp = _ids(root / "cpp", monkeypatch, {"case.cpp": source}, PreprocessorConfig())
    assert as_c == as_cpp == {"IMPL_NEW", "IMPL_KNR", "IMPL_GENERIC", "IMPL_LAST"}


# --- every place the language of such a parse is decided -----------------------------


def test_a_database_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database that is not JSON falls back to the ``[preprocessor]`` table, for
    every file, in the language its suffix names."""
    root = tmp_path.resolve()
    (root / "compile_commands.json").write_text("not json")
    ids = _ids(
        root,
        monkeypatch,
        {"case.c": ARMS},
        PreprocessorConfig(compile_commands=root / "compile_commands.json"),
    )
    assert ids == {"IMPL_C", "IMPL_C17"}


def test_a_named_database_that_does_not_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ``compile_commands`` path that is no file falls back to the table too."""
    root = tmp_path.resolve()
    ids = _ids(
        root,
        monkeypatch,
        {"case.c": ARMS},
        PreprocessorConfig(compile_commands=root / "missing.json"),
    )
    assert ids == {"IMPL_C", "IMPL_C17"}


@pytest.mark.parametrize(
    ("header_language", "expected"),
    [("c", ["-x", "c", "-std=c11"]), ("c++", ["-x", "c++", "-std=c++17"])],
)
def test_a_header_no_entry_includes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    header_language: str,
    expected: list[str],
) -> None:
    """A header no entry of the database includes is read with the table, in
    ``header_language``. Of such a header only the arms its configuration decides are
    left out (``__cplusplus`` and ``__STDC_VERSION__`` are never decided), so the
    arguments its parse is given are what tells the language."""
    root = tmp_path.resolve()
    (root / "compile_commands.json").write_text(
        json.dumps(
            [
                {
                    "directory": str(root),
                    "file": "main.c",
                    "arguments": ["gcc", "-c", "main.c"],
                }
            ]
        )
    )
    given: list[list[str]] = []
    decided = libclang_parser.extract_decided_comments

    def recording(
        path: Path, args: list[str], *rest: object, **kwargs: object
    ) -> object:
        given.append(args)
        return decided(path, args, *rest, **kwargs)

    monkeypatch.setattr(libclang_parser, "extract_decided_comments", recording)
    ids = _ids(
        root,
        monkeypatch,
        {"main.c": "int main(void) { return 0; }\n", "lone.h": ARMS},
        PreprocessorConfig(c_std="c11", header_language=header_language),
    )
    assert len(given) == 1
    assert given[0][given[0].index("-x") : given[0].index("-x") + 3] == expected
    assert {"IMPL_C", "IMPL_CXX"} <= ids  # both arms: __cplusplus decides nothing


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        pytest.param(["gcc", "-c", "case.c"], {"IMPL_C", "IMPL_C17"}, id="suffix"),
        pytest.param(
            ["clang++", "-x", "c++", "-std=c++17", "-c", "case.c"],
            {"IMPL_CXX"},
            id="own_x",
        ),
        pytest.param(["gcc", "-std=c99", "-c", "case.c"], {"IMPL_C"}, id="own_std"),
    ],
)
def test_a_file_with_an_entry_is_read_as_its_entry_says(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    expected: set[str],
) -> None:
    """A file a database entry lists is read with the entry's own ``-x`` and ``-std``,
    else the language clang infers from its suffix: the settings, ``header_language``
    and ``c_std`` included, change nothing."""
    root = tmp_path.resolve()
    (root / "compile_commands.json").write_text(
        json.dumps([{"directory": str(root), "file": "case.c", "arguments": arguments}])
    )
    ids = _ids(
        root,
        monkeypatch,
        {"case.c": ARMS},
        PreprocessorConfig(c_std="c89", header_language="c++"),
    )
    assert ids == expected


# --- through a Sphinx build ----------------------------------------------------------

#: a ``src-trace`` project with no database: a ``.c`` source and a ``.h`` header, each
#: marking which language it is read in
LANGUAGE_PROJECT = {
    "toml_extra": (
        "\n[codelinks.projects.src.analyse.preprocessor]\n"
        'c_std = "c99"\n'
        'header_language = "c"\n'
    ),
    "files": {
        "src/lang.c": (
            "#ifdef __cplusplus\n// @c as C++, S_C_CXX, impl\n"
            "#elif __STDC_VERSION__ == 199901L\n// @c as C99, S_C_99, impl\n#endif\n"
        ),
        "src/lang.h": (
            "#ifdef __cplusplus\n// @h as C++, S_H_CXX, impl\n"
            "#else\n// @h as C, S_H_C, impl\n#endif\n"
        ),
    },
}


def test_the_settings_in_ubproject_toml(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Through ``ubproject.toml`` and a Sphinx build: the ``.c`` source is read as
    C99 (``c_std``), the ``.h`` header as C (``header_language``)."""
    _project(tmp_path, **LANGUAGE_PROJECT)
    app = _build(tmp_path, make_app)
    needs = _json(app)["needs"]
    assert {"S_C_99", "S_H_C"} <= set(needs)
    assert not {"S_C_CXX", "S_H_CXX"} & set(needs)


def test_an_environment_pickled_at_env_version_12_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An environment of ``env_version`` 12 holds records of ``.c`` files outside the
    database read as C++. Nothing in the sources or the configuration changed:
    ``env_version`` 13 is what has the build discard it and read every document
    again."""
    _project(tmp_path, **LANGUAGE_PROJECT)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 13
    env.version["sphinx_codelinks"] = 12
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )
