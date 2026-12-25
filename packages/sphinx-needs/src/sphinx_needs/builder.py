from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from collections.abc import Set as AbstractSet

from docutils import nodes
from sphinx.application import Sphinx
from sphinx.builders import Builder

from sphinx_needs._needsfile_draft import (
    NeedsFileDraft,
    _local_link_field,
    json_format_version,
    warn_on_write,
)
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.logging import get_logger
from sphinx_needs.need_item import NeedItem
from sphinx_needs.needsfile import NeedsList, _version_text

LOGGER = get_logger(__name__)


class NeedsBuilder(Builder):
    """Output the needs data as a JSON file,
    filtering by the ``needs_builder_filter`` config option if set,
    and writing to ``needs.json`` (or the ``needs_file`` config option if set)
    in the output folder.

    Note this builder normally completely skips the write phase,
    where all documents are post-transformed, to improve performance.
    It is assumed all need data is already read in the read phase,
    and the post-processing of the data is done in the finish phase.
    """

    name = "needs"
    format = "needs"
    file_suffix = ".txt"
    links_suffix = None

    def get_outdated_docs(self) -> Iterable[str]:
        return []

    def write(
        self,
        build_docnames: Iterable[str] | None,
        updated_docnames: Sequence[str],
        method: str = "update",
    ) -> None:
        # we override this method, to stop any document output files from being written,
        # however, from this method triggers the `write-started` event,
        # which we still want for triggering schema validation.
        # TODO since sphinx 8.1 `Builder.write` is typed as `final` and a new `Builder.write_documents` method is added,
        # see https://github.com/sphinx-doc/sphinx/commit/d135d2eba39136941da101e7933a958362dfa999
        # once sphinx 7 is not supported, we should remove this `write` method and override `write_documents` to "do nothing"
        self.events.emit("write-started", self)

    def finish(self) -> None:
        from sphinx_needs.filter_common import filter_needs_view

        data = SphinxNeedsData(self.env)
        needs = data.get_needs_view()
        needs_config = NeedsSphinxConfig(self.env.config)
        if json_format_version(needs_config) != 1:
            # the draft: no versions, so no needs_file to accumulate them from
            self._finish_draft(
                filter_needs_view(
                    needs,
                    needs_config,
                    needs_config.builder_filter,
                    append_warning="(from need_builder_filter)",
                )
            )
            return
        version = _version_text(getattr(self.env.config, "version", "unset"))
        needs_list = NeedsList(self.env, self.outdir, self.srcdir)

        if needs_config.file:
            needs_file = needs_config.file
            needs_list.load_json(needs_file)
        else:
            # check if needs.json file exists in conf.py directory
            needs_json = os.path.join(self.srcdir, "needs.json")
            if os.path.exists(needs_json):
                LOGGER.info(
                    "needs.json found, but will not be used because needs_file not configured."
                )

        # Clean needs_list from already stored needs of the current version.
        # This is needed as needs could have been removed from documentation and if this is the case,
        # removed needs would stay in needs_list, if list gets not cleaned.
        needs_list.wipe_version(version)

        filter_string = needs_config.builder_filter
        filtered_needs = filter_needs_view(
            needs,
            needs_config,
            filter_string,
            append_warning="(from need_builder_filter)",
        )

        for need in filtered_needs:
            needs_list.add_need(version, need)

        try:
            needs_list.write_json()
        except Exception as e:
            LOGGER.error(f"Error during writing json file: {e}")
        else:
            LOGGER.info("Needs successfully exported")

    def _finish_draft(self, needs: Iterable[NeedItem]) -> None:
        """Write ``needs.json`` in the draft format (experimental)."""
        app = _app_of(self)
        warn_on_write(app, self.env)
        try:
            NeedsFileDraft(self.env, local_link_field=_local_link_field(app)).write(
                needs, os.path.join(self.outdir, "needs.json")
            )
        except Exception as e:
            LOGGER.error(f"Error during writing json file: {e}")
        else:
            LOGGER.info("Needs successfully exported")

    def get_target_uri(self, docname: str, typ: str | None = None) -> str:
        # only needed if the write phase is run
        return ""

    def prepare_writing(self, docnames: AbstractSet[str]) -> None:
        # only needed if the write phase is run
        pass

    def write_doc(self, docname: str, doctree: nodes.document) -> None:
        # only needed if the write phase is run
        pass

    def write_doc_serialized(self, docname: str, doctree: nodes.document) -> None:
        # only needed if the write phase is run
        pass

    def cleanup(self) -> None:
        # only needed if the write phase is run
        pass


