"""sphinx-mounts: mount external RST source trees into a Sphinx build."""

__version__ = "0.5.0"

from sphinx_mounts.api import mount_index, mounted_docnames
from sphinx_mounts.extension import setup

__all__ = [
    "__version__",
    "mount_index",
    "mounted_docnames",
    "setup",
]
