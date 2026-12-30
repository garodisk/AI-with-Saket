# User guide

How to use each workflow, with the actual commands. Set up first with [SETUP.md](SETUP.md). [STATUS.md](STATUS.md) says which parts have been proved with real services.

## Just say it

You don't have to remember any command below. Open this folder in Claude Code or Codex and say what you want:

- "Make this week's research report" or "What happened in AI in the last 48 hours?"
- "Turn this article into a LinkedIn post", with the link
- "Make that script less technical" or "Remember that I like short openings"
- "Edit my latest recording into a 40-second Reel"
- "Show me everything that waits for my approval" or "What did best last month?"

Both tools read the same instructions in `.agents/skills/`: `saket` first, then the one for the job, such as `saket-story-carousel`. They run the commands in this guide for you. In Claude Code you can also start with `/saket`. They show you the exact post, channel and time and ask for a yes before anything is published, and show the price before anything that costs money.

### What it remembers

"Remember…" and "from now on…" save a **preference**, after you confirm its wording. Every edition, draft and post text written later follows it. What you ask for in the moment still comes first, and no preference changes what counts as a fact.

```
uv run saket preferences add "End LinkedIn posts with one question" --mode production
uv run saket preferences list --mode production
uv run saket preferences remove p-1 --mode production
```

They are private: in your Drive for `production`, and in `data/dry-run/` for `dry-run`. The two are separate. General rules that anyone may read belong in `config/voice.md`.

### What you liked

Every change you ask for is kept with its piece. You can also say "I like this one" or "too stiff". Drafts you liked become examples for the next ones.

```
uv run saket feedback add linkedin-2 "short and concrete" --liked --mode production
uv run saket feedback list --mode production
```

## Three kinds of run

Every workflow command takes `--mode`:

| Mode | What happens |
|---|---|
| `--mode offline` (the default) | Made-up data. Free, no credentials. Use it to see what a command does |
| `--mode dry-run` | Real sources and models. Results stay on this computer in `data/dry-run/` |
| `--mode production` | The real thing. Results go to Google Drive, with one email |

Forgetting `--mode` is safe, except for the commands without such a choice. The three that end in `to-drive` always write to your real Drive, and the one for research also sends its email if it is the week's first. `saket setup` and `saket edition` only look. `saket google` always uses your real Google account. `saket publish pause` and `resume` insist that you say the mode.

### With your computer off

Your Mac has the credentials, so an agent on it does everything. An agent in the cloud has none. It starts the same commands on GitHub, which has its own, and you get the answer by email with the Drive links and the cost.

```
uv run saket cloud where                        # can commands run here?
uv run saket cloud commands                     # what GitHub may run
uv run saket cloud start newsletter revise story-3 "Shorter"
uv run saket cloud status                       # the last runs and how they ended
```

