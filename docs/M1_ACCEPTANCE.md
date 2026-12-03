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
| `.venv/bin/pytest core/tests -q` | 308 passed |
| `node --test 'extension/tests/*.test.js'` | 68 passed |
| `swift test --package-path app` | 16 tests, 0 failures |
| `python3 scripts/check_versions.py` | exit 0 (core, extension, app and `CHANGELOG.md` all `0.1.0`) |
| `.venv/bin/pytest e2e -q` | 22 passed |
| The same E2E tests with the collected IDs reversed (`-p no:randomly`) | 22 passed |
| `.venv/bin/pytest e2e/test_m1.py::test_core_restart_reconnects -q` | 1 passed (the restart test on its own) |
| `scripts/build_app.sh` | exit 0, `codesign --verify --strict --deep`: ok |

CI (`.github/workflows/ci.yml`, macos-15) runs the first four. The E2E suite and app signing run locally only: E2E needs five browser windows (A, B, C for criterion ①; D for the typing tests; E for the candidates that must be spoken) and a native messaging host, and signing needs this Mac's keychain.

## Exit criteria

| # | Criterion | How it was checked | Result | Evidence | Not verified |
|---|---|---|---|---|---|
| ① | Extensions in three Chrome profiles all connect to the core, and the core tells them apart | `e2e/test_m1.py::test_c1_three_profiles_connect`: three persistent Chromium profiles load `extension/` unpacked; each gets its own `profile_id`; `mib status` lists 3 connected profiles. Also `test_core_restart_reconnects` (all 3 reconnect after the core is killed) | Pass in Chrome for Testing | E2E log; `relay.log` shows 3 relays connected | Real Google Chrome with three of the owner's profiles: **owner check pending** (list below) |
| ② | Saving `soul.md` changes tone and rules within 5 s | `test_c2_soul_reload_5s`: rewrite `soul.md` with a new name and template; poll `soul_version`; inject a candidate and compare the bubble text with the new template | Pass: reloaded in 0.36–1.0 s across runs (last run 0.46 s) | `e2e/artifacts/c2.json`; core test `test_soul_reload_within_5s_and_broken_soul_kept` | — |
| ③ | 20 candidates without evidence → 0 bubbles; with evidence → bubbles within caps | `test_c3_no_evidence_no_bubble` (20 candidates, 20 `drop/no_evidence` rows, 0 shown); `test_c3_evidence_bubble_shown` (bubble shown in the tab) | Pass: 0 bubbles of 20; evidence bubble shown 0.11 s after injection | `docs/m1-evidence/c3-bubble.png`, `e2e/artifacts/c3.json` | — |
| ④ | Candidates over the hourly cap become a dot | `test_c4_hourly_cap_dot`: 5 candidates on 5 pages in one hour → `bubble, bubble, bubble, dot, dot`. Pressing the cat opens the dot as a bubble (`shown_at` set) and records how the side panel opened | Pass; side panel opened with `sidePanel.open` | `docs/m1-evidence/c4-dot.png`, `docs/m1-evidence/c4-dot-opened.png`, `e2e/artifacts/panel_open.json` | — |
| ⑤ | Every row of the speech log names its rule and outcome. Bubble and dot rows carry at least one evidence ID. Dropped rows keep the evidence they were given (an empty list included) and the reason | `test_c5_log_rows_have_rule_and_evidence` checks every row of the E2E log, not only bubbles and dots. The store refuses rows without a rule or reason (SQLite `CHECK`) and bubble/dot rows without non-empty string IDs. The server refuses a candidate without a rule name instead of logging it (`test_candidate_without_rule_name_is_refused_not_logged`) | Pass | E2E log; `core/src/memex_in_browser/store.py` schema | — |
| ⑥ | Installing the native messaging manifest works on macOS 27.2 | Ran `python -m memex_in_browser.install_host install --browser chrome --extension-id hcdlhofaldajpddckbdlldojoahghofg` against the real Chrome folder, then ran the installed wrapper the way Chrome launches it. That run used the launch that was then the default (the core straight from Python, now `--dev-core`). After the default became the Mac app, the install was repeated into a scratch folder with a scratch data folder and the wrapper run again | Pass for the write and the launch: exit 0; `~/Library/Application Support/Google/Chrome/NativeMessagingHosts/dev.memexinbrowser.relay.json` written (macOS added only `com.apple.provenance`); the wrapper started the core and `mib status` answered in 0.70 s. With the app default: the relay ran `open -g -b dev.memexinbrowser.app`, the signed `dist` app started its bundled core, and the relay connected 0.42 s after it started; quitting the app stopped the core. Both runs were undone afterwards | Command output in the PR body | Real Chrome reading that manifest and connecting from a real profile: **owner check pending** |
| ⑦ | Requesting `history` as an optional permission works | `history` is only in `optional_permissions` (`extension/tests/sinks.test.js`). In Chrome for Testing the side panel's button call reaches `chrome.permissions.request` and waits on Chrome's permission prompt (promise still pending after 3 s, not refused); `permissions.contains` is `false` before | Partial: the request is accepted and a prompt is pending. Automation cannot press Chrome's prompt | Probe output in the PR body | Pressing "Allow" in the prompt and seeing "허용됨": **owner check pending** |

## Review focus: tests

1. **Half-written or invalid `soul.md`.** `test_half_written_file_rejected`, `test_unbalanced_brace_rejected`, `test_soul_reload_within_5s_and_broken_soul_kept`, `test_c2_soul_reload_5s`, and from the second review `test_non_text_values_are_soul_errors`, `test_yaml_value_error_shown_then_fixed_file_reloads`, `test_soul_watcher_survives_unexpected_errors`, `test_run_starts_with_broken_soul`, `test_restart_with_broken_soul_keeps_last_valid_soul`. The menu bar shows the error verbatim: `docs/m1-evidence/menubar-soul-error.png`.
2. **Markup or script in evidence values.** `test_links_drop_non_http`, `test_bubble_text_from_template_only`, `test_template_value_with_braces_is_literal`, node `bubble keeps markup as text and drops javascript links`, node `no HTML string sinks in page-facing code`, E2E `test_markup_in_title_not_executed` (closed shadow root, `window.__pwned` unset, no `<img>` injected): `docs/m1-evidence/markup-as-text.png`.
3. **Core crash, double launch, stale socket.** `test_second_run_exits_3`, `test_stale_socket_removed`, `test_second_serve_in_process_refused`, `test_relay_launches_core_when_absent`, E2E `test_core_restart_reconnects` (SIGKILL leaves the socket; a new core removes it and all 3 profiles reconnect in 2.1–2.2 s). App: two app instances → one core; SIGKILL of the core → the app starts a new one within 5 s; quitting the app (menu or AppleScript) stops the core and removes the socket (`testCoreStopsWhenAppWillTerminate`). Stopping the core no longer waits for idle clients such as `mib` to disconnect (`test_shutdown_does_not_wait_for_idle_clients`).
4. **Same page with tracking parameters or fragment.** `test_normalize_drops_tracking_and_fragment`, `test_spoken_on_page_after_dot_ignores_tracking`, `test_same_page_with_tracking_only_once`, `test_inject_delivers_speak_to_matching_tab`.
5. **Hourly cap across a restart.** `test_hourly_count_survives_reopen` (the cap counts log rows, not an in-memory counter). The cap counts bubbles only: a dot waits for a click and is not counted (`test_dots_do_not_count_toward_the_hourly_cap`), so with `max_per_hour: 0` every candidate is a dot.

