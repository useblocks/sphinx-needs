import contextlib
import os
import shutil
from collections.abc import Iterator  # only in python 3.11 afterwards
from pathlib import Path, PurePosixPath
from timeit import default_timer as timer  # Used for timing measurements
from typing import Any, cast

from sphinx.application import Sphinx
from sphinx.builders.html import StandaloneHTMLBuilder
from sphinx.config import Config as _SphinxConfig
from sphinx.environment import BuildEnvironment
from sphinx.util import logging
from sphinx.util.fileutil import copy_asset

from sphinx_codelinks.analyse.analyse import forget_reported_sysroots
from sphinx_codelinks.config import (
    DEFAULT_CONFIG_TOML,
    CodeLinksConfig,
    CodeLinksConfigType,
    CodeLinksKeyTypeError,
    CodeLinksProjectConfigType,
    check_configuration,
    declared_link_types,
    effective_local_url_field,
    generate_project_configs,
    get_rst_ignored_warning,
    is_back_link_name,
    load_codelinks_table,
    need_id_refs_field_names,
    remote_url_pattern_warnings,
    remote_url_placeholder_warnings,
    url_fields_warning,
)
from sphinx_codelinks.logger import configure_sphinx
from sphinx_codelinks.sphinx_extension import debug
from sphinx_codelinks.sphinx_extension.directives.src_trace import (
    SourceTracing,
    SourceTracingDirective,
)
from sphinx_codelinks.sphinx_extension.html_wrapper import html_wrapper
from sphinx_codelinks.sphinx_extension.need_id_refs import need_id_refs_store
from sphinx_codelinks.sphinx_extension.project_analysis import (
    SourcePage,
    git_root_warnings,
)
from sphinx_codelinks.sphinx_extension.rediscovery import (
    attach_on_post_processing,
    config_only_refs_store,
    effective_pages,
    find_affected_documents,
    find_outdated_scopes,
    merge_info,
    note_documents_to_read,
    purge_doc,
    purged_documents,
    purged_targets,
    reset_builtin_header_warnings,
    reset_git_states,
    scope_store,
    source_pages_store,
)
from sphinx_codelinks.sphinx_extension.string_links import register_string_links
from sphinx_needs.api import add_field, add_need_type
from ub_project import ProjectConfigError

logger = logging.getLogger(__name__)

#: what the ``.ignore`` at the root of each output and doctree directory holds: everything
#: below it, so that discovery with ``gitignore = true`` never traces a build's output
IGNORE_ALL = b"*\n"

#: The ``[codelinks]`` keys a ``-D`` never suppresses. Sphinx refuses a ``-D`` for
#: these two -- ``projects`` is a dict, ``outdir`` has a ``Path`` default ("unsupported
#: type") -- yet keeps the key in ``config.overrides``, so skipping the TOML value would
#: honour an override that was never applied.
NOT_OVERRIDABLE_FROM_D = ("projects", "outdir")


def _register_sn_field(name: str, description: str) -> None:
    """Register a typed string field with sphinx-needs.

    A typed field defaults to ``None`` and is stripped before schema validation,
    whereas an untyped registration (``add_extra_option`` with no ``schema``)
    defaults to ``""`` and would trip a strict ``unevaluatedProperties: false``
    schema on needs that never set it.
    """
    add_field(name, description, schema={"type": "string"})


def _name_local_link_field(app: Sphinx, name: str) -> None:
    """Name the local-link field to sphinx-needs, whose unreleased needs.json draft
    leaves it out of every record (its value is a path into this build's own output).

    A private call of sphinx-needs, looked up rather than assumed: a sphinx-needs
    without it (the published 9.4.0) is left alone. sphinx-needs reads no setting of
    this extension.
    """
    try:
        from sphinx_needs import _needsfile_draft
    except ImportError:
        return
    name_it = getattr(_needsfile_draft, "_name_local_link_field", None)
    if callable(name_it):
        name_it(app, name)


