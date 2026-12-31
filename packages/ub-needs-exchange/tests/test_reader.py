"""``ub_needs_exchange``: what the conformance corpus cannot state.

Every rule of reading a needs exchange file (needs.json) is pinned by the corpus,
``tests/fixtures/needs_json_reading_conformance.toml``, which ``test_conformance.py`` runs
and ubCode vendors. A corpus case compares codes, paths and values; what it cannot
state is tested here: the messages (sphinx-needs prints them in its warnings), bytes that
are not UTF-8, files that cannot be read, a ``null`` default (TOML has no null), the
``apply_schema_defaults`` option, and which objects a record shares with the document.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

import ub_needs_exchange as nx
from ub_needs_exchange import need_id, reader


def envelope(
    needs: Any, *, version: str = "1.0", current: Any = "1.0", **version_keys: Any
) -> dict[str, Any]:
    """A one-version document."""
    return {
        "project": "source",
        "current_version": current,
        "versions": {version: {"needs": needs, **version_keys}},
    }


def record(need_id: str, **fields: Any) -> dict[str, Any]:
    return {"id": need_id, "type": "req", "title": f"title {need_id}", **fields}


def test_the_package_exports_the_reader():
    assert set(nx.__all__) == {*reader.__all__, *need_id.__all__, "__version__"}
    assert all(getattr(nx, name) is getattr(reader, name) for name in reader.__all__)
    assert all(getattr(nx, name) is getattr(need_id, name) for name in need_id.__all__)


# ------------------------------------------------------------------------------------
# the source: parse and load


def test_parse_reads_utf8_bytes():
    doc = nx.parse(json.dumps(envelope({"A": record("A", title="é")})).encode("utf-8"))
    assert doc.select_version(None).records()[0].fields["title"] == "é"


def test_parse_refuses_bytes_that_are_not_utf8():
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse(b"\xff\xfe{}")
    assert info.value.code == "invalid_json"
    assert info.value.message.startswith("not valid UTF-8: ")
    assert isinstance(info.value, Exception)


def test_invalid_json_names_the_decoder_error():
    try:
        json.loads("{ not json")
    except json.JSONDecodeError as err:
        expected = f"not valid JSON: {err}"
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse("{ not json")
    assert info.value.message == expected
    assert str(info.value) == expected


def test_the_top_level_message():
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse("[1, 2]")
    assert (info.value.code, info.value.message) == (
        "not_an_object",
        "the top level is not a JSON object",
    )


def test_load_reads_utf8(tmp_path: Path):
    path = tmp_path / "needs.json"
    path.write_text(
        json.dumps(envelope({"A": record("A", title="Grüße")}), ensure_ascii=False),
        encoding="utf-8",
    )
    doc = nx.load(str(path))
    assert doc.select_version(None).records()[0].fields["title"] == "Grüße"


def test_load_of_a_missing_file_is_invalid_json(tmp_path: Path):
    with pytest.raises(nx.ExchangeError) as info:
        nx.load(str(tmp_path / "absent.json"))
    assert info.value.code == "invalid_json"
    assert info.value.message.startswith("cannot be read: ")


def test_load_of_a_file_that_is_not_utf8_is_invalid_json(tmp_path: Path):
    path = tmp_path / "needs.json"
    path.write_bytes(b'{"current_version": "\xff"}')
    with pytest.raises(nx.ExchangeError) as info:
        nx.load(path)
    assert info.value.code == "invalid_json"
    assert info.value.message.startswith("not valid UTF-8: ")


def test_a_byte_order_mark_is_invalid_json(tmp_path: Path):
    text = "\ufeff" + json.dumps(envelope({"A": record("A")}))
    path = tmp_path / "needs.json"
    path.write_text(text, encoding="utf-8")
    for read in (
        lambda: nx.parse(text),
        lambda: nx.parse(text.encode("utf-8")),
        lambda: nx.load(path),
    ):
        with pytest.raises(nx.ExchangeError) as info:
            read()
        assert info.value.code == "invalid_json"


def test_utf16_bytes_are_invalid_json():
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse(json.dumps(envelope({"A": record("A")})).encode("utf-16"))
    assert info.value.code == "invalid_json"


#: A nesting no supported interpreter reads. How deep ``json.loads`` reads is a function
#: of the interpreter: its recursion limit (3.11), a fixed count of its own (3.12, 3.13),
#: or the size of the thread's stack (3.14 on: the most measured is about 65,000 levels, on
#: 3.15 with 8 MiB). This is more than ten times that. An interpreter that reads it turns the
#: tests red on purpose: size it again.
TOO_DEEP = 1_000_000


def nested(kind: str, depth: int) -> str:
    """The JSON text of ``depth`` arrays, or objects, one in the other."""
    if kind == "array":
        return "[" * depth + "]" * depth
    return '{"k":' * depth + "1" + "}" * depth


def text_of(value: str, *, format_version: str = "1") -> str:
    """A document whose need ``A`` has the JSON text ``value`` as its ``deep``: spelled,
    not dumped, as the encoder has limits of its own."""
    return (
        f'{{"format_version": {format_version}, "current_version": "1.0", "versions": '
        f'{{"1.0": {{"needs": {{"A": {{"id": "A", "deep": {value}}}}}}}}}}}'
    )


def refusal(read: Callable[[], object]) -> nx.ExchangeError:
    with pytest.raises(nx.ExchangeError) as info:
        read()
    return info.value


@pytest.mark.parametrize("kind", ["array", "object"])
def test_a_document_nested_too_deep_is_invalid_json(tmp_path: Path, kind: str):
    text = text_of(nested(kind, TOO_DEEP))
    path = tmp_path / "needs.json"
    path.write_text(text, encoding="utf-8")
    for read in (
        lambda: nx.parse(text),
        lambda: nx.parse(text.encode("utf-8")),
        lambda: nx.load(path),
    ):
        error = refusal(read)
        assert error.code == "invalid_json"
        assert error.message.startswith("nested too deep to read")


@pytest.fixture
def digit_limit() -> Iterator[int]:
    """The interpreter's default limit on the digits of an integer, whatever the
    environment set."""
    before = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(4300)
    try:
        yield 4300
    finally:
        sys.set_int_max_str_digits(before)


def test_an_integer_of_too_many_digits_is_invalid_json(
    tmp_path: Path, digit_limit: int
):
    path = tmp_path / "needs.json"
    for text in (
        text_of("9" * 5000),
        text_of("1", format_version="9" * 5000),
    ):
        path.write_text(text, encoding="utf-8")
        for read in (lambda text=text: nx.parse(text), lambda: nx.load(path)):
            error = refusal(read)
            assert error.code == "invalid_json"
            assert error.message.startswith("a number too long to read")
    # as many digits as the interpreter converts are read
    (read_record,) = nx.parse(text_of("9" * digit_limit)).select_version(None).records()
    assert read_record.fields["deep"] == 10**digit_limit - 1


@pytest.mark.parametrize("kind", ["array", "object"])
def test_a_document_nested_300_levels_deep_is_read(kind: str):
    """The reader sets no limit of its own. This is how THIS reader behaves, not a rule of
    the contract, which pins nothing for a document nested deeper than about 100 levels
    (section 2.4): 300 is read by every supported interpreter, under a test runner's own
    frames too."""
    expected: Any = [] if kind == "array" else {"k": 1}
    for _ in range(299):
        expected = [expected] if kind == "array" else {"k": expected}
    (read_record,) = nx.parse(text_of(nested(kind, 300))).select_version(None).records()
    assert read_record.fields == {"id": "A", "deep": expected}


@pytest.mark.parametrize("kind", ["array", "object"])
def test_the_reader_reads_as_deep_as_the_interpreter(kind: str):
    """The reader sets no limit of its own: the deepest document ``json.loads`` reads here,
    less a few levels for ``parse``'s own frame, is read. The interpreter is the measure,
    so the test needs no table of versions."""

    def reads(depth: int) -> bool:
        try:
            json.loads(text_of(nested(kind, depth)))
        except RecursionError:
            return False
        return True

    deepest, refused = 300, TOO_DEEP
    while refused - deepest > 1:
        middle = (deepest + refused) // 2
        if reads(middle):
            deepest = middle
        else:
            refused = middle
    nx.parse(text_of(nested(kind, deepest - 20)))


def test_a_refusal_for_the_interpreters_limits_does_not_quote_the_interpreter(
    digit_limit: int,
):
    """The interpreter's own text differs between versions and by stack depth: it is on
    the chained error, not in the message."""
    deep = refusal(lambda: nx.parse(text_of(nested("array", TOO_DEEP))))
    assert str(deep) == "nested too deep to read by this interpreter's JSON parser"
    assert deep.message == str(deep)
    assert isinstance(deep.__cause__, RecursionError)
    long = refusal(lambda: nx.parse(text_of("9" * (digit_limit + 1))))
    assert str(long) == "a number too long to read, or an invalid character escape"
    assert long.message == str(long)
    assert type(long.__cause__) is ValueError


#: The positions whose value a finding or a refusal shows: the text of a document with
#: ``value`` there.
SHOWN: dict[str, Callable[[str], str]] = {
    "id": lambda value: (
        '{"current_version": "1.0", "versions": {"1.0": {"needs": {"A": {"id": '
        + value
        + "}}}}}"
    ),
    "format_version": lambda value: text_of("1", format_version=value),
}
TOO_DEEP_TO_SHOW = "a value nested too deep to show"


def messages(position: str, kind: str, depth: int) -> tuple[str, str]:
    """The two messages a value nested ``depth`` deep may give: shown, and named."""
    if position == "id":  # shown as Python spells it
        opening, sentence = (
            "{'k': ",
            "the need keyed 'A' has the id {}; the key is its id",
        )
    else:  # shown as JSON spells it
        opening = '{"k": '
        sentence = "'format_version' is {}, not an integer of 1 or more"
    shown = (
        nested(kind, depth) if kind == "array" else opening * depth + "1" + "}" * depth
    )
    return sentence.format(shown), sentence.format(TOO_DEEP_TO_SHOW)


def found(document: nx.Document, position: str) -> list[tuple[str, str]]:
    """The code and message of each finding, or refusal, of the later calls."""
    if position == "format_version":
        error = refusal(lambda: document.select_version(None))
        return [(error.code, error.message)]
    version = document.select_version(None)
    assert version.diagnostics == ()
    return [
        (finding.code, finding.message)
        for with_defaults in (True, False)
        for record in version.records(apply_schema_defaults=with_defaults)
        for finding in record.diagnostics
    ]


def assert_documented(
    results: list[tuple[str, str]], position: str, kind: str, depth: int
) -> None:
    # ``records`` is called twice, with and without the defaults
    expected = ["id_mismatch"] * 2 if position == "id" else ["format_version_invalid"]
    assert [code for code, _ in results] == expected
    allowed = messages(position, kind, depth)
    # the start alone: a whole message is hundreds of kilobytes
    assert all(message in allowed for _, message in results), (
        f"a message is neither the value nor its name: {results[0][1][:200]}"
    )


@pytest.mark.parametrize("kind", ["array", "object"])
@pytest.mark.parametrize("position", list(SHOWN))
def test_a_value_read_but_too_deep_to_show_is_named(position: str, kind: str):
    """A value may be read and yet be nested too deep to be put into a message: from
    Python 3.14 on, showing a level takes more of the stack than reading it. The finding
    is made all the same, and names the value.

    An either-or on purpose, twice: whether a depth is read, and whether a value read can
    be shown, are functions of the interpreter and of the stack it is given, not of this
    reader. What holds on every one is that nothing but ``ExchangeError`` is raised, by
    ``parse`` or by a later call, and that the finding is the position's own."""
    # a value every interpreter reads and shows, so that the rest is about depth alone
    document = nx.parse(SHOWN[position](nested(kind, 300)))
    assert found(document, position)[0][1] == messages(position, kind, 300)[0]
    for depth in (20_000, 27_000, 32_000, 36_000, 40_000, 45_000, 50_000, 55_000):
        try:
            document = nx.parse(SHOWN[position](nested(kind, depth)))
        except nx.ExchangeError as error:
            assert error.code == "invalid_json"
            assert error.message.startswith("nested too deep to read")
            continue
        assert_documented(found(document, position), position, kind, depth)


