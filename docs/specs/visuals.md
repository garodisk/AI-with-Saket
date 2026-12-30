# Visuals

Carousels, infographics, diagrams, charts, comparisons and covers, from an edition's checked claims, a draft, an idea or the owner's own words. Nothing here publishes.

## How one is made

1. A model plans the pages: their words, numbers, boxes and arrows. The job is `design` in `config/providers.toml`, which is Codex on the ChatGPT plan. It never draws, and there is no other provider that takes over by itself.
2. Code checks the plan and gives the model one chance to fix it.
3. Code draws each page from a template as SVG, and Chrome on the same computer turns those into PNG files and one PDF. Chrome gets a fresh profile and no network.

Colours, sizes, the name at the foot and the last line of a carousel are in `config/visuals.toml`. The font, IBM Plex, comes with the program under the SIL Open Font License, with Latin and Devanagari letters.

## Rules

- Every figure on a page is in a claim that the page cites, or in the owner's own words. On a bar or a large figure that includes a single digit, which elsewhere may pass, as in "3 steps". A bar's length is the number written next to it, all bars start at zero, and the model can't choose colours or sizes.
- A page never says that the owner tried or saw something, unless they said so, as in [drafts.md](drafts.md).
- After the second try, a carousel loses a page that is still wrong. If too little is left, or a single page is wrong, nothing is made.
- Each page names its sources at the foot. The program writes them from the claims, not the model.
- Text is measured before it is drawn, and made smaller down to a readable size. What still doesn't fit is named to the owner.
- Every page has alt text, in the SVG and in `about.md`.

## Files and versions

`visuals/<batch>/<name>/visual.json` is the file to edit. `visuals/<batch>/<name>/v2/` holds a finished version: its `visual.json`, `page-1.svg`, `page-1.png`, a PDF, and `about.md` with the alt texts, the links behind each page and the rights of a picture.

- A finished version is never changed. Each change makes the next one.
- `visuals revise … --page 3` changes that page only: the program keeps the others as they were, whatever the model answers. A page whose drawing is the same isn't made again.
- After editing `visual.json`, `visuals render` draws it. The owner's own words and figures aren't refused.
- What the owner typed in the file becomes a version of its own before a model changes it.
- If a claim is corrected, the visuals that used it show as outdated until the pages that rest on it are written again. Drawing them again isn't enough. A video that shows such a visual can't be posted either.
- `visuals to-drive` copies practice visuals, all or the named ones, to the same edition in Drive. No model is asked, and a version that is there is never changed. If the file to edit was changed in Drive, nothing is copied.

## Pictures

A cover can hold one photo or illustration. A picture by someone else needs its credit, address and licence, and an AI picture says what made it. The credit is shown on the page. The camera's own notes, such as the place, are removed.

## Storytelling carousels

- 4 to 12 upright slides, six as a rule. The first is the hook and only the last is a closing. The same layout never comes three times in a row.
- A model writes the slides, three other openings, the caption and the hashtags. A second look compares every statement with its claims. What it doubts is corrected up to twice, and what it still doubts is listed for the owner in `storyboard.md`. A change to one slide keeps the doubts about the others.
- **The owner confirms the words before anything is drawn.** `visuals make story` and `visuals adapt` make a version that has only the text, and print it. It can be revised, reworded, given another opening, look or photo, and still nothing is drawn. `visuals draw` makes the pictures and pages from exactly that text. If the pictures fail, the text stays.
- After that, a change to one slide is drawn at once. A change that may touch every slide goes back to words, and only pictures whose scene changed are drawn again.
- A story that is only words can't be posted or shown in a video.
- Refused: a figure without a claim, an experience that the owner never reported, and the phrases under `never` in `config/visuals.toml`.
- Pictures are shapes that a model composes and code draws, so they cost nothing beyond the plan. A figure that comes back is drawn once. A picture is drawn again only if its scene changes. What is said about a picture is checked like the other words. The owner's photo stays on its slide, and if a new layout has no place for it, they are told.
- A look gives the colours, the marks and the style of the pictures. Changing it asks no model.
- Text that doesn't fit, leaves the page or stands on another text is reported.
- A version also has `storyboard.md`, `caption.txt`, its photos, and `manifest.json` with sources, rights, checksums and cost.
- `adapt` makes a new story and leaves the first one as it is.
