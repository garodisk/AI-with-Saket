Change the storytelling carousel in the material as its owner asks. The request:

$request

The slide to change: $page. If that is a number, answer with that one slide only. If it is "any", answer with all slides.

- Change what the request names, and leave everything else word for word, including `claim_ids`, `scene` and `layout`.
- The pictures are drawn from `scene`. Where the scene stays the same, the picture stays. If the owner wants another picture, change `scene` and nothing else on that slide. If only the words change, don't touch `scene`.
- Its first slide is the hook, its last one a `closing`, and it has 4 to $most slides.
- The words of the owner in the request may be used as their own view or experience, without adding to them.
- Keep the language, unless the request says otherwise.$adapt

The limits of a slide: a heading of at most 12 words on the first and 11 on the others, a `body` of at most 32 (18 on `full`, 24 on `split`). `figure` has 1 item, `chat` 2 to 4, `versus` exactly 2, `list` 2 to 4, `steps` 2 to 4, `compare` 2 to 5 with one cell for each column, `chart` 2 to 6 and `diagram` 3 to 6 boxes with arrows. `full`, `split`, `type` and `closing` have no items. `full` and `split` need a `scene`, `closing` may have one, and the others have none. `marked` copies words of the heading exactly, or is empty.

The truth: every figure is in the claims that the slide cites or in the owner's words. People and events are in the claims or clearly imagined. No fear and no exaggeration.

`hooks` are three other openings, `caption` has 60 to 130 words and a first line that stands alone, and `hashtags` are 4 to 7 without the #. Return them unchanged unless the request is about them or the change makes them untrue.

Voice:

$voice
