import test from "node:test";
import assert from "node:assert/strict";
import { createBubbleGate } from "../lib/bubble_gate.js";

function setup(visible = true) {
  const log = [];
  const env = { visible };
  const gate = createBubbleGate({
    isVisible: () => env.visible,
    ack: (id) => log.push(["ack", id]),
    startTimer: () => log.push(["timer"]),
  });
  return { gate, log, env };
}

test("a bubble on a visible tab is acknowledged once and its timer starts", () => {
  const { gate, log } = setup(true);
  gate.entered(7);
  assert.deepEqual(log, [["ack", 7], ["timer"]]);
});

test("a bubble on a hidden tab waits until the tab is visible", () => {
  const { gate, log, env } = setup(false);
  gate.entered(7);
  assert.deepEqual(log, []);
  gate.visibilityChanged(); // still hidden
  assert.deepEqual(log, []);
  env.visible = true;
  gate.visibilityChanged();
  assert.deepEqual(log, [["ack", 7], ["timer"]]);
  gate.visibilityChanged(); // presented already
  assert.deepEqual(log, [["ack", 7], ["timer"]]);
});

test("a bubble replaced while hidden presents only the newest one", () => {
  const { gate, log, env } = setup(false);
  gate.entered(7);
  gate.entered(8);
  env.visible = true;
  gate.visibilityChanged();
  assert.deepEqual(log, [["ack", 8], ["timer"]]);
});

test("a bubble that left while hidden is never acknowledged", () => {
  const { gate, log, env } = setup(false);
  gate.entered(7);
  gate.left();
  env.visible = true;
  gate.visibilityChanged();
  assert.deepEqual(log, []);
});

test("the same utterance is acknowledged only once", () => {
  const { gate, log } = setup(true);
  gate.entered(7);
  gate.entered(7);
  assert.deepEqual(log, [["ack", 7], ["timer"], ["timer"]]);
});

test("after the cat is hidden on a site nothing is shown or acknowledged", () => {
  const { gate, log, env } = setup(false);
  gate.entered(7);
  gate.remove();
  env.visible = true;
  gate.visibilityChanged();
  gate.entered(8);
  assert.deepEqual(log, []);
  assert.equal(gate.removed, true);
});

test("after the cat is shown again, bubbles are presented as before", () => {
  const { gate, log } = setup(true);
  gate.remove();
  gate.entered(7);
  gate.restore();
  assert.equal(gate.removed, false);
  gate.entered(8);
  assert.deepEqual(log, [["ack", 8], ["timer"]]);
});

test("showing the cat again while a bubble is in its state presents that bubble again", () => {
  const { gate, log } = setup(true);
  gate.entered(7); // acknowledged, timer started
  gate.remove(); // hidden: the cat leaves the page with the bubble still in its state
  gate.restore(7);
  assert.deepEqual(log, [["ack", 7], ["timer"], ["timer"]]); // no second ack, but the timer runs again
});

test("a bubble that arrived while the cat was hidden is acknowledged when it is shown again", () => {
  const { gate, log } = setup(true);
  gate.remove();
  gate.entered(8);
  gate.restore(8);
  assert.deepEqual(log, [["ack", 8], ["timer"]]);
});

// ---- holding the dismissal timer while the pointer or keyboard focus is in the bubble ----

import { createBubbleHold } from "../lib/bubble_gate.js";

function holdSetup() {
  const log = [];
  const hold = createBubbleHold({ pause: () => log.push("pause"), resume: () => log.push("resume") });
  return { hold, log };
}

test("keyboard focus in the bubble holds the timer until focus leaves it", () => {
  const { hold, log } = holdSetup();
  hold.focusIn();
  assert.equal(hold.held, true);
  hold.focusOut(true); // moved to another link inside the bubble
  assert.deepEqual(log, ["pause"]);
  hold.focusOut(false);
  assert.deepEqual(log, ["pause", "resume"]);
  assert.equal(hold.held, false);
});

test("the pointer leaving does not resume the timer while focus is still inside", () => {
  const { hold, log } = holdSetup();
  hold.focusIn();
  hold.pointerEnter();
  hold.pointerLeave();
  assert.deepEqual(log, ["pause", "pause"]);
  hold.focusOut(false);
  assert.deepEqual(log, ["pause", "pause", "resume"]);
});

test("focus leaving does not resume the timer while the pointer is over the bubble", () => {
  const { hold, log } = holdSetup();
  hold.pointerEnter();
  hold.focusIn();
  hold.focusOut(false);
  assert.deepEqual(log, ["pause", "pause"]);
  hold.pointerLeave();
  assert.deepEqual(log, ["pause", "pause", "resume"]);
});

test("a bubble opened from a dot acknowledges every utterance it stands for, once", () => {
  const acks = [];
  const gate = createBubbleGate({ isVisible: () => true, ack: (id) => acks.push(id), startTimer: () => {} });
  gate.entered(3, [2, 3]);
  gate.entered(3, [2, 3]);
  assert.deepEqual(acks, [2, 3]);
});

test("a bubble that stands for several utterances waits for a hidden tab like any other", () => {
  const acks = [];
  let visible = false;
  const gate = createBubbleGate({ isVisible: () => visible, ack: (id) => acks.push(id), startTimer: () => {} });
  gate.entered(3, [2, 3]);
  assert.deepEqual(acks, []);
  visible = true;
  gate.visibilityChanged();
  assert.deepEqual(acks, [2, 3]);
});
