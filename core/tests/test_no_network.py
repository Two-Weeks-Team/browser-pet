"""M1 core makes no outside connection: no module imports an HTTP/TLS/network client."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "memex_in_browser"
FORBIDDEN = {"http", "urllib.request", "urllib3", "requests", "httpx", "aiohttp", "ssl", "ftplib", "smtplib",
             "telnetlib", "xmlrpc", "socketserver", "webbrowser"}


def imported_modules(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module)
    return out


def test_no_network_client_imports():
    bad = {}
    for f in SRC.glob("*.py"):
        hits = {m for m in imported_modules(f) if m in FORBIDDEN or m.split(".")[0] in FORBIDDEN}
        if hits:
            bad[f.name] = hits
    assert bad == {}


def test_only_unix_sockets():
    for f in SRC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "AF_INET" not in text and "start_server(" not in text and "open_connection(" not in text, f.name
