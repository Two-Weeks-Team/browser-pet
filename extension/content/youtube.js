// Record visible home recommendations and trusted video clicks. Search pages never send their URL or query.
(() => {
  const GRID = "ytd-rich-grid-renderer, [data-mib-feed-grid]";
  const CARDS = "ytd-rich-item-renderer, yt-lockup-view-model, [data-mib-feed-card]";
  const WATCH = "a[href*='/watch']";
  let known = new WeakMap();
  let observed = new WeakMap();
  let observer;
  let pagePath;
  let healthTimeout;
  let healthy = false;

  function send(event) {
    chrome.runtime.sendMessage({ type: "youtube_feed_event", event }).catch(() => {});
  }

  function video(anchor) {
    if (!anchor) return null;
    let url;
    try {
      url = new URL(anchor.href, location.origin);
    } catch (_) {
      return null;
    }
    const id = url.searchParams.get("v");
    return url.origin === location.origin && url.pathname === "/watch" && /^[A-Za-z0-9_-]{11}$/.test(id || "")
      ? id : null;
  }

  function entry(element, backup) {
    const titleAnchor = element.querySelector("a#video-title-link, a#video-title, a[title][href*='/watch']");
    const anchor = video(titleAnchor) ? titleAnchor : backup || element.querySelector(WATCH);
    const id = video(anchor);
    if (!id) return null;
    const title = (anchor.getAttribute("title") || anchor.textContent || "").trim().slice(0, 300);
    return { video_id: id, title };
  }

  function record(card, clicked) {
    const item = entry(card, clicked);
    if (!item || (clicked && item.video_id !== video(clicked))) return null;
    const seen = known.get(card);
    if (seen?.video === item.video_id) return seen.impression;
    const eventId = crypto.randomUUID();
    known.set(card, { video: item.video_id, impression: eventId });
    if (!healthy) {
      send({ kind: "health", broken: false });
      healthy = true;
    }
    send({ kind: "impression", event_id: eventId, ...item });
    return eventId;
  }

  function refresh() {
    if (location.pathname !== "/" || !observer) return;
    const grid = document.querySelector(GRID);
    if (!grid) return;
    for (const card of grid.querySelectorAll(CARDS)) {
      const parent = card.parentElement?.closest(CARDS);
      if (parent && grid.contains(parent)) continue;
      const currentVideo = entry(card)?.video_id;
      if (observed.has(card) && observed.get(card) === currentVideo) continue;
      observer.unobserve(card);
      observer.observe(card);
      observed.set(card, currentVideo);
    }
  }

  function startPage() {
    if (location.pathname === pagePath) return;
    pagePath = location.pathname;
    observer?.disconnect();
    clearTimeout(healthTimeout);
    observer = undefined;
    known = new WeakMap();
    observed = new WeakMap();
    healthy = false;
    if (pagePath !== "/") return;
    observer = new IntersectionObserver((entries) => {
      if (location.pathname !== "/" || document.visibilityState !== "visible") return;
      for (const { target, intersectionRatio } of entries) {
        if (intersectionRatio >= 0.5) record(target);
      }
    }, { threshold: 0.5 });
    refresh();
    healthTimeout = setTimeout(() => {
      if (location.pathname === "/" && document.visibilityState === "visible" && !healthy
          && (document.querySelector(GRID) || document.querySelector(WATCH))) {
        send({ kind: "health", broken: true });
      }
    }, 8000);
  }

  document.addEventListener("click", (event) => {
    if (!event.isTrusted || !(event.target instanceof Element)) return;
    const anchor = event.target.closest(WATCH);
    const id = video(anchor);
    if (!id) return;

    if (location.pathname === "/") {
      const grid = anchor.closest(GRID);
      if (!grid) return;
      let card = anchor.closest(CARDS);
      while (card) {
        const parent = card.parentElement?.closest(CARDS);
        if (!parent || !grid.contains(parent)) break;
        card = parent;
      }
      const impression = card && grid.contains(card) && record(card, anchor);
      if (impression) send({ kind: "recommendation", event_id: crypto.randomUUID(), impression_id: impression });
    } else if (location.pathname === "/results") {
      const card = anchor.closest("ytd-video-renderer, yt-lockup-view-model") || anchor;
      const item = entry(card, anchor);
      if (item?.video_id === id) send({ kind: "search", event_id: crypto.randomUUID(), ...item });
    }
  }, true);

  let scheduled = false;
  new MutationObserver(() => {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      refresh();
    });
  }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["href", "title"] });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible" || location.pathname !== "/") return;
    // Re-observing after a hidden tab becomes visible obtains an updated intersection.
    observer?.disconnect();
    observed = new WeakMap();
    refresh();
  });
  window.addEventListener("yt-navigate-finish", startPage);
  startPage();
})();
