# Changelog

<!-- towncrier release notes start -->

## 0.1.0 (2026-12-24)

The first release.

### Added

- **`tabletop-v1`**, the first suite: 60 language-conditioned tasks for a Franka arm in Isaac Lab 3.0. The benchmark
  bundle, simulator image, evaluator and task code are pinned by digest or commit. The `smoke` tier plays every task once
  with short episodes; the `full` tier plays 180 full episodes and is the one the leaderboard uses. On an RTX A6000 a full
  run took 58 minutes for a policy that holds still and 94 minutes for a pi0.5 policy.
- **`ftbench run`** evaluates a policy in its own container, with no network and a read-only root. It writes the score,
  success rate, breakdown by axis and a record of exactly what ran. Exit codes tell a setup problem (2), a policy problem
  (3) and an evaluation problem (4) apart.
- **`ftbench doctor`, `login`, `suites` and `pull`** check the machine and fetch a suite. Bundles come from Unidroid
  BenchHub, checked against the suite's sha256, or from a local folder or archive.
- **`ftbench policy`** creates a policy from four templates (`blank`, `torch`, `openpi-remote`, `gr00t-remote`), pins its
  weights, checks it in about a minute without the simulator, and fetches ready policies.
- **`ftbench report` and `ftbench compare`** print to the terminal or write Markdown, JSON or one self-contained HTML
  file. Scores have a 95% bootstrap interval over tasks. `compare` pairs two runs episode by episode and refuses runs
  that did not play the same episodes.
- **`ftbench submit`** checks a full run and writes a leaderboard entry for a pull request.
- **The website**: leaderboard, a page and task diagrams for each suite, methodology and documentation.
