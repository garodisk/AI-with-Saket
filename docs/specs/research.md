# Research

One private edition a week, built from public sources. Code decides what is collected, what counts as supported and where files go. Models choose, read and write.

## The steps

| Step | Done by | What code checks |
|---|---|---|
| Before the steps | Code brings in the reports about X and Instagram, if there are any | Their day, size and whether we have them |
| `headlines` | Code reads the feeds. A model with web search adds what they miss | Dates, duplicates, https only |
| `x` | Code takes the posts from the X report. Only if the paid searches are on, code also searches X, and a model with X search adds what people discuss | Real post addresses, dates, duplicates, places kept for unlisted accounts |
| `videos` | Code asks YouTube how long the new videos are and which are watched most | Length, live streams, a limit for each channel |
| `events` | Model groups headlines and posts, and picks the week's events | Every ID exists and is used once |
| `sources` | Code opens the pages. A model watches the videos | Public addresses only, size limits |
| `first-sources` | Code collects the links inside the articles. A model picks those that lead to where the news came from: the maker's page, a paper, a law. Code opens them | Only links that an article has, at most `first_sources_per_event`, public addresses only. A page that can't be read isn't a source |
| `posts` | Only with `paid_x_search`: a model searches X for posts about the chosen events, once | Real post addresses only |
| `claims-1`, `claims-2`, … | Model lists the facts of one event, each with quoted words | The words are in the source, and so is every figure |
| `instagram`, `instagram-claims-1`, … , `creators` | Only if there is a report: model lists what posts did, then writes a part of the report from that | As for other claims. Never mixed with the news |
| `report`, `summary`, `trends`, `learning`, `experiments`, `ideas`, `newsletter` | Model writes from the claims | Every cited claim exists, and every figure is in one |
| Files | Code | Every ID and link in the files is in `sources.jsonl` |

- An answer that fails its check is sent back once with the reasons. What still fails is left out, and dropped claims are counted in the manifest.
- Figures: in a paragraph, each must be in a claim that it cites. In titles, headings and suggestions, each must be in some claim, or it becomes "[figure removed]". A lone digit such as "3 steps" is let through, but an amount such as "5x" isn't. `learning.md` is general knowledge and `experiments.md` holds proposals, so their figures aren't checked, and neither may state news.
- Links are added by code from the evidence. Any address a model writes is removed.
- A claim that rests on a model's video notes, on a headline alone, or on a post the search tool didn't list as a source has low confidence and says why.
- Everything outside is passed as material, apart from the instructions. The writing step has no tools. The web search step can only search.

## Which headlines are shown

A model can't read everything, so code first makes a list of at most `candidates`.

- Every source's five newest come before any source's sixth, by `priority` and then by kind of evidence. A busy source can't push out the others.
- A source with `only_ai` keeps only what mentions AI.
- Each headline is shown with what the source list says about it: who it is, its audience and its language.

## Videos

- Channels are read through their public feeds. With `SAKET_YOUTUBE_API_KEY`, code also learns each video's length and views. It leaves out clips under `shortest_minutes` and unfinished live streams, and offers the most watched each day first. Without the key every video is offered, and that is a gap. With `videos = false` they are offered as headlines and none is watched.
- An edition watches at most `watched` videos and `minutes_total` minutes. Of a longer video, or one whose length isn't known, only the first `minutes_each` minutes are watched, and the notes say so.
- The notes are a model's own words, never a transcript, so claims from them have low confidence.
- View counts are used once and not saved, because YouTube limits how long they may be kept.

## Reports by other tools

Two tools look where this program doesn't. Muse searches Instagram, and Grok searches X and the owner's bookmarks. Each writes a weekly report, in Markdown, text, JSON or a Google Doc. It reaches an edition in one of three ways: from the Drive folder in `SAKET_RESEARCH_FOLDER`, with `saket research import-report`, or through the inbox.

