"""Pull a period's tickets straight from GitHub or Jira, so nobody exports files by hand.

GitHub: uses GITHUB_TOKEN, or your `gh` login if the GitHub CLI is installed. Public
repositories also work without either.
Jira Cloud: uses JIRA_EMAIL and JIRA_API_TOKEN (create one at
id.atlassian.com/manage-profile/security/api-tokens).

Nothing is stored except the file you ask for; tokens are read from the environment only.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from typing import Any

MAX_TICKETS = 200


def window(since: str | None, until: str | None, days: int = 30) -> tuple[date, date]:
    end = date.fromisoformat(until) if until else date.today()
    start = date.fromisoformat(since) if since else end - timedelta(days=days)
    return start, end


def _get(url: str, headers: dict[str, str]) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "wdmwg-kit", **headers})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        hint = {401: "the token was refused", 403: "no access, or the rate limit was hit", 404: "not found, or no access"}.get(e.code, "")
        raise SystemExit(f"{e.code} from {url.split('?')[0]}: {hint}") from None


def _github_token() -> str | None:
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    if shutil.which("gh"):
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return None


def _day(ts: str | None) -> date | None:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).date() if ts else None


def from_github(repo: str, since: date, until: date) -> list[dict]:
    """Issues (not pull requests) that were open at some point in the window, with comments."""
    if repo.count("/") != 1:
        raise SystemExit("Give the repository as owner/name, for example Cooking-Data/wdmwg-kit.")
    token = _github_token()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    base = f"https://api.github.com/repos/{repo}/issues"
    out: list[dict] = []
    page = 1
    while len(out) < MAX_TICKETS:
        q = urllib.parse.urlencode({"state": "all", "since": f"{since}T00:00:00Z", "per_page": 100, "page": page})
        batch = _get(f"{base}?{q}", headers)
        if not batch:
            break
        for i in batch:
            if "pull_request" in i:
                continue
            created, closed = _day(i.get("created_at")), _day(i.get("closed_at"))
            if created and created > until or (closed and closed < since):
                continue
            comments = []
            if i.get("comments"):
                comments = [{"author": {"login": (c.get("user") or {}).get("login", "")}, "body": c.get("body") or ""}
                            for c in _get(i["comments_url"] + "?per_page=100", headers)]
            out.append({
                "number": i["number"], "title": i.get("title", ""), "body": i.get("body") or "",
                "state": i.get("state", ""), "createdAt": i.get("created_at"), "closedAt": i.get("closed_at"),
                "labels": [{"name": l["name"]} for l in i.get("labels") or [] if isinstance(l, dict)],
                "assignees": [{"login": a["login"]} for a in i.get("assignees") or []], "reviewers": [],
                "milestone": {"title": i["milestone"]["title"]} if i.get("milestone") else None,
                "comments": comments,
            })
        page += 1
    return out[:MAX_TICKETS]


def from_jira(site: str, project: str, since: date, until: date) -> dict:
    """Jira Cloud issues of one project that were open at some point in the window.
    Returned in Jira's own JSON shape, so the normal Jira import reads it."""
    email, token = os.environ.get("JIRA_EMAIL"), os.environ.get("JIRA_API_TOKEN")
    if not (email and token):
        raise SystemExit("Set JIRA_EMAIL and JIRA_API_TOKEN first (an API token, not your password).")
    site = site if site.startswith("http") else f"https://{site}"
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}"}
    jql = (f'project = "{project}" AND created <= "{until}" AND '
           f'(resolution is EMPTY OR resolved >= "{since}") ORDER BY created ASC')
    fields = "summary,description,status,labels,assignee,created,resolutiondate,comment,issuetype,priority,components,customfield_10020"
    issues: list[dict] = []
    token_next = None
    while len(issues) < MAX_TICKETS:
        params = {"jql": jql, "fields": fields, "maxResults": 100}
        if token_next:
            params["nextPageToken"] = token_next
        page = _get(f"{site.rstrip('/')}/rest/api/3/search/jql?{urllib.parse.urlencode(params)}", headers)
        issues += page.get("issues", [])
        token_next = page.get("nextPageToken")
        if not token_next or page.get("isLast"):
            break
    return {"issues": issues[:MAX_TICKETS]}
