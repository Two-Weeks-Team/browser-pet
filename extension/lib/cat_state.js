// Pure cat state transitions. The content script renders whatever this returns.

export const STATES = ["idle", "recording", "not_recording", "bubble", "dot"];
const BASE_STATES = new Set(["idle", "recording", "not_recording"]);
export const BUBBLE_MS = 8000;

export function init() {
  return {
    name: "idle",
    base: "idle",
    text: null,
    links: [],
    utteranceId: null,
    ids: [], // every utterance the bubble or dot on screen stands for
    hiddenUntil: 0,
    waitingDots: [], // dots that arrived while a bubble was open, oldest first
  };
}

function message(event) {
  return {
    text: typeof event.text === "string" ? event.text : String(event.text ?? ""),
    links: Array.isArray(event.links) ? event.links : [],
    utteranceId: event.utterance_id ?? null,
  };
}

const idsOf = (dots) => [...new Set(dots.map((d) => d.utteranceId).filter((id) => id != null))];

// One drawn dot stands for every dot it gathered; it shows the latest one's text when opened.
function showDots(state, dots) {
  const last = dots[dots.length - 1];
  return { ...state, name: "dot", text: last.text, links: last.links, utteranceId: last.utteranceId, ids: idsOf(dots),
           dots, waitingDots: [] };
}

export function reduce(state, event) {
  if (!event || typeof event !== "object") return state;
  switch (event.type) {
    case "speak": {
      const m = message(event);
      // A dot is kept until it is pressed: one on screen waits behind the new bubble, with any already
      // waiting, and comes back when the bubble closes.
      const drawn = state.name === "dot" ? state.dots || [] : [];
      return { ...state, name: "bubble", ...m, ids: idsOf([m]), dots: [],
               waitingDots: [...drawn, ...(state.waitingDots || [])] };
    }
    case "dot": {
      const m = message(event);
      // A bubble on screen stays; the dot waits and comes out when the bubble closes.
      if (state.name === "bubble") return { ...state, waitingDots: [...(state.waitingDots || []), m] };
      // A dot already drawn gathers the new one instead of losing what it stood for.
      const earlier = state.name === "dot" ? (state.dots || []).filter((d) => d.utteranceId !== m.utteranceId) : [];
      return showDots(state, [...earlier, m]);
    }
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
      const waiting = state.waitingDots || [];
      if (waiting.length) return showDots(state, waiting);
      return { ...state, name: state.base, text: null, links: [], utteranceId: null, ids: [], dots: [] };
    }
    case "cat_click":
      // Opening the dot shows it as a bubble that stands for every candidate the dot gathered.
      if (state.name !== "dot") return state;
      return { ...state, name: "bubble", dots: [] };
    default:
      return state;
  }
}

// True when the cat would draw the same thing for both states: a dot that only joins the waiting list
// must not redraw an open bubble, or a focused link in it would be replaced and lose focus.
export function sameView(a, b) {
  if (a === b) return true;
  if (!a || !b) return false;
  return a.name === b.name && a.text === b.text && a.utteranceId === b.utteranceId && a.links === b.links;
}
