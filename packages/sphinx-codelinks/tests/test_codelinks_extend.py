# @Test suite for reading the codelinks table across an extend chain, TEST_EXTEND_1, test, [IMPL_LNK_1, IMPL_CLI_ANALYZE]
"""``[codelinks]`` across ``ubproject.toml``'s ``extend`` chain (useblocks/sphinx-needs#2469).

ubCode's rule for the table: it is taken WHOLE from the nearest file of the chain that has
one, and its relative paths are anchored at the directory of THAT file. Both readers, the
Sphinx extension and ``codelinks analyse``, go through ``load_codelinks_table``.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors
from typer.testing import CliRunner

from sphinx_codelinks.cmd import app as cli
from sphinx_codelinks.config import load_codelinks_table
from sphinx_needs_testkit import build_warnings
from ub_project import ProjectConfigError

runner = CliRunner()

_LOAD_FAILED = "Failed to load source tracing configuration"

_MARKER = "# @Found here {tag}, IMPL_{tag}, impl\n"


def _project(src_dir: str = "./src", name: str = "p") -> str:
    return (
        f"[codelinks.projects.{name}.source_discover]\n"
        f'src_dir = "{src_dir}"\ncomment_type = "python"\n'
    )


def _write(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _docs(root: Path, files: dict[str, str], *, trace: bool = True) -> Path:
    """A Sphinx project at ``root / "docs"`` -- tracing project ``p`` with *trace* --
    beside ``files`` (relative to ``root``); returns its srcdir."""
    body = ".. src-trace::\n   :project: p\n" if trace else "Nothing traced.\n"
    _write(
        root,
        {
            "docs/conf.py": "extensions = ['sphinx_needs', 'sphinx_codelinks']\n"
            "exclude_patterns = ['_build']\n",
            "docs/index.rst": "T\n=\n\n" + body,
            **files,
        },
    )
    return root / "docs"


def _config_warnings(app: SphinxTestApp) -> list[str]:
    return [w for w in build_warnings(app) if "configuration" in w]


# -- the loader ---------------------------------------------------------------------------


class TestLoadCodelinksTable:
    def test_a_table_only_in_the_base_is_read_from_the_base(
        self, tmp_path: Path
    ) -> None:
        """A child with no ``[codelinks]`` inherits its base's table, and names the base
        as the table's origin."""
        _write(
            tmp_path,
            {
                "shared/ubproject.toml": "[codelinks]\nset_local_url = true\n",
                "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n'
                "[needs]\nid_required = true\n",
            },
        )

        table = load_codelinks_table(tmp_path / "docs" / "ubproject.toml")

        assert table is not None
        assert table.data == {"set_local_url": True}
        assert table.origin == tmp_path / "shared" / "ubproject.toml"
        assert table.named == tmp_path / "docs" / "ubproject.toml"
        assert table.inherited

    def test_a_child_table_replaces_the_base_table_whole(self, tmp_path: Path) -> None:
        """ubCode's rule: the nearest table is taken whole, so a key only the base sets
        is NOT inherited -- not even a project the child does not name."""
        _write(
            tmp_path,
            {
                "shared/ubproject.toml": "[codelinks]\nset_local_url = true\n"
                'outdir = "base_out"\n' + _project(name="q"),
                "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n'
                "[codelinks]\nset_remote_url = true\n" + _project(name="p"),
            },
        )

        table = load_codelinks_table(tmp_path / "docs" / "ubproject.toml")

        assert table is not None
        assert set(table.data) == {"set_remote_url", "projects"}
        projects = table.data["projects"]
        assert isinstance(projects, dict)
        assert set(projects) == {"p"}
        assert table.origin == tmp_path / "docs" / "ubproject.toml"
        assert not table.inherited

    def test_a_three_file_chain_takes_the_nearest_table(self, tmp_path: Path) -> None:
        """The table comes from the nearest file that HAS one, wherever it is."""
        _write(
            tmp_path,
            {
                "a/ubproject.toml": '[codelinks]\noutdir = "a"\n',
                "b/ubproject.toml": 'extend = "../a/ubproject.toml"\n'
                '[codelinks]\noutdir = "b"\n',
                "c/ubproject.toml": 'extend = "../b/ubproject.toml"\n',
            },
        )

        table = load_codelinks_table(tmp_path / "c" / "ubproject.toml")

        assert table is not None
        assert table.data == {"outdir": "b"}
        assert table.origin == tmp_path / "b" / "ubproject.toml"

    def test_no_table_anywhere_in_the_chain(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {
                "shared/ubproject.toml": "[needs]\nid_required = true\n",
                "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n',
            },
        )

        assert load_codelinks_table(tmp_path / "docs" / "ubproject.toml") is None

    def test_a_single_file_is_read_as_before(self, tmp_path: Path) -> None:
        path = tmp_path / "cl.toml"
        path.write_text('[codelinks]\noutdir = "x"\n', encoding="utf-8")

        table = load_codelinks_table(path)

        assert table is not None
        assert table.data == {"outdir": "x"}
        assert table.origin == table.named == path
        assert not table.inherited

    def test_a_base_codelinks_of_the_wrong_type_is_refused(
        self, tmp_path: Path
    ) -> None:
        """ubCode reads every file of the chain before it merges any, so a base whose
        ``codelinks`` is not a table is refused even where the child replaces it; the
        message names the base."""
        _write(
            tmp_path,
            {
                "shared/ubproject.toml": "codelinks = 1\n",
                "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n'
                '[codelinks]\noutdir = "x"\n',
            },
        )

        with pytest.raises(ProjectConfigError) as error:
            load_codelinks_table(tmp_path / "docs" / "ubproject.toml")

        assert str(error.value).startswith(
            f"{tmp_path / 'shared' / 'ubproject.toml'}: [codelinks] must be a table"
        )

    @pytest.mark.parametrize(
        ("files", "phrase"),
        [
            pytest.param(
                {"docs/ubproject.toml": 'extend = "../missing.toml"\n'},
                "missing.toml",
                id="missing-base",
            ),
            pytest.param(
                {
                    "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n',
                    "shared/ubproject.toml": 'extend = "../docs/ubproject.toml"\n',
                },
                "circular `extend`",
                id="cycle",
            ),
        ],
    )
    def test_a_chain_that_cannot_be_followed_is_refused(
        self, tmp_path: Path, files: dict[str, str], phrase: str
    ) -> None:
        _write(tmp_path, files)

        with pytest.raises(ProjectConfigError, match=phrase):
            load_codelinks_table(tmp_path / "docs" / "ubproject.toml")


