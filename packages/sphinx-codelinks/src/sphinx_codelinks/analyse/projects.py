import json

from sphinx_codelinks.analyse.analyse import BuiltinHeaderWarnings, SourceAnalyse
from sphinx_codelinks.config import (
    CodeLinksConfig,
    CodeLinksProjectConfigType,
    remote_url_pattern_fills,
)
from sphinx_codelinks.logger import get_logger

logger = get_logger(__name__)


class AnalyseProjects:
    def __init__(self, codelink_config: CodeLinksConfig) -> None:
        self.projects_configs: dict[str, CodeLinksProjectConfigType] = (
            codelink_config.projects
        )
        self.projects_analyse: dict[str, SourceAnalyse] = {}
        self.outdir = codelink_config.outdir
        self.set_remote_url = codelink_config.set_remote_url

    def run(self) -> None:
        # one per run: each builtin-header warning is made once across the projects
        warnings = BuiltinHeaderWarnings()
        for project, config in self.projects_configs.items():
            # with remote URLs on, a project's pattern forms its records' remote_url, as
            # it forms the Sphinx build's links; else it is derived from the remote URL
            pattern = config.get("remote_url_pattern")
            if not (isinstance(pattern, str) and pattern):
                pattern = None
            # a pattern that cannot be filled leaves the project's remote links out
            # (#2707; ``cmd.analyse`` has warned), with remote URLs on or off: no
            # pattern, and none derived from the remote URL in its place either
            fills = pattern is None or remote_url_pattern_fills(pattern)
            src_analyse = SourceAnalyse(
                config["analyse_config"],
                name=project,
                builtin_header_warnings=warnings,
                remote_url_pattern=pattern if fills and self.set_remote_url else None,
                derive_remote_url=fills,
            )
            src_analyse.run()
            self.projects_analyse[project] = src_analyse

    def dump_markers(self) -> None:
        output_path = self.outdir / "marked_content.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        to_dump = {
            project: [marker.to_dict() for marker in analyse.all_marked_content]
            for project, analyse in self.projects_analyse.items()
        }
        with output_path.open("w") as f:
            json.dump(to_dump, f)
        logger.debug(f"codelinks: marked content dumped to {output_path}")
