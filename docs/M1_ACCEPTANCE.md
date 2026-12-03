# M1 Soul (0.1.0) — acceptance record

This file records how each M1 exit criterion from `docs/ROADMAP.md` was checked, what was measured, and what is still left for the owner to check in a real Chrome. Everything below was run on test data written for this repository; no real Chrome profile, browsing history or cookies were opened.

## Machine and tools

| Item | Value |
|---|---|
| Mac | Apple M1 Max, macOS 27.2 (26B123), arm64 |
| Python | 3.12.4 (development venv); bundled app Python: python-build-standalone 20261201, CPython 3.12.16 aarch64 |
| Node | 24.15.0 |
| Swift | 6.4.2 (SwiftPM tools 6.0) |
| Playwright | 1.65.3, Chrome for Testing 159.0.8154.6 (`channel="chromium"`) |

## Local commands and results (final head of `milestone/m1-soul`)

| Command | Result |
|---|---|
| `python -m pytest core/tests -q` | 106 passed |
| `node --test 'extension/tests/*.test.js'` | 30 passed |
| `swift test --package-path app` | 12 tests, 0 failures |
| `python scripts/check_versions.py` | exit 0 (core, extension and app all `0.1.0`; CHANGELOG skipped, see rulings) |
| `python -m pytest e2e -q -p no:playwright` | 10 passed in 27.9 s (green on every run over the work, the last two back to back) |
| `scripts/build_app.sh` | exit 0, `codesign --verify --strict --deep`: ok |

CI (`.github/workflows/ci.yml`, macos-15) runs the first four. The E2E suite and app signing run locally only: E2E needs three browser windows and a native messaging host, and signing needs this Mac's keychain.

## Exit criteria

| # | Criterion | How it was checked | Result | Evidence | Not verified |
|---|---|---|---|---|---|
| ① | Extensions in three Chrome profiles all connect to the core, and the core tells them apart | `e2e/test_m1.py::test_c1_three_profiles_connect`: three persistent Chromium profiles load `extension/` unpacked; each gets its own `profile_id`; `mib status` lists 3 connected profiles. Also `test_core_restart_reconnects` (all 3 reconnect after the core is killed) | Pass in Chrome for Testing | E2E log; `relay.log` shows 3 relays connected | Real Google Chrome with three of the owner's profiles: **owner check pending** (list below) |
| ② | Saving `soul.md` changes tone and rules within 5 s | `test_c2_soul_reload_5s`: rewrite `soul.md` with a new name and template; poll `soul_version`; inject a candidate and compare the bubble text with the new template | Pass: reloaded in 0.36–1.0 s across runs (last run 0.46 s) | `e2e/artifacts/c2.json`; core test `test_soul_reload_within_5s_and_broken_soul_kept` | — |
| ③ | 20 candidates without evidence → 0 bubbles; with evidence → bubbles within caps | `test_c3_no_evidence_no_bubble` (20 candidates, 20 `drop/no_evidence` rows, 0 shown); `test_c3_evidence_bubble_shown` (bubble shown in the tab) | Pass: 0 bubbles of 20; evidence bubble shown 0.11 s after injection | `docs/m1-evidence/c3-bubble.png`, `e2e/artifacts/c3.json` | — |
| ④ | Candidates over the hourly cap become a dot | `test_c4_hourly_cap_dot`: 5 candidates on 5 pages in one hour → `bubble, bubble, bubble, dot, dot`. Pressing the cat opens the dot as a bubble (`shown_at` set) and records how the side panel opened | Pass; side panel opened with `sidePanel.open` | `docs/m1-evidence/c4-dot.png`, `docs/m1-evidence/c4-dot-opened.png`, `e2e/artifacts/panel_open.json` | — |
| ⑤ | Every row of the speech log names its rule and outcome. Bubble and dot rows carry at least one evidence ID. Dropped rows keep the evidence they were given (an empty list included) and the reason | `test_c5_log_rows_have_rule_and_evidence` checks every row of the E2E log, not only bubbles and dots. The store refuses rows without a rule or reason (SQLite `CHECK`) and bubble/dot rows without non-empty string IDs. The server refuses a candidate without a rule name instead of logging it (`test_candidate_without_rule_name_is_refused_not_logged`) | Pass | E2E log; `core/src/memex_in_browser/store.py` schema | — |
| ⑥ | Installing the native messaging manifest works on macOS 27.2 | Ran `python -m memex_in_browser.install_host install --browser chrome --extension-id hcdlhofaldajpddckbdlldojoahghofg` against the real Chrome folder, then ran the installed wrapper the way Chrome launches it | Pass for the write and the launch: exit 0; `~/Library/Application Support/Google/Chrome/NativeMessagingHosts/dev.memexinbrowser.relay.json` written (macOS added only `com.apple.provenance`); the wrapper started the core and `mib status` answered in 0.70 s. Afterwards uninstalled, the created data folder deleted and the core stopped | Command output in the PR body | Real Chrome reading that manifest and connecting from a real profile: **owner check pending** |
| ⑦ | Requesting `history` as an optional permission works | `history` is only in `optional_permissions` (`extension/tests/sinks.test.js`). In Chrome for Testing the side panel's button call reaches `chrome.permissions.request` and waits on Chrome's permission prompt (promise still pending after 3 s, not refused); `permissions.contains` is `false` before | Partial: the request is accepted and a prompt is pending. Automation cannot press Chrome's prompt | Probe output in the PR body | Pressing "Allow" in the prompt and seeing "허용됨": **owner check pending** |

