import test from "node:test";
import assert from "node:assert/strict";
import { logNotice } from "../lib/log_notice.js";

test("an empty log says there is nothing yet", () => {
  assert.deepEqual(logNotice({ count: 0, truncated: false }), { hidden: false, text: "아직 기록이 없어요." });
});

test("a full log shows no notice", () => {
  assert.equal(logNotice({ count: 3, truncated: false }).hidden, true);
});

test("a log with rows left out says so, even when no row could be shown", () => {
  assert.deepEqual(logNotice({ count: 2, truncated: true }), { hidden: false, text: "일부 기록을 생략했어요." });
  assert.deepEqual(logNotice({ count: 0, truncated: true }), { hidden: false, text: "일부 기록을 생략했어요." });
});
