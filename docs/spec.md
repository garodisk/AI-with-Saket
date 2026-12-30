# Spec

What the product does, and the rules it keeps. When the code and this file disagree, one of them is wrong. `STATUS.md` says what has been proved and how. `ARCHITECTURE.md` says how it is built.

| Area | File |
|---|---|
| Rules for everything | This file |
| Weekly research | [specs/research.md](specs/research.md) |
| Posts and scripts | [specs/drafts.md](specs/drafts.md) |
| The newsletter | [specs/newsletter.md](specs/newsletter.md) |
| Visuals | [specs/visuals.md](specs/visuals.md) |
| Inbox | [specs/inbox.md](specs/inbox.md) |
| Video | [specs/video.md](specs/video.md) |
| Publishing | [specs/publishing.md](specs/publishing.md) |
| Analytics | [specs/analytics.md](specs/analytics.md) |

## Kinds of run

- `offline` is the default. It uses made-up pages and answers, reads no credential and opens no connection.
- `dry-run` uses real sources and models, and writes to `data/dry-run/`. Only what it used and cost goes to Drive, if Google is set up. It doesn't deliver, alert or publish. It can use plan limits, and paid credit within a cap.
- `production` uses real services and Google Drive.

## Editions

An edition's ID is the date of its Monday in New York, such as `2026-12-28`. A week runs from Monday 00:00 to the next, in `America/New_York`. A time without a timezone is refused.

## Settings and credentials

- Settings are the tracked files in `config/`. An unknown name is an error, so a typo can't be ignored. Prompts and the brand voice are Markdown files there too.
- Credentials are `SAKET_…` settings, from `.env` on a Mac and the `production` environment on GitHub. A real environment variable wins over `.env`. `.env.example` lists every one, and a test keeps it complete.
- `saket setup` shows which credentials each workflow needs with the current settings and whether they are filled in. It never shows a value and doesn't sign in.
- A missing credential is an error that names it. Nothing else is tried in its place.

## Model providers

- `config/providers.toml` gives each job a provider, a sign-in and, if needed, a model. A provider that can't do a job is refused.

| Job | Can be done by |
|---|---|
| `write`, `design` (visuals), `edit` (videos) | `claude`, `codex`, `gemini`, `openrouter` |
| `search_web` | `claude`, `codex` |
| `watch_video` | `gemini` |
| `search_x` | `openrouter`, with a Grok model, or `grok` |

| Provider | Sign-in |
|---|---|
| `claude` | `subscription` or `paid_key` |
| `codex` | `subscription`, never in GitHub Actions, or `paid_key` |
| `gemini` | `free_key` or `paid_key` |
| `grok` | `paid_key` |
| `openrouter` | `paid_key`, with a model named and a key that has its own credit limit |

- A `paid_key` needs `max_usd_per_run`. When the cap is reached, nothing more is asked in that run. One request can go past it, so the real limit is the account's prepaid balance.
- `openrouter` stays with the model and company it was given. For writing, it refuses companies that keep what they are sent.
- A paid request that gets no answer isn't repeated, and counts as having used the whole cap.
- `claude` and `codex` run as their own command-line tools in an empty folder with an empty home, one credential and no other setting. The coding agents' own sign-ins are out of reach.
- The program can't tell whether a Gemini key's project has billing turned on.

## Spending

- `config/spending.toml` holds the most each paid service may cost in a calendar month (UTC). A paid service without a line there can't be used.
- What a request may cost is set aside before it is sent and corrected afterwards. A refused request costs nothing. If the answer or its cost is lost, the whole amount stays counted.
- One request can cost more than what was set aside, so a month can end slightly over its limit. The next request is then refused.
- Dry runs and production share one record in Drive once Google is set up. Without Google, a computer's dry runs keep their own.
- Drive can't lock a file, so each kind of run writes a file of its own, `spending/<month>/<place>-<workflow>.json`, and the limit counts all of them. Two runs that ask at the same moment can each still get the last of a limit.
- If that record can't be read, nothing is bought. The rest of an edition goes on and says that what is left isn't known.
- A warning comes when 80% of a month's limit is used (`warn_from`).
- X says how many posts it gave, not what they cost, so the price is worked out from `x_prices`. A post or author asked for again on the same UTC day is charged once.
- A used-up limit, a missing credential or a refused payment never starts another paid service in its place.

### The record of use

