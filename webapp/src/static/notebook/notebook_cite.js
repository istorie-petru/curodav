// Citing from a note (Markdown build plan, step 2): typing `[@` (or the slash command Cite a source) opens a picker over the
// library, sources this note already cites first, matched by title, author or handle. Choosing one puts in a generated
// endnote (Ibid. and op. cit. worked out from the endnotes before it) and a small page field next to it; Enter finishes.
// Plan: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/5-build-plan.md.
(function () {
  var TRIGGER = /(^|[\s(])\[@([^\[\]\n]{0,40})$/;
  var SINGLE = { page_citation: true, confer: true, opere_citato: true, passim: true, idem: true, ibidem: true };

  function icon(name) {
    return '<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-' + name + '"></use></svg>';
  }

  function parse(bag) {
    try { return JSON.parse((bag && bag["data-footnote-data"]) || "{}") || {}; } catch (e) { return {}; }
  }

  // What kind an automatic citation is at `pos`: Ibid. right after the same source, op. cit. for one cited earlier.
  function autoKind(editor, pos, uid) {
    var last = null, earlier = false;
    editor.state.doc.descendants(function (node, at) {
      if (at >= pos || node.type.name !== "endnote") return;
      var kind = node.attrs.bag["data-footnote-kind"] || "";
      var data = parse(node.attrs.bag);
      var c = data.citation;
      if (c && c.uid === uid) earlier = true;
      last = SINGLE[kind] && c ? c.uid : null;
    });
    return last === uid ? "ibidem" : earlier ? "opere_citato" : "page_citation";
  }

  function generate(kind, citation, page) {
    return fetch("/library/footnote", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: kind, citation: citation.uid, page: page || "" }) })
      .then(function (resp) { return resp.ok ? resp.json() : { text: "" }; })
      .then(function (result) { return result.text || citation.display || ""; });
  }

  // A generated endnote citing `citation` at `page`, as it would stand at `pos`: the node to insert there.
  function endnote(editor, pos, citation, page) {
    var kind = autoKind(editor, pos, citation.uid);
    return generate(kind, citation, page).then(function (text) {
      var id = "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
      return { type: "endnote", attrs: { inner: "", bag: { class: "cdx-footnote-ref", "data-note-id": id, "data-note": text, "data-footnote-kind": kind,
        "data-footnote-data": JSON.stringify({ citation: citation, page: page || "" }), contenteditable: "false" } } };
    });
  }

  function wire(editor, mount) {
    var popup = null, state = null, entry = null;

    function close() {
      if (entry) window.NotebookFloating.release(entry);
      if (popup) popup.remove();
      popup = null;
      state = null;
      entry = null;
    }

    function citedHere() {
      var out = [];
      editor.state.doc.descendants(function (node) {
        if (node.type.name !== "endnote") return;
        var data = parse(node.attrs.bag);
        [data.citation, data.citations && data.citations.original, data.citations && data.citations.secondary].forEach(function (c) {
          if (c && c.uid && out.indexOf(c.uid) < 0) out.push(c.uid);
        });
      });
      return out;
    }

    function spot() {
      var sel = editor.state.selection;
      if (!sel.empty) return null;
      var $from = sel.$from;
      if (!$from.parent.isTextblock || $from.parent.type.spec.code) return null;
      var before = $from.parent.textBetween(0, $from.parentOffset, null, "￼");
      var m = TRIGGER.exec(before);
      if (!m) return null;
      return { from: $from.pos - m[2].length - 2, to: $from.pos, query: m[2] };
    }

    function place() {
      if (!popup || !state) return;
      var coords = editor.view.coordsAtPos(state.to);
      var width = popup.offsetWidth, height = popup.offsetHeight;
      var left = Math.min(Math.max(8, coords.left), window.innerWidth - width - 8);
      var top = coords.bottom + 6;
      if (top + height > window.innerHeight - 8) top = Math.max(8, coords.top - height - 6);
      popup.style.left = left + "px";
      popup.style.top = top + "px";
    }

    function render() {
      if (!popup || !state) return;
      popup.innerHTML = "";
      state.items.forEach(function (item, i) {
        var row = document.createElement("button");
        row.type = "button";
        row.setAttribute("role", "option");
        row.className = "cdx-mention-row" + (i === state.index ? " is-active" : "");
        row.innerHTML = '<span class="cdx-mention-row-icon">' + icon(item.add ? "plus" : item.cited ? "quote" : "book-open") + "</span>";
        var label = document.createElement("span");
        label.className = "cdx-mention-row-label";
        label.textContent = item.add ? t("Add to library") : item.display;
        row.appendChild(label);
        if (item.handle) {
          var sub = document.createElement("span");
          sub.className = "cdx-mention-row-sub";
          sub.textContent = "@" + item.handle;
          row.appendChild(sub);
        }
        row.addEventListener("mousedown", function (e) { e.preventDefault(); });
        row.addEventListener("click", function () { choose(item); });
        popup.appendChild(row);
      });
      var active = popup.querySelector(".is-active");
      if (active && active.scrollIntoView) active.scrollIntoView({ block: "nearest" });
      place();
    }

    function search() {
      var current = state;
      var token = ++current.token;
      fetch("/library/search?limit=12&q=" + encodeURIComponent(current.query.trim()), { headers: { Accept: "application/json" } })
        .then(function (resp) { return resp.ok ? resp.json() : []; })
        .catch(function () { return []; })
        .then(function (items) {
          if (state !== current || token !== current.token) return;
          var cited = citedHere();
          items.forEach(function (item) { item.cited = cited.indexOf(item.uid) >= 0; });
          items.sort(function (a, b) { return (b.cited ? 1 : 0) - (a.cited ? 1 : 0); });
          current.items = items.concat([{ add: true }]);
          current.index = 0;
          render();
        });
    }

    function update() {
      var at = spot();
      if (!at) { if (state) close(); return; }
      if (!state || state.from !== at.from) {
        close();
        state = { from: at.from, to: at.to, query: at.query, items: [], index: 0, token: 0 };
        popup = document.createElement("div");
        popup.className = "cdx-mention-popup";
        popup.setAttribute("role", "listbox");
        popup.setAttribute("aria-label", t("Cite a source"));
        document.body.appendChild(popup);
        entry = window.NotebookFloating.open(popup, function () {
          if (popup) popup.remove();
          popup = null;
          state = null;
        });
      }
      state.to = at.to;
      state.query = at.query;
      search();
    }

    function choose(item) {
      var at = state;
      if (!at) return;
      if (item.add) {
        close();
        editor.chain().focus().deleteRange({ from: at.from, to: at.to }).run();
        if (window.CCModal) window.CCModal.open("/library/new" + (at.query ? "?q=" + encodeURIComponent(at.query) : ""));
        return;
      }
      close();
      var citation = { uid: item.uid, title: item.title, type: item.type, year: item.year, authors: item.authors, display: item.display };
      var kind = autoKind(editor, at.from, item.uid);
      generate(kind, citation, "").then(function (text) {
        var id = "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        var bag = { class: "cdx-footnote-ref", "data-note-id": id, "data-note": text, "data-footnote-kind": kind,
                    "data-footnote-data": JSON.stringify({ citation: citation, page: "" }), contenteditable: "false" };
        editor.chain().focus().deleteRange({ from: at.from, to: at.to }).insertContent({ type: "endnote", attrs: { bag: bag, inner: "" } }).run();
        askPage(id, kind, citation);
      });
    }

    // The page field next to a new citation: Enter writes the page into it, Escape leaves it without one.
    function askPage(id, kind, citation) {
      var marker = mount.querySelector('sup.cdx-footnote-ref[data-note-id="' + id + '"]');
      if (!marker) return;
      var box = document.createElement("div");
      box.className = "cdx-cite-page";
      var input = document.createElement("input");
      input.type = "text";
      input.className = "cdx-cite-page-input";
      input.setAttribute("aria-label", t("Page"));
      box.appendChild(input);
      document.body.appendChild(box);
      var rect = marker.getBoundingClientRect();
      box.style.left = Math.min(rect.right + 4, window.innerWidth - 140) + "px";
      box.style.top = (rect.top - 4) + "px";
      var floating = window.NotebookFloating.open(box, function () { box.remove(); });
      input.focus();
      var done = false;
      function finish(save) {
        if (done) return;
        done = true;
        window.NotebookFloating.release(floating);
        box.remove();
        editor.commands.focus();
        var page = input.value.trim();
        if (!save || !page) return;
        generate(kind, citation, page).then(function (text) {
          if (window.notebookEndnoteBridge) {
            window.notebookEndnoteBridge.update(id, { "data-note": text, "data-footnote-data": JSON.stringify({ citation: citation, page: page }) });
            window.notebookEndnoteBridge.refresh();
          }
        });
      }
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter") { e.preventDefault(); finish(true); }
        else if (e.key === "Escape") { e.preventDefault(); finish(false); }
      });
      input.addEventListener("blur", function () { finish(true); });
    }

    editor.on("update", update);
    editor.on("selectionUpdate", function () { if (state) update(); });
    mount.addEventListener("keydown", function (e) {
      if (!state || !popup || !state.items.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        e.stopPropagation();
        state.index = (state.index + (e.key === "ArrowDown" ? 1 : state.items.length - 1)) % state.items.length;
        render();
      } else if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        e.stopPropagation();
        choose(state.items[state.index]);
      } else if (e.key === "Escape") {
        close();
      }
    }, true);
  }

  window.notebookWireCite = wire;
  window.notebookCiteEndnote = endnote;
})();
