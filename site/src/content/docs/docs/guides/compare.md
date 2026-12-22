---
title: Compare two policies
description: Paired comparison on identical episodes.
---

Run both policies on the same tier, then:

```bash
ftbench compare ftbench-runs/<baseline> ftbench-runs/<new>
ftbench compare ftbench-runs/<baseline> ftbench-runs/<new> --format html
```

All differences are *new minus baseline*.

| Line | How to read it |
|---|---|
| Score difference | With a paired 95% interval. If it contains 0, the runs do not show a clear difference |
| McNemar p-value | Looks only at episodes that exactly one policy solved. Small means that split is unlikely to be chance |
| Identical episodes | How many episodes played out exactly alike. Many of them between different policies is a warning sign |

## Refusals

`compare` stops when the two runs did not play the same episodes: different suites, tiers, pins or episode lists. That
is deliberate, because a difference between such runs has no clear meaning.

## No clear difference?

That does not prove the policies are equal. The suite may be too small to tell them apart. Use the `full` tier: the
`smoke` tier has a third of the episodes and cuts them short.