def _app_of(builder: Builder) -> Sphinx:
    """The application of ``builder`` (``_app`` from Sphinx 8.1, ``app`` before)."""
    app = getattr(builder, "_app", None)
    return app if app is not None else builder.app


def build_needs_json(app: Sphinx, exception: Exception | None) -> None:
    if exception is not None:
        # The build has failed: Sphinx re-raises its exception after this event,
        # unless a handler raises in turn, so writing (and failing on the schema the
        # failed build never made) would hide the real cause.
        return

    env = app.env

    if not NeedsSphinxConfig(env.config).build_json:
        return

    # Do not create an additional needs.json, if builder is already "needs".
    if isinstance(app.builder, NeedsBuilder):
        return

    needs_builder = NeedsBuilder(app, env)
    needs_builder.finish()


_FILE_NAME_ENCODED = frozenset('<>:"/\\|?*%') | {chr(code) for code in range(0x20)}
"""The characters of a need id :func:`_id_file_name` writes as ``%XX``."""


def _id_file_name(need_id: str) -> str:
    """The name of the file the per-id builder writes a need to: ``<id>.json``.

    This is the one place a need id becomes a file name. Each character a file name
    cannot hold on some system -- ``<`` ``>`` ``:`` ``"`` ``/`` ``\\`` ``|`` ``?`` ``*``
    and the C0 controls U+0000 to U+001F -- is written as ``%`` and the two upper-case
    hex digits of its code point, and so is ``%`` itself, so that the name can be read
    back and two ids never share one: ``nc::REQ_1`` is ``nc%3A%3AREQ_1.json``, ``50%``
    is ``50%25.json``. Every other character is kept, so ``REQ_1`` is ``REQ_1.json``.

    :param need_id: The id of the need.
    :return: The file name, with its ``.json`` suffix.
    """
    return (
        "".join(
            f"%{ord(char):02X}" if char in _FILE_NAME_ENCODED else char
            for char in need_id
        )
        + ".json"
    )


class NeedsIdBuilder(Builder):
    """Output the needs data as multiple JSON files, one per need,
    filtering by the ``needs_builder_filter`` config option if set,
    and writing to the ``needs_id`` folder (or the ``build_json_per_id_path`` config option if set)
    in the output folder.

    Note this builder completely skips the write phase,
    where all documents are post-transformed, to improve performance.
    It is assumed all need data is already read in the read phase,
    and the post-processing of the data is done in the finish phase.
    """

    name = "needs_id"
    format = "needs"
    file_suffix = ".txt"
    links_suffix = None

    def get_outdated_docs(self) -> Iterable[str]:
        return []

    def write(
        self,
        build_docnames: Iterable[str] | None,
        updated_docnames: Sequence[str],
        method: str = "update",
    ) -> None:
        pass

    def finish(self) -> None:
        from sphinx_needs.filter_common import filter_needs_view

        data = SphinxNeedsData(self.env)
        version = _version_text(getattr(self.env.config, "version", "unset"))
        needs_config = NeedsSphinxConfig(self.env.config)
        filter_string = needs_config.builder_filter

        filtered_needs = filter_needs_view(
            data.get_needs_view(),
            needs_config,
            filter_string,
            append_warning="(from need_builder_filter)",
        )
        needs_build_json_per_id_path = needs_config.build_json_per_id_path
        needs_dir = os.path.join(self.outdir, needs_build_json_per_id_path)
        if not os.path.exists(needs_dir):
            os.makedirs(needs_dir, exist_ok=True)
        if json_format_version(needs_config) != 1:
            # the draft: one document per need, ``needs: [record]``
            app = _app_of(self)
            warn_on_write(app, self.env)
            writer = NeedsFileDraft(self.env, local_link_field=_local_link_field(app))
            for need in filtered_needs:
                try:
                    writer.write(
                        [need], os.path.join(needs_dir, _id_file_name(need["id"]))
                    )
                except Exception as e:
                    LOGGER.error(f"Needs-ID Builder {need['id']} error: {e}")
            LOGGER.info("Needs_id successfully exported")
            return
        for need in filtered_needs:
            needs_list = NeedsList(self.env, self.outdir, self.srcdir, add_schema=False)
            needs_list.wipe_version(version)
            needs_list.add_need(version, need)
            id = need["id"]
            try:
                needs_list.write_json(_id_file_name(id), needs_dir)
            except Exception as e:
                LOGGER.error(f"Needs-ID Builder {id} error: {e}")
        LOGGER.info("Needs_id successfully exported")


