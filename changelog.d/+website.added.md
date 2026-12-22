The website (`site/`): home, leaderboard, benchmark pages with a diagram of every task, methodology and docs. The
leaderboard reads `leaderboard/<suite>/<slug>.json`; `ftbench submit <run>` checks a full-tier run and writes that file.
Pull requests recompute every score, interval and axis from per-task counts and compare all pins with the suite.
