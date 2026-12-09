import json
from datetime import date
from pathlib import Path

from wdmwg import fetch, memory, report, team as teamfile

ROOT = Path(__file__).resolve().parent.parent


def test_loose_answers_are_understood():
    assert teamfile.normalise("team.tool", "Github") == "github"
    assert teamfile.normalise("method.done", "Deloyed") == "deployed"
    assert teamfile.normalise("method.ticket_policy", "only bigger") == "only bigger pieces"
    assert teamfile.normalise("capacity.planned_share", "89") == "89%"
    assert teamfile.normalise("capacity.people", "3 people") == 3
    assert teamfile.normalise("method.intake", "slack and email") == "slack and email"


def test_products_with_or_without_bars():
    assert teamfile.parse_product("Lior Barak decline") == {"name": "Lior Barak", "stage": "decline", "what": ""}
    assert teamfile.parse_product("Leo Garten | intro | kids books")["stage"] == "introduction"
    assert teamfile.parse_product("Pipeline")["stage"] == "maturity"


def test_memory_keeps_setup_notes_and_analyses(tmp_path):
    db = str(tmp_path / "m.db")
    memory.save_team({"team": {"name": "T"}, "members": [{"name": "Sam"}]}, db)
    memory.save_analysis("2026-10", {"topics": [], "findings": [{"claim": "A"}]}, "file", 3, db)
    memory.save_analysis("2026-11", {"topics": [], "findings": [{"claim": "B"}]}, "file", 4, db)
    memory.add_note({"claim": "B"}, "normal", "Month end requests", "2026-11", db)
    team = memory.load_team(db)
    assert team["members"][0]["name"] == "Sam"
    assert team["notes"][0]["says"] == "normal" and "Month end requests" in team["normal"]
    assert memory.load_analysis(None, db)[0] == "2026-11"
    assert memory.previous_analysis("2026-11", db)[0] == "2026-10"


def test_report_renders_charts_and_initiative():
    a = {"overview": "o", "topics": [{"name": "Bugs <x>", "group": "pulled_away", "ticket_ids": ["1", "2"]},
                                     {"name": "Report", "group": "toward_goal", "ticket_ids": ["3"]}],
         "entries": {"1": "planned", "2": "added_mid"},
         "findings": [{"claim": "c", "evidence": {"tickets": ["1"]}, "why": "w", "what": "x", "who": "lead", "when": "next"}],
         "first_initiative": {"title": "Pre-release check", "why": "y", "based_on": ["1"]},
         "retro_questions": [{"tickets_show": "10 of 30 tickets were fixes", "question": "What made the EU bugs hard to catch?", "finding": 1}]}
    html = report.render(a, {"team": {"name": "T"}}, "2026-11", ("2026-10", a))
    assert "<svg" in html and "Pre-release check" in html and "Bugs &lt;x&gt;" in html and "Compared with 2026-10" in html
    assert "Questions for your retro" in html and "hard to catch" in html


def test_github_fetch_shapes_issues(monkeypatch):
    pages = {1: [{"number": 7, "title": "t", "body": None, "state": "closed", "created_at": "2026-11-03T10:00:00Z",
                  "closed_at": "2026-11-04T10:00:00Z", "labels": [{"name": "bug"}], "assignees": [{"login": "sam"}],
                  "milestone": None, "comments": 1, "comments_url": "C"},
                 {"number": 8, "pull_request": {}, "created_at": "2026-11-03T10:00:00Z"},
                 {"number": 9, "title": "old", "created_at": "2026-01-01T00:00:00Z", "closed_at": "2026-02-01T00:00:00Z", "comments": 0}],
             2: []}
    def fake_get(url, headers):
        if url.startswith("C"):
            return [{"user": {"login": "ana"}, "body": "ok"}]
        import re; return pages[int(re.search(r"[?&]page=(\d+)", url).group(1))]
    monkeypatch.setattr(fetch, "_get", fake_get)
    monkeypatch.setattr(fetch, "_github_token", lambda: None)
    issues = fetch.from_github("o/r", date(2026, 11, 1), date(2026, 11, 30))
    assert [i["number"] for i in issues] == [7]
    assert issues[0]["comments"][0]["author"]["login"] == "ana" and issues[0]["body"] == ""


def test_refine_retro_sends_no_names_and_needs_three(monkeypatch):
    from wdmwg import agents
    sent = {}
    def fake(stage, system, payload, max_tokens=8000):
        sent.update(payload)
        return {"retro_questions": [{"tickets_show": "x", "question": f"Q{i}?"} for i in range(3)], "changed": "c"}
    monkeypatch.setattr(agents, "_call", fake)
    team = {"members": [{"name": "Sam Keller", "logins": ["skeller"]}], "normal": ["Sam handles finance asks"]}
    out = agents.refine_retro({"findings": [], "retro_questions": []}, team, "Ask Sam about support")
    assert len(out["retro_questions"]) == 3
    blob = json.dumps(sent)
    assert "Sam" not in blob and "members" not in blob
    monkeypatch.setattr(agents, "_call", lambda *a, **k: {"retro_questions": [{"question": "only one"}]})
    import pytest
    with pytest.raises(agents.OutputRejected):
        agents.refine_retro({}, team, "x")


def test_every_prompt_carries_the_house_rules():
    from wdmwg import agents
    for name in ("blind_analyst", "retro_refiner"):
        assert "House rules" in agents._prompt(name) and "never judge" in agents._prompt(name)
