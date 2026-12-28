# AI with Saket

The system behind AI with Saket. It researches AI news every week, turns it into newsletters, posts and short videos, and learns from what the audience found useful. Nothing is published without the owner's approval.

It is one Python program, `saket`. It runs on a Mac and, on a schedule, in GitHub Actions. Private results go to the owner's Google Drive, never to this public repo.

## What works today

Each workflow is built and tested with made-up data first, then checked against the real service with real credentials. **[docs/STATUS.md](docs/STATUS.md) says which is which.** Don't read "built" as "proved live".

## Try it in five minutes

It needs no credentials, costs nothing and sends nothing.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [gitleaks](https://github.com/gitleaks/gitleaks#installing). On a Mac, `make` and `git` come with Apple's command line tools.
2. Run `make setup`, then `make check`.
3. Run `uv run saket research run`. It makes an edition from made-up news in `data/offline/editions/`.

## Where to go next

| To | Read |
|---|---|
| Set up a computer, credentials, GitHub or another provider | [docs/SETUP.md](docs/SETUP.md) |
| Use a workflow, ask for a change or fix a problem | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) |
| Learn how it is built, and AI engineering along the way | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| See what is proved, and how | [docs/STATUS.md](docs/STATUS.md) |
| Report a bug or an idea | [docs/BACKLOG.md](docs/BACKLOG.md) |
| Know what the product is for, its rules and its phases | [docs/product.md](docs/product.md), [docs/spec.md](docs/spec.md), [docs/plan.md](docs/plan.md) |
| Continue the work as a coding agent | [AGENTS.md](AGENTS.md) |