Without an agent: on GitHub or in its app, open **Actions**, **Operate**, **Run workflow**, and enter the command without `saket`. Set it up once with [Turn on the cloud](SETUP.md#turn-on-the-cloud).

- **Publishing:** `publish send <post> --code <code>` waits until you press **Approve** on GitHub.
- Nothing that costs money can be started there: no avatars, no paid search.
- Only one runs at a time. If two are waiting, GitHub drops the older one, so start the next when one has ended.
- Don't work with `--mode production` on your Mac during a run. Drive has no locks.

**What works where.** "Built" means tested offline only.

| | Mac: Claude Code or Codex | Your Mac from the phone (Codex Remote) | Claude Code or Codex in the cloud | GitHub alone (app or website) | ChatGPT with Drive |
|---|---|---|---|---|---|
| Weekly edition | Works | Same as the Mac | No. It has a workflow of its own | Built | Reads it |
| Newsletter, posts, changes | Works | Same as the Mac | Built, through GitHub | Built | Reads them |
| Carousels and visuals | Works, drawn from Codex's words | Same as the Mac | Built, from Claude's words | Built | Looks at them |
| Voice notes, links, recordings from Drive | Built. Real recordings are untried | Same as the Mac | Built, through GitHub | Built | No |
| Google Photos | Built. Needs your sign-in | Same as the Mac | No. You choose in a browser | No | No |
| Editing a video | Built. Real recordings are untried | Same as the Mac | Built, through GitHub. Slower | Built | Looks at it |
| Avatars | Built. Needs your yes to the price | Same as the Mac | No | No | No |
| Approving and publishing | Built. No real post yet | Same as the Mac | Built. You release it on GitHub | Built | No |
| Results and costs | Built | Same as the Mac | Results only | Built | Reads them |

Codex Remote needs the Mac awake. Neither cloud agent nor `Operate` has been tried live: that needs `main` and the secrets.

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
| `carousel-ideas.md` | 5 to 10 stories for carousels, the strongest first |
| `newsletter.md` | The base for the newsletter |
| `learning.md`, `experiments.md`, `trends.md` | What to study, try and watch |
| `sources.jsonl` | The proof: every source, its claims and the exact words |
| `manifest.json` | Counts, gaps, usage and cost |

In the cloud, open **Actions**, **Research**, **Run workflow**. It works from the GitHub app on a phone too. The email links to the Drive folder.

### Read it as one PDF

Each edition also has `this-week-in-ai-private-<edition>.pdf` in its folder: the highlights, a reading list in order, the whole report, X, Instagram and YouTube, experiments, learning, ideas and costs. The weekly email has it attached. Keep it to yourself: it isn't the newsletter.

After you edit a file, `uv run saket research pdf --mode production` makes the PDF again. Add `--email` to have it sent to your own address.

### Look again at a part of it

You don't have to make a week again because one source was missing or late:

```
uv run saket research refresh x --mode dry-run
```

Name one or more of `news`, `first-sources`, `youtube`, `x` and `instagram`. You get a new edition next to the old one, such as `2026-12-28-r3`. The new part has its own dated section in `research.md`, and the summary, trends, ideas and newsletter are written again with it. The old edition stays exactly as it was, with your edits.

| You want | Do this |
|---|---|
| To know what it may cost | Add `--estimate`. It then does nothing else |
| To search X itself, which costs up to about $1.30 | `refresh x --paid`. Without it, only Grok's saved report is read |
| To see every version and which one counts | `uv run saket research versions` |
| To go back to an older one | `uv run saket research use 2026-12-28` |

A newsletter that you had approved needs a new approval when its research was renewed. Other posts keep theirs.

### Move a practice edition to Drive

`uv run saket research to-drive 2026-12-28-r2` copies a finished dry-run edition to your Drive. The first one of a week becomes that week's edition and sends the usual email with the PDF. A later one is added next to it as a revision.

### See what is new today

`uv run saket research latest --hours 48 --mode dry-run` reads the feeds and shows the newest headlines, a few from each source. It asks no model and costs nothing. These are headlines, not checked claims.

### Check a claim

Each fact ends with a link and an ID such as `s-1a2b3c4d5e`. Find that ID in `sources.jsonl` to see the words the claim rests on. "Interpretation" marks a paragraph with no source.

### Run it again

| You want | Do this |
|---|---|
| To finish a run that stopped | The same command. Finished steps are read back, not paid for again |
| To see if this week is done | The same command. It says `outcome=already_delivered` |
| Only a part of it again | [Look again at a part of it](#look-again-at-a-part-of-it) |
| The whole week again | Add `--new-revision` |

You can edit any delivered file. A later run never overwrites your version.

### Change what it reads

Edit `config/sources.toml`. Its first lines explain every word. For a YouTube channel, open its page, view the page source and search for `channel_id`:

```toml
[[feeds]]
name = "A channel you like"
url = "https://www.youtube.com/feeds/videos.xml?channel_id=UC…"
kind = "video"
who = "educator"
audience = "engineers"
```

Add `priority = 1` for a source you never want to miss, `only_ai = true` for one that covers other things too, and `language = "hindi"` or `"hinglish"` if it isn't in English.

Try it with `uv run saket research collect --mode dry-run`, which needs no credentials and spends nothing. Amounts are in `config/research.toml`, prompts in `config/prompts/`, and the voice in `config/voice.md`.

### If something is odd

| You see | It means |
|---|---|
| `outcome=no_evidence` | Nothing could be supported, so there is no edition. Check the gaps in `manifest.json` |
| `kept_edits=1` | A file you changed was left as it is |
| Many `claims_dropped` | The model quoted loosely. A few are normal. If most are dropped, try another model |
| A gap for a feed that "no longer listed the start of the period" | It publishes a lot. Daily collection covers it |

### Search X yourself

Grok's weekly report is the normal way. This one costs money.

```
uv run saket research x --mode dry-run --searches 1
```

It pays for at most one search, then shows the best posts so far, with X's own numbers and how each score was made. Without `--searches` it buys nothing and only shows what is there.

To follow someone, add their name to a `[[x.watch]]` list in `config/sources.toml`. To find new people, change the words in an `[[x.open]]` search. If the order feels wrong, change the weights in `config/research.toml`. Then run the command again.

### The weekly reports from Grok and Muse

Grok looks at X and your bookmarks, and Muse at Instagram. Both save a report in your Drive research folder on Monday afternoon, before the edition starts at 21:00. Once [the folder is shared](SETUP.md#the-research-folder), an edition made **on your Mac** reads them without any step from you. The cloud can't read that folder yet, so for a cloud edition import them first, as below.

Name the files `x-research-YYYY-MM-DD` and `instagram-research-YYYY-MM-DD`, as Markdown or a Google Doc. Ask Grok to give the full address of every post and to put your bookmarks under a heading with the word "Bookmarks". Those posts stay in your private report and never reach a draft.

- `uv run saket research reports --mode production` shows what is there, which day each report is for and whether an edition would use it. A file with `test` in its name is left alone.
- If a report is late, the edition is made without it and names the gap. Run `uv run saket research run --mode production` again later: it makes a revision with it.

By hand, if the folder can't be read:

1. Save the report on this computer under a name as above.
2. Run `uv run saket research import-report <file>`, with the same `--mode` as the edition. From a phone, put the file in `Saket OS/drop-here` instead.

`uv run saket research instagram-prompt` shows the request to paste into Muse, or another tool that may search Instagram. The accounts are under `[instagram]` in `config/sources.toml`, and the words in `config/prompts/instagram_export.md`.

What Instagram shows appears in the report under "How creators present AI on Instagram", and helps to choose openings and formats for the ideas. Its numbers are what the tool reported. They are never used as news.

## 2. Newsletters and posts

You need a finished edition. Leave out `--mode production` to practise on made-up data.

### Write the week's drafts

```
uv run saket drafts create --mode production
```
```
draft edition=2026-12-28 newsletters=2 linkedin_posts=4 x_posts=6 wanted=12 paragraphs_dropped=0
```

The two newsletters are one issue, for Substack and for LinkedIn. See below.

Once the [schedule is on](SETUP.md#turn-on-the-cloud), this happens by itself in the cloud after the weekly edition. The files are in `drafts/<edition>/`: start with `overview.md`. It also lists every paragraph that names no source, because the program can't check those. If fewer posts arrive than wanted, some couldn't be supported or were too long. Run it again to fill the gaps.

### Make the newsletter

| You want | Do this |
|---|---|
| The issue with its pictures | `uv run saket newsletter make --mode production`. It takes about two minutes |
| To say what you think | `… newsletter take "nobody owns the override, that is the scary bit"`. Rough is fine. It goes in your perspective |
| Your words exactly as they are | Add `--exact` |
| Your view on one story | Add `--on story-2` |
| To use a note from your phone, or a file | `… newsletter take --from-inbox inbox-2026-12-28-ab12cd34`, or `--file notes.txt` |
| A change to one part | `… newsletter revise story-3 "Shorter, and start with the price"` |
| Another picture | `… newsletter illustrate deep-dive diagram --shows "how the two checks connect"` |
| To edit it yourself | Change `newsletter.md` or `my-take.md`. Then `… newsletter pack`, or `… newsletter take` for `my-take.md` |
| The names of the parts, and where the files are | `… newsletter show` |
| To put a practice issue in Drive, with every version and picture | `uv run saket newsletter to-drive 2026-12-28`, after `research to-drive` |

Open `substack-preview.html` or `linkedin-preview.html` in the newest `v…` folder to see it as a reader would. On a phone, open the PDF with the same name. Yellow marks a place that waits for your words. If you don't want that part this week, delete it from `newsletter.md`.

To publish, follow `how-to-publish.md` in the same folder: it has the title, the subject, the page to paste and where each numbered picture goes. The system never sends it to subscribers.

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

The newsletter has its own command for changes, above.

### Make a carousel, a diagram or a chart

The kinds are `carousel`, `infographic`, `diagram`, `chart`, `comparison` and `cover`. Google Chrome must be installed.

| You want | Do this |
|---|---|
| One for a draft | `uv run saket visuals make carousel --draft linkedin-2 --mode production` |
| One for an idea of the edition | `… visuals make diagram --idea 3` |
| One about anything | `… visuals make chart --about "What the three plans cost"`. Its facts still come from the edition |
| Another shape or language | Add `--size square`, `portrait` or `wide`, and `--language hindi` or `hinglish`. English is usual |
| A change | `… visuals revise carousel-1 "Say it more simply" --page 3`. Without `--page` it may change any page |
| To edit it yourself | Change `visual.json` in its folder, then `… visuals render carousel-1` |
| A photo on a cover | `… visuals picture cover-1 photo.jpg --origin own`. For a licensed one, add `--credit`, `--source-url` and `--licence` |
| To see what there is | `… visuals list`, `… visuals show carousel-1` |

Each version has a PDF for a LinkedIn document post, a PNG and an SVG of each page, and `about.md` with the alt text to paste. To edit an SVG in a drawing program, install the font from `src/saket_os/visuals/fonts/` first.

Colours and the line at the end of a carousel are in `config/visuals.toml`.

### Storytelling carousels

A story for Instagram: a hook, one beat on each slide, drawn scenes and a last line to remember. You read and confirm the text of every slide first. Only then is anything drawn, because the pictures use the most of your plan. The looks are `illustrated`, `clean`, `cinematic`, `warm` and `technical`.

| You want | Command |
|---|---|
| The week's best stories | `uv run saket visuals ideas --mode production`. `--again` finds new ones in the same research |
| A story from one of them | `… visuals make story --carousel 2`. It brings its own look, length and language, and you can still add `--look warm` and the like |
| A story from anything else | `uv run saket visuals make story --idea 3 --look warm --slides 6 --mode production`. Also `--draft`, `--about`, `--language hinglish`, `--audience professionals` |
| To confirm its text and have it drawn | `… visuals draw story-1`. Until then, every change below changes only words |
| One slide or picture changed | `… visuals revise story-1 "A window with rain instead" --page 3` |
| Other openings or another caption | `… visuals reword story-1 "Make the openings more relatable"` |
| One of the other openings on the first slide | `… visuals hook story-1 2` |
| Other colours, with the same words and pictures | `… visuals look story-1 cinematic`, or `--tone cream --page 2` for one slide |
| The same story in another language, or for LinkedIn | `… visuals adapt story-1 --language hinglish`, `… visuals adapt story-1 --for linkedin` |
| To put practice carousels or charts in Drive | `uv run saket visuals to-drive 2026-12-28 story-1`, after `research to-drive`. All of them if you name none |
| Your photo on a slide | `… visuals picture story-1 photo.jpg --origin own --page 2` |

Read `storyboard.md` first: it has the story, the other openings, the caption, and what no source clearly supports.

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

Share it to `Saket OS/drop-here` in the Google Drive app. `uv run saket inbox folder --mode production` shows its address:

| You have | Send |
|---|---|
| A link worth a post | A text file or a Google Doc with only the link |
| A thought | A text file or a Google Doc. Add links for any facts |
| A voice memo | The recording. English, Hindi or a mix |
| A clip or a photo | The file. A clip waits for [video](#4-video), and a photo is ready to use |

The folder has `videos`, `pictures`, `voice` and `ideas` inside. Use them if you like: files outside them work too.

### Choose from Google Photos

[Set it up](SETUP.md#google-photos) once. Then:

1. `uv run saket photos pick --most 3 --mode production` prints a link. Open it on your iPhone or anywhere else, with the same Google account, and choose your videos and photos.
2. `uv run saket photos import --mode production` copies them to `drop-here`. Add `--wait` to let it wait while you choose. A file it can't use, such as a RAW photo (`.dng`), is named and left out, and the others still come.

The program sees only what you pick, and can't change your library. A file you picked before isn't fetched again. **Photos gives videos as its own copy, "high quality" but not the original file.** Photos come as you took them, without the place. For the best quality, share the recording from your phone to Drive instead.

| You want | Do this |
|---|---|
| To see your recordings and photos | `uv run saket inbox media --mode production` |
| Only recordings that await editing | Add `--awaiting` |
| To add a file from this computer or a chat | `uv run saket inbox add talk.mov --mode production` |

To practise without Google, put files into `data/inbox/` and use `--mode dry-run`. On a Mac, voice memos need the [speech model](#4-video).

From the keyboard, without a file: `uv run saket inbox draft "<a link, or your thought>" --mode production` writes the drafts at once and shows the item's name.

### Handle it

Once the [schedule is on](SETUP.md#turn-on-the-cloud), this happens in the cloud every two hours during the day. To do it now, open **Actions**, **Inbox**, **Run workflow**, or on your Mac:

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

Runs on your Mac. Once, for speech to text: `uv sync --extra transcribe`. The first recording downloads a speech model of about 1.6 GB.

You work on videos in `data/<mode>/video/`. With `--mode production`, every finished version is also copied to `videos/` in your Drive:

- **To publish it, use `--mode production` from the start.** That needs Google, because scripts and inbox clips come from Drive. Publishing can't see a project made with another mode.
- **To try your own recording first,** use `--mode dry-run`, as below. It needs no Google.
- **Without `--mode`,** only a made-up recording works: `uv run saket video new --name wrong-plan`.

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
- **Several takes or parts:** name them all, in the order you made them: `video new one.mov two.mov three.mov`. The best take of each part is used, and `review.md` says which and why. Nothing is thrown away.
- About how long: `--seconds 40`. Whole sentences go. Read what `review.md` says about them.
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
| Smaller or higher captions | "Make the captions smaller", "put the captions in the middle" |
| Another take | "Use the first take of the opening" |
| Closer, or not | "Zoom in when I say 'cancel it'", "no zooms" |
| A new part | "Add a fade before 'If you miss it'" |
| Shorter | `video revise wrong-plan --seconds 40` |

Each request makes a new version, and the old ones stay. `--from 2` starts from version 2 again. A spelling that is always wrong belongs in `[captions.spelling]` in `config/video.toml`.

### Show your own pictures

```
uv run saket video add wrong-plan ~/Movies/demo.mov --mode dry-run
uv run saket video add wrong-plan chart-1 --mode dry-run   # a finished visual
uv run saket video revise wrong-plan "replace the picture at 0:12 with demo" --mode dry-run
```

A name from `saket inbox media` works too, such as a photo from your iPhone. For something made by somebody else, add `--origin licensed --credit "…" --licence "…" --source-url https://…`.

### On another computer

`video list --mode production` shows the projects in Drive as well. `video revise` fetches what it needs. Finish on one computer before you start on another: if both made a new version, the program stops and asks you to choose.

### Use an AI avatar

This uses credits of your HeyGen plan each time, and needs [HeyGen](SETUP.md#heygen).

1. `uv run saket video avatar --choices --mode production` lists your avatars, voices and what is left. `uv run saket video avatar --choose <avatar> <voice>` keeps your choice.
2. Make a script, as in [section 2](#turn-an-idea-into-a-video-script), and edit it until you approve it.
3. `uv run saket video avatar script-3 --mode production` shows the words and the estimate, and orders nothing.
4. The same command with `--approve-credits 15` orders that one video. If it stops halfway, run it again: it never orders twice. With an API key instead of the plan, it is `--approve-usd`.

The result is a normal project that you can revise.

### If something is odd

| You see | It means |
|---|---|
| `Speech to text isn't installed` | Run `uv sync --extra transcribe` |
| `Nothing was changed`, with a reason | The request would cut a word that changes the meaning, or names something that isn't there. To cut such a word on purpose, quote it: `cut 'usually'` |
| `FFmpeg couldn't finish` | `ffmpeg-error.txt` in the project's folder has the reason |
| `… isn't where it was` | A recording moved. `video add` it again from its new place |
| Wrong words in captions | Try a larger model in `config/speech.toml`, or correct them with a request |

## 5. Publishing

Nothing is sent until you approve that exact version. Runs on your Mac. Set up [Buffer](SETUP.md#buffer) first.

These examples leave out `--mode production`, so they are safe to try. Add it to each one for the real thing. To try them, first make something to publish:

```
uv run saket research run
uv run saket drafts create
uv run saket video new --name wrong-plan
```

One publish command runs at a time. While a video is being sent, the others say so and change nothing. Only `pause` works at any moment.

### Send a post or a video

1. Prepare it:

   ```
   uv run saket publish prepare x-2 --channel x --at "2026-12-30 18:00"
   ```
   ```
   Post:       x-2026-12-28-x-2
   Channel:    x (twitter, Your account)
   How:        draft, public
   Time:       Wednesday 30 December 2026, 18:00 New York
   …
   Code:       550e5fc5
   ```

   For a video, give the project's name: `prepare wrong-plan --channel youtube`. A model suggests the text from what is said in it, or give your own with `--text` and `--title`. Without `--at`, it takes the next free place in Buffer's queue.

2. Read all of it. To alter something: `uv run saket publish change x-2026-12-28-x-2 --text "…"`.
3. Approve it. This shows it once more and asks you to type yes:

   ```
   uv run saket publish approve x-2026-12-28-x-2
   ```

4. Send everything that is approved: `uv run saket publish send`.
5. With `send = "draft"`, press the last button in Buffer. With `"schedule"`, Buffer publishes it by itself. The setting is in `config/publishing.toml`, for each channel. YouTube can also be reached [without Buffer](SETUP.md#youtube): then a draft is a private video, and you make it public in YouTube Studio.
6. Later, `uv run saket publish check` finds out whether it was published, and prints its address.

### Send a carousel or a picture

```
uv run saket publish prepare story-1 --channel instagram
```

It goes with its own caption and comes back with every slide in order, its alt text, and what the fact check still doubts. The link at the end opens the exact files, on a phone too. From there it is approved and sent like any other post. A draft gets pictures with `--visual`: `prepare x-1 --channel x --visual chart-1`. X takes four at most. On LinkedIn, a carousel becomes a PDF.

If you change the carousel afterwards, prepare the post again. It needs a new approval.

### Post by hand

For LinkedIn and Substack:

```
uv run saket publish prepare linkedin-2 --channel linkedin
uv run saket publish copy linkedin-2026-12-28-linkedin-2
uv run saket publish done linkedin-2026-12-28-linkedin-2 --url https://www.linkedin.com/posts/…
```

With pictures or a PDF, `copy` makes one folder with the files in order, the words, the alt text and the steps. A newsletter is copied as a small web page. Open it, select all and paste, and its links and headings stay. `done` lets analytics count it.

### Stop everything

```
uv run saket publish pause --mode production
```

It stops all sending, also of a video that is being uploaded right now, until you run `uv run saket publish resume --mode production`. What Buffer already has must be stopped in Buffer. An upload straight to YouTube can't be stopped once it began, so make the video private there.

### If something is odd

| You see | Do this |
|---|---|
| `It still has a place to fill in` | Edit the draft's file, or revise it, until no `[Your take: …]` is left. Then prepare it again |
| `Something changed since it was approved` | `publish show`, then approve again |
| `state=uncertain` | The answer was lost. `publish check` looks for the post. If it stays uncertain, look in Buffer or YouTube Studio yourself. If it is there, publish it there and run `publish done <post> --url …`. Only if it isn't: `publish retry <post>`, then approve and send |
| `state=refused` | `publish show` has the reason. If Buffer kept the post as failed, delete it there before you approve it again here |
| `It would go to another account now` | A different account is connected in Buffer. `publish show`, then approve again if it is the right one |
| `already went to that channel` | On purpose? Add `--again` |
| `must be connected again` | Sign in to that channel again in Buffer |

## 6. Results and experiments

Every day the cloud reads the numbers of your recent posts. On Sunday evening it writes a report and sends you one email. This needs the [schedule](SETUP.md#turn-on-the-cloud). To start it yourself, open **Actions**, **Analytics**, **Run workflow**. Before the cloud is set up, run it on your Mac, but never both: they write the same files.

```
uv run saket analytics run --mode production
```
```
analytics posts=14 measured=11
analytics week=2026-12-21 measured=11 proposal_failed=False
analytics failed=0
```

The report is in Drive, in `analytics/2026-12-21/report.md`. To see the current week at any time: `uv run saket analytics report --mode production`.

### Enter numbers for LinkedIn and Substack

First tell the program where you posted it: [Post by hand](#post-by-hand). Then, about a day later and again about a week later:

```
uv run saket analytics add linkedin-2026-12-28-linkedin-2 impressions=900 reactions=12 --mode production
```

A second entry for the same age replaces the first, so you can correct a mistake. The Sunday report lists the exact command for each post that needs numbers in the coming week, and the days on which they count.

### Decide on an experiment

Every two weeks the report proposes one thing to try, with its reason.

- `uv run saket analytics accept e-2026-12-27 --mode production`: the next editions' ideas follow it.
- `uv run saket analytics stop e-2026-12-27 --mode production`: decline it, or end it later.

### If something is odd

| You see | It means |
|---|---|
| `Too few to compare` | Fewer posts than `fewest_posts` in `config/analytics.toml`. Treat any difference as luck |
| `Numbers count at about 24 hours and about seven days` | The post is between the two ages. Enter the numbers when it is a week old |
| `the daily reading isn't working` | Buffer couldn't be read that day, so newer posts and numbers are missing. If it goes on, start it by hand and read the error. Often the Buffer key was changed |
| An email that an edition hasn't arrived | GitHub dropped the Monday run. Open **Actions**, **Research**, **Run workflow** |

## Give feedback in plain words

Open the project in Claude Code or Codex and say what you want. Both read `AGENTS.md`, which tells them how to handle it.

| You say | What happens |
|---|---|
| "Make this shorter" | It changes that one piece |
| "The newsletter is too formal" | It asks whether that is for this issue or from now on. From now on is a preference: it says it back in one sentence, and saves it privately after your yes |
| "Add the Mistral blog to research", "spend at most 50 cents a run on X" | That is a setting. It says which file in `config/` would change, and changes it only after you say yes to a development task |
| "The summary missed the biggest story" | It says what it found. If the program is at fault, it asks whether to make it a development task: a line in `BACKLOG.md`, then a fix with a test |
| "I'd like alerts on WhatsApp" | It says that no command does this yet and asks the same. After a yes: a request in `BACKLOG.md`, and a plan before any building |

A change to settings is a normal change to the project: it is checked, committed to `dev` and reaches the cloud when you merge it to `main`. Spending, publishing and new permissions always wait for your yes.
