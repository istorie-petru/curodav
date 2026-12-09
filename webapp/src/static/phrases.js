// Playful wording for toasts. Mirrors the script-side phrases in src/terminology.py; only used when
// <html data-terminology="playful">.
(function () {
  const PLAYFUL = {
    "Copied": "Copied. Paste responsibly",
    "Deleted": "Gone. Poof",
    "Moved": "Moved. Smooth",
    "Notification settings saved": "Got it. I'll nudge you accordingly",
    "Could not save that move. Reverted.": "That didn't stick, so it's back where it was",
    "Could not load the log": "The log is playing hide and seek"
};
  const PLAYFUL_RO = {
    "Copied": "Copiat. Lipește cu responsabilitate",
    "Deleted": "Dus. Puf",
    "Moved": "Mutat. Lin",
    "Notification settings saved": "Am înțeles. Te înghiontesc la momentul potrivit",
    "Could not save that move. Reverted.": "N-a ținut, așa că s-a întors de unde a plecat",
    "Could not load the log": "Jurnalul se joacă de-a v-ați ascunselea"
  };
  // Every toast passes through here: playful wording in the page's language, else the plain translation.
  window.ccPhrase = function (text) {
    if (typeof text !== "string") return text;
    const own = (map) => Object.prototype.hasOwnProperty.call(map, text);
    if (document.documentElement.dataset.terminology === "playful") {
      if (document.documentElement.lang === "ro" && own(PLAYFUL_RO)) return PLAYFUL_RO[text];
      if (document.documentElement.lang !== "ro" && own(PLAYFUL)) return PLAYFUL[text];
    }
    return window.t ? window.t(text) : text;
  };
})();
