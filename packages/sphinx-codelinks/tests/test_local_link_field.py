"""The local-link field named to sphinx-needs.

sphinx-codelinks registers its local-link field (``local_url_field``) only where
``set_local_url`` is on, and names it to sphinx-needs beside that registration, by a
private call of ``sphinx_needs._needsfile_draft``: the needs.json draft "2a3" leaves the
field out of every record, since its value is a path into the writing project's own html
output. The call is guarded, so that sphinx-codelinks keeps working against a
sphinx-needs that has no such call (its floor, 9.4.0, has none).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs import _needsfile_draft
from sphinx_needs.data import SphinxNeedsData


def _project(tmp_path: Path, table: str) -> Path:
    srcdir = tmp_path / "docs"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        'extensions = ["sphinx_needs", "sphinx_codelinks"]\n'
        'src_trace_config_from_toml = "ubproject.toml"\n',
        encoding="utf-8",
    )
    (srcdir / "ubproject.toml").write_text(table, encoding="utf-8")
    (srcdir / "index.rst").write_text("Index\n=====\n", encoding="utf-8")
    return srcdir


@pytest.mark.parametrize(
    ("table", "named"),
    [
        pytest.param("[codelinks]\nset_local_url = true\n", "local-url", id="default"),
        pytest.param(
            '[codelinks]\nset_local_url = true\nlocal_url_field = "own-url"\n',
            "own-url",
            id="a-field-of-its-own",
        ),
        pytest.param("[codelinks]\nset_local_url = false\n", None, id="off"),
        pytest.param(
            '[codelinks]\nset_local_url = false\nlocal_url_field = "own-url"\n',
            None,
            id="off-with-a-field",
        ),
    ],
)
def test_the_local_link_field_is_named_to_sphinx_needs(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    table: str,
    named: str | None,
) -> None:
    """The field sphinx-codelinks registers as its local-link field is the one the
    application names to sphinx-needs; with the local link off, none is named."""
    app = make_app(srcdir=_project(tmp_path, table), freshenv=True)
    assert _needsfile_draft._local_link_field(app) == named


def test_a_sphinx_needs_without_the_call_is_left_alone(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Against a sphinx-needs that has no private call (the published 9.4.0), the
    registration is unchanged and the build works: the call is looked up, never
    assumed."""
    monkeypatch.delattr(_needsfile_draft, "_name_local_link_field", raising=False)
    app = make_app(
        srcdir=_project(tmp_path, "[codelinks]\nset_local_url = true\n"),
        freshenv=True,
    )
    app.build()
    assert getattr(_needsfile_draft, "_name_local_link_field", None) is None
    schema = SphinxNeedsData(app.env).get_schema()
    assert schema.get_extra_field("local-url") is not None