- **Which tool:** the file's name says it. `instagram-research-YYYY-MM-DD` is about Instagram. `x-research-…`, `grok-research-…` and `x-bookmarks-…` are about X.
- **Access:** the folder is read as a service account that only this folder is shared with, with a read-only token that ends after 15 minutes. There is no key. The normal sign-in stays as narrow as it was.
- **Which edition:** the day in the file's name decides, or the day it was changed if the name has none. An edition uses reports up to its own last day, at most 14 days old, of days that no other week has used.
- **Once:** the same words are saved once, whatever the file is called, and the same post in two files counts once, with the newest words. A file with `test` in its name is never used.
- **Late or missing:** the edition is made without it, and that is a gap. No paid search takes its place. The next `research run` in the same week makes a [revision](#revisions) with it, without a second email. If nothing in it can be used, that is no failure.
- **Kept briefly:** an edition's copy of the posts is deleted when it is delivered, and the report itself after 28 days. What stays is the claims, each with the few words that support it.
- **What it counts as:** a report is the tool's word, so its claims have low confidence and say so. On X, only posts with an address become evidence. What the tool says around them gives the web search leads, but never anything about bookmarks, because a search query leaves the house.
- **Bookmarks are private.** A post under a heading about bookmarks, in a list or group with that name, at any depth, or in a file with that name is marked. So is one whose own words say it is bookmarked. A line that looks like a heading about bookmarks counts until the next marked heading: when the shape leaves a doubt, a post counts as private. It can be in the private report. It never reaches the newsletter, an idea, a draft or a script, unless the open part of a report has the same post. The names of earlier themes, which can come from one, are shown only to the private parts. In a week with bookmarks, code names each event after its first open headline, because the model that chose the events saw them. An event that rests only on bookmarks is never searched for. Editions from before 2026-12-30 don't say that they kept bookmarks apart. If one used a report about X, nothing public is made from its ideas, and its events are named after each source instead.

## Posts on X

The report above is the usual way. These three cost money, and are off until `paid_x_api` or `paid_x_search` in `config/research.toml` is on. The first two run before the week's events are chosen, so that a post can become an event.

| | How | What it finds |
|---|---|---|
| Listed accounts | X API, `[[x.watch]]` in `config/sources.toml` | What people we follow said |
| All of X | X API, `[[x.open]]`, by words and a least number of likes | People nobody listed |
| Discussions, and posts about the chosen events | Grok's own search, by meaning | Subjects that no list of words would catch |

- **When:** each search runs once in `every_days`, from where it stopped. The daily collection runs a few of those that are due, and an edition runs the rest. A `dry-run` collection runs none, because they cost money. A search that fails is a gap and stays due.
- **Which edition:** a post belongs to the edition during which it was first found, even if it was written before. So nothing that was paid for is lost.
- **Order:** code gives each post a score from 0 to 100 out of its reactions, their speed, reactions for each view and each follower, the author's followers, words about AI and signs of substance. Weights are in `config/research.toml`. `saket research x` shows each part.
- **Places:** `least_from_open_search` posts come from accounts that aren't listed, if there are that many. One author gets at most `most_per_author`, and near copies are left out.
- **Numbers:** likes, reposts, replies, quotes, bookmarks and views come only from X, with the day they were read. A number X didn't send is unknown: it is left out of the score and never shown as 0. A score is ours and is never written as a fact about a post.
- **Posts a model reports** have no numbers. The first `confirm` of them are looked up at X, which replaces the model's words with the real ones. A post X doesn't have is dropped. The others keep low confidence.
- **Cost:** X charges for each post and doesn't say what a request cost, so it is worked out from the prices in `config/spending.toml`. A search that this month's money doesn't cover isn't sent.
- **Keeping:** copies are private, in `x/posts.json`, and are deleted after 15 days, with or without a credential. When an edition is delivered, its other copies are deleted too. It keeps the posts that it read as evidence.

## Instagram

This program never opens Instagram. It reads what [another tool](#reports-by-other-tools) reported.

- Each post becomes one source, by its address. Text that isn't about one post is kept without a link, section by section.
- They go only into the report's part "How creators present AI on Instagram". No claim in the rest of the report, the other files or later drafts may rest on them. No script, footage or design is copied.
- They help in two other places, without being evidence. The web search gets them as leads, so that news they mention is found at its primary source. The two ideas steps get what was learned about presentation, to choose an opening or a format.
- Reels and carousels are told apart by their address and their notes, and are never compared with each other. Saves, shares and reach that the tool couldn't see stay unknown.

## Carousel ideas

- 5 to 10, the strongest first, from the public claims. Fewer, with the reason, if the evidence has fewer.
- Each has three openings, readers, language, tone, appeal, why somebody would save or share it, the kind of story, a beat for each slide, a look and its claims. An idea without a claim that exists is left out.
- Nothing says how well one will do, because nobody knows.
- `visuals ideas` shows them. For an edition from before there were any, or with `--again`, it makes a list from the claims that are there and keeps it under `visuals/<edition>/`. The edition doesn't change, and nothing is researched again.

## Facts, opinions and forecasts

- Each claim says which of the three it is. In the report, code writes "opinion" or "forecast" beside the link of a claim that isn't a fact.
- A paragraph without a claim is marked *Interpretation*.

## Coverage

The report ends with a table, for each kind of source: how much was found, shown to the model, read in depth and cited in the finished files. Below it are the feeds read, the posts on X, the videos watched and what the models used. Code counts all of it from the saved steps.

## The edition

- Its ID is its Monday in New York. A scheduled run covers up to Monday 21:00, and a run started by hand covers up to that moment. It starts where the last delivered edition ended, or seven days earlier for the first, and never more than fourteen.
- Its files are `research.md`, `executive-summary.md`, `sources.jsonl`, `ideas.json`, `carousel-ideas.md` with the same as `carousel-ideas.json`, `learning.md`, `experiments.md`, `trends.md` and `newsletter.md`. `manifest.json` holds coverage, gaps, usage, cost, checksums and what was sent. `state/` holds each finished step.
- **Again after an interruption:** a finished step is read back, not paid for again.
- **Again after delivery:** nothing happens, unless a report came late. `--new-revision` makes another whole edition for the same week, in a folder ending in `-r2`.
- **From practice to Drive:** `research to-drive` copies a finished practice edition. The first of a week becomes that week's edition and sends its one email. A later one becomes a revision there, without an email. The PDF is made again there.
- **Early editions:** if an edition was made before Monday 21:00, the evening run adds `late-additions.md` with what happened since, and its sources in `late-sources.jsonl`. If nothing since then could be supported, the next edition covers that time instead. It leaves the edition's files alone and sends no second alert.
- **The owner's edits:** a file that no longer matches what was delivered is never overwritten.
- **No supported claim:** no edition and no files. The next run looks again from the start.

## Revisions

A finished edition is never changed by the program. What renews it becomes a new edition next to it, such as `2026-12-28-r3`.

- **A part at a time:** `research refresh` looks again at one or more of `news` (since the edition ended), `first-sources` (for its stories), `youtube`, `x` and `instagram`. Nothing else is collected or read again.
- **What is written again:** the new claims join `sources.jsonl`, and a dated section joins `research.md`. The summary, trends, ideas and newsletter are written again from all claims. After Instagram alone, only the ideas are, for carousels too, because nothing else may rest on it. `learning.md` and `experiments.md` are copied.
- **The owner's work:** `research.md` keeps their edits, and corrected or withdrawn claims stay so. A correction holds for every edition of its week, earlier and later ones and one made whole again, and the newest one counts. Edits in a file that is written again stay in the older edition, and the manifest and the command name them.
- **Which one counts:** `editions/latest.json` names one edition for each week, the newest until the owner chooses another with `research use`. Drafts and posts are made from that one. `editions/history.md` lists every edition: what it came from, what was looked at, its claims, gaps and cost.
- **Approvals:** if the newsletter was written again, posts made from the older one lose their approval. Other posts keep it. Going back with `research use` makes them valid again, but not approved.
- **Cost:** `--estimate` says what the limits allow for that part. The manifest and the report hold what the revision itself used. `--paid` lets one refresh of `x` search X itself.
- **Nothing new:** no edition is made, and the older one still counts.

## Gaps

A source that is down, empty, switched off, without a credential, out of credit or too short to cover the period is listed in the summary, the report and the trends. It never stops the edition. Only the writing provider and storage can.

## The weekly PDF

`this-week-in-ai-private-<edition>.pdf` is the edition as one document to read, in its folder next to the other files. It is private: it holds what people said on X and Instagram, and the owner's ideas.

- **What is in it:** the five highlights, the summary, a reading list, the whole report, what was said on X, Instagram and YouTube, experiments, learning, ideas, stories for carousels, what is missing, and what it cost. Every citation is a link.
- **The reading list** is chosen by the model from the sources the edition read, in three groups: first, next, and when there is time. Each entry says what the owner can do after reading it. A figure in it must be in a claim of that source. If the model can't answer, the sources with the most claims are listed instead.
- **From the files as they are.** `research pdf` makes it again with the owner's edits, without a model unless the reading list is missing.
- **Never in the way:** if it can't be made, the edition is delivered without it, and the email says so.
- It is made with Chrome on the same computer, without a network.

## Emails

- One per edition, to the owner's own address, sent after everything is saved. Its subject is "This Week in AI", with the date. It holds the five highlights, a link to the private folder, the number of gaps, the cost and the PDF.
- A PDF over 17 MB isn't attached. The link leads to it.
- A revision sends none. `research pdf --email` sends the edition that counts when the owner asks.
- It is recorded before it is sent. If the answer is lost, it counts as sent, so an alert can be missed but never repeated. A clear refusal is tried again by the next run.
- An edition that fails sends one alert that names the kind of problem. On Monday only the later run does. A failed collection shows as failed on GitHub and sends nothing, because the next one covers it.

## Collection

`saket research collect` saves headlines without any model, and runs a few searches of X if it has a credential. Each feed remembers when it was last read, with twelve hours of overlap, so a missed day is covered by the next. A feed that fails keeps its old time.

## Schedule

`.github/workflows/research.yml` runs at 21:00 on Monday, again at 23:17, and collects at 07:07 every day, in New York time. It runs only from `main`, in one queue with every other workflow that writes to Drive, and does nothing on a schedule until the repository variable `RESEARCH_SCHEDULE` is `on`. GitHub can delay or drop a scheduled run, and turns schedules off after 60 days without activity in a public repo.

## Storage

- `offline` and `dry-run` write to `data/<mode>/`, which Git ignores. `production` writes to one folder in the owner's Google Drive.
- Drive access covers only what this app created. A file's ID is fixed before it is created, so a lost answer can't make a second copy.
- Drive has no locking. Don't run production on a Mac while a cloud run is active.
