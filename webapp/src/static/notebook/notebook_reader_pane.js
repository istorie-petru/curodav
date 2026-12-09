// The book beside the note (features/explorer-hand-off.md): clicking a citation opens its book at the cited page in a pane on
// the right; the reader there sends a selection back as a quote ("Send to note") or a citation at the caret ("Cite").
(function () {
  var mount = document.getElementById("notebook-editor");
  var main = mount && mount.closest("main");
  if (!main) return;
  var editor = null, pane = null, frame = null, known = {};
  document.addEventListener("notebook-editor-ready", function (e) { editor = e.detail.editor; });

  function icon(name) {
    return '<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-' + name + '"></use></svg>';
  }

  function citationOf(marker) {
    var data = {};
    try { data = JSON.parse(marker.getAttribute("data-footnote-data") || "{}") || {}; } catch (e) {}
    var c = data.citation || (data.citations && data.citations.original);
    return c && c.uid ? { citation: c, page: (/\d+/.exec(data.page || "") || [""])[0] } : null;
  }

  function full(on) {
    if (!pane) return;
    pane.classList.toggle("is-full", on);
    var btn = pane.querySelector("[data-pane-full]");
    var label = on ? "Back to the note" : "Open full reader";
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.innerHTML = icon(on ? "minimize-2" : "maximize-2");
  }

  function close() {
    if (!pane) return;
    pane.remove();
    pane = frame = null;
    main.classList.remove("has-reader-pane");
  }

  function open(citation, page) {
    if (!pane) {
      pane = document.createElement("section");
      pane.className = "nb-reader-pane";
      pane.setAttribute("aria-label", t("Book beside the note"));
      pane.innerHTML = '<div class="nb-reader-pane-head"><span class="nb-reader-pane-title"></span>' +
        '<button type="button" class="icon-btn" data-pane-full></button>' +
        '<button type="button" class="icon-btn" data-pane-close title="Close the book" aria-label="Close the book">' + icon("x") + "</button></div>" +
        '<iframe class="nb-reader-pane-frame" allow="fullscreen"></iframe>';
      frame = pane.querySelector("iframe");
      pane.querySelector("[data-pane-full]").addEventListener("click", function () { full(!pane.classList.contains("is-full")); });
      pane.querySelector("[data-pane-close]").addEventListener("click", close);
      document.body.appendChild(pane);
      main.classList.add("has-reader-pane");
      full(false);
    }
    var title = citation.display || citation.title || "Book";
    pane.querySelector(".nb-reader-pane-title").textContent = title;
    frame.title = title;
    frame.src = "/library/" + encodeURIComponent(citation.uid) + "/read?pane=1" + (page ? "&page=" + page : "");
  }

  function jumpToEntry(marker) {
    var target = document.getElementById("fn-" + marker.getAttribute("data-note-id"));
    if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  // Runs before the endnote list's own click (which scrolls down to the entry); that stays for a source with no book to read.
  document.addEventListener("click", function (e) {
    var marker = e.target.closest && e.target.closest("#notebook-editor sup.cdx-footnote-ref[data-footnote-data]");
    var cited = marker && citationOf(marker);
    if (!cited) return;
    e.stopImmediatePropagation();
    var uid = cited.citation.uid;
    var check = known[uid] !== undefined ? Promise.resolve(known[uid])
      : fetch("/library/" + encodeURIComponent(uid) + "/readable", { headers: { Accept: "application/json" } })
          .then(function (resp) { return resp.ok ? resp.json() : { readable: false }; })
          .then(function (d) { known[uid] = !!d.readable; return known[uid]; })
          .catch(function () { return false; });
    check.then(function (ok) { if (ok) open(cited.citation, cited.page); else jumpToEntry(marker); });
  }, true);

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && pane && pane.classList.contains("is-full") && !document.querySelector(".modal-overlay.is-open")) full(false);
  });

  // Each insertion is one step that Ctrl+Z takes back; the note does not scroll to it.
  function insert(at, content, message) {
    if (!editor || !editor.isEditable) {
      if (window.ccToast) window.ccToast({ message: "This note can't be changed here.", variant: "error" });
      return;
    }
    editor.chain().insertContentAt(at(), content).run();
    if (window.notebookMarkdownView && window.notebookMarkdownView.resync) window.notebookMarkdownView.resync();
    if (window.ccToast) window.ccToast({ message: message });
  }

  window.addEventListener("message", function (e) {
    var d = e.data;
    if (e.origin !== location.origin || !frame || e.source !== frame.contentWindow || !d || d.type !== "cc-reader") return;
    if (!editor || !d.citation || !d.citation.uid || !window.notebookCiteEndnote) return;
    if (d.act === "send") {
      var end = function () { return editor.state.doc.content.size; };
      window.notebookCiteEndnote(editor, end(), d.citation, d.page).then(function (node) {
        var text = (d.quote || "").trim();
        var para = text ? [{ type: "text", text: text }, node] : [node];
        insert(end, { type: "blockquote", content: [{ type: "paragraph", content: para }] }, "Quote added to the note");
      });
    } else if (d.act === "cite") {
      var caret = function () { return editor.state.selection.to; };
      window.notebookCiteEndnote(editor, caret(), d.citation, d.page).then(function (node) {
        insert(caret, node, "Citation added");
      });
    }
  });
})();
