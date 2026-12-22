# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Self-contained HTML reports: one file, inline CSS, no scripts, no fonts or images fetched, so it opens offline
and can be attached to a paper or an issue. Charts are plain HTML and SVG; every number they show is also
written out as text, so nothing depends on colour or on the charts alone. Prints in a light palette.
"""

from __future__ import annotations

import html
from datetime import UTC, datetime
from typing import Any

from ftbench import __version__
from ftbench.report.compare import Comparison, significant
from ftbench.report.run import RunSummary, TaskRow
from ftbench.report.stats import RESAMPLES, Interval
from ftbench.report.text import ci_text, p_text, pct, provenance_rows, task_label
from ftbench.report.theme import PRINT_TOKENS, TOKENS, css_variables


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def when(timestamp: str) -> str:
    """``2026-12-22T10:03:55Z`` → ``2026-12-22 10:03 UTC``; anything else unchanged."""
    try:
        return datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return timestamp


_CSS = """
*{box-sizing:border-box}
html{background:var(--bg-1);color:var(--text-2);-webkit-text-size-adjust:100%}
body{margin:0;font:400 16px/1.6 "Atkinson Hyperlegible Next","Atkinson Hyperlegible",system-ui,-apple-system,
"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1120px;margin:0 auto;padding:40px 24px 64px}
h1,h2{font-family:Fraunces,"Iowan Old Style",Georgia,serif;font-weight:600;color:var(--text-1);letter-spacing:-.01em}
h1{font-size:38px;line-height:1.15;margin:6px 0 10px}
h1 em{font-style:italic;color:var(--accent-text)}
h2{font-size:26px;line-height:1.25;margin:48px 0 6px}
h3{font-size:17px;color:var(--text-1);margin:22px 0 10px;text-transform:capitalize}
p{margin:0 0 12px;max-width:78ch}
a{color:var(--accent-text)}
code,.mono,td.num{font-family:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
font-variant-numeric:tabular-nums}
code{font-size:.9em;overflow-wrap:anywhere}
.brand{font-weight:700;color:var(--text-1);letter-spacing:.02em}
.brand span{color:var(--text-3);font-weight:600}
.meta{color:var(--text-3);font-size:15px}
.lede{color:var(--text-2);font-size:15px;margin-top:4px}
.badge{display:inline-block;font:600 13px/1 inherit;padding:6px 9px;border-radius:10px;border:1px solid;margin-left:6px;
vertical-align:middle}
.badge.ok{color:var(--ok);border-color:color-mix(in srgb,var(--ok) 40%,transparent);
background:color-mix(in srgb,var(--ok) 12%,var(--bg-2))}
.badge.warn{color:var(--warn);border-color:color-mix(in srgb,var(--warn) 40%,transparent);
background:color-mix(in srgb,var(--warn) 12%,var(--bg-2))}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;margin-top:28px}
.card{background:var(--bg-2);border:1px solid var(--line);border-radius:14px;padding:18px 20px}
.card .label{font-size:14px;font-weight:600;letter-spacing:.02em;color:var(--text-3)}
.card .value{font:600 40px/1.1 Fraunces,"Iowan Old Style",Georgia,serif;color:var(--text-1);margin:6px 0 4px}
.card .value.pos{color:var(--ok)} .card .value.neg{color:var(--bad)}
.card .sub{font-size:14px;color:var(--text-2)}
.card.hero{border-color:color-mix(in srgb,var(--accent) 55%,var(--line))}
.ibar{position:relative;height:10px;background:var(--bg-3);border-radius:5px;margin:12px 0 4px}
.ibar .band{position:absolute;top:0;bottom:0;border-radius:5px;
background:color-mix(in srgb,var(--accent) 45%,var(--bg-3))}
.ibar .pt{position:absolute;top:-3px;bottom:-3px;width:3px;margin-left:-1px;border-radius:2px;
background:var(--accent-text)}
.ibar .zero{position:absolute;top:-5px;bottom:-5px;width:1px;background:var(--text-3)}
.scale{display:flex;justify-content:space-between;font-size:12px;color:var(--text-3)}
.callout{border:1px solid var(--line);border-left:3px solid var(--warn);background:var(--bg-2);border-radius:10px;
padding:12px 16px;margin-top:20px}
.callout.info{border-left-color:var(--info)}
.callout strong{color:var(--text-1)}
.callout ul{margin:6px 0 0;padding-left:20px}
.rows{display:grid;grid-template-columns:minmax(140px,290px) 1fr minmax(150px,auto);gap:6px 14px;align-items:center}
.rows .name{color:var(--text-1);font-size:15px;overflow-wrap:anywhere}
.rows .name small{color:var(--text-3);font-size:13px;margin-left:6px}
.rows .num{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:13px;color:var(--text-2);text-align:right;
white-space:nowrap}
.track{position:relative;height:12px;background:var(--bg-3);border-radius:6px}
.track .fill{position:absolute;left:0;top:0;bottom:0;background:var(--accent);border-radius:6px}
.track .fill.a{background:color-mix(in srgb,var(--text-3) 70%,var(--bg-3))}
.track .whisker{position:absolute;top:5px;height:2px;background:var(--text-1);opacity:.75}
.track .whisker::before,.track .whisker::after{content:"";position:absolute;top:-4px;width:2px;height:10px;
background:var(--text-1)}
.track .whisker::before{left:-1px}.track .whisker::after{right:-1px}
.track.split{display:grid;grid-template-columns:1fr 1fr;background:none;gap:0}
.track.split>div{position:relative;height:12px;background:var(--bg-3)}
.track.split>div:first-child{border-radius:6px 0 0 6px;border-right:1px solid var(--text-3)}
.track.split>div:last-child{border-radius:0 6px 6px 0}
.track.split .neg{position:absolute;right:0;top:0;bottom:0;background:var(--bad)}
.track.split .pos{position:absolute;left:0;top:0;bottom:0;background:var(--ok)}
.pair .track+.track{margin-top:4px}
figure{margin:18px 0 0}
figcaption{font-size:14px;color:var(--text-3);margin-top:8px}
.strip{display:block;width:100%;height:auto}
table{width:100%;border-collapse:collapse;font-size:15px;margin-top:14px}
caption{text-align:left;color:var(--text-3);font-size:14px;padding-bottom:8px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--text-1);font-weight:600;font-size:14px}
td.num,th.num{text-align:right;white-space:nowrap}
td small{display:block;color:var(--text-3);font-size:13px}
tbody tr:hover{background:var(--bg-2)}
.outcomes{max-width:520px}
.outcomes td.num{font-size:16px;color:var(--text-1)}
dl.prov{display:grid;grid-template-columns:minmax(140px,200px) 1fr;gap:6px 16px;margin:14px 0 0;font-size:14px}
dl.prov dt{color:var(--text-3)} dl.prov dd{margin:0;color:var(--text-2);overflow-wrap:anywhere}
pre{background:var(--bg-0);border:1px solid var(--line);border-radius:10px;padding:14px 16px;overflow-x:auto;
color:var(--text-1);font:13px/1.6 "JetBrains Mono",ui-monospace,monospace}
details{margin-top:14px}
summary{cursor:pointer;color:var(--text-1);font-weight:600}
summary:focus-visible,a:focus-visible{outline:2px solid var(--accent-text);outline-offset:2px;border-radius:4px}
footer{margin-top:56px;padding-top:16px;border-top:1px solid var(--line);font-size:14px;color:var(--text-3)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (max-width:640px){h1{font-size:30px}.rows{grid-template-columns:1fr}.rows .num{text-align:left}
dl.prov{grid-template-columns:1fr}.wrap{padding:28px 16px 48px}}
@media print{html{background:#fff}.wrap{max-width:none;padding:0}tbody tr:hover{background:none}
.card,.callout{break-inside:avoid}h2{break-after:avoid}}
"""


def _page(title: str, body: str) -> str:
    style = (
        f":root{{{css_variables(TOKENS)}color-scheme:dark}}"
        f"@media print{{:root{{{css_variables(PRINT_TOKENS)}color-scheme:light}}}}" + _CSS
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="generator" content="FTBench {esc(__version__)}">'
        f"<title>{esc(title)}</title><style>{style}</style></head>"
        f'<body><main class="wrap">{body}</main></body></html>\n'
    )


def _x(value: float, lo: float, hi: float) -> float:
    """Percent position of ``value`` on a [lo, hi] scale, clamped."""
    return max(0.0, min(100.0, (value - lo) / (hi - lo) * 100.0))


def _interval_bar(interval: Interval, *, lo: float = 0.0, hi: float = 1.0, zero: bool = False) -> str:
    left, right, point = _x(interval.low, lo, hi), _x(interval.high, lo, hi), _x(interval.estimate, lo, hi)
    zero_mark = f'<div class="zero" style="left:{_x(0.0, lo, hi):.2f}%"></div>' if zero else ""
    return (
        f'<div class="ibar" aria-hidden="true">{zero_mark}'
        f'<div class="band" style="left:{left:.2f}%;width:{max(right - left, 0.6):.2f}%"></div>'
        f'<div class="pt" style="left:{point:.2f}%"></div></div>'
        f'<div class="scale" aria-hidden="true"><span>{lo:g}</span><span>{hi:g}</span></div>'
    )


def _card(label: str, value: str, sub: str, extra: str = "", cls: str = "", value_cls: str = "") -> str:
    return (
        f'<div class="card {cls}"><div class="label">{esc(label)}</div>'
        f'<div class="value {value_cls}">{value}</div><div class="sub">{sub}</div>{extra}</div>'
    )


def _rate_track(rate: float, low: float, high: float, cls: str = "") -> str:
    return (
        f'<div class="track" aria-hidden="true"><div class="fill {cls}" style="width:{_x(rate, 0, 1):.2f}%"></div>'
        f'<div class="whisker" style="left:{_x(low, 0, 1):.2f}%;width:{_x(high, 0, 1) - _x(low, 0, 1):.2f}%"></div>'
        "</div>"
    )


def _level_name(level: str, episodes: int) -> str:
    return f'<div class="name">{esc(level.replace("_", " "))}<small>{plural(episodes, "episode")}</small></div>'


def _axes(axes: dict[str, Any] | None) -> str:
    if not axes:
        return "<p>This run has no per-axis breakdown.</p>"
    parts = []
    for axis, levels in axes["by_axis"].items():
        rows = []
        for level, st in levels.items():
            rows.append(
                _level_name(level, st["episodes"])
                + _rate_track(st["success_rate"], st["ci_low"], st["ci_high"])
                + f'<div class="num">{pct(st["success_rate"], 0)} · {pct(st["ci_low"], 0)} to '
                f"{pct(st['ci_high'], 0)}</div>"
            )
        parts.append(f'<h3>{esc(axis)}</h3><div class="rows">{"".join(rows)}</div>')
    return "".join(parts)


def _task_strip(tasks: list[TaskRow]) -> str:
    """Task scores, best first, as one bar per task (an overview; the table below lists the values)."""
    n = len(tasks)
    width, height, gap = 1000, 140, 2
    bar = (width - gap * (n - 1)) / n
    bars = []
    for i, t in enumerate(tasks):
        h = max(t.score * (height - 4), 1.5)
        bars.append(
            f'<rect x="{i * (bar + gap):.2f}" y="{height - h:.2f}" width="{bar:.2f}" height="{h:.2f}" rx="1.5" '
            f'fill="var(--accent)"><title>{esc(task_label(t.task_id))}: {t.score:.3f}</title></rect>'
        )
    best, worst = tasks[0].score, tasks[-1].score
    return (
        f'<figure><svg class="strip" viewBox="0 0 {width} {height + 1}" role="img" '
        f'aria-label="Task scores from {best:.3f} (best) to {worst:.3f} (worst) over {n} tasks">'
        f'<line x1="0" x2="{width}" y1="{height + 0.5}" y2="{height + 0.5}" stroke="var(--line)"/>'
        f"{''.join(bars)}</svg><figcaption>Score of each of the {n} tasks, best first (scale 0 to 1).</figcaption>"
        "</figure>"
    )


def _task_table(tasks: list[TaskRow]) -> str:
    rows = "".join(
        f"<tr><td>{esc(task_label(t.task_id))}<small>{esc(t.instruction)}</small></td>"
        f'<td class="num">{t.successes}/{t.episodes}</td>'
        f'<td class="num">{"&ndash;" if t.progress is None else pct(t.progress, 0)}</td>'
        f'<td class="num">{t.score:.3f}</td></tr>'
        for t in tasks
    )
    return (
        "<table><caption>Every task, best score first. Progress is the mean over the task's episodes.</caption>"
        '<thead><tr><th scope="col">Task</th><th scope="col" class="num">Successes</th>'
        '<th scope="col" class="num">Progress</th><th scope="col" class="num">Score</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


def _provenance(s: RunSummary) -> str:
    items = "".join(f"<dt>{esc(k)}</dt><dd><code>{esc(v)}</code></dd>" for k, v in provenance_rows(s))
    return f'<dl class="prov">{items}</dl>'


def _reproduce(s: RunSummary) -> str:
    r = s.result
    image = r.policy.image
    return (
        "<pre><code>"
        f"ftbench run {esc(r.suite.id)}:{esc(r.suite.tier)} \\\n    --policy ./{esc(r.policy.name)} "
        f"--brain-image {esc(image)}</code></pre>"
    )


def _notes(s: RunSummary) -> str:
    out = ""
    r = s.result
    if r.notes:
        items = "".join(f"<li>{esc(n)}</li>" for n in r.notes)
        out += f'<div class="callout"><strong>Not leaderboard-eligible.</strong><ul>{items}</ul></div>'
    if s.run.warnings:
        items = "".join(f"<li>{esc(w)}</li>" for w in s.run.warnings)
        out += f'<div class="callout"><strong>Warnings.</strong><ul>{items}</ul></div>'
    return out


def _generated() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _method_note() -> str:
    return (
        f"<p>Score interval: percentile bootstrap over tasks ({RESAMPLES:,} resamples, fixed seed), because the score "
        "is the mean of per-task scores. Success interval: Wilson score interval over episodes. Per-axis levels with "
        "fewer than 5 episodes are not shown.</p>"
    )


def run_html(s: RunSummary) -> str:
    r = s.result
    badge = (
        '<span class="badge ok">leaderboard-eligible</span>'
        if r.leaderboard_eligible
        else '<span class="badge warn">not leaderboard-eligible</span>'
    )
    if s.score is not None:
        score_card = _card("Score", f"{r.score:.3f}", f"95% CI {ci_text(s.score)}", _interval_bar(s.score), cls="hero")
    else:
        score_card = _card("Score", f"{r.score:.3f}", "no interval: per-episode rows are missing", cls="hero")
    cards = [
        score_card,
        _card(
            "Success rate",
            pct(s.success.estimate),
            f"{r.metrics.successes} of {r.metrics.episodes} episodes · 95% CI {ci_text(s.success, percent=True)}",
            _interval_bar(s.success),
        ),
    ]
    if s.mean_progress is not None:
        cards.append(_card("Mean progress", pct(s.mean_progress), "share of each task's goal reached, per episode"))
    cards.append(
        _card(
            "Run",
            f"{r.provenance.elapsed_s / 60:.0f} min",
            f"{plural(len(s.tasks), 'task') if s.tasks else '? tasks'} &times; "
            f"{plural(r.suite.num_episodes, 'episode')}, "
            f"{r.suite.max_episode_steps} steps each"
            f"<br>{esc(r.provenance.gpu)}",
        )
    )
    body = [
        '<header><div class="brand">FTBench <span>by Unidroid</span></div>',
        f"<h1>{esc(r.policy.name)} <em>on</em> {esc(r.suite.id)}:{esc(r.suite.tier)}</h1>",
        f'<p class="meta">Run finished {esc(when(r.provenance.finished_at))} · policy '
        f"<code>{esc(r.policy.digest[:12])}</code>"
        f"{badge}</p></header>",
        f'<section aria-label="Summary"><div class="cards">{"".join(cards)}</div>{_notes(s)}</section>',
        '<section><h2>Per axis</h2><p class="lede">Success rate per level, with the 95% Wilson interval as a '
        "whisker.</p>",
        _axes(r.axes),
        "</section>",
    ]
    if s.tasks:
        body += ["<section><h2>Per task</h2>", _task_strip(s.tasks), _task_table(s.tasks), "</section>"]
    body += [
        '<section><h2>Provenance</h2><p class="lede">Everything that fixes what was run. Two runs with the same '
        "values play the same episodes with the same seeds.</p>",
        _provenance(s),
        "<h3>Reproduce</h3>",
        _reproduce(s),
        "</section>",
        f"<footer>{_method_note()}<p>Generated by FTBench {esc(__version__)} on {_generated()} from "
        f"<code>{esc(s.run.path.name)}</code>.</p></footer>",
    ]
    return _page(f"{r.policy.name} on {r.suite.id}:{r.suite.tier} · FTBench", "".join(body))


# --------------------------------------------------------------------- compare


def _side_axes(c: Comparison) -> str:
    axes_a, axes_b = c.a.result.axes, c.b.result.axes
    if not axes_a or not axes_b:
        return "<p>One of the runs has no per-axis breakdown.</p>"
    parts = []
    for axis, levels_b in axes_b["by_axis"].items():
        levels_a = axes_a["by_axis"].get(axis, {})
        rows = []
        for level, sb in levels_b.items():
            sa = levels_a.get(level)
            if sa is None:
                continue
            rows.append(
                _level_name(level, sb["episodes"])
                + '<div class="pair">'
                + _rate_track(sa["success_rate"], sa["ci_low"], sa["ci_high"], "a")
                + _rate_track(sb["success_rate"], sb["ci_low"], sb["ci_high"])
                + "</div>"
                f'<div class="num">A {pct(sa["success_rate"], 0)} · B {pct(sb["success_rate"], 0)}</div>'
            )
        if rows:
            parts.append(f'<h3>{esc(axis)}</h3><div class="rows">{"".join(rows)}</div>')
    return "".join(parts) or "<p>The runs share no axis levels.</p>"


def _delta_rows(c: Comparison) -> str:
    moved = [t for t in c.tasks if abs(t.delta) > 1e-12]
    if not moved:
        return "<p>No task score changed between the runs.</p>"
    scale = max(abs(t.delta) for t in moved)
    rows = []
    for t in moved:
        width = abs(t.delta) / scale * 100
        neg = f'<div class="neg" style="width:{width:.2f}%"></div>' if t.delta < 0 else ""
        pos = f'<div class="pos" style="width:{width:.2f}%"></div>' if t.delta > 0 else ""
        rows.append(
            f'<div class="name">{esc(task_label(t.task_id))}</div>'
            f'<div class="track split" aria-hidden="true"><div>{neg}</div><div>{pos}</div></div>'
            f'<div class="num">{t.score_a:.3f} → {t.score_b:.3f} ({t.delta:+.3f})</div>'
        )
    return (
        f'<p class="lede">{len(moved)} of {len(c.tasks)} tasks changed score. Bars run left when A did better and '
        f"right when B did better, scaled to the largest change ({scale:.3f}).</p>"
        f'<div class="rows">{"".join(rows)}</div>'
    )


def compare_html(c: Comparison) -> str:
    a, b = c.a.result, c.b.result
    span = max(0.05, abs(c.delta.low), abs(c.delta.high)) * 1.15
    value_cls = "pos" if c.delta.low > 0 else "neg" if c.delta.high < 0 else ""
    flag = "significant at 5%" if significant(c.p_value) else "not significant at 5%"
    cards = [
        _card(
            "Δ score (B - A)",
            f"{c.delta.estimate:+.3f}",
            f"95% CI {ci_text(c.delta, signed=True)}",
            _interval_bar(c.delta, lo=-round(span, 3), hi=round(span, 3), zero=True),
            cls="hero",
            value_cls=value_cls,
        ),
    ]
    for tag, s in (("A", c.a), ("B", c.b)):
        r = s.result
        sub = f"<code>{esc(r.policy.name)}</code>"
        extra = ""
        if s.score is not None:
            sub += f" · 95% CI {ci_text(s.score)}"
            extra = _interval_bar(s.score)
        cards.append(_card(f"{tag} score", f"{r.score:.3f}", sub, extra))
    outcomes = (
        '<table class="outcomes"><caption>Episodes, paired by episode id. Only the episodes where exactly one run '
        "succeeded tell the two apart.</caption>"
        '<thead><tr><th scope="col"></th><th scope="col" class="num">B succeeded</th>'
        '<th scope="col" class="num">B failed</th></tr></thead><tbody>'
        f'<tr><th scope="row">A succeeded</th><td class="num">{c.both}</td><td class="num">{c.only_a}</td></tr>'
        f'<tr><th scope="row">A failed</th><td class="num">{c.only_b}</td><td class="num">{c.neither}</td></tr>'
        "</tbody></table>"
        f"<p>Exact McNemar test on the {c.only_a + c.only_b} discordant episodes: {p_text(c.p_value)} ({flag}). "
        f"Success rate A {pct(a.metrics.success_rate)}, B {pct(b.metrics.success_rate)} "
        f"(Δ {c.success_delta * 100:+.1f} points).</p>"
        f"<p>{c.identical_episodes} of {c.episodes} episodes played out identically in both runs (same trajectory "
        "hash).</p>"
    )
    body = [
        '<header><div class="brand">FTBench <span>by Unidroid</span></div>',
        f"<h1>{esc(b.policy.name)} <em>vs</em> {esc(a.policy.name)}</h1>",
        f'<p class="meta">{esc(a.suite.id)}:{esc(a.suite.tier)} · {c.episodes} paired episodes over '
        f"{len(c.tasks)} tasks · A is the baseline</p></header>",
        f'<section aria-label="Summary"><div class="cards">{"".join(cards)}</div>',
        f'<div class="callout info"><strong>{esc(c.verdict)}</strong> The interval comes from a paired bootstrap '
        "over tasks: both runs played the same episodes with the same seeds, so task difficulty cancels out.</div>"
        "</section>",
        f"<section><h2>Episodes</h2>{outcomes}</section>",
        '<section><h2>Per axis</h2><p class="lede">Success rate per level: A (grey) above B (orange), each with '
        "its 95% Wilson interval.</p>",
        _side_axes(c),
        "</section>",
        f"<section><h2>Per task</h2>{_delta_rows(c)}</section>",
        "<section><h2>Provenance</h2>",
        f"<details><summary>A: {esc(a.policy.name)}</summary>{_provenance(c.a)}</details>",
        f"<details><summary>B: {esc(b.policy.name)}</summary>{_provenance(c.b)}</details>",
        "</section>",
        f"<footer>{_method_note()}<p>Generated by FTBench {esc(__version__)} on {_generated()} from "
        f"<code>{esc(c.a.run.path.name)}</code> (A) and <code>{esc(c.b.run.path.name)}</code> (B).</p></footer>",
    ]
    return _page(f"{b.policy.name} vs {a.policy.name} · FTBench", "".join(body))
