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

const memoryErrors = {
  capture_excluded: "이 페이지는 저장할 수 없어요.",
  bad_query: "검색어를 확인해 주세요.",
  memory_unavailable: "기억 저장소를 열 수 없어요. 키체인을 확인한 뒤 Mac 앱을 다시 열어 주세요.",
  meaning_unavailable: "이 Mac의 의미 검색 모델을 열 수 없어요. 설치 상태를 확인해 주세요.",
  meaning_indexing: "저장한 기억을 색인하고 있어요. 잠시 후 다시 검색해 주세요.",
  core_disconnected: "코어에 연결되어 있지 않아요.",
  memory_timeout: "응답이 늦어지고 있어요. 다시 시도해 주세요.",
  history_permission: "먼저 이전 기록 권한을 허용해 주세요.",
  history_failed: "이전 기록을 읽지 못했어요.",
};

$("save-page").addEventListener("click", async () => {
  const button = $("save-page");
  const status = $("save-page-result");
  button.disabled = true;
  status.textContent = "저장하는 중이에요.";
  try {
    const { id: windowId } = await chrome.windows.getCurrent();
    const reply = await chrome.runtime.sendMessage({ type: "save_page", windowId });
    status.textContent = reply?.type === "memory_saved"
      ? "이 페이지를 저장했어요."
      : memoryErrors[reply?.code] || "페이지를 저장하지 못했어요.";
  } catch (_) {
    status.textContent = "페이지를 저장하지 못했어요.";
  } finally {
    button.disabled = false;
  }
});

async function deleteMemory(result, item, button) {
  if (!window.confirm("이 기억을 모든 Chrome 프로필의 검색에서 삭제할까요?")) return;
  button.disabled = true;
  const status = $("memory-search-result");
  try {
    const reply = await chrome.runtime.sendMessage({
      type: "delete_memory", page_id: result.id, url: result.url,
    });
    if (reply?.type === "memory_deleted") {
      for (const candidate of $("memory-results").children) {
        if (candidate.dataset.pageId === item.dataset.pageId) candidate.hidden = true;
      }
      status.textContent = "기억을 삭제했어요.";
      document.dispatchEvent(new CustomEvent("mib-memory-deleted"));
    } else {
      status.textContent = memoryErrors[reply?.code] || "기억을 삭제하지 못했어요.";
    }
  } catch (_) {
    status.textContent = "기억을 삭제하지 못했어요.";
  } finally {
    button.disabled = false;
  }
}

$("memory-search").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("memory-search-button");
  if (button.disabled) return;
  const query = $("memory-query").value.trim();
  const list = $("memory-results");
  const status = $("memory-search-result");
  list.replaceChildren();
  if (!query) {
    status.textContent = memoryErrors.bad_query;
    return;
  }
  button.disabled = true;
  status.textContent = "검색하는 중이에요.";
  try {
    const mode = $("memory-mode").value;
    const reply = await chrome.runtime.sendMessage({ type: "search_memory", query, mode });
    if (reply?.type !== "memory_results") {
      status.textContent = memoryErrors[reply?.code] || "기억을 검색하지 못했어요.";
      return;
    }
    for (const result of reply.results) {
      const { links: [link] } = bubbleModel({ links: [result] });
      if (!link) continue;
      const item = document.createElement("li");
      item.dataset.pageId = String(result.id);
      const anchor = document.createElement("a");
      anchor.href = link.url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      anchor.textContent = link.title;
      if (typeof result.jpeg === "string" && /^[A-Za-z0-9+/]+={0,2}$/.test(result.jpeg)) {
        const thumbnail = document.createElement("img");
        thumbnail.width = 96;
        thumbnail.height = 72;
        thumbnail.style.objectFit = "contain";
        thumbnail.alt = typeof result.alt === "string" && result.alt ? result.alt : "기억 이미지";
        thumbnail.src = `data:image/jpeg;base64,${result.jpeg}`;
        anchor.prepend(thumbnail, " ");
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "기억 삭제";
      remove.addEventListener("click", () => deleteMemory(result, item, remove));
      item.append(anchor, " ", remove);
      list.append(item);
    }
    const count = list.childElementCount;
    status.textContent = count ? `${count}개를 찾았어요.` : "검색 결과가 없어요.";
  } catch (_) {
    status.textContent = "기억을 검색하지 못했어요.";
  } finally {
    button.disabled = false;
  }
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

$("history-import").addEventListener("click", async () => {
  const button = $("history-import");
  const status = $("history-import-result");
  button.disabled = true;
  status.textContent = "최근 기록의 주소와 제목을 가져오는 중이에요.";
  try {
    const reply = await chrome.runtime.sendMessage({ type: "import_history" });
    if (reply?.type === "memory_imported") {
      status.textContent = `새 기록 ${reply.added}개를 가져왔어요.`;
    } else if (reply?.added) {
      status.textContent = `${reply.added}개를 가져왔어요. 남은 기록을 가져오려면 다시 시도해 주세요.`;
    } else {
      status.textContent = memoryErrors[reply?.code] || "이전 기록을 가져오지 못했어요.";
    }
  } catch (_) {
    status.textContent = "이전 기록을 가져오지 못했어요.";
  } finally {
    button.disabled = false;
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
