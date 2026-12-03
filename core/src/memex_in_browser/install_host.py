"""Install or remove the native messaging host manifest and the relay wrapper.

When the core is not running, the relay starts it by opening the Mac app (bundle ID
dev.memexinbrowser.app), and the app starts the core. `--dev-core` makes the relay run the core from
this Python environment instead, for development without the app.
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import shlex
import sys
from collections.abc import Sequence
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
    dirs = [Path(os.path.expanduser(BROWSER_DIRS[b])) for b in browsers]
    return dirs + [Path(d) for d in extra_dirs]


def _write(path: Path, text: str, mode: int) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def install_host(
    *,
    extension_id: str,
    h: Path,
    python: Path,
    browsers: Sequence[str] = ("chrome",),
    extra_dirs: Sequence[Path] = (),
    launch: Sequence[str] | None = None,
) -> list[Path]:
    """launch is what the relay runs when the core is down: None opens the Mac app, () runs nothing."""
    if not _ID.fullmatch(extension_id):
        raise ValueError(f"not a Chrome extension id: {extension_id!r}")
    for b in browsers:
        if b not in BROWSER_DIRS:
            raise ValueError(f"unknown browser {b!r}; known: {', '.join(BROWSER_DIRS)}")
    h = Path(h).absolute()
    h.mkdir(mode=0o700, parents=True, exist_ok=True)
    wrapper = _wrapper(h)
    wrapper.parent.mkdir(mode=0o700, exist_ok=True)
    _write(
        wrapper,
        "#!/bin/sh\n"
        f"export MIB_HOME={shlex.quote(str(h))}\n"
        f'exec {shlex.quote(str(Path(python).absolute()))} -I -m memex_in_browser.relay "$@"\n',
        0o755,
    )
    if launch is None:
        launch = app_launch(h)
    _write(h / "relay.json", json.dumps({"launch": list(launch)}, ensure_ascii=False) + "\n", 0o600)
    manifest = {
        "name": HOST_NAME,
        "description": "Memex in Browser relay to the core on this Mac",
        "path": str(wrapper),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{extension_id}/"],
    }
    written = []
    for d in _manifest_dirs(browsers, extra_dirs):
        d.mkdir(parents=True, exist_ok=True)
        target = d / f"{HOST_NAME}.json"
        _write(target, json.dumps(manifest, indent=2) + "\n", 0o644)
        written.append(target)
    return written


def uninstall_host(*, h: Path, browsers: Sequence[str] = ("chrome",), extra_dirs: Sequence[Path] = ()) -> list[Path]:
    removed = []
    for d in _manifest_dirs(browsers, extra_dirs):
        target = d / f"{HOST_NAME}.json"
        if target.exists():
            target.unlink()
            removed.append(target)
    for p in (_wrapper(h), Path(h) / "relay.json"):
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
    if args.action == "install":
        if not args.extension_id:
            parser.error("--extension-id is required for install")
        if args.launch_json:
            launch = json.loads(args.launch_json)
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
                                 browsers=browsers, extra_dirs=args.extra_dir, launch=launch)
        except OSError as e:
            print(f"install failed: {e}", file=sys.stderr)
            return 1
        for p in paths:
            print(f"wrote {p}")
        return 0
    for p in uninstall_host(h=h, browsers=browsers, extra_dirs=args.extra_dir):
        print(f"removed {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
