import json
from pathlib import Path

import pytest

from wdmwg import agents, sources
from wdmwg.scrub import scrub_issues

DATA = Path(__file__).resolve().parent.parent / "data" / "sample_october.json"


def test_sample_loads():
    d = sources.from_file(str(DATA))
    assert len(d["issues"]) == 30
    assert d["period"]["goal"]


def test_people_become_codes_everywhere():
    d = sources.from_file(str(DATA))
    cleaned, s = scrub_issues(d["issues"])
    text = json.dumps(cleaned)
    assert "t1-m0" not in text.lower()
    assert "@example.com" not in text
    assert "Dana" not in text
    assert "[email removed]" in text and "[name removed]" in text
    assert all(code.startswith("member-") for code in s.codes.values())


def test_same_person_same_code():
    issues = [
        {"number": 1, "title": "a", "assignees": [{"login": "Ann"}], "comments": [{"author": {"login": "ann"}, "body": "thanks @ann"}]},
        {"number": 2, "title": "b", "assignees": [{"login": "ann"}]},
    ]
    cleaned, s = scrub_issues(issues)
    assert len(s.codes) == 1
    assert cleaned[0]["assignees"] == cleaned[1]["assignees"] == ["member-1"]
    assert "member-1" in cleaned[0]["comments"][0]


def test_dry_run_payload_has_no_logins():
    payload, codes = agents.blind_input(sources.from_file(str(DATA)))
    assert len(payload["tickets"]) == 30
    flat = json.dumps(payload).lower()
    for login in codes:
        assert login not in flat


def test_guard_allows_codes_only_in_routing():
    agents.guard({"overview": "work moved", "routing": {"member-1": ["#1"]}})
    with pytest.raises(agents.OutputRejected):
        agents.guard({"overview": "member-1 was slow"})
    with pytest.raises(agents.OutputRejected):
        agents.guard({"overview": "ask x@y.com"})


def test_guard_does_not_trip_on_priorities_or_products():
    agents.guard({"overview": "P2 bugs on P01 rose", "routing": {}})


def test_parse_json_strips_fences():
    assert agents.parse_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_export_rows_shape():
    rows = sources._export_rows(sources.from_file(str(DATA))["issues"], "T1-2026-10")
    assert len(rows) == 30 and all(len(r) == 11 for r in rows)
    assert rows[0][7] == "T1-2026-10"
    json.loads(rows[0][10])
