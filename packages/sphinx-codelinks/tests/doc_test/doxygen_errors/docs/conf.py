# Needs from Doxygen comments that go wrong: an undeclared need type and link type,
# derived IDs that collide, a repeated explicit ID, a group defined twice, an ID the
# project's id_regex refuses, and comments the extraction warns about.
extensions = ["sphinx_needs", "sphinx_codelinks"]
exclude_patterns = ["_build"]
needs_from_toml = "ubproject.toml"
needs_build_json = True