@pytest.mark.parametrize("kind", ["array", "object"])
@pytest.mark.parametrize("position", list(SHOWN))
def test_a_value_is_named_where_the_caller_left_no_room_to_show_it(
    position: str, kind: str
):
    """The same where the caller's own frames leave less room than ``parse`` had: on
    Python 3.11 they count against the depth that is read, and shown. The document is the
    deepest ``parse`` reads, up to 2,000 levels, which an interpreter that does not count
    the caller's frames reads and shows; the later calls are made 50 frames deeper."""

    def read(depth: int) -> nx.Document | None:
        try:
            return nx.parse(SHOWN[position](nested(kind, depth)))
        except nx.ExchangeError:
            return None

    def deeper(frames: int, call: Callable[[], Any]) -> Any:
        return call() if frames == 0 else deeper(frames - 1, call)

    deepest, refused = 300, 2_001
    while refused - deepest > 1:
        middle = (deepest + refused) // 2
        if read(middle) is None:
            refused = middle
        else:
            deepest = middle
    document = read(deepest)
    assert document is not None
    results = deeper(50, lambda: found(document, position))
    assert_documented(results, position, kind, deepest)


def test_a_duplicated_key_keeps_its_last_value():
    """At the top level and in ``versions`` too, not only in a record (the corpus's case)."""
    text = (
        '{"current_version": "2.0", "versions": {"1.0": {"needs": {"A": {}}}, '
        '"1.0": {"needs": {"B": {}}}}, "current_version": "1.0"}'
    )
    version = nx.parse(text).select_version(None)
    assert version.name == "1.0"
    assert [r.key for r in version.records()] == ["B"]


