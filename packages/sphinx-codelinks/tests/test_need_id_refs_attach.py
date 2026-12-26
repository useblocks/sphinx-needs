# @Test suite for attaching need id references, TEST_NEED_ID_REFS_ATTACH_1, test, [IMPL_LNK_1]
""":func:`attach_need_id_refs` over plain records and plain needs: no build involved,
which is the point -- it is the seam a pre-analysed input file will feed."""

import re
from pathlib import PureWindowsPath
from typing import Any

import pytest

from sphinx_codelinks.analyse.references import NeedIdRef
from sphinx_codelinks.analyse.utils import fill_remote_url
from sphinx_codelinks.sphinx_extension.need_id_refs import attach_need_id_refs
from sphinx_codelinks.sphinx_extension.string_links import REF_LINK_REGEX

SHA = "a" * 40
CODE_URL = {"@need-ids:": "code_url"}
"""The default marker, attached to ``code_url``."""


def _ref(need_id: str, lineno: int, **kwargs: Any) -> NeedIdRef:
    path = kwargs.pop("path", "src/refs.cpp")
    values: dict[str, Any] = {
        "need_id": need_id,
        "project": "src",
        "marker": "@need-ids:",
        "path": path,
        "lineno": lineno,
        "start_column": 13,
        "end_column": 20,
        "remote_url": f"https://example.com/blob/{SHA}/{path}#L{lineno}",
    }
    values.update(kwargs)
    return NeedIdRef(**values)


def _needs(*ids: str, docname: str = "index") -> dict[str, dict[str, Any]]:
    return {need_id: {"docname": docname, "code_url": None} for need_id in ids}


def test_one_entry_per_reference_sorted_and_deduplicated() -> None:
    """Overlapping directives give every record twice; the list carries each once,
    in ``(path, lineno, start_column)`` order whatever order the records came in."""
    refs = [_ref("REQ_1", 9), _ref("REQ_1", 3), _ref("REQ_1", 3), _ref("REQ_1", 9)]
    refs.append(_ref("REQ_1", 1, path="a/first.cpp"))
    needs = _needs("REQ_1", "REQ_2")

    result = attach_need_id_refs(refs, needs, fields={"src": CODE_URL})

    assert needs["REQ_1"]["code_url"] == [
        f"https://example.com/blob/{SHA}/a/first.cpp#L1",
        f"https://example.com/blob/{SHA}/src/refs.cpp#L3",
        f"https://example.com/blob/{SHA}/src/refs.cpp#L9",
    ]
    assert needs["REQ_2"]["code_url"] is None
    assert result.attached == {"src": 3}
    assert result.unknown == []


def test_unknown_ids_are_reported_not_attached() -> None:
    needs = _needs("REQ_1")
    result = attach_need_id_refs(
        [_ref("REQ_1", 1), _ref("NOSUCH", 5)], needs, fields={"src": CODE_URL}
    )
    assert [(ref.need_id, ref.path, ref.lineno) for ref in result.unknown] == [
        ("NOSUCH", "src/refs.cpp", 5)
    ]
    assert result.attached == {"src": 1}


def test_ids_are_matched_as_written() -> None:
    """``::`` and ``.`` are part of the id: nothing is split or normalised."""
    needs = _needs("A::B::C.d")
    result = attach_need_id_refs(
        [_ref("A::B::C.d", 2), _ref("A::B::C", 2)], needs, fields={"src": CODE_URL}
    )
    assert needs["A::B::C.d"]["code_url"] == [
        f"https://example.com/blob/{SHA}/src/refs.cpp#L2"
    ]
    assert [ref.need_id for ref in result.unknown] == ["A::B::C"]


def test_two_projects_naming_one_field_share_the_list() -> None:
    needs = _needs("REQ_1")
    attach_need_id_refs(
        [_ref("REQ_1", 4, project="one"), _ref("REQ_1", 2, project="two")],
        needs,
        fields={"one": CODE_URL, "two": CODE_URL},
    )
    assert needs["REQ_1"]["code_url"] == [
        f"https://example.com/blob/{SHA}/src/refs.cpp#L2",
        f"https://example.com/blob/{SHA}/src/refs.cpp#L4",
    ]


