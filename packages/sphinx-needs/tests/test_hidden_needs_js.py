"""Browser tests for a hidden need drawn under ``needs_hidden_needs = "collapsed"``.

A link into a closed disclosure must end on something the reader sees: the need's own
anchor is outside the ``<details>``, and a target inside it (a part, a nested need, a
label, a need two disclosures deep) is revealed by the browser, which opens every
``<details>`` holding a fragment's target. The page is opened straight off disk.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sphinx.testing.util import SphinxTestApp

_playwright = pytest.importorskip(
    "playwright.sync_api",
    reason="the browser tests need the `js` dependency group (`uv sync --group js`)",
)

if TYPE_CHECKING:
    from playwright.sync_api import Page

FILLER = "\n".join(f"Filler paragraph {i}. " * 8 + "\n" for i in range(60))

INDEX = f"""\
Hidden needs in a browser
=========================

.. req:: A visible need
   :id: VIS_A

   Visible.

.. req:: The hidden need
   :id: HID_A
   :hide:

   Holds :np:`(p1) part one`.

   .. spec:: Nested in hidden
      :id: HID_KID

      Nested content.

   .. _hid-label:

   A labelled paragraph.

.. req:: Outer hidden
   :id: HID_OUT
   :hide:

   Outer body.

   .. req:: Inner hidden
      :id: HID_IN
      :hide:

      Inner body.

      .. spec:: Two disclosures deep
         :id: DEEP_KID

         Deep content.

Filler
------

{FILLER}
"""

#: the fragments, each a target this page holds
FRAGMENTS = ["HID_A", "HID_A.p1", "HID_KID", "hid-label", "DEEP_KID"]

#: where an element is, as the browser sees it after the navigation
WHERE = """(id) => {
  const el = document.getElementById(id);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const open = [];
  for (let p = el.parentElement; p; p = p.parentElement)
    if (p.tagName === 'DETAILS') open.push(p.open);
  return {visible: el.checkVisibility(), top: r.top, bottom: r.bottom,
          height: window.innerHeight, detailsOpen: open};
}"""


#: a hidden need's disclosure: whether it is open, how wide the browser draws the
#: three texts of its summary (type, title, id), and how wide the separators between
#: them (the summary's own text)
SUMMARY = """(id) => {
  const details = document.getElementById(id).querySelector(':scope > details');
  const summary = details.querySelector(':scope > summary');
  let separators = 0;
  for (const node of summary.childNodes) {
    if (node.nodeType !== Node.TEXT_NODE) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    separators += range.getBoundingClientRect().width;
  }
  return {open: details.open, separators,
          widths: [...summary.children].map(e => e.getBoundingClientRect().width)};
}"""

PROJECT = {
    "buildername": "html",
    "files": [
        (
            Path("conf.py"),
            'extensions = ["sphinx_needs"]\n'
            'needs_id_regex = r".*"\n'
            'needs_hidden_needs = "collapsed"\n',
        ),
        (Path("index.rst"), INDEX),
    ],
}


@pytest.mark.jstest
@pytest.mark.parametrize("test_app", [PROJECT], indirect=True)
def test_an_opened_collapsed_need_reads_its_header_once(
    test_app: SphinxTestApp, page: Page
):
    """Closed, the summary reads as the card's header: its three texts are drawn.
    Opened, the card's own head row is the header and the summary keeps its marker
    alone: the three texts are clipped to a pixel (kept for the control's name) and
    the separators between them take no room.
    Opening one hidden need changes the summary of no other, one inside it included.
    """
    test_app.build()
    page.goto(Path(test_app.outdir, "index.html").as_uri())

    def summary(need_id: str, *, is_open: bool) -> dict[str, Any]:
        found = page.evaluate(SUMMARY, need_id)
        assert found["open"] is is_open, (need_id, found)
        assert len(found["widths"]) == 3, (need_id, found)
        return found

    def drawn(found: dict[str, Any]) -> bool:
        return all(width > 1 for width in found["widths"]) and found["separators"] > 1

    def clipped(found: dict[str, Any]) -> bool:
        return all(width <= 1 for width in found["widths"]) and found["separators"] == 0

    # closed: the header is the summary's
    assert drawn(summary("HID_A", is_open=False))
    assert drawn(summary("HID_OUT", is_open=False))

    # opened: the texts are out of sight, and the hidden need inside, still closed,
    # and the other hidden need keep theirs
    page.locator("#HID_OUT > details > summary").click()
    assert clipped(summary("HID_OUT", is_open=True))
    assert drawn(summary("HID_IN", is_open=False))
    assert drawn(summary("HID_A", is_open=False))

    page.locator("#HID_IN > details > summary").click()
    assert clipped(summary("HID_IN", is_open=True))

    # closed again, the header is the summary's again
    page.locator("#HID_OUT > details > summary").click()
    assert drawn(summary("HID_OUT", is_open=False))


@pytest.mark.jstest
@pytest.mark.parametrize("test_app", [PROJECT], indirect=True)
@pytest.mark.parametrize("fragment", FRAGMENTS)
def test_a_fragment_into_a_collapsed_need_ends_visible(
    test_app: SphinxTestApp, page: Page, fragment: str
):
    test_app.build()
    url = Path(test_app.outdir, "index.html").as_uri()

    # everything starts closed
    page.goto(url)
    assert page.locator("details").count() == 3
    assert (
        page.evaluate("[...document.querySelectorAll('details')].some(d => d.open)")
        is False
    )

    page.goto(f"{url}#{fragment}")
    page.wait_for_timeout(300)
    where = page.evaluate(WHERE, fragment)
    assert where is not None, fragment
    assert where["visible"], (fragment, where)
    assert all(where["detailsOpen"]), (fragment, where)
    # a browser may land a fraction of a pixel above the top
    assert -1 <= where["top"] < where["height"], (fragment, where)
    if fragment == "HID_A":
        # the need's own anchor is outside its disclosure: nothing had to open
        assert where["detailsOpen"] == []
    if fragment == "DEEP_KID":
        assert where["detailsOpen"] == [True, True]
