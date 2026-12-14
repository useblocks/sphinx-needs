"""The validation summary counts findings, in the log and in ``schema_violations.json``.

The summary is written twice: as a line of the build log and as ``validation_summary``
in the report. Both count the findings, so a need with two findings counts 2, as two
needs with one finding each do, and a finding holding nested findings (a network rule's,
one per linked need that fails it) counts 1 (#2671).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs_testkit import build_warnings

SUMMARY = re.compile(r"Schema validation completed with (\d+) warning\(s\)")

TYPES = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.spec]
title = "Specification"
prefix = "S_"
"""

# A total and a typed count, each failed by a requirement no specification satisfies:
# two findings on one need (the issue's project).
TWO_COUNTS = (
    TYPES
    + """
[needs.types.req.back_links.satisfies]
severity = "warning"
schema = { minItems = 1 }

[needs.types.req.back_links.satisfies.from.spec]
schema = { minItems = 1 }
"""
)

# A total alone: one finding on each requirement no specification satisfies.
ONE_COUNT = (
    TYPES
    + """
[needs.types.req.back_links.satisfies]
severity = "warning"
schema = { minItems = 1 }
"""
)

ONE_REQ = "Case\n====\n\n.. req:: A\n   :id: REQ_1\n"
TWO_REQS = ONE_REQ + "\n.. req:: B\n   :id: REQ_2\n"
SATISFIED = ONE_REQ + "\n.. spec:: S\n   :id: SPEC_1\n   :satisfies: REQ_1\n"


# A network rule: an implementation must link a specification whose status is "ok".
# One implementation linking two specifications, neither "ok", fails it once: one
# finding, which holds a nested finding for each specification.
NETWORK_CONF = """
needs_schema_definitions = {
    "schemas": [
        {
            "id": "impl-ok-spec",
            "select": {"properties": {"type": {"const": "impl"}}},
            "validate": {
                "network": {
                    "links": {
                        "contains": {
                            "local": {
                                "properties": {"status": {"const": "ok"}},
                                "required": ["status"],
                            }
                        },
                        "minContains": 1,
                    }
                }
            },
        }
    ]
}
"""

NETWORK = """\
Case
====

.. spec:: S1
   :id: SPEC_1
   :status: bad

.. spec:: S2
   :id: SPEC_2
   :status: bad

.. impl:: I
   :id: IMPL_1
   :links: SPEC_1, SPEC_2
"""


def _project(toml: str, index: str, conf: str = "") -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [
            (
                Path("conf.py"),
                'extensions = ["sphinx_needs"]\nneeds_from_toml = "ubproject.toml"\n'
                + conf,
            ),
            (Path("ubproject.toml"), toml),
            (Path("index.rst"), index),
        ],
    }


@pytest.mark.parametrize(
    ("test_app", "findings", "by_need", "needs", "nested"),
    [
        pytest.param(
            _project(TWO_COUNTS, ONE_REQ),
            2,
            {"REQ_1": 2},
            1,
            0,
            id="one-need-two-findings",
        ),
        pytest.param(
            _project(ONE_COUNT, TWO_REQS),
            2,
            {"REQ_1": 1, "REQ_2": 1},
            2,
            0,
            id="two-needs-one-finding-each",
        ),
        pytest.param(
            _project(TWO_COUNTS, SATISFIED),
            0,
            {},
            2,
            0,
            id="no-finding",
        ),
        pytest.param(
            _project("[needs]\n", NETWORK, NETWORK_CONF),
            1,
            {"IMPL_1": 1},
            3,
            2,
            id="one-finding-with-nested-findings",
        ),
    ],
    indirect=["test_app"],
)
def test_the_summary_counts_findings_in_the_log_and_the_report(
    test_app: Any,
    findings: int,
    by_need: dict[str, int],
    needs: int,
    nested: int,
) -> None:
    app = test_app
    app.build()
    assert len(build_warnings(app)) == findings

    logged = SUMMARY.findall(app._status.getvalue())
    assert logged == [str(findings)]

    report = json.loads(Path(app.outdir, "schema_violations.json").read_text("utf8"))
    reported = SUMMARY.findall(report["validation_summary"])
    assert reported == [str(findings)]
    # the findings are still filed by need, and every need is still counted as validated
    assert {
        need_id: len(entries)
        for need_id, entries in report["validation_warnings"].items()
    } == by_need
    assert report["validated_needs_count"] == needs
    # a finding's nested findings are part of it, not findings of their own
    assert (
        sum(
            len(entry["children"])
            for entries in report["validation_warnings"].values()
            for entry in entries
        )
        == nested
    )
