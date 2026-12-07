import pkgutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import sphinx_needs

#: How many interpreters import at once. Each import is a fresh process doing its own
#: work (most of it ``import sphinx.application``), so a few at a time shorten the
#: test without crowding the other test workers it shares the machine with
_WORKERS = 4


def _modules() -> list[str]:
    """Every module and package of sphinx_needs, by its dotted name."""
    return [
        name
        for _, name, _ in pkgutil.walk_packages(
            sphinx_needs.__path__, prefix="sphinx_needs."
        )
    ]


def _import_alone(name: str) -> subprocess.CompletedProcess[str]:
    """Import *name* as the first thing a new Python interpreter does."""
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import importlib; importlib.import_module(" + repr(name) + ")",
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_no_circular_imports():
    """
    Test for circular imports in the sphinx_needs package.

    Each package is tested isolated by importing it into a
    new Python interpreter. The interpreters run a few at a time, and every module
    that fails to import is named with its stderr, not only the first.
    """
    names = _modules()
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        results = list(pool.map(_import_alone, names))
    failures = [
        f"{name} (exit {result.returncode}):\n{result.stderr}"
        for name, result in zip(names, results, strict=True)
        if result.returncode != 0
    ]
    assert failures == [], "\n".join(failures)
