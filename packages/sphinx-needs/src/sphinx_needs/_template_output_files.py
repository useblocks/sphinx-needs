"""Which files the output of a need's template names outside its page's root.

An image, a figure and a download name a file that Sphinx COPIES into the site, and in a
template the name may come from data. The output of ``:template:``, ``:pre_template:``,
``:post_template:`` and ``:jinja_content:`` that names a file outside the page's root -- the
source directory, or the roots of the mount the page came from -- is reported
(``needs.template_output_reads_file``) and is published as before; 10.0 is to refuse it. A
target that stands whole in the need's body, as its author wrote it, is the author's choice.

The nodes are judged right after the parse that made them (:class:`TemplateOutput`, used by
``_create_need_node``): what a later transform makes is not seen. Each need judges what its
own templates wrote, against its own body; so does the need around it, and that one skips
what the inner need reported, not what it allowed: the outer template may have written the
inner need, with a path from data in a body that looks authored there.

The rule is a COPY of sphinx-ub-directives' ``_files`` (``design/directives-contract.md``
§7.10 there), which neither package imports from the other: a change of one is a change of
both. Both are held to the same tables, ``output_targets.toml`` and
``authored_targets.toml`` in sphinx-ub-directives' test fixtures.
"""

from __future__ import annotations

import os
import re
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from typing import Any, Final

from docutils import nodes
from sphinx.addnodes import download_reference
from sphinx.application import Sphinx

from sphinx_needs._need_templates import Location, TemplateOption
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem

logger = get_logger(__name__)

#: Whether the system is Windows, where no file's name holds a colon.
WINDOWS = os.name == "nt"

# --- the rule --------------------------------------------------------------------------

_DRIVE = re.compile(r"/?[A-Za-z]:")
_DRIVE_FURTHER_ON = re.compile(r"/[A-Za-z]:")


def names_file(target: str, *, image: bool) -> bool:
    """Whether a build reads ``target`` as a file's name: a ``://`` makes it a URL, and an
    image's ``data:`` holds the picture itself."""
    return "://" not in target and not (image and target.startswith("data:"))


def leaves_as_text(
    target: str,
    folder: str | os.PathLike[str],
    source: str | os.PathLike[str],
    roots: Iterable[str | os.PathLike[str]],
) -> bool:
    """Whether ``target``, folded as text, lies in none of ``roots``. The file system is
    never asked, and letters are compared with their case.

    :param target: The path as the page's node holds it; ``/`` and ``\\`` both separate.
    :param folder: The page's folder, which a relative target counts from.
    :param source: The source directory, which a leading ``/`` counts from.
    :param roots: The page's root: folders, and single files a mount allows by name.
    """
    target = target.replace("\\", "/")
    if target.startswith("//") or _DRIVE.match(target):
        return True
    return not _within(os.path.normpath(_joined(target, folder, source)), roots)


def leaves(
    target: str,
    folder: str | os.PathLike[str],
    source: str | os.PathLike[str],
    roots: Sequence[str | os.PathLike[str]],
    *,
    image: bool,
) -> bool:
    """Whether ``target`` names a file outside the page's root (the whole rule): as text
    (:func:`leaves_as_text`), or, with a ``..``, because the file the SYSTEM reaches is
    neither the one the folded text names nor really inside. A link the project placed in
    its root is part of it; ``link/../x`` is beside the link's target.

    One place may be spelled in two ways, through a link and not (a workspace below
    ``/tmp``): the text is folded over the bases as written, and then over the same bases
    resolved. Inside by either is inside; the target itself is never resolved for it."""
    if not names_file(target, image=image):
        return False
    slashed = target.replace("\\", "/")
    if "\0" in target or (WINDOWS and _DRIVE_FURTHER_ON.search(slashed)):
        return True  # no file's name holds a NUL, nor a colon on Windows
    # outside Windows a ``\`` is part of a name to the system, which reaches the target as it
    # is written, whatever the text half took it for: both readings have to stay inside
    climbs = ".." in slashed.split("/")
    readings = {slashed, target} if climbs else set()
    reached = {os.path.realpath(_joined(t, folder, source)) for t in readings}

    def inside(
        base: str | os.PathLike[str],
        top: str | os.PathLike[str],
        within: Sequence[str | os.PathLike[str]],
    ) -> bool:
        if leaves_as_text(target, base, top, within):
            return False
        if not reached:
            return True
        named = os.path.realpath(os.path.normpath(_joined(slashed, base, top)))
        return all(_within(file, real_roots()) for file in reached - {named})

    def real_roots() -> list[str]:
        return [os.path.realpath(root) for root in roots]

    # the bases are resolved only for a target that the written ones do not settle: every
    # image and download of every output comes through here, some of them more than once
    return not (
        inside(folder, source, roots)
        or inside(os.path.realpath(folder), os.path.realpath(source), real_roots())
    )


