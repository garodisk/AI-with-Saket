# The newsletter

"This Week in AI", one issue for each edition. It is public, unlike the [weekly PDF](research.md#the-weekly-pdf). Nothing here publishes or sends it.

## What is made

`saket newsletter make` writes one master from the edition's checked claims, draws its pictures and packs it. `drafts create` does the same without pictures, so that the cloud can.

Everything is in `drafts/<edition>/newsletter/`:

| File | What it is |
|---|---|
| `newsletter.md` | The master. The owner may edit it. Marks such as `<!-- story-1 -->` divide it into parts |
| `my-take.md` | What the owner thinks, in their own words, under a heading for each part, with questions to help |
| `v1/`, `v2/`… | Finished versions, never changed: the Substack and LinkedIn texts, a page to paste and a preview of each, as a web page and as a PDF for a phone, `email.md`, numbered pictures and `how-to-publish.md` |

The parts are the email's subjects and preview, title, opening, stories, a deep dive, the owner's perspective, recommendations and closing. Substack and LinkedIn have their own opening and closing. The rest is the same. Lengths and the headings are in `config/drafts.toml`.

## Rules

- **Only published sources.** Posts on X, Instagram, bookmarks, ideas, learning plans, costs and gaps never reach the model that writes it.
- Citations and figures are checked as in [research.md](research.md). What fails twice is left out. A story without a fact left isn't told.
- **Opinions come only from the owner.** Phrases such as "I think" or "my favourite" are refused unless they come from the owner's words. The list is in `config/drafts.toml`. The perspective is an open place until they say something, and an issue with an open place can't be prepared for publishing.
- **The owner's words** are saved in `my-take.md` as they were said. A model may tidy them, but each paragraph must name the words it rests on, and a figure, an experience or a quote that isn't there is refused. After a second failure the owner's own text stands. A paragraph that starts with `>` stays word for word. Code can't tell whether a tidied sentence means the same, so the owner reads it.

## Changes

- `newsletter revise story-2 "…"` changes one part. All others stay exactly as they are, with the owner's edits, and no research or picture is made again.
- A part that the owner rewrote by hand isn't replaced by a new take. The command says so.
- A new version is made only if something changed. Edits in a finished version stay there, and the command names them: the master is the place to edit.
- A corrected claim marks the issue as outdated, and the command names the part, until that part is revised.
- `newsletter to-drive` copies a practice issue to the same edition in Drive: all versions, the visuals with theirs, and no model. It stops if the issue was edited in Drive, or if Drive has another one.
- When an edition is renewed, the owner's perspective moves to the new issue, also from more than one edition back.

## Pictures

- A cover, and at most three that the writer suggested. `newsletter illustrate <part> <kind>` adds or replaces one. They are [visuals](visuals.md), so they can be revised one by one, and the next `pack` uses the newest version.
- They follow the same rule as the words: only published sources, never what people said on X or Instagram.
- If one can't be drawn, the issue is packed without it. A picture that the owner took out doesn't come back.
- Only visuals of one page fit. The alt text comes from the visual, unless the master has its own.
