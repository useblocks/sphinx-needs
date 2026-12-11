"""``get_resolved_model``: when it answers, and that every key a configuration entry
accepts has its place in the model (the corpus ``resolved_model_conformance.toml`` pins
what it prints)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors

import sphinx_needs.api
from sphinx_needs._resolved_model import KEY_PLACES, rule_of
from sphinx_needs.api import get_resolved_model
from sphinx_needs.derive import parse_derive
from sphinx_needs.needs import (
    _NEED_TYPE_LINK_ENTRY_KEYS,
    EXTRA_LINK_ENTRY_KEYS,
    EXTRA_OPTION_ENTRY_KEYS,
    FIELD_ENTRY_KEYS,
    LINK_ENTRY_KEYS,
    NEED_TYPE_BACK_LINK_KEYS,
    NEED_TYPE_FIELD_KEYS,
    NEED_TYPE_TYPED_COUNT_KEYS,
)
from tests.test_resolved_model_conformance import check_defaults

#: The keys each kind of entry accepts, as the configuration's readers list them.
ACCEPTED = {
    "field": {*FIELD_ENTRY_KEYS, *EXTRA_OPTION_ENTRY_KEYS},
    "link_type": {*LINK_ENTRY_KEYS, *EXTRA_LINK_ENTRY_KEYS},
    "type_field": set(NEED_TYPE_FIELD_KEYS),
    "type_link": set(_NEED_TYPE_LINK_ENTRY_KEYS),
    "back_links": set(NEED_TYPE_BACK_LINK_KEYS),
    "typed_count": set(NEED_TYPE_TYPED_COUNT_KEYS),
}


def test_every_kind_of_entry_has_a_table():
    # the six kinds of entry the contract names (M4): a kind dropped from both tables
    # would otherwise pass
    assert set(ACCEPTED) == {
        "field",
        "link_type",
        "type_field",
        "type_link",
        "back_links",
        "typed_count",
    }
    assert set(KEY_PLACES) == set(ACCEPTED)


@pytest.mark.parametrize("kind", sorted(ACCEPTED))
def test_every_key_an_entry_accepts_has_one_place(kind: str):
    """A key an entry accepts is in ``declarations``, in ``presentation``, or not in the
    model with its reason (the contract's M4): a key added to a reader's list and to no
    place fails here, as does a place kept for a key no reader accepts any more."""
    places = KEY_PLACES[kind]
    assert sorted(ACCEPTED[kind] - set(places)) == [], "accepted, and in no place"
    assert sorted(set(places) - ACCEPTED[kind]) == [], "placed, and accepted nowhere"
    for key, place in places.items():
        assert place in ("declarations", "presentation") or (
            place.startswith("not in the model: ")
            and len(place) > len("not in the model: ")
        ), (kind, key)


def test_it_is_public():
    assert "get_resolved_model" in sphinx_needs.api.__all__


TOO_EARLY = (
    "get_resolved_model is available once sphinx-needs has built this build's "
    "schema, in its own 'env-before-read-docs' handler (priority 500): call it from "
    "an 'env-before-read-docs' handler at a priority above 500, or at a later event, "
    "up to 'build-finished' below priority 10000"
)


@pytest.mark.parametrize("loaded", [True, False])
def test_before_the_schema_it_raises(loaded: bool):
    """Without this build's schema there is no model; the error says when there is, and
    asks whether ``sphinx_needs`` is loaded when it is not."""
    app: Any = SimpleNamespace(
        extensions={"sphinx_needs": object()} if loaded else {},
        env=SimpleNamespace(),
    )
    with pytest.raises(RuntimeError) as err:
        get_resolved_model(app)
    assert str(err.value) == TOO_EARLY + (
        "" if loaded else " (is sphinx_needs in extensions?)"
    )


PROBE_EXT = '''\
"""Asks for the model at several events, and keeps the answers on the application."""

from sphinx_needs.api import get_resolved_model


def ask(event):
    def handler(app, *args):
        try:
            answer = get_resolved_model(app)
        except RuntimeError as err:
            answer = str(err)
        app.__dict__.setdefault("model_answers", {})[event] = answer
    return handler


def setup(app):
    app.connect("env-before-read-docs", ask("before@499"), priority=499)
    app.connect("env-before-read-docs", ask("before@501"), priority=501)
    app.connect("build-finished", ask("finished"))
    return {"parallel_read_safe": True}
'''

CONF = """\
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.modules.pop("probe_model_ext", None)
extensions = ["sphinx_needs", "probe_model_ext"]
needs_types = {
    "req": {"title": "Requirement", "prefix": "R_"},
    "sub": {"title": "Sub", "prefix": "S_", "inherits": "req"},
}
"""


def test_it_answers_from_the_schema_on_to_the_end_of_the_build(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """Before sphinx-needs builds the schema (``env-before-read-docs`` at 500) it raises;
    from then on, to ``build-finished``, it gives one model; after the build it raises
    again, as an application built again must not answer from the last build."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(CONF, encoding="utf-8")
    (srcdir / "probe_model_ext.py").write_text(PROBE_EXT, encoding="utf-8")
    (srcdir / "index.rst").write_text("Model\n=====\n", encoding="utf-8")
    app = make_app("html", srcdir=srcdir)
    app.build()
    answers = app.__dict__["model_answers"]
    assert answers["before@499"] == TOO_EARLY
    assert isinstance(answers["before@501"], dict)
    assert answers["finished"] == answers["before@501"]
    assert answers["finished"]["declarations"]["types"]["sub"] == {"inherits": "req"}
    with pytest.raises(RuntimeError):
        get_resolved_model(app)


def test_a_hash_after_derived_is_another_rule():
    """``hash`` with ``after = "derived"`` is held as another rule than without it
    (``after_derived``), and printed so; ubCode holds one rule, so no shared case
    writes it."""
    with_after = parse_derive(
        {"kind": "hash", "fields": ["title"], "after": "derived"}, on_link=False
    )
    without = parse_derive({"kind": "hash", "fields": ["title"]}, on_link=False)
    assert rule_of(with_after) == {
        "after": "derived",
        "fields": ["title"],
        "kind": "hash",
    }
    assert rule_of(without) == {"fields": ["title"], "kind": "hash"}


def _model_of(
    make_app: Callable[..., SphinxTestApp],
    srcdir: Path,
    toml: str,
    conf: str = "",
) -> tuple[dict[str, Any], str]:
    """The model of a project (its ``ubproject.toml``, and *conf* added to its
    ``conf.py``), read in ``build-finished``, and the warnings of its build."""
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\nneeds_from_toml = "ubproject.toml"\n' + conf,
        encoding="utf-8",
    )
    (srcdir / "ubproject.toml").write_text(toml, encoding="utf-8")
    (srcdir / "index.rst").write_text("Model\n=====\n", encoding="utf-8")
    app = make_app("html", srcdir=srcdir)
    seen: dict[str, Any] = {}

    def observe(app: Any, exception: Exception | None) -> None:
        if exception is None:
            seen["model"] = get_resolved_model(app)

    app.connect("build-finished", observe, priority=500)
    app.build()
    return seen["model"], strip_colors(app.warning.getvalue())


