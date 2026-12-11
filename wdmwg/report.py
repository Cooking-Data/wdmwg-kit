"""One self-contained HTML page for a period: where the work went, what it means, and
a suggested first initiative. Charts are plain SVG, so the page opens offline and
nothing is loaded from the internet."""
from __future__ import annotations

from html import escape
from typing import Any

GROUPS = [
    ("toward_goal", "Toward the goal", "#3056D5", "#FFFFFF"),
    ("pulled_away", "Pulled us away", "#F1B96A", "#0A0F1F"),
    ("keeping_running", "Keeping things running", "#9AA3B2", "#0A0F1F"),
]
ENTRY = {"planned": "Planned", "added_mid": "Added during the period", "carried_over": "Carried over", "unclear": "Unclear"}


def _n(t: dict) -> int:
    return int(t.get("count") or len(t.get("ticket_ids") or []) or 0)


def _group_totals(a: dict) -> dict[str, int]:
    out = {g: 0 for g, *_ in GROUPS}
    for t in a.get("topics") or []:
        if t.get("group") in out:
            out[t["group"]] += _n(t)
    return out


def _stack(totals: dict[str, int], width: int = 640, height: int = 34) -> str:
    total = sum(totals.values()) or 1
    x, parts = 0.0, []
    for g, label, bg, fg in GROUPS:
        w = width * totals[g] / total
        if w <= 0:
            continue
        pct = round(100 * totals[g] / total)
        parts.append(f'<rect x="{x:.1f}" y="0" width="{w:.1f}" height="{height}" fill="{bg}"><title>{label}: {totals[g]} tickets</title></rect>')
        if w > 46:
            parts.append(f'<text x="{x + 8:.1f}" y="{height / 2 + 5}" fill="{fg}" font-size="13" font-weight="700">{pct}%</text>')
        x += w
    return f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Share of tickets by group">{"".join(parts)}</svg>'


def _short(text: str, n: int = 32) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _topic_bars(a: dict, width: int = 640) -> str:
    topics = sorted(a.get("topics") or [], key=_n, reverse=True)
    if not topics:
        return "<p>No topics.</p>"
    top = max(_n(t) for t in topics) or 1
    colors = {g: bg for g, _, bg, _ in GROUPS}
    row, label_w = 28, 250
    bars = []
    for i, t in enumerate(topics):
        y = i * row
        w = (width - label_w - 40) * _n(t) / top
        bars.append(f'<text x="0" y="{y + 18}" font-size="13" fill="#20242C"><title>{escape(str(t.get("name", "")))}</title>{escape(_short(str(t.get("name", ""))))}</text>'
                    f'<rect x="{label_w}" y="{y + 5}" width="{w:.1f}" height="18" rx="2" fill="{colors.get(t.get("group"), "#DCE0E7")}"/>'
                    f'<text x="{label_w + w + 6:.1f}" y="{y + 18}" font-size="13" fill="#20242C">{_n(t)}</text>')
    h = row * len(topics)
    return f'<svg viewBox="0 0 {width} {h}" width="100%" role="img" aria-label="Tickets per topic">{"".join(bars)}</svg>'


def _entries(a: dict) -> str:
    counts: dict[str, int] = {}
    raw = a.get("entries") or {}
    # The schema says {ticket: entry}, but the model sometimes answers [{"ticket_id": ..., "entry": ...}]. Accept both.
    values = [x.get("entry") for x in raw if isinstance(x, dict)] if isinstance(raw, list) else list(raw.values())
    for v in values:
        if v in ENTRY:
            counts[v] = counts.get(v, 0) + 1
    if not counts:
        return ""
    total = sum(counts.values())
    cells = "".join(f'<div class="stat"><b>{counts.get(k, 0)}</b><span>{label}</span></div>' for k, label in ENTRY.items())
    return f'<h2>How the work arrived</h2><p class="muted">{total} tickets by how they entered the period.</p><div class="stats">{cells}</div>'


def _compare(a: dict, prev: tuple[str, dict] | None) -> str:
    if not prev:
        return '<p class="muted">This is the first period in memory. Next time, this section compares the two.</p>'
    label, b = prev
    now, before = _group_totals(a), _group_totals(b)
    tn, tb = sum(now.values()) or 1, sum(before.values()) or 1
    rows = "".join(
        f"<tr><td>{name}</td><td>{round(100 * before[g] / tb)}%</td><td>{round(100 * now[g] / tn)}%</td></tr>"
        for g, name, *_ in GROUPS)
    return (f"<h3>Compared with {escape(label)}</h3><p class='eyebrow'>{escape(label)}</p>{_stack(before, height=20)}<p class='eyebrow' style='margin-top:8px'>This period</p>{_stack(now, height=20)}"
            f"<table><tr><th></th><th>{escape(label)}</th><th>This period</th></tr>{rows}</table>")


def _card(title: str, body: list[tuple[str, Any]], cls: str = "card") -> str:
    cells = "".join(f'<div><p class="eyebrow">{escape(k)}</p><p>{escape(str(v))}</p></div>' for k, v in body if v)
    return f'<article class="{cls}"><h3>{escape(title)}</h3><div class="grid">{cells}</div></article>'


def _evidence(e: Any) -> str:
    if isinstance(e, dict):
        return "; ".join(f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in e.items())
    return str(e or "")


