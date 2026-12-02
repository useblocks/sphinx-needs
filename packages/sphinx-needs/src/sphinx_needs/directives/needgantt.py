from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx

from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsGanttType, SphinxNeedsData
from sphinx_needs.diagrams_common import (
    DiagramBase,
    add_config,
    create_legend,
    get_debug_container,
    get_filter_para,
    linked_needs,
    no_plantuml,
    set_plantuml_paths,
)
from sphinx_needs.directives.utils import no_needs_found_paragraph
from sphinx_needs.filter_common import (
    FilterBase,
    _need_by_need,
    _report_filter_text,
    _report_parts_in_view,
    process_filters,
)
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.utils import add_doc, remove_node_from_tree

if TYPE_CHECKING:
    from typing_extensions import Unpack

logger = get_logger(__name__)

#: A bracket closes or opens a gantt element's ``[<label>]``; written as a decimal
#: character reference, PlantUML draws the bracket itself.
_LABEL_BRACKETS = str.maketrans({"[": "&#91;", "]": "&#93;"})


class Needgantt(nodes.General, nodes.Element):
    if TYPE_CHECKING:

        def __init__(
            self,
            rawsource: str,
            /,
            **kwargs: Unpack[NeedsGanttType],
        ) -> None: ...

        attributes: NeedsGanttType  # ty: ignore[invalid-attribute-override]


class NeedganttDirective(FilterBase, DiagramBase):
    """
    Directive to get gantt diagrams.
    """

    optional_arguments = 1
    final_argument_whitespace = True
    option_spec = {
        "starts_with_links": directives.unchanged,
        "starts_after_links": directives.unchanged,
        "ends_with_links": directives.unchanged,
        "milestone_filter": directives.unchanged,
        "start_date": directives.unchanged,
        "timeline": directives.unchanged,
        "duration_option": directives.unchanged,
        "completion_option": directives.unchanged,
        "no_color": directives.flag,
    }

    # Update the options_spec with values defined in the FilterBase class
    option_spec.update(FilterBase.base_option_spec)
    option_spec.update(DiagramBase.base_option_spec)

    def run(self) -> Sequence[nodes.Node]:
        env = self.env
        needs_config = NeedsSphinxConfig(env.config)
        needs_schema = SphinxNeedsData(env).get_schema()

        _id, targetid, targetnode = self.create_target("needgantt")

        starts_with_links = self.get_link_type_option("starts_with_links")
        starts_after_links = self.get_link_type_option("starts_after_links", "links")
        ends_with_links = self.get_link_type_option("ends_with_links")

        milestone_filter = self.options.get("milestone_filter")
        start_date = self.options.get("start_date")
        if start_date:
            try:
                datetime.strptime(start_date, "%Y-%m-%d")
                # datetime.fromisoformat(start_date) # > py3.7 only
            except Exception:
                raise NeedGanttException(
                    f"Given start date {start_date} is not valid. Please use YYYY-MM-DD as format. "
                    "E.g. 2020-03-27"
                )
        else:
            start_date = None  # If None we do not set a start date later

        timeline = self.options.get("timeline")
        timeline_options = ["daily", "weekly", "monthly"]
        if timeline and timeline not in timeline_options:
            raise NeedGanttException(
                "Given scale value {} is invalid. Please use: {}".format(
                    timeline, ",".join(timeline_options)
                )
            )
        else:
            timeline = None  # Timeline/scale not set later

        no_color = "no_color" in self.options

        duration_option = self.options.get(
            "duration_option", needs_config.duration_option
        )
        completion_option = self.options.get(
            "completion_option", needs_config.completion_option
        )

        for option_name in (duration_option, completion_option):
            option = needs_schema.get_extra_field(option_name)
            if option is None:
                log_warning(
                    logger,
                    f"Option '{option_name}' used in needgantt is not defined in needs options.",
                    "config",
                    None,
                )
                return []
            if option.type not in {"integer", "number"}:
                log_warning(
                    logger,
                    f"Schema for option '{option_name}' is not 'integer' or 'number' as required by needgantt.",
                    "config",
                    None,
                )
                return []

        attributes: NeedsGanttType = {
            "docname": env.docname,
            "lineno": self.lineno,
            "target_id": targetid,
            "starts_with_links": starts_with_links,
            "starts_after_links": starts_after_links,
            "ends_with_links": ends_with_links,
            "milestone_filter": milestone_filter,  # ty: ignore[invalid-argument-type]
            "start_date": start_date,
            "timeline": timeline,
            "no_color": no_color,
            "duration_option": duration_option,
            "completion_option": completion_option,
            **self.collect_filter_attributes(),
            **self.collect_diagram_attributes(),
        }

        gantt_node = Needgantt("", **attributes)
        self.set_source_info(gantt_node)

        add_doc(env, env.docname, "needgantt")

        return [targetnode, gantt_node]

    def get_link_type_option(self, name: str, default: str = "") -> list[str]:
        link_types = [
            x.strip() for x in re.split(";|,", self.options.get(name, default))
        ]
        needs_schema = SphinxNeedsData(self.env).get_schema()
        conf_link_types_name = [link.name for link in needs_schema.iter_link_fields()]

        final_link_types = []
        for link_type in link_types:
            if link_type is None or link_type == "":
                continue
            if link_type not in conf_link_types_name:
                # reported and left out, as needsequence and needflow leave out a
                # name that is no link type
                log_warning(
                    logger,
                    link_type + " does not exist in configuration option needs_links",
                    "needgantt",
                    location=self.get_location(),
                )
                continue

            final_link_types.append(link_type)
        return final_link_types


