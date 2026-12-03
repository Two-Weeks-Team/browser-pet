# Vision

## What it is

Memex in Browser is a Chrome extension and a Mac app. A small cat sits in the corner of the page; it is how the app talks to you. The Mac app keeps a record of what you read in Chrome, stores it on your Mac only, and uses that record for three things:

1. **Find pages again.** Ask by meaning ("the article about lease contract clauses I read last week") and get the page back, whichever Chrome profile you read it in. Korean and English queries can find pages in either language.
2. **A wiki about you.** Pages you spent time on are grouped by topic and written up as Markdown documents. Every sentence links to the page it came from. New pages update the documents.
3. **A record of your YouTube feed.** What the home feed and the recommendation lists showed you, and which of those you clicked. After a week, a dashboard compares "topics YouTube showed often", "topics it showed but you rarely clicked" and "topics you searched for yourself".

The record is more than page text. It also covers what you clicked, which parts of a page you looked at and for how long, the images that were on screen, and what kind of page it was ([what is recorded](#what-is-recorded)).

The cat speaks only when the record gives it a concrete reason. Two examples:

- "You read this page 5 days ago in your 'Work' profile, for 12 minutes."
- "You read 3 pages on a similar subject last week." (with the three links)

Later, Memex in Browser connects to the AI you already use (Claude Code, Codex, Gemini and others). That AI can read the record through MCP, and the extension can carry out read-only actions in the browser for it. Voice comes last.

## Principles

- **Local only.** Capture, storage, embeddings, search, the wiki and the feed record never send anything off your Mac. No telemetry, no crash reports, no cloud embeddings, no silent fallback to a cloud model. Two exceptions: downloading model files on first run (no user data leaves), and AI connections you switch on yourself.
- **Nothing to install besides the app and the extension.** The embedding model, the vector index and the keyword index run inside the Mac app. No separate server, database or runtime.
- **The cat needs evidence.** Every utterance carries the rule that produced it and the records it is based on (page, time, profile). No praise, no mood check-ins, no generic tips, no "the model found this interesting".
- **One place decides when to speak.** All speech candidates go through a single arbiter that applies the caps (once per page, three per hour), defers while you are typing, and logs every decision, including the ones it dropped and why.
- **You see what leaves.** AI connections are off by default, enabled per client and per tool, and every call is logged with what it returned.
- **Page text is data, not instructions.** Text on a web page never triggers an action. Actions that change state (submitting a form, buying, posting) run only when you press the button each time.
- **Build in order: soul, memory, harness, voice.** Each stage has to pass its exit criteria before the next starts ([roadmap](ROADMAP.md)).

## What is recorded

| Kind | Recorded | Not recorded | Used for |
|---|---|---|---|
| Page | URL, title, profile, visit times and count, time on page, readable text, language | Pages on the exclusion list, private windows | Finding pages again, the wiki |
| Clicks | Links, buttons, tabs, images and videos you clicked: element type, visible text, link target, the region it was in, time | Values typed into fields, keystrokes, password and payment forms | Where you came from, viewed versus clicked |
| Regions | The page split into regions (body paragraphs, headings, images, video, comments, recommendation lists, ads): time each region was on screen, how far you scrolled, text you selected or copied | Mouse movement, screen recording | "The part you read" excerpts in results, telling finished reads from skimmed ones |
| Images | Photos, thumbnails and charts visible for 2 seconds or more: a 256 px thumbnail cut from what was on screen (encrypted), an image embedding, alt text, source URL | Icons, ads, tracking pixels, images on excluded sites | Finding images by description ("the photo of a red chair"), images in wiki topics |
| Page features | Page type (article, product, video, document, search results, forum), what the page states about itself (Open Graph, schema.org: product name, price, author, date, rating), how you arrived (search, link, recommendation, typed, revisit), share read | Account details, cookies | Dashboard filters ("time on product pages", "price ranges you look at"), topic grouping |

Banking, finance, health, private windows, `chrome://`, `file://` and private network addresses are excluded by default, and you can add your own domains and URL patterns. Pages containing secrets (API keys, tokens, private keys) are not stored. The same rules apply to clicks, regions, images and features. Filters can miss things, so the database is also encrypted and you can delete by page, domain, period or profile.

## Why build it

Each piece on its own already exists as open source: automatic page capture, LLM-written personal wikis, activity tracking. We did not find a project that combines these:

- a personal wiki built automatically and locally from what you read,
- a comparison of what a feed showed you against what you clicked,
- one memory across several Chrome profiles,
- a character in the page that only speaks with evidence from that memory.

Demand for plain automatic page capture is weak; similar extensions have very few users. So the first thing a user sees is not "it collects pages" but the cat, finding a page again, and the wiki and feed results.

## Who it is for

People on Apple Silicon Macs with 16 GB of memory or more who read a lot in Chrome, often across several profiles, and want that reading to be searchable and summarised without sending it to a cloud service.

## Not in scope (through the harness stage)

- Voice input and output (last stage).
- Feeds other than YouTube (X, Reddit, Instagram) until one feed recorder is stable.
- iPhone, iPad and Android.
- Browsers other than Chrome, operating systems other than macOS, Intel Macs.
- Merging records from several Macs. Every record carries a device ID now so this can be added later.
- Re-downloading the text of pages from before installation. Imported history has URL and title only.
- Screen recording, accessibility-tree capture, mail and calendar.

## What would count as failure, even if it runs

- The cat speaks without evidence, or the same remark arrives from two code paths.
- Any part of the memory layer sends user data off the Mac.
- A record reaches an AI the user did not switch on, or reaches one without being logged.
- Text from an excluded site is stored, or ends up summarised in a wiki sentence.
- A wiki sentence without a source link.
- Text written on a web page makes the extension or a connected AI act without the user's confirmation.
