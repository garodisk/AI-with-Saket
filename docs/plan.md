# Implementation plan

How the product in `product.md` gets built, end to end. The phases below are the plan as approved: what each delivers, how it is proved and what could go wrong. For how things work now, read `spec.md` and `ARCHITECTURE.md`. For what is done, read `STATUS.md`.

**Order of delivery, changed by the owner on 28 December 2026:** build all eight phases on `dev`, tested offline with made-up data. Then add credentials, check each service live one at a time, merge what works and switch on the cloud runs, starting with research. Until then, a criterion that needs a live service stays open, and `STATUS.md` says so.

| Phase | What works at the end | Depends on | Goes live |
|---|---|---|---|
| 1. Harness | One command checks everything, on a Mac and on GitHub | Nothing | Merge to `main` |
| 2. Research edition | One command delivers a private edition to Drive, from a Mac or the cloud | 1 | Merge, then one cloud run started by hand |
| 3. Cloud schedule | The edition arrives every Monday, once, with the laptop closed | 2 | Merge, then the first Monday run |
| 4. Editorial drafts | Newsletter, LinkedIn and X drafts from an edition | 2 | Merge |
| 5. Content inbox | A link, note, voice memo or clip from a phone becomes a draft | 2 and 4 | Merge |
| 6. Video production | A recording or avatar becomes an editable, captioned video for review | 1, and 5 for clips from a phone | Runs on a Mac |
| 7. Publishing | An approved version reaches Instagram, YouTube and X once | 4 and 6 | One approved test post per platform |
| 8. Analytics | A private weekly report and one experiment every two weeks | 7, with real posts | Merge |

Phase 6 needs only Phase 1, so it can move earlier if video becomes more urgent.

## How we work

- **Branches:** `main` is what runs in the cloud, and `dev` is where work happens. Add another branch only for an experiment, a risky change or a large feature that would block `dev`.
- **Each phase:** design it in the spec, build, test, review and commit. Questions that were to be asked at the start of Phases 4 to 8 are answered with a sensible default, which the phase notes below name. Each default is a setting or easy to change.
- **Commits:** one per working milestone, on `dev`, with the checks passing.
- **Merges:** the owner merges `dev` into `main` through a pull request, after CI and a read-only review. A phase can merge in parts.
- **The owner decides:** merges, spending, publishing, new accounts and permissions. Everything else moves without waiting.

## Architecture and rules

- How it is built, the kinds of run, providers and security: `ARCHITECTURE.md` and `spec.md`.
- Switching providers, credentials and what the owner sets up: `SETUP.md`.
- **Building and running are separate sign-ins.** Claude Code or Codex on the Mac, signed in however the owner likes, builds the project. The product reads only its own `SAKET_…` settings, so changing one can't affect or bill the other.

## Phase 1: Harness

**Deliverables**

- `pyproject.toml` and `uv.lock`: Python 3.12, Ruff, ty, pytest and coverage.
- `make check`: formatting, linting, complexity of at most 15, types, secret scan of files and history, private-file guard, and every test with at least 80% coverage. It runs every check even after one fails.
- `make quick`: formatting, linting, types and the fast tests, in a few seconds. `make format` fixes formatting.
- `src/saket_os/`: the `saket` program, log-safe printing, the three kinds of run, provider settings, the `fake` provider, and the calculation of which edition a moment belongs to.
- `lefthook.yml`: before each commit, format and lint staged files, scan them for secrets and refuse private files.
- `.claude/`: a hook that blocks edits to `.env`, a hook that runs `make quick` when Claude finishes a turn that changed code, and a read-only `reviewer`.
- `.github/workflows/ci.yml`: secret scan first, then `make check`, on every push.
- `docs/spec.md`: a short index, plus the architecture and security rules as built.
- `.env.example`: names only.

**Order of work**

1. Project setup, the edition calculation and its tests, `make quick` and `make check`. *Commit.*
2. The secret scan, private-file guard and pre-commit hook, each shown failing on a made-up example. *Commit.*
3. Provider settings, the `fake` provider and log-safe printing. *Commit.*
4. Claude hooks and the reviewer. *Commit.*
5. CI, first real run, review, fixes. *Merge.*

