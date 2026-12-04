use base64::{Engine, engine::general_purpose::STANDARD};
use image::{ImageFormat, ImageReader, Limits};
use mib_reading_rules::{capture_allowed, contains_secret};
use serde_json::{Value, json};
use std::io::Cursor;

pub struct Thumbnail {
    pub url: String,
    pub alt: String,
    pub jpeg: Vec<u8>,
}

#[derive(Default)]
pub struct Observation {
    pub reading: Option<Value>,
    pub images: Vec<Thumbnail>,
}

fn bounded(value: &Value, minimum: i64, maximum: i64) -> Option<i64> {
    value
        .as_i64()
        .filter(|number| (minimum..=maximum).contains(number))
}

fn list(value: &Value) -> &[Value] {
    value.as_array().map(Vec::as_slice).unwrap_or_default()
}

fn reading(input: &Value) -> Option<Value> {
    const MAX_TIME: i64 = 86_400_000;
    let dwell = bounded(&input["dwell_ms"], 0, MAX_TIME)?;
    let mut regions = Vec::new();
    for item in list(&input["regions"]).iter().take(32) {
        let Some(id) = bounded(&item["id"], 1, 32) else {
            continue;
        };
        let Some(ms) = bounded(&item["ms"], 0, MAX_TIME) else {
            continue;
        };
        if let Some(
            kind @ ("h1" | "h2" | "h3" | "p" | "figure" | "video" | "blockquote" | "div"
            | "section" | "article"),
        ) = item["type"].as_str()
        {
            regions.push(json!({"id":id,"type":kind,"ms":ms}));
        }
    }
    let mut clicks = Vec::new();
    for item in list(&input["clicks"]).iter().take(80) {
        let Some(kind @ ("a" | "button" | "img" | "video" | "div" | "span" | "li")) =
            item["type"].as_str()
        else {
            continue;
        };
        let Some(when) = bounded(&item["at_ms"], 0, MAX_TIME) else {
            continue;
        };
        let target = item["url"].as_str().map(str::trim);
        if target.is_some_and(|target| !capture_allowed(target, "", "")) {
            continue;
        }
        clicks.push(json!({
            "type": kind, "url": target, "region": bounded(&item["region"], 1, 32), "at_ms": when,
        }));
    }
    let features = ["type", "language", "price"]
        .into_iter()
        .filter_map(|name| {
            let value = input["features"][name].as_str()?;
            if value.is_empty() || value.chars().count() > 100 || contains_secret(value) {
                return None;
            }
            Some((name.to_owned(), json!(value)))
        })
        .collect::<serde_json::Map<_, _>>();
    Some(json!({"dwell_ms":dwell,"regions":regions,"clicks":clicks,"features":features}))
}

fn thumbnail(item: &Value) -> Option<Thumbnail> {
    let url = item["url"].as_str()?.trim();
    let alt = item["alt"].as_str()?.trim();
    let encoded = item["jpeg"].as_str()?;
    if encoded.len() > 24_000 || !capture_allowed(url, alt, "") {
        return None;
    }
    let bytes = STANDARD.decode(encoded).ok()?;
    let mut reader = ImageReader::with_format(Cursor::new(bytes.as_slice()), ImageFormat::Jpeg);
    let mut bounds = Limits::default();
    bounds.max_image_width = Some(256);
    bounds.max_image_height = Some(256);
    bounds.max_alloc = Some(256 * 256 * 4);
    reader.limits(bounds);
    let image = reader.decode().ok()?;
    if image.width() < 32 || image.height() < 32 {
        return None;
    }
    Some(Thumbnail {
        url: url.into(),
        alt: alt.into(),
        jpeg: bytes,
    })
}

impl Observation {
    pub fn from_message(message: &Value) -> Self {
        Self {
            reading: reading(&message["reading"]),
            images: list(&message["images"])
                .iter()
                .take(24)
                .filter_map(thumbnail)
                .collect(),
        }
    }
}
