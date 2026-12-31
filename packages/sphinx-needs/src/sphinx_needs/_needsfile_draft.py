"""The draft needs.json format ``"2a2"``: its writer (**experimental**).

A project opts in with ``needs_json_format_version = "2a2"``; the ``needs`` builder,
``needs_build_json`` and the per-id builder then write a draft document where they wrote
a v1 one. ``"2a2"`` replaces the draft ``"2a1"``, which is neither written nor read any
more. :class:`~sphinx_needs.needsfile.NeedsList`, the v1 writer, is not changed: the
bytes it writes (which the ``hash`` derive kind reads) stay what they were.

A document is ``{format_version, project: {name, version}, creator: {program, version},
created?, needs: [record, ...]}``, and has no ``versions``: a reader that takes a
``versions`` envelope for v1 would read a draft file that kept one as v1, silently. A
record is ``{id, type, fields, links, content, parts?, source}``:

- ``fields``: the authored core fields and every field the need's type declares whose
  value is not ``null``, a default and a typed empty (``[]``, ``""``) included: the
  reading project's default may differ, and a draft file carries no schema to restore an
  omitted value from. A field whose value is ``null`` is left out, which a reader reads
  as unset (its own default applies, as to a ``null``); a field another need type
  declares alone is left out too;
- ``links``: each link type the need's type declares, a list of a bare id, or of
  ``{id, part?, condition?}`` where a part or a condition is given; no back links;
- ``content``: ``{text, doctype, rendered?}``, ``rendered`` (``true``) where the text was
  made by rendering (:func:`content_rendered`), else left out;
- ``parts``: where the need has parts, a list of ``{id, text}``, in the order the need
  holds them (the parts its content marks in the order written, then the parts it
  states -- its record's, or those it was given -- in the order given): the record's,
  not the content's, so excluding ``content`` keeps it;
- ``source``: the need's hops, innermost first -- those it was read with from another
  project's draft file (its ``upstream``, their origins filled), then this build's -- each
  as :class:`~sphinx_needs._need_source.NeedSourceHop` holds it, with ``None`` left out
  (an absent ``origin`` is the writing project), but for the address of a file: written
  without its user, password, query and fragment (:func:`hop_to_json`).

The keys are written in that order and the records in the order of their ids (as v1's
``sort_keys`` orders them), compact as v1 is. The draft contract is the
ub-needs-exchange package's ``design/v2a2-draft.md``.

The next draft, ``"2a3"`` (:data:`UNRELEASED_DRAFT`, its ``design/v2a3-draft.md``), is
built here and UNRELEASED: no value of ``needs_json_format_version`` writes it until its
last slice turns it on; tests reach it through a private switch. Its first slice writes
``"2a2"``'s document plus the envelope's ``origins`` immediately before ``needs`` -- the
writer's own entry and the entries of its upstreams that the hops it writes name -- and
each upstream hop's ``origin`` as that table keys it. The writer's and the two readers'
``"2a3"`` branches (this module's writer, ``needimport`` and ``needs_external_needs``) are
the only routes to ub-needs-exchange's private ``_origins``, each importing it inside that
branch alone. Its second slice reads the work tree's git facts only where the project asks
(``needs_json_origin``'s ``git = true``), and leaves sphinx-codelinks' local-link field,
which that extension names through :func:`_name_local_link_field`, out of every record.
Its third slice asks, where those facts are read, which work tree the file of each hop of
this build is really in, and writes the hop under a root naming that repository, or
``local``: a choice of the FILE written, made in :meth:`NeedsFileDraft._rooted`, that
changes nothing the build holds.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Literal

from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.environment import BuildEnvironment

from sphinx_needs._address import reduced_address
from sphinx_needs._need_source import NeedSourceHop
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsCoreFields, SphinxNeedsData
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem, NeedItemSource, NeedLink
from sphinx_needs.needsfile import _version_text

LOGGER = get_logger(__name__)

FORMAT_DRAFT: Final = "2a2"
"""The draft's ``format_version``."""

REPLACED_DRAFT: Final = "2a1"
"""The draft :data:`FORMAT_DRAFT` replaces. As a value of ``needs_json_format_version``
it is an unknown one, whose warning names its successor."""

