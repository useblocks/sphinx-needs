# The worked example of the needs from Doxygen comments (useblocks/ubcode#4630, the
# design's section 2): a header documents a group and a function, a source implements it.
extensions = ["sphinx_needs", "sphinx_codelinks"]
exclude_patterns = ["_build", "ubproject.toml"]
needs_from_toml = "ubproject.toml"
needs_build_json = True
