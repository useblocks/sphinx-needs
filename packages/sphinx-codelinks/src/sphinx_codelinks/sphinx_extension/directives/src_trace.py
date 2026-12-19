import os
from collections.abc import Callable, Collection, Mapping
from pathlib import Path, PurePath, PurePosixPath
from typing import Any, ClassVar, Literal, TypeVar

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.entity import scope_language
from sphinx_codelinks.analyse.models import (
    MultilineNeed,
    OneLineNeed,
)
from sphinx_codelinks.analyse.references import _relative_posix
from sphinx_codelinks.config import (
    CodeLinksConfig,
    CodeLinksProjectConfigType,
    locate_src_dir,
    need_id_refs_marker_fields,
)
from sphinx_codelinks.source_discover.config import CommentType
from sphinx_codelinks.sphinx_extension.debug import measure_time
from sphinx_codelinks.sphinx_extension.need_id_refs import need_id_refs_store
from sphinx_codelinks.sphinx_extension.project_analysis import (
    SourcePage,
    collect_need_id_refs,
    fill_remote_url,
    prepare_analyse_config,
    url_context,
)
from sphinx_codelinks.sphinx_extension.rediscovery import (
    ScopeKind,
    ScopeRecord,
    build_output_dirs,
    builtin_header_warnings,
    discover_scope,
    file_fingerprint,
    files_fingerprint,
    git_states,
    header_units_store,
    is_unread,
    report_analyse_warning,
    scope_store,
    source_pages_store,
)
from sphinx_needs.api import (
    InvalidNeedException,
    NeedItemSource,
    NeedSourceHop,
    NeedSourcePhysical,
    NeedSourceSemantic,
    create_need,
    generate_need_id,
    ingest_need_record,
)
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.utils import add_doc, coerce_to_boolean

_Class = TypeVar("_Class")

try:
    from sphinx_needs.api import generative_directive
except ImportError:  # sphinx-needs before 9.5.0: src-trace runs in imported content

    def generative_directive(cls: _Class) -> _Class:
        """The class as it is: this sphinx-needs does not say whether a directive is in
        imported content."""
        return cls


logger = logging.getLogger(__name__)

Marker = OneLineNeed | MultilineNeed
"""A marker ``src-trace`` creates a need from."""

NEED_DIRECTIVE_OPTIONS: frozenset[str] = frozenset(
    {
        "id",
        "jinja_content",
        "status",
        "tags",
        "collapse",
        "hide",
        "style",
        "layout",
        "template",
        "pre_template",
        "post_template",
        "constraints",
    }
)
"""The options of a need directive (``.. req::``) besides the project's extra and link
fields: a multi-line need takes these, and those fields, and nothing else."""

RECORD_KEYS: frozenset[str] = frozenset({"type", "title", "content", "doctype"})
"""The keys a multi-line need's record sets itself, never from an option."""


def _code_physical(
    srcdir: str | os.PathLike[str],
    path: str | os.PathLike[str],
    start_line: int | None = None,
    end_line: int | None = None,
) -> NeedSourcePhysical | None:
    """Where an analysed file is, for its ``code`` hop: under the ``"srcdir"`` root.

    The path is POSIX and relative to the Sphinx source directory, with ``..`` for a file
    outside it; ``None`` where no relative path exists (another drive, on Windows).

    Sphinx-Needs' own rule for a file's location (its private ``physical_for``),
    computed here because this package imports no private Sphinx-Needs name;
    ``tests/test_source_hops.py`` holds the two equal.
    """
    try:
        relative = os.path.relpath(os.path.abspath(path), os.path.abspath(srcdir))
    except ValueError:
        return None
    return NeedSourcePhysical(
        root="srcdir",
        path=PurePath(relative).as_posix(),
        start_line=start_line,
        end_line=end_line,
    )


def missing_scope(
    project: str,
    src_dir: Path,
    written: tuple[str, str],
    kind: ScopeKind,
    target: str,
) -> tuple[str, str] | None:
    """Why a ``src-trace`` scope names no existing path: the warning's subtype and
    text, or ``None`` when it names one.

    The project's ``src_dir`` comes first (``codelinks.src_dir``): when it is no
    directory, every scope below it is missing, and the one message names the
    directory that is (a typo, or a folder moved or deleted), as it is written in
    the configuration. Otherwise a ``:directory:`` (or the whole project, ``"./"``)
    must name a directory below it (``codelinks.missing_directory``, naming the
    option's value as written) and a ``:file:`` a file (``codelinks.missing_file``,
    #2069). Probed with :mod:`os.path`, which never raises.

    :param project: The directive's ``:project:``.
    :param src_dir: The project's source directory, anchored and resolved.
    :param written: The ``src_dir`` value as written, and the configuration it is
        written in (:func:`_configuration_file`).
    :param kind: The scope's kind (:meth:`SourceTracingDirective.scope`).
    :param target: The scope's path, relative to ``src_dir``, as written.
    :return: The subtype and the text after ``src-trace:``, or ``None``.
    """
    if not os.path.isdir(src_dir):
        problem = "is not a directory" if os.path.exists(src_dir) else "does not exist"
        value, where = written
        return (
            "src_dir",
            f"project {project!r}: src_dir {value!r} (in {where}) {problem}",
        )
    path = (src_dir / target).resolve()
    if kind == "file" and not os.path.isfile(path):
        return "missing_file", f"{target} is not a file below {src_dir.as_posix()}"
    if kind == "directory" and not os.path.isdir(path):
        problem = "is not a directory" if os.path.exists(path) else "does not exist"
        return (
            "missing_directory",
            f":directory: {target!r} {problem} below the src_dir of project {project!r}",
        )
    return None


