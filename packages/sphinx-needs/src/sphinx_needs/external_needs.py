from __future__ import annotations

import os
from functools import partial

import requests
from requests_file import FileAdapter
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment

import ub_needs_exchange as exchange
from sphinx_needs._address import failure_reason, masked_address
from sphinx_needs._jinja import compile_template
from sphinx_needs._namespaced_ids import import_prefix, report_import_namespace
from sphinx_needs._need_source import (
    NeedSourceHop,
    NeedSourcePhysical,
    UpstreamOrigins,
    physical_for,
    upstream_hops,
    writing_project,
)
from sphinx_needs._needsfile_draft import UNRELEASED_DRAFT, read_drafts
from sphinx_needs.api import InvalidNeedException, del_need
from sphinx_needs.api.need import _create_from_record, _record_params
from sphinx_needs.config import ExternalSource, NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItemSource
from sphinx_needs.utils import _ABSOLUTE_URL, clean_log, import_prefix_link_edit

log = get_logger(__name__)


def load_external_needs(
    app: Sphinx, env: BuildEnvironment, _docnames: list[str]
) -> None:
    """Load needs from configured external sources."""
    needs_config = NeedsSphinxConfig(app.config)
    data = SphinxNeedsData(env)
    needs_schema = data.get_schema()

    # An external need belongs to the build that loaded it: the needs the previous
    # build loaded are removed first, so that one the sources no longer give (an
    # ``id_prefix`` changed, a source removed, a need gone from its file) does not stay
    # beside them. A need of the project that has taken such an id since is kept.
    for need_id in data.external_needs_loaded:
        if (held := data.find_need(need_id)) is not None and held["is_external"]:
            data.remove_need(need_id)

    # the ids this pass has added: an external need of one of them is a duplicate
    # across this build's sources
    added: set[str] = set()

    for idx, source in enumerate(needs_config.external_needs):
        if "base_url" not in source:
            raise NeedsExternalException(
                f"base_url must be configured in external_needs item {idx}."
            )

        if source["base_url"].endswith("/"):
            source["base_url"] = source["base_url"][:-1]

        target_url = source.get("target_url", "")

        if source.get("json_url", False) and source.get("json_path", False):
            raise NeedsExternalException(
                clean_log(
                    "json_path and json_url are both configured, but only one is allowed.\n"
                    f"json_path: {source['json_path']}\n"
                    f"json_url: {masked_address(source['json_url'])}."
                )
            )
        elif not (source.get("json_url", False) or source.get("json_path", False)):
            raise NeedsExternalException(
                "json_path or json_url must be configured to use external_needs."
            )

        # the prefix is added as written, to the ids and to the links between the
        # file's needs; a namespace is its prefix
        id_prefix = source_id_prefix(source, idx)

        # the source as every message names it
        source_str = masked_address(
            source.get("json_url", "") or source.get("json_path", "")
        )
        try:
            document = _read_source(app, source)
            # a draft file is read too: reading it is harmless, only writing one is
            # behind needs_json_format_version
            selected = document.select_version(
                source.get("version") or None, drafts=read_drafts()
            )
        except (exchange.ExchangeError, _UnreadableSource) as err:
            # a source no need can be read from: one warning, and the build goes on
            log_warning(
                log,
                clean_log(
                    f"Could not load external needs from {source_str!r}: {err.message}"
                ),
                "external_needs",
                location=None,
            )
            continue

        records = selected.records()
        for diagnostic in (
            *selected.diagnostics,
            *(d for r in records for d in r.diagnostics),
        ):
            log_warning(
                log,
                clean_log(
                    f"External needs source {source_str!r}: {diagnostic.message} "
                    f"(at {diagnostic.path})"
                ),
                "external_needs",
                location=None,
            )

        log.debug(f"Loading {len(records)} needs.")

        needs = {r.key: r.fields for r in records}
        if "namespace" in source:
            report_import_namespace(
                f"External needs source {source_str!r}",
                source["namespace"],
                id_prefix,
                needs,
                namespaced=needs_config.namespaced_ids,
                location=None,
            )
        # a draft record's hops, the need's upstream: a hop with no origin is the writing
        # project's, else the file's as a needimport names it
        origin = writing_project(selected.data) or _source_label(app, source)
        upstream = {r.key: r.source for r in records}
        # and whether the record says that its content was made by rendering
        rendered = {r.key for r in records if r.content_rendered}
        held = None
        if selected.format_version == UNRELEASED_DRAFT:
            # the unreleased draft only: the entries of its origins table each hop holds
            from ub_needs_exchange._origins import hold

            held = partial(hold, selected._origins, writing_project(selected.data))
        upstream_origins = UpstreamOrigins(held)
        import_prefix_link_edit(needs, id_prefix, needs_schema.iter_link_field_names())

        # Pre-compile target_url template once (avoids re-parsing per need)
        target_tpl = (
            compile_template(target_url, autoescape=False) if target_url else None
        )

        # collect keys for warning logs, so that we only log one warning per key
        unknown_keys: set[str] = set()

        for key, need in needs.items():
            # Replace id, to get unique ids
            ext_need_id = id_prefix + key

            if target_tpl:
                # render jinja content
                cal_target_url = target_tpl.render({"need": need})
                if _ABSOLUTE_URL.match(cal_target_url):
                    external_url = cal_target_url
                else:
                    external_url = f"{source['base_url']}/{cal_target_url}"
            else:
                external_url = f"{source['base_url']}/{need.get('docname', '__error__')}.html#{key}"

            existing = data.find_need(ext_need_id)
            if (
                existing is not None
                and existing["is_external"]
                and ext_need_id not in added
            ):
                # an external need this pass did not load (one added through the
                # API): removed before the record is read, so a record refused leaves
                # no need behind. One added in this pass, by this source or another,
                # is a duplicate: its creation refuses it
                del_need(app, ext_need_id)

            try:
                need_params, _ = _record_params(
                    need, needs_schema, reader="external", unknown_keys=unknown_keys
                )
            except InvalidNeedException as err:
                _refuse_need(ext_need_id, source_str, err)
                continue

            if existing is not None and not existing["is_external"]:
                # a need of this project holds the id: it wins, as when it is created
                # after the external need (an incremental build keeps it from the
                # previous build), and it is reported the same way
                log_warning(
                    log,
                    f"Need {ext_need_id!r} replaces the external need of the same id "
                    f"from {external_url}",
                    "create_need",
                    location=(existing["docname"], existing["lineno"])
                    if existing["docname"]
                    else None,
                )
                continue

            need_params["id"] = ext_need_id
            need_params["external_css"] = source.get("css_class")

            try:
                # the record's fields and links as one mapping, never as keywords, so
                # that no field is named like an argument (#2392, #2403)
                _create_from_record(
                    app,
                    None,
                    need_params,
                    source=NeedItemSource(
                        (
                            NeedSourceHop(
                                kind="external",
                                physical=NeedSourcePhysical(url=external_url),
                            ),
                        ),
                        upstream=upstream_hops(upstream[key], origin=origin),
                        upstream_origins=upstream_origins(upstream[key]),
                        upstream_content_rendered=key in rendered,
                    ),
                    allow_type_coercion=source.get("allow_type_coercion", True),
                )
            except InvalidNeedException as err:
                _refuse_need(ext_need_id, source_str, err)
            else:
                added.add(ext_need_id)

        if unknown_keys:
            log_warning(
                log,
                clean_log(
                    f"Unknown keys in external need source {source_str!r}: {sorted(unknown_keys)!r}"
                ),
                "unknown_external_keys",
                location=None,
            )

    data.external_needs_loaded = sorted(added)


