import { PRIVATE_SELECTOR } from "./reading.js";

const MIN_VISIBLE_MS = 2000;
const VISIBLE_RATIO = 0.95;
const MAX_IMAGES = 24;
const MAX_OBSERVED = 160;
const MAX_JPEG_LENGTH = 24000;
const AD_SIZES = new Set(["300x250", "336x280", "728x90", "970x90", "970x250", "320x50",
  "320x100", "160x600", "300x600", "468x60"]);
const AD_SELECTOR = "[data-ad-slot], [data-ad-client], [aria-label='Advertisement' i], ins.adsbygoogle";

function eligible(image) {
  const { width, height } = image.getBoundingClientRect();
  const naturalSize = `${image.naturalWidth}x${image.naturalHeight}`;
  return image.complete && image.naturalWidth >= 96 && image.naturalHeight >= 72
    && width >= 96 && height >= 72
    && !AD_SIZES.has(naturalSize) && !AD_SIZES.has(`${Math.round(width)}x${Math.round(height)}`)
    && image.checkVisibility({ opacityProperty: true, visibilityProperty: true })
    && !image.closest(`${PRIVATE_SELECTOR}, ${AD_SELECTOR}`);
}

function thumbnail(image) {
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 256 / Math.max(image.naturalWidth, image.naturalHeight));
  canvas.width = Math.round(image.naturalWidth * scale);
  canvas.height = Math.round(image.naturalHeight * scale);
  if (canvas.width < 32 || canvas.height < 32) return null;
  const context = canvas.getContext("2d");
  if (!context) return null;
  context.fillStyle = "white";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  try {
    for (const quality of [0.76, 0.58, 0.42]) {
      const jpeg = canvas.toDataURL("image/jpeg", quality).split(",")[1];
      if (jpeg && jpeg.length <= MAX_JPEG_LENGTH) return jpeg;
    }
  } catch (error) {
    // Chrome withholds pixels from cross-origin images unless the page loaded them with CORS.
    if (error.name !== "SecurityError") throw error;
  }
  return null;
}

export function watchVisibleImages(isEnabled) {
  let page = location.href;
  const observed = new Map();
  const captured = new Map();

  function cancel(state) {
    clearTimeout(state.timer);
    state.timer = null;
  }

  function update(image, state) {
    const src = image.currentSrc;
    const canCapture = location.href === page && isEnabled() && document.visibilityState === "visible"
      && state.inView && captured.size < MAX_IMAGES && eligible(image) && /^https?:\/\//i.test(src)
      && !captured.has(src);
    if (!canCapture) {
      cancel(state);
      return;
    }
    if (state.timer !== null || state.attempted === src) return;
    state.timer = setTimeout(() => {
      state.timer = null;
      if (location.href !== page || image.currentSrc !== src || !image.isConnected
          || !state.inView || !isEnabled() || document.visibilityState !== "visible"
          || !eligible(image) || captured.size >= MAX_IMAGES) return;
      state.attempted = src;
      const jpeg = thumbnail(image);
      if (jpeg) captured.set(src, { url: src, alt: image.alt.slice(0, 300), jpeg });
    }, MIN_VISIBLE_MS);
  }

  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      const state = observed.get(entry.target);
      if (!state) continue;
      state.inView = entry.intersectionRatio >= VISIBLE_RATIO;
      update(entry.target, state);
    }
  }, { threshold: VISIBLE_RATIO });

  function refresh() {
    if (page !== location.href) {
      for (const state of observed.values()) cancel(state);
      observer.disconnect();
      page = location.href;
      observed.clear();
      captured.clear();
    }
    for (const [image, state] of observed) {
      if (image.isConnected) continue;
      cancel(state);
      observer.unobserve(image);
      observed.delete(image);
    }
    for (const image of document.images) {
      if (observed.size >= MAX_OBSERVED) break;
      if (observed.has(image)) continue;
      observed.set(image, { inView: false, timer: null, attempted: null });
      observer.observe(image);
    }
  }

  new MutationObserver(refresh).observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener("load", (event) => {
    const state = observed.get(event.target);
    if (state) update(event.target, state);
  }, true);
  refresh();

  function visibilityChanged() {
    refresh();
    for (const [image, state] of observed) update(image, state);
  }
  document.addEventListener("visibilitychange", visibilityChanged);
  return {
    refresh,
    visibilityChanged,
    snapshot() {
      refresh();
      return [...captured.values()];
    },
  };
}