def process_needgantt(
    app: Sphinx,
    doctree: nodes.document,
    fromdocname: str,
    found_nodes: list[nodes.Element],
) -> None:
    # Replace all needgantt nodes with a list of the collected needs.
    env = app.env
    needs_config = NeedsSphinxConfig(app.config)

    # NEEDGANTT
    # for node in doctree.findall(Needgantt):
    for node in found_nodes:
        assert isinstance(node, Needgantt)
        if not needs_config.include_needs:
            remove_node_from_tree(node)
            continue

        current_needgantt: NeedsGanttType = node.attributes
        all_needs_dict = SphinxNeedsData(env).get_needs_view()

        content = []
        try:
            if "sphinxcontrib.plantuml" not in app.extensions:
                raise ImportError
            from sphinxcontrib.plantuml import generate_name, plantuml
        except ImportError:
            no_plantuml(node)
            continue

        plantuml_block_text = ".. plantuml::\n\n   @startgantt   @endgantt"
        puml_node = plantuml(plantuml_block_text)

        # Add source origin
        puml_node.line = current_needgantt["lineno"]
        puml_node.source = env.doc2path(current_needgantt["docname"])

        puml_node["uml"] = "@startgantt\n"

        # Adding config
        config = current_needgantt["config"]
        puml_node["uml"] += add_config(config)

        found_needs = process_filters(
            app,
            all_needs_dict,
            current_needgantt,
            origin="needgantt",
            location=node,
        )
        _report_parts_in_view(needs_config, found_needs, "needgantt", node)

        is_milestone_of = None
        if milestone_filter := current_needgantt["milestone_filter"]:
            # read need by need below: what its text shows is reported here as well, so
            # that a filter no need is tested on is reported too
            _report_filter_text(milestone_filter, needs_config, node)
            # one test for both loops below, so that a failing filter is reported once
            is_milestone_of = _need_by_need(
                milestone_filter,
                needs_config,
                location=node,
                needs=all_needs_dict.values(),
                origin_docname=current_needgantt["docname"],
            )

        # Scale/timeline handling
        if current_needgantt["timeline"]:
            puml_node["uml"] += "printscale {}\n".format(current_needgantt["timeline"])

        # Project start date handling
        start_date_string = current_needgantt["start_date"]
        if start_date_string:
            try:
                start_date = datetime.strptime(start_date_string, "%Y-%m-%d")
                # start_date = datetime.fromisoformat(start_date_string)  # > py3.7 only
            except Exception:
                raise NeedGanttException(
                    'start_date "{}"for needgantt is invalid. '
                    'File: {}:current_needgantt["lineno"]'.format(
                        start_date_string, current_needgantt["docname"]
                    )
                )

            # PlantUML also understands the ISO date, so it is passed through as given
            puml_node["uml"] += "Project starts {}\n".format(
                start_date.strftime("%Y-%m-%d")
            )

        # Element handling
        puml_node["uml"] += "\n' Elements definition \n\n"
        el_completion_string = ""
        el_color_string = ""
        for need in found_needs:
            complete = None

            is_milestone = is_milestone_of is not None and bool(is_milestone_of(need))

            # PlantUML refuses the whole chart for a label that spans lines, is empty or
            # holds a bracket, and a part's title (its text) may do each: the label is
            # the title on one line, the id when that is empty, and a bracket as the
            # character reference the chart draws as the bracket itself
            label = (" ".join(need["title"].split()) or need["id"]).translate(
                _LABEL_BRACKETS
            )
            if current_needgantt["milestone_filter"] and is_milestone:
                gantt_element = "[{}] as [{}] lasts 0 days\n".format(label, need["id"])
            else:  # Normal gantt element handling
                duration_option = current_needgantt["duration_option"]
                duration = need[duration_option]
                complete_option = current_needgantt["completion_option"]
                complete = need[complete_option]
                if not duration:
                    need_location = (
                        f" (located: {need['docname']}:{need['lineno']})"
                        if need["docname"]
                        else ""
                    )
                    log_warning(
                        logger,
                        "Duration not set or invalid for needgantt chart. "
                        f"Need: {need['id']!r}{need_location}. Duration: {duration!r}",
                        "needgantt",
                        location=node,
                    )
                    duration = 1
                else:
                    if isinstance(duration, float):
                        # float durations not supported by plantuml
                        duration = round(duration)
                gantt_element = "[{}] as [{}] lasts {} days\n".format(
                    label, need["id"], duration
                )

            # tasks are declared as "[<label>] as [<id>]", which binds every later
            # "[...]" reference to the id; a reference to the label would not raise,
            # it would silently declare a second, zero length task of that name
            if complete:
                if isinstance(complete, float):
                    # plantuml's gantt grammar takes an INTEGER percentage, the same way it
                    # takes an integer number of days above. Releases up to 1.2022.14
                    # tolerated `90.0%`; 1.2026.8 rejects the statement outright with
                    # "Syntax Error? (Assumed diagram type: gantt)", which takes the whole
                    # chart with it -- and a completion field typed `number` (this project's
                    # own documentation uses one) is exactly how a float arrives here
                    complete = round(complete)
                el_completion_string += "[{}] is {}% completed\n".format(
                    need["id"], complete
                )

            if need["type_color"]:
                el_color_string += "[{}] is colored in {}\n".format(
                    need["id"], need["type_color"]
                )

            puml_node["uml"] += gantt_element

        puml_node["uml"] += "\n' Element links definition \n\n"
        puml_node["uml"] += (
            "\n' Deactivated, as currently supported by plantuml beta only"
        )

        puml_node["uml"] += "\n' Element completion definition \n\n"
        puml_node["uml"] += el_completion_string + "\n"

        puml_node["uml"] += "\n' Element color definition \n\n"
        if current_needgantt["no_color"]:
            puml_node["uml"] += "' Color support deactivated via flag"
        else:
            puml_node["uml"] += el_color_string + "\n"

        # Constrain handling
        puml_node["uml"] += "\n' Constraints definition \n\n"
        puml_node["uml"] += "\n' Constraints definition \n\n"
        for need in found_needs:
            is_milestone = is_milestone_of is not None and bool(is_milestone_of(need))
            for con_type in (
                "starts_with_links",
                "starts_after_links",
                "ends_with_links",
            ):
                if is_milestone:
                    keyword = "happens"
                elif con_type in ["starts_with_links", "starts_after_links"]:
                    keyword = "starts"
                else:
                    keyword = "ends"

                if con_type in ["starts_after_links", "ends_with_links"]:
                    start_end_sync = "end"
                else:
                    start_end_sync = "start"

                for link_type in current_needgantt[con_type]:
                    for start_need in linked_needs(need, link_type, all_needs_dict):
                        gantt_constraint = "[{}] {} at [{}]'s {}\n".format(
                            need["id"], keyword, start_need["id"], start_end_sync
                        )
                        puml_node["uml"] += gantt_constraint

        # Create a legend
        if current_needgantt["show_legend"]:
            puml_node["uml"] += create_legend(needs_config.types)

        puml_node["uml"] += "\n@endgantt"
        set_plantuml_paths(puml_node, env, current_needgantt["docname"])

        scale = int(current_needgantt["scale"])
        # if scale != 100:
        puml_node["scale"] = scale

        puml_node = nodes.figure("", puml_node)

        puml_node["align"] = current_needgantt["align"] or "center"

        if current_needgantt["caption"]:
            # Make the caption to a link to the original file.
            try:
                if "SVG" in app.config.plantuml_output_format.upper():
                    file_ext = "svg"
                else:
                    file_ext = "png"
            except Exception:
                file_ext = "png"

            gen_flow_link = generate_name(app, puml_node.children[0], file_ext)
            current_file_parts = fromdocname.split("/")
            subfolder_amount = len(current_file_parts) - 1
            img_location = (
                "../" * subfolder_amount + "_images/" + gen_flow_link[0].split("/")[-1]
            )
            flow_ref = nodes.reference(
                "t", current_needgantt["caption"], refuri=img_location
            )
            puml_node += nodes.caption("", "", flow_ref)

        content.append(puml_node)

        if len(found_needs) == 0:
            content = [
                no_needs_found_paragraph(current_needgantt.get("filter_warning"))
            ]
        if current_needgantt["show_filters"]:
            content.append(get_filter_para(current_needgantt))  # ty: ignore[invalid-argument-type]

        if current_needgantt["debug"]:
            content += get_debug_container(puml_node)  # ty: ignore[unsupported-operator]

        puml_node["class"] = ["needgantt"]
        node.replace_self(content)


class NeedGanttException(BaseException):
    """Errors during Gantt handling"""