def _joined(
    target: str, folder: str | os.PathLike[str], source: str | os.PathLike[str]
) -> str:
    base = os.fspath(source if target.startswith("/") else folder)
    return f"{base}/{target.lstrip('/')}"


def _within(path: str, roots: Iterable[str | os.PathLike[str]]) -> bool:
    folded = (os.path.normpath(root) for root in roots)
    return any(path == r or path.startswith(r.rstrip(os.sep) + os.sep) for r in folded)


def stands_whole(target: str, text: str) -> bool:
    """Whether ``target`` stands in ``text``, and not as a part of a longer path: before it
    the text's start, white space or one of `` ` " ' ( < [ { : ``, after it the text's end,
    white space or one of `` ` " ' ) > ] } # ``. (White space is Unicode's; Python counts
    U+001C to U+001F as well.) The text is searched as it is written."""
    before = r"(?<![^\s`\"'(<\[{:])(?<![\x1c-\x1f])"
    after = r"(?![^\s`\"')>\]}#])(?![\x1c-\x1f])"
    return bool(target) and bool(re.search(before + re.escape(target) + after, text))


def included_images(text: str, renderer: Any) -> str:
    """The paths that stand in ``text``, as MyST's ``render_image`` writes one into the node
    of an image while a page includes the text's file with ``:relative-images:``, so that
    :func:`stands_whole` finds the author's own; nothing elsewhere."""
    folder = getattr(renderer, "md_env", {}).get("relative-images")
    if folder is None:
        return ""
    path = r"(?<![^\s`\"'(<\[{:])[^\s`\"'()<>\[\]{}:#]+(?![^\s`\"')>\]}#])"
    return "\n".join(
        os.path.normpath(os.path.join(str(folder), os.path.normpath(found)))
        for found in map(str, re.findall(path, text))
    )


# --- the output of a need's templates --------------------------------------------------


def authored_text(body: str, state: Any) -> str:
    """What the author of a need wrote: its ``body``, and on a MyST page the texts of the
    substitutions that the page or ``myst_substitutions`` defines, as a file named in a
    reStructuredText substitution of the page is its author's choice (a copy of
    sphinx-ub-directives' ``_templates._myst_substitutions``)."""
    config = getattr(getattr(state, "_renderer", None), "md_config", None)
    substitutions = (getattr(config, "substitutions", None) or {}).values()
    return "\n".join((body, *map(str, substitutions)))


#: While the output of a need's template is parsed: the nodes in it that a need written there
#: has reported, by identity, which the need around it does not report again.
_REPORTED: Final[ContextVar[dict[int, nodes.Node] | None]] = ContextVar(
    "needs_reported_files", default=None
)


@dataclass(frozen=True, slots=True)
class _Root:
    """The page's root, as :func:`leaves` takes it, and its name in a message."""

    folder: Path
    source: Path
    roots: tuple[Path, ...]
    name: str
    #: whether a mount's ``path_check_allow`` can add to it
    mount: bool = False


#: The extension whose directive ``plot`` draws into a folder of its own and names the
#: picture by its path: the one such folder that is a root (contract §7.10 there).
PLOT_EXTENSION = "matplotlib.sphinxext.plot_directive"


