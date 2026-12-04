# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow the [versioning plan](docs/VERSIONING.md).

## Unreleased

### Added

- Vision, roadmap with stage exit criteria, and versioning plan.
- First stored project decision, project status and the planned shared project and family memory stages.

## [0.1.0] - not released yet

M1 "Soul": the cat, the core on this Mac and the speech rules in `soul.md`. The exit-criteria evidence is in [docs/M1_ACCEPTANCE.md](docs/M1_ACCEPTANCE.md).

### Not supported

- **Data folders made by development builds before 0.1.0 are not supported.** 0.1.0 is the first release, so it has no migration from earlier builds (their speech log, for example, keys duplicates differently). Preserve any existing data folder and leave it available for recovery. If it came from an earlier development build, quit Chrome and the Memex app and stop any core started manually. Move the older folder to a backup location before opening the new app. `mib paths` reports the app's data folder. The default is `~/Library/Application Support/MemexInBrowser`.
