# Leaderboard entries

One file per policy: `<suite>/<slug>.json`, written by `ftbench submit`. Add yours with a pull request that changes
nothing else; a check refuses it otherwise. Every pull request also runs `python scripts/export_site_data.py --check`,
which recomputes the score, intervals and axes from the per-task counts and compares every pin with the suite.

- A new entry is **self-reported**.
- A maintainer re-runs the same image and policy and adds the `verified` block. The re-run must score within 0.02.
- A new suite version gets its own folder; old boards stay.

See https://unidroid-ai.github.io/FTBench/submit/.