READ_DRAFTS: tuple[str, ...] = (FORMAT_DRAFT,)
"""The drafts ``needimport`` and external needs read (``select_version``'s ``drafts``),
whatever ``needs_json_format_version`` says: reading one is harmless, writing one is the
option's. Read through :func:`read_drafts`, at the time of reading."""

UNRELEASED_DRAFT: Final = "2a3"
"""The draft after :data:`FORMAT_DRAFT`, built in slices and UNRELEASED: no value of
``needs_json_format_version`` writes it and no reader reads it. Tests reach it through a
private switch, which adds it to :data:`WRITTEN_DRAFTS` and :data:`READ_DRAFTS` (and
ub-needs-exchange's ``reader._UNRELEASED_DRAFTS`` to its ``reader._DRAFTS``); its writer
is :meth:`NeedsFileDraft.document`'s ``"2a3"`` branch. The writer's and the two readers'
``"2a3"`` branches are the only routes to ub-needs-exchange's private ``_origins``."""

WRITTEN_DRAFTS: tuple[str, ...] = (FORMAT_DRAFT,)
"""The drafts a value of ``needs_json_format_version`` writes."""


_ORIGIN_FINDINGS: Final = {
    "json_origin_invalid": (
        "needs_json_origin: the value of {key!r} is not valid (json_origin_invalid); "
        "it is not told"
    ),
    "json_origin_unknown_key": (
        "needs_json_origin: {key!r} is not a key it may set (json_origin_unknown_key); "
        "it is ignored"
    ),
    "json_origin_no_commit": (
        "needs_json_origin: facts are told and no commit is read or told "
        "(json_origin_no_commit); no repository is written"
    ),
    "json_origin_remote_unsure": (
        "needs_json_origin: the remote is not written: the repository's git "
        "configuration {cause} (json_origin_remote_unsure); to write one, tell it: "
        "the key 'remote' of needs_json_origin (conf.py) or of [needs.json_origin] "
        "(ubproject.toml)"
    ),
    "json_origin_root_ambiguous": (
        "needs_json_origin: the root {key!r} is not written: that repository is found "
        "at more than one commit, a told one counted (json_origin_root_ambiguous); the "
        "steps that would have it are written as {root!r}; to have the root written, "
        "check it out at one commit"
    ),
}
"""``"2a3"``: the warning of each finding of the told table (``v2a3-draft.md`` rule 17),
naming the key and never the told value; ``json_origin_remote_unsure`` names its cause
(:data:`_REMOTE_UNSURE_CAUSES`) instead, and the way out in both spellings of the table;
``json_origin_root_ambiguous`` (rule 31) names the root, the root its steps are written
with and the way out, and no path.
Each is given ONCE per build (Sphinx's ``once``), however many files the build writes."""

_REMOTE_UNSURE_CAUSES: Final = {
    "include": "includes another file ([include] or [includeIf])",
    "insteadOf": "rewrites the origin url (an insteadOf value is a prefix of it)",
}
"""``"2a3"``: what ``json_origin_remote_unsure`` says of each cause rule 16.9 names,
where rule 16 gives a url."""

_REMOTE_UNSURE_INCLUDE_NO_URL: Final = (
    "has no origin url that can be read and includes another file ([include] or "
    "[includeIf]), which may hold it"
)
"""``"2a3"``: what ``json_origin_remote_unsure`` says of an include where rule 16 gives
no url (none, or one that is not UTF-8): the included file may hold the remote."""


def read_drafts() -> tuple[str, ...]:
    """The drafts ``needimport`` and external needs read: :data:`READ_DRAFTS`."""
    return READ_DRAFTS


_RENDERING: Final = frozenset({"template", "pre_template", "post_template"})
"""Authored core fields that are rendering instructions: the written text is already
rendered, so a draft record leaves them out."""

AUTHORED_CORE: Final = tuple(
    name
    for name, params in NeedsCoreFields.items()
    if params.get("add_to_field_schema") and name not in _RENDERING
)
"""The core fields a draft record carries in ``fields``: the ones a need's author sets."""

LEGACY_LOCATION_KEYS: Final = (
    "docname",
    "lineno",
    "sections",
    "section_name",
    "signature",
    "external_url",
    "is_import",
    "is_external",
)
"""The v1 keys whose values the hops carry in the draft, so that excluding one of them
leaves nothing out of a draft file (``source`` does)."""


