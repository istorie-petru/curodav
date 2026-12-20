// Curodav's inputs for pages drawn in the browser (Sound, Plack, Pineart, Captures). Each one writes the same markup as
// its template macro, so the same stylesheet and the same behaviour scripts serve both (István 2026-12-17: the apps use
// Curodav's parts, never their own):
//   CCUI.dateField  = _date_time_fields.html date_field   (date_time_fields.js opens Curodav's day picker)
//   CCUI.upload     = _inputs.html upload_input            (upload_zone.js: drop, file name, clear; folders too)
//   CCUI.pageDrop   = the drop overlay a page shows while files are dragged over it
//   CCUI.switchBox  = _inputs.html switch_input
//   CCUI.field      = a shelf (label) above one control, as in a window
(function () {
  "use strict";
  const CCUI = (window.CCUI = window.CCUI || {});
  const t = (text, vars) => (window.t ? window.t(text, vars) : text);

  function h(tag, attrs, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : v);
    }
    kids.flat().forEach((kid) => { if (kid != null && kid !== false) node.append(kid.nodeType ? kid : String(kid)); });
    return node;
  }
  const icon = (name) => (CCUI.icon ? CCUI.icon(name) : h("span"));
  const weekStart = () => document.documentElement.dataset.weekStart || "monday";

  // A day: {label, value (YYYY-MM-DD), name, short, onChange(value)}. `set` changes it without calling onChange.
  CCUI.dateField = function dateField(opts) {
    const o = opts || {};
    const label = o.label || t("Date");
    const hidden = h("input", { type: "hidden", class: "dtf-value", name: o.name || null, value: "" });
    const typed = h("input", { type: "text", class: "dtf-input", autocomplete: "off", spellcheck: "false", "aria-label": label });
    const button = h("button", { type: "button", class: "dtf-btn", tabindex: "-1", "aria-label": t("Choose %(a)s", { a: label.toLowerCase() }), "aria-haspopup": "dialog" }, icon("chevron-down"));
    const el = h("div", { class: "dtf dtf-date", "data-dtf": "date", "data-dtf-short": o.short === false ? null : true, "data-dtf-week-start": weekStart() }, typed, button, hidden);
    let quiet = false;
    const set = (value) => {
      quiet = true;
      if (window.CCDateField) window.CCDateField.set(hidden, value ? String(value).slice(0, 10) : "");
      else hidden.value = value || "";
      quiet = false;
    };
    if (o.value) {
      // date_time_fields.js writes the shown text; before it runs (the field is not in the page yet) the value waits.
      hidden.value = String(o.value).slice(0, 10);
      requestAnimationFrame(() => set(hidden.value));
    }
    hidden.addEventListener("change", () => { if (!quiet && o.onChange) o.onChange(hidden.value); });
    return { el, input: hidden, set, value: () => hidden.value, focus: () => typed.focus(), open: () => button.click() };
  };

  // The upload input: {label, accept, multiple, large, formats, name, folders, wanted(file) -> bool, onFiles(files, skipped)}.
  // `large` is the drop zone that fills an upload window. With `folders`, dropped folders are opened and their files taken.
  CCUI.upload = function upload(opts) {
    const o = opts || {};
    const label = o.label || t("Choose");
    const input = h("input", { type: "file", name: o.name || null, accept: o.accept || null, multiple: !!o.multiple, "aria-label": label });
    if (o.inputClass) input.className = o.inputClass;
    const value = h("span", { class: "upload-input-value" + (o.large ? " upload-zone-label" : ""), "data-upload-value": "", "data-empty": label }, o.current || label);
    const zone = h("label", { class: o.large ? "upload-zone" : "upload-input-box", "data-upload-zone": "", "data-upload-folders": o.folders ? "" : null },
      icon("upload"), value, o.large && o.formats ? h("span", { class: "upload-zone-formats" }, o.formats) : null, input);
    const clear = h("button", { type: "button", class: "icon-btn upload-input-clear", "data-upload-clear": "", "aria-label": t("Clear the file"), title: t("Clear the file"), hidden: !o.current }, icon("x"));
    const el = h("div", { class: "upload-input" + (o.large ? " upload-input-large" : ""), "data-upload-input": "", "data-upload-stored": o.current ? "" : null }, zone, o.large ? null : clear);
    if (o.wanted) zone.ccWanted = o.wanted;
    input.addEventListener("change", () => {
      if (input.dataset.ccCropped !== undefined || !o.onFiles) return;
      const all = Array.from(input.files || []);
      const files = o.wanted ? all.filter(o.wanted) : all;
      if (all.length) o.onFiles(files, all.length - files.length);
    });
    return { el, input, zone, clear: () => clear.click(), choose: () => input.click() };
  };

  // While files are dragged over the page: a card in the middle says what a drop does. {title, note, wanted, folders,
  // when() -> bool (false: let the drop be), onFiles(files, skipped)}. Drops on an upload box are left to the box.
  CCUI.pageDrop = function pageDrop(opts) {
    const o = opts || {};
    const overlay = h("div", { class: "page-drop", hidden: true, "aria-hidden": "true" },
      h("div", { class: "page-drop-card" }, icon("upload"), h("strong", {}, o.title || t("Drop to add")), o.note ? h("span", {}, o.note) : null));
    document.body.append(overlay);
    let depth = 0;
    const files = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
    const active = (e) => files(e) && (!o.when || o.when()) && !(e.target.closest && e.target.closest("[data-upload-zone], .cropper-overlay"));
    document.addEventListener("dragenter", (e) => { if (!files(e) || (o.when && !o.when())) return; depth++; overlay.hidden = false; });
    document.addEventListener("dragleave", () => { if (depth && --depth === 0) overlay.hidden = true; });
    // Files are never opened by the browser itself, also when dropped beside an open window (it would leave the app).
    document.addEventListener("dragover", (e) => { if (files(e)) e.preventDefault(); });
    document.addEventListener("drop", (e) => {
      depth = 0;
      overlay.hidden = true;
      if (!files(e)) return;
      e.preventDefault();
      if (!active(e)) return;
      take(e.dataTransfer, o).then(([got, skipped]) => { if (got.length || skipped) o.onFiles(got, skipped); });
    });
    return overlay;
  };

  // The files of a drop, opening folders when asked: resolves [files, skipped].
  function take(transfer, o) {
    const wanted = o.wanted || (() => true);
    if (o.folders && CCUI.dropped) return CCUI.dropped(transfer, wanted).then((r) => [r.files, r.skipped]);
    const all = Array.from(transfer.files || []);
    const kept = all.filter(wanted);
    return Promise.resolve([kept, all.length - kept.length]);
  }
  CCUI.takeDrop = take;

  // A yes or no: {label, checked, onChange(checked)}.
  CCUI.switchBox = function switchBox(opts) {
    const o = opts || {};
    const input = h("input", { type: "checkbox", role: "switch", "aria-label": o.label || null });
    input.checked = !!o.checked;
    if (o.onChange) input.addEventListener("change", () => o.onChange(input.checked));
    return { el: h("span", { class: "switch" }, input, h("span", { class: "slider" })), input };
  };

  // A shelf above one control, as every window's fields have.
  CCUI.field = function field(label, control) {
    return h("div", { class: "field" }, h("label", {}, label), control.el || control);
  };

  CCUI.h = CCUI.h || h;
})();
