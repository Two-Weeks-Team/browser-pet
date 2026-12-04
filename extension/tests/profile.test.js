import test from "node:test";
import assert from "node:assert/strict";
import { createProfileStore } from "../lib/profile.js";

// chrome.storage.local stand-in whose reads and writes yield, like the real async API.
function fakeStorage(initial = {}) {
  const data = { ...initial };
  const tick = () => new Promise((r) => setTimeout(r, 1));
  return {
    data,
    async get(keys) {
      await tick();
      const out = {};
      for (const k of keys) if (k in data) out[k] = data[k];
      return out;
    },
    async set(items) {
      await tick();
      Object.assign(data, items);
    },
  };
}

test("concurrent first calls share one profile id", async () => {
  let n = 0;
  const storage = fakeStorage();
  const store = createProfileStore(storage, () => `id-${++n}-xxxx`);
  const [a, b, c] = await Promise.all([store.get(), store.get(), store.get()]);
  assert.equal(a.profile_id, b.profile_id);
  assert.equal(b.profile_id, c.profile_id);
  assert.equal(storage.data.profile_id, a.profile_id);
  assert.equal(n, 1);
});

test("existing id is kept and a missing name is filled in", async () => {
  const storage = fakeStorage({ profile_id: "abcd1234" });
  const store = createProfileStore(storage, () => "never");
  const p = await store.get();
  assert.deepEqual(p, { profile_id: "abcd1234", profile_name: "프로필 abcd" });
  assert.equal(storage.data.profile_name, "프로필 abcd");
});

test("a renamed profile is read fresh, not from a cache", async () => {
  const storage = fakeStorage({ profile_id: "abcd1234", profile_name: "업무" });
  const store = createProfileStore(storage, () => "never");
  assert.equal((await store.get()).profile_name, "업무");
  await storage.set({ profile_name: "개인" });
  assert.equal((await store.get()).profile_name, "개인");
});
