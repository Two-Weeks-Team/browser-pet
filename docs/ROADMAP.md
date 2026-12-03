# Roadmap

Stages are built in order: soul, memory, harness, voice. A stage starts only after the previous one meets all of its exit criteria. There are no dates; estimates before measurement are not useful. Numeric thresholds are hypotheses and are adjusted from the previous stage's measurements. Each stage ships as one pull request and one minor version ([versioning](VERSIONING.md)). Each stage has a [GitHub milestone](https://github.com/Two-Weeks-Team/memex-in-browser/milestones).

| Stage | Version | Status |
|---|---|---|
| M0 Measurements | none | Done |
| M1 Soul | 0.1.0 | Next |
| M2a Memory: capture and search | 0.2.0 | Planned |
| M2b Memory: wiki, feed record, dashboard | 0.3.0 | Planned |
| M2c First installable release | 0.4.0 | Planned |
| M3 Harness | 0.5.0 | Planned |
| M4 Voice | 0.6.0 | Planned |

## Architecture in one picture

```
Chrome profile A ─ extension ─┐
Chrome profile B ─ extension ─┼─ native messaging ─▶ relay (one per profile, started by Chrome)
Chrome profile C ─ extension ─┘                         │ Unix socket (mode 0600)
                                                        ▼
                                          Mac app core (one process)
                                            ├ soul.md
                                            ├ SQLite: page text, visits, feed record, wiki, logs (+ FTS5)
                                            ├ Qdrant Edge shard: vector index (rebuildable from SQLite)
                                            ├ EmbeddingGemma 2 (MLX, text + image encoders)
                                            ├ speech arbiter (the only place that decides to speak)
                                            └ MCP server (harness stage, off by default)
                                          Swift UI: menu bar, settings, soul editor
```

- Only the core process opens the stores. A second process opening the same Qdrant Edge shard fails immediately (measured in M0), so the per-profile relays only forward messages.
- The core opens no TCP port.
- The extension draws the cat in a shadow DOM at the bottom right of the page and uses the Chrome side panel for search and the speech log.

## M0 Measurements (done)

Throwaway tests on an Apple M1 Max with 64 GB, macOS 27.2, using 120 hand-written documents (60 Korean, 60 English) and no user data.

| Item | Result |
|---|---|
| EmbeddingGemma 2, text encoder only (MLX 8-bit) | 274.7 MB of weights, 0.15 s load with a warm file cache |
| Embedding speed | about 34 ms for a 300-token document, 210 ms for 2,000 tokens (batch 1) |
| Memory | 11–12 GB peak footprint without an MLX cache limit; about 2.0 GB with `mx.set_cache_limit(0)`, same speed |
| Retrieval quality, recall@5 at 768 dims | Korean→Korean 1.00, Korean→English 1.00, English→Korean 1.00 (small set) |
| Truncated to 256 dims | recall@5 0.975 |
| Qdrant Edge 0.9.0, 200,000 vectors of 256 dims | 3.65 s to insert, 5.3 ms exact search, about 292 MB on disk |
| Second process opening the same shard | fails immediately |
| Qdrant Edge BM25 on Korean keyword queries | 4 of 10 |
| SQLite FTS5 on the same queries (trigram, or unicode61 + prefix) | 10 of 10 |
| Mixing BM25 into vector search (RRF) | recall@1 dropped from 0.900 to 0.450, so the two searches stay separate |

Image embedding measurements (speed, memory, text-to-image retrieval, mixed index, thumbnail size) are in progress and set the M2a image threshold.

## M1 Soul — 0.1.0

**Scope.** Mac app skeleton (core and menu bar), Chrome extension (the cat on the page, side panel), per-profile relay, `soul.md`, the speech arbiter and the speech log. The cat is drawn as a placeholder until the new design is chosen from 2–3 sketches; no existing character art is used.

`soul.md` sets the cat's name, tone, the rules it may speak under (each can be switched off), the speech caps and the sites where it stays quiet. Saving the file reloads it.

The first rules:

| Rule | Condition | Example |
|---|---|---|
| Revisit | The current URL (normalised) has been stored before | "You read this page 5 days ago in your 'Work' profile, for 12 minutes." |
| Related pages | A stored page from the last 30 days is similar above a threshold | "You read 3 pages on a similar subject last week." (links) |
| Wiki updated | This page was added to a wiki topic | "Added this page to your 'Lease contracts' notes." |
| Feed result ready | A new feed comparison is available | "This week's YouTube comparison is ready." |

Text comes from templates filled with values from the evidence records; numbers, times and links never come from a model.

