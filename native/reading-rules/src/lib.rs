use percent_encoding::percent_decode_str;
use regex::Regex;
use std::fmt::Write as _;
use std::net::{Ipv4Addr, Ipv6Addr};
use std::sync::LazyLock;
use url::{Host, Url, form_urlencoded};

pub const MAX_URL: usize = 4096;
pub const MAX_TITLE: usize = 300;
pub const MAX_BODY: usize = 64_000;

const EXCLUDED_DOMAINS: &[&str] = &[
    "bankofamerica.com",
    "chase.com",
    "wellsfargo.com",
    "citi.com",
    "kbfg.com",
    "kbstar.com",
    "shinhan.com",
    "wooribank.com",
    "hanabank.com",
    "kakaobank.com",
    "tossbank.com",
    "nhbank.com",
    "paypal.com",
    "fidelity.com",
    "schwab.com",
    "vanguard.com",
    "mayoclinic.org",
    "mychart.com",
    "nhs.uk",
    "hira.or.kr",
    "nhis.or.kr",
    "1339.or.kr",
];
const PRIVATE_SUFFIXES: &[&str] = &[".local", ".localhost", ".internal", ".lan", ".home"];
const BLOCKED_PARAMETERS: &[&str] = &[
    "q",
    "query",
    "search_query",
    "keyword",
    "keywords",
    "wd",
    "token",
    "access_token",
    "auth_token",
    "id_token",
    "api_key",
    "apikey",
    "session",
    "session_id",
    "sessionid",
    "signature",
    "password",
];
const SEARCH_PATHS: &[&str] = &[
    "search",
    "search.php",
    "search.cgi",
    "search.aspx",
    "results",
];
static SECRET: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
        r"|\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}\b|\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b",
        r"|\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{16,}\b",
    ))
    .expect("static credential patterns are valid")
});

pub fn contains_secret(value: &str) -> bool {
    SECRET.is_match(value)
}

fn tracking(key: &str) -> bool {
    let key = key.to_ascii_lowercase();
    key.starts_with("utm_") || matches!(key.as_str(), "fbclid" | "gclid" | "mc_eid")
}

fn quote_query(output: &mut String, text: &str) {
    for byte in text.bytes() {
        match byte {
            b' ' => output.push('+'),
            b'-' | b'_' | b'.' | b'~' => output.push(char::from(byte)),
            byte if byte.is_ascii_alphanumeric() => output.push(char::from(byte)),
            _ => write!(output, "%{byte:02X}").expect("writing to a String cannot fail"),
        }
    }
}

#[cfg_attr(target_arch = "wasm32", wasm_bindgen::prelude::wasm_bindgen)]
pub fn normalize_url(address: &str) -> Option<String> {
    let (scheme, target) = address.trim().split_once("://")?;
    let scheme = scheme.to_ascii_lowercase();
    if !matches!(scheme.as_str(), "http" | "https") {
        return None;
    }
    // Keep the M2a canonical spelling for paths and host names. The encrypted
    // deletion markers hash this exact spelling, including unescaped Unicode.
    let authority_end = target.find(['/', '?', '#']).unwrap_or(target.len());
    let authority = target[..authority_end].rsplit('@').next()?.to_lowercase();
    let (host, port) = if let Some(literal) = authority.strip_prefix('[') {
        let end = literal.find(']')? + 2;
        (
            &authority[..end],
            authority[end..].strip_prefix(':').unwrap_or_default(),
        )
    } else {
        authority.split_once(':').unwrap_or((&authority, ""))
    };
    if host.is_empty() {
        return None;
    }
    let port = (!port.is_empty())
        .then(|| port.parse::<u16>().ok())
        .flatten();
    let rest = target[authority_end..].split('#').next()?;
    let (path, query) = rest.split_once('?').unwrap_or((rest, ""));
    let path = path.trim_end_matches('/');
    let mut query: Vec<_> = form_urlencoded::parse(query.as_bytes())
        .filter(|(key, _)| !tracking(key))
        .collect();
    query.sort_by(|left, right| left.0.cmp(&right.0));
    let mut output = format!("{scheme}://{host}");
    if let Some(port) =
        port.filter(|port| !matches!((scheme.as_str(), port), ("http", 80) | ("https", 443)))
    {
        write!(output, ":{port}").expect("writing to a String cannot fail");
    }
    output.push_str(if path.is_empty() { "/" } else { path });
    for (index, (key, value)) in query.into_iter().enumerate() {
        output.push(if index == 0 { '?' } else { '&' });
        quote_query(&mut output, &key);
        output.push('=');
        quote_query(&mut output, &value);
    }
    Some(output)
}

fn public_v4(address: Ipv4Addr) -> bool {
    let [first, second, third, _] = address.octets();
    if matches!(first, 0 | 10 | 127 | 224..=255) || matches!(second, 64..=127) && first == 100 {
        return false;
    }
    !address.is_private()
        && !address.is_link_local()
        && !address.is_documentation()
        && !matches!(
            (first, second, third),
            (192, 0, 0) | (198, 18..=19, _) | (192, 88, 99)
        )
}

fn public_v6(address: Ipv6Addr) -> bool {
    if let Some(mapped) = address.to_ipv4_mapped() {
        return public_v4(mapped);
    }
    let segments = address.segments();
    // Globally routed unicast uses 2000::/3; reject documentation and benchmark ranges.
    segments[0] & 0xe000 == 0x2000
        && !matches!(
            (segments[0], segments[1]),
            (0x2001, 0xdb8 | 2) | (0x3fff, 0x0000..=0x0fff)
        )
}