## App

- `scripts/build_app.sh` builds `dist/Memex in Browser.app`: the Swift menu bar app, a pinned python-build-standalone (SHA-256 checked) and the core installed into it. It signs every Mach-O file inside, then the bundle, with this Mac's `Apple Development` certificate (`--options runtime`). No notarisation and no distribution.
- Measured on the signed build: the app starts its bundled core and `mib status --json` answers; the menu shows the soul error text when `soul.md` is broken (`docs/m1-evidence/menubar.png`, `docs/m1-evidence/menubar-soul-error.png`).
- Status requests time out after 3 s, so a core that accepts but never answers cannot stack requests (`testStatusTimesOutWhenCoreDoesNotAnswer`).

## Review fixes on the pull request

Codex review found two P2 issues. Each fix was written test first.

- **Profile ID race.** On a fresh install the native connection and the side panel could both find no `profile_id` and store different UUIDs. The first-time setup is now shared (`extension/lib/profile.js`). Test: `concurrent first calls share one profile id` (failed with `id-1` vs `id-2` before the fix).
- **Bubbles marked shown while unseen.** A bubble for a background tab, or for a site where the cat was hidden, sent `shown` at once and its 8 s timer ran out unseen. `shown` and the timer now wait until the tab is visible and the cat is on the page (`extension/lib/bubble_gate.js`). Tests: the `bubble_gate.test.js` cases, and E2E `test_hidden_cat_does_not_acknowledge` (failed on the old content script). Playwright keeps every page "visible" (new tab, headed window and minimised window all report `visible`), so the background-tab path is covered by unit tests only.

### Second review: Important 1–8, Minor 1–6

Each item got a test that failed first, then the fix, in its own commit. The "before" and "after" columns are the reviewer's reproduction scripts run against `f09a9a2` and against the fixed head.

| # | Finding | Fix | Tests | Before → after |
|---|---|---|---|---|
| I1 | A non-string evidence ID (`[null]`) produced a bubble | Evidence IDs must be non-empty strings; the log keeps the IDs as received | `test_3_evidence_ids_must_be_non_empty_strings`, `test_non_string_evidence_dropped_and_logged_as_received` | `bubble/ok` → `drop/no_evidence` |
| I2 | A YAML value error (`2026-13-01`) stopped the soul watcher; `mib run` would not start with such a file | Every parse failure is a `SoulError`; the watcher catches and reports any error; `mib run` starts and shows the error | `test_template_read_as_date_is_soul_error`, `test_yaml_value_error_shown_then_fixed_file_reloads`, `test_soul_watcher_survives_unexpected_errors`, `test_run_starts_with_broken_soul` | error not shown, fixed file not reloaded, `mib run` exit 1 → error shown, fixed file reloaded within 6 s, `mib run` serves with the error |
| I3 | Restarting with a broken `soul.md` fell back to the bundled default and lifted the owner's rules | The core keeps a 0600 copy of the last valid soul (`soul.last-good.md`) and uses it at start-up; with no copy every rule is off | `test_restart_with_broken_soul_keeps_last_valid_soul`, `test_reload_updates_last_valid_copy` | `bubble/ok` → `drop/rule_disabled` |
| I4 | Typing inside an iframe did not defer | A separate input-only content script (`content/input.js`) runs in every frame (`all_frames`, `match_about_blank`) | node `manifest: the typing script runs in every frame, the cat only in the top frame`, E2E `test_typing_in_an_iframe_defers` | `bubble/ok`, shown → `defer/typing`, not shown |
| I5 | A tab that left the page while typing kept the profile "typing" | Typing is the time of the last input report plus a 2 s grace; the service worker forgets a tab on `tabs.onUpdated` loading and on close | `test_input_ping_defers_and_releases_after_grace_without_more_messages`, `test_stuck_typing_flag_lapses`, `test_input_from_unknown_tab_counts`, E2E `test_typing_lapses_when_the_tab_leaves_the_page` | `defer/typing` → `bubble/ok` |
| I6 | `max_per_hour: 4` raised the cap | `max_per_hour` must be 0–3 and `max_per_page` must be 1, else `SoulError` | `test_caps_can_only_be_lowered`, `test_hourly_cap_within_range_accepted`, `test_raising_hourly_cap_is_rejected_and_cap_stays_3` | 4 bubbles + 1 dot → 3 bubbles + 2 dots |
| I7 | A dot that arrived while a bubble was open was lost | The dot waits and shows when the bubble closes; pressing the cat opens it and sets `shown_at` | four `cat_state.test.js` cases, E2E `test_dot_arriving_during_a_bubble_waits_and_opens_later` | `shown_at` unset → set |
| I8 | ⑤ checked only bubble and dot rows | ⑤ now covers every row (see the table above); the schema and store enforce it | `test_every_row_needs_a_rule_and_a_reason`, `test_spoken_rows_need_string_evidence_ids`, `test_candidate_without_rule_name_is_refused_not_logged`, `test_c5_log_rows_have_rule_and_evidence` | — |
| m1 | IPv6 page keys lost their brackets | Brackets kept | `test_normalize_keeps_ipv6_brackets` | `http://::1:9876/a` → `http://[::1]:9876/a` |
| m2 | A NaN dwell closed the connection | Non-finite dwell is `no_evidence`; any processing failure answers `internal_error` and keeps the connection | `test_3_non_finite_dwell_is_no_evidence`, `test_nan_dwell_dropped_not_disconnected`, `test_failure_while_processing_returns_error_and_keeps_connection` | connection closed → `drop/no_evidence` |
| m3 | `format: true` and `protocol: true` were accepted as 1 | `type(x) is int` | `test_format_must_be_the_integer_1`, `test_protocol_must_be_the_integer_1` | accepted → `SoulError` / `error` |
| m4 | The restart test passed only after earlier tests | It fills the cap itself and checks the dot reaches the tab and opens | `test_core_restart_reconnects` run on its own | failed alone → 1 passed |
| m5 | Old message names in this file | Removed; the review's two word searches (English, case-insensitive, and Korean) over tracked files find 0 lines | — | — |
| m6 | The relay launched the core directly, not the Mac app | Default launch is `open -g -b dev.memexinbrowser.app --env MIB_HOME=<data folder>`; the app starts the core. `--dev-core` keeps the direct launch. Install says so when the app is not in `/Applications` or `~/Applications` | `test_default_launch_opens_the_app_by_bundle_id`, `test_find_app_matches_the_bundle_id_not_the_name`, `test_cli_without_the_app_says_so_and_names_the_dev_option`, `test_cli_with_the_app_installed_prints_no_notice`, `test_cli_dev_core_launches_the_cli_core_directly`, `test_cli_dev_core_and_launch_json_conflict` | launch `python -m memex_in_browser.cli run` → launch `open -g -b dev.memexinbrowser.app` |

