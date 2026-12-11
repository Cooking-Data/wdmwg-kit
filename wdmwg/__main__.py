"""Command line.

  python -m wdmwg init                                   # setup questions, saved to the memory (wdmwg.db)
  python -m wdmwg run                                    # fetch the last 30 days, analyse, open the report
  python -m wdmwg run --since 2026-11-01 --until 2026-11-30
  python -m wdmwg run --file data/sample_october.json    # no fetching, use a file
  python -m wdmwg note --finding 2 --says normal "Finance requests at month end"
  python -m wdmwg history                                # what the memory holds
  python -m wdmwg team --import team.yaml                # after editing the copy by hand
  python -m wdmwg blind --file data/sample_october.json --dry-run
  python -m wdmwg blind --file my_tickets.csv --out out/2026-11.json
  python -m wdmwg note --analysis out/2026-11.json --finding 2 --says normal "Finance requests at month end"
  python -m wdmwg compare out/2026-10.json out/2026-11.json
  python -m wdmwg load --file my_tickets.json --exasol localhost:8563 --user sys
  python -m wdmwg blind --exasol localhost:8563 --user sys --period 2026-11 --save
  python -m wdmwg compare --exasol localhost:8563 --user sys 2026-10 2026-11
  python -m wdmwg run --me anna,abecker                  # only your own tickets, against the goal
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import webbrowser
from pathlib import Path

from . import agents, fetch, memory, report, sources, team as teamfile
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


def _source_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--file", help="A GitHub or Jira export instead of fetching")
    p.add_argument("--github", metavar="OWNER/NAME", help="Defaults to the repository in the setup")
    p.add_argument("--jira", metavar="SITE/KEY", help="For example acme.atlassian.net/DATA. Defaults to the setup")
    p.add_argument("--since", help="First day, YYYY-MM-DD (default: 30 days ago)")
    p.add_argument("--until", help="Last day, YYYY-MM-DD (default: today)")
    p.add_argument("--period", help="A name for the period (default: the month of --until, e.g. 2026-11)")


def _collect(a: argparse.Namespace, team: dict) -> tuple[dict, str, str]:
    """Return (ticket data, period id, source label) from a file, GitHub or Jira."""
    since, until = fetch.window(a.since, a.until)
    period = a.period or until.strftime("%Y-%m")
    if a.file:
        data = sources.from_file(a.file)
        return data, a.period or (data.get("period") or {}).get("id") or period, a.file
    t = team.get("team") or {}
    gh, jr = a.github, a.jira
    if not (gh or jr):
        if t.get("tool") == "github" and t.get("source"):
            gh = t["source"]
        elif t.get("tool") == "jira" and t.get("source"):
            jr = t["source"]
    if gh:
        print(f"Fetching GitHub issues from {gh}, {since} to {until} ...")
        data = {"issues": fetch.from_github(gh, since, until)}
        label = f"github:{gh}"
    elif jr:
        site, _, key = jr.rpartition("/")
        if not site or not key:
            raise SystemExit("Give Jira as site/KEY, for example acme.atlassian.net/DATA.")
        print(f"Fetching Jira issues from {key}, {since} to {until} ...")
        from .importers import from_jira_json
        data = {"issues": from_jira_json(fetch.from_jira(site, key, since, until))}
        label = f"jira:{jr}"
    else:
        raise SystemExit("No source yet. Run `python -m wdmwg init`, or pass --github owner/name, --jira site/KEY or --file.")
    if not data["issues"]:
        raise SystemExit(f"No tickets between {since} and {until}. Try a wider window with --since.")
    data.update({"team": None, "period": {"id": period, "from": str(since), "to": str(until)}, "products": [], "last_decisions": []})
    return data, period, label


def _me_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--me", metavar="NAMES", help="Only your own tickets, read as 'your period against the goal'. "
                   "Your usernames, comma separated (Jira and GitHub names can differ), for example --me anna,abecker")


def _only_me(data: dict, team: dict, me: str) -> list[str]:
    """Keep only this person's tickets in `data`; return the names. Nothing else is read further."""
    from .scrub import only_mine
    names = [n.strip() for n in me.split(",") if n.strip()]
    mine = only_mine(data["issues"], names, team.get("members"))
    if not mine:
        raise SystemExit(f"No tickets are assigned to {', '.join(names)} in this period. Check the usernames (Jira and GitHub use different ones) or widen the window with --since.")
    print(f"Your own tickets only: {len(mine)} of {len(data['issues'])}. Nobody else's tickets are read.")
    if len(mine) < 8:
        print("That is a small number. The reading will stay with counts.")
    data["issues"] = mine
    return names


def _load_team(path: str) -> dict:
    return memory.load_team() or teamfile.load(path)