## Review focus: tests

1. **Half-written or invalid `soul.md`.** `test_half_written_file_rejected`, `test_unbalanced_brace_rejected`, `test_soul_reload_within_5s_and_broken_soul_kept`, `test_c2_soul_reload_5s`. The menu bar shows the error verbatim: `docs/m1-evidence/menubar-soul-error.png`.
2. **Markup or script in evidence values.** `test_links_drop_non_http`, `test_bubble_text_from_template_only`, `test_template_value_with_braces_is_literal`, node `bubble keeps markup as text and drops javascript links`, node `no HTML string sinks in page-facing code`, E2E `test_markup_in_title_not_executed` (closed shadow root, `window.__pwned` unset, no `<img>` injected): `docs/m1-evidence/markup-as-text.png`.
3. **Core crash, double launch, stale socket.** `test_second_run_exits_3`, `test_stale_socket_removed`, `test_second_serve_in_process_refused`, `test_relay_launches_core_when_absent`, E2E `test_core_restart_reconnects` (SIGKILL leaves the socket; a new core removes it and all 3 profiles reconnect in 2.1–2.2 s). App: two app instances → one core; SIGKILL of the core → the app starts a new one within 5 s; quitting the app (menu or AppleScript) stops the core and removes the socket (`testCoreStopsWhenAppWillTerminate`).
4. **Same page with tracking parameters or fragment.** `test_normalize_drops_tracking_and_fragment`, `test_spoken_on_page_after_dot_ignores_tracking`, `test_same_page_with_tracking_only_once`, `test_inject_delivers_speak_to_matching_tab`.
5. **Hourly cap across a restart.** `test_hourly_count_survives_reopen` (the cap counts log rows, not an in-memory counter).

## App

- `scripts/build_app.sh` builds `dist/Memex in Browser.app`: the Swift menu bar app, a pinned python-build-standalone (SHA-256 checked) and the core installed into it. It signs every Mach-O file inside, then the bundle, with this Mac's `Apple Development` certificate (`--options runtime`). No notarisation and no distribution.
- Measured on the signed build: the app starts its bundled core and `mib status --json` answers; the menu shows the soul error text when `soul.md` is broken (`docs/m1-evidence/menubar.png`, `docs/m1-evidence/menubar-soul-error.png`).
- Status requests time out after 3 s, so a core that accepts but never answers cannot stack requests (`testStatusTimesOutWhenCoreDoesNotAnswer`).

## Review fixes on the pull request

Codex review found two P2 issues. Each fix was written test first.

- **Profile ID race.** On a fresh install the native connection and the side panel could both find no `profile_id` and store different UUIDs. The first-time setup is now shared (`extension/lib/profile.js`). Test: `concurrent first calls share one profile id` (failed with `id-1` vs `id-2` before the fix).
- **Bubbles marked shown while unseen.** A bubble for a background tab, or for a site where the cat was hidden, sent `shown` at once and its 8 s timer ran out unseen. `shown` and the timer now wait until the tab is visible and the cat is on the page (`extension/lib/bubble_gate.js`). Tests: the `bubble_gate.test.js` cases, and E2E `test_hidden_cat_does_not_acknowledge` (failed on the old content script). Playwright keeps every page "visible" (new tab, headed window and minimised window all report `visible`), so the background-tab path is covered by unit tests only.

## Owner checks in a real Chrome

The agent did not open any real Chrome profile. Please run these on this Mac and tick each one.

1. Build the app (`scripts/build_app.sh`) and open `dist/Memex in Browser.app`, or run the core from a checkout with `mib run`.
2. Install the native messaging manifest for Chrome:
   `python -m memex_in_browser.install_host install --browser chrome --extension-id hcdlhofaldajpddckbdlldojoahghofg`
