# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Self-contained HTML reports: one file, inline CSS, no scripts, no fonts or images fetched, so it opens offline
and can be attached to a paper or an issue. Charts are plain HTML and SVG; every number they show is also
written out as text, so nothing depends on colour or on the charts alone. The page is dark and its results sit on light
panels, like the website (``DESIGN.md``). Prints in a light palette.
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
from ftbench.report.theme import PAPER_TOKENS, PRINT_TOKENS, TOKENS, css_variables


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
body{margin:0;font:400 17px/1.55 "Atkinson Hyperlegible Next","Atkinson Hyperlegible",system-ui,-apple-system,
"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1200px;margin:0 auto;padding:40px 24px 64px}
h1,h2,.value,.verdict{font-family:Fraunces,"Iowan Old Style",Georgia,serif;font-weight:600;color:var(--text-1);
letter-spacing:-.015em}
h1{font-size:clamp(34px,5vw,60px);line-height:1.05;margin:18px 0 14px;overflow-wrap:anywhere}
h1 em{font-style:italic;color:var(--accent-text)}
h2{font-size:clamp(28px,3.4vw,40px);line-height:1.1;margin:72px 0 10px}
h3{font-size:17px;color:var(--text-1);margin:26px 0 10px}
p{margin:0 0 12px;max-width:72ch}
a{color:var(--accent-text)}
code,.mono,td.num{font-family:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
font-variant-numeric:tabular-nums}
code{font-size:.88em;overflow-wrap:anywhere}
.brand{font-weight:700;color:var(--text-1);letter-spacing:.02em}
.brand span{color:var(--text-3);font-weight:600}
.meta{color:var(--text-3);font-size:16px}
.lede{color:var(--text-2);margin-top:4px}
.notice{background:var(--bg-3);color:var(--text-1);border-radius:6px;padding:12px 18px;max-width:none}
.badge{display:inline-flex;align-items:center;gap:8px;font-weight:600;color:var(--text-1);margin-left:10px}
.badge::before{content:"";width:16px;height:16px;border-radius:50%;border:2px solid var(--text-1)}
.badge.ok::before{background:var(--text-1)}
.paper{background:var(--bg-1);color:var(--text-2);border-radius:6px;padding:36px 40px 40px;margin-top:28px}
.paper>h3:first-child,.paper>table:first-child{margin-top:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(200px,100%),1fr));gap:36px 40px}
.card .label{font-size:17px;font-weight:700;color:var(--text-1)}
.card .value{font-size:52px;line-height:1.05;margin:6px 0 4px}
.card.hero .value{color:var(--accent-text)}
.card.a .value{color:var(--info)}
.card .sub{font-size:16px}
.verdict{font-size:clamp(24px,2.6vw,34px);line-height:1.15;margin:32px 0 8px;padding-top:26px;
border-top:1px solid var(--line);max-width:none}
.ibar{position:relative;height:34px;margin-top:8px}
.ibar::before,.track::before{content:"";position:absolute;left:0;right:0;top:calc(50% - 1px);height:2px;
background:var(--line)}
.ibar .band{position:absolute;top:11px;height:12px;border-radius:6px;background:var(--accent);opacity:.35}
.ibar .pt{position:absolute;top:3px;height:28px;width:4px;margin-left:-2px;background:var(--accent)}
.card.a .band,.card.a .pt{background:var(--info)}
.ibar .zero{position:absolute;top:3px;height:28px;width:2px;margin-left:-1px;background:var(--text-1)}
.scale{display:flex;justify-content:space-between;font-size:15px;color:var(--text-3)}
.callout{background:var(--bg-3);border-radius:6px;padding:18px 22px;margin-top:20px}
.callout strong{color:var(--text-1);display:block}
.callout ul{margin:6px 0 0;padding-left:20px}
.rows{display:grid;grid-template-columns:minmax(140px,290px) 1fr minmax(150px,auto);gap:4px 20px;align-items:center}
.rows .name{color:var(--text-1);font-size:16px;overflow-wrap:anywhere}
.rows .name small{color:var(--text-3);font-size:15px;margin-left:6px}
.rows .num{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:14px;color:var(--text-2);text-align:right;
white-space:nowrap}
.track{position:relative;height:28px}
.track .band{position:absolute;top:9px;height:10px;border-radius:5px;background:var(--accent);opacity:.35}
.track .pt{position:absolute;top:3px;height:22px;width:4px;margin-left:-2px;background:var(--accent)}
.track.a .band,.track.a .pt{background:var(--info)}
.track.split{display:grid;grid-template-columns:1fr 1fr;height:12px}
.track.split>div{position:relative;height:12px}
.track.split>div:first-child{border-right:2px solid var(--text-1)}
.track.split .neg{position:absolute;right:0;top:0;bottom:0;background:var(--info);border-radius:3px 0 0 3px}
.track.split .pos{position:absolute;left:0;top:0;bottom:0;background:var(--accent);border-radius:0 3px 3px 0}
.pair .track{height:22px}.pair .track .band{top:6px}.pair .track .pt{top:2px;height:18px}
figure{margin:0 0 28px}
figcaption{font-size:16px;color:var(--text-3);margin-top:10px}
.strip{display:block;width:100%;height:auto}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:16px;margin-top:14px}
caption{text-align:left;color:var(--text-3);padding-bottom:12px}
th,td{padding:12px 14px 12px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
td:first-child{color:var(--text-1)}
th{color:var(--text-1);font-weight:600}
thead th{border-bottom:2px solid var(--text-1);color:var(--text-2)}
td.num,th.num{text-align:right;white-space:nowrap}
td small{display:block;color:var(--text-3);font-size:15px}
.outcomes{max-width:560px;margin-bottom:18px}
.outcomes td.num{font-size:20px;color:var(--text-1)}
dl.prov{margin:18px 0 0;border-bottom:1px solid var(--line)}
dl.prov div{display:grid;grid-template-columns:minmax(140px,240px) 1fr;gap:4px 24px;padding:11px 0;
border-top:1px solid var(--line)}
dl.prov dd{margin:0;color:var(--text-1);font-size:16px;overflow-wrap:anywhere}
pre{background:var(--bg-0);border-radius:6px;padding:18px 20px;overflow-x:auto;color:var(--text-1);
font:15px/1.65 "JetBrains Mono",ui-monospace,monospace}
pre code{font-size:1em}
details{margin-top:18px}
summary{cursor:pointer;color:var(--text-1);font-weight:700;min-height:32px}
summary:focus-visible,a:focus-visible,.scroll:focus-visible{outline:2px solid var(--text-1);outline-offset:3px;
border-radius:4px}
footer{margin-top:72px;padding-top:20px;border-top:1px solid var(--line);font-size:16px;color:var(--text-3)}
@media (max-width:640px){.rows{grid-template-columns:1fr;gap:2px}.rows .num{text-align:left;margin-bottom:12px}
dl.prov div{grid-template-columns:1fr}.wrap{padding:28px 20px 48px}.paper{padding:24px 20px 28px}.badge{margin:8px 0 0}}
@media print{html{background:#fff}.wrap{max-width:none;padding:0}.paper{padding:0}
.card,.callout{break-inside:avoid}h2{break-after:avoid}}
"""


def _page(title: str, body: str, notice: str | None) -> str:
    style = (
        f":root{{{css_variables(TOKENS)}color-scheme:dark}}"
        f".paper{{{css_variables(PAPER_TOKENS)}color-scheme:light}}"
        f"@media print{{:root,.paper{{{css_variables(PRINT_TOKENS)}color-scheme:light}}}}" + _CSS
    )
    robots, banner = "", ""
    if notice:  # an example page: say so first, and keep it out of search engines
        robots, banner = '<meta name="robots" content="noindex">', f'<p class="notice">{esc(notice)}</p>'
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="generator" content="FTBench {esc(__version__)}">{robots}'
        f"<title>{esc(title)}</title><style>{style}</style></head>"
        f'<body><main class="wrap">{banner}{body}</main></body></html>\n'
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


def _card(label: str, value: str, sub: str, extra: str = "", cls: str = "") -> str:
    return (
        f'<div class="card {cls}"><div class="label">{esc(label)}</div>'
        f'<div class="value">{value}</div><div class="sub">{sub}</div>{extra}</div>'
    )


def _rate_track(rate: float, low: float, high: float, cls: str = "") -> str:
    return (
        f'<div class="track {cls}" aria-hidden="true">'
        f'<div class="band" style="left:{_x(low, 0, 1):.2f}%;width:{_x(high, 0, 1) - _x(low, 0, 1):.2f}%"></div>'
        f'<div class="pt" style="left:{_x(rate, 0, 1):.2f}%"></div></div>'
    )


def _title(text: str) -> str:
    """``place_on`` → ``Place on``."""
    return text.replace("_", " ").capitalize()


def _level_name(level: str, episodes: int) -> str:
    return f'<div class="name">{esc(_title(level))}<small>{plural(episodes, "episode")}</small></div>'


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
        parts.append(f'<h3>{esc(_title(axis))}</h3><div class="rows">{"".join(rows)}</div>')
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
        '<div class="scroll" tabindex="0" role="region" aria-label="Tasks">'
        "<table><caption>Every task, best score first. Progress is the mean over the task's episodes.</caption>"
        '<thead><tr><th scope="col">Task</th><th scope="col" class="num">Successes</th>'
        '<th scope="col" class="num">Progress</th><th scope="col" class="num">Score</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
    )


def _provenance(s: RunSummary) -> str:
    items = "".join(f"<div><dt>{esc(k)}</dt><dd><code>{esc(v)}</code></dd></div>" for k, v in provenance_rows(s))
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


def run_html(s: RunSummary, *, notice: str | None = None) -> str:
    """The report page. ``notice`` marks an example: it is shown first, and search engines skip the page."""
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
        f'<section aria-label="Summary"><div class="paper"><div class="cards">{"".join(cards)}</div></div>{_notes(s)}'
        "</section>",
        '<section><h2>Per axis</h2><p class="lede">Share of episodes solved at each level, with its 95% Wilson '
        'interval, on a scale from 0 to 1.</p><div class="paper">',
        _axes(r.axes),
        "</div></section>",
    ]
    if s.tasks:
        body += [
            '<section><h2>Per task</h2><div class="paper">',
            _task_strip(s.tasks),
            _task_table(s.tasks),
            "</div></section>",
        ]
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
    return _page(f"{r.policy.name} on {r.suite.id}:{r.suite.tier} · FTBench", "".join(body), notice)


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
            parts.append(f'<h3>{esc(_title(axis))}</h3><div class="rows">{"".join(rows)}</div>')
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


def compare_html(c: Comparison, *, notice: str | None = None) -> str:
    a, b = c.a.result, c.b.result
    span = max(0.05, abs(c.delta.low), abs(c.delta.high)) * 1.15
    flag = "significant at 5%" if significant(c.p_value) else "not significant at 5%"
    cards = [
        _card(
            "Δ score (B - A)",
            f"{c.delta.estimate:+.3f}",
            f"95% CI {ci_text(c.delta, signed=True)}",
            _interval_bar(c.delta, lo=-round(span, 3), hi=round(span, 3), zero=True),
        ),
    ]
    for tag, s in (("A", c.a), ("B", c.b)):
        r = s.result
        sub = f"<code>{esc(r.policy.name)}</code>"
        extra = ""
        if s.score is not None:
            sub += f" · 95% CI {ci_text(s.score)}"
            extra = _interval_bar(s.score)
        cards.append(_card(f"{tag} score", f"{r.score:.3f}", sub, extra, cls="a" if tag == "A" else "hero"))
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
        f'<section aria-label="Summary"><div class="paper"><div class="cards">{"".join(cards)}</div>',
        f'<p class="verdict">{esc(c.verdict)}</p><p>The interval comes from a paired bootstrap '
        "over tasks: both runs played the same episodes with the same seeds, so task difficulty cancels out.</p></div>"
        "</section>",
        f'<section><h2>Episodes</h2><div class="paper">{outcomes}</div></section>',
        '<section><h2>Per axis</h2><p class="lede">Share of episodes solved at each level: A (blue) above B '
        '(orange), each with its 95% Wilson interval.</p><div class="paper">',
        _side_axes(c),
        "</div></section>",
        f'<section><h2>Per task</h2><div class="paper">{_delta_rows(c)}</div></section>',
        "<section><h2>Provenance</h2>",
        f"<details><summary>A: {esc(a.policy.name)}</summary>{_provenance(c.a)}</details>",
        f"<details><summary>B: {esc(b.policy.name)}</summary>{_provenance(c.b)}</details>",
        "</section>",
        f"<footer>{_method_note()}<p>Generated by FTBench {esc(__version__)} on {_generated()} from "
        f"<code>{esc(c.a.run.path.name)}</code> (A) and <code>{esc(c.b.run.path.name)}</code> (B).</p></footer>",
    ]
    return _page(f"{b.policy.name} vs {a.policy.name} · FTBench", "".join(body), notice)
