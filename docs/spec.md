# Spec

What the product does, and the rules it keeps. When the code and this file disagree, one of them is wrong. `STATUS.md` says what has been proved and how. `ARCHITECTURE.md` says how it is built.

| Area | File |
|---|---|
| Rules for everything | This file |
| Weekly research | [specs/research.md](specs/research.md) |
| Newsletters and posts | [specs/drafts.md](specs/drafts.md) |
| Inbox | [specs/inbox.md](specs/inbox.md) |
| Video | [specs/video.md](specs/video.md) |
| Publishing | [specs/publishing.md](specs/publishing.md) |
| Analytics | [specs/analytics.md](specs/analytics.md) |

## Kinds of run

- `offline` is the default. It uses made-up pages and answers, reads no credential and opens no connection.
- `dry-run` uses real sources and models, and writes to `data/dry-run/`. It doesn't deliver, alert or publish. It can use plan limits, and paid credit within a cap.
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
| `write` | `claude`, `codex`, `gemini` |
| `search_web` | `claude`, `codex` |
| `watch_video` | `gemini` |
| `search_x` | `grok` |

| Provider | Sign-in |
|---|---|
| `claude` | `subscription` or `paid_key` |
| `codex` | `subscription`, never in GitHub Actions, or `paid_key` |
| `gemini` | `free_key` or `paid_key` |
| `grok` | `paid_key` |

- A `paid_key` needs `max_usd_per_run`. When the cap is reached, nothing more is asked in that run. One request can go past it, so the real limit is the account's prepaid balance.
- A paid request that gets no answer isn't repeated, and counts as having used the whole cap.
- `claude` and `codex` run as their own command-line tools in an empty folder with an empty home, one credential and no other setting. The coding agents' own sign-ins are out of reach.
- The program can't tell whether a Gemini key's project has billing turned on.

## Reading the web

Only https pages at public addresses are read. The address is checked and then connected to directly, again on every redirect. Pages over 8 MB are refused. Certificates are checked against the computer's own list.

## Logs

- A log line is a named event with numbers, dates, true or false values and fixed names. Free text is refused, so source text can't leak by accident.
- An unexpected error prints its type and where it happened, never its message. An error written for the owner prints its message, which never holds a credential, source text or model output.

## Checks

- `make quick`: formatting, linting, types and the fast tests.
- `make check`: those, plus the slow tests, coverage of at least 80% of `src/`, secrets in the files and history, and files that `.gitignore` keeps out but Git has, now or in the past. It runs every check and lists what failed.
- Before a commit: formatting, linting and secrets on what is staged, and the private-file check.
- When Claude Code finishes a turn with uncommitted changes: `make quick`. A failure is sent back once.
- Claude Code can't read or edit `.env`. For shell commands this is best effort: a script that opens the file itself, or a recursive search of the whole folder, would get past it.
- GitHub runs `make check` on every push, with no secrets.
- Tests can't open a network connection from their own process or see a real `SAKET_…` setting. Coverage leaves out `tools/` and `.claude/hooks/`, which tests run as separate programs.
