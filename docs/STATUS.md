# Status

**Now:** the hardening after the audit of 2026-12-29 is merged, with backups and the guide for [other computers](MIGRATION.md). Both are offline-tested. Nothing is scheduled and nothing has been published. Research, writing and visuals work with the real services on a Mac. The cloud, publishing and avatars still need their first live test.

## Next steps

In this order. Whoever takes over, person or agent, starts at the first one that isn't done.

1. **The owner reads both editions** and says which is more useful (backlog 22). The improved one is in Drive as `editions/2026-12-28`. Each scheduled job needs a repository variable set to `on`, and none is.
2. **Compare the X price with the console** (backlog 23), and set the OpenRouter key's own limit to $5. It is $10 now.
3. **Google service account:** the owner follows [the research folder](SETUP.md#the-research-folder), and `uv run saket research reports` must find Muse's report and Grok's. The next ones come on 4 January 2027. What Grok calls its file, and how it writes it, is known only then.
4. **A real recording for the video workflow:** two or three takes from the owner's phone. Editing decisions are made by Codex on the ChatGPT plan. Claude stays the provider for research and writing.
5. **HeyGen through the plan** (backlog 33) is built. The owner chooses an avatar and approves the credits for one short test. Then the mixed kind of video, with the editing by Codex.
6. **The cloud engine and the phone:** both are built (stages 5 to 7 in `plan.md`). The engine can be tried once the secrets are on GitHub.
7. **Publishing:** Buffer for Instagram, LinkedIn and X, then YouTube directly (backlog 25). Every test post needs the owner's approval.
8. **The first cloud test:** first the [locks on GitHub](SETUP.md#turn-on-the-cloud), which don't exist yet, then the secrets, one run started by hand, then the weekly schedule and the cloud's research folder (backlog 31). The switches are the owner's. Gemini images (stage 9 in `plan.md`) wait for a key with billing.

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
| 1. Research edition | **Live-verified** 2026-12-28 | Two editions of the same week on a Mac. Baseline: 12 minutes, 12 stories, 87 claims from 19 sources, no charge. Improved, with every source: 51 minutes, 15 stories, 199 claims from 75 sources, about $1.28. Still needed: the owner's opinion |
| What it cost: `spending` and `research estimate` | **Live-verified** 2026-12-28 | The month's record is in Drive. X's own count (70 posts) and OpenRouter's ($0.46) equal ours. One small Claude request recorded its model, tokens, time and API price. Still needed: a whole edition recorded as it runs, because the first one was entered afterwards from its own saved counts |
| 1. Revisions, and a new look at one part | **Live-verified** 2026-12-29 | A new look at where the news came from, on the real edition: 5.4 minutes instead of 51, six more sources, 186 claims instead of 154, no charge. The files it didn't touch are the same, and so is the older edition. The other parts are offline-tested |
| 1. The weekly PDF | **Live-verified** 2026-12-29, on a Mac | 50 pages from the real edition in 20 seconds, with the reading list by Claude on the plan, no charge. Still needed: the email with it attached, and the owner's opinion |
| 1. Weekly schedule in the cloud | Offline-tested | The locks and secrets on GitHub, and one good run by hand |
| 2. The newsletter | **Live-verified** 2026-12-29, up to a finished package | One issue from the real edition in 1:49 minutes with a cover and three pictures, by Claude and Codex on the plans, no charge. Tried on a copy: rough words became a perspective that adds nothing, an exact sentence stayed exact, and changing one story in 10 seconds left the others the same. Both versions and every picture were copied to Drive, and all files there have the same checksums. Still needed: the owner's opinion, and one issue published by hand |
| 2. Posts and scripts | **Live-verified** 2026-12-29 in a dry run | Claude wrote four LinkedIn posts and six X posts from the real edition in 44 seconds, no charge and no paragraph dropped. A post with a place left for the owner's view was refused, changed on request, and then stopped at the request for approval. Still needed: the owner's opinion of them |
| Visuals: carousels, diagrams, charts | **Live-verified** 2026-12-29 | Two carousels, a diagram, a chart and a table from the real edition, with Codex on the ChatGPT plan: 14 to 33 seconds each, no charge. Changing one page of six left the other five the same. In English, Hindi and Hinglish. Still needed: the owner's opinion, and a photo on a real cover |
| Visuals: storytelling carousels | **Live-verified** 2026-12-29, as files | A story of eight slides from the real edition with Codex on the ChatGPT plan: eight minutes, no charge. Every slide was looked at. What it showed was fixed: a line that a layout dropped, headings that all began with "OpenAI says", one slide more than asked, and doubts left after one correction. Three samples in three looks followed, one in Hinglish, about eight minutes each. Looking at them led to corrected wording, and one sentence was made exact from the original article. Offline-tested only: the owner confirms the text of every slide before anything is drawn. The next story is its first real use |
| Ideas for carousels | **Live-verified** 2026-12-29 | Ten from the real edition's claims in under two minutes on the Claude plan, each with its sources, three in Hinglish and two in Hindi. A weekly edition that makes them itself is offline-tested |
| Skills: one router and eight specialists | **Live-verified** 2026-12-29, on the Mac | Codex and Claude Code each chose the right skill and command for nine plain sentences, and neither took "I trust you" for an approval. Not tried in the cloud |
| Carousels and pictures as posts | Offline-tested | Prepared from the real story in a dry run, which can't send. Missing: one approved carousel through Buffer. Its fields come from Buffer's documentation |
| Plain words: the operator skill and preferences | Offline-tested | Every command it names exists. The owner still has to run a week with it in Claude Code, and once in Codex |
| 3. Recordings and photos from Google Photos | Offline-tested | The owner turns on the Picker API and signs in. Then one real photo and one real video |
| 3. Inbox | Offline-tested | A test that a cloud run can see a file sent from the phone, then one real item of each kind |
| 4. Video from one or more recordings | **Live-verified** 2026-12-29 with a computer's voice | Three made-up recordings became one video of 15 seconds in 29 seconds, with the real speech program (its small model) and Codex on the plan, no charge: the better take was used and moved to its place, and an aside went. Smaller captions took 5 seconds of thinking and 1.4 of drawing. Then two made-up phone recordings, one English and one Hinglish, went the whole way in a dry run with the large speech model and Claude: noted in the inbox, cut, changed on request, delivered to a practice folder, and stopped at the request for approval. Each took about a minute and a half. Its first try wrote "AI" wrong in the captions, which the word list in `config/speech.toml` fixed. Still needed: two or three real recordings, one of them in Hinglish, that the owner judges, and a project copied to the real Drive |
| 4. Video with an AI avatar | Offline-tested | The owner's choice of avatar, and approval of the credits for one test video |
| 5. Publishing | Offline-tested | One approved test post for each channel |
| Backups, and taking turns between computers | Offline-tested | One backup of the code in Drive that is read back the same. Then two computers that really try to publish at once |
| Windows with WSL2 | Planned | The steps in [MIGRATION.md](MIGRATION.md) followed once on a real laptop |
| 6. Feedback | Offline-tested | Real posts that are a week old, and a Buffer key that may read results |

## Services

| Service | State | Evidence, or what is missing |
|---|---|---|
| Reading public feeds and pages | **Live-verified** 2026-12-28 | 85 of 86 feeds, from a Mac. The one that was empty, Inc42, had answered earlier the same day. Before that, 16 of 16 sampled articles |
| Claude Code command, `subscription` | **Live-verified** 2026-12-28 | A whole edition on a Mac with the version before the improvements: 29 answers in 12 minutes, no charge beyond the plan. `paid_key` is offline-tested |
| Codex command, `subscription` | **Live-verified** 2026-12-28 | Two short questions with a ChatGPT plan, on its usual model and on `gpt-6.3-astra`: about six seconds each. `paid_key` is offline-tested |
| Own sign-in kept apart from the coding agent's | **Live-verified** 2026-12-28 | With the empty home folder the product uses, both tools say they aren't signed in, on a Mac |
| Gemini, YouTube videos | **Live-verified** 2026-12-28 | Three videos watched in a real edition, and two failed: the free tier was too busy (503). One of them worked later, on the fourth try, after more than 11 minutes. An edition now tries twice and then names the gap |
| Instagram, from Muse's report | **Live-verified** 2026-12-28, by hand | Imported by hand: all 20 posts were recognized with their creators, and 24 posts and notes are cited in an edition. The normal sign-in can't see the folder: tried with a real request, answered 404. Still needed: the [research folder](SETUP.md#the-research-folder) shared with its reader |
| X, from Grok's report | Offline-tested | No real report has been seen yet |
| YouTube Data API, lengths and views | **Live-verified** 2026-12-28 | From a Mac: 137 videos of the week from the followed channels, 50 of them chosen, with their lengths and no gaps |
| X API, searching posts | **Live-verified** 2026-12-28 | Seven searches of ten posts, with likes, reposts, replies, quotes, bookmarks and views. X counts 70 posts, like us. $0.93 by its price list. The amount in X's console is still to be compared |
| OpenRouter, Grok's X search | **Live-verified** 2026-12-28 | One real search: 7 posts, all cited, in 43 seconds for $0.115. Writing through OpenRouter is offline-tested |
| Grok directly, X search | Offline-tested | Needs a key. Not needed while OpenRouter is used |
| Google sign-in, Drive and Gmail | **Live-verified** 2026-12-28 | An edition of eight files was delivered to Drive and read back the same, and Gmail accepted its alert. Still needed: a run more than a week after signing in |
| GitHub Actions: checks | **In use** | [CI runs](https://github.com/garodisk/AI-with-Saket/actions/workflows/ci.yml?query=branch%3Adev) |
| Speech to text on a Mac | **Live-verified** 2026-12-28 | Real model, with sentences spoken by the computer in English and Hindi. A real voice memo is still to be tried |
| FFmpeg cutting, captions and cards | **Live-verified** 2026-12-28 | Real files on a Mac: sound and picture stayed within 0.05 seconds across nine cuts. HDR and turned recordings were made for the test, not taken with a phone. HDR keeps its brightness when converted |
| HeyGen, reading through the plan | **Live-verified** 2026-12-28 | Signed in through Codex on a Mac. The private avatars, the cloned voice and the credits left were listed, and no credits were used |
| HeyGen, ordering a video | Offline-tested | Through the plan: approval of credits. Through the API: a key and money |
| Buffer: reading its channels | **Live-verified** 2026-12-29 | The key works. YouTube, X and Instagram are connected, LinkedIn isn't yet |
| Google Chrome, PDF and PNG | **Live-verified** 2026-12-29 | On a Mac, about a second a file, without a network. GitHub's runners have it too, which isn't tried yet |
| Feedback for each version | Offline-tested | The owner's first words about real pieces |
| Commands in the cloud (`Operate`) | Offline-tested | The locks and secrets on GitHub, the environment `publishing`, and one run that is looked at signed out. Whether each cloud agent may start a workflow is unknown |
| YouTube: uploading straight there | Offline-tested | The owner's sign-in, and one approved private upload. Its fields come from Google's documentation of December 2026 |
| Buffer: uploads, posts and results | Offline-tested | An approved test post. Its guide and its reference disagree in places: see `BACKLOG.md` |
| Drive, large files | **Live-verified** 2026-12-29, small ones only | A file sent in a resumable upload came back the same. A break in the middle is offline-tested |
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
| Hardening | An audit's findings, each reproduced before it was fixed. Offline: `test_refresh.py`, `test_publishing.py`, `test_newsletter.py`, `test_inbox.py`, `test_video_takes.py`, `test_photos.py`, `test_avatar.py`, `test_cloud.py`, `test_workflows.py`, `test_injection.py`. Joining takes in another order needs 0.57 GB for a minute of video at any length tried, where half a minute needed 2.4 GB before. Open: everything that needs GitHub's own settings, Google Photos, HeyGen or Buffer |
| Since the merge | Two independent reviews of everything new found 14 important problems, on 2026-12-29: in what a public log may show, in facts that were corrected, in the owner's own edits and in the newsletter's sources. All are fixed, each with a test that fails on the old code or a check of the real thing. The reviews read code and ran nothing |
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
