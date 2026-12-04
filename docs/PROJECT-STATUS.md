# Project status and next work

Reviewed on 2026-12-04. The [first stored decision](decisions/0001-store-project-memory.md) records the project's direction, evidence and next step. The [independent review](reviews/2026-12-04-vision-roadmap.md) preserves Claude's complete findings and review limits.

## Open work

| Item | State and scope | Next evidence |
|---|---|---|
| [PR #1](https://github.com/Two-Weeks-Team/memex-in-browser/pull/1) | Open. Vision, roadmap, versioning and the project decision record. The branch includes the independent review and the decision it prompted. | Reconcile its README and changelog with PR #2 when integrating the branches. |
| [PR #2](https://github.com/Two-Weeks-Team/memex-in-browser/pull/2) | Open. M1 Soul. The [preflight at `3ce0d1e`](https://github.com/Two-Weeks-Team/memex-in-browser/pull/2#issuecomment-7400890799) reports 22 passing Chrome for Testing E2E cases and a locally signed app. A separate Google Chrome run used three disposable user-data directories, a path-specific native host install and an explicit app path. It observed three simultaneous profile connections, one extension ID and the granted history permission in the side panel. | Confirm the default native host launches the app and request the owner's connection and optional history confirmation in usual Chrome on the final candidate. Three-profile evidence comes from the isolated run. |
| [Issue #3](https://github.com/Two-Weeks-Team/memex-in-browser/issues/3) | Open under M2a. Simplification of native host installation and recovery. | Keep install, interrupted recovery and ownership checks passing before changing the existing implementation. |

Complete M1 acceptance before relying on its release. The proposed M5a and M5b versions remain in the roadmap. Their GitHub milestones can be registered when those stages are scheduled.

## First memory recovery

On 2026-12-04, a fresh Codex session read `d9ea845bec7cf91846e70ab4d6f7999d00954100:docs/decisions/0001-store-project-memory.md` with `git show`. It recovered the decision, rationale, origin and next step from that record. The recovered next step was M1 acceptance against the current PR #2 head. This verifies recovery from the repository. M5a covers import and retrieval through the product.

## Review decisions

| Finding | Response and remaining evidence |
|---|---|
| I1 | Local MCP reads use scoped access and logs. External AI payloads and member transfers require preview and approval. Verify both permitted and denied paths in M3. |
| I2 | Stored the real project decision with its rationale, source and next step in decision 0001. M5a imports it into Memex and tests cross-session retrieval. |
| I3 | M5a uses an isolated directory, two fresh AI clients, expected facts, source and ID, repeated runs and exposure-log checks. Run this after shared project storage is implemented. |
| I4 | M5a requires a stable reference, approved excerpt and hash, with an unavailable-source state. Confirm retrieval after the original source is moved. |
| I5 | M5a specifies a minimal deletion marker and removal of content and derivatives. M5b verifies withdrawal and stale-client behaviour. |
| I6 | M5b defines roles, attribution, contribution approval, consent and device/client revocation. The membership and device registration implementation goes in the sharing design. |
| I7 | Local app limits apply to personal memory. The sharing design must cover key management, operator visibility and offline devices. Revocation applies to future Memex access and managed copies. |
| I8 | M5b verifies sharing a selected excerpt and URL without private profile or browsing metadata. |
| I9 | Both READMEs describe personal storage, optional sharing and the Memex family. The vision names groups and their AI collaborators. |
| m1 | M5a's technical dependencies are M2a and M3. The existing release order is retained, and writing project memory starts now. |
| m2 | The roadmap identifies acceptance evidence with the commit to be merged. The versioning document orders release after CI on the merge commit. |
| m3 | M1 distinguishes local E2E and signing from CI, five suite profiles from the three-profile acceptance check, and the partial permission result. The log gate matches the acceptance record. |
| m4 | M0 records the completed text and index baselines and the pending image target. |
| m5 | Added execution notes for M4, M5a and M5b, a two-Mac fixture, and a sharing security review at 1.0. Full private multi-Mac sync stays a separate design. |
| m6 | Both PRs remain open. Plan to reconcile the README and changelog and refresh the M1 state when there is merge evidence. |
| m7 | GitHub has milestones through M4. M5a and M5b remain planned in the roadmap and version table. |