def render(a: dict, team: dict, period: str, prev: tuple[str, dict] | None = None) -> str:
    solo = a.get("mode") == "individual"
    name = escape("Your own tickets" if solo else str((team.get("team") or {}).get("name") or "Your team"))
    goal = escape(str((team.get("goal") or {}).get("period_goal") or ""))
    totals = _group_totals(a)
    total = sum(totals.values())
    legend = "".join(f'<span><i style="background:{bg}"></i>{label} ({totals[g]})</span>' for g, label, bg, _ in GROUPS)

    init = a.get("first_initiative") or {}
    init_html = ""
    if init:
        init_html = "<h2>Suggested first initiative</h2>" + _card(init.get("title", "First initiative"), [
            ("Why this one", init.get("why")), ("Scope", init.get("scope")), ("First week", init.get("first_week")),
            ("How you will know", init.get("measure")), ("Not in scope", init.get("not_doing")),
            ("Based on", ", ".join(map(str, init.get("based_on") or []))),
        ], "card initiative") + '<p class="muted">A starting point from the tickets alone. Check it with your team before you commit.</p>'

    findings = "".join(_card(f"{i}. {f.get('claim', '')}", [
        ("Evidence", _evidence(f.get("evidence"))), ("Why it matters", f.get("why")), ("What you could do", f.get("what")),
        ("Who owns the next step", f.get("who")), ("When to look again", f.get("when")),
    ]) for i, f in enumerate(a.get("findings") or [], 1))

    retro = "".join((f"<li><span class='muted'>The tickets show: {escape(str(q.get('tickets_show') or q.get('why') or ''))}</span><br>" if (q.get("tickets_show") or q.get("why")) else "<li>")
                    + f"<b>{escape(str(q.get('question', '')))}</b></li>"
                    for q in a.get("retro_questions") or [])
    asks = "".join(f"<li><b>{escape(str(c.get('need', '')))}</b><br><span class='muted'>Saw: {escape(str(c.get('saw', '')).rstrip('.'))}. "
                   f"Why it matters: {escape(str(c.get('why', '')))}</span></li>" for c in a.get("context_requests") or [])
    decisions = "".join(f"<li>{escape(str(d.get('decision', '')))}: <b>{escape(str(d.get('status', '')))}</b></li>" for d in a.get("last_decisions") or [])
    flagged = ", ".join(escape(str(x)) for x in a.get("flagged") or [])

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name}: where the work went, {escape(period)}</title>
<style>
body{{margin:0;background:#FAF8F5;color:#20242C;font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}}
main{{max-width:760px;margin:0 auto;padding:40px 20px 80px}}
h1{{font:700 34px/1.15 Georgia,serif;color:#0A0F1F;margin:6px 0}} h2{{font:700 22px/1.25 Georgia,serif;color:#0A0F1F;margin:40px 0 8px}}
h3{{font-size:18px;color:#0A0F1F;margin:0 0 8px}} .muted{{color:#5F6776;font-size:14px}}
.eyebrow{{text-transform:uppercase;letter-spacing:.08em;font-size:11px;font-weight:700;color:#5F6776;margin:0}}
.card{{background:#fff;border:1px solid #DCE0E7;border-radius:6px;padding:18px;margin-top:14px}}
.initiative{{border-left:4px solid #3056D5}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px}} .grid div{{background:#F2F4F6;border-radius:4px;padding:10px}} .grid p{{margin:2px 0 0;font-size:14px}}
.legend{{display:flex;flex-wrap:wrap;gap:14px;font-size:14px;margin:8px 0}} .legend i{{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:6px;vertical-align:-1px}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}} .stat{{background:#fff;border:1px solid #DCE0E7;border-radius:6px;padding:12px}} .stat b{{display:block;font-size:24px;color:#0A0F1F}} .stat span{{font-size:13px;color:#5F6776}}
table{{border-collapse:collapse;margin-top:10px;font-size:14px}} td,th{{padding:4px 14px 4px 0;text-align:left}}
code{{background:#F2F4F6;padding:1px 5px;border-radius:3px}} li{{margin-bottom:10px}}
@media print{{body{{background:#fff}}}}
</style></head><body><main>
<p class="eyebrow">{name} · {escape(period)}</p>
<h1>{"Where your work went" if solo else "Where the work went"}</h1>
{f'<p>The goal was: <b>{goal}</b></p>' if goal else ''}
<p>{escape(str(a.get('overview', '')))}</p>
<h2>{total} {"of your tickets" if solo else "tickets"}, by what they did for the goal</h2>
{_stack(totals)}<div class="legend">{legend}</div>
{_compare(a, prev)}
<h2>Topics</h2>{_topic_bars(a)}
{_entries(a)}
{init_html}
{(f'<h2>Questions for you</h2><p class="muted">To think about, or to take to your 1-1. Only you see this page.</p><ol>{retro}</ol>' if solo else f'<h2>Questions for your retro</h2><p class="muted">For the whole team, together. Nobody is singled out.</p><ol>{retro}</ol>') if retro else ''}
<h2>What the tickets show</h2>{findings or '<p>No findings.</p>'}
{f'<h2>Questions only you can answer</h2><ol>{asks}</ol><p class="muted">Answer with <code>python -m wdmwg note --finding N --says wrong|known|normal|right "your note"</code>. The analyst reads your notes on every later run.</p>' if asks else ''}
{f'<h2>Last period&#39;s decisions</h2><ul>{decisions}</ul>' if decisions else ''}
{f'<p class="muted">Tickets with text that looked like instructions to the analyst were ignored and flagged: {flagged}.</p>' if flagged else ''}
<p class="muted" style="margin-top:40px">Made with wdmwg-kit. Counts are tickets, not effort; meetings, reviews and blocked time are not in tickets. People were replaced by codes before anything was sent to the model.</p>
</main></body></html>"""
