"""Chrome extension ID from the manifest's public key."""

from __future__ import annotations

import base64
import hashlib


def extension_id(public_key_b64: str) -> str:
    """First 16 bytes of sha256(DER public key), each hex digit mapped 0-f -> a-p."""
    der = base64.b64decode("".join(public_key_b64.split()), validate=True)
    digest = hashlib.sha256(der).hexdigest()[:32]
    return "".join(chr(ord("a") + int(ch, 16)) for ch in digest)


if __name__ == "__main__":
    import json
    import sys

    path = sys.argv[1] if len(sys.argv) > 1 else "extension/manifest.json"
    with open(path, encoding="utf-8") as f:
        print(extension_id(json.load(f)["key"]))