Found while fixing: stopping the core waited for idle clients to disconnect, so a connected `mib` or extension could hold up shutdown (`test_shutdown_does_not_wait_for_idle_clients`). Codex's re-review found two more P2 issues, also fixed test first: typing state outliving a navigation (fixed with I5), and "다시 보이기" not bringing the cat back without a reload (`after the cat is shown again, bubbles are presented as before`, and the E2E hidden-cat test now shows the site again).

### CodeRabbit review

CodeRabbit left 16 comments on `69516c8`. All 16 still applied to the code and were fixed; each fix has a test that failed first (for the E2E harness items, the failure was shown by running the old tests in another order or with an existing manifest).

| Comment | Fix | Tests |
|---|---|---|
| App: `stop()` waited for the core with no limit on the main actor | `stop(timeout:)` sends SIGTERM, then SIGKILL after 3 s; `restart()` stops the old core on a background task and starts the new one after it is gone | `testStopKillsACoreThatDoesNotExit`, `testRestartStartsANewCoreAfterTheOldOneExits` (the old code hung past 25 s) |
| Uninstalling one browser removed the relay that another browser still used | `relay.json` records the manifests by absolute path; the shared files go only with the last one; uninstall removes only a manifest that points at this `MIB_HOME`'s wrapper | `test_uninstalling_one_browser_keeps_the_relay_for_the_others`, `test_a_known_browser_folder_still_holding_our_manifest_keeps_the_relay`, `test_a_relative_extra_dir_is_recorded_as_an_absolute_path`, `test_uninstall_leaves_a_manifest_that_belongs_to_another_mib_home` |
| Evidence IDs with commas could make the same duplicate key | The key is the JSON list of sorted IDs | `test_evidence_key_does_not_merge_ids_that_contain_commas` |
| A deferred candidate retried after its deadline could still speak | `process` drops it as `stale` first | `test_retry_after_the_deadline_drops_as_stale` |
| Long titles could push `get_log` past the 1 MB frame | The reply keeps the newest rows that fit and sets `truncated` | `test_get_log_stays_under_the_frame_limit_with_long_titles` |
| Duplicate YAML keys kept only the last value | The loader refuses a repeated key in any mapping | `test_duplicate_keys_are_soul_errors` |
| `quiet_sites: false` became "no quiet sites" | Only a missing key or null means empty, for `quiet_sites` and `rules` | `test_quiet_sites_must_be_a_list_even_when_falsy`, `test_rules_must_be_a_mapping_even_when_falsy` |
| Browser-folder E2E modes replaced an existing manifest | They stop before writing when one exists | Run with an existing manifest: exit 2, the file untouched |
| E2E setup leaked the core and server on an early failure | Each cleanup is registered as soon as its resource exists | Same run: no temp folder or core left |
| E2E tests depended on the log left by earlier tests | Each test makes the rows it checks | The old tests failed 3 of 4 in another order; the new ones pass alone and reordered |
| The restart test pressed the cat before the dot arrived | Tests wait until the cat's accessible name says it holds a dot | `wait_for_dot` in the dot tests |
| Keyboard focus in the bubble did not hold its timer | The timer is held while the pointer or focus is in the bubble; Escape in the bubble closes it | three `createBubbleHold` cases |
| Showing the cat again left a bubble without its timer | `gate.restore(id)` presents the current bubble again | two `bubble_gate.test.js` cases |
| The status refresh replaced an unsaved profile name | `createNameSync` keeps an edit until it is saved | `name_sync.test.js` |
| A storage failure stopped reconnecting | `connect()` reports the error and schedules the next try | `sw.test.js` (loads the worker with a fake `chrome`) |
| Storage failures left side panel requests unanswered | `set_profile_name`, `get_status` and `open_panel` answer with the error | `sw.test.js` |

While running the suites, one Swift test failed once: it assumed the stand-in core had set its SIGTERM trap within 0.2 s. It now waits for a ready file (`3272d53`); delaying the trap by 0.5 s reproduces the old failure and passes with the fix.

### Third review: Important 6, Minor 5

The re-review of `f96b236` found six Important and five Minor issues. Each fix has a test that failed first and is in its own commit. "Before → after" is the reproduction run against `f96b236` and against the fixed head.