# ------------------------------------------------------------------------------------
# the messages of a refusal


@pytest.mark.parametrize(
    ("data", "requested", "code", "message"),
    [
        pytest.param(
            {"current_version": "1.0"},
            None,
            "versions_missing",
            "'versions' is missing or not an object",
            id="versions_missing",
        ),
        pytest.param(
            {"versions": {"1.0": {"needs": {}}}},
            None,
            "current_version_missing",
            "no version is requested and 'current_version' is missing, empty or not a string",
            id="current_version_missing",
        ),
        pytest.param(
            {"current_version": "3.0", "versions": {"1.0": {"needs": {}}}},
            None,
            "version_not_found",
            "Version '3.0' not found in the file: ['1.0']",
            id="current_not_found",
        ),
        pytest.param(
            {"current_version": "1.0", "versions": {"1.0": {"needs": {}}}},
            "9.9",
            "version_not_found",
            "Version '9.9' not found in the file: ['1.0']",
            id="requested_not_found",
        ),
        pytest.param(
            {"current_version": "1.0", "versions": {"1.0": "x"}},
            None,
            "needs_missing",
            "Version 1.0 has no 'needs' object",
            id="needs_missing",
        ),
    ],
)
def test_select_version_refuses(data, requested, code, message):
    doc = nx.parse(json.dumps(data))
    with pytest.raises(nx.ExchangeError) as info:
        doc.select_version(requested)
    assert (info.value.code, info.value.message) == (code, message)


