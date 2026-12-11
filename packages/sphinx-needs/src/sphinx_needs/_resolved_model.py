"""The resolved model of a build: per need type, what its fields and link types may hold.

A stub: the shared corpus ``tests/fixtures/resolved_model_conformance.toml`` and its
runner come first, and are red on it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from sphinx.application import Sphinx

    from sphinx_needs.config import NeedsSphinxConfig
    from sphinx_needs.derive import Derive
    from sphinx_needs.needs_schema import FieldsSchema

__all__ = ("KEY_PLACES", "get_resolved_model")

#: Where each key a configuration entry may carry goes in the model: none yet.
KEY_PLACES: Final[Mapping[str, Mapping[str, str]]] = {}


def get_resolved_model(app: Sphinx) -> dict[str, Any]:
    """The resolved model of this build: empty, for now."""
    return {
        "declarations": {"id_regex": "", "fields": {}, "link_types": {}, "types": {}},
        "defaults": {},
        "presentation": {"types": {}, "link_types": {}, "styles": {}},
    }


def rule_of(rule: Derive) -> dict[str, Any]:
    """A ``derive`` rule: none printed yet."""
    return {}


class _Printer:
    """The model of one build: nothing printed yet."""

    def __init__(
        self,
        schema: FieldsSchema,
        needs_config: NeedsSphinxConfig,
        parents: Mapping[str, str],
    ) -> None:
        self.schema = schema

    def entry(self, need_type: str | None, name: str) -> dict[str, Any]:
        """One entry: empty."""
        return {}
