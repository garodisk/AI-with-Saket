# User guide

How to use each workflow, with the actual commands. Set up first with [SETUP.md](SETUP.md). [STATUS.md](STATUS.md) says which parts have been proved with real services.

## Three kinds of run

Every command takes `--mode`:

| Mode | What happens |
|---|---|
| `--mode offline` (the default) | Made-up data. Free, no credentials. Use it to see what a command does |
| `--mode dry-run` | Real sources and models. Results stay on this computer in `data/dry-run/` |
| `--mode production` | The real thing. Results go to Google Drive, with one email |

Forgetting `--mode` is always safe.

## 1. Research

### Make an edition

```
uv run saket research run --mode dry-run
```

You see one line of counts, such as:

```
edition outcome=delivered headlines=209 events=9 claims=48 claims_dropped=5 gaps=2 files=8 …
```

Open `data/dry-run/editions/<Monday's date>/`:

| File | Use it for |
|---|---|
| `executive-summary.md` | Start here. Five minutes, with what is missing at the end |
| `research.md` | The depth behind it, with doubts listed at the end |
| `ideas.json` | 20 to 30 ideas, and a shortlist of five |
| `newsletter.md` | The base for the newsletter |
| `learning.md`, `experiments.md`, `trends.md` | What to study, try and watch |
| `sources.jsonl` | The proof: every source, its claims and the exact words |
| `manifest.json` | Counts, gaps, usage and cost |

In the cloud, open **Actions**, **Research**, **Run workflow**. It works from the GitHub app on a phone too. The email links to the Drive folder.

### Check a claim

Each fact ends with a link and an ID such as `s-1a2b3c4d5e`. Find that ID in `sources.jsonl` to see the words the claim rests on. "Interpretation" marks a paragraph with no source.

### Run it again

| You want | Do this |
|---|---|
| To finish a run that stopped | The same command. Finished steps are read back, not paid for again |
| To see if this week is done | The same command. It says `outcome=already_delivered` |
| A second version of this week | Add `--new-revision` |

You can edit any delivered file. A later run never overwrites your version.

### Change what it reads

Edit `config/sources.toml`. For a YouTube channel, open its page, view the page source and search for `channel_id`:

```toml
[[feeds]]
name = "A channel you like"
url = "https://www.youtube.com/feeds/videos.xml?channel_id=UC…"
kind = "video"
```

Try it with `uv run saket research collect --mode dry-run`, which needs no credentials. Amounts are in `config/research.toml`, prompts in `config/prompts/`, and the voice in `config/voice.md`.

### If something is odd

| You see | It means |
|---|---|
| `outcome=no_evidence` | Nothing could be supported, so there is no edition. Check the gaps in `manifest.json` |
| `kept_edits=1` | A file you changed was left as it is |
| Many `claims_dropped` | The model quoted loosely. A few are normal. If most are dropped, try another model |
| A gap for a feed that "no longer listed the start of the period" | It publishes a lot. Daily collection covers it |

## 2. Newsletters and posts

You need a finished edition. Leave out `--mode production` to practise on made-up data.

### Write the week's drafts

```
uv run saket drafts create --mode production
```
```
draft edition=2026-12-28 newsletters=2 linkedin_posts=4 x_posts=6 wanted=12 paragraphs_dropped=0
```

In the cloud this happens by itself after the weekly edition. The files are in `drafts/<edition>/`: start with `overview.md`. It also lists every paragraph that names no source, because the program can't check those. If fewer posts arrive than wanted, some couldn't be supported or were too long. Run it again to fill the gaps.

### Turn an idea into a video script

Look in `ideas.json`, count to the idea you like, and say its number and language:

```
uv run saket drafts script 3 --language hinglish --mode production
```

You get seven first lines, two of them recommended, what to show, what to say and one question.

### Change a draft

| You want | Do this |
|---|---|
| To edit it yourself | Change the file. Your text is what gets published |
| To ask for a change | `uv run saket drafts revise linkedin-2 "Shorter, and start with the price" --mode production`. The old version stays |
| To say you tried something | Put it in the request: `… revise x-1 "Say that I tried it on Monday and it missed two invoices"`. Otherwise the system refuses to claim it |
| To read it in the terminal | `uv run saket drafts show linkedin-2 --mode production` |

`[Your take: …]` marks a place for a personal line. Fill it in or delete it.

### Correct a fact

Find the claim's ID in `sources.jsonl`:

```
uv run saket drafts correct c-1a2b3c4d5e --text "The free plan ends in March" --mode production
```

The list that follows shows which drafts are now `outdated`. Revise each one, for example with "Use the corrected claim". Use `--withdraw` instead of `--text` if the claim is simply wrong.

### Make it sound like you

Put a few pieces of your own writing in one text file outside this folder, then save them privately:

```
uv run saket drafts samples ~/Documents/my-writing.md --mode production
```

General rules belong in `config/voice.md`, which is public.

## 3. Inbox

Send something from your phone, and find drafts for it a little later.

### Send something

Share it to your inbox folder in the Google Drive app:

