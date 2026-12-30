---
name: saket-research
description: Saket OS - the weekly AI research edition. Use it for this week's report or PDF, AI news of the last days, looking again at X, Instagram, YouTube or the first sources, Grok's and Muse's reports, and versions of an edition.
---

# Research

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

| They want | Do |
|---|---|
| This week's report | Look first: `research versions`. If there is one, read it. If not, say so and ask before `research run`: it takes up to 40 minutes. `--new-revision` makes it again, only when they ask. Then read `executive-summary.md` in the edition's folder and tell them the main points, the gaps and the cost |
| One part renewed: X, Instagram, YouTube, the news since then, or where the news came from | `research refresh x`, or `instagram`, `youtube`, `news`, `first-sources`. It makes a new edition next to the old one. Then offer to make the newsletter again. X itself is only searched with `--paid`: show the amount from `--estimate` and ask first |
| The week as one PDF, or by email again | `research pdf`. With `--email` it goes to their own address, so only when they ask for the email. It is private: never offer it as the newsletter |
| Which versions there are, or to go back | `research versions`, `research use <edition>` |
| Whether Grok's or Muse's report has come | `research reports`. If it is late, `research run` again adds it |
| What to ask Muse for | `research instagram-prompt` prints the request, for Reels and carousels |
| A practice edition in Drive | `research to-drive <edition>`, without `--mode`. It also sends them the email with the PDF, if it is the week's first |
| What is new in the last day or two | `research latest --hours 48`. Pick the 5 to 8 that matter to them, say why, and link each. These are headlines, not checked claims: say so |
| What the next edition will cost | `research estimate`. It is what the limits allow for one run, not a forecast |

`research.md` has the depth, `ideas.json` 20 to 30 ideas, `carousel-ideas.md` stories for carousels, and `sources.jsonl` every claim with its source.
