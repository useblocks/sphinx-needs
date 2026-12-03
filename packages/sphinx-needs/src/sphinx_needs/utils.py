from __future__ import annotations

import cProfile
import importlib
import operator
import os
import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from functools import lru_cache, reduce, wraps
from typing import TYPE_CHECKING, Any, Final, ParamSpec, Protocol, TypeAlias, TypeVar
from urllib.parse import urlparse

from docutils import nodes
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment

from sphinx_needs._jinja import render_template_string
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.defaults import NEEDS_PROFILING
from sphinx_needs.errors import NoUri
from sphinx_needs.exceptions import NeedsInvalidFilter
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem, NeedLink, NeedPartItem
from sphinx_needs.string_links import (
    CompiledStringLink,
    compiled_string_links,
    split_string_link_value,
    string_link_field_names,
)
from sphinx_needs.views import NeedsAndPartsListView, NeedsView

if TYPE_CHECKING:
    import matplotlib
    from matplotlib.figure import FigureBase
    from sphinx.builders import Builder


logger = get_logger(__name__)

# scheme://… or //…, not urlparse(...).scheme: an opaque "req:REQ_1" render stays joined
_ABSOLUTE_URL = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*:)?//")


class DummyOptionSpec(dict[str, Callable[[str], str]]):
    """An option_spec allows any options."""

    def __bool__(self) -> bool:
        """Behaves like some options are defined."""
        return True

    def __getitem__(self, _key: str) -> Callable[[str], str]:
        return lambda x: x


_OptionValue = TypeVar("_OptionValue")


@dataclass(frozen=True, slots=True)
class RepeatedOption:
    """An option a directive was given twice, in two cases (:func:`match_option_names`)."""

    written: str
    """The option as written, whose value is ignored."""
    kept: str
    """The option as written whose value is kept."""
    name: str
    """The name both match."""


#: the characters that start or end reStructuredText inline markup in a name; a name
#: holding none of them is handed to a directive as written, only lowercased
INLINE_MARKUP_CHARACTERS: Final = frozenset("_*`|\\")


@lru_cache(maxsize=4096)
def option_name_key(name: str) -> str:
    """The option name docutils hands a directive for a reStructuredText option written
    as ``name``: its text as inline markup, lowercased.

    docutils parses an option's name as inline markup and lowercases its text. A name
    such as ``a_`` (``a__``) is a named (anonymous) hyperlink reference whose text is
    ``a``, so ``:a_:`` reaches a directive as the option ``a``; so does such a word
    before a punctuation mark (``a_-b`` arrives as ``a-b``, ``-a_`` as ``-a``), while
    ``a___``, ``a._`` or ``+a_`` are no reference and arrive as written. The text is
    docutils' own inline parser's, so the key is exactly what docutils hands over, for
    any markup a name may hold (``*a*`` arrives as ``a`` too). It is parsed with
    docutils' default settings, not a project's: a ``character_level_inline_markup``
    setting, or a Sphinx ``default_role`` (whose role cannot run outside a document,
    see below), may make a name holding ``*`` or backticks arrive otherwise.

    :param name: An option's name, as declared or as written.
    :return: The name a reStructuredText directive receives for it.
    """
    if INLINE_MARKUP_CHARACTERS.isdisjoint(name):
        return name.lower()
    try:
        return _inline_text(name).lower()
    except AttributeError:
        # interpreted text (```q```) under a Sphinx ``default_role``: while documents are
        # read, Sphinx's role is looked up, and it reads ``settings.env``, which the
        # throwaway document has not ('Values' object has no attribute 'env'), whatever
        # the role. The parse cannot run, so the name is taken as written, lowercased.
        return name.lower()


def _inline_text(text: str) -> str:
    """The text of ``text`` parsed as reStructuredText inline markup, as docutils parses
    a field (and so a directive option) name; parsed in a throwaway document."""
    from docutils.frontend import get_default_settings
    from docutils.languages import get_language
    from docutils.parsers.rst import Parser
    from docutils.parsers.rst.states import Inliner, Struct
    from docutils.utils import new_document

    settings = get_default_settings(Parser)
    # silent: docutils reports nothing for a field name's markup either
    settings.report_level = settings.halt_level = 5
    settings.warning_stream = False
    document = new_document("<option name>", settings)
    inliner = Inliner()
    inliner.init_customizations(document.settings)
    memo = Struct(
        document=document,
        reporter=document.reporter,
        language=get_language(document.settings.language_code, document.reporter),
        title_styles=[],
        section_level=0,
        section_bubble_up_kludge=False,
        inliner=inliner,
    )
    parsed, _messages = inliner.parse(text, 0, memo, document)
    return "".join(node.astext() for node in parsed)


