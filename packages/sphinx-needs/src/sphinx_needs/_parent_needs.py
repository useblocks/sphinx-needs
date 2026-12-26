"""A need has at most one parent (#2661).

A need written inside another need is its child: the need it is written in is its
parent, whatever else is stated for it. A need written in no need may state its
parent, on its directive (``:parent_needs:``), through a ``needextend``, or in the
record a ``needimport`` reads; the parent kept is the first as written. Each place a
need's parent is given decides it there, so every later reader (a ``needextend``
filter included) sees the decided value:

- the directive's option, where the need is read (:func:`settle_read_parent`, called
  by ``analyse_need_locations``);
- a record's parents, where the import keeps them (:func:`keep_first_record_parent`,
  called by ``needimport``);
- a ``needextend``, where it is applied (:func:`extend_parent`, called by
  ``extend_needs_data``);
- a value still holding more than one parent once the link fields are computed (a
  ``[[…]]`` value, or a need made with no node), at the barrier before the back links
  are built (:func:`settle_computed_parents`).

Then :func:`report_parent_cycles` reports each need that is its own ancestor, its
values as stated. A need of another project (``needs_external_needs``) is never
decided nor reported: it keeps what its record states.

Each decision that drops a parent is one ``needs.parent_needs`` warning, located at
the need, as a link's finding is. The option's and the record's are read-time
warnings, as every other warning of a need directive or a ``needimport`` is: a
rebuild that does not read the page again does not repeat them. A needextend's, the
barrier's and a cycle's are repeated on every build, as a dead link's is.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Final

from sphinx_needs.data import ExtendType
from sphinx_needs.functions.order import strongly_connected
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem, NeedLink
from sphinx_needs.needs_schema import LinksFunctionArray, LinksLiteralValue

if TYPE_CHECKING:
    from sphinx_needs.functions.functions import DynamicFunctionParsed
    from sphinx_needs.variant_data import VariantDataParsed
    from sphinx_needs.variants import VariantFunctionParsed

    Item = NeedLink | DynamicFunctionParsed | VariantFunctionParsed | VariantDataParsed

LOGGER = get_logger(__name__)

#: The link type that holds a need's parent.
PARENT_NEEDS: Final = "parent_needs"


def _shown(item: Item) -> str:
    """An item of a stated parent, as a warning names it."""
    if isinstance(item, NeedLink):
        return f"'{item.to_link_string()}'"
    return "a computed value"


def _listed(items: Sequence[Item]) -> str:
    return ", ".join(_shown(item) for item in items)


def _the_parents(items: Sequence[Item]) -> str:
    """``the parent 'A'``, ``a computed parent``, or ``the parents 'A', 'B'``."""
    if len(items) == 1 and not isinstance(items[0], NeedLink):
        return "a computed parent"
    return f"the parent{'s' if len(items) > 1 else ''} {_listed(items)}"


#: The most needs of a cycle a warning names: a longer cycle is named in part, and by
#: its length, so that its warnings (one per need) stay short.
CYCLE_NAMED: Final = 10


def _cycle_named(cycle: Sequence[str]) -> str:
    """A cycle ``[a, b, …, a]``, as a warning names it."""
    members = len(cycle) - 1
    if members <= CYCLE_NAMED:
        return " -> ".join(cycle)
    return f"{' -> '.join(cycle[:CYCLE_NAMED])} -> … ({members} needs)"


def _distinct(items: Iterable[Item]) -> list[Item]:
    """The items, each need named once: the first item naming a need id stands for
    every later one naming it (a part or a condition of the same need is the same
    parent); a computed item is its own."""
    seen: set[str] = set()
    kept: list[Item] = []
    for item in items:
        if isinstance(item, NeedLink):
            if item.id in seen:
                continue
            seen.add(item.id)
        kept.append(item)
    return kept


def _warn(need: NeedItem, message: str) -> None:
    """One ``needs.parent_needs`` warning, at the need (none for a need with no
    document)."""
    docname = need["docname"]
    log_warning(
        LOGGER,
        message,
        "parent_needs",
        location=None if docname is None else (docname, need["lineno"]),
    )


def _written(need: NeedItem) -> tuple[Item, ...]:
    """What the need holds for its parent, as written: a computed value whole, else
    its links."""
    computed = need._dynamic_fields.get(PARENT_NEEDS)
    if isinstance(computed, LinksFunctionArray):
        return computed.value
    return tuple(need.get_links(PARENT_NEEDS, as_str=False))


def _keep(need: NeedItem, item: Item | None) -> None:
    """Set the need's parent to ``item`` alone (``None``: no parent)."""
    if item is None or isinstance(item, NeedLink):
        need._dynamic_fields.pop(PARENT_NEEDS, None)
        need[PARENT_NEEDS] = [] if item is None else [item]
    else:
        # computed where the link fields are; until then, no parent
        need._dynamic_fields[PARENT_NEEDS] = LinksFunctionArray((item,))
        need[PARENT_NEEDS] = []