def test_projects_without_a_field_are_ignored() -> None:
    needs = _needs("REQ_1")
    result = attach_need_id_refs(
        [_ref("REQ_1", 4, project="off"), _ref("NOSUCH", 2, project="off")],
        needs,
        fields={"src": CODE_URL},
    )
    assert needs["REQ_1"]["code_url"] is None
    assert result.attached == {}
    assert result.unknown == []


def test_a_field_is_judged_on_the_type_of_the_need() -> None:
    """A field that is a list of strings on one need type and not on another is written
    on the first alone. What it held on the other stays, its references do not count as
    attached, the pair is reported once, and an unknown id still is (#2730)."""
    needs = {
        "REQ_1": {"type": "req", "docname": "index", "code_url": None},
        "SPEC_1": {"type": "spec", "docname": "index", "code_url": "by hand"},
        "SPEC_2": {"type": "spec", "docname": "index", "code_url": None},
        "SPEC_3": {"type": "spec", "docname": "index", "code_url": None},
    }
    result = attach_need_id_refs(
        [
            _ref("SPEC_1", 1),
            _ref("REQ_1", 2),
            _ref("SPEC_1", 3, project="two"),
            _ref("SPEC_2", 4),
            _ref("NOSUCH", 5),
        ],
        needs,
        fields={"src": CODE_URL, "two": CODE_URL},
        holds_urls=lambda need_type, _field: need_type == "req",
    )
    assert {need_id: need["code_url"] for need_id, need in needs.items()} == {
        "REQ_1": [f"https://example.com/blob/{SHA}/src/refs.cpp#L2"],
        "SPEC_1": "by hand",
        "SPEC_2": None,
        "SPEC_3": None,
    }
    assert result.attached == {"src": 1}
    assert result.not_lists == {("spec", "code_url")}
    assert [ref.need_id for ref in result.unknown] == ["NOSUCH"]


def test_a_field_is_judged_on_its_own_name() -> None:
    """Two fields of one need, one of them a list of strings: only that one is written."""
    needs = {
        "REQ_1": {"type": "req", "docname": "i", "code_url": None, "test_url": None}
    }
    result = attach_need_id_refs(
        [_ref("REQ_1", 1), _ref("REQ_1", 2, marker="@verifies")],
        needs,
        fields={"src": {**CODE_URL, "@verifies": "test_url"}},
        holds_urls=lambda _type, field: field == "test_url",
    )
    assert needs["REQ_1"]["code_url"] is None
    assert needs["REQ_1"]["test_url"] == [
        f"https://example.com/blob/{SHA}/src/refs.cpp#L2"
    ]
    assert result.attached == {"src": 1}
    assert result.not_lists == {("req", "code_url")}


def test_a_need_type_whose_needs_all_hold_a_value_is_reported() -> None:
    """The report is about the field, not about what the need holds: a type whose only
    referenced need has a value of its own lost its references too (#2730)."""
    needs = {"REQ_1": {"type": "req", "docname": "index", "code_url": "by hand"}}
    result = attach_need_id_refs(
        [_ref("REQ_1", 1)],
        needs,
        fields={"src": CODE_URL},
        holds_urls=lambda _type, _field: False,
    )
    assert needs["REQ_1"]["code_url"] == "by hand"
    assert result.attached == {}
    assert result.not_lists == {("req", "code_url")}


def test_two_fields_of_one_need_type_are_reported_each() -> None:
    """Two fields of one need type, neither a list of strings: both are reported."""
    needs = {
        "REQ_1": {"type": "req", "docname": "i", "code_url": None, "test_url": None}
    }
    result = attach_need_id_refs(
        [_ref("REQ_1", 1), _ref("REQ_1", 2, marker="@verifies")],
        needs,
        fields={"src": {**CODE_URL, "@verifies": "test_url"}},
        holds_urls=lambda _type, _field: False,
    )
    assert needs["REQ_1"]["code_url"] is None
    assert needs["REQ_1"]["test_url"] is None
    assert result.attached == {}
    assert result.not_lists == {("req", "code_url"), ("req", "test_url")}


