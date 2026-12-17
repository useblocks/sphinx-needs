# @Test suite for the URL fields' string links, TEST_URL_LINKS_1, test, [IMPL_URL_LINKS_1]
"""The ``local-url`` / ``remote-url`` string links, registered at ``config-inited``.

The directive used to write them into the configuration at read time, which a ``-j N``
worker never hands back, which changed the configuration on every build, and which let
the last project read decide every need's remote link.
"""

import io
import json
import os
import pickle
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest
import sphinx
from sphinx.errors import ExtensionError
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors
from sphinx.util.parallel import parallel_available

import sphinx_codelinks.config as codelinks_config
from sphinx_codelinks.config import CodeLinksConfig
from sphinx_codelinks.sphinx_extension.directives.src_trace import (
    generate_remote_url,
    generate_str_link_name,
)
from sphinx_codelinks.sphinx_extension.need_id_refs import project_roots
from sphinx_codelinks.sphinx_extension.string_links import url_string_link
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.string_links import compiled_string_links
from sphinx_needs_testkit import assert_no_warnings, build_warnings

GITHUB = "https://github.com/example/demo/blob/{commit}/{path}#L{line}"
GITLAB = "https://gitlab.example.com/demo/-/blob/{commit}/{path}?ref=b#L{line}"
GITWEB = "https://git.example.com/?p=demo.git;a=blob;f={path};hb={commit}#l{line}"

#: Sphinx 8 renders a warning's ``[type.subtype]`` itself; 7.4 does not
_SHOWS_WARNING_TYPES = sphinx.version_info >= (8,)

#: a conf.py ``setup`` recording ``needs_string_links`` just before Sphinx-Needs
#: compiles them (its listener is at priority 551)
_PROBE = """
def setup(app):
    def probe(app, config):
        app._codelinks_probe = dict(config.needs_string_links)
    app.connect("config-inited", probe, priority=550)
"""