@pytest.mark.parametrize(
    ("stated", "shown"),
    [
        pytest.param("1", '"1"', id="string"),
        pytest.param("2.0", '"2.0"', id="dotted-string"),
        pytest.param("2a", '"2a"', id="pre-release-without-number"),
        pytest.param("2a0", '"2a0"', id="pre-release-zero"),
        pytest.param("2a01", '"2a01"', id="pre-release-number-leading-zero"),
        pytest.param("2b", '"2b"', id="beta-without-number"),
        pytest.param("2c1", '"2c1"', id="unknown-pre-release-segment"),
        pytest.param("2A1", '"2A1"', id="upper-case-segment"),
        pytest.param("02a1", '"02a1"', id="pre-release-leading-zero"),
        pytest.param("2a1 ", '"2a1 "', id="pre-release-trailing-space"),
        pytest.param("v2", '"v2"', id="prefixed"),
        pytest.param("\uff12a1", '"\uff12a1"', id="non-ascii-digit"),
        pytest.param("2a1\uff10", '"2a1\uff10"', id="non-ascii-pre-release-number"),
        pytest.param("\u00e9", '"\u00e9"', id="non-ascii-letter-as-written"),
        pytest.param("2a1\ud800", '"2a1\\ud800"', id="lone-surrogate-escaped"),
        pytest.param(0, "0", id="zero"),
        pytest.param(-2, "-2", id="negative"),
        pytest.param(1.0, "1.0", id="float"),
        pytest.param(2.0, "2.0", id="float-above-1"),
        pytest.param(True, "true", id="bool"),
        pytest.param(None, "null", id="null"),
    ],
)
def test_a_format_version_that_is_not_a_positive_integer_refuses_the_file(
    stated, shown
):
    data = {"format_version": stated, **envelope({"A": record("A")})}
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse(json.dumps(data)).select_version(None)
    assert (info.value.code, info.value.message) == (
        "format_version_invalid",
        f"'format_version' is {shown}, not an integer of 1 or more",
    )


@pytest.mark.parametrize(
    ("stated", "shown"),
    [
        pytest.param(2, "2", id="later"),
        pytest.param("2a1", '"2a1"', id="alpha"),
        pytest.param("2b1", '"2b1"', id="beta"),
        pytest.param("10rc2", '"10rc2"', id="release-candidate"),
        pytest.param("1a1", '"1a1"', id="pre-release-of-1"),
        pytest.param(10, "10", id="two-digits"),
    ],
)
def test_a_later_format_version_refuses_the_file(stated, shown):
    data = {"format_version": stated, **envelope({"A": record("A")})}
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse(json.dumps(data)).select_version(None)
    assert (info.value.code, info.value.message) == (
        "format_version_unsupported",
        f"the file is of format version {shown}; this reader reads format version 1 "
        "only",
    )


# ------------------------------------------------------------------------------------
# the messages of a finding


def test_a_record_that_is_not_an_object_is_skipped():
    version = nx.parse(
        json.dumps(envelope({"STR_001": "just a string", "A": record("A")}))
    ).select_version(None)
    assert [r.key for r in version.records()] == ["A"]
    assert version.diagnostics == (
        nx.Diagnostic(
            code="record_not_object",
            path="versions.1.0.needs.STR_001",
            message="the need 'STR_001' is not an object; it is skipped",
        ),
    )


@pytest.mark.parametrize(
    ("given", "message"),
    [
        pytest.param(
            "OTHER",
            "the need keyed 'A' has the id 'OTHER'; the key is its id",
            id="other_string",
        ),
        pytest.param(
            5, "the need keyed 'A' has the id 5; the key is its id", id="number"
        ),
        pytest.param(
            None, "the need keyed 'A' has the id None; the key is its id", id="null"
        ),
    ],
)
def test_the_key_is_the_id(given, message):
    fields = {"type": "req", "title": "t", "id": given}
    (rec,) = (
        nx.parse(json.dumps(envelope({"A": fields}))).select_version(None).records()
    )
    assert (rec.key, rec.fields["id"]) == ("A", "A")
    assert rec.diagnostics == (
        nx.Diagnostic(
            code="id_mismatch", path="versions.1.0.needs.A.id", message=message
        ),
    )


@pytest.mark.parametrize(
    "key", ["nc::REQ_1", "a::::b", "nc::", "std::vector<int>::size"]
)
def test_an_id_holding_the_separator_is_read_as_written(key):
    """The reader splits no id (contract section 14.9): an id holding ``::`` -- one that
    splits cleanly, and three that do not -- is the record's key and ``id`` as written,
    with no finding. The reading corpus holds no such id."""
    (rec,) = (
        nx.parse(json.dumps(envelope({key: record(key)})))
        .select_version(None)
        .records()
    )
    assert (rec.key, rec.fields["id"], rec.diagnostics) == (key, key, ())


def test_defaults_removed_without_a_schema():
    version = nx.parse(
        json.dumps(envelope({"A": record("A")}, needs_defaults_removed=True))
    ).select_version(None)
    assert len(version.records()) == 1
    assert version.diagnostics == (
        nx.Diagnostic(
            code="defaults_removed_without_schema",
            path="versions.1.0.needs_defaults_removed",
            message=(
                "Version 1.0 was written without its default values "
                "('needs_defaults_removed') and has no 'needs_schema' to restore them "
                "from; the reading project's defaults are used"
            ),
        ),
    )


# ------------------------------------------------------------------------------------
# records: what the API offers beyond the corpus

SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "status": {"type": ["string", "null"], "default": None},
        "priority": {"type": ["string", "null"], "default": "medium"},
        "tags": {"type": "array", "default": []},
    },
}


def test_map_legacy_keys_in_place():
    """A record with no ``content`` key has its ``description`` renamed to it, in
    place (contract section 6.3)."""
    fields = {"id": "A", "description": "legacy"}
    nx.map_legacy_keys(fields)
    assert fields == {"id": "A", "content": "legacy"}


#: every falsy JSON value a ``content`` can hold; ``null`` is the one the corpus cannot
#: state, as TOML has no null
FALSY_CONTENTS = ["", None, 0, False, [], {}]