def match_option_names(
    options: dict[str, _OptionValue], names: Iterable[str]
) -> tuple[dict[str, _OptionValue], list[RepeatedOption]]:
    """Key each directive option by the name it matches, ignoring case and a trailing
    reference marker.

    docutils lowercases a reStructuredText option's name before a directive sees it,
    and hands a name it reads as a hyperlink reference over without the marker (``:a_:``
    arrives as ``a``, :func:`option_name_key`); myst-parser passes it on as written. So
    an option matches the name equal to it ignoring case (``str.lower``, as docutils
    lowercases), else the name docutils hands over as it (its :func:`option_name_key`),
    and is keyed by that name as it is declared: ``:owner:`` sets the field declared
    ``Owner``, MyST's ``:Status:`` the core field ``status``, reStructuredText's ``:a_:``
    the link type ``a_``. An option equal to a name exactly matches it first, and one
    matching no name keeps its own name (unknown, for the caller to report).

    Names with one key are a configuration error, so a match is unique. Two options
    matching one name -- possible in MyST alone, docutils refuses a repeated option --
    keep the value of the one written exactly as the name, else of the first written:
    the option that matched before names were compared ignoring case.

    :param options: The directive's options, by the name as written.
    :param names: The names its options may have.
    :return: The options by the name each matches, in the order written, and each
        option ignored as a repeat.
    """
    declared = set(names)
    by_lower = {name.lower(): name for name in declared}
    by_key = {option_name_key(name): name for name in declared}
    matched: dict[str, tuple[str, _OptionValue]] = {}
    repeated: list[RepeatedOption] = []
    for written, value in options.items():
        folded = written.lower()
        name = (
            written
            if written in declared
            else by_lower.get(folded) or by_key.get(folded, written)
        )
        if (held := matched.get(name)) is None:
            matched[name] = (written, value)
        elif written == name:
            repeated.append(RepeatedOption(held[0], written, name))
            matched[name] = (written, value)
        else:
            repeated.append(RepeatedOption(written, held[0], name))
    return {name: value for name, (_, value) in matched.items()}, repeated


def repeated_option_message(repeat: RepeatedOption) -> str:
    """The warning for an option ignored as a repeat of another (:func:`match_option_names`)."""
    return (
        f"Option '{repeat.written}' repeats option '{repeat.kept}' (option names are "
        f"matched ignoring case and a trailing reference marker, both to "
        f"{repeat.name!r}); it is ignored"
    )


def coerce_to_boolean(argument: str | None) -> bool:
    """Convert a string to a boolean.

    The value can be one of case-insensitive "true"/"false" or "yes"/"no",
    or the empty string also evaluates to True.

    :raises ValueError: If the value is not a valid flag or case-insensitive true/false/yes/no.
    """
    if argument is None:
        return True
    if argument.upper() in ["", "TRUE", "YES"]:
        return True
    if argument.upper() in ["FALSE", "NO"]:
        return False
    raise ValueError("not a flag or case-insensitive true/false/yes/no")


def split_need_id(need_id_full: str) -> tuple[str, str | None]:
    """A need id can be a combination of a main id and a part id,
    split by a dot.
    This function splits them:
    If there is no dot, the part id is None,
    otherwise everything before the first dot is the main id,
    and everything after the first dot is the part id.
    """
    if "." in need_id_full:
        need_id, need_part_id = need_id_full.split(".", maxsplit=1)
    else:
        need_id = need_id_full
        need_part_id = None
    return need_id, need_part_id


COUNTED_IDS_NAMED: Final = 3
"""How many ids :func:`counted_ids` names; it counts the rest."""


def counted_ids(ids: Collection[str], noun: str = "", /) -> str:
    """Return ``<count><noun> (A, B, C and K more)``, the ids in need-id order.

    The first ``COUNTED_IDS_NAMED`` ids are named and the rest counted, so a message
    about many needs stays short; no ids is the count alone. Ids are compared as
    strings, so ``REQ_10`` comes before ``REQ_9``.

    :param ids: The need ids.
    :param noun: Written after the count, with its own leading space (``" needs"``).
    """
    counted = f"{len(ids)}{noun}"
    if not ids:
        return counted
    ordered = sorted(ids)
    named = ", ".join(ordered[:COUNTED_IDS_NAMED])
    if len(ordered) > COUNTED_IDS_NAMED:
        named += f" and {len(ordered) - COUNTED_IDS_NAMED} more"
    return f"{counted} ({named})"