def _configuration_file(confdir: str | Path, config: CodeLinksConfig) -> str:
    """Where a project's ``src_dir`` is written, for a message: the TOML file
    ``src_trace_config_from_toml`` names (as given, or the file an inherited
    ``[codelinks]`` table came from) when it exists, else :file:`conf.py`."""
    if config.config_from_toml and Path(confdir, config.config_from_toml).is_file():
        return Path(config.config_from_toml).as_posix()
    return "conf.py"


def code_hop(
    marker: Marker,
    filepath: Path,
    srcdir: str | os.PathLike[str],
    comment_type: CommentType,
) -> NeedSourceHop:
    """Where a need ``src-trace`` creates came from before the page: its ``code`` hop.

    **Provisional**, as Sphinx-Needs' hops are: it reaches no ``needs.json``.

    - ``physical``: the analysed file under the ``"srcdir"`` root
      (:func:`_code_physical`), and the marker's 1-based lines -- a one-line need's own
      line for both, a multi-line need's open and close lines.
    - ``semantic``: the entity the marker is attached to (``scope.semantic``), outermost
      first, each component's ``kind`` and ``name`` as the analysis gives them, and a Rust
      trait impl's ``trait`` as an extra; on the last component, the entity itself, the
      analysis' rendering of its qualified name (``scope.qualified_name``:
      ``ns::Widget::draw``, ``<Widget as Shape>::area``, ``Shape.area.<locals>.inner``) as
      a ``("qualified_name", ...)`` extra, after a trait: a rendering of the parts, which
      adds no identity and which ``name_chain`` leaves out. ``None`` for a marker attached
      to no named entity (the file, nothing, a YAML or JSONC entry). The kinds are the
      analysis' entity kinds, read with ``language``; what identifies the entity is
      :func:`~sphinx_codelinks.analyse.entity.name_chain`, not the kinds. The entity's
      own lines (``scope.start``, ``scope.end``) are not recorded: they do not identify
      it.
    - ``language``: the file's language (``scope.language``, or
      :func:`~sphinx_codelinks.analyse.entity.scope_language` where the marker is
      attached to no entity, which gives the same name).

    :param marker: The one-line or multi-line need.
    :param filepath: The analysed file, absolute.
    :param srcdir: The Sphinx source directory.
    :param comment_type: The project's comment type.
    """
    if isinstance(marker, MultilineNeed):
        start = int(marker.source["start"]["line"])
        end = int(marker.source["end"]["line"])
    else:
        start = end = marker.source_map["start"]["row"] + 1
    scope = marker.scope
    parts = scope["semantic"] if scope is not None else None
    qualified_name = scope["qualified_name"] if scope is not None else None
    return NeedSourceHop(
        kind="code",
        physical=_code_physical(srcdir, filepath, start, end),
        semantic=None
        if parts is None
        else tuple(
            NeedSourceSemantic(
                kind=part["kind"],
                name=part["name"],
                extras=(
                    *((("trait", part["trait"]),) if "trait" in part else ()),
                    *(
                        (("qualified_name", qualified_name),)
                        if index == len(parts) - 1 and qualified_name is not None
                        else ()
                    ),
                ),
            )
            for index, part in enumerate(parts)
        ),
        language=scope["language"]
        if scope is not None
        else scope_language(comment_type, filepath),
    )


def from_document(docname: str, target: str) -> Path:
    """``target`` (relative to the output directory, POSIX) relative to the page of
    ``docname`` -- the depth-dependent local URL value."""
    depth = len(PurePosixPath(docname).parents) - 1
    return Path(*[".."] * depth, target)


def _line_span(oneline_need: Marker) -> str:
    """The marker's line, or ``first-Llast`` for a one-line marker spanning several
    lines; a multi-line need's open line, where its type, title and options are."""
    start = oneline_need.source_map["start"]["row"] + 1
    end = oneline_need.source_map["end"]["row"] + 1
    if isinstance(oneline_need, MultilineNeed):
        return str(start)
    return str(start) if start == end else f"{start}-L{end}"


