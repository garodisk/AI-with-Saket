# Video

A recording, or an AI avatar made from a script, becomes an editable vertical video for review. It runs on the owner's Mac. Nothing here publishes.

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

1. The speech becomes words with times, on this computer.
2. Code cuts filler words, exact repeats and long pauses.
3. A model may suggest cutting an aside, such as "wait, let me start again".
4. A model may suggest cards and a cover title.

**What an automatic cut can't do:**

- Remove a word that changes the meaning, such as "unless", "usually" or "नहीं", or a number, in figures or in words. The list is in `config/video.toml`. "One" isn't on it, because "one second" is a common aside. An exact repeat may go, because its copy stays.
- Remove part of a sentence, apart from fillers and exact repeats.
- Remove more than the share in the settings. Fillers are cut first, then repeats, then asides. `review.md` names a repeat that stayed for this reason.

`--plain` uses no model: only fillers, repeats, pauses and captions.

## Captions

- At most two lines, white on dark, with the current word in teal.
- Hindi and Hinglish are written in Latin letters. A model rewrites each word, and code checks that every word has exactly one counterpart, that numbers are the same and that no Devanagari is left. Approved spellings are in `config/video.toml`.

## Pictures

- **Your own:** `saket video add <project> demo.mov` adds a screen recording, clip or image. Then ask for it: "show demo from 0:12 to 0:18".
- **Cards:** animated explanations from four templates: `points`, `compare`, `number` and `flow`. A figure on a card must have been said in the video.
- The voice goes on underneath. A picture covers the whole frame or its upper part.

## Changes in plain words

`saket video revise <project> "keep 'usually' and replace the picture at 0:12 with demo"` makes a new version. A model turns the request into a list of exact changes, and code applies them to a copy of the last version. Everything not on the list stays as it was, and the list is printed.

- A change that would remove a protected word is refused, unless the request quotes that word after asking to cut it: `cut 'usually'`. An ordinary "could you cut the end" doesn't count, and neither does `keep 'usually'`.
- A caption can be respelled, one word at a time. If the old or new spelling is a protected word or has a figure, the new one must be in the request.
- A figure in a cover title or on a card must have been said in the video, or be in the request.
- `--from 2` starts from version 2. Editing `project.json` by hand and running `saket video render <project>` works too.

## AI avatars

Only HeyGen for now. It goes through the owner's plan, which uses its credits, or through the API, which costs money. The setting `through` chooses, and nothing falls back to the other.

- `saket video avatar script-1` shows the words to be spoken and the estimate, in credits or dollars, and stops. The price per minute is a setting, because HeyGen's documentation gives none.
- `--approve-credits 15`, or `--approve-usd 2` for the API, allows that one video, if the estimate is no more than that and no more than the setting's own limit. The plan must also have enough credits left.
- The plan is reached through Codex's sign-in, without a model. Only the tools listed in `heygen_plan.py` can be named, and none of them publishes, deletes or buys.
- The credits a video used are the difference in the plan's balance before and after it, so work done in HeyGen at the same moment is counted too.
- The request is recorded before it is sent, in `data/avatars/` for every kind of run together, so that a script tried in a dry run isn't bought again in production. Another avatar or voice is another video. Running the command again carries on with the same video and never orders a second one. If an answer was lost, the API gets the same request with the same key, for a day. The plan has no such key, so the program looks for a video with the order's title instead. If it still can't tell, it stops and says so.
- A script with an open `[Your take: …]` or an outdated fact is refused.
- The finished video becomes a normal project, marked as made with AI, so that publishing can label it.

Recordings never need a paid service.