| # | Finding | Fix | Tests | Before → after |
|---|---|---|---|---|
| I5 | The input reporter sent at most one report per 500 ms and dropped the last key, so typing could end up to 0.5 s early | The last key inside the gap is sent when the gap ends, with `age_ms`; the core counts the 2 s from the real input | three `typing.test.js` cases, `sw.test.js` age case, `test_input_age_counts_the_grace_from_the_real_input`, `test_input_age_out_of_range_never_ends_typing_early`, E2E `test_typing_counts_two_seconds_from_the_last_key` | two keys 0.43 s apart, candidate 1.7 s after the last: decided as not typing → `defer/typing` |
| I7 | Only the latest of several waiting dots was kept | Waiting dots are a list; one dot stands for all of them; opening it records `shown_at` for each and opens the side panel, whose log lists them | three `cat_state.test.js` cases, two `bubble_gate.test.js` cases, E2E `test_dot_arriving_during_a_bubble_waits_and_opens_later` (two dots) | first dot `shown_at` unset → both set |
| N1 | A broken `soul.md` with no valid copy fell back to the bundled rules | Every rule is off until the file is fixed; only a missing `soul.md` gets the bundled file | `test_first_start_with_a_broken_soul_and_no_copy_turns_every_rule_off`, `test_first_start_without_a_soul_writes_and_uses_the_bundled_one` | `bubble/ok` → `drop/rule_disabled` |
| N3 | Uninstall from another folder removed the wrapper a relative `--extra-dir` manifest still used, and removed another `MIB_HOME`'s manifest | Manifests are recorded by absolute path; uninstall removes only a manifest that points at this `MIB_HOME`'s wrapper | `test_a_relative_extra_dir_is_recorded_as_an_absolute_path`, `test_uninstall_leaves_a_manifest_that_belongs_to_another_mib_home` | wrapper and `relay.json` gone, other home's manifest removed → both kept |
| I8, N2 | A data folder from a build before this branch keeps old rows (a blank rule, old duplicate keys) | No migration: 0.1.0 is the first release. `CHANGELOG.md` 0.1.0 and the owner checks say such folders are not supported, give the command to delete one, and the owner checks start from an empty folder | — | — |
| Report | The earlier report said the hourly cap counts dots too | It counts bubbles only, as the code does; stated under "Review focus" and pinned | `test_dots_do_not_count_toward_the_hourly_cap` | — |
| N4 | A waiting dot redrew the open bubble, so a focused link lost focus | The cat redraws only when what it shows changes | `a dot that only waits behind the bubble leaves what is on screen unchanged`, E2E `test_a_waiting_dot_keeps_focus_on_the_bubble_link` | focus moved to `body` → stays in the bubble |
| N5 | One row too big for the reply made `get_log` return nothing, and the panel said there was no log | Text and link titles are cut when stored (2000 and 300 characters); a row that still does not fit is left out and the rest are sent; the panel says "일부 기록을 생략했어요." when rows were left out | `test_long_text_fields_are_cut_when_stored`, `test_get_log_skips_a_row_too_big_for_the_reply_and_keeps_the_rest`, `test_get_log_with_a_long_title_returns_every_row`, `log_notice.test.js` | `rows: []` → the other rows |
| N6 | Typing tests shared profile A and its hourly cap with `test_c3` | The typing tests run in a fourth profile D and fill its cap first; `fill_hourly_cap` waits out typing left by an earlier test | the suite in collection order and in reverse | iframe, lapse, c3, typing order: 3 passed, 1 failed → 4 passed; whole suite reversed passes |
| N7 | A core that never got ready was left running after the E2E fixture failed | The fixture registers the core's cleanup before waiting; `start_core` stops its child when the wait fails | `e2e/test_setup.py::test_a_core_that_never_gets_ready_is_stopped` | child alive → stopped |
| N8 | A second `stop()` cleared the first one's flag, so `start()` ran a new core beside the old one | A stop under way is a `DispatchGroup`; a second stop and `start()` wait for it; `isRunning` stays true until the old core is gone | `testOverlappingStopsWaitForTheFirst`, `testStartDuringAStopWaitsForTheOldCore` | new core next to the old one → started after it exited |

### CodeRabbit on `e7e4cd5`

Six comments, all still valid; each code fix has a test that failed first.

| Comment | Fix | Tests |
|---|---|---|
| A late trailing input report could move the last input time back | The core keeps the later of the two times | `test_a_late_trailing_report_never_moves_the_last_input_back` |
| A failed install forgot the manifests it had already written | `relay.json` is written even when a later folder fails | `test_a_failed_install_still_records_the_manifests_it_wrote` |
| A data folder reached through a symlink was not recognised as the same wrapper | Manifest and wrapper paths are compared as real paths | `test_the_same_data_folder_through_a_symlink_is_the_same_wrapper` |
| The E2E teardown skipped uninstalling when keeping the logs failed | Uninstall runs in `finally` | `e2e/test_setup.py::test_the_host_is_uninstalled_even_when_keeping_the_logs_fails` |
| `rm -rf "$MIB_HOME"` missed a folder given as `~/…` | The steps delete the folder `mib paths` prints | — |
| A core started with `mib run` kept running after the app quit | The steps stop every core and check none is left before deleting the folder | — |

### Fourth review: Important 4, Minor 1

The review of `9445a99` found four Important issues and one Minor one. Each code fix has a test that failed first and is in its own commit. "Before → after" is the same reproduction run against `9445a99` and against the fixed head, each from its own `git archive` copy with fresh temporary profiles.

| # | Finding | Fix | Tests | Before → after |
|---|---|---|---|---|
| A1 | A trailing report delayed past 2 s (a busy renderer) was turned into an input 1 s old, and an `input` event made by a page script counted as typing | Only events with `isTrusted` count. The core takes `age_ms` from 0 up to 2000; a report of an input 2 s old or older is ignored | `events a page script makes (isTrusted false) are not typing`, `test_an_input_report_older_than_the_grace_is_ignored`, `test_an_input_report_inside_the_grace_keeps_its_age`, E2E `test_a_late_report_of_the_last_key_does_not_hold_speech_past_two_seconds`, `test_an_input_event_made_by_the_page_is_not_typing` | renderer busy 2.13 s, candidate 2.2 s after the last key: `defer/typing` → `bubble/ok`; script-made `input` event: `defer/typing` → `bubble/ok` |
| A2 | A drawn dot was lost when a new bubble came, and the panel opened from a dot did not list its rows once 50 newer rows came | A dot stays until it is pressed; a new bubble keeps it waiting. Pressing a dot passes its ids to the panel, and `get_log` returns those rows first (`picked`) besides the 50 most recent | three `cat_state.test.js` cases, `sw.test.js` panel-ids case, `test_get_log_puts_the_rows_asked_for_by_id_first_besides_the_recent_ones`, E2E `test_a_dot_stays_through_a_new_bubble_until_it_is_pressed`, `test_the_panel_opened_from_a_dot_lists_its_rows_first` | bubble, two dots, close, new bubble, close: `idle []`, no dot, `shown_at` unset → dot `[2, 3]`, both `shown_at` set; two dots then 50 newer rows: not in the panel → its top two rows |
| A3 | An install that wrote no manifest still changed `relay.json`; when the last `relay.json` write failed, a new manifest was left untracked | When no manifest is written, or `relay.json` cannot be, every file the run wrote is put back (new manifests removed; wrapper, old manifests and `relay.json` as they were); the CLI exits 1 with the cause | `test_an_install_that_writes_no_manifest_leaves_the_install_as_it_was`, `test_a_failed_relay_json_write_removes_the_new_manifests_and_restores_the_old_ones`, `test_the_cli_fails_and_says_why_when_relay_json_cannot_be_written` | target is a file: launch changed to the failed request's → unchanged; `relay.json.tmp` is a folder: new manifest left untracked, old manifest rewritten → removed, old files unchanged |
| A4 | The steps to delete a data folder did not quit Chrome, so the relay started the core again | The steps quit Chrome (every profile) first, then the app and any hand-started core, check none is left, and delete | — | — |
| A5 | "Typing" in the rulings counted 2 s from the last report | It counts from the last real input, as the code and the I5 row say | — | — |