def _configured(needs_config: NeedsSphinxConfig) -> object:
    """``needs_json_format_version`` as both readers below take it: the text ``"1"``
    is format ``1`` (a ``-D`` value is always text), anything else is as it was set."""
    value = needs_config.json_format_version
    return 1 if isinstance(value, str) and value == "1" else value


def json_format_version(needs_config: NeedsSphinxConfig) -> Literal[1] | str:
    """The format the needs builders write: ``"2a2"`` where the project asks for it,
    else 1 (an unknown value is reported at ``config-inited``,
    :func:`check_json_format_config`)."""
    value = _configured(needs_config)
    return value if isinstance(value, str) and value in WRITTEN_DRAFTS else 1


def _known(value: object) -> bool:
    return (type(value) is int and value == 1) or (
        isinstance(value, str) and value in WRITTEN_DRAFTS
    )


def check_json_format_config(needs_config: NeedsSphinxConfig) -> None:
    """Report an unknown ``needs_json_format_version`` (written as 1), at
    ``config-inited``: the draft :data:`FORMAT_DRAFT` replaced too, naming its
    successor. What the experimental draft does is reported where a draft file is
    written (:func:`warn_on_write`), so that a build that writes none is not warned."""
    value = needs_config.json_format_version
    if not _known(configured := _configured(needs_config)):
        replaced = isinstance(configured, str) and configured == REPLACED_DRAFT
        log_warning(
            LOGGER,
            f"needs_json_format_version must be 1 or {FORMAT_DRAFT!r}, not {value!r}"
            + (
                f': the draft "{REPLACED_DRAFT}" is replaced by "{FORMAT_DRAFT}", '
                "which this release writes"
                if replaced
                else ""
            )
            + "; writing format version 1",
            "config",
            None,
        )


_WARNED: Final = "_sphinx_needs_draft_warned"
"""The attribute of the ``Sphinx`` application that says its build has said what a draft
file is (never of the environment, which is pickled)."""

_LOCAL_LINK_FIELD: Final = "_sphinx_needs_draft_local_link_field"
"""The attribute of the ``Sphinx`` application that names the field holding a link into
the build's own output (never of the environment or its configuration, which are
pickled, and never module state, which would outlive the application)."""


def _name_local_link_field(app: Sphinx, name: str, /) -> None:
    """``"2a3"`` (PRIVATE, for sphinx-codelinks alone): ``name`` is the field of
    ``app``'s project that holds a link into the build's own html output (a path, dead
    for every reader of the file), so a ``"2a3"`` file leaves it out of every record it
    writes. sphinx-codelinks calls it where it registers its local-link field; nothing
    public changes while ``"2a3"`` is a draft."""
    setattr(app, _LOCAL_LINK_FIELD, name)


def _local_link_field(app: Sphinx, /) -> str | None:
    """The field :func:`_name_local_link_field` named for ``app``; ``None`` for none."""
    name = getattr(app, _LOCAL_LINK_FIELD, None)
    return name if isinstance(name, str) else None


def warn_on_write(app: Sphinx, env: BuildEnvironment) -> None:
    """Say, once per build (per application), what writing a draft file means: that the
    format is experimental, and each v1 option it does not obey. Called by each writer
    of a draft file, the ``needs`` and the per-id builder alike."""
    if getattr(app, _WARNED, False):
        return
    setattr(app, _WARNED, True)
    needs_config = NeedsSphinxConfig(env.config)
    draft = json_format_version(needs_config)
    log_warning(
        LOGGER,
        f'needs.json format "{draft}" is experimental: a file written in it may '
        "not be readable by the next release of sphinx-needs",
        "beta",
        None,
    )
    under = f'under needs_json_format_version "{draft}"'
    if needs_config.json_remove_defaults:
        log_warning(
            LOGGER,
            f"needs_json_remove_defaults is ignored {under}: a {draft} file "
            "writes every default, and carries no schema to restore one from",
            "config",
            None,
        )
    if needs_config.file:
        log_warning(
            LOGGER,
            f"needs_file is ignored {under}: a {draft} file has no versions "
            "to accumulate",
            "config",
            None,
        )
    excluded = set(needs_config.json_exclude_fields)
    if legacy := [name for name in LEGACY_LOCATION_KEYS if name in excluded]:
        names = ", ".join(repr(name) for name in legacy)
        log_warning(
            LOGGER,
            f"needs_json_exclude_fields names {names}, which have no key {under}: "
            "they are read from the need's source; exclude 'source' to leave the "
            "source out",
            "config",
            None,
        )
    if "source" in excluded and (
        SphinxNeedsData(env).get_schema().get_any_field("source") is not None
    ):
        log_warning(
            LOGGER,
            "needs_json_exclude_fields names 'source', which is both a field of the "
            f"project and, {under}, the need's source: both are left out",
            "config",
            None,
        )