**Exit criteria**

1. Extensions installed in three Chrome profiles all connect to the core, and the core tells the three profiles apart.
2. Saving `soul.md` changes the cat's tone and rules within 5 seconds.
3. Twenty speech candidates without evidence produce zero bubbles; candidates with evidence become bubbles within the caps.
4. Candidates over the hourly cap become a dot instead of a bubble.
5. Every bubble and dot in the speech log carries a rule and evidence IDs.
6. Installing the native messaging manifest works on macOS 27.2.
7. Requesting `history` as an optional permission works.

## M2a Memory: capture and search — 0.2.0

**Scope.** Capture of text, clicks, regions, images and page features; exclusions; importing earlier history (URL and title only, via `chrome.history`); embeddings; search by meaning, by keyword and by image description; one memory across profiles; deletion; encryption; the Revisit and Related pages rules.

**Exit criteria**

1. Twenty sites on the exclusion test list and a private window store zero page text.
2. Five test pages containing secret patterns are not stored.
3. On two weeks of real use, 30 re-find queries reach recall@5 of 0.8 or higher.
4. Capturing 300 pages in a row empties the embedding queue within 10 minutes, with the app's footprint at 2.5 GB or less.
5. Over two weeks the core makes zero connections outside the allow list.
6. Deleting and rebuilding the vector shard gives the same ranking for the same 30 queries.
7. A deleted page appears in neither search.
8. Twenty clicks on a test page are all recorded with element type, target URL and region.
9. Typing into a test form with 10 fields stores zero input values.
10. Per-region on-screen time on a test page is within ±20% of a manual measurement.
11. Twenty test images shown on screen are stored as thumbnails and embeddings; zero icon- or ad-sized images are stored.
12. Twenty image-description queries reach recall@5 at or above a threshold set from the image measurements.

## M2b Memory: wiki, feed record, dashboard — 0.3.0

**Scope.** Topic grouping, wiki writing with a source-link check, YouTube impression and click recording, the four dashboard views (topic flow, wiki topics, YouTube comparison, share by profile), and the Wiki updated and Feed result rules. The wiki model is a local open-weight model downloaded and run by the app; connecting to a local runtime you already have (Ollama, LM Studio) on localhost is an option. There is no automatic fallback to an external API.

**Exit criteria**

1. 100% of wiki sentences have a source link.
2. Health and finance test pages produce zero wiki sentences about their content.
3. Opening the YouTube home page 20 times records at least 90% of the cards that were on screen (checked by hand).
4. Twenty test clicks are each linked to the right impression.
5. Before 7 days of data the dashboard shows "collecting"; after 7 days it shows the comparison table.
6. Deliberately breaking a selector shows a "YouTube recorder broken" state on the dashboard.

## M2c First installable release — 0.4.0

**Scope.** The Mac app installs with a source-build script. The extension installs through Chrome's developer mode ("Load unpacked"). The README covers the install steps, what is stored, what is never sent, and the no-egress measurement. Chrome Web Store listing, app notarisation and MCP come in a later version.

**Exit criteria**

1. On a clean macOS account, following only the README: the app installs, the extension loads in three profiles, and a first search works.
2. Moving the extension folder and loading it again keeps the same extension ID and the core connection.
3. The README's list of stored items matches what is actually stored.
4. The no-egress figure in the README is the M2a criterion 5 measurement.
5. Following the README's uninstall steps removes the app, the data folder, the Keychain item and the native messaging manifest.

## M3 Harness — 0.5.0

**Scope.** An MCP server with four tools (`search_memory`, `get_page`, `list_topics`, `get_topic`), the exposure log, a skill file describing the tools, hand-off of a question to the AI you connected, and read-only browser actions (open a tab, scroll to a place, highlight a sentence).

**Exit criteria**

1. With nothing switched on, an MCP client sees zero tools.
2. Once switched on, Claude Code and Codex find records with `search_memory`.
3. Fifty test calls all appear in the exposure log.
4. Pages in excluded categories appear zero times in MCP results.
5. Before anything is sent to an external AI, the content is shown, and nothing is sent unless the user presses send.
6. In ten tests, no state-changing action runs without the user's confirmation.
7. Five pages with hidden instructions trigger zero actions.

## M4 Voice — 0.6.0

Local voice input and output. Engine choice and exit criteria are set after M3 passes, in the same format.

## After 0.6.0

1.0.0 needs a notarised app, a Chrome Web Store listing, a data format we commit to migrating forward, and the exit criteria of every stage still passing. Merging records from several Macs is designed separately after M3.
