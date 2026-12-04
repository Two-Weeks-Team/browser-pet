"""Install or remove the native messaging host manifest and the relay wrapper.

When the core is not running, the relay starts it by opening the Mac app (bundle ID
dev.memexinbrowser.app), and the app starts the core. `--dev-core` makes the relay run the core from
this Python environment instead, for development without the app.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import json
import os
import plistlib
import re
import secrets
import shlex
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path

HOST_NAME = "dev.memexinbrowser.relay"
BROWSER_DIRS = {
    "chrome": "~/Library/Application Support/Google/Chrome/NativeMessagingHosts",
    "chromium": "~/Library/Application Support/Chromium/NativeMessagingHosts",
    "chrome-for-testing": "~/Library/Application Support/Google/Chrome for Testing/NativeMessagingHosts",
}
_ID = re.compile(r"[a-p]{32}")
APP_BUNDLE_ID = "dev.memexinbrowser.app"
APP_DIRS = ("/Applications", "~/Applications")


def app_launch(h: Path) -> list[str]:
    """Open the Mac app in the background with the same data folder; the app starts the core."""
    return ["/usr/bin/open", "-g", "-b", APP_BUNDLE_ID, "--env", f"MIB_HOME={Path(h).absolute()}"]


def dev_core_launch(python: Path) -> list[str]:
    return [str(python), "-I", "-m", "memex_in_browser.cli", "run"]


def find_app(dirs: Sequence[str | Path]) -> Path | None:
    """The first *.app directly in one of dirs whose bundle ID is APP_BUNDLE_ID."""
    for d in dirs:
        d = Path(os.path.expanduser(str(d)))
        try:
            apps = sorted(d.glob("*.app"))
        except OSError:
            continue
        for app in apps:
            try:
                info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
            except Exception:  # unreadable or malformed plist (plistlib can raise ExpatError): not ours
                continue
            if isinstance(info, dict) and info.get("CFBundleIdentifier") == APP_BUNDLE_ID:
                return app
    return None


def _wrapper(h: Path) -> Path:
    return Path(h) / "bin" / "mib-relay"


def _manifest_dirs(browsers: Sequence[str], extra_dirs: Sequence[Path]) -> list[Path]:
    # Absolute, so relay.json records paths that still mean the same files from another folder.
    dirs = [Path(os.path.expanduser(BROWSER_DIRS[b])) for b in browsers]
    return [d.absolute() for d in dirs + [Path(os.path.expanduser(str(d))) for d in extra_dirs]]


def _write(path: Path, text: str, mode: int) -> None:
    # A scratch file of its own in the same folder: a file that happens to have a fixed scratch name is
    # never written over. It is on disk before it replaces the file, so the path always holds either the
    # old contents or the new ones.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


SHARED_WAIT = 10.0  # seconds to wait for a manifest folder's lock before giving up


@contextlib.contextmanager
def _holding(h: Path, wait: float | None = None):
    """Hold the folder itself (an flock on the folder): the data folder while install or uninstall changes
    its files, so a second run waits instead of setting aside, or putting back over, the files the first one
    writes. With wait, gives up after that many seconds (TimeoutError naming the folder)."""
    fd = os.open(h, os.O_RDONLY)
    try:
        if wait is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            give_up = time.monotonic() + wait
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= give_up:
                        raise TimeoutError(errno.ETIMEDOUT, f"another install held this folder for {wait:g} s "
                                           "(it may be waiting for this install's own data folder); stopped "
                                           "before changing anything in it", str(h)) from None
                    time.sleep(0.05)
        yield
    finally:
        os.close(fd)  # closing releases the lock


def _sharing(path: Path, h: Path):
    """The lock on a manifest's folder, held while a manifest there is set aside, written, put back, or
    checked and removed. Browser folders are shared with installs for other data folders, which hold their
    own data folder's lock, not this one's; without this, one could write the manifest between another's
    check and its removal. None for a file in the data folder (its own lock covers it; locking it again
    would wait on ourselves) or in a folder that is not there. An install holds one at a time; a recovery
    takes every one it needs, in one order, before it changes anything (_recover). Any other folder is
    locked, the data folder's bin/ included: another data folder's install can be pointed at it too.
    Waited for SHARED_WAIT seconds at most: the folder can be another data folder whose install holds it for
    its whole run, and that install can be waiting for this one's data folder. The waits are always for a
    manifest folder with a data folder held, so a bounded wait is enough for neither to wait for ever."""
    folder = _shared_folder(path, h)
    return contextlib.nullcontext() if folder is None else _holding(folder, SHARED_WAIT)


def _shared_folder(path: Path, h: Path) -> Path | None:
    """The folder _sharing locks for path, or None when it locks none."""
    folder = path.parent
    if path.name != f"{HOST_NAME}.json" or not os.path.isdir(folder) \
            or os.path.realpath(folder) == os.path.realpath(h):
        return None
    return folder


JOURNAL = "install.journal"  # in the data folder while an install has files set aside or written


class UnexpectedFile(OSError):
    """relay.json or install.journal is there but not in the shape this module writes. Nothing is changed:
    the only states taken as normal are "no such file" and "a file that matches the schema"."""

    def __init__(self, path: Path, why: str) -> None:
        super().__init__(f"{path} is not as expected ({why}); nothing was changed")


class RestoreError(OSError):
    """A failed install could not put every file back; the message names each one and where its original is."""


def _replaced_by_another(path: Path, h: Path) -> bool | OSError:
    """Whether the manifest at path is now another data folder's: a manifest that points at a wrapper that
    is not this one. An OSError when that cannot be told: it cannot be read, or is not a manifest."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        return e
    except ValueError as e:
        return OSError(f"{path} is not a manifest ({e})")
    if not isinstance(data, dict) or not isinstance(data.get("path"), str):
        return OSError(f"{path} is not a manifest (no path to a host)")
    return os.path.realpath(data["path"]) != os.path.realpath(_wrapper(h))


