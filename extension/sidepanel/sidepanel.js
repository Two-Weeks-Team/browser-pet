import { bubbleModel } from "../lib/bubble.js";
import { createNameSync } from "../lib/name_sync.js";
import { logNotice } from "../lib/log_notice.js";
import { panelKey } from "../lib/panel_pick.js";

const RULE_NAMES = {
  revisit: "다시 방문",
  related_pages: "관련 페이지",
  wiki_updated: "위키 갱신",
  feed_ready: "피드 결과 준비",
};
const OUTCOME_NAMES = { bubble: "말풍선", dot: "점 표시", drop: "버림", defer: "미룸" };
const REASON_NAMES = {
  ok: "말함",
  hourly_limit: "시간당 상한",
  no_evidence: "근거 없음",
  unknown_rule: "모르는 규칙",
  rule_disabled: "꺼진 규칙",
  quiet_site: "조용히 할 사이트",
  already_on_page: "이 페이지에서 이미 말함",
  duplicate: "같은 근거로 이미 말함",
  typing: "입력 중",
  stale: "입력이 길어져 버림",
};

const $ = (id) => document.getElementById(id);
const nameSync = createNameSync((name) => {
  $("profile-name").value = name;
});
$("profile-name").addEventListener("input", () => nameSync.input());

function fmtTime(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("ko-KR");
}

async function refreshStatus() {
  const st = await chrome.runtime.sendMessage({ type: "get_status" }).catch((e) => ({ lastError: String(e) }));
  const el = $("status");
  if (st && st.connected) {
    el.textContent = "코어에 연결되어 있어요.";
    el.className = "ok";
  } else {
    el.textContent = "코어에 연결되어 있지 않아요." + (st && st.lastError ? ` (${st.lastError})` : "");
    el.className = "bad";
  }
  if (st) nameSync.stored(st.profile_name);
}

// The window this panel belongs to: only a dot pressed in it is listed first here.
const ownKey = chrome.windows.getCurrent().then((w) => panelKey(w.id), () => null);

async function refreshLog() {
  // Opened from a dot: the rows it stood for come first, besides the 50 most recent.
  const key = await ownKey;
  const got = key ? await chrome.storage.session.get(key).catch(() => ({})) : {};
  const ids = (key && got[key]) || [];
  const reply = await chrome.runtime.sendMessage({ type: "get_log", limit: 50, ids }).catch(() => null);
  const list = $("log");
  if (!reply || reply.type !== "log") {
    list.replaceChildren();
    $("log-empty").hidden = false;
    $("log-empty").textContent = reply && reply.message ? reply.message : "기록을 불러오지 못했어요.";
    return;
  }
  const items = reply.rows.map((r) => {
    const li = document.createElement("li");
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = [
      ...(r.picked ? ["누른 점"] : []),
      fmtTime(r.ts),
      RULE_NAMES[r.rule] || r.rule,
      OUTCOME_NAMES[r.outcome] || r.outcome,
      REASON_NAMES[r.reason] || r.reason,
    ].join(" · ");
    li.append(meta);
    if (r.text) {
      const p = document.createElement("div");
      p.textContent = r.text;
      li.append(p);
    }
    const { links } = bubbleModel({ links: r.links });
    if (links.length) {
      const ul = document.createElement("ul");
      for (const l of links) {
        const a = document.createElement("a");
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = l.title;
        const item = document.createElement("li");
        item.append(a);
        ul.append(item);
      }
      li.append(ul);
    }
    const ev = document.createElement("div");
    ev.className = "meta";
    ev.textContent = "근거 ID: " + (r.evidence_ids.length ? r.evidence_ids.join(", ") : "없음");
    li.append(ev);
    return li;
  });
  list.replaceChildren(...items);
  const notice = logNotice({ count: items.length, truncated: reply.truncated === true });
  $("log-empty").hidden = notice.hidden;
  $("log-empty").textContent = notice.text;
}

async function refreshHidden() {
  const { hidden_sites = [] } = await chrome.storage.local.get("hidden_sites");
  const ul = $("hidden");
  ul.replaceChildren(
    ...hidden_sites.map((origin) => {
      const li = document.createElement("li");
      const span = document.createElement("span");
      span.textContent = origin + " ";
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "다시 보이기";
      b.addEventListener("click", async () => {
        const got = await chrome.storage.local.get("hidden_sites");
        await chrome.storage.local.set({ hidden_sites: (got.hidden_sites || []).filter((o) => o !== origin) });
        refreshHidden();
      });
      li.append(span, b);
      return li;
    }),
  );
  $("hidden-empty").hidden = hidden_sites.length > 0;
}

$("save-name").addEventListener("click", async () => {
  const name = $("profile-name").value.trim();
  if (!name) {
    $("name-result").textContent = "이름을 입력해 주세요.";
    return;
  }
  const r = await chrome.runtime.sendMessage({ type: "set_profile_name", name }).catch(() => null);
  if (r && r.ok) nameSync.saved(name);
  else nameSync.failed();
  $("name-result").textContent = r && r.ok ? "저장했어요." : "저장하지 못했어요.";
});

$("refresh").addEventListener("click", refreshLog);

$("history-perm").addEventListener("click", async () => {
  const out = $("history-result");
  try {
    const granted = await chrome.permissions.request({ permissions: ["history"] });
    const has = await chrome.permissions.contains({ permissions: ["history"] });
    out.textContent = granted ? "허용됨" : "거부됨";
    out.className = granted ? "ok" : "bad";
    await chrome.storage.local.set({ history_permission_check: { granted, has, at: new Date().toISOString() } });
  } catch (e) {
    out.textContent = "오류: " + (e && e.message ? e.message : String(e));
    out.className = "bad";
    await chrome.storage.local.set({ history_permission_check: { error: String(e && e.message ? e.message : e), at: new Date().toISOString() } });
  }
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.hidden_sites) refreshHidden();
  if (area === "session") ownKey.then((key) => key && changes[key] && refreshLog());
});

refreshStatus();
refreshLog();
refreshHidden();
setInterval(() => {
  refreshStatus();
  refreshLog();
}, 5000);
