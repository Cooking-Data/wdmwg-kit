"""Command line.

  python -m wdmwg init                                   # setup questions, writes team.yaml
  python -m wdmwg blind --file data/sample_october.json --dry-run
  python -m wdmwg blind --file my_tickets.csv --out out/2026-11.json
  python -m wdmwg note --analysis out/2026-11.json --finding 2 --says normal "Finance requests at month end"
  python -m wdmwg compare out/2026-10.json out/2026-11.json
  python -m wdmwg load --file my_tickets.json --exasol localhost:8563 --user sys
  python -m wdmwg blind --exasol localhost:8563 --user sys --period 2026-11 --save
  python -m wdmwg compare --exasol localhost:8563 --user sys 2026-10 2026-11
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path

from . import agents, sources, team as teamfile
from .compare import compare


def _write(path: str | None, data: dict | str) -> None:
    text = data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False)
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
        print(f"Wrote {path}")
    else:
        print(text)


def _password() -> str:
    return os.environ.get("EXASOL_PASSWORD") or getpass.getpass("Exasol password: ")


def _db_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--exasol", metavar="HOST:PORT")
    p.add_argument("--postgres", metavar="DSN")
    p.add_argument("--user")
    p.add_argument("--schema", default="WDMWG")


def main() -> None:
    ap = argparse.ArgumentParser(prog="wdmwg", description="Where did my week go: the open ticket analyst")
    ap.add_argument("--team", default=teamfile.DEFAULT_PATH, help="Team file (default: team.yaml)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Answer the setup questions and write the team file")

    b = sub.add_parser("blind", help="Read a period's tickets and show where the work went")
    b.add_argument("--file")
    _db_args(b)
    b.add_argument("--period", help="Period id, for example 2026-11")
    b.add_argument("--goal", default="", help="Overrides the goal in the team file")
    b.add_argument("--out")
    b.add_argument("--save", action="store_true", help="Also keep the analysis in the database, for compare")
    b.add_argument("--codes-out", help="Where to keep the code-to-name map. Keep it private.")
    b.add_argument("--dry-run", action="store_true", help="Show what would be sent, without calling the model")

    n = sub.add_parser("note", help="Tell the analyst what it got wrong or what is normal; used on every later run")
    n.add_argument("--analysis", required=True, help="The analysis file the finding is in")
    n.add_argument("--finding", type=int, required=True, help="Finding number, starting at 1")
    n.add_argument("--says", choices=["right", "wrong", "known", "normal"], required=True)
    n.add_argument("text", nargs="?", default="")
    n.add_argument("--period")

    c = sub.add_parser("compare", help="What moved between two periods (files, or period ids with a database)")
    c.add_argument("a")
    c.add_argument("b")
    _db_args(c)
    c.add_argument("--out")

    ld = sub.add_parser("load", help="Put a GitHub or Jira export into your own Exasol or Postgres")
    ld.add_argument("--file", required=True)
    _db_args(ld)
    ld.add_argument("--period", default="", help="Used when a ticket has no milestone or sprint")

    a = ap.parse_args()
    team = teamfile.load(a.team)

    if a.cmd == "init":
        teamfile.run_setup(path=a.team)
        return

    if a.cmd == "note":
        analysis = json.loads(Path(a.analysis).read_text(encoding="utf-8"))
        findings = analysis.get("findings") or []
        if not 1 <= a.finding <= len(findings):
            raise SystemExit(f"There are {len(findings)} findings in {a.analysis}.")
        teamfile.save(teamfile.add_note(team, findings[a.finding - 1], a.says, a.text, a.period), a.team)
        print(f"Noted in {a.team}. The analyst reads it on the next run.")
        return

    if a.cmd == "compare":
        if a.exasol:
            pw = _password()
            before = sources.load_analysis_exasol(a.exasol, a.user, pw, a.schema, a.a)
            after = sources.load_analysis_exasol(a.exasol, a.user, pw, a.schema, a.b)
        elif a.postgres:
            before, after = sources.load_analysis_postgres(a.postgres, a.a), sources.load_analysis_postgres(a.postgres, a.b)
        else:
            before = json.loads(Path(a.a).read_text(encoding="utf-8"))
            after = json.loads(Path(a.b).read_text(encoding="utf-8"))
        _write(a.out, compare(before, after, Path(a.a).stem, Path(a.b).stem))
        return

    if a.cmd == "load":
        if a.exasol:
            count = sources.load_into_exasol(a.file, a.exasol, a.user, _password(), a.schema, a.period)
        elif a.postgres:
            count = sources.load_into_postgres(a.file, a.postgres, a.period)
        else:
            raise SystemExit("Choose --exasol or --postgres.")
        print(f"Loaded {count} tickets.")
        return

    # blind
    goal = a.goal or (team.get("goal") or {}).get("period_goal", "")
    pw = None
    if a.file:
        data = sources.from_file(a.file)
        if a.goal:
            data.setdefault("period", {})["goal"] = a.goal
    elif a.exasol:
        pw = _password()
        data = sources.from_exasol(a.exasol, a.user, pw, a.schema, a.period, goal)
    elif a.postgres:
        data = sources.from_postgres(a.postgres, a.period, goal)
    else:
        raise SystemExit("Choose --file, --exasol or --postgres.")
    if not team:
        print("No team file yet. Run `python -m wdmwg init` first for a sharper reading.\n")

    if a.dry_run:
        payload, codes = agents.blind_input(data, team)
        print(f"{len(payload['tickets'])} tickets, {len(set(codes.values()))} people replaced by codes. Payload:")
        _write(None, payload)
        return
    out, codes = agents.run_blind(data, team)
    _write(a.out, out)
    if a.codes_out:
        _write(a.codes_out, codes)
    if a.save:
        period = a.period or (data.get("period") or {}).get("id")
        if not period:
            raise SystemExit("--save needs --period.")
        if a.exasol:
            sources.save_analysis_exasol(a.exasol, a.user, pw or _password(), a.schema, period, out)
        elif a.postgres:
            sources.save_analysis_postgres(a.postgres, period, out)
        else:
            raise SystemExit("--save needs --exasol or --postgres. With files, keep the --out files and compare them.")
        print(f"Saved the analysis for {period}.")


if __name__ == "__main__":
    main()
