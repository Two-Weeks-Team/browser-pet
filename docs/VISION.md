# Vision

## What it is

Memex in Browser is a Chrome extension and a Mac app. A small cat in the corner of the page tells you when a memory is relevant. The app stores personal browsing memory on your Mac for three uses.

1. **Find pages again.** Ask by meaning ("the article about lease contract clauses I read last week") and get the page back, whichever Chrome profile you read it in. Korean and English queries can find pages in either language.
2. **A wiki about you.** Pages you spent time on are grouped by topic and written up as Markdown documents. Every sentence links to the page it came from. New pages update the documents.
3. **A record of your YouTube feed.** What the home feed and the recommendation lists showed you, and which of those you clicked. After a week, a dashboard compares topics from feed impressions and recommendation clicks with topics from videos you opened from YouTube search results.

The record is more than page text. It also covers what you clicked, which parts of a page you looked at and for how long, the images that were on screen, and what kind of page it was ([what is recorded](#what-is-recorded)).

The cat speaks only when the record gives it a concrete reason. Two examples:

- "You read this page 5 days ago in your 'Work' profile, for 12 minutes."
- "You read 3 pages on a similar subject last week." (with the three links)

Later, Memex in Browser connects to the AI you already use (Claude Code, Codex, Gemini and others). That AI can read the record through MCP, and the extension can carry out read-only actions in the browser for it. Local voice adds another way to use the memory.

## One memory for the Memex family

The people and AI agents building Memex together are its first participants. The long-term goal is a shared memory of what we read together, discussed and decided. Over time, a group can return to its work, recognise each other's contributions and carry the relationship across different sessions and AI clients. This is what we mean by the Memex family.

- **People and AI can contribute.** A shared record stores a decision, why it was made, its evidence and its next step. It shows who contributed it, who approved it and when. A person reviews what goes into the shared memory.
- **Sharing is a choice.** People select what to share and see who can access it. Each contributor approves the inclusion of their words in a shared excerpt. Revocation stops future access through Memex. Recipients retain control over copies they already took outside Memex. People with permission can correct or delete shared records.
- **The record carries the relationship forward.** A new session can retrieve a previous decision with its source. When the decision changes, members can see which version is current and how it came to change.

Our first memory is the decision to [store the project's decisions now](decisions/0001-store-project-memory.md). The record captures the direction, rationale, source and next step. In M5a we import it and ask a fresh AI session to explain the decision from the stored record and continue the work. The [roadmap](ROADMAP.md#m5a-shared-project-memory--070) starts with one Mac and then tests the workflow across members.

## Principles

- **Personal memory stays local.** Capture, storage, embeddings, search, the wiki and the feed record run on your Mac. Model setup downloads files. An enabled client whose model runs on the Mac may read the granted scope through MCP. A client that sends a result to a model outside the Mac counts as an external AI connection, even if its application runs locally. Each transfer to an external AI or to members requires a preview and approval of the exact payload and destination. The personal memory pipeline runs without telemetry, crash reporting or cloud inference.
- **The personal memory pipeline runs in the app and extension.** The embedding model and both indexes run inside the Mac app. Shared memory has its own transport and access design in M5b.
- **The cat needs evidence.** Every utterance carries the rule that produced it and the records it is based on (page, time, profile). No praise, no mood check-ins, no generic tips, no "the model found this interesting".
- **One place decides when to speak.** All speech candidates go through a single arbiter that applies the caps (once per page, three per hour), defers while you are typing, and logs every decision, including the ones it dropped and why.
- **You see what leaves.** AI connections are off by default, enabled per client and per tool, and every call is logged with what it returned.
- **Page text is data, not instructions.** Text on a web page never triggers an action. Actions that change state (submitting a form, buying, posting) run only when you press the button each time.
- **Verify each stage before moving on.** Soul, personal memory, harness and voice establish the foundation for shared project and family memory. Each stage has to pass its exit criteria before the next starts ([roadmap](ROADMAP.md)).

## What is recorded

| Kind | Recorded | Not recorded | Used for |
|---|---|---|---|
| Page | URL, title, profile, visit times and count, time on page, readable text, language | Pages on the exclusion list, private windows, search results pages including their URLs, titles and content | Finding pages again, the wiki |
| Clicks | Links, buttons, tabs, images and videos you clicked: element type, visible text, link target, the region it was in, time | Values typed into fields, keystrokes, search suggestions and query-bearing search targets, password and payment forms | Where you came from, viewed versus clicked |
| Regions | The page split into regions (body paragraphs, headings, images, video, comments, recommendation lists, ads): time each region was on screen, how far you scrolled, text you selected or copied | Mouse movement, screen recording | "The part you read" excerpts in results, telling finished reads from skimmed ones |
| Images | Photos, thumbnails and charts visible for 2 seconds or more: a 256 px thumbnail cut from what was on screen (encrypted), an image embedding, alt text, source URL | Icons, ads, tracking pixels, images on excluded sites | Finding images by description ("the photo of a red chair"), images in wiki topics |
| Page features | Page type (article, product, video, document, forum), what the page states about itself (Open Graph, schema.org: product name, price, author, date, rating), how you arrived (search, link, recommendation, typed, revisit), share read | Account details, cookies | Dashboard filters ("time on product pages", "price ranges you look at"), topic grouping |
| YouTube feed | Video impressions, recommendation clicks, and topics from videos opened from search results | Raw search terms, including terms in search-result titles and URLs | Comparing recommendations with topics explored through direct search |

Banking, finance, health, private windows, `chrome://`, `file://` and private network addresses are excluded by default, and you can add your own domains and URL patterns. Pages containing secrets (API keys, tokens, private keys) are not stored. The same rules apply to clicks, regions, images and features. Filters can miss things, so the database is also encrypted and you can delete by page, domain, period or profile.

## Why build it

Each piece on its own already exists as open source: automatic page capture, LLM-written personal wikis, activity tracking. We did not find a project that combines these:

- a personal wiki built automatically and locally from what you read,
- a comparison of what a feed showed you against what you clicked,
- one memory across several Chrome profiles,
- a character in the page that only speaks with evidence from that memory.

Demand for plain automatic page capture is weak; similar extensions have very few users. So the first thing a user sees is not "it collects pages" but the cat, finding a page again, and the wiki and feed results.

## Who it is for

The first product is for people on Apple Silicon Macs with 16 GB of memory or more who read across Chrome profiles and want to find and summarise what they read locally. Shared memory serves groups of people and their authorised AI collaborators who want to pick up work across sessions.

## Not in scope (through the harness stage)

- Voice input and output (M4).
- Shared project records and family membership (M5a and M5b).
- Feeds other than YouTube (X, Reddit, Instagram) until one feed recorder is stable.
- iPhone, iPad and Android.
- Browsers other than Chrome, operating systems other than macOS, Intel Macs.
- Sharing selected records across Macs. Device IDs preserve where records originated.
- Re-downloading the text of pages from before installation. Imported history keeps the URL and title of eligible pages. The search results exclusion also applies to imported visits.
- Screen recording, accessibility-tree capture, mail and calendar.

## What would count as failure, even if it runs

- The cat speaks without evidence, or the same remark arrives from two code paths.
- Personal browsing data leaves the Mac without explicit approval of the item and destination.
- A record reaches an AI the user did not switch on, or reaches one without being logged.
- A shared decision loses its source or contributor, or an unauthorised member can retrieve it.
- A fresh session can only recover a shared decision from old chat context, or a revoked member can still read it from Memex.
- Text from an excluded site is stored, or ends up summarised in a wiki sentence.
- A wiki sentence without a source link.
- Text written on a web page makes the extension or a connected AI act without the user's confirmation.
