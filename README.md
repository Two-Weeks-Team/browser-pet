# Memex in Browser

[한국어](README.ko.md)

A personal memory of what you read in Chrome, stored on your Mac. A small cat in the corner of the page tells you when that memory is relevant. Later stages let people and their AI collaborators save selected records in [one shared memory](docs/VISION.md#one-memory-for-the-memex-family).

> **Status: pre-alpha.** [M1 Soul](https://github.com/Two-Weeks-Team/memex-in-browser/releases/tag/v0.1.0) has shipped. M2a capture and search has also shipped. See the [M1 acceptance record](docs/M1_ACCEPTANCE.md). The first installable release is planned for M2c.

## Features

- **Find pages again by meaning**, across all your Chrome profiles, in Korean and English.
- **Write a wiki about you** from the pages you spent time on, with a source link on every sentence.
- **Record your YouTube feed**: after a week, compare topics from feed impressions, recommendations you clicked, and videos you opened from search results. Memex stores the source category and video topic.
- **Speak only with evidence**: "You read this page 5 days ago in your 'Work' profile, for 12 minutes." No praise, no tips, no small talk.

Besides page text, it records clicks, which parts of a page were on screen and for how long, images you saw, and page features such as page type and price. Typed text, search results pages and search suggestions are excluded, along with mouse movement and screen recordings. The full list is in [what is recorded](docs/VISION.md#what-is-recorded).

## How it is built

- A **Chrome extension** draws the cat and captures pages.
- A **Mac app** runs [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) for search and [Qwen3](https://huggingface.co/Qwen/Qwen3-0.6B) for the wiki with Swift MLX. The Rust core owns the database. Chrome uses the same Rust URL and capture rules compiled to WebAssembly. Captured pages, the FTS5 keyword index, and embeddings share one SQLCipher database. The core searches vectors in memory and accepts connections over a Unix socket.
- The personal memory pipeline runs on the Mac. Later stages add optional AI access through MCP and sharing of selected records. Transfers to external AIs and other members require explicit approval.

Requirements: an Apple Silicon Mac with 16 GB of memory or more, and Google Chrome.

## Reading dashboard

Save a reading from the side panel, then open the dashboard to see the topic, its sources and visits by date and profile. Select a topic to generate a wiki on this Mac. Local embedding and language models screen sources for health and finance before the wiki selects sentences. Each sentence quotes a saved source and links back to it. You can export the wiki as Markdown.

Turn on YouTube recording in the dashboard for each Chrome profile you want to include. The dashboard can also delete that profile’s YouTube records. The YouTube comparison counts visible recommendations, clicks on those recommendations and video clicks from YouTube search results. It opens after seven days of observations. Memex stores the video ID, broad topic, source category, time and Chrome profile for each event. Recommendation clicks also carry the ID of the matching impression. Search terms stay out of these records.

For development on Apple Silicon, `scripts/build_app.sh` builds the Mac bundle and the Chrome WebAssembly module with Xcode, its Metal Toolchain, Rust and `wasm-bindgen-cli` 0.2.130. Run `scripts/install_models.sh` explicitly to fetch the two pinned model snapshots.
For an existing development installation, quit the previous app and register the native relay for the new one. This also updates a registration for the same data folder made by v0.2.0.

```sh
app="$PWD/dist/Memex in Browser.app"
"$app/Contents/MacOS/mib-relay" install-host --app "$app"
```

Confirm that the build created `extension/generated/reading_rules_bg.wasm`. Then load the built `extension` folder from `chrome://extensions` in developer mode. [Platform and installation milestones](docs/ROADMAP.md)

## Documents

- [Vision](docs/VISION.md): what it is, principles, what is recorded, what is out of scope
- [Roadmap](docs/ROADMAP.md): stages, exit criteria and the measurements so far
- [Versioning and release plan](docs/VERSIONING.md): versions, branches, pull requests, releases
- [Changelog](CHANGELOG.md)

## License

[Apache License 2.0](LICENSE)
