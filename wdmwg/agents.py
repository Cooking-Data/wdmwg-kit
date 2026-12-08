"""The ticket analyst. Calls the Anthropic Messages API and returns checked JSON."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .scrub import scrub_issues

ROOT = Path(__file__).resolve().parent.parent
MODELS = {
    "blind": os.environ.get("WDMWG_MODEL_BLIND", "claude-sonnet-5-5"),
}
CODE_IN_TEXT = re.compile(r"\bmember-\d+\b")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class OutputRejected(ValueError):
    pass


def _prompt(name: str) -> str:
    return (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")


def parse_json(text: str) -> dict[str, Any]:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    data = json.loads(t)
    if not isinstance(data, dict):
        raise OutputRejected("not_an_object")
    return data


def guard(output: dict[str, Any], routing_keys: tuple[str, ...] = ("routing",)) -> None:
    """Reject output that names people in text. Codes are allowed only under routing keys."""
    visible = {k: v for k, v in output.items() if k not in routing_keys}
    flat = json.dumps(visible, ensure_ascii=False)
    if EMAIL.search(flat):
        raise OutputRejected("email_in_output")
    if CODE_IN_TEXT.search(flat):
        raise OutputRejected("person_code_in_text")


def _call(stage: str, system: str, payload: dict[str, Any], max_tokens: int = 8000) -> dict[str, Any]:
    import anthropic  # pip install anthropic

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    msg = client.messages.create(
        model=MODELS[stage],
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
    )
    text = "".join(block.text for block in msg.content if getattr(block, "type", "") == "text")
    return parse_json(text)


def blind_input(source: dict[str, Any], team: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """Build what the blind analyst sees. Returns the payload and the code map,
    which stays with the caller and is never sent anywhere. The team file's members
    only help the scrubber; everything else in the team file goes to the analyst."""
    from .team import context_for_model

    team = team or {}
    issues, scrubber = scrub_issues(source["issues"], team.get("members"))
    period = dict(source.get("period") or {})
    if team.get("goal", {}).get("period_goal") and not period.get("goal"):
        period["goal"] = team["goal"]["period_goal"]
    def scrub_all(v: Any) -> Any:  # free text in the team file can name people too
        if isinstance(v, str):
            return scrubber.text(v)
        if isinstance(v, list):
            return [scrub_all(x) for x in v]
        if isinstance(v, dict):
            return {k: scrub_all(x) for k, x in v.items()}
        return v

    payload = {
        "team": scrub_all(context_for_model(team)),
        "period": period,
        "products": source.get("products") or team.get("products", []),
        "last_decisions": source.get("last_decisions", []),
        "tickets": issues,
    }
    return payload, scrubber.codes


def run_blind(source: dict[str, Any], team: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    payload, codes = blind_input(source, team)
    out = _call("blind", _prompt("blind_analyst"), payload)
    guard(out)
    return out, codes