def build_needs_id_json(app: Sphinx, exception: Exception | None) -> None:
    if exception is not None:
        # The build has failed: Sphinx re-raises its exception after this event,
        # unless a handler raises in turn, so writing (and failing on the schema the
        # failed build never made) would hide the real cause.
        return

    env = app.env

    if not NeedsSphinxConfig(env.config).build_json_per_id:
        return

    # Do not create an additional needs_json for every needs_id, if builder is already "needs_id".
    if isinstance(app.builder, NeedsIdBuilder):
        return

    needs_id_builder = NeedsIdBuilder(app, env)
    needs_id_builder.finish()


class NeedumlsBuilder(Builder):
    """Write generated PlantUML input files to the output dir,
    that were generated by need directives,
    if they have a ``save`` field set,
    denoting the path relative to the output folder.
    """

    name = "needumls"

    def write_doc(self, docname: str, doctree: nodes.document) -> None:
        pass

    def finish(self) -> None:
        env = self.env
        needumls = SphinxNeedsData(env).get_or_create_umls().values()

        for needuml in needumls:
            if not needuml["save"]:
                continue

            puml_content = needuml["content_calculated"]
            save_path = os.path.join(self.outdir, needuml["save"])

            if not puml_content:
                # ``content_calculated`` is only filled in while a document is
                # written, so a needuml whose document was not written this build
                # (an incremental rebuild, or a document dropped because PlantUML
                # is unavailable) has nothing to save.  Writing it anyway truncated
                # a previously good file to zero bytes.
                LOGGER.info(
                    f"Skipping needuml file {save_path}, "
                    "its content was not generated in this build."
                )
                continue

            # check if given save path dir exists
            save_dir = os.path.dirname(save_path)
            if not os.path.exists(save_dir):
                os.makedirs(save_dir, exist_ok=True)

            LOGGER.info(f"Storing needuml data to file {save_path}.")
            with open(save_path, "w") as f:
                f.write(puml_content)

    def get_outdated_docs(self) -> Iterable[str]:
        return []

    def prepare_writing(self, docnames: AbstractSet[str]) -> None:
        pass

    def write_doc_serialized(self, docname: str, doctree: nodes.document) -> None:
        pass

    def cleanup(self) -> None:
        pass

    def get_target_uri(self, docname: str, typ: str | None = None) -> str:
        return ""


def build_needumls_pumls(app: Sphinx, exception: Exception | None) -> None:
    if exception is not None:
        # The build has failed: Sphinx re-raises its exception after this event,
        # unless a handler raises in turn, so writing (and failing on the schema the
        # failed build never made) would hide the real cause.
        return

    env = app.env
    config = NeedsSphinxConfig(env.config)

    if not config.build_needumls:
        return

    # Do not create additional files for saved plantuml content, if builder is already "needumls".
    if isinstance(app.builder, NeedumlsBuilder):
        return

    # if other builder like html used together with config: needs_build_needumls
    needs_builder = NeedumlsBuilder(app, env)
    needs_builder.outdir = needs_builder.outdir / config.build_needumls

    needs_builder.finish()


class SchemaBuilder(Builder):
    """Only validate needs schema, no output is generated."""

    name = "schema"

    def write(
        self,
        build_docnames: Iterable[str] | None,
        updated_docnames: Sequence[str],
        method: str = "update",
    ) -> None:
        # make sure schema validation is done
        self.events.emit("write-started", self)

    def write_doc(self, docname: str, doctree: nodes.document) -> None:
        pass

    def finish(self) -> None:
        pass

    def get_outdated_docs(self) -> Iterable[str]:
        return []

    def prepare_writing(self, docnames: AbstractSet[str]) -> None:
        pass

    def write_doc_serialized(self, docname: str, doctree: nodes.document) -> None:
        pass

    def cleanup(self) -> None:
        pass

    def get_target_uri(self, docname: str, typ: str | None = None) -> str:
        return ""
