// Pure cat state transitions. The content script renders whatever this returns.

export const STATES = ["idle", "recording", "not_recording", "bubble", "dot"];
const BASE_STATES = new Set(["idle", "recording", "not_recording"]);
export const BUBBLE_MS = 8000;

export function init() {
  return { name: "idle", base: "idle", text: null, links: [], utteranceId: null, hiddenUntil: 0, waitingDot: null };
}

function withMessage(state, name, event) {
  return {
    ...state,
    name,
    text: typeof event.text === "string" ? event.text : String(event.text ?? ""),
    links: Array.isArray(event.links) ? event.links : [],
    utteranceId: event.utterance_id ?? null,
  };
}

export function reduce(state, event) {
  if (!event || typeof event !== "object") return state;
  switch (event.type) {
    case "speak":
      return withMessage(state, "bubble", event);
    case "dot":
      // A bubble on screen stays; the dot waits and shows when the bubble closes (the latest one wins).
      if (state.name === "bubble") {
        const { text, links, utteranceId } = withMessage(state, "dot", event);
        return { ...state, waitingDot: { text, links, utteranceId } };
      }
      return withMessage(state, "dot", event);
    case "cat_state": {
      if (!BASE_STATES.has(event.state)) return state;
      if (state.name === "bubble" || state.name === "dot") return { ...state, base: event.state };
      return { ...state, name: event.state, base: event.state };
    }
    case "bubble_timeout":
    case "bubble_close": {
      if (state.name !== "bubble") return state;
      if (event.type === "bubble_timeout" && event.utterance_id != null && event.utterance_id !== state.utteranceId) {
        return state;
      }
      const w = state.waitingDot;
      if (w) return { ...state, name: "dot", text: w.text, links: w.links, utteranceId: w.utteranceId, waitingDot: null };
      return { ...state, name: state.base, text: null, links: [], utteranceId: null };
    }
    case "cat_click":
      if (state.name !== "dot") return state;
      return { ...state, name: "bubble" };
    default:
      return state;
  }
}
