// The Notebook's two views of one note: the live editor (Tiptap) and the raw Markdown (CodeMirror, loaded the first time
// it is opened). The page header's button and Ctrl+E switch between them with the caret in the same place; the last choice is kept
// for the account, and a note opens in the live view until the Markdown view is chosen. Typing in the raw view updates the live document, which saves as before.
// Plan: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/5-build-plan.md, step 4.
(function () {
  var mount = document.getElementById("notebook-editor");
  if (!mount) return;
  var startView = mount.getAttribute("data-view") || "live";
  var withLineNumbers = mount.getAttribute("data-line-numbers") === "1";
  var CM_URL = mount.getAttribute("data-codemirror-url");
  var editor = null;
  var raw = null;
  var box = null;
  var names = null;
  var applyTimer = null;
  var rawOn = false;
  var toggleButton = null;
  var loading = null;
  var applied = 0;
  var block = null; // { index, range } of the table, timeline, callout, code block or figure the Markdown caret is in
  var caretTimer = null;
  var BLOCKS = { table: 1, timeline: 1, callout: 1, codeBlock: 1, figure: 1 };

  function loadCodeMirror() {
    if (window.CurodavRawEditor) return Promise.resolve();
    if (loading) return loading;
    loading = new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = CM_URL;
      s.onload = resolve;
      s.onerror = function () { loading = null; reject(new Error("raw editor did not load")); };
      document.head.appendChild(s);
    });
    return loading;
  }

  function fetchNames() {
    return fetch("/notebook/markdown/names", { headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("names"); return r.json(); })
      .then(function (data) { names = new window.CurodavEditor.Names(data); return names; });
  }

  function getJson(url) {
    return fetch(url, { headers: { Accept: "application/json" } }).then(function (r) { return r.ok ? r.json() : []; }).catch(function () { return []; });
  }

  function escapeName(text) {
    return String(text).replace(/([\\\[\]|#])/g, "\\$1");
  }

  // Pictures for the slash menu's Figure: uploaded, then put in as one image or a ::: figure grid.
  function addFigure(view, at) {
    var input = document.createElement("input");
    input.type = "file";
    input.accept = "image/jpeg,image/png,image/gif,image/webp";
    input.multiple = true;
    input.addEventListener("change", function () {
      var files = Array.prototype.slice.call(input.files || []);
      Promise.all(files.map(function (file) {
        return fetch("/notebook/images", { method: "POST", headers: { "X-Requested-With": "fetch", "Content-Type": file.type }, body: file })
          .then(function (r) { if (!r.ok) throw new Error("upload"); return r.json(); });
      }))
        .then(function (done) {
          if (!done.length) return;
          var row = done.map(function (d, i) { return "![" + files[i].name.replace(/\.[^.]+$/, "").replace(/[\[\]\\]/g, "") + "](" + d.url + ")"; }).join(" ");
          raw.replace(at, at, done.length > 1 ? "::: figure\n" + row + "\n:::" : row);
          raw.focus();
        })
        .catch(function () { window.ccToast({ message: "Could not add the pictures", variant: "error" }); });
    });
    input.click();
  }

  // Completion after [[, [@, @[ and $[ uses the same searches as the live editor's pickers.
  function complete(kind, query) {
    if (kind === "slash") {
      var R = window.CurodavRawEditor;
      return Promise.resolve(R.matchSlash(R.slashItems({ figure: addFigure }), query));
    }
    var q = encodeURIComponent(query);
    if (kind === "link") {
      return getJson("/notebook/link-search?q=" + q).then(function (rows) {
        return (rows || []).slice(0, 12).map(function (r) { return { label: r.title, detail: r.note_type || "", apply: escapeName(r.title) }; });
      });
    }
    if (kind === "contact") {
      return getJson("/notebook/mentions?kind=contact&q=" + q).then(function (rows) {
        return (rows || []).map(function (r) { return { label: r.title, detail: r.subtitle || "", apply: escapeName(r.title) }; });
      });
    }
    if (kind === "item") {
      return getJson("/notebook/mentions?kind=item&q=" + q).then(function (rows) {
        return (rows || []).map(function (r) {
          var apply = escapeName(r.title) + (r.kind === "event" && r.subtitle ? ", " + r.subtitle : "");
          return { label: r.title, detail: r.subtitle || r.kind, apply: apply };
        });
      });
    }
    if (kind === "cite") {
      return getJson("/library/search?limit=12&q=" + q).then(function (rows) {
        return ((rows && rows.items) || rows || []).filter(function (r) { return r.uid; }).map(function (r) {
          return { label: r.handle ? "@" + r.handle : r.display, detail: r.handle ? r.display : "", apply: r.handle || firstCitation(r.uid) };
        });
      });
    }
    return Promise.resolve([]);
  }

  // A source cited for the first time gets its handle now: the id goes in at once and is replaced when the handle arrives.
  function firstCitation(uid) {
    return function (view, completion, from, to) {
      view.dispatch({ changes: { from: from, to: to, insert: uid }, selection: { anchor: from + uid.length } });
      fetch("/notebook/markdown/handle", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ ref: uid }) })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (data) {
          if (!data.handle || view.state.doc.sliceString(from, from + uid.length) !== uid) return;
          view.dispatch({ changes: { from: from, to: from + uid.length, insert: data.handle } });
        });
    };
  }

  function describe(handle) {
    return getJson("/library/search?limit=5&q=" + encodeURIComponent(handle)).then(function (rows) {
      var list = (rows && rows.items) || rows || [];
      var found = list.filter(function (r) { return r.handle === handle || r.uid === handle; })[0];
      return found ? found.display : "";
    });
  }

  // Citations typed in the raw view get their generated text (and Ibid./op. cit. by their place) from the server.
  function resolveCitations(json) {
    var found = [];
    (function walk(node) {
      if (node.type === "endnote") found.push(node);
      (node.content || []).forEach(walk);
    })(json);
    if (!found.some(function (n) { return n.attrs.bag["data-cite"]; })) return Promise.resolve(json);
    return fetch("/notebook/markdown/citations", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ markers: found.map(function (n) { return n.attrs.bag; }) }),
    })
      .then(function (r) { if (!r.ok) throw new Error("citations"); return r.json(); })
      .then(function (data) {
        found.forEach(function (n, i) { n.attrs = Object.assign({}, n.attrs, { bag: data.markers[i] }); });
        return json;
      });
  }

  // The raw text becomes the live document (and is saved from there). `withCaret` also moves the live caret to the raw one.
  function apply(withCaret) {
    clearTimeout(applyTimer);
    applyTimer = null;
    if (!raw) return Promise.resolve();
    var text = raw.getText();
    var cursor = raw.getCursor();
    var out = {};
    var json = window.CurodavEditor.markdownToDoc(text, names, out);
    var mine = ++applied;
    return resolveCitations(json)
      .catch(function () {
        window.ccToast({ message: "Could not write the citations; they are kept as you typed them", variant: "error" });
        return json;
      })
      .then(function (ready) {
        if (mine !== applied) return;
        window.CurodavEditor.loadDoc(editor, ready, withCaret ? { text: text, ranges: out.ranges, cursor: cursor } : null);
      });
  }

  function applyNow() {
    if (!applyTimer || !raw) return;
    clearTimeout(applyTimer);
    applyTimer = null;
    applied += 1;
    var out = {};
    window.CurodavEditor.loadDoc(editor, window.CurodavEditor.markdownToDoc(raw.getText(), names, out), null);
  }

  // ---- Block controls: the live editor's bar for the block the Markdown caret is in; its changes are written back here ----
  function followCaret() {
    clearTimeout(caretTimer);
    caretTimer = setTimeout(function () {
      if (!rawOn || !raw) return;
      if (applyTimer) applyNow();
      var text = raw.getText();
      var out = {};
      window.CurodavEditor.markdownToDoc(text, names, out);
      var cursor = raw.getCursor();
      var type = window.CurodavEditor.selectFromMarkdown(editor, text, out.ranges, cursor);
      var index = -1;
      out.ranges.forEach(function (r, i) { if (r[0] <= cursor && cursor <= r[1]) index = i; });
      block = BLOCKS[type] && index >= 0 ? { index: index, range: out.ranges[index], count: out.ranges.length } : null;
      if (window.notebookPlaceBlockbar) window.notebookPlaceBlockbar();
    }, 120);
  }

  // For a page's own buttons (the phone's keyboard bar): open the slash menu, or show the block controls for the caret.
  window.notebookMarkdownView = {
    openSlash: function () { if (raw) raw.openSlash(); },
    showBlockControls: function () { followCaret(); },
    // After the live document was changed from outside both views (a quote from the side panel), the Markdown text follows.
    resync: function () {
      if (!rawOn || !raw || !names) return;
      var md = window.CurodavEditor.toMarkdown(editor, names);
      raw.setText(md.text, Math.min(raw.getCursor(), md.text.length));
    },
  };

  window.notebookBlockbarAnchor = function () {
    if (!rawOn) return undefined;
    var bar = document.querySelector(".nbtb-blockbar");
    var using = bar && (bar.contains(document.activeElement) || document.querySelector(".multiselect-panel.is-open"));
    if (!block || !raw || !(raw.hasFocus() || using)) return null;
    return raw.rangeRect(block.range[0], block.range[1]);
  };

  function writeBack() {
    if (!rawOn || !raw || !block) return;
    var doc = editor.state.doc;
    var full = window.CurodavEditor.docToMarkdown(doc, names);
    if (doc.childCount !== block.count || block.index >= doc.childCount) {
      raw.setText(full, Math.min(raw.getCursor(), full.length));
      followCaret();
      return;
    }
    var single = editor.schema.nodes.doc.create(null, [doc.child(block.index)]);
    var chunk = window.CurodavEditor.docToMarkdown(single, names).replace(/\n+$/, "");
    if (chunk.indexOf("[^") !== -1) {
      raw.setText(full, Math.min(raw.getCursor(), full.length));
    } else {
      var cursor = Math.min(raw.getCursor(), block.range[0] + chunk.length);
      raw.replace(block.range[0], block.range[1], chunk, Math.max(block.range[0], cursor));
      block = { index: block.index, range: [block.range[0], block.range[0] + chunk.length], count: block.count };
    }
    if (!document.querySelector(".multiselect-panel.is-open")) raw.focus();
    followCaret();
  }

  function remember(on) {
    var body = new FormData();
    body.set("view", on ? "markdown" : "live");
    fetch("/notebook/view", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: body }).catch(function () {});
  }

  function setMode(on) {
    rawOn = on;
    document.body.classList.toggle("nb-raw", on);
    if (toggleButton) {
      var label = on ? "Live view (Ctrl+E)" : "Markdown (Ctrl+E)";
      toggleButton.title = label;
      toggleButton.setAttribute("aria-label", label);
      toggleButton.setAttribute("aria-pressed", on ? "true" : "false");
    }
  }

  function toRaw() {
    return loadCodeMirror()
      .then(fetchNames)
      .then(function () {
        var md = window.CurodavEditor.toMarkdown(editor, names);
        if (!raw) {
          var styled = document.querySelector("style[nonce], script[nonce]");
          raw = window.CurodavRawEditor.create(box, {
            text: md.text,
            nonce: styled ? styled.nonce : "",
            onChange: function () {
              clearTimeout(applyTimer);
              applyTimer = setTimeout(function () { apply(false); }, 500);
            },
            complete: complete,
            describe: describe,
            onCaret: followCaret,
            keys: { "Mod-e": toggle },
            lineNumbers: withLineNumbers,
          });
        } else {
          raw.setText(md.text, md.cursor);
        }
        setMode(true);
        raw.setCursor(md.cursor);
        raw.focus();
      })
      .catch(function () {
        window.ccToast({ message: "Could not open the Markdown view", variant: "error" });
      });
  }

  function toLive() {
    return apply(true).then(function () {
      setMode(false);
      editor.view.focus();
    });
  }

  function toggle() {
    if (!editor) return;
    remember(!rawOn);
    if (rawOn) toLive();
    else toRaw();
  }

  // The switch is the page header's button; it shows once the editor can be switched.
  function addButton() {
    toggleButton = document.getElementById("nb-view-switch");
    if (!toggleButton) return;
    toggleButton.hidden = false;
    toggleButton.addEventListener("mousedown", function (e) { e.preventDefault(); });
    toggleButton.addEventListener("click", toggle);
    setMode(false);
  }

  // Ctrl+E switches from either view (the live editor's own Ctrl+E is taken over).
  document.addEventListener(
    "keydown",
    function (e) {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "e") return;
      if (!editor || !(mount.contains(e.target) || (box && box.contains(e.target)))) return;
      e.preventDefault();
      e.stopPropagation();
      toggle();
    },
    true
  );

  // A click in the page's empty space beside or below the note puts the caret on the nearest line (at the end when below the
  // text); below a last block that is not text, the live view first adds an empty line to write on.
  function writeAt(e) {
    if (!editor || e.button !== 0 || e.defaultPrevented) return;
    var area = mount.closest(".notebook-page-layout");
    if (!area || !area.contains(e.target)) return;
    if (e.target.closest("a, button, input, textarea, aside, .nb-head, .nbtb-handle, .cdx-footnote-footer, .notebook-bibliography-footer")) return;
    if (rawOn && raw) {
      if (box.querySelector(".cm-content").contains(e.target)) return;
      var content = box.querySelector(".cm-content").getBoundingClientRect();
      var x = Math.min(Math.max(e.clientX, content.left + 1), content.right - 1);
      var pos = raw.view.posAtCoords({ x: x, y: e.clientY });
      e.preventDefault();
      raw.setCursor(pos == null || e.clientY > content.bottom ? raw.view.state.doc.length : pos);
      raw.focus();
      return;
    }
    var dom = editor.view.dom;
    if (dom.contains(e.target) && e.target !== dom) return;
    var last = dom.lastElementChild;
    var below = !last || e.clientY > last.getBoundingClientRect().bottom;
    e.preventDefault();
    if (below) {
      var doc = editor.state.doc;
      var tail = doc.lastChild;
      if (!tail || tail.type.name !== "paragraph" || tail.content.size) editor.chain().insertContentAt(doc.content.size, { type: "paragraph" }).run();
      editor.chain().focus("end").scrollIntoView().run();
      return;
    }
    var rect = dom.getBoundingClientRect();
    var at = editor.view.posAtCoords({ left: Math.min(Math.max(e.clientX, rect.left + 1), rect.right - 1), top: e.clientY });
    editor.chain().focus().setTextSelection(at ? at.pos : editor.state.doc.content.size).run();
  }
  document.addEventListener("mousedown", writeAt);

  // What was typed in the raw view reaches the live document before the page saves on leaving.
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "hidden") applyNow(); });
  window.addEventListener("pagehide", applyNow);

  document.addEventListener("notebook-editor-ready", function (e) {
    editor = e.detail.editor;
    if (e.detail.readOnly) return;
    var pendingWrite = false;
    editor.on("transaction", function (ev) {
      var tr = ev.transaction;
      if (!rawOn || !tr.docChanged || tr.getMeta("fromMarkdown") || pendingWrite) return;
      pendingWrite = true;
      Promise.resolve().then(function () {
        pendingWrite = false;
        writeBack();
      });
    });
    box = document.createElement("div");
    box.className = "card nb-raw-editor";
    mount.parentNode.insertBefore(box, mount);
    box.addEventListener("focusout", function (ev) {
      if (!rawOn || !applyTimer || box.contains(ev.relatedTarget)) return;
      apply(false).then(function () { if (window.notebookTiptap) window.notebookTiptap.saveNow(); });
    });
    addButton();
    if (startView === "markdown") toRaw();
  });
})();