def source_id_prefix(source: ExternalSource, index: int, /) -> str:
    """The prefix an external source puts in front of the ids of its file, and of the
    links between them: its ``namespace``'s (``SUP`` gives ``SUP::``), else its
    ``id_prefix``, else none. Every reader of a source's prefix reads it here.

    :param source: The source, as configured.
    :param index: Its index in ``needs_external_needs``, which a refusal names.
    :raises NeedsExternalException: If the source gives both keys, or a ``namespace``
        that is not a namespace (an empty one included).
    """
    if "namespace" not in source:
        return source.get("id_prefix", "")
    namespace = source["namespace"]
    if "id_prefix" in source:
        example = namespace if isinstance(namespace, str) and namespace else "SUP"
        try:
            example_prefix = import_prefix(example)
        except ValueError:
            example, example_prefix = "SUP", import_prefix("SUP")
        raise NeedsExternalException(
            f"namespace and id_prefix are both configured in external_needs item "
            f"{index}, but only one is allowed: namespace {example!r} is id_prefix "
            f"{example_prefix!r}."
        )
    if namespace == "":
        raise NeedsExternalException(
            f"namespace is empty in external_needs item {index}: an empty namespace "
            "puts no need into a namespace; remove the key."
        )
    try:
        return import_prefix(namespace)
    except ValueError as err:
        raise NeedsExternalException(
            f"namespace in external_needs item {index}: {err}."
        ) from None


