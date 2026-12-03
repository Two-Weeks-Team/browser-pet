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
  r.handleEvent({ type: "input", target: input() });
  assert.deepEqual(reports, [0]);
});

test("non-editable targets are ignored", () => {
  const { r, reports } = setup();
  r.handleEvent({ type: "keydown", target: { tagName: "DIV", isContentEditable: false } });
  r.handleEvent({ type: "input", target: null });
  assert.deepEqual(reports, []);
});

test("contenteditable and textarea count", () => {
  const { r, reports, advance } = setup();
  r.handleEvent({ type: "keydown", target: { tagName: "DIV", isContentEditable: true } });
  advance(600);
  r.handleEvent({ type: "keydown", target: { tagName: "TEXTAREA", isContentEditable: false } });
  assert.deepEqual(reports, [0, 600]);
});

test("focus changes alone are not typing", () => {
  const { r, reports } = setup();
  r.handleEvent({ type: "focusin", target: input() });
  r.handleEvent({ type: "focusout", target: input() });
  assert.deepEqual(reports, []);
});

test("non-text input types such as checkbox are ignored", () => {
  const { r, reports } = setup();
  r.handleEvent({ type: "input", target: input("checkbox") });
  r.handleEvent({ type: "input", target: input("range") });
  assert.deepEqual(reports, []);
});

test("reports are spaced by at least minGapMs while typing continues", () => {
  const { r, reports, advance } = setup(500);
  for (let i = 0; i < 12; i++) {
    r.handleEvent({ type: "keydown", target: input("text") });
    advance(100);
  }
  // keys at 0..1100 ms: reported at 0, 500 and 1000
  assert.deepEqual(reports, [0, 500, 1000]);
});