def relative_uri(builder: Builder, fromdocname: str, todocname: str) -> str | None:
    """The URI of ``todocname`` relative to ``fromdocname``, or ``None`` when the
    builder leaves ``todocname`` out of its output.

    ``latex`` and ``texinfo`` write only the documents they include (a start document,
    what its toctree reaches, and its appendices), and raise
    :class:`~sphinx.errors.NoUri` for any other, such as an ``:orphan:`` page. A caller
    given ``None`` writes the text it would have linked, as Sphinx writes a
    cross-reference whose target the builder leaves out.
    """
    try:
        return builder.get_relative_uri(fromdocname, todocname)
    except NoUri:
        return None


def row_col_maker(
    app: Sphinx,
    fromdocname: str,
    all_needs: NeedsView,
    need_info: NeedItem | NeedPartItem,
    need_key: str,
    make_ref: bool = False,
    ref_lookup: bool = False,
    prefix: str = "",
) -> nodes.entry:
    """
    Creates and returns a column.

    :param app: current sphinx app
    :param fromdocname: current document
    :param all_needs: Dictionary of all need objects
    :param need_info: need_info object, which stores all related need data
    :param need_key: The key to access the needed data from need_info
    :param make_ref: If true, creates a reference for the given data in need_key
    :param ref_lookup: If true, it uses the data to lookup for a related need and uses its data to create the reference
    :param prefix: string, which is used as prefix for the text output
    :return: column object (nodes.entry)
    """
    builder = app.builder
    env = app.env
    needs_config = NeedsSphinxConfig(env.config)

    row_col = nodes.entry(classes=["needs_" + need_key])
    para_col = nodes.paragraph()

    needs_string_links_option = string_link_field_names(needs_config)
    # compiled once per cell, not once per value in the cell
    link_string_list = compiled_string_links(needs_config)

    if need_key in need_info and need_info[need_key] is not None:
        value = need_info[need_key]
        if isinstance(value, list | set):
            data = value
        elif isinstance(value, str) and need_key in needs_string_links_option:
            data = split_string_link_value(value)
        else:
            data = [value]

        for index, datum in enumerate(data):
            needs_schema = SphinxNeedsData(env).get_schema()
            link_list = []
            for link_field in needs_schema.iter_link_fields():
                link_list.append(link_field.name)
                link_list.append(link_field.name + "_back")

            matching_link_confs = [
                link_conf
                for link_conf in link_string_list.values()
                if need_key in link_conf.options and len(datum) != 0
            ]

            # a link is read as a link is read everywhere: its address split once,
            # at the first `.` (a value of a column holding no links names a need)
            link = (
                NeedLink.parse_address(datum)
                if need_key in link_list
                else NeedLink(id=datum)
            )

            datum_text = prefix + str(datum)
            text_col = nodes.Text(datum_text)
            if make_ref or ref_lookup:
                try:
                    if need_info["is_external"]:
                        ref_col = nodes.reference("", "")
                    else:
                        # Mark references as "internal" so that if the rinohtype builder is being used it produces an
                        # internal reference within the generated PDF instead of an external link. This replicates the
                        # behaviour of references created with the sphinx utility `make_refnode`.
                        ref_col = nodes.reference("", "", internal=True)

                    if make_ref:
                        if need_info["is_external"]:
                            # a part's row links the part's anchor
                            ref_col["refuri"] = check_and_calc_base_url_rel_path(
                                external_item_url(need_info, needs_config), fromdocname
                            )
                            ref_col["classes"].append(need_info["external_css"])
                            row_col["classes"].append(need_info["external_css"])
                        elif (_docname := need_info["docname"]) and (
                            uri := relative_uri(builder, fromdocname, _docname)
                        ) is not None:
                            ref_col["refuri"] = uri + "#" + datum
                    elif ref_lookup:
                        # a link to a need that does not exist is written as text
                        # (the KeyError below), and so is a link to a part its need
                        # does not have: both are dead links. An address naming a
                        # need whole (an id holding a `.`) is that need, and is
                        # rendered as it was: what such a link means is not settled
                        temp_need = all_needs[link.id]
                        if (
                            link.part is not None
                            and datum not in all_needs
                            and temp_need.get_part(link.part) is None
                        ):
                            raise KeyError(datum)
                        if temp_need["is_external"]:
                            assert temp_need["external_url"] is not None, (
                                "external_url must be set for external needs"
                            )
                            external_url = temp_need["external_url"]
                            if link.part is not None and datum not in all_needs:
                                # a link to a part links the part's anchor
                                external_url = external_part_url(
                                    external_url,
                                    temp_need["id"],
                                    link.part,
                                    id_prefixes=_external_source_prefixes(needs_config),
                                )
                            ref_col["refuri"] = check_and_calc_base_url_rel_path(
                                external_url, fromdocname
                            )
                            ref_col["classes"].append(temp_need["external_css"])
                            row_col["classes"].append(temp_need["external_css"])
                        elif (_docname := temp_need["docname"]) and (
                            uri := relative_uri(builder, fromdocname, _docname)
                        ) is not None:
                            ref_col["refuri"] = uri + "#" + temp_need["id"]
                            if link.part is not None:
                                ref_col["refuri"] += "." + link.part

                except KeyError:
                    para_col += text_col
                else:
                    if "refuri" in ref_col:
                        ref_col.append(text_col)
                        para_col += ref_col
                    else:
                        # a need in no document and not external (``add_need(docname=None)``)
                        # has nothing to link to, and a reference with no target would
                        # end the HTML build; the text alone (#2244). So has a need on a
                        # page the builder leaves out (`relative_uri` gave ``None``)
                        para_col += text_col
            elif matching_link_confs:
                para_col += match_string_link(
                    datum_text,
                    datum,
                    need_key,
                    matching_link_confs,
                    render_context=needs_config.render_context,
                    location=(need_info["docname"], need_info["lineno"]),
                )
            else:
                para_col += text_col

            if index + 1 < len(data):
                para_col += nodes.emphasis("; ", "; ")

    row_col += para_col

    return row_col