def test_a_field_nothing_would_be_written_into_is_not_reported() -> None:
    """Nothing is reported as left out where nothing would have been written: a derived
    field (its own rule), and a reference with no URL at all."""
    needs = {"REQ_1": {"type": "req", "docname": "index", "code_url": None}}
    for ref, derived in [
        (_ref("REQ_1", 1), {"code_url"}),
        (_ref("REQ_1", 1, remote_url=None), set()),
    ]:
        result = attach_need_id_refs(
            [ref],
            needs,
            fields={"src": CODE_URL},
            derived=derived,
            holds_urls=lambda _type, _field: False,
        )
        assert needs["REQ_1"]["code_url"] is None
        assert result.attached == {}
        assert result.not_lists == set()


def test_local_url_is_relative_to_the_needs_document() -> None:
    """Without a remote URL the local one is used, relative to the document the need
    is in -- as ``local-url`` is relative to the document of the need it is on."""
    refs = [_ref("REQ_1", 3, remote_url=None, local_url="src/refs.cpp#L3")]
    for docname, expected in [
        ("index", "src/refs.cpp#L3"),
        ("sub/deep", "../src/refs.cpp#L3"),
    ]:
        needs = _needs("REQ_1", docname=docname)
        attach_need_id_refs(refs, needs, fields={"src": CODE_URL})
        assert needs["REQ_1"]["code_url"] == [expected]


@pytest.mark.parametrize(
    ("value", "url", "page"),
    [
        pytest.param(
            f"https://example.com/blob/{SHA}/src/refs.cpp#L3",
            f"https://example.com/blob/{SHA}/src/refs.cpp#L3",
            None,
            id="remote-url",
        ),
        pytest.param("../src/refs.cpp#L3", None, "../src/refs", id="local-value"),
        pytest.param("foo", None, None, id="text"),
        pytest.param("javascript:alert(1)", None, None, id="scheme-without-slashes"),
    ],
)
def test_reference_field_link_kinds(
    value: str, url: str | None, page: str | None
) -> None:
    """The field's string link: a ``scheme://`` URL links to itself, a local value to
    its source page, anything else matches neither and renders as text."""
    groups = re.search(REF_LINK_REGEX, value).groupdict()  # ty: ignore[possibly-missing-attribute]
    assert groups["codelinks_url"] == url
    assert groups["codelinks_page"] == page


def test_reference_remote_url_path_is_posix_for_windows_paths() -> None:
    """The references' remote URL goes through ``fill_remote_url``, as a created
    need's does: built from Windows paths, the URL path is still POSIX."""
    url = fill_remote_url(
        "https://github.com/o/r/blob/{commit}/{path}#L{line}",
        SHA,
        PureWindowsPath("src") / PureWindowsPath("deeper", "refs.cpp"),  # ty: ignore[invalid-argument-type]
        3,
    )
    assert url == f"https://github.com/o/r/blob/{SHA}/src/deeper/refs.cpp#L3"


def _attach(*refs: NeedIdRef) -> tuple[list[str] | None, dict[str, int]]:
    """What ``REQ_1`` gets from the projects ``all`` and ``all2``, of one root, ``lib``,
    a repository nested in theirs, and ``other``; and how many each project gave."""
    roots = {
        "all": "/fw",
        "all2": "/fw",
        "lib": "/fw/vendor/lib",
        "other": "/fw/vendor/other",
    }
    needs: dict[str, Any] = {"REQ_1": {"docname": "index", "code_url": None}}
    fields = dict.fromkeys(roots, CODE_URL)
    result = attach_need_id_refs(refs, needs, fields=fields, roots=roots)
    return needs["REQ_1"]["code_url"], result.attached


def _attached(*refs: NeedIdRef) -> list[str] | None:
    return _attach(*refs)[0]


_DEEP: dict[str, Any] = {"path": "vendor/lib/src/a.c", "project": "all"}
_OWN: dict[str, Any] = {"path": "src/a.c", "project": "lib"}


def test_one_file_under_two_roots_keeps_each_different_link() -> None:
    """A repository nested in another project's: the file is ``path`` joined to the
    project's root, so two projects trace one file under two roots (#2735). Each keeps
    its reference; a link that is the same text is written once, and a local one gives
    way to a remote one."""
    every = [
        _ref("REQ_1", 3, remote_url="https://all", **_DEEP),
        _ref("REQ_1", 3, remote_url="https://lib", **_OWN),
    ]
    assert _attached(*every) == _attached(*reversed(every))
    assert _attached(*every) == ["https://lib", "https://all"]
    assert _attached(
        _ref("REQ_1", 3, remote_url="https://one", **_DEEP),
        _ref("REQ_1", 3, remote_url="https://one", **_OWN),
    ) == ["https://one"]
    for remote, local in ((_DEEP, _OWN), (_OWN, _DEEP)):
        assert _attached(
            _ref("REQ_1", 3, remote_url="https://one", **remote),
            _ref("REQ_1", 3, remote_url=None, local_url="local", **local),
        ) == ["https://one"]
    assert _attached(
        _ref("REQ_1", 3, remote_url=None, local_url="all", **_DEEP),
        _ref("REQ_1", 3, remote_url=None, local_url="lib", **_OWN),
    ) == ["lib", "all"]


