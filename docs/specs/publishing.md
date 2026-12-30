# Publishing

An approved piece goes to one channel, once. Nothing is sent without the owner approving that exact version.

## Channels

Each channel in `config/publishing.toml` names its service and how pieces get there:

| `send` | What happens |
|---|---|
| `draft` | A draft in Buffer. The owner presses the last button there. This is the default |
| `schedule` | Buffer publishes it at the chosen time, or at the next free place in its queue |
| `by_hand` | Text ready to paste. The owner posts it and tells the program the address. It needs no approval, because nothing is sent |

Instagram, YouTube and X go through Buffer. LinkedIn and Substack are posted by hand.

**Straight to YouTube:** `through = "youtube"` for the YouTube channel uploads there without Buffer, which leaves Buffer's third free place for another channel. It is off until one private test has worked.

- It has a sign-in of its own, which can upload and read but not change or delete. The channel is the one chosen when signing in, and it is checked before each upload.
- `draft` uploads the video as private, and the owner makes it public in YouTube Studio. `schedule` publishes at the approved time, or as soon as it is sent, because YouTube has no queue.
- The title, the description, its hashtags as tags, the visibility, the time and the label for AI-made media are what was approved. "Not made for kids" is always said.
- YouTube allows 100 uploads a day. Since 2 November 2026 videos by an app that Google hasn't checked can be public too.

## From a piece to a post

1. **Prepare:** `saket publish prepare` takes a draft, a visual or a video version and a channel, and makes a post with everything that will be public: text, title, file, time, visibility and the label for AI-made media. For a video, a model suggests the text from what is said in it, unless the owner gives one.
2. **Show:** `saket publish show` prints all of it, with a code of eight characters that stands for exactly this content.
3. **Approve:** `saket publish approve <post> --code <code>`.
4. **Send:** `saket publish send` sends every approved post.

**Pictures and documents**

- A carousel or another visual goes out by itself, with its own caption, or with a draft's words (`--visual`). On LinkedIn, several pages become the PDF. Elsewhere they are pictures in order.
- The pictures are made as JPEG when the post is prepared, because Instagram takes nothing else. They are kept in `publishing/pictures/` in private storage, so that the exact files can be looked at on a phone.
- The approval covers each file's checksum, their order, their alt text and a document's title. Before sending, every file is compared with it. Nothing is uploaded if one differs.
- What the story's fact check still doubts is shown with the post.
- By hand, `saket publish copy` makes one folder with the files in order, the words, the alt text and the steps.

**What a post must pass before it can be prepared or sent:**

- No open `[Your take: …]` or `[figure removed]` is left in it.
- What it rests on can be read. After an outage or with a damaged file nothing is sent, and no approval ends because of it.
- Its draft isn't outdated. A video's files are the ones that were rendered.
- Its figures were said in the video, if a model wrote the text.
- It fits the channel: length, a video or pictures where they are needed, the number of pictures, alt text for each, their shape for Instagram, and a title for YouTube.
- The visual is still the newest version, and none of its facts was corrected.

**Approval ends** when anything that will be public changes: the text, title, files and their order, alt text, time, channel, account, visibility or label, or the draft or video it came from. The account is the one connected in Buffer when the post was prepared. The code is worked out again just before sending. `[channels]` settings count too.

## Never twice

- The attempt is saved before the request is sent.
- Only one publish command can change the queue at a time. This covers one computer. Don't send from two Macs, or from a Mac while the cloud sends.
- An answer that can't be read counts as lost. Only a clear refusal counts as not sent, and an error of Buffer's own isn't one.
- Buffer has no key that makes repeating safe. So when an answer is lost, the post becomes `uncertain`. The program looks for it among the channel's posts. If it is there, it is marked as sent. If not, the owner looks in Buffer: `saket publish done` says it is there, and `saket publish retry` tries again, with a new approval.
- **Straight to YouTube** is safer. The address of an upload is saved before the first byte goes out, and YouTube remembers for it what arrived. So after a break the program asks, and sends only the rest. If YouTube has forgotten the upload, the post stays `uncertain`, and the owner looks in YouTube Studio.
- A post that was refused, or that the owner changes, needs a new approval too. If Buffer couldn't be reached or asked to wait, nothing was made, so the approval still holds and the next `send` tries again.
- A piece that already went to a channel can't be prepared for it again, unless `--again` is given.

## Pausing

`saket publish pause` stops all sending, everywhere, until `saket publish resume`. It is looked at again after an upload, right before the post is made. It doesn't take back what Buffer already has. `--mode` must be given, so that nobody pauses a made-up run by mistake.

## Privacy

Posts, their text and addresses are kept in `publishing/queue.json` in private storage. Sending runs on the Mac, or in the cloud's job `send` for one named post with its code. A video goes straight to YouTube, and is prepared for it, on the Mac only. It never runs on a schedule. A dry run can prepare a post but never sends it, so a real post is prepared with `--mode production`.
