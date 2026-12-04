# Memex in Browser

[한국어](README.ko.md)

A personal memory of what you read in Chrome, stored on your Mac. A small cat in the corner of the page tells you when that memory is relevant. Later stages let people and their AI collaborators save selected records in [one shared memory](docs/VISION.md#one-memory-for-the-memex-family).

> **Status: pre-alpha.** [M1 Soul](docs/ROADMAP.md#m1-soul--010) is in review. See the [M1 acceptance record](docs/M1_ACCEPTANCE.md). The first installable release is planned for M2c.

## What it will do

- **Find pages again by meaning**, across all your Chrome profiles, in Korean and English.
- **Write a wiki about you** from the pages you spent time on, with a source link on every sentence.
- **Record your YouTube feed**: after a week, compare topics from feed impressions, recommendations you clicked, and videos you opened from search results. Memex stores the source category and video topic.
- **Speak only with evidence**: "You read this page 5 days ago in your 'Work' profile, for 12 minutes." No praise, no tips, no small talk.

Besides page text, it records clicks, which parts of a page were on screen and for how long, images you saw, and page features such as page type and price. Typed text, search results pages and search suggestions are excluded, along with mouse movement and screen recordings. The full list is in [what is recorded](docs/VISION.md#what-is-recorded).

## How it is built

- A **Chrome extension** draws the cat and captures pages.
- A **Mac app** stores everything and runs the embedding model ([EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) on MLX), the vector index ([Qdrant Edge](https://qdrant.tech/documentation/edge/)) and the keyword index (SQLite FTS5) in its own process. There is no server to install and no TCP port.
- The personal memory pipeline runs on the Mac. Later stages add optional AI access through MCP and sharing of selected records. Transfers to external AIs and other members require explicit approval.

Requirements: an Apple Silicon Mac with 16 GB of memory or more, and Google Chrome.

## Documents

- [Vision](docs/VISION.md): what it is, principles, what is recorded, what is out of scope
- [Roadmap](docs/ROADMAP.md): stages, exit criteria and the measurements so far
- [Versioning and release plan](docs/VERSIONING.md): versions, branches, pull requests, releases
- [Changelog](CHANGELOG.md)

## License

[Apache License 2.0](LICENSE)
