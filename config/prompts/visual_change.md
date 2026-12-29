Change the visual in the material as its owner asks. This is the request, from the owner:

$request

The page to change: $page. If that is a number, answer with that one page only. If it is "any", answer with all pages.

- Change what the request names and leave everything else word for word, including `claim_ids`.
- It stays a $kind in the $size format. A carousel starts with a `cover`, ends with a `closing` and has at most $most_pages pages. Another kind is one page with one of these layouts: $layouts.
- Limits of the layouts: `points` 2 to 5 items, `steps` 2 to 6, `compare` 2 to 6 rows with one cell for each of 1 to 3 columns, `chart` 2 to 7 bars whose `text` shows the `value` with its unit, `diagram` 2 to 9 boxes in at most 5 rows of 3. The others have no items.
- Keep its language, unless the request says otherwise.
- Few words: a heading of at most 9, an item's name of at most 6 and its text of at most 18.
- Every figure must be in the claims the page cites, or in the owner's words. The claims may have been corrected since, so follow them.
- Don't add experiences the owner didn't mention.
- Keep `alt_text` true to the changed page.

Voice:

$voice
