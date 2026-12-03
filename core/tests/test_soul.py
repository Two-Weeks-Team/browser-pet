from importlib import resources

import pytest

from memex_in_browser.paths import soul_path
from memex_in_browser.soul import SoulError, ensure_soul, load_soul, parse_soul

DEFAULT_TEXT = resources.files("memex_in_browser").joinpath("default_soul.md").read_text(encoding="utf-8")


def test_default_soul_parses():
    s = parse_soul(DEFAULT_TEXT)
    assert s.name == "보리" and s.max_per_hour == 3 and s.rules["revisit"].enabled
    assert s.max_per_page == 1 and s.quiet_sites == () and s.speech == "존댓말"
    assert s.rules["revisit"].template == "이 페이지는 {when} '{profile_name}' 프로필에서 {minutes}분 읽었어요."
    assert set(s.rules) == {"revisit", "related_pages", "wiki_updated", "feed_ready"}
    assert "칭찬" in s.persona


def test_unknown_placeholder_rejected():
    with pytest.raises(SoulError, match="revisit.*days"):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{days}"))


def test_attribute_placeholder_rejected():
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{when.x}"))
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{when[0]}"))
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{when!r}"))
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{when:>10}"))
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{}"))


def test_unbalanced_brace_rejected():
    with pytest.raises(SoulError, match="revisit"):
        parse_soul(DEFAULT_TEXT.replace("{when}", "{when"))


def test_half_written_file_rejected():
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT[: DEFAULT_TEXT.index("rules:")])


def test_empty_and_garbage_rejected():
    for text in ["", "---\n", "no front matter", "---\n: : :\n---\n", "---\n- a list\n---\n"]:
        with pytest.raises(SoulError):
            parse_soul(text)


def test_unknown_rule_and_format():
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("feed_ready:", "weather:"))
    with pytest.raises(SoulError):
        parse_soul(DEFAULT_TEXT.replace("format: 1", "format: 2"))


def test_limits_and_name_validated():
    with pytest.raises(SoulError, match="name"):
        parse_soul(DEFAULT_TEXT.replace("name: 보리", 'name: ""'))
    with pytest.raises(SoulError, match="max_per_page"):
        parse_soul(DEFAULT_TEXT.replace("max_per_page: 1", "max_per_page: 0"))
    with pytest.raises(SoulError, match="max_per_hour"):
        parse_soul(DEFAULT_TEXT.replace("max_per_hour: 3", "max_per_hour: -1"))
    assert parse_soul(DEFAULT_TEXT.replace("max_per_hour: 3", "max_per_hour: 0")).max_per_hour == 0


def test_missing_rule_is_disabled():
    start = DEFAULT_TEXT.index("  feed_ready:")
    end = DEFAULT_TEXT.index("---", start)
    text = DEFAULT_TEXT[:start] + DEFAULT_TEXT[end:]
    s = parse_soul(text)
    assert s.rules["feed_ready"].enabled is False


def test_version_changes_with_content():
    assert parse_soul(DEFAULT_TEXT).version != parse_soul(DEFAULT_TEXT.replace("보리", "콩")).version
    assert len(parse_soul(DEFAULT_TEXT).version) == 12


def test_ensure_and_load(tmp_path):
    p = ensure_soul(tmp_path)
    assert p == soul_path(tmp_path) and load_soul(p).name == "보리"
    p.write_text(DEFAULT_TEXT.replace("보리", "콩"), encoding="utf-8")
    assert ensure_soul(tmp_path) == p and load_soul(p).name == "콩"


def test_load_non_utf8_is_soul_error(tmp_path):
    p = tmp_path / "soul.md"
    p.write_bytes(b"---\nname: \xff\n---\n")
    with pytest.raises(SoulError):
        load_soul(p)
