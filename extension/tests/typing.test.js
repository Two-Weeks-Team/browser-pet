import test from "node:test";
import assert from "node:assert/strict";
import { createInputReporter } from "../lib/typing.js";

function setup(minGapMs = 500) {
  let now = 0;
  const reports = [];
  const r = createInputReporter({ report: () => reports.push(now), now: () => now, minGapMs });
  return { r, reports, advance: (ms) => (now += ms) };
}

const input = (type) => ({
  tagName: "INPUT",
  isContentEditable: false,
  getAttribute: (name) => (name === "type" ? type ?? null : null),
  get value() {
    throw new Error("read value");
  },
});

test("an input event in a text field is reported, and the value is never read", () => {
  const { r, reports } = setup();
  r.handleEvent({ isTrusted: true, type: "input", target: input() });
  assert.deepEqual(reports, [0]);
});

test("non-editable targets are ignored", () => {
  const { r, reports } = setup();
  r.handleEvent({ isTrusted: true, type: "keydown", target: { tagName: "DIV", isContentEditable: false } });
  r.handleEvent({ isTrusted: true, type: "input", target: null });
  assert.deepEqual(reports, []);
});

test("contenteditable and textarea count", () => {
  const { r, reports, advance } = setup();
  r.handleEvent({ isTrusted: true, type: "keydown", target: { tagName: "DIV", isContentEditable: true } });
  advance(600);
  r.handleEvent({ isTrusted: true, type: "keydown", target: { tagName: "TEXTAREA", isContentEditable: false } });
  assert.deepEqual(reports, [0, 600]);
});

test("focus changes alone are not typing", () => {
  const { r, reports } = setup();
  r.handleEvent({ isTrusted: true, type: "focusin", target: input() });
  r.handleEvent({ isTrusted: true, type: "focusout", target: input() });
  assert.deepEqual(reports, []);
});

test("non-text input types such as checkbox are ignored", () => {
  const { r, reports } = setup();
  r.handleEvent({ isTrusted: true, type: "input", target: input("checkbox") });
  r.handleEvent({ isTrusted: true, type: "input", target: input("range") });
  assert.deepEqual(reports, []);
});

test("reports are spaced by at least minGapMs while typing continues", () => {
  const { r, reports, advance } = setup(500);
  for (let i = 0; i < 12; i++) {
    r.handleEvent({ isTrusted: true, type: "keydown", target: input("text") });
    advance(100);
  }
  // keys at 0..1100 ms: reported at 0, 500 and 1000
  assert.deepEqual(reports, [0, 500, 1000]);
});

// Each report says how long ago the input it stands for happened, so the core can count the
// 2 s window from the real last input. `inputs` keeps the input times the reports stand for.
function setupTimers(minGapMs = 500) {
  let now = 0;
  const inputs = [];
  let pending = null; // { at, fn }
  const r = createInputReporter({
    report: (ageMs = 0) => inputs.push(now - ageMs),
    now: () => now,
    minGapMs,
    setTimer: (fn, ms) => {
      pending = { at: now + ms, fn };
      return pending;
    },
    clearTimer: (h) => {
      if (pending === h) pending = null;
    },
  });
  const advance = (ms) => {
    const end = now + ms;
    while (pending && pending.at <= end) {
      const p = pending;
      pending = null;
      now = p.at;
      p.fn();
    }
    now = end;
  };
  return { r, inputs, advance };
}

test("the last input inside the gap is still reported when the gap ends, with its real time", () => {
  const { r, inputs, advance } = setupTimers(500);
  r.handleEvent({ isTrusted: true, type: "keydown", target: input("text") }); // 0: reported now
  advance(430);
  r.handleEvent({ isTrusted: true, type: "keydown", target: input("text") }); // 430: inside the gap
  advance(2000);
  assert.deepEqual(inputs, [0, 430]);
});

test("a key after the gap is reported at once and nothing trails it", () => {
  const { r, inputs, advance } = setupTimers(500);
  r.handleEvent({ isTrusted: true, type: "keydown", target: input("text") });
  advance(700);
  r.handleEvent({ isTrusted: true, type: "keydown", target: input("text") });
  advance(2000);
  assert.deepEqual(inputs, [0, 700]);
});

test("steady typing reports at most once per gap and always ends with the last key", () => {
  const { r, inputs, advance } = setupTimers(500);
  for (let i = 0; i < 12; i++) {
    r.handleEvent({ isTrusted: true, type: "keydown", target: input("text") });
    advance(100);
  }
  advance(2000);
  // keys at 0..1100 ms; reports at 0, 500, 1000 and 1500 stand for the keys at 0, 400, 900 and 1100
  assert.deepEqual(inputs, [0, 400, 900, 1100]);
});

test("events a page script makes (isTrusted false) are not typing", () => {
  const { r, reports } = setup();
  r.handleEvent({ isTrusted: false, type: "input", target: input() });
  r.handleEvent({ type: "keydown", target: input() }); // no isTrusted at all: not known to be the user
  assert.deepEqual(reports, []);
});