def _check_sphinx_needs_dependency(app: Sphinx) -> bool:
    """Check if sphinx-needs is actually loaded as an extension."""
    # Check if sphinx-needs is in the loaded extensions
    if "sphinx_needs" not in app.extensions:
        error_msg = (
            "sphinx-codelinks requires sphinx-needs to be loaded as an extension.\n"
            "Please ensure 'sphinx_needs' is properly installed and added to your extensions list in conf.py:\n"
            "   extensions = ['sphinx_needs', 'sphinx_codelinks', ...]\n"
            f"Currently loaded extensions: {list(app.extensions.keys())}\n"
            f"Configured extensions: {app.config.extensions}"
        )
        logger.error(error_msg)
        return False
    return True


def setup(app: Sphinx) -> dict[str, Any]:
    # Route the shared analyse layer's logging through Sphinx (verbosity,
    # colour, suppress_warnings, warning stream) instead of stderr.
    configure_sphinx(show_warning_types=bool(app.config.show_warning_types))
    # Check if sphinx-needs is available and properly configured
    if not _check_sphinx_needs_dependency(app):
        logger.error(
            "Failed to initialize sphinx-codelinks due to missing sphinx-needs dependency"
        )
        return {
            "version": "builtin",
            "parallel_read_safe": True,
            "parallel_write_safe": True,
        }

    app.add_node(SourceTracing)
    app.add_directive("src-trace", SourceTracingDirective)
    CodeLinksConfig.add_config_values(app)

    app.connect("config-inited", load_config_from_toml, priority=10)
    app.connect(
        "config-inited", update_sn_extra_options, priority=11
    )  # run early otherwise, extra options are not set for nested_parse
    # after the fields are registered, and before Sphinx-Needs compiles the string
    # links (its ``compile_string_links`` listener runs at priority 551)
    app.connect("config-inited", register_string_links, priority=12)
    app.connect("config-inited", update_sn_types)
    app.connect("config-inited", check_sphinx_configuration)

    app.connect("env-before-read-docs", prepare_env)
    # a file added to a src-trace scope re-reads the hosting document (#2040)
    app.connect("env-get-outdated", find_outdated_scopes)
    app.connect("env-purge-doc", purge_doc)
    app.connect("env-merge-info", merge_info)
    # after every read and merge: the projects no directive traces are scanned, and
    # the documents whose needs' references changed are written
    # (early, before an env-updated handler of another extension resolves the needs)
    app.connect("env-updated", find_affected_documents, priority=100)
    # after every need is collected and before needextend is applied: a user's
    # needextend of the references field wins
    app.connect("needs-before-post-processing", attach_on_post_processing)
    app.connect("html-collect-pages", generate_code_page)
    app.connect("html-page-context", add_custom_css)
    app.connect("builder-inited", builder_inited)
    app.connect("build-finished", debug.process_timing)
    return {
        "version": "builtin",
        # the environment holds the source pages since #2070: an older one (no page
        # records) is discarded by Sphinx, so the first build after an upgrade reads
        # every document once and records them; 2: every need records its code hop
        # (an environment at 1 holds needs without one); 3: the code hop's entity
        # carries its qualified name; 4: a reference marker's ids end at the next marker
        # on the line, and a marker matches a whole word (the references an environment
        # at 3 holds were extracted by the old rule), and the marker settings carry their
        # fields (an older pickled configuration has none); 5: the libclang engine applies
        # a compilation database as the build does -- each entry's directory is the
        # working directory, and a source with no entry is read through an entry that
        # includes it -- so the records an environment at 4 holds for such sources were
        # extracted without them; 6: the libclang engine passes clang's builtin headers,
        # so an #if on what they define (UINT32_MAX, __has_include(<stdatomic.h>)) takes
        # another arm than in the records an environment at 5 holds; 7: the libclang
        # engine leaves a compilation database entry's `--` out, so the records an
        # environment at 6 holds for an entry with one were extracted from every arm
        # (an options-ending `--`) or not at all (`-Xlinker --`); 8: the libclang engine
        # reads the target an entry declares (its `--target`, its compiler's name) and the
        # `[preprocessor] target` setting, so the records an environment at 7 holds for a
        # cross build were extracted for the machine that read them; 9: a file whose
        # target the engine cannot read (an entry's own `--target` or the setting naming
        # a triple libclang does not model, a compiler named for a GCC triple whose
        # architecture it does not model, a target refused even without the CPU flags)
        # is read as written, every arm kept, where an environment at 8 holds the records
        # of another target's arms; 10: a header no compilation-database entry lists is
        # read through every entry that includes it (useblocks/ubcode#4866), so the
        # records an environment at 9 holds for such headers were extracted with the
        # `[preprocessor]` defines alone, and the environment holds what each entry
        # contributes to the headers it includes; 11: a header no entry includes leaves
        # out only the arms its `[preprocessor]` table decides (useblocks/ubcode#4866,
        # slice 2), so the records an environment at 10 holds for an unchanged such
        # header lack the arms read now; 12: the target decision of each unit a header is
        # read through carries the system headers its parse was given (the
        # `[preprocessor] sysroot` setting, inserted for a cross target, or the entry's
        # own), a field the unit records an environment at 11 holds lack; 13: a file
        # outside every compilation-database entry is read in the language its suffix
        # names (a `.c` file as C, with the `[preprocessor] c_std` setting, and a header
        # in `header_language`, useblocks/ubcode#4863), where an environment at 12 holds
        # the records of a `.c` file read as C++; 14: a scope record, a config-only scan
        # and a header unit record keep where the files their parses did not find would
        # have been found (#2584), which the records an environment at 13 holds lack, so
        # a file that appears would not be read; 15: the compile-command filter keeps
        # behind -Xclang, -Xpreprocessor and -Wp, only what changes what is read, reads
        # a --config file in its place through the same rules, and leaves out
        # -include-pch, the driver's queries and the modules family, so an entry
        # refused at 14 (a carried precompiled header or plugin) is parsed, one with
        # -mcpu=help reads its own file rather than standard input, and a modular entry
        # is read without its modules; 16: a header unit read as written (its target
        # unknown, or every parse of it refused) keeps where the files would be found
        # that its lexical closure did not find (but those its parse found) and that
        # its parse did not find (#2654), where the unit records an environment at 15
        # holds keep nothing and so would hold for ever; 17: which parses take the
        # `sysroot` setting changed (a Linux triple with no environment is read as
        # `gnu` by the host check, so `x86_64-redhat-linux-gcc` on an x86-64 Linux
        # machine no longer takes it; an entry's `-isysroot` no longer keeps it out
        # where libclang reads it beside), and nothing re-reads a document whose
        # parses' arguments alone changed; 18: a bare-metal entry whose compiler is named
        # with a directory and that has no `sysroot` setting reads the C library beside
        # its compiler (`sysroot_source` `compiler`), which an environment at 17 read
        # without, and its scope records keep what each compiler derived
        # (`ScopeRecord.toolchains`), which records at 17 lack; 19: a Doxygen command
        # line in a C, C++, C# or Go `/**`, `/*!`, `///` or `//!` comment is a
        # `doxygen_tag` warning, where an environment at 18 holds the need it made;
        # 20: a bare-metal entry with `--specs` words whose files ship with the
        # toolchain and change no header but nano.specs' way derives too (reading
        # newlib-nano first), which an environment at 19 read without, and its scope
        # records keep what each spec file gave (`ScopeRecord.spec_files`), which
        # records at 19 lack;
        # 21: a reference marker's ids are read by the ID-list grammar
        # (`analyse/id_list.py`: brackets separate, a `( … )` or `{ … }` span is no id,
        # braces right after the marker hold the ids), where an environment at 20 holds
        # the records of the commas-and-whitespace reading (`[REQ_1` for `[REQ_1, REQ_2]`);
        # 22: the git root of a `src_dir` that is itself the root of a work tree inside
        # another repository's (a submodule, a nested repository, a linked worktree
        # inside the checkout) is that work tree, where an older environment holds
        # records, commits and paths read against the enclosing repository (#2706);
        # 23: a marker before a C++ `friend` function with a plain name is attached
        # to that function, named in its namespace, where an environment at 22 holds
        # the class around it;
        # 24: a `*` then a tab is a block comment's line leader, so a multi-line need
        # written behind such leaders is a need, where an environment at 23 holds a
        # `multiline_need_header` refusal;
        # 25: a C or C++ marker above (or trailing) a macro, a typedef or `using` alias,
        # a variable outside every function body or a type nested in a class is
        # attached to it (`cpp_data_target`, `analyse/entity.py`), where an environment
        # at 24 holds the marker on no entity or on the namespace or class around it;
        # 26: a C or C++ marker directly above an `#if`, `#ifdef` or `#ifndef` that wraps
        # one declaration is attached to it (`cpp_wrapped_item`, `analyse/entity.py`),
        # where an environment at 25 holds the marker on no entity;
        # 27: so is one above an `#if` around a prototype with one macro after its
        # parameters (`void f(int a) EXPORT;`: `_cpp_items`, `analyse/entity.py`), where
        # an environment at 26 holds the marker on no entity;
        # 28: a marker directly above a stray `#endif` or `#else` that the grammar reads
        # as a bare token is on no entity (`across_conditional`, `analyse/utils.py`),
        # where an environment at 27 may hold the declaration of the `#if` after it;
        # 29: a link names the repository its file is in (`SourceAnalyse.repository`,
        # #2735), where an environment at 28 holds, for a file of a repository nested
        # below `src_dir`, a link of the enclosing one's commit, in a need's URL field
        # and in a reference's record.
        # Whichever branch bumping this merges later renumbers.
        "env_version": 29,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }


