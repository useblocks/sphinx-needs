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