def test_a_refused_type_entry_whose_text_reads_alike_gives_the_type_no_entry(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The type's entry is refused (its schema changes the field's type), so the
    project-wide computed default is the one in force on the type, and the type has no
    entry, although the refused text reads as the same function."""
    model, warnings = _model_of(
        make_app,
        tmp_path / "src",
        """\
[needs.fields.owner]
schema = {type = "string"}
default = "[[copy('id')]]"

[needs.types.req]
title = "R"
prefix = "R_"

[needs.types.req.fields.owner]
default = "[[ copy( 'id' ) ]]"
schema = {type = "integer"}
""",
    )
    assert "needs_types['req'].fields['owner'] cannot be declared" in warnings
    assert model["declarations"]["types"]["req"] == {}
    assert (
        model["declarations"]["fields"]["owner"]["default_computed"] == "[[copy('id')]]"
    )


def test_a_refused_type_default_of_another_type_gives_the_type_no_entry(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A type's ``default = 5`` on a string field is refused: the type keeps the
    project-wide computed default, and has no entry."""
    model, warnings = _model_of(
        make_app,
        tmp_path / "src",
        """\
[needs.fields.owner]
schema = { type = "string" }
nullable = true
default = "[[copy('id')]]"

[needs.types.test]
title = "Test"
prefix = "T_"

[needs.types.test.fields.owner]
default = 5
""",
    )
    assert "needs_types['test'].fields['owner'] sets a 'default'" in warnings
    assert model["declarations"]["types"]["test"] == {}


