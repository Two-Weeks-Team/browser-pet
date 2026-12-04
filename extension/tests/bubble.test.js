import test from "node:test";
import assert from "node:assert/strict";
import { bubbleModel } from "../lib/bubble.js";

test("bubble keeps markup as text and drops javascript links", () => {
  const m = bubbleModel({ text: "<img src=x onerror=1>", links: [{ url: "javascript:1", title: "a" }, { url: "https://a.example/", title: "b" }] });
  assert.equal(m.text, "<img src=x onerror=1>");
  assert.deepEqual(m.links, [{ url: "https://a.example/", title: "b" }]);
});

test("text is a string cut to 500 characters", () => {
  assert.equal(bubbleModel({ text: "가".repeat(600) }).text.length, 500);
  assert.equal(bubbleModel({ text: 42 }).text, "42");
  assert.equal(bubbleModel({}).text, "");
  assert.equal(bubbleModel(null).text, "");
});

test("links: http(s) only, at most 5, odd shapes dropped", () => {
  const links = [
    { url: " JavaScript:alert(1)", title: "x" },
    { url: "data:text/html,hi", title: "x" },
    { url: "HTTP://A.example/", title: "caps" },
    "https://not-an-object.example/",
    { url: "not a url", title: "x" },
    { url: "https://b.example/", title: 7 },
    ...Array.from({ length: 6 }, (_, i) => ({ url: `https://c.example/${i}`, title: `c${i}` })),
  ];
  const m = bubbleModel({ text: "t", links });
  assert.equal(m.links.length, 5);
  assert.deepEqual(m.links[0], { url: "http://a.example/", title: "caps" });
  assert.deepEqual(m.links[1], { url: "https://b.example/", title: "7" });
  assert.ok(m.links.every((l) => /^https?:/.test(l.url)));
});

test("link without title shows its url", () => {
  assert.deepEqual(bubbleModel({ links: [{ url: "https://a.example/x" }] }).links, [{ url: "https://a.example/x", title: "https://a.example/x" }]);
});
