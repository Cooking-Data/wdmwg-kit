from pathlib import Path

from wdmwg import sources
from wdmwg.importers import import_text
from wdmwg.scrub import scrub_issues

FX = Path(__file__).resolve().parent / "fixtures"


def test_jira_json():
    fmt, data = import_text((FX / "jira_sample.json").read_text(), "jira.json")
    assert fmt == "jira-json"
    a, b = data["issues"]
    assert a["key"] == "DATA-101" and a["state"] == "Done"
    assert a["assignees"] == [{"login": "Sam Keller"}]
    assert a["milestone"] == {"title": "Data Sprint 41"}
    assert [l["name"] for l in a["labels"]] == ["reporting", "type:Bug", "priority:High", "component:Reporting Hub"]
    assert "Dana Roth" not in a["body"] and "[name removed]" in a["body"]
    assert "accountid" not in b["body"]


def test_jira_csv():
    fmt, data = import_text((FX / "jira_sample.csv").read_text(), "jira.csv")
    assert fmt == "jira-csv"
    a = data["issues"][0]
    assert [l["name"] for l in a["labels"]] == ["reporting", "eu", "type:Bug", "priority:High"]
    assert "second line" in a["body"] and "dana.r" not in a["body"]
    assert a["comments"][1] == {"author": {"login": "Dana Roth"}, "body": 'Thanks, "fixed" now'}
    assert data["issues"][1]["assignees"] == []


def test_jira_through_scrubber_has_no_names():
    d = sources.from_file(str(FX / "jira_sample.json"))
    cleaned, s = scrub_issues(d["issues"])
    text = str(cleaned)
    for name in ("Sam Keller", "Dana", "dana.r@example.com"):
        assert name not in text
    assert "Mia" not in text  # "Ask Mia" in a comment