def generate_str_link_name(oneline_need: Marker, target_filepath: Path) -> str:
    """The local URL field's value: the copied file's path and the marker's line.

    POSIX on every platform: the value becomes the link's href.
    """
    return f"{target_filepath.as_posix()}#L{_line_span(oneline_need)}"


def generate_remote_url(
    oneline_need: Marker,
    target_filepath: Path,
    dirs: dict[str, Path],
    remote_url_pattern: str,
    commit: str | None,
) -> str:
    """The remote URL field's value: the project's ``remote_url_pattern``, filled in.

    ``{path}`` is the file's path below the git root (or the source directory's path,
    outside a git repository), POSIX on every platform as a URL path is; ``{line}`` the
    marker's line.
    """
    remote_path = dirs["remote_src_dir"] / target_filepath.relative_to(
        dirs["target_dir"]
    )
    return fill_remote_url(
        remote_url_pattern, commit, remote_path, _line_span(oneline_need)
    )


#: the marker field names ``add_need`` took as its own keywords and ``create_need``
#: takes as arguments, rather than as fields
_CREATION_ARGUMENTS = (
    "content",
    "doctype",
    "jinja_content",
    "full_title",
    "allow_type_coercion",
)


def would_be_id(
    app: Sphinx,
    need: Mapping[str, Any],
    *,
    route: Literal["marker", "record"] = "marker",
) -> str | None:
    """The id a need ``src-trace`` creates is given: its ``id``, else the one
    Sphinx-Needs generates for a need without one (``generate_need_id``), from what
    :meth:`SourceTracingDirective.render_needs` passes. ``None`` when Sphinx-Needs
    refuses the need before any id exists (an unknown type, ``needs_id_required``).

    The two routes generate it from different things, so ``route`` says which one
    ``need`` is for:

    - ``"marker"``, a one-line marker's fields, given to ``create_need``: a
      ``full_title`` among them is its ``full_title`` argument, declared as a field or
      not (as ``add_need`` took it), so the id is hashed from it -- unless the project
      has a link type of that name, which is only the link (#2466), or it is not a
      string (a ``list[str]`` marker field), which is no full title (#2479);
    - ``"record"``, a multi-line need's record (:func:`multiline_record`), given to
      ``ingest_need_record``: that path passes no ``full_title`` argument -- a
      ``full_title`` the project declares is only the field -- so the id is hashed from
      the title, whatever ``full_title`` the record holds (#2410).
    """
    given = need.get("id")
    if given is not None:
        return given if isinstance(given, str) and given else None
    if NeedsSphinxConfig(app.config).id_required:
        return None
    full_title = need.get("full_title") if route == "marker" else None
    if full_title is not None:
        # a link type of that name is only the link (#2466); before the schema is
        # built (called outside a build) no link type is known
        try:
            links = set(SphinxNeedsData(app.env).get_schema().iter_link_field_names())
        except RuntimeError:
            links = set()
        # only a string is a full title (#2479): checked here rather than left to
        # generate_need_id, which does not refuse any other value in sphinx-needs 9.2
        if "full_title" in links or not isinstance(full_title, str):
            full_title = None
    try:
        return generate_need_id(
            app,
            str(need.get("type")),
            str(need.get("title")),
            str(need.get("content", "")),
            full_title=full_title,
        )
    except InvalidNeedException:  # an unknown type, which create_need refuses too
        return None


