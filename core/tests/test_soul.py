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


@pytest.mark.parametrize("old,new", [
    ("name: 보리", "name: 2026-13-01"),          # YAML reads it as a date and fails with ValueError
    ("name: 보리", "name: 2026-12-01"),          # a valid date is not a name
    ("name: 보리", "name: 42"),
    ("speech: ", "speech: 2026-12-01 #"),
    ("name: 보리", "name: !!python/object:os.system ''"),  # safe_load refuses it: still a SoulError
])
def test_non_text_values_are_soul_errors(old, new):
    text = (resources.files("memex_in_browser") / "default_soul.md").read_text(encoding="utf-8")
    assert old in text
    with pytest.raises(SoulError):
        parse_soul(text.replace(old, new, 1))


def test_template_read_as_date_is_soul_error():
    text = (resources.files("memex_in_browser") / "default_soul.md").read_text(encoding="utf-8")
    start = text.index("    template:", text.index("feed_ready:"))
    end = text.index("\n", start)
    with pytest.raises(SoulError):
        parse_soul(text[:start] + "    template: 2026-12-01" + text[end:])


@pytest.mark.parametrize("old,new,allowed", [
    ("max_per_hour: 3", "max_per_hour: 4", "0-3"),
    ("max_per_hour: 3", "max_per_hour: 100", "0-3"),
    ("max_per_page: 1", "max_per_page: 2", "1"),
])
def test_caps_can_only_be_lowered(old, new, allowed):
    with pytest.raises(SoulError) as e:
        parse_soul(DEFAULT_TEXT.replace(old, new))
    assert allowed in str(e.value)


@pytest.mark.parametrize("hour", [0, 1, 2, 3])
def test_hourly_cap_within_range_accepted(hour):
    assert parse_soul(DEFAULT_TEXT.replace("max_per_hour: 3", f"max_per_hour: {hour}")).max_per_hour == hour


@pytest.mark.parametrize("value", ["true", "1.0", '"1"'])
def test_format_must_be_the_integer_1(value):
    with pytest.raises(SoulError, match="format"):
        parse_soul(DEFAULT_TEXT.replace("format: 1", f"format: {value}"))


# --- CodeRabbit review ------------------------------------------------------------------------------


@pytest.mark.parametrize("old,new", [
    ("max_per_hour: 3\n", "max_per_hour: 3\nmax_per_hour: 1\n"),
    ("quiet_sites: []\n", "quiet_sites: [private.example]\nquiet_sites: []\n"),
    ("    enabled: true\n    template: \"이 페이지는", "    enabled: true\n    enabled: false\n    template: \"이 페이지는"),
])
def test_duplicate_keys_are_soul_errors(old, new):
    assert old in DEFAULT_TEXT
    with pytest.raises(SoulError, match="duplicate key"):
        parse_soul(DEFAULT_TEXT.replace(old, new, 1))


@pytest.mark.parametrize("value", ["false", "0", '""', "{}", "no"])
def test_quiet_sites_must_be_a_list_even_when_falsy(value):
    with pytest.raises(SoulError, match="quiet_sites"):
        parse_soul(DEFAULT_TEXT.replace("quiet_sites: []", f"quiet_sites: {value}"))


@pytest.mark.parametrize("value", ["false", "0", '""', "[]"])
def test_rules_must_be_a_mapping_even_when_falsy(value):
    text = DEFAULT_TEXT
    start, end = text.index("rules:\n"), text.index("---\n", 4)
    with pytest.raises(SoulError, match="rules"):
        parse_soul(text[:start] + f"rules: {value}\n" + text[end:])


@pytest.mark.parametrize("value", ["", "null", "~"])
def test_missing_or_null_quiet_sites_is_an_empty_list(value):
    assert parse_soul(DEFAULT_TEXT.replace("quiet_sites: []", f"quiet_sites: {value}")).quiet_sites == ()
