// The note page's right panel: a highlight from a cited work put into the note as a quote with its citation. (Its tabs went
// 2026-12-22: the panel is one column of parts now, notebook_document.html.)
(function () {
  var sidebar = document.querySelector(".nb-side");
  if (!sidebar) return;
  var editor = null;
  document.addEventListener("notebook-editor-ready", function (e) { editor = e.detail.editor; });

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
    cd.toast({ message: "Quote added to the note" });
  });
})();