def import_prefix_link_edit(
    needs: dict[str, Any],
    id_prefix: str,
    link_names: Iterable[str],
    *,
    known_ids: Iterable[str] | None = None,
) -> None:
    """
    Changes existing links to support given prefix.
    Only link-ids get touched, which are needs of the file (so are linking them).
    Other links do not get the prefix, as they are treated as "external" links.

    A link value that is a list has each of its items prefixed; one that is a string
    (a ``,`` or ``;`` separated list of links, which ``add_need`` splits) is prefixed
    item by item and stays a string; ``None`` and any other value are left alone.
    Each value is replaced, not changed in place.

    :param needs: The needs to change, by id
    :param id_prefix: Prefix as string
    :param link_names: Iterable of link field names to be prefixed
    :param known_ids: The ids of the file the needs are read from, if ``needs`` is only
        part of it: a link to any of them is prefixed. By default, the ids of ``needs``.
    :return:
    """
    if not id_prefix:
        return

    from sphinx_needs.need_item import NeedLink

    needs_ids = set(needs.keys() if known_ids is None else known_ids)
    link_names_list = list(link_names)
    # a text is rewritten in one pass, so nothing is prefixed twice
    id_pattern = _whole_ids_pattern(needs_ids)

    def prefixed(link: str) -> str:
        parsed = NeedLink.from_string(link)
        if parsed.id not in needs_ids:
            return link
        return NeedLink(
            id=f"{id_prefix}{parsed.id}",
            part=parsed.part,
            condition=parsed.condition,
        ).to_link_string()

    for need in needs.values():
        for link_name in link_names_list:
            value = need.get(link_name)
            if isinstance(value, list):
                need[link_name] = [
                    prefixed(link) if isinstance(link, str) else link for link in value
                ]
            elif isinstance(value, str):
                need[link_name] = _prefix_link_string(value, prefixed)
        # the ids in the content: whole ids only, the longest first, each once
        if id_pattern is None:
            continue
        for key in ("content", "description"):
            if key in need and isinstance(need[key], str):
                need[key] = id_pattern.sub(
                    lambda match: id_prefix + match.group(0), need[key]
                )


_WHOLE_ID_BEFORE = r"(?<!\w)(?<![\w-]::)"
"""Before a whole id: no word character, and no ``::`` that follows one or a ``-``."""
_WHOLE_ID_AFTER = r"(?!\w)(?!::[\w-])"
"""After a whole id: no word character, and no ``::`` that a word character or ``-``
follows."""


