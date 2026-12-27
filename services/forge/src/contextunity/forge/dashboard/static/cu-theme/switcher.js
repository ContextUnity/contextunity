/* ================================================================
   contextunity-theme — Pre-paint & Runtime Theme Switcher
   Storage key: cu-theme ("light" | "dark" | unset = system)
   Legacy fallback: one-time migration from cm-theme (Commerce)
   ================================================================ */
(function (root) {
  const STORAGE_KEY = "cu-theme";
  const LEGACY_KEY = "cm-theme";
  const MEDIA = "(prefers-color-scheme: dark)";

  function readStorage(storage, key) {
    try {
      return storage ? storage.getItem(key) : null;
    } catch {
      return null;
    }
  }

  function writeStorage(storage, key, value) {
    try {
      if (!storage) return;
      if (value === null) storage.removeItem(key);
      else storage.setItem(key, value);
    } catch {
      // Ignore storage errors (private browsing, restricted iframes)
    }
  }

  function getPreference(storage) {
    let val = readStorage(storage, STORAGE_KEY);
    if (val === "light" || val === "dark") return val;

    const legacy = readStorage(storage, LEGACY_KEY);
    if (legacy === "light" || legacy === "dark") {
      writeStorage(storage, STORAGE_KEY, legacy);
      writeStorage(storage, LEGACY_KEY, null);
      return legacy;
    }
    return "system";
  }

  function resolveMode(pref, win) {
    if (pref === "light" || pref === "dark") return pref;
    const mq = win && win.matchMedia ? win.matchMedia(MEDIA) : null;
    return mq && mq.matches ? "dark" : "light";
  }

  function applyMode(doc, mode) {
    const html = doc && doc.documentElement;
    if (!html) return;
    html.dataset.colorScheme = mode;
    if (html.classList) {
      html.classList.toggle("dark", mode === "dark");
    }
  }

  function createThemeController(win) {
    const doc = win.document;
    const storage = win.localStorage;

    function sync(dispatch) {
      const preference = getPreference(storage);
      const mode = resolveMode(preference, win);
      applyMode(doc, mode);
      if (dispatch && typeof win.dispatchEvent === "function" && typeof win.CustomEvent === "function") {
        win.dispatchEvent(new win.CustomEvent("cu:theme-change", { detail: { mode, preference } }));
      }
      return mode;
    }

    function set(next) {
      if (next === "system") {
        writeStorage(storage, STORAGE_KEY, null);
      } else if (next === "light" || next === "dark") {
        writeStorage(storage, STORAGE_KEY, next);
      } else {
        throw new Error(`Invalid theme mode: ${next}`);
      }
      return sync(true);
    }

    function get() {
      return resolveMode(getPreference(storage), win);
    }

    function toggle() {
      return set(get() === "dark" ? "light" : "dark");
    }

    // Apply immediately (pre-paint when loaded synchronously in <head>)
    sync(false);

    if (win.matchMedia) {
      const mq = win.matchMedia(MEDIA);
      if (mq && typeof mq.addEventListener === "function") {
        mq.addEventListener("change", () => {
          if (getPreference(storage) === "system") sync(true);
        });
      }
    }

    if (typeof win.addEventListener === "function") {
      win.addEventListener("storage", (event) => {
        if (event && event.key === STORAGE_KEY) sync(true);
      });
    }

    return { get, getPreference: () => getPreference(storage), set, toggle, sync };
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { STORAGE_KEY, LEGACY_KEY, getPreference, resolveMode, applyMode, createThemeController };
  }

  if (root && root.document) {
    root.CuTheme = createThemeController(root);
  }
})(typeof window !== "undefined" ? window : null);
