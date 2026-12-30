# FTBench design system

One set of tokens for the website (`site/`), the Starlight docs theme and the self-contained HTML report
(`ftbench report`). Pages are dark. Results sit on light panels. There is no light theme.

## Principles

1. **Evidence first.** Every score shows its 95% interval and links to where it came from.
2. **Results are on paper.** A light panel means "this was measured". Nothing else gets one.
3. **Readable before dense.** 18 px body text, nothing below 15 px on the website, at most 72 characters a line.
4. **Made-up numbers say so.** Sample and example data carry a label on the page, next to the number.
5. **Nothing moves by itself.**

## Colour

The tokens live in `src/ftbench/report/theme.py`; the exporter writes them to the site. Both sets use the same names, and
everything inside `.paper` takes the light set, so a component needs no second version. A test holds every text colour
to 4.5:1 and every mark to 3:1 on the backgrounds it is used on. The last column is the contrast on `--bg-1`,
dark / light.

| Token | Dark page | Light panel | Use | Contrast |
|---|---|---|---|---|
| `--bg-0` | `#0D0C0B` | `#EDE8DD` | Code blocks |  |
| `--bg-1` | `#141311` | `#F3EFE6` | Page, or the panel itself |  |
| `--bg-2` | `#1A1917` | `#F3EFE6` | The band behind the hero diagram |  |
| `--bg-3` | `#22211E` | `#E7E1D5` | Secondary buttons, notes, inputs |  |
| `--line` | `#3A372F` | `#CFC8BA` | Dividers (not for text) |  |
| `--text-1` | `#F3EFE6` | `#141311` | Headings, primary text, the floor mark | 16.2 / 16.2 |
| `--text-2` | `#B4ADA0` | `#5A544A` | Body text | 8.3 / 6.5 |
| `--text-3` | `#9A9285` | `#5A544A` | Captions, hollow squares | 6.0 / 6.5 |
| `--accent` | `#E25B2A` | `#B03F14` | Fills: primary button, the start band, marks | 5.1 / 5.1 |
| `--accent-text` | `#EC7C4A` | `#B03F14` | Orange text: links, the italic word in headlines, scores | 6.7 / 5.1 |
| `--ok` | `#6FBF73` | `#256B29` | Success | 8.3 / 5.7 |
| `--warn` | `#E0B04B` | `#7A4F00` | Warnings in the report | 9.3 / 6.2 |
| `--bad` | `#EF6F5E` | `#B3261E` | Errors, failed runs | 6.3 / 5.7 |
| `--info` | `#8FB3D9` | `#2F5F9A` | Policy A in a comparison | 8.5 / 5.7 |

- Commands stay dark on a light panel, and the primary button stays `#E25B2A` with `#141311` text.
- In a comparison A is blue and B is orange. Squares are filled for B, blue for A, black for both, hollow for neither.
- Counts that are not results (what the tasks ask for) use the neutral text colours, not the accent.
- The logo is Unidroid's pinwheel, the only place its four colours appear.
- Printing uses a third set, `PRINT_TOKENS`.

## Typography

| Role | Font | Size (desktop, phone) | Weight |
|---|---|---|---|
| Home headline | Fraunces | 104, 46 | 600; emphasis italic in `--accent-text` |
| Page title | Fraunces | 76, 42 | 600 |
| Large heading | Fraunces | 60, 38 | 600 |
| Heading 2 | Fraunces | 44, 32 | 600 |
| Task instruction | Fraunces | 30, 24 | 500 |
| Heading 3 | Atkinson Hyperlegible Next | 20 | 700 |
| Body | Atkinson Hyperlegible Next | 18 | 400 |
| Captions, table heads | Atkinson Hyperlegible Next | 16 | 400, 600 |
| Commands, digests | JetBrains Mono | 15 | 400 |

All three fonts are variable, OFL-licensed and self-hosted (no third-party font requests). The report is one file that
opens offline, so it names the same fonts and falls back to the system's.

## Space, shape, layout

- Content is at most 1200 px wide with 24 px gutters. Sections are 120 to 144 px apart, 72 to 88 on a phone.
- Radius: 6 (panels, code), 10 (buttons, inputs), 22 (pills). No shadows, no borders around panels.
- Lists of facts are rows with a line between them, not cards.
- Checked at 390, 820, 1000, 1440 and 2200 px.

## Motion

- 150 ms for hover and press. Nothing plays by itself and numbers do not count up.
- Under `prefers-reduced-motion` every change is instant.

## Components

| Component | Notes |
|---|---|
| `SiteHeader` | Logo, Benchmarks, Leaderboard, Docs, Methodology, GitHub. On a phone a `<details>` menu that works without JavaScript |
| `ScoreMark` | A line from 0 to 1, a band for the 95% interval, a bar for the score, a thin tick for the floor (an arm that never moves) |
| `Squares` | One square per episode or task, with counts in words beside it |
| `Diagram` | See below |
| `Board` | Semantic `<table>`, sortable headers (`aria-sort`). A row opens to its axes, its provenance and the command to repeat it; the first is open. Cards under 900 px. The last row is the floor |
| `EmptyBoard` | What a suite shows before its first entry |
| `Facts` | Name and value rows, digests shortened to 12 characters with a copy button |
| `CodeBlock` | Command with a copy button; "Copied" is announced via `aria-live` |
| `Badge` | Verified is a full circle with a check, self-reported an empty one: the shape says it, not the colour |

## Task diagrams

Every picture on the site is a task's start layout, drawn from the positions and sizes in `tasks/` by
`site/src/lib/diagram.ts`. The same code draws the pages, the closing picture and the social cards.

- Orange is to be moved, blue is a container or a reference, wood-brown is to be left alone. The robot stands at the
  bottom edge.
- Large diagrams name the objects, with short names from `site/src/suites/names.json`. A name inside a container is that
  container's own or that of something in it. An object to leave alone goes unnamed when there is no room.
- No photos or renders of bundle assets: their licences are unverified.

## Adding a suite

Write `site/src/suites/<suite>.json`: its texts, scene names, measured floor and run times, and the tasks to show. The
export stops with a message when it, a scene name or an object's short name is missing. Pages, counts and the switch on
the leaderboard then follow from the data.

## Accessibility checklist

- WCAG 2.2 AA contrast, and a 3 px `--text-1` focus ring with 3 px offset.
- Skip link, landmarks, one `h1` per page, headings in order.
- Tables: `<caption>`, `scope` on headers, sort state in `aria-sort`.
- Every diagram has alt text that says what is on the table.
- Everything works by keyboard; no hover-only information. Targets are at least 44 px, links in text excepted.
- Lighthouse scores of at least 95 in every category, on phone and desktop (`npm run lighthouse`).
