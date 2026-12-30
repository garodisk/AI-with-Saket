# Video

Recordings, or an AI avatar made from a script, become an editable vertical video for review. It runs on the owner's Mac, and any computer can carry on with a project that is in Drive. Nothing here publishes.

## A project

`saket video new talk.mov --mode dry-run` makes a project in `data/<kind of run>/video/<name>/`:

- `project.json` holds the words with their times, and every version: what is cut, how captions are spelled, what is shown and when. Pictures and cards are attached to words, so they stay in place when something else is cut.
- Recordings and pictures are **originals**. The project keeps their place and checksum. The program only reads them, and refuses to render if one is missing or has changed.
- Each version has its own folder and is never overwritten by a later one:

| File | What it is |
|---|---|
| `captioned.mp4` | The video to publish: 1080 × 1920, 30 frames a second, H.264 and AAC |
| `master.mp4` | The same without captions |
| `captions.srt`, `transcript.txt` | What is said |
| `cover.jpg` | The cover, with its title |
| `sheet.jpg` | One picture every two seconds, for a quick look |
| `edits.csv` | Every kept piece: its time in the recording and in the result |
| `review.md` | Every word that was cut, every second or more that went because no words were heard, what is shown, and words the program wasn't sure of |

## The first cut

1. The speech of each recording becomes words with times, on this computer.
2. A model finds what was said more than once, and which take is better. See [Takes](#takes).
3. Code cuts filler words, exact repeats and long pauses.
4. A model may suggest cutting an aside, such as "wait, let me start again".
5. With `--seconds 40`, a model chooses whole sentences to leave out until it is about that long, 15 percent more or less.
6. A model may suggest cards, zooms and a cover title.

The model's job is `edit` in `config/providers.toml`, which is Codex on the ChatGPT plan. It answers with word numbers. Code does every cut.

**What an automatic cut can't do:**

- Remove a word that changes the meaning, such as "unless", "usually" or "नहीं", or a number, in figures or in words. The list is in `config/video.toml`. "One" isn't on it, because "one second" is a common aside. An exact repeat may go, because its copy stays.
- Remove part of a sentence, apart from fillers and exact repeats.
- Remove more than the share in the settings. Fillers are cut first, then repeats, then asides. `review.md` names a repeat that stayed for this reason. Words of another take don't count, because nothing is lost with them.

A length is different, because the owner asked for it. Then a whole sentence may go even if it has such a word, and `review.md` lists each one under "Check that what is left is still true".

`--plain` uses no model: only fillers, repeats, pauses and captions.

## Takes

`saket video new a.mov b.mov c.mov` makes one video from several recordings: other takes, or other parts, in the order given. One recording with repeats is treated the same way.

- A take goes only if it is made of whole sentences, shares enough words with the one that stays, and has no word or figure that changes the meaning and is missing from the other. If not, both stay, and `review.md` says why.
- A part that was said again later moves to its place in the story. Nothing moves if the kept takes already follow each other.
- Dropped takes stay in the project as cuts, so "use the first take" brings one back.
- The choice is made from the words, and from how clearly they were heard. The program doesn't judge the picture or the voice.
- A recording without speech isn't joined. It is kept as something to show.
- All parts get the same size, speed and loudness in a new file, `recording.mp4`. The recordings themselves are only read.
- Parts that go forwards in one recording are made in one go, and the results are joined. So the memory it needs doesn't grow with the length of a recording, also when a late take moves to the front. For a moment the disk holds the film twice.
- A file that is cut off is refused. If a recording doesn't say how long it is, as many made in a browser don't, it is read through once.

## Captions

- At most two lines, white on dark, with the current word in teal.
- The size and the height can be changed for one version: "make the captions smaller". Only the captions are drawn again.
- Hindi and Hinglish are written in Latin letters. A model rewrites each word, and code checks that every word has exactly one counterpart, that numbers are the same and that no Devanagari is left. Approved spellings are in `config/video.toml`.

## Pictures

- **Your own:** `saket video add <project> demo.mov` adds a screen recording, clip or image. Then ask for it: "show demo from 0:12 to 0:18".
- **Cards:** animated explanations from four templates: `points`, `compare`, `number` and `flow`. A figure on a card must have been said in the video.
- The voice goes on underneath. A picture covers the whole frame or its upper part.
- **By someone else:** `video add … --origin licensed` needs the credit, licence and address. `--origin ai` needs what made it. `review.md` names the credit that must be given.
- A file can be a name from `saket inbox media`. iPhone photos are converted.
- **A finished visual:** `video add <project> chart-1`, with `--page 3` for a carousel. It is refused if one of its facts was corrected.

### Where supporting footage comes from

In this order, because the first two are free, true and the owner's own:

| Source | Cost | Good for | State |
|---|---|---|---|
| The owner's photos, clips and screen recordings | None | Showing the tool, the place or the person. The most convincing | Built |
| Graphics by code: cards, charts, diagrams, pages of a carousel | None, the plans they have | Numbers, comparisons, how something works. Every figure is checked | Built |
| Licensed footage, brought by the owner | As licensed | Places and things they can't film | Built. Its credit, licence and address are required |
| Clips made by AI | Money for each second | A scene that can't be filmed, or an imagined one. Never as proof that something happened | A clip the owner brings can be shown, with its label. Making one isn't built |

What a clip of four seconds without sound would cost through OpenRouter, from its public price list on 2026-12-29:

| Model | Size | One clip | Three in a Reel |
|---|---|---|---|
| Grok Imagine 1.5 Lite | 720p | $0.12 | $0.36 |
| Veo 3.1 Lite | 1080p | $0.20 | $0.60 |
| Veo 3.1 Fast | 1080p | $0.40 | $1.20 |
| HappyWan | 1080p | $0.80 | $2.40 |
| Veo 3.1 | 1080p | $0.80 | $2.40 |

Three clips by Veo 3.1 Lite in each of 14 Reels a month would be $8.40, and all of OpenRouter has $5 a month. So a made clip is an exception, ordered one at a time after the owner saw its price. None has been made, so nothing is known about how good they are.

## Zooms and transitions

- A zoom brings the recording closer while some words are spoken. The first version has up to three.
- A transition is a fade through black or a flash through white, 0.2 seconds each way, at the cut before a word. The first version has none. It doesn't change the length or the sound.
- Both change the recording only. Cards, pictures and captions stay still.

## Changes in plain words

`saket video revise <project> "keep 'usually' and replace the picture at 0:12 with demo"` makes a new version. A model turns the request into a list of exact changes, and code applies them to a copy of the last version. Everything not on the list stays as it was, and the list is printed.

- A change that would remove a protected word is refused, unless the request quotes that word after asking to cut it: `cut 'usually'`. An ordinary "could you cut the end" doesn't count, and neither does `keep 'usually'`.
- A caption can be respelled, one word at a time. If the old or new spelling is a protected word or has a figure, the new one must be in the request.
- A figure in a cover title or on a card must have been said in the video, or be in the request.
- `--seconds 40` shortens it, with a request or alone.
- `--from 2` starts from version 2. Editing `project.json` by hand and running `saket video render <project>` works too.

## In Drive

In production, every finished version is copied to `videos/<name>/` in Drive. In a dry run, `saket video deliver <name>` does it, to a folder on this computer.

- `v2/` has that version's files. `project.json` is the edit itself, and `originals/` the recordings that didn't come from the inbox. A master that is the same as an older version's isn't copied again.
- `manifest.json` names the newest version, the source and rights of every file, each version's request, changes, services and cost, and the posts made from it with their approval.
- A version in Drive never changes. `video render` on one makes the next version.
- On another computer, `revise` fetches the edit, the recording and the master that it needs. If two computers made different edits, it stops and says so.

## AI avatars

Only HeyGen for now. It goes through the owner's plan, which uses its credits, or through the API, which costs money. The setting `through` chooses, and nothing falls back to the other.

- `saket video avatar script-1` shows the words to be spoken and the estimate, in credits or dollars, and stops. The price per minute is a setting, because HeyGen's documentation gives none.
- `--approve-credits 15`, or `--approve-usd 2` for the API, allows that one video, if the estimate is no more than that and no more than the setting's own limit. The plan must also have enough credits left, and an unknown number counts as none. The API also needs a line for `heygen` in `config/spending.toml`, and the estimate must fit in what is left of that month.
- The plan is reached through Codex's sign-in, without a model. Only the tools listed in `heygen_plan.py` can be named, and none of them publishes, deletes or buys.
- The credits a video used are the difference in the plan's balance before and after it, so work done in HeyGen at the same moment is counted too.
- The request is recorded before it is sent, in `data/avatars/` for every kind of run together, so that a script tried in a dry run isn't bought again in production. Another avatar or voice is another video. Running the command again carries on with the same video and never orders a second one, also after its file was deleted. An open order is finished the way it was made: if `through` was changed since, the program stops, because a yes to credits isn't a yes to dollars. If an answer was lost, the API gets the same request with the same key, for a day. The plan has no such key, so the program looks for a video with the order's title instead. If it still can't tell, it stops and says so.
- A script with an open `[Your take: …]` or an outdated fact is refused.
- The finished video becomes a normal project, marked as made with AI, so that publishing can label it.

Recordings never need a paid service.