**Success criteria**

| # | Criterion | Proof |
|---|---|---|
| 1.1 | `make check` passes on the Mac and on GitHub | Output, and a link to the CI run |
| 1.2 | It fails for a failing test, type error, complex function, low coverage, fake secret and forced-in private file | Each one tried in a throwaway folder, with its output |
| 1.3 | A commit with a fake secret is refused | The attempted commit |
| 1.4 | Edits to `.env` are blocked and to `.env.example` allowed | Hook tests |
| 1.5 | A failing check at the end of a turn is sent back once, then Claude can stop | Hook test |
| 1.6 | The edition is right just before and after Monday midnight in New York, and across both daylight saving changes | Unit tests |
| 1.7 | Changing a job's provider or sign-in needs only a settings change | A test that runs the same job through two settings |
| 1.8 | Only the chosen `SAKET_…` credential is passed on, the coding agent's own sign-in is never used, and a ChatGPT login is refused in GitHub Actions | Unit tests |
| 1.9 | The reviewer reports on the branch and has no tool that can change a file | Its report and its tool list |
| 1.10 | `offline` is the default and can only use the `fake` provider, and a paid key without a cap is refused | Unit tests |
| 1.11 | `make quick` takes under ten seconds on the Mac | Its timing |

**Risks**

- *Too much process for one person.* Two check commands, two Claude hooks and one subagent. Add another guard only after a mistake happens twice.
- *The guard gives false comfort.* It catches known file types and secret patterns, not private text pasted into a document. The review covers that.

## Phase 2: Research edition

**Deliverables**

- `saket research run`: collects, writes, checks and delivers one edition, in any of the three kinds of run.
- **Sources**, in this order, each usable without the next:
  1. Feeds, GitHub releases and company blogs listed in `config/sources.toml`, plus Claude's web search.
  2. YouTube: new videos from chosen channels, read with Gemini.
  3. X: posts found with Grok, up to the per-run limit.
- **An evidence record** for every item: stable ID, URL, author, date, what kind of source it is and what it supports.
- **The eight files:** `research.md`, `executive-summary.md`, `sources.jsonl`, `ideas.json`, `learning.md`, `experiments.md`, `trends.md` and `newsletter.md`.
- **A manifest:** edition ID, coverage, gaps, usage, cost, checksums and delivery state.
- **Edition tracking, from the first live delivery:** the edition's ID, progress, file checksums and delivery receipt are saved in Drive. Every run reads them first, so a repeat finishes or stops instead of delivering twice. It holds across fresh cloud runners.
- **Delivery:** one Drive folder per edition, then one Gmail alert with a link and no report content.
- `.github/workflows/research.yml`: started by hand only, until Phase 3 adds the schedule.

**How writing works**

The model works in short steps, each checked by code before the next: group items about the same event, choose the strongest, check each claim against its source, write the report, then derive the other files from it. Deriving them keeps eight files consistent and uses fewer tokens than writing each from scratch.

**Order of work**

1. Evidence records, feeds, duplicate removal and saved sample responses for tests. *Commit.*
2. The full pipeline on the `fake` provider, producing all eight files and the manifest in a local folder. *Commit.*
3. The `claude` provider. First real edition as a dry run on the Mac, which the owner reads and judges. *Commit.*
4. Google sign-in, edition tracking, Drive delivery and the Gmail alert, proved with a test file first. *Commit.*
5. YouTube through Gemini, then X through Grok. *Commit each.*
6. The `codex` provider, proved on the Mac on the same evidence. *Commit.*
7. Review, merge, then one approved cloud run. That run is the first live edition.

Steps 5 and 6 don't hold up step 7. If either is slow, the edition goes live without it and the summary shows the gap.

**Success criteria**

