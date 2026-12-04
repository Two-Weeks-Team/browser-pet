use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

const DEFAULT: &str = include_str!("default_soul.md");

pub const RULES: [(&str, &[&str]); 4] = [
    ("revisit", &["when", "profile_name", "minutes"]),
    ("related_pages", &["count"]),
    ("wiki_updated", &["topic"]),
    ("feed_ready", &["period"]),
];

#[derive(Deserialize)]
pub struct Rule {
    #[serde(default = "enabled")]
    pub enabled: bool,
    pub template: String,
}

fn enabled() -> bool {
    true
}

#[derive(Deserialize)]
struct Header {
    format: u8,
    name: String,
    #[serde(default, rename = "speech")]
    _speech: String,
    max_per_page: u8,
    max_per_hour: u8,
    quiet_sites: Option<Vec<String>>,
    rules: Option<BTreeMap<String, Rule>>,
}

pub struct Soul {
    pub name: String,
    pub version: String,
    pub error: Option<String>,
    pub hourly_cap: u8,
    pub quiet_sites: Vec<String>,
    pub rules: BTreeMap<String, Rule>,
    path: PathBuf,
    cache: PathBuf,
    attempted: Option<String>,
}

pub fn render(
    template: &str,
    mut value: impl FnMut(&str) -> Option<String>,
) -> Result<String, String> {
    let mut result = String::new();
    let mut input = template.chars().peekable();
    while let Some(character) = input.next() {
        match character {
            '{' | '}' if input.next_if_eq(&character).is_some() => result.push(character),
            '{' => {
                let mut variable = String::new();
                loop {
                    match input.next() {
                        Some('}') => break,
                        Some(character) => variable.push(character),
                        None => return Err("unclosed placeholder".into()),
                    }
                }
                if variable.is_empty()
                    || !variable
                        .bytes()
                        .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
                {
                    return Err("placeholder must be a plain name".into());
                }
                result.push_str(
                    &value(&variable)
                        .ok_or_else(|| format!("unknown placeholder {{{variable}}}"))?,
                );
            }
            '}' => return Err("unexpected closing bracket".into()),
            _ => result.push(character),
        }
    }
    Ok(result)
}

fn parse(source: &str) -> Result<Header, String> {
    let lines: Vec<_> = source.lines().collect();
    if lines.first() != Some(&"---") {
        return Err("soul.md line 1: front matter must start with '---'".into());
    }
    let length = lines[1..]
        .iter()
        .position(|line| *line == "---")
        .ok_or_else(|| "soul.md: front matter is not closed".to_owned())?;
    let mut header: Header = serde_yaml_ng::from_str(&lines[1..=length].join("\n"))
        .map_err(|error| format!("soul.md: {error}"))?;
    if header.format != 1
        || header.name.trim().is_empty()
        || header.max_per_page != 1
        || header.max_per_hour > 3
    {
        return Err("soul.md: check format, name, max_per_page and max_per_hour".into());
    }
    header.name = header.name.trim().into();
    for host in header.quiet_sites.iter_mut().flatten() {
        *host = host.trim().trim_matches('.').to_ascii_lowercase();
        if host.is_empty() {
            return Err("quiet_sites: host names must be non-empty".into());
        }
    }
    for (name, rule) in header.rules.iter().flatten() {
        let (_, variables) = RULES
            .iter()
            .find(|(rule_name, _)| rule_name == name)
            .ok_or_else(|| format!("rules.{name}: unknown rule"))?;
        if rule.template.trim().is_empty() {
            return Err(format!("rules.{name}.template: must be non-empty text"));
        }
        if rule.template.len() > 4000 {
            return Err(format!("rules.{name}.template: invalid placeholders"));
        }
        render(&rule.template, |field| {
            variables.contains(&field).then(String::new)
        })
        .map_err(|error| format!("rules.{name}.template: {error}"))?;
    }
    Ok(header)
}

impl Soul {
    pub fn load(home: &Path) -> Self {
        let path = home.join("soul.md");
        let cache = home.join("soul.last-good.md");
        if !path.exists() {
            let _ = fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&path)
                .and_then(|mut file| io::Write::write_all(&mut file, DEFAULT.as_bytes()));
        }
        let mut soul = Self {
            name: String::new(),
            version: String::new(),
            error: None,
            hourly_cap: 0,
            quiet_sites: Vec::new(),
            rules: BTreeMap::new(),
            path,
            cache,
            attempted: None,
        };
        soul.set(DEFAULT, parse(DEFAULT).expect("bundled soul is valid"));
        soul.rules.clear();
        soul.version.insert_str(0, "silent:");
        if let Ok(source) = fs::read_to_string(&soul.cache)
            && let Ok(config) = parse(&source)
        {
            soul.set(&source, config);
        }
        soul.refresh();
        soul
    }

    fn set(&mut self, source: &str, config: Header) {
        self.name = config.name;
        self.hourly_cap = config.max_per_hour;
        self.quiet_sites = config.quiet_sites.unwrap_or_default();
        self.rules = config.rules.unwrap_or_default();
        let digest = format!("{:x}", Sha256::digest(source));
        self.version = digest[..12].into();
    }

    pub fn refresh(&mut self) -> bool {
        let source = match fs::read_to_string(&self.path) {
            Ok(source) if source.len() <= 64 * 1024 => source,
            _ => {
                self.attempted = None;
                self.error = Some("soul.md: cannot read UTF-8 front matter".into());
                return false;
            }
        };
        if self.attempted.as_deref() == Some(&source) {
            return false;
        }
        let parsed = parse(&source);
        let changed = match parsed {
            Ok(config) => {
                let previous = self.version.clone();
                self.set(&source, config);
                self.error = None;
                let stage = self.cache.with_extension("tmp");
                if fs::write(&stage, &source).is_ok() {
                    let _ = fs::rename(&stage, &self.cache);
                }
                previous != self.version
            }
            Err(error) => {
                self.error = Some(error);
                false
            }
        };
        self.attempted = Some(source);
        changed
    }
}
