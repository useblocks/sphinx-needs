"""The private switch of the UNRELEASED needs.json draft "2a3": the one function that
turns it on, for this suite's tests and for the recipe that writes a parity oracle.

No released route reaches "2a3": no value of ``needs_json_format_version`` writes it, and
neither ``needimport`` nor ``needs_external_needs`` reads it. :func:`unreleased_draft`
adds it, for the time of a ``with`` block, to the drafts sphinx-needs writes and reads
(``_needsfile_draft.WRITTEN_DRAFTS`` / ``READ_DRAFTS``) and to those ub-needs-exchange reads
(``reader._DRAFTS``). It needs no pytest, so that a plain interpreter can call it around
``sphinx.cmd.build.main``::

    unset VIRTUAL_ENV; cd <project>
    <worktree>/.venv/bin/python -B -I -c "
    import sys; sys.path.insert(0, '<worktree>/packages/sphinx-needs')
    from tests.unreleased_draft import unreleased_draft
    from sphinx.cmd.build import main
    with unreleased_draft():
        sys.exit(main(['-E', '-b', 'needs', '.', '<scratch>/out']))"

with ``needs_json_format_version = "2a3"`` in the project's configuration.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def unreleased_draft() -> Iterator[None]:
    """Inside the block, "2a3" is written and read as if it were released."""
    from sphinx_needs import _needsfile_draft as draft
    from ub_needs_exchange import reader

    saved = (reader._DRAFTS, draft.WRITTEN_DRAFTS, draft.READ_DRAFTS)
    reader._DRAFTS = reader._DRAFTS | reader._UNRELEASED_DRAFTS
    draft.WRITTEN_DRAFTS = (*draft.WRITTEN_DRAFTS, draft.UNRELEASED_DRAFT)
    draft.READ_DRAFTS = (*draft.READ_DRAFTS, draft.UNRELEASED_DRAFT)
    try:
        yield
    finally:
        reader._DRAFTS, draft.WRITTEN_DRAFTS, draft.READ_DRAFTS = saved
