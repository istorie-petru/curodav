// The full Lucide library (static/icons/lucide-library.svg) behind the app's own inline sprite: an icon the sprite lacks
// still works through the same `#icon-name` reference. Only the icons a page actually shows are copied in, when they
// appear (a space's own icon, the icon picker's grid), so a page never parses the whole 500 KB library nor carries its
// 1,900 hidden symbols (that cost every page about 100 ms and 8,700 elements). Symbols the inline sprite defines win.
(function () {
  var src = document.currentScript && document.currentScript.dataset.src;
  if (!src) return;
  var SVG = "http://www.w3.org/2000/svg";
  var text = null; // the library's text, once fetched
  var loading = null;
  var host = null;
  var missing = new Set(); // names a page shows that no symbol answers yet

  function load() {
    if (!loading) {
      loading = fetch(src).then(function (resp) { return resp.ok ? resp.text() : ""; })
        .then(function (body) { text = body; })
        .catch(function () { text = ""; });
    }
    return loading;
  }

  // One symbol's markup cut from the library's text, renamed to the sprite's `icon-<name>`.
  function symbol(name) {
    var open = '<symbol id="' + name + '"';
    var at = text.indexOf(open);
    if (at < 0) return "";
    var end = text.indexOf("</symbol>", at);
    return end < 0 ? "" : '<symbol id="icon-' + name + '"' + text.slice(at + open.length, end + 9);
  }

  function add(names) {
    var markup = "";
    names.forEach(function (name) { if (!document.getElementById("icon-" + name)) markup += symbol(name); });
    if (!markup) return;
    if (!host) {
      host = document.createElementNS(SVG, "svg");
      host.setAttribute("aria-hidden", "true");
      host.setAttribute("class", "svg-sprite");
      document.body.appendChild(host);
    }
    var doc = new DOMParser().parseFromString('<svg xmlns="' + SVG + '">' + markup + "</svg>", "image/svg+xml");
    Array.prototype.slice.call(doc.documentElement.children).forEach(function (node) { host.appendChild(document.importNode(node, true)); });
  }

  function ref(use) {
    var href = use.getAttribute("href") || use.getAttribute("xlink:href") || "";
    return href.indexOf("#icon-") === 0 ? href.slice(6) : "";
  }

  function need(name) {
    if (name && !document.getElementById("icon-" + name)) missing.add(name);
  }

  function scan(node) {
    if (node.nodeType !== 1) return;
    if (node.localName === "use") { need(ref(node)); return; }
    if (!node.firstElementChild) return;
    var uses = node.getElementsByTagName("use");
    for (var i = 0; i < uses.length; i++) need(ref(uses[i]));
  }

  var queued = false;
  function flush() {
    queued = false;
    if (!missing.size) return;
    var names = Array.from(missing);
    missing.clear();
    if (text !== null) add(names);
    else load().then(function () { if (text) add(names); });
  }

  function start() {
    scan(document.body);
    flush();
    new MutationObserver(function (records) {
      for (var i = 0; i < records.length; i++) {
        var r = records[i];
        if (r.type === "attributes") need(ref(r.target));
        else for (var j = 0; j < r.addedNodes.length; j++) scan(r.addedNodes[j]);
      }
      if (missing.size && !queued) { queued = true; requestAnimationFrame(flush); }
    }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["href"] });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
