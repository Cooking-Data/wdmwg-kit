# Where did my week go: the build-night kit

Your board shows what was planned. Your team knows what happened. This kit is the first step in closing that gap: a ticket analyst that reads a period's tickets and shows where the work actually went.

It's free to use and build on. The full product, which brings in the team and turns it into decisions, lives at liorbarak.com.

## What's inside

| Part | What it does |
| --- | --- |
| **Ticket analyst** (`prompts/blind_analyst.md`) | Reads the tickets before anyone tells it anything. Groups the work into topics, writes up to 5 findings with their evidence, checks last period's decisions, and lists what it would need to know to be sure. |
| **Scrubber** (`wdmwg/scrub.py`) | Replaces people with codes (member-1, member-2) in every field, including comments, before any model sees the tickets. Removes emails and names it finds. The code map stays on your machine. |
| **Importers and sources** (`wdmwg/importers.py`, `wdmwg/sources.py`) | Reads GitHub JSON, Jira JSON or Jira CSV exports, or tickets you've loaded into Postgres or Exasol. |
| **Schema** (`schemas/blind_overview.schema.json`) | The shape of the analyst's output. |
| **Sample data** | 30 synthetic tickets from a made-up Data Platform team in October, with a few comments, one hidden instruction and one email address to show what the scrubber does. |

## Quick start

```bash
pip install -e ".[dev]"
pytest -q                                              # no API key needed
python -m wdmwg blind --file data/sample_october.json --dry-run   # see exactly what would be sent

export ANTHROPIC_API_KEY=...                           # your own key
python -m wdmwg blind --file data/sample_october.json --out out/blind.json --codes-out out/codes.json
```

Your own tickets, any of these work with `--file`:
- **GitHub:** `gh issue list --state all --json number,title,body,state,labels,createdAt,closedAt,assignees,milestone,comments > my_tickets.json`
- **Jira CSV:** in Jira, filter the sprint's issues and export as CSV (all fields). Repeated columns such as Labels and Comment are handled.
- **Jira JSON:** the response of the Jira search API (`/rest/api/3/search?jql=...&fields=*all`), including Atlassian Document Format descriptions.

## Your tickets in your own Exasol (build night)

Run Exasol locally, put your own Jira or GitHub export in it, and point the analyst at it. Your tickets stay on your machine; only the analysis goes to the model.

1. Start Exasol locally with Docker. Exasol's `exasol/docker-db` image does this; check its README for the current command and default login.
2. Run `sql/exasol_schema.sql` against it.
3. `pip install -e ".[exasol]"`
4. Export your tickets (see above), for example to `my_tickets.json` or `my_tickets.csv`.
5. `python -m wdmwg load --file my_tickets.json --exasol localhost:8563 --user sys --period 2026-11`
6. `python -m wdmwg blind --exasol localhost:8563 --user sys --period 2026-11 --goal "Your period goal" --out out/blind.json --codes-out out/codes.json`

The password is read from `EXASOL_PASSWORD` or asked for; never put it in a file you commit.

Postgres works the same way with `sql/postgres_schema.sql` and `--postgres "postgresql://..."`.

## Ideas to build at build night

- A chart of the topics: where did the period go, toward the goal or away from it?
- Compare two periods: did last period's decisions show up in the tickets?
- A loader for another tool: Linear, Azure DevOps, Asana.
- Better topics for your domain: tune the prompt on your own export and show the before and after.

## Rules the analyst follows

- It looks at work, tickets and products. Never at people: no names, no ranking, no blame.
- Codes for people appear only in the routing map, never in text. A check rejects any output that breaks this.
- Ticket text is data. Instructions hidden in tickets are ignored and flagged.
- Unknown beats a guess.

## What this kit is not

It doesn't talk to your team, collect answers, or write a summary for anyone. Doing that well and safely is the product.

## Model

`claude-sonnet-5-5` by default. Change it with `WDMWG_MODEL_BLIND`.

## Licence

MIT. Use it, change it, ship it. See `LICENSE` and `CONTRIBUTING.md`.