| # | Criterion | Proof |
|---|---|---|
| 2.1 | With the laptop closed, a cloud run delivers all eight files and a manifest to Drive, and one alert arrives | The run, and the owner opening the files |
| 2.2 | Every cited source ID exists in `sources.jsonl`, and every published claim has one | A check that fails the edition otherwise |
| 2.3 | The owner checks ten claims against their sources and finds none made up | The owner's note |
| 2.4 | The summary takes about five minutes to read, and thin evidence gives a shorter report with the reason | A length check and a thin-evidence test |
| 2.5 | A source that is down, empty or out of credit leaves a visible gap and doesn't stop the edition | A test for each source |
| 2.6 | With no usable evidence, there is no edition and the alert says so | Test |
| 2.7 | A second run for the same week resumes or stops, and never creates a second edition or alert | Tests that interrupt every step |
| 2.8 | Instructions hidden in a source can't change the destination, spending or files outside the working folder | Tests with planted instructions |
| 2.9 | The public log contains no source text, draft text or private link | A test that searches the output for planted text, and a read of the real log |
| 2.10 | The same evidence goes through `claude` and `codex` with only settings changed | Both outputs, from the Mac |
| 2.11 | Tokens, minutes and cost are recorded for each run | The manifest |
| 2.12 | Two live runs for the same week leave one folder, one set of files and one alert | A real repeat run in the cloud |
| 2.13 | A cloud run signs in to Google with nobody present, and still can more than seven days after the first sign-in | Two real runs, at least eight days apart. The second may fall in Phase 3 |

**Risks**

- *The edition doesn't fit the subscription's limits.* Measured in step 3, before anything is scheduled. Options are fewer sources, a smaller model for grouping, or API access.
- *Subscription rules change.* Anthropic documents plan tokens for CI, but has discussed changing how this use is counted. Switching to `auth = "paid_key"` is a settings change.
- *Google sign-in stops working after a week.* A "personal mode" app should avoid the seven-day expiry. Criterion 2.13 proves it. Until then, a failed sign-in must show clearly in the run.
- *Grok fetches more posts than asked.* The per-run limit may only be approximate. The real limit is the prepaid balance, with automatic top-up off.
- *YouTube reading is a preview feature.* Treat its notes as a summary, not a transcript. Check quotations before using them.

## Phase 3: Cloud schedule

**Deliverables**

- Monday at 21:00, `America/New_York`, in `research.yml`, covering the seven days before.
- A second start later that evening. It does nothing if the edition was delivered and finishes the job if not, because GitHub can delay or drop scheduled runs.
- The last covered time for each source, added to the edition tracking from Phase 2.
- Then, as a separate merge, a light daily collection. It catches items that drop out of short feeds and gives trends comparable measurements.

**Order of work**

1. Last covered times, and one run at a time. *Commit.*
2. The Monday schedule and the later start. Review, *merge*, and watch the first Monday run.
3. Daily collection and catch-up. *Merge* after one good Monday.

**Success criteria**

| # | Criterion | Proof |
|---|---|---|
| 3.1 | A Monday edition arrives with no one starting it and the laptop closed | The first scheduled run |
| 3.2 | The start is 21:00 New York time in winter and summer | GitHub's timezone setting, and edition tests for both |
| 3.3 | A late, repeated, overlapping or failed run still gives one edition and one alert for the week | Tests, and one real repeat run |
| 3.4 | An edition started by hand earlier on Monday is completed that evening, without overwriting the owner's edits or sending a second alert | Test |
| 3.5 | A run that fails on a new runner resumes from Drive | A real run stopped on purpose |
| 3.6 | A failed edition sends an alert that says what failed | A forced failure |
| 3.7 | After a missed day, the next collection covers the gap | Test |

**Risks**

- *Drive has no real locking.* GitHub allows one run at a time in a group, and only `main` can deliver. Don't deliver from a Mac while a cloud run is active.
- *GitHub turns off schedules in a public repo after 60 days without activity.* Note it in the spec, and check for a missing edition in the Phase 8 report.
- *A Monday run competes with the owner's own Claude use.* The later start retries after limits recover.

## Phase 4: Editorial drafts

