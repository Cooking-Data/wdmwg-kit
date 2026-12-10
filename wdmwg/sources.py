"""Where the tickets come from. Each loader returns the same shape:
{"team", "period": {"id", "goal"}, "products": [...], "last_decisions": [...], "issues": [...]}.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def from_file(path: str) -> dict[str, Any]:
    """Reads a GitHub JSON export, a Jira JSON or CSV export, or the kit's own ticket file."""
    from .importers import import_text

    _, data = import_text(Path(path).read_text(encoding="utf-8"), path)
    data.setdefault("team", None)
    data.setdefault("period", {})
    data.setdefault("products", [])
    data.setdefault("last_decisions", [])
    return data


_QUERY = (
    "select ticket_key, title, body, state, labels, created_at, closed_at, period_id, "
    "assignees, reviewers, comments from wdmwg_period_tickets where period_id = {p}"
)


def _rows_to_issues(rows: list[tuple]) -> list[dict[str, Any]]:
    def as_list(v: Any) -> list:
        if v is None:
            return []
        return json.loads(v) if isinstance(v, str) else list(v)

    issues = []
    for key, title, body, state, labels, created, closed, period, assignees, reviewers, comments in rows:
        issues.append({
            "key": key, "title": title, "body": body, "state": state,
            "labels": as_list(labels), "createdAt": str(created) if created else None,
            "closedAt": str(closed) if closed else None, "milestone": {"title": period},
            "assignees": [{"login": a} for a in as_list(assignees)],
            "reviewers": [{"login": r} for r in as_list(reviewers)],
            "comments": [{"author": {"login": c.get("author")}, "body": c.get("body")} for c in as_list(comments)],
        })
    return issues


def from_postgres(dsn: str, period_id: str, goal: str = "") -> dict[str, Any]:
    import psycopg  # pip install "psycopg[binary]"

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(_QUERY.format(p="%s"), (period_id,))
        rows = cur.fetchall()
    return {"team": None, "period": {"id": period_id, "goal": goal}, "products": [], "last_decisions": [], "issues": _rows_to_issues(rows)}


def from_exasol(dsn: str, user: str, password: str, schema: str, period_id: str, goal: str = "") -> dict[str, Any]:
    """Reads the view created by sql/exasol_schema.sql. Only the analysis leaves your warehouse."""
    import pyexasol  # pip install pyexasol

    conn = pyexasol.connect(dsn=dsn, user=user, password=password, schema=schema)
    try:
        rows = conn.execute(_QUERY.format(p="{p}"), {"p": period_id}).fetchall()
    finally:
        conn.close()
    return {"team": None, "period": {"id": period_id, "goal": goal}, "products": [], "last_decisions": [], "issues": _rows_to_issues(rows)}


# --- Loading an export into your own database --------------------------------

def _export_rows(issues: list[dict[str, Any]], period_id: str) -> list[tuple]:
    def logins(v: Any) -> str:
        return json.dumps([(p.get("login") if isinstance(p, dict) else p) for p in (v or [])])

    rows = []
    for i in issues:
        key = i.get("key") or (f"#{i['number']}" if i.get("number") is not None else None)
        labels = [l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []]
        milestone = i.get("milestone")
        period = (milestone or {}).get("title") if isinstance(milestone, dict) else (i.get("sprint") or period_id)
        comments = [{"author": (c.get("author") or {}).get("login") if isinstance(c.get("author"), dict) else c.get("author"),
                     "body": c.get("body")} for c in i.get("comments") or []]
        rows.append((key, i.get("title") or i.get("summary"), i.get("body"), i.get("state") or i.get("status"),
                     json.dumps(labels), (i.get("createdAt") or "").replace("T", " ").rstrip("Z") or None,
                     (i.get("closedAt") or "").replace("T", " ").rstrip("Z") or None,
                     period or period_id, logins(i.get("assignees")), logins(i.get("reviewers")), json.dumps(comments)))
    return rows


def load_into_exasol(path: str, dsn: str, user: str, password: str, schema: str, period_id: str = "") -> int:
    """Put a Jira or GitHub JSON export into WDMWG.TICKETS (run sql/exasol_schema.sql first)."""
    import pyexasol

    rows = _export_rows(from_file(path)["issues"], period_id)
    conn = pyexasol.connect(dsn=dsn, user=user, password=password, schema=schema)
    try:
        conn.import_from_iterable(rows, "TICKETS")
    finally:
        conn.close()
    return len(rows)