@pytest.mark.parametrize("content", FALSY_CONTENTS, ids=repr)
def test_map_legacy_keys_keeps_a_description_beside_any_content(content: Any):
    """A record with a ``content`` key -- whatever its value, a falsy one too -- was not
    written before 4.0, so its ``description`` is a key of its own (contract section
    6.3)."""
    fields = {"content": content, "description": "a field"}
    nx.map_legacy_keys(fields)
    assert fields == {"content": content, "description": "a field"}


@pytest.mark.parametrize("content", FALSY_CONTENTS, ids=repr)
def test_a_record_with_a_falsy_content_keeps_its_description(content: Any):
    (rec,) = (
        nx.parse(
            json.dumps(
                envelope({"A": record("A", content=content, description="a field")})
            )
        )
        .select_version(None)
        .records()
    )
    assert (rec.fields["content"], rec.fields["description"]) == (content, "a field")


def test_a_null_default_is_merged():
    (rec,) = (
        nx.parse(json.dumps(envelope({"A": record("A")}, needs_schema=SCHEMA)))
        .select_version(None)
        .records()
    )
    assert "status" in rec.fields
    assert rec.fields["status"] is None


def test_schema_defaults_can_be_left_out():
    version = nx.parse(
        json.dumps(envelope({"A": record("A")}, needs_schema=SCHEMA))
    ).select_version(None)
    assert "priority" not in version.records(apply_schema_defaults=False)[0].fields
    assert version.records()[0].fields["priority"] == "medium"


def test_without_the_defaults_a_content_default_still_keeps_the_description():
    """A 4.0+ writer that removed defaults left an empty ``content`` to the schema's
    ``content`` default: read without the defaults merged, the record has no
    ``content`` key, and its ``description`` is still a key of its own -- the mapping
    reads it as the merge would (contract section 6.3). A file whose schema gives
    ``content`` no default is mapped as with the merge."""
    schema = {"properties": {"content": {"type": "string", "default": ""}}}
    modern = nx.parse(
        json.dumps(
            envelope(
                {"A": record("A", description="own text")},
                creator={"program": "sphinx_needs", "version": "9.2.0"},
                needs_defaults_removed=True,
                needs_schema=schema,
            )
        )
    ).select_version(None)
    (bare,) = modern.records(apply_schema_defaults=False)
    assert bare.fields["description"] == "own text"
    assert "content" not in bare.fields
    # a 3.x remove-defaults file: its schema has a ``description`` default, and none
    # for ``content``
    three_x = {"properties": {"description": {"type": "string", "default": ""}}}
    legacy = nx.parse(
        json.dumps(
            envelope(
                {"A": record("A", description="TEST IMPORT DESCRIPTION")},
                needs_defaults_removed=True,
                needs_schema=three_x,
            )
        )
    ).select_version(None)
    (old,) = legacy.records(apply_schema_defaults=False)
    assert old.fields["content"] == "TEST IMPORT DESCRIPTION"
    assert "description" not in old.fields


def test_a_summary_marker_is_passed_through():
    """A link type's ``"summary": true`` (the contract's section 7.1) decides nothing
    here: it is in the version as the file has it, and the defaults are read beside it."""
    schema = {
        "properties": {
            "chain": {"type": "array", "default": [], "summary": True},
            "chain_back": {"type": "array", "default": [], "summary": True},
        }
    }
    version = nx.parse(
        json.dumps(envelope({"A": record("A")}, needs_schema=schema))
    ).select_version(None)
    assert version.data["needs_schema"]["properties"]["chain"]["summary"] is True
    assert version.schema_defaults() == {"chain": [], "chain_back": []}
    assert version.records()[0].fields["chain"] == []


def test_records_do_not_alter_the_document():
    doc = nx.parse(json.dumps(envelope({"A": {"description": "x"}})))
    doc.select_version(None).records()[0].fields["title"] = "changed"
    assert doc.data["versions"]["1.0"]["needs"]["A"] == {"description": "x"}


def test_a_default_is_one_object_in_every_record():
    """The values are shared, not copied (the contract's section 6.6): a reader replaces a
    value rather than changing it in place."""
    doc = nx.parse(
        json.dumps(envelope({"A": record("A"), "B": record("B")}, needs_schema=SCHEMA))
    )
    a, b = doc.select_version(None).records()
    schema_tags = doc.data["versions"]["1.0"]["needs_schema"]["properties"]["tags"]
    assert a.fields["tags"] is b.fields["tags"] is schema_tags["default"]


# ------------------------------------------------------------------------------------
# the draft "2a2", on opt-in (design/v2a2-draft.md; its corpus is
# tests/fixtures/needs_json_2a2_draft_conformance.toml)


def draft(needs: Any, **envelope_keys: Any) -> dict[str, Any]:
    """A "2a2" document."""
    return {
        "format_version": "2a2",
        "project": {"name": "up", "version": "1.0"},
        "creator": {"program": "sphinx_needs", "version": "9.3.0"},
        "needs": needs,
        **envelope_keys,
    }


def read_draft(data: dict[str, Any], requested: str | None = None) -> nx.Version:
    return nx.parse(json.dumps(data)).select_version(requested, drafts=("2a2",))


def test_without_the_opt_in_a_draft_is_refused_exactly_as_before():
    """The same code and the same message as a reader with no drafts at all."""
    doc = nx.parse(json.dumps(draft([{"id": "A", "type": "req"}])))
    with pytest.raises(nx.ExchangeError) as info:
        doc.select_version(None)
    assert (info.value.code, info.value.message) == (
        "format_version_unsupported",
        'the file is of format version "2a2"; this reader reads format version 1 only',
    )


