# Posts and scripts

Drafts written from one edition's checked claims, or from one inbox item. Nothing here publishes.

## What is made

`saket drafts create` makes, from the edition that counts: [the newsletter](newsletter.md), LinkedIn posts and X posts. Counts and lengths are in `config/drafts.toml`. `saket drafts script 3` turns idea 3 of the edition into a video script with seven hooks, two of them recommended.

- Each draft names its audience, format and language, so that results can be compared later.
- A draft is a Markdown or text file, ready to paste. `overview.md` lists them all with their sources. `drafts.json` is the program's own record.
- X posts have no link in the text. LinkedIn posts list their sources at the end.

## Rules

- Every citation names a claim that exists, and every figure is in a cited claim, as in [research.md](research.md). Code can't tell whether a sentence without a citation states a fact, so `overview.md` lists every such paragraph for the owner to read.
- A draft never says that the owner tried, saw, built or was told something, unless the owner's own notes come with the request. Code looks for such phrases everywhere in a draft, from a list in `config/drafts.toml`. If the second try still has one, the paragraph is removed, or the phrase is if it is in a title, hook or question. It compares verbs, so "I tried it" in a note allows "I tried" in the draft, whatever it was about. A phrase that isn't on the list can get through, so the owner reads every draft.
- The voice comes from `config/voice.md`. If the private file `voice/samples.md` exists in storage, the model also sees it as an example of the owner's writing.

## Preferences

- `saket preferences add` saves one sentence privately, at most 500 characters, and 50 in all. The owner confirms the wording first. It is listed, changed and removed by its name, and a name is never used again.
- They go into the instructions for editions, drafts, revisions and post texts, after `config/voice.md`. A request made now comes first. The checks on claims, figures and experiences stay the same.
- One file, `preferences.json`, in the storage of that kind of run. Logs never show their words.

## Feedback

- Each change that the owner asks for, in a draft, the newsletter, a visual or a video, is kept with the piece and the version they were looking at. `saket feedback add` also notes that they liked or disliked a version, with their words.
- The three newest drafts they liked are shown to the model as examples of tone and build. The usual checks still refuse a figure that no claim has.
- A change is about one piece. It never becomes a lasting preference by itself: an agent may offer that when the same wish comes back, and the owner confirms it.
- One private file, `feedback.json`. It is kept apart for each kind of run.

## Versions and changes

- `saket drafts revise linkedin-2 "make it shorter"` writes version 2 next to version 1. Earlier versions stay.
- The owner can edit any draft file directly. That text is what gets published.
- The newsletter is changed a part at a time, with its own command.
- Running `create` again adds only what is missing.
- `saket drafts correct c-1a2b3c4d5e --text "…"` corrects a claim, and `--withdraw` removes it. Every draft that used it is then shown as `outdated` until it is revised, also those made from another edition of the week. A withdrawn claim can't be cited again, and an idea that rests on a claim corrected since isn't used.
- A correction takes back the approval of every waiting post that rests on the claim. It names posts that already went to their channel, because those can only be changed there. It also names claims in other editions of the week that rest on the same words: a model may have worded them differently, so the owner decides about those.

## In the cloud

The research workflow makes the drafts right after the edition, if `after_research` is true in `config/drafts.toml`.

## Privacy

`saket drafts show` prints private text, so it refuses to run on GitHub.
