project = "nestwriter"
extensions = ["sphinx_needs", "myst_parser"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
needs_build_json = True
needs_reproducible_json = True
needs_id_regex = "^[A-Z0-9_]{3,}"
exclude_patterns = ["_build"]
version = "1.0"
