// Page timing, so a slow page says where its time went. The server answers with a Server-Timing header (the page itself, and how much of
// it was the database); this script writes both next to the browser's own numbers to the console on every page, and shows them in a small
// badge when timing is switched on: open any page with ?timing=1 (and ?timing=0 to switch it off).
(function () {
  var KEY = "ccTiming";
  try {
    var asked = new URLSearchParams(window.location.search).get("timing");
    if (asked === "1") localStorage.setItem(KEY, "1");
    if (asked === "0") localStorage.removeItem(KEY);
  } catch (e) {}

  function numbers() {
    var nav = performance.getEntriesByType("navigation")[0];
    if (!nav) return null;
    var server = {};
    (nav.serverTiming || []).forEach(function (t) { server[t.name] = t; });
    return {
      path: window.location.pathname,
      server: server.app ? Math.round(server.app.duration) : null,
      db: server.db ? Math.round(server.db.duration) : null,
      queries: server.db && server.db.description ? server.db.description : "",
      firstByte: Math.round(nav.responseStart - nav.requestStart),
      loaded: Math.round(nav.loadEventEnd || nav.domComplete || 0),
    };
  }

  function report() {
    var n = numbers();
    if (!n) return;
    var text = n.path + ": " + (n.server === null ? "no server timing" : "server " + n.server + " ms (database " + n.db + " ms, " + n.queries + ")")
      + " - first byte " + n.firstByte + " ms - loaded " + n.loaded + " ms";
    console.info("[curodav] " + text);
    window.ccPageTiming = n;
    var on = false;
    try { on = localStorage.getItem(KEY) === "1"; } catch (e) {}
    if (!on) return;
    var badge = document.createElement("div");
    badge.className = "cc-timing-badge";
    badge.setAttribute("role", "status");
    badge.textContent = (n.server === null ? "" : "server " + n.server + " ms (" + n.queries + ") - ") + "loaded " + n.loaded + " ms";
    document.body.appendChild(badge);
  }

  if (document.readyState === "complete") setTimeout(report, 0);
  else window.addEventListener("load", function () { setTimeout(report, 0); });
})();
