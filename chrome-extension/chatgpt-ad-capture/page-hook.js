/* Runs in the ChatGPT page world so clipboard.writeText is visible to the extension. */
if (window.__creceAdHooked) return;
window.__creceAdHooked = true;
(() => {
  const post = (kind, text) => {
    const value = String(text || "");
    if (!value) return;
    try {
      window.postMessage({ __creceAd: true, kind, text: value }, "*");
    } catch {
      /* ignore */
    }
  };
  try {
    const clip = navigator.clipboard;
    if (clip && typeof clip.writeText === "function") {
      const orig = clip.writeText.bind(clip);
      clip.writeText = async (value) => {
        post("clipboard", value);
        return orig(value);
      };
    }
  } catch {
    /* ignore */
  }
  try {
    const origOpen = window.open;
    window.open = function (url, ...rest) {
      if (url) post("open", url);
      return origOpen.apply(this, [url, ...rest]);
    };
  } catch {
    /* ignore */
  }
})();
