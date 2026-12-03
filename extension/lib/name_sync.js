// Keeps the side panel's profile name field in step with storage without losing an unsaved edit:
// the periodic status refresh shows the stored name only until the user types, and again after
// the edit was saved.

export function createNameSync(show) {
  let edited = false;
  return {
    /** The user typed in the field. */
    input() {
      edited = true;
    },
    /** A status refresh read this name from storage. */
    stored(name) {
      if (!edited && name) show(name);
    },
    /** The edit was saved as this name. */
    saved(name) {
      edited = false;
      show(name);
    },
    /** Saving failed: the text stays as typed. */
    failed() {},
  };
}
