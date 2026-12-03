# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow the [versioning plan](docs/VERSIONING.md).

## Unreleased

## [0.1.0] - not released yet

M1 "Soul": the cat, the core on this Mac and the speech rules in `soul.md`. The exit-criteria evidence is in [docs/M1_ACCEPTANCE.md](docs/M1_ACCEPTANCE.md).

### Not supported

- **Data folders made by development builds before 0.1.0 are not supported.** 0.1.0 is the first release, so it has no migration from earlier builds (their speech log, for example, keys duplicates differently). Delete such a folder and start empty. Quit the Memex in Browser app first, then:

  ```sh
  rm -rf ~/Library/Application\ Support/MemexInBrowser
  ```

  If you set `MIB_HOME`, delete that folder instead: `rm -rf "$MIB_HOME"`.
