# Backlog

Bugs, requests, experiments and known limits that come out of real use. The phases are in `plan.md`, and what is proved is in `STATUS.md`.

**To add something,** tell Claude Code or Codex in plain words, or add a line yourself. Give it the next number, a type, a date and what you saw or want. Say how you'll know it is done. Keep private details out: this file is public.

**To work on something,** move it to "Now", follow the six stages in `AGENTS.md`, and move it to "Done" with the commit.

Types: `bug`, `request`, `experiment`, `limit`.

## Now

| # | Type | Added | What | Done when |
|---|---|---|---|---|
| 22 | request | 2026-12-28 | Compare the baseline edition with one from the improved research | The owner says which is more useful, and why |
| 23 | experiment | 2026-12-28 | Compare the price of X searches with X's console. X's own count of posts is the same as ours, and its price page says authors are charged too, but its API doesn't tell the amount | The amount in the console matches ours: $0.93 for the searches of 2026-12-28 |
| 24 | experiment | 2026-12-28 | Check whether the posts Grok finds through OpenRouter are real. The cost is known: about $0.35 for an edition | A sample is opened by hand and noted in `STATUS.md` |

## Next

| # | Type | Added | What | Done when |
|---|---|---|---|---|
| 1 | request | 2026-12-28 | WhatsApp alerts. They need a Meta business account and cost a little per message | An edition's alert arrives on WhatsApp |
| 25 | request | 2026-12-28 | Buffer's three free channels are Instagram, LinkedIn and X. YouTube is connected there now, so LinkedIn has no place yet. YouTube's direct publisher is built and offline-tested, and off (`through` in `config/publishing.toml`). Left: the owner's YouTube sign-in and one private test upload there, then LinkedIn in YouTube's place in Buffer | One approved test post on each channel, and one private test upload on YouTube |
| 55 | request | 2026-12-30 | An educational PDF carousel as a LinkedIn draft, through Buffer. Uploading the PDF, its asset ID, its title and the draft are built, and match Buffer's upload guide of December 2026. Missing: LinkedIn is `send = "by_hand"` in `config/publishing.toml`, and must become `"draft"` once it is connected. A plain carousel has at most 9 pages and a story 12, and the owner wants 5 to 20: a longer one needs higher limits in `config/visuals.toml` and a look at every page | An approved PDF of 8 pages is a draft in Buffer, with its title and caption, and nothing is public. Then one of 20 pages is drawn without a crowded page |
| 33 | request | 2026-12-28 | Avatar videos through HeyGen's MCP connection in the product's own Codex sign-in, on the owner's HeyGen plan. Three ways to make a video: a real recording, an avatar that Codex then edits, or a mix with supporting pictures. Each ends in the usual review, revision, approval and publishing. Ordering through the plan is built and offline-tested. Left: a real order, and the other two ways | One short avatar video and one mixed video, each approved before its credits were used |
| 26 | request | 2026-12-28 | Steps 2 and 3 of `plan.md` | See there |
| 2 | request | 2026-12-28 | Require CI to pass before anything reaches `main`. The steps are in `SETUP.md`, "Turn on the cloud". The setting is the owner's | A failing pull request can't be merged |
| 42 | experiment | 2026-12-29 | See whether a send that waits for the owner's yes on GitHub holds back a second send. GitHub's documentation doesn't say | Two sends are started, the second is approved first, and what happened is noted here |

## Known limits

