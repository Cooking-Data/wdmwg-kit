"""The analyst's memory: one local SQLite file, no install needed.

It keeps every version of the team setup, every note you give the analyst, and every
analysis, so each run reads what came before. The file lives next to you (wdmwg.db by
default, or the path in WDMWG_MEMORY) and is never sent anywhere. The members part of
the setup is stored here too, because it stays on your machine; it is never sent to the model.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

DEFAULT_PATH = "wdmwg.db"

SCHEMA = """
create table if not exists team_setup (id integer primary key, saved_at text not null, data text not null);
create table if not exists notes (id integer primary key, saved_at text not null, period text,
  finding text, says text not null, note text);
create table if not exists analyses (id integer primary key, saved_at text not null, period text not null,
  source text, tickets integer, output text not null);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def path() -> str:
    return os.environ.get("WDMWG_MEMORY", DEFAULT_PATH)


def connect(db: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db or path())
    conn.executescript(SCHEMA)
    return conn


def save_team(data: dict, db: str | None = None) -> None:
    clean = {k: v for k, v in data.items() if k != "notes"}
    with connect(db) as c:
        c.execute("insert into team_setup(saved_at, data) values (?, ?)", (_now(), json.dumps(clean, ensure_ascii=False)))


def load_team(db: str | None = None) -> dict:
    """Latest setup, with every note from earlier runs attached under "notes"."""
    with connect(db) as c:
        row = c.execute("select data from team_setup order by id desc limit 1").fetchone()
        if not row:
            return {}
        team = json.loads(row[0])
        team["notes"] = [
            {"period": p, "finding": f, "says": s, "note": n}
            for p, f, s, n in c.execute("select period, finding, says, note from notes order by id")
        ]
    return team


def add_note(finding: dict, says: str, text: str, period: str | None, db: str | None = None) -> None:
    with connect(db) as c:
        c.execute("insert into notes(saved_at, period, finding, says, note) values (?, ?, ?, ?, ?)",
                  (_now(), period, str(finding.get("claim", "")), says, text))
    if says == "normal" and text:
        team = load_team(db)
        if team:
            team["normal"] = list(team.get("normal") or []) + [text]
            save_team(team, db)


def save_analysis(period: str, output: dict, source: str = "", tickets: int = 0, db: str | None = None) -> None:
    with connect(db) as c:
        c.execute("insert into analyses(saved_at, period, source, tickets, output) values (?, ?, ?, ?, ?)",
                  (_now(), period, source, tickets, json.dumps(output, ensure_ascii=False)))


def load_analysis(period: str | None = None, db: str | None = None) -> tuple[str, dict] | None:
    """The latest analysis for a period, or the latest of all when period is None."""
    with connect(db) as c:
        q = "select period, output from analyses {} order by id desc limit 1"
        row = (c.execute(q.format("where period = ?"), (period,)) if period else c.execute(q.format(""))).fetchone()
    return (row[0], json.loads(row[1])) if row else None


def previous_analysis(period: str, db: str | None = None) -> tuple[str, dict] | None:
    """The latest analysis of any other period saved before this one."""
    with connect(db) as c:
        row = c.execute("select period, output from analyses where period <> ? order by id desc limit 1", (period,)).fetchone()
    return (row[0], json.loads(row[1])) if row else None


def history(db: str | None = None) -> list[dict[str, Any]]:
    with connect(db) as c:
        rows = c.execute("select period, max(saved_at), count(*), max(tickets) from analyses group by period order by min(id)").fetchall()
        notes = c.execute("select count(*) from notes").fetchone()[0]
        setups = c.execute("select count(*) from team_setup").fetchone()[0]
    return [{"period": p, "last_run": s, "runs": n, "tickets": t} for p, s, n, t in rows] + [{"notes": notes, "setup_versions": setups}]