def load_into_postgres(path: str, dsn: str, period_id: str = "") -> int:
    import psycopg

    rows = _export_rows(from_file(path)["issues"], period_id)
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.executemany("insert into wdmwg.tickets values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
    return len(rows)


# --- Keeping a history of analyses -------------------------------------------

def save_analysis_exasol(dsn: str, user: str, password: str, schema: str, period_id: str, analysis: dict) -> None:
    import pyexasol

    conn = pyexasol.connect(dsn=dsn, user=user, password=password, schema=schema)
    try:
        conn.execute("DELETE FROM ANALYSES WHERE PERIOD_ID = {p}", {"p": period_id})
        conn.import_from_iterable([(period_id, json.dumps(analysis))], "ANALYSES", import_params={"columns": ["PERIOD_ID", "OUTPUT"]})
    finally:
        conn.close()


def load_analysis_exasol(dsn: str, user: str, password: str, schema: str, period_id: str) -> dict:
    import pyexasol

    conn = pyexasol.connect(dsn=dsn, user=user, password=password, schema=schema)
    try:
        row = conn.execute("SELECT OUTPUT FROM ANALYSES WHERE PERIOD_ID = {p}", {"p": period_id}).fetchone()
    finally:
        conn.close()
    if not row:
        raise LookupError(f"No saved analysis for {period_id}")
    return json.loads(row[0])


def save_analysis_postgres(dsn: str, period_id: str, analysis: dict) -> None:
    import psycopg

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("delete from wdmwg.analyses where period_id = %s", (period_id,))
        cur.execute("insert into wdmwg.analyses (period_id, output) values (%s, %s)", (period_id, json.dumps(analysis)))


def load_analysis_postgres(dsn: str, period_id: str) -> dict:
    import psycopg

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("select output from wdmwg.analyses where period_id = %s", (period_id,))
        row = cur.fetchone()
    if not row:
        raise LookupError(f"No saved analysis for {period_id}")
    return row[0] if isinstance(row[0], dict) else json.loads(row[0])


# --- One run into Exasol: products, tickets and the analysis ---------------------

_EXASOL_DDL = [
    "CREATE SCHEMA IF NOT EXISTS {schema}",
    "OPEN SCHEMA {schema}",
    """CREATE TABLE IF NOT EXISTS TICKETS (
      TICKET_KEY VARCHAR(40) PRIMARY KEY, TITLE VARCHAR(500), BODY VARCHAR(20000), STATE VARCHAR(30),
      LABELS VARCHAR(2000), CREATED_AT TIMESTAMP, CLOSED_AT TIMESTAMP, PERIOD_ID VARCHAR(40),
      ASSIGNEES VARCHAR(2000), REVIEWERS VARCHAR(2000), COMMENTS VARCHAR(200000))""",
    """CREATE TABLE IF NOT EXISTS PRODUCTS (
      PERIOD_ID VARCHAR(40), NAME VARCHAR(200), STAGE VARCHAR(40), WHAT VARCHAR(1000),
      SAVED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS ANALYSES (
      PERIOD_ID VARCHAR(40), OUTPUT VARCHAR(2000000), SAVED_AT TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
]


def save_run_exasol(dsn: str, user: str, password: str, schema: str, period_id: str,
                    issues: list[dict[str, Any]], products: list[dict[str, Any]], analysis: dict) -> dict[str, int]:
    """Save a run's products, tickets and analysis into your own Exasol. Safe to repeat for the same period.

    Creates the schema and tables if they are missing. Tickets are written as they came from the source
    (your own database), so keep the schema private. Members of the team are not saved.
    """
    import pyexasol

    ticket_rows = _export_rows(issues, period_id)
    product_rows = [(period_id, (x.get("name") or "")[:200], (x.get("stage") or "")[:40], (x.get("what") or "")[:1000])
                    for x in products or [] if x.get("name")]
    opts = {}
    if dsn.split(":")[0] in ("localhost", "127.0.0.1"):
        import ssl  # a local Docker Exasol has a self-signed certificate
        opts["websocket_sslopt"] = {"cert_reqs": ssl.CERT_NONE}
    conn = pyexasol.connect(dsn=dsn, user=user, password=password, schema="", **opts)
    try:
        for stmt in _EXASOL_DDL:
            conn.execute(stmt.format(schema=schema))
        for row in ticket_rows:
            conn.execute("DELETE FROM TICKETS WHERE TICKET_KEY = {k}", {"k": row[0]})
        if ticket_rows:
            conn.import_from_iterable(ticket_rows, "TICKETS")
        conn.execute("DELETE FROM PRODUCTS WHERE PERIOD_ID = {p}", {"p": period_id})
        if product_rows:
            conn.import_from_iterable(product_rows, "PRODUCTS",
                                      import_params={"columns": ["PERIOD_ID", "NAME", "STAGE", "WHAT"]})
        conn.execute("DELETE FROM ANALYSES WHERE PERIOD_ID = {p}", {"p": period_id})
        conn.import_from_iterable([(period_id, json.dumps(analysis))], "ANALYSES",
                                  import_params={"columns": ["PERIOD_ID", "OUTPUT"]})
    finally:
        conn.close()
    return {"tickets": len(ticket_rows), "products": len(product_rows), "analyses": 1}
