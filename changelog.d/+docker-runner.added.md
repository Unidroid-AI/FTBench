`ftbench run`: evaluates a policy in two containers, following the Unidroid validator's isolation and failure rules, and writes `ftbench-result.json` with the score, success rate and 95% interval, per-axis breakdown and provenance. Failures are classified as setup (exit 2), policy (exit 3) or evaluation (exit 4). Adds the `brain-minimal` image, the hold and zero policy examples and Docker integration tests.
Tiers can shorten episodes with `max_episode_steps` (never on a leaderboard tier); `tabletop-v1:smoke` now runs every
task once with 48-step episodes, so a first end-to-end check takes minutes instead of hours.
`ftbench run --sandbox-env KEY=VALUE` passes extra variables (for example glibc `MALLOC_*` tuning) to the sandbox; such runs are not leaderboard-eligible.
