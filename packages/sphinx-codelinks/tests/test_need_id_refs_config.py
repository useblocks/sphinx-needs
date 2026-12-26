# @Test suite for the ref_url_field configuration, TEST_NEED_ID_REFS_CONFIG_1, test, [IMPL_LNK_1]
"""``ref_url_field``: ubCode's per-project key, accepted by both readers, and its gate."""

from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp

import sphinx_codelinks.config as codelinks_config
from sphinx_codelinks.config import (
    CodeLinksConfig,
    check_configuration,
    generate_project_configs,
    need_id_refs_marker_fields,
)
from sphinx_needs_testkit import assert_no_warnings

_TOML_HEAD = "[codelinks]\nset_remote_url = true\n\n"
_PROJECT = (
    "[codelinks.projects.p]\n"
    'remote_url_pattern = "https://example.com/{commit}/{path}#L{line}"\n'
    "EXTRA"
    "[codelinks.projects.p.source_discover]\n"
    'src_dir = "./src"\n'
)


def _project(root: Path, *, toml: str | None = None, conf_extra: str = "") -> Path:
    (root / "conf.py").write_text(
        "extensions = ['sphinx_needs', 'sphinx_codelinks']\n"
        "exclude_patterns = ['_build']\n" + conf_extra,
        encoding="utf-8",
    )
    (root / "index.rst").write_text("T\n=\n", encoding="utf-8")
    (root / "src").mkdir()
    if toml is not None:
        (root / "ubproject.toml").write_text(toml, encoding="utf-8")
    return root


def test_toml_accepts_ref_url_field(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """ubCode's ``ref_url_field`` in a shared ``ubproject.toml`` is no longer a hard
    error (``Additional properties are not allowed ('ref_url_field' was unexpected)``)."""
    _project(
        tmp_path,
        toml=_TOML_HEAD + _PROJECT.replace("EXTRA", 'ref_url_field = "impl_url"\n'),
    )
    app = make_app(srcdir=tmp_path, freshenv=True)
    app.build()

    assert_no_warnings(app)
    assert app.config.src_trace_projects["p"]["ref_url_field"] == "impl_url"
    assert "impl_url" in app.config.needs_string_links


def test_conf_py_accepts_ref_url_field(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    _project(
        tmp_path,
        conf_extra=(
            "src_trace_config_from_toml = None\n"
            "src_trace_set_remote_url = True\n"
            "src_trace_projects = {'p': {\n"
            "    'remote_url_pattern': 'https://example.com/{commit}/{path}#L{line}',\n"
            "    'ref_url_field': 'impl_url',\n"
            "    'source_discover': {'src_dir': './src'},\n"
            "}}\n"
        ),
    )
    app = make_app(srcdir=tmp_path, freshenv=True)
    app.build()

    assert_no_warnings(app)
    assert "impl_url" in app.config.needs_string_links


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param(5, "ref_url_field must be a string", id="not-a-string"),
        pytest.param(
            "remote-url",
            "ref_url_field 'remote-url' must differ from local_url_field and "
            "remote_url_field",
            id="the-remote-url-field",
        ),
    ],
)
def test_invalid_ref_url_field_is_a_configuration_error(
    value: object, error: str
) -> None:
    projects = {
        "p": {
            "remote_url_pattern": "https://example.com/{path}",
            "ref_url_field": value,
            "source_discover": {"src_dir": "./src"},
        }
    }
    generate_project_configs(projects)  # ty: ignore[invalid-argument-type]
    config = CodeLinksConfig(set_remote_url=True, projects=projects)  # ty: ignore[invalid-argument-type]

    errors = check_configuration(config)
    assert errors == ["Project 'p' has the following errors:", error]


def _gate(
    *,
    set_remote_url: bool = True,
    set_local_url: bool = False,
    project: dict[str, object] | None = None,
) -> dict[str, str]:
    project_config: dict[str, object] = {
        "remote_url_pattern": "https://example.com/{path}",
        "source_discover": {"src_dir": "./src"},
        **(project or {}),
    }
    projects = {"p": project_config}
    generate_project_configs(projects)  # ty: ignore[invalid-argument-type]
    config = CodeLinksConfig(
        set_remote_url=set_remote_url,
        set_local_url=set_local_url,
        projects=projects,  # ty: ignore[invalid-argument-type]
    )
    return need_id_refs_marker_fields(config, config.projects["p"])


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        pytest.param({}, {"@need-ids:": "code_url"}, id="default-field"),
        pytest.param(
            {"set_remote_url": False, "set_local_url": True},
            {"@need-ids:": "code_url"},
            id="local-urls-only",
        ),
        pytest.param({"set_remote_url": False}, {}, id="no-urls"),
        pytest.param({"project": {"ref_url_field": ""}}, {}, id="empty-field"),
        pytest.param(
            {"project": {"ref_url_field": "test_url"}},
            {"@need-ids:": "test_url"},
            id="named-field",
        ),
        pytest.param(
            {"project": {"analyse": {"get_need_id_refs": False}}},
            {},
            id="refs-not-extracted",
        ),
        pytest.param(
            {"project": {"analyse": {"need_id_refs": {"markers": []}}}},
            {},
            id="no-markers",
        ),
    ],
)
def test_attach_gate(kwargs: dict[str, object], expected: dict[str, str]) -> None:
    """ubCode's gate: URLs on, references extracted, a marker, and a non-empty field."""
    assert _gate(**kwargs) == expected  # ty: ignore[invalid-argument-type]


#: the one warning for equal URL field names with both kinds on (#2709)
EQUAL_URL_FIELDS = (
    'remote_url_field and local_url_field are both "url"; the remote URL is written '
    "to it and the local URL is not. Give local_url_field another name to keep both"
)


@pytest.mark.parametrize(
    ("set_remote_url", "set_local_url", "remote", "local", "warning", "local_field"),
    [
        pytest.param(True, True, "url", "url", EQUAL_URL_FIELDS, None, id="both-equal"),
        pytest.param(True, True, "remote", "local", None, "local", id="both-distinct"),
        pytest.param(False, True, "url", "url", None, "url", id="local-only-equal"),
        pytest.param(True, False, "url", "url", None, None, id="remote-only-equal"),
        pytest.param(False, False, "url", "url", None, None, id="neither"),
    ],
)
def test_equal_url_fields_keep_the_remote_one(
    set_remote_url: bool,
    set_local_url: bool,
    remote: str,
    local: str,
    warning: str | None,
    local_field: str | None,
) -> None:
    """``remote_url_field`` equal to ``local_url_field`` with both URL kinds on: one
    warning naming both settings, and no local field -- the remote URL is written to
    the shared name (#2709). With one kind off, the shared name is no conflict."""
    config = CodeLinksConfig(
        set_remote_url=set_remote_url,
        set_local_url=set_local_url,
        remote_url_field=remote,
        local_url_field=local,
    )

    assert codelinks_config.url_fields_warning(config) == warning
    assert codelinks_config.effective_local_url_field(config) == local_field
