// Notebook > Sources (templates/notebook_sources_page.html): an address with ?open=<ref> opens that source's window, as a link
// to a source from elsewhere (an endnote, a reader) asks.
(function () {
  var ref = new URLSearchParams(location.search).get("open");
  if (!ref || !window.cd || !cd.window) return;
  cd.window.open("/notebook/sources/" + encodeURIComponent(ref).replace("%40", "@"));
})();
