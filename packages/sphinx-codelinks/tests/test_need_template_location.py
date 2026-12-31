# @Test suite for where a traced need's template is reported, TEST_TEMPLATE_LOCATION_1, test, [IMPL_LNK_1]
"""What a need template lacks for a need ``src-trace`` creates is reported at the marker.

Sphinx-Needs reports it at the place the need is written (``needs.template_*``). For a
need written in source code that is the marker's file and line, the need's ``code`` hop,
and not the page's ``src-trace``, which can trace a whole tree.

Every case builds a copy of ``doc_test/need_id_refs`` (see ``test_need_id_refs``).
"""

from pathlib import Path

import pytest

from sphinx_needs_testkit import build_warnings

from .test_need_id_refs import _build, _json, _MakeApp, _project

#: ``refs.cpp`` with nothing to warn about
REFS = {"src/refs.cpp": "// @need-ids: REQ_001\nvoid implements_a() {}\n"}

TEMPLATES = {
    "docs/needs_templates/typo.need": "{{ typo }} {{ id }}\n",
    "docs/needs_templates/bad.need": "{% if %}\n",
}

#: one-line markers may name a template; line 4 holds the marker
ONE_LINE_TOML = (
    "\n[codelinks.projects.src.analyse.oneline_comment_style]\n"
    'start_sequence = "[["\n'
    'end_sequence = "]]"\n'
    "needs_fields = [\n"
    '  { name = "id" },\n'
    '  { name = "title" },\n'
    '  { name = "type", default = "impl" },\n'
    '  { name = "template", default = "" },\n'
    "]\n"
)
ONE_LINE = (
    "// first\nint x;\n\n// [[ IMPL_ONE, One, impl, {template} ]]\nvoid f() {{}}\n"
)

MULTI_LINE_TOML = "\n[codelinks.projects.src.analyse]\nget_multiline_needs = true\n"
#: line 5 opens the need
MULTI_LINE = (
    "// first\nint x;\n\n/*\n@need[rst] impl: Block\n:id: IMPL_BLOCK\n"
    ":template: {template}\n\nbody\n@endneed\n*/\nvoid f() {{}}\n"
)


@pytest.mark.parametrize(
    ("template", "code"),
    [
        ("gone", "template_missing"),
        ("typo", "template_undefined"),
        ("bad", "template_syntax"),
    ],
)
@pytest.mark.parametrize("marker", ["one-line", "multi-line"])
def test_a_template_is_reported_at_the_marker(
    tmp_path: Path, make_app: _MakeApp, marker: str, template: str, code: str
) -> None:
    """One warning, at the marker's file and line, and the need exists."""
    one_line = marker == "one-line"
    source = (ONE_LINE if one_line else MULTI_LINE).format(template=template)
    _project(
        tmp_path,
        toml_extra=ONE_LINE_TOML if one_line else MULTI_LINE_TOML,
        files={**REFS, **TEMPLATES, "src/deep/x.cpp": source},
    )
    app = _build(tmp_path, make_app)

    (warning,) = build_warnings(app)
    location, _, message = warning.partition(": WARNING: ")
    path, _, line = location.rpartition(":")
    assert Path(path).samefile(tmp_path / "src" / "deep" / "x.cpp"), path
    assert line == ("4" if one_line else "5")
    need_id = "IMPL_ONE" if one_line else "IMPL_BLOCK"
    assert f"The template {template!r} of need {need_id!r}" in message
    assert message.endswith(f"[needs.{code}]")
    assert need_id in _json(app)["needs"]