### Fifth review: Important 1, Minor 2

The review of `622001b` found one Important issue and two Minor ones. Each fix has a test that failed first and is in its own commit. "Before → after" is the same reproduction run against `622001b` and against the fixed head, each from its own `git archive` copy.

| # | Finding | Fix | Tests | Before → after |
|---|---|---|---|---|
| B1 | A rollback rewrote the old files' bytes, so a symlinked manifest became a plain file and the wrapper lost its extended attributes; a put-back that failed (a `.undo` path in the way) was ignored and left the failed request's manifest | Before a file is overwritten it is renamed aside to a unique name in its folder; a failed install removes the new file and renames the original back, and a successful one deletes the set-aside originals. A file that cannot be put back makes the install fail (`RestoreError`, CLI exit 1) naming the path and where its original is kept | `test_a_failed_install_puts_back_the_original_files_themselves`, `test_a_successful_install_leaves_no_set_aside_files`, `test_a_rollback_that_cannot_put_a_file_back_says_which_and_where_the_original_is`, `test_the_cli_fails_when_a_rollback_cannot_put_a_file_back` | symlink lost, extended attribute lost, failed request's origin left → symlink and attribute kept, old origin back; a blocked put-back: ignored → exit 1 with the path and the original's place |
| B2 | An id above SQLite's integer range made the whole `get_log` fail, without its `req_id` | Ids outside 1 … 2^63−1 are dropped and the rest are looked up; a failed read answers `internal_error` with the `req_id` | `test_get_log_ignores_ids_outside_the_sqlite_integer_range`, `test_get_log_that_fails_answers_with_its_req_id` | valid id with `2**63`: `internal_error`, no `req_id` → `log` with the valid row |
| B3 | Two windows of one profile shared one picked dot, so pressing a dot in one window changed the other window's panel | The pick is stored per window (`panel_ids:<windowId>`); each panel reads and follows only its own window's | `sw.test.js` panel-ids case, E2E `test_each_window_s_panel_lists_only_the_dot_pressed_in_that_window` | first window's panel after a dot pressed in the second: the second window's dot → still its own two dots |

### CodeRabbit on `b9848d5`

Six Minor comments. Five changed code and are each in their own commit, with a test or reproduction that failed first; the sixth is about a link to a file that comes from another pull request.

| Comment | Fix | Tests |
|---|---|---|
| `CHANGELOG.md` links `docs/VERSIONING.md`, which this branch does not have | No change: the file comes with the open pull request that adds the versioning documents, and this branch takes it when that one is merged into `main` and `main` into this branch | — |
| Each write used a fixed `<file>.tmp` scratch name, so a file that happened to have that name was written over and moved into place | Each write uses a new scratch file of its own (`mkstemp`) in the same folder | `test_install_leaves_a_file_that_happens_to_have_the_scratch_name_alone` |
| Two installs of the same data folder could interleave, and one's rollback removed the wrapper the other had written | `install` and `uninstall` hold an `flock` on the data folder while they change its files; a second run waits | `test_an_install_or_uninstall_waits_while_another_holds_the_data_folder` (install and uninstall) |
| When putting a file back right after its failed write did not work, `RestoreError` named a `.orig` path even after the final restore put the file back | The file stays in the undo list and the whole install is put back; `RestoreError` only for a file the final restore cannot put back, otherwise the write error | `test_a_put_back_that_works_on_the_second_try_reports_the_write_error` |
| `test_a_late_trailing_report_never_moves_the_last_input_back` slept 150 ms against a 0.3 s grace, so a busy machine could fail a correct core | The test gives the core its own clock, waits for a reply on the same connection, then moves the clock 150 ms | the same test; with the never-move-back check removed it fails (`bubble`) |
| `every_candidate_a_dot` wrote `max_per_hour: 0` and checked the reload before `try`, so a slow reload left the file at 0 | The write and the check are inside `try`; `finally` always puts `soul.md` back | a reproduction with a core that never reloads: file left at 0 → put back to 3 |

### CodeRabbit on `3f16715`

Five Minor comments (three inline, one outside the diff, one marked unverified). Four changed code or tests, each in its own commit with a test that failed first; one is answered without a change.

| Comment | Fix | Tests |
|---|---|---|
| uninstall took a manifest it could not read (a permission error) as not using the wrapper, and deleted the shared wrapper and `relay.json` | A manifest that is there but cannot be read counts as still using the wrapper: it is kept, recorded, and reported (`on_unreadable`; the CLI prints it and exits 1) | `test_a_manifest_that_cannot_be_read_keeps_the_shared_relay`, `test_the_cli_says_which_manifest_it_could_not_read` |
| uninstall rewrote a `relay.json` it could not read with an empty `launch` | A `relay.json` that cannot be read or parsed is left as it is, with the wrapper (which manifests use it is then unknown), and reported. Before the fix it was in fact deleted along with the wrapper when its record was lost | `test_an_uninstall_leaves_a_relay_json_it_cannot_read_as_it_was` (unreadable, not JSON) |
| The lock test did not see an error raised in its thread | The thread's error is kept and checked | the same test; fails with the install's commit made to fail |
| The lock test could pass because the thread had not started yet (unverified) | The test waits until the run calls `flock` before it times the wait | the same test; fails with the lock call removed |
| The wrapper path is empty between moving the original aside and writing the new one; a hard-link backup and `os.replace` would close that gap | No change: the gap is a few system calls during an install the user runs, the extension reconnects when a start fails, the dispatch for B1 asked for the originals to be renamed aside, and hard links are not available on every file system | — |

### Sixth review: Important 2

The review of `6d626d7` found two Important issues, both in how install handles `relay.json`. Each fix has a test that failed first and is in its own commit. "Before → after" is the same reproduction run against `6d626d7` and against the fixed head, each from its own `git archive` copy.