def _whole_ids_pattern(ids: Iterable[str]) -> re.Pattern[str] | None:
    """A pattern matching any of ``ids`` where it stands as a whole id.

    An id is matched where no word character (a letter of any script, a digit, ``_``)
    adjoins it, so an id inside a longer word is not one. Nor is an id that is one end
    of a longer ``::``-joined id: one directly after a ``::`` that itself follows a word
    character or a ``-`` (``other::REQ_1``), or directly before a ``::`` that a word
    character or a ``-`` follows (``REQ_1::x``). A single ``:`` beside an id is still a
    boundary (``:need:`REQ_1```), and so is a ``::`` that ends the text or is followed
    by white space (``see REQ_1::`` before a literal block). Of two ids where one begins
    the other, the longer is tried first, so an id holding another (``REQ_X-REQ_Y``) is
    matched whole. The ids are merged into a trie -- a common beginning is matched once
    -- so a text is scanned in time that hardly grows with the number of ids (one
    alternation of twenty thousand ids took a second to compile and three milliseconds
    per 250 characters to scan; the trie, under a millisecond per text). A trie too deep
    for the pattern compiler falls back to that alternation, longest id first.

    :return: The pattern, or ``None`` when there is no (non-empty) id.
    """
    ids = sorted({i for i in ids if i})
    if not ids:
        return None
    try:
        return re.compile(_WHOLE_ID_BEFORE + _trie_pattern(ids) + _WHOLE_ID_AFTER)
    except RecursionError:
        longest = sorted(ids, key=len, reverse=True)
        return re.compile(
            _WHOLE_ID_BEFORE
            + "(?:"
            + "|".join(re.escape(i) for i in longest)
            + ")"
            + _WHOLE_ID_AFTER
        )


_Trie: TypeAlias = "dict[str, _Trie]"


def _trie_pattern(ids: list[str]) -> str:
    """The regular expression of a trie of ``ids``: at an id's end, the longer ids that
    continue it are tried first (a greedy optional group)."""
    root: _Trie = {}
    for item in ids:
        node = root
        for char in item:
            node = node.setdefault(char, {})
        node[""] = {}

    def emit(node: _Trie) -> str:
        branches = [
            re.escape(char) + emit(child) for char, child in node.items() if char
        ]
        if not branches:
            return ""
        body = branches[0] if len(branches) == 1 else "(?:" + "|".join(branches) + ")"
        return f"(?:{body})?" if "" in node else body

    return "(?:" + emit(root) + ")"


def _prefix_link_string(value: str, prefixed: Callable[[str], str]) -> str:
    """A ``,`` or ``;`` separated string of links, each prefixed by ``prefixed``.

    A string that holds a dynamic function or a variant (``[[``, ``<<``, ``<{``) is
    left as it is: its separators are not all link separators.
    """
    if "[[" in value or "<<" in value or "<{" in value:
        return value
    parts = re.split(r"([,;])", value)
    for n in range(0, len(parts), 2):
        item = parts[n]
        if stripped := item.strip():
            start = item.index(stripped)
            parts[n] = item[:start] + prefixed(stripped) + item[start + len(stripped) :]
    return "".join(parts)


_P = ParamSpec("_P")
_R = TypeVar("_R")


