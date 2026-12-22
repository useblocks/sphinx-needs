"""The shared reader for ``ubproject.toml`` and its variant data.

One implementation of the parts of ``ubproject.toml`` that more than one tool reads -- the
sphinx-needs family of Sphinx extensions and their command lines, which will depend on it,
and ubCode, which is to be held to the same behaviour through the conformance corpus in
this package's tests. Standard library only, plus the TOML 1.1 backport below Python
3.15: no Sphinx, no docutils, no sibling distribution.

It decides no policy. Discovery (walk up or read the ``confdir``), whether a finding is
worth a warning, and how ``-D`` / ``-c`` on a command line interact with the file are each
consumer's to decide -- except a variant data file taken from a command line, which
``read_variants`` applies for every consumer alike (``data_file_override``: it swaps
the file, never the table). This package returns what it found and raises
:class:`ProjectConfigError` for what it cannot accept.

A project file may ``extend`` another: :func:`load_project` reads the chain,
:meth:`ProjectChain.merge` folds it with ubCode's rule for each table the family reads and
records where each value came from, and :func:`read_project_variants` reads the variant
data across it.
"""

from ub_project.extend import (
    EXTEND_KEY,
    MERGE_RULES,
    KeyPath,
    Merge,
    MergedProject,
    ProjectChain,
    ProjectFile,
    Rule,
    check_types,
    load_project,
)
from ub_project.project import (
    DEFAULT_FILENAME,
    ProjectConfigError,
    anchor,
    find_project_config,
    load_toml,
    loads_toml,
    select_table,
    table_path,
)
from ub_project.variant_data import (
    deep_merge,
    load_variant_data_file,
    resolve_variant_data,
    validate_variant_data,
)
from ub_project.variants import (
    NO_DATA_FILE,
    VARIANT_DATA_LEGACY_LOCATION,
    VARIANT_DATA_LOCATION,
    VARIANTS_UNKNOWN_KEY,
    Diagnostic,
    NoDataFile,
    VariantsResult,
    read_project_variants,
    read_variants,
)

__version__ = "1.4.0"

__all__ = [
    "DEFAULT_FILENAME",
    "EXTEND_KEY",
    "MERGE_RULES",
    "NO_DATA_FILE",
    "VARIANTS_UNKNOWN_KEY",
    "VARIANT_DATA_LEGACY_LOCATION",
    "VARIANT_DATA_LOCATION",
    "Diagnostic",
    "KeyPath",
    "Merge",
    "MergedProject",
    "NoDataFile",
    "ProjectChain",
    "ProjectConfigError",
    "ProjectFile",
    "Rule",
    "VariantsResult",
    "__version__",
    "anchor",
    "check_types",
    "deep_merge",
    "find_project_config",
    "load_project",
    "load_toml",
    "load_variant_data_file",
    "loads_toml",
    "read_project_variants",
    "read_variants",
    "resolve_variant_data",
    "select_table",
    "table_path",
    "validate_variant_data",
]
