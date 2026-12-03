"""
Cares about the correct creation and handling of need layout.

Based on https://github.com/useblocks/sphinxcontrib-needs/issues/102
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Callable, Mapping
from contextlib import suppress
from functools import lru_cache
from optparse import Values
from pathlib import Path
from typing import Final
from urllib.parse import urlparse

import requests
from docutils import nodes
from docutils.frontend import OptionParser
from docutils.parsers.rst import Parser, languages
from docutils.parsers.rst.states import Inliner, Struct
from docutils.utils import new_document
from sphinx.application import Sphinx
from sphinx.util.logging import getLogger

from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsCoreFields, SphinxNeedsData
from sphinx_needs.debug import measure_time
from sphinx_needs.defaults import LAYOUTS
from sphinx_needs.errors import NoUri
from sphinx_needs.logging import log_warning
from sphinx_needs.need_item import NeedItem
from sphinx_needs.string_links import (
    compiled_string_links,
    split_string_link_value,
    string_link_field_names,
)
from sphinx_needs.utils import INLINE_MARKUP_CHARACTERS, match_string_link

LOGGER = getLogger(__name__)


@measure_time("build_need_repr")
def build_need_repr(
    node: nodes.Element,
    data: NeedItem,
    app: Sphinx,
    *,
    layout: str | None = None,
    style: str | None = None,
    docname: str | None = None,
) -> nodes.container:
    """Create an output representation for a need.

    :param layout: Override layout from need data / config
    :param style: Override style from need data / config
    :param docname: Override docname from need data / config

    The created table will have the following docutils structure::

        - table
        -- tgroup
        --- colspec (partial used)
        --- thead (not used)
        --- tbody
        ---- row
        ----- entry
        ------ custom layout nodes

    The level structure must be kept, otherwise docutils can not handle it!
    """
    node_container = nodes.container()

    lh = LayoutHandler(app, data, node, layout=layout, style=style, docname=docname)
    new_need_node = lh.get_need_table()
    node_container.append(new_need_node)

    container_id = "SNCB-" + str(uuid.uuid4())[:8]
    node_container.attributes["ids"] = [container_id]
    node_container.attributes["classes"] = ["need_container"]

    return node_container


def default_layout_name(
    needs_config: NeedsSphinxConfig, layouts: Mapping[str, object]
) -> str:
    """The layout used for a need that names none, or names one that is not defined:
    :ref:`needs_default_layout`, or ``clean`` when that one does not resolve (which
    :func:`check_layout_names` reports).

    :param needs_config: The Sphinx-Needs configuration.
    :param layouts: The layouts of the build, by name.
    """
    name = needs_config.default_layout
    return name if name and name in layouts else "clean"


def _need_layout_checked(need: NeedItem) -> bool:
    """Whether :func:`check_layout_names` reports the need's own layout name when it
    does not resolve: every need that is not external and whose resolved ``hide`` is
    false, with or without a document, whether or not a builder writes it.

    A need drawn with a fallback layout is reported by exactly one of the two: by
    :func:`check_layout_names` where this is true, by :class:`LayoutHandler`, which
    draws it, where this is false.
    """
    return not need["is_external"] and not need["hide"]


def check_layout_names(app: Sphinx, needs: Mapping[str, NeedItem]) -> None:
    """Report each layout name that does not resolve: an unresolvable
    :ref:`needs_default_layout` (``clean`` is used in its place), and the ``layout``
    of each need :func:`_need_layout_checked` selects (the default is used in its
    place), once each; no need's under ``needs_include_needs = False``, which draws
    none.

    Called by the post-processing, once every value is resolved, with the layouts
    known by then: those of the configuration and those an extension added before
    (one added after it, from a ``doctree-resolved`` handler, say, is drawn and
    reported as not defined). That step runs on every build that reads or writes a
    page, and from Sphinx 8 on one that does neither too; on Sphinx 7 a build with no
    target out of date runs no post-processing, and reports neither these names nor a
    dead link. The name is
    checked on the need, as a dead link is, whether or not a builder writes the need;
    a need drawn more than once is reported once, and the drawing falls back silently
    for it. A hidden or an external need is reported by the drawing instead, where a
    view draws it.
    """
    needs_config = NeedsSphinxConfig(app.config)
    layouts = needs_config.layouts
    default = needs_config.default_layout
    if not (default and default in layouts):
        log_warning(
            LOGGER,
            (
                f"needs_default_layout names the layout {default!r}, which is not "
                f"defined{_why_undefined(needs_config, default)}"
                if default
                else "needs_default_layout is empty"
            )
            + f"; {_drawn_with('clean', layouts)} is used instead.",
            "config",
            None,
        )
    if not needs_config.include_needs:
        # the needs are collected (needs.json holds them), but no page and no view
        # draws one, so no layout name of a need is used
        return
    for need in needs.values():
        name = need["layout"]
        if not name or name in layouts or not _need_layout_checked(need):
            continue
        docname = need["docname"]
        warn_unknown_layout(
            need,
            name,
            needs_config,
            layouts,
            None if docname is None else (docname, need["lineno"]),
        )


def warn_unknown_layout(
    need: NeedItem,
    name: str,
    needs_config: NeedsSphinxConfig,
    layouts: Mapping[str, object],
    location: tuple[str, int | None] | nodes.Node | None,
    *,
    asked_by_view: bool = False,
) -> None:
    """Report that the layout ``name`` does not resolve, and the layout used instead
    (:func:`default_layout_name`): named by ``need`` itself, or, with
    ``asked_by_view``, asked for it by the view that draws it."""
    undefined = _why_undefined(needs_config, name)
    used = _drawn_with(default_layout_name(needs_config, layouts), layouts)
    log_warning(
        LOGGER,
        (
            f"The layout {name!r} asked for need {need['id']!r} is not "
            f"defined{undefined}; {used} is used instead."
            if asked_by_view
            else f"Need {need['id']!r} names the layout {name!r}, which is not "
            f"defined{undefined}; {used} is used instead."
        ),
        "layout_unknown",
        location=location,
    )


def _drawn_with(name: str, layouts: Mapping[str, object]) -> str:
    """The layout a warning says is used: ``clean`` is sphinx-needs' own when an
    extension removed it from the layouts."""
    return (
        f"the layout {name!r}" if name in layouts else f"the built-in layout {name!r}"
    )


def _why_undefined(needs_config: NeedsSphinxConfig, name: str) -> str:
    """Why a layout name does not resolve, where the configuration can say: a card of
    ``needs_card_layouts`` of the name was skipped when it was compiled."""
    cards = needs_config.card_layouts
    if isinstance(cards, dict) and name in cards:
        return " (its needs_card_layouts specification was skipped)"
    return ""


@lru_cache(1)
def _generate_inline_parser() -> tuple[Values, Inliner]:
    doc_settings = OptionParser(components=(Parser,)).get_default_values()
    inline_parser = Inliner()
    inline_parser.init_customizations(doc_settings)
    return doc_settings, inline_parser


#: the characters a label is escaped at to be written as its text: a backslash before
#: each makes docutils read it as itself (a backslash before white space would delete it)
_RST_SPECIAL: Final = re.compile(r"[^\w\s]|_")


def _unresolved(node: nodes.Node) -> bool:
    """A node the HTML writer cannot write unless a transform resolved it, which a card's
    own inline parse never runs: a reference to a name (``a_``, ``a__``, ```a b`_``), a
    footnote or citation reference, a substitution reference."""
    if isinstance(
        node,
        nodes.footnote_reference
        | nodes.citation_reference
        | nodes.substitution_reference,
    ):
        return True
    return isinstance(node, nodes.reference) and not (
        "refuri" in node or "refid" in node
    )


class LayoutHandler:
    """
    Cares about the correct layout handling
    """

    def __init__(
        self,
        app: Sphinx,
        need: NeedItem,
        node: nodes.Element,
        *,
        layout: str | None = None,
        style: str | None = None,
        docname: str | None = None,
    ) -> None:
        """

        :param layout: Override layout from need data / config
        :param style: Override style from need data / config
        :param docname: Override docname from need data / config
        """
        self.app = app
        self.need = need
        self.needs_config = NeedsSphinxConfig(app.config)
        self.needs_schema = SphinxNeedsData(app.env).get_schema()

        available_layouts = self.needs_config.layouts
        asked = layout or self.need["layout"]
        if asked and asked in available_layouts:
            self.layout_name = asked
        else:
            # a name that does not resolve costs this need its layout, never the build;
            # an error inside a layout's own lines still raises below
            self.layout_name = default_layout_name(self.needs_config, available_layouts)
            location = (need["docname"], need["lineno"]) if need["docname"] else node
            if layout:
                # a view's ``:layout:`` is reported while its page is written
                warn_unknown_layout(
                    need,
                    layout,
                    self.needs_config,
                    available_layouts,
                    location,
                    asked_by_view=True,
                )
            elif asked and not _need_layout_checked(need):
                # the need's own name, which check_layout_names does not report for
                # this need: reported here, where a view draws it
                warn_unknown_layout(
                    need, asked, self.needs_config, available_layouts, location
                )
        # ``clean`` is always among the layouts, but for an extension that rewrote
        # ``needs_layouts`` without it
        self.layout = available_layouts.get(self.layout_name, LAYOUTS["clean"])

        self.node = node

        # Used, if you need is referenced from another page
        self.fromdocname = need["docname"] if docname is None else docname

        classes = [
            "need",
            "needs_grid_" + self.layout["grid"],
            "needs_layout_" + self.layout_name,
        ]
        classes.extend(self.needs_config.table_classes)

        self.style = style or self.need["style"] or self.needs_config.default_style

        if self.style:
            for style in self.style.strip().split(","):
                style = style.strip()
                classes.append("needs_style_" + style)
        else:
            classes.append("needs_style_none")

        classes.append("needs_type_" + "".join(self.need["type"].split()))

        self.node_table = nodes.table(classes=classes, ids=[self.need["id"]])
        self.node_tbody = nodes.tbody()

        self.grids = {
            "simple": {
                "func": self._grid_simple,
                "configs": {
                    "colwidths": [100],
                    "side_left": False,
                    "side_right": False,
                    "footer": False,
                },
            },
            "simple_footer": {
                "func": self._grid_simple,
                "configs": {
                    "colwidths": [100],
                    "side_left": False,
                    "side_right": False,
                    "footer": True,
                },
            },
            "simple_side_left": {
                "func": self._grid_simple,
                "configs": {
                    "colwidths": [30, 70],
                    "side_left": "full",
                    "side_right": False,
                    "footer": False,
                },
            },
            "simple_side_right": {
                "func": self._grid_simple,
                "configs": {
                    "colwidths": [70, 30],
                    "side_left": False,
                    "side_right": "full",
                    "footer": False,
                },
            },
            "simple_side_left_partial": {
                "func": self._grid_simple,
                "configs": {
                    "colwidths": [20, 80],
                    "side_left": "part",
                    "side_right": False,
                    "footer": False,
                },
            },
            "simple_side_right_partial": {
                "func": self._grid_simple,
                "configs": {
                    "colwidths": [80, 20],
                    "side_left": False,
                    "side_right": "part",
                    "footer": False,
                },
            },
            "simple_headless": {
                "func": self._grid_simple_headless,
                "configs": {"colwidths": [100]},
            },
            "complex": self._grid_complex,
            "content": {
                "func": self._grid_content,
                "configs": {
                    "colwidths": [100],
                    "side_left": False,
                    "side_right": False,
                    "footer": False,
                },
            },
            "content_footer": {
                "func": self._grid_content,
                "configs": {
                    "colwidths": [100],
                    "side_left": False,
                    "side_right": False,
                    "footer": True,
                },
            },
            "content_side_left": {
                "func": self._grid_content,
                "configs": {
                    "colwidths": [5, 95],
                    "side_left": True,
                    "side_right": False,
                    "footer": False,
                },
            },
            "content_side_right": {
                "func": self._grid_content,
                "configs": {
                    "colwidths": [95, 5],
                    "side_left": False,
                    "side_right": True,
                    "footer": False,
                },
            },
            "content_footer_side_left": {
                "func": self._grid_content,
                "configs": {
                    "colwidths": [5, 95],
                    "side_left": True,
                    "side_right": False,
                    "footer": True,
                },
            },
            "content_footer_side_right": {
                "func": self._grid_content,
                "configs": {
                    "colwidths": [95, 5],
                    "side_left": False,
                    "side_right": True,
                    "footer": True,
                },
            },
        }

        # Dummy Document setup
        self.doc_settings, self.inline_parser = _generate_inline_parser()
        self.dummy_doc = new_document("dummy", self.doc_settings)
        self.doc_language = languages.get_language(
            self.dummy_doc.settings.language_code
        )
        self.doc_memo = Struct(
            document=self.dummy_doc,
            reporter=self.dummy_doc.reporter,
            language=self.doc_language,
            title_styles=[],
            section_level=0,
            section_bubble_up_kludge=False,
            inliner=None,
        )

        self.functions: dict[
            str, Callable[..., nodes.Node | list[nodes.Node] | None]
        ] = {
            "meta": self.meta,
            "meta_all": self.meta_all,
            "meta_links": self.meta_links,
            "meta_links_all": self.meta_links_all,
            "meta_id": self.meta_id,
            "image": self.image,
            "link": self.link,
            "collapse_button": self.collapse_button,
            "permalink": self.permalink,
        }  # ty: ignore[invalid-assignment]

        # The compiled string_links, so that regex and templates get not recompiled too often.
        #
        # Note the compiled objects are never written back onto needs_string_links.
        # This would lead to deepcopy()-errors, as needs_string_links gets some "pickled" and complex objects are
        # too complex for this.
        self.string_links = compiled_string_links(self.needs_config)

    def get_need_table(self) -> nodes.table:
        if self.layout["grid"] not in self.grids:
            raise SphinxNeedLayoutException(
                "Unknown layout-grid: {}. Supported are {}".format(
                    self.layout["grid"], ", ".join(self.grids.keys())
                )
            )

        func = self.grids[self.layout["grid"]]
        if callable(func):
            func()
        else:
            func["func"](**func["configs"])  # ty: ignore[call-non-callable, invalid-argument-type]

        return self.node_table

    def get_section(self, section: str) -> nodes.line_block | list[nodes.Element]:
        try:
            lines = self.layout["layout"][section]
        except KeyError:
            # Return nothing, if not specific configuration is given for layout section
            return []

        # Needed for PDF/Latex output, where empty line_blocks raise exceptions during build
        if len(lines) == 0:
            return []

        lines_container = nodes.line_block(classes=[f"needs_{section}"])

        for line in lines:
            # line_block_node = nodes.line_block()
            line_node = nodes.line()

            line_parsed = self._parse(line)
            line_ready = self._func_replace(line_parsed)
            line_node += line_ready
            lines_container.append(line_node)

        return lines_container

    def _parse(self, line: str) -> list[nodes.Node]:
        """
        Parses a single line/string for inline rst statements, like strong, emphasis, literal, ...

        :param line: string to parse
        :return: nodes
        """
        result, message = self.inline_parser.parse(
            line, 0, self.doc_memo, self.dummy_doc
        )
        if message:
            raise SphinxNeedLayoutException(message)
        return result

    def _label_source(self, prefix: str, label: str, postfix: str) -> str:
        """The reStructuredText of a label between a layout's ``prefix`` and
        ``postfix``: as given, unless the label would be parsed to markup the card cannot
        write, then with the label escaped, so that it is written as its text.

        A label is a name or a link type's ``outgoing`` / ``incoming``, which a project
        writes as text more often than as markup: a word such as ``a_`` (the default
        label of a link type ``a_``) is read as a reference to a target no card defines,
        which the HTML writer refuses, failing the build. Such a label, or one whose
        markup is unbalanced, is written as its text; any other is parsed as before, its
        markup and an external link included.

        :param prefix: reStructuredText before the label, as the layout gives it.
        :param label: The label.
        :param postfix: reStructuredText after it, as the layout gives it.
        :return: The reStructuredText to parse.
        """
        source = prefix + label + postfix
        if INLINE_MARKUP_CHARACTERS.isdisjoint(label):
            return source
        # a trial, in a throwaway document: a name it registers (an inline target
        # ``_`x```) must not be registered twice in the card's own, and what it reports
        # is not shown (inline markup reports warnings, below severe); the label is then
        # parsed again, in the card's document
        trial = new_document("dummy", self.doc_settings)
        trial.reporter.report_level = 4
        memo = Struct(
            document=trial,
            reporter=trial.reporter,
            language=self.doc_language,
            title_styles=[],
            section_level=0,
            section_bubble_up_kludge=False,
            inliner=None,
        )
        try:
            parsed, messages = self.inline_parser.parse(source, 0, memo, trial)
        except AttributeError:
            # a Sphinx role that reads the build environment (``:index:``, ``:pep:``,
            # ``:rfc:``, ``:download:``), which a card's parse has not: 'Values' object
            # has no attribute 'env'. The card's own parse would end the build the same
            # way, so the label is written as its text
            return prefix + _RST_SPECIAL.sub(r"\\\g<0>", label) + postfix
        if not messages and not any(
            _unresolved(node) for top in parsed for node in top.findall()
        ):
            return source
        return prefix + _RST_SPECIAL.sub(r"\\\g<0>", label) + postfix

    def _func_replace(self, section_nodes: list[nodes.Node]) -> list[nodes.Node]:
        """
        Replaces a function definition like ``<<meta(a, ,b)>>`` with the related docutils nodes.

        It takes an already existing docutils-node-tree and searches for Text-nodes containing ``<<..>>``.
        These nodes get then replaced by the return value (also a node) from the related function.

        :param section_nodes: docutils node (tree)
        :return: docutils nodes
        """
        return_nodes = []
        result: nodes.Node | list[nodes.Node] | None
        for node in section_nodes:
            if not isinstance(node, nodes.Text):
                for child in node.children:
                    new_child = self._func_replace([child])
                    node.replace(child, new_child)  # ty: ignore[unresolved-attribute]
                return_nodes.append(node)
            else:
                node_str = node.astext()
                # func_elements = re.findall(r'<<([a-z_()]*)>>', node_str)
                node_line = nodes.inline()

                line_elements = re.findall(r"(<<[^<>]+>>)|([^<>]+)", node_str)

                for line_element in line_elements:
                    text = line_element[1]
                    func_def = line_element[0]
                    # Check if normal string was detected
                    if len(text) > 0 and len(func_def) == 0:
                        node_line += nodes.Text(text)
                        result = nodes.Text(text)
                    # Check if function_definition was detected
                    elif len(text) == 0 and len(func_def) > 1:
                        from sphinx_needs.functions.functions import (
                            DynamicFunctionParsed,
                        )

                        func_def_clean = func_def.replace("<<", "").replace(">>", "")
                        df = DynamicFunctionParsed.from_string(
                            func_def_clean, allow_need=False
                        )

                        # Replace place holders
                        # Looks for {{name}}, where name must be an option of need, and replaces it with the
                        # related need content
                        args = []
                        for arg in df.args:
                            # If argument is not a string, nothing to replace
                            # (replacement in string-lists is not supported)
                            try:
                                args.append(
                                    self._replace_place_holder(arg)
                                    if isinstance(arg, str)
                                    else arg
                                )
                            except SphinxNeedLayoutException as e:
                                raise SphinxNeedLayoutException(
                                    'Referenced item "{}" in {} not available in need {}'.format(
                                        e, func_def_clean, self.need["id"]
                                    )
                                )

                        kwargs = {}
                        for key, karg in df.kwargs:
                            # If argument is not a string, nothing to replace
                            # (replacement in string-lists is not supported)
                            try:
                                kwargs[key] = (
                                    self._replace_place_holder(karg)
                                    if isinstance(karg, str)
                                    else karg
                                )
                            except SphinxNeedLayoutException as e:
                                raise SphinxNeedLayoutException(
                                    'Referenced item "{}" in {} not available in need {}'.format(
                                        e, func_def_clean, self.need["id"]
                                    )
                                )

                        try:
                            func = self.functions[df.name]
                        except KeyError:
                            raise SphinxNeedLayoutException(
                                "Used function {} unknown. Please use {}".format(
                                    df.name, ", ".join(self.functions.keys())
                                )
                            )
                        if None in args or None in kwargs.values():
                            # a placeholder names a field the need leaves unset: the
                            # element is left out, as image("field:...") leaves out its
                            # image (#2303). No argument is None otherwise: the parsed
                            # arguments are literals, and None is not one of them
                            continue
                        result = func(*args, **kwargs)

                        if result:
                            node_line += result
                    else:
                        raise SphinxNeedLayoutException(
                            f"Error during layout line parsing. This looks strange: {line_element}"
                        )

                return_nodes.append(node_line)
        return return_nodes

    def _replace_place_holder(self, data: str) -> str | None:
        """Replace each ``{{field}}`` in a layout function's argument with the need's value.

        A value is written as its text, a list as its items' text joined with ``", "``,
        as ``meta`` shows them (#2303).

        :param data: The argument, as written in the layout.
        :return: The argument with its placeholders replaced, or ``None`` if one of them
            names a field the need leaves unset (``None``) or empty (``""``, ``[]``).
        :raises SphinxNeedLayoutException: If a placeholder names no field of the need.
        """
        replace_items = re.findall(r"{{(.*)}}", data)
        for item in replace_items:
            if item not in self.need:
                raise SphinxNeedLayoutException(item)
            value = self.need[item]
            if value is None or value == "" or value == []:
                return None
            if isinstance(value, list):
                text = ", ".join(str(element) for element in value)
            else:
                text = str(value)
            # To escape { we need to use 2 of them.
            # So {{ becomes {{{{
            replace_string = f"{{{{{item}}}}}"
            data = data.replace(replace_string, text)
        return data

    def meta(
        self, name: str, prefix: str | None = None, show_empty: bool = False
    ) -> nodes.inline | list[nodes.Element]:
        """
        Returns the specific metadata of a need inside docutils nodes.
        Usage::

            <<meta('status', prefix='\\*\\*status\\*\\*: ', show_empty=True)>>

        .. note::

           You must escape all rst_content in your function strings! E.g. to get `**` one must use `\\\\*\\\\*`.

        :param name: name of the need item
        :param prefix: string as rst-code, will be added infront of the value output
        :param show_empty: If false and requested need-value is None or '', no output is returned. Default: false
        :return: docutils node
        """
        data_container = nodes.inline(classes=["needs_" + name])
        if prefix:
            prefix_node = self._parse(prefix)
            label_node = nodes.inline(classes=["needs_label"])
            label_node += prefix_node
            data_container.append(label_node)
        try:
            data = self.need[name]
        except KeyError:
            data = ""

        if data is None and not show_empty:
            return []
        elif data is None and show_empty:
            data = ""

        matching_link_confs = [
            link_conf
            for link_conf in self.string_links.values()
            if name in link_conf.options
        ]

        if isinstance(data, str):
            if len(data) == 0 and not show_empty:
                return []

            needs_string_links_option = string_link_field_names(self.needs_config)

            data_list: list[str] = (
                split_string_link_value(data)
                if name in needs_string_links_option
                else [data]
            )

            data_node = nodes.inline(classes=["needs_data"])
            for index, datum in enumerate(data_list):
                if matching_link_confs:
                    data_node += match_string_link(
                        text_item=datum,
                        data=datum,
                        need_key=name,
                        matching_link_confs=matching_link_confs,
                        render_context=self.needs_config.render_context,
                        location=(self.need["docname"], self.need["lineno"]),
                    )
                else:
                    # Normal text handling
                    ref_item = nodes.Text(datum)
                    data_node += ref_item

                if index + 1 < len(data_list):
                    # separators go *between* items, as in row_col_maker
                    data_node += nodes.emphasis("; ", "; ")

            data_container.append(data_node)

        elif isinstance(data, list):
            if len(data) == 0 and not show_empty:
                return []
            list_container = nodes.inline(classes=["needs_data_container"])
            for index, element in enumerate(data):
                if index > 0:
                    spacer = nodes.inline(classes=["needs_spacer"])
                    spacer += nodes.Text(", ")
                    list_container += spacer

                inline = nodes.inline(classes=["needs_data"])
                element_text = str(element)
                # apply string links per element, as needtable cells do -- including
                # its guard against empty ones, which would otherwise render a live
                # link to whatever the url template is with every group empty
                if matching_link_confs and element_text:
                    inline += match_string_link(
                        text_item=element_text,
                        data=element_text,
                        need_key=name,
                        matching_link_confs=matching_link_confs,
                        render_context=self.needs_config.render_context,
                        location=(self.need["docname"], self.need["lineno"]),
                    )
                else:
                    inline += nodes.Text(element)
                list_container += inline
            data_container += list_container
        else:
            data_container.append(nodes.Text(data))

        return data_container

    def meta_id(self) -> nodes.inline:
        """
        Returns the current need id as clickable and linked reference.

        Usage::

            <<meta_id()>>

        :return: docutils node
        """
        from sphinx.util.nodes import make_refnode

        id_container = nodes.inline(classes=["needs-id"])

        nodes_id_text = nodes.Text(self.need["id"])
        if self.fromdocname and (_docname := self.need["docname"]):
            try:
                id_ref = make_refnode(
                    self.app.builder,
                    fromdocname=self.fromdocname,
                    todocname=_docname,
                    targetid=self.need["id"],
                    child=nodes_id_text.deepcopy(),
                    title=self.need["id"],
                )
            except NoUri:
                # the builder leaves the need's page out (a need drawn on another
                # page, by needextract): the id alone
                id_container += nodes_id_text
            else:
                id_container += id_ref
        return id_container

    def meta_all(
        self,
        prefix: str = "",
        postfix: str = "",
        exclude: list[str] | None = None,
        no_links: bool = False,
        defaults: bool = True,
        show_empty: bool = False,
    ) -> nodes.inline:
        """
        ``meta_all()`` excludes by default the output of: ``docname``, ``lineno``, ``refid``,
        ``content``, ``collapse``, ``parts``, ``id_parent``,
        ``id_complete``, ``title``, ``is_part``, ``is_need``,
        ``type_prefix``, ``type_color``, ``type_style``, ``type``, ``type_name``, ``id``,
        ``hide``, ``sections``, ``section_name``.

        To exclude further need-data, use ``exclude``, like ``exclude=['status', 'tags']``

        To exclude nothing, set ``defaults`` to ``False``.

        Usage::

            <<meta_all(prefix='\\*\\*', postfix='\\*\\*', no_links=True)>>

        .. note::

           You must escape all rst_content in your function strings! E.g. to get `**` one must use `\\\\*\\\\*`.

        :param prefix:
        :param postfix:
        :param exclude: List of value names, which are excluded from output
        :param no_links: excludes all incoming and outgoing link types from output
        :param defaults: If True, default excludes are added. This filters out all internal data, which is normally not
                         relevant for the user.
        :param show_empty: If true, also need data with no value will be printed. Mostly useful for debugging.
        :return: docutils nodes
        """
        default_excludes = [
            name
            for name, props in NeedsCoreFields.items()
            if not props.get("show_in_layout")
        ]

        if exclude is None or not isinstance(exclude, list):
            exclude = default_excludes if defaults else []
        elif defaults:
            exclude += default_excludes

        if no_links:
            link_names = list(self.needs_schema.iter_link_field_names()) + [
                f"{x}_back" for x in self.needs_schema.iter_link_field_names()
            ]
            exclude += link_names
        data_container = nodes.inline()
        for data in self.need:
            if data in exclude:
                continue

            data_line = nodes.line()
            label = self._label_source(prefix, f"{data}:", postfix + " ")
            result = self.meta(data, label, show_empty)
            if not (show_empty or result):
                continue
            if isinstance(result, list):
                data_line += result
            else:
                data_line.append(result)

            data_container.append(data_line)

        return data_container

    def meta_links(self, name: str, incoming: bool = False) -> nodes.inline:
        """
        Documents the set links of a given link type.
        The documented links are all full clickable links to the target needs.

        :param name:  link type name
        :param incoming: If ``False``, outcoming links get documented. Use ``True`` for incoming
        :return: docutils nodes
        """
        data_container = nodes.inline(classes=[name])
        if self.needs_schema.get_link_field(name) is None:
            raise SphinxNeedLayoutException(f"Invalid link name {name} for link-type")

        from sphinx_needs.roles.need_incoming import NeedIncoming
        from sphinx_needs.roles.need_outgoing import NeedOutgoing

        node_links = (
            NeedIncoming(reftarget=self.need["id"], link_type=f"{name}_back")
            if incoming
            else NeedOutgoing(reftarget=self.need["id"], link_type=f"{name}")
        )
        node_links.append(nodes.inline(self.need["id"], self.need["id"]))
        data_container.append(node_links)
        return data_container

    def meta_links_all(
        self, prefix: str = "", postfix: str = "", exclude: list[str] | None = None
    ) -> list[nodes.line]:
        """
        Documents all used link types for the current need automatically.

        :param prefix:  prefix string
        :param postfix:  postfix string
        :param exclude:  list of link type names, which are excluded from output
        :return: docutils nodes
        """
        exclude = exclude or []
        data_container = []
        for link in self.needs_schema.iter_link_fields():
            type_key = link.name
            if self.need[type_key] and type_key not in exclude:
                outgoing_line = nodes.line()
                outgoing_label = self._label_source(
                    prefix, f"{link.display.outgoing}:", postfix + " "
                )
                outgoing_line += self._parse(outgoing_label)
                outgoing_line += self.meta_links(link.name, incoming=False)
                data_container.append(outgoing_line)

            type_key = link.name + "_back"
            if self.need[type_key] and type_key not in exclude:
                incoming_line = nodes.line()
                incoming_label = self._label_source(
                    prefix, f"{link.display.incoming}:", postfix + " "
                )
                incoming_line += self._parse(incoming_label)
                incoming_line += self.meta_links(link.name, incoming=True)
                data_container.append(incoming_line)

        return data_container

    def image(
        self,
        url: str,
        height: str | None = None,
        width: str | None = None,
        align: str | None = None,
        no_link: bool = False,
        prefix: str = "",
        is_external: bool = False,
        img_class: str = "",
    ) -> nodes.inline | list[nodes.Element]:
        """
        See https://docutils.sourceforge.io/docs/ref/rst/directives.html#images

        If **url** starts with ``icon:`` the following string is taken as icon-name and the related icon is shown.
        Example: ``icon:activity`` will show:

        .. image:: /_images/activity.png

        For all icons, see https://feathericons.com/.

        Examples::

            '<<image("_images/useblocks_logo.png", height="50px", align="center")>>',
            '<<image("icon:bell", height="20px", align="center")>>'
            '<<image("field:url", height="60px", align="center")>>'  # Get url from need['url']

        If **url** starts with ``:field`` the URL value is taken from the defined field of the current need
        object.

        .. hint:: Relative URLs

           If a relative path for the URL parameter is given, it must be relative to the documentation
           root folder and not relative to the current need location, for which it gets executed.

           Example: ``<<image("_static/picture.png")>>``,

        :param url: Relative path to the project folder or an absolute path
        :param height:
        :param width:
        :param align:
        :param no_link:
        :param prefix: Prefix string in front of the image
        :param is_external: If ``True`` url references an external image, which needs to be downloaded
        :param img_class: Custom class name for image element
        :return: An inline docutils node element
        :rtype: :class: docutils.nodes.inline
        """
        builder = self.app.builder
        env = self.app.env

        data_container = nodes.inline()
        if prefix:
            prefix_node = self._parse(prefix)
            label_node = nodes.inline(classes=["needs_label"])
            label_node += prefix_node
            data_container.append(label_node)

        # from sphinx.addnodes import
        options = {}
        if height:
            options["height"] = height
        if width:
            options["width"] = width
        if align:
            options["align"] = align

        if url is None or not isinstance(url, str):
            raise SphinxNeedLayoutException(
                "not valid url given for image function in layout"
            )

        if url.startswith("icon:"):
            if any(x in builder.name.upper() for x in ["PDF", "LATEX"]):
                # latexpdf can't handle svg files. We not to use the png format here.
                builder_extension = "png"
            else:
                builder_extension = "svg"

            # url = '_static/sphinx-needs/images/{}.{}'.format(url.split(':')[1], builder_extension)
            needs_location = os.path.dirname(__file__)
            url = os.path.join(
                needs_location,
                "images",
                f"feather_{builder_extension}",
                "{}.{}".format(url.split(":")[1], builder_extension),
            )

            # if not any(x in self.app.builder.name.upper() for x in ['PDF', 'LATEX']):
            #     # This is not needed for Latex. as latex puts the complete content in a single text file on root level
            #     # The url needs to be relative to the current document where the need is defined
            #     # Otherwise the link is aiming "too high".
            #     # Normally sphinx is doing this kind of calculation, but it looks like not in the current state
            #     subfolder_amount = self.need['docname'].count('/')
            #     url = '../' * subfolder_amount + url
        elif url.startswith("field:"):
            field = url.split(":")[1]
            try:
                value = self.need[field]
            except KeyError:
                value = ""

            if value is None or len(value) == 0:
                return []

            url = value

        if is_external:
            url_parsed = urlparse(url)
            filename = os.path.basename(url_parsed.path) + ".png"
            path = os.path.join(self.app.srcdir, "images")
            file_path = os.path.join(path, filename)

            # Download only, if file not downloaded yet
            if not os.path.exists(file_path):
                with suppress(FileExistsError):
                    os.mkdir(path)
                response = requests.get(url)
                if response.status_code == 200:
                    with open(file_path, "wb") as f:
                        f.write(response.content)

            url = file_path

        classes = []
        if len(img_class) != 0 and no_link:
            classes.extend([img_class, "no-scaled-link"])

        if len(img_class) == 0 and no_link:
            classes.extend(["needs_image", "no-scaled-link"])

        if len(img_class) == 0 and not no_link:
            classes.append("needs_image")

        image_node = nodes.image(url, classes=classes, **options)
        image_node["candidates"] = {"*": url}
        # image_node['candidates'] = '*'
        image_node["uri"] = url

        # Sphinx voodoo needed here.
        # It is not enough to just add a doctuils nodes.image, we also have to register the imag location for sphinx
        # Otherwise the images gets not copied to the later build-output location
        if _docname := self.need["docname"]:
            env.images.add_file(_docname, url)

        data_container.append(image_node)
        return data_container

    def link(
        self,
        url: str,
        text: str | None = None,
        image_url: str | None = None,
        image_height: str | None = None,
        image_width: str | None = None,
        prefix: str = "",
        is_dynamic: bool = False,
    ) -> nodes.inline:
        """
        Shows a link.
        Link can be a text, an image or both

        :param url:
        :param text:
        :param image_url:
        :param image_height:
        :param image_width:
        :param prefix: Additional string infront of the string
        :param is_dynamic: if ``True``, ``url`` is not static and gets read from need
        :return:

        Examples::

            <<link('http://sphinx-docs.org', 'Sphinx')>>
            <<link('url', 'Link', is_dynamic=True)>>  # Reads url from need[url]
        """
        data_container = nodes.inline()
        if prefix:
            prefix_node = self._parse(prefix)
            label_node = nodes.inline(classes=["needs_label"])
            label_node += prefix_node
            data_container.append(label_node)

        text = text or ""  # May be needed if only image shall be shown

        if is_dynamic:
            try:
                url = self.need[url]
            except KeyError:
                url = ""

        link_node = nodes.reference(text, text, refuri=url)

        if image_url:
            image_node = self.image(image_url, image_height, image_width, no_link=True)
            link_node.append(image_node)  # ty: ignore[invalid-argument-type]

        data_container.append(link_node)

        return data_container

    def collapse_button(
        self,
        target: str = "meta",
        collapsed: str = "Show",
        visible: str = "Close",
        initial: bool = False,
        fixed: bool = False,
    ) -> nodes.inline | None:
        """
        To show icons instead of text on the button, use collapse_button() like this::

            <<collapse_button("icon:arrow-down-circle", visible="icon:arrow-right-circle", initial=False)>>

        For the builders ``latex`` and ``latexpdf`` no output is returned, as their build results are really static
        and collapse-feature can not be implemented..

        :param target: css_name of row to collapse. Default is ``meta``
        :param collapsed: Text or image/icon string to show when target rows are collapsed
        :param visible: Text or image/icon string to show when target rows are visible
        :param initial: If True, initial status will hide rows after loading page.
        :param fixed: If True, the initial status is ``initial`` whatever the need's
            ``collapse`` says; otherwise a need with ``collapse`` true starts hidden.
        :return: docutils nodes
        """
        builder = self.app.builder
        if any(x in builder.name.upper() for x in ["PDF", "LATEX"]):
            # PDF/Latex output do not support collapse functions
            return None

        coll_container = nodes.inline(classes=["needs", "needs_collapse"])

        is_collapsed = bool(initial or (not fixed and self.need["collapse"]))

        # docutils doesn't allow to add any html-attributes beside class and id to nodes.
        # So we misused "id" for this and use "__" (2x _) as separator for row-target names
        final_targets = [x.strip() for x in target.split(",")]
        targets = [
            "target__"
            + ("hide" if is_collapsed else "show")
            + "__"
            + "__".join(final_targets)
        ]
        coll_container.attributes["ids"] = targets

        for src, hidden, main_class, dbg_class in (
            (collapsed, is_collapsed, "collapsed", "debug_on_layout_btn"),
            (visible, not is_collapsed, "visible", "debug_off_layout_btn"),
        ):
            node = nodes.inline(
                classes=["needs", main_class]
                + (["collapse_is_hidden"] if hidden else [])
            )
            coll_container.append(node)

            if src.startswith("icon:"):
                svg = _read_icon(src[5:])
                if svg is None:
                    log_warning(
                        LOGGER,
                        f"Icon {src[5:]!r} not found.",
                        "layout",
                        location=self.node,
                    )
                else:
                    node.append(nodes.raw("", svg, format="html"))
            elif src.startswith("image:"):
                node.append(
                    self.image(
                        src[6:], width="17px", no_link=True, img_class="sn_collapse_img"
                    )  # ty: ignore[invalid-argument-type]
                )
            elif src.startswith("Debug view"):
                node.append(nodes.container(classes=[dbg_class]))
            else:
                node.append(nodes.Text(src))

        return coll_container

    def permalink(
        self,
        image_url: str | None = None,
        image_height: str | None = None,
        image_width: str | None = None,
        text: str | None = None,
        prefix: str = "",
    ) -> nodes.inline:
        """
        Shows a permanent link to the need.
        Link can be a text, an image or both

        :param image_url: image for an image link
        :param image_height: None
        :param image_width: None
        :param text: text for a text link
        :param prefix: Additional string infront of the string
        :return:

        Examples::

            <<permalink()>>
            <<permalink(image_url="icon:link")>>
            <<permalink(text='¶')>>
        """

        if image_url is None and text is None:
            image_url = "icon:share-2"
            image_width = "17px"

        permalink = self.needs_config.permalink_file
        id = self.need["id"]
        permalink_url = ""
        if docname := self.need["docname"]:
            for _ in range(0, len(docname.split("/")) - 1):
                permalink_url += "../"
        permalink_url += permalink + "?id=" + id

        return self.link(
            url=permalink_url,
            text=text,
            image_url=image_url,
            image_width=image_width,
            image_height=image_height,
            prefix=prefix,
        )

    def _grid_simple(
        self,
        colwidths: list[int],
        side_left: bool | str,
        side_right: bool | str,
        footer: bool,
    ) -> None:
        """
        Creates most "simple" grid layouts.
        Side parts and footer can be activated via config.

        .. code-block:: text

            +------+---------+------+
            |      | Head    |      |
            |      +---------+      |
            |      | Meta    |      |
            | Side +---------+ Side |
            |      | Content |      |
            |      +---------+      |
            |      | Footer  |      |
            +------+---------+------+

        Only one active side is supported, as the section name is "side" for left and right section.

        If ``side_right`` or ``side_left`` is set to ``partial``, the table grids looks like::

        +------+------+------+
        |      | Head |      |
        | Side +------+ Side |
        |      | Meta |      |
        +------+------+------+
        | Content            |
        +--------------------+
        | Footer             |
        +--------------------+


        :param colwidths: List of integer for column widths
        :param side_left: False, 'full' or 'part'
        :param side_right: False, 'full' or 'part'
        :param footer:  True or False
        :return: need-table node
        """
        common_more_cols = 0
        side_left_morerows = 0
        side_right_morerows = 0

        if side_left:
            if side_left == "full":
                side_left_morerows = 2
            else:
                side_left_morerows = 1
                common_more_cols += 1
            if footer:
                side_left_morerows += 1

        if side_right:
            if side_right == "full":
                side_right_morerows = 2
            else:
                side_right_morerows = 1
                common_more_cols += 1
            if footer:
                side_right_morerows += 1

        # Table definition
        node_tgroup = nodes.tgroup(cols=common_more_cols)
        self.node_table += node_tgroup

        for width in colwidths:
            node_colspec = nodes.colspec(colwidth=width)
            node_tgroup += node_colspec

        # HEAD row
        head_row = nodes.row(classes=["need", "head"])

        if side_left:
            side_entry = nodes.entry(
                classes=["need", "side"], morerows=side_left_morerows
            )
            side_entry += self.get_section("side")
            head_row += side_entry

        head_entry = nodes.entry(classes=["need", "head"])
        head_entry += self.get_section("head")
        head_row += head_entry

        if side_right:
            side_entry = nodes.entry(
                classes=["need", "side"], morerows=side_right_morerows
            )
            side_entry += self.get_section("side")
            head_row += side_entry

        # META row
        meta_row = nodes.row(classes=["need", "meta"])
        meta_entry = nodes.entry(classes=["need", "meta"])
        meta_entry += self.get_section("meta")
        meta_row += meta_entry

        # CONTENT row
        content_row = nodes.row(classes=["need", "content"])
        content_entry = nodes.entry(
            classes=["need", "content"], morecols=common_more_cols
        )
        content_entry.insert(0, self.node.children)
        content_row += content_entry

        # Construct table
        self.node_tbody += head_row
        self.node_tbody += meta_row
        self.node_tbody += content_row

        # FOOTER row
        if footer:
            footer_row = nodes.row(classes=["need", "footer"])
            footer_entry = nodes.entry(
                classes=["need", "footer"], morecols=common_more_cols
            )
            footer_entry += self.get_section("footer")
            footer_row += footer_entry
            self.node_tbody += footer_row
        node_tgroup += self.node_tbody

    def _grid_simple_headless(self, colwidths: list[int]) -> None:
        """
        The "simple" grid without its head row: the meta row, then the content.

        .. code-block:: text

            +---------+
            | Meta    |
            +---------+
            | Content |
            +---------+

        :param colwidths: List of integer for column widths
        """
        node_tgroup = nodes.tgroup(cols=len(colwidths))
        self.node_table += node_tgroup

        for width in colwidths:
            node_colspec = nodes.colspec(colwidth=width)
            node_tgroup += node_colspec

        # META row
        meta_row = nodes.row(classes=["need", "meta"])
        meta_entry = nodes.entry(classes=["need", "meta"])
        meta_entry += self.get_section("meta")
        meta_row += meta_entry

        # CONTENT row
        content_row = nodes.row(classes=["need", "content"])
        content_entry = nodes.entry(classes=["need", "content"])
        content_entry.insert(0, self.node.children)
        content_row += content_entry

        self.node_tbody += meta_row
        self.node_tbody += content_row
        node_tgroup += self.node_tbody

    def _grid_complex(self) -> None:
        node_tgroup = nodes.tgroup(cols=6)
        self.node_table += node_tgroup

        col_widths = [10, 10, 30, 30, 10, 10]
        for width in col_widths:
            node_colspec = nodes.colspec(colwidth=width)
            node_tgroup += node_colspec

        # HEAD row
        head_row = nodes.row(classes=["head"])
        self.node_tbody += head_row
        # HEAD left
        head_left_entry = nodes.entry(classes=["head_left"], morecols=1)
        head_left_entry += self.get_section("head_left")
        head_row += head_left_entry
        # HEAD mid
        head_entry = nodes.entry(classes=["head_center"], morecols=1)
        head_entry += self.get_section("head")
        head_row += head_entry
        # HEAD right
        head_right_entry = nodes.entry(classes=["head_right"], morecols=1)
        head_right_entry += self.get_section("head_right")
        head_row += head_right_entry

        # META row
        meta_row = nodes.row(classes=["meta"])
        self.node_tbody += meta_row
        # META left
        meta_left_entry = nodes.entry(classes=["meta"], morecols=2)
        meta_left_entry += self.get_section("meta_left")
        meta_row += meta_left_entry
        # META right
        meta_right_entry = nodes.entry(classes=["meta"], morecols=2)
        meta_right_entry += self.get_section("meta_right")
        meta_row += meta_right_entry

        # CONTENT row
        content_row = nodes.row(classes=["content"])
        self.node_tbody += content_row
        content_entry = nodes.entry(classes=["content"], morecols=5)
        content_entry.insert(0, self.node.children)
        content_row += content_entry

        # FOOTER row
        footer_row = nodes.row(classes=["footer"])
        self.node_tbody += footer_row
        # FOOTER left
        footer_left_entry = nodes.entry(classes=["footer_left"], morecols=1)
        footer_left_entry += self.get_section("footer_left")
        footer_row += footer_left_entry
        # FOOTER mid
        footer_entry = nodes.entry(classes=["footer"], morecols=1)
        footer_entry += self.get_section("footer")
        footer_row += footer_entry
        # FOOTER right
        footer_right_entry = nodes.entry(classes=["footer_right"], morecols=1)
        footer_right_entry += self.get_section("footer_right")
        footer_row += footer_right_entry

        # Construct table
        node_tgroup += self.node_tbody

    def _grid_content(
        self, colwidths: list[int], side_left: bool, side_right: bool, footer: bool
    ) -> None:
        """
        Creates most "content" based grid layouts.
        Side parts and footer can be activated via config.

        +------+---------+------+
        |      | Content |      |
        | Side +---------+ Side |
        |      | Footer  |      |
        +------+---------+------+

        Only one active side is supported, as the section name is "side" for left and right section.

        :param colwidths: List of integer for column widths
        :param side_left: True or False
        :param side_right: True or False
        :param footer:  True or False
        :return: need-table node
        """
        side_morerows = 0
        if footer:
            side_morerows = 1

        # Table definition
        node_tgroup = nodes.tgroup(cols=len(colwidths))
        self.node_table += node_tgroup

        for width in colwidths:
            node_colspec = nodes.colspec(colwidth=width)
            node_tgroup += node_colspec

        # CONTENT row
        content_row = nodes.row(classes=["content"])

        if side_left:
            side_entry = nodes.entry(classes=["side", "left"], morerows=side_morerows)
            side_entry += self.get_section("side")
            content_row += side_entry

        content_entry = nodes.entry(classes=["content"])
        content_entry.insert(0, self.node.children)
        content_row += content_entry

        if side_right:
            side_entry = nodes.entry(classes=["side", "right"], morerows=side_morerows)
            side_entry += self.get_section("side")
            content_row += side_entry

        # Construct table
        self.node_tbody += content_row

        # FOOTER row
        if footer:
            footer_row = nodes.row(classes=["footer"])
            footer_entry = nodes.entry(classes=["footer"])
            footer_entry += self.get_section("footer")
            footer_row += footer_entry
            self.node_tbody += footer_row
        node_tgroup += self.node_tbody


@lru_cache
def _read_icon(name: str) -> str | None:
    """Read an icon from the internal icon set.

    return None if icon is not found.
    """
    path = Path(__file__).parent.joinpath(
        "images",
        "feather_svg",
        "{}.{}".format(name, "svg"),
    )
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


class SphinxNeedLayoutException(BaseException):
    """Raised if problems with layout handling occurs"""
