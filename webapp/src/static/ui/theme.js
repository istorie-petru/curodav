// The one theme loader of the web apps: the server writes the account's palette and mode on <html> (data-palette,
// data-mode); this sets data-theme from them before the first paint and follows the system when the mode is "system".
// Loaded as a plain script in <head>. Feature document: curodav-notes/documentation/plan-unified-web-ui-2026-12-06.md
(function () {
  var root = document.documentElement;
  var query = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function apply() {
    var mode = root.getAttribute("data-mode") || "system";
    var palette = root.getAttribute("data-palette") || "";
    var dark = mode === "dark" || (mode === "system" && !!query && query.matches);
    if ((dark || palette === "black") && palette !== "white") root.setAttribute("data-theme", "dark");
    else root.removeAttribute("data-theme");
  }

  // Changes the account's mode for every app, and shows it at once.
  function setMode(mode) {
    root.setAttribute("data-mode", mode);
    apply();
    fetch("/settings/appearance/mode", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" },
      body: "mode=" + encodeURIComponent(mode),
      credentials: "same-origin",
    }).catch(function () { /* offline: the choice shows here and is not kept */ });
  }

  apply();
  if (query && query.addEventListener) query.addEventListener("change", apply);
  window.CCThemeLoader = { apply: apply, setMode: setMode, mode: function () { return root.getAttribute("data-mode") || "system"; } };
})();
