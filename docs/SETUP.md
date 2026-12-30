# Setup

How to install the project, get each credential, turn on the cloud and move to another computer. Nothing here is needed for offline runs.

## Install

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [gitleaks](https://github.com/gitleaks/gitleaks#installing). On a Mac, `make` and `git` come with Apple's command line tools.
2. Clone the repo and switch to `dev`, where the work is. `main` is only what runs in the cloud.

   ```
   git clone https://github.com/garodisk/AI-with-Saket.git
   cd AI-with-Saket
   git switch dev
   ```

3. Run `make setup`. It installs the project, adds the pre-commit hook and creates an empty `.env` if there isn't one.
4. Run `make check`. Every line should say `PASS`.

**To push changes,** this computer also has to sign in to GitHub as the repo's owner, with an [SSH key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh) or the [GitHub CLI](https://cli.github.com/). Set your Git name and an address you don't mind being public before you commit: every commit is public.

Visuals and the weekly PDF need Google Chrome.

To run live research from this computer you also need [Claude Code](https://code.claude.com/docs/en/setup) or [Codex](https://learn.chatgpt.com/codex/cli), depending on `config/providers.toml`.

## Credentials

`uv run saket setup` lists what each workflow needs with the current settings, and what is missing. Name one to check only that: `uv run saket setup research`.

**Where to put them.** On a Mac, open `.env` in a text editor and paste each value after its `=`. On GitHub, use the `production` environment ([below](#turn-on-the-cloud)). Never paste one into a chat, an issue or a tracked file. Claude Code is blocked from opening `.env`.

| Setting | Used by | Cost |
|---|---|---|
| `SAKET_CLAUDE_SUBSCRIPTION_TOKEN` | Research, drafts, newsletter and inbox. Also publishing, to suggest a video's text, and analytics, to propose experiments | Included in a Claude plan |
| `SAKET_CLAUDE_API_KEY` | The same, instead of the token | Paid per use |
| `SAKET_CODEX_LOGIN_DIR` | The words of visuals. Also writing and web search, if you choose it instead of Claude. Mac only | Included in a ChatGPT plan |
| `SAKET_CODEX_API_KEY` | The same, instead of Claude | Paid per use |
| `SAKET_GEMINI_FREE_KEY` | Research: YouTube videos | Free, within limits |
| `SAKET_GEMINI_PAID_KEY` | The same, instead of the free key | Paid per use |
| `SAKET_X_BEARER_TOKEN` | Research: searching X itself, which is off unless you ask for it | Paid from prepaid credit |
| `SAKET_OPENROUTER_API_KEY` | Research: Grok's search of X through OpenRouter, which is off. Can also do the writing | Paid from prepaid credit |
| `SAKET_GROK_API_KEY` | Grok's search of X, directly from xAI instead | Paid from prepaid credit |
| `SAKET_YOUTUBE_API_KEY` | Research: how long new videos are and how many people watch them | Free |
| `SAKET_GOOGLE_CLIENT_ID`, `SAKET_GOOGLE_CLIENT_SECRET`, `SAKET_GOOGLE_REFRESH_TOKEN` | Every `--mode production` run, video included: Drive and Gmail | Free |
| `SAKET_ALERT_EMAIL` | Every production run: where alerts go | Free |
| `SAKET_DRIVE_INBOX_FOLDER` | Optional: another inbox folder instead of our own | Free |
| `SAKET_RESEARCH_FOLDER`, `SAKET_RESEARCH_READER` | Research: [reports that Muse saves in Drive](#the-research-folder) | Free |
| `SAKET_BUFFER_API_KEY` | Publishing and analytics | Free plan |
| `SAKET_HEYGEN_API_KEY` | Video, only for AI avatars | Paid per use |

### Claude

- **With a plan:** run `claude setup-token` while signed in to the plan that should pay. Copy the token into `SAKET_CLAUDE_SUBSCRIPTION_TOKEN`. It lasts a year and uses the plan's limits.
- **With an API key:** make one in the [Claude Console](https://platform.claude.com/), put it in `SAKET_CLAUDE_API_KEY`, and [switch the job](#switch-provider-or-sign-in) to `paid_key`.

### Codex

- **With a ChatGPT plan, on a Mac:** give the product its own sign-in, apart from the one you use for coding. Run `mkdir -p ~/.codex-saket && CODEX_HOME=~/.codex-saket codex login`, then set `SAKET_CODEX_LOGIN_DIR=~/.codex-saket`. Codex's own `~/.codex` is refused, and so is this sign-in on GitHub, as OpenAI advises for public repos.
- **With an API key:** make one on the OpenAI Platform and put it in `SAKET_CODEX_API_KEY`.

### Gemini

Make a key in [Google AI Studio](https://aistudio.google.com/), in a project **without billing**, and put it in `SAKET_GEMINI_FREE_KEY`. The program can't check for billing. Google may use what is sent on the free tier, so only public videos go there.

### X

The program searches public posts. It never posts, likes, follows or reads private messages.

1. In the [X developer console](https://console.x.com/), sign up as a developer. Describe the use honestly: "Private weekly research about AI. Searches public posts, ranks them and links to them. No posting."
2. Make an app and copy its **Bearer Token** into `SAKET_X_BEARER_TOKEN`. It is over 100 characters long and starts with `AAAA`. The other keys aren't needed, and give the error 401. So does a Grok key: that one starts with `xai-` and is from console.x.**ai**, another service. `uv run saket setup research` says `wrong` for both. If X still answers 401 to one that is `ready`, it was replaced: make a new one with **Regenerate** and copy it again.
3. Buy $5 of credit. Set the **spending limit** for a billing cycle to $5 and leave **auto-recharge off**.

X charges for each post it returns. Prices and searches are in `config/research.toml` and `config/sources.toml`.

### OpenRouter

One prepaid balance for many companies' models. The product uses it for Grok's search of X.

1. On [OpenRouter](https://openrouter.ai/settings/credits), buy $5 of credit. A card costs at least $0.80 extra. Leave **auto top-up off**.
2. Under **Keys**, make a key with a **credit limit of $5** that resets **monthly**. A key without a limit is refused.
3. Put it in `SAKET_OPENROUTER_API_KEY`.

### YouTube

In a [Google Cloud](https://console.cloud.google.com/) project, turn on the **YouTube Data API v3**. Under **Credentials**, make an **API key**, restrict it to that API, and put it in `SAKET_YOUTUBE_API_KEY`. It needs no billing and no sign-in, because it reads only public pages.

**To upload straight to YouTube, without Buffer** (optional):

1. In the project of your [Google app](#google-drive-and-gmail), turn on the **YouTube Data API v3**.
2. On the consent screen, under **Data access**, add `https://www.googleapis.com/auth/youtube.upload` and `https://www.googleapis.com/auth/youtube.readonly`.
3. Run `uv run saket google sign-in --youtube`, choose the channel, and tick both permissions. The program writes `SAKET_YOUTUBE_UPLOAD_TOKEN` into `.env` itself.
4. In `config/publishing.toml`, set `through = "youtube"` for the YouTube channel. Leave `send = "draft"` for the first one: it is uploaded as private.
5. `uv run saket publish channels --mode production` must show your channel under "youtube, straight there".

### Grok, without OpenRouter

1. In the [xAI console](https://console.x.ai/), add a small prepaid balance, such as $5.
2. Turn automatic top-up **off** and set the invoiced spending limit to $0. When the balance runs out, research carries on without X.
3. Make a key and put it in `SAKET_GROK_API_KEY`. Then [switch the job](#switch-provider-or-sign-in) to `grok`, and give `grok` a line in `config/spending.toml`.

### Google Drive and Gmail

You make a small private Google app that only you use. Google changes these pages, so names may differ slightly.

1. In the [Google Cloud console](https://console.cloud.google.com/), make a project. It needs no billing.
2. Turn on the **Google Drive API** and the **Gmail API**.
3. Set up the consent screen for your own account. Choose **personal** use if it is offered. An app left in "testing" is signed out after seven days.
4. Under **Clients**, make one of type **Desktop app**. Copy its ID and secret into `SAKET_GOOGLE_CLIENT_ID` and `SAKET_GOOGLE_CLIENT_SECRET`.
5. Put your own address in `SAKET_ALERT_EMAIL`.
6. Run `uv run saket google sign-in`. Your browser opens. Tick every permission: files this app creates, and sending email. The program writes `SAKET_GOOGLE_REFRESH_TOKEN` into `.env` itself.
7. Run `uv run saket google test`. A `connection-test` folder appears in Drive under "Saket OS", and one email arrives.

### Google Photos

Lets you pick videos and photos for the program. It uses the same Google app, and no billing.

1. In the [same project](https://console.cloud.google.com/apis/library/photospicker.googleapis.com), turn on the **Google Photos Picker API**. It isn't the "Google Picker API", which is for Drive.
2. On the consent screen, under **Data access**, add the scope `https://www.googleapis.com/auth/photospicker.mediaitems.readonly`.
3. Run `uv run saket google sign-in --photos`, choose the account that has your photos, and allow the one permission. Google may warn that the app isn't verified: it is your own. The program writes `SAKET_GOOGLE_PHOTOS_TOKEN` into `.env` itself.
4. Run `uv run saket photos pick --most 1 --mode dry-run`, choose one photo, and then `uv run saket photos import --mode dry-run`. It lands in `data/inbox/pictures/`.

### The phone inbox

1. Run `uv run saket inbox folder --mode production`. It makes the folder `drop-here` under "Saket OS" in Drive, with a folder for each kind of file, and shows their addresses. To use another folder, put its ID, the part of its address after `folders/`, in `SAKET_DRIVE_INBOX_FOLDER`.
2. Share a small text file to it from your phone, wait a moment, and run `uv run saket inbox look --mode production`.
3. If the file can't be seen, the narrow permission isn't enough. **Best:** set up the [research folder](#the-research-folder)'s reader, share `drop-here` with it as **Viewer**, and set `drive_access = "shared_inbox"` in `config/google.toml`. It can read that folder and nothing else. The cloud can't use this reader yet (backlog 31), so then run the inbox on your Mac.
4. Without the reader, set `drive_access = "read_drive"` in `config/google.toml`, run `uv run saket google sign-in` again, tick the new permission, and update `SAKET_GOOGLE_REFRESH_TOKEN` on GitHub. The program can then read all of your Drive, though it only opens this folder. You can also stay with the narrow one and use `data/inbox/` on your Mac.

### The research folder

Muse and Grok save their weekly reports in one Drive folder. The normal sign-in can't see that folder, because it only sees files this app made. That was tried on 2026-12-28 and Google answered "not found". So one folder is shared with a **service account**, an address that belongs to a program. It can read that folder and nothing else in your Drive. It has no key: `gcloud` asks for a token that ends after 15 minutes.

Without this, download the report and run `uv run saket research import-report <file> --mode production`.

1. In the [Google Cloud console](https://console.cloud.google.com/), choose the project you made for Drive and Gmail. Turn on the [IAM Service Account Credentials API](https://console.cloud.google.com/apis/library/iamcredentials.googleapis.com).
2. Open [Service accounts](https://console.cloud.google.com/iam-admin/serviceaccounts) and choose **Create service account**. Name it `saket-research-reader`, choose **Create and continue**, give it **no role**, and choose **Done**. Don't make a key.
3. Click its address, then **Permissions** (or **Principals with access**), then **Grant access**. Enter your own Google address and the role **Service Account Token Creator**. This counts for this one account only.
4. In Drive, open the research folder and choose **Share**. Paste the service account's address, choose **Viewer**, untick **Notify people**, and share. Under **General access** it should say **Restricted**.
5. Install [gcloud](https://docs.cloud.google.com/sdk/docs/install) and run `gcloud auth login` with the same Google account.
6. In `.env`, put the last part of the folder's address in `SAKET_RESEARCH_FOLDER`, and the service account's address in `SAKET_RESEARCH_READER`.
7. Run `uv run saket research reports --mode production`. It lists the files and saves nothing. New permissions can take a few minutes to work.

`gcloud auth login` leaves a sign-in on this computer that can manage your Google Cloud projects, but not read your Drive. `gcloud auth revoke` removes it. To end the reader's access, stop sharing the folder.

### Buffer

1. Connect Instagram, YouTube and X in Buffer. The free plan allows ten waiting posts for each.
2. Make a personal key under **Settings**, **API**. Allow it to read the account, posts, results (`insights`) and media (`assets`), and to write posts and media.
3. Put it in `SAKET_BUFFER_API_KEY`, in `.env` and in the environment `publishing`. For the environment `production`, make a second key that may only read (account, posts, `insights`), and give it the same name there. If Buffer offers no such key, leave it out of `production`: then results are read on the Mac only.
4. `uv run saket publish channels --mode dry-run` lists your channels. It changes nothing.

Every channel starts as `send = "draft"` in `config/publishing.toml`, so the last button is still yours in Buffer.

### HeyGen

Only for AI avatars. Real recordings never need it. There are two ways, and `through` in `config/video.toml` chooses one. The program never changes from one to the other by itself.

**`plan`, the usual one:** your own HeyGen plan, on this Mac. It uses the plan's credits and no key. Codex keeps the sign-in, in a folder of its own, apart from the Codex you code with:

```
CODEX_HOME=$HOME/.codex-saket codex login
CODEX_HOME=$HOME/.codex-saket codex mcp add heygen --url https://mcp.heygen.com/mcp/v1
CODEX_HOME=$HOME/.codex-saket codex mcp login heygen
```

1. `uv run saket video avatar --choices --mode dry-run` lists your avatars and voices and the credits left. It uses none.
2. `uv run saket video avatar --choose <avatar> <voice>` keeps your choice in `data/avatars/`, not in the public settings.
3. HeyGen doesn't publish what a minute costs with its newest avatars. `credits_per_minute` is a careful guess: five videos of 4.6 minutes together used at most 81 credits, so at most 18 a minute. After each video the program records how many credits the plan lost.

HeyGen offers an agent over a hundred tools through this sign-in, some of which publish, delete or cancel. The program can name only six: five that read, and the one that orders an avatar video. No model is involved.

**`api`, for runs without this Mac:** make a key in HeyGen's API settings and put it in `SAKET_HEYGEN_API_KEY`. It has its own balance and costs extra money. Keep automatic reload off, set `usd_per_minute` and `max_usd_per_video`, and give `heygen` a line in `config/spending.toml`. Nothing can be ordered before that.

## Limits on spending

Four locks, from the inside out. Any one of them stops the spending.

1. **Each run:** `max_usd_per_run` in `config/providers.toml`, and `[x]` in `config/research.toml`.
2. **Each month:** `config/spending.toml`. A paid service that isn't listed can't be used. A cost that can't be known counts in full.
3. **At the service:** its own monthly limit, which you set above.
4. **The prepaid balance,** with automatic recharge off.

`uv run saket spending --mode production` shows what this month has cost, and `--check` asks the services for their own count. Once Google is set up, dry runs and production share one record in Drive, so a limit covers both. Before that, a computer keeps its own, and what it counted isn't carried over: the limit in Drive starts from zero.

## Turn on the cloud

Do this once, after a dry run on your computer looks right. The cloud runs only what is on `main`, so first merge `dev` into `main` with a pull request on GitHub.

**First the locks, before any secret and any run.** GitHub makes a missing environment by itself when a run asks for it, and that one protects nothing.

1. Open **Settings**, **Environments**, **New environment**, and name it `production`. Under **Deployment branches and tags**, choose **Selected branches and tags** and add `main`.
2. Make a second one, `publishing`, also only for `main`. Under **Required reviewers**, add yourself and save. Leave **Prevent self-review** off, or you can't release your own posts.
3. Open **Settings**, **Rules**, **Rulesets**, **New branch ruleset**. Set it to **Active** and choose the branch `main`. Tick **Restrict deletions**, **Block force pushes**, **Require a pull request before merging** (with 0 approvals, because you are alone) and **Require status checks to pass**, and add the check `check`. Leave the bypass list empty. Whatever reaches `main` runs with the secrets, so this is the lock that matters most.
4. Open **Settings**, **Actions**, **General**. Under **Workflow permissions**, choose **Read repository contents**. Under **Approval for running fork pull request workflows**, choose the strictest one.

**Then the first run:**

1. In the environment `production`, under **Environment secrets**, add each setting that `uv run saket setup research` lists, with the same name. Don't add them as repository secrets, which every branch can use.
2. Open **Actions**, **Research**, **Run workflow**, on `main`. Wait for the edition and its email.
3. When you are happy, open **Settings**, **Secrets and variables**, **Actions**, **Variables**, and add `RESEARCH_SCHEDULE` with the value `on`. Any other value, or deleting it, switches the schedule off.
4. For the inbox, also add the secrets that `uv run saket setup inbox` lists, start **Inbox** by hand once, then add `INBOX_SCHEDULE` in the same way.
5. For results, once you publish with Buffer: add the secrets that `uv run saket setup analytics` lists, start **Analytics** by hand once, then add `ANALYTICS_SCHEDULE`.

GitHub often starts a scheduled run hours late: a Monday run at 21:00 has begun at 04:00 on Tuesday. The edition still covers the right week. If you need it at a certain time, start it by hand.

**To run single commands with your computer off** (`Operate`):

1. Add the secrets that `uv run saket setup drafts`, `visuals`, `video`, `inbox` and `publishing` list to the `production` environment. Most are there already. Codex can't use a ChatGPT plan on GitHub, so `[cloud]` in `config/providers.toml` gives its work to Claude there.
   For `SAKET_BUFFER_API_KEY`, use a key that can only read: [Buffer](#buffer) says how.
2. In `publishing`, put only the Google settings, `SAKET_ALERT_EMAIL`, `SAKET_BUFFER_API_KEY` with the key that can write and, if you use it, `SAKET_YOUTUBE_UPLOAD_TOKEN`. Nothing is sent before you press **Approve** on GitHub, also in its app. Before each send, the program asks GitHub whether the reviewer is still there, and stops if not.
   Never put the YouTube token in `production`, where no reviewer waits. The daily results leave direct YouTube uploads out and say so. Read those on your Mac, with `uv run saket analytics collect --mode production`, while no cloud run is active.
3. Open **Actions**, **Operate**, **Run workflow**, choose `content`, and enter `newsletter show`. An email with the answer must arrive, and the public log must not contain it.
4. Before you use it for private words, open the run in a private window, signed out, and make sure that the command can't be seen.

## Change a schedule

GitHub reads schedules only from the workflow file.

- **Monday's time:** change `monday_start` in `config/research.toml`, and the first `cron` line and the `LAST_TRY` line in `.github/workflows/research.yml`. A test fails if they differ. In `0 21 * * 1`, the numbers are the minute, the hour and Monday.
- **The later start and the daily collection:** change their `cron` lines, and the places in the same file that repeat them.

It takes effect once it is on `main`.

## Switch provider or sign-in

Each job in `config/providers.toml` has its own provider and sign-in. Claude does two of them, `write` and `search_web`, so to move all of it to an API key or to Codex, change both. For example, with Codex and an API key:

```toml
[jobs.write]
provider = "codex"
auth = "paid_key"
max_usd_per_run = 2.00
input_usd_per_million = 1.25   # from OpenAI's price list, for the model you use
output_usd_per_million = 10.00

[jobs.search_web]
provider = "codex"
auth = "paid_key"
max_usd_per_run = 1.00
input_usd_per_million = 1.25
output_usd_per_million = 10.00
```

- Every `paid_key` also needs a monthly limit under its name in `config/spending.toml`, such as `codex = 5`.
- With OpenRouter, name the model too, such as `model = "meta/muse-spark-1.3"`. It never moves to another model or company by itself.
- Claude with an API key needs `max_usd_per_run` but no prices, because it reports its own cost.
- To go back to a plan, set `auth = "subscription"` and delete the cap and price lines.
- Run `uv run saket setup` to see which credential is needed now, and try it with `--mode dry-run`.
- The cloud follows once the change is on `main` and the new credential is in the `production` environment.

## Move to another computer

1. On the new one, follow [Install](#install). For voice memos and video, also run `uv sync --extra transcribe`.
2. Copy these across by hand, with AirDrop or a USB stick, never through Git or a chat:

   | Copy | Why |
   |---|---|
   | `.env` | The credentials. Better still, make new ones there and cancel the old |
   | `.private/` | Your private brief |
   | `data/` | **Needed.** Practice projects exist nowhere else, and `data/avatars/` records which avatar videos you have already paid for |
   | Your original recordings | Practice projects point to them and don't hold a copy |

3. If you use Codex with a plan, sign in again as [above](#codex). Don't copy its folder.
4. Run `make check` and `uv run saket setup`. If you use Google, run `uv run saket google test`. If it fails, sign in again, and update the secret on GitHub.
5. A project whose recording is now in another place says `… isn't where it was`. Run `uv run saket video add <project> <file>` with the new place.
6. A video post that was prepared but not sent: prepare and approve it again.

From then on, publish from the new computer only.

## If something goes wrong

| You see | Do this |
|---|---|
| `SAKET_… is missing` | Fill in that setting. `uv run saket setup` lists them all |
| `The Google sign-in has expired or was removed` | Run `uv run saket google sign-in` again, then update `SAKET_GOOGLE_REFRESH_TOKEN` on GitHub. If it happens weekly, the Google app is still in "testing" |
| `claude couldn't answer (HTTP 401)` | The token is wrong, expired or was cancelled. Make a new one |
| `claude couldn't answer (HTTP 429)` | The plan's limit is reached. Run the same command later and it continues where it stopped |
| `The claude command isn't installed` | Install Claude Code, or switch provider |
| `The spending cap for this run is used up` | It did its job. Raise `max_usd_per_run` only if you mean to |
| `This month's limit for … is used up` | The same, for `config/spending.toml`. Research carries on without that service |
| `gitleaks is not installed` | Install it. `make check` needs it |
| Every feed "couldn't be read" | Check the connection. On a managed computer, the network may block them |

**Managed computers and networks.** Some workplaces inspect encrypted traffic, so what you send, including keys, may be visible to them. The program works there, because it trusts the certificates the computer trusts. Think about whether your credentials belong on that computer.

**If a credential leaks,** cancel it where it was made first, then replace it. Deleting it from Git isn't enough.