def profile(keyword: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """
    Activate profiling for a specific function.

    Activation only happens, if given keyword is part of ``needs_profiling``.
    """

    def inner(func: Callable[_P, _R]) -> Callable[_P, _R]:
        @wraps(func)
        def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            with cProfile.Profile() as pr:
                result = func(*args, **kwargs)

            profile_folder = os.path.join(os.getcwd(), "profile")
            profile_file = os.path.join(profile_folder, f"{keyword}.prof")
            if not os.path.exists(profile_file):
                os.makedirs(profile_folder, exist_ok=True)
            pr.dump_stats(profile_file)
            return result

        if keyword in NEEDS_PROFILING:
            return wrapper
        return func

    return inner


def check_and_calc_base_url_rel_path(external_url: str, fromdocname: str) -> str:
    """
    Check given base_url from needs_external_needs and calculate relative path if base_url is relative path.

    :param external_url: Caculated external_url from base_url in needs_external_needs
    :param fromdocname: document name
    :return: calculated external_url
    """
    ref_uri = external_url
    # check if given base_url is url or relative path
    parsed_url = urlparse(external_url)
    # get path sep considering plattform dependency, '\' for Windows, '/' fro Unix
    curr_path_sep = os.path.sep
    # check / or \ to determine the relative path to conf.py directory
    if (
        not parsed_url.scheme
        and not os.path.isabs(external_url)
        and curr_path_sep in fromdocname
    ):
        sub_level = len(fromdocname.split(curr_path_sep)) - 1
        ref_uri = os.path.join(sub_level * (".." + curr_path_sep), external_url)

    return ref_uri


def external_part_url(
    external_url: str, need_id: str, part_id: str, /, *, id_prefixes: Collection[str]
) -> str:
    """The URL of a part of an external need, from the URL of the need.

    A sphinx-needs page anchors each part of a need at ``<need id>.<part id>``.
    The default URL of an external need, ``{base_url}/{docname}.html#{id}``, ends in the
    id its source wrote, and the need's id in this project is that id after the source's
    ``id_prefix``: so when the URL's fragment is the need's id, alone or after one of
    ``id_prefixes``, the part's URL is that fragment followed by ``.<part id>``. Any other
    URL (no fragment, an empty one, or one a ``target_url`` gave another shape) names no
    anchor of the part, and is returned unchanged.

    :param external_url: The external need's URL (its ``external_url``).
    :param need_id: The external need's id in this project, prefix included.
    :param part_id: The id of the part.
    :param id_prefixes: The ``id_prefix`` of each external source of the project. A need
        added by :func:`~sphinx_needs.api.need.add_external_need` with a prefix of its
        caller's own takes the part's anchor only when a source uses the same prefix.
    :return: The URL to link the part to.
    """
    base, sep, fragment = external_url.partition("#")
    if sep and fragment and need_id.endswith(fragment):
        prefix = need_id[: len(need_id) - len(fragment)]
        if not prefix or prefix in id_prefixes:
            return f"{base}#{fragment}.{part_id}"
    return external_url


def external_item_url(
    need: NeedItem | NeedPartItem, config: NeedsSphinxConfig, /
) -> str:
    """The URL an external need, or a part of one, links to.

    A need's is its ``external_url``; a part's is the part's anchor where that URL
    names one (:func:`external_part_url`), as ``:need:`` and a card's outgoing links
    write it, and the need's URL otherwise.

    :param need: An external need, or a part of one.
    :param config: The project's configuration, for its external sources' prefixes.
    :return: The URL to link the need or part to.
    """
    url = need["external_url"]
    assert url is not None, "external_url must be set for external needs"
    if not need["is_part"]:
        return url
    need_id = need["id_parent"]
    return external_part_url(
        url,
        need_id,
        # `id_complete` is `<need id>.<part id>` (a needtable's copy rewrites `id`)
        need["id_complete"][len(need_id) + 1 :],
        id_prefixes=_external_source_prefixes(config),
    )


def _external_source_prefixes(config: NeedsSphinxConfig, /) -> set[str]:
    """The prefix of each external source of the project, as a part's URL is computed
    from them (:func:`external_part_url`)."""
    # imported here: the loader's module imports the API, which imports this one
    from sphinx_needs.external_needs import external_source_prefixes

    return external_source_prefixes(config)


class FilterFunc(Protocol):
    def __call__(
        self,
        *,
        needs: NeedsAndPartsListView,
        results: list[Any],
        **kwargs: str,
    ) -> None: ...


@dataclass
class FilterFuncResult:
    """Dataclass for filter function."""

    sig: str
    func: FilterFunc
    args: str


@lru_cache(maxsize=32)
def check_and_get_external_filter_func(
    filter_func_ref: str | None,
) -> FilterFuncResult | None:
    """Check and import filter function from external python file."""
    if not filter_func_ref:
        return None

    try:
        filter_module, filter_function = filter_func_ref.rsplit(".", 1)
    except ValueError:
        raise NeedsInvalidFilter("does not contain a dot")

    result = re.search(r"^(\w+)(?:\((.*)\))*$", filter_function)
    if not result:
        raise NeedsInvalidFilter(f"malformed function signature: {filter_function!r}")
    filter_function = result.group(1)
    filter_args = result.group(2) or ""

    try:
        final_module = importlib.import_module(filter_module)
    except Exception:
        raise NeedsInvalidFilter(f"cannot import module: {filter_module}")

    try:
        filter_func = getattr(final_module, filter_function)
    except Exception:
        raise NeedsInvalidFilter(f"module does not have function: {filter_function}")

    return FilterFuncResult(filter_func_ref, filter_func, filter_args)


def jinja_parse(context: dict[str, Any], jinja_string: str) -> str:
    """
    Function to parse mapping options set to a string containing jinja template format.

    :param context: Data to be used as context in rendering jinja template
    :type context: dict
    :param jinja_string: A jinja template string
    :type jinja_string: str
    :return: A rendered jinja template as string
    :rtype: str

    """
    try:
        content = render_template_string(jinja_string, context, autoescape=False)
    except Exception as e:
        raise ReferenceError(
            f'There was an error in the jinja statement: "{jinja_string}". '
            f"Error Msg: {e}"
        ) from e

    return content


@lru_cache
def import_matplotlib() -> matplotlib | None:
    """Import and return matplotlib, or return None if it cannot be imported.

    Also sets the interactive backend to ``Agg``, if ``DISPLAY`` is not set.
    """
    try:
        import matplotlib
        import matplotlib.pyplot
    except ImportError:
        return None
    if not os.environ.get("DISPLAY"):
        matplotlib.use("Agg")
    return matplotlib


def _savefig_reproducibly(
    figure: FigureBase, path: str, ext: str, basename: str
) -> None:
    """Write a matplotlib figure, without the build time leaking into the file.

    The SVG and PDF writers stamp the wall clock time under their own metadata
    keys, and the SVG writer additionally derives element ids from a random
    ``uuid4`` whenever ``svg.hashsalt`` is unset. Both leaks are suppressed here,
    so that rebuilding unchanged sources produces the same bytes. ``basename`` is
    the per-chart digest of the directive's target id, and so is a stable salt
    that still differs between charts of one build.

    The PNG writer needs nothing: it writes no timestamp of its own.

    :param figure: The figure to write.
    :param path: The file to write it to.
    :param ext: The file extension, deciding the matplotlib writer.
    :param basename: The file name without extension, used as the id salt.
    """
    if ext == "pdf":
        # the PDF writer stamps the wall clock as ``CreationDate``; its object
        # ids come from a sequential counter and are already deterministic, so
        # it needs no salt
        figure.savefig(path, metadata={"CreationDate": None})
        return

    # only the SVG writer takes the salt, and it is the one the HTML builders use;
    # ``import_matplotlib`` cannot fail here, since a figure only exists if it
    # succeeded already
    matplotlib = import_matplotlib() if ext == "svg" else None
    if matplotlib is None:
        figure.savefig(path)
        return

    with matplotlib.rc_context({"svg.hashsalt": basename}):
        figure.savefig(path, metadata={"Date": None})


def save_matplotlib_figure(
    app: Sphinx, figure: FigureBase, basename: str, fromdocname: str
) -> nodes.image:
    builder = app.builder
    env = app.env

    image_folder = os.path.join(builder.outdir, builder.imagedir)
    os.makedirs(image_folder, exist_ok=True)

    # Determine a common mimetype between matplotlib and the builder.
    matplotlib_types = {
        "image/svg+xml": "svg",
        "application/pdf": "pdf",
        "image/png": "png",
    }

    for builder_mimetype in builder.supported_image_types:
        if builder_mimetype in matplotlib_types:
            mimetype = builder_mimetype
            break
    else:
        # No matching type?  Surprising, but just save as .png to mimic the old behavior.
        # (More than likely the build will not work...)
        mimetype = "image/png"

    ext = matplotlib_types[mimetype]

    abs_file_path = os.path.join(image_folder, f"{basename}.{ext}")
    if abs_file_path not in env.images:
        _savefig_reproducibly(
            figure, os.path.join(env.app.srcdir, abs_file_path), ext, basename
        )
        env.images.add_file(fromdocname, abs_file_path)

    image_node = nodes.image()
    image_node["uri"] = abs_file_path

    # look at uri value for source path, relative to the srcdir folder
    image_node["candidates"] = {mimetype: abs_file_path}

    return image_node


def dict_get(root: dict[str, Any], items: Any, default: Any = None) -> Any:
    """
    Access a nested object in root by item sequence.

    Usage::
       data = {"nested": {"a_list": [{"finally": "target_data"}]}}
       value = dict_get(["nested", "a_list", 0, "finally"], "Not_found")

    """
    try:
        value = reduce(operator.getitem, items, root)
    except (KeyError, IndexError, TypeError) as e:
        logger.debug(e)
        return default
    return value


def match_string_link(
    text_item: str,
    data: str,
    need_key: str,
    matching_link_confs: list[CompiledStringLink],
    render_context: dict[str, Any],
    location: str | tuple[str | None, int | None] | nodes.Node | None = None,
) -> nodes.Node:
    """Turn a single field value into a link, if a string link applies to it.

    :param text_item: The text to fall back to, if no link can be created.
    :param data: The value to search with the string link's regular expression.
    :param need_key: The name of the need field, used in messages.
    :param matching_link_confs: The compiled entries naming ``need_key``;
        only the first is ever used.
    :param render_context: The ``needs_render_context``, which is merged over
        the regular expression's named groups.
    :param location: Where to point a warning, if rendering fails.
    :return: The link, or the plain text if no link could be created.
    """
    try:
        link_name = None
        link_url = None
        link_conf = matching_link_confs[
            0
        ]  # We only handle the first matching string_link
        match = link_conf.regex.search(data)
        if match:
            render_content = match.groupdict()
            link_url = link_conf.url_template.render(
                {**render_content, **render_context}
            )
            link_name = link_conf.name_template.render(
                {**render_content, **render_context}
            )

        # if no string_link match was made, we handle it as normal string value
        ref_item = (
            nodes.reference(link_name, link_name, refuri=link_url)
            if link_name
            else nodes.Text(text_item)
        )

    except Exception as e:
        log_warning(
            logger,
            f'Problems dealing with string to link transformation for value "{data}" of '
            f'option "{need_key}". Error: {e}',
            "layout",
            location,
        )
        # fall back to the plain text: a template that fails at render time
        # (an unknown filter, say) must not make the value disappear from the page
        return nodes.Text(text_item)
    else:
        return ref_item


pattern = r"(https://|http://|www\.|[\w]*?)([\w\-/.]+):([\w\-/.]+)@([\w\-/.]+)"
data_compile = re.compile(pattern)


def clean_log(data: str) -> str:
    """
     Function for cleaning login credentials like username & password from log output.

    :param data: The login url entered by the user.
    :type data: str
    :return: Cleaned login string or None
    """

    clean_credentials = data_compile.sub(r"\1****:****@\4", data)
    return clean_credentials


def node_match(
    node_types: type[nodes.Element] | list[type[nodes.Element]],
) -> Callable[[nodes.Node], bool]:
    """
    Returns a condition function for doctuils.nodes.findall()

    It takes a single or a list of node-types, if a findall() finds that node-type, the node
    get returned by findall() inside a generator-object.

    Use it like::

    for node_need in doctree.findall(node_mathc([Need, NeedTable])):
        if isinstance(node_nee, Need):
            pass  # some need voodoo
        elif isinstance(node_nee, NeedTable):
            pass  # some needtable voodoo
        else:
            raise Exception('Not requested node type')

    :param node_types: List of docutils node types
    :return: function, which can be used as constraint-function for docutils findall()
    """
    node_types_list = node_types if isinstance(node_types, list) else [node_types]

    def condition(
        node: nodes.Node, node_types: list[type[nodes.Element]] = node_types_list
    ) -> bool:
        return any(isinstance(node, x) for x in node_types)

    return condition


def add_doc(env: BuildEnvironment, docname: str, category: str | None = None) -> None:
    """Stores a docname, to know later all need-relevant docs"""
    docs = SphinxNeedsData(env).get_or_create_docs()
    if docname not in docs["all"]:
        docs["all"].append(docname)

    if category:
        if category not in docs:
            docs[category] = []
        if docname not in docs[category]:
            docs[category].append(docname)


def split_link_types(link_types: str, location: Any) -> list[str]:
    """Split link_types string into list of link_types."""
    return [x.strip() for x in re.split(";|,", link_types) if x.strip()]


def get_scale(options: dict[str, Any], location: Any) -> str:
    """Get scale for diagram, from directive option."""
    scale: str = options.get("scale", "100").replace("%", "")
    if not scale.isdigit():
        log_warning(
            logger,
            f'scale value must be a number. "{scale}" found',
            "diagram_scale",
            location=location,
        )
        return "100"
    if int(scale) < 1 or int(scale) > 300:
        log_warning(
            logger,
            f'scale value must be between 1 and 300. "{scale}" found',
            "diagram_scale",
            location=location,
        )
        return "100"
    return scale


def remove_node_from_tree(node: nodes.Element) -> None:
    """Remove a docutils node in-place from its node-tree."""
    # Ok, this is really dirty.
    # If we replace a node, docutils checks, if it will not lose any attributes.
    # But this is here the case, because we are using the attribute "ids" of a node.
    # However, I do not understand, why losing an attribute is such a big deal, so we delete everything
    # before docutils claims about it.
    for att in ("ids", "names", "classes", "dupnames"):
        node[att] = []
    node.replace_self([])
