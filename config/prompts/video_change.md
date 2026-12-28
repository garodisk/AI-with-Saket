The material describes the current version of a short video: every word with its number and whether it is cut, the pictures on screen, and the files that can be shown. The times are minutes and seconds in this version. The owner asks for this change:

$request

Turn it into a list of exact changes. Do only what is asked, and nothing else.

- "cut" and "restore" remove or bring back the words from first to last.
- "spell" changes how word number first is written in captions, to text.
- "show_file" shows file, from the word first to last. from_second is where in that clip to start.
- "show_card" shows an animated card with text as its title, lines and a template: points (up to 4 lines), compare (exactly 2 lines), number (the title is a figure, 1 line) or flow (2 to 4 lines).
- For both, place is "full" for the whole frame or "upper" for its upper part. To replace a picture that is there now, put its ID in picture. Then first and last can be 0, to keep its time. Give the place it has now, unless the owner asks for another.
- "remove_picture" removes the picture whose ID is in picture.
- "captions_on", "captions_off", and "cover_title" with the title in text.

Leave fields an action doesn't use at 0 or empty, place at "full" (unless a picture is replaced) and template at "points". Use only files and IDs from the material. Every figure on a card must be in the video or in the request.

If something asked for isn't possible with these actions, do the rest and say in one sentence, in cannot_do, what you left out. Otherwise leave cannot_do empty.
