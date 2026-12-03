// Detects that the user is typing. It only notes that an event happened; it never reads
// what is typed (no .value, no key codes).

const TEXT_INPUT_TYPES = new Set(["", "text", "search", "email", "url", "tel", "password", "number"]);

function isEditable(target) {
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

export function createTypingTracker({ onChange, idleMs = 2000, setTimer = setTimeout, clearTimer = clearTimeout }) {
  let typing = false;
  let timer = null;

  function set(value) {
    if (value === typing) return;
    typing = value;
    onChange(value);
  }

  function stop() {
    if (timer !== null) {
      clearTimer(timer);
      timer = null;
    }
    set(false);
  }

  function handleEvent(evt) {
    if (!evt || !isEditable(evt.target)) return;
    switch (evt.type) {
      case "input":
      case "keydown":
        set(true);
        if (timer !== null) clearTimer(timer);
        timer = setTimer(() => {
          timer = null;
          set(false);
        }, idleMs);
        break;
      case "focusout":
        stop();
        break;
      case "focusin":
      default:
        break;
    }
  }

  return { handleEvent, isTyping: () => typing };
}
