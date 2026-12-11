"""Replace people with stable codes before any model sees the tickets.

Known people come from assignee, reviewer and comment-author fields and the team
file. Their names, logins and @mentions become codes like member-1, member-2. Emails
and phone numbers are removed. Capitalised names after
phrases such as "ask", "ping" or "spoke with", and two capitalised words in a row that
are not one of your products or your team's name ("Anna Becker"), are removed too.
A lone first name with no such phrase ("Dana from finance") can still get through:
detection is never perfect, so say "we remove the names and emails we find", and
check with --dry-run before you send.
"""
from __future__ import annotations

import re
from typing import Any

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MENTION = re.compile(r"(?<![\w.])@([A-Za-z0-9][A-Za-z0-9._-]{0,60})")
PHONE = re.compile(r"(?<![\w-])(?:\+\d[\d ()/.-]{6,}\d|0\d{2,4}[ /-]\d{3,}(?:[ -]?\d+)*)(?![\w-])")
NAME_AFTER = re.compile(r"\b((?i:ask|ping|tell|talk to|talked to|spoke to|spoke with|speak to|met with|meeting with|called|emailed|thanks|thank you|cc|per|according to|assigned to|owned by))\s+(?!member-)([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)")
FULL_NAME = re.compile(r"\b(?!member-)([A-Z][a-z]{1,20})\s([A-Z][a-z]{2,20})\b")
COMMON = {"the", "a", "an", "we", "it", "this", "that", "please", "hi", "hello", "thanks", "monday", "tuesday",
          "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april", "may",
          "june", "july", "august", "september", "october", "november", "december", "eu", "us", "uk", "new", "old"}


class Scrubber:
    def __init__(self, keep: list[str] | None = None) -> None:
        self.codes: dict[str, str] = {}
        # Words that are not people: your products, team and tool names.
        self.keep = {w.lower() for k in keep or [] for w in str(k).split()}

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

    def _mention(self, m: re.Match) -> str:
        login = m.group(1).rstrip(".-_")
        return self.code(login) + m.group(1)[len(login):]

    def _full_name(self, m: re.Match) -> str:
        a, b = m.group(1), m.group(2)
        if a.lower() in COMMON or a.lower() in self.keep or b.lower() in self.keep:
            return m.group(0)
        return "[name removed]"

    def text(self, value: str | None, free_text: bool = True) -> str | None:
        """free_text: descriptions and comments get the broader name check; titles don't."""
        if not value:
            return value
        out = EMAIL.sub("[email removed]", value)
        out = PHONE.sub("[phone removed]", out)
        out = MENTION.sub(self._mention, out)
        out = NAME_AFTER.sub(lambda m: f"{m.group(1)} [name removed]", out)
        for login, code in sorted(self.codes.items(), key=lambda kv: -len(kv[0])):
            out = re.sub(rf"\b{re.escape(login)}\b", code, out, flags=re.IGNORECASE)
        if free_text:
            out = FULL_NAME.sub(self._full_name, out)
        return out


def _login(person: Any) -> str:
    if isinstance(person, dict):
        return str(person.get("login") or person.get("name") or "")
    return str(person or "")


def expand_me(me: list[str], members: list[dict[str, Any]] | None = None) -> set[str]:
    """Every name and username of the person, lower-cased. If a name matches a member in
    the team file, all of that member's names and aliases count too."""
    names = {n.strip().lower() for n in me if n and n.strip()}
    for m in members or []:
        own = {n.strip().lower() for n in [m.get("name", "")] + list(m.get("aliases") or []) if n and n.strip()}
        if own & names:
            names |= own
    return names


def only_mine(issues: list[dict[str, Any]], me: list[str], members: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The tickets assigned to this person. Everything else is dropped before anything is scrubbed or sent."""
    names = expand_me(me, members)
    return [i for i in issues if any(_login(p).strip().lower() in names for p in i.get("assignees") or [])]


def scrub_issues(issues: list[dict[str, Any]], members: list[dict[str, Any]] | None = None,
                 keep: list[str] | None = None, me: list[str] | None = None) -> tuple[list[dict[str, Any]], Scrubber]:
    """Return cleaned issues and the scrubber. The scrubber's code map stays with
    the caller (the lead's side) and must never be sent to a model or a server.
    `members` (from the team file) lets it find names and usernames in free text."""
    s = Scrubber(keep)
    for m in members or []:
        s.register_member([m.get("name", "")] + list(m.get("aliases") or []))
    if me:  # the person themself is "you", everywhere: assignee fields, @mentions and plain names
        mine = expand_me(me, members)
        codes = {s.codes[n] for n in mine if n in s.codes}
        for k, v in list(s.codes.items()):
            if v in codes:
                s.codes[k] = "you"
        for n in mine:
            s.codes[n] = "you"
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
