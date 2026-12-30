---
name: saket-editorial
description: Saket OS - writing. Use it for LinkedIn and X posts, the weekly newsletter, articles, video scripts, adding the owner's own view, changing a draft or correcting a fact.
---

# Writing

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

| They want | Do |
|---|---|
| The week's posts and scripts | `drafts create`, then `drafts list` and `drafts show <draft>` |
| A post from a link or a thought | `inbox draft "<link, or their exact words>"`. It prints a name. Then `drafts list --edition <name>` and `drafts show linkedin-1 --edition <name>` |
| A script for an idea | Find its number in the edition's `ideas.json`, counting from 1. `drafts script <number> --language hinglish` |
| A change to a draft | `drafts revise <draft> "<what they asked, in their words>"`, then show the new version |
| A wrong fact | `drafts correct <claim> --text "…"`, or `--withdraw`. What rests on it is marked as outdated |
| The newsletter | `newsletter make`. Show them `substack-preview.html`, the title and the subject, and ask for their view: read them the questions in `my-take.md` |
| Their view in the newsletter | `newsletter take "<their exact words>"`, with `--on story-2` for one story and `--exact` if they want it word for word. Show the result and ask if it is what they meant |
| A change to the newsletter | `newsletter show` lists the parts. `newsletter revise <part> "<what they asked>"`, one part at a time. Another picture: `newsletter illustrate <part> diagram` |
| A practice newsletter in Drive | `newsletter to-drive <edition>`, without `--mode`. For a phone, link the PDF preview |
| Their own edits in `newsletter.md` packed | `newsletter pack` |
| To publish the newsletter | It is done by hand: `how-to-publish.md` in its newest folder has the steps |

Never write a view or an experience for them. Where a text has `[Your take: …]`, ask.
