"""The team file: what the analyst should know before it reads a single ticket.

`wdmwg init` asks the setup questions and writes team.yaml. Everything in it is sent
to the analyst except the members section, which stays on your machine and only helps
the scrubber find names and usernames in ticket text.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import yaml

DEFAULT_PATH = "team.yaml"

QUESTIONS: list[tuple[str, str, str]] = [
    # (path, question, default)
    ("team.name", "Team name", "Data Platform"),
    ("team.tool", "Where do your tickets live? (github / jira)", "jira"),
    ("goal.period_goal", "What is this period meant to achieve?", ""),
    ("goal.focus", "What is the team's longer-term focus, in one line?", ""),
    ("capacity.people", "How many people work in the team?", "6"),
    ("capacity.days_per_period", "Working days in a period, per person (after holidays)?", "18"),
    ("capacity.planned_share", "Roughly what share of time do you plan for, the rest being support and surprises? (e.g. 70%)", "70%"),
    ("method.cadence", "How do you work? (2-week sprints / monthly / kanban)", "2-week sprints"),
    ("method.estimation", "How do you size tickets? (points / hours / t-shirt / none)", "points"),
    ("method.ticket_policy", "Does all work get a ticket, or only bigger pieces?", "only bigger pieces"),
    ("method.support_model", "How is support handled? (rotation / whoever is free / dedicated person / none)", "whoever is free"),
    ("method.intake", "Where do requests from other teams arrive? (tickets / chat / meetings / mixed)", "mixed"),
    ("method.done", "When is a ticket done for you? (merged / deployed / accepted by requester)", "deployed"),
]


def _set(d: dict, path: str, value: Any) -> None:
    keys = path.split(".")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def _get(d: dict, path: str, default: Any = None) -> Any:
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def _list(ask: Callable[[str], str], prompt: str) -> list[str]:
    print(prompt + " (one per line, empty line to finish)")
    out = []
    while True:
        line = ask("  > ").strip()
        if not line:
            return out
        out.append(line)


def run_setup(ask: Callable[[str], str] = input, path: str = DEFAULT_PATH) -> dict:
    """Ask the setup questions and write the team file. `ask` is injectable for tests."""
    data: dict = {}
    print("A few questions so the analyst reads your tickets the way your team works.\n")
    for key, question, default in QUESTIONS:
        answer = ask(f"{question} [{default}]: ").strip() or default
        if key in ("capacity.people", "capacity.days_per_period") and answer.isdigit():
            answer = int(answer)
        _set(data, key, answer)

    data["products"] = []
    for line in _list(ask, "\nYour products, as 'name | stage | one line on what it does'. Stage: development / introduction / maturity / decline"):
        parts = [p.strip() for p in line.split("|")]
        data["products"].append({"name": parts[0], "stage": (parts[1] if len(parts) > 1 else "maturity").lower(),
                                 "what": parts[2] if len(parts) > 2 else ""})

    data["members"] = []
    for line in _list(ask, "\nTeam members, as 'display name | usernames, comma separated'. Stays on your machine."):
        name, _, aliases = line.partition("|")
        data["members"].append({"name": name.strip(), "aliases": [a.strip() for a in aliases.split(",") if a.strip()]})

    data["normal"] = _list(ask, "\nAnything that looks odd in tickets but is normal for you? (e.g. 'Finance requests in the last week of the month')")
    data["notes"] = []
    save(data, path)
    print(f"\nSaved {path}. The members section never leaves your machine.")
    return data


def load(path: str = DEFAULT_PATH) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def save(data: dict, path: str = DEFAULT_PATH) -> None:
    header = "# Team file for wdmwg. The members section stays local and is never sent to the model.\n"
    Path(path).write_text(header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def context_for_model(team: dict) -> dict:
    """Everything the analyst may see: the team file without members."""
    return {k: v for k, v in team.items() if k != "members"}


def known_names(team: dict) -> list[str]:
    names = []
    for m in team.get("members") or []:
        names.append(m.get("name", ""))
        names.extend(m.get("aliases") or [])
    return [n for n in names if n and len(n) > 1]


def add_note(team: dict, finding: dict, says: str, text: str, period: str | None) -> dict:
    """Record what the person setting up said about a finding. Read on every later run."""
    team.setdefault("notes", []).append({
        "period": period, "finding": finding.get("claim", ""), "says": says, "note": text,
    })
    if says == "normal" and text:
        team.setdefault("normal", []).append(text)
    return team
