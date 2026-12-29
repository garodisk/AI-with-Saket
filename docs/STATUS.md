# Status

**Now:** all eight phases are built on `dev` and tested offline. No model, Google, Buffer or HeyGen has been used with a real credential yet. Next come the credentials, a live check of each service, and a merge to `main`.

## What the words mean

| Word | Meaning |
|---|---|
| **Planned** | Not built |
| **Offline-tested** | Built, and passes tests with made-up data and stand-ins for services. It may still fail with the real service |
| **Live-verified** | Worked with the real service, on the date given |
| **In use** | Live-verified, merged to `main` and switched on |

## Workflows

| Workflow | State | What is missing for the next step |
|---|---|---|
| 1. Research edition | Offline-tested | A Claude credential, for a dry run the owner reads |
| 1. Weekly schedule in the cloud | Offline-tested | Google sign-in, GitHub secrets and a merge |
| 2. Newsletters and posts | Offline-tested | A real edition, and the owner's opinion of the drafts |
| 3. Inbox | Offline-tested | A test that a cloud run can see a file sent from the phone, then one real item of each kind |
| 4. Video from a recording | Offline-tested | Two or three real recordings, one of them in Hinglish, that the owner judges |
| 4. Video with an AI avatar | Offline-tested | A HeyGen key, a price per minute and approval for one test video |
| 5. Publishing | Offline-tested | A Buffer key, and one approved test post for each channel |
| 6. Feedback | Offline-tested | Real posts that are a week old, and a Buffer key that may read results |

## Services

| Service | State | Evidence, or what is missing |
|---|---|---|
| Reading public feeds and pages | **Live-verified** 2026-12-28 | 85 of 86 feeds, from a Mac. The one that was empty, Inc42, had answered earlier the same day. Before that, 16 of 16 sampled articles |
| Claude Code command, `subscription` | **Live-verified** 2026-12-28 | A whole edition on a Mac with the version before the improvements: 29 answers in 12 minutes, no charge beyond the plan. `paid_key` is offline-tested |
| Codex command, `subscription` and `paid_key` | Offline-tested | The same |
| Own sign-in kept apart from the coding agent's | **Live-verified** 2026-12-28 | With the empty home folder the product uses, both tools say they aren't signed in, on a Mac |
| Gemini, YouTube videos | Offline-tested | Needs a key. Google's documentation shows this request without a YouTube example, so test it first |
| Instagram, from another tool's report | Offline-tested | Muse's real report of 2026-12-28 was imported by hand: all 20 posts were recognized with their creators. The normal sign-in can't see Muse's folder: tried with a real request, answered 404. Still needed: this report in an edition, and the [research folder](SETUP.md#the-research-folder) shared with its reader |
| YouTube Data API, lengths and views | **Live-verified** 2026-12-28 | From a Mac: 137 videos of the week from the followed channels, 50 of them chosen, with their lengths and no gaps |
| X API, searching posts | Offline-tested | The first try was refused with 401, because the value wasn't a Bearer Token. Still to be measured: what one search really costs, and whether authors are charged |
| OpenRouter, Grok's X search | **Live-verified** 2026-12-28 | One real search: 7 posts, all cited, in 43 seconds for $0.115. Writing through OpenRouter is offline-tested |
| Grok directly, X search | Offline-tested | Needs a key. Not needed while OpenRouter is used |
| Google sign-in, Drive and Gmail | Offline-tested | The sign-in works, and a folder was made in the real Drive on 2026-12-28. Still needed: a delivered file, an email, and a run more than a week later |
| GitHub Actions: checks | **In use** | [CI runs](https://github.com/garodisk/AI-with-Saket/actions/workflows/ci.yml?query=branch%3Adev) |
| Speech to text on a Mac | **Live-verified** 2026-12-28 | Real model, with sentences spoken by the computer in English and Hindi. A real voice memo is still to be tried |
| FFmpeg cutting, captions and cards | **Live-verified** 2026-12-28 | Real files on a Mac: sound and picture stayed within 0.05 seconds across nine cuts. HDR and turned recordings were made for the test, not taken with a phone. HDR keeps its brightness when converted |
| HeyGen | Offline-tested | Needs a key and money |
| Buffer: channels, uploads, posts and results | Offline-tested | Needs a key. Its guide and its reference disagree in places: see `BACKLOG.md` |
| Drive inbox folder | Offline-tested | The app can see its own folder in the real Drive. Whether it sees a file that a phone or Muse adds is still open: see `BACKLOG.md` |
| GitHub Actions: research, inbox and analytics | Offline-tested | Can only be tried from `main` |

## Proof by criterion

Numbers are from `plan.md`.

| # | Result |
|---|---|
| 4 | Offline: `test_drafts.py`. Every citation exists and every figure is in a cited claim, a correction marks the right drafts, and phrases that claim an experience are removed unless the owner said so. A sentence with no citation and no figure can't be checked by code, so it is listed for the owner. Open: one real newsletter, published by the owner after light editing |
| 5 | Offline: `test_inbox.py`. A link, a note, a voice memo and a clip each reach the right place, nothing is handled twice and an unfinished file waits |
| 6 | Offline: `test_video.py` and `test_avatar.py`. Words that change the meaning survive, originals stay the same, a request changes only what it names, and an avatar is never ordered without approval or twice. An independent review found nine problems, all fixed with tests. Open: one real English and one real Hinglish recording |
| 7 | Offline: `test_publishing.py`. Nothing goes out without approval of that exact content, every kind of change ends the approval, and a lost answer, a restart or a second command doesn't post twice. An independent review found three problems, all fixed with tests. Open: one approved test post on each platform |
| 8 | Offline: `test_analytics.py`. Posts are compared only at the same age in the same place, small groups and missing numbers are named, and nothing reaches the next ideas until it is accepted. An independent review found seven problems, all fixed with tests. Open: a report on real posts |
| 1.1 to 1.11 | Done. `make check` on a Mac and in CI, `test_checks.py`, `test_hooks.py`, `test_editions.py`, `test_providers.py`, `test_credentials.py`, `test_settings.py`, and two reviews |
| 2.2, 2.4, 2.5, 2.6, 2.7, 2.8, 2.11 | Offline: `test_research.py` |
| 2.9 | Offline: `test_cli.py`. The real log is still to be read |
| 2.10 | Offline: `test_providers.py`. The live comparison needs both credentials |
| 2.1, 2.3, 2.12, 2.13 | Need live runs |
| 3.2, 3.3, 3.4, 3.6, 3.7 | Offline: `test_editions.py`, `test_workflows.py`, `test_research.py` |
| 3.1, 3.5 | Need live runs |

## What the first live runs must prove

1. A week's edition fits the plan's limits, and how long it takes.
2. Claims survive the quote check often enough. A high `claims_dropped` means the prompts need work.
3. Google still lets an unattended run in after more than seven days.
4. The public log really has nothing private in it.
