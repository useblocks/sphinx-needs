# Needs from Doxygen comments over a header and its source, each traced by a directive
# of its own: groups, nested groups, trace lists, @need_id, an unimplemented declaration.
extensions = ["sphinx_needs", "sphinx_codelinks"]
exclude_patterns = ["_build", "ubproject.toml"]
needs_from_toml = "ubproject.toml"
needs_build_json = True
