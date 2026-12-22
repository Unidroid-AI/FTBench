---
title: Contributing
description: Where to report problems and how to send changes.
---

- **Problems and ideas:** [open an issue](https://github.com/Unidroid-AI/FTBench/issues). Attach `outcome.json` and the
  last lines of the logs. Read them first and remove anything private.
- **Security:** do not open a public issue. Follow
  [SECURITY.md](https://github.com/Unidroid-AI/FTBench/blob/main/SECURITY.md).
- **Code:** [CONTRIBUTING.md](https://github.com/Unidroid-AI/FTBench/blob/main/CONTRIBUTING.md) has the setup, the checks
  and the rules.
- **Results:** see [Submit a result](/FTBench/submit/).

## This website

It lives in `site/` and needs Node.js 22.23 or newer.

```bash
cd site
npm ci
npm run data     # checks the leaderboard and writes the data and generated pages
npm run dev
```

`npm run data:sample` fills the leaderboard with made-up entries, for work on the design.