def _project_name_placeholder() -> str | None:
    """Sphinx's default of ``project``, which names no project."""
    option = Config.config_values.get("project")
    default = getattr(option, "default", None)
    if default is None and isinstance(option, tuple):
        # Sphinx 7: a plain tuple, the default first
        default = option[0]
    return default if isinstance(default, str) else None


def hop_to_json(hop: NeedSourceHop, /) -> dict[str, Any]:
    """A hop as a draft record writes it: its fields in their order, ``None`` left out,
    a semantic entry's ``extras`` an object (left out where it has none).

    A file is published, so no address in it holds a user, a password, a query or a
    fragment, whoever made the hop -- this build, the project a file was read from, an
    extension: the ``origin`` (an unnamed file's label is its address) and the
    ``physical.url`` are written reduced (:func:`~sphinx_needs._address.reduced_address`).
    But for an ``external`` hop's ``url``: the link to the need's page, its fragment the
    anchor, which a reader gives the need as its ``external_url``."""
    out: dict[str, Any] = {"kind": hop.kind}
    if hop.origin is not None:
        out["origin"] = reduced_address(hop.origin)
    if (physical := hop.physical) is not None:
        url = physical.url
        if url is not None and hop.kind != "external":
            url = reduced_address(url)
        out["physical"] = {
            key: value
            for key, value in (
                ("root", physical.root),
                ("path", physical.path),
                ("url", url),
                ("start_line", physical.start_line),
                ("end_line", physical.end_line),
            )
            if value is not None
        }
    if hop.semantic is not None:
        out["semantic"] = [
            {
                "kind": entry.kind,
                "name": entry.name,
                **({"extras": dict(entry.extras)} if entry.extras else {}),
            }
            for entry in hop.semantic
        ]
    if hop.document is not None:
        out["document"] = hop.document
    if hop.language is not None:
        out["language"] = hop.language
    return out


def _link_to_json(link: NeedLink, /, *, conditions: bool) -> str | dict[str, str]:
    """A link: its bare id, or ``{id, part?, condition?}`` -- the empty part, which no
    need can have, kept as the dead link it is (``{"id": "B", "part": ""}``)."""
    condition = link.condition if conditions else None
    if link.part is None and condition is None:
        return link.id
    out = {"id": link.id}
    if link.part is not None:
        out["part"] = link.part
    if condition is not None:
        out["condition"] = condition
    return out


def source_hops(need: NeedItem, /) -> tuple[NeedSourceHop, ...]:
    """The hops a draft record writes for ``need``, innermost first: the ``upstream`` hops
    it was read with, as it holds them (their origins filled on read), then this
    build's; none for a source that is not a
    :class:`~sphinx_needs.need_item.NeedItemSource` (a third party's, which obeys
    :class:`~sphinx_needs.need_item.NeedItemSourceProtocol` alone: its record has no
    placement, so a reader gets no ``docname`` for it)."""
    source = need.source
    if not isinstance(source, NeedItemSource):
        return ()
    return (*source.upstream, *source.hops)


def content_rendered(need: NeedItem, /) -> bool:
    """Whether a draft record of ``need`` says that its text was made by rendering
    (``content.rendered``): it is then what the rendering gave, not the body as written.

    That is where this project made the text by the need's own ``template`` or
    ``jinja_content`` -- the options in force, which ``needimport`` clears of a record's,
    so that they are this project's; nothing in Sphinx-Needs changes them, or the text,
    once the text is made (an extension that calls ``NeedItem.set_content`` can, and the
    mark then follows the options it sets) -- or where the need was read from a record
    that said so
    (:attr:`~sphinx_needs.need_item.NeedItemSource.upstream_content_rendered`). Decided
    by what made the text, never by comparing texts: a render can give the very body. A
    template that is missing or fails made its text too, an empty one unless the need's
    other option makes one. A ``pre_template`` or ``post_template`` makes no content, and
    a need that a template's output, a body run as a template or a template directive
    writes is not marked for that."""
    content, source = need.content, need.source
    return bool(content.template or content.jinja_content) or (
        isinstance(source, NeedItemSource) and source.upstream_content_rendered
    )


