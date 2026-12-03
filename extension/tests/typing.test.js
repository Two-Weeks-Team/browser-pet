import test from "node:test";
import assert from "node:assert/strict";
import { createTypingTracker } from "../lib/typing.js";

function fakeTimers() {
  let now = 0;
  let seq = 0;
  const timers = new Map();
  return {
    set(fn, ms) {
      const id = ++seq;
      timers.set(id, { fn, at: now + ms });
      return id;
    },
    clear(id) {
      timers.delete(id);
    },
    run(ms) {
      now += ms;
      for (const [id, t] of [...timers]) {
        if (t.at <= now) {
          timers.delete(id);
          t.fn();
        }
      }
    },
  };
}

const input = () => ({ tagName: "INPUT", isContentEditable: false, get value() { throw new Error("read value"); } });

test("typing tracker never reads value", () => {
  const target = input();
  const calls = [];
  const timers = fakeTimers();
  const t = createTypingTracker({ onChange: (v) => calls.push(v), setTimer: timers.set, clearTimer: timers.clear });
  t.handleEvent({ type: "input", target });
  timers.run(2000);
  assert.deepEqual(calls, [true, false]);
});

test("ignores non-editable targets", () => {
  const calls = [];
  const timers = fakeTimers();
  const t = createTypingTracker({ onChange: (v) => calls.push(v), setTimer: timers.set, clearTimer: timers.clear });
  t.handleEvent({ type: "keydown", target: { tagName: "DIV", isContentEditable: false } });
  t.handleEvent({ type: "input", target: null });
  timers.run(5000);
  assert.deepEqual(calls, []);
});

test("contenteditable and textarea count; repeated keys extend the idle window", () => {
  const calls = [];
  const timers = fakeTimers();
  const t = createTypingTracker({ onChange: (v) => calls.push(v), setTimer: timers.set, clearTimer: timers.clear });
  t.handleEvent({ type: "keydown", target: { tagName: "DIV", isContentEditable: true } });
  timers.run(1500);
  t.handleEvent({ type: "keydown", target: { tagName: "TEXTAREA", isContentEditable: false } });
  timers.run(1500);
  assert.deepEqual(calls, [true]);
  timers.run(600);
  assert.deepEqual(calls, [true, false]);
});

test("focusout ends typing at once; focusin alone does not start it", () => {
  const calls = [];
  const timers = fakeTimers();
  const t = createTypingTracker({ onChange: (v) => calls.push(v), setTimer: timers.set, clearTimer: timers.clear });
  t.handleEvent({ type: "focusin", target: input() });
  assert.deepEqual(calls, []);
  t.handleEvent({ type: "input", target: input() });
  t.handleEvent({ type: "focusout", target: input() });
  assert.deepEqual(calls, [true, false]);
  timers.run(5000);
  assert.deepEqual(calls, [true, false]);
});

test("non-text input types such as checkbox are ignored", () => {
  const calls = [];
  const timers = fakeTimers();
  const t = createTypingTracker({ onChange: (v) => calls.push(v), setTimer: timers.set, clearTimer: timers.clear });
  t.handleEvent({ type: "input", target: { tagName: "INPUT", type: "checkbox", isContentEditable: false } });
  assert.deepEqual(calls, []);
});
