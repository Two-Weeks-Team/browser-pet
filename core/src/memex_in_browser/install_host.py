"""Install or remove the native messaging host manifest and the relay wrapper."""

from __future__ import annotations

import argparse
import json
import os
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
    launch: Sequence[str] = (),
) -> list[Path]:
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
    parser.add_argument("--launch-json", help='argv the relay runs when the core is down, e.g. ["open","-b","x"]')
    args = parser.parse_args(argv)
    browsers = [b for b in (args.browser or ["chrome"]) if b != "none"]
    h = home()
    if args.action == "install":
        if not args.extension_id:
            parser.error("--extension-id is required for install")
        launch = json.loads(args.launch_json) if args.launch_json else [sys.executable, "-I", "-m", "memex_in_browser.cli", "run"]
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