def _put_back_unless_replaced(path: Path, aside: Path | None, h: Path) -> bool:
    """Put the original back over what this install wrote, under the folder's lock. When an install for
    another data folder has written the manifest since (the folder was free between this install's steps),
    that one stays and the original goes, as that install had replaced it too: the files are as if this
    install had not run. Returns whether the original was put back; raises when whose it is cannot be told.
    """
    with _sharing(path, h):
        if path.name == f"{HOST_NAME}.json" and os.path.lexists(path):
            replaced = _replaced_by_another(path, h)
            if isinstance(replaced, OSError):
                raise replaced
            if replaced:
                if aside is not None:
                    os.unlink(aside)
                return False
        _Undo._put_back(path, aside)
        return True


def _names(path: str, expected: Path) -> bool:
    """Whether path names expected: the same name in the same folder, the folders compared as real paths
    (the data folder reached through a link is the same folder). The file itself is not resolved."""
    return os.path.basename(path) == expected.name \
        and os.path.realpath(os.path.dirname(path)) == os.path.realpath(expected.parent)


def _entry_problem(h: Path, target: object, aside: object) -> str | None:
    """Why [target, aside] is not a journal entry this install could have made, or None when it is. The
    target is an absolute path to this data folder's wrapper or relay.json, or to a manifest (by its
    name); the original is set aside in the same folder, under the name _Undo.write gives it."""
    if not isinstance(target, str) or not os.path.isabs(target):
        return f"{target!r} is not an absolute path"
    name = os.path.basename(target)
    if not (_names(target, _wrapper(h)) or _names(target, Path(h) / "relay.json")) and name != f"{HOST_NAME}.json":
        return f"{target} is not a file this install writes"
    if aside is None:
        return None
    if not isinstance(aside, str) or os.path.dirname(aside) != os.path.dirname(target) \
            or not re.fullmatch(rf"\.{re.escape(name)}\.[0-9a-f]{{12}}\.orig", os.path.basename(aside)):
        return f"{aside!r} is not where this install sets aside the original of {target}"
    return None


