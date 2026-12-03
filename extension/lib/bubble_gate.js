// Decides when a bubble counts as seen. A bubble is acknowledged to the core ("shown") and its
// dismissal timer starts only while the tab is visible and the cat is on the page; a bubble that
// arrives on a hidden tab waits for the tab to become visible, and nothing is shown after the cat
// was hidden on this site.

export function createBubbleGate({ isVisible, ack, startTimer }) {
  let removed = false;
  let waiting = null; // { id } of a bubble that arrived while the tab was hidden
  let acked = null;

  function present(id) {
    if (id != null && acked !== id) {
      acked = id;
      ack(id);
    }
    startTimer();
  }

  return {
    get removed() {
      return removed;
    },
    /** A bubble is now in the cat's state (a new utterance, or a dot opened by a click). */
    entered(id) {
      if (removed) return;
      if (isVisible()) {
        waiting = null;
        present(id);
      } else {
        waiting = { id };
      }
    },
    /** The bubble left the cat's state (timed out or replaced by a non-bubble state). */
    left() {
      waiting = null;
    },
    visibilityChanged() {
      if (removed || !waiting || !isVisible()) return;
      const { id } = waiting;
      waiting = null;
      present(id);
    },
    /** The cat was hidden on this site and removed from the page. */
    remove() {
      removed = true;
      waiting = null;
    },
    /**
     * The site was shown again ("다시 보이기"): the cat is back on the page. bubbleId is the bubble
     * still in the cat's state, if any; it is presented again (acknowledged once, timer restarted).
     */
    restore(bubbleId = null) {
      removed = false;
      if (bubbleId != null) this.entered(bubbleId);
    },
  };
}

// Holds the bubble's dismissal timer while the pointer is over the bubble or keyboard focus is in it,
// so a keyboard user can reach a link before the bubble closes.
export function createBubbleHold({ pause, resume }) {
  let hover = false;
  let focus = false;
  const release = () => {
    if (!hover && !focus) resume();
  };
  return {
    get held() {
      return hover || focus;
    },
    pointerEnter() {
      hover = true;
      pause();
    },
    pointerLeave() {
      hover = false;
      release();
    },
    focusIn() {
      focus = true;
      pause();
    },
    /** stillInside: focus moved to another element inside the bubble. */
    focusOut(stillInside) {
      focus = Boolean(stillInside);
      if (!focus) release();
    },
  };
}
