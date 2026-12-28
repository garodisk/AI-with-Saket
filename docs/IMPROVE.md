# Improve the harness

Do this at Deploy, after the review fixes and before the merge.

1. List what went wrong: review findings, the owner's corrections, bugs the checks missed and flaky tests.
2. For a mistake that has happened twice, add the smallest guard. Prefer an automatic check to a written rule, and show that it fails on the old mistake.
3. Remove anything out of date. Keep `AGENTS.md` short.
4. Record open tradeoffs, and what the first live run must prove, in `docs/STATUS.md`.
5. Improve this file.
