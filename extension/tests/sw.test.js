// Loads the service worker with a fake `chrome` to check how it handles storage failures.
import test from "node:test";
import assert from "node:assert/strict";

let loads = 0;

function fakeChrome({ failGet = false, failSet = false } = {}) {
  const data = {};
  const listeners = { message: [] };
  const session = [];
  const ports = [];
  const on = (list) => ({ addListener: (f) => list && list.push(f) });
  const chrome = {
    runtime: {
      getManifest: () => ({ version: "0.1.0" }),
      getURL: path => `chrome-extension://fixture/${path}`,
      lastError: null,
      connectNative: () => {
        const port = {
          sent: [],
          postMessage: (m) => port.sent.push(m),
          onMessage: on([]),
          onDisconnect: on([]),
        };
        ports.push(port);
        return port;
      },
      onMessage: on(listeners.message),
      onStartup: on(),
      onInstalled: on(),
    },
    storage: {
      local: {
        get: async (keys) => {
          if (failGet) throw new Error("storage get failed");
          return Object.fromEntries(keys.filter((k) => k in data).map((k) => [k, data[k]]));
        },
        set: async (obj) => {
          if (failSet) throw new Error("storage set failed");
          Object.assign(data, obj);
        },
      },
      session: { set: async (obj) => session.push(obj) },
    },
    tabs: { onRemoved: on(), onUpdated: on(), sendMessage: async () => {}, query: async () => [] },
    sidePanel: { setPanelBehavior: async () => {}, open: async () => {} },
  };
  return { chrome, listeners, session, ports };
}

async function loadServiceWorker(opts) {
  const fake = fakeChrome(opts);
  const timers = [];
  const realSetTimeout = globalThis.setTimeout;
  globalThis.chrome = fake.chrome;
  globalThis.setTimeout = (fn, ms) => {
    timers.push(ms);
    return timers.length;
  };
  const unhandled = [];
  const onUnhandled = (e) => unhandled.push(e);
  process.on("unhandledRejection", onUnhandled);
  try {
    await import(`../sw.js?load=${++loads}`);
    for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r));
  } finally {
    globalThis.setTimeout = realSetTimeout;
  }
  const done = () => process.off("unhandledRejection", onUnhandled);
  return { ...fake, timers, unhandled, done };
}

function ask(sw, msg) {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error(`no response to ${msg.type}`)), 500);
    const keep = sw.listeners.message[0](msg, {}, (r) => {
      clearTimeout(t);
      resolve(r);
    });
    assert.equal(keep, true);
  });
}

test("a failing profile read schedules a reconnect and reports the error", async () => {
  const sw = await loadServiceWorker({ failGet: true });
  try {
    assert.deepEqual(sw.unhandled, []);
    assert.deepEqual(sw.timers, [1000]); // first backoff step
    assert.equal(sw.ports.length, 0);
    assert.match(String(sw.session.at(-1)?.core_status?.lastError), /storage get failed/);
  } finally {
    sw.done();
  }
});

test("a failing name save still answers the side panel", async () => {
  const sw = await loadServiceWorker({ failSet: true });
  try {
    const reply = await ask(sw, { type: "set_profile_name", name: "업무" });
    assert.equal(reply.ok, false);
    assert.match(reply.error, /storage set failed/);
  } finally {
    sw.done();
  }
});

test("a failing status read still answers the side panel", async () => {
  const sw = await loadServiceWorker({ failGet: true });
  try {
    const reply = await ask(sw, { type: "get_status" });
    assert.equal(reply.connected, false);
    assert.match(String(reply.lastError), /storage get failed/);
  } finally {
    sw.done();
  }
});

test("with working storage the worker connects and says hello", async () => {
  const sw = await loadServiceWorker();
  try {
    assert.deepEqual(sw.unhandled, []);
    assert.equal(sw.ports.length, 1);
    assert.equal(sw.ports[0].sent[0].type, "hello");
    const reply = await ask(sw, { type: "set_profile_name", name: "업무" });
    assert.deepEqual(reply, { ok: true });
  } finally {
    sw.done();
  }
});

test("a failing storage write while opening the panel still answers the page", async () => {
  const sw = await loadServiceWorker({ failSet: true });
  try {
    const reply = await new Promise((resolve, reject) => {
      const t = setTimeout(() => reject(new Error("no response to open_panel")), 500);
      sw.listeners.message[0]({ type: "open_panel" }, { tab: { id: 3 } }, (r) => {
        clearTimeout(t);
        resolve(r);
      });
    });
    assert.equal(reply.ok, false);
  } finally {
    sw.done();
  }
});

test("an input report passes its age to the core, and only a sane age", async () => {
  const sw = await loadServiceWorker();
  try {
    const port = sw.ports[0];
    const tab = { tab: { id: 4 } };
    sw.listeners.message[0]({ type: "input", age_ms: 430 }, tab, () => {});
    sw.listeners.message[0]({ type: "input" }, tab, () => {});
    sw.listeners.message[0]({ type: "input", age_ms: "x" }, tab, () => {});
    sw.listeners.message[0]({ type: "input", age_ms: -3 }, tab, () => {});
    const inputs = port.sent.filter((m) => m.type === "input");
    assert.deepEqual(inputs, [
      { type: "input", tab_id: 4, age_ms: 430 },
      { type: "input", tab_id: 4 },
      { type: "input", tab_id: 4 },
      { type: "input", tab_id: 4 },
    ]);
  } finally {
    sw.done();
  }
});

test("opening the panel from a dot keeps the dot's ids for that window's panel; get_log asks the core for them", async () => {
  const sw = await loadServiceWorker();
  try {
    const listen = sw.listeners.message[0];
    const pinned = () => sw.session.filter((o) => Object.keys(o).some((k) => k.startsWith("panel_ids")));
    listen({ type: "open_panel", ids: [8, 9, 8, "x", -1, 1.5, true] }, { tab: { id: 3, windowId: 7 } }, () => {});
    listen({ type: "open_panel", ids: [5] }, { tab: { id: 4, windowId: 11 } }, () => {}); // another window
    assert.deepEqual(pinned(), [{ "panel_ids:7": [8, 9] }, { "panel_ids:11": [5] }]);
    listen({ type: "open_panel" }, { tab: { id: 3, windowId: 7 } }, () => {}); // not from a dot: nothing pinned
    assert.deepEqual(pinned().at(-1), { "panel_ids:7": [] });
    listen({ type: "get_log", limit: 50, ids: [9, "y"] }, {}, () => {});
    listen({ type: "get_log", limit: 50 }, {}, () => {});
    const asks = sw.ports[0].sent.filter((m) => m.type === "get_log").map(({ req_id, ...m }) => m);
    assert.deepEqual(asks, [
      { type: "get_log", limit: 50, ids: [9] },
      { type: "get_log", limit: 50 },
    ]);
  } finally {
    sw.done();
  }
});
