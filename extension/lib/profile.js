// This browser profile's identity, kept in chrome.storage.local.
// The first id is created once even when several callers ask at the same time (the native
// connection and the side panel both ask on a fresh install); later reads come from storage,
// so a renamed profile is never served from a cache.

export function createProfileStore(storage, newId = () => crypto.randomUUID()) {
  let ensuring = null;

  async function ensure() {
    const got = await storage.get(["profile_id", "profile_name"]);
    let { profile_id, profile_name } = got;
    if (!profile_id) {
      profile_id = newId();
      profile_name = "프로필 " + profile_id.slice(0, 4);
      await storage.set({ profile_id, profile_name });
    } else if (!profile_name) {
      profile_name = "프로필 " + profile_id.slice(0, 4);
      await storage.set({ profile_name });
    }
  }

  async function get() {
    if (!ensuring) {
      ensuring = ensure().catch((e) => {
        ensuring = null; // let the next caller try again
        throw e;
      });
    }
    await ensuring;
    const { profile_id, profile_name } = await storage.get(["profile_id", "profile_name"]);
    return { profile_id, profile_name };
  }

  return { get };
}
