# Product summary

AI with Saket explains what matters in AI, in English, Hindi and Hinglish. This system does the repetitive work behind it, so that one person can run it in four to five hours a week.

## Audience

The general public, working professionals and AI engineers. The mix isn't fixed: each piece names the audience and format it is for, and the results show which combinations are worth repeating. Every piece starts in plain language, with a path to the evidence for engineers.

This is the public summary. It describes the aim, not what is built. [The plan](plan.md) says how it gets built. `STATUS.md` says what works today.

## Six workflows

1. **Research:** a weekly cloud run gathers AI news from public sources, checks claims against the original source and writes a private report with story ideas.
2. **Newsletters and posts:** the same evidence becomes drafts for Substack, LinkedIn and X.
3. **Ideas and inbox:** a link, note, voice memo or clip sent from a phone becomes a draft, with no research run needed.
4. **Video:** a real recording or an AI avatar becomes an editable rough cut with captions, animated explanations and B-roll. Changes are asked for in plain words. Hindi and Hinglish captions use Latin letters.
5. **Publishing:** approved versions go to each platform. Changing an approved item means approving it again.
6. **Feedback:** results at about 24 hours and seven days feed a private report, and one experiment every two weeks.

## Weekly rhythm

| Where | How often |
|---|---|
| Instagram Reels | 3–4 a week |
| YouTube Shorts | 3–4 a week |
| LinkedIn posts | 3–4 a week, not counting the newsletter |
| X posts | 4–6 a week |
| Newsletter | One issue a week, for Substack and LinkedIn |

This is a target, not a queue. The owner can replace any piece with a spontaneous one.

## Rules that hold everywhere

- Nothing is published without the owner approving that exact version for that destination.
- Every factual claim links to its source. Missing evidence is shown, never filled in.
- Private reports, drafts, recordings and credentials never enter this repo, its logs, caches or build artifacts.
- Nothing paid runs unless its settings name a spending cap. Nothing falls back to a paid service.
- A failed or repeated run never creates a second edition or a second post.
- Model providers and sign-in methods are settings. Switching between API access, a subscription and Codex doesn't change the application. The coding agents' own sign-ins are never used to run the product.

## Starting choices

| Job | Choice |
|---|---|
| Scheduled runs | GitHub Actions, from `main` |
| Research writing and web search | Claude Code, with a personal plan or an API key. Codex is the alternative |
| Public YouTube videos | Gemini API free tier, public videos only |
| X posts | The weekly report of the owner's Grok, for nothing extra. The X API and Grok through OpenRouter only when the owner switches them on, from small prepaid balances |
| Reports and saved state | Google Drive |
| Alerts | Gmail, with no report content in the message |
| Video editing | Local, on a Mac |
| AI video | HeyGen first. Muse and Seedance are optional alternatives |
| Publishing | Buffer for Instagram, YouTube and X. LinkedIn and Substack by hand |

Each choice is proved with a small live test in the phase that first needs it.

## Order

The harness comes first, then research, then the Monday schedule, which goes live before anything else is built. Drafts, the inbox, video, publishing and analytics follow. [The plan](plan.md) has the detail.

## Not planned for now

A hosted dashboard, accounts for other people, automatic replies, automatic trend posts, long videos, bulk scraping, a vector database and custom model training.