def multiline_record(
    mneed: MultilineNeed, fields: Collection[str]
) -> tuple[dict[str, Any] | None, list[tuple[int, str]]]:
    """The record a multi-line need is created from: its options limited to the need
    directive's, converted as the directive converts them.

    A block's option values are directive strings, so it takes what ``.. req::`` takes
    (:data:`NEED_DIRECTIVE_OPTIONS` and the project's extra and link fields) and nothing
    else: a key lowercased first, as docutils lowercases a directive's option names; a
    key it does not take -- ``parts``, ``docname``, the directive-only ``delete`` -- is
    ignored with a warning; ``jinja_content`` is a flag; and an empty ``id`` is refused
    with the directive's message.

    :param mneed: The multi-line need.
    :param fields: The project's extra and link field names.
    :return: The record, or ``None`` when the directive would refuse the need, and the
        warnings to report, as ``(source line, message)`` in option order.
    """
    open_line = int(mneed.source["start"]["line"])
    option_lines: Mapping[str, int] = mneed.source.get("option_lines") or {}
    # the record's own keys, as the analysis wrote them; an option never replaces one
    record: dict[str, Any] = {
        key: value for key, value in mneed.need.items() if key in RECORD_KEYS
    }
    notes: list[tuple[int, str]] = []
    refused = False
    for written, value in mneed.need.items():
        if written in RECORD_KEYS:
            continue
        line = option_lines.get(written, open_line)
        key = written.lower()
        invalid: str | None = None
        if key in RECORD_KEYS:
            # the producer's wording for a key the block sets itself
            notes.append(
                (
                    line,
                    f"multi-line need option {written!r} repeats the block's own "
                    f"{key!r}: ignored",
                )
            )
        elif key in record:
            notes.append(
                (
                    line,
                    f"multi-line need option {written!r} repeats {key!r}: the first "
                    "value is kept",
                )
            )
        elif key not in NEED_DIRECTIVE_OPTIONS and key not in fields:
            notes.append(
                (
                    line,
                    f"multi-line need option {written!r} is not an option a multi-line "
                    "need takes: ignored",
                )
            )
        elif key == "id" and not value:
            invalid = "'id' must not be empty"
        elif key == "jinja_content":
            try:
                record[key] = coerce_to_boolean(value)
            except ValueError as err:
                invalid = str(err)
        else:
            record[key] = value
        if invalid is not None:
            refused = True
            notes.append(
                (
                    line,
                    "invalid_option: multi-line need could not be created: Invalid "
                    f"value for {key!r} option: {invalid}",
                )
            )
    return (None if refused else record), notes


def report_oneline_warnings(src_analyse: SourceAnalyse, root: Path) -> None:
    """Report the analysis' warnings, each at its source line, of the type
    :func:`.rediscovery.report_analyse_warning` gives it.

    :param src_analyse: An analysis that has run.
    :param root: The root the locations are relative to, as for the other warnings at a
        source line.
    """
    for warning in src_analyse.warnings:
        report_analyse_warning(warning, root)


def _configuration_read(confdir: str | Path, config: CodeLinksConfig) -> str:
    """What the projects were read from, for a message: :file:`conf.py`, and the TOML
    file ``src_trace_config_from_toml`` names when it exists -- for a ``[codelinks]``
    table inherited through ``extend``, the file the table came from."""
    if config.config_from_toml:
        toml_file = Path(confdir, config.config_from_toml)
        if toml_file.is_file():
            return f"conf.py or the [codelinks] table of {toml_file}"
    return "conf.py"


def validate_option(options: dict[str, str]) -> None:
    if "project" not in options:
        raise ValueError("Project option must be set.")
    if "file" in options and "directory" in options:
        raise ValueError("Either file or directory options can be set.")


class SourceTracing(nodes.General, nodes.Element):
    pass


