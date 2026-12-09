// The note page's right panel: its tabs (Outline, Links, Sources, Highlights; the last one is kept on this device) and a
// highlight from a cited work put into the note as a quote with its citation.
(function () {
  var strip = document.querySelector(".notebook-sidebar-tabs");
  if (!strip) return;
  var sidebar = strip.closest(".notebook-sidebar");
  var KEY = "nb-panel-tab";
  var editor = null;
  document.addEventListener("notebook-editor-ready", function (e) { editor = e.detail.editor; });

  function show(name) {
    var tabs = strip.querySelectorAll("[data-notebook-sidebar-tab]");
    var found = Array.prototype.some.call(tabs, function (t) { return t.getAttribute("data-notebook-sidebar-tab") === name; });
    if (!found) name = "outline";
    tabs.forEach(function (t) {
      var on = t.getAttribute("data-notebook-sidebar-tab") === name;
      t.classList.toggle("active", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
    });
    sidebar.querySelectorAll("[data-notebook-sidebar-panel]").forEach(function (p) {
      p.classList.toggle("is-active", p.getAttribute("data-notebook-sidebar-panel") === name);
    });
    sidebar.querySelectorAll("[data-notebook-sidebar-add]").forEach(function (b) {
      b.hidden = b.getAttribute("data-notebook-sidebar-add") !== name;
    });
    try { localStorage.setItem(KEY, name); } catch (e) {}
  }

  strip.addEventListener("click", function (e) {
    var tab = e.target.closest("[data-notebook-sidebar-tab]");
    if (tab) show(tab.getAttribute("data-notebook-sidebar-tab"));
  });
  strip.addEventListener("keydown", function (e) {
    if (["ArrowLeft", "ArrowRight", "Home", "End"].indexOf(e.key) === -1) return;
    var tabs = Array.prototype.slice.call(strip.querySelectorAll("[data-notebook-sidebar-tab]"));
    var at = tabs.indexOf(document.activeElement);
    var next = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (at + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    e.preventDefault();
    tabs[next].focus();
    show(tabs[next].getAttribute("data-notebook-sidebar-tab"));
  });
  var stored = null;
  try { stored = localStorage.getItem(KEY); } catch (e) {}
  show(stored || "outline");

  // The quote goes in after the block the caret is in (at the end when the note has no caret yet), as one undoable step.
  sidebar.addEventListener("click", function (e) {
    var item = e.target.closest("[data-panel-highlight]");
    if (!item || !editor || !editor.isEditable) return;
    var sel = editor.state.selection;
    var at = sel.$from.depth ? sel.$from.after(1) : editor.state.doc.content.size;
    var content = [{ type: "paragraph", content: [{ type: "text", text: item.getAttribute("data-quote") || " " }] }];
    var cite = item.getAttribute("data-citation");
    if (cite) content.push({ type: "quoteCaption", content: [{ type: "text", text: cite }] });
    var chain = editor.chain();
    if (!document.body.classList.contains("nb-raw")) chain = chain.focus(null, { scrollIntoView: false });  // so Ctrl+Z takes it back
    chain.insertContentAt(at, { type: "blockquote", content: content }).run();
    if (window.notebookMarkdownView && window.notebookMarkdownView.resync) window.notebookMarkdownView.resync();
    if (window.ccToast) window.ccToast({ message: "Quote added to the note" });
  });
})();