def builder_inited(app: Sphinx) -> None:
    custom_css = Path(__file__).parent / "ub_sct.css"
    copy_asset(custom_css, Path(app.outdir) / "_static" / "source_tracing")
    # every builder, every build: nothing a builder writes is ever traced
    for directory in (app.outdir, app.doctreedir):
        mark_ignored(Path(directory))


def add_custom_css(
    app: Sphinx,
    pagename: str,
    templatename: str,
    _context: dict[str, Any],
    _doctree: Any,
) -> None:
    # the key the context of every page generate_code_page yields carries
    if templatename == "page.html" and _context.get(SOURCE_PAGE_KEY):
        app.add_css_file("_static/source_tracing/ub_sct.css")


#: the context key that marks a source page, for :func:`add_custom_css`
SOURCE_PAGE_KEY = "codelinks_source_page"


def _copy_outdated(copied: Path, source: os.stat_result) -> bool:
    """Whether the copy is missing, or its size or modification time differs from its
    source's: a copy carries its source's modification time (set after the copy), so a
    source replaced by an OLDER file is caught too."""
    try:
        current = copied.stat()
    except OSError:
        return True
    return (
        current.st_size != source.st_size or current.st_mtime_ns != source.st_mtime_ns
    )


def _page_outdated(
    outfile: Path,
    page: SourcePage,
    documents: frozenset[str],
    targets: frozenset[str],
) -> bool:
    """Whether a source page whose copy is up to date must be written: its output file
    is missing, or its ``[docs]`` links may have changed with no source edit -- a
    document they name now was purged in this build (read again, or added: a need that
    moved to it), or a purged document had recorded the page (removed, or no longer
    tracing the file)."""
    if not outfile.is_file():
        return True
    if any(docname in documents for _line, docname, _need_id in page.anchors):
        return True
    return page.target in targets


