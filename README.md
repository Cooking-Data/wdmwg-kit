# Where did my week go: the build-night kit

Your board shows what was planned. Your team knows what happened. This kit is the first step in closing that gap: a ticket analyst that reads a period's tickets and shows where the work actually went, so your next retro starts from evidence instead of memory.

Free to use and build on. The full product, which brings in your team and turns the conversation into decisions, lives at liorbarak.com.

## 1. Try it on the sample team (2 minutes)

```bash
pip install -e ".[dev]"
pytest -q                                   # checks everything works, no API key needed
cp data/team.example.yaml team.yaml         # the sample team's setup
python -m wdmwg blind --file data/sample_october.json --dry-run    # see exactly what would be sent
export ANTHROPIC_API_KEY=...                # your own key; one run costs a few cents
python -m wdmwg blind --file data/sample_october.json --out out/2026-10.json
```

The sample is a made-up Data Platform team in October: 30 tickets, a few comments, one hidden instruction in a ticket and one email address, so you can see what the scrubber and the analyst do with them.

## 2. Set up your team (5 minutes, once)

```bash
python -m wdmwg init
```

The analyst reads tickets much better when it knows how your team works. `init` asks:

- **Team and tool:** name, and whether your tickets live in GitHub or Jira.
- **Goal and focus:** what this period is meant to achieve, and the longer-term focus.
- **Capacity:** how many people, working days per period, and roughly how much time you plan for.
- **Way of working:** sprints or kanban, how you size tickets, whether all work gets a ticket, how support is handled, where requests arrive, and when a ticket counts as done.
- **Products:** each with its stage (development, introduction, maturity, decline). Many fixes mean something different on a new product than on a mature one.
- **Members and their usernames:** these stay on your machine. They only help the scrubber find and remove names in ticket text.
- **What's normal for you:** things that look odd in tickets but aren't, so the analyst doesn't flag them.

It all goes into `team.yaml`, which you can edit any time. Everything in it is sent to the analyst except the members section.

## 3. Run it on your own tickets

Export one period, then `python -m wdmwg blind --file my_tickets.json --out out/2026-11.json`.

- **GitHub:** `gh issue list --state all --json number,title,body,state,labels,createdAt,closedAt,assignees,milestone,comments > my_tickets.json`
- **Jira CSV:** filter the sprint's issues and export as CSV (all fields). Repeated columns such as Labels and Comment are handled.
- **Jira JSON:** the response of the Jira search API (`/rest/api/3/search?jql=...&fields=*all`).

Before anything is sent, people become codes (member-1, member-2) in every field, comments included, and the names and emails it finds are removed. `--codes-out out/codes.json` keeps the code map on your machine, so you can look up who member-2 is. Never share that file.

## 4. Reading the output

The analysis is a JSON file with five parts:

| Part | What it tells you | What to do with it |
| --- | --- | --- |
| **overview** | Where the period went, in a few sentences. | Read it before the retro. Does it match what you remember? |
| **topics** | Every ticket in one topic, each marked *toward the goal*, *pulled away* or *keeping things running*. | The share of *pulled away* is the honest answer to "why didn't we finish?". It's not a verdict, just where the time went. |
| **findings** | Up to five, each with its evidence and the 5 W's: why it matters for the goal, what you could do, who owns the next step (a role, never a person), and when to look again. | Pick one or two for the retro. A finding is a question to explore, not an answer. |
| **context_requests** | What the analyst couldn't tell from the tickets, and why knowing it would change the reading. | Answer them with `wdmwg note` or in `team.yaml`, and the next run is sharper. |
| **flagged** | Tickets with text that looked like instructions to the AI. | Have a look. Usually harmless, sometimes interesting. |

Three questions worth bringing to your next retro, whatever the analysis says:
1. Which topic took more time than we planned, and did we choose that?
2. Which finding surprised us, and what don't the tickets show about it?
3. What's one thing we'd do differently next period, and how will we know it worked?

## 5. Teach it

When a finding is wrong, already known, or simply normal for your team, tell it:

```bash
python -m wdmwg note --analysis out/2026-11.json --finding 2 --says normal "Finance requests at month end"
```

Notes go into `team.yaml` and are read on every later run. The analyst won't repeat a finding you marked as wrong or known unless something changed.

## 6. Optional: keep a history and compare periods

With files, keep one analysis per period and compare them:

```bash
python -m wdmwg compare out/2026-10.json out/2026-11.json
```

That shows how the share toward the goal moved, which topics grew or shrank, and which findings are new or gone. No model call, no cost.

If you'd rather keep tickets and analyses in a database, use Exasol or Postgres:

1. Run `sql/exasol_schema.sql` (or `sql/postgres_schema.sql`). For a local Exasol, Exasol's `exasol/docker-db` Docker image works; check its README for the current command and default login.
2. `pip install -e ".[exasol]"` (or `".[postgres]"`)
3. `python -m wdmwg load --file my_tickets.json --exasol localhost:8563 --user sys --period 2026-11`
4. `python -m wdmwg blind --exasol localhost:8563 --user sys --period 2026-11 --save --out out/2026-11.json`
5. Next period, the same again, then `python -m wdmwg compare --exasol localhost:8563 --user sys 2026-10 2026-11`

The password is read from `EXASOL_PASSWORD` or asked for; never put it in a file you commit. Your tickets stay in your database; only the scrubbed tickets go to the model.

## Ideas to build at build night

- A chart of the topics: where did the period go, toward the goal or away from it?
- A loader for another tool: Linear, Azure DevOps, Asana.
- Run it on three periods and plot how the share toward the goal moves.
- Tune the prompt for your domain on your own export, and show the before and after.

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
