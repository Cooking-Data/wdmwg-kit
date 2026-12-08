import json
from pathlib import Path

from wdmwg import agents, sources, team as teamfile
from wdmwg.compare import compare
from wdmwg.scrub import scrub_issues

ROOT = Path(__file__).resolve().parent.parent


def test_setup_writes_team_file(tmp_path, monkeypatch):
    monkeypatch.setenv("WDMWG_MEMORY", str(tmp_path / "m.db"))
    answers = iter(["My Team", "jira", "acme.atlassian.net/DATA", "Ship the report", "Trusted reporting", "5", "17", "60%", "monthly", "points",
                    "all work", "rotation", "tickets", "deployed",
                    "Reporting Hub | introduction | the weekly report", "",
                    "Sam Keller | skeller, sam.k", "",
                    "Finance requests at month end", ""])
    path = tmp_path / "team.yaml"
    data = teamfile.run_setup(ask=lambda _p: next(answers), path=str(path))
    assert data["team"]["name"] == "My Team" and data["capacity"]["people"] == 5
    assert data["products"][0]["stage"] == "introduction"
    assert data["members"][0]["aliases"] == ["skeller", "sam.k"]
    assert teamfile.load(str(path))["normal"] == ["Finance requests at month end"]


def test_members_stay_local_and_help_the_scrubber():
    team = {"goal": {"period_goal": "g"}, "members": [{"name": "Sam Keller", "aliases": ["skeller"]}],
            "normal": ["Ask Sam about month end"]}
    source = {"issues": [{"number": 1, "title": "Sam Keller fixed it, see skeller's note", "assignees": [{"login": "skeller"}], "comments": []}]}
    payload, codes = agents.blind_input(source, team)
    flat = json.dumps(payload)
    assert "members" not in payload["team"]
    assert "Sam" not in flat and "skeller" not in flat
    assert payload["tickets"][0]["assignees"] == ["member-1"]
    assert payload["period"]["goal"] == "g"


def test_one_code_per_person_across_aliases():
    issues = [{"number": 1, "title": "x", "assignees": [{"login": "skeller"}], "comments": [{"author": {"login": "Sam Keller"}, "body": "ok"}]}]
    cleaned, s = scrub_issues(issues, [{"name": "Sam Keller", "aliases": ["skeller"]}])
    assert len(set(s.codes.values())) == 1


def test_note_is_recorded(tmp_path):
    t = teamfile.add_note({}, {"claim": "Lots of Finance requests"}, "normal", "Month end", "2026-10")
    assert t["notes"][0]["says"] == "normal" and t["normal"] == ["Month end"]


def test_example_team_file_loads():
    t = teamfile.load(str(ROOT / "data" / "team.example.yaml"))
    payload, _ = agents.blind_input(sources.from_file(str(ROOT / "data" / "sample_october.json")), t)
    assert payload["team"]["method"]["ticket_policy"] == "only bigger pieces"
    assert "t1-m01" not in json.dumps(payload).lower()


def test_compare_two_periods():
    a = {"topics": [{"name": "Support", "group": "pulled_away", "count": 6}, {"name": "Report", "group": "toward_goal", "count": 2}],
         "findings": [{"claim": "Support is high"}]}
    b = {"topics": [{"name": "Support", "group": "pulled_away", "count": 3}, {"name": "Report", "group": "toward_goal", "count": 7}],
         "findings": [{"claim": "Report moved"}]}
    md = compare(a, b, "2026-10", "2026-11")
    assert "Toward the goal: 2 of 8 tickets → 7 of 10" in md
    assert "- Report: 2 → 7" in md and "Support is high" in md and "Report moved" in md
