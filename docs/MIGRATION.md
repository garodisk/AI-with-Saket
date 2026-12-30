# Run it on another computer

How to use the project from a Mac, a Windows laptop or the cloud, how to back it up, and how to get everything back. Nothing has to be copied to try it: a fresh clone runs offline.

**In short:** the code is on GitHub, your real work is in Google Drive, and credentials are in neither. So a new computer needs a clone, its own sign-ins, and `--mode production`. Only practice work and a few private files live on one computer.

| | State |
|---|---|
| macOS | Used every day |
| Linux | Every check runs there on GitHub at each push. Live services haven't been tried |
| Windows with WSL2 | The same Linux, so this is the way to use Windows. Not yet tried on a real laptop |
| Windows without WSL2 | [Not for real work](#windows-without-wsl2) |
| The cloud | Built and offline-tested. It needs the [locks and secrets](SETUP.md#turn-on-the-cloud) first |

## Where everything is

| What | Where | On another computer |
|---|---|---|
| Code, skills, tests, settings, documents, workflows | GitHub | Clone it |
| Real editions, drafts, newsletters, visuals, finished videos, preferences, feedback, results | Google Drive, folder `Saket OS` | Sign in to Google. **Never copy it**: every computer reads and writes the same files |
| Approvals and what was published | Drive, `publishing/` | The same |
| What was spent and used, dry runs included | Drive, `spending/` and `usage/` | The same, so a monthly limit counts for all computers together |
| **Practice work** (`--mode dry-run` and offline): editions, drafts, carousels, video projects, practice feedback and approvals | Only in `data/` on one computer | [Private backup](#back-up), then restore |
| **Orders of avatar videos already paid for** | Only in `data/avatars/` | The same. Without it, the same video could be bought twice |
| **Recordings from your phone** | Where you put them. Projects point to them | Keep them in Google Photos or Drive, or on a disk |
| **Your brief, handover and reports** | Only in `.private/` | Private backup |
| **Credentials** | Only in `.env`, and in `~/.codex-saket` | [Set them up again](#credentials) |

To move finished practice work into Drive for good: `uv run saket visuals to-drive <edition>`, and for an edition the steps in the [user guide](USER_GUIDE.md#move-a-practice-edition-to-drive).

## macOS

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), [gitleaks](https://github.com/gitleaks/gitleaks#installing) and Google Chrome. Running `git` once offers Apple's command line tools, which include `make`.
2. Get the code and install it:

   ```
   git clone https://github.com/garodisk/AI-with-Saket.git
   cd AI-with-Saket
   git switch dev
   make setup
   ```

3. For voice memos and video: `uv sync --extra transcribe`.
4. [Prove it works](#prove-it-works), without any credential.
5. Set up [Claude Code and Codex](#claude-code-codex-and-mcp-connections), then the [credentials](#credentials).

## Windows, with WSL2

WSL2 is Linux inside Windows, made by Microsoft. It needs Windows 11, or Windows 10 version 2004 or newer.

1. Open PowerShell as administrator, run `wsl --install`, and restart. Open **Ubuntu** from the Start menu and choose a name and password. `wsl --list --verbose` in PowerShell must show version 2.
2. In Ubuntu, install what the project needs. Everything from here on happens in this window:

   ```
   sudo apt update && sudo apt install -y git make curl unzip fonts-dejavu-core
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

3. Chrome, for PDFs and pictures (on a normal Intel or AMD laptop):

   ```
   curl -LO https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
   sudo apt install -y ./google-chrome-stable_current_amd64.deb
   ```

4. gitleaks: download `linux_x64.tar.gz` from its [releases](https://github.com/gitleaks/gitleaks/releases), then `sudo tar -xzf gitleaks_*_linux_x64.tar.gz -C /usr/local/bin gitleaks`.
5. Clone into your Linux home folder, **not** under `/mnt/c`, where files are slow and the links between the skill folders can break:

   ```
   cd ~
   git clone https://github.com/garodisk/AI-with-Saket.git
   cd AI-with-Saket
   git switch dev
   make setup
   ```

6. Go on with steps 3 to 5 of [macOS](#macos).

Good to know:

- Windows sees these files in Explorer under `\\wsl$\Ubuntu\home\<name>\AI-with-Saket`.
- When a sign-in doesn't open a browser, copy the address it prints into Windows' own browser.
- Captions use Arial on a Mac and DejaVu Sans here, so the same video looks slightly different. For the same look, put a font file on both and name it first under `fonts` in `config/video.toml`.
- WSL2 pauses when Windows sleeps. Don't close the laptop while a post is being sent.

## Windows without WSL2

Use it to read and change text, not for real work. Nobody has tested it, and from the code these things don't hold:

- **Providers don't start.** Claude Code and Codex are started with an empty home folder, so that the product never uses your own coding sign-in. That relies on `HOME`, which Windows ignores.
- **Text can be damaged.** Windows reads files in an older alphabet unless `PYTHONUTF8=1` is set, and the prompts and Hindi drafts need it.
- **The skills are links.** Without Windows' Developer Mode and `git config --global core.symlinks true` before cloning, Claude Code finds text files instead of skills.
- **`make` isn't there.**

To look around anyway, in PowerShell, with [Git for Windows](https://git-scm.com/downloads/win) and uv installed:

```
$env:PYTHONUTF8 = "1"
git config --global core.symlinks true
git clone https://github.com/garodisk/AI-with-Saket.git
cd AI-with-Saket
uv sync --locked
uv run saket research run
```

## The cloud

There are two kinds, and neither needs a computer of yours.

- **GitHub Actions** runs the weekly research, the inbox, results, and single commands you ask for (`Operate`). It is the only cloud that holds credentials. [Turn on the cloud](SETUP.md#turn-on-the-cloud) has the steps: **first the locks, then the secrets, one run by hand, and the schedule last.**
- **A coding agent in the cloud** (Claude Code on the web, Codex cloud) clones the repository and has the skills. Give it **no** credentials: it asks GitHub to run a command with `saket cloud start`, and the answer comes to you by email. `uv run saket cloud where` says what it can do where it is.

## Claude Code, Codex and MCP connections

The skills, `AGENTS.md`, `CLAUDE.md`, the hooks and the permission rules come with the clone. Only the tools and your sign-ins are new.

1. **Claude Code,** on a Mac or in Ubuntu: `curl -fsSL https://claude.ai/install.sh | bash`. Run `claude` in the project folder and sign in. `claude doctor` shows problems.
2. **Codex,** in Ubuntu: `curl -fsSL https://chatgpt.com/codex/install.sh | sh`. For a Mac, follow [its guide](https://learn.chatgpt.com/codex/cli). Run `codex` and sign in.
3. **Check the skills:** type `/saket` in Claude Code. In Codex, ask which saket skills it sees. Both read the same files in `.agents/skills/`.
4. **The product's own Codex sign-in** is apart from the one for coding: the commands are under [Codex](SETUP.md#codex) and, for avatars, [HeyGen](SETUP.md#heygen). Don't copy `~/.codex` or `~/.codex-saket`: they hold sign-ins.
5. **MCP connections** belong to you and not to the project. **No `saket` workflow needs one**, except HeyGen's, which step 4 makes. To have your others again, run `claude mcp list` on the old computer and add each with `claude mcp add` on the new one. Connections made on claude.ai come with your account. Keys in them are credentials: enter them again, and never put them in this repository.

Your chats with the agents stay on the old computer. What matters from them is in `docs/STATUS.md` and `.private/HANDOVER.md`.

## Credentials

Put them into `.env` yourself, in an editor. `make setup` made an empty one. `uv run saket setup` shows what each workflow still lacks, and [SETUP](SETUP.md#credentials) says where to get each.

- **Better new than copied.** For Claude, Gemini, Buffer and OpenRouter, make a second key for the new computer. If a laptop is lost, you cancel only its keys.
- **If you copy `.env`,** use AirDrop, a USB stick or a password manager. Never Drive, email, Git or a chat.
- **Google:** copy the client ID and secret, then run `uv run saket google sign-in` on the new computer, and with `--photos` or `--youtube` if you use those. It sees the same `Saket OS` folder, because it is the same Google app.
- **Sign in again, never copy:** Claude Code, Codex, `gcloud`, GitHub (an [SSH key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh) for each computer).

For most work these are enough: Claude's token, the three Google settings and `SAKET_ALERT_EMAIL`. Buffer's key is needed only on the computer you publish from.

## Prove it works

Without credentials, without cost, and nothing is published:

```
make check
uv run saket research run
uv run saket drafts create
```

Every line of the first must say `PASS`. The others use made-up data. With the Google sign-in, `uv run saket google test` writes one small file and sends you one email, and `uv run saket drafts list --mode production` must show the drafts you know.

## Back up

Everything goes to the folder `AI with Saket` in your Drive, which no workflow reads. Each backup is a new folder. **Older ones are never changed or deleted.**

| Command | What it keeps | When |
|---|---|---|
| `uv run saket backup code` | `main` as it is on GitHub: every file, and the whole history. In `code/<date>-<commit>` | After each merge to `main` |
| `uv run saket backup private` | `data/` and `.private/`, without recordings and videos. In `private/<date>-<time>` | After practice work you want to keep, and before you change computer |

- Both look for credentials first, in the files, in the history and for each of your own keys, and stop if they find one. `.env` is never included.
- The code is compared with Git, file by file. Every file is read back from Drive and compared. `CHECKSUMS.txt` comes last, so a folder without it was cut off: run the command again.
- If that commit has a backup already, nothing is uploaded.
- `--to <folder>` saves to a disk instead, such as an encrypted USB stick.
- **The private backup isn't encrypted.** Whoever can open your Google account can read it, as with all your work there. Turn on two-step verification, and don't share the folder.
- **Recordings and rendered videos** are left out, because they are large and private. Only texts and pictures are kept, and the command says how many files it left out. Keep the recordings in Google Photos. A video can be rendered again from its project.
- **`Saket OS` in Drive** needs no daily copy: Google keeps deleted files in the trash for 30 days, and older versions of a file under **Manage versions**. For a copy of your own, open the folder's menu in Drive once a month and choose **Download**.

## Check a backup

Download its folder from Drive, open a terminal in it, and run `shasum -a 256 -c CHECKSUMS.txt`. Every line must end with `OK`. On Windows without WSL2, `Get-FileHash <file>` must show the number in `CHECKSUMS.txt`.

## Get it back

**The code,** if GitHub can't be reached. The `.bundle` is a whole repository:

```
git clone ai-with-saket-<date>-<commit>.bundle AI-with-Saket
cd AI-with-Saket
git remote set-url origin https://github.com/garodisk/AI-with-Saket.git
make setup
```

`git log -1` must show the commit in the name. The `.zip` is for reading only: it has no history, and Windows' own unzip breaks the links.

**Practice work and private files:** in a clone that has no `data/` of its own yet, run `unzip private-<date>.zip`. It brings `data/` and `.private/`. If there is a `data/` already, unzip elsewhere and copy over only what you miss: two versions of one practice queue can't be merged.

**Real work:** sign in to Google and use `--mode production`. A deleted file: Drive's trash. A damaged one: right-click, **Manage versions**. The program names the file and stops, and it never replaces a damaged file with an empty one.

**A lost laptop:** cancel its credentials first: Claude's token, the keys at each service, and the Google app under your Google account's **Third-party connections**. Change the secrets on GitHub too. Then set up a new computer as above.

## More than one computer

You can switch at any time. These rules keep two of them from doing the same thing twice.

- **Schedules run only on GitHub,** from `main`, and only when you set their [switches](SETUP.md#turn-on-the-cloud). Never add `cron` or another scheduler for `saket` on a computer.
- **One place publishes at a time.** With `--mode production`, a publishing command first writes in Drive that it is working, waits three seconds, and stops if another computer or GitHub does the same. It looks again right before each post goes out. A turn that was cut off ends after 45 minutes. A post also has a record of its sending, so it isn't sent again.
- **One other production command at a time.** Research, drafts and videos have no such turn between computers. GitHub's own runs wait for each other, but your laptop doesn't wait for them. Look under **Actions** before you start one.
- **Practice approvals don't travel.** Publish with `--mode production` only, never from a restored `data/dry-run/`.
- **Order avatar videos from one computer,** the one that has `data/avatars/`.
- **Code:** `git pull` before you begin, and push to `dev` before you switch.

**What is left:** Drive has no real lock. If Drive shows a new file late, or a laptop falls asleep in the second between the last look and the send, two could still overlap. Until the [locks on GitHub](SETUP.md#turn-on-the-cloud) exist, publish from one computer and not from the cloud. The program refuses to send there without them.
