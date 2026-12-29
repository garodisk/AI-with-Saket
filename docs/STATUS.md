# Status

**Now:** all eight phases are on `main`, tested offline. Nothing is scheduled and nothing has been published. On `dev`, the improvements in `plan.md` are under way: research has made its first real edition, and the operator skill is built.

## Next steps

In this order. Whoever takes over, person or agent, starts at the first one that isn't done.

1. **Finish the research check.** Compare the baseline edition with the improved one: sources, claims, gaps, minutes, tokens and cost (backlog 22). Both are in `data/` on the Mac that made them, and not in Git. On another computer, make one with `uv run saket research run --mode dry-run`.
2. **Try X again,** once the owner has put the Bearer Token in `.env`: `uv run saket research x --mode dry-run --searches 1`. It costs a few cents. Compare the price with X's console (backlog 23).
3. **See videos watched in a real edition:** `manifest.json` lists none of them as a gap.
4. **Google:** `uv run saket google test` for the email and a delivered file. Then the owner follows [the research folder](SETUP.md#the-research-folder), and `uv run saket research instagram-look` must find Muse's report.
5. **Codex for creative video editing,** with `gpt-6.3-astra` on the ChatGPT plan. Claude stays the provider for research and writing.
6. **HeyGen through MCP** (backlog 33). Check the sign-in, the avatar and the voice. Ask before using any credits.
7. **Publishing:** Buffer for Instagram, LinkedIn and X, then YouTube directly (backlog 25). Every test post needs the owner's approval.
8. **The rest of steps 2 and 3 in `plan.md`,** then the cloud (backlog 31). The merge to `main` and the weekly schedule are the owner's.

Update this list in the same commit as the work.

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
| 1. Research edition | **Live-verified** 2026-12-28 | One baseline edition in a dry run on a Mac: 12 minutes, 12 stories, 87 claims with quotes from 19 sources, 3 claims dropped, 25 ideas and no charge. Still needed: one with every source, and the owner's opinion |
| 1. Weekly schedule in the cloud | Offline-tested | Google sign-in, GitHub secrets and a merge |
| 2. Newsletters and posts | Offline-tested | A real edition, and the owner's opinion of the drafts |
| Plain words: the operator skill and preferences | Offline-tested | Every command it names exists. The owner still has to run a week with it in Claude Code, and once in Codex |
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
| Codex command, `subscription` | **Live-verified** 2026-12-28 | Two short questions with a ChatGPT plan, on its usual model and on `gpt-6.3-astra`: about six seconds each. `paid_key` is offline-tested |
| Own sign-in kept apart from the coding agent's | **Live-verified** 2026-12-28 | With the empty home folder the product uses, both tools say they aren't signed in, on a Mac |
| Gemini, YouTube videos | **Live-verified** 2026-12-28 | Two public videos of about two minutes with a free key: notes with times, about 95 seconds each, 5,500 tokens for each minute of video. A limit beyond the video's end is harmless |
| Instagram, from another tool's report | Offline-tested | Muse's real report of 2026-12-28 was imported by hand: all 20 posts were recognized with their creators. The normal sign-in can't see Muse's folder: tried with a real request, answered 404. Still needed: this report in an edition, and the [research folder](SETUP.md#the-research-folder) shared with its reader |
| YouTube Data API, lengths and views | **Live-verified** 2026-12-28 | From a Mac: 137 videos of the week from the followed channels, 50 of them chosen, with their lengths and no gaps |
| X API, searching posts | **Live-verified** 2026-12-28 | Seven searches of ten posts, with likes, reposts, replies, quotes, bookmarks and views. $0.93 by our count, which charges for each author too. Still to be compared with X's console |
| OpenRouter, Grok's X search | **Live-verified** 2026-12-28 | One real search: 7 posts, all cited, in 43 seconds for $0.115. Writing through OpenRouter is offline-tested |
| Grok directly, X search | Offline-tested | Needs a key. Not needed while OpenRouter is used |
| Google sign-in, Drive and Gmail | **Live-verified** 2026-12-28 | A file was written to Drive and read back, and Gmail accepted an email. Still needed: a run more than a week after signing in |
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

## What the live runs must still prove

1. Google still lets an unattended run in after more than seven days.
2. The public log of a cloud run really has nothing private in it.
3. A week's edition from the cloud, with the same quality as one from the Mac.
