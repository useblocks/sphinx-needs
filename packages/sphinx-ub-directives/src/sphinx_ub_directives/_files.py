"""Which files a template's output may publish (contract §7.10).

An image, a figure and a download name a file that Sphinx COPIES into the site, and the name
may come from data. Output may name the files of its page's root: the source directory, or
the roots of the mount the page came from. This module holds the rule (:func:`leaves`) and
its application to the nodes a use's output became (:func:`judge`). Where in the parse the
nodes are judged is :mod:`._refusal`'s.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, Final

from docutils import nodes
from sphinx.addnodes import download_reference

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
    its root is part of it; ``link/../x`` is beside the link's target."""
    if not names_file(target, image=image):
        return False
    if leaves_as_text(target, folder, source, roots):
        return True
    target = target.replace("\\", "/")
    if WINDOWS and _DRIVE_FURTHER_ON.search(target):
        return True
    if ".." not in target.split("/"):
        return False
    path = _joined(target, folder, source)
    try:
        reached = os.path.realpath(path)
        if reached == os.path.realpath(os.path.normpath(path)):
            return False
        return not _within(reached, map(os.path.realpath, roots))
    except (OSError, ValueError):
        return True  # no system can look it up (a NUL)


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
    white space or one of `` ` " ' ) > ] } # ``."""
    return bool(target) and bool(
        re.search(
            rf"(?<![^\s`\"'(<\[{{:]){re.escape(target)}(?![^\s`\"')>\]}}#])", text
        )
    )


# --- the output of a use ---------------------------------------------------------------

#: ``env.temp_data`` key: ``{(source, line): Output}``, every use of the page whose output
#: is parsed, by the place all of its output carries.
OUTPUTS: Final = "ub_directives_outputs"


@dataclass(frozen=True)
class Output:
    """The output of one use of a template.

    :param use: The directive, which its findings are attributed to.
    :param place: Where the directive is written.
    :param authored: The text the page's author wrote in the directive for the template to
        print or to be; a file named in it is the author's choice.
    """

    use: str
    place: At
    authored: str = ""


def note_output(env: Any, output: Output) -> None:
    """Remember ``output``, whose nodes will carry its place."""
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


def _page_root(env: Any) -> _Root:
    """The root of the page being read: its mount's, else the source directory. A
    sphinx-mounts that does not say (before ``document_roots``) leaves a page outside the
    source directory with the folder it is in."""
    from ._templates import app_of

    source = Path(env.srcdir)
    folder = Path(env.doc2path(env.docname)).parent
    if "sphinx_mounts" in app_of().extensions:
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
                    (*mount.roots, *mount.allowed_files, *mount.allowed_folders),
                    "the folders of the mount this page is from",
                    ", list it in the mount's path_check_allow",
                )
    if _within(os.path.normpath(folder), [source]):
        return _Root(folder, source, (source,), "the source directory")
    return _Root(folder, source, (folder,), "the folder of this page")


def _outside(output: Output, target: str, env: Any, *, image: bool) -> _Root | None:
    """The root ``output`` may not leave by ``target``, or ``None`` when it may name it."""
    root = _page_root(env)
    if not leaves(target, root.folder, root.source, root.roots, image=image):
        return None
    return None if stands_whole(target, output.authored) else root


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


def _output_of(
    node: nodes.Element, outputs: Mapping[tuple[str, int], Output]
) -> Output | None:
    """The output ``node`` is part of, by the place it carries or by that of the text it
    stands in (a role in an ``{eval-rst}`` is given a line of its own that is not one of the
    page). No further up: a list item's place is that of the first thing in it, which may be
    a use, and the page may write the rest."""
    at: Any = node
    while at is not None:
        output = outputs.get((str(at.source), at.line))
        if output is not None:
            return output
        at = at.parent
        if not isinstance(at, nodes.Inline | nodes.TextElement | nodes.field):
            return None
    return None


def judge(
    found: Sequence[nodes.Node], env: Any, output: Output | None = None
) -> list[nodes.Node]:
    """``found`` without the files a template's output may not publish. An image goes, with
    its figure and its link; a download keeps its text.

    :param found: The nodes to judge, changed in place below the first level.
    :param output: The output all of ``found`` is; without it, a node is judged when it
        carries the place of an output.
    """
    outputs = env.temp_data.get(OUTPUTS)
    kept = list(found)
    if not isinstance(outputs, dict):
        return kept
    own: set[tuple[bool, str]] | None = None
    for top in found:
        for node in list(top.findall(_names)):
            assert isinstance(node, nodes.Element)
            by = output or _output_of(node, outputs)
            if by is None:
                continue
            image = isinstance(node, nodes.image)
            target = _target(node)
            root = _outside(by, target, env, image=image)
            if root is None:
                continue
            if own is None:
                own = _of_the_pages_substitutions(node.document, outputs)
            if (image, target) in own:
                continue
            _report(by, target, root)
            gone: nodes.Element = node
            left: list[nodes.Node] = [] if image else list(node.children)
            while image and gone is not top:
                parent = gone.parent
                if not isinstance(parent, nodes.figure) and not (
                    isinstance(parent, nodes.reference) and len(parent) == 1
                ):
                    break
                gone = parent
            if gone is top:
                index = next(i for i, n in enumerate(kept) if n is top)
                kept[index : index + 1] = left
            else:
                gone.parent.replace(gone, left)
    return kept


def _of_the_pages_substitutions(
    document: nodes.document | None, outputs: Mapping[tuple[str, int], Output]
) -> set[tuple[bool, str]]:
    """The files named in substitutions the PAGE defines: used in output, a copy of one
    stands in the output's text."""
    definitions = [] if document is None else document.substitution_defs.values()
    return {
        (isinstance(node, nodes.image), _target(node))
        for definition in definitions
        if (str(definition.source), definition.line) not in outputs
        for node in definition.findall(_names)
        if isinstance(node, nodes.Element)
    }
