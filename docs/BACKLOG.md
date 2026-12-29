# Backlog

Bugs, requests, experiments and known limits that come out of real use. The phases are in `plan.md`, and what is proved is in `STATUS.md`.

**To add something,** tell Claude Code or Codex in plain words, or add a line yourself. Give it the next number, a type, a date and what you saw or want. Say how you'll know it is done. Keep private details out: this file is public.

**To work on something,** move it to "Now", follow the six stages in `AGENTS.md`, and move it to "Done" with the commit.

Types: `bug`, `request`, `experiment`, `limit`.

## Now

| # | Type | Added | What | Done when |
|---|---|---|---|---|
| 22 | request | 2026-12-28 | Compare the baseline edition with one from the improved research | The owner says which is more useful, and why |
| 23 | experiment | 2026-12-28 | Measure what one X search costs, and whether an author that comes with a post is charged | `x_prices` in `config/spending.toml` matches the console, and the number of posts is set again |
| 24 | experiment | 2026-12-28 | Measure what one Grok search through OpenRouter costs, and whether its posts are real | The cost is in `STATUS.md` |

## Next

| # | Type | Added | What | Done when |
|---|---|---|---|---|
| 1 | request | 2026-12-28 | WhatsApp alerts. They need a Meta business account and cost a little per message | An edition's alert arrives on WhatsApp |
| 25 | request | 2026-12-28 | Buffer's three free channels are Instagram, LinkedIn and X. YouTube gets a direct publisher of its own, after the first live edition, and is uploaded by hand until then. The publishing settings and guides still describe the earlier choice | One approved test post on each channel, and one private test upload on YouTube |
| 33 | request | 2026-12-28 | Avatar videos through HeyGen's MCP connection in the product's own Codex sign-in, on the owner's HeyGen plan. Three ways to make a video: a real recording, an avatar that Codex then edits, or a mix with supporting pictures. Each ends in the usual review, revision, approval and publishing. Check the sign-in, avatar and voice first, ask before using credits, and never fall back to the paid API, which stays an option for unattended runs | One short avatar video and one mixed video, each approved before its credits were used |
| 34 | request | 2026-12-28 | One record of what every service uses: calls, tokens, minutes, time taken, errors, retries, cost and what is left of each budget, for each run, week and month. Keep apart what a plan includes, what is free, what it would have cost through an API and what was really charged. Compare with the provider's own number where there is one, and never make a figure up. Add a short cost part to the report, an estimate before a run and plain questions such as “what did today's research cost?” Builds on `spending.py` | Each question has an answer from real records, and a warning comes at 80% |
| 35 | request | 2026-12-28 | Read each story's first source. The first full edition used news about a launch where the maker's own page was found by web search but not chosen | Most launches in an edition cite the maker's own page |
| 26 | request | 2026-12-28 | Steps 2 and 3 of `plan.md` | See there |
| 2 | request | 2026-12-28 | Require CI to pass before anything reaches `main` | A failing pull request can't be merged |

## Known limits

| # | Added | Limit |
|---|---|---|
| 27 | 2026-12-28 | Spending on a computer's dry runs and in the cloud is counted separately. The limit at the service covers both |
| 28 | 2026-12-28 | Search words on X are English, so posts in Hindi script are rarely found. Grok's search covers some |
| 3 | 2026-12-28 | The hook that protects `.env` is best effort for shell commands |
| 4 | 2026-12-28 | The private-file check knows names and types. It can't tell that private text was pasted into a normal document |
| 5 | 2026-12-28 | Drive has no locking, so don't run production on a Mac during a cloud run, and publish from one Mac only |
| 6 | 2026-12-28 | Saved headlines and steps in Drive are never cleaned up. They are small |
| 11 | 2026-12-28 | The speech model often leaves out "um" without a trace, so some fillers stay in the video. Ask for a cut by the words around it |
| 12 | 2026-12-28 | Video projects stay in `data/` on one Mac. Copy that folder to move them |
| 13 | 2026-12-28 | Captions follow the times the speech model gives, which can be a tenth of a second off |
| 14 | 2026-12-28 | A landscape recording is cropped to its middle. It doesn't follow the speaker |
| 15 | 2026-12-28 | More than about a second without words is always shortened, also when something is being shown silently. `review.md` lists it, and `longest_pause` in `config/video.toml` changes it for every video |
| 16 | 2026-12-28 | HEIC photos can't be shown in a video. Save them as JPEG |
| 17 | 2026-12-28 | Buffer's guide and reference disagree: whether a new post must say `needsApproval` and `assets`, and whether posts are sorted by one rule or a list. We send the first two and don't sort. The first test draft settles it |
| 18 | 2026-12-28 | A video over 100 MB can't be sent, because it goes to Buffer in one piece. That is about ten minutes at our quality |
| 19 | 2026-12-28 | Posts can be approved only on the Mac. On a phone, Buffer's own draft screen is the last check |
| 20 | 2026-12-28 | A post made directly in Buffer has no audience, format or language, so it is counted but not compared. Make posts with `saket publish` to have labels |
| 21 | 2026-12-28 | A piece published on Sunday evening isn't in that Sunday's count of pieces |
| 9 | 2026-12-28 | An app limited to its own files can't see a file that Muse made, in Muse's own folder. That was tried. Whether it sees one that a phone adds to our folder is still open: `saket inbox look` settles it. If not, share that folder with the research reader too |
| 31 | 2026-12-28 | The cloud can't read the research folder yet. It needs Workload Identity Federation, so that GitHub gets a short token without a key, and `id-token: write` in the workflow. Google's page asks for billing on the project, which has to be tried. Until then a cloud edition names the gap, unless the report was imported from the Mac |
| 10 | 2026-12-28 | Posts on X and pages behind a login can't be opened from the inbox. Paste the text into a note |
| 29 | 2026-12-28 | The inbox and the research edition can run in the cloud at the same moment. If both spend, one of the two amounts can be lost from the month's count. The limit at the service itself still holds |
| 7 | 2026-12-28 | News that breaks after an early Monday edition is in `late-additions.md` only, not in the newsletter |
| 8 | 2026-12-28 | If GitHub stops a run at its time limit of 150 minutes, no failure alert is sent. The next run still continues from the saved steps |

## Ideas

- Muse or Seedance for B-roll, with the same approval and price rules as HeyGen.
- Quiet background music from a folder of the owner's own licensed tracks.
- Send an edit to a normal video editor, as an OpenTimelineIO or FCPXML file.
- Look up a note's unsourced facts with web search, so they can be used with a source.
- An independent spot check of ten claims a month, kept as a score.
- Apify, only if a permitted source turns out to be unreachable without it.

## Done

Nothing yet.
