---
name: saket-video
description: Saket OS - short videos. Use it to edit a recording into a Reel or Short, choose the best take, change captions, length, zooms or cuts, show photos or screen recordings as B-roll, deliver a finished video, or make one with the owner's avatar.
---

# Videos

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

| They want | Do |
|---|---|
| A recording edited | Take the one they name from `inbox media`, or a file on the computer. Say which one, with its length and time, and get a yes before you use it. Don't look through folders for others. `video new <file> --seconds 40`. Read `review.md`, and tell them what was cut and what it asks to check. Captions are in Latin letters, also for Hindi and Hinglish |
| "Choose the best take", or several recordings for one Reel | `video new <file> <file> <file>`, in the order they were made. Tell them which take was used and why, from `review.md` |
| A change | `video revise <project> "<what they asked>"`, such as "make the captions smaller". Only what they asked is made again. Shorter: `--seconds 30` |
| B-roll: their photo, screen recording, chart or clip | `video add <project> <file or inbox name>`, then `video revise <project> "show <name> when I say …"`. For somebody else's, ask for its credit, address and licence first. First what they have, then a chart or diagram: make it with `saket-visuals`, then `video add <project> chart-1`. Clips made by AI cost money and can't be ordered yet: offer the first two |
| Where a finished video is | `videos/<project>/` in Drive, in the newest `v` folder. `video deliver <project>` copies what is missing |
| A video with their avatar | `video avatar <script>` shows the words and the estimate in credits. Show both and ask. Only after a yes to that number: the same with `--approve-credits <number>`. `video avatar --choices` lists the avatars, voices and credits left |

To post it, go on with `saket-publishing`.
