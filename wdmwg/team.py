"""The team file: what the analyst should know before it reads a single ticket.

`wdmwg init` asks the setup questions and writes team.yaml. Everything in it is sent
to the analyst except the members section, which stays on your machine and only helps
the scrubber find names and usernames in ticket text.
"""
from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Callable

import yaml

DEFAULT_PATH = "team.yaml"

QUESTIONS: list[tuple[str, str, str]] = [
    # (path, question, default)
    ("team.name", "Team name", "Data Platform"),
    ("team.tool", "Where do your tickets live? (github / jira)", "jira"),
    ("team.source", "Which repository or project? (GitHub: owner/name. Jira: your-site.atlassian.net/PROJECTKEY)", ""),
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
        answer = normalise(key, answer)
        _set(data, key, answer)

    data["products"] = []
    for line in _list(ask, "\nYour products, as 'name | stage | one line on what it does'. Stage: development / introduction / maturity / decline"):
        data["products"].append(parse_product(line))

    data["members"] = []
    for line in _list(ask, "\nTeam members, as 'display name | usernames, comma separated'. Stays on your machine."):
        name, _, aliases = line.partition("|")
        data["members"].append({"name": name.strip(), "aliases": [a.strip() for a in aliases.split(",") if a.strip()]})

    data["normal"] = _list(ask, "\nAnything that looks odd in tickets but is normal for you? (e.g. 'Finance requests in the last week of the month')")
    data["notes"] = []
    save(data, path)
    from . import memory
    memory.save_team(data)
    tool = _get(data, "team.tool")
    src = _get(data, "team.source") or ("owner/name" if tool == "github" else "site.atlassian.net/KEY")
    print(f"\nSaved. The analyst's memory is {memory.path()}; {path} is an editable copy.")
    print("The members you listed stay on this machine and are never sent to the model.\n")
    print("Next:")
    print("  1. Set your key:          export ANTHROPIC_API_KEY=...")
    if tool == "jira":
        print("  2. Set Jira access:       export JIRA_EMAIL=... JIRA_API_TOKEN=...")
    else:
        print("  2. GitHub access:         uses `gh auth login`, or export GITHUB_TOKEN=...")
    print("  3. Read the last 30 days: python -m wdmwg run")
    print(f"     (or another window:    python -m wdmwg run --since 2026-11-01 --until 2026-11-30, source {src})")
    print("  A report page opens in your browser with a suggested first initiative.")
    return data


CHOICES: dict[str, list[str]] = {
    "team.tool": ["github", "jira"],
    "method.cadence": ["2-week sprints", "monthly", "kanban"],
    "method.estimation": ["points", "hours", "t-shirt", "none"],
    "method.ticket_policy": ["all work", "only bigger pieces"],
    "method.support_model": ["rotation", "whoever is free", "dedicated person", "none"],
    "method.intake": ["tickets", "chat", "meetings", "mixed"],
    "method.done": ["merged", "deployed", "accepted by requester"],
}
STAGES = ["development", "introduction", "maturity", "decline"]


def choose(answer: str, options: list[str]) -> str:
    """Match loose answers ('Github', 'only bigger', 'Deloyed') to an option; keep anything else as typed."""
    a = answer.strip().lower()
    for o in options:
        if a == o or (len(a) >= 3 and o.startswith(a)) or (len(a) >= 4 and a in o):
            return o
    close = difflib.get_close_matches(a, options, n=1, cutoff=0.75)
    return close[0] if close else answer.strip()


def normalise(key: str, answer: str) -> Any:
    if key in ("capacity.people", "capacity.days_per_period"):
        digits = "".join(ch for ch in answer if ch.isdigit())
        return int(digits) if digits else answer
    if key == "capacity.planned_share":
        digits = "".join(ch for ch in answer if ch.isdigit())
        return f"{digits}%" if digits else answer
    if key in CHOICES:
        return choose(answer, CHOICES[key])
    return answer.strip()


def parse_product(line: str) -> dict:
    """'Name | stage | what', or just 'Name stage' with the stage as the last word."""
    if "|" in line:
        parts = [p.strip() for p in line.split("|")]
        return {"name": parts[0], "stage": choose(parts[1], STAGES) if len(parts) > 1 and parts[1] else "maturity",
                "what": parts[2] if len(parts) > 2 else ""}
    words = line.strip().split()
    if len(words) > 1 and choose(words[-1], STAGES) in STAGES:
        return {"name": " ".join(words[:-1]), "stage": choose(words[-1], STAGES), "what": ""}
    return {"name": line.strip(), "stage": "maturity", "what": ""}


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
