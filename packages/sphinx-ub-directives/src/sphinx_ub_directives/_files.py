"""Which files a template's output may publish (contract §7.10).

An image, a figure and a download name a file that Sphinx COPIES into the site, and the name
may come from data. Output may name the files of its page's root: the source directory, or
the roots of the mount the page came from. This module holds the rule (:func:`leaves`) and
its application to the nodes a use's output became (:func:`judge`). Where in the parse the
nodes are judged is :mod:`._refusal`'s.

sphinx-needs holds a second copy of the rule and of the page's root, for the output of its
need templates (``sphinx_needs._template_output_files``); neither package imports the other.
A change of one is a change of both, and both are held to the tables ``output_targets.toml``
and ``authored_targets.toml`` of this package's test fixtures.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, Final

from docutils import nodes
from sphinx.addnodes import download_reference
from sphinx.application import Sphinx

from ._log import At, warn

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


# --- the output of a use ---------------------------------------------------------------

#: ``env.temp_data`` key: ``{(source, line): Output}``, every use of the page, by its place.
#: For ONE road: a picture that a transform makes, once the page is parsed, of a node that a
#: directive of the output returned (:func:`judge_later`). Output itself is judged while it is
#: parsed, where every node is known to be output, whatever place it carries.
OUTPUTS: Final = "ub_directives_outputs"
#: ``env.temp_data`` key: the nodes that named a file once the page was parsed, by identity
#: (the nodes are kept, so that no later one takes an identity over).
PARSED: Final = "ub_directives_parsed"


@dataclass(frozen=True)
class Output:
    """The output of one use of a template.

    :param use: The directive, which its findings are attributed to.
    :param place: Where the directive is written.
    :param authored: The text the page's author wrote in the directive for the template to
        print or to be; a file named in it is the author's choice.
    :param images: The paths in it, as MyST rewrites those of images
        (:func:`included_images`).
    """

    use: str
    place: At
    authored: str = ""
    images: str = ""


def note_output(env: Any, output: Output) -> None:
    """Remember ``output`` by its place."""
    key = (output.place.source, output.place.line)
    env.temp_data.setdefault(OUTPUTS, {})[key] = output


@dataclass(frozen=True)
class _Root:
    """The page's root, as :func:`leaves` takes it, and its name in a message."""

    folder: Path
    source: Path
    roots: tuple[Path, ...]
    name: str
    way_out: str = ""


#: The extension whose directive ``plot`` draws into a folder of its own and names the
#: picture by its path: the one such folder that is a root (contract §7.10).
PLOT_EXTENSION = "matplotlib.sphinxext.plot_directive"


def _plot_folder(app: Sphinx) -> tuple[Path, ...]:
    """The folder matplotlib's ``plot`` draws into, as matplotlib computes it; none where
    the project does not load it."""
    if PLOT_EXTENSION not in app.extensions:
        return ()
    return (Path(os.path.dirname(app.doctreedir), "plot_directive"),)


def _page_root(env: Any) -> _Root:
    """The root of the page being read: its mount's, else the source directory. A
    sphinx-mounts that does not say (before ``document_roots``) leaves a page outside the
    source directory with the folder it is in."""
    from ._templates import app_of

    app = app_of()
    plots = _plot_folder(app)
    source = Path(env.srcdir)
    folder = Path(env.doc2path(env.docname)).parent
    if "sphinx_mounts" in app.extensions:
        try:
            document_roots = import_module("sphinx_mounts.api").document_roots
        except (ImportError, AttributeError):
            pass
        else:
            mount = document_roots(env, env.docname)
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
                    ", list it in the mount's path_check_allow",
                )
    if _within(os.path.normpath(folder), [source]):
        return _Root(folder, source, (source, *plots), "the source directory")
    return _Root(folder, source, (folder, *plots), "the folder of this page")


def _outside(output: Output, target: str, env: Any, *, image: bool) -> _Root | None:
    """The root ``output`` may not leave by ``target``, or ``None`` when it may name it."""
    root = _page_root(env)
    if not leaves(target, root.folder, root.source, root.roots, image=image):
        return None
    if stands_whole(target, output.authored):
        return None
    return None if image and stands_whole(target, output.images) else root


def refuses(output: Output, target: str, env: Any, *, image: bool) -> bool:
    """Whether ``output`` may not publish ``target``, reported when it may not."""
    root = _outside(output, target, env, image=image)
    if root is not None:
        _report(output, target, root)
    return root is not None


def _report(output: Output, target: str, root: _Root) -> None:
    """The finding of one reference."""
    warn(
        "template_output_reads_file",
        output.use,
        f"the rendered text names the file {target!r}, which is outside {root.name}; a "
        "template's output publishes only files inside it. Move the file there, link it "
        f"there and name it without a '..'{root.way_out}, or write its path in the page "
        "itself (in the directive's body, where it has one)",
        location=output.place,
    )


def _names(node: nodes.Node) -> bool:
    return isinstance(node, nodes.image | download_reference)


def _target(node: nodes.Element) -> str:
    return str(node.get("uri" if isinstance(node, nodes.image) else "reftarget", ""))


def _refused(node: nodes.Element, output: Output, env: Any) -> bool:
    return refuses(output, _target(node), env, image=isinstance(node, nodes.image))


def judge(found: Sequence[nodes.Node], env: Any, output: Output) -> list[nodes.Node]:
    """``found``, all of it nodes of ``output``, without the files that may not be published.
    An image goes, with its figure, and with a link that holds nothing else; a download
    keeps its text. Changed in place below the first level."""
    kept = list(found)
    for top in found:
        for node in list(top.findall(_names)):
            assert isinstance(node, nodes.Element)
            if _refused(node, output, env):
                _drop(node, top, kept)
    return kept


def _drop(node: nodes.Element, top: nodes.Node, kept: list[nodes.Node]) -> None:
    """Take a refused ``node`` out of ``top``, one of ``kept``, or that out of ``kept``."""
    gone = node
    left: list[nodes.Node] = []
    if not isinstance(node, nodes.image):
        left = list(node.children)
    else:
        while gone is not top and (
            isinstance(gone.parent, nodes.figure)
            or (isinstance(gone.parent, nodes.reference) and len(gone.parent) == 1)
        ):
            gone = gone.parent
    if gone is top:
        index = next(i for i, n in enumerate(kept) if n is top)
        kept[index : index + 1] = left
    else:
        gone.parent.replace(gone, left)


def note_parsed(document: nodes.document, env: Any) -> None:
    """Remember what names a file now that the page is parsed: output is judged, and the
    rest is the page's own, on a use's line too (a table's row has one line)."""
    if env.temp_data.get(OUTPUTS):
        parsed = env.temp_data.setdefault(PARSED, {})
        parsed.update((id(node), node) for node in document.findall(_names))


def judge_later(document: nodes.document, env: Any) -> None:
    """Judge what a transform made since (:func:`note_parsed`), by the place it carries: a
    node on the line of a use is taken for output. A copy of a substitution is not: its
    definition was the page's, or was judged."""
    outputs = env.temp_data.get(OUTPUTS) or {}
    if not outputs:
        return
    parsed = env.temp_data.get(PARSED) or {}
    defined = {
        (type(node), _target(node))
        for definition in document.substitution_defs.values()
        for node in definition.findall(_names)
        if isinstance(node, nodes.Element)
    }
    for node in list(document.findall(_names)):
        assert isinstance(node, nodes.Element)
        output = outputs.get((str(node.source), node.line or 0))
        if output is None or id(node) in parsed:
            continue
        if (type(node), _target(node)) not in defined and _refused(node, output, env):
            _drop(node, document, [])