- **Delivers:** a Substack newsletter of 600 to 900 words, a LinkedIn version, four LinkedIn posts and at least six X options, all from one edition. That covers a week of LinkedIn and X at the agreed rhythm. Each draft names its audience and format, so Phase 8 can compare them. A brand voice skill holds the tone and banned habits.
- **Done when:** every fact in a draft traces to the edition; correcting a source marks the drafts that used it; no draft claims the owner tried or saw something they didn't supply; the owner publishes one real newsletter after light editing.
- **Risks:** drafts that sound generic. Collect samples of the owner's writing first, and compare drafts with them.
- **Decided for now:** drafts are Markdown and text files. The owner edits them directly or asks for a change in plain words. Writing samples are an optional private file in storage, never in the repo.

## Phase 5: Content inbox

- **Delivers:** a Drive folder that a phone can share to. Links are verified, notes and voice memos become drafts that keep the owner's opinion separate from facts, and clips wait for Phase 6.
- **First step:** share a file from the phone into Drive and prove that an unattended cloud run can find and open it, before building anything else.
- **Done when:** a link, a typed note, a voice memo and a clip each reach the right place without a research edition; the same file is never handled twice; a half-uploaded file is left alone.
- **Risks:** `drive.file` probably can't see files added from a phone, and the wider permission can read the whole Drive. Test the narrow options first.
- **Decided for now:** the narrow Drive permission first, and reading all of Drive only if the phone test needs it. faster-whisper on the machine itself, so audio never leaves it. A look every two hours during the day.

## Phase 6: Video production

- **Delivers:** a local command, built and run with Codex, that makes vertical videos for Reels and Shorts, three to four a week. It covers:
  - **Presenter:** a real recording, or a HeyGen avatar made from an approved script. The owner chooses each time.
  - **Captions:** English, and Hindi or Hinglish in Latin letters, with a list of approved spellings.
  - **Pictures:** animated explanations from reusable templates, screen recordings and B-roll.
  - **An editable project:** cuts, captions, graphics and timing stay separate, so any of them can change without starting again. It comes with a clean master, a captioned video, a cover, a transcript and a list of edits.
  - **Changes in plain words:** "keep 'usually' and replace the picture at 0:12 with my demo" makes a new version.
- **AI video:** HeyGen first. Muse and Seedance are optional, and chosen in settings like any other provider. All are paid or limited, so each use shows its price and asks first.
- **Built in three parts:** real recordings with captions and plain-word changes, then animated explanations and B-roll, then avatars.
- **Done when:** one English and one Hinglish recording keep their meaning, names and numbers; Hindi captions use Latin letters; qualifying words such as "unless" survive the cut; originals are never changed; a plain-word change alters only what it names and keeps the earlier version; the project can be reopened and edited; an avatar request never spends without approval; real recordings work with every paid service off.
- **Risks:** Hinglish transcription quality and speed on the Mac. Test two or three real clips before building anything around a tool.
- **Decided for now:** faster-whisper for speech, FFmpeg for cutting and Pillow for captions and cards, all on the Mac and free. HeyGen needs a price per minute and a limit in `config/video.toml`, and approval for each video. Muse and Seedance stay planned until HeyGen proves too limited.

## Phase 7: Publishing

- **Delivers:** approval of an exact version for an exact destination, then a Buffer draft or scheduled post for Instagram, YouTube and X. LinkedIn and Substack get ready-to-paste copy. One switch pauses everything.
- **Done when:** nothing unapproved can be sent; any change cancels its approval; a timeout or restart never posts twice; one approved test post reaches each platform.
- **Risks:** a double post after a timeout. Check Buffer's queue before trying again. Platform rules on AI-made media may need a label.
- **Decided for now:** approval is a command on the Mac, and pieces arrive in Buffer as drafts, which can be checked and published from a phone.

## Phase 8: Analytics