# generative: never run in the content of an imported need, drawn or hidden, where
# sphinx-needs reports it once (sphinx-needs#1320, #2658)
@generative_directive
class SourceTracingDirective(SphinxDirective):
    required_arguments = 0
    optional_arguments = 0
    final_argument_whitespace = True
    # this enables content in the directive
    has_content = False
    option_spec: ClassVar[dict[str, Callable[[str], str]] | None] = {
        "project": directives.unchanged_required,
        "file": directives.unchanged_required,
        "directory": directives.unchanged_required,
    }

    def _need_source(self, hop: NeedSourceHop) -> NeedItemSource:
        """The source of a need this directive creates: its ``code`` hop
        (:func:`code_hop`), then the page (and an included file) the directive is
        written on, at the directive's lines; its ``lineno`` is the line the directive is
        written on, as a need directive's is."""
        source = NeedItemSource.from_directive(self, first=(hop,))
        # a body is the marker's, not the directive's content: parse it at this line
        return NeedItemSource(
            source.hops,
            lineno=source.lineno,
            lineno_content=self.lineno,
            parser_lineno=self.lineno,
        )

    @measure_time("src-trace")
    def run(self) -> list[nodes.Node]:
        validate_option(self.options)

        project = self.options["project"]
        # get source tracing config
        src_trace_sphinx_config = CodeLinksConfig.from_sphinx(self.env.config)

        # load config
        if project not in src_trace_sphinx_config.projects:
            # a typo, or a project only a file the TOML `extend`s declared while the
            # TOML has a [codelinks] table of its own, which replaces the base's whole
            logger.warning(
                f"src-trace: project {project!r} is not configured: no project of "
                "that name in "
                f"{_configuration_read(self.env.app.confdir, src_trace_sphinx_config)}",
                location=self.get_location(),
                type="codelinks",
                subtype="config",
            )
            return []
        src_trace_conf: CodeLinksProjectConfigType = src_trace_sphinx_config.projects[
            project
        ]
        src_discover_config = src_trace_conf["source_discover_config"]
        src_dir = locate_src_dir(
            self.env.app.confdir, src_trace_sphinx_config, src_discover_config
        )
        out_dir = Path(self.env.app.outdir)

        kind, target = self.scope()
        source_files = discover_scope(
            src_dir,
            src_discover_config,
            kind,
            target,
            exclude=build_output_dirs(
                self.env.app, parents=not src_discover_config.gitignore
            ),
        )
        missing = missing_scope(
            project,
            src_dir,
            (
                Path(src_discover_config.src_dir).as_posix(),
                _configuration_file(self.env.app.confdir, src_trace_sphinx_config),
            ),
            kind,
            target,
        )
        if missing is not None:
            # a scope that names no existing path traces nothing and the build goes
            # on (#2069); the scope is still recorded, so the path created reads this
            # document again
            subtype, text = missing
            logger.warning(
                f"src-trace: {text}",
                location=self.get_location(),
                type="codelinks",
                subtype=subtype,
            )

        # add source files into the dependency (discovery's paths are canonical
        # already: resolving them again would only walk the file system a second time)
        # https://www.sphinx-doc.org/en/master/extdev/envapi.html#sphinx.environment.BuildEnvironment.note_dependency
        for source_file in source_files:
            self.env.note_dependency(str(source_file))
        # and record the scope, so that a file ADDED to it re-reads this document
        # (a new file is a dependency of nothing; ``rediscovery.find_outdated_scopes``)
        if kind == "file":
            found = file_fingerprint(src_dir, target)
        else:
            found = files_fingerprint(source_files, (src_dir / target).resolve())

        analyse_config = prepare_analyse_config(
            self.env.app.confdir,
            src_trace_sphinx_config,
            src_trace_conf,
            src_dir=src_dir,
            src_files=source_files,
        )
        preprocessor = analyse_config.preprocessor
        if preprocessor is not None and preprocessor.compile_commands is not None:
            # Editing an explicitly-configured compile_commands.json changes the
            # flags (hence which #if branches are active, hence the extracted
            # markers), so register it as a build dependency to trigger a rebuild.
            # (Auto-discovered databases are located per-file inside the analysis
            # and are not tracked here.)
            self.env.note_dependency(str(preprocessor.compile_commands))
        src_analyse = SourceAnalyse(
            analyse_config,
            name=project,
            builtin_header_warnings=builtin_header_warnings(self.env),
            unit_memo=header_units_store(self.env),
            git_states=git_states(self.env),
            # the build forms its links from remote_url_pattern (url_context), never
            # from the remote URL: deriving one per marker would only warn (#2653)
            derive_remote_url=False,
        )
        src_analyse.run(log_summary=False)
        # and the files the extraction read besides the discovered ones: a source
        # read through the compilation-database entry that includes it depends on
        # that entry's main file and the headers it includes (a unity file usually
        # lives in the build directory, outside every scope)
        for dependency in sorted(src_analyse.dependencies):
            self.env.note_dependency(str(dependency))
        report_oneline_warnings(
            src_analyse, src_analyse.git_root or src_analyse.analyse_config.src_dir
        )

        # The fields' string links are registered once, at config-inited
        # (``sphinx_extension/string_links.py``): written here, at read time, they
        # were lost in every ``-j N`` worker.
        context = url_context(
            src_trace_sphinx_config, src_trace_conf, src_analyse, src_dir, out_dir
        )

        # keep the @need-ids references, to be attached once every need is known, and
        # the pages of the files their local URLs name
        marker_fields = need_id_refs_marker_fields(
            src_trace_sphinx_config, src_trace_conf
        )
        if marker_fields:
            records, pages = collect_need_id_refs(
                src_analyse, project, context, marker_fields
            )
            need_id_refs_store(self.env).setdefault(self.env.docname, []).extend(
                records
            )
            source_pages_store(self.env).setdefault(self.env.docname, []).extend(pages)

        # render needs from the source files
        rendered_needs = self.render_needs(
            src_analyse,
            context.local_url_field,
            context.remote_url_field,
            context.dirs,
            context.remote_url_pattern,
        )
        skipped = self._deferred
        src_analyse.log_summary(
            f", {len(skipped)} skipped (already defined)" if skipped else ""
        )
        # record the scope, and the needs another document owns: its change re-reads
        # this one (``rediscovery.find_outdated_scopes``)
        deferred = tuple(
            dict.fromkeys(
                (need_id, owner)
                for need_id, owner in skipped
                if owner != self.env.docname
            )
        )
        scope_store(self.env).setdefault(self.env.docname, []).append(
            ScopeRecord(
                project=project,
                kind=kind,
                target=target,
                fingerprint=found,
                deferred=deferred,
                pending=src_analyse.pending,
                toolchains=src_analyse.toolchain_record(),
                spec_files=src_analyse.spec_record(),
            )
        )

        # for post-processing of need links
        # https://github.com/useblocks/sphinx-needs/issues/1210
        add_doc(self.env, self.env.docname)

        return rendered_needs

    def scope(self) -> tuple[ScopeKind, str]:
        """The directive's scope: ``:file:``, else ``:directory:``, else the project's
        whole source directory (``"./"``)."""
        if "file" in self.options:
            return "file", self.options["file"]
        return "directory", self.options.get("directory", "./")

    def defined_elsewhere(
        self,
        oneline_need: Marker,
        need_id: str | None,
        filepath: Path,
        root: Path,
    ) -> bool:
        """Whether a need with this marker's id exists already; if so, warn once at the
        marker's line (a multi-line need's open line) and remember the owner, for
        :meth:`run`.

        ``need_id`` is the one sphinx-needs will use: written in the marker, or generated
        by Sphinx-Needs (:func:`would_be_id`). The first owner keeps an id -- another
        ``src-trace`` directive, a hand-written need, an imported one: codelinks never
        takes an id over. A need of a document this build has still to read is the
        previous build's and about to be purged, so it does not count: it is removed,
        and this directive defines the need.
        """
        if need_id is None:
            return False
        data = SphinxNeedsData(self.env)
        existing = data.get_needs_mutable().get(need_id)
        if existing is None:
            return False
        owner = existing.get("docname")
        if isinstance(owner, str) and owner and is_unread(self.env, owner):
            data.remove_need(need_id)
            return False
        where = (
            f"in document {owner!r}"
            if isinstance(owner, str) and owner
            else "by an external need"
        )
        # two markers of this document's own scopes generating one id is a title
        # collision, not an overlap: the cure differs
        cure = (
            "give the markers distinct ids"
            if owner == self.env.docname
            else "narrow one directive's scope"
        )
        kind = (
            "multi-line need"
            if isinstance(oneline_need, MultilineNeed)
            else "one-line need"
        )
        logger.warning(
            f"{kind} {need_id!r} is already defined {where}: not created again "
            f"by the src-trace directive in {self.env.docname!r} ({cure})",
            type="codelinks",
            subtype="duplicate_need",
            location=f"{_relative_posix(filepath, root)}:"
            f"{oneline_need.source_map['start']['row'] + 1}",
        )
        self._deferred.append((need_id, owner if isinstance(owner, str) else ""))
        return True

    def ingest_multiline(
        self,
        mneed: MultilineNeed,
        record: dict[str, Any],
        notes: list[tuple[int, str]],
        filepath: Path,
        location: Callable[[int], str],
        *,
        need_id: str | None,
        project_template: bool,
        hop: NeedSourceHop,
    ) -> list[nodes.Node] | None:
        """Create one multi-line need: its record, through ``ingest_need_record``.

        Its content is parsed in the markup its ``doctype`` names, anchored at the
        body's first line in the source file, so a message about the body names that
        file and line; the need itself is recorded at this directive, as a one-line
        need is. Two exceptions, ``needimport``'s: a need rendered through a template
        (its own, or one the project gives) is parsed as the page's markup, the
        template's; and a markup no parser of the project claims falls back to the
        page's, warned once per directive and markup, for a need whose content is
        parsed (not hidden, not blank).

        :param mneed: The multi-line need.
        :param record: Its record (:func:`multiline_record`), the URL fields added.
        :param notes: The warnings :func:`multiline_record` gave, reported here.
        :param filepath: The analysed file.
        :param location: The warning location of a line of the source file.
        :param need_id: The id the need gets (:func:`would_be_id`).
        :param project_template: Whether the project gives needs a template (the
            ``template`` field's default, or a predicate): a need it may apply to counts
            as rendered through one.
        :param hop: The need's ``code`` hop (:func:`code_hop`).
        :return: The need's nodes, or ``None`` when Sphinx-Needs refuses the need (warned
            at the open line).
        """
        for line, message in notes:
            logger.warning(
                message,
                type="codelinks",
                subtype="multiline_need",
                location=location(line),
            )
        open_line = mneed.source_map["start"]["row"] + 1
        doctype = record.get("doctype")
        markup = doctype if isinstance(doctype, str) and doctype else None
        if record.get("template") or project_template:
            # a template is a file of the project, written in the page's markup
            markup = None
        content_start = mneed.source.get("content_start")
        # :func:`multiline_record` keeps only keys the project knows, so the keys
        # ``ingest_need_record`` drops as unknown to it are none: a sink, not read
        unknown: set[str] = set()

        def ingest(markup: str | None) -> list[nodes.Node]:
            created, _ = ingest_need_record(
                self.env.app,
                self.state,
                record,
                need_source=self._need_source(hop),
                content_markup=markup,
                content_source=(
                    (os.path.abspath(filepath), int(content_start["line"]))
                    if markup is not None and content_start
                    else None
                ),
                unknown_keys=unknown,
            )
            return created

        try:
            try:
                return ingest(markup)
            except InvalidNeedException as err:
                # raised before the need is recorded: try again in the page's markup
                if err.type != "content_markup" or markup is None:
                    raise
                # the page's own suffix, so the body keeps its source anchor; with no
                # parser claiming that either (neither reStructuredText nor MyST), the
                # page's parser unanchored
                page = os.path.splitext(self.env.doc2path(self.env.docname))[1]
                try:
                    created = ingest(page)
                except InvalidNeedException as again:
                    if again.type != "content_markup":
                        raise
                    created = ingest(None)
                self._warn_unclaimed(markup, err.message, record, need_id)
                return created
        except InvalidNeedException as err:
            logger.warning(
                f"{err.type}: multi-line need could not be created: {err.message}",
                type="codelinks",
                subtype="multiline_need",
                location=location(open_line),
            )
            return None

    def _warn_unclaimed(
        self, markup: str, reason: str, record: Mapping[str, Any], need_id: str | None
    ) -> None:
        """Warn, once per directive and markup, that a need's content was parsed as
        the page's markup because no parser claims its own -- unless the need is hidden
        or its content blank, when nothing was parsed."""
        if markup in self._unclaimed or not str(record.get("content", "")).strip():
            return
        need = (
            SphinxNeedsData(self.env).get_needs_mutable().get(need_id)
            if need_id is not None
            else None
        )
        if need is not None and need["hide"]:
            return
        self._unclaimed.add(markup)
        reason = reason.removeprefix("Content markup ").removesuffix(
            "; only reStructuredText and MyST parsers are supported."
        )
        logger.warning(
            f"Multi-line needs declare doctype {markup!r}, which this project cannot "
            f"parse content in: {reason}. Their content was parsed as this page's markup "
            "instead. Add the suffix to source_suffix with a reStructuredText or MyST "
            "parser, or map the markup to a suffix it parses.",
            type="codelinks",
            subtype="multiline_need",
            location=self.get_location(),
        )

    def render_needs(
        self,
        src_analyse: SourceAnalyse,
        local_url_field: str | None,
        remote_url_field: str | None,
        dirs: dict[str, Path],
        remote_url_pattern: str | None = None,
    ) -> list[nodes.Node]:
        """Render the needs from the virtual docs; a need whose id is defined already
        is skipped (:meth:`defined_elsewhere`).

        One-line and multi-line needs are one list, in the order of their first line
        (a multi-line need's open line) across the analysed files, as the analysis
        sorts one-line needs: so of two markers with one id, whatever their kinds, the
        earlier keeps it.

        With local URLs, each file a need is created from is recorded as a
        :class:`SourcePage` for this document -- copied and paged by every HTML build,
        never here.
        """
        rendered_needs: list[nodes.Node] = []
        self._deferred: list[tuple[str, str]] = []
        anchors: dict[str, tuple[str, list[tuple[int, str, str]]]] = {}
        root = src_analyse.git_root or src_analyse.analyse_config.src_dir
        multiline_needs = src_analyse.multiline_needs
        markers: list[Marker] = sorted(
            [*src_analyse.oneline_needs, *multiline_needs],
            key=lambda marker: (
                marker.source_map["start"]["row"],
                os.path.normcase(os.path.normpath(marker.filepath)),
                marker.source_map["start"]["column"],
            ),
        )
        # the markups whose content was parsed as the page's, warned once each
        self._unclaimed: set[str] = set()
        fields: frozenset[str] = frozenset()
        project_template = False
        if multiline_needs:
            schema = SphinxNeedsData(self.env).get_schema()
            fields = frozenset(
                [*schema.iter_extra_field_names(), *schema.iter_link_field_names()]
            )
            # a default or a predicate of any declaration of the template, global or a
            # need type's (which may not apply to the need: which one applies is only
            # known when the need is created, after its markup is chosen)
            project_template = schema.declares_default("template")
        for marker in markers:
            filepath = src_analyse.analyse_config.src_dir / marker.filepath

            def location(line: int, filepath: Path = filepath) -> str:
                return f"{_relative_posix(filepath, root)}:{line}"

            record: dict[str, Any] | None = None
            notes: list[tuple[int, str]] = []
            if isinstance(marker, MultilineNeed):
                record, notes = multiline_record(marker, fields)
                if record is None:
                    # an option the need directive would refuse: so is the need
                    for line, message in notes:
                        logger.warning(
                            message,
                            type="codelinks",
                            subtype="multiline_need",
                            location=location(line),
                        )
                    continue
            # the id sphinx-needs gives the need: the marker's, or the generated one (#2082)
            need_id = (
                would_be_id(self.env.app, marker.need)
                if record is None
                else would_be_id(self.env.app, record, route="record")
            )
            if self.defined_elsewhere(marker, need_id, filepath, root):
                continue
            target_filepath = dirs["target_dir"] / filepath.relative_to(dirs["src_dir"])
            # the copy's path relative to the output directory, POSIX
            target = target_filepath.relative_to(dirs["out_dir"]).as_posix()
            local_link_name = None
            remote_link_name = None
            if local_url_field:
                # the copy's path, relative to this document's page
                local_link_name = generate_str_link_name(
                    marker, from_document(self.env.docname, target)
                )
            if remote_url_field and remote_url_pattern is not None:
                remote_link_name = generate_remote_url(
                    marker,
                    target_filepath,
                    dirs,
                    remote_url_pattern,
                    src_analyse.git_commit_rev,
                )

            # where the need comes from: the marker in its file, then this directive
            hop = code_hop(
                marker,
                filepath,
                self.env.srcdir,
                src_analyse.analyse_config.comment_type,
            )
            created: list[nodes.Node] | None = None
            if isinstance(marker, MultilineNeed) and record is not None:
                if local_url_field and local_link_name is not None:
                    record[local_url_field] = local_link_name
                if remote_url_field and remote_link_name is not None:
                    record[remote_url_field] = remote_link_name
                created = self.ingest_multiline(
                    marker,
                    record,
                    notes,
                    filepath,
                    location,
                    need_id=need_id,
                    project_template=project_template,
                    hop=hop,
                )
            elif marker.need:
                # render needs from one-line marker
                # the marker's fields but its title, type and id, which are the
                # creation's own arguments; its link types apart, as create_need
                # takes them
                schema = SphinxNeedsData(self.env).get_schema()
                link_names = frozenset(schema.iter_link_field_names())
                values: dict[str, str | list[str]] = {
                    field_name: field_value
                    for field_name, field_value in marker.need.items()
                    if field_name not in ("title", "type", "id")
                }
                if local_url_field and local_link_name is not None:
                    values[local_url_field] = local_link_name
                if remote_url_field and remote_link_name is not None:
                    values[remote_url_field] = remote_link_name
                marker_id = marker.need.get("id")
                # the names add_need took as its own keywords and create_need takes
                # as arguments, unless the project declares a field of the name; any
                # other name is a field or a link, and one no field has is refused
                declared = {
                    *link_names,
                    *schema.iter_core_field_names(),
                    *schema.iter_extra_field_names(),
                }
                # the marker's value as written, as add_need took and recorded it
                arguments: dict[str, Any] = {
                    name: values.pop(name)
                    for name in _CREATION_ARGUMENTS
                    if name in values and name not in declared
                }
                # a declared full_title is the field, and still the full title the
                # generated id is derived from, as add_need took it: the id is the
                # one would_be_id predicts; a link type of that name is only the
                # link (#2466); a value that is not a string (a list[str] marker
                # field) is no full title, and only a declared field holds it (#2479)
                if "full_title" in values and "full_title" not in link_names:
                    arguments["full_title"] = values["full_title"]
                full_title = arguments.get("full_title")

                try:
                    _, created = create_need(
                        self.env.app,
                        self.state,
                        self._need_source(hop),
                        str(marker.need["type"]),
                        str(marker.need["title"]),
                        id=None if marker_id is None else str(marker_id),
                        content=arguments.get("content", ""),
                        doctype=arguments.get("doctype"),
                        jinja_content=arguments.get("jinja_content"),
                        full_title=full_title if isinstance(full_title, str) else None,
                        allow_type_coercion=arguments.get("allow_type_coercion", True),
                        fields={k: v for k, v in values.items() if k not in link_names},
                        links={k: v for k, v in values.items() if k in link_names},
                    )
                except InvalidNeedException as err:
                    # a marker that fits the style, but a need Sphinx-Needs refuses
                    # (an id ``needs_id_regex`` rejects, say): warn, as for the others
                    logger.warning(
                        f"{err.type}: one-line need could not be created: {err.message}",
                        type="codelinks",
                        subtype="oneline",
                        location=location(marker.source_map["start"]["row"] + 1),
                    )
            if created is None:
                continue
            rendered_needs.extend(created)
            # a need sphinx-needs refused was skipped above (no anchor), so need_id
            # is the need's id here
            if local_url_field and need_id is not None:
                # the page's [docs] link back to the need, resolved when written
                line = marker.source_map["start"]["row"] + 1
                anchors.setdefault(target, (str(filepath), []))[1].append(
                    (line, self.env.docname, need_id)
                )

        if anchors:
            source_pages_store(self.env).setdefault(self.env.docname, []).extend(
                SourcePage(source, target, tuple(found))
                for target, (source, found) in anchors.items()
            )
        return rendered_needs