def _pagename(target: str) -> str:
    """The page of a source copy: its path without the suffix (``src/refs``)."""
    return PurePosixPath(target).with_suffix("").as_posix()


def mark_ignored(directory: Path) -> None:
    """Write ``.ignore`` (``*``) into ``directory``, unless an identical one is there.

    Called at ``builder-inited`` for the output and the doctree directory of every
    builder. The ``ignore`` walker discovery uses reads ``.ignore`` files whenever
    ``gitignore`` is on, inside a git repository or not, so no discovery traces anything
    a builder wrote -- the extension's source copies, Sphinx's ``_downloads/`` copies of
    a traced source, another builder's tree -- wherever the output directory lies.
    """
    directory.mkdir(parents=True, exist_ok=True)
    marker = directory / ".ignore"
    with contextlib.suppress(OSError):
        if marker.read_bytes() == IGNORE_ALL:
            return
    marker.write_bytes(IGNORE_ALL)


def generate_code_page(app: Sphinx) -> Iterator[tuple[str, dict[str, Any], str]]:
    """Copy every recorded source file into the output and yield its page, where they
    are not up to date (``html-collect-pages``, so for HTML builders only).

    The pages come from the environment (:func:`~.rediscovery.effective_pages`), so a
    cleaned output directory, a second builder sharing the doctrees, or a document read
    by a ``-j N`` worker gets them as a serial first build does. A copy is written when
    it is missing or its size or modification time differs from its source's; a page
    when its copy was written, its output file is missing, or a document it was
    recorded by -- now or before -- was purged in this build (read again, added or
    removed). Each ``[docs]`` link is the builder's own relative URI from the page to
    the need's document. A source that cannot be read any more (removed since its
    document was read) warns and is skipped.
    """
    builder = app.builder
    if not isinstance(builder, StandaloneHTMLBuilder):  # the event is theirs alone
        return
    config = CodeLinksConfig.from_sphinx(app.config)
    outdir = Path(app.outdir)
    documents = purged_documents(app.env)
    targets = purged_targets(app.env)
    for page in effective_pages(app.env, config):
        copied = outdir / page.target
        try:
            source = os.stat(page.source)
            copy = _copy_outdated(copied, source)
            if copy:
                copied.parent.mkdir(parents=True, exist_ok=True)
                # as bytes (no codec, no newline translation); then the source's times,
                # not its mode -- a read-only source would make the copy unwritable
                shutil.copyfile(page.source, copied)
                os.utime(copied, ns=(source.st_atime_ns, source.st_mtime_ns))
        except OSError as error:
            logger.warning(
                f"source page {page.target!r} not written: cannot copy "
                f"{Path(page.source).as_posix()}: {error.strerror or error}",
                type="codelinks",
                subtype="source_page",
            )
            continue
        pagename = _pagename(page.target)
        outfile = Path(builder.get_outfilename(pagename))
        if not copy and not _page_outdated(outfile, page, documents, targets):
            continue
        lineno_href = {
            line: f"{builder.get_relative_uri(pagename, docname)}#{need_id}"
            for line, docname, need_id in page.anchors
        }
        context = {
            "title": f"Source Code Tracing: {copied.name}",
            "body": html_wrapper(copied, lineno_href=lineno_href),
            SOURCE_PAGE_KEY: True,
        }
        yield pagename, context, "page.html"