def _plot_folder(app: Sphinx) -> tuple[Path, ...]:
    """The folder matplotlib's ``plot`` draws into, as matplotlib computes it; none where
    the project does not load it."""
    if PLOT_EXTENSION not in app.extensions:
        return ()
    return (Path(os.path.dirname(app.doctreedir), "plot_directive"),)


def _page_root(app: Sphinx, docname: str) -> _Root:
    """The root of a page: its mount's, else the source directory. A sphinx-mounts that
    does not say (before ``document_roots``) leaves a page outside the source directory
    with the folder it is in."""
    plots = _plot_folder(app)
    source = Path(app.srcdir)
    folder = Path(app.env.doc2path(docname)).parent
    if "sphinx_mounts" in app.extensions:
        try:
            document_roots = import_module("sphinx_mounts.api").document_roots
        except (ImportError, AttributeError):
            pass
        else:
            mount = document_roots(app.env, docname)
            if mount is not None:
                return _Root(
                    folder,
                    source,
                    (
                        *mount.roots,
                        *mount.allowed_files,
                        *mount.allowed_folders,
                        *plots,
                    ),
                    "the folders of the mount this page is from",
                    mount=True,
                )
    if _within(os.path.normpath(folder), [source]):
        return _Root(folder, source, (source, *plots), "the source directory")
    return _Root(folder, source, (folder, *plots), "the folder of this page")


@dataclass(slots=True)
class TemplateOutput:
    """What the templates of one need wrote, judged part by part (:meth:`parsing`) and
    reported once (:meth:`report`).

    :param docname: The page the output is on.
    :param authored: What the need's author wrote, before any render
        (:func:`authored_text`).
    :param images: The paths in it, as MyST rewrites those of images
        (:func:`included_images`).
    :param location: Where the need's template warnings are reported.
    """

    app: Sphinx
    need: NeedItem
    docname: str
    authored: str
    images: str
    location: Location
    _root: _Root | None = field(default=None, init=False)
    #: each target outside the root, with the options that wrote it
    _found: dict[str, list[TemplateOption]] = field(default_factory=dict, init=False)

    @contextmanager
    def parsing(self, option: TemplateOption, node: nodes.Element) -> Generator[None]:
        """The parse of what ``option`` wrote into ``node``, which holds nothing yet; the
        node is judged when it ends, and left as it is."""
        around = _REPORTED.get()
        reported: dict[int, nodes.Node] = {}
        token = _REPORTED.set(reported)
        try:
            yield
        finally:
            _REPORTED.reset(token)
        for named in node.findall(_names):
            assert isinstance(named, nodes.Element)
            if id(named) in reported:
                continue
            image = isinstance(named, nodes.image)
            target = str(named.get("uri" if image else "reftarget", ""))
            if self._outside(target, image=image):
                options = self._found.setdefault(target, [])
                if option not in options:
                    options.append(option)
                reported[id(named)] = named
        if around is not None:
            around.update(reported)

    def _outside(self, target: str, *, image: bool) -> bool:
        if self._root is None:
            self._root = _page_root(self.app, self.docname)
        root = self._root
        return leaves(
            target, root.folder, root.source, root.roots, image=image
        ) and not (
            stands_whole(target, self.authored)
            or (image and stands_whole(target, self.images))
        )

    def report(self) -> None:
        """One warning for each target outside the page's root."""
        for target, options in self._found.items():
            assert self._root is not None
            ways_out = [
                f"move the file into {self._root.name}",
                "link it there and name it without a '..'",
                "write the target in the need's body",
            ]
            if self._root.mount:
                ways_out.append("list it in the mount's path_check_allow")
            wrote = " and the ".join(
                option
                if option == "jinja_content"
                else f"{option} {self.need[option]!r}"
                for option in options
            )
            log_warning(
                logger,
                f"The {wrote} of need {self.need['id']!r} "
                f"{'names' if len(options) == 1 else 'name'} the file {target!r}, "
                f"which is outside {self._root.name}: sphinx-needs 10.0 would not publish "
                f"it. To keep it, {', '.join(ways_out[:-1])}, or {ways_out[-1]}.",
                "template_output_reads_file",
                self.location,
            )


def _names(node: nodes.Node) -> bool:
    return isinstance(node, nodes.image | download_reference)
