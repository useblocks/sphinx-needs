from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx

from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsPieType, SphinxNeedsData
from sphinx_needs.debug import measure_time
from sphinx_needs.directives.utils import no_needs_found_paragraph
from sphinx_needs.exceptions import NeedsInvalidFilter
from sphinx_needs.filter_common import (
    FilterBase,
    _report_parts_in_view,
    _view_candidates,
    filter_needs_parts,
    filter_scope_ids,
)
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.utils import (
    add_doc,
    check_and_get_external_filter_func,
    import_matplotlib,
    remove_node_from_tree,
    save_matplotlib_figure,
)

if TYPE_CHECKING:
    from typing_extensions import Unpack

logger = get_logger(__name__)


class Needpie(nodes.General, nodes.Element):
    if TYPE_CHECKING:

        def __init__(
            self,
            rawsource: str,
            /,
            **kwargs: Unpack[NeedsPieType],
        ) -> None: ...

        attributes: NeedsPieType  # ty: ignore[incompatible-attribute-override]


class NeedpieDirective(FilterBase):
    """
    Directive to plot diagrams with the help of matplotlib

    .. versionadded: 0.4.4
    """

    has_content = True

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True

    option_spec = {
        "legend": directives.flag,
        "explode": directives.unchanged_required,
        "labels": directives.unchanged_required,
        "style": directives.unchanged_required,
        "colors": directives.unchanged_required,
        "text_color": directives.unchanged_required,
        "shadow": directives.flag,
        "status": FilterBase.base_option_spec["status"],
        "tags": FilterBase.base_option_spec["tags"],
        "types": FilterBase.base_option_spec["types"],
        "filter": FilterBase.base_option_spec["filter"],
        "filter-func": FilterBase.base_option_spec["filter-func"],
        "filter_warning": FilterBase.base_option_spec["filter_warning"],
        # ubCode compatibility: accepted and ignored by Sphinx-Needs.
        "cypher": directives.unchanged,
    }

    # This replaces FilterBase's option_spec rather than extending it, since a chart
    # takes only some of the filter options: the four selection options are its scope,
    # and `sort_by` / `export_id` / `show_filters` have nothing to act on in a chart.

    def run(self) -> Sequence[nodes.Node]:
        env = self.env

        id = env.new_serialno("needpie")
        targetid = f"needpie-{env.docname}-{id}"
        targetnode = nodes.target("", "", ids=[targetid])

        content = self.content
        title = self.arguments[0] if self.arguments else ""
        text_color = self.options.get("text_color")
        style = self.options.get("style")
        legend = "legend" in self.options

        explode = self.options.get("explode")
        if explode:
            explode = explode.split(",")
            explode = [float(ex) for ex in explode]  # Transform all values to floats

        labels = self.options.get("labels")
        if labels:
            labels = labels.split(",")

        colors = self.options.get("colors")
        if colors:
            colors = colors.split(",")

        shadow = "shadow" in self.options

        filter_attributes = self.collect_filter_attributes()

        attributes: NeedsPieType = {
            "docname": env.docname,
            "lineno": self.lineno,
            "target_id": targetid,
            "status": filter_attributes["status"],
            "tags": filter_attributes["tags"],
            "types": filter_attributes["types"],
            "filter": filter_attributes["filter"],
            "title": title,
            "content": content,  # ty: ignore[invalid-argument-type]
            "legend": legend,
            "explode": explode,
            "style": style,
            "labels": labels,
            "colors": colors,
            "shadow": shadow,
            "text_color": text_color,
            "filter_func": filter_attributes["filter_func"],
            "filter_warning": filter_attributes["filter_warning"],
        }
        pie_node = Needpie("", **attributes)
        self.set_source_info(pie_node)

        add_doc(env, env.docname, "needpie")

        return [targetnode, pie_node]


