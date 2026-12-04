// Turns a speak/dot message into what the bubble shows. The result is put on the page
// with textContent and an href string only, never as HTML.

export const MAX_TEXT = 500;
export const MAX_LINKS = 5;

function safeHttpUrl(raw) {
  if (typeof raw !== "string") return null;
  let u;
  try {
    u = new URL(raw.trim());
  } catch (_) {
    return null;
  }
  return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
}

export function bubbleModel(msg) {
  const m = msg && typeof msg === "object" ? msg : {};
  const text = String(m.text ?? "").slice(0, MAX_TEXT);
  const links = [];
  for (const l of Array.isArray(m.links) ? m.links : []) {
    if (links.length >= MAX_LINKS) break;
    if (!l || typeof l !== "object") continue;
    const url = safeHttpUrl(l.url);
    if (!url) continue;
    const title = l.title == null || l.title === "" ? url : String(l.title).slice(0, MAX_TEXT);
    links.push({ url, title });
  }
  return { text, links };
}
