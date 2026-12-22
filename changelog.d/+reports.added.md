`ftbench report` and `ftbench compare`: terminal, Markdown, JSON and self-contained HTML reports. The score gets a
95% bootstrap interval over tasks; `compare` pairs two runs of the same suite tier episode by episode and reports
the score difference with a paired-bootstrap interval, an exact McNemar test and the number of identical
episodes, and refuses runs that did not play the same episodes. `ftbench run --report` writes the HTML report
when a run finishes. `scripts/reference_stats.py` checks the statistics against numpy and scipy.
