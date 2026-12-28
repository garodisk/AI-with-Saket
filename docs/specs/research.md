# Research

One private edition a week, built from public sources. Code decides what is collected, what counts as supported and where files go. Models choose, read and write.

## The steps

| Step | Done by | What code checks |
|---|---|---|
| `headlines` | Code reads the feeds. A model with web search adds what they miss | Dates, duplicates, https only |
| `events` | Model groups headlines and picks the week's events | Every ID exists and is used once |
| `sources` | Code opens the pages. A model watches the videos | Public addresses only, size limits |
| `posts` | Model searches X, once | Real post addresses only |
| `claims-1`, `claims-2`, … | Model lists the facts of one event, each with quoted words | The words are in the source, and so is every figure |
| `report`, `summary`, `trends`, `learning`, `experiments`, `ideas`, `newsletter` | Model writes from the claims | Every cited claim exists, and every figure is in one |
| Files | Code | Every ID and link in the files is in `sources.jsonl` |

- An answer that fails its check is sent back once with the reasons. What still fails is left out, and dropped claims are counted in the manifest.
- Figures: in a paragraph, each must be in a claim that it cites. In titles, headings and suggestions, each must be in some claim, or it becomes "[figure removed]". A lone digit such as "3 steps" is let through, but an amount such as "5x" isn't. `learning.md` is general knowledge and `experiments.md` holds proposals, so their figures aren't checked, and neither may state news.
- Links are added by code from the evidence. Any address a model writes is removed.
- A claim that rests on a model's video notes, on a headline alone, or on a post the search tool didn't list as a source has low confidence and says why.
- Everything outside is passed as material, apart from the instructions. The writing step has no tools. The web search step can only search.

## The edition

- Its ID is its Monday in New York. A scheduled run covers up to Monday 21:00, and a run started by hand covers up to that moment. It starts where the last delivered edition ended, or seven days earlier for the first, and never more than fourteen.
- The eight files are `research.md`, `executive-summary.md`, `sources.jsonl`, `ideas.json`, `learning.md`, `experiments.md`, `trends.md` and `newsletter.md`. `manifest.json` holds coverage, gaps, usage, cost, checksums and what was sent. `state/` holds each finished step.
- **Again after an interruption:** a finished step is read back, not paid for again.
- **Again after delivery:** nothing happens. `--new-revision` makes another edition for the same week, in a folder ending in `-r2`.
- **Early editions:** if an edition was made before Monday 21:00, the evening run adds `late-additions.md` with what happened since, and its sources in `late-sources.jsonl`. If nothing since then could be supported, the next edition covers that time instead. It leaves the eight files alone and sends no second alert.
- **The owner's edits:** a file that no longer matches what was delivered is never overwritten.
- **No supported claim:** no edition and no files. The next run looks again from the start.

## Gaps

A source that is down, empty, switched off, without a credential, out of credit or too short to cover the period is listed in the summary, the report and the trends. It never stops the edition. Only the writing provider and storage can.

## Alerts

- One per edition, sent after all eight files are saved: the week, a link and the number of gaps. No report content.
- It is recorded before it is sent. If the answer is lost, it counts as sent, so an alert can be missed but never repeated. A clear refusal is tried again by the next run.
- An edition that fails sends one alert that names the kind of problem. On Monday only the later run does. A failed collection shows as failed on GitHub and sends nothing, because the next one covers it.

## Collection

`saket research collect` saves headlines without any model. Each feed remembers when it was last read, with twelve hours of overlap, so a missed day is covered by the next. A feed that fails keeps its old time.

## Schedule

`.github/workflows/research.yml` runs at 21:00 on Monday, again at 23:17, and collects at 07:07 every day, in New York time. It runs only from `main`, one at a time, and does nothing on a schedule until the repository variable `RESEARCH_SCHEDULE` is `on`. GitHub can delay or drop a scheduled run, and turns schedules off after 60 days without activity in a public repo.

## Storage

- `offline` and `dry-run` write to `data/<mode>/`, which Git ignores. `production` writes to one folder in the owner's Google Drive.
- Drive access covers only what this app created. A file's ID is fixed before it is created, so a lost answer can't make a second copy.
- Drive has no locking. Don't run production on a Mac while a cloud run is active.