def load_config_from_toml(app: Sphinx, config: _SphinxConfig) -> None:
    """Load the configuration from a TOML file, if defined in conf.py.

    The default ``ubproject.toml`` is shared with other useblocks tools, which
    may use the file without any ``[codelinks]`` configuration. The default is
    the value ``ubproject.toml`` exactly -- left unset, or written in conf.py as
    that string (a string comparison, not a file comparison) -- and is silently
    ignored when it does not exist or has no ``[codelinks]`` table. Any other
    value, ``./ubproject.toml`` included, is an explicit file and warns in both
    cases. A file that exists but cannot be read or parsed warns either way, as
    any configured file did at 1.4.0: it is broken for every tool that reads it.

    The file's top-level ``extend`` is followed through ub-project, from the file as
    named (a symlink's own directory, as ubCode follows it), and ``[codelinks]`` is
    taken whole from the nearest file of the chain that has one (ubCode's rule). A
    table inherited from a base replaces ``src_trace_config_from_toml`` with that
    base's path, so the table's relative paths are anchored at the base's directory.
    A chain that cannot be followed warns, as a file that cannot be parsed does; a
    ``[codelinks]`` key of the wrong type in any file of it stops the build, naming
    that file, as such a key in the named file always did.

    Every warning here is ``codelinks.config``, so ``suppress_warnings`` can
    silence them.
    """
    src_trc_sphinx_config = CodeLinksConfig.from_sphinx(config)
    if src_trc_sphinx_config.config_from_toml is None:
        return

    default_file = src_trc_sphinx_config.config_from_toml == DEFAULT_CONFIG_TOML

    # relative to confdir. `extend` is followed from the file as named, a symlink kept
    # where it is, as ubCode follows it; a table the named file sets is anchored where
    # it always was (``config_base_dir``: the directory of the name, the link's)
    named_file = Path(app.confdir, src_trc_sphinx_config.config_from_toml)
    toml_file = named_file.resolve()

    if not toml_file.exists():
        if not default_file:
            logger.warning(
                f"Source tracing configuration file {toml_file} does not exist. Using configuration from conf.py.",
                type="codelinks",
                subtype="config",
            )
        return
    try:
        table = load_codelinks_table(named_file)
    except CodeLinksKeyTypeError:
        # a key of the wrong type stops the build, naming the file that sets it -- a
        # base the project's own table replaces included -- as such a key in a single
        # file always did (``check_sphinx_configuration``): not the warning below
        raise
    except ProjectConfigError as error:
        # ub-project's message names the file itself -- for an `extend` chain it cannot
        # follow, the base and the file that named it
        logger.warning(
            f"Failed to load source tracing configuration: {error}",
            type="codelinks",
            subtype="config",
        )
        return
    except Exception as error:
        # the TOML parser can also fail with a RecursionError, which ``load_toml`` does
        # not wrap and whose text names no file. Either way the file only warns -- the
        # default one too.
        logger.warning(
            f"Failed to load source tracing configuration from {toml_file}: {error}",
            type="codelinks",
            subtype="config",
        )
        return
    if table.data is None:
        if not default_file:
            logger.warning(
                f"Source tracing configuration file {toml_file} has no [codelinks] table"
                f"{table.files_extended()}. Using configuration from conf.py.",
                type="codelinks",
                subtype="config",
            )
        return

    if table.inherited and table.origin is not None:
        # the table came from a file the named one extends: its relative paths are
        # anchored at THAT file's directory, which ``config_base_dir`` reads from this
        # confval -- and, the confval being ``rebuild="env"``, a table that moves to
        # another file of the chain re-reads the environment. Set before the table's own
        # keys, so a ``config_from_toml`` inside the table still wins, as it does today.
        config["src_trace_config_from_toml"] = str(table.origin)
    set_config_to_sphinx(
        src_trace_config=cast(CodeLinksConfigType, table.data), config=config
    )


