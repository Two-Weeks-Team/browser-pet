// Notices that the user is typing. It only notes that an event happened; it never reads
// what is typed (no .value, no key codes).
//
// Typing is reported as "input happened ageMs ago", at most once per minGapMs while it goes on. An
// input inside the gap is reported when the gap ends, with its age, so the last key always counts.
// The core keeps the time of the last input and treats the profile as typing for a short grace
// period after it, so a tab or frame that stops reporting (navigated away, closed, crashed) cannot
// hold speech.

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

export function createInputReporter({
  report,
  now = () => Date.now(),
  minGapMs = 500,
  setTimer = (fn, ms) => setTimeout(fn, ms),
  clearTimer = (h) => clearTimeout(h),
}) {
  let lastReport = -Infinity;
  let pendingInput = null; // time of the latest input not yet reported
  let timer = null;

  function flush() {
    timer = null;
    if (pendingInput == null) return;
    const t = now();
    const age = Math.max(0, Math.round(t - pendingInput));
    pendingInput = null;
    lastReport = t;
    report(age);
  }

  function handleEvent(evt) {
    if (!evt || (evt.type !== "input" && evt.type !== "keydown") || !isEditable(evt.target)) return;
    // Only the user's own input counts: an event a page script dispatches (isTrusted false) is not typing.
    if (evt.isTrusted !== true) return;
    const t = now();
    if (t - lastReport >= minGapMs) {
      if (timer != null) clearTimer(timer);
      timer = null;
      pendingInput = null;
      lastReport = t;
      report(0);
      return;
    }
    // Inside the gap: remember the input and report it when the gap ends, so the last key of a
    // burst always reaches the core and the 2 s window counts from it.
    pendingInput = t;
    if (timer == null) timer = setTimer(flush, lastReport + minGapMs - t);
  }

  return { handleEvent };
}
