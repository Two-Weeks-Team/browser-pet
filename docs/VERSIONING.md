# Versioning and release plan

## Version numbers

The project follows [Semantic Versioning 2.0.0](https://semver.org/). Until 1.0.0 the public interfaces (data format, `soul.md` format, the extension–core protocol, MCP tools) may change between minor versions; every such change is listed in the changelog with its migration.

| Change | Version step | Example |
|---|---|---|
| A stage from the [roadmap](ROADMAP.md) passes all exit criteria | minor | M1 → 0.1.0, M2a → 0.2.0 |
| A bug fix on a released version | patch | 0.1.0 → 0.1.1 |
| Notarised app, Web Store listing, committed data format | major | 1.0.0 |

| Stage | Version |
|---|---|
| M1 Soul | 0.1.0 |
| M2a Memory: capture and search | 0.2.0 |
| M2b Memory: wiki, feed record, dashboard | 0.3.0 |
| M2c First installable release | 0.4.0 |
| M3 Harness | 0.5.0 |
| M4 Voice | 0.6.0 |
| M5a Shared project memory | 0.7.0 |
| M5b Family memory | 0.8.0 |

Release candidates, when needed, are tagged `vX.Y.Z-rc.N`. Chrome's manifest `version` accepts only dot-separated integers, so a release candidate keeps `version` at `X.Y.Z` and puts the full string in `version_name`.

## One version everywhere

The same version string is written in:

- each native package’s `Cargo.toml` (`package.version`)
- `extension/manifest.json` (`version`, and `version_name` for release candidates)
- the Mac app's `Info.plist` (`CFBundleShortVersionString`)
- `CHANGELOG.md` (the release heading)

A check in CI fails when these disagree. The check is added with the first code in M1.

## Formats with their own version

These change independently of the app version and are checked at runtime:

| Format | Where the version lives | Rule |
|---|---|---|
| Extension–core protocol | `protocol` field in the extension's `hello` message | The core refuses a different major protocol with a visible message instead of misreading data |
| `soul.md` | `format` key in the front matter | The core keeps the last valid soul and reports an error for an unknown format |
| SQLite database | `PRAGMA user_version` | Forward-only migrations run on start. An encrypted temporary recovery copy is removed after the upgraded database passes its integrity check |
| Memory embeddings | embedding model revision and vector dimension associated with the SQLCipher schema | A model change invalidates saved vectors and indexes the source records again |

## Branches and pull requests

- `main` always holds the latest passing state. Nobody commits to `main` directly.
- **One pull request per stage.** A stage is developed on `milestone/<stage>` (for example `milestone/m1-soul`) and merged as a single pull request assigned to its GitHub milestone. Record each criterion, evidence and pending check in the pull request. Complete acceptance against the commit to be merged.
- **Bug fixes are separate.** A fix goes on `fix/<short-name>` as its own small pull request with a regression test, and ships as a patch release.
- Documentation-only changes that are not part of a stage (like the vision and roadmap) go on `docs/<short-name>`.
- Pull requests are merged with a merge commit. Squash merges are not used, so the commit history inside a stage is kept.
- Commits inside a stage are small and each one leaves the tests passing.

## Releasing

1. The stage pull request is reviewed and merged into `main`.
2. CI on `main` passes for the merge commit.
3. The merge commit is tagged with an annotated tag `vX.Y.Z`.
4. A GitHub release is created from the tag. Its notes are the changelog section for that version, plus the exit-criteria evidence summary.
5. The GitHub milestone is closed.

A patch release follows steps 1–4 with a `fix/` pull request. Close its milestone only if it has a dedicated patch-release milestone. Stage milestones close when their own exit criteria and release steps are complete.

## Changelog

`CHANGELOG.md` follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Work in progress is listed under `Unreleased` and moved under the version heading at release.
