// Content script: reports only that the user is typing, as "input happened now". It never reads
// what is typed. It runs apart from the cat, so typing still counts on sites where the cat is hidden,
// and in every frame (all_frames, match_about_blank), so typing inside an iframe editor counts too.
// The cat itself stays in the top frame only.

(async () => {
  if (globalThis.__mibInputLoaded) return;
  globalThis.__mibInputLoaded = true;

  const { createInputReporter } = await import(chrome.runtime.getURL("lib/typing.js"));
  const reporter = createInputReporter({
    report: (ageMs) => {
      try {
        const msg = ageMs > 0 ? { type: "input", age_ms: ageMs } : { type: "input" };
        chrome.runtime.sendMessage(msg).catch(() => {});
      } catch (_) {
        /* extension reloaded: this page's script is orphaned */
      }
    },
  });
  for (const type of ["input", "keydown"]) {
    document.addEventListener(
      type,
      (e) => {
        const path = typeof e.composedPath === "function" ? e.composedPath() : [];
        reporter.handleEvent({ type, isTrusted: e.isTrusted, target: path.length ? path[0] : e.target });
      },
      { capture: true, passive: true },
    );
  }
})();