def _project(
    root: Path,
    *,
    patterns: dict[str, str],
    pages: int = 0,
    conf_extra: str = "",
) -> str:
    """A git repository with one source directory per project and a docs directory.

    ``index`` traces the first project and ``later`` the second (if any); ``pages``
    more documents make a ``-j 2`` read genuinely parallel. Returns the commit.
    """
    docs = root / "docs"
    docs.mkdir()
    toml = ["[codelinks]", "set_local_url = true", "set_remote_url = true", ""]
    for index, (name, pattern) in enumerate(patterns.items()):
        src = root / f"src{name}"
        src.mkdir()
        (src / f"{name}.cpp").write_text(
            "int x = 0;\n" * index + f"// [[need in {name}, IMPL_{name.upper()}]]\n",
            encoding="utf-8",
        )
        toml += [
            f"[codelinks.projects.{name}]",
            f'remote_url_pattern = "{pattern}"',
            f"[codelinks.projects.{name}.source_discover]",
            f'src_dir = "../src{name}"',
            'comment_type = "cpp"',
            f"[codelinks.projects.{name}.analyse.oneline_comment_style]",
            'start_sequence = "[["',
            'end_sequence = "]]"',
            'needs_fields = [{ name = "title" }, { name = "id" }, '
            '{ name = "type", default = "impl" }]',
            "",
        ]
    (docs / "ubproject.toml").write_text("\n".join(toml), encoding="utf-8")
    (docs / "conf.py").write_text(
        "extensions = ['sphinx_needs', 'sphinx_codelinks']\n"
        "exclude_patterns = ['_build']\n"
        "needs_build_json = True\n" + conf_extra,
        encoding="utf-8",
    )
    names = list(patterns)
    toctree = ".. toctree::\n   :glob:\n\n   *\n\n" if pages or len(names) > 1 else ""
    (docs / "index.rst").write_text(
        f"Index\n=====\n\n{toctree}.. src-trace::\n   :project: {names[0]}\n",
        encoding="utf-8",
    )
    if len(names) > 1:
        (docs / "later.rst").write_text(
            f"Later\n=====\n\n.. src-trace::\n   :project: {names[1]}\n",
            encoding="utf-8",
        )
    for page in range(pages):
        (docs / f"page{page}.rst").write_text(
            f"Page {page}\n=======\n\ntext\n", encoding="utf-8"
        )
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    git += ["-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "--quiet"], cwd=root, check=True)
    subprocess.run(
        [*git, "remote", "add", "origin", "https://github.com/example/demo.git"],
        cwd=root,
        check=True,
    )
    subprocess.run([*git, "add", "-A"], cwd=root, check=True)
    subprocess.run([*git, "commit", "--quiet", "-m", "init"], cwd=root, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _card_links(html: str, field: str) -> list[str | None]:
    """The href in each card's ``field`` row, or ``None`` for a row of plain text."""
    rows = re.findall(
        rf'needs_{re.escape(field)}"><span class="needs_label">[^<]*</span>'
        r'<span class="needs_data">(.*?)</span></span>',
        html,
        re.S,
    )
    hrefs: list[str | None] = []
    for row in rows:
        found = re.search(r'href="([^"]*)"', row)
        hrefs.append(found.group(1) if found else None)
    return hrefs


def _needs(app: SphinxTestApp) -> dict[str, dict[str, object]]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"]


#: a one-line need at line 7, as ``_line_span`` reads it
_NEED_AT_7 = SimpleNamespace(
    source_map={"start": {"row": 6, "column": 0}, "end": {"row": 6, "column": 0}}
)


def test_remote_url_path_is_posix_for_windows_paths() -> None:
    """A URL path is POSIX: built from Windows paths (``str()`` would give
    ``srca\\a.cpp``), the filled-in pattern still holds ``srca/a.cpp``."""
    out = PureWindowsPath("C:/docs/_build/html")
    url = generate_remote_url(
        _NEED_AT_7,  # ty: ignore[invalid-argument-type]
        out / "srca" / "a.cpp",  # ty: ignore[invalid-argument-type]
        {
            "remote_src_dir": PureWindowsPath("srca"),
            "target_dir": out / "srca",
        },  # ty: ignore[invalid-argument-type]
        GITHUB,
        "a" * 40,
    )
    assert url == GITHUB.format(commit="a" * 40, path="srca/a.cpp", line=7)
    assert "\\" not in url


def test_local_url_value_is_posix_for_windows_paths() -> None:
    """The local value becomes the link's href (``<value>.html#L-<line>``): POSIX too."""
    value = generate_str_link_name(
        _NEED_AT_7,  # ty: ignore[invalid-argument-type]
        PureWindowsPath("..", "srca", "a.cpp"),  # ty: ignore[invalid-argument-type]
    )
    assert value == "../srca/a.cpp#L7"


@pytest.mark.parametrize(
    ("url", "name"),
    [
        pytest.param(
            "https://github.com/o/r/blob/" + "a" * 40 + "/src/x.cpp#L3",
            "src/x.cpp#L3",
            id="github",
        ),
        pytest.param(
            "https://gitlab.com/o/r/-/blob/" + "0123456789" * 4 + "/a/b.c#L10-L12",
            "a/b.c#L10-L12",
            id="gitlab-span",
        ),
        pytest.param(
            "https://bitbucket.org/o/r/src/" + "f" * 64 + "/x.py#lines-2",
            "x.py#lines-2",
            id="bitbucket-sha256",
        ),
        pytest.param(
            "https://example.com/src/main.py#L1",
            "https://example.com/src/main.py#L1",
            id="no-commit-falls-back-to-the-url",
        ),
        pytest.param(
            "https://github.com/cafe1234/r/blob/None/x.cpp#L1",
            "https://github.com/cafe1234/r/blob/None/x.cpp#L1",
            id="no-git-rev-falls-back-to-the-url",
        ),
        pytest.param("foo", None, id="not-a-url"),
        pytest.param("srca/a.cpp#L7", None, id="old-fragment-shape"),
        pytest.param("javascript:alert(1)", None, id="scheme-without-slashes"),
    ],
)
def test_url_string_link_names_the_location_after_the_commit(
    url: str, name: str | None
) -> None:
    """The identity link targets the URL itself and is named by its ``path#Lline``
    tail -- the part after a full commit hash -- or by the URL when there is none. A
    value with no ``scheme://`` is not a URL: no match, so Sphinx-Needs renders text."""
    entry = url_string_link("remote-url")
    match = re.search(entry["regex"], url)
    if name is None:
        assert match is None
        return
    assert match is not None
    groups = match.groupdict()
    assert groups["codelinks_url"] == url
    assert (groups["codelinks_location"] or groups["codelinks_url"]) == name


def test_string_links_are_registered_before_sphinx_needs_compiles_them(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Both entries are in ``needs_string_links`` before Sphinx-Needs' listener at
    priority 551 runs, are compiled by it, and render as links on the card."""
    commit = _project(tmp_path, patterns={"a": GITHUB}, conf_extra=_PROBE)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)

    probe = app._codelinks_probe  # ty: ignore[missing-attribute]
    # the URL fields, and the field @need-ids references are attached to
    assert set(probe) == {"local-url", "remote-url", "code_url"}
    assert probe["remote-url"] == url_string_link("remote-url")
    compiled = compiled_string_links(NeedsSphinxConfig(app.config))
    assert {"local-url", "remote-url", "code_url"} <= set(compiled)

    app.build()
    assert_no_warnings(app)
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    url = GITHUB.format(commit=commit, path="srca/a.cpp", line=1)
    assert _card_links(html, "remote-url") == [url]
    assert _card_links(html, "local-url") == ["srca/a.html#L-1"]
    # the local link's name: the value up to the extension, and the line
    assert '<a class="reference external" href="srca/a.html#L-1">srca/a#L1</a>' in html


def test_user_string_links_are_kept_and_not_mutated(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """codelinks adds its entries beside the user's, and rebinds the value rather than
    writing into the conf.py dict."""
    user_entry = (
        "{'regex': r'^(?P<v>.+)$', 'link_url': '{{v}}', 'link_name': '{{v}}', "
        "'options': ['title']}"
    )
    _project(
        tmp_path,
        patterns={"a": GITHUB},
        conf_extra=f"USER_LINKS = {{'mine': {user_entry}}}\n"
        "needs_string_links = USER_LINKS\n",
    )
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)

    assert set(app.config.needs_string_links) == {
        "mine",
        "local-url",
        "remote-url",
        "code_url",
    }
    assert set(app.config._raw_config["USER_LINKS"]) == {"mine"}


@pytest.mark.skipif(
    not parallel_available, reason="Sphinx reads sources in parallel on POSIX only"
)
def test_parallel_build_renders_the_url_links(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Under ``-j 2`` the card's URL rows are links, exactly as in a serial build."""
    commit = _project(tmp_path, patterns={"a": GITHUB}, pages=7)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True, parallel=2)
    app.build()

    assert_no_warnings(app)
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    url = GITHUB.format(commit=commit, path="srca/a.cpp", line=1)
    assert _card_links(html, "remote-url") == [url]
    assert _card_links(html, "local-url") == ["srca/a.html#L-1"]


def test_each_project_links_with_its_own_remote_url_pattern(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Two projects with different patterns: each need's card links with its own
    project's pattern (it used to be the pattern of the project read last, for every
    need), and ``needs.json`` holds that URL."""
    commit = _project(tmp_path, patterns={"a": GITHUB, "b": GITLAB})
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)
    url_a = GITHUB.format(commit=commit, path="srca/a.cpp", line=1)
    url_b = GITLAB.format(commit=commit, path="srcb/b.cpp", line=2)
    # the cards first: on master these name the last-read-wins defect
    index = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    later = Path(app.outdir, "later.html").read_text(encoding="utf-8")
    assert _card_links(index, "remote-url") == [url_a]
    assert _card_links(later, "remote-url") == [url_b]
    needs = _needs(app)
    assert needs["IMPL_A"]["remote-url"] == url_a
    assert needs["IMPL_B"]["remote-url"] == url_b
    assert needs["IMPL_A"]["local-url"] == "srca/a.cpp#L1"


def test_a_needs_string_links_that_is_not_a_dict_is_left_alone(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """codelinks adds nothing to a ``needs_string_links`` that is not a dict; the build
    goes on with Sphinx-Needs' own warning about it."""
    _project(tmp_path, patterns={"a": GITHUB}, conf_extra="needs_string_links = []\n")
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    warnings = build_warnings(app)
    assert len(warnings) == 1, warnings
    assert "needs_string_links must be a dict, got []." in warnings[0]


def test_rebuild_does_not_change_the_string_links(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An unchanged rebuild reads the same ``needs_string_links`` the last build wrote:
    no "configuration has changed" naming it, and the links still render."""
    commit = _project(tmp_path, patterns={"a": GITHUB})
    make_app(srcdir=tmp_path / "docs", freshenv=True).build()
    for _ in range(2):
        app = make_app(srcdir=tmp_path / "docs", freshenv=False)
        app.build()
        status = app._status.getvalue()
        assert "0 added, 0 changed, 0 removed" in status
        assert "needs_string_links" not in status

    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    url = GITHUB.format(commit=commit, path="srca/a.cpp", line=1)
    assert _card_links(html, "remote-url") == [url]


@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param(GITWEB, id="semicolon"),
        pytest.param("https://example.com/{commit}/{path},view#L{line}", id="comma"),
    ],
)
def test_pattern_with_a_separator_warns(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], pattern: str
) -> None:
    """Sphinx-Needs splits a string-linked value on ``,`` and ``;``: a pattern holding
    either cannot render as one link, and the configuration check says so."""
    _project(tmp_path, patterns={"a": pattern})
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    suffix = " [codelinks.remote_url_pattern]" if _SHOWS_WARNING_TYPES else ""
    assert build_warnings(app) == [
        f"WARNING: Project 'a': remote_url_pattern {pattern!r} contains ',' or ';'. "
        "Sphinx-Needs splits string-linked values on ',' and ';', so this pattern's "
        f"links will not render as one link.{suffix}"
    ]


def test_pattern_separator_warning_needs_remote_urls(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """With remote URLs off the pattern is never filled in: no warning."""
    _project(tmp_path, patterns={"a": GITWEB})
    toml = tmp_path / "docs" / "ubproject.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8").replace(
            "set_remote_url = true", "set_remote_url = false"
        ),
        encoding="utf-8",
    )
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)


def test_pattern_separator_warning_is_suppressible(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    _project(
        tmp_path,
        patterns={"a": GITWEB},
        conf_extra='suppress_warnings = ["codelinks.remote_url_pattern"]\n',
    )
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)


#: the project of the code-links robustness issues (#2706-#2709): a requirement, and
#: one ``src-trace`` of the project ``code`` whose file holds a one-line need and a
#: reference to the requirement
_ISSUE_TOML = """\
[project]
name = "probe"
version = "1.0"

[needs]
id_regex = ".*"

[[needs.types]]
directive = "req"
title = "Requirement"
prefix = "R_"

[[needs.types]]
directive = "impl"
title = "Implementation"
prefix = "I_"

[codelinks]
set_remote_url = {set_remote}
set_local_url = {set_local}
remote_url_field = "{remote_field}"
local_url_field = "{local_field}"

[codelinks.projects.code]
remote_url_pattern = '{pattern}'
{project_extra}
[codelinks.projects.code.source_discover]
src_dir = "{src_dir}"
comment_type = "cpp"

[codelinks.projects.code.analyse]
get_oneline_needs = true
get_need_id_refs = true
"""

#: the traced file: the one-line need ``IMPL_ONE`` at line 1, a reference at line 4
_ISSUE_SOURCE = (
    "// @Draw the widget, IMPL_ONE, impl\nvoid draw();\n\n"
    "// @need-ids: REQ_A1\nvoid ref();\n"
)


def _git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd`` with an identity, and file-protocol submodules allowed."""
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    command += ["-c", "commit.gpgsign=false", "-c", "protocol.file.allow=always"]
    result = subprocess.run(
        [*command, *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def _commit_all(root: Path) -> str:
    """Make ``root`` a repository with an ``origin`` and one commit of all it holds."""
    _git(root, "init", "--quiet")
    _git(root, "remote", "add", "origin", "https://github.com/example/demo.git")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "init")
    return _git(root, "rev-parse", "HEAD")


def _issue_project(
    root: Path,
    pattern: str = GITHUB,
    *,
    src_dir: str = "../src",
    set_remote: bool = True,
    set_local: bool = True,
    remote_field: str = "remote_url",
    local_field: str = "local_url",
    project_extra: str = "",
    conf_extra: str = "",
) -> None:
    """The issues' docs project under ``root / "docs"`` (and its ``src/widget.cpp``,
    for the default ``src_dir``); not a repository yet (:func:`_commit_all`)."""
    docs = root / "docs"
    docs.mkdir(parents=True)
    (docs / "conf.py").write_text(
        "project = 'probe'\n"
        "extensions = ['sphinx_needs', 'sphinx_codelinks']\n"
        "needs_from_toml = 'ubproject.toml'\n"
        "exclude_patterns = ['_build', '.ub_cache']\n"
        "needs_build_json = True\n" + conf_extra,
        encoding="utf-8",
    )
    (docs / "ubproject.toml").write_text(
        _ISSUE_TOML.format(
            set_remote=str(set_remote).lower(),
            set_local=str(set_local).lower(),
            remote_field=remote_field,
            local_field=local_field,
            pattern=pattern,
            project_extra=project_extra,
            src_dir=src_dir,
        ),
        encoding="utf-8",
    )
    (docs / "index.rst").write_text(
        "Probe\n=====\n\n.. req:: A requirement\n   :id: REQ_A1\n\n"
        ".. src-trace::\n   :project: code\n",
        encoding="utf-8",
    )
    if src_dir == "../src":
        (root / "src").mkdir()
        (root / "src" / "widget.cpp").write_text(_ISSUE_SOURCE, encoding="utf-8")


def test_a_submodule_traced_at_its_root_links_to_its_own_commit(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """A ``src_dir`` that is a submodule's root links with the submodule's own commit
    and a path relative to the submodule (#2706), and its references' root, which the
    attach dedupes on, is the submodule too.

    The git root used to be found by testing ``src_dir`` itself after all its parents,
    so the outer repository won: its commit and ``ext/src/lib.cpp``, a commit the
    submodule does not have and a path it does not hold.
    """
    library = tmp_path / "library"
    (library / "src").mkdir(parents=True)
    (library / "src" / "lib.cpp").write_text(
        "// The library.\n\n// @Library call, IMPL_LIB, impl\nvoid lib();\n\n"
        "// @need-ids: REQ_A1\nvoid ref();\n",
        encoding="utf-8",
    )
    library_commit = _commit_all(library)
    firmware = tmp_path / "firmware"
    _issue_project(firmware, src_dir="../ext")
    firmware_commit = _commit_all(firmware)
    _git(firmware, "submodule", "add", "-q", str(library), "ext")
    _git(firmware, "commit", "-q", "-m", "the submodule")
    assert library_commit != firmware_commit

    app = make_app(srcdir=firmware / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)
    needs = _needs(app)
    assert needs["IMPL_LIB"]["remote_url"] == GITHUB.format(
        commit=library_commit, path="src/lib.cpp", line=3
    )
    assert needs["REQ_A1"]["code_url"] == [
        GITHUB.format(commit=library_commit, path="src/lib.cpp", line=6)
    ]
    roots = project_roots(app.confdir, CodeLinksConfig.from_sphinx(app.config))
    assert roots == {"code": (firmware / "ext").resolve().as_posix()}


def test_an_environment_pickled_at_env_version_18_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An environment of ``env_version`` 18 or older holds the records of a ``src_dir``
    that is a nested work tree's root, read against the enclosing repository (#2706).
    Nothing in the sources or the configuration changed, so ``env_version`` 19 is what
    has the build discard it and read every document again."""
    _issue_project(tmp_path)
    _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 19
    env.version["sphinx_codelinks"] = 18
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = make_app(srcdir=tmp_path / "docs", freshenv=False)
    app.build()

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )


def _suffixed(message: str, subtype: str) -> str:
    """A configuration warning as a build renders it (Sphinx 7.4 shows no type)."""
    suffix = f" [codelinks.{subtype}]" if _SHOWS_WARNING_TYPES else ""
    return f"WARNING: {message}{suffix}"


#: the one warning for equal URL field names with both kinds on (#2709)
EQUAL_URL_FIELDS = (
    'remote_url_field and local_url_field are both "url"; the remote URL is written '
    "to it and the local URL is not. Give local_url_field another name to keep both"
)


def test_equal_url_fields_write_the_remote_url_with_one_warning(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Both URL kinds on and one field name for both: one ``codelinks.config`` warning
    naming the two settings, and the build goes on with the remote URL in the field,
    for created needs and references alike (#2709). It used to stop at start-up with
    Sphinx-Needs' "Duplicate need field 'url'", naming none of the settings."""
    _issue_project(tmp_path, remote_field="url", local_field="url")
    commit = _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert build_warnings(app) == [_suffixed(EQUAL_URL_FIELDS, "config")]
    needs = _needs(app)
    assert needs["IMPL_ONE"]["url"] == GITHUB.format(
        commit=commit, path="src/widget.cpp", line=1
    )
    assert needs["REQ_A1"]["code_url"] == [
        GITHUB.format(commit=commit, path="src/widget.cpp", line=4)
    ]
    links = NeedsSphinxConfig(app.config).string_links
    assert links["url"] == url_string_link("url")


@pytest.mark.parametrize(
    ("set_remote", "set_local", "expected"),
    [
        pytest.param(True, False, "remote", id="remote-only"),
        pytest.param(False, True, "src/widget.cpp#L1", id="local-only"),
    ],
)
def test_equal_url_fields_with_one_kind_off_are_no_conflict(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
    set_remote: bool,
    set_local: bool,
    expected: str,
) -> None:
    """With only one URL kind on, the two field names may be equal: no warning, and
    the field holds the URL of the kind that is on."""
    _issue_project(
        tmp_path,
        remote_field="url",
        local_field="url",
        set_remote=set_remote,
        set_local=set_local,
    )
    commit = _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)
    if expected == "remote":
        expected = GITHUB.format(commit=commit, path="src/widget.cpp", line=1)
    assert _needs(app)["IMPL_ONE"]["url"] == expected


def test_equal_url_fields_and_ref_url_field_warn_then_stop(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """``ref_url_field`` naming the shared URL field too: the equal-fields warning,
    then the configuration error ``ref_url_field`` already had, which stops the
    build; both name the settings."""
    _issue_project(
        tmp_path,
        remote_field="url",
        local_field="url",
        project_extra='ref_url_field = "url"\n',
    )
    _commit_all(tmp_path)
    warnings = io.StringIO()

    with pytest.raises(
        ExtensionError,
        match="ref_url_field 'url' must differ from local_url_field and "
        "remote_url_field",
    ):
        make_app(srcdir=tmp_path / "docs", freshenv=True, warning=warnings)

    assert EQUAL_URL_FIELDS in strip_colors(warnings.getvalue())


def _left_out(message: str) -> str:
    return f"project 'code': remote_url_pattern {message}, and the project's remote links are left out"


#: why a pattern that formats the line by its type is flagged (#2707)
_LINE_TYPES = (
    "cannot be filled alike for every link ({line} is text in a created need's link "
    "and a number in a reference's, and this pattern formats the two differently)"
)


def _unknown(placeholder: str) -> str:
    return _left_out(
        f"uses the unknown placeholder {placeholder}; the known ones are {{commit}}, "
        "{path} and {line}"
    )


@pytest.mark.parametrize(
    ("pattern", "problems"),
    [
        pytest.param("https://h/{rev}/{path}#L{line}", [_unknown("{rev}")], id="rev"),
        pytest.param(
            "https://h/{rev}/{path}#L{line}-L{end_line}/{rev}",
            [_unknown("{rev}"), _unknown("{end_line}")],
            id="two-distinct",
        ),
        pytest.param("h/{ commit }/{path}", [_unknown("{ commit }")], id="spaces"),
        pytest.param("h/{}/{path}", [_unknown("{}")], id="positional"),
        pytest.param("h/{0}/{path}", [_unknown("{0}")], id="index"),
        pytest.param("h/{rev:>5}", [_unknown("{rev:>5}")], id="unknown-with-spec"),
        pytest.param(
            "h/{commit.x}",
            [
                _left_out(
                    "'h/{commit.x}' cannot be filled ('str' object has no attribute 'x')"
                )
            ],
            id="attribute",
        ),
        pytest.param(
            "h/{commit!x}",
            [
                _left_out(
                    "'h/{commit!x}' cannot be filled (Unknown conversion specifier x)"
                )
            ],
            id="conversion",
        ),
        pytest.param(
            "h/{commit:d}",
            [
                _left_out(
                    "'h/{commit:d}' cannot be filled (Unknown format code 'd' for "
                    "object of type 'str')"
                )
            ],
            id="commit-spec",
        ),
        pytest.param(
            "h/{line:d}",
            [
                _left_out(
                    "'h/{line:d}' cannot be filled (Unknown format code 'd' for "
                    "object of type 'str')"
                )
            ],
            id="line-spec-a-span-is-a-str",
        ),
        pytest.param(
            "h/{commit:{rev}}",
            [_left_out("'h/{commit:{rev}}' cannot be filled ('rev')")],
            id="nested-unknown",
        ),
        pytest.param(
            "h/{commit/{path}",
            [
                _left_out(
                    "'h/{commit/{path}' is not a valid pattern (unexpected '{' in field name)"
                )
            ],
            id="unbalanced-open",
        ),
        pytest.param(
            "h/{commit}}/{path}",
            [
                _left_out(
                    "'h/{commit}}/{path}' is not a valid pattern (Single '}' "
                    "encountered in format string)"
                )
            ],
            id="unbalanced-close",
        ),
        pytest.param(GITHUB, [], id="valid"),
        pytest.param("h/{commit:.7}/{path}#L{line}", [], id="valid-spec"),
        pytest.param("h/{commit!r}", [], id="valid-conversion"),
        pytest.param("h/{commit[0]}", [], id="valid-index"),
        pytest.param("h/{{rev}}/{commit}", [], id="escaped-braces"),
        pytest.param("https://h/static", [], id="no-placeholder"),
        pytest.param("h/{line:>5}", [], id="valid-line-spec"),
        pytest.param(
            "h/{line:03}",
            [_left_out(f"'h/{{line:03}}' {_LINE_TYPES}")],
            id="line-zero-padded-number-or-text",
        ),
        pytest.param(
            "h/{line:5}",
            [_left_out(f"'h/{{line:5}}' {_LINE_TYPES}")],
            id="line-aligned-by-type",
        ),
        pytest.param(
            "h/{line!r}",
            [_left_out(f"'h/{{line!r}}' {_LINE_TYPES}")],
            id="line-repr",
        ),
        pytest.param(
            "h/{commit:{line}}",
            [
                _left_out(
                    "'h/{commit:{line}}' cannot be filled (Invalid format specifier "
                    "'1-L2' for object of type 'str')"
                )
            ],
            id="nested-line-a-span-is-a-str",
        ),
    ],
)
def test_remote_url_pattern_problems(pattern: str, problems: list[str]) -> None:
    """Every way a ``remote_url_pattern`` cannot be filled, found when the configuration
    is read: an unknown placeholder (one message per distinct one, as written), a
    pattern ``str.format`` refuses, and one a trial fill with the values the build
    passes refuses (#2707). Each of them used to stop the build at the first link."""
    assert codelinks_config.remote_url_pattern_problems("code", pattern) == problems


#: the issue's pattern: two unknown placeholders
_REV_PATTERN = "https://github.com/example-org/example-firmware/blob/{rev}/{path}#L{line}-L{end_line}"


@pytest.mark.parametrize(
    ("pattern", "warnings"),
    [
        pytest.param(
            _REV_PATTERN, [_unknown("{rev}"), _unknown("{end_line}")], id="rev"
        ),
        pytest.param(
            "https://h/{commit:d}/{path}#L{line}",
            [
                _left_out(
                    "'https://h/{commit:d}/{path}#L{line}' cannot be filled (Unknown "
                    "format code 'd' for object of type 'str')"
                )
            ],
            id="trial-fill",
        ),
        pytest.param(
            "https://h/{commit/{path}#L{line}",
            [
                _left_out(
                    "'https://h/{commit/{path}#L{line}' is not a valid pattern "
                    "(unexpected '{' in field name)"
                )
            ],
            id="unbalanced",
        ),
        pytest.param(
            "https://h/{commit}/{path}#L{line:03}",
            [_left_out(f"'https://h/{{commit}}/{{path}}#L{{line:03}}' {_LINE_TYPES}")],
            id="line-by-type",
        ),
    ],
)
def test_a_pattern_that_cannot_be_filled_leaves_the_remote_links_out(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
    pattern: str,
    warnings: list[str],
) -> None:
    """A ``remote_url_pattern`` that cannot be filled is warned about at
    ``config-inited``, and the build goes on without the project's remote links: the
    created need keeps its local URL and the reference falls back to the local one, as
    with no commit (#2707). It used to stop the build with Sphinx's crash report."""
    _issue_project(tmp_path, pattern)
    _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert build_warnings(app) == [
        _suffixed(warning, "remote_url_pattern") for warning in warnings
    ]
    needs = _needs(app)
    assert needs["IMPL_ONE"].get("remote_url") is None
    assert needs["IMPL_ONE"]["local_url"] == "src/widget.cpp#L1"
    assert needs["REQ_A1"]["code_url"] == ["src/widget.cpp#L4"]


def test_a_pattern_is_checked_with_remote_urls_off(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """The pattern is checked whether or not remote URLs are on: a project's
    configuration says what it says (#2707)."""
    _issue_project(tmp_path, "https://h/{rev}/{path}#L{line}", set_remote=False)
    _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert build_warnings(app) == [_suffixed(_unknown("{rev}"), "remote_url_pattern")]
    assert _needs(app)["IMPL_ONE"]["local_url"] == "src/widget.cpp#L1"


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        pytest.param(
            "https://h/{commit:.7}/{path}#L{line}",
            "https://h/{short}/src/widget.cpp#L1",
            id="format-spec",
        ),
        pytest.param(
            "https://h/{{x}}/{commit}/{path}#L{line}",
            "https://h/{{x}}/{commit}/src/widget.cpp#L1",
            id="escaped-braces",
        ),
    ],
)
def test_a_valid_pattern_fills_as_before(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
    pattern: str,
    expected: str,
) -> None:
    """The check changes no valid pattern's links: a format spec and doubled braces
    are filled by ``str.format`` exactly as before (green before and after #2707)."""
    _issue_project(tmp_path, pattern)
    commit = _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)
    url = expected.replace("{short}", commit[:7]).replace("{{x}}", "{x}")
    assert _needs(app)["IMPL_ONE"]["remote_url"] == url.replace("{commit}", commit)


def _two_documents(root: Path) -> None:
    """Trace the issue project's file from ``index`` and a second file from ``other``:
    two analyses of one project in one build."""
    docs = root / "docs"
    (docs / "index.rst").write_text(
        "Probe\n=====\n\n.. toctree::\n\n   other\n\n.. req:: A requirement\n   :id: REQ_A1\n\n"
        ".. src-trace::\n   :project: code\n   :file: widget.cpp\n",
        encoding="utf-8",
    )
    (docs / "other.rst").write_text(
        "Other\n=====\n\n.. src-trace::\n   :project: code\n   :file: second.cpp\n",
        encoding="utf-8",
    )
    (root / "src" / "second.cpp").write_text(
        "// @Second widget, IMPL_TWO, impl\nvoid second();\n", encoding="utf-8"
    )


def test_a_head_that_cannot_be_read_is_one_warning_per_project(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """A ``HEAD`` that cannot be read (a directory stands in for one this user may not
    read) is one ``codelinks.git_head`` warning for the project, however many
    analyses of it the build makes, and the build goes on with no remote links: local
    URLs, and references falling back to them (#2708). It used to stop the build with
    Sphinx's crash report."""
    _issue_project(tmp_path)
    _two_documents(tmp_path)
    _commit_all(tmp_path)
    head = tmp_path / ".git" / "HEAD"
    head.unlink()
    head.mkdir()

    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    warnings = build_warnings(app)
    assert len(warnings) == 1, warnings
    assert warnings[0].startswith(f"WARNING: project 'code': {head} cannot be read (")
    assert warnings[0].endswith(
        "); no remote links are written for it [codelinks.git_head]"
    )
    needs = _needs(app)
    assert needs["IMPL_ONE"].get("remote_url") is None
    assert needs["IMPL_ONE"]["local_url"] == "src/widget.cpp#L1"
    assert needs["IMPL_TWO"]["local_url"] == "src/second.cpp#L1"
    assert needs["REQ_A1"]["code_url"] == ["src/widget.cpp#L4"]


def test_no_repository_is_one_warning_per_project(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Outside every repository, the existing ``git root is not found`` warning is made
    once for the project in a build too, not once per ``src-trace`` of it (#2708)."""
    _issue_project(tmp_path)
    _two_documents(tmp_path)

    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    found = [w for w in build_warnings(app) if "git root is not found" in w]
    assert len(found) == 1, build_warnings(app)
    assert _needs(app)["IMPL_TWO"]["local_url"] == "src/second.cpp#L1"


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions that bind the running user",
)
@pytest.mark.parametrize("locked", [".git", ".git/HEAD"])
def test_a_git_directory_this_user_may_not_read_is_one_warning(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], locked: str
) -> None:
    """The issue's two cases: ``.git`` or ``.git/HEAD`` at mode 000. One warning naming
    ``HEAD``, the first file that could not be read, and the build completes (#2708)."""
    _issue_project(tmp_path)
    _commit_all(tmp_path)
    head = tmp_path / ".git" / "HEAD"
    (tmp_path / locked).chmod(0)
    try:
        app = make_app(srcdir=tmp_path / "docs", freshenv=True)
        app.build()
    finally:
        (tmp_path / locked).chmod(0o755)

    warnings = build_warnings(app)
    assert len(warnings) == 1, warnings
    assert warnings[0].startswith(f"WARNING: project 'code': {head} cannot be read (")
    assert "Permission denied" in warnings[0]
    assert _needs(app)["IMPL_ONE"].get("remote_url") is None


def _project_at_the_repository_root(root: Path) -> None:
    """The issue project with ``src_dir`` the repository's root (``..`` from
    ``docs``), and a source-suffixed file with a marker inside ``.git``."""
    _issue_project(root, src_dir="..")
    (root / "src").mkdir()
    (root / "src" / "widget.cpp").write_text(_ISSUE_SOURCE, encoding="utf-8")
    _commit_all(root)
    (root / ".git" / "hooks").mkdir(exist_ok=True)
    (root / ".git" / "hooks" / "hook.cpp").write_text(
        "// @A hook git keeps, IMPL_HOOK, impl\n", encoding="utf-8"
    )


def test_a_src_dir_at_the_repository_root_skips_the_git_directory(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """With ``src_dir`` at the repository's root, discovery does not walk ``.git``: a
    marker in a file there creates no need (it used to), and nothing in it can stop
    the walk (#2708)."""
    _project_at_the_repository_root(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert_no_warnings(app)
    needs = _needs(app)
    assert "IMPL_HOOK" not in needs
    assert needs["IMPL_ONE"]["remote_url"] is not None


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions that bind the running user",
)
def test_an_unreadable_git_directory_at_the_src_dir_is_one_warning(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """``.git`` at mode 000 with ``src_dir`` at the repository's root: the walk passes
    it, and the git reading's one warning names ``HEAD`` (#2708). Discovery used to
    stop the build with ``ignore.Error … .git: Permission denied``."""
    _project_at_the_repository_root(tmp_path)
    head = tmp_path / ".git" / "HEAD"
    (tmp_path / ".git").chmod(0)
    try:
        app = make_app(srcdir=tmp_path / "docs", freshenv=True)
        app.build()
    finally:
        (tmp_path / ".git").chmod(0o755)

    warnings = build_warnings(app)
    assert len(warnings) == 1, warnings
    assert warnings[0].startswith(f"WARNING: project 'code': {head} cannot be read (")
    assert _needs(app)["IMPL_ONE"].get("remote_url") is None


@pytest.mark.parametrize("case", ["no-repository", "flagged-pattern"])
def test_equal_url_fields_never_fall_back_to_the_local_url(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], case: str
) -> None:
    """Equal URL field names with both kinds on, where no remote URL can be formed
    (outside every repository, or a pattern that cannot be filled): the shared field
    holds nothing -- the local URL is not written in the remote one's place -- and the
    references attach nothing (#2709: the rule is the configuration's, not the
    project's)."""
    flagged = case == "flagged-pattern"
    pattern = "https://h/{rev}/{path}#L{line}" if flagged else GITHUB
    _issue_project(tmp_path, pattern, remote_field="url", local_field="url")
    if flagged:
        _commit_all(tmp_path)
    app = make_app(srcdir=tmp_path / "docs", freshenv=True)
    app.build()

    assert _suffixed(EQUAL_URL_FIELDS, "config") in build_warnings(app)
    needs = _needs(app)
    assert needs["IMPL_ONE"].get("url") is None
    assert needs["REQ_A1"]["code_url"] is None