def set_config_to_sphinx(
    src_trace_config: CodeLinksConfigType, config: _SphinxConfig
) -> None:
    allowed_keys = CodeLinksConfig.field_names()
    # A value given on the command line (``-D src_trace_<key>=...``, which Sphinx
    # keeps in ``config.overrides``) wins over the TOML. Only the full confval
    # name counts: a bare ``-D set_local_url=0`` names no confval, Sphinx ignores
    # it, and the TOML value has to stand.
    overridden: set[str] = set()
    config_overrides = getattr(config, "overrides", None)
    if isinstance(config_overrides, dict):
        overridden = {str(key) for key in config_overrides}
    for key, value in src_trace_config.items():
        if key not in allowed_keys:
            continue
        if key not in NOT_OVERRIDABLE_FROM_D and f"src_trace_{key}" in overridden:
            continue
        if key == "projects":
            src_trace_projects: dict[str, CodeLinksProjectConfigType] = cast(
                dict[str, CodeLinksProjectConfigType], value
            )
            generate_project_configs(src_trace_projects)
        config[f"src_trace_{key}"] = value


def update_sn_extra_options(app: Sphinx, config: _SphinxConfig) -> None:
    src_trace_sphinx_config = CodeLinksConfig.from_sphinx(config)
    _register_sn_field("project", "Source-tracing project")
    _register_sn_field("file", "Source file")
    _register_sn_field("directory", "Source directory")
    # not registered when it shares the remote field's name: the remote URL is written
    # there (``check_sphinx_configuration`` warns)
    local_url_field = effective_local_url_field(src_trace_sphinx_config)
    if local_url_field is not None:
        _register_sn_field(local_url_field, "Local source URL")
        _name_local_link_field(app, local_url_field)
    if src_trace_sphinx_config.set_remote_url:
        _register_sn_field(
            src_trace_sphinx_config.remote_url_field, "Remote source URL"
        )
    # One list-valued field per distinct field references are attached to (a project's
    # ``ref_url_field`` for its marker strings, a marker table's ``field``), shared by
    # the projects naming it. ``nullable`` with no default, so a need no reference names
    # carries ``None``, which is stripped before schema validation: a strict
    # ``unevaluatedProperties: false`` schema never sees the field on it (a ``[]``
    # default would not be stripped). A field naming a link type, or a link type's back
    # links, is not registered: ``check_sphinx_configuration`` refuses it, later in
    # ``config-inited``, and a field of that name would make Sphinx-Needs ignore the
    # link type first, every link of it with it.
    user_fields = _user_declared_fields(config)
    link_types = declared_link_types(config)
    for field_name in sorted(need_id_refs_field_names(src_trace_sphinx_config)):
        if field_name in link_types or is_back_link_name(field_name, link_types):
            continue
        if field_name in user_fields:
            logger.warning(
                f"codelinks registers {field_name!r} for @need-ids references; remove "
                "the needs_fields declaration of it, or set ref_url_field (or the "
                "marker table's field)",
                type="codelinks",
                subtype="config",
            )
        add_field(
            field_name,
            "Code references (@need-ids markers)",
            schema={"type": "array", "items": {"type": "string"}},
            nullable=True,
            default=None,
        )