def test_a_link_types_computed_default_is_the_text_in_force(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A ``needs_extra_links`` entry wins over the ``needs_links`` entry of the same
    name: its text is the one printed, although the other reads as the same
    function."""
    model, _warnings = _model_of(
        make_app,
        tmp_path / "src",
        '[needs.types.req]\ntitle = "R"\nprefix = "R_"\n',
        conf="""\
needs_links = {
    "checks": {
        "incoming": "checked by",
        "outgoing": "checks",
        "default": ["[[copy('id')]]"],
    }
}
needs_extra_links = [
    {
        "option": "checks",
        "incoming": "checked by",
        "outgoing": "checks",
        "default": ["[[ copy( 'id' ) ]]"],
    }
]
""",
    )
    assert model["declarations"]["link_types"]["checks"]["default_computed"] == [
        "[[ copy( 'id' ) ]]"
    ]


def test_a_services_generated_descriptions_are_not_printed(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A service registers its options as fields with a generated description,
    ``Added by service <name>``: not the author's, so not printed (M14)."""
    model, _warnings = _model_of(
        make_app,
        tmp_path / "src",
        '[needs.types.req]\ntitle = "R"\nprefix = "R_"\n',
        conf='needs_services = {"github-issues": {}}\n',
    )
    fields = model["declarations"]["fields"]
    assert "url" in fields
    assert {
        name: entry["description"]
        for name, entry in fields.items()
        if "description" in entry
    } == {}


def test_an_extension_field_derived_on_some_of_its_types_keeps_defaults_whole(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """An extension may declare a field on need types alone, derived on some of them
    (``add_field``'s ``types`` and ``derive_by_type``). The type without a rule holds
    the literal default, as its printed entry says: ``defaults`` lists it (the
    runner's check (i))."""
    model, _warnings = _model_of(
        make_app,
        tmp_path / "src",
        """\
[needs.types.a]
title = "A"
prefix = "A_"

[needs.types.b]
title = "B"
prefix = "B_"
""",
        conf="""\
def setup(app):
    from sphinx_needs.api import add_field

    add_field(
        "x",
        "an extension field",
        schema={"type": "integer"},
        default=5,
        types=["a", "b"],
        derive_by_type={"a": {"kind": "count", "over": "links"}},
    )
""",
    )
    assert "derive" in model["declarations"]["types"]["a"]["fields"]["x"]
    assert model["declarations"]["types"]["b"]["fields"]["x"]["default"] == 5
    assert check_defaults(model) == []
    assert model["defaults"]["b"]["fields"]["x"] == 5
    assert "x" not in model["defaults"]["a"]["fields"]


OWNER = """\
[needs.types.req]
title = "R"
prefix = "R_"
"""


def test_a_global_options_computed_default_and_predicate_are_printed_as_written(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """``needs_global_options`` (``conf.py`` only) sets a field's computed default and
    a computed predicate value: each is in force, so each is printed as written."""
    model, _warnings = _model_of(
        make_app,
        tmp_path / "src",
        OWNER
        + """
[needs.fields.owner]
schema = { type = "string" }
nullable = true
""",
        conf="""\
needs_global_options = {
    "owner": {
        "default": "[[ copy('id') ]]",
        "predicates": [("type == 'req'", "[[copy( 'title' )]]")],
    }
}
""",
    )
    owner = model["declarations"]["fields"]["owner"]
    assert owner["default_computed"] == "[[ copy('id') ]]"
    assert owner["predicates"] == [
        ["type == 'req'", {"computed": "[[copy( 'title' )]]"}]
    ]


ADD_OWNER = """\
def setup(app):
    from sphinx_needs.api import add_field

    add_field(
        "owner",
        "an extension field",
        schema={{"type": "string"}},
        nullable=True,
        {keyword},
    )
"""


def test_a_refused_global_default_leaves_the_text_in_force(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A ``needs_global_options`` default the field refuses is not set, so the
    extension's computed default stays in force, and its text is the one printed."""
    model, warnings = _model_of(
        make_app,
        tmp_path / "src",
        OWNER,
        conf='needs_global_options = {"owner": {"default": 5}}\n'
        + ADD_OWNER.format(keyword="default=\"[[copy('id')]]\""),
    )
    assert "needs_global_options['owner']['default'] value is incorrect" in warnings
    assert (
        model["declarations"]["fields"]["owner"]["default_computed"] == "[[copy('id')]]"
    )


def test_refused_global_predicates_leave_the_texts_in_force(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """``needs_global_options`` predicates the field refuses (an empty filter) are not
    set, so the extension's predicates stay in force, and their texts are printed."""
    model, warnings = _model_of(
        make_app,
        tmp_path / "src",
        OWNER,
        conf='needs_global_options = {"owner": {"predicates": [("", "[[copy(\'id\')]]")]}}\n'
        + ADD_OWNER.format(
            keyword="predicates=[(\"type == 'req'\", \"[[copy('title')]]\")]"
        ),
    )
    assert "needs_global_options['owner']['predicates'] value is incorrect" in warnings
    assert model["declarations"]["fields"]["owner"]["predicates"] == [
        ["type == 'req'", {"computed": "[[copy('title')]]"}]
    ]


def test_a_predicate_whose_value_reads_as_no_value_is_dropped_with_its_text(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """A predicate pair whose value reads as no value (``None``: ``conf.py`` only, as
    TOML has no null) is dropped where it is set; the texts printed stay aligned with
    the pairs held, so the one left prints its own text."""
    model, _warnings = _model_of(
        make_app,
        tmp_path / "src",
        OWNER,
        conf="""\
needs_fields = {
    "owner": {
        "schema": {"type": "string"},
        "nullable": True,
        "predicates": [("type == 'x'", None), ("type == 'req'", "[[copy('id')]]")],
    }
}
""",
    )
    assert model["declarations"]["fields"]["owner"]["predicates"] == [
        ["type == 'req'", {"computed": "[[copy('id')]]"}]
    ]


NESTED_EXT = '''\
"""Asks for the model, builds another project, and asks again."""

from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace

from sphinx_needs.api import get_resolved_model

OTHER = {other!r}


def before(app, exception):
    app.__dict__["model_before"] = get_resolved_model(app)


def build_other(app, exception):
    with docutils_namespace():
        other = Sphinx(
            OTHER, OTHER, OTHER + "/_build", OTHER + "/_build/.doctrees", "html",
            status=None, warning=None, freshenv=True,
        )
        other.build()


def after(app, exception):
    app.__dict__["model_after"] = get_resolved_model(app)


def setup(app):
    app.connect("build-finished", before, priority=300)
    app.connect("build-finished", build_other, priority=400)
    app.connect("build-finished", after, priority=500)
    return {{"parallel_read_safe": True}}
'''


def test_another_build_in_the_window_does_not_change_the_model(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
):
    """The parent map and the authored values are this build's, kept with its schema
    on the application: a project built inside the window (an in-process tool, a test)
    does not change the first application's model."""
    other = tmp_path / "other"
    other.mkdir()
    (other / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n'
        "needs_types = {\n"
        '    "alpha": {"title": "Alpha", "prefix": "A_"},\n'
        '    "beta": {"title": "Beta", "prefix": "B_", "inherits": "alpha"},\n'
        '    "gamma": {"title": "Gamma", "prefix": "G_", "inherits": "beta"},\n'
        "}\n",
        encoding="utf-8",
    )
    (other / "index.rst").write_text("Other\n=====\n", encoding="utf-8")
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        CONF.replace("probe_model_ext", "nested_model_ext"), encoding="utf-8"
    )
    (srcdir / "nested_model_ext.py").write_text(
        NESTED_EXT.format(other=str(other)), encoding="utf-8"
    )
    (srcdir / "index.rst").write_text("Model\n=====\n", encoding="utf-8")
    app = make_app("html", srcdir=srcdir)
    app.build()
    before, after = app.__dict__["model_before"], app.__dict__["model_after"]
    assert before["declarations"]["types"]["sub"] == {"inherits": "req"}
    assert after == before