| You have | Send |
|---|---|
| A link worth a post | A text file or a Google Doc with only the link |
| A thought | A text file or a Google Doc. Add links for any facts |
| A voice memo | The recording. English, Hindi or a mix |
| A clip | The video. It waits for [video](#4-video) |

To practise without Google, put files into `data/inbox/` and use `--mode dry-run`. On a Mac, voice memos need `uv sync --extra transcribe` once. The first memo downloads a speech model of about 1.6 GB.

### Handle it

In the cloud this happens every two hours during the day. To do it now, open **Actions**, **Inbox**, **Run workflow**, or on your Mac:

```
uv run saket inbox run --mode production
```
```
inbox drafted=2 waiting_for_video=1 nothing_to_use=0 unsupported=0 failed=0
```

### Read the result

`uv run saket inbox list --mode production` gives each item's name, such as `inbox-2026-12-28-04490750`. In Drive:

- `inbox/<name>/summary.md` has what you think, what the links say, and facts to check first because nothing supports them.
- `drafts/<name>/` has a LinkedIn post, two X posts and a script. Change how many in `config/inbox.toml`.

Everything in [section 2](#2-newsletters-and-posts) works on them. Add `--edition <name>`:

```
uv run saket drafts revise x-1 "Say it as a question" --edition inbox-2026-12-28-04490750 --mode production
```

### If something is odd

| You see | It means |
|---|---|
| `nothing_to_use=1` | Your note had only facts without a source. `uv run saket inbox show <name> --mode production` says which |
| `failed=1` | It is tried again, three times in all. An outage or a used-up plan doesn't count as a try. `show` gives the reason. After fixing it, `uv run saket inbox retry <name> --mode production` |
| Nothing happens | The file is less than five minutes old, or the program can't see it. `uv run saket inbox look --mode production` counts what it sees |

## 4. Video

Runs on your Mac. Once, for speech to text: `uv sync --extra transcribe`. The first video downloads a speech model of about 1.6 GB.

Use `--mode dry-run` or `--mode production` with your own recordings. The only difference is where scripts and inbox clips come from: your computer or Drive. Videos always stay on your Mac.

### Make a first cut

```
uv run saket video new ~/Movies/talk.mov --name wrong-plan --mode dry-run
```
```
video project=wrong-plan version=1 seconds=38.4 cuts=6 pictures=2
/…/data/dry-run/video/wrong-plan/v1
```

In that folder, look at `review.md` first: it lists every word that was cut, longer silences that went, and words to check. A sentence that the speech model missed shows up there as a silence. Then watch `captioned.mp4`.

- A clip you sent from your phone: use its inbox name instead of a file, with `--mode production`.
- Without `--mode`, only a made-up recording works. That is for trying it out.
- No model at all: add `--plain`. You get fillers, repeats and pauses cut, and English captions.

### Ask for changes

```
uv run saket video revise wrong-plan "keep 'usually', and cut the last sentence" --mode dry-run
```
```
- kept "usually"
- cut "Okay that's it."
```

More that you can ask for:

| You want | Say |
|---|---|
| A caption fixed | "Write Codex instead of codecs" |
| A card | "Show a card from 0:10 to 0:15 with three points: price, privacy, export" |
| A cover title | "Cover title: Pay later" |
| No captions | "Turn captions off" |

Each request makes a new version, and the old ones stay. `--from 2` starts from version 2 again. A spelling that is always wrong belongs in `[captions.spelling]` in `config/video.toml`.

### Show your own pictures

```
uv run saket video add wrong-plan ~/Movies/demo.mov --mode dry-run
uv run saket video revise wrong-plan "replace the picture at 0:12 with demo" --mode dry-run
```

### Use an AI avatar

This costs money each time, and needs [HeyGen](SETUP.md#heygen).

1. `uv run saket video avatar --choices --mode production` lists avatars and voices. Put your choice and HeyGen's price per minute in `config/video.toml`.
2. Make a script, as in [section 2](#turn-an-idea-into-a-video-script), and edit it until you approve it.
3. `uv run saket video avatar script-3 --mode production` shows the words and the estimate, and orders nothing.
4. The same command with `--approve-usd 2` orders that one video. If it stops halfway, run it again: it never orders twice.

The result is a normal project that you can revise.

### If something is odd

| You see | It means |
|---|---|
| `Speech to text isn't installed` | Run `uv sync --extra transcribe` |
| `Nothing was changed`, with a reason | The request would cut a word that changes the meaning, or names something that isn't there. To cut such a word on purpose, quote it: `cut 'usually'` |
| `FFmpeg couldn't finish` | `ffmpeg-error.txt` in the project's folder has the reason |
| `… isn't where it was` | A recording moved. `video add` it again from its new place |
| Wrong words in captions | Try a larger model in `config/speech.toml`, or correct them with a request |

## Give feedback in plain words

Open the project in Claude Code or Codex and say what you want. Both read `AGENTS.md`, which tells them how to handle it.

| You say | What happens |
|---|---|
| "Add the Mistral blog to research" | It changes `config/sources.toml`, tests the feed, and shows you the change |
| "The newsletter is too formal" | It asks whether that is for this issue or from now on. From now on means a change to `config/voice.md` |
| "Spend at most 50 cents a run on X" | It changes `config/providers.toml` |
| "The summary missed the biggest story" | A line in `BACKLOG.md` with what you saw, then a fix with a test |
| "I'd like alerts on WhatsApp" | A request in `BACKLOG.md`, and a plan before any building |

A change to settings is a normal change to the project: it is checked, committed to `dev` and reaches the cloud when you merge it to `main`. Spending, publishing and new permissions always wait for your yes.