def external_source_prefixes(config: NeedsSphinxConfig, /) -> set[str]:
    """The prefix of each external source of the project (:func:`source_id_prefix`), as
    a part's URL is computed from them (``utils.external_part_url``)."""
    return {
        source_id_prefix(source, index)
        for index, source in enumerate(config.external_needs)
    }


def _read_source(app: Sphinx, source: ExternalSource) -> exchange.Document:
    """Download or read an external source's needs.json.

    :raises _UnreadableSource: If it cannot be obtained.
    :raises exchange.ExchangeError: If it cannot be read.
    """
    if json_url := source.get("json_url"):
        log.info(
            clean_log(f"Loading external needs from url {masked_address(json_url)}.")
        )
        s = requests.Session()
        s.mount("file://", FileAdapter())
        try:
            response = s.get(json_url)
            response.raise_for_status()
        except Exception as e:
            raise _UnreadableSource(f"getting it failed: {failure_reason(e)}") from e
        return exchange.parse(response.content)

    json_path = source["json_path"]
    if not os.path.isabs(json_path):
        json_path = os.path.join(app.confdir, json_path)
    if not os.path.exists(json_path):
        raise _UnreadableSource(f"the file {json_path} does not exist")
    return exchange.load(json_path)


def _source_label(app: Sphinx, source: ExternalSource) -> str:
    """The file of an external source as a needimport names its own: a ``json_url`` as
    written; a ``json_path`` resolved as :func:`_read_source` resolves it, then relative
    to the source directory (POSIX, ``..`` outside it, absolute only where no relative
    path exists), so that the name does not depend on the machine or on how the
    configuration spells it."""
    if json_url := source.get("json_url"):
        return json_url
    json_path = source["json_path"]
    if not os.path.isabs(json_path):
        json_path = os.path.join(app.confdir, json_path)
    physical = physical_for(app.srcdir, json_path)
    if physical is not None and physical.path is not None:
        return physical.path
    return json_path


class _UnreadableSource(Exception):
    """An external source's needs.json that cannot be obtained."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _refuse_need(need_id: str, source_str: str, err: InvalidNeedException) -> None:
    log_warning(
        log,
        clean_log(
            f"External need {need_id!r} in {source_str!r} could not be added: {err.message}"
        ),
        "load_external_need",
        location=None,
    )


class NeedsExternalException(BaseException):
    """Raised for an external source whose configuration is wrong (no ``base_url``;
    both or neither of ``json_path`` and ``json_url``; both ``namespace`` and
    ``id_prefix``, or a ``namespace`` that is not one). A source whose needs.json cannot
    be obtained or read is a ``needs.external_needs`` warning instead."""
