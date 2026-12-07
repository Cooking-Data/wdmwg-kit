"""Turn GitHub and Jira exports (JSON or CSV) into one ticket shape.

Shape: {key, title, body, state, labels, createdAt, closedAt, assignees, reviewers,
milestone, comments}, with people as {"login": ...}. The scrubber runs afterwards.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

JIRA_MENTION = re.compile(r"\[~[^\]]+\]")


def adf_text(node: Any) -> str:
    """Jira Cloud descriptions and comments are Atlassian Document Format: keep the text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_text(n) for n in node)
    kind = node.get("type")
    if kind == "text":
        return str(node.get("text", ""))
    if kind == "mention":
        return "[name removed]"
    if kind == "hardBreak":
        return "\n"
    inner = adf_text(node.get("content"))
    return inner + "\n" if kind in {"paragraph", "heading", "listItem", "codeBlock", "blockquote"} else inner


def _clean(v: Any) -> str:
    return JIRA_MENTION.sub("[name removed]", adf_text(v)).strip()


def _person(p: dict | None) -> dict | None:
    if not p:
        return None
    return {"login": str(p.get("displayName") or p.get("name") or p.get("accountId") or p.get("emailAddress") or "").strip()}


def _sprint(fields: dict) -> str | None:
    for k, v in fields.items():
        if not (k.startswith("customfield_") or k == "sprint"):
            continue
        for s in v if isinstance(v, list) else ([v] if v else []):
            if isinstance(s, dict) and "name" in s and ("state" in s or "boardId" in s):
                return str(s["name"])
            if isinstance(s, str):
                m = re.search(r"name=([^,\]]+)", s)
                if m:
                    return m.group(1)
    return None


def from_jira_json(data: Any) -> list[dict]:
    items = data if isinstance(data, list) else data.get("issues", [])
    out = []
    for i in items:
        f = i.get("fields", {})
        labels = list(f.get("labels") or [])
        if (f.get("issuetype") or {}).get("name"):
            labels.append(f"type:{f['issuetype']['name']}")
        if (f.get("priority") or {}).get("name"):
            labels.append(f"priority:{f['priority']['name']}")
        labels += [f"component:{c['name']}" for c in f.get("components") or []]
        sprint = _sprint(f)
        out.append({
            "key": i.get("key"), "title": f.get("summary", ""), "body": _clean(f.get("description")),
            "state": (f.get("status") or {}).get("name", ""), "labels": [{"name": l} for l in labels],
            "createdAt": f.get("created"), "closedAt": f.get("resolutiondate"),
            "assignees": [p for p in [_person(f.get("assignee"))] if p], "reviewers": [],
            "milestone": {"title": sprint} if sprint else None,
            "comments": [{"author": _person(c.get("author")), "body": _clean(c.get("body"))}
                         for c in (f.get("comment") or {}).get("comments", [])],
        })
    return out


def from_jira_csv(text: str) -> list[dict]:
    """Jira's CSV export repeats columns (Labels, Comment, Sprint) once per value."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]

    def cols(name: str) -> list[int]:
        return [i for i, h in enumerate(header) if h == name]

    def one(r: list[str], name: str) -> str:
        idx = cols(name)
        return r[idx[0]].strip() if idx and idx[0] < len(r) else ""

    def many(r: list[str], name: str) -> list[str]:
        return [r[i].strip() for i in cols(name) if i < len(r) and r[i].strip()]

    out = []
    for r in rows[1:]:
        if not any(c.strip() for c in r):
            continue
        labels = many(r, "labels")
        if one(r, "issue type"):
            labels.append(f"type:{one(r, 'issue type')}")
        if one(r, "priority"):
            labels.append(f"priority:{one(r, 'priority')}")
        labels += [f"component:{c}" for c in many(r, "component/s")]
        sprints = many(r, "sprint")
        comments = []
        for c in many(r, "comment"):
            parts = c.split(";")
            if len(parts) >= 3:
                comments.append({"author": {"login": parts[1].strip()}, "body": JIRA_MENTION.sub("[name removed]", ";".join(parts[2:]))})
            else:
                comments.append({"author": None, "body": c})
        assignee = one(r, "assignee")
        ticket = {
            "key": one(r, "issue key"), "title": one(r, "summary"),
            "body": JIRA_MENTION.sub("[name removed]", one(r, "description")), "state": one(r, "status"),
            "labels": [{"name": l} for l in labels], "createdAt": one(r, "created") or None,
            "closedAt": one(r, "resolved") or None, "assignees": [{"login": assignee}] if assignee else [],
            "reviewers": [], "milestone": {"title": sprints[-1]} if sprints else None, "comments": comments,
        }
        if ticket["key"] or ticket["title"]:
            out.append(ticket)
    return out


def import_text(text: str, file_name: str = "") -> tuple[str, dict]:
    """Return (format, data) with data shaped like the kit's ticket file."""
    t = text.strip()
    if file_name.lower().endswith(".csv") or not t.startswith(("{", "[")):
        return "jira-csv", {"issues": from_jira_csv(text)}
    data = json.loads(t)
    items = data if isinstance(data, list) else data.get("issues", []) if isinstance(data, dict) else []
    if items and isinstance(items[0], dict) and "fields" in items[0]:
        return "jira-json", {"issues": from_jira_json(data)}
    if isinstance(data, dict) and isinstance(data.get("issues"), list):
        return "tickets", data
    return "github", {"issues": items}