# -- the Sphinx extension -----------------------------------------------------------------


def test_sphinx_anchors_an_inherited_table_at_the_base_directory(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
) -> None:
    """``src_dir = "./src"`` set in the base is the BASE's ``src``, not the one next to
    the named file, and the confval names the base, which is what the anchor reads."""
    srcdir = _docs(
        tmp_path,
        {
            "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n',
            "shared/ubproject.toml": _project(),
            "shared/src/a.py": _MARKER.format(tag="BASEDIR"),
            "docs/src/a.py": _MARKER.format(tag="NAMEDDIR"),
        },
    )
    app = make_app(srcdir=srcdir, freshenv=True)
    app.build()

    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "IMPL_BASEDIR" in html
    assert "IMPL_NAMEDDIR" not in html
    assert app.config.src_trace_config_from_toml == str(
        tmp_path / "shared" / "ubproject.toml"
    )
    assert _config_warnings(app) == []


def test_sphinx_a_child_table_replaces_the_base_table_whole(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
) -> None:
    """The child's ``[codelinks]`` is read alone: the base's ``set_local_url`` is not
    inherited, and the child's paths anchor at the child's directory as before."""
    srcdir = _docs(
        tmp_path,
        {
            "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n' + _project(),
            "shared/ubproject.toml": "[codelinks]\nset_local_url = true\n" + _project(),
            "shared/src/a.py": _MARKER.format(tag="BASEDIR"),
            "docs/src/a.py": _MARKER.format(tag="NAMEDDIR"),
        },
    )
    app = make_app(srcdir=srcdir, freshenv=True)
    app.build()

    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert "IMPL_NAMEDDIR" in html
    assert "IMPL_BASEDIR" not in html
    assert app.config.src_trace_set_local_url is False
    assert app.config.src_trace_config_from_toml == "ubproject.toml"