3. In each of three Chrome profiles: `chrome://extensions` → turn on Developer mode → "Load unpacked" → choose `extension/`.
4. Check that the extension ID is `hcdlhofaldajpddckbdlldojoahghofg` in all three profiles.
5. Run `mib status`. It should list three profiles, all connected (criterion ① and the final part of ⑥). The cat should sit in the bottom-right corner of normal pages.
6. In one profile, open the side panel (press the cat or the toolbar icon) and press "이전 기록 권한 확인". Chrome should ask for permission to read browsing history; press Allow and check the panel shows "허용됨" (criterion ⑦).
7. To undo: remove the extension, then `python -m memex_in_browser.install_host uninstall --browser chrome`, and quit the app.

## Plan deviations and rulings

Each of these was decided while building and is recorded with what it costs if it is wrong.

- **Time zone in tests.** The plan's revisit test assumed the local time zone is UTC; on a Mac in KST it computed "6일 전". Tests pin `TZ=UTC` and a separate test covers KST. The "when" wording keeps the local calendar. Cost if wrong: none.
- **One evidence key function.** `evidence_key(rule, ids)` lives in `rules.py` and both the store and the arbiter use it. Bad fact values (non-ISO date, naive datetime, non-numeric dwell) make the candidate drop as `no_evidence` instead of crashing.
- **`max_per_page`.** `soul.md` validates it (≥ 1), but the arbiter enforces one bubble or dot per page, as the plan's decision table does. A soul with a larger value behaves as 1.
- **Protocol additions.** The first message must be `hello` (else `hello_required`); bad frames get `bad_frame` and close only that connection; `get_log` echoes `req_id` and includes links; the core sends `cat_state idle` right after `welcome`.
- **Typing.** A candidate is deferred while any tab of its profile reports typing; deferred candidates are decided again when typing stops, and expire after 60 s.
- **Relay.** Uses raw file descriptors and `os._exit` so a thread blocked on stdin cannot hang shutdown. With no launch command it reports `core_unavailable` at once. Its log has events only, never message content.
- **Node test command.** Node 24 treats `node --test extension/tests/` as a module path; the glob form `node --test 'extension/tests/*.test.js'` is used locally and in CI.
- **Manifest.** Adds `action` (needed for the side panel fallback `openPanelOnActionClick`) and lists `lib/bubble.js`, `lib/typing.js`, `lib/cat_state.js` as web-accessible because content scripts cannot use static `import`. Cost: a page can probe those three files to detect the extension.
- **Cat states.** The state machine keeps the connection state under a bubble or dot, so the cat returns to the right state when the bubble closes. A dot that arrives while a bubble is showing waits; when the bubble closes (it times out, or Escape on the focused cat) the dot shows, and pressing the cat opens it and records `shown_at` (`test_dot_arriving_during_a_bubble_waits_and_opens_later`). If several dots wait, the latest one is kept.
- **Native messaging location for E2E.** With `--user-data-dir`, Chrome for Testing reads only `<user-data-dir>/NativeMessagingHosts`; installing into the `~/Library` browser folders alone connected 0 profiles. E2E installs into the user-data folders only (`MIB_E2E_NM`), so it never writes into `~/Library`.
- **Isolated Python.** The bundled Python saw the builder's user site-packages. Python now runs with `-I` everywhere (build, app launch, relay wrapper) and `-B`, so the signed bundle never changes.
- **Signing identity.** This keychain holds two `Apple Development` identities, which makes `codesign -s "Apple Development"` ambiguous; the build script resolves the first valid one to its SHA-1 (`SIGN_IDENTITY` overrides).
- **App restarts its core** when a status request fails and its own core process is not running (covers a core crash and the other app instance quitting).
- **CHANGELOG check.** `CHANGELOG.md` arrives with the docs PR; until then `check_versions.py` skips it when the file is missing or has only `Unreleased`.
- **Rename.** The product was renamed to Memex in Browser during M1. The cat's state message and click event were renamed with it and are now `cat_state` and `cat_click`; the code calls the character a cat. The protocol was unreleased; fields and framing did not change.
- **No-network check.** `test_no_network.py` scans the core's imports for network modules as M1 evidence for "no outgoing connections"; a runtime measurement belongs to M2a.

## Known limitations

- The service worker's reconnect timers do not survive Chrome stopping the service worker. Reconnection then happens on the next tab event (opening or switching a tab), not on a timer.
- The cat drawing is a placeholder until the owner picks one of the sketches in `design/cat-sketches/`.
- Intel Macs are not supported by the app build (the bundled Python is aarch64).
