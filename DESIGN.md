# FTBench design system

One set of tokens for the website (`site/`), the Starlight docs theme and the self-contained HTML report
(`ftbench report`). The look is Unidroid's orange-dark, the same as unidroid.ai and the Benchwright studio.
Dark only.

## Principles

1. **Evidence first.** Every number shows its uncertainty (± 95% interval) and links to where it came from.
2. **Calm surfaces, one accent.** Orange marks the one thing to do or notice on a screen, never decoration.
3. **Readable before dense.** 17 px body text, nothing below 14 px, line length at most 72 characters.
4. **Motion explains.** Animation shows a change of state or draws the eye to the hero, and stops under
   `prefers-reduced-motion`.

## Colour

Contrast ratios are WCAG 2.x, measured against `--bg-1` unless stated. All text tokens pass AA (4.5:1) on
`--bg-0` to `--bg-3`.

| Token | Value | Use | Contrast on bg-1 |
|---|---|---|---|
| `--bg-0` | `#0D0C0B` | Page edges, code blocks | |
| `--bg-1` | `#141311` | Page background | |
| `--bg-2` | `#1A1917` | Cards, table rows on hover | |
| `--bg-3` | `#22211E` | Raised panels, inputs | |
| `--line` | `#2C2A26` | Borders, dividers (not for text) | |
| `--text-1` | `#F3EFE6` | Headings, primary text | 16.2 |
| `--text-2` | `#B4ADA0` | Body secondary, table cells | 8.3 |
| `--text-3` | `#9A9285` | Captions, metadata | 6.0 (4.65 on `--line`) |
| `--accent` | `#E25B2A` | Fills only: primary button, active tab bar, bar charts. Text on it is `--bg-1` (5.1:1) | 5.1 |
| `--accent-text` | `#EC7C4A` | Orange text: links, the italic word in headlines | 6.7 |
| `--ok` | `#6FBF73` | Verified badge, success | 8.3 |
| `--warn` | `#E0B04B` | Self-reported badge, warnings | 9.3 |
| `--bad` | `#EF6F5E` | Errors, failed runs | 6.3 |
| `--info` | `#8FB3D9` | Neutral notes, "trusted mode" badge | 8.5 |

Badges are tinted backgrounds (`color-mix(in srgb, <status> 16%, var(--bg-2))`) with the status colour as text
and a 1 px border at 40%. Charts use `--accent` for the selected series and `--text-3` at 50% for the others.

## Typography

| Role | Font | Size / line height | Weight |
|---|---|---|---|
| Display XL (home hero) | Fraunces (opsz) | 64/68, 40/44 under 640 px | 600; emphasis italic in `--accent-text` |
| Display L (page title) | Fraunces | 44/50 | 600 |
| Heading 2 | Fraunces | 30/36 | 600 |
| Heading 3 | Atkinson Hyperlegible Next | 21/28 | 700 |
| Body | Atkinson Hyperlegible Next | 17/27 | 400 |
| Small, table | Atkinson Hyperlegible Next | 15/22 | 400 |
| Caption, label | Atkinson Hyperlegible Next | 14/20 | 600, `letter-spacing: .02em` |
| Code, digests, numbers in tables | JetBrains Mono | 14/22 | 400; `font-variant-numeric: tabular-nums` |

All three fonts are variable, OFL-licensed and self-hosted (no third-party font requests).

## Space, shape, layout

- Spacing scale (px): 4, 8, 12, 16, 24, 32, 48, 72, 96. Sections are 96 apart on desktop, 72 on mobile.
- Radius: 10 (inputs, badges), 14 (cards), 20 (hero media).
- Content width 1200 px with 24 px gutters; reading width 72ch.
- Breakpoints: 640, 960, 1280. Checked at 375, 768 and 1440.
- Elevation: no drop shadows on dark; raise with `--bg-2`/`--bg-3` and a `--line` border.

## Motion

- 150 ms for hover and press, 250 ms for panels expanding, `cubic-bezier(.2,.7,.2,1)`.
- Hover lift at most 2 px. Numbers do not count up.
- The hero steps through task diagrams and has a Pause button. Under `prefers-reduced-motion` it starts paused and
  all transitions are instant.

## Components

| Component | Notes |
|---|---|
| `Nav` | Wordmark "FTBench" + "by Unidroid"; links: Leaderboard, Benchmarks, Docs, Methodology; GitHub button. Sticky, blurred `--bg-1` at 85% |
| `Hero` | Display XL headline, one-line subtitle, primary + secondary button, `CodeBlock`, media on the right (stacks under 960 px) |
| `CodeBlock` | `--bg-0`, mono, prompt `$` in `--text-3` and not selectable, copy button with "Copied" state announced via `aria-live` |
| `StatStrip` | 3–4 numbers from data (never hard-coded), label under each |
| `FlowDiagram` | Inline SVG: Policy → brain-comm → Isolated sandbox → Report |
| `LeaderboardTable` | Semantic `<table>`, sortable headers (`aria-sort`), score as number ± CI plus an interval bar, axis mini-bars, badge, expandable row with `AxisBars` and `ProvenancePanel` |
| `AxisBars` | Per level: success-rate bar with the Wilson interval as a whisker; level name and episode count |
| `ProvenancePanel` | Digests shortened to 12 characters with copy, full value on hover/focus; the reproduce command |
| `SuiteCard` | Title, robot, task count, tiers, pins summary, "Run it" command |
| `TaskGallery` | Cards with a `Diagram`, filter chips (family, scene), keyboard-navigable, dialog with the larger view |
| `Diagram` | Top-down start layout as inline SVG: objects to move in `--accent`, containers and references in dashed `--info`, clutter in `--text-3`. No renders of bundle assets: their licences are unverified |
| `Badge` | verified (`--ok`), self-reported (`--warn`), trusted (`--info`) |
| `Callout` | note / warning, left border in the status colour |
| `Footer` | Links, licence, citation |

## Accessibility checklist

- WCAG 2.2 AA contrast (table above), visible 2 px `--accent-text` focus ring with 2 px offset.
- Skip link, landmarks, one `h1` per page, headings in order.
- Tables: `<caption>`, `scope` on headers, sort state in `aria-sort`.
- Every image has alt text that says what is shown (task instruction for gallery cards).
- Everything works by keyboard; no hover-only information.
