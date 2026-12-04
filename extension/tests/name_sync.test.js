import test from "node:test";
import assert from "node:assert/strict";
import { createNameSync } from "../lib/name_sync.js";

function setup() {
  const shown = [];
  return { sync: createNameSync((name) => shown.push(name)), shown };
}

test("the stored name is shown until the user edits the field", () => {
  const { sync, shown } = setup();
  sync.stored("프로필 ab12");
  sync.input();
  sync.stored("프로필 ab12"); // the 5 s status refresh, after focus moved elsewhere
  assert.deepEqual(shown, ["프로필 ab12"]);
});

test("after a successful save the stored name is followed again", () => {
  const { sync, shown } = setup();
  sync.input();
  sync.saved("업무");
  sync.stored("개인"); // renamed from elsewhere later
  assert.deepEqual(shown, ["업무", "개인"]);
});

test("a failed save keeps the unsaved text", () => {
  const { sync, shown } = setup();
  sync.input();
  sync.failed();
  sync.stored("프로필 ab12");
  assert.deepEqual(shown, []);
});

test("an empty stored name changes nothing", () => {
  const { sync, shown } = setup();
  sync.stored("");
  sync.stored(undefined);
  assert.deepEqual(shown, []);
});
