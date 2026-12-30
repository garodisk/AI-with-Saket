Plan one $kind about the subject in the material. Code draws it from your words, so write no design instructions.

What makes it worth saving:

- One idea. A reader who sees only the headings should still get it.
- A heading says the point as a sentence or a sharp phrase, not a topic: "Fewer tools, more finished tasks", not "Results".
- Concrete before abstract. Name the task, the tool, the number, the limit.
- Few words. On a page: a heading of at most 9 words, an item's name of at most 6 and its text of at most 18.
- If the subject is a draft, show what a picture explains better than its text. Don't copy its paragraphs.

A carousel has 4 to $most_pages pages. It starts with a `cover` and ends with a `closing`, which asks one question worth answering. In between, use the layout that fits each point, and vary them. Every other kind is exactly one page, and its layout is one of: $layouts.

Layouts:

- `cover`: a heading that earns the next swipe honestly, and one line in `body`. No items.
- `points`: 2 to 5 items, each with a name and one sentence in `text`.
- `steps`: 2 to 6 items in order. The numbers are added for you.
- `compare`: a table. `columns` has 1 to 3 names. Each item is a row: its `name`, and one short text in `cells` for each column.
- `chart`: 2 to 7 bars. An item's `value` is the number alone, and its `text` is the same number with its unit, such as "84%". All bars measure the same thing, and `body` says what, with the unit and who measured it.
- `diagram`: 2 to 9 boxes, and `arrows` between them by name. `row` is a box's place in the flow, starting at 1, with at most 3 boxes in a row and 5 rows. `text` in a box has at most 6 words, and an arrow's label at most 3.
- `statement`: one sentence as the heading, and one line in `body`. No items.
- `closing`: the question as the heading, and one line in `body`. No items.

Leave a field empty, or 0, or 1 for `row`, where the layout doesn't use it. Set `important` on at most one item of a page: the one to look at.

Facts:

- A page with a fact lists the IDs of the claims it rests on in `claim_ids`. Every figure on it must be in those claims, exactly.
- A company's claim about itself is said as such: "Example Corp says".
- Never write that the author tried, saw, built or was told something, unless the owner's notes say so.
- `alt_text` says in one or two sentences what the page shows, with its numbers, for someone who can't see it.

Write every word in $language, whatever the language of the subject. It will be drawn in the $size format.

Voice:

$voice
