import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const PAGE_SIDE = ["../content/cat.js", "../content/input.js", "../lib/bubble.js", "../lib/typing.js", "../lib/cat_state.js", "../lib/bubble_gate.js", "../lib/profile.js", "../lib/name_sync.js", "../lib/log_notice.js", "../lib/panel_pick.js", "../sidepanel/sidepanel.js"];
const SINKS = ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "ev" + "al(", "new Function"];

test("no HTML string sinks in page-facing code", () => {
  for (const f of PAGE_SIDE) {
    const src = read(f);
    for (const sink of SINKS) {
      assert.equal(src.includes(sink), false, `${f} uses ${sink}`);
    }
  }
});

test("content script never reads form values", () => {
  const src = read("../content/cat.js") + read("../content/input.js") + read("../lib/typing.js").replace(/\/\/.*$/gm, "");
  assert.equal(/\.value\b/.test(src), false);
});

test("manifest: MV3, history optional only, no incognito, fixed key", () => {
  const m = JSON.parse(read("../manifest.json"));
  assert.equal(m.manifest_version, 3);
  assert.equal(m.incognito, "not_allowed");
  assert.deepEqual(m.optional_permissions, ["history"]);
  assert.equal(m.permissions.includes("history"), false);
  assert.deepEqual(m.permissions, ["nativeMessaging", "storage", "sidePanel"]);
  assert.match(m.key, /^[A-Za-z0-9+/=]{300,}$/);
  assert.match(m.version, /^\d+\.\d+\.\d+$/);
});

test("manifest: the typing script runs in every frame, the cat only in the top frame", () => {
  const m = JSON.parse(read("../manifest.json"));
  const cat = m.content_scripts.find((c) => c.js.includes("content/cat.js"));
  const input = m.content_scripts.find((c) => c.js.includes("content/input.js"));
  assert.equal(cat.all_frames ?? false, false);
  assert.equal(input.all_frames, true);
  assert.equal(input.match_about_blank, true);
});
