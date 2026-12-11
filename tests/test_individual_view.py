import json
from wdmwg import agents
from wdmwg.scrub import only_mine, expand_me


def _issues():
    def i(n, who, body=""):
        return {"number": n, "title": f"Ticket {n}", "body": body, "state": "closed", "assignees": [{"login": who}],
                "reviewers": [], "labels": [], "comments": []}
    return [i(1, "anna"), i(2, "abecker", "Ask Ben Carter about it, cc @anna"), i(3, "ben"), i(4, "carla")]


TEAM = {"members": [{"name": "Anna Becker", "aliases": ["anna", "abecker"]}, {"name": "Ben Carter", "aliases": ["ben"]}]}


def test_only_my_tickets_across_aliases():
    mine = only_mine(_issues(), ["anna"], TEAM["members"])
    assert [x["number"] for x in mine] == [1, 2]


def test_expand_me_uses_the_team_file():
    assert {"anna", "abecker", "anna becker"} <= expand_me(["abecker"], TEAM["members"])


def test_payload_has_only_my_tickets_and_calls_me_you():
    payload, _ = agents.blind_input({"issues": _issues()}, TEAM, ["anna"])
    assert len(payload["tickets"]) == 2
    flat = json.dumps(payload)
    assert "carla" not in flat and "ben" not in flat.lower().replace("because", "")
    assert "you" in flat and "Ben Carter" not in flat  # others are removed, I am "you"
    assert payload["viewer"]["mode"] == "individual"
    assert "anna" not in flat.lower()


def test_team_payload_unchanged_without_me():
    payload, _ = agents.blind_input({"issues": _issues()}, TEAM)
    assert len(payload["tickets"]) == 4 and "viewer" not in payload


def test_prompt_gets_the_individual_addendum_only_when_asked():
    assert "Individual view" in agents._prompt("blind_analyst", "individual_view")
    assert "Individual view" not in agents._prompt("blind_analyst")