def _user_declared_fields(config: _SphinxConfig) -> set[str]:
    """The field names a user declares in ``needs_fields`` / ``needs_extra_options``."""
    names: set[str] = set()
    needs_fields = getattr(config, "needs_fields", None)
    if isinstance(needs_fields, dict):
        names.update(str(name) for name in needs_fields)
    extra_options = getattr(config, "needs_extra_options", None)
    if isinstance(extra_options, list | tuple):
        for option in extra_options:
            if isinstance(option, str):
                names.add(option)
            elif isinstance(option, dict) and isinstance(option.get("name"), str):
                names.add(option["name"])
    return names


def update_sn_types(app: Sphinx, _config: _SphinxConfig) -> None:
    add_need_type(app, "srctrace", "Src-Trace", "ST_", "#ffffff", "node")


def prepare_env(
    app: Sphinx, env: BuildEnvironment, docnames: list[str]
) -> None:  # required by Sphinx
    """
    Prepares the sphinx environment to store stc-trace internal data.
    """
    src_trace_sphinx_config = CodeLinksConfig.from_sphinx(app.config)
    need_id_refs_store(env)
    scope_store(env)
    source_pages_store(env)
    config_only_refs_store(env)
    # a need of a document still to be read is stale: the directives may replace it
    note_documents_to_read(env, docnames)
    # each builtin-header warning once per build, across every analysis it makes
    reset_builtin_header_warnings(env)
    # and each project's repository read, and its git warning made, once per build
    reset_git_states(env)
    # and each sysroot derived from a compiler's path logged once per build
    forget_reported_sysroots()

    # Set time measurement flag
    if src_trace_sphinx_config.debug_measurement:
        debug.START_TIME = timer()  # Store the rough start time of Sphinx build
        debug.EXECUTE_TIME_MEASUREMENTS = True

    if src_trace_sphinx_config.debug_filters:
        with contextlib.suppress(FileNotFoundError):
            Path(str(app.outdir), "debug_filters.jsonl").unlink()


def check_sphinx_configuration(app: Sphinx, _config: _SphinxConfig) -> None:
    config = CodeLinksConfig.from_sphinx(app.config)
    # before the errors, which stop the build: a ``ref_url_field`` naming the shared
    # URL field is one of them, and the warning names the settings behind it
    if (equal_fields := url_fields_warning(config)) is not None:
        logger.warning(equal_fields, type="codelinks", subtype="config")
    errors = check_configuration(config, declared_link_types(app.config))
    if errors:
        raise Exception("\n".join(errors))
    for warning in remote_url_pattern_warnings(config):
        logger.warning(warning, type="codelinks", subtype="remote_url_pattern")
    for warning in remote_url_placeholder_warnings(config):
        logger.warning(warning, type="codelinks", subtype="remote_url_pattern")
    if isinstance(config.projects, dict):
        for name, project_config in config.projects.items():
            if (ignored := get_rst_ignored_warning(name, project_config)) is not None:
                logger.warning(ignored, type="codelinks", subtype="config")
    for warning in git_root_warnings(app.confdir, config):
        logger.warning(warning, type="codelinks", subtype="git_root")
