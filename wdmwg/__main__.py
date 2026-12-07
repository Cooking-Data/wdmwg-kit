"""Command line.

  python -m wdmwg blind --file data/sample_october.json --out out/blind.json
  python -m wdmwg blind --file data/sample_october.json --dry-run
  python -m wdmwg load --file my_tickets.json --exasol localhost:8563 --user sys
  python -m wdmwg blind --exasol HOST:8563 --user U --schema WDMWG --period T1-2026-10 --goal "..."
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path

from . import agents, sources


def _write(path: str | None, data: dict) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False)
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
        print(f"Wrote {path}")
    else:
        print(text)


def main() -> None:
    ap = argparse.ArgumentParser(prog="wdmwg")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("blind", help="First pass on the tickets, before the lead says anything")
    src = b.add_mutually_exclusive_group(required=True)
    src.add_argument("--file")
    src.add_argument("--postgres", metavar="DSN")
    src.add_argument("--exasol", metavar="HOST:PORT")
    b.add_argument("--user")
    b.add_argument("--schema", default="WDMWG")
    b.add_argument("--period")
    b.add_argument("--goal", default="")
    b.add_argument("--out")
    b.add_argument("--codes-out", help="Where to keep the code-to-login map. Keep it private.")
    b.add_argument("--dry-run", action="store_true", help="Show what would be sent, without calling the model")
    ld = sub.add_parser("load", help="Put a Jira or GitHub JSON export into your own Exasol or Postgres")
    ld.add_argument("--file", required=True)
    tgt = ld.add_mutually_exclusive_group(required=True)
    tgt.add_argument("--exasol", metavar="HOST:PORT")
    tgt.add_argument("--postgres", metavar="DSN")
    ld.add_argument("--user")
    ld.add_argument("--schema", default="WDMWG")
    ld.add_argument("--period", default="", help="Used when a ticket has no milestone or sprint")
    a = ap.parse_args()

    if a.cmd == "load":
        if a.exasol:
            pw = os.environ.get("EXASOL_PASSWORD") or getpass.getpass("Exasol password: ")
            n = sources.load_into_exasol(a.file, a.exasol, a.user, pw, a.schema, a.period)
        else:
            n = sources.load_into_postgres(a.file, a.postgres, a.period)
        print(f"Loaded {n} tickets.")
        return

    if a.cmd == "blind":
        if a.file:
            data = sources.from_file(a.file)
        elif a.postgres:
            data = sources.from_postgres(a.postgres, a.period, a.goal)
        else:
            pw = os.environ.get("EXASOL_PASSWORD") or getpass.getpass("Exasol password: ")
            data = sources.from_exasol(a.exasol, a.user, pw, a.schema, a.period, a.goal)
        if a.dry_run:
            payload, codes = agents.blind_input(data)
            print(f"{len(payload['tickets'])} tickets, {len(codes)} people replaced by codes. Payload:")
            _write(None, payload)
            return
        out, codes = agents.run_blind(data)
        _write(a.out, out)
        if a.codes_out:
            _write(a.codes_out, codes)


if __name__ == "__main__":
    main()