@pytest.mark.parametrize(
    "drafts",
    [
        pytest.param((), id="without"),
        pytest.param(("2a2",), id="on-opt-in"),
        pytest.param(("2a1",), id="the-retired-name"),
        pytest.param(("2a1", "2a2"), id="the-retired-name-beside-2a2"),
    ],
)
def test_a_2a1_file_is_refused_exactly_as_without_the_opt_in(drafts):
    """The draft "2a2" replaces "2a1": a "2a1" file is refused with the shared
    contract's code and message, whether "2a2" is asked for or not -- and whether
    the retired name "2a1" is passed or not, which is ignored (sphinx-needs 9.3.0
    passes it): an ``ExchangeError``, never a ``ValueError``, and never read."""
    data = {**draft([{"id": "A", "type": "req"}]), "format_version": "2a1"}
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse(json.dumps(data)).select_version(None, drafts=drafts)
    assert (info.value.code, info.value.message) == (
        "format_version_unsupported",
        'the file is of format version "2a1"; this reader reads format version 1 only',
    )


@pytest.mark.parametrize(
    "drafts",
    [
        pytest.param(("2a2",), id="tuple"),
        pytest.param(["2a2"], id="list"),
        pytest.param(frozenset({"2a2"}), id="frozenset"),
    ],
)
def test_drafts_is_any_collection(drafts):
    doc = nx.parse(json.dumps(draft([{"id": "A", "type": "req"}])))
    assert [r.key for r in doc.select_version(None, drafts=drafts).records()] == ["A"]


@pytest.mark.parametrize("stated", [[], {}], ids=["array", "object"])
def test_an_unhashable_format_version_is_invalid_whatever_the_drafts(stated):
    """A ``format_version`` that is neither a number nor a string is
    ``format_version_invalid`` under a hashing ``drafts`` too, never a ``TypeError``."""
    data = {"format_version": stated, **envelope({"A": record("A")})}
    with pytest.raises(nx.ExchangeError) as info:
        nx.parse(json.dumps(data)).select_version(None, drafts=frozenset({"2a2"}))
    assert info.value.code == "format_version_invalid"


@pytest.mark.parametrize(
    ("drafts", "named"),
    [
        pytest.param(("2b1",), "['2b1']", id="another-pre-release"),
        pytest.param(("2a9",), "['2a9']", id="a-later-alpha"),
        pytest.param(("2a2", "2"), "['2']", id="a-later-format"),
        pytest.param(("2a1", "2a9"), "['2a9']", id="beside-the-retired-name"),
        pytest.param("2a1", "['1', '2', 'a']", id="a-string-is-its-characters"),
    ],
)
def test_an_unknown_draft_is_a_programming_error(drafts, named):
    """Not a finding about a file: refused before the file is looked at, a format-1
    file included. The message names only the unknown names: the retired "2a1" is
    not among them."""
    doc = nx.parse(json.dumps(envelope({"A": record("A")})))
    with pytest.raises(ValueError, match="unknown drafts") as info:
        doc.select_version(None, drafts=drafts)
    assert str(info.value) == f"unknown drafts {named}: this reader knows ['2a2']"


@pytest.mark.parametrize(
    "drafts",
    [
        pytest.param(("2a1",), id="alone"),
        pytest.param(["2a1"], id="a-list"),
        pytest.param(frozenset({"2a1"}), id="a-frozenset"),
        pytest.param(("2a1", "2a2"), id="beside-2a2"),
    ],
)
def test_the_retired_draft_name_is_accepted_and_ignored_for_a_format_1_file(drafts):
    """sphinx-needs 9.3.0 passes ``drafts=("2a1",)`` on every ``needimport`` and
    ``needs_external_needs`` source: the retired name is accepted and ignored, so a
    format-1 file is read exactly as without it (1.3.0 raised ``ValueError``)."""
    data = envelope({"A": record("A")})
    with_name = nx.parse(json.dumps(data)).select_version(None, drafts=drafts)
    without = nx.parse(json.dumps(data)).select_version(None)
    assert with_name == without
    assert [r.key for r in with_name.records()] == ["A"]


def test_the_retired_draft_name_beside_2a2_reads_a_2a2_file():
    """The retired name changes nothing the draft it names beside it selects."""
    doc = nx.parse(json.dumps(draft([{"id": "A", "type": "req"}])))
    with_name = doc.select_version(None, drafts=("2a1", "2a2"))
    assert with_name == doc.select_version(None, drafts=("2a2",))
    assert [r.key for r in with_name.records()] == ["A"]


def test_the_retired_draft_name_alone_does_not_read_a_2a2_file():
    """Ignored means ignored: "2a1" is not an alias of "2a2", whose file is refused as
    without the opt-in."""
    doc = nx.parse(json.dumps(draft([{"id": "A", "type": "req"}])))
    with pytest.raises(nx.ExchangeError) as info:
        doc.select_version(None, drafts=("2a1",))
    assert (info.value.code, info.value.message) == (
        "format_version_unsupported",
        'the file is of format version "2a2"; this reader reads format version 1 only',
    )


