import test from "node:test";
import assert from "node:assert/strict";
import { STATES, init, reduce } from "../lib/pet_state.js";

test("states list", () => assert.deepEqual(STATES, ["idle", "recording", "not_recording", "bubble", "dot"]));

test("speak shows bubble then times out", () => {
  let s = reduce(init(), { type: "speak", text: "t", links: [], utterance_id: 1 });
  assert.equal(s.name, "bubble");
  assert.equal(s.utteranceId, 1);
  assert.equal(reduce(s, { type: "bubble_timeout" }).name, "idle");
});

test("dot opens as bubble on click with same text", () => {
  let s = reduce(init(), { type: "dot", text: "t", links: [{ url: "https://a.example/", title: "a" }], utterance_id: 2 });
  assert.equal(s.name, "dot");
  s = reduce(s, { type: "pet_click" });
  assert.deepEqual([s.name, s.text], ["bubble", "t"]);
  assert.deepEqual(s.links, [{ url: "https://a.example/", title: "a" }]);
});

test("unknown pet_state ignored", () => assert.equal(reduce(init(), { type: "pet_state", state: "dance" }).name, "idle"));

test("not_recording then speak becomes bubble, timeout returns to not_recording", () => {
  let s = reduce(init(), { type: "pet_state", state: "not_recording" });
  assert.equal(s.name, "not_recording");
  s = reduce(s, { type: "speak", text: "t", links: [], utterance_id: 3 });
  assert.equal(s.name, "bubble");
  assert.equal(reduce(s, { type: "bubble_timeout" }).name, "not_recording");
});

test("pet_state while bubble keeps bubble and updates the base", () => {
  let s = reduce(init(), { type: "speak", text: "t", links: [], utterance_id: 4 });
  s = reduce(s, { type: "pet_state", state: "not_recording" });
  assert.equal(s.name, "bubble");
  assert.equal(reduce(s, { type: "bubble_timeout" }).name, "not_recording");
});

test("stale timeout for an older bubble is ignored", () => {
  let s = reduce(init(), { type: "speak", text: "a", links: [], utterance_id: 5 });
  s = reduce(s, { type: "speak", text: "b", links: [], utterance_id: 6 });
  assert.equal(reduce(s, { type: "bubble_timeout", utterance_id: 5 }).name, "bubble");
  assert.equal(reduce(s, { type: "bubble_timeout", utterance_id: 6 }).name, "idle");
});

test("click on idle and unknown events leave state alone", () => {
  const s = init();
  assert.equal(reduce(s, { type: "pet_click" }), s);
  assert.equal(reduce(s, { type: "nope" }), s);
  assert.equal(reduce(s, null), s);
});

test("pet_state with bubble or dot names is ignored (needs text)", () => {
  assert.equal(reduce(init(), { type: "pet_state", state: "bubble" }).name, "idle");
});
