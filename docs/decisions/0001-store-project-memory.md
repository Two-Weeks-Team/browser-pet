# 0001 Store project memory from the first decision

Accepted on 2026-12-04. The project owner set the direction, Codex recorded it, and Claude independently reviewed the supporting vision and roadmap.

## Decision

Memex starts by storing personal browsing memory on the Mac. It grows into a shared memory for the people and AI agents building Memex together. Start storing the project's own decisions now. Each record keeps what we decided, why, its sources and what happens next. Revisions link to the earlier decision.

## Why

The project's direction needs to survive the original conversation. People and AI should be able to find a decision in a new session, see whose contribution it was and continue with its source and rationale. Durable storage makes that possible. Personal browsing stays local by default. A person reviews what they choose to share.

## Next step

Recover this record from a fresh session, confirm the decision and its source, and then finish M1's actual Chrome acceptance checks in the roadmap. M5a uses this record to test import into Memex and retrieval across AI clients.

## Sources

- Project direction and approval were stated by the project owner in the Memex planning discussion on 2026-12-04. This note stores the approved project decision in the repository.
- [Vision and the Memex family](../VISION.md#one-memory-for-the-memex-family)
- [Independent review](../reviews/2026-12-04-vision-roadmap.md)
- [M1 implementation and acceptance record](https://github.com/Two-Weeks-Team/memex-in-browser/pull/2)
