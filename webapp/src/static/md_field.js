// A long text field in a window, written with the note editor's core in a smaller size: the same shortcuts, slash menu,
// links and mentions, Ctrl+E for the Markdown text, no toolbar. A <textarea data-md> keeps the Markdown and is what the
// form sends; the editor replaces it once the editor files have loaded (they load the first time a field is shown).
// `data-md="block"` is the larger size used by the worksheet blocks. Plan: curodav-notes/documentation/features/note-editor-3.md.
(function () {
  const script = document.currentScript;
  const JS = (script && script.dataset.js || "").split(" ").filter(Boolean);
  const CSS = (script && script.dataset.css || "").split(" ").filter(Boolean);
  const CM = script && script.dataset.codemirror;
  const POPUPS = ".nbslash, .cdx-mention-popup";
  let loading = null;
  let names = null;

  // The editor's scripts download side by side and still run in their order (async = false).
  function addScript(src) {
    if (document.querySelector('script[src="' + src + '"]')) return Promise.resolve();
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.async = false;
      s.onload = resolve;
      s.onerror = () => reject(new Error("editor did not load"));
      document.head.appendChild(s);
    });
  }

  function addCss(href) {
    if (document.querySelector('link[href="' + href + '"]')) return;
    const l = document.createElement("link");
    l.rel = "stylesheet";
    l.href = href;
    document.head.appendChild(l);
  }

  function load() {
    if (loading) return loading;
    CSS.forEach(addCss);
    const scripts = window.CurodavEditor ? Promise.resolve() : Promise.all(JS.map(addScript));
    loading = scripts
      .then(() => fetch("/notebook/markdown/names", { headers: { Accept: "application/json" } }))
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}))
      .then((data) => { names = new window.CurodavEditor.Names(data); })
      .catch((err) => { loading = null; throw err; });
    return loading;
  }

  // A pointer resting on something that opens a window (a row, a card) starts loading the editor, so a text field in the
  // window that opens is ready at once instead of waiting for the editor's files.
  function warm(e) {
    if (loading || !e.target.closest || !e.target.closest("[data-modal]")) return;
    document.removeEventListener("pointerover", warm);
    document.removeEventListener("focusin", warm);
    setTimeout(() => load().catch(() => {}), 120);
  }
  document.addEventListener("pointerover", warm, { passive: true });
  document.addEventListener("focusin", warm);

  // A menu of the editor (slash, mentions, a CodeMirror search or completion) takes Esc first; it may already be gone when
  // the window's own Esc handlers run.
  const CM_MENU = ".cm-editor:is(:has(.cm-search), :has(.cm-tooltip-autocomplete))";
  function menuOpen(e) {
    return !!document.querySelector(POPUPS) || !!(e && e.target && e.target.closest && e.target.closest(CM_MENU));
  }
  window.addEventListener("keydown", (e) => { if (e.key === "Escape" && menuOpen(e)) e.ccMenuEscape = true; }, true);
  function popupOpen(e) {
    return !!(e && e.ccMenuEscape) || menuOpen(e);
  }

  // The Markdown view's completion: the slash menu, [[ links, @[ contacts and $[ tasks or events, from the same searches as
  // the live view. A text field has no figures, endnotes or citations (those belong to a note page), the same as its live view.
  const NOTE_ONLY = ["Figure", "Endnote", "Cite a source"];
  const getJson = (url) => fetch(url, { headers: { Accept: "application/json" } }).then((r) => (r.ok ? r.json() : [])).catch(() => []);
  const escapeName = (text) => String(text).replace(/([\\\[\]|#])/g, "\\$1");
  function complete(kind, query) {
    const R = window.CurodavRawEditor;
    if (kind === "slash") return Promise.resolve(R.matchSlash(R.slashItems({}).filter((i) => !NOTE_ONLY.includes(i.label)), query));
    const q = encodeURIComponent(query);
    if (kind === "link") return getJson("/notebook/link-search?q=" + q).then((rows) => (rows || []).slice(0, 12).map((r) => ({ label: r.title, detail: r.note_type || "", apply: escapeName(r.title) })));
    if (kind === "contact") return getJson("/notebook/mentions?kind=contact&q=" + q).then((rows) => (rows || []).map((r) => ({ label: r.title, detail: r.subtitle || "", apply: escapeName(r.title) })));
    if (kind === "item") {
      return getJson("/notebook/mentions?kind=item&q=" + q).then((rows) => (rows || []).map((r) => ({
        label: r.title, detail: r.subtitle || r.kind, apply: escapeName(r.title) + (r.kind === "event" && r.subtitle ? ", " + r.subtitle : "") })));
    }
    return Promise.resolve([]);
  }
  function rawOptions(more) {
    const styled = document.querySelector("style[nonce], script[nonce]");
    return Object.assign({ nonce: styled ? styled.nonce : "", complete, minimal: true }, more);
  }

  function attach(area) {
    if (area.dataset.mdReady) return;
    area.dataset.mdReady = "1";
    load().then(() => build(area)).catch(() => { delete area.dataset.mdReady; });
  }

  // Markdown as the editor writes it, with a line break kept as a bare new line (read back the same way), so text written
  // elsewhere (phones, calendars) stays as it was typed.
  function markdown(editor) {
    return window.CurodavEditor.docToMarkdown(editor.state.doc, names).replace(/\\\n/g, "\n").replace(/\s+$/, "");
  }

  function build(area) {
    if (!area.isConnected) return;
    const plain = area.dataset.md === "plain";
    const wrap = document.createElement("div");
    wrap.className = "md-field md-" + (area.dataset.md || "compact");
    wrap.setAttribute("data-md-field", "");
    const live = document.createElement("div");
    live.className = "md-live";
    const rawBox = document.createElement("div");
    rawBox.className = "md-raw";
    wrap.append(live, rawBox);
    const label = area.getAttribute("aria-label") || (area.id && document.querySelector('label[for="' + area.id + '"]') || {}).textContent || "";
    const hadFocus = document.activeElement === area;
    area.classList.add("md-source");
    area.after(wrap);
    area.hidden = true;

    let editor = null;
    let raw = null;
    let rawOn = plain;
    let touched = false; // only a change the user makes is written back, so opening a field never rewrites its text

    function text() {
      return rawOn && raw ? raw.getText() : markdown(editor);
    }

    function sync() {
      if (!touched) return;
      const value = text();
      if (value === area.value) return;
      area.value = value;
      area.textContent = value;
      area.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function edited() {
      touched = true;
      sync();
    }

    function makeRaw(value) {
      raw = window.CurodavRawEditor.create(rawBox, rawOptions({ text: value, onChange: edited, keys: plain ? {} : { "Mod-e": toggle } }));
    }

    function toRaw() {
      return addScript(CM).then(() => {
        const md = window.CurodavEditor.toMarkdown(editor, names);
        const value = touched ? md.text.replace(/\\\n/g, "\n") : area.value;
        if (!raw) makeRaw(value);
        else raw.setText(value, Math.min(md.cursor, value.length));
        rawOn = true;
        live.hidden = true;
        rawBox.hidden = false;
        wrap.classList.add("is-raw");
        raw.setCursor(Math.min(md.cursor, value.length));
        raw.focus();
      });
    }

    function toLive() {
      if (touched) window.CurodavEditor.loadDoc(editor, window.CurodavEditor.markdownToDoc(raw.getText(), names));
      rawOn = false;
      rawBox.hidden = true;
      live.hidden = false;
      wrap.classList.remove("is-raw");
      editor.commands.focus("end", { scrollIntoView: false });
    }

    function toggle() {
      if (plain) return true;
      if (rawOn) toLive();
      else toRaw().catch(() => cd.toast({ message: "Could not open the Markdown view", variant: "error" }));
      return true;
    }

    if (plain) {
      live.hidden = true;
      wrap.classList.add("is-raw");
      addScript(CM).then(() => {
        makeRaw(area.value);
        if (hadFocus || area.closest(".vi-edit, .vf-inline:not([hidden])")) raw.focus();
      });
    } else {
      rawBox.hidden = true;
      let quiet = true;
      editor = window.CurodavEditor.create(live, [], () => { if (!quiet) edited(); }).editor;
      window.CurodavEditor.loadDoc(editor, window.CurodavEditor.markdownToDoc(area.value, names));
      quiet = false;
      editor.view.dom.setAttribute("aria-label", label.trim());
      if (area.readOnly || area.disabled) editor.setEditable(false);
      else if ("mdTools" in area.dataset) tools(wrap, live, editor);
      if (window.notebookWireMentions) window.notebookWireMentions(live);
    }

    wrap.addEventListener("keydown", (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "e") return;
      e.preventDefault();
      e.stopPropagation();
      toggle();
    }, true);

    // Leaving the field (not for its own menus) is its change: forms that save on change and the in-place rows listen for it.
    wrap.addEventListener("focusout", () => {
      setTimeout(() => {
        const active = document.activeElement;
        if (!wrap.isConnected || wrap.contains(active) || popupOpen()) return;
        sync();
        if (touched) area.dispatchEvent(new Event("change", { bubbles: true }));
        area.dispatchEvent(new CustomEvent("md-field-leave", { bubbles: true }));
      }, 120);
    });

    const focus = () => (rawOn ? raw && raw.focus() : editor.commands.focus("end"));
    area.addEventListener("focus", focus);
    area.mdField = { html: () => (editor && !rawOn ? editor.getHTML() : null), focus };
    if (!plain && (hadFocus || area.hasAttribute("autofocus") || area.closest(".vi-edit, .vf-inline:not([hidden])"))) editor.commands.focus("end", { scrollIntoView: false });
  }

  // A field written as a document's text (Documents, István 2026-12-17 "a rich editor in the right panel"): a small row of
  // buttons above it for what a page of a document uses most. Everything else stays on the slash menu and the shortcuts.
  function tools(wrap, live, editor) {
    const t = (s) => (window.t ? window.t(s) : s);
    const { icon } = cd;
    const bar = document.createElement("div");
    bar.className = "md-tools";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", t("Text tools"));
    const chain = () => editor.chain().focus();
    const list = (name, cmd) => () => (editor.isActive(name) && editor.can().liftListItem && editor.can().liftListItem("listItem") ? chain().liftListItem("listItem").run() : chain()[cmd]().run());
    const linkRow = document.createElement("div");
    linkRow.className = "md-tools-link";
    linkRow.hidden = true;
    const url = document.createElement("input");
    url.type = "text"; url.autocomplete = "off"; url.setAttribute("aria-label", t("Web address"));
    const apply = () => {
      const href = url.value.trim();
      if (href) chain().extendMarkRange("link").setLink({ href }).run(); else chain().extendMarkRange("link").unsetLink().run();
      linkRow.hidden = true;
    };
    url.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); apply(); } if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); linkRow.hidden = true; editor.commands.focus(); } });
    const ok = document.createElement("button");
    ok.type = "button"; ok.className = "icon-btn"; ok.setAttribute("aria-label", t("Apply link")); ok.title = t("Apply link"); ok.append(icon("check"));
    ok.addEventListener("click", apply);
    linkRow.append(url, ok);
    const BUTTONS = [
      ["heading-2", "Heading", () => (editor.isActive("heading", { level: 2 }) ? chain().setParagraph().run() : chain().setHeading({ level: 2 }).run()), () => editor.isActive("heading", { level: 2 })],
      ["heading-3", "Small heading", () => (editor.isActive("heading", { level: 3 }) ? chain().setParagraph().run() : chain().setHeading({ level: 3 }).run()), () => editor.isActive("heading", { level: 3 })],
      null,
      ["bold", "Bold", () => chain().toggleBold().run(), () => editor.isActive("bold")],
      ["italic", "Italic", () => chain().toggleItalic().run(), () => editor.isActive("italic")],
      ["link", "Link", () => { linkRow.hidden = !linkRow.hidden; if (!linkRow.hidden) { url.value = editor.getAttributes("link").href || ""; url.focus(); } }, () => editor.isActive("link")],
      null,
      ["list", "Bulleted list", list("bulletList", "toggleBulletList"), () => editor.isActive("bulletList")],
      ["list-ordered", "Numbered list", list("orderedList", "toggleOrderedList"), () => editor.isActive("orderedList")],
      ["quote", "Quote", () => chain().toggleBlockquote().run(), () => editor.isActive("blockquote")],
      ["table", "Table", () => chain().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run(), () => editor.isActive("table")],
    ];
    const paints = [];
    BUTTONS.forEach((b) => {
      if (!b) { const s = document.createElement("span"); s.className = "md-tools-gap"; bar.append(s); return; }
      const [name, label, run, on] = b;
      const btn = document.createElement("button");
      btn.type = "button"; btn.className = "icon-btn md-tool"; btn.title = t(label); btn.setAttribute("aria-label", t(label));
      btn.append(icon(name));
      btn.addEventListener("mousedown", (e) => e.preventDefault());  // the text keeps its selection
      btn.addEventListener("click", () => { run(); paint(); });
      bar.append(btn);
      paints.push(() => btn.setAttribute("aria-pressed", on() ? "true" : "false"));
    });
    const paint = () => paints.forEach((p) => p());
    editor.on("selectionUpdate", paint);
    editor.on("transaction", paint);
    wrap.classList.add("has-tools");
    wrap.insertBefore(bar, live);
    wrap.insertBefore(linkRow, live);
    paint();
  }

  // A note over the page (templates/notebook_window.html): the same core, loaded from the note's blocks and saved back as
  // blocks the way the note page saves, so nothing is converted on the way. The footer's mark says when it is saved.
  function attachNote(host) {
    if (host.dataset.mdReady) return;
    host.dataset.mdReady = "1";
    const content = fetch(host.dataset.contentUrl, { headers: { Accept: "application/json" } }).then((r) => (r.ok ? r.json() : Promise.reject(new Error("note"))));
    Promise.all([load(), content])
      .then(([, data]) => buildNote(host, data))
      .catch(() => { delete host.dataset.mdReady; cd.toast({ message: "Could not open the note", variant: "error" }); });
  }

  const pending = new Set(); // saves of note windows still to send, flushed before leaving
  function buildNote(host, data) {
    if (!host.isConnected) return;
    const url = host.dataset.contentUrl;
    const wrap = document.createElement("div");
    wrap.className = "md-field md-block md-note";
    wrap.setAttribute("data-md-field", "");
    const live = document.createElement("div");
    live.className = "md-live";
    const rawBox = document.createElement("div");
    rawBox.className = "md-raw";
    rawBox.hidden = true;
    wrap.append(live, rawBox);
    host.appendChild(wrap);
    const markEl = document.querySelector("[data-note-mark]");
    const setMark = (text, bad) => { if (markEl) { markEl.textContent = text; markEl.classList.toggle("is-bad", !!bad); } };
    const handle = window.CurodavEditor.create(live, data.blocks || [], () => changed());
    const editor = handle.editor;
    editor.view.dom.setAttribute("aria-label", host.getAttribute("aria-label") || "Note");
    if (handle.readOnly) setMark("Read only here: open the page to change it");
    else if (window.notebookWireMentions) window.notebookWireMentions(live);
    let timer = null;
    let inFlight = null;
    let again = false;
    let raw = null;
    let rawOn = false;
    let rawTimer = null;

    function changed() {
      setMark("Not saved yet");
      clearTimeout(timer);
      timer = setTimeout(save, 600);
      pending.add(save);
    }

    function save() {
      clearTimeout(timer);
      timer = null;
      if (inFlight) { again = true; return inFlight; }
      pending.delete(save);
      setMark("Saving…");
      const body = JSON.stringify({ time: Date.now(), blocks: handle.blocks(), version: "tiptap" });
      inFlight = fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body, keepalive: body.length < 60000 })
        .then((r) => { if (!r.ok) throw new Error("save"); setMark("Saved"); if (cd.window && cd.window.markChanged && host.isConnected) cd.window.markChanged(); })
        .catch(() => setMark("Not saved: the server did not answer", true))
        .finally(() => { inFlight = null; if (again) { again = false; save(); } });
      return inFlight;
    }

    function applyRaw() {
      clearTimeout(rawTimer);
      rawTimer = null;
      window.CurodavEditor.loadDoc(editor, window.CurodavEditor.markdownToDoc(raw.getText(), names));
    }

    function toggle() {
      if (handle.readOnly) return;
      if (rawOn) {
        if (rawTimer) applyRaw();
        rawOn = false;
        rawBox.hidden = true;
        live.hidden = false;
        wrap.classList.remove("is-raw");
        editor.commands.focus(null, { scrollIntoView: false });
        return;
      }
      addScript(CM).then(() => {
        const md = window.CurodavEditor.toMarkdown(editor, names);
        if (!raw) {
          raw = window.CurodavRawEditor.create(rawBox, rawOptions({ text: md.text, keys: { "Mod-e": toggle },
            onChange: () => { clearTimeout(rawTimer); rawTimer = setTimeout(applyRaw, 500); } }));
        } else raw.setText(md.text, md.cursor);
        rawOn = true;
        live.hidden = true;
        rawBox.hidden = false;
        wrap.classList.add("is-raw");
        raw.setCursor(md.cursor);
        raw.focus();
      });
    }

    wrap.addEventListener("keydown", (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "e") return;
      e.preventDefault();
      e.stopPropagation();
      toggle();
    }, true);
    wireHead(host, editor, save);
    const title = host.querySelector(".nw-title");
    if (handle.readOnly) { if (title) title.readOnly = true; }
    else if (host.hasAttribute("data-md-new") && title) title.focus();
    else editor.commands.focus("start", { scrollIntoView: false });
  }

  // The window's head (notebook_window.html): the title saves on Enter or when it is left (Enter goes on into the text), the
  // space and tags line draws itself again after a change, and a note just made that is closed with nothing written goes away.
  function wireHead(host, editor, save) {
    const title = host.querySelector(".nw-title");
    const changedHere = () => { if (cd.window && cd.window.markChanged) cd.window.markChanged(); };
    if (title) {
      const url = title.dataset.url;
      let saved = title.value;
      const post = (field, value) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ field, value }) })
        .then((r) => { if (!r.ok) throw new Error("title"); });
      const keep = () => {
        const text = title.value.trim();
        if (text === saved) return;
        if (!text) { title.value = saved; return; }
        post("title", text).then(() => { saved = text; changedHere(); })
          .catch(() => { title.value = saved; cd.toast({ message: "Could not save the title", variant: "error" }); });
      };
      title.addEventListener("change", keep);
      title.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || e.isComposing) return;
        e.preventDefault();
        keep();
        editor.commands.setTextSelection(1);  // straight into the text's first line, before the next key arrives
        editor.view.focus();
      });
      document.addEventListener("cc-vi-saved", function redraw(e) {
        if (!host.isConnected) { document.removeEventListener("cc-vi-saved", redraw); return; }
        const d = e.detail || {};
        if (d.url !== url) return;
        changedHere();
        if (d.field !== "space") return;
        const line = host.querySelector(".nb-props");
        if (!line) return;
        fetch(line.dataset.propsUrl + "?lite=1", { headers: { "X-Requested-With": "fetch" } })
          .then((r) => (r.ok ? r.text() : Promise.reject(new Error("props"))))
          .then((html) => { const now = host.querySelector(".nb-props"); if (now && !now.querySelector(".is-editing")) now.outerHTML = html; })
          .catch(() => {});
      });
    }
    if (!host.hasAttribute("data-md-new")) return;
    const uid = host.dataset.mdNote;
    document.addEventListener("cc-modal-closed", function gone() {
      document.removeEventListener("cc-modal-closed", gone);
      if (host.isConnected || (title && title.value.trim()) || !editor.isEmpty) return;
      pending.delete(save);
      fetch("/notebook/" + encodeURIComponent(uid) + "/delete", { method: "POST", headers: { "X-Requested-With": "fetch" } })
        .then(() => { if (window.ccPageRefresh) window.ccPageRefresh(); })
        .catch(() => {});
    });
  }

  // A link to a note in a long text, shown read-only, opens that note over the page.
  document.addEventListener("click", (e) => {
    const link = e.target.closest && e.target.closest(".md-view .nb-wikilink");
    if (!link) return;
    e.preventDefault();
    cd.window.open("/notebook/window?title=" + encodeURIComponent(link.dataset.title || link.textContent.trim()));
  });

  function flush() {
    return Promise.all(Array.from(pending).map((save) => save()));
  }
  window.addEventListener("pagehide", flush);
  // Open page waits for the last change to be saved, so the page shows it.
  document.addEventListener("click", (e) => {
    const link = e.target.closest && e.target.closest('#modal-footer a[href^="/notebook/"]');
    if (!link || !pending.size || e.button !== 0) return;
    e.preventDefault();
    flush().then(() => { window.location.href = link.href; });
  }, true);

  function scan(root) {
    if (root.matches && root.matches("textarea[data-md]")) attach(root);
    if (root.querySelectorAll) root.querySelectorAll("textarea[data-md]").forEach((a) => { if (!a.closest("template")) attach(a); });
    if (root.matches && root.matches("[data-md-note]")) attachNote(root);
    if (root.querySelectorAll) root.querySelectorAll("[data-md-note]").forEach(attachNote);
  }

  new MutationObserver((records) => {
    records.forEach((r) => r.addedNodes.forEach((n) => { if (n.nodeType === 1) scan(n); }));
  }).observe(document.documentElement, { childList: true, subtree: true });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => scan(document));
  else scan(document);

  window.ccMdField = { popupOpen, attach, load };
})();
