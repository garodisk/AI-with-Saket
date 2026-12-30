---
name: saket-publishing
description: Saket OS - approval and publishing. Use it to show what awaits approval, to approve, schedule or send a post, carousel or video to Instagram, YouTube, X or LinkedIn, to prepare a folder to post by hand, or to pause publishing.
---

# Publishing

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

Never approve for them. Approval is for one exact piece, on one channel, at one time.

1. `publish prepare <piece> --channel <name> --at "2026-12-30 18:00"` for each channel they named. A piece is a draft, a visual or a video project. `publish channels` and `config/publishing.toml` have the names. Times are in New York. A carousel: `publish prepare story-1 --channel instagram`. A draft with pictures: `publish prepare x-1 --channel x --visual chart-1`.
2. `publish show <post>` and show them **everything** it prints: text, files in order, channel, time, code, and every `Check` line. For pictures, give the link and show the slides.
3. Ask for a yes to exactly that. "Looks good" about an earlier version isn't one. A yes to several posts counts only for those you have just shown.
4. After the yes: `publish approve <post> --code <code>`, then `publish send <post>`. In the cloud, after the same yes: `cloud start publish send <post> --code <code>`, and they release it on GitHub.
5. Say what happened, in the words the command used. With `draft`, they press the last button in Buffer, or make the video public in YouTube Studio if it went straight there. If a post is `uncertain`, don't send it again: ask them to look there.

Any change to a post, its pictures or its time needs a new approval.

| They want | Do |
|---|---|
| What awaits approval | `publish list`, and `drafts list` and `visuals list` for what isn't a post yet. Group it: needs approval, approved, sent, needs a look |
| Other words or another time | `publish change <post> --text "…"`, or `--at` |
| To post it by hand, such as on LinkedIn | `publish copy <post>`. With pictures or a PDF it makes one folder with everything. Afterwards `publish done <post> --url https://…`, so that its results count |
| Whether it is out | `publish check` |
| A post that shouldn't go out after all | `publish drop <post>` |
| Everything stopped | `publish pause --mode production`. `publish resume --mode production` starts it again |
