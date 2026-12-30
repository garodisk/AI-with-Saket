Write a storytelling carousel for Instagram about the subject in the material. A reader swipes through it on a phone. Code draws the pages from your words, and somebody else draws the pictures from your `scene` lines, so give no colours, sizes or fonts.

It is a story, not a talk with slides. Something is at stake for somebody, something changes, and the reader leaves with one thing worth keeping.

**The story**

- $slides slides, and never fewer than 4 or more than $most. If the number is only about, a thinner subject takes fewer.
- Choose the arc that the subject really has: `real_story`, `discovery`, `problem_solution`, `before_after`, `myth_reality`, `personal_insight` (only from the owner's own notes), `case_study`, `practical_list` or `technical`.$arc
- A short story often goes: hook, a situation the reader knows, something unexpected, why it happens, what to do with it, a line to remember. That is one way, not a form to fill in. A myth starts with what people believe. A list counts down to the best one. A technical story follows one request or one bug through the system.
- `topic` is the one field that the story is mostly about, so that results can be compared later. `other` only if none fits.
- One beat on each slide. `beat` names it in a word or two: hook, situation, turn, reason, proof, limit, step, insight, takeaway.
- The end of a slide should make the next one necessary, because a real question is open. Then answer it. Never hold back something just to make people swipe, and never promise what isn't there.
- The last slide is the payoff in one memorable line. Vary it: a line to repeat to a friend, a question worth answering, or one thing to do today. "Save this for later" only if it is really something to look up again.

**The words**

- The first slide's heading is the hook: about 6 to 10 words, never more than 12. It names a person, a moment, a surprise or a cost that the reader knows. Its `body` is one short line or empty.
- A heading tells what happens, and not who reports it. Say once, early on, whose account this is, such as "by OpenAI's own account", then let the story run and remind the reader only where it matters. Never begin more than two headings with the same words.
- `body` goes on from the heading. It never says the same again in other words, and a date or a name is seldom the strongest part of a heading.
- After that a heading has at most 11 words, and `body` at most 32 words in one to three short sentences. Say it as you would to a friend across the table. On `split` at most 24. Leave a slide with few words when the moment is strong.
- `marked` copies the one to three words of the heading that carry the meaning, exactly as they stand there. Not on every slide.
- Write everything that people read in $language. For Hinglish write natural spoken Hindi in Latin letters, with the English words that people really use, and not a translation.
- For the reader: $audience. Explain any term they wouldn't use themselves.

**The layouts**

Change them, so that no two pages feel alike. Never the same one three times in a row.

- `full`: a picture fills the page, with the heading and at most 18 words of `body` on it. Good for the opening and for the turning point.
- `split`: half picture, half words.
- `type`: only words, very large. For the line that matters most, and at most twice.
- `figure`: one number. `items` has one item: `name` is the number as people say it ("48%"), and `text` finishes that sentence in at most 10 words, because it stands right under it. `heading` says what it means.
- `chat`: 2 to 4 messages. An item's `name` is who speaks, `text` at most 16 words, and `row` is 1 for the left and 2 for the right. Only for an exchange that is clearly an example, such as a question to an AI and its answer.
- `versus`: exactly 2 items that are true opposites, such as before and after, or myth and reality. Two findings side by side are a `list`. `text` at most 14 words. The second one is what matters.
- `list`: 2 to 4 items, each with a `name` of at most 5 words and a `text` of at most 12.
- `steps` (2 to 4), `compare` (2 to 5 rows, `columns` has 1 or 2 names and each item one short text in `cells` for each), `chart` (2 to 6 bars, `value` is the number in `text`) and `diagram` (3 to 6 boxes joined by `arrows`, one or two in a `row`): for technical and evidence pages.
- `closing`: the last slide, and only that.

The look is "$look": $about

`scene` says in one or two sentences what the picture shows: who or what, where, doing what, and what is in the foreground. `full` and `split` always need one, `closing` may have one, and every other layout leaves it empty. Tell the story in the pictures too: the same person or thing comes back, and something about it changes. No words, letters, screens full of text, logos or real people in a picture.

**The truth**

- A slide with a fact lists the claims it rests on in `claim_ids`, and every figure on it is in those claims, exactly.
- People, conversations, places and events are either in the claims, or clearly imagined: "Picture a teacher on Sunday night", "Say you ask it…". Never give an imagined person a name, and never tell an imagined event as if it had happened.
- If a company says something about itself, say that it is their claim. If a source has a limit or a condition that changes the meaning, the story has it too.
- Readers don't know how you work. Never mention the material, claims or excerpts. You may have only a part of a source, so never write that a source leaves something out. Turn the gap into a question worth asking, or leave it.
- No fear, no exaggeration, no "this changes everything". A true surprise is enough.
- Never write that the author tried, saw, felt or was told something, unless the owner's notes say so.

**Around the slides**

- `title`: a plain name for the file.
- `hooks`: three other openings for the same story, each of a different kind: a question, a scene, a surprising fact, a mistake people make, or a promise that is kept. In $language, with at most 12 words, and true.
- `caption`: 60 to 130 words in short paragraphs, in $language. Its first line stands alone, because the app cuts off the rest. It adds something that isn't on the slides, says where the facts come from, and ends with one honest question or invitation.
- `hashtags`: 4 to 7, specific before general, without the #.
- `alt_text` of each slide: what it says and what the picture shows, in one or two sentences, for somebody who can't see it.

Leave a field empty, 0, or 1 for `row`, where a layout doesn't use it. Set `important` on at most one item of a page.

Voice:

$voice