| # | Finding | Fix | Tests | Before → after |
|---|---|---|---|---|
| C2 | An install over a `relay.json` it could not read (mode 000) took it as an empty record, renamed it aside without reading it, and wrote a new one without the manifests registered before | `relay.json` is read first, under the data-folder lock. One that is there but cannot be read or parsed fails the install before anything changes, naming the path; the CLI exits 1 (the rule uninstall follows) | `test_an_install_over_a_relay_json_it_cannot_read_changes_nothing` (unreadable, not JSON), `test_the_cli_install_fails_and_names_a_relay_json_it_cannot_read` | exit 0, new inode, earlier manifest no longer registered → exit 1 with the path; inode, bytes and manifests unchanged |
| — | `relay.json` was set aside like the manifests, so a run killed in between left none | `relay.json` is never set aside: its contents are read into memory and the new ones are written to a scratch file in the same folder, fsynced, and moved over it with `os.replace`, so it is always the old one or the new one. Setting aside by rename is for manifests and the wrapper only | `test_relay_json_is_replaced_in_one_step_and_never_missing` | missing while the new one was written, no fsync → present throughout, fsynced before the replace |
| C1 | An install killed (SIGKILL) after it set a file aside left an orphan `.orig`; the next install then lost the earlier registration, and removing only the new target deleted the wrapper the earlier manifest still used | Before a manifest or the wrapper is set aside or written, the install records it in `install.journal` in the data folder (under the lock); the journal is removed once the install is committed or put back. Install and uninstall first replay a journal they find: they put back the files of a killed install (or, when it had already written `relay.json`, remove the originals it set aside), say what they did, then do what was asked | `test_the_next_run_rolls_back_an_install_that_was_killed` (killed after setting the wrapper aside and after writing the new manifest; next run install and uninstall) | killed after the wrapper was set aside: one `.orig` left → none, the wrapper put back; killed while `relay.json` was written: earlier manifest dropped from `relay.json`, two `.orig` left, wrapper deleted when only the new target was removed → both manifests recorded, none left, wrapper kept |

### Review of `7bd8d40`: Important 2, Minor 2

The review asked for one rule across `install_host.py` instead of one fix per finding: when `relay.json` or `install.journal` is not in the expected shape, change nothing, exit 1, and print the path and the reason. Only two states count as normal: the file is not there (`os.path.lexists` is false), or it matches the schema. Each item has a test that failed first and is in its own commit. "Before → after" is the reviewer's `journal-config-edge.py` and `journal-crash-matrix.py` run against `7bd8d40` and against the fixed head.

| # | Finding | Fix | Tests | Before → after |
|---|---|---|---|---|
| D2 | A `relay.json` that was a link to nothing counted as absent, and one whose `manifests` was an object counted as an empty record: either way the next install wrote a new `relay.json` without the earlier manifests, and removing the new target then deleted the shared wrapper | `_read_config` is the one reader for install and uninstall, called under the lock before anything changes (recovery included). Absent means `lexists` is false. Otherwise it must be an object with `launch` (a list of text) and optionally `manifests` (a list of absolute paths), and no other key. Anything else raises `UnexpectedFile` naming the path and the reason. Uninstall no longer goes ahead around a `relay.json` it cannot read | `test_a_relay_json_of_an_unexpected_shape_changes_nothing` (8 shapes × install/uninstall), `test_an_uninstall_over_a_relay_json_it_cannot_read_changes_nothing` | dangling link, `manifests` an object: exit 0, earlier manifest no longer registered, wrapper deleted on removing the new target → exit 1 with the path, nothing changed |
| D1 | A journal entry with a relative path was resolved against the working directory, and recovery removed the file of that name there | Every entry is checked before it is recorded and again when it is read back. The journal must be exactly `{"files", "relay"}`. Each target must be an absolute path to this data folder's wrapper or `relay.json`, or to a file named `dev.memexinbrowser.relay.json`. Each original must be in the same folder under the `.<name>.<12 hex>.orig` name install gives it. A journal that breaks this raises `UnexpectedFile` and is kept. Recovery's "already done" check now compares against the already-checked `relay.json` text instead of treating a read error as "not done" | `test_a_journal_of_an_unexpected_shape_changes_nothing` (9 shapes × install/uninstall; a file in the working directory and one with an `.orig` name stay), `test_an_entry_outside_this_install_is_never_recorded` | relative entry: exit 0, the unrelated file removed, journal deleted → exit 1 with the path, file and journal kept |
| D3 | Recovery went file by file: with one folder read-only it still put the other files back, leaving a mix | Recovery plans every step first and checks it can take each one. Every folder it would change must be writable, and an original that has to come back must still be somewhere. If any check fails, it raises `RestoreError` naming each blocked file, changes nothing and keeps the journal | `test_a_recovery_that_cannot_finish_changes_nothing` (read-only folder, missing original × install/uninstall) | wrapper put back before failing on the read-only folder → nothing put back, exit 1, journal kept; after the folder is made writable again, the next run recovers |
| D4 | A run killed inside `_write` left `.install.journal.*.tmp` or `.relay.json.*.tmp` behind for good | The next run removes scratch files with exactly the `_write` name pattern (`.<name>.<8 characters>.tmp`). It always checks for the journal's, `relay.json`'s and the wrapper's (a run killed on its first journal write leaves no journal), and for a manifest's in each folder the journal records. Removals are planned and checked with the rest and each is reported; files of other names are not touched | `test_the_next_run_removes_scratch_files_with_our_names_only` (after a killed install and with no journal × install/uninstall) | 4 kill points left a tmp file → none left |
| — | Found while applying the rule: install wrote any `launch` it was given. `--launch-json '[1]'` was written as is and would then fail every later run against the strict reader, and a bare string was split into characters | `install_host` raises `ValueError` for a `launch` that is not a list of text, before it touches anything. The CLI rejects a `--launch-json` that is not JSON or not a list of text with a usage error (exit 2) | `test_install_never_writes_a_launch_it_would_not_read_back`, `test_the_cli_refuses_a_launch_json_that_is_not_a_list_of_text` | `[1]`: exit 0, then the next install exit 1; `"/usr/bin/true"`: written as 13 one-character arguments → exit 2, nothing written |

Places in `install_host.py` that still turn an unexpected state into a default, after this pass:

- `find_app`: a folder it cannot list, or an `Info.plist` it cannot read or parse, is skipped as "not our app". The result only decides whether the CLI prints a note that the app is not installed; no file is changed.
- `_uses_wrapper`: a manifest that is a link to nothing, is not JSON, or has no text `path` counts as "does not use this wrapper". It reads manifests, not `relay.json` or the journal. Chrome cannot start a host from such a file either, so nothing that works is cut off. Two effects remain:
  - When uninstall is asked to remove such a manifest, it keeps the file and reports it as belonging to another data folder.
  - Recovery keeps such a file (or such a scratch file) rather than removing it, because it cannot be shown to be this install's.
- Outside this file, `relay.py`'s `_launch_cmd` still reads `relay.json` with `.get("launch") or []` and an `except` that returns `[]`: a `relay.json` it cannot use means the relay does not start the core. The change asked for was limited to `install_host.py`, so it is left as it is.

### CodeRabbit on `ee8a983`

