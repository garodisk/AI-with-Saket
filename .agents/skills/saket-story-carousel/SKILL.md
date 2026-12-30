---
name: saket-story-carousel
description: Saket OS - storytelling carousels for Instagram and LinkedIn. Use it for this week's best carousel ideas, a story told slide by slide, other hooks or captions, one slide or its illustration, a look such as warm or technical, their personal take, a Hinglish or Hindi version, or a more technical LinkedIn document.
---

# Storytelling carousels

Read `../saket/SKILL.md` first, if you haven't in this conversation: it says which mode to use and what needs the owner's yes. You are operating, so change no code, setting or skill.

| They say | Do |
|---|---|
| "Show me this week's best carousel ideas" | `visuals ideas`. Show the strongest five with their first opening, and say that nobody knows how well one will do. `--again` finds others in the same research |
| "Create a story about idea number three" | From that list: `visuals make story --carousel 3`. From `ideas.json`: `--idea 3`. It brings its look, length and language. If they say a number of slides, `--slides 6` is kept exactly |
| A story from an article, a link, a voice note or a thought | `inbox draft "<link or their words>"` gives a name. Then `visuals make story --draft linkedin-1 --edition <name>`. From the newsletter or a post: `--draft`. From words alone: `--about "<their words>"` |
| "Use the warm human template" | `visuals look story-1 warm`. Looks: illustrated, clean, cinematic, warm, technical. One slide's background: `--page 3 --tone deep` |
| "Make the opening more relatable", "give me three other hooks" | `visuals reword story-1 "<what they asked>"` prints three. `visuals hook story-1 2` uses the one they choose. The caption and hashtags change with `reword` too |
| "Change the third slide's illustration", or one slide's words | `visuals revise story-1 "<what they asked>" --page 3`. The other slides stay exactly as they are |
| "Include my personal take" | Ask what it is, if they haven't said. `visuals revise story-1 "Add my view: <their exact words>"`. Never write one for them |
| "Create a Hinglish version" | `visuals adapt story-1 --language hinglish`. It makes a new one |
| "Make this a more technical LinkedIn document" | `visuals adapt story-1 --for linkedin --look technical` |
| A practice carousel in Drive, for the phone | `visuals to-drive <edition> story-1`, without `--mode`. It prints the link |
| Their photo on a slide | `visuals picture story-1 <file or inbox name> --origin own --page 2` |

**The words first, always.** Every new story is made in two steps, whether they gave the idea or chose one. Pictures use the most of their plan, so nothing is drawn for a text they would change.

1. Making a story, as above, writes only the text, and prints it. Show them every slide: its number, heading, text and the picture it will have. Add the caption, the other openings, and everything under "Check before you approve". Ask: "Shall I draw it like this, or change something?"
2. If they change something, use `revise … --page 3`, `reword`, `hook` or `look`, and show the changed slides. Repeat until they say yes.
3. Only after their yes to this text: `visuals draw story-1`. "Make a carousel about idea 3" is not that yes, and neither is silence. If they say beforehand to draw it without asking, that counts for that one story.

`adapt`, and `revise` without `--page`, change every slide, so they go back to step 1. A change to one slide of a drawn story is drawn at once.

**Before you show the pages**

1. Open every `page-N.png` yourself. Look for words cut off, a picture that doesn't fit its words, and pages that look alike.
2. Read them what it prints after "Check before you approve": no source clearly supports those. Offer to correct each with `revise`.
3. Give them the folder's link, the caption, and what it rests on.

An idea may have a question for them. Ask it, and add their answer as their take. To post it, go on with `saket-publishing`.
