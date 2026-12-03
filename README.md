# Memex in Browser

[한국어](README.ko.md)

A memory of what you read in Chrome, kept on your Mac only. A small cat in the corner of the page tells you when that memory is relevant.

> **Status: pre-alpha.** Nothing is installable yet. This repository currently holds the vision, the roadmap and the versioning plan. The first code arrives with [M1 Soul](docs/ROADMAP.md#m1-soul--010).

## What it will do

- **Find pages again by meaning**, across all your Chrome profiles, in Korean and English.
- **Write a wiki about you** from the pages you spent time on, with a source link on every sentence.
- **Record your YouTube feed**: what it showed you, what you clicked, and what you searched for yourself, compared on a dashboard after a week.
- **Speak only with evidence**: "You read this page 5 days ago in your 'Work' profile, for 12 minutes." No praise, no tips, no small talk.

Besides page text, it records clicks, which parts of a page were on screen and for how long, images you saw, and page features such as page type and price. It does not record what you type, your mouse movement or your screen. The full list is in [what is recorded](docs/VISION.md#what-is-recorded).

## How it is built

- A **Chrome extension** draws the cat and captures pages.
- A **Mac app** stores everything and runs the embedding model ([EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) on MLX), the vector index ([Qdrant Edge](https://qdrant.tech/documentation/edge/)) and the keyword index (SQLite FTS5) in its own process. There is no server to install and no TCP port.
- Nothing from the memory leaves the Mac. Connecting your own AI (Claude Code, Codex, Gemini) over MCP comes in a later stage, off by default, with every call logged.

Requirements: an Apple Silicon Mac with 16 GB of memory or more, and Google Chrome.

## Documents

- [Vision](docs/VISION.md): what it is, principles, what is recorded, what is out of scope
- [Roadmap](docs/ROADMAP.md): stages, exit criteria and the measurements so far
- [Versioning and release plan](docs/VERSIONING.md): versions, branches, pull requests, releases
- [Changelog](CHANGELOG.md)

## License

[Apache License 2.0](LICENSE)