def test_a_reference_counts_as_attached_where_its_link_is_written() -> None:
    """Not where its local link gives way, nor where its link is written already."""
    remote = _ref("REQ_1", 3, remote_url="https://one", **_DEEP)
    local = _ref("REQ_1", 3, remote_url=None, local_url="local", **_OWN)
    assert _attach(remote, local) == (["https://one"], {"all": 1})
    equal = _ref("REQ_1", 3, remote_url="https://one", **_OWN)
    assert _attach(remote, equal) == (["https://one"], {"lib": 1})


@pytest.mark.parametrize("local", [False, True], ids=["two-remote", "remote-and-local"])
def test_a_field_that_is_no_list_is_reported_whatever_link_is_left_out(
    local: bool,
) -> None:
    """The report is about the field: it comes once for the two links of a file two
    projects trace, one of which would be left out for the other, and neither counts."""
    refs = [
        _ref("REQ_1", 3, remote_url="https://one", **_DEEP),
        _ref("REQ_1", 3, remote_url=None, local_url="local", **_OWN)
        if local
        else _ref("REQ_1", 3, remote_url="https://one", **_OWN),
    ]
    needs = {"REQ_1": {"type": "req", "docname": "index", "code_url": "by hand"}}
    result = attach_need_id_refs(
        refs,
        needs,
        fields=dict.fromkeys(("all", "lib"), CODE_URL),
        roots={"all": "/fw", "lib": "/fw/vendor/lib"},
        holds_urls=lambda _type, _field: False,
    )
    assert needs["REQ_1"]["code_url"] == "by hand"
    assert result.attached == {}
    assert result.not_lists == {("req", "code_url")}


def test_the_entry_kept_of_two_equal_ones_is_the_first_in_order() -> None:
    """``src/a.c`` of the inner project comes before ``src/b.c`` and ``vendor/lib/...``
    after it, so the one link both give is the first entry."""
    assert _attached(
        _ref("REQ_1", 3, remote_url="https://one", **_DEEP),
        _ref("REQ_1", 3, remote_url="https://one", **_OWN),
        _ref("REQ_1", 1, remote_url="https://b", path="src/b.c", project="all"),
    ) == ["https://one", "https://b"]


def test_two_projects_under_one_root_attach_a_reference_once() -> None:
    """The first by name of those that give it a remote link, else of those that give it
    a local one, whatever their patterns."""
    second = {**_DEEP, "project": "all2"}
    assert _attached(
        _ref("REQ_1", 3, remote_url="https://two", **second),
        _ref("REQ_1", 3, remote_url="https://all", **_DEEP),
    ) == ["https://all"]
    assert _attached(
        _ref("REQ_1", 3, remote_url="https://two", **second),
        _ref("REQ_1", 3, remote_url=None, local_url="local", **_DEEP),
    ) == ["https://two"]
    assert _attached(
        _ref("REQ_1", 3, remote_url=None, local_url="local", **second),
        _ref("REQ_1", 3, remote_url=None, **_DEEP),
    ) == ["local"]


def test_equal_links_of_two_places_are_two_entries() -> None:
    """The same text is one entry for one file and line only: a pattern without a
    ``{line}`` gives two lines one text, and two files with one relative path are two."""
    assert _attached(
        _ref("REQ_1", 3, remote_url="https://a", **_OWN),
        _ref("REQ_1", 5, remote_url="https://a", **_OWN),
        _ref("REQ_1", 3, remote_url="https://a", path="src/a.c", project="other"),
        _ref("REQ_1", 3, remote_url=None, local_url="b", path="src/b.c", project="lib"),
    ) == ["https://a", "https://a", "https://a", "b"]
