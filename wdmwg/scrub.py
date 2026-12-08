"""Replace people with stable codes before any model sees the tickets.

Known people come from assignee, reviewer and comment-author fields. Their
logins, @mentions and any email address become codes like member-1, member-2. Capitalised
names after phrases such as "ask" or "ping" are replaced too. Detection is never
perfect, so callers should say "we remove the names and emails we find".
"""
from __future__ import annotations

import re
from typing import Any

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MENTION = re.compile(r"@([A-Za-z0-9][A-Za-z0-9-]{0,38})")
NAME_AFTER = re.compile(r"\b((?i:ask|ping|tell|talk to|thanks|thank you|cc))\s+(?!member-)([A-Z][a-z]+)")


class Scrubber:
    def __init__(self) -> None:
        self.codes: dict[str, str] = {}

    def code(self, login: str) -> str:
        key = login.strip().lower()
        if key not in self.codes:
            self.codes[key] = f"member-{len(set(self.codes.values())) + 1}"
        return self.codes[key]

    def register_member(self, names: list[str]) -> None:
        """All names and usernames of one person share one code."""
        names = [n for n in names if n and n.strip()]
        if not names:
            return
        existing = next((self.codes[n.strip().lower()] for n in names if n.strip().lower() in self.codes), None)
        code = existing or self.code(names[0])
        for n in names:
            self.codes[n.strip().lower()] = code
            first = n.strip().split(" ")[0]
            if " " in n.strip() and len(first) > 2 and first[0].isupper():
                self.codes.setdefault(first.lower(), code)

    def text(self, value: str | None) -> str | None:
        if not value:
            return value
        out = EMAIL.sub("[email removed]", value)
        out = MENTION.sub(lambda m: self.code(m.group(1)), out)
        out = NAME_AFTER.sub(lambda m: f"{m.group(1)} [name removed]", out)
        for login, code in sorted(self.codes.items(), key=lambda kv: -len(kv[0])):
            out = re.sub(rf"\b{re.escape(login)}\b", code, out, flags=re.IGNORECASE)
        return out


def _login(person: Any) -> str:
    if isinstance(person, dict):
        return str(person.get("login") or person.get("name") or "")
    return str(person or "")


def scrub_issues(issues: list[dict[str, Any]], members: list[dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], Scrubber]:
    """Return cleaned issues and the scrubber. The scrubber's code map stays with
    the caller (the lead's side) and must never be sent to a model or a server.
    `members` (from the team file) lets it find names and usernames in free text."""
    s = Scrubber()
    for m in members or []:
        s.register_member([m.get("name", "")] + list(m.get("aliases") or []))
    for issue in issues:  # register people first so mentions in text resolve to the same code
        for field in ("assignees", "reviewers"):
            for p in issue.get(field) or []:
                if _login(p):
                    s.code(_login(p))
        for c in issue.get("comments") or []:
            if _login(c.get("author")):
                s.code(_login(c.get("author")))
    cleaned = []
    for issue in issues:
        cleaned.append({
            "id": issue.get("key") or (f"#{issue['number']}" if issue.get("number") is not None else None),
            "title": s.text(issue.get("title") or issue.get("summary")),
            "body": s.text(issue.get("body")),
            "state": issue.get("state") or issue.get("status"),
            "labels": [l.get("name") if isinstance(l, dict) else l for l in issue.get("labels") or []],
            "created": issue.get("createdAt") or issue.get("created"),
            "closed": issue.get("closedAt") or issue.get("resolved"),
            "period": (issue.get("milestone") or {}).get("title") if isinstance(issue.get("milestone"), dict) else issue.get("sprint"),
            "assignees": [s.code(_login(p)) for p in issue.get("assignees") or [] if _login(p)],
            "reviewers": [s.code(_login(p)) for p in issue.get("reviewers") or [] if _login(p)],
            "comments": [s.text(c.get("body")) for c in issue.get("comments") or []],
        })
    return cleaned, s
