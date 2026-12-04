// The rows of a dot pressed in a window are listed first in that window's side panel. Each window keeps
// its own pick in storage.session under this key, so pressing a dot in one window leaves the others alone.
export const panelKey = (windowId) => `panel_ids:${windowId}`;
