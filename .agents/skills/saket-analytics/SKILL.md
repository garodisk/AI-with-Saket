---
name: saket-analytics
description: Saket OS - results and costs. Use it for what performed best and why, results by topic, hook or look, entering LinkedIn or Substack numbers, the experiment, and what research or this month cost and what is left of the budget.
---

# Results and costs

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

| They want | Do |
|---|---|
| What did best, and why | `analytics report`. Give the numbers it has, at the same age and in the same place. Say when there are too few posts to compare, and that a difference doesn't show its cause |
| Numbers from LinkedIn or Substack | `analytics add <post> impressions=900 reactions=12`. The report says which are due, and when |
| The experiment | The report has at most one. `analytics accept <id>` after their yes, `analytics stop <id>` to end or decline it. One at a time |
| What today's research cost | `spending --period today --by run` |
| What this month cost, or what is left | `spending`. Add `--check` when they ask what the service itself says |
| Which service or workflow is the most expensive | `spending --by service` and `spending --by workflow` |

- "0 or not reported" isn't zero, and a number that is missing isn't zero either. Say which it is. Never fill one in.
- Reels are never compared with carousels.
- Keep money apart from use: "charged" is real money, and "would have cost through an API" is not. If a figure is listed as not known, say so and don't estimate it.