@pytest.mark.parametrize(
    ("data", "requested", "code", "message"),
    [
        pytest.param(
            draft([], versions={}),
            None,
            "draft_has_versions",
            "the file is of format version \"2a2\", which has no 'versions'; a file "
            "that has one is not read",
            id="versions",
        ),
        pytest.param(
            draft([], current_version="1.0"),
            None,
            "draft_has_versions",
            "the file is of format version \"2a2\", which has no 'current_version'; a "
            "file that has one is not read",
            id="current_version",
        ),
        pytest.param(
            draft([]),
            "2.0",
            "version_not_found",
            "Version '2.0' not found in the file: ['1.0']",
            id="version_not_found",
        ),
        pytest.param(
            {**draft([]), "project": {"name": "up"}},
            "1.0",
            "version_not_found",
            "Version '1.0' not found in the file: []",
            id="no_project_version",
        ),
        pytest.param(
            draft({}),
            None,
            "needs_missing",
            "'needs' is missing or not an array",
            id="needs_missing",
        ),
    ],
)
def test_a_draft_is_refused(data, requested, code, message):
    with pytest.raises(nx.ExchangeError) as info:
        read_draft(data, requested)
    assert (info.value.code, info.value.message) == (code, message)


def test_a_draft_version_is_marked_as_one():
    version = read_draft(draft([]))
    assert (version.name, version.format_version) == ("1.0", "2a2")
    assert version.data["project"] == {"name": "up", "version": "1.0"}
    plain = nx.parse(json.dumps(envelope({}))).select_version(None)
    assert plain.format_version == nx.FORMAT_VERSION == 1


def test_a_format_1_record_has_no_source():
    (only,) = (
        nx.parse(json.dumps(envelope({"A": record("A")})))
        .select_version(None, drafts=("2a2",))
        .records()
    )
    assert only.source == ()
    assert nx.Record("A", {}).source == ()


def test_a_format_1_record_is_not_marked_as_rendered():
    """Nothing is derived from a format-1 record: neither a ``rendered`` key, nor the
    ``template`` and ``jinja_content`` that say so there."""
    (only,) = (
        nx.parse(
            json.dumps(
                envelope(
                    {"A": record("A", rendered=True, template="t", jinja_content=True)}
                )
            )
        )
        .select_version(None, drafts=("2a2",))
        .records()
    )
    assert only.fields["rendered"] is True
    assert only.content_rendered is False


def test_the_mark_of_a_rendered_content_is_the_last_field_of_a_record():
    """Appended last, with a default: a record built by position keeps its meaning."""
    assert [f.name for f in dataclasses.fields(nx.Record)] == [
        "key",
        "fields",
        "diagnostics",
        "source",
        "content_rendered",
    ]
    assert nx.Record("A", {}, (), ()).content_rendered is False


def test_a_draft_has_no_schema_defaults():
    """A draft carries no schema: a ``needs_schema`` key in its envelope is ignored, and
    ``apply_schema_defaults`` changes nothing."""
    schema = {"properties": {"status": {"default": "open"}}}
    version = read_draft(draft([{"id": "A", "type": "req"}], needs_schema=schema))
    assert version.schema_defaults() == {}
    assert version.records() == version.records(apply_schema_defaults=False)
    assert "status" not in version.records()[0].fields


def test_a_null_value_of_a_draft_is_read():
    """A field written as ``null`` is read as ``None`` (TOML has no null)."""
    version = read_draft(draft([{"id": "A", "type": "req", "fields": {"asil": None}}]))
    assert version.records()[0].fields["asil"] is None


def test_hops_are_the_document_s_own_objects():
    """A hop is not copied (the draft contract's section 4): the record's source holds
    the document's objects, less the invalid ones."""
    hops = [{"kind": "page", "document": "index"}, {"kind": 1}, {"kind": "file"}]
    data = draft([{"id": "A", "type": "req", "source": hops}])
    doc = nx.parse(json.dumps(data))
    (only,) = doc.select_version(None, drafts=("2a2",)).records()
    own = doc.data["needs"][0]["source"]
    assert len(only.source) == 2
    assert only.source[0] is own[0]
    assert only.source[1] is own[2]


def test_a_draft_s_records_do_not_alter_the_document():
    data = draft(
        [
            {
                "id": "A",
                "type": "req",
                "fields": {"title": "t"},
                "links": {"l": ["B"]},
                "parts": [{"id": "p", "text": "t"}],
            }
        ]
    )
    doc = nx.parse(json.dumps(data))
    (only,) = doc.select_version(None, drafts=("2a2",)).records()
    only.fields["title"] = "changed"
    only.fields["l"].append("C")
    only.fields["parts"]["p"]["content"] = "changed"
    only.fields["parts"]["q"] = {"id": "q", "content": "added"}
    assert doc.data["needs"][0]["fields"] == {"title": "t"}
    assert doc.data["needs"][0]["links"] == {"l": ["B"]}
    assert doc.data["needs"][0]["parts"] == [{"id": "p", "text": "t"}]


def test_the_draft_findings_messages():
    data = draft(
        [
            {"id": "A", "type": "req", "source": [{"kind": "page", "document": 1}]},
            {"id": "A", "type": "req"},
        ]
    )
    version = read_draft(data)
    assert [(d.code, d.message) for d in version.diagnostics] == [
        (
            "duplicate_id",
            "the need at index 1 has the id 'A' of the need at index 0; the first is "
            "read, this one skipped",
        )
    ]
    assert [(d.code, d.message) for d in version.records()[0].diagnostics] == [
        (
            "hop_invalid",
            "the hop at index 0 has a 'document' that is not a string; it is not read",
        )
    ]


