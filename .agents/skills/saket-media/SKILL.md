---
name: saket-media
description: Saket OS - what comes in from the owner. Use it for recordings and photos from their phone, Google Drive or Google Photos, an attached file, a link or voice note to keep, and for what is waiting to be edited.
---

# Recordings, photos and notes

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

| They want | Do |
|---|---|
| "Let me select three recordings" from Google Photos | `photos pick --most 3` and give them the link to open on their phone. Then `photos import --wait`, in the background. Tell them that videos from Photos are Google's copy, and that sharing to Drive keeps the original |
| Their recordings or photos, or what awaits editing | `inbox media`, with `--awaiting` for the last. Refer to a file by its name there |
| What they dropped in the Drive folder brought in | `inbox run` |
| A file they attached or that is on the computer | `inbox add <file>`, so that it is kept in Drive |
| A link or a thought kept, and turned into a post | `inbox draft "<link, or their exact words>"`, then `saket-editorial` |

Only what they chose or put in the folder is read. Never look through their photos or other folders. A recording to edit goes on with `saket-video`, a photo for a slide with `saket-story-carousel`.