fn public_host(host: Host<&str>) -> bool {
    match host {
        Host::Ipv4(ip) => public_v4(ip),
        Host::Ipv6(ip) => public_v6(ip),
        Host::Domain(domain) => {
            let domain = domain.trim_end_matches('.');
            domain.contains('.')
                && !PRIVATE_SUFFIXES
                    .iter()
                    .any(|suffix| domain.ends_with(suffix))
                && !EXCLUDED_DOMAINS.iter().any(|excluded| {
                    domain == *excluded
                        || domain
                            .strip_suffix(excluded)
                            .is_some_and(|prefix| prefix.ends_with('.'))
                })
        }
    }
}

fn blocked_query(query: &str) -> bool {
    form_urlencoded::parse(query.as_bytes())
        .any(|(key, _)| BLOCKED_PARAMETERS.contains(&key.to_ascii_lowercase().as_str()))
}

fn blocked_path(path: &str) -> bool {
    path.split('/')
        .any(|segment| SEARCH_PATHS.contains(&segment.to_ascii_lowercase().as_str()))
}

#[cfg_attr(target_arch = "wasm32", wasm_bindgen::prelude::wasm_bindgen)]
pub fn capture_allowed(address: &str, title: &str, body: &str) -> bool {
    let address = address.trim();
    let title = title.trim();
    let body = body.trim();
    if address.is_empty()
        || address.chars().count() > MAX_URL
        || title.chars().count() > MAX_TITLE
        || body.chars().count() > MAX_BODY
        || address.chars().any(|character| {
            character.is_whitespace() || character.is_control() || character == '\\'
        })
    {
        return false;
    }
    let Ok(url) = Url::parse(address) else {
        return false;
    };
    if !matches!(url.scheme(), "http" | "https")
        || !url.username().is_empty()
        || url.password().is_some()
        || !url.host().is_some_and(public_host)
    {
        return false;
    }
    let raw_target = address.split_once("://").map_or("", |(_, target)| target);
    let raw_target = raw_target.split(['?', '#']).next().unwrap_or_default();
    let raw_path = raw_target
        .find('/')
        .map_or("", |index| &raw_target[index..]);
    let fragment = percent_decode_str(url.fragment().unwrap_or("")).decode_utf8_lossy();
    let (fragment_path, fragment_query) =
        fragment.split_once('?').unwrap_or((&fragment, &fragment));
    !blocked_query(url.query().unwrap_or(""))
        && !blocked_query(fragment_query)
        && !blocked_path(&percent_decode_str(url.path()).decode_utf8_lossy())
        && !blocked_path(&percent_decode_str(raw_path).decode_utf8_lossy())
        && !blocked_path(fragment_path)
        && !contains_secret(&percent_decode_str(address).decode_utf8_lossy())
        && !contains_secret(title)
        && !contains_secret(body)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_the_python_release_canonical_url_contract() {
        let inputs = [
            (
                " HTTPS://Example.Test:443/Reading///?d=2&b=x+y&z=*&t=~&d=1&utm_campaign=test#section ",
                "https://example.test/Reading?b=x+y&d=2&d=1&t=~&z=%2A",
            ),
            (
                "https://ko.wikipedia.org/wiki/대한민국",
                "https://ko.wikipedia.org/wiki/대한민국",
            ),
            ("https://문서.example/읽기/", "https://문서.example/읽기"),
            (
                "https://example.test/a/../b/",
                "https://example.test/a/../b",
            ),
            ("http://example.test:80", "http://example.test/"),
            (
                "https://example.test:2443/a%20b?empty=&%C3%A9=%E2%9C%93",
                "https://example.test:2443/a%20b?empty=&%C3%A9=%E2%9C%93",
            ),
            ("https://[2001:4860::8888]/", "https://[2001:4860::8888]/"),
        ];
        for (raw, expected) in inputs {
            assert_eq!(normalize_url(raw).as_deref(), Some(expected), "{raw}");
        }
    }

    #[test]
    fn excludes_private_addresses_and_search_targets() {
        assert!(capture_allowed(
            "https://fixture.test/read/?lang=ko",
            "제목",
            "본문"
        ));
        for url in [
            "chrome://history",
            "file:///Users/reader/example",
            "https://127.0.0.1/test",
            "https://169.254.1.6/test",
            "https://[fd12::1]/test",
            "https://my.lan/test",
            "https://secure.chase.com.test@ssl.chase.com/",
            "https://care.mayoclinic.org./reading",
            "https://youtube.com/results?search_query=synthetic",
            "https://fixture.test/article#q=synthetic",
            "https://fixture.test/article#/results?q=synthetic",
            "https://fixture.test/article?access_token=synthetic",
        ] {
            assert!(!capture_allowed(url, "", "합성 증거"), "{url}");
        }
    }

    #[test]
    fn rejects_secret_patterns_and_large_fields() {
        let page = "https://fixture.test/read";
        let secret = format!("ghp_{}", "a".repeat(26));
        assert!(!capture_allowed(page, &secret, "본문"));
        assert!(!capture_allowed(page, "", "-----BEGIN PRIVATE KEY-----"));
        assert!(!capture_allowed(page, "", &"가".repeat(MAX_BODY + 1)));
        assert!(capture_allowed(page, "", &"가".repeat(MAX_BODY)));
    }
}