def _journal_entries(journal: Path, data: object) -> tuple[list[tuple[Path, Path | None]], str | None]:
    """The entries and the relay.json text of a journal in exactly the shape _Undo writes; anything else
    raises UnexpectedFile."""
    def bad(why: str) -> UnexpectedFile:
        return UnexpectedFile(journal, f"the record of an interrupted install: {why}")

    if not isinstance(data, dict) or set(data) != {"files", "relay"}:
        raise bad('not an object with exactly "files" and "relay"')
    if data["relay"] is not None:
        if not isinstance(data["relay"], str):
            raise bad("relay is not text")
        why = _parse_config(data["relay"])  # held to the same shape as relay.json itself
        if isinstance(why, str):
            raise bad(f"relay is not a relay.json this install writes ({why})")
    if not isinstance(data["files"], list) or not all(isinstance(e, list) and len(e) == 2 for e in data["files"]):
        raise bad("files is not a list of [path, original] pairs")
    for target, aside in data["files"]:
        why = _entry_problem(journal.parent, target, aside)
        if why is not None:
            raise bad(why)
    return [(Path(t), None if a is None else Path(a)) for t, a in data["files"]], data["relay"]


class _Undo:
    """Moves each manifest and the wrapper aside (renamed in its own folder) before this run writes it, so a
    failed install can rename the original itself back: a symlink stays a symlink, and mode and extended
    attributes stay. relay.json is not one of them; it is only ever replaced in one step.

    Every file is recorded in the data folder's journal before it is moved aside or written, and the
    journal is removed once the install is committed or put back. A run that is killed leaves the journal,
    and the next install or uninstall puts the files back first (_recover)."""

    def __init__(self, journal: Path) -> None:
        self._journal = journal
        self._aside: dict[Path, Path | None] = {}  # file -> its original set aside, None when it was new
        self._relay: str | None = None  # the relay.json about to be written, once it is known
        self.stuck = False  # a file whose write failed is not back yet; restore() tries it again

    def _record(self) -> None:
        files = [[str(p), None if a is None else str(a)] for p, a in self._aside.items()]
        data = {"files": files, "relay": self._relay}
        _journal_entries(self._journal, data)  # the next run must be able to read back what is recorded
        _write(self._journal, json.dumps(data) + "\n", 0o600)

    def write(self, path: Path, text: str, mode: int) -> None:
        with _sharing(path, self._journal.parent):
            self._write_held(path, text, mode)

    def _write_held(self, path: Path, text: str, mode: int) -> None:
        first = path not in self._aside
        if first:
            if path.is_dir() and not path.is_symlink():  # a folder could be set aside but never removed after
                raise IsADirectoryError(errno.EISDIR, "a folder is where the file would go; it is left as it is",
                                        str(path))
            aside = self._free_name(path) if os.path.lexists(path) else None
            why = _entry_problem(self._journal.parent, str(path), None if aside is None else str(aside))
            if why is not None:  # before it is kept: a failed install puts back (removes) what it kept
                raise UnexpectedFile(self._journal, f"not recorded: {why}")
            self._aside[path] = aside
            self._record()  # before anything is moved or written
            if aside is not None:
                try:
                    self._move_aside(path, aside)
                except OSError:
                    # Nothing was moved: whatever has that name now is not this file's original.
                    del self._aside[path]
                    self._record()
                    raise
        try:
            _write(path, text, mode)
        except OSError:
            if first:  # put this one back now, so a partial install that keeps going does not lose it
                try:
                    self._put_back(path, self._aside[path])
                except OSError:
                    self.stuck = True  # kept in _aside: the final restore tries again and reports it then
                else:
                    del self._aside[path]
            raise

    @staticmethod
    def _free_name(path: Path) -> Path:
        """A name in path's folder for its original that no file has yet."""
        while os.path.lexists(aside := path.parent / f".{path.name}.{secrets.token_hex(6)}.orig"):
            pass
        return aside

    @staticmethod
    def _move_aside(path: Path, aside: Path) -> None:
        if os.path.lexists(aside):
            raise FileExistsError(17, "a file already has the name chosen for the original", str(aside))
        os.rename(path, aside)

    @staticmethod
    def _put_back(path: Path, aside: Path | None) -> None:
        path.unlink(missing_ok=True)  # what this run wrote
        if aside is not None:
            os.rename(aside, path)

    def _problem(self, path: Path, error: OSError) -> str:
        aside = self._aside.get(path)
        kept = f"; the original is kept at {aside}" if aside is not None else ""
        return f"could not put back {path} ({error}){kept}"

    def committing(self, relay_text: str) -> None:
        """Record the relay.json about to be written: once it is there, the install is done."""
        self._relay = relay_text
        self._record()

    def restore(self) -> list[str]:
        """Put every file back, newest first; returns what could not be put back. The journal stays when
        something could not be, so the next run tries again."""
        problems = []
        for path, aside in reversed(list(self._aside.items())):
            if aside is not None and not os.path.lexists(aside):
                continue  # never moved aside (the move itself failed): the original is where it was
            try:
                _put_back_unless_replaced(path, aside, self._journal.parent)
            except OSError as e:
                problems.append(self._problem(path, e))
        if problems:
            return problems + [f"the record is kept at {self._journal}"]
        self._aside.clear()
        self._journal.unlink(missing_ok=True)
        return problems

    def commit(self) -> None:
        for aside in self._aside.values():
            if aside is not None:
                aside.unlink(missing_ok=True)
        self._aside.clear()
        self._journal.unlink(missing_ok=True)