- Every run that uses Claude, Codex, Gemini, OpenRouter, Grok, X, YouTube's data or HeyGen's API writes one file, `usage/<month>/<time>-<workflow>.json`: service, model, way of signing in, job, requests, errors, repeats, time, tokens, other units such as posts, video minutes or quota units, and the charge.
- Each line says whether a plan, a free tier or money paid for it. What a plan's use would have cost through an API is kept only when the tool says it, and is never added to a charge.
- Buffer, Gmail and Drive cost nothing and aren't counted. What HeyGen, Claude Code or Codex use when the owner works in them directly isn't either.
- An edition counts what all its runs used, also in a step that failed, and names what the daily collections before it were charged.
- A figure that no service gives is left out and named as not known. That includes what is left of a plan's own limits.
- The record never holds a prompt, an answer, a search or a credential. It decides nothing: only the month's limits stop a request.

## Reading the web

Only https pages at public addresses are read. The address is checked and then connected to directly, again on every redirect. Pages over 8 MB are refused. Certificates are checked against the computer's own list.

## Logs

- A log line is a named event with numbers, dates, true or false values and fixed names. Free text is refused, so source text can't leak by accident. On GitHub a name the owner may have chosen, such as a video project's, shows as `hidden`, and the email has it.
- An unexpected error prints its type and where it happened, never its message. An error written for the owner prints its message, which never holds a credential, source text or model output.

## Commands in the cloud

`operate.yml` runs one of the program's own commands, asked for by an agent without credentials or by the owner's phone. There is no second set of logic.

- **An allow-list** in `cloud.py` says which commands, and which of three jobs runs each. A job has only the credentials it needs. Making an edition, spending money, signing in and approving aren't on it. That GitHub's own settings are right can't be tested here: `SETUP.md` lists them.
- **The command is checked twice** by the program's own parser: before it is started, and on GitHub. No shell sees it. Files are named by their inbox name, so a command can't read the computer's own files.
- **Sending** is a job of its own, in the environment `publishing`, which waits for the owner's yes on GitHub. It also needs the post's approval, like everywhere. GitHub makes a missing environment by itself, without that wait. So the program first asks GitHub whether `publishing` has a required reviewer and allows only chosen branches, and sends nothing if it hasn't, or if it can't tell.
- **The key for uploading to YouTube** is only in `publishing`. Every other job runs without a reviewer, so none of them has it.
- **One queue:** every workflow that writes to Drive shares one, and up to 100 runs wait their turn. Sending has a queue of its own, so that waiting for a yes holds up nothing else. A send can so overlap with another command. Saving the list of posts therefore puts in only what that run changed, a post that went out never becomes unsent, and a send looks once more just before the post goes out. Every publishing command in production also takes a turn in Drive (`publishing/turn-….json`): it says so first, waits, looks, and stops if another computer or GitHub has the turn. It says so and looks again right before each post goes out. A turn that isn't renewed ends after 45 minutes.
- **Private words:** GitHub doesn't list a run's inputs publicly, and the program takes the command from the event's file, because GitHub prints environment variables. Answers, errors, costs and links go to the owner by email. The log has names and counts.
- **Providers:** `[cloud]` in `config/providers.toml` replaces a provider that can't sign in there. It is a setting, not a fallback: if it fails, nothing else is tried.

## Backups

- `saket backup code` keeps `main` as GitHub has it, and `saket backup private` keeps `data/` and `.private/`. Each is a new folder. No command changes or deletes an older one.
- No credential goes into one. `.env` files are left out, gitleaks looks through the unpacked files and the whole history, and the program looks for each of the owner's own keys. If it finds one, or gitleaks is missing, nothing is kept.
- The private one takes only texts and pictures, by the endings of their names. Recordings and videos of any kind stay out, and it says how many files it left out.
- The code must be the same as the commit, file by file. Each uploaded file is read back and compared. The checksums are written last.
- They run only on the owner's computer.

## Checks

- `make quick`: formatting, linting, types and the fast tests.
- `make check`: those, plus the slow tests, coverage of at least 80% of `src/`, secrets in the files and history, and files that `.gitignore` keeps out but Git has, now or in the past. It runs every check and lists what failed.
- Before a commit: formatting, linting and secrets on what is staged, and the private-file check.
- When Claude Code finishes a turn with uncommitted changes: `make quick`. A failure is sent back once.
- Claude Code can't read or edit `.env`. For shell commands this is best effort: a script that opens the file itself, or a recursive search of the whole folder, would get past it.
- GitHub runs `make check` on every push, with no secrets.
- Tests can't open a network connection from their own process or see a real `SAKET_…` setting. Coverage leaves out `tools/` and `.claude/hooks/`, which tests run as separate programs.
