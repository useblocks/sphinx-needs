"""CodeLinks source code analyser"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sphinx_codelinks.sphinx_extension.source_tracing import setup

__version__ = "2.3.0"

__all__ = [
    "__version__",
    "setup",
]


def __getattr__(name: str) -> object:
    # `setup` is imported on first access (Sphinx looks it up with `getattr` once it has
    # imported the module), so importing the package, its analysis layer or the CLI does
    # not import the Sphinx extension, and with it Sphinx and Sphinx-Needs: a fresh
    # interpreter pays about 0.3 s less (tests/test_lean_imports.py)
    if name == "setup":
        from sphinx_codelinks.sphinx_extension.source_tracing import setup

        return setup
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
