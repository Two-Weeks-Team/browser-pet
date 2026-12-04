import base64
import hashlib
import re
from pathlib import Path

from memex_in_browser.extid import extension_id

FIXTURES = Path(__file__).parent / "fixtures"


def test_extension_id_format_and_determinism():
    k = (FIXTURES / "test_pubkey.b64").read_text().strip()
    assert re.fullmatch(r"[a-p]{32}", extension_id(k)) and extension_id(k) == extension_id(k)


def test_extension_id_maps_hex_digits_to_a_p():
    k = (FIXTURES / "test_pubkey.b64").read_text().strip()
    digest = hashlib.sha256(base64.b64decode(k)).hexdigest()[:32]
    assert extension_id(k) == "".join(chr(ord("a") + int(ch, 16)) for ch in digest)


def test_extension_id_ignores_whitespace_in_key():
    k = (FIXTURES / "test_pubkey.b64").read_text().strip()
    wrapped = "\n".join(k[i : i + 64] for i in range(0, len(k), 64))
    assert extension_id(wrapped) == extension_id(k)