def test_the_draft_parts_findings_messages():
    data = draft(
        [
            {"id": "A", "type": "req", "parts": {"p": "t"}},
            {
                "id": "B",
                "type": "req",
                "parts": [
                    {"id": "p", "text": "t"},
                    {"id": "q", "text": 1},
                    {"id": "p", "text": "u"},
                ],
            },
        ]
    )
    first, second = read_draft(data).records()
    assert [(d.code, d.message) for d in first.diagnostics] == [
        ("parts_not_a_list", "'parts' is not an array; the need's parts are not read")
    ]
    assert [(d.code, d.message) for d in second.diagnostics] == [
        (
            "part_invalid",
            "the part at index 1 is not an object of a string 'id' and a string "
            "'text'; it is not read",
        ),
        (
            "duplicate_part_id",
            "the part at index 2 has the id 'p' of the part at index 0; the first is "
            "read, this one skipped",
        ),
    ]


def test_the_parts_are_projected_in_the_section_s_order():
    """The projected ``parts`` keep the section's order, never sorted: pinned here as
    well as by the corpus's ``part_order``, with no runner in between."""
    data = draft(
        [
            {
                "id": "A",
                "type": "req",
                "parts": [
                    {"id": "zeta", "text": "last id first"},
                    {"id": "alpha", "text": "first id second"},
                    {"id": "mid", "text": "middle"},
                ],
            }
        ]
    )
    (only,) = read_draft(data).records()
    assert list(only.fields["parts"]) == ["zeta", "alpha", "mid"]


def test_part_ids_are_compared_as_written():
    """Two ids are one id only when they are the same string: no case folding, no
    trimming at either end, so ``P``, ``p``, `` a``, ``a`` and ``a `` are five parts,
    in the file's order, with no finding."""
    data = draft(
        [
            {
                "id": "A",
                "type": "req",
                "parts": [
                    {"id": "P", "text": "upper"},
                    {"id": "p", "text": "lower"},
                    {"id": " a", "text": "spaced"},
                    {"id": "a", "text": "plain"},
                    {"id": "a ", "text": "trailing"},
                ],
            }
        ]
    )
    (only,) = read_draft(data).records()
    assert list(only.fields["parts"]) == ["P", "p", " a", "a", "a "]
    assert only.diagnostics == ()


def test_a_null_parts_is_not_an_array():
    """``"parts": null`` is not an array, as any other value that is not one: one
    ``parts_not_a_list`` finding, and no ``parts``."""
    (only,) = read_draft(draft([{"id": "A", "type": "req", "parts": None}])).records()
    assert [(d.code, d.path) for d in only.diagnostics] == [
        ("parts_not_a_list", "needs.0.parts")
    ]
    assert "parts" not in only.fields


LINKS = [
    {"id": "B"},
    {"id": "B", "part": "p1"},
    {"id": "B", "condition": "status == 'open'"},
    {"id": "B", "part": "p1", "condition": "c"},
    {"id": "B", "condition": "tags[0] == 'x'"},
    {"id": "B", "part": "p", "condition": "a[b[0]] == 1"},
    {"id": "B", "condition": "x == a[0]"},
    {"id": "B", "part": "p", "condition": "status in ['open']"},
    {"id": "B", "condition": "[1] == y"},
    {"id": "B", "part": "p", "condition": "[x] == a[0]"},
    # the empty part, which names no part a need can have: spelled ``B.``, a dead link
    {"id": "B", "part": ""},
    {"id": "B", "part": "", "condition": "c"},
]


@pytest.mark.parametrize("link", LINKS, ids=[json.dumps(link) for link in LINKS])
def test_a_link_object_is_spelled_as_sphinx_needs_writes_it(link):
    """A link object reads as the string sphinx-needs' format-1 writer writes for the
    same link (``NeedLink.to_link_string``). Run where sphinx-needs is installed (the
    workspace); CI's toolchain-free job skips it, and the package itself never imports
    it."""
    need_item = pytest.importorskip("sphinx_needs.need_item")
    version = read_draft(draft([{"id": "A", "type": "req", "links": {"l": [link]}}]))
    (spelled,) = version.records()[0].fields["l"]
    assert spelled == need_item.NeedLink(**link).to_link_string()


def test_an_empty_condition_is_spelled_as_no_condition():
    """An empty condition is spelled ``B[]``, as sphinx-needs' writer spells it, which
    sphinx-needs reads as no condition: the one condition that does not read back as
    itself, by design (``design/v2a2-draft.md`` §5.1)."""
    version = read_draft(
        draft(
            [{"id": "A", "type": "req", "links": {"l": [{"id": "B", "condition": ""}]}}]
        )
    )
    (spelled,) = version.records()[0].fields["l"]
    assert spelled == "B[]"
    need_item = pytest.importorskip("sphinx_needs.need_item")
    assert need_item.NeedLink.from_string(spelled) == need_item.NeedLink(id="B")


@pytest.mark.parametrize("link", LINKS, ids=[json.dumps(link) for link in LINKS])
def test_a_link_object_reads_back_as_the_same_link(link):
    """The round trip the projection exists for: sphinx-needs reads the spelled link
    back as the link the object states."""
    need_item = pytest.importorskip("sphinx_needs.need_item")
    version = read_draft(draft([{"id": "A", "type": "req", "links": {"l": [link]}}]))
    (spelled,) = version.records()[0].fields["l"]
    parsed = need_item.NeedLink.from_string(spelled)
    assert (parsed.id, parsed.part, parsed.condition) == (
        link["id"],
        link.get("part"),
        link.get("condition"),
    )