The review has 6 inline comments (Major 1, Minor 5) and 3 Minor comments in its body only. All 9 were checked against the code. Eight are fixed, each with a test that failed first (for the two test findings, with a change to the code that the old test let through and the new one catches), in its own commit. One is answered, and CodeRabbit withdrew it. Its follow-up on the Major (the last row) is fixed the same way.

| Comment | Fix | Tests |
|---|---|---|
| Major: a rollback could remove another data folder's manifest written to the same browser folder after the kill | A manifest the journal says was new is removed only when it still points at this data folder's wrapper. One that points elsewhere is kept and reported. One that cannot be read stops the recovery before anything changes | `test_a_rollback_leaves_a_manifest_it_did_not_write` (another data folder installed there; it cannot be read) |
| The journal was refused when recovery ran through another path to the same data folder | A target names the wrapper or `relay.json` when its folder is the same real path (the file itself is not resolved); another data folder's wrapper is still refused. The scratch sweep keys folders by real path, so one folder seen by two names is swept once | `test_a_killed_install_is_recovered_through_another_path_to_its_data_folder` (killed through the real path or a link × install/uninstall) |
| A real folder at a manifest's path was set aside, and commit and every later recovery then failed to unlink it | Install refuses the path before it records or moves anything (`IsADirectoryError`, CLI exit 1); the folder is left as it is and the next run goes ahead | `test_a_folder_where_a_manifest_would_go_is_left_alone` |
| Given a folder and a link to it as two `--extra-dir`, a rollback could leave the manifest the install wrote | A path that had no original always gets a removal step, run after the put-backs and skipped only if the file is still gone. Its folder is checked for write access only when something can be removed there | `test_a_rollback_removes_a_file_it_wrote_under_two_names`, `test_a_folder_with_nothing_to_undo_may_be_read_only` |
| The `relay.json` replace test checked the old file only before `_write`, and counted any fsync | It checks inside the `os.replace` that swaps `relay.json` in: the old file is still whole, and the file moved in was fsynced, matched by device and inode | `test_relay_json_is_replaced_in_one_step_and_never_missing` (fails with `relay.json`'s fsync skipped, or with `relay.json` removed before the replace) |
| A file that already had the drawn `.orig` name was recorded as the original; a rollback then put it in place of the real file | The name is drawn again until it is free, before it is recorded; if the rename still fails, the entry is taken out of the record before the error goes up | `test_a_file_that_already_has_the_chosen_original_name_is_not_taken_for_the_original`, `test_a_name_taken_between_choosing_it_and_the_move_is_not_taken_for_the_original` |
| The scratch sweep could remove another data folder's in-flight scratch file in a shared browser folder | A manifest's scratch file is removed only when it holds this install's manifest; one that points elsewhere or is still empty is left; one that cannot be read stops the recovery | `test_scratch_files_in_a_shared_folder_are_removed_only_when_they_are_this_installs` |
| Follow-up on the Major: an install for another data folder could still write the manifest between the recovery's check and its removal, because each holds only its own data folder's lock (uninstall's check and removal had the same gap) | A manifest's folder is locked (an `flock` on the folder) while a manifest there is set aside and written, put back, or checked and removed, by install, rollback, recovery and uninstall. The data folder's lock is always taken first and folder locks are never nested; only the data folder itself is not locked twice (its `bin/` is locked like any other folder) | `test_a_rollback_and_another_data_folders_install_take_turns_at_a_shared_folder` (a browser folder, and the first data folder's `bin/`; the removal check starts the other install; fails with the folder lock removed, and with `bin/` left unlocked) |
| Second follow-up: a rollback after a failed install, and recovery's put-back after a kill, removed whatever manifest was there, including one another data folder's install had written in between, and put the old original over it | A put-back looks under the folder's lock first. A manifest that points at another wrapper stays and the original set aside is removed, since that install had replaced it too. When whose it is cannot be told, recovery stops before anything changes | `test_a_failed_install_does_not_put_back_over_another_data_folders_manifest` (nothing there before; an earlier manifest there), `test_a_recovery_does_not_put_back_over_another_data_folders_manifest`, `test_a_put_back_over_a_file_whose_owner_cannot_be_told_changes_nothing` |
| When `relay.json`'s text did not change (only the extension ID did), a run killed before the replace counted as done | No change in behaviour; the docstring of `_recover` now states the rule. The text is recorded only after every other file is written, so when `relay.json` already holds it the files on disk are the finished install, and finishing it leaves the wrapper, manifests and `relay.json` consistent | — |

## Owner checks in a real Chrome

The agent did not open any real Chrome profile. Please run these on this Mac and tick each one.

Start from an empty data folder. Data folders made by development builds before 0.1.0 are not supported (0.1.0 is the first release and has no migration; see `CHANGELOG.md`), so delete any such folder first:

1. Quit Chrome, every profile (Chrome → Quit Google Chrome). While the extension is connected, the relay starts the core again after it stops.
2. Quit the app. It stops the core it started.
3. If you started a core yourself with `mib run`, stop it too: Ctrl-C in its terminal, or find it with `pgrep -fl 'mib run|memex_in_browser.cli run'` and send it `kill -TERM <pid>`. Run the `pgrep` again and check that no core is listed. A core left running keeps its lock and socket, and two cores could run once the folder is gone.
4. Run `mib paths`. Its `home` line is the data folder, with a `~` in `MIB_HOME` already expanded. Delete that folder: `rm -rf "<home>"`. Without `MIB_HOME` it is `~/Library/Application Support/MemexInBrowser`.

The E2E suite and the core tests always start from a new temporary folder.

1. Build the app (`scripts/build_app.sh`), copy `dist/Memex in Browser.app` to `/Applications` (or `~/Applications`) and open it once.
2. Install the native messaging manifest for Chrome:
   `python -m memex_in_browser.install_host install --browser chrome --extension-id hcdlhofaldajpddckbdlldojoahghofg`
   When the core is not running, the relay opens the app, and the app starts the core. To test without the app, add `--dev-core` (the relay then runs the core from that Python) or start the core yourself with `mib run`.
3. In each of three Chrome profiles: `chrome://extensions` → turn on Developer mode → "Load unpacked" → choose `extension/`.
4. Check that the extension ID is `hcdlhofaldajpddckbdlldojoahghofg` in all three profiles.
5. Run `mib status`. It should list three profiles, all connected (criterion ① and the final part of ⑥). The cat should sit in the bottom-right corner of normal pages.
6. In one profile, open the side panel (press the cat or the toolbar icon) and press "이전 기록 권한 확인". Chrome should ask for permission to read browsing history; press Allow and check the panel shows "허용됨" (criterion ⑦).
7. To undo: remove the extension, then `python -m memex_in_browser.install_host uninstall --browser chrome`, and quit the app.

## Plan deviations and rulings

Each of these was decided while building and is recorded with what it costs if it is wrong.

- **Time zone in tests.** The plan's revisit test assumed the local time zone is UTC; on a Mac in KST it computed "6일 전". Tests pin `TZ=UTC` and a separate test covers KST. The "when" wording keeps the local calendar. Cost if wrong: none.
- **One evidence key function.** `evidence_key(rule, ids)` lives in `rules.py` and both the store and the arbiter use it. Bad fact values (non-ISO date, naive datetime, non-numeric dwell) make the candidate drop as `no_evidence` instead of crashing.
- **Caps can only be lowered.** `max_per_page` must be 1 and `max_per_hour` 0–3; any other value is a soul error, so the soul keeps its previous rules. Cost if wrong: an owner who wants more speech cannot get it in M1.
- **Protocol additions.** The first message must be `hello` (else `hello_required`); bad frames get `bad_frame` and close only that connection; `get_log` echoes `req_id` and includes links; the core sends `cat_state idle` right after `welcome`.
- **Typing.** The extension reports only that the user typed (events a page script makes are ignored), at most every 0.5 s, from every frame; a key inside that gap is reported when the gap ends with its age (`age_ms`). The core treats a profile as typing for 2 s after the last real input in any of its tabs, counted from that age; a report of an input 2 s old or older is ignored. A tab that navigates away or crashes cannot hold speech. Deferred candidates are decided again when typing lapses (checked every 0.1 s) and expire after 60 s.
- **Relay.** Uses raw file descriptors and `os._exit` so a thread blocked on stdin cannot hang shutdown. With no launch command it reports `core_unavailable` at once. Its log has events only, never message content.
- **Relay launch.** The relay opens the app with `--env MIB_HOME=<data folder>` so the app and its core use the relay's data folder. If the app is already running with another folder, `open` only brings it forward and the relay reports `core_unavailable` after 10 s. Install still writes the app launch when the app is not found (it prints a note), because the app may be installed later or registered elsewhere. Cost if wrong: an install without the app gives a relay that waits 10 s and fails until the app is installed.
- **Last valid soul.** The copy is written atomically (0600) after every successful load. At start-up the core tries `soul.md`, then the copy, and shows the `soul.md` error when it does not parse. When `soul.md` is broken and there is no copy, every rule is off until the file is fixed (`test_first_start_with_a_broken_soul_and_no_copy_turns_every_rule_off`). Only when `soul.md` does not exist does the core write the bundled default and use it (`test_first_start_without_a_soul_writes_and_uses_the_bundled_one`).
- **Node test command.** Node 24 treats `node --test extension/tests/` as a module path; the glob form `node --test 'extension/tests/*.test.js'` is used locally and in CI.
- **Manifest.** Adds `action` (needed for the side panel fallback `openPanelOnActionClick`) and lists `lib/bubble.js`, `lib/typing.js`, `lib/cat_state.js` as web-accessible because content scripts cannot use static `import`. Cost: a page can probe those three files to detect the extension. A second content script, `content/input.js`, runs in every frame and only reports input; the cat stays in the top frame.
- **Cat states.** The state machine keeps the connection state under a bubble or dot, so the cat returns to the right state when the bubble closes. A dot that arrives while a bubble is showing waits; when the bubble closes (it times out, or Escape on the focused cat) the dot shows, and pressing the cat opens it and records `shown_at` (`test_dot_arriving_during_a_bubble_waits_and_opens_later`). If several dots wait, or a dot arrives while one is drawn, they are all kept: one dot stands for all of them, opening it shows the latest text, records `shown_at` for every one of them, and opens the side panel. A dot is kept until it is pressed: a new bubble covers it, and it shows again when that bubble closes (`test_a_dot_stays_through_a_new_bubble_until_it_is_pressed`). The side panel of the window where a dot was pressed lists that dot's rows first (each window keeps its own, `test_each_window_s_panel_lists_only_the_dot_pressed_in_that_window`), marked "누른 점", besides the 50 most recent rows, however many rows came after them (`test_the_panel_opened_from_a_dot_lists_its_rows_first`).
- **Native messaging location for E2E.** With `--user-data-dir`, Chrome for Testing reads only `<user-data-dir>/NativeMessagingHosts`; installing into the `~/Library` browser folders alone connected 0 profiles. E2E installs into the user-data folders only by default (`MIB_E2E_NM=user-data`), so it never writes into `~/Library`. The opt-in `browser` and `both` modes write into the Chromium and Chrome for Testing folders under `~/Library`; they stop before writing if a `dev.memexinbrowser.relay.json` is already there, and remove only what they wrote.
- **Isolated Python.** The bundled Python saw the builder's user site-packages. Python now runs with `-I` everywhere (build, app launch, relay wrapper) and `-B`, so the signed bundle never changes.
- **Signing identity.** This keychain holds two `Apple Development` identities, which makes `codesign -s "Apple Development"` ambiguous; the build script resolves the first valid one to its SHA-1 (`SIGN_IDENTITY` overrides).
- **App restarts its core** when a status request fails and its own core process is not running (covers a core crash and the other app instance quitting).
- **CHANGELOG.** This branch adds `CHANGELOG.md` with the 0.1.0 entry (the note that data folders from earlier development builds are not supported). The docs PR adds the same file with its own `Unreleased` section; merging the two is a text merge of the header and that section. Cost if wrong: one merge conflict to resolve by hand.
- **Rename.** The product was renamed to Memex in Browser during M1. The cat's state message and click event were renamed with it and are now `cat_state` and `cat_click`; the code calls the character a cat. The protocol was unreleased; fields and framing did not change.
- **No-network check.** `test_no_network.py` scans the core's imports for network modules as M1 evidence for "no outgoing connections"; a runtime measurement belongs to M2a.

## Known limitations

- The service worker's reconnect timers do not survive Chrome stopping the service worker. Reconnection then happens on the next tab event (opening or switching a tab), not on a timer.
- The cat drawing is a placeholder until the owner picks one of the sketches in `design/cat-sketches/`.
- Intel Macs are not supported by the app build (the bundled Python is aarch64).
- Install picks a free random name (48 bits) for a file's original and then renames the file to it. Two gaps remain:
  - A file created under that exact name between the check and the rename would be replaced by the rename.
  - After a kill between recording the name and the rename, a file later created under that name would be taken for the original.

  Either needs some process to create a file with exactly that hidden name (`.<name>.<12 hex>.orig`, drawn at random) in that moment, or, for the second, before the next run's recovery. Closing the first gap would take an exclusive hard link, which does not keep a symlink as a symlink and is not available on every file system.
