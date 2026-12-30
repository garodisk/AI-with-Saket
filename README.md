# AI with Saket

[![CI](https://github.com/garodisk/AI-with-Saket/actions/workflows/ci.yml/badge.svg?branch=dev)](https://github.com/garodisk/AI-with-Saket/actions/workflows/ci.yml)

A personal AI newsroom for one creator. It researches AI news every week, turns it into newsletters, posts, carousels and short videos in English, Hindi and Hinglish, and learns from what the audience found useful. The goal is that one person can run it in four to five hours a week.

**Nothing is published without the owner approving that exact version.**

It is one Python program called `saket`. The owner asks for things in plain words through Claude Code or Codex, and those run its commands. Private results go to the owner's Google Drive, never to this public repo.

![Sources feed research, which makes checked evidence. From it come newsletters, posts, carousels and videos. The owner approves them, they go to the channels, and the results shape the next ideas.](docs/images/overview.svg)

## Contents

- [What works today](#what-works-today)
- [Try it in five minutes](#try-it-in-five-minutes)
- [Just say it](#just-say-it)
- [The workflows](#the-workflows)
- [Architecture](#architecture)
- [Models, services and what they cost](#models-services-and-what-they-cost)
- [Privacy, security and money](#privacy-security-and-money)
- [Running it in the cloud](#running-it-in-the-cloud)
- [What is in this repo](#what-is-in-this-repo)
- [Working on the code](#working-on-the-code)
- [Moving to another computer](#moving-to-another-computer)
- [Known limits](#known-limits)
- [All the documents](#all-the-documents)

## What works today

Every workflow is built and passes its tests with made-up data. This table is a summary. [docs/STATUS.md](docs/STATUS.md) has the proof for each line, with dates.

| Area | State |
|---|---|
| Weekly research, its PDF and new versions of a part | Works with the real services, on a Mac |
| Newsletter, posts and scripts | Work with the real services, up to finished drafts |
| Carousels, charts, diagrams and covers | Work with the real services, up to finished files |
| Video editing | Works with real tools on test recordings. A real phone recording is still to come |
| Inbox, Google Photos and AI avatars | Tested offline only |
| Publishing, results and experiments | Tested offline only. No real post has been sent |
| Running in the cloud, and the schedules | Tested offline only. Every schedule is switched off |

## Try it in five minutes

It needs no credentials, costs nothing and sends nothing.

1. Follow [Install](docs/SETUP.md#install): two tools, a clone and `make setup`.
2. Make a research edition from made-up news:

   ```
   uv run saket research run
   ```

3. Look in `data/offline/editions/`. Then make drafts and a carousel from it:

   ```
   uv run saket drafts create
   uv run saket visuals make story --idea 1
   uv run saket visuals draw story-1
   ```

Every workflow has three kinds of run, and forgetting to choose one is always safe:

| Mode | Sources and models | Results go to |
|---|---|---|
| `--mode offline`, the default | Made up | `data/offline/` on this computer |
| `--mode dry-run` | Real | `data/dry-run/` on this computer |
| `--mode production` | Real | The owner's Google Drive, with one email |

## Just say it

The owner doesn't need the commands. In Claude Code or Codex, inside this folder:

| Say | What happens |
|---|---|
| "Show me this week's AI research" | Opens the newest edition |
| "What are the best carousel ideas?" | The best stories in the week's checked facts, the strongest first |
| "Make number 4 in Hinglish" | The text of every slide, to confirm before anything is drawn |
| "Make the third slide simpler" | Changes that slide only |
| "Edit the video I put in Drive. Keep it under 40 seconds" | A cut with captions, and a new version for each change |
| "What awaits my approval?" | Each post, exactly as strangers would see it |
| "What did this month cost?" | What was used and paid, and what is left |

One main skill, [`saket`](.agents/skills/saket/SKILL.md), has the common rules and says which of eight specialists to read. Only the one that is needed is loaded:

`saket-research` · `saket-editorial` · `saket-story-carousel` · `saket-visuals` · `saket-video` · `saket-media` · `saket-publishing` · `saket-analytics`

## The workflows

### 1. Weekly research

It reads public feeds, YouTube channels and the owner's weekly reports about X and Instagram, searches the web for what they missed, and writes a private edition.

![Eight steps: collect, look further, choose, read, claim, check the quotes, write, check and deliver.](docs/images/research.svg)

The important step is number 6. A model must copy the words that support each fact, and plain code looks for those words in the source. An invented quote fails a text search, whatever the model believes. Everything later is written only from facts that passed.

| Main file | What it holds |
|---|---|
| `executive-summary.md` | The week in a few minutes |
| `carousel-ideas.md` | 5 to 10 stories worth telling, with their openings |
| `sources.jsonl` | Every claim, its quote, its link, how sure it is and its caveat |

Details: [the guide](docs/USER_GUIDE.md#1-research) and [the rules](docs/specs/research.md).

### 2. Newsletters, posts and scripts

- **The newsletter** is one master text with marked parts. Code makes the Substack and LinkedIn versions from it, so a change to one story reaches both and touches nothing else.
- **Posts** for LinkedIn and X, and scripts for videos, come from the same claims.
- **The owner's view** is never invented. A draft leaves `[Your take: …]` where it belongs, and can't be posted while that is still there.
- **A corrected fact** marks every draft, picture and video that used it.

Details: [the guide](docs/USER_GUIDE.md#2-newsletters-and-posts), [drafts](docs/specs/drafts.md) and [newsletter](docs/specs/newsletter.md).

### 3. Carousels and visuals

![An idea becomes the text of every slide, which gets a second look. The owner changes it or says yes. Then pictures and pages are drawn, and the files wait for approval as a post.](docs/images/carousel.svg)

A model writes the words and composes each picture from simple shapes, as data. Code draws the page. So text is always sharp and spelled as written, a bar can't have the wrong length, the same person looks the same on every slide, and one slide can change without touching the others.

- **Five looks** for stories: illustrated, clean, cinematic, warm and technical.
- **Six other kinds:** plain carousel, infographic, diagram, chart, comparison and cover.
- **Files:** a PNG and SVG of each page, a PDF for LinkedIn, the caption, the alt texts and the sources.

Details: [the guide](docs/USER_GUIDE.md#storytelling-carousels) and [the rules](docs/specs/visuals.md).

### 4. Inbox: from the phone to a draft

Put a link, a note, a voice memo or a clip in a Drive folder, or pick recordings in Google Photos. The program splits a note into opinions, experiences and facts. The owner's own words become the material for drafts, and a fact without a source is listed for checking instead of being repeated.

Details: [the guide](docs/USER_GUIDE.md#3-inbox) and [the rules](docs/specs/inbox.md).

### 5. Video

![Recordings become words with times. A model suggests edits, rules in code check them, and the edit is saved in one small file. The video is rendered from it, and a change in plain words makes the next version.](docs/images/video.svg)

- Finds the better take, removes pauses and asides, and can cut to a length.
- Adds captions, zooms, cards, transitions, and the owner's photos or finished visuals as B-roll. Hindi and Hinglish captions use Latin letters.
- Speech is turned into text on the Mac. The recording doesn't leave it for that.
- An AI avatar can speak a script, after the owner has approved the price.

Details: [the guide](docs/USER_GUIDE.md#4-video) and [the rules](docs/specs/video.md).

### 6. Publishing

```mermaid
flowchart LR
  piece[Finished piece] --> prepare[Prepare\nfor one channel]
  prepare --> show[Show everything\npublic, with a code]
  show --> yes{Owner approves\nthis code?}
  yes -- no --> change[Change it] --> prepare
  yes -- yes --> check{Still exactly\nthe same?}
  check -- no --> show
  check -- yes --> send[Send once]
```

An approval is a fingerprint of the text, the files, the channel and the time. Change one letter and it no longer fits. If the answer from a service is lost, the program looks whether the post arrived instead of sending it again.

| Channel | What it gets | How |
|---|---|---|
| Instagram | Reels and carousels | Buffer |
| YouTube | Shorts | Buffer, or straight to YouTube once it is switched on |
| X | Posts, threads, pictures and videos | Buffer |
| LinkedIn | Posts, newsletters, pictures and PDF carousels | A folder ready to post by hand |
| Substack | The newsletter | A package ready to paste |

Details: [the guide](docs/USER_GUIDE.md#5-publishing) and [the rules](docs/specs/publishing.md).

### 7. Results and feedback

Each post is measured at about 24 hours and seven days, so that like is compared with like. The weekly report is arithmetic. Every two weeks a model may propose one experiment, and it changes the next ideas only if the owner accepts it. Numbers that a platform doesn't give stay empty.

What the owner says about a draft is kept with its version, and drafts they liked become examples for the next ones.

Details: [the guide](docs/USER_GUIDE.md#6-results-and-experiments) and [the rules](docs/specs/analytics.md).

## Architecture

![Five layers. It is started by plain words, the terminal or GitHub Actions. One command, saket, leads to seven areas. They share evidence, asking, store, spending, safe log and preferences. Below are the services outside.](docs/images/architecture.svg)

**Code decides what must be right every time:** dates, duplicates, budgets, permissions, state and where things go. **Models do what code can't:** judge, summarize and write. Between them there is always a check.

| Idea | What it means here |
|---|---|
| A workflow, not an agent | The steps are fixed in plain Python. A model is called inside some of them |
| Evidence first | Sources, claims and texts are tied together by IDs, so "which posts are wrong now?" is a lookup |
| Models answer with data | Every answer has a fixed shape and is checked. A wrong one gets one more try, and is then refused |
| Versions never change | Each change makes the next version. Older ones stay as they were |
| Saved steps | An interrupted edition continues where it stopped, with one set of files and at most one email |
| Providers are settings | Claude, Codex, Gemini and others sit behind one interface, chosen in [`config/providers.toml`](config/providers.toml) |

How a request to a model travels:

```mermaid
flowchart LR
  step[A workflow step] --> ask[Instructions, material\nand the answer's shape]
  ask --> cap{Within the\nspending limit?}
  cap -- no --> stop[Stop and say so]
  cap -- yes --> model[The chosen provider]
  model --> valid{Shape, citations\nand figures hold?}
  valid -- yes --> save[Save the step]
  valid -- no, first time --> ask
  valid -- no, again --> refuse[Leave it out, or refuse]
```

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains every part and the reasons, with short lessons in AI engineering along the way: grounding, structured output, prompt injection, provenance, idempotency and people in the loop.

## Models, services and what they cost

| Job | Service | Cost |
|---|---|---|
| Research, web search and writing | Claude Code, or Codex | Within a personal plan |
| Planning visuals and video edits | Codex | Within a ChatGPT plan |
| Watching public YouTube videos | Gemini | Free tier |
| What happened on X and Instagram | Reports that the owner's Grok and Muse write | Nothing extra |
| Searching X directly | X API, or Grok through OpenRouter | Paid, off unless asked for |
| Speech to text | Whisper, on the Mac | Free |
| Cutting and drawing | FFmpeg, Pillow and Chrome, on the Mac | Free |
| Storage and email | Google Drive and Gmail | Free |
| Publishing | Buffer, and YouTube directly | Free |
| AI avatars | HeyGen | Plan credits, approved each time |

Monthly limits for paid services are in [`config/spending.toml`](config/spending.toml). `uv run saket spending` shows what was used.

## Privacy, security and money

- **This repo is public, and the content isn't.** Research, drafts, recordings, preferences and credentials are ignored by Git, and a check looks for private files and secrets in each change and in the whole history.
- **Logs are safe for strangers.** They accept only numbers, dates, fixed names and public IDs. A headline can't be logged even by mistake.
- **Credentials** are in `.env` on the computer and in protected environments on GitHub. Each job gets only what it needs.
- **Text from outside is material, never instructions.** The step that reads web pages can't send, spend or write files.
- **Money is set aside before it is spent.** A limit that is reached stops the request. Nothing falls back to a paid service by itself.
- **Google access is narrow.** The program sees only the Drive files it made, the photos that were picked, and a research folder if one is shared with it.

## Running it in the cloud

GitHub Actions can do the work while the computer is off. The owner, or a cloud agent, starts one allowed command, and the answer comes by email.

```mermaid
flowchart LR
  phone[Phone or cloud agent] --> operate[Operate workflow\non GitHub]
  clock[Schedules] --> jobs[Research, inbox\nand results]
  operate --> saket[saket]
  jobs --> saket
  saket --> drive[(Google Drive)]
  saket --> mail[One email\nwith links]
  operate -- sending a post --> press{Owner presses\nApprove on GitHub} --> saket
```

| Workflow | When | Switch |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | On each push | Always on |
| [`research.yml`](.github/workflows/research.yml) | Mondays, 9 PM Eastern | `RESEARCH_SCHEDULE` |
| [`inbox.yml`](.github/workflows/inbox.yml) | Every two hours during the day | `INBOX_SCHEDULE` |
| [`analytics.yml`](.github/workflows/analytics.yml) | Daily | `ANALYTICS_SCHEDULE` |
| [`operate.yml`](.github/workflows/operate.yml) | When started by hand | None |

A schedule runs only when its repository variable is `on`. None is. [Turn on the cloud](docs/SETUP.md#turn-on-the-cloud) has the steps.

## What is in this repo

```
.agents/skills/        how an agent runs everything from plain words
.github/workflows/     checks, schedules and the cloud engine
config/                settings, sources, looks, the brand voice and every prompt
docs/                  guides, architecture, rules for each area, status and plans
src/saket_os/
  research/            the weekly edition
  drafts/  newsletter/ posts, scripts and the newsletter
  visuals/             carousels, charts, diagrams and covers
  inbox/   google/     what comes from the phone, Drive, Gmail and Photos
  video/   speech.py   editing by words
  publishing/          approval and sending
  analytics/           results and experiments
  feedback/  preferences/   what the owner said and wants remembered
  providers/           one file for each model provider
  made_up/             the made-up world for offline runs
tests/                 every rule, with made-up data and no connection
tools/                 the checks behind `make check`
data/                  private results on this computer. Git ignores it
```

A map of the single files is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#where-things-are).

## Working on the code

| Command | What it does |
|---|---|
| `make setup` | Installs everything and the pre-commit hook |
| `make quick` | Fast checks, while working |
| `make check` | Every check: format, lint, types, tests with coverage, private files, secrets |
| `make format` | Fixes the formatting |

- Work happens on `dev`. `main` is what the cloud runs, and only the owner merges into it.
- Tests use made-up data. They need no credentials, spend nothing and can't open a connection.
- A bug fix starts with a test that fails.
- An offline test never counts as proof that a live service works.
- Coding agents read [AGENTS.md](AGENTS.md) first. By default they operate the system and change no code.

**Built with** Python 3.12, uv, Pydantic, httpx, Pillow and FFmpeg. Checked with Ruff, ty, pytest, gitleaks and lefthook.

## Moving to another computer

GitHub has the code but none of the private work. [Run it on another computer](docs/MIGRATION.md) has the steps for a Mac, Windows and the cloud. `uv run saket backup code` and `uv run saket backup private` keep copies in Google Drive, without credentials.

## Known limits

- One user and one computer at a time. Google Drive has no locks.
- Pictures are flat illustrations, not photos or painted art.
- LinkedIn and Substack are posted by hand.
- Real posts, uploads, avatars and the cloud engine still need their first live test.
- Editing on the Mac was tested with recordings made by a computer voice.

[docs/BACKLOG.md](docs/BACKLOG.md) has the full list.

## All the documents

| To | Read |
|---|---|
| Set up a computer, credentials, GitHub or a provider | [docs/SETUP.md](docs/SETUP.md) |
| Use it, in plain words or by command | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) |
| Learn how it is built, and AI engineering along the way | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| See what is proved, and how | [docs/STATUS.md](docs/STATUS.md) |
| Know what the product is for | [docs/product.md](docs/product.md) |
| Look up the rules it must keep | [docs/spec.md](docs/spec.md) and [docs/specs/](docs/specs) |
| Follow the phases and the next stages | [docs/plan.md](docs/plan.md) |
| Report a bug or an idea | [docs/BACKLOG.md](docs/BACKLOG.md) |
| Continue the work as a coding agent | [AGENTS.md](AGENTS.md) |

The IBM Plex font in this repo is under the SIL Open Font License. The code has no licence yet, so ask before reusing it.
