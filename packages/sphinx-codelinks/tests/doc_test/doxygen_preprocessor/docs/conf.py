# Needs from Doxygen comments under [preprocessor]: only the blocks of the arms the
# preprocessor compiles become needs; definitions are read in every arm.
extensions = ["sphinx_needs", "sphinx_codelinks"]
exclude_patterns = ["_build"]
needs_from_toml = "ubproject.toml"
needs_build_json = True
