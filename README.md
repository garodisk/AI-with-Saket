# AI with Saket

The system behind AI with Saket. It researches AI news, helps turn it into newsletters, posts and short videos, and learns from what the audience found useful. Nothing is published without the owner's approval.

It is being built, and it doesn't do research yet. See [the product summary](docs/product.md), [the plan](docs/plan.md) and [the current status](docs/STATUS.md).

## Set up a computer

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [gitleaks](https://github.com/gitleaks/gitleaks#installing). On a Mac, `make` and `git` come with Apple's command line tools.
2. Run `make setup`. It installs the project, adds the pre-commit hook and creates an empty `.env` if there isn't one.
3. Run `make check`. It needs no credentials.

| Command | What it does |
|---|---|
| `make quick` | Fast checks, for while you work |
| `make check` | Every check, before a merge |
| `make format` | Fixes formatting |
| `uv run saket edition` | Shows this week's edition |
| `uv run saket jobs` | Shows each job's provider and whether its credential is there |

## Credentials

Tests and offline runs need none. For live runs, [`config/providers.toml`](config/providers.toml) picks a provider and sign-in for each job, and you fill in only what those choices need. To check one job, name it: `uv run saket jobs write`.

| Setting | Where it comes from |
|---|---|
| `SAKET_CLAUDE_SUBSCRIPTION_TOKEN` | Run `claude setup-token` while signed in to your own Claude plan. No API key needed. It lasts a year |
| `SAKET_CLAUDE_API_KEY` | Claude Console. Paid |
| `SAKET_CODEX_LOGIN_DIR` | A folder with a ChatGPT sign-in just for the product. Run `mkdir -p ~/.codex-saket && CODEX_HOME=~/.codex-saket codex login`, then use that folder. Codex's own `~/.codex` is refused. Mac only |
| `SAKET_CODEX_API_KEY` | OpenAI Platform. Paid |
| `SAKET_GEMINI_FREE_KEY` | Google AI Studio, in a project without billing. Google may use what is sent, so it gets public videos only |
| `SAKET_GEMINI_PAID_KEY` | Google AI Studio, in a project with billing. Paid |
| `SAKET_GROK_API_KEY` | xAI Console. Paid from prepaid credit. Leave automatic top-up off |

**On your computer:** open `.env` in an editor and paste each value after its `=`. Git ignores this file, and Claude Code is blocked from opening it. Never paste a credential into a chat, an issue or a tracked file.

**On GitHub:** nothing is needed until the first cloud research run. Then, once:

1. In the repo, open **Settings**, **Environments**, **New environment**, and name it `production`.
2. Under **Deployment branches and tags**, choose **Selected branches and tags** and add `main`.
3. Under **Environment secrets**, add each setting that `uv run saket jobs` lists, with the same name. Don't add them as repository secrets, which every branch can use.

**If a credential leaks,** cancel it where it was made first, then replace it. Deleting it from Git isn't enough.
