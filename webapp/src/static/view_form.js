// A view window that is also its object's form (templates/_view_rows.html vf_row, rules/modals-and-inputs.md). Clicking a row
// shows its inputs in place. A change saves the whole form as it is made (a text box when it is left), so a field never touched
// is sent as it was. Esc puts an open row back as it was. A new object is created by its first save that has a title, and the
// window then lives at the new object's address. Closing a row redraws the window with the saved values.
(function () {
  const FLOATING = ".multiselect-panel, .ms-panel, #multiselect-portal, .dtf-popover, .dtf-panel, .recurrence-popover, .cc-toast, .confirm-sheet, #modal-full, .nbslash, .cdx-mention-popup";
  let saving = null;
  let confirming = null; // the change a confirm sheet is asking about
  const baseline = new WeakMap(); // form -> its values as last saved
  const rowStart = new WeakMap(); // row -> its inputs' values when it opened
  const savedSinceOpen = new WeakSet(); // forms saved since a row opened

  function formOf(el) { return el && el.closest ? el.closest("form[data-view-form]") : formFor(el); }
  function openRows(form) { return form.querySelectorAll("[data-vf-row].is-open, [data-vf-block].is-open"); }
  function viewForms() { return document.querySelectorAll("#modal-overlay form[data-view-form], form[data-view-form]"); }

  // An input moved out of the form while its panel is open still names the form it belongs to.
  function formFor(el) {
    const id = el && el.getAttribute && el.getAttribute("form");
    const form = id ? document.getElementById(id) : null;
    return form && form.hasAttribute("data-view-form") ? form : null;
  }

  function state(form) {
    const parts = [];
    for (const [k, v] of new FormData(form)) parts.push(k + "=" + (typeof v === "string" ? v : v.name + ":" + v.size));
    return parts.join("&");
  }

  function fields(row) {
    return Array.from(row.querySelectorAll(":scope > .vf-editor input, :scope > .vf-editor textarea, :scope > .vf-editor select"));
  }

  function remember(row) {
    rowStart.set(row, fields(row).map((f) => [f, f.value, f.checked]));
  }

  // The fields a new object needs before its first save; a choice (radios) counts once a non-empty one is picked.
  function needed(form) {
    return (form.getAttribute("data-vf-required") || "title").split(" ").map((n) => {
      const all = Array.from(form.elements).filter((f) => f.name === n);
      if (!all.length || all[0].type !== "radio") return all[0];
      const picked = all.find((f) => f.checked);
      return { value: picked ? picked.value : "" };
    }).filter(Boolean);
  }

  // A new object has something to save once its required fields are filled; a saved one once it differs from the last save.
  function isDirty(form) {
    if (form.hasAttribute("data-vf-new")) return needed(form).every((f) => f.value.trim());
    return baseline.has(form) && state(form) !== baseline.get(form);
  }

  // Nothing saves while the window is open: the form is the buffer, and Done applies it (modals-and-inputs.md). A change only keeps its row open.
  function changed() {}

  // True once the form holds anything different from when the window was drawn.
  function edited(form) {
    return baseline.has(form) && state(form) !== baseline.get(form);
  }
  window.ccViewFormEdited = () => Array.from(viewForms()).some(edited);
  // Saves what the docked panel's view holds before another item replaces it (static/modal.js); false when a save was refused.
  window.ccViewFormSaveAll = async () => {
    if (confirming && window.ccConfirmOpen && window.ccConfirmOpen()) return false;
    if (saving) await saving;
    for (const form of Array.from(document.querySelectorAll("#modal-overlay form[data-view-form]")).filter(edited)) {
      if (form.hasAttribute("data-vf-new")) continue; // a new object with nothing to make it yet is left to the Discard question
      if (!(await save(form, false))) return false;
    }
    return true;
  };

  function rowEdited(row) {
    return (rowStart.get(row) || []).some(([f, value, checked]) => f.value !== value || f.checked !== checked);
  }

  function show(row, open) {
    row.classList.toggle("is-open", open);
    const display = row.querySelector(".vf-display");
    if (display) display.hidden = open;
    const editor = row.querySelector(":scope > .vf-editor");
    if (editor) editor.hidden = !open;
    if (open) {
      const form = formOf(row);
      const wasDirty = form && isDirty(form);
      prepare(editor);
      if (form && !wasDirty && baseline.has(form)) baseline.set(form, state(form)); // the line an empty list starts with is not a change
      remember(row);
      const boxes = editor ? Array.from(editor.querySelectorAll(BOXES + ", .dtf-input")).filter((b) => !b.closest(".multiselect")) : [];
      const first = boxes[0] || (editor && editor.querySelector(".multiselect-trigger"));
      if (first && first.mdField) first.mdField.focus(); // a long text written in the compact editor (md_field.js)
      else if (first) first.focus();
    }
  }

  // An empty list in an open row starts with one line to fill. Labels stay hidden where the row holds one box; where it holds
  // several (work, address), each box keeps its label as a small word before it.
  function prepare(editor) {
    if (!editor || editor.dataset.vfReady) return;
    editor.dataset.vfReady = "1";
    editor.querySelectorAll("[data-repeatable-add], [data-rows-add]").forEach((add) => {
      const host = document.getElementById(add.getAttribute("data-repeatable-add") || add.getAttribute("data-rows-add"));
      if (host && !host.querySelector("input:not([type=hidden]), textarea")) add.click();
    });
    labels(editor);
  }

  const BOXES = "input[type=text]:not(.dtf-input), input[type=url], input[type=email], input[type=tel], input[type=number], input:not([type]), textarea";
  function labels(editor) {
    const boxes = Array.from(editor.querySelectorAll(BOXES)).filter((b) => !b.closest(".multiselect"));
    editor.classList.toggle("vf-show-labels", boxes.length > 1);
  }

  // A line added to a list in an open row may give it a second box.
  document.addEventListener("click", (e) => {
    const add = e.target.closest && e.target.closest(".vf-inline [data-repeatable-add], .vf-inline [data-rows-add]");
    if (add) setTimeout(() => labels(add.closest(".vf-inline")), 0);
  });
  // Esc: the row's inputs go back to what they held when it opened.
  function revert(row) {
    (rowStart.get(row) || []).forEach(([f, value, checked]) => {
      if (f.value === value && f.checked === checked) return;
      f.value = value;
      f.checked = checked;
      f.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  // Saves the whole form. Resolves true when it saved.
  async function save(form, quiet) {
    if (confirming && window.ccConfirmOpen && window.ccConfirmOpen()) return confirming; //
    confirming = null; // the change is waiting for a yes: asking again would stack a second sheet
    while (saving) await saving; // one save at a time, so a new object is created once and two waiting saves never run together
    const fresh = form.hasAttribute("data-vf-new");
    if (fresh && needed(form).some((f) => !f.value.trim())) {
      if (!quiet && window.ccToast) window.ccToast({ message: "Fill in what it needs first", variant: "error" });
      return false;
    }
    if (!fresh && !isDirty(form)) return true;
    let done;
    saving = new Promise((resolve) => { done = resolve; });
    let ok = false;
    try {
      const resp = await fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) });
      const body = await resp.json().catch(() => ({}));
      if (resp.status === 409 && body.confirm && window.ccConfirmSheet) { // a change that removes things asks first
        done();
        saving = null;
        confirming = new Promise((resolve) => {
          window.ccConfirmSheet({ message: body.confirm, confirmLabel: body.confirm_label || "Confirm", onConfirm: () => {
            const yes = document.createElement("input");
            Object.assign(yes, { type: "hidden", name: body.confirm_field || "confirmed", value: "1" });
            form.appendChild(yes);
            confirming = null;
            save(form).then((r) => { yes.remove(); resolve(r); });
          }, onCancel: () => { // declined: the window stays open with the change still in the buffer
            confirming = null;
            resolve(false);
          } });
        });
        return confirming;
      }
      if (!resp.ok) {
        const message = body.error || body.message || (typeof body.detail === "string" ? body.detail : Array.isArray(body.detail) ? body.detail[0] && body.detail[0].msg : body.detail && body.detail.message) || "Could not save that change";
        if (window.ccToast) window.ccToast({ message, variant: "error" });
        return false;
      }
      ok = true;
      savedSinceOpen.add(form);
      if (body.note && window.ccToast) window.ccToast({ message: body.note });
      if (window.CCModal) window.CCModal.markChanged();
      Object.entries(body.form_values || {}).forEach(([name, value]) => { // a save route keyed by a hidden field learns the saved key
        const field = form.querySelector('input[type=hidden][name="' + name + '"]');
        if (field) field.value = value;
      });
      Object.entries(body.row_keys || {}).forEach(([name, keys]) => { // new repeatable rows learn the ids the save gave them, in order
        form.querySelectorAll('input[type=hidden][name="' + name + '"]').forEach((field, i) => { if (keys[i]) field.value = keys[i]; });
      });
      if (body.page_url && body.old_page_url === location.pathname) history.replaceState(null, "", body.page_url); // the page behind was renamed
      if (body.save_url) { // an object addressed by its name moves when it is renamed
        form.action = body.save_url;
        form.removeAttribute("data-vf-new");
        if (window.CCModal && body.view_url) window.CCModal.setUrl(body.view_url);
      } else if (fresh && body.uid) {
        const base = form.getAttribute("data-vf-new");
        form.removeAttribute("data-vf-new");
        form.action = base + body.uid + (form.getAttribute("data-vf-save-suffix") || "");
        const draft = form.querySelector('[name="draft_uid"]');
        if (draft) draft.remove(); // a buffer contact is real now: closing must not discard it
        document.querySelectorAll("#modal-overlay [data-discard-url]").forEach((el) => el.remove());
        if (window.CCModal) window.CCModal.setUrl(body.view_url || base + body.uid + (form.getAttribute("data-vf-view-suffix") || ""));
      }
      baseline.set(form, state(form));
    } finally {
      done();
      saving = null;
    }
    return ok;
  }

  // Rows close when the person moves on; once something was saved, the window is drawn again with the saved values.
  // `next` is the index of a row the person just clicked: it opens again once the window is drawn.
  async function settle(form, except, next) {
    const rows = Array.from(openRows(form)).filter((r) => r !== except);
    if (!rows.length || form.hasAttribute("data-vf-new")) return; // a new object keeps its rows open until it exists
    if (saving) await saving;
    if (savedSinceOpen.has(form) && !except && window.CCModal && !form.hasAttribute("data-vf-new")) {
      savedSinceOpen.delete(form);
      await window.CCModal.refresh();
      const fresh = next != null && document.querySelectorAll("#modal-overlay form[data-view-form] [data-vf-row]")[next];
      if (fresh) show(fresh, true);
      return;
    }
    rows.forEach((r) => { if (!rowEdited(r)) show(r, false); }); // an edited row stays open: its new value is only in the buffer until Done
  }

  document.addEventListener("click", async (e) => {
    const block = e.target.closest && e.target.closest("[data-vf-open-block]");
    if (block) {
      const wrap = block.closest("[data-vf-block]");
      wrap.classList.add("is-open");
      block.hidden = true;
      wrap.querySelector(".vf-editor").hidden = false;
      return;
    }
    const editor = e.target.closest && e.target.closest(".vf-inline");
    if (editor && e.target === editor) { // a click in the empty part of an open row lands in its box
      const box = Array.from(editor.querySelectorAll(BOXES + ", .dtf-input")).find((b) => !b.closest(".multiselect"));
      if (box) box.focus();
      return;
    }
    const value = e.target.closest && e.target.closest(".vf-v");
    if (!value || e.target.closest("a[href]")) return;
    const row = value.closest("[data-vf-row]");
    const form = formOf(row);
    if (!form || row.classList.contains("is-open")) return;
    settle(form, row);
    show(row, true);
    // A row that is one dropdown (Repeats, Kind, Status) opens its list with the same click, so picking takes one click, not two.
    const editor2 = row.querySelector(":scope > .vf-editor");
    const boxes = editor2 ? Array.from(editor2.querySelectorAll(BOXES + ", .dtf-input, textarea")).filter((b) => !b.closest(".multiselect") && !b.closest("[hidden]")) : [];
    const trigger = editor2 && editor2.querySelector(".multiselect-trigger");
    if (trigger && !boxes.length && trigger.getAttribute("aria-expanded") !== "true") setTimeout(() => trigger.click(), 0);
  });

  // A view opened as a page (an entry from the Explorer) has no window to close: Done goes back to where it came from.
  function leave() {
    const from = document.referrer && new URL(document.referrer, location.href);
    if (from && from.origin === location.origin && from.href !== location.href && history.length > 1) history.back();
    else location.href = "/";
  }

  // Done waits for a save under way, or saves a text still being typed, then closes. Runs before the modal's own close.
  document.addEventListener("click", async (e) => {
    const done = e.target.closest && e.target.closest(".modal-footer [data-modal-cancel]");
    if (!done) return;
    const page = !done.closest("#modal-overlay");
    const form = Array.from(viewForms()).find((f) => edited(f) && !f.closest("#modal-overlay") === page);
    if (!form && !saving && !confirming) {
      if (page && formOf(done.closest(".modal-footer").parentElement.querySelector("form[data-view-form]"))) { e.preventDefault(); leave(); }
      return;
    }
    e.preventDefault();
    e.stopImmediatePropagation();
    if (saving) await saving;
    let ok = true;
    if (confirming && window.ccConfirmOpen && window.ccConfirmOpen()) ok = await confirming;
    else if (form && edited(form)) ok = await save(form, false);
    if (ok && page) leave();
    else if (ok && window.CCModal) window.CCModal.close(); // a refused save keeps the window open with what was typed, and says why
  }, true);

  document.addEventListener("keydown", (e) => {
    const form = formOf(e.target);
    if (!form) return;
    const row = e.target.closest && e.target.closest("[data-vf-row]");
    if ((e.key === "Enter" || e.key === " ") && e.target.matches(".vf-v")) {
      e.preventDefault();
      e.target.click();
    } else if (e.key === "Enter" && row && e.target.matches("input:not([type=checkbox]):not([type=radio]):not([type=file])") && !e.target.closest(".multiselect")) {
      e.preventDefault(); // Enter saves the box and closes its row
      settle(form, null);
    } else if (e.key === "Escape" && row && row.classList.contains("is-open")) {
      if (window.ccMdField && window.ccMdField.popupOpen(e)) return;
      e.stopPropagation();
      revert(row);
      settle(form, null);
    }
  }, true);

  // Esc with the focus outside the form (after a click on a row's plus, say) still closes the open row before the window.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || formOf(e.target) || (e.target.closest && e.target.closest(FLOATING))) return;
    const row = document.querySelector("#modal-overlay form[data-view-form] [data-vf-row].is-open");
    if (!row) return;
    e.stopPropagation();
    revert(row);
    settle(formOf(row), null);
  }, true);

  // Clicks outside an open row close it if it holds no change; dropdown panels and pickers float elsewhere but belong to the row.
  document.addEventListener("pointerdown", (e) => {
    viewForms().forEach((form) => {
      const rows = openRows(form);
      if (!rows.length) return;
      if (Array.from(rows).some((r) => r.contains(e.target)) || (e.target.closest && e.target.closest(FLOATING))) return;
      const target = e.target.closest && e.target.closest(".vf-v");
      const row = target && target.closest("[data-vf-row]");
      if (row && savedSinceOpen.has(form)) { // the click opens that row again after the window is drawn
        e.preventDefault();
        settle(form, null, Array.from(form.querySelectorAll("[data-vf-row]")).indexOf(row));
        return;
      }
      settle(form, null);
    });
  });

  // A text box saves when it is left (its change event); every other input saves on its change.
  document.addEventListener("change", (e) => { const form = formOf(e.target); if (form) changed(form); });

  // Removing a repeatable row changes the form without a change event.
  document.addEventListener("click", (e) => {
    const remove = e.target.closest && e.target.closest("[data-rows-remove], [data-repeatable-remove]");
    const form = remove && formOf(remove);
    if (form) setTimeout(() => changed(form), 0);
  }, true);

  // The baseline is taken at the first press in a newly drawn window, after every field script has set its starting values
  // (the same moment the modal's own guard uses), so a script filling a hidden field never counts as a change.
  function settleBaseline() {
    viewForms().forEach((f) => { if (!baseline.has(f)) { baseline.set(f, state(f)); f.querySelectorAll("[data-vf-row].is-open").forEach(remember); } });
  }
  ["pointerdown", "keydown"].forEach((type) => document.addEventListener(type, (e) => { if (e.isTrusted) settleBaseline(); }, true));
  document.addEventListener("cc-modal-content", () => setTimeout(settleBaseline, 300));

  // The form is never submitted the plain way: it saves itself.
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (form && form.hasAttribute && form.hasAttribute("data-view-form")) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);

  // Calm windows (mockups/calm-2026-12-11). "Add a detail" shows a hidden empty row, already open; the line goes once every
  // row is shown.
  document.addEventListener("click", (e) => {
    const pick = e.target.closest && e.target.closest("[data-vf-reveal]");
    if (!pick) return;
    const menu = pick.closest("[data-vf-add-detail]");
    const scope = (menu && menu.closest("form[data-view-form], .modal, #modal-overlay")) || document;
    const row = scope.querySelector('[data-vf-key="' + pick.getAttribute("data-vf-reveal") + '"]');
    pick.remove();
    if (menu && !menu.querySelector("[data-vf-reveal]")) menu.hidden = true;
    if (!row) return;
    row.classList.remove("is-unset");
    const value = row.querySelector(".vf-v");
    if (value) setTimeout(() => value.click(), 0);
  });

  // The title is the window's heading: a form marked data-vf-title-heading hides its Title row and lets the heading be typed
  // into. The heading's text goes into the form's title field, so Done saves it with the rest.
  function headingTitles() {
    document.querySelectorAll("form[data-vf-title-heading]:not([data-vf-heading-ready])").forEach((form) => {
      const box = form.querySelector("[name=title]");
      const win = form.closest(".modal, .detail-page, #modal-overlay, main") || document;
      const heading = win.querySelector(".detail-title, .modal-header h1");
      if (!box || !heading) return;
      form.setAttribute("data-vf-heading-ready", "");
      const row = box.closest("[data-vf-row]");
      if (row) row.hidden = true;
      heading.setAttribute("contenteditable", "plaintext-only");
      heading.setAttribute("spellcheck", "true");
      heading.setAttribute("role", "textbox");
      heading.setAttribute("aria-label", box.getAttribute("aria-label") || "Title");
      heading.classList.add("is-editable-title");
      heading.addEventListener("input", () => {
        box.value = heading.textContent.replace(/\s+/g, " ").trim();
        box.dispatchEvent(new Event("input", { bubbles: true }));
      });
      heading.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") { ev.preventDefault(); heading.blur(); }
        if (ev.key === "Escape") { heading.textContent = box.defaultValue; box.value = box.defaultValue; ev.stopPropagation(); heading.blur(); }
      });
      heading.addEventListener("blur", () => { if (!heading.textContent.trim()) heading.textContent = box.value = box.defaultValue; });
    });
  }
  document.addEventListener("cc-modal-content", () => setTimeout(headingTitles, 0));
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", headingTitles);
  else headingTitles();
})();