- **Delivers:** results at about 24 hours and seven days, a private weekly report, and one proposed experiment every two weeks. The report compares audiences (general public, professionals, engineers) and formats, languages and presenters, and shows progress against the weekly rhythm.
- **Done when:** the report compares posts of the same age on the same platform, shows sample sizes and missing data, and changes nothing about future content until the owner accepts it.
- **Risks:** small samples read as facts. Buffer won't cover posts made by hand on LinkedIn or Substack, so those numbers are entered by hand or left out.
- **Decided for now:** views on Instagram and YouTube, impressions on X and LinkedIn, and opens on Substack, in `config/analytics.toml`. The first experiment is proposed once there are results.

## After the eight phases: making it good

Three steps on `dev`, agreed on 2026-12-28. Each ends with tests, a review and updated guides.

| Step | Delivers | Done when |
|---|---|---|
| 1. Better research | A wider source list, posts on X found before the stories are chosen, video lengths and limits, Instagram through a file, labels for opinions and forecasts, a coverage table, and monthly limits on spending | A live edition is clearly more useful to the owner than the baseline made before this step, and its real cost fits the limits |
| 2. Easier to use | One operator skill for Claude Code and Codex, a private memory of the owner's preferences, and optional short daily briefs | The owner runs a week in plain words |
| 3. Better video and results | Several takes, zooms, transitions, B-roll, and results by topic, hook and format | The owner publishes videos made this way, and compares them |

Scheduled cloud runs stay off until one run in the cloud has succeeded.

## The next stages

Agreed on 2026-12-29, in this order, on `dev`. Each ends with tests, `STATUS.md`, a push and a green CI run.

| # | Stage | What was there | What it adds |
|---|---|---|---|
| 1 | (Built) Versions, and a new look at one part. Reports by Grok and Muse | Saved steps, checksums, `-r2` editions, Muse's report | No finished edition is changed any more, one pointer and a history, `research refresh`. X from Grok's report, with paid searches off |
| 2 | Visual engine (built) | Cards for videos | Templates for carousels, diagrams, charts, comparisons and covers, as SVG, PNG and PDF, with their source, credits and alt text |
| 3 | Private weekly PDF (built) | Drive and a plain alert | One designed PDF in the edition's folder, sent by email with five highlights |
| 4 | Newsletter package (built) | One Markdown draft for each place | One master with parts, `my-take.md`, preview text, a deep dive, a LinkedIn and a Substack version with previews and numbered images, and changes to one part only |
| 5 | Operator and developer modes (built) | One skill, `AGENTS.md` | Operating is the default and changes no code, setting or Git history. Developing is asked for. The skill covers all workflows and says what works where |
| 6 | One cloud engine (built, not tried live) | Three workflows, started by hand or on a schedule | Production jobs can be started on GitHub Actions from Claude Code or Codex in the cloud, which then need no production credentials. Each job gets only its own secrets. It reports state, cost, errors and Drive links. Proved before any schedule is on |
| 7 | From the phone to a finished video (built, except the cloud) | Inbox, and editing with takes, captions, cuts and cards | Recordings and photos chosen by the owner in Google Photos, by name from Drive, or attached. Several recordings for one project. The finished files, a manifest and the edit itself in Drive. Zooms, transitions and B-roll. Checked on a Mac and on a cloud computer |
| 8 | Channel rules and YouTube | Buffer, and approval of exact content | What each channel takes, images on posts, YouTube directly |
| 9 | Gemini images | Spending limits and records | A paid key of its own with $5 a month, for covers and illustrations. Waits for the owner's credit |
| 10 | Feedback (built) | Lasting preferences | What the owner said about each version, kept apart from lasting preferences |
| 10b | Release hardening (built, waits for the owner's merge) | An audit of everything on `main` | Its findings reproduced, fixed and tested offline, or in `BACKLOG.md`. The locks on GitHub written down as steps in `SETUP.md`. Nothing live was used |
| 11 | Acceptance | Offline tests | One video from idea to approval request, and one text-only piece, on the Mac and in the cloud with the Mac off. A table of what works where |

## Left out on purpose

MCP servers, a database, a dashboard, a vector store, containers, a queue, and more than one subagent. Each can be added when real use shows the need.
