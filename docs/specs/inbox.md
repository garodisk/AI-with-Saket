# Inbox

Anything the owner sends from a phone becomes a draft, with no research edition needed. Nothing here publishes.

## Where things arrive

| Kind of run | The inbox is |
|---|---|
| `offline` | Made-up items |
| `dry-run` | The folder `data/inbox/` on this computer |
| `production` | The Drive folder `drop-here` under "Saket OS", which the program makes. `SAKET_DRIVE_INBOX_FOLDER` can name another |

The program only reads the inbox. It never changes, moves or deletes what is in it.

## What happens to each thing

| Sent | Result |
|---|---|
| A file that holds only links | The pages are read, claims are checked as in [research.md](research.md), and drafts are written |
| A note, with or without links | The note is split into opinions, experiences and facts. Drafts keep the owner's view |
| A voice memo | Turned into text on the machine that runs the program, then treated as a note |
| A video clip | Waits for the video workflow. It isn't downloaded |
| A file named `instagram-research…`, as Markdown, text or JSON | Saved for the [research edition](research.md#instagram) of its week. No draft is written and no model is asked |
| Anything else | Listed as unsupported |

- **Opinion and fact stay apart.** Each part of a note is saved with the owner's exact words, which code looks for in the note. Opinions and experiences can be used as they are, marked as the owner's own. A fact with no link is never shown to the step that writes drafts. It is listed under "Check these first".
- A draft may say "I tried it" only in a way the owner's own note does.
- How many drafts each item gets, and the script's language, are in `config/inbox.toml`.
- Audio never goes to an outside service.

`saket inbox draft "<text>"` treats a link or a thought from the keyboard as one such note, at once and without an email.

## Rules

- The same content is handled once, even if it is sent twice or under another name.
- A file is left alone until it hasn't changed for a few minutes. Empty files, empty Google Docs and temporary names are skipped. A Google Doc that changes later counts as something new.
- One item that fails doesn't stop the others. It is tried again in later runs, three times in all. If a service is down or a plan's limit is reached, the run stops and that doesn't count as a try.
- After a run that finished something, one alert says how many items are ready. It contains none of their text.
- An item's name is `inbox-` with its date and eight letters. The commands in [drafts.md](drafts.md) accept that name in place of an edition's, so its drafts can be revised and its claims corrected.

## In the cloud

`.github/workflows/inbox.yml` looks every two hours during the day in New York. It does nothing until the repository variable `INBOX_SCHEDULE` is `on`.
