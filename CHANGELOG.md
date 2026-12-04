# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow the [versioning plan](docs/VERSIONING.md).

## Unreleased

### Added

- Vision, roadmap with stage exit criteria, and versioning plan.
- First stored project decision, project status and the planned shared project and family memory stages.

## [0.1.0] - not released yet

M1 "Soul": the cat, the core on this Mac and the speech rules in `soul.md`. The exit-criteria evidence is in [docs/M1_ACCEPTANCE.md](docs/M1_ACCEPTANCE.md).

### Not supported

- **Data folders made by development builds before 0.1.0 are not supported.** 0.1.0 is the first release, so it has no migration from earlier builds (their speech log, for example, keys duplicates differently). Delete such a folder and start empty. Quit Chrome first, every profile: while the extension is connected, the relay starts the core again after it stops. Then quit the Memex in Browser app, and stop any core you started yourself with `mib run` (`pgrep -fl 'mib run|memex_in_browser.cli run'` lists them; stop each with `kill -TERM <pid>` and check the list is empty). Then delete the folder that `mib paths` prints as `home` (a `~` in `MIB_HOME` is already expanded there). Without `MIB_HOME` it is:

  ```sh
  rm -rf ~/Library/Application\ Support/MemexInBrowser
  ```