@measure_time("needpie")
def process_needpie(
    app: Sphinx,
    doctree: nodes.document,
    fromdocname: str,
    found_nodes: list[nodes.Element],
) -> None:
    env = app.env
    needs_data = SphinxNeedsData(env)
    needs_config = NeedsSphinxConfig(env.config)

    matplotlib = import_matplotlib()

    if matplotlib is None and found_nodes and needs_config.include_needs:
        log_warning(
            logger,
            "Matplotlib is not installed and required by needpie. "
            "Install with `sphinx-needs[plotting]` to use.",
            "mpl",
            None,
            once=True,
        )

    # NEEDFLOW
    # for node in doctree.findall(Needpie):
    for node in found_nodes:
        assert isinstance(node, Needpie)
        if not needs_config.include_needs:
            remove_node_from_tree(node)
            continue

        current_needpie: NeedsPieType = node.attributes

        if matplotlib is None:
            message = "Matplotlib missing for needpie plot"
            if current_needpie["title"]:
                message += f" {current_needpie['title']!r}"
            node.replace_self(nodes.error("", nodes.paragraph(text=message)))
            continue

        # Set matplotlib style
        style_previous_to_script_execution = matplotlib.rcParams
        if current_needpie["style"]:
            matplotlib.style.use(current_needpie["style"])
        else:
            matplotlib.style.use("default")

        content = current_needpie["content"]

        # the selection options are the scope: the needs each content line is
        # counted over, resolved once for the whole chart (None if unscoped)
        scope_ids = filter_scope_ids(
            needs_data.get_needs_view(),
            needs_config,
            status=current_needpie["status"],
            tags=current_needpie["tags"],
            types=current_needpie["types"],
            filter=current_needpie["filter"],
            location=node,
            origin_docname=current_needpie["docname"],
        )

        sizes = []
        # what each line is tested on: needs and their parts, or needs alone
        need_list = _view_candidates(needs_data.get_needs_view(), needs_config)
        if content and not current_needpie["filter_func"]:
            for line in content:
                if line.isdigit():
                    sizes.append(abs(float(line)))
                else:
                    found = filter_needs_parts(
                        need_list,
                        needs_config,
                        line,
                        location=node,
                        origin_docname=current_needpie["docname"],
                    )
                    if scope_ids is not None:
                        found = [
                            need for need in found if need["id_complete"] in scope_ids
                        ]
                    _report_parts_in_view(
                        needs_config, found, f"needpie line {line!r}", node, counts=True
                    )
                    sizes.append(len(found))
        elif current_needpie["filter_func"] and not content:
            # check and get filter_func
            try:
                ff_result = check_and_get_external_filter_func(
                    current_needpie.get("filter_func")
                )
            except NeedsInvalidFilter as e:
                log_warning(
                    logger,
                    str(e),
                    "filter_func",
                    location=node,
                )
                remove_node_from_tree(node)
                continue

            # execute filter_func code
            if ff_result:
                args = ff_result.args.split(",") if ff_result.args else []
                args_context = {
                    f"arg{index + 1}": arg for index, arg in enumerate(args)
                }

                # a filter-func receives only the needs in the scope, and receives
                # them as the same view an unscoped chart hands it; its own numbers
                # are whatever it returns
                ff_needs = (
                    need_list
                    if scope_ids is None
                    else need_list.filter_id_complete(scope_ids)
                )

                sizes = []
                ff_result.func(needs=ff_needs, results=sizes, **args_context)

                # check items in sizes
                if not isinstance(sizes, list):
                    logger.error(
                        f"The returned values from the given filter_func {ff_result.sig!r} is not valid."
                        " It must be a list."
                    )
                for item in sizes:
                    if not isinstance(item, int) and not isinstance(item, float):
                        logger.error(
                            f"The returned values from the given filter_func {ff_result.sig!r} is not valid. "
                            "It must be a list with items of type int/float."
                        )

        elif current_needpie["filter_func"] and content:
            logger.error(
                "filter_func and content can't be used at the same time for needpie."
            )
        else:
            logger.error("Both filter_func and content are not used for needpie.")

        labels = current_needpie["labels"]
        if labels is None:
            labels = [""] * len(sizes)

        colors = current_needpie["colors"]
        if colors is None:
            # Set default colors, if nothing is given
            colors = matplotlib.rcParams["axes.prop_cycle"].by_key()["color"]
        else:
            # Remove space from color names
            colors = [x.strip() for x in colors]

        explode = current_needpie["explode"]
        if explode is None:
            explode = [0] * len(labels)

        shadow = current_needpie["shadow"]
        text_color = current_needpie["text_color"]

        fig, axes = matplotlib.pyplot.subplots(
            figsize=(8, 4), subplot_kw={"aspect": "equal"}
        )

        pie_kwargs = {
            "labels": labels,
            "startangle": 90,
            "explode": explode,
            "autopct": lambda pct: label_calc(pct, sizes),  # noqa: B023
            "shadow": shadow,
            "colors": colors,
        }

        if text_color:
            pie_kwargs["textprops"] = {"color": text_color}

        total = sum(float(s) for s in sizes)
        if total > 0:
            wedges, _texts, autotexts = axes.pie(
                sizes, normalize=total >= 1, **pie_kwargs
            )
        elif sizes:
            # matplotlib >= 3.11 raises "All wedge sizes are zero" when every value
            # is 0 (e.g. a pie over zero needs). Draw equal placeholder wedges so
            # the pie and its legend still render, then hide them so no misleading
            # proportions are shown.
            wedges, _texts, autotexts = axes.pie(
                [1.0] * len(sizes), normalize=True, **pie_kwargs
            )
            for wedge in wedges:
                wedge.set_visible(False)
        else:
            # no data at all (a configuration error was already logged above)
            wedges, _texts, autotexts = [], [], []

        ratio = 20  # we will remove all labels with size smaller 5%
        legend_enforced = False
        for i in range(len(sizes)):
            # remove leading and following spaces from the labels
            labels[i] = labels[i].strip()
            if sizes[i] < (sum(sizes) / ratio) or sizes[i] == 0:
                _texts[i].set_visible(False)
                autotexts[i].set_visible(False)
                current_needpie["legend"] = True
                legend_enforced = True

        # We have to add the percent and absolut number to the legend,
        # as not all elements are now visible.
        if legend_enforced:
            for i in range(len(sizes)):
                if sum(sizes) > 0:
                    labels[i] = (
                        f"{labels[i]} {100 * sizes[i] / sum(sizes):.1f}% ({sizes[i]:.0f})"
                    )
                else:
                    labels[i] = f"{labels[i]} {0.0:.1f}% ({sizes[i]:.0f})"

        if text_color:
            for autotext in autotexts:
                autotext.set_color(text_color)
        axes.axis("equal")

        # Legend preparation
        if current_needpie["legend"]:
            axes.legend(
                wedges,
                labels,
                title="legend",
                loc="center left",
                bbox_to_anchor=(0.8, 0, 0.5, 1),
            )

        matplotlib.pyplot.setp(autotexts, size=8, weight="bold")

        if current_needpie["title"]:
            axes.set_title(current_needpie["title"])

        # Final storage

        if len(sizes) == 0 or all(s == 0 for s in sizes):
            # nothing is shown, so no image file is written either
            node.replace_self(
                no_needs_found_paragraph(current_needpie.get("filter_warning"))
            )
        else:
            # We need to calculate an unique pie-image file name
            target_id: str = node["ids"][0]
            hash_value = hashlib.sha256(target_id.encode()).hexdigest()[:5]
            image_node = save_matplotlib_figure(
                app, fig, f"need_pie_{hash_value}", fromdocname
            )

            # Add lineno to node
            image_node.line = current_needpie["lineno"]

            # normally the title is more understandable for a person who needs alt
            if current_needpie["title"]:
                image_node["alt"] = current_needpie["title"]

            node.replace_self(image_node)

        # Cleanup matplotlib
        # Reset the style configuration:
        matplotlib.rcParams = style_previous_to_script_execution

        # Close the figure, to free consumed memory.
        # Otherwise we will get: RuntimeWarning from matplotlib:
        matplotlib.pyplot.close(fig)


def label_calc(pct: float, allvals: Iterable[float]) -> str:
    absolute = int(round(pct / 100.0 * sum(allvals)))  # noqa: RUF046
    return f"{pct:.1f}%\n({absolute:d})"