def _written_here(path: Path, h: Path) -> bool | OSError:
    """Whether a file the journal says this data folder's install wrote new, or a scratch file next to
    it, is still this install's. A manifest, or a manifest's scratch file, can since have been written by
    an install for another data folder (the browser folders are shared): it is this install's only when it
    points at this wrapper. The wrapper is in the data folder, which only this data folder's installs
    write."""
    if path.name != f"{HOST_NAME}.json" and not path.name.startswith(f".{HOST_NAME}.json."):
        return True
    return _uses_wrapper(path, _wrapper(h))


def _scratch(folder: Path, name: str) -> list[Path]:
    """The scratch files _write leaves in folder for name when it is killed before its os.replace:
    ".<name>.<8 characters from mkstemp>.tmp", and no other name."""
    if not os.path.isdir(folder):
        return []
    pattern = re.compile(rf"\.{re.escape(name)}\.[a-z0-9_]{{8}}\.tmp")
    return [folder / n for n in sorted(os.listdir(folder)) if pattern.fullmatch(n) and not (folder / n).is_dir()]


def _recover(h: Path, report: Callable[[str], None] | None, relay_now: str | None) -> None:
    """Finish what a killed install left: put its files back, or, when relay.json already holds what it
    was about to write (relay_now, the text there now, is the text it recorded), remove the originals it
    set aside; and remove the scratch files it left, in the data folder and in the folders it recorded.

    The test is relay.json's text, not whether the replace happened: the text is recorded only after every
    other file is written, so when relay.json already holds it (written by the killed run, or the same as
    before when nothing it records changed), the files on disk are the finished install either way.

    A journal that is there but cannot be read, or is not in the shape _Undo writes, raises UnexpectedFile
    and is kept."""
    journal = h / JOURNAL
    kept = os.path.lexists(journal)
    files, relay_text = [], None
    if kept:
        try:
            data = json.loads(journal.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise UnexpectedFile(journal, f"the record of an interrupted install could not be read: {e}") from e
        files, relay_text = _journal_entries(journal, data)
    say = report or (lambda _: None)
    done = relay_text is not None and relay_now == relay_text
    record = f"; the record is kept at {journal}" if kept else ""
    # The lock on every manifest folder a removal or put-back needs is taken first, in one order (by real
    # path), and held until the end: a lock that cannot be taken in time stops the recovery before anything
    # is checked or changed, instead of leaving it part done.
    shared = {}
    if not done:
        for path, _ in files:
            if (folder := _shared_folder(path, h)) is not None:
                shared.setdefault(os.path.realpath(folder), folder)
    with contextlib.ExitStack() as holding:
        for real in sorted(shared):
            try:
                holding.enter_context(_holding(shared[real], SHARED_WAIT))
            except OSError as e:
                raise RestoreError(f"could not take the lock on {shared[real]} ({e}); nothing was changed"
                                   f"{record}") from e
        # Every step is planned and checked before the first one is taken: a recovery that could only do part of
        # its work changes nothing.
        steps, blocked = [], []
        places = [(h, JOURNAL), (h, "relay.json"), (_wrapper(h).parent, _wrapper(h).name),
                  *((p.parent, p.name) for p, _ in files)]
        for (_, name), folder in {(os.path.realpath(f), n): f for f, n in reversed(places)}.items():
            for p in _scratch(folder, name):  # one folder by two names is swept once
                # A browser folder is shared with other data folders' installs, which hold their own locks, not
                # this one: a manifest's scratch file there is removed only when it holds this install's manifest.
                # One being written right now, or one still empty, is left alone.
                owner = _written_here(p, h) if name == f"{HOST_NAME}.json" else True
                if isinstance(owner, OSError):
                    blocked.append(f"could not read {p} to tell whether the interrupted install left it ({owner})")
                elif owner:
                    steps.append((p, None, "scratch"))
        planned_files: dict[tuple[str, str], Path | None] = {}
        for path, aside in reversed(files):
            if done:
                if aside is not None and os.path.lexists(aside):
                    steps.append((path, aside, "drop"))
                continue
            # Two names for the same folder can appear in a journal. Use the result of
            # the earlier undo step when deciding what the later step will see.
            key = os.path.realpath(path.parent), path.name
            current = planned_files[key] if key in planned_files else (path if os.path.lexists(path) else None)
            if aside is None:
                if current is None:
                    continue
                owner = _written_here(current, h)
                if isinstance(owner, OSError):
                    blocked.append(f"could not read {path} to tell whether the interrupted install wrote it ({owner})")
                elif owner:
                    steps.append((path, None, "remove"))
                    planned_files[key] = None
                else:
                    steps.append((path, None, "keep"))
            elif os.path.lexists(aside):
                replaced = _replaced_by_another(current, h) if current and path.name == f"{HOST_NAME}.json" else False
                if isinstance(replaced, OSError):
                    blocked.append(f"could not tell whether {path} is still what the interrupted install wrote ({replaced})")
                elif replaced:
                    steps.append((path, aside, "keep"))
                else:
                    steps.append((path, aside, "put back"))
                    planned_files[key] = aside
            elif current is None:
                blocked.append(f"the original of {path} is gone: it is neither there nor at {aside}")
        for path, aside, step in steps:
            if step == "keep" and aside is None:
                continue
            if not os.access(path.parent, os.W_OK | os.X_OK):
                blocked.append(f"{path.parent}, the folder of {path}, cannot be changed")
        if blocked:
            raise RestoreError("; ".join(dict.fromkeys(blocked)) + f"; nothing was changed{record}")
        problems = []
        failed_files: set[tuple[str, str]] = set()
        for path, aside, step in steps:
            key = os.path.realpath(path.parent), path.name
            if key in failed_files:
                continue
            try:
                if step == "scratch":
                    os.unlink(path)
                    say(f"removed {path}, a scratch file an interrupted install left")
                elif step == "drop":
                    os.unlink(aside)
                    say(f"finished an interrupted install: removed {aside}, the original of {path}")
                elif step == "remove":
                    os.unlink(path)
                    say(f"rolled back an interrupted install: removed {path}, which it had written")
                elif step == "put back":
                    _Undo._put_back(path, aside)
                    say(f"rolled back an interrupted install: put back {path}")
                elif aside is None:
                    say(f"rolled back an interrupted install: kept {path}: it does not point at {_wrapper(h)}, "
                        "so another install has written it since")
                else:
                    os.unlink(aside)
                    say(f"rolled back an interrupted install: kept {path}, which an install for another data "
                        f"folder has written since, and removed the original it replaced ({aside})")
            except OSError as e:
                failed_files.add(key)
                if step == "put back":
                    problems.append(f"could not put back {path} ({e}); the original is kept at {aside}")
                else:
                    problems.append(f"could not remove {aside if step == 'drop' else path} ({e})")
        if problems:
            raise RestoreError("; ".join(problems) + record)
        if kept:
            journal.unlink()


def install_host(
    *,
    extension_id: str,
    h: Path,
    python: Path,
    browsers: Sequence[str] = ("chrome",),
    extra_dirs: Sequence[Path] = (),
    launch: Sequence[str] | None = None,
    on_recovered: Callable[[str], None] | None = None,
) -> list[Path]:
    """launch is what the relay runs when the core is down: None opens the Mac app, () runs nothing.

    An install that was killed part way is first finished or put back from its journal; each step is
    passed to on_recovered.

    When no manifest can be written, or relay.json cannot be, every file this run wrote is put back as it
    was (new manifests removed) and the error is raised. When some manifests are written and a later
    folder fails, those are kept and recorded in relay.json, and the error is raised. A relay.json that is
    there but not of the expected shape (see _read_config) fails the install with UnexpectedFile before
    anything is changed: its record of the manifests that use the wrapper would be lost."""
    if not _ID.fullmatch(extension_id):
        raise ValueError(f"not a Chrome extension id: {extension_id!r}")
    for b in browsers:
        if b not in BROWSER_DIRS:
            raise ValueError(f"unknown browser {b!r}; known: {', '.join(BROWSER_DIRS)}")
    if launch is not None and (not isinstance(launch, (list, tuple)) or not all(isinstance(a, str) for a in launch)):
        raise ValueError(f"launch is not a list of text: {launch!r}")  # _read_config would refuse it next time
    h = Path(h).absolute()
    h.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _holding(h):  # one install or uninstall of a data folder at a time
        config = _read_config(h)  # before anything is changed, recovery included
        _recover(h, on_recovered, config[0] if config is not None else None)
        recorded = config[1]["manifests"] if config is not None else []
        wrapper = _wrapper(h)
        wrapper.parent.mkdir(mode=0o700, exist_ok=True)
        if launch is None:
            launch = app_launch(h)
        manifest = {
            "name": HOST_NAME,
            "description": "Memex in Browser relay to the core on this Mac",
            "path": str(wrapper),
            "type": "stdio",
            "allowed_origins": [f"chrome-extension://{extension_id}/"],
        }
        undo = _Undo(h / JOURNAL)
        written: list[Path] = []
        failed: OSError | None = None
        try:
            undo.write(
                wrapper,
                "#!/bin/sh\n"
                f"export MIB_HOME={shlex.quote(str(h))}\n"
                f'exec {shlex.quote(str(Path(python).absolute()))} -I -m memex_in_browser.relay "$@"\n',
                0o755,
            )
            try:
                for d in _manifest_dirs(browsers, extra_dirs):
                    d.mkdir(parents=True, exist_ok=True)
                    target = d / f"{HOST_NAME}.json"
                    undo.write(target, json.dumps(manifest, indent=2) + "\n", 0o644)
                    written.append(target)
            except OSError as e:
                if not written or undo.stuck:
                    raise  # nothing written, or a file not back yet: the whole install is put back as it was
                failed = e  # the manifests already written are kept and recorded below
            # relay.json also records every manifest that uses this wrapper, so removing one browser keeps it.
            # It is ours and only replaced in one step (never set aside): a run killed at any point leaves
            # the old one or the new one. What it held before is in `recorded`.
            manifests = sorted({*recorded, *(str(t) for t in written)})
            relay_text = json.dumps({"launch": list(launch), "manifests": manifests}, ensure_ascii=False) + "\n"
            undo.committing(relay_text)
            _write(h / "relay.json", relay_text, 0o600)
        except BaseException as e:
            problems = undo.restore()
            if problems:
                raise RestoreError(f"{e}; " + "; ".join(problems)) from e
            raise
        undo.commit()
        if failed is not None:
            raise failed
        return written


def _read_config(h: Path) -> tuple[str, dict] | None:
    """relay.json's text and contents, or None when there is none. Anything else that is not exactly the
    shape install writes ({"launch": [text, ...], "manifests": [absolute path, ...]}; an older relay.json
    has no "manifests") raises UnexpectedFile: a link whose target is gone, a file that cannot be read or
    parsed, a wrong type, an unknown key."""
    relay = Path(h) / "relay.json"
    if not os.path.lexists(relay):
        return None
    try:
        text = relay.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:  # not UTF-8 is a file of another shape too
        raise UnexpectedFile(relay, f"could not read it: {e}") from e
    config = _parse_config(text)
    if isinstance(config, str):
        raise UnexpectedFile(relay, config)
    return text, config


def _parse_config(text: str) -> dict | str:
    """relay.json's contents from its text, or why the text is not exactly the shape install writes. The
    same check for relay.json on disk and for the text a journal records for it."""
    try:
        data = json.loads(text)
    except ValueError as e:
        return f"could not read it: {e}"
    if not isinstance(data, dict):
        return "not a JSON object"
    unknown = sorted(set(data) - {"launch", "manifests"})
    if unknown:
        return f"unknown keys {unknown}"
    if "launch" not in data:
        return "no launch"
    launch = data["launch"]
    if not isinstance(launch, list) or not all(isinstance(a, str) for a in launch):
        return "launch is not a list of text"
    manifests = data["manifests"] if "manifests" in data else []  # an older relay.json has no record
    if not isinstance(manifests, list) or not all(isinstance(m, str) and os.path.isabs(m) for m in manifests):
        return "manifests is not a list of absolute paths"
    return {"launch": launch, "manifests": manifests}


def _uses_wrapper(manifest: Path, wrapper: Path) -> bool | OSError:
    """Whether the manifest points at this wrapper, or the error when it is there but cannot be read."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return False
    except OSError as e:
        return e
    path = data.get("path") if isinstance(data, dict) else None
    # Compared as real paths: the same data folder reached through a symlink is the same wrapper.
    return isinstance(path, str) and os.path.realpath(path) == os.path.realpath(wrapper)


def uninstall_host(
    *,
    h: Path,
    browsers: Sequence[str] = ("chrome",),
    extra_dirs: Sequence[Path] = (),
    on_kept: Callable[[Path], None] | None = None,
    on_unreadable: Callable[[Path, Exception], None] | None = None,
    on_recovered: Callable[[str], None] | None = None,
) -> list[Path]:
    """Remove the chosen manifests that point at this data folder's wrapper; remove the shared wrapper and
    relay.json only when none is left. A manifest that points elsewhere (another MIB_HOME) is kept and
    passed to on_kept. A manifest that cannot be read is kept and counts as still using the wrapper (it
    may), and is passed to on_unreadable with the error. A relay.json that is there but not of the expected
    shape (see _read_config) raises UnexpectedFile before anything is changed."""
    unreadable: dict[Path, Exception] = {}
    h = Path(h).absolute()
    wrapper = _wrapper(h)
    relay = h / "relay.json"
    with _holding(h) if h.is_dir() else contextlib.nullcontext():
        found = _read_config(h)  # before anything is changed, recovery included
        if h.is_dir():
            _recover(h, on_recovered, found[0] if found is not None else None)  # a killed install is put back first
        config = found[1] if found is not None else {"launch": [], "manifests": []}  # no relay.json: no record
        removed = []
        for d in _manifest_dirs(browsers, extra_dirs):
            target = d / f"{HOST_NAME}.json"
            with _sharing(target, h):  # checked and removed with no install for another data folder between
                if not target.exists():
                    continue
                uses = _uses_wrapper(target, wrapper)
                if uses is True:
                    target.unlink()
            if isinstance(uses, OSError):
                unreadable[target] = uses
            elif not uses:
                if on_kept is not None:
                    on_kept(target)
            else:
                removed.append(target)
        # Manifests still using the wrapper: the ones install recorded, and any in the known browser folders
        # (an older relay.json has no record).
        known = [Path(os.path.expanduser(d)) / f"{HOST_NAME}.json" for d in BROWSER_DIRS.values()]
        recorded = [Path(m) for m in config["manifests"]]
        left = []
        for m in sorted({*recorded, *known, *unreadable}):
            uses = _uses_wrapper(m, wrapper)
            if isinstance(uses, OSError):
                unreadable.setdefault(m, uses)
            if uses is not False:
                left.append(str(m))
        if on_unreadable is not None:
            for m, e in unreadable.items():
                on_unreadable(m, e)
        if left:
            _write(relay, json.dumps({"launch": config["launch"], "manifests": left}, ensure_ascii=False)
                   + "\n", 0o600)
            return removed
        for p in (wrapper, relay):
            if p.exists():
                p.unlink()
                removed.append(p)
        return removed

def main(argv: list[str] | None = None) -> int:
    from .paths import home

    parser = argparse.ArgumentParser(prog="python -m memex_in_browser.install_host")
    parser.add_argument("action", choices=["install", "uninstall"])
    parser.add_argument("--extension-id")
    parser.add_argument("--browser", action="append", choices=[*BROWSER_DIRS, "none"],
                        help="repeatable; default chrome; 'none' writes only --extra-dir")
    parser.add_argument("--extra-dir", action="append", type=Path, default=[])
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--dev-core", action="store_true",
                     help="development: the relay runs the core from this Python instead of opening the Mac app")
    how.add_argument("--launch-json", help='argv the relay runs when the core is down, e.g. ["true"]')
    args = parser.parse_args(argv)
    browsers = [b for b in (args.browser or ["chrome"]) if b != "none"]
    h = home()

    def recovered(line: str) -> None:
        print(line, file=sys.stderr)

    if args.action == "install":
        if not args.extension_id:
            parser.error("--extension-id is required for install")
        if args.launch_json:
            try:
                launch = json.loads(args.launch_json)
            except ValueError as e:
                parser.error(f"--launch-json is not JSON: {e}")
            if not isinstance(launch, list) or not all(isinstance(a, str) for a in launch):
                parser.error(f"--launch-json is not a list of text: {args.launch_json}")
        elif args.dev_core:
            launch = dev_core_launch(Path(sys.executable))
        else:
            launch = None  # open the Mac app
            if find_app(APP_DIRS) is None:
                print(f"note: the Mac app ({APP_BUNDLE_ID}) is not installed in {' or '.join(APP_DIRS)}. "
                      "The relay will open it once it is installed (scripts/build_app.sh builds it). "
                      "To run the core from this checkout instead, install with --dev-core.", file=sys.stderr)
        try:
            paths = install_host(extension_id=args.extension_id, h=h, python=Path(sys.executable),
                                 browsers=browsers, extra_dirs=args.extra_dir, launch=launch,
                                 on_recovered=recovered)
        except OSError as e:
            print(f"install failed: {e}", file=sys.stderr)
            return 1
        for p in paths:
            print(f"wrote {p}")
        return 0
    def kept(p: Path) -> None:
        print(f"kept {p}: it belongs to another data folder, not {h}", file=sys.stderr)

    unread: list[Path] = []

    def unreadable(p: Path, e: Exception) -> None:
        unread.append(p)
        print(f"kept {p}: could not read it ({e}), so the relay is kept as it is", file=sys.stderr)

    try:
        removed = uninstall_host(h=h, browsers=browsers, extra_dirs=args.extra_dir, on_kept=kept,
                                 on_unreadable=unreadable, on_recovered=recovered)
    except OSError as e:
        print(f"uninstall failed: {e}", file=sys.stderr)
        return 1
    for p in removed:
        print(f"removed {p}")
    return 1 if unread else 0


if __name__ == "__main__":
    sys.exit(main())