def main() -> None:
    ap = argparse.ArgumentParser(prog="wdmwg", description="Where did my week go: the open ticket analyst")
    ap.add_argument("--team", default=teamfile.DEFAULT_PATH, help="Team file (default: team.yaml)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Answer the setup questions; saved to the memory")

    r = sub.add_parser("run", help="Fetch a period's tickets, analyse them, save to memory, open the report")
    _source_args(r)
    r.add_argument("--exasol", metavar="HOST:PORT", help="Also save the products, tickets and analysis into your Exasol")
    r.add_argument("--user", help="Exasol user (with --exasol)")
    r.add_argument("--schema", default="WDMWG", help="Exasol schema (default WDMWG)")
    r.add_argument("--goal", default="", help="Overrides the goal in the setup")
    _me_args(r)
    r.add_argument("--out-dir", default="out")
    r.add_argument("--no-open", action="store_true", help="Do not open the report in the browser")
    r.add_argument("--dry-run", action="store_true", help="Show what would be sent, without calling the model")

    f = sub.add_parser("fetch", help="Only fetch the tickets into a file")
    _source_args(f)
    f.add_argument("--out", required=True)

    rq = sub.add_parser("retro", help="Show the three retro questions and refine them with the room, live")
    rq.add_argument("--period", help="Default: the latest analysis in memory")
    sub.add_parser("history", help="What the memory holds")
    rp = sub.add_parser("report", help="Open the report of a period in memory again")
    rp.add_argument("--period")
    rp.add_argument("--out-dir", default="out")
    tm = sub.add_parser("team", help="Show the setup, or load an edited copy into the memory")
    tm.add_argument("--import", dest="import_path", metavar="FILE")

    b = sub.add_parser("blind", help="Read a period's tickets and show where the work went")
    b.add_argument("--file")
    _db_args(b)
    b.add_argument("--period", help="Period id, for example 2026-11")
    b.add_argument("--goal", default="", help="Overrides the goal in the team file")
    _me_args(b)
    b.add_argument("--out")
    b.add_argument("--save", action="store_true", help="Also keep the analysis in the database, for compare")
    b.add_argument("--codes-out", help="Where to keep the code-to-name map. Keep it private.")
    b.add_argument("--dry-run", action="store_true", help="Show what would be sent, without calling the model")

    n = sub.add_parser("note", help="Tell the analyst what it got wrong or what is normal; used on every later run")
    n.add_argument("--analysis", help="An analysis file; by default the latest analysis in memory")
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
    team = _load_team(a.team)

    if a.cmd == "init":
        teamfile.run_setup(path=a.team)
        return

    if a.cmd == "note":
        if a.analysis:
            analysis, period = json.loads(Path(a.analysis).read_text(encoding="utf-8")), a.period
        else:
            found = memory.load_analysis(a.period)
            if not found:
                raise SystemExit("No analysis in memory yet. Run `python -m wdmwg run` first.")
            period, analysis = found
        findings = analysis.get("findings") or []
        if not 1 <= a.finding <= len(findings):
            raise SystemExit(f"There are {len(findings)} findings in that analysis.")
        if not memory.load_team():
            memory.save_team(team)
        memory.add_note(findings[a.finding - 1], a.says, a.text, period)
        print("Noted in the memory. The analyst reads it on every later run.")
        return

    if a.cmd == "retro":
        found = memory.load_analysis(a.period)
        if not found:
            raise SystemExit("No analysis in memory yet. Run `python -m wdmwg run` first.")
        period, analysis = found
        while True:
            print(f"\nQuestions for your retro ({period}):\n")
            for i, q in enumerate(analysis.get("retro_questions") or [], 1):
                if q.get("tickets_show"):
                    print(f"   The tickets show: {q['tickets_show']}")
                print(f"{i}. {q.get('question', '')}\n")
            said = input("What does the room say? (Enter to keep these, or e.g. 'more about support', 'number 2 is too vague') > ").strip()
            if not said:
                break
            print("Refining ...")
            try:
                out = agents.refine_retro(analysis, team, said)
            except Exception as e:  # keep the meeting going whatever happens
                print(f"Couldn't refine just now ({type(e).__name__}). Keeping the current questions.")
                continue
            analysis = {**analysis, "retro_questions": out["retro_questions"]}
            if out.get("changed"):
                print(f"Changed: {out['changed']}")
        memory.save_analysis(period, analysis, "retro", 0)
        print("Saved. `python -m wdmwg report` shows them on the report page.")
        return

    if a.cmd == "history":
        rows = memory.history()
        print(f"Memory: {memory.path()}")
        for r in rows[:-1]:
            print(f"  {r['period']}: {r['tickets']} tickets, {r['runs']} run(s), last {r['last_run']}")
        print(f"  {rows[-1]['notes']} notes, {rows[-1]['setup_versions']} setup version(s)")
        return

    if a.cmd == "team":
        if a.import_path:
            memory.save_team(teamfile.load(a.import_path))
            print(f"Loaded {a.import_path} into the memory.")
        else:
            import yaml
            print(yaml.safe_dump({k: v for k, v in team.items() if k != "members"}, sort_keys=False, allow_unicode=True))
            print(f"({len(team.get('members') or [])} members kept local, not shown)")
        return

    if a.cmd == "report":
        found = memory.load_analysis(a.period)
        if not found:
            raise SystemExit("No analysis in memory yet.")
        period, out = found
        _open_report(out, team, period, a.out_dir, False)
        return

    if a.cmd == "fetch":
        data, _, label = _collect(a, team)
        _write(a.out, data)
        print(f"{len(data['issues'])} tickets from {label}.")
        return

    if a.cmd == "run":
        if not team:
            print("No setup yet. Run `python -m wdmwg init` first for a sharper reading.\n")
        if a.me and a.exasol:
            raise SystemExit("--me and --exasol cannot be combined: your own view stays on your machine and never goes into the team tables.")
        data, period, label = _collect(a, team)
        if a.goal:
            data.setdefault("period", {})["goal"] = a.goal
        me = _only_me(data, team, a.me) if a.me else None
        if me:
            period = f"{period}-me"  # kept apart from the team's analysis for the same period
        if a.dry_run:
            payload, codes = agents.blind_input(data, team, me)
            print(f"{len(payload['tickets'])} tickets, {len(set(codes.values()))} people replaced by codes. Payload:")
            _write(None, payload)
            return
        print(f"Reading {len(data['issues'])} tickets. This takes about a minute ...")
        out, _codes = agents.run_blind(data, team, me)
        if me:  # your own view is never stored: not in the memory, not as a data file. Only the report page is written.
            _open_report(out, team, period, a.out_dir, a.no_open, keep_previous=False)
            print(f"\nNothing was saved to the memory. The report page is the only file; delete it when you are done: {Path(a.out_dir) / f'report-{period}.html'}")
            return
        memory.save_analysis(period, out, label, len(data["issues"]))
        _write(str(Path(a.out_dir) / f"{period}.json"), out)
        _open_report(out, team, period, a.out_dir, a.no_open)
        init = out.get("first_initiative") or {}
        print(f"\nSaved to the memory as {period}.")
        if init.get("title"):
            print(f"Suggested first initiative: {init['title']}")
        if a.exasol:
            try:
                done = sources.save_run_exasol(a.exasol, a.user, _password(), a.schema, period,
                                               data["issues"], team.get("products") or [], out)
                print(f"Saved to Exasol ({a.exasol}, schema {a.schema}): {done['tickets']} tickets, {done['products']} products, the analysis for {period}.")
            except Exception as e:  # the report is already open; a database problem must not hide it
                print(f"Could not save to Exasol: {e}\nThe report and the memory are saved. Fix the connection and run the same command again.")
        print("Tell the analyst what it got wrong:  python -m wdmwg note --finding N --says wrong|known|normal|right \"...\"")
        return

    if a.cmd == "compare":
        if a.exasol:
            pw = _password()
            before = sources.load_analysis_exasol(a.exasol, a.user, pw, a.schema, a.a)
            after = sources.load_analysis_exasol(a.exasol, a.user, pw, a.schema, a.b)
        elif a.postgres:
            before, after = sources.load_analysis_postgres(a.postgres, a.a), sources.load_analysis_postgres(a.postgres, a.b)
        elif Path(a.a).exists() and Path(a.b).exists():
            before = json.loads(Path(a.a).read_text(encoding="utf-8"))
            after = json.loads(Path(a.b).read_text(encoding="utf-8"))
        else:
            fa, fb = memory.load_analysis(a.a), memory.load_analysis(a.b)
            if not (fa and fb):
                raise SystemExit("Give two analysis files, or two periods from `python -m wdmwg history`.")
            before, after = fa[1], fb[1]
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
    me = None
    if a.me:
        if a.save:
            raise SystemExit("--me results are never saved. Leave out --save.")
        me = _only_me(data, team, a.me)

    if a.dry_run:
        payload, codes = agents.blind_input(data, team, me)
        print(f"{len(payload['tickets'])} tickets, {len(set(codes.values()))} people replaced by codes. Payload:")
        _write(None, payload)
        return
    out, codes = agents.run_blind(data, team, me)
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
            memory.save_analysis(period, out, a.file or "", len(data.get("issues") or []))
        print(f"Saved the analysis for {period}.")


def _open_report(out: dict, team: dict, period: str, out_dir: str, no_open: bool, keep_previous: bool = True) -> None:
    prev = memory.previous_analysis(period) if keep_previous else None
    path = Path(out_dir) / f"report-{period}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.render(out, team, period, prev), encoding="utf-8")
    print(f"Report: {path.resolve()}")
    if not no_open:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    main()
