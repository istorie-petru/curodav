// The one window system. A window is a <cd-window>: a dim area with a header, a body, a footer and a close button; on a phone
// it is a sheet that is dragged down to close. Windows stack; Escape, Tab, Ctrl+Enter and the browser's Back work on the top one.
//
// From a script:
//   const w = cd.window({ title, body: [nodes], done: "Create", submit: async () => value });
//   const got = await w.result;      null when closed without Done; else what submit() gave, or {name: value} of its fields
//   options: title, body, footer (nodes in place of the buttons), done, doneIcon, danger, cancel (false: no Cancel; its word alone, without done, for a window whose choices are its body), submit,
//   kind (view, reader, new, find or action: its width and its look, as the server's windows), size (as in _modal.html), menu (cd.menu entries for the ⋯ beside Close, Delete last),
//   className, overlayClass, bodyClass, maxWidth, wide, bare (no header, body or footer), header (an empty one to fill),
//   canClose() -> false keeps it open, onClose(). Returns {el, dialog, header, body, footer, close(force), finish(), result}.
//
// From the server: a link with data-modal="/tasks/1" opens that page's <cd-window id="modal-target"> (templates/_modal.html):
//   cd.window.open(url, trigger), .swap(url), .close(), .refresh(), .setUrl(url), .markChanged(), .markChangedWith({type, action}), .isOpen()
//   Its attributes: data-modal-kind (view | reader | new | upload | find | action | question), data-size, title, back, back-name, form, save, save-icon, save-id,
//   save-alt, cancel-url, done-url, plain-title. Its children by slot: cover, subtitle, suffix, menu and more (the ⋯ beside Close),
//   extra, options (the split Save), done; everything else is the body.
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const PHONE = window.matchMedia("(max-width: 720px)");
  const stack = []; // the open windows, the top one last: {el, dialog, close(force), docked}
  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  const top = () => stack[stack.length - 1];
  function raise(entry) {
    entry.el.style.zIndex = String(100 + stack.length * 2);
    stack.push(entry);
    lock();
  }
  function drop(entry) {
    const at = stack.indexOf(entry);
    if (at >= 0) stack.splice(at, 1);
    lock();
  }
  // The page under a window does not scroll, and the phone's bottom bar is away; a docked panel is part of the page.
  function lock() { document.body.classList.toggle("modal-open", stack.some((w) => !w.docked)); }

  class CdWindow extends cd.Element {
    build() {
      if (this.id === "modal-target") { this.inline(); return; } // a window's own address, opened as a page
      this.frame();
    }
    frame() {
      const server = this.id === "modal-overlay";
      const id = (name) => (server ? "modal-" + name : null);
      const part = (name, props) => h("div", { class: "modal-" + name, id: id(name), ...(props || {}) });
      this.classList.add("modal-overlay");
      this.dialog = h("div", { class: "modal", id: id("dialog"), role: "dialog", "aria-modal": "true", tabindex: "-1" });
      this.handle = part("handle", { "aria-hidden": "true" });
      this.closer = h("button", { type: "button", class: "modal-close", id: id("close"), "aria-label": tr("Close") }, icon("x", ""));
      this.dialog.append(this.handle);
      if (!this.bare) {
        this.header = part("header");
        this.body = part("body");
        this.footer = part("footer");
        this.dialog.append(this.header, this.body, this.footer);
      }
      if (server) {
        this.full = h("button", { type: "button", class: "modal-full", id: "modal-full", "aria-label": tr("Full screen"), title: tr("Full screen"), "aria-pressed": "false" }, icon("maximize-2", ""));
        this.dialog.append(this.full);
      }
      this.dialog.append(this.closer);
      this.append(this.dialog);
    }
    // The header, body and footer of a window that the server wrote, from the tag's attributes and slots.
    inline() {
      if (this.querySelector(":scope > .modal-body, :scope > .modal-header")) return; // written out by hand
      const slots = {};
      [...this.children].forEach((kid) => {
        const slot = kid.getAttribute("slot");
        if (!slot) return;
        kid.removeAttribute("slot");
        kid.remove();
        (slots[slot] = slots[slot] || []).push(kid);
      });
      const unwrap = (name) => (slots[name] || []).flatMap((node) => (node.nodeName === "DIV" && !node.className ? [...node.childNodes] : [node]));
      const get = (name) => this.getAttribute(name);
      const kind = this.dataset.modalKind || "action";
      const header = h("div", { class: "modal-header" });
      const back = get("back") && h("a", { class: "icon-btn modal-header-back", href: get("back"), title: tr("Back to %(a)s", { a: get("back-name") }), "aria-label": tr("Back to %(a)s", { a: get("back-name") }) }, icon("chevron-left"));
      const menu = (slots.menu || slots.more) && h("div", { class: "modal-header-menu" }, unwrap("menu"), unwrap("more")); // ⋯, beside Close
      const suffix = slots.suffix ? [" ", unwrap("suffix")] : null;
      if (slots.cover) {
        header.append(...[back, h("div", { class: "detail-header-inner" }, unwrap("cover"), h("div", { class: "detail-heading-row" },
          h("div", { class: "detail-heading-text" }, h("h1", { class: "detail-title" }, get("title"), suffix), unwrap("subtitle")), menu))].filter(Boolean));
      } else header.append(...[back, h("h1", {}, get("title"), suffix), menu].filter(Boolean));
      const body = h("div", { class: "modal-body" });
      body.append(...this.childNodes);
      const footer = h("div", { class: "modal-footer" });
      const leave = (cls, href, word) => h("a", { href: href || "#", class: cls, "data-modal-cancel": "" }, word);
      const kids = [];
      const reads = kind === "view" || kind === "reader"; // nothing to send: Done leaves
      if (!reads) kids.push(leave("btn ghost", get("cancel-url"), tr("Cancel")));
      if (kind === "reader") kids.push(unwrap("extra"), h("span", { class: "spacer" }), unwrap("save")); // what saved it, or a player's buttons, at the left
      else kids.push(h("span", { class: "spacer" }), unwrap("extra"));
      if (reads) kids.push(slots.done ? unwrap("done") : leave("btn primary modal-done", get("done-url"), tr("Done")));
      else if (get("form")) {
        const face = [icon(get("save-icon") || "check-square"), " "];
        if (slots.options) {
          const alt = get("save-alt");
          kids.push(h("div", { class: "btn-split" }, h("button", { type: "submit", form: get("form"), class: "btn primary btn-split-main", "data-split-main": alt ? "" : null, "data-label-alt": alt }, face,
            h("span", { class: "btn-split-label" }, get("save"))), unwrap("options")));
        } else kids.push(h("button", { type: "submit", id: get("save-id"), form: get("form"), class: "btn primary" }, face, get("save")));
      }
      footer.append(...kids.flat(3).filter(Boolean));
      this.replaceChildren(header, body, footer);
      ["title", "back", "back-name", "form", "save", "save-icon", "save-id", "save-alt", "cancel-url", "done-url"].forEach((k) => this.removeAttribute(k));
    }
    wire() {
      if (!this.dialog) return;
      // Only a press that also began on the dim area closes it, so a drag that ends there does not.
      let began = false;
      this.addEventListener("pointerdown", (e) => { began = e.target === this; });
      this.addEventListener("click", (e) => { if (e.target === this && began) this.leave(); });
      this.closer.addEventListener("click", () => this.leave());
      let pointer = null, startY = 0;
      const { handle, dialog } = this;
      handle.addEventListener("pointerdown", (e) => {
        if (!PHONE.matches) return;
        pointer = e.pointerId;
        startY = e.clientY;
        dialog.style.transition = "none";
        handle.setPointerCapture(e.pointerId);
      });
      handle.addEventListener("pointermove", (e) => { if (pointer === e.pointerId) dialog.style.transform = "translateY(" + Math.max(0, e.clientY - startY) + "px)"; });
      const end = (e) => {
        if (pointer !== e.pointerId) return;
        const moved = Math.max(0, e.clientY - startY);
        pointer = null;
        dialog.style.transition = "";
        dialog.style.transform = "";
        if (e.type === "pointerup" && moved > 90) this.leave();
      };
      handle.addEventListener("pointerup", end);
      handle.addEventListener("pointercancel", end);
    }
    leave() { if (this.onLeave) this.onLeave(); }
  }
  cd.define("window", CdWindow);

  function focusFirst(root) {
    const wanted = root.querySelector("[autofocus]");
    if (wanted) { wanted.focus({ preventScroll: true }); return true; }
    const fields = root.querySelectorAll("input:not([data-no-autofocus]):not([type=hidden]):not([type=radio]):not([type=checkbox]):not([type=file]), textarea:not([data-no-autofocus])");
    for (const el of fields) {
      if (el.disabled || el.readOnly || !el.getClientRects().length) continue;
      el.focus();
      return true;
    }
    return false;
  }

  // ---- Back ---------------------------------------------------------------
  // Every open window has a history entry, so the browser's Back, a mouse's back button and a phone's back gesture close it.
  // A window closed another way steps back over its own entry, unless the page has already gone somewhere else.
  let stepping = null; // what still has to happen once that step back has landed
  let leavingPage = false;
  if (window.navigation && window.navigation.addEventListener) {
    window.navigation.addEventListener("navigate", (e) => { if (!e.destination.sameDocument && e.navigationType !== "traverse") leavingPage = true; });
  }
  window.addEventListener("pagehide", () => { leavingPage = true; });
  window.addEventListener("pageshow", () => { leavingPage = false; });
  function stepBack(mine, then, steps) {
    const run = () => { const next = stepping; stepping = null; if (next) next(); };
    setTimeout(() => {
      if (leavingPage || !mine(history.state || {})) { if (then) then(); return; }
      stepping = then || (() => {});
      history.go(-(steps || 1));
      setTimeout(run, 600); // a browser that never says so
    }, 0);
  }
  window.addEventListener("popstate", (e) => {
    if (stepping) { // ours: the page behind did not change, so its own Back handling stays out of it
      e.stopImmediatePropagation();
      const next = stepping;
      stepping = null;
      next();
      return;
    }
    const state = e.state || {};
    const at = top();
    if (at && at.key && state.cdWindow !== at.key) {
      e.stopImmediatePropagation();
      at.close().then((closed) => { if (!closed) history.pushState({ ...(history.state || {}), cdWindow: at.key }, ""); });
      return;
    }
    // Forward onto the entry of a script's window that is gone: there is nothing to show, so step over it again.
    if (state.cdWindow && !stack.some((w) => w.key === state.cdWindow)) {
      e.stopImmediatePropagation();
      stepBack((s) => s.cdWindow === state.cdWindow);
    }
  });
  if (history.state && history.state.cdWindow) { // a reload while a window was open
    const { cdWindow, ...rest } = history.state;
    history.replaceState(rest, "");
  }

  // ---- windows made by a script ---------------------------------------------
  const session = Date.now().toString(36);
  function open(options) {
    const o = options || {};
    const el = document.createElement("cd-window");
    if (o.overlayClass) el.className = o.overlayClass;
    el.bare = !!o.bare;
    const full = document.fullscreenElement; // the browser shows nothing outside the element that fills the screen
    (full && full.nodeName !== "VIDEO" ? full : document.body).append(el);
    const { dialog, header, body, footer } = el;
    if (o.className) dialog.className += " " + o.className;
    if (o.kind) dialog.dataset.modalKind = o.kind;
    if (o.size) dialog.dataset.size = o.size;
    if (o.wide) dialog.classList.add("is-wide");
    if (o.maxWidth) dialog.style.maxWidth = o.maxWidth;
    if (o.bodyClass && body) body.className += " " + o.bodyClass;
    let settle;
    let answer = null;
    const result = new Promise((resolve) => { settle = resolve; });
    if (!o.bare) {
      const titleId = cd.id("title");
      if (o.title) {
        header.append(h("h1", { id: titleId }, o.title));
        dialog.setAttribute("aria-labelledby", titleId);
        if (o.menu && o.menu.length) {
          const more = h("button", { type: "button", class: "icon-btn action-menu-trigger", "aria-haspopup": "true", "aria-label": tr("More actions"), title: tr("More actions"), onclick: () => cd.menu(more, o.menu, { label: tr("More actions") }) }, icon("more"));
          header.append(h("div", { class: "modal-header-menu" }, more));
        }
      } else if (!o.header) {
        header.remove();
        // A heading the caller builds into the body names the window when no title was given.
        const watch = new MutationObserver(() => {
          const found = body.querySelector("h1, h2, h3");
          if (!found) return;
          found.id = found.id || titleId;
          dialog.setAttribute("aria-labelledby", found.id);
          watch.disconnect();
        });
        watch.observe(body, { childList: true });
      }
      const put = (host, what) => { if (what != null) host.append(...[].concat(what).flat(9).filter((n) => n != null && n !== false)); };
      put(body, o.body);
      footer.style.display = "none"; // shown once something is put in it
      new MutationObserver(() => { footer.style.display = footer.childElementCount ? "" : "none"; }).observe(footer, { childList: true });
      if (o.footer) put(footer, o.footer);
      else if (o.done || o.cancel) {
        const mark = o.doneIcon || { new: "plus", action: "check", find: "check" }[o.kind] || "";
        put(footer, [o.cancel === false ? null : h("button", { type: "button", class: "btn ghost", onclick: () => close() }, o.cancel || tr("Cancel")), h("span", { class: "spacer" }),
          o.done && h("button", { type: "button", class: "btn modal-done " + (o.danger ? "danger" : "primary"), onclick: () => finish() }, mark ? icon(mark) : null, mark ? " " : null, o.done)]);
      }
    }
    const returnTo = document.activeElement;
    const entry = { el, dialog, key: session + "-" + cd.id("window"), docked: false };
    let closed = false, asking = false, finishing = false;
    async function close(force) {
      if (closed) return true;
      if (asking) return false;
      if (force !== true && o.canClose) {
        asking = true;
        let ok = true;
        try { ok = (await o.canClose()) !== false; } finally { asking = false; }
        if (closed) return true;
        if (!ok) return false;
      }
      closed = true;
      drop(entry);
      el.classList.remove("is-open");
      setTimeout(() => el.remove(), 200);
      if (o.onClose) o.onClose();
      settle(answer);
      if (returnTo && returnTo.focus && returnTo.isConnected) returnTo.focus({ preventScroll: true });
      stepBack((s) => s.cdWindow === entry.key);
      return true;
    }
    // Done: submit() may take its time; false keeps the window open, an error says why and keeps it open.
    async function finish() {
      if (finishing || closed) return;
      finishing = true;
      const button = footer && footer.querySelector(".modal-done");
      if (button) { button.disabled = true; button.classList.add("is-loading"); }
      let got;
      try {
        got = o.submit ? await o.submit() : values(body);
      } catch (err) {
        cd.toast((err && err.message) || tr("Something went wrong"), { variant: "error" });
        got = false;
      }
      finishing = false;
      if (button) { button.disabled = false; button.classList.remove("is-loading"); }
      if (got === false) return;
      answer = got === undefined ? true : got;
      close(true);
    }
    el.onLeave = () => close();
    entry.close = close;
    entry.finish = o.done ? finish : null;
    raise(entry);
    history.pushState({ ...(history.state || {}), cdWindow: entry.key }, "");
    el.getBoundingClientRect(); // the first frame is drawn closed, so the fade runs
    el.classList.add("is-open");
    // A danger window with nothing to type in starts on its red button: Enter deletes, Esc cancels (István 2026-12-22).
    const red = o.danger && footer.querySelector(".modal-done.danger");
    requestAnimationFrame(() => { if (!o.body || !focusFirst(body)) (red || el.closer).focus({ preventScroll: true }); }); // focusable from the next frame
    return { el, overlay: el, dialog, header, body, footer, close, finish, result };
  }
  // The named fields of a window, as a form would send them: a tick is true or false, several of one name are a list.
  function values(root) {
    const out = {};
    root.querySelectorAll("input[name], select[name], textarea[name]").forEach((f) => {
      if (f.type === "radio" && !f.checked) { if (!(f.name in out)) out[f.name] = ""; return; }
      if (f.type === "file") { out[f.name] = f.multiple ? [...f.files] : f.files[0] || null; return; }
      if (f.type === "checkbox" && f.closest("cd-choice, .multiselect-panel")) { out[f.name] = out[f.name] || []; if (f.checked) out[f.name].push(f.value); return; }
      out[f.name] = f.type === "checkbox" ? f.checked : f.value;
    });
    return out;
  }

  // ---- the window the server fills --------------------------------------------
  let el = null, overlay = null, dialog = null, header = null, body = null, footer = null;
  const server = { get el() { return overlay; }, get dialog() { return dialog; }, close: async () => { let left = false; guardLeave(() => { left = true; goBackOrClose(); }); return left; }, docked: false };

  function ready() {
    if (el) return true;
    if (!document.body) return false;
    el = overlay = document.getElementById("modal-overlay");
    if (!el) {
      el = overlay = document.createElement("cd-window");
      el.id = "modal-overlay";
      document.body.append(el);
    }
    ({ dialog, header, body, footer } = el);
    el.onLeave = () => guardLeave(closeModal);
    el.full.addEventListener("mousedown", (e) => e.preventDefault()); // the text being written keeps the focus
    el.full.addEventListener("click", () => setFull(!dialog.classList.contains("is-full")));
    return true;
  }
  const isOpen = () => !!overlay && overlay.classList.contains("is-open");

  function friendlyErrorMessage(text) {
    try {
      const { detail } = JSON.parse(text) || {};
      if (Array.isArray(detail)) {
        const msgs = detail.map((d) => { const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null; return field ? field + ": " + d.msg : d.msg; });
        if (msgs.length) return msgs.join("; ").slice(0, 150);
      } else if (typeof detail === "string") return detail.slice(0, 150);
    } catch (err) { /* not JSON: the text itself says it */ }
    return text.slice(0, 150);
  }
  // Shows each refused field's reason under it. Returns the reasons that had no field, or null when `text` is something else.
  function applyFieldErrors(form, text) {
    form.querySelectorAll(".field.has-error").forEach((f) => f.classList.remove("has-error"));
    form.querySelectorAll(".field-error").forEach((e) => e.remove());
    let detail = null;
    try { ({ detail } = JSON.parse(text) || {}); } catch (err) { return null; }
    if (!Array.isArray(detail)) return null;
    const unmatched = [];
    let first = null;
    for (const d of detail) {
      const name = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
      const input = name ? form.querySelector('[name="' + CSS.escape(String(name)) + '"]') : null;
      const field = input && input.closest(".field");
      if (!field) { unmatched.push(name ? name + ": " + d.msg : d.msg); continue; }
      field.classList.add("has-error");
      field.append(h("span", { class: "field-error" }, d.msg));
      first = first || input;
    }
    if (first) first.focus();
    return unmatched;
  }

  let currentUrl = null;
  // The windows visited before this one, so Escape and the header's chevron can walk back to the first.
  const visited = [];
  let pendingReload = false, pendingChange = null, pendingForceReload = false;
  // Unsaved changes: the forms' values when the window arrived, and the element that opened it, which gets the focus back.
  let cleanState = null;
  let opener = null;
  let lastSaveToast = null; // carried over when the page has to reload to show the change

  // The right panel: on a list page (main[data-panel-page]) on a wide screen, an item's view window docks at the right as the
  // page's panel instead of floating over a dim area. The list stays usable next to it, a click on another row swaps the
  // panel's item, and a save inside it refreshes the list at once. Phones keep the sheet.
  const PANEL_WIDE = window.matchMedia("(min-width: 1100px)");
  let panelRow = null; // the address of the item the panel shows, to mark its row
  let closingPanel = null; // it keeps its content until it is out of sight, unless something opens in it first
  function slidePanel(opening) {
    if (!dialog.animate || (window.ccMotion && window.ccMotion.still())) return null;
    return dialog.animate([{ transform: "translateX(100%)" }, { transform: "none" }],
      { duration: 200, easing: "cubic-bezier(.2, 0, 0, 1)", direction: opening ? "normal" : "reverse", fill: opening ? "none" : "forwards" });
  }
  function setDocked(on) {
    server.docked = on;
    overlay.classList.toggle("is-docked", on);
    document.body.classList.toggle("panel-docked", on);
    dialog.setAttribute("aria-modal", on ? "false" : "true");
    lock();
  }
  function markPanelRow() {
    document.querySelectorAll(".is-panel-open").forEach((row) => row.classList.remove("is-panel-open"));
    if (!server.docked || !panelRow) return;
    document.querySelectorAll("main [data-modal]").forEach((a) => {
      if ((a.getAttribute("data-modal") || a.getAttribute("href")) !== panelRow) return;
      (a.closest(".contact-row-wrap, .kanban-card, tr") || a).classList.add("is-panel-open");
    });
  }
  const dispatchChange = (change) => !!(change && window.ccApi && window.ccApi.dispatchChange && window.ccApi.dispatchChange(change));
  // A change saved inside the docked panel goes to the list beside it now, not when the panel closes.
  function flushDocked() {
    if (!pendingReload) return;
    const own = body.querySelector("form[data-cc-change]");
    // A floating window follows each save on the page behind only when its form asks (data-cc-live: an event, a time on the calendar).
    if (!server.docked && !(own && own.hasAttribute("data-cc-live"))) return;
    if (dispatchChange(pendingChange || (own ? { type: own.getAttribute("data-cc-change"), action: "edit" } : null))) {
      pendingReload = pendingForceReload = false;
      pendingChange = null;
    }
  }
  document.addEventListener("cc-region-swapped", markPanelRow);
  PANEL_WIDE.addEventListener("change", () => { if (server.docked && !PANEL_WIDE.matches) setDocked(false); });

  function formState() {
    const parts = [];
    body.querySelectorAll("form").forEach((form) => {
      if (form.hasAttribute("data-modal-get") || form.hasAttribute("data-view-form") || (form.method || "").toLowerCase() === "get") return;
      for (const [k, v] of new FormData(form)) parts.push(k + "=" + (typeof v === "string" ? v : v.name + ":" + v.size));
    });
    return parts.join("&");
  }
  // The baseline is taken at the first press inside the window, after every field has set its own starting value.
  ["pointerdown", "keydown"].forEach((type) => {
    document.addEventListener(type, (e) => {
      if (cleanState !== null || !isOpen() || !e.isTrusted) return;
      if (overlay.contains(e.target) || (e.target.closest && e.target.closest(".multiselect-panel, .dtf-panel"))) cleanState = formState();
    }, true);
  });
  const isDirty = () => (cleanState !== null && formState() !== cleanState) || !!(cd.formEdited && cd.formEdited());

  // Runs `leave` at once, or after the user agrees to drop what they typed. Enter discards, Esc keeps editing.
  let guarding = false;
  // Leaving while files are being sent asks first; Stop ends the sending, and what arrived stays.
  async function stopUpload(inside) {
    const files = inside.querySelector("cd-uploads");
    if (files && files.adding && files.adding()) return cd.confirm(tr("Leave without adding the rest?"), { confirmLabel: tr("Leave"), cancelLabel: tr("Stay") });
    if (!files || !files.sending) return true;
    if (!(await cd.confirm(tr("Stop the upload?"), { confirmLabel: tr("Stop"), cancelLabel: tr("Keep uploading") }))) return false;
    files.stop();
    return true;
  }
  function guardLeave(leave) {
    const files = body.querySelector("cd-uploads");
    if (files && (files.sending || (files.adding && files.adding()))) { stopUpload(body).then((yes) => { if (yes) leave(); }); return; }
    if (!isDirty()) { leave(); return; }
    if (guarding) { cd.confirm(tr("Discard your changes?"), { confirmLabel: tr("Discard") }); return; } // nudges the open question
    const back = document.activeElement;
    guarding = true;
    cd.confirm(tr("Discard your changes?"), { confirmLabel: tr("Discard") }).then((yes) => {
      guarding = false;
      if (yes) leave();
      else if (back && back.isConnected) back.focus();
    });
  }

  // Split windows: the side pane folds into a strip; the choice is kept per kind of window on this device. On a phone the pane
  // sits under the main one and starts folded.
  const splitKey = (split) => "cc-split:" + split.getAttribute("data-modal-split") + (PHONE.matches ? ":phone" : "");
  function setSplitCollapsed(split, collapsed, remember) {
    split.classList.toggle("is-collapsed", collapsed);
    const toggle = split.querySelector("[data-modal-split-toggle]");
    if (toggle) {
      const label = toggle.getAttribute(collapsed ? "data-label-show" : "data-label-hide");
      toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      toggle.setAttribute("aria-label", label);
      toggle.setAttribute("title", label);
    }
    const inside = split.closest(".modal");
    if (inside) inside.classList.toggle("is-wide", !!inside.querySelector(".modal-split:not(.is-collapsed), [data-modal-wide]:not(.modal-split)"));
    if (!remember) return;
    try { localStorage.setItem(splitKey(split), collapsed ? "1" : "0"); } catch (err) { /* storage blocked: it just opens again next time */ }
  }
  function applySplits() {
    body.querySelectorAll(".modal-split[data-modal-split]").forEach((split) => {
      let stored = null;
      try { stored = localStorage.getItem(splitKey(split)); } catch (err) { /* ignore */ }
      setSplitCollapsed(split, stored === null ? PHONE.matches : stored === "1", false);
    });
  }
  document.addEventListener("click", (e) => {
    const toggle = e.target.closest && e.target.closest("[data-modal-split-toggle]");
    const split = toggle && toggle.closest(".modal-split");
    if (split) setSplitCollapsed(split, !split.classList.contains("is-collapsed"), true);
  });
  // A folded pane never hides an error: an invalid field inside it unfolds it before the browser reports it.
  document.addEventListener("invalid", (e) => {
    const split = e.target.closest && e.target.closest(".modal-split.is-collapsed");
    if (split && split.querySelector(".modal-split-side").contains(e.target)) setSplitCollapsed(split, false, false);
  }, true);

  // A window with a text editor can fill the screen (the button beside Close); Esc leaves full screen before it closes.
  function setFull(on) {
    const label = on ? tr("Leave full screen") : tr("Full screen");
    dialog.classList.toggle("is-full", on);
    el.full.setAttribute("aria-label", label);
    el.full.title = label;
    el.full.setAttribute("aria-pressed", on ? "true" : "false");
    el.full.replaceChildren(icon(on ? "minimize-2" : "maximize-2", ""));
  }

  // An item's view window or a note's window gets its own address (?open=<its URL>): Forward and a reload open it again,
  // and it can be shared. Other server windows have a plain entry. A window opened from a window adds an entry of its own, so
  // Back walks the same way as Escape and the header's chevron. Explorer keeps its own viewer history.
  const OPEN_PARAM = "open";
  let historyOwned = false;
  let depth = 0; // how many of the page's entries belong to the open window and the ones it was opened from
  const inExplorer = () => !!document.getElementById("explorer");
  const reads = (fragment) => ["view", "reader"].includes(fragment.getAttribute("data-modal-kind"));
  function rememberable(url, fragment) {
    if (typeof url !== "string" || !url.startsWith("/") || url.startsWith("//")) return false;
    if (/\/new(\/|\?|$)/.test(url.split("#")[0])) return false; // a blank "new" window is not something to come back to
    return reads(fragment) || !!fragment.querySelector("[data-modal-full]");
  }
  function addressWith(url) {
    const u = new URL(window.location.href);
    if (url) u.searchParams.set(OPEN_PARAM, url); else u.searchParams.delete(OPEN_PARAM);
    return u.pathname + u.search + u.hash;
  }
  function stateWith(url, plain) {
    const { ccOpen, cdServer, cdDepth, ...state } = history.state || {};
    if (url && !plain) state.ccOpen = url;
    if (url) { state.cdServer = true; state.cdDepth = depth; }
    return state;
  }
  window.addEventListener("popstate", (e) => {
    const state = e.state || {};
    const to = state.cdServer ? state.cdDepth || 1 : 0;
    if (isOpen() && historyOwned && to < depth) { // Back
      e.stopImmediatePropagation();
      if (isDirty()) { // the entry comes back, so Back asks again
        depth = to + 1;
        history.pushState(stateWith(currentUrl, !rememberedUrl), "", rememberedUrl ? addressWith(currentUrl) : undefined);
        guardLeave(goBackOrClose);
        return;
      }
      const url = to ? (visited.length >= to ? visited[to - 1] : state.ccOpen) : null;
      depth = to;
      if (!url) { historyOwned = false; closeModal(); return; }
      visited.length = Math.min(visited.length, to);
      rememberedUrl = !!state.ccOpen;
      openServer(url, null, true);
      return;
    }
    if (state.ccOpen) { // Forward
      e.stopImmediatePropagation();
      historyOwned = true;
      rememberedUrl = true;
      depth = to;
      if (!isOpen() || state.ccOpen !== currentUrl) openServer(state.ccOpen, null, true);
      return;
    }
    if (state.cdServer) { e.stopImmediatePropagation(); stepBack((s) => s.cdServer && !s.ccOpen); } // Forward onto a form that is gone
  });
  let rememberedUrl = false;
  function remember(url, fragment, wasOpen, pushed) {
    if (inExplorer()) return;
    const named = rememberable(url, fragment);
    if (wasOpen && historyOwned && !pushed) {
      if (named) { history.replaceState(stateWith(url), "", addressWith(url)); rememberedUrl = true; }
      return;
    }
    depth = wasOpen && historyOwned ? depth + 1 : 1;
    history.pushState(stateWith(url, !named), "", named ? addressWith(url) : undefined);
    rememberedUrl = named;
    historyOwned = true;
  }

  // One window back: the one this was opened from, or the page.
  function goBackOrClose() {
    if (visited.length) openServer(visited[visited.length - 1], null);
    else closeModal();
  }
  function goBackTo(url) { // the header's chevron names the window to go back to
    if (visited.length) visited[visited.length - 1] = url;
    else currentUrl = null;
    openServer(url, null);
  }

  function closeModal() {
    if (!isOpen()) return;
    // A window that owns a draft record (a new contact) names the address that drops it; a saved one is left alone there.
    const discard = overlay.querySelector("[data-discard-url]");
    if (discard) fetch(discard.getAttribute("data-discard-url"), { method: "POST", keepalive: true });
    const slideOut = server.docked ? slidePanel(false) : null;
    overlay.classList.remove("is-open");
    drop(server);
    if (server.docked && !slideOut) setDocked(false);
    panelRow = null;
    markPanelRow();
    const clear = () => [header, body, footer].forEach((part) => part.replaceChildren());
    if (slideOut) {
      closingPanel = slideOut;
      slideOut.finished.then(() => {
        if (closingPanel !== slideOut) return;
        closingPanel = null;
        if (isOpen()) return;
        overlay.classList.add("is-undocking"); // no fade of an empty window where the panel was
        setDocked(false);
        slideOut.cancel();
        clear();
        requestAnimationFrame(() => overlay.classList.remove("is-undocking"));
      }, () => {});
    } else clear();
    currentUrl = null;
    cleanState = null;
    visited.length = 0;
    dialog.classList.remove("is-wide");
    setFull(false);
    if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus({ preventScroll: true });
    opener = null;
    document.dispatchEvent(new CustomEvent("cc-modal-closed"));
    const finish = () => {
      if (!pendingReload) return;
      pendingReload = false;
      const change = pendingForceReload ? null : pendingChange;
      pendingChange = null;
      pendingForceReload = false;
      if (!dispatchChange(change)) refreshPage();
    };
    // Its history entry goes too, and a reload waits for that step back to land, so it reloads the page and not the window.
    if (historyOwned) {
      historyOwned = false;
      stepBack((s) => !!s.cdServer, finish, depth);
      depth = 0;
      return;
    }
    finish();
  }

  // Fills the frame from the page's #modal-target. Returns the fragment, or null when the page has none.
  function pour(html) {
    const doc = cd.parse(html);
    const found = doc.getElementById("modal-target");
    if (!found) return null;
    const fragment = document.importNode(found, true);
    customElements.upgrade(fragment);
    if (fragment.make) fragment.make();
    dialog.dataset.modalKind = fragment.getAttribute("data-modal-kind") || ""; // style.css gives each kind its width and its look
    dialog.dataset.size = fragment.getAttribute("data-size") || "";
    const parts = { header: fragment.querySelector(".modal-header"), body: fragment.querySelector(".modal-body"), footer: fragment.querySelector(".modal-footer") };
    const whole = !parts.header && !parts.body && !parts.footer;
    fill(header, parts.header);
    fill(body, whole || !parts.body ? fragment : parts.body);
    fill(footer, parts.footer);
    return fragment;
  }
  function fill(host, from) {
    host.replaceChildren(...(from ? from.childNodes : []));
    host.style.display = host.childElementCount || host.textContent.trim() ? "" : "none";
  }

  // Runs after every fill: the parts of the page's scripts that work on what arrived listen for cc-modal-content.
  function dress(fragment) {
    applySplits();
    body.querySelectorAll("details.form-details:not([open])").forEach((d) => { // nothing stored stays hidden
      if ([...d.querySelectorAll("input, textarea")].some((f) => /^(text|url|email|tel|number|textarea)$/.test(f.type) && !f.classList.contains("multiselect-new-input") && f.value.trim() !== "")) d.open = true;
    });
    document.dispatchEvent(new CustomEvent("cc-modal-content", { detail: { root: overlay } }));
    const has = (cls) => fragment.classList.contains(cls);
    dialog.classList.toggle("is-height-lg", has("modal-height-lg"));
    dialog.classList.toggle("has-cover", !!header.querySelector(".detail-cover-wrap"));
    cleanState = null;
  }
  function animateSwap() {
    dialog.classList.remove("is-swapped");
    void dialog.offsetWidth; // restart the animation cleanly
    dialog.classList.add("is-swapped");
  }

  async function refresh() {
    if (!currentUrl) return;
    const url = currentUrl;
    const html = await fetch(url).then((resp) => resp.text());
    if (url !== currentUrl) return; // another window opened meanwhile
    const fragment = pour(html);
    if (!fragment) return;
    dress(fragment);
    animateSwap();
  }

  function reloadKeepingToast() {
    if (lastSaveToast) cd.toast.next(lastSaveToast);
    window.location.reload();
  }
  // Re-renders the page's smart regions in place; a page without any is reloaded.
  function refreshPage() {
    if (!window.ccSmartRefresh) { reloadKeepingToast(); return; }
    window.ccSmartRefresh().then((done) => { if (!done) reloadKeepingToast(); });
  }

  const pathOf = (url) => new URL(url, window.location.href).pathname;
  async function openServer(url, trigger, fromHistory, swap) {
    ready();
    const wasOpen = isOpen();
    if (!wasOpen) opener = trigger || document.activeElement;
    if (trigger) trigger.classList.add("is-loading");
    let html;
    const endBusy = window.ccBusy ? window.ccBusy.begin() : null;
    try {
      html = await (window.ccPrefetch ? window.ccPrefetch.text(url) : fetch(url).then((resp) => resp.text()));
    } catch (err) {
      window.location.href = url; // offline: a normal navigation
      return;
    } finally {
      if (endBusy) endBusy();
      if (trigger) trigger.classList.remove("is-loading");
    }
    cd.floating.closeAll();
    const fragment = pour(html);
    if (!fragment) { window.location.href = url; return; } // the page is not a window
    // Returning to the window below this one pops it; the same window at another month or search stays one; anything else pushes.
    let pushed = false, popped = false;
    if (wasOpen && currentUrl && url !== currentUrl) {
      if (visited.length && visited[visited.length - 1] === url) { visited.pop(); popped = true; }
      else if (!swap && pathOf(url) !== pathOf(currentUrl)) { visited.push(currentUrl); pushed = true; }
    }
    currentUrl = url;
    if (!fromHistory) {
      if (popped && historyOwned && depth > 1) {
        depth -= 1;
        stepBack((s) => !!s.cdServer, () => { rememberedUrl = !!(history.state || {}).ccOpen; });
      } else remember(url, fragment, wasOpen, pushed);
    }
    if (closingPanel) { closingPanel.cancel(); closingPanel = null; }
    // A view window opened from a list page docks as the right panel, and so does a window marked data-modal-dock (New event
    // from a picked slot, so the slot stays in sight); whatever opens inside the panel stays in it.
    const dock = PANEL_WIDE.matches && !!document.querySelector("main[data-panel-page]") && (wasOpen ? server.docked : reads(fragment) || !!body.querySelector("[data-modal-dock]"));
    if (dock !== server.docked) setDocked(dock);
    if (dock && trigger && !overlay.contains(trigger)) panelRow = url;
    // Navigating inside an open window (a habit's month arrows) keeps an earlier change pending for close.
    if (!wasOpen) {
      pendingReload = pendingForceReload = false;
      pendingChange = null;
      raise(server);
    }
    overlay.classList.add("is-open");
    if (dock && !wasOpen) slidePanel(true);
    markPanelRow();
    dialog.classList.toggle("is-wide", (trigger && trigger.getAttribute("data-modal-size") === "wide") || !!body.querySelector("[data-modal-wide]"));
    dress(fragment);
    if (wasOpen) animateSwap();
    // A Question window starts on its red answer, so Enter deletes as it confirms elsewhere; Esc cancels (István 2026-12-22).
    if (dialog.dataset.modalKind === "question") ([...footer.querySelectorAll(".btn.danger")].pop() || footer.querySelector("[data-modal-cancel]")).focus();
    else focusFirst(body);
  }

  // ---- forms inside the server's window: sent with fetch -------------------------
  // The default closes the window and refreshes the page. data-modal-keep-open re-renders the window in place and refreshes the
  // page once it is closed; data-modal-follow shows the window its answer redirects to; data-modal-get is a search box.
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || e.defaultPrevented) return;
    if (form.hasAttribute("data-modal-get")) {
      e.preventDefault();
      const query = new URLSearchParams(new FormData(form)).toString();
      openServer(form.action + (query ? "?" + query : ""), form);
      return;
    }
    if (!overlay || !overlay.contains(form)) {
      if (form.hasAttribute("data-modal-follow")) followFromPage(e, form);
      return;
    }
    e.preventDefault();
    send(form);
  });

  async function send(form) {
    if (form.dataset.sending) return; // Enter and a click on Save at once
    const making = dialog.dataset.modalKind === "new";
    form.dataset.sending = "1";
    const button = form.querySelector('button[type="submit"]') || (form.id && overlay.querySelector('button[type="submit"][form="' + CSS.escape(form.id) + '"]'));
    const busy = (on) => {
      if (on) form.dataset.sending = "1"; else delete form.dataset.sending;
      if (button) { button.disabled = on; button.classList.toggle("is-loading", on); }
    };
    busy(true);
    let resp;
    try {
      resp = await fetch(form.getAttribute("action") || currentUrl, { method: form.getAttribute("method") || "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) });
    } catch (err) {
      cd.toast(tr("Could not save -- network error. Please try again."), { variant: "error" });
      busy(false);
      return;
    }
    if (!resp.ok) {
      const text = await resp.text().catch(() => "");
      const unmatched = applyFieldErrors(form, text);
      if (unmatched === null || unmatched.length) cd.toast(tr("Could not save: %(why)s", { why: unmatched === null ? friendlyErrorMessage(text) : unmatched.join("; ").slice(0, 150) }), { variant: "error" });
      busy(false);
      return;
    }
    // A handler that answers with a redirect to ?note= or ?error= speaks through a toast, since that page is not shown here.
    lastSaveToast = null;
    if (resp.redirected) {
      const q = new URL(resp.url, window.location.href).searchParams;
      if (q.get("error")) lastSaveToast = { message: q.get("error"), variant: "error" };
      else if (q.get("note")) lastSaveToast = { message: q.get("note") };
      if (lastSaveToast) cd.toast(lastSaveToast);
    }
    if (making && /json/.test(resp.headers.get("content-type") || "")) {
      const { note } = await resp.json().catch(() => ({}));
      if (note) cd.toast(note);
    }
    // Something new may belong anywhere on the page, so all of it is drawn again.
    const type = making ? null : form.getAttribute("data-cc-change");
    const change = type ? { type, action: form.getAttribute("data-cc-action") || "edit" } : null;
    if (form.hasAttribute("data-modal-follow") && resp.redirected) {
      // The answer is the next window (a pairing code after Connect): it replaces this one, and closing it reloads the page.
      pendingReload = pendingForceReload = true;
      currentUrl = null;
      await openServer(resp.url);
      return;
    }
    if (form.hasAttribute("data-modal-keep-open") || form.closest("[data-keep-open]")) {
      pendingReload = true;
      if (change) pendingChange = change; else pendingForceReload = true;
      await refresh();
      busy(false);
      flushDocked();
      return;
    }
    const follow = form.hasAttribute("data-follow-redirect") && resp.redirected ? new URL(resp.url, window.location.href) : null;
    if (follow && follow.origin === window.location.origin && follow.pathname !== window.location.pathname) {
      closeModal();
      window.location.href = follow.pathname + follow.search;
      return;
    }
    // A form marked data-cc-change says what changed, and the page refreshes only that part; with nobody listening it reloads.
    pendingReload = true;
    pendingChange = change;
    pendingForceReload = !change;
    closeModal();
  }

  // A page form marked data-modal-follow opens the window its answer redirects to (Settings > Connections, Connect).
  async function followFromPage(e, form) {
    e.preventDefault();
    const button = e.submitter || form.querySelector('button[type="submit"]');
    if (button) button.classList.add("is-loading");
    try {
      const resp = await fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) });
      if (resp.ok && resp.redirected) {
        await openServer(resp.url, button);
        pendingReload = pendingForceReload = true; // after opening, which starts with nothing pending
      } else cd.toast(tr("Could not connect. Please try again."), { variant: "error" });
    } catch (err) {
      form.submit();
    } finally {
      if (button) button.classList.remove("is-loading");
    }
  }

  // ---- clicks -------------------------------------------------------------------
  document.addEventListener("click", (e) => {
    if (!e.target.closest) return;
    // A menu item with data-submit-form sets one field of that form and submits it (the split Save's alternatives).
    const item = e.target.closest("[data-submit-form]");
    const form = item && document.getElementById(item.dataset.submitForm);
    if (form) {
      let field = form.querySelector('input[name="' + item.dataset.setName + '"]');
      if (!field) form.append((field = h("input", { type: "hidden", name: item.dataset.setName })));
      field.value = item.dataset.setValue;
      form.requestSubmit();
      return;
    }
    const cancel = e.target.closest("[data-modal-cancel]");
    if (cancel && overlay && overlay.contains(cancel)) {
      e.preventDefault();
      guardLeave(closeModal);
      return;
    }
    // A calendar block is both a link and something to drag: a drag that ended has already said "not a click".
    if (e.defaultPrevented) return;
    const trigger = e.target.closest("[data-modal], .modal-header-back");
    if (!trigger) return;
    e.preventDefault();
    if (trigger.classList.contains("modal-header-back")) {
      guardLeave(() => goBackTo(trigger.getAttribute("href")));
      return;
    }
    const url = trigger.getAttribute("data-modal") || trigger.getAttribute("href");
    // Another row clicked while the panel is docked: its item replaces the panel's, and what was typed there is saved first.
    if (server.docked && isOpen() && !overlay.contains(trigger)) {
      (cd.saveForms ? cd.saveForms() : Promise.resolve(true)).then((ok) => {
        if (!ok) return;
        guardLeave(() => {
          flushDocked();
          visited.length = 0;
          currentUrl = null;
          openServer(url, trigger);
        });
      });
      return;
    }
    openServer(url, trigger);
  });

  // ---- keys, on the top window only ------------------------------------------------
  const popupTakes = (e) => cd.confirm.isOpen() || !!(window.ccMdField && window.ccMdField.popupOpen(e));
  // Esc in full screen only leaves full screen, before any row or field takes it.
  window.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !isOpen() || top() !== server || !dialog.classList.contains("is-full") || cd.floating.isOpen() || popupTakes(e)) return;
    e.stopPropagation();
    e.preventDefault();
    setFull(false);
  }, true);
  document.addEventListener("keydown", (e) => {
    const at = top();
    if (!at) return;
    const active = document.activeElement;
    // A docked panel is part of the page: typing in the page's own fields never closes or saves it.
    if (at.docked && active && !at.el.contains(active) && (active.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName))) return;
    if (e.key === "Escape") {
      if (e.defaultPrevented || popupTakes(e)) return;
      at.close();
      return;
    }
    if (e.key === "Enter") {
      const loud = e.ctrlKey || e.metaKey; // from anywhere, a long text box included
      if (!loud && !(at.finish && !e.defaultPrevented && !e.shiftKey && e.target.matches && e.target.matches("input:not([type=checkbox]):not([type=radio]):not([type=file])") && !e.target.closest("form, .multiselect-panel"))) return;
      const primary = at.dialog.querySelector('.modal-footer .btn.primary[type="submit"]:not([disabled]), .modal-footer .btn-split-main:not([disabled]), .modal-footer .modal-done:not([disabled])');
      if (primary) { e.preventDefault(); primary.click(); }
      return;
    }
    if (e.key !== "Tab" || at.docked || e.defaultPrevented) return;
    const items = [...at.dialog.querySelectorAll(FOCUSABLE)].filter((node) => node.offsetParent !== null);
    if (!items.length) { e.preventDefault(); at.dialog.focus(); return; }
    const first = items[0], last = items[items.length - 1];
    if (!at.dialog.contains(active) || active === at.dialog) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
    else if (e.shiftKey && active === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
  });

  // An address with ?open= (a reload, a shared link) opens that window over the page. The page's own entry is the one
  // without it, so Back closes the window and stays on the page.
  function start() {
    ready();
    const want = new URL(window.location.href).searchParams.get(OPEN_PARAM);
    if (!want || !want.startsWith("/") || want.startsWith("//") || inExplorer()) return;
    const kept = history.state || {};
    if (kept.ccOpen === want) { // a reload of the window's own entry: open it in place, so one Back still closes it
      historyOwned = true;
      rememberedUrl = true;
      depth = kept.cdDepth || 1;
      openServer(want, null, true);
      return;
    }
    history.replaceState(stateWith(null), "", addressWith(null));
    openServer(want, null);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();

  cd.window = Object.assign(open, {
    open: (url, trigger) => openServer(url, trigger),
    // The open window becomes another one in its place, with no step back to it (New event turned into New time by its Type).
    swap: (url) => openServer(url, null, false, true),
    close: closeModal,
    refresh,
    stopUpload,
    // The open window now lives at `url` (a form whose GET made its own record, so going back reopens that record).
    setUrl: (url) => { currentUrl = url; },
    markChanged() { pendingReload = pendingForceReload = true; flushDocked(); },
    markChangedWith(change) { pendingReload = true; pendingChange = change; flushDocked(); },
    isOpen: () => stack.length > 0,
    closeAll: () => [...stack].reverse().forEach((w) => w.close()),
    // Whether anything covers the page: a page's own keys (arrows, Delete, Space) wait for it.
    covers: () => stack.some((w) => !w.docked),
  });
})();
