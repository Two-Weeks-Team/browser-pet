import test from "node:test";
import assert from "node:assert/strict";
import { STATES, init, reduce, sameView } from "../lib/cat_state.js";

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
  s = reduce(s, { type: "cat_click" });
  assert.deepEqual([s.name, s.text], ["bubble", "t"]);
  assert.deepEqual(s.links, [{ url: "https://a.example/", title: "a" }]);
});

test("unknown cat_state ignored", () => assert.equal(reduce(init(), { type: "cat_state", state: "dance" }).name, "idle"));

test("not_recording then speak becomes bubble, timeout returns to not_recording", () => {
  let s = reduce(init(), { type: "cat_state", state: "not_recording" });
  assert.equal(s.name, "not_recording");
  s = reduce(s, { type: "speak", text: "t", links: [], utterance_id: 3 });
  assert.equal(s.name, "bubble");
  assert.equal(reduce(s, { type: "bubble_timeout" }).name, "not_recording");
});

test("cat_state while bubble keeps bubble and updates the base", () => {
  let s = reduce(init(), { type: "speak", text: "t", links: [], utterance_id: 4 });
  s = reduce(s, { type: "cat_state", state: "not_recording" });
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
  assert.equal(reduce(s, { type: "cat_click" }), s);
  assert.equal(reduce(s, { type: "nope" }), s);
  assert.equal(reduce(s, null), s);
});

test("cat_state with bubble or dot names is ignored (needs text)", () => {
  assert.equal(reduce(init(), { type: "cat_state", state: "bubble" }).name, "idle");
});

test("a dot that arrives while a bubble is open waits and shows when the bubble closes", () => {
  let s = reduce(init(), { type: "speak", text: "first", links: [], utterance_id: 1 });
  s = reduce(s, { type: "dot", text: "second", links: [{ url: "https://a.example/2", title: "2" }], utterance_id: 2 });
  assert.equal(s.name, "bubble");
  assert.equal(s.utteranceId, 1);
  assert.equal(s.text, "first");
  s = reduce(s, { type: "bubble_timeout", utterance_id: 1 });
  assert.equal(s.name, "dot");
  assert.equal(s.utteranceId, 2);
  assert.equal(s.text, "second");
  s = reduce(s, { type: "cat_click" });
  assert.equal(s.name, "bubble");
  assert.equal(s.utteranceId, 2);
  s = reduce(s, { type: "bubble_timeout", utterance_id: 2 });
  assert.equal(s.name, "idle");
});

test("a waiting dot survives a stale timeout and a newer bubble", () => {
  let s = reduce(init(), { type: "speak", text: "first", links: [], utterance_id: 1 });
  s = reduce(s, { type: "dot", text: "second", links: [], utterance_id: 2 });
  s = reduce(s, { type: "bubble_timeout", utterance_id: 0 });
  assert.equal(s.name, "bubble");
  s = reduce(s, { type: "speak", text: "third", links: [], utterance_id: 3 });
  s = reduce(s, { type: "bubble_timeout", utterance_id: 3 });
  assert.equal(s.name, "dot");
  assert.equal(s.utteranceId, 2);
});

test("every dot that waits behind a bubble is kept; the one dot shown stands for all of them", () => {
  let s = reduce(init(), { type: "speak", text: "first", links: [], utterance_id: 1 });
  s = reduce(s, { type: "dot", text: "a", links: [], utterance_id: 2 });
  s = reduce(s, { type: "dot", text: "b", links: [], utterance_id: 3 });
  assert.deepEqual(s.ids, [1]); // the open bubble is still only the first utterance
  s = reduce(s, { type: "bubble_timeout", utterance_id: 1 });
  assert.equal(s.name, "dot");
  assert.equal(s.utteranceId, 3); // the latest text is the one shown
  assert.equal(s.text, "b");
  assert.deepEqual(s.ids, [2, 3]);
  s = reduce(s, { type: "cat_click" });
  assert.equal(s.name, "bubble");
  assert.deepEqual(s.ids, [2, 3]); // opening the dot shows every waiting candidate
  s = reduce(s, { type: "bubble_timeout", utterance_id: 3 });
  assert.equal(s.name, "idle");
  assert.deepEqual(s.ids, []);
});

