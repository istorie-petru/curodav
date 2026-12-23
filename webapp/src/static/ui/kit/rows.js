// The rows of a view: a label on the left, its value on the right, and a click on the value swaps in the editor for it.
//   <cd-inspector> holds <cd-row>s. A row saves by itself: it says Saving…, then a tick says Saved; a refused save puts the old
//   value back and a toast says why. Only the row repaints. Four ways to use one:
//
//   from the server, saved field by field:
//     <cd-row icon="flag" label="Status" field="status" url="/tasks/1/field" empty="None" secret>shown value
//       <template slot="edit"><cd-choice ...></template></cd-row>          posts {field, value} and fires cc-vi-saved
//     `cell` leaves the label out: the element is the value cell alone (a title, a chip).
//   from a script:
//     cd("row", { key, icon, label, value, show(value) -> text|node, empty, edit, choices, max, split, join, quiet, save(value) -> saved value })
//     edit: "text" | "long" | "number" | "date" | "choice" (one of `choices`) | "choices" (up to `max`) | function(row)
//   as an element: without `save` it fires cd-save with detail {key, value, wait(promise)}
//   in a view's form (saved together by Done): <cd-row form-row icon label key open unset><div slot="show">..</div><div slot="edit">inputs</div></cd-row>
//
//   inspector.add(row options), .addDetail([{key, label, icon, add() -> options}]) ("Add a detail"), .row(key), .set(key, value)
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const FLOATING = ".multiselect-panel, .dtf-panel, .parts-panel, .action-menu-panel, .toast";
  const failed = (error) => cd.toast((error && error.message) || tr("Could not save that change"), { variant: "error" });
  const isEmpty = (value) => (Array.isArray(value) ? !value.length : value == null || String(value).trim() === "");

  // An open input that holds nothing says so in the row's quiet words ("Add a date"), the same for every kind: a choice shows them in
  // place of "None", a box until the cursor is in it. `words` come from the row's quiet value; a day and a time have their own.
  cd.quiet = (host, words) => {
    if (words) host.style.setProperty("--vf-empty", JSON.stringify(words)); // a long text (md_field.css)
    host.querySelectorAll("cd-choice, cd-tags").forEach((c) => {
      if (words) c.quiet = words;
      if (c.summarise && c.panel) c.summarise();
    });
    host.querySelectorAll(".dtf-input").forEach((box) => { box.placeholder = words || (box.closest("cd-date-time-field") ? tr("Add a day and time") : box.closest("cd-time-field") ? tr("Add a time") : tr("Add a date")); });
    if (words) host.querySelectorAll("input:is([type=text], [type=url], [type=email], [type=tel], [type=number], :not([type])), textarea").forEach((box) => {
      if (!box.placeholder && !box.closest(".multiselect, .dtf")) box.placeholder = words;
    });
  };
  // An input nothing was written for still says something: one word, the same everywhere, so no row looks unfinished.
  const blank = (host) => {
    host.style.setProperty("--vf-empty", JSON.stringify(tr("Add")));
    host.querySelectorAll("input:is([type=text], [type=url], [type=email], [type=tel], [type=number], :not([type])), textarea").forEach((box) => {
      if (!box.placeholder && !box.closest(".multiselect, .dtf, cd-date-field, cd-time-field, cd-date-time-field") && !box.readOnly) box.placeholder = tr("Add");
    });
  };
  // Every open row under `root`; a line of a row that opens into several has no words of its own.
  cd.quietAll = (root) => root.querySelectorAll(".vf-inline").forEach((host) => {
    if (host.closest("template")) return;
    const said = host.parentElement.querySelector(":scope > .vf-v .vi-empty");
    const words = said && !host.querySelector(".vf-part") ? said.textContent.trim() : "";
    cd.quiet(host, words);
    if (!words) blank(host);
  });

  class CdRow extends cd.Element {
    constructor() {
      super();
      // What a script gives a row; the same names work as attributes where they are plain text.
      this.key = this.icon = this.label = this.value = this.show = this.empty = this.edit = this.choices = this.max = this.split = this.join = this.quiet = this.save = this.onClick = undefined;
    }
    opt(name) { const v = this[name]; return v !== undefined ? v : this.getAttribute(name); }

    build() {
      const label = this.opt("label") || "";
      const editLabel = tr("Edit %(a)s", { a: label.toLowerCase() });
      const kids = [...this.childNodes];
      const name = this.iconName = this.opt("icon");
      const face = () => h("span", { class: "vi-k" }, name ? icon(name) : null, label);
      if (this.hasAttribute("form-row")) {
        const shown = kids.find((k) => k.nodeType === 1 && k.getAttribute("slot") === "show"), editor = kids.find((k) => k.nodeType === 1 && k.getAttribute("slot") === "edit");
        // A yes or no shows its switch at all times: a click flips it, and the row never changes its look.
        const only = editor.querySelectorAll("input:not([type=hidden]), textarea, select, cd-choice, cd-tags, cd-look, cd-parts, cd-stepper, cd-slider, cd-date-field, cd-time-field, cd-date-time-field, cd-upload, cd-reminders, cd-recurrence, cd-switch");
        const switchOnly = only.length === 1 && only[0].matches("cd-switch");
        if (switchOnly) this.dataset.always = "";
        // A row whose input opens a menu shows the menu's chevron closed and open alike (István, 2026-12-22); a value of several
        // parts draws its own.
        const drops = !editor.querySelector("cd-parts") && editor.querySelector("cd-choice, cd-tags, cd-look, cd-date-field, cd-time-field, cd-date-time-field, cd-recurrence, cd-reminders, .multiselect, .dtf");
        if (drops && shown) shown.append(h("span", { class: "vf-chev", "aria-hidden": "true" }, icon("chevron-down")));
        const open = this.flag("open") || switchOnly;
        this.classList.add("vi-row", "vf-row");
        if (open) this.classList.add("is-open");
        if (this.flag("unset") && !open) this.classList.add("is-unset");
        this.dataset.vfRow = "";
        if (this.getAttribute("key")) this.dataset.vfKey = this.getAttribute("key");
        editor.removeAttribute("slot");
        editor.className = "vf-editor vi-edit vf-inline";
        editor.hidden = !open;
        if (open) setTimeout(() => cd.rowAdded(this), 0); // a card added to a window already open
        this.replaceChildren(face(), h("div", { class: "vi-v vf-v", tabindex: "0", role: "button", "aria-label": editLabel }, h("span", { class: "vi-display vf-display", hidden: open }, shown ? [...shown.childNodes] : [])), editor);
        ["form-row", "label", "icon", "open", "unset", "key"].forEach((k) => this.removeAttribute(k));
        return;
      }
      const editor = kids.find((k) => k.nodeName === "TEMPLATE" && k.getAttribute("slot") === "edit");
      const cell = this.hasAttribute("cell");
      const display = h("span", { class: "vi-display" }, kids.filter((k) => k !== editor));
      const field = this.getAttribute("field");
      const host = cell ? this : h("div");
      host.classList.add("vi-v");
      if (editor) editor.className = "vi-editor";
      host.replaceChildren(...[display, editor].filter(Boolean));
      if (field) {
        host.dataset.viField = field;
        host.dataset.viUrl = this.getAttribute("url") || "";
        host.dataset.viEmpty = this.opt("empty") || "";
        if (this.flag("secret")) host.dataset.viSecret = "";
      }
      if (field || this.opt("edit") || this.onClick) {
        host.classList.add("vi-editable");
        host.tabIndex = 0;
        host.setAttribute("role", "button");
        if (!host.hasAttribute("aria-label")) host.setAttribute("aria-label", this.onClick && !this.opt("edit") ? label : editLabel);
      }
      if (cell) this.removeAttribute("label");
      else {
        this.classList.add("vi-row");
        const key = this.opt("key");
        if (key) this.dataset.key = key;
        this.replaceChildren(face(), host);
        if (this.show || this.value !== undefined || this.empty !== undefined) this.repaint();
      }
      ["field", "url", "secret", "icon", "empty", "cell"].forEach((k) => { if (k !== "empty" || field) this.removeAttribute(k); });
    }
    wire() {
      this.v = this.classList.contains("vi-v") ? this : this.querySelector(":scope > .vi-v");
      this.display = this.v && this.v.querySelector(":scope > .vi-display");
      if (!this.v || this.v.classList.contains("vf-v") || !this.v.classList.contains("vi-editable")) return;
      this.v.addEventListener("click", (e) => {
        if (e.target.closest(".vi-edit, a[href], button")) return;
        if (this.onClick && !this.opt("edit")) this.onClick(this, e); else this.start();
      });
      this.v.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && this.v.classList.contains("is-editing")) {
          if (window.ccMdField && window.ccMdField.popupOpen(e)) return;
          e.preventDefault();
          e.stopPropagation(); // the window stays open
          this.leave(false);
        } else if ((e.key === "Enter" || e.key === " ") && e.target === this.v) {
          e.preventDefault();
          if (this.onClick && !this.opt("edit")) this.onClick(this, e); else this.start();
        } else if (e.key === "Enter" && e.target.matches && e.target.matches(".vi-edit .vi-input") && (e.target.nodeName === "INPUT" || ((e.ctrlKey || e.metaKey) && !this.v.dataset.viField))) {
          e.preventDefault();
          e.stopPropagation();
          this.leave(true);
        }
      }, true);
    }

    // ---- drawing ----
    repaint() {
      const display = this.display || this.querySelector(".vi-display");
      if (isEmpty(this.value)) { display.replaceChildren(h("span", { class: "vi-empty" }, this.opt("empty") || "")); return; }
      const made = this.show ? this.show(this.value) : String(this.value);
      display.replaceChildren(made && made.nodeType ? made : h("span", { class: "vi-text" }, made == null ? "" : String(made)));
    }
    // From outside: the row's value is now this one.
    paint(value) { this.value = value; this.make(); this.repaint(); }
    shut() {
      const box = this.v.querySelector(":scope > .vi-edit");
      this.leave = () => {}; // taking the focused input away blurs it, which would leave the row a second time
      if (box) box.remove();
      this.display.hidden = false;
      this.v.classList.remove("is-editing");
      if (this.away) { document.removeEventListener("pointerdown", this.away, true); this.away = null; }
    }
    leave() {}

    // ---- saving ----
    async post(value) {
      const { viUrl: url, viField: field } = this.v.dataset;
      const resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ field, value }) });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.error || tr("Could not save that change"));
      document.dispatchEvent(new CustomEvent("cc-vi-saved", { detail: { url, field, body } }));
      if (body.undo) offerUndo(body.undo);
    }
    async store(value) {
      if (this.v.dataset.viField) return this.post(value);
      if (this.save) return this.save(value);
      let waiting;
      this.dispatchEvent(new CustomEvent("cd-save", { bubbles: true, detail: { key: this.opt("key"), value, wait: (promise) => { waiting = promise; } } }));
      return waiting;
    }
    // Saves, and shows it. `draw` repaints a row the server wrote; a script's row draws its value itself. Resolves whether it was saved.
    async commit(value, draw) {
      const sign = this.opt("quiet") != null && this.opt("quiet") !== false ? { done() {}, failed() {} } : cd.saving(this.v); // `quiet`: a choice kept on the page
      try {
        const saved = await this.store(value);
        if (draw) draw();
        else { this.value = saved === undefined ? value : saved; this.repaint(); }
        sign.done();
        return true;
      } catch (error) {
        sign.failed();
        if (!draw) this.repaint();
        failed(error);
        return false;
      }
    }

    // ---- editing ----
    start() {
      if (!this.v || this.v.classList.contains("is-editing") || this.v.classList.contains("is-saving")) return;
      const edit = this.opt("edit");
      if (typeof edit === "function") { edit(this); return; }
      if (edit === "choice" || edit === "choices") { this.pick(edit === "choices"); return; }
      const tpl = this.v.querySelector(":scope > template.vi-editor");
      if (!tpl && !edit) return;
      const box = h("div", { class: "vi-edit" });
      if (tpl) box.append(document.importNode(tpl.content, true));
      this.v.classList.add("is-editing");
      this.display.hidden = true;
      this.v.insertBefore(box, tpl ? tpl : this.display);
      if (tpl) this.openTemplate(box, tpl); else this.openOwn(box, edit);
      this.away = (e) => { if (!this.v.contains(e.target) && !(e.target.closest && e.target.closest(FLOATING))) this.leave(true); };
      document.addEventListener("pointerdown", this.away, true);
    }

    openOwn(box, edit) {
      if (edit === "date") {
        const before = this.value || "";
        const field = cd("date-field", { label: this.opt("label"), value: before, onchange: () => { const now = field.value; this.shut(); if (now !== before) this.commit(now || null); } });
        box.append(field);
        this.leave = () => this.shut();
        field.focus();
        field.open();
        return;
      }
      const before = Array.isArray(this.value) ? this.value.join(this.join || ", ") : this.value == null ? "" : String(this.value);
      const input = edit === "long" ? h("textarea", { class: "vi-input", rows: "3", "aria-label": this.opt("label") })
        : h("input", { class: "vi-input", type: "text", inputmode: edit === "number" ? "numeric" : null, autocomplete: "off", "aria-label": this.opt("label") });
      input.value = before;
      box.append(input);
      if (edit === "long") {
        const grow = () => { input.style.height = "auto"; input.style.height = input.scrollHeight + "px"; };
        input.addEventListener("input", grow);
        grow();
      }
      this.leave = (keep) => {
        const now = input.value.trim();
        this.shut();
        if (!keep || now === before.trim()) return;
        const value = this.split ? now.split(this.split).map((x) => x.trim()).filter(Boolean) : edit === "number" ? (now === "" ? null : Number(now)) : now;
        if (edit === "number" && value !== null && !Number.isFinite(value)) { failed({ message: tr("%(label)s must be a number", { label: this.opt("label") }) }); return; }
        this.commit(value);
      };
      input.addEventListener("blur", () => { if (box.isConnected) this.leave(true); });
      input.focus();
      if (edit !== "long") input.select();
    }

    // The editor the server wrote into the template: a choice, a day, or a text.
    openTemplate(box, tpl) {
      const choice = box.querySelector("cd-choice, cd-tags"), date = box.querySelector("cd-date-field, cd-time-field"), text = box.querySelector("textarea, input.vi-input");
      this.leave = () => this.shut();
      if (choice) {
        choice.addEventListener("change", (e) => { if (e.target === choice) this.chosen(choice, tpl); });
        choice.addEventListener("cd-close", () => setTimeout(() => { if (box.isConnected && !choice.isOpen) this.shut(); }, 0));
        choice.open();
        if (!choice.panel.contains(document.activeElement)) choice.trigger.focus({ preventScroll: true });
      } else if (date) {
        date.addEventListener("change", () => {
          const value = date.value, shown = value ? date.querySelector(".dtf-input").value : "";
          this.shut();
          this.commit(value || null, () => { this.draw(shown); tpl.content.querySelector(date.localName).setAttribute("value", value); });
        });
        date.focus();
      } else if (text) {
        this.leave = (keep) => { if (keep) this.wrote(text, tpl); else this.shut(); };
        const out = () => { if (box.isConnected && this.v.classList.contains("is-editing")) this.leave(true); };
        // A long text in the compact editor (md_field.js) is left when the focus leaves that editor, not its hidden box.
        text.addEventListener("blur", () => { if (!text.classList.contains("md-source")) out(); });
        text.addEventListener("md-field-leave", out);
        text.focus();
        if (text.setSelectionRange && /^(text|textarea|search|url|tel)$/.test(text.type)) text.setSelectionRange(text.value.length, text.value.length);
      }
    }
    draw(text, cls) { this.display.replaceChildren(h("span", { class: text ? cls || "vi-text" : "vi-empty" }, text || this.v.dataset.viEmpty || "")); }

    // A list: one choice saves and closes; ticks save the whole list each time and stay open.
    async chosen(choice, tpl) {
      const on = choice.options.filter((i) => i.checked);
      const words = on.map((i) => i.closest("label").querySelector("span:not(.icon)").textContent.trim());
      const keep = () => tpl.content.querySelectorAll("cd-option").forEach((o) => o.toggleAttribute("checked", on.some((i) => i.value === (o.getAttribute("value") || ""))));
      if (choice.single) {
        const [input] = on;
        if (!input) return;
        this.shut();
        await this.commit(input.value, () => {
          keep();
          if (input.dataset.color) this.display.replaceChildren(h("span", { class: "cell-tag tag-" + input.dataset.color }, words[0]));
          else this.draw(input.value ? words[0] : "");
        });
        return;
      }
      const was = [...tpl.content.querySelectorAll("cd-option[checked]")].map((o) => o.getAttribute("value"));
      const ok = await this.commit(on.map((i) => i.value), () => {
        keep();
        if (!on.length) { this.draw(""); return; }
        this.display.replaceChildren(...on.flatMap((i, n) => [h("span", { class: "cell-tag cal-" + (i.dataset.color || "gray") }, words[n]), " "]));
      });
      if (!ok) choice.value = was;
    }
    async wrote(area, tpl) {
      const value = area.value.trim();
      const own = tpl.content.querySelector("textarea, input.vi-input");
      const before = own.nodeName === "TEXTAREA" ? own.textContent : own.getAttribute("value") || "";
      // A secret is typed fresh and never shown: an empty editor changes nothing, and the row keeps its mask.
      if (this.v.dataset.viSecret !== undefined) {
        this.shut();
        if (value) await this.commit(value, () => {});
        return;
      }
      const html = area.mdField ? area.mdField.html() : null;
      this.shut();
      if (value === before.trim()) return;
      await this.commit(value, () => {
        if (own.nodeName === "TEXTAREA") own.textContent = value; else own.setAttribute("value", value);
        if (html !== null && value) { const view = h("div", { class: "md-view" }); view.innerHTML = html; this.display.replaceChildren(view); }
        else this.draw(value, own.nodeName === "TEXTAREA" ? "detail-text" : "vi-text");
      });
    }

    // One or several of `choices` ([[value, label, extra], ...] or a function): the floating menu, ticks saved one at a time.
    pick(several) {
      const list = (typeof this.choices === "function" ? this.choices() : this.choices) || [];
      const options = { align: "left", label: this.opt("label"), find: list.length > 7 ? tr("Search") : null };
      if (!several) {
        cd.menu(this.v, list.map(([value, label, extra]) => ({ label, checked: value === this.value, ...(extra || {}), onSelect: () => { if (value !== this.value) this.commit(value); } })), options);
        return;
      }
      const picked = new Set(this.value || []);
      cd.menu(this.v, list.map(([value, label]) => ({ label, checked: picked.has(value), stay: true, onSelect: async () => {
        const was = new Set(picked);
        if (picked.has(value)) picked.delete(value);
        else if (this.max && picked.size >= this.max) { cd.toast(tr("At most %(n)s", { n: this.max })); return false; }
        else picked.add(value);
        if (!(await this.commit([...picked]))) { picked.clear(); was.forEach((x) => picked.add(x)); }
        return picked.has(value);
      } })), options);
    }
  }
  cd.define("row", CdRow);

  // A save that can be taken back says how: the toast offers Undo, which posts the field to the given address.
  function offerUndo(undo) {
    cd.toast({ message: undo.message, duration: 12000, actionLabel: tr("Undo"), onAction: async () => {
      const back = await fetch(undo.url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ field: undo.field }) });
      if (back.ok) { cd.toast(tr("%(field)s put back", { field: undo.field })); document.dispatchEvent(new CustomEvent("cc-view-refresh")); }
      else cd.toast(tr("Could not undo that"), { variant: "error" });
    } });
  }

  // For a window a script makes with cd.window({kind: "view"}): a titled soft card of rows, and one row whose input is always open.
  // They look as vi_rows and open_row (templates/_view_rows.html) do.
  cd.rows = (title, ...rows) => h("div", { class: "vi-group" }, title ? h("div", { class: "settings-window-title", role: "heading", "aria-level": "2" }, title) : null, h("div", { class: "vi-rows" }, rows));
  cd.openRow = (name, label, ...control) => {
    const input = control.find((c) => c && c.matches && c.matches("input, textarea"));
    if (input && !input.hasAttribute("aria-label")) input.setAttribute("aria-label", label);
    const row = h("div", { class: "vi-row vf-row is-open" + (input && input.nodeName === "TEXTAREA" ? " vf-row-text" : "") }, h("span", { class: "vi-k" }, icon(name), label), h("div", { class: "vf-editor vi-edit vf-inline" }, control));
    setTimeout(() => cd.quietAll(row), 0); // once its elements are drawn
    return row;
  };

  cd.define("inspector", class extends cd.Element {
    build() { this.classList.add("vi-rows"); }
    add(options) {
      const row = options.nodeType ? options : cd("row", options);
      const line = this.querySelector(":scope > .vf-add-detail");
      if (line) line.before(row); else this.append(row);
      row.make();
      return row;
    }
    row(key) { return [...this.querySelectorAll("cd-row")].find((r) => r.opt("key") === key || r.dataset.key === key); }
    set(key, value) { const row = this.row(key); if (row) row.paint(value); }
    // "Add a detail": only rows with a value show; this line lists the empty ones, and the picked one opens at once.
    addDetail(items) {
      const old = this.querySelector(":scope > .vf-add-detail");
      if (old) old.remove();
      const left = () => items.filter((it) => !this.row(it.key));
      if (!left().length) return;
      const button = h("button", { type: "button", class: "action-menu-trigger vf-add-detail-btn", "aria-haspopup": "menu" }, icon("plus"), h("span", {}, tr("Add a detail")));
      button.addEventListener("click", () => cd.menu(button, left().map((it) => ({ label: it.label, icon: it.icon, onSelect: () => {
        const made = this.add(it.add());
        this.addDetail(items);
        made.start();
      } })), { align: "left", label: tr("Add a detail") }));
      this.append(h("div", { class: "vf-add-detail" }, button));
    }
  });
})();

