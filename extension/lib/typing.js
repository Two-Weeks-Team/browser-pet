// Notices that the user is typing. It only notes that an event happened; it never reads
// what is typed (no .value, no key codes).
//
// Typing is reported as "input happened now", at most once per minGapMs while it goes on. The core
// keeps the time of the last report and treats the profile as typing for a short grace period after
// it, so a tab or frame that stops reporting (navigated away, closed, crashed) cannot hold speech.

const TEXT_INPUT_TYPES = new Set(["", "text", "search", "email", "url", "tel", "password", "number"]);

export function isEditable(target) {
  if (!target || typeof target !== "object") return false;
  if (target.isContentEditable === true) return true;
  const tag = typeof target.tagName === "string" ? target.tagName.toUpperCase() : "";
  if (tag === "TEXTAREA") return true;
  if (tag === "INPUT") {
    // getAttribute avoids the .value-adjacent properties; type is not user input.
    const type = (typeof target.getAttribute === "function" ? target.getAttribute("type") : target.type) || "";
    return TEXT_INPUT_TYPES.has(String(type).toLowerCase());
  }
  return false;
}

export function createInputReporter({ report, now = () => Date.now(), minGapMs = 500 }) {
  let last = -Infinity;

  function handleEvent(evt) {
    if (!evt || (evt.type !== "input" && evt.type !== "keydown") || !isEditable(evt.target)) return;
    const t = now();
    if (t - last < minGapMs) return;
    last = t;
    report();
  }

  return { handleEvent };
}
