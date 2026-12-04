// Keeps a bounded summary of the current page in the content script until it is saved.
const MAX_REGIONS = 32;
const MAX_CLICKS = 80;
const REGION_SELECTOR = "h1, h2, h3, p, figure, video, blockquote, [role=article]";
const CLICK_SELECTOR = "a, button, img, video, [role=tab], [role=button]";
export const PRIVATE_SELECTOR = "form, input, textarea, select, [contenteditable], [role=textbox], " +
  "[role=listbox], [hidden], [aria-hidden=true], script, style, noscript, template, nav, footer";

export function watchReading(isEnabled) {
  let url = "";
  let started = 0;
  let shownSince = null;
  let dwell = 0;
  let clicks = [];
  let regions = new Map();
  let observer = null;
  let root = null;

  function syncClock(now) {
    if (shownSince !== null) dwell += now - shownSince;
    const visible = document.visibilityState === "visible" && isEnabled();
    shownSince = visible ? now : null;
    for (const region of regions.values()) {
      if (region.since !== null) region.ms += now - region.since;
      region.since = visible && region.inView ? now : null;
    }
  }

  function refresh() {
    const nextRoot = document.querySelector("main article, article, main, [role=main]") || document.body;
    if (url === location.href && root === nextRoot) return;
    observer?.disconnect();
    url = location.href;
    root = nextRoot;
    started = performance.now();
    clicks = [];
    dwell = 0;
    shownSince = null;
    regions = new Map();
    observer = new IntersectionObserver((entries, source) => {
      if (source !== observer) return; // a navigation may have replaced the observed elements
      syncClock(performance.now());
      for (const entry of entries) {
        const region = regions.get(entry.target);
        if (region) region.inView = entry.isIntersecting;
      }
      syncClock(performance.now());
    }, { threshold: 0 });
    if (root) {
      for (const element of root.querySelectorAll(REGION_SELECTOR)) {
        if (element.closest(PRIVATE_SELECTOR) || !element.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
        const id = regions.size + 1;
        regions.set(element, { id, type: element.localName, inView: false, since: null, ms: 0 });
        observer.observe(element);
        if (regions.size === MAX_REGIONS) break;
      }
    }
    syncClock(started);
  }

  function regionAt(event, element) {
    for (let parent = element; parent; parent = parent.parentElement) {
      const region = regions.get(parent);
      if (region) return region.id;
    }
    for (const [node, region] of regions) {
      if (!region.inView) continue;
      const rect = node.getBoundingClientRect();
      if (event.clientX >= rect.left && event.clientX <= rect.right
          && event.clientY >= rect.top && event.clientY <= rect.bottom) return region.id;
    }
    return null;
  }

  document.addEventListener("click", (event) => {
    if (!event.isTrusted || !isEnabled() || !(event.target instanceof Element)) return;
    refresh();
    const target = event.target.closest(CLICK_SELECTOR);
    if (!target || target.closest(PRIVATE_SELECTOR) || !root?.contains(target)) return;
    const anchor = target.closest("a[href]");
    clicks.push({
      type: target.localName,
      url: anchor?.href || null,
      region: regionAt(event, target),
      at_ms: Math.round(performance.now() - started),
    });
    if (clicks.length > MAX_CLICKS) clicks.shift();
  }, true);

  document.addEventListener("visibilitychange", () => {
    refresh();
    syncClock(performance.now());
  });
  refresh();

  return {
    refresh,
    visibilityChanged: () => syncClock(performance.now()),
    snapshot() {
      refresh();
      syncClock(performance.now());
      return {
        dwell_ms: Math.round(dwell),
        clicks: [...clicks],
        regions: [...regions.values()]
          .filter((region) => region.ms > 0)
          .map(({ id, type, ms }) => ({ id, type, ms: Math.round(ms) })),
        features: {
          type: document.querySelector('meta[property="og:type"]')?.content || "",
          price: document.querySelector('meta[property="product:price:amount"]')?.content || "",
          language: document.documentElement.lang,
        },
      };
    },
  };
}