def settle_read_parent(
    need: NeedItem,
    *,
    nested_in: str | None,
    stated: bool,
    record: Sequence[str] | None,
) -> None:
    """Decide a need's parent where its place is read.

    :param nested_in: The id of the need it is written in, if any.
    :param stated: Whether its directive writes ``:parent_needs:``.
    :param record: The record parents an import kept for it
        (:func:`keep_first_record_parent`): the need is then not nested.
    """
    if record:
        need._set_nested_in(None)
        need[PARENT_NEEDS] = list(record)
        return
    need._set_nested_in(nested_in)
    if not stated:
        # a configured default or an API value is dropped, as it always was
        need[PARENT_NEEDS] = [] if nested_in is None else [nested_in]
        return
    written = _written(need)
    if nested_in is not None:
        _keep(need, NeedLink(id=nested_in))
        if any(
            not (isinstance(item, NeedLink) and item.id == nested_in)
            for item in written
        ):
            _warn(
                need,
                f"Need '{need.id}' is written in '{nested_in}' and states "
                f"{_the_parents(written)}: it keeps '{nested_in}', the need it is "
                "written in",
            )
        return
    distinct = _distinct(written)
    _keep(need, distinct[0] if distinct else None)
    if len(distinct) > 1:
        _warn(
            need,
            f"Need '{need.id}' states more than one parent ({_listed(written)}): it "
            f"keeps the first, {_shown(distinct[0])}",
        )


def keep_first_record_parent(need: NeedItem, parents: Sequence[str]) -> list[str]:
    """The record parents an import keeps for a need: of those it keeps
    (``parents``, as the record lists them), the first. More than one is reported."""
    distinct = list(dict.fromkeys(parents))
    if len(distinct) > 1:
        _warn(
            need,
            f"Need '{need.id}' is imported with more than one parent "
            f"({', '.join(repr(p) for p in parents)}): it keeps the first, "
            f"'{distinct[0]}'",
        )
    return distinct[:1]


def extend_parent(
    need: NeedItem,
    etype: ExtendType,
    value: LinksLiteralValue | LinksFunctionArray,
    where: str,
) -> bool:
    """Apply one ``needextend`` modification of ``parent_needs`` to a need that is
    not external.

    On a need written in another, anything that would leave a parent other than that
    need is refused, and reported. On a need written in no need, a replace keeps the
    first parent it gives, an append keeps the parent the need has (else the first it
    gives), and a delete removes the parent; each parent dropped is reported, once
    for the modification. An append onto a computed (``[[…]]``) parent is added to it
    and decided once it is computed (:func:`settle_computed_parents`): the need keeps
    the first parent it computes, else the first appended. An append of nothing
    changes nothing.

    :param where: The needextend, as the warning names it (``docname:line``).
    :return: Whether the modification was applied: false where it is refused, and
        reported; a modification that leaves the parent the need has is applied.
    """
    items: Sequence[Item] = value.value
    if etype is ExtendType.APPEND and not items:
        return True  # nothing is appended
    is_delete = etype is ExtendType.DELETE or (
        etype is ExtendType.REPLACE and not items
    )
    if (nested_in := need.nested_in) is not None:
        if is_delete:
            change = "deletes its parent"
        elif all(isinstance(item, NeedLink) and item.id == nested_in for item in items):
            return True  # the need it is written in: nothing changes
        elif etype is ExtendType.APPEND:
            change = f"appends {_the_parents(items)}"
        else:
            change = f"replaces its parent with {_listed(items)}"
        _warn(
            need,
            f"Need '{need.id}' is written in '{nested_in}' and a needextend ({where}) "
            f"{change}: it keeps '{nested_in}', the need it is written in",
        )
        return False
    if is_delete:
        _keep(need, None)
        return True
    computed = need._dynamic_fields.get(PARENT_NEEDS)
    if etype is ExtendType.APPEND and isinstance(computed, LinksFunctionArray):
        # what a computed parent gives is known once it is computed: the appended ids
        # follow it, and the barrier keeps the first
        need._dynamic_fields[PARENT_NEEDS] = LinksFunctionArray(
            (*computed.value, *(item for item in items if item not in computed.value))
        )
        need[PARENT_NEEDS] = []
        return True
    current = _written(need)
    if etype is ExtendType.APPEND and current:
        known = {item.id for item in current if isinstance(item, NeedLink)}
        added = [
            item
            for item in items
            if not (isinstance(item, NeedLink) and item.id in known)
        ]
        if added:
            _warn(
                need,
                f"Need '{need.id}' has the parent {_shown(current[0])} and a needextend "
                f"({where}) appends {_the_parents(added)}: it keeps "
                f"{_shown(current[0])}",
            )
            return False
        return True  # the parent it has: nothing changes
    distinct = _distinct(items)
    _keep(need, distinct[0])
    if len(distinct) > 1:
        _warn(
            need,
            f"Need '{need.id}' is given more than one parent ({_listed(items)}) by a "
            f"needextend ({where}): it keeps the first, {_shown(distinct[0])}",
        )
    return True


