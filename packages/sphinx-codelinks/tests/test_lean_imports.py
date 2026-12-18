"""Importing sphinx-codelinks' package, its analysis layer and its CLI loads no Sphinx.

Two things start a fresh interpreter and pay for every module the import chain pulls in:

- the libclang audit (``test_preproc_compile_command_audit.py`` and
  ``test_no_compile_command_option_makes_the_parse_write_print_or_read_stdin``) runs each
  of its 1240 cases in a child process of its own, which imports
  ``sphinx_codelinks.analyse.preproc``'s ``compile_db`` and ``loader`` to filter one
  compile command and parse one file -- a parse of about a millisecond, behind an import
  that took half a second while ``sphinx_codelinks/__init__.py`` imported the Sphinx
  extension, and with it Sphinx, Sphinx-Needs, docutils and Jinja;
- the ``codelinks`` command, whose start-up paid the same before it parsed an argument.

So the package's ``setup`` is loaded only when it is asked for (Sphinx asks with
``getattr``, which a module ``__getattr__`` answers), ``logger.py`` imports Sphinx's
logging and nothing of typer at module level, ``config.py`` names Sphinx's classes
in annotations only, and jsonschema is imported by the ``check_schema`` methods that use
it. That ``extensions = ["sphinx_codelinks"]`` still loads the extension
is every Sphinx build of this suite, ``test_multiline_needs_render.py``'s
``extensions = ["sphinx_needs", "sphinx_codelinks", "myst_parser"]`` among them; that
``from sphinx_codelinks import setup`` still names it is
``test_setup_is_the_extension_setup`` below.

Each case imports in a fresh interpreter, because this process has long since imported
Sphinx, and reports what the import left in ``sys.modules``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

#: What none of these imports may load. jsonschema is only needed to check a
#: configuration, and imported where one is checked.
_HEAVY = ("sphinx", "sphinx_needs", "docutils", "typer", "jinja2", "jsonschema")

_PROBE = """
import importlib, json, sys
for name in sys.argv[1:]:
    importlib.import_module(name)
print(json.dumps(sorted({m.split(".")[0] for m in sys.modules})))
"""

_HAS_LIBCLANG = find_spec("clang") is not None


def _loaded_top_level(modules: list[str], cwd: Path) -> set[str]:
    process = subprocess.run(
        [sys.executable, "-c", _PROBE, *modules],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    return set(json.loads(process.stdout))


@pytest.mark.parametrize(
    ("modules", "allowed"),
    [
        pytest.param(["sphinx_codelinks"], (), id="package"),
        pytest.param(
            [
                "sphinx_codelinks",
                "sphinx_codelinks.config",
                "sphinx_codelinks.logger",
                "sphinx_codelinks.analyse.analyse",
            ],
            (),
            id="analysis",
        ),
        pytest.param(
            [
                "sphinx_codelinks.analyse.preproc.compile_db",
                "sphinx_codelinks.analyse.preproc.loader",
            ],
            (),
            id="libclang-audit-child",
            marks=pytest.mark.skipif(
                not _HAS_LIBCLANG, reason="the libclang engine is optional"
            ),
        ),
        # the CLI is typer's, so it may load typer; it needs nothing of Sphinx to start
        pytest.param(["sphinx_codelinks.cmd"], ("typer",), id="cli"),
    ],
)
def test_import_loads_no_sphinx(
    tmp_path: Path, modules: list[str], allowed: tuple[str, ...]
) -> None:
    """Importing these modules in a fresh interpreter leaves Sphinx, Sphinx-Needs,
    docutils, typer, Jinja and jsonschema out of ``sys.modules`` (typer allowed for the
    CLI)."""
    loaded = _loaded_top_level(modules, tmp_path)
    assert sorted(set(_HEAVY) - set(allowed) & loaded) == []


def test_setup_is_the_extension_setup() -> None:
    """``sphinx_codelinks.setup``, loaded on first access, is the Sphinx extension's
    ``setup``: the name Sphinx looks up after importing the module, and a public import
    (``from sphinx_codelinks import setup``)."""
    import sphinx_codelinks
    from sphinx_codelinks import setup
    from sphinx_codelinks.sphinx_extension.source_tracing import (
        setup as extension_setup,
    )

    assert setup is extension_setup
    assert sphinx_codelinks.setup is extension_setup
    assert "setup" in sphinx_codelinks.__all__
    with pytest.raises(AttributeError, match="no_such_name"):
        _ = sphinx_codelinks.no_such_name
