# Spec

What the product does today, and the rules it keeps. When the code and this file disagree, one of them is wrong. What comes later is in `plan.md`.

Today it is a foundation: a command-line program, `saket`, with no live providers. It can say which edition a moment belongs to and which provider each job would use.

When this file gets long, move each area to `specs/<area>.md` and keep an index here.

## Editions

- An edition is one week's research, and its ID is the date of its Monday in New York, such as `2026-12-28`.
- A week runs from Monday 00:00 to the next Monday 00:00, in `America/New_York`. Its scheduled start is Monday 21:00.
- A time without a timezone is refused.

## Kinds of run

- `offline` is the default. Every job uses the `fake` provider, whatever the settings say, and no credential is read.
- `dry-run` uses the real providers. It doesn't deliver, alert or publish.
- `production` uses the real providers and delivers.

## Providers

- `config/providers.toml` gives each job a provider, a sign-in and, if needed, a model. An unknown name or option is an error.
- A job asks for text with a `Request` and gets a `Result` with its usage. Only provider modules know which provider that is.
- A provider that isn't built yet is an error in `dry-run` and `production`.

| Provider | Sign-in | Setting it reads |
|---|---|---|
| `claude` | `subscription` | `SAKET_CLAUDE_SUBSCRIPTION_TOKEN` |
| `claude` | `paid_key` | `SAKET_CLAUDE_API_KEY` |
| `codex` | `subscription` | `SAKET_CODEX_LOGIN_DIR`, never in GitHub Actions |
| `codex` | `paid_key` | `SAKET_CODEX_API_KEY` |
| `gemini` | `free_key` | `SAKET_GEMINI_FREE_KEY` |
| `gemini` | `paid_key` | `SAKET_GEMINI_PAID_KEY` |
| `grok` | `paid_key` | `SAKET_GROK_API_KEY` |

- `paid_key` needs `max_usd_per_run`. The other sign-ins refuse it, since they have no price.
- On a Mac, settings come from `.env`, and a real environment variable wins over it. On GitHub they come from the `production` environment. `.env.example` lists every setting, and a test keeps it complete.
- `saket jobs` checks the credentials that the current settings need, or those of the jobs named after it. It shows whether each one is there, never its value, and doesn't sign in.
- Only the setting in the table is used. If it is missing, the run stops and names it. Nothing else is tried.
- A provider's command-line tool gets a clean environment: that one credential, the few system settings it needs, and a home folder of its own. It can't see the coding agent's sign-in, or any other credential.
- The program can't tell whether a Gemini key's Google project has billing turned on. The owner makes the free key in a project without billing.

## Logs

- A log line is a named event with numbers, dates, true or false values and fixed names. Free text is refused, so source text can't leak by accident.
- An unexpected error prints its type and where it happened, never its message.
- An error written for the owner, such as a missing setting, prints its message. It never contains a value from outside the program.

## Checks

- `make quick`: formatting, linting, types and the fast tests.
- `make check`: all of those, plus the slow tests, coverage of at least 80% of `src/`, secrets in the files and history, and tracked files that `.gitignore` says don't belong. It runs every check and lists what failed.
- Before a commit: formatting, linting, secrets and private files, on what is staged.
- When Claude Code finishes a turn with uncommitted changes: `make quick`. A failure is sent back once.
- Claude Code can't read or edit `.env`. For shell commands this is best effort: a script that opens the file itself would get past it.
- GitHub runs `make check` on every push, with no secrets.
- Tests can't open a network connection or see a real `SAKET_…` setting. Coverage leaves out `tools/` and `.claude/hooks/`, which the slow tests run for real.