def settle_computed_parents(needs: Mapping[str, NeedItem]) -> None:
    """Keep the first of the parents a need that is not external holds once its link
    fields are computed, where it holds more than one (a ``[[…]]`` value, or a need
    made with no node), and report it."""
    for need in needs.values():
        if need["is_external"]:
            continue
        links = need.get_links(PARENT_NEEDS, as_str=False)
        distinct = _distinct(links)
        if len(distinct) > 1:
            need[PARENT_NEEDS] = [distinct[0]]
            _warn(
                need,
                f"Need '{need.id}' has more than one parent ({_listed(links)}): it "
                f"keeps the first, {_shown(distinct[0])}",
            )


def report_parent_cycles(needs: Mapping[str, NeedItem]) -> None:
    """Report each need that is not external and is its own ancestor, once, naming
    the cycle from it; the values stay as stated.

    Every need is walked, an external need's parents too, so a cycle through one is
    found and its other members reported. Iterative (no recursion), so no chain is too
    long; a need below a cycle is not on it.
    """
    keys = list(needs)
    position = {key: number for number, key in enumerate(keys)}
    # each need's parents that exist, in id order
    edges = [
        sorted(
            {
                position[link.id]
                for link in need.get_links(PARENT_NEEDS, as_str=False)
                if link.id in position
            },
            key=keys.__getitem__,
        )
        for need in needs.values()
    ]
    component = [0] * len(keys)
    for number, members in enumerate(strongly_connected(edges)):
        for member in members:
            component[member] = number
    for vertex, need in enumerate(needs.values()):
        if need["is_external"] or not any(
            component[parent] == component[vertex] for parent in edges[vertex]
        ):
            continue
        cycle = [keys[v] for v in _shortest_cycle(vertex, edges, component)]
        _warn(
            need,
            f"Need '{need.id}' is its own ancestor ({_cycle_named(cycle)}): it keeps "
            f"its parent '{cycle[1]}'",
        )


def _shortest_cycle(
    start: int, edges: Sequence[Sequence[int]], component: Sequence[int]
) -> list[int]:
    """The shortest cycle from ``start`` back to it, inside its component, each
    need's parents taken in id order: ``[start, …, start]``."""
    if start in edges[start]:
        return [start, start]
    came_from: dict[int, int] = {}
    queue = deque([start])
    while queue:
        vertex = queue.popleft()
        for parent in edges[vertex]:
            if component[parent] != component[start]:
                continue
            if parent == start:
                path = [vertex]
                while path[-1] != start:
                    path.append(came_from[path[-1]])
                return [*reversed(path), start]
            if parent not in came_from:
                came_from[parent] = vertex
                queue.append(parent)
    raise AssertionError("a need on a cycle is its own ancestor")