| # | Added | Limit |
|---|---|---|
| 36 | 2026-12-29 | `research refresh first-sources` opens the articles again to find their links, for editions made before links were kept |
| 37 | 2026-12-29 | Google Photos gives a video only as Google's own copy, not the original. The Picker offers nothing else. For full quality, share the recording to Drive |
| 38 | 2026-12-29 | A recording that came from Photos and the same one from Drive are two different files, so they aren't recognized as copies |
| 39 | 2026-12-29 | `newsletter to-drive` takes about five minutes, because it copies about 150 small files one after another |
| 43 | 2026-12-29 | A correction reaches every edition of its week, but not other weeks. The same fact in an older edition is corrected there |
| 44 | 2026-12-30 | Drive has no locks. Publishing commands take turns through a file there, wherever they run, look again right before each post, and save only their own changes. Two could still overlap if Drive shows a new file late, or if a computer sleeps in the second between that look and the send. Other production commands take no turns between a computer and GitHub: [run one at a time](MIGRATION.md#more-than-one-computer) |
| 52 | 2026-12-29 | If HeyGen's API accepts a video and then fails to make it, the estimate stays counted in the month. Whether HeyGen charges for that isn't known, so it counts as spent. If its bill says no, raise the limit for that month |
| 53 | 2026-12-29 | A Google Doc that couldn't be opened three times is still asked for in each run. That is one small request, and it is how the Doc comes in once you have shared it properly |
| 54 | 2026-12-30 | Windows without WSL2 isn't supported: providers can't be kept apart from the owner's own sign-in there, and nothing was tested. [WSL2](MIGRATION.md#windows-with-wsl2) is the way. It has the same Linux as the checks on GitHub, but no one has tried it on a laptop yet |
| 45 | 2026-12-29 | Only `publishing` is checked for its locks before it is used. Nothing checks `production`, or that `main` is protected |
| 46 | 2026-12-29 | Avatar orders have no lock across computers. Order from one Mac only |
| 47 | 2026-12-29 | After a week with four or more editions, "earlier themes" repeats that one week |
| 48 | 2026-12-29 | Why an answer was refused can quote the model's own words in the second try. The steps that write have no tools, so the effect is small |
| 49 | 2026-12-29 | Pillow 13.0.0 has a published weakness in `ImageMath` (CVE-2026-137940) without a fix. The project doesn't use that part. Update when a fixed version is out |
| 50 | 2026-12-29 | The two command-line tools from npm are pinned, but npm has no lock file here. Today both need only their own packages, at exact versions. Look again when they are updated |
| 51 | 2026-12-29 | FFmpeg isn't told which kinds of address it may open. It only gets files that the program made or copied, and no way to use this was found |
| 28 | 2026-12-28 | Search words on X are English, so posts in Hindi script are rarely found. Grok's search covers some |
| 3 | 2026-12-28 | The hook that protects `.env` is best effort for shell commands |
| 4 | 2026-12-28 | The private-file check knows names and types. It can't tell that private text was pasted into a normal document |
| 5 | 2026-12-28 | Drive has no locking, so don't run production on a Mac during a cloud run, and publish from one Mac only |
| 6 | 2026-12-28 | Saved headlines and steps in Drive are never cleaned up. They are small |
| 11 | 2026-12-28 | The speech model often leaves out "um" without a trace, so some fillers stay in the video. Ask for a cut by the words around it |
| 12 | 2026-12-28 | Projects from practice runs stay in `data/` on one Mac. Those made with `--mode production` are in Drive |
| 40 | 2026-12-29 | The best take is chosen from its words. The program doesn't look at the picture, the light or the tone of voice |
| 41 | 2026-12-29 | Sentences can't be put in another order, except that a later take moves to the place of the one it replaces |
| 13 | 2026-12-28 | Captions follow the times the speech model gives, which can be a tenth of a second off |
| 14 | 2026-12-28 | A landscape recording is cropped to its middle. It doesn't follow the speaker |
| 15 | 2026-12-28 | More than about a second without words is always shortened, also when something is being shown silently. `review.md` lists it, and `longest_pause` in `config/video.toml` changes it for every video |
| 17 | 2026-12-28 | Buffer's guide and reference disagree: whether a new post must say `needsApproval` and `assets`, and whether posts are sorted by one rule or a list. We send the first two and don't sort. The first test draft settles it |
| 18 | 2026-12-28 | A video over 100 MB can't be sent, because it goes to Buffer in one piece. That is about ten minutes at our quality |
| 19 | 2026-12-28 | Until the cloud engine is live, posts can be approved only on the Mac. On a phone, Buffer's own draft screen is the last check |
| 20 | 2026-12-28 | A post made directly in Buffer has no audience, format or language, so it is counted but not compared. Make posts with `saket publish` to have labels |
| 21 | 2026-12-28 | A piece published on Sunday evening isn't in that Sunday's count of pieces |
| 9 | 2026-12-28 | An app limited to its own files can't see a file that Muse made, in Muse's own folder. That was tried. Whether it sees one that a phone adds to our folder is still open: `saket inbox look` settles it. If not, share that folder with the research reader too |
| 31 | 2026-12-28 | The cloud can't read the research folder yet. It needs Workload Identity Federation, so that GitHub gets a short token without a key, and `id-token: write` in the workflow. Google's page asks for billing on the project, which has to be tried. Until then a cloud edition names the gap, unless the report was imported from the Mac |
| 10 | 2026-12-28 | Posts on X and pages behind a login can't be opened from the inbox. Paste the text into a note |
| 29 | 2026-12-28 | Two runs that ask for money at the same moment can each get the last of a month's limit, because Drive has no locking. No amount is lost from the count, and the limit at the service itself still holds |
| 7 | 2026-12-28 | News that breaks after an early Monday edition is in `late-additions.md` only, not in the newsletter |
| 8 | 2026-12-28 | If GitHub stops a run at its time limit of 150 minutes, no failure alert is sent. The next run still continues from the saved steps |

## Ideas

- Clips made by AI for B-roll, first with Veo 3.1 Lite at about $0.20 for four seconds, with the same approval and price rules as HeyGen. Prices and the order of sources are in `specs/video.md`.
- Quiet background music from a folder of the owner's own licensed tracks.
- Send an edit to a normal video editor, as an OpenTimelineIO or FCPXML file.
- Look up a note's unsourced facts with web search, so they can be used with a source.
- An independent spot check of ten claims a month, kept as a score.
- Apify, only if a permitted source turns out to be unreachable without it.

## Done

| # | Done | What |
|---|---|---|
| 35 | 2026-12-28 | An edition follows the links in the articles it reads to the maker's own page, the paper or the law, at most two for each story. Tried on the stories of the first full edition: six more first sources, for four stories. News sites that don't link to their source, such as some Indian ones, still leave a story without one |
| 34 | 2026-12-28 | One record of what every service uses, with summaries, an estimate, a comparison with the services' own numbers and a warning at 80%. HeyGen through MCP joins it with 33 |
| 27 | 2026-12-28 | Dry runs and production share one record of the month's spending in Drive |