@pytest.mark.parametrize(
    ("files", "phrase"),
    [
        pytest.param(
            {"docs/ubproject.toml": 'extend = "../missing.toml"\n' + _project()},
            "missing.toml",
            id="missing-base",
        ),
        pytest.param(
            {
                "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n'
                + _project(),
                "shared/ubproject.toml": 'extend = "../docs/ubproject.toml"\n',
            },
            "circular `extend`",
            id="cycle",
        ),
    ],
)
def test_sphinx_a_chain_that_cannot_be_followed_warns(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
    files: dict[str, str],
    phrase: str,
) -> None:
    """The existing route for a file that cannot be read: one ``codelinks.config``
    warning, even for the default file, and the TOML is not applied."""
    srcdir = _docs(tmp_path, files, trace=False)
    app = make_app(srcdir=srcdir, freshenv=True)
    app.build()

    assert app.config.src_trace_projects == {}
    warnings = [w for w in build_warnings(app) if _LOAD_FAILED in w]
    assert len(warnings) == 1, build_warnings(app)
    assert phrase in warnings[0]


def test_sphinx_an_inherited_table_does_not_invalidate_an_incremental_build(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
) -> None:
    """The confval the loader sets is the same on every build, so an unchanged project
    reads no document again."""
    srcdir = _docs(
        tmp_path,
        {
            "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n',
            "shared/ubproject.toml": _project(),
            "shared/src/a.py": _MARKER.format(tag="BASEDIR"),
        },
    )
    first = make_app(srcdir=srcdir, freshenv=True)
    first.build()

    second = make_app(srcdir=srcdir)
    second.build()

    status = strip_colors(second._status.getvalue())
    # ``html_theme`` may be named: ``SphinxTestApp`` sets it after Sphinx compared the
    # configurations (see test_src_trace's incremental-build test)
    reported = re.search(
        r"The configuration has changed \(\d+ options?: (.*)\)", status
    )
    assert reported is None or "src_trace_" not in reported.group(1)
    assert "0 added, 0 changed, 0 removed" in status


# -- `codelinks analyse` ------------------------------------------------------------------


def _analyse(config: Path, outdir: Path, *options: str) -> tuple[int, str]:
    outdir.mkdir(exist_ok=True)
    result = runner.invoke(
        cli, ["analyse", str(config), "--outdir", str(outdir), *options]
    )
    return result.exit_code, result.output


def test_cli_anchors_an_inherited_table_at_the_base_directory(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n',
            "shared/ubproject.toml": _project(),
            "shared/src/a.py": "# @need-ids: BASEDIR_1\n",
            "docs/src/a.py": "# @need-ids: NAMEDDIR_1\n",
        },
    )

    exit_code, output = _analyse(tmp_path / "docs" / "ubproject.toml", tmp_path / "o")

    assert exit_code == 0, output
    marked = (tmp_path / "o" / "marked_content.json").read_text(encoding="utf-8")
    assert "BASEDIR_1" in marked
    assert "NAMEDDIR_1" not in marked
    assert set(json.loads(marked)) == {"p"}


def test_cli_a_child_table_replaces_the_base_table_whole(tmp_path: Path) -> None:
    """A project only the base declares is not inherited: the child's table is read
    alone, and its paths anchor at the child's directory as before."""
    _write(
        tmp_path,
        {
            "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n' + _project(),
            "shared/ubproject.toml": _project(name="q"),
            "shared/src/a.py": "# @need-ids: BASEDIR_1\n",
            "docs/src/a.py": "# @need-ids: NAMEDDIR_1\n",
        },
    )
    config = tmp_path / "docs" / "ubproject.toml"

    exit_code, output = _analyse(config, tmp_path / "o")
    assert exit_code == 0, output
    marked = (tmp_path / "o" / "marked_content.json").read_text(encoding="utf-8")
    assert "NAMEDDIR_1" in marked
    assert "BASEDIR_1" not in marked

    exit_code, output = _analyse(config, tmp_path / "o2", "--project", "q")
    assert exit_code == 2
    assert "not found" in output


def test_cli_a_chain_that_cannot_be_followed_is_a_bad_parameter(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        {
            "docs/ubproject.toml": 'extend = "../shared/ubproject.toml"\n' + _project(),
            "shared/ubproject.toml": 'extend = "../docs/ubproject.toml"\n',
        },
    )

    exit_code, output = _analyse(tmp_path / "docs" / "ubproject.toml", tmp_path / "o")

    assert exit_code == 2
    assert "circular" in output
    assert "Failed to load" not in output
