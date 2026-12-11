"""The ticket analyst. Calls the Anthropic Messages API and returns checked JSON."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from . import team as teamfile
from .scrub import only_mine, scrub_issues

ROOT = Path(__file__).resolve().parent.parent
MODELS = {
    "blind": os.environ.get("WDMWG_MODEL_BLIND", "claude-sonnet-5-5"),
    "retro": os.environ.get("WDMWG_MODEL_RETRO", "claude-haiku-5-5"),
}
CODE_IN_TEXT = re.compile(r"\bmember-\d+\b")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class OutputRejected(ValueError):
    pass


def _prompt(name: str, extra: str | None = None) -> str:
    """Every prompt ends with the same house rules, so all agents promise the same thing.
    `extra` is an addendum placed before the house rules, for example the individual view."""
    text = (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
    if extra:
        text += "\n" + (ROOT / "prompts" / f"{extra}.md").read_text(encoding="utf-8")
    return text + "\n" + (ROOT / "prompts" / "house_rules.md").read_text(encoding="utf-8")


def parse_json(text: str) -> dict[str, Any]:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    if not t.startswith("{") and "{" in t and "}" in t:  # the model added a sentence around the JSON
        t = t[t.index("{"): t.rindex("}") + 1]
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


def _call(stage: str, system: str, payload: dict[str, Any], max_tokens: int = 16000) -> dict[str, Any]:
    import anthropic  # pip install anthropic

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    msg = client.messages.create(
        model=MODELS[stage],
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
    )
    text = "".join(block.text for block in msg.content if getattr(block, "type", "") == "text")
    try:
        return parse_json(text)
    except json.JSONDecodeError as e:
        shown = text.strip()[:300] or "(empty)"
        raise OutputRejected(
            f"The model did not return JSON (stop reason: {msg.stop_reason}, {len(text)} characters). "
            f"It started with: {shown}"
        ) from e


def blind_input(source: dict[str, Any], team: dict[str, Any] | None = None, me: list[str] | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """Build what the blind analyst sees. Returns the payload and the code map,
    which stays with the caller and is never sent anywhere. The team file's members
    only help the scrubber; everything else in the team file goes to the analyst."""
    from .team import context_for_model

    team = team or {}
    keep = [p.get("name", "") for p in (source.get("products") or team.get("products") or [])]
    keep += [str((team.get("team") or {}).get("name") or ""), "Jira", "GitHub", "Exasol"]
    issues_in = only_mine(source["issues"], me, team.get("members")) if me else source["issues"]
    issues, scrubber = scrub_issues(issues_in, team.get("members"), keep, me)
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
    if me:
        payload["viewer"] = {"mode": "individual", "note": "These are the reader's own tickets only. In every text, the reader is 'you'."}
    return payload, scrubber.codes


def run_blind(source: dict[str, Any], team: dict[str, Any] | None = None, me: list[str] | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    payload, codes = blind_input(source, team, me)
    last: OutputRejected | None = None
    for attempt in range(3):  # the model sometimes names a person code in text; the guard rejects it, so ask again
        if last is not None:
            payload = {**payload, "correction": (
                f"Your previous answer was rejected ({last}). Never write a person code such as member-1 or an email address "
                "in any text field. Refer to roles or to the work, never to people. Answer again with the same JSON shape.")}
        out = _call("blind", _prompt("blind_analyst", "individual_view" if me else None), payload)
        if me:
            out["mode"] = "individual"
        try:
            guard(out)
            return out, codes
        except OutputRejected as e:
            last = e
    raise last  # type: ignore[misc]


def refine_retro(analysis: dict[str, Any], team: dict[str, Any] | None, feedback: str) -> dict[str, Any]:
    """Rewrite the three retro questions from what the room said, grounded in the same analysis.
    Only the analysis goes to the model (people are already codes there), never the tickets again."""
    team = team or {}
    keep = [p.get("name", "") for p in team.get("products") or []] + [str((team.get("team") or {}).get("name") or "")]
    _, scrubber = scrub_issues([], team.get("members"), keep)
    def scrub_all(v: Any) -> Any:
        if isinstance(v, str):
            return scrubber.text(v)
        if isinstance(v, list):
            return [scrub_all(x) for x in v]
        if isinstance(v, dict):
            return {k: scrub_all(x) for k, x in v.items()}
        return v
    team_ctx = scrub_all(teamfile.context_for_model(team))
    feedback = scrubber.text(feedback)
    payload = {
        "analysis": {k: analysis.get(k) for k in ("overview", "topics", "findings")},
        "team": team_ctx,
        "current_questions": analysis.get("retro_questions") or [],
        "the_room_said": feedback[:1000],
    }
    out = _call("retro", _prompt("retro_refiner"), payload, max_tokens=2000)
    qs = out.get("retro_questions")
    if not isinstance(qs, list) or len(qs) != 3 or not all(isinstance(q, dict) and q.get("question") for q in qs):
        raise OutputRejected("needs_three_questions")
    guard(out)
    return out