test("a dot that arrives while a dot is drawn joins it instead of replacing it", () => {
  let s = reduce(init(), { type: "dot", text: "a", links: [], utterance_id: 2 });
  s = reduce(s, { type: "dot", text: "b", links: [], utterance_id: 3 });
  assert.equal(s.name, "dot");
  assert.equal(s.text, "b");
  assert.deepEqual(s.ids, [2, 3]);
  s = reduce(s, { type: "dot", text: "b again", links: [], utterance_id: 3 }); // a repeat adds nothing
  assert.deepEqual(s.ids, [2, 3]);
});

test("a new bubble stands for itself only, and keeps dots that were waiting", () => {
  let s = reduce(init(), { type: "speak", text: "first", links: [], utterance_id: 1 });
  s = reduce(s, { type: "dot", text: "a", links: [], utterance_id: 2 });
  s = reduce(s, { type: "speak", text: "second", links: [], utterance_id: 4 });
  assert.deepEqual(s.ids, [4]);
  s = reduce(s, { type: "bubble_close" });
  assert.deepEqual([s.name, s.ids], ["dot", [2]]);
});

test("closing the bubble by hand also brings out a waiting dot", () => {
  let s = reduce(init(), { type: "speak", text: "first", links: [], utterance_id: 1 });
  s = reduce(s, { type: "dot", text: "second", links: [], utterance_id: 2 });
  s = reduce(s, { type: "bubble_close" });
  assert.equal(s.name, "dot");
  assert.equal(s.utteranceId, 2);
});

test("a dot that only waits behind the bubble leaves what is on screen unchanged", () => {
  const before = reduce(init(), { type: "speak", text: "first", links: [{ url: "https://a.example/", title: "a" }],
                                  utterance_id: 1 });
  const after = reduce(before, { type: "dot", text: "second", links: [], utterance_id: 2 });
  assert.notEqual(after, before);
  assert.equal(sameView(before, after), true); // the bubble and its links stay as they are
  assert.equal(sameView(after, reduce(after, { type: "bubble_close" })), false);
  assert.equal(sameView(before, reduce(before, { type: "speak", text: "other", links: [], utterance_id: 3 })), false);
});

const run = (s, ...events) => events.reduce(reduce, s);

test("a drawn dot stays through a new bubble and comes back when that bubble closes", () => {
  const s = run(
    init(),
    { type: "speak", utterance_id: 1, text: "old" },
    { type: "dot", utterance_id: 2, text: "first" },
    { type: "dot", utterance_id: 3, text: "second" },
    { type: "bubble_close" },
  );
  assert.equal(s.name, "dot");
  assert.deepEqual(s.ids, [2, 3]);
  const bubble = reduce(s, { type: "speak", utterance_id: 4, text: "new" });
  assert.equal(bubble.name, "bubble");
  assert.deepEqual(bubble.ids, [4]); // the new bubble acknowledges only itself
  const after = reduce(bubble, { type: "bubble_close" });
  assert.equal(after.name, "dot");
  assert.deepEqual(after.ids, [2, 3]);
  const opened = reduce(after, { type: "cat_click" });
  assert.equal(opened.name, "bubble");
  assert.deepEqual(opened.ids, [2, 3]);
});

test("a drawn dot that a new bubble covers gathers dots that arrive meanwhile", () => {
  const s = run(
    init(),
    { type: "dot", utterance_id: 2, text: "first" },
    { type: "speak", utterance_id: 4, text: "new" },
    { type: "dot", utterance_id: 5, text: "later" },
    { type: "bubble_timeout", utterance_id: 4 },
  );
  assert.equal(s.name, "dot");
  assert.deepEqual(s.ids, [2, 5]);
  assert.equal(s.text, "later");
});

test("a dot opened by a click is not kept once a newer bubble replaces it", () => {
  const s = run(
    init(),
    { type: "dot", utterance_id: 2, text: "first" },
    { type: "cat_click" },
    { type: "speak", utterance_id: 4, text: "new" },
    { type: "bubble_close" },
  );
  assert.equal(s.name, "idle");
  assert.deepEqual(s.ids, []);
});