// A view window that is also its object's form (<form data-view-form> with <cd-row form-row>s). Clicking a row
// shows its inputs in place. A change saves the whole form as it is made (a text box when it is left), so a field never touched
// is sent as it was. Esc puts an open row back as it was. Closing a row redraws the window with the saved values.
// A window that makes something (kind "new") uses the same rows, all open, in a plain form that its Create button sends.
(function () {
  "use strict";
  const { h, tr } = cd;
  const FLOATING = ".multiselect-panel, .dtf-panel, .parts-panel, .action-menu-panel, .recurrence-popover, .toast, #modal-full, .nbslash, .cdx-mention-popup";
  let saving = null;
  let confirming = null; // the change a confirm sheet is asking about
  const baseline = new WeakMap(); // form -> its values as last saved
  const rowStart = new WeakMap(); // row -> its inputs' values when it opened
  const savedSinceOpen = new WeakSet(); // forms saved since a row opened

  function formOf(el) { return el && el.closest ? el.closest("form[data-view-form]") : formFor(el); }
  function openRows(form) { return form.querySelectorAll("[data-vf-row].is-open:not([data-always]), [data-vf-block].is-open"); }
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

  cd.rowAdded = (row) => { if (!rowStart.has(row)) remember(row); };

  // True once the form differs from the last save.
  function edited(form) {
    return baseline.has(form) && state(form) !== baseline.get(form);
  }
  cd.formEdited = () => Array.from(viewForms()).some(edited);
  // Saves what the docked panel's view holds before another item replaces it (window.js); false when a save was refused.
  cd.saveForms = async () => {
    if (confirming && cd.confirm.isOpen()) return false;
    if (saving) await saving;
    for (const form of Array.from(document.querySelectorAll("#modal-overlay form[data-view-form]")).filter(edited)) {
      if (!(await save(form))) return false;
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
      const wasDirty = form && edited(form);
      prepare(editor);
      if (form && !wasDirty && baseline.has(form)) baseline.set(form, state(form)); // the line an empty list starts with is not a change
      remember(row);
      const boxes = editor ? Array.from(editor.querySelectorAll(BOXES + ", .dtf-input")).filter((b) => !b.closest(".multiselect, cd-parts")) : [];
      const first = boxes[0] || (editor && editor.querySelector(".multiselect-trigger, .parts-trigger"));
      if (first && first.mdField) first.mdField.focus(); // a long text written in the compact editor (md_field.js)
      else if (first) first.focus();
    }
  }

  // A row that is one dropdown (Repeats, Kind, Status), a day or a value of several parts opens its menu with the same click.
  function openMenu(row) {
    const editor2 = row.querySelector(":scope > .vf-editor");
    const boxes = editor2 ? Array.from(editor2.querySelectorAll(BOXES + ", .dtf-input, textarea")).filter((b) => !b.closest(".multiselect, cd-parts") && !b.closest("[hidden]")) : [];
    const parts = editor2 && editor2.querySelector("cd-parts"), day = editor2 && editor2.querySelector(".dtf");
    if (parts) { setTimeout(() => parts.open(), 0); return; }
    if (day) { setTimeout(() => day.open(matchMedia("(pointer: fine)").matches), 0); return; }
    const trigger = editor2 && editor2.querySelector(".multiselect-trigger");
    if (trigger && !boxes.length && trigger.getAttribute("aria-expanded") !== "true") setTimeout(() => trigger.click(), 0);
  }

  // An empty list in an open row starts with one line to fill, and empty inputs say their quiet words.
  function prepare(editor) {
    if (!editor || editor.dataset.vfReady) return;
    editor.dataset.vfReady = "1";
    editor.querySelectorAll("[data-repeatable-add], [data-rows-add]").forEach((add) => {
      const host = document.getElementById(add.getAttribute("data-repeatable-add") || add.getAttribute("data-rows-add"));
      if (host && !host.querySelector("input:not([type=hidden]), textarea")) add.click();
    });
    cd.quietAll(editor.parentElement);
  }

  const BOXES = "input[type=text]:not(.dtf-input), input[type=url], input[type=email], input[type=tel], input[type=number], input:not([type]), textarea";
  document.addEventListener("click", (e) => { // a line added to a list
    const add = e.target.closest && e.target.closest(".vf-inline [data-repeatable-add], .vf-inline [data-rows-add], .vf-list [data-rows-add]");
    if (add) setTimeout(() => cd.quietAll(add.closest("form") || document), 0);
  });
  // Esc: the row's inputs go back to what they held when it opened.
  function revert(row) {
    (rowStart.get(row) || []).forEach(([f, value, checked]) => {
      if (f.value === value && f.checked === checked) return;
      const own = f.matches(".dtf-value") && f.closest(".dtf");
      if (own) own.restore(value); else f.value = value;
      f.checked = checked;
      f.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  // Saves the whole form. Resolves true when it saved.
  async function save(form) {
    if (confirming && cd.confirm.isOpen()) return confirming; // the change is waiting for a yes: asking again would stack a second sheet
    confirming = null;
    while (saving) await saving; // one save at a time, so a new object is created once and two waiting saves never run together
    if (!edited(form)) return true;
    let done;
    saving = new Promise((resolve) => { done = resolve; });
    let ok = false;
    try {
      const resp = await fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) });
      const body = await resp.json().catch(() => ({}));
      if (resp.status === 409 && body.confirm) { // a change that removes things asks first
        done();
        saving = null;
        confirming = cd.confirm(body.confirm, { confirmLabel: body.confirm_label || tr("Confirm") }).then(async (yes) => {
          confirming = null;
          if (!yes) return false; // the window stays open with the change still in it
          const agreed = h("input", { type: "hidden", name: body.confirm_field || "confirmed", value: "1" });
          form.append(agreed);
          const saved = await save(form);
          agreed.remove();
          return saved;
        });
        return confirming;
      }
      if (!resp.ok) {
        const message = body.error || body.message || (typeof body.detail === "string" ? body.detail : Array.isArray(body.detail) ? body.detail[0] && body.detail[0].msg : body.detail && body.detail.message) || tr("Could not save that change");
        cd.toast(message, { variant: "error" });
        return false;
      }
      ok = true;
      savedSinceOpen.add(form);
      // A note may offer a window (a rule's day: "Changed for this day only", Change the rule).
      if (body.note) cd.toast(body.note_window ? { message: body.note, actionLabel: body.note_window.label, duration: 8000, onAction: () => cd.window.open(body.note_window.url) } : body.note);
      cd.window.markChanged();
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
        if (body.view_url) cd.window.setUrl(body.view_url);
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
    if (!rows.length) return;
    if (saving) await saving;
    if (savedSinceOpen.has(form) && !except) {
      savedSinceOpen.delete(form);
      await cd.window.refresh();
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
    // A click anywhere in an open row or line, its label included, lands in its input: a box takes the cursor, a list opens.
    const line = e.target.closest && e.target.closest(".vf-part, .vf-row.is-open");
    if (line && !e.target.closest("a, button, input, textarea, label, .multiselect, .md-field, .switch, cd-look")) {
      const box = [...line.querySelectorAll(BOXES + ", .dtf-input, .multiselect-trigger, .parts-trigger")].find((b) => !b.closest(".multiselect-panel, .parts-panel, [hidden]") && b.getClientRects().length);
      if (box && box.matches(".multiselect-trigger, .parts-trigger, .dtf-input")) box.click(); else if (box) box.focus();
      return;
    }
    const value = e.target.closest && e.target.closest(".vf-v");
    if (!value || e.target.closest("a[href]")) return;
    const row = value.closest("[data-vf-row]");
    const form = formOf(row);
    if (!form || row.classList.contains("is-open")) return;
    settle(form, row);
    show(row, true);
    openMenu(row);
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
      const inside = done.closest(".modal-footer").parentElement;
      if (page && (isNew(done) || inside.querySelector("form[data-view-form]"))) { e.preventDefault(); leave(); }
      return;
    }
    e.preventDefault();
    e.stopImmediatePropagation();
    if (saving) await saving;
    let ok = true;
    if (confirming && cd.confirm.isOpen()) ok = await confirming;
    else if (form && edited(form)) ok = await save(form);
    if (ok && page) leave();
    else if (ok) cd.window.close(); // a refused save keeps the window open with what was typed, and says why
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
    if (isNew(row)) { show(row, true); openMenu(row); return; }
    const value = row.querySelector(".vf-v, .vi-v");
    if (value) setTimeout(() => value.click(), 0);
  });

  // In every View window of something that exists, a row that can be edited and shows only its "Add ..." text waits under "Add a
  // detail", without the template saying so. `data-keep` on a row keeps it (its quiet text says something); a library entry has a
  // line of its own.
  const isNew = (el) => !!el.closest('[data-modal-kind="new"]');
  function saysNothing(row) {
    const value = row.querySelector(":scope > .vf-v, :scope > .vi-editable"), shown = value && value.querySelector(":scope > .vi-display");
    const kids = shown ? [...shown.childNodes].filter((n) => n.nodeType === 1 || n.textContent.trim()) : [];
    return kids.length === 1 && kids[0].nodeType === 1 && kids[0].matches(".vi-empty");
  }
  function hideEmptyRows(root) {
    if (!root || !root.querySelector('[data-modal-kind="view"]')) return;
    const body = root.querySelector(".modal-body");
    detailLine(body, [...body.querySelectorAll("cd-row.vi-row:not(.is-unset, .is-open, [hidden], [data-keep])")]
      .filter((row) => saysNothing(row) && !row.closest(".entry-page, .vf-list, .vf-editor, [data-recurrence-rules]")));
  }
  // In a window that makes something every row is open: the ones that start with a value, and the ones the form names as usual
  // (data-usual="due_at tags", the names of their inputs). The other rows wait under "Add a detail".
  function openNewRows(root) {
    root.querySelectorAll('[data-modal-kind="new"] form').forEach((form) => {
      const usual = (form.dataset.usual || "").split(" ").filter(Boolean);
      const wanted = (row) => fields(row).some((f) => usual.includes(f.name)) || !!row.closest("[data-recurrence-rules]") || row.hasAttribute("data-keep");
      const rows = [...form.querySelectorAll("cd-row[data-vf-row]")].filter((row) => !row.closest("template"));
      const waiting = [];
      rows.forEach((row) => {
        if (!row.classList.contains("is-open") && !wanted(row) && (row.classList.contains("is-unset") || saysNothing(row))) { waiting.push(row); return; }
        if (row.classList.contains("is-unset")) {
          const item = form.querySelector('[data-vf-reveal="' + row.dataset.vfKey + '"]');
          if (item) item.remove();
        }
        row.classList.remove("is-unset");
        row.classList.add("is-open");
        const shown = row.querySelector(":scope > .vf-v > .vf-display"), editor = row.querySelector(":scope > .vf-editor");
        if (shown) shown.hidden = true;
        editor.hidden = false;
        prepare(editor);
      });
      detailLine(form, waiting.filter((row) => !row.dataset.vfKey || !form.querySelector('[data-vf-reveal="' + row.dataset.vfKey + '"]')));
      const line = form.querySelector("[data-vf-add-detail]");
      if (line && !line.querySelector("[data-vf-reveal]")) line.hidden = true;
    });
  }
  // Puts these rows away and lists them under "Add a detail".
  function detailLine(body, empty) {
    if (!empty.length) return;
    let line = body.querySelector("[data-vf-add-detail]");
    if (!line) {
      line = cd("menu", { label: tr("Add a detail") });
      line.className = "vf-add-detail";
      Object.entries({ "data-vf-add-detail": "", icon: "plus", "trigger-class": "vf-add-detail-btn", text: tr("Add a detail"), find: tr("Search"), align: "start" }).forEach(([k, v]) => line.setAttribute(k, v));
      const last = empty[empty.length - 1];
      (last.closest(".vi-group") || last.closest(".vi-rows")).after(line);
    }
    const items = empty.map((row, n) => {
      row.classList.add("is-unset");
      row.dataset.vfKey = row.dataset.vfKey || "empty-" + n;
      return h("button", { type: "button", icon: row.iconName, "data-vf-reveal": row.dataset.vfKey }, h("span", {}, row.querySelector(".vi-k").textContent.trim()));
    });
    line.setItems([...line.querySelectorAll("[data-vf-reveal]"), ...items]);
  }
  document.addEventListener("cc-modal-content", (e) => {
    const root = e.detail && e.detail.root;
    if (!root) return;
    hideEmptyRows(root);
    openNewRows(root);
    cd.quietAll(root);
  });
  const ready = () => { openNewRows(document); cd.quietAll(document); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();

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
