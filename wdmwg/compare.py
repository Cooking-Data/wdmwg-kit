"""Compare two periods' analyses without calling a model: what moved, what is new, what went away."""
from __future__ import annotations

from typing import Any


def _topics(a: dict[str, Any]) -> dict[str, dict]:
    out = {}
    for t in a.get("topics") or []:
        n = t.get("count") or len(t.get("ticket_ids") or [])
        out[str(t.get("name", "")).strip().lower()] = {"name": t.get("name"), "n": int(n or 0), "group": t.get("group")}
    return out


def _share(topics: dict[str, dict], group: str) -> tuple[int, int]:
    total = sum(t["n"] for t in topics.values())
    return sum(t["n"] for t in topics.values() if t["group"] == group), total


def compare(before: dict[str, Any], after: dict[str, Any], label_a: str = "before", label_b: str = "after") -> str:
    ta, tb = _topics(before), _topics(after)
    lines = [f"# {label_a} → {label_b}", ""]
    for group, title in (("toward_goal", "Toward the goal"), ("pulled_away", "Pulled away"), ("keeping_running", "Keeping things running")):
        ga, na = _share(ta, group)
        gb, nb = _share(tb, group)
        lines.append(f"- {title}: {ga} of {na} tickets → {gb} of {nb}")
    lines += ["", "## Topics that moved", ""]
    moved = []
    for key in sorted(set(ta) | set(tb)):
        a, b = ta.get(key, {}).get("n", 0), tb.get(key, {}).get("n", 0)
        if a != b:
            name = (tb.get(key) or ta.get(key))["name"]
            moved.append((abs(b - a), f"- {name}: {a} → {b}" + (" (new)" if a == 0 else " (gone)" if b == 0 else "")))
    lines += [m for _, m in sorted(moved, reverse=True)] or ["- Nothing moved."]
    fa = {str(f.get("claim", "")).strip() for f in before.get("findings") or []}
    fb = {str(f.get("claim", "")).strip() for f in after.get("findings") or []}
    lines += ["", f"## Findings in {label_b} only", ""] + ([f"- {c}" for c in sorted(fb - fa)] or ["- None."])
    lines += ["", f"## Findings in {label_a} that are gone", ""] + ([f"- {c}" for c in sorted(fa - fb)] or ["- None."])
    return "\n".join(lines) + "\n"