class NeedsFileDraft:
    """The records and the envelope of a draft document, for one build's configuration.

    :param local_link_field: ``"2a3"``: the field that holds a link into the build's own
        output (:func:`_local_link_field` of the application), left out of every
        record's ``fields`` -- its own needs' and those it copies alike -- and nowhere
        else: never through ``needs_json_exclude_fields``, whose names also select
        record keys and the table. ``None``: nothing is left out.
    """

    def __init__(
        self, env: BuildEnvironment, *, local_link_field: str | None = None
    ) -> None:
        self._config = env.config
        self._needs_config = NeedsSphinxConfig(env.config)
        self._schema = SphinxNeedsData(env).get_schema()
        self._exclude = frozenset(self._needs_config.json_exclude_fields)
        self._conditions = self._needs_config.json_include_link_conditions
        draft = json_format_version(self._needs_config)
        self._format = draft if isinstance(draft, str) else FORMAT_DRAFT
        self._srcdir = env.srcdir
        # "2a3": the writer's own entry, read once per writer (a per-id build writes
        # many files of one build)
        self._own_entry: dict[str, Any] | None = None
        # "2a3": what this writer found of the files its hops name (_git.FileTrees)
        self._file_trees: Any = None
        # "2a3" only: format 1 and "2a2" write the field as before
        self._left_out = local_link_field if self._format == UNRELEASED_DRAFT else None

    def record(
        self,
        need: NeedItem,
        /,
        *,
        upstream_keys: Sequence[str] = (),
        own_roots: Sequence[tuple[str | None, str | None]] = (),
    ) -> dict[str, Any]:
        """The draft record of ``need``.

        :param upstream_keys: ``"2a3"``: the ``origin`` each of the need's upstream hops is
            written with (rules 21 to 24 of ``v2a3-draft.md``), innermost first; empty for
            ``"2a2"``, which writes each as :func:`hop_to_json` does.
        :param own_roots: ``"2a3"``: the root and the path each of the need's hops of
            this build is written with (rules 28 to 31), innermost first; empty where
            each is written as the need holds it.
        """
        exclude = self._exclude
        declared = self._schema.for_type(need["type"])
        # a null value is left out: a reader reads a missing field as unset
        fields: dict[str, Any] = {
            name: value
            for name in AUTHORED_CORE
            if name not in exclude and (value := need[name]) is not None
        }
        fields.update(
            (name, value)
            for name, value in need.iter_extra_items()
            if name not in exclude and declared.declares(name) and value is not None
        )
        if self._left_out is not None:
            # "2a3": a link into the writing build's own output is dead for a reader
            fields.pop(self._left_out, None)
        links = {
            name: [_link_to_json(link, conditions=self._conditions) for link in items]
            for name, items in need.iter_links_items(as_str=False)
            if name not in exclude and declared.declares(name)
        }
        record: dict[str, Any] = {
            "id": need["id"],
            "type": need["type"],
            "fields": fields,
            "links": links,
        }
        if "content" not in exclude:
            content: dict[str, Any] = {"text": need["content"]}
            if "doctype" not in exclude:
                content["doctype"] = need["doctype"]
            if content_rendered(need):
                # never ``False``: a file without the key says nothing
                content["rendered"] = True
            record["content"] = content
        # the record's, not the content's: in the order the need holds them, unsorted
        if "parts" not in exclude and (parts := list(need.parts)):
            record["parts"] = [{"id": part.id, "text": part.content} for part in parts]
        if "source" not in exclude:
            hops = [hop_to_json(hop) for hop in source_hops(need)]
            # "2a3": an upstream hop's origin as the copy writes it (its key exists,
            # filled on read, so its place in the hop is kept)
            for hop, key in zip(hops, upstream_keys, strict=False):
                hop["origin"] = key
            # "2a3": the root and the path of a hop of this build, of its JSON alone
            for hop, (root, path) in zip(
                hops[len(hops) - len(own_roots) :], own_roots, strict=True
            ):
                if "physical" in hop:
                    hop["physical"].update(
                        (key, value)
                        for key, value in (("root", root), ("path", path))
                        if value is not None
                    )
            record["source"] = hops
        return record

    def document(self, needs: Iterable[NeedItem], /) -> dict[str, Any]:
        """The draft document of ``needs``, its records in the order of their ids."""
        from sphinx_needs import __version__

        # a project left unnamed writes no name: Sphinx's placeholder would name every
        # such project alike, where a reader names the file instead; for "2a3", whose
        # table is keyed by the name, an empty one is no name either
        name = self._config.project
        unnamed = (
            not isinstance(name, str)
            or name == _project_name_placeholder()
            or (name == "" and self._format == UNRELEASED_DRAFT)
        )
        version = _version_text(self._config.version)
        project = (
            {"version": version} if unnamed else {"name": name, "version": version}
        )
        document: dict[str, Any] = {
            "format_version": self._format,
            "project": project,
            "creator": {"program": "sphinx_needs", "version": __version__},
        }
        if not self._needs_config.reproducible_json:
            document["created"] = datetime.now().isoformat()
        written = sorted(needs, key=lambda need: need["id"])
        if self._format == UNRELEASED_DRAFT:
            table, keys, roots = self._origins(project, written)
            if table is not None:
                document["origins"] = table
            document["needs"] = [
                self.record(
                    need,
                    upstream_keys=keys.get(need["id"], ()),
                    own_roots=roots.get(need["id"], ()),
                )
                for need in written
            ]
            return document
        document["needs"] = [self.record(need) for need in written]
        return document

    def _origins(
        self, project: dict[str, Any], written: Sequence[NeedItem]
    ) -> tuple[
        dict[str, Any] | None,
        dict[str, list[str]],
        dict[str, list[tuple[str | None, str | None]]],
    ]:
        """``"2a3"``: the table a file of ``written`` carries, each written need's
        upstream hops' written origins (``v2a3-draft.md`` rules 20 to 24), and the root
        and path of each need's hops of this build (:meth:`_rooted`). Reached from
        the ``"2a3"`` branch only: the writer's and the two readers' ``"2a3"`` branches
        are the only routes to ub-needs-exchange's private rules."""
        from ub_needs_exchange import _origins

        if "source" in self._exclude:
            # a file written without source names no origin, and writes no table
            return None, {}, {}
        parsed: dict[str, Any] = {}

        def entry(text: str | None) -> Any:
            if text is None:
                return None
            if text not in parsed:
                # the entry as the file held it: its keys in the file's order
                parsed[text] = json.loads(text)
            return parsed[text]

        records: list[tuple[str, list[tuple[str, Any]], bool]] = []
        for need in written:
            source = need.source
            if not isinstance(source, NeedItemSource):
                records.append((need["id"], [], False))
                continue
            records.append(
                (
                    need["id"],
                    [
                        (hop.origin or "", entry(text))
                        for hop, text in zip(
                            source.upstream, source.upstream_origins, strict=True
                        )
                    ],
                    bool(source.hops),
                )
            )
        if not any(hops or own for _, hops, own in records):
            return None, {}, {}
        own_key = project.get("name")
        own: Mapping[str, Any] | None = None
        roots: dict[str, list[tuple[str | None, str | None]]] = {}
        if own_key is not None:
            own, roots = self._rooted(self._own(project), written)
        # rule 10 needs the RESOLVED srcdir; Sphinx already resolves it (sphinx/application.py,
        # v7.4.7:176, v8.2.3:206, v9.1.0:212), and this call keeps the rule for any other caller
        table, keys = _origins.copy_origins(
            own_key, own, records, Path(self._srcdir).resolve().as_posix()
        )
        return table, keys, roots

    def _rooted(
        self, own: dict[str, Any], written: Sequence[NeedItem]
    ) -> tuple[Mapping[str, Any], dict[str, list[tuple[str | None, str | None]]]]:
        """``"2a3"``: the writer's own entry as ONE file of ``written`` carries it, and
        the root and path of each written need's hops of this build, none where they are
        written as held (rules 27 to 31). The files are looked for only where the project
        asks for git facts, by ``_git.FileTrees``, one per writer; the choice is
        ``_origins``' alone. Nothing the needs hold is changed. An ambiguous name is
        warned of once per build, however many files the build writes."""
        from ub_needs_exchange import _origins

        reads = _origins.reads_the_work_tree(self._told())
        if not reads:
            return own, {}
        hops: list[dict[str, Any]] = []
        counts: list[tuple[str, int]] = []
        for need in written:
            source = need.source
            if isinstance(source, NeedItemSource):
                hops += [self._placed(hop) for hop in source.hops]
                counts.append((need["id"], len(source.hops)))
        chosen, entry, findings = _origins.root_hops(own, reads, hops)
        written_as = "local" if "repo" in own["roots"]["srcdir"] else "srcdir"
        for code, key in findings:
            log_warning(
                LOGGER,
                _ORIGIN_FINDINGS[code].format(key=key, root=written_as),
                "config",
                None,
                once=True,
            )
        roots: dict[str, list[tuple[str | None, str | None]]] = {}
        start = 0
        for need_id, count in counts:
            roots[need_id] = chosen[start : start + count]
            start += count
        return entry or own, roots

    def _placed(self, hop: NeedSourceHop) -> dict[str, Any]:
        """``"2a3"``: a hop of this build as ``_origins.root_hops`` takes it: its origin,
        root and path, and, where rule 28 lets its root be chosen, what rule 29 finds for
        its file."""
        from sphinx_needs._git import FileTree, FileTrees
        from ub_needs_exchange import _origins

        placed: dict[str, Any] = {}
        if hop.origin is not None:
            placed["origin"] = hop.origin
        if (physical := hop.physical) is not None:
            if physical.root is not None:
                placed["root"] = physical.root
            if physical.path is not None:
                placed["path"] = physical.path
        if not _origins.names_a_file(placed):
            return placed
        if self._file_trees is None:
            self._file_trees = FileTrees(os.fspath(self._srcdir))
        # the source directory as the hop's path was made relative to it, never resolved
        # (_need_source.physical_for), each ".." folded by text
        found = self._file_trees.find(
            os.path.abspath(os.path.join(self._srcdir, placed["path"]))
        )
        if isinstance(found, FileTree):
            placed["found"] = {
                "tree": found.identity,
                **({} if found.tree is None else found.tree.facts()),
                **({} if found.path is None else {"path": found.path}),
            }
        else:
            placed["found"] = found
        return placed

    def _told(self) -> Mapping[str, Any]:
        """``"2a3"``: the table ``needs_json_origin``; empty where it is no table."""
        told = self._needs_config.json_origin
        return told if isinstance(told, Mapping) else {}

    def _own(self, project: dict[str, Any]) -> dict[str, Any]:
        """``"2a3"``: the writer's own entry (rules 14 to 17), read once per writer, its
        configuration's findings warned about then, each once per build: a build that
        writes ``needs.json`` and the per-id files makes a writer for each. The files
        reader ``_git``, imported only where git facts are read, reads a ``config`` file
        with ``_origins``' grammar (rule 16)."""
        if self._own_entry is not None:
            return self._own_entry
        from sphinx_needs._git import NoWorkTree, read_work_tree
        from ub_needs_exchange import _origins

        told = self._told()
        read: dict[str, Any] | None = None
        # rule 17: git facts on request only, a valid told true
        if _origins.reads_the_work_tree(told):
            found = read_work_tree(self._srcdir)
            if isinstance(found, NoWorkTree):
                if found.reason is not None:
                    log_warning(
                        LOGGER,
                        f"needs_json_origin: {found.reason}",
                        "config",
                        None,
                        once=True,
                    )
            else:
                read = found.facts()
                # rule 15: a repo_path that is not UTF-8 is not written
                if found.repo_path is not None:
                    read["repo_path"] = found.repo_path
        own, findings = _origins.own_entry(project, read, told)
        dropped = (read or {}).get("origin_dropped")
        cause = (
            _REMOTE_UNSURE_INCLUDE_NO_URL
            if dropped == "include" and "origin_url" not in (read or {})
            else _REMOTE_UNSURE_CAUSES.get(dropped or "", "")
        )
        for code, key in findings:
            log_warning(
                LOGGER,
                _ORIGIN_FINDINGS[code].format(key=key, cause=cause),
                "config",
                None,
                once=True,
            )
        self._own_entry = own
        return own

    def write(self, needs: Iterable[NeedItem], path: str | os.PathLike[str], /) -> None:
        """Write the draft document of ``needs`` to ``path``."""
        with open(path, "w") as file:
            json.dump(self.document(needs), file)
