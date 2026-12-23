// <cd-choice>: the dropdown for one or several choices from a list, with search above seven, "add new", and choices the
// server searches. It behaves like an input: .value (text, or a list for several), and a native `change` event.
//   <cd-choice name="status" mode="single" label="Status"><cd-option value="open" checked>Open</cd-option>...</cd-choice>
//   cd("choice", { mode: "single", label, value, options: [{ value, label, icon, color, group, checked }], onchange })
// mode: single (radios, closes on a pick) | select (several, "None" when empty) | names (several, listed by name) |
//   filter (several, "All" when none or every one is ticked) | custom (the panel is the child with slot="panel").
// Attributes: name, form, label, empty (the word when nothing is picked), count (a filter that says "Tags (2)"), allow-new,
//   proxy (the value goes out in one hidden input, for a list that repeats in many rows under one name),
//   search ("always" or "never"), remote (a JSON address taking q), autosubmit, pill-summary, icon, panel-class, trigger-class, required.
// <cd-option value checked disabled field id form color icon group note type="check" input-class data-*>label</cd-option>
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const SEARCH_ABOVE = 7;
  const SEARCH = ".multiselect-search-input, .ms-merged .multiselect-new-input";

  // Letters without their marks, so "stiri" finds "Știri".
  const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  function fuzzy(query, text) {
    text = fold(text);
    let at = 0;
    for (const ch of fold(query)) {
      at = text.indexOf(ch, at);
      if (at === -1) return false;
      at += 1;
    }
    return true;
  }
  const textOf = (row) => { const span = row.querySelector(":scope > span:not(.icon):not(.ms-option-sub)"); return (span || row).textContent.trim(); };

  class CdChoice extends cd.Element {
    get mode() { return this.dataset.msMode || this.getAttribute("mode") || "filter"; }
    set mode(v) { this.setAttribute("mode", v); }
    get single() { return this.mode === "single"; }

    build() {
      const mode = this.getAttribute("mode") || "filter";
      const label = this.getAttribute("label") || "";
      this.dataset.msMode = mode;
      this.dataset.msLabel = label.toLowerCase();
      this.classList.add("multiselect", "widget-list-multiselect");
      if (this.flag("pill-summary")) this.classList.add("ms-pill-summary");
      this.fieldName = this.getAttribute("name") || "";
      if (this.flag("proxy")) { this.hiddenName = this.fieldName; this.fieldName = ""; }
      this.radioName = this.fieldName || cd.id("choice");
      if (this.hiddenName) this.removeAttribute("name");
      if (this.fieldName) { this.dataset.msName = this.fieldName; this.removeAttribute("name"); }
      if (this.hasAttribute("form")) { this.dataset.msForm = this.getAttribute("form"); this.removeAttribute("form"); }
      const kids = [...this.children];
      const own = kids.find((k) => k.getAttribute("slot") === "panel");
      const custom = kids.find((k) => k.getAttribute("slot") === "trigger");
      const rows = kids.filter((k) => k.nodeName === "CD-OPTION" || k.nodeName === "HR");
      const trigger = custom || h("button", { type: "button", class: "ms-trigger " + (this.getAttribute("trigger-class") || "") },
        this.getAttribute("icon") ? icon(this.getAttribute("icon")) : null, h("span", { class: "ms-summary" }), h("span", { class: "filter-caret" }, icon("chevron-down")));
      trigger.removeAttribute("slot");
      trigger.classList.add("multiselect-trigger");
      trigger.setAttribute("aria-haspopup", "true");
      trigger.setAttribute("aria-expanded", "false");
      if (!trigger.hasAttribute("aria-label")) trigger.setAttribute("aria-label", label);
      const panel = own || h("div");
      panel.removeAttribute("slot");
      panel.className = ("multiselect-panel ms-panel " + (this.getAttribute("panel-class") || "") + " " + panel.className).trim().replace(/\s+/g, " ");
      this.replaceChildren(...[trigger, panel, this.hiddenName ? h("input", { type: "hidden", class: "cd-choice-value", name: this.hiddenName, form: this.dataset.msForm }) : null].filter(Boolean));
      this.sent = this.querySelector(":scope > .cd-choice-value");
      if (own) { if (this.ownSummary != null) this.summary = this.ownSummary; return; }
      this.trigger = trigger;
      this.panel = panel;
      if (this.given) this.fill(this.given); else this.fill(rows);
    }
    // items: <cd-option> nodes or {value, label, ...} objects.
    fill(items) {
      const panel = this.panel;
      panel.replaceChildren();
      const list = items.map((it) => (it && it.nodeType ? readOption(it) : it));
      const count = list.filter((it) => it && !it.rule && it.type !== "check").length;
      const add = this.flag("allow-new");
      const merged = add && (count > SEARCH_ABOVE || this.getAttribute("search") === "always");
      const what = (this.getAttribute("label") || "").toLowerCase();
      const box = (cls, name, label, glyph) => h("span", { class: "search-field" }, icon(glyph),
        h("input", { type: "text", class: cls, name: name || null, autocomplete: "off", "aria-label": label, form: name ? this.dataset.msForm : null, "data-no-autofocus": "" }));
      const newRow = add ? h("label", { class: "multiselect-option multiselect-new-option" + (merged ? " ms-merged cd-panel-head" : " cd-panel-foot") },
        box("multiselect-new-input", this.single ? this.fieldName + "_new" : this.fieldName, merged ? tr("Search or add to %(what)s", { what }) : tr("Add to %(what)s", { what }), merged ? "search" : "plus")) : null;
      const search = this.getAttribute("search");
      if (merged) panel.append(newRow);
      else if (search !== "never" && (count > SEARCH_ABOVE || search === "always" || this.hasAttribute("remote"))) {
        panel.append(h("div", { class: "multiselect-search cd-panel-head" }, box("multiselect-search-input", "", tr("Search %(what)s", { what }), "search")));
      }
      let group = null, checks = false;
      list.forEach((it, i) => {
        if (!it || it.rule) { panel.append(h("div", { class: "multiselect-divider", role: "separator" })); return; }
        if (it.group && it.group !== group) {
          if (i) panel.append(h("div", { class: "multiselect-option-divider" }));
          panel.append(h("div", { class: "multiselect-group" }, it.group));
        }
        group = it.group || null;
        if (it.type === "check" && !checks) { checks = true; if (count || add) panel.append(h("div", { class: "multiselect-option-divider" })); }
        panel.append(this.row(it));
      });
      if (newRow && !merged) panel.append(newRow);
      this.summarise();
    }
    row(it) {
      const type = it.type === "check" ? "checkbox" : this.single ? "radio" : "checkbox";
      const input = h("input", { type, name: it.field || (type === "radio" ? this.radioName : this.fieldName) || null, value: it.value == null ? "" : it.value,
        id: it.id, class: it.inputClass || null, disabled: !!it.disabled, form: this.sent ? "cd-none" : it.form || this.dataset.msForm, "data-change-submit": this.flag("autosubmit") || it.autosubmit ? "" : null });
      input.toggleAttribute("checked", !!it.checked);
      input.checked = !!it.checked;
      Object.entries(it.data || {}).forEach(([k, v]) => input.setAttribute("data-" + k, v));
      let text;
      if (it.nodes) text = it.nodes.length === 1 && it.nodes[0].nodeType === 1 ? it.nodes[0] : h("span", {}, it.nodes);
      else if (it.color) text = h("span", { class: "cell-tag cal-" + it.color }, it.icon ? icon(it.icon) : null, it.icon ? " " : null, it.label);
      else text = h("span", {}, it.icon ? icon(it.icon) : null, it.icon ? " " : null, it.label);
      return h("label", { class: "multiselect-option" + (it.class ? " " + it.class : ""), hidden: !!it.hidden }, input, text, it.note ? h("span", { class: "ms-option-sub" }, it.note) : null);
    }

    wire() {
      this.trigger = this.querySelector(":scope > .multiselect-trigger");
      this.panel = this.querySelector(":scope > .multiselect-panel");
      this.sent = this.querySelector(":scope > .cd-choice-value");
      if (!this.trigger || !this.panel) return;
      this.radioName = this.radioName || this.dataset.msName || cd.id("choice");
      this.trigger.addEventListener("click", (e) => { e.preventDefault(); this.toggle(); });
      this.trigger.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown") { e.preventDefault(); this.openFromKeyboard(); }
        else if (e.key === "Tab" && this.isOpen) this.close();
      });
      this.panel.addEventListener("change", (e) => this.changed(e));
      this.panel.addEventListener("input", (e) => { if (e.target.matches(SEARCH)) this.filter(e.target.value.trim()); });
      // In the capture phase, so arrows never reach the radios' own "arrow picks the next one".
      this.panel.addEventListener("keydown", (e) => this.key(e), true);
      if (this.mode !== "custom") this.summarise();
    }

    // ---- value ----
    inputs() { return this.panel ? [...this.panel.querySelectorAll(".multiselect-option:not(.multiselect-new-option) > input")] : []; }
    get options() { return this.inputs(); }
    set options(items) { this.given = items || []; if (this.panel && this.cdReady) { this.fill(this.given); if (this.wanted !== undefined) this.value = this.wanted; } }
    get value() {
      if (!this.panel) return this.wanted;
      const on = this.inputs().filter((i) => i.checked && !(i.type === "checkbox" && this.single)).map((i) => i.value);
      return this.single ? (on.length ? on[0] : "") : on;
    }
    set value(v) {
      if (!this.panel) { this.wanted = v; if (this.given) { const want = [].concat(v == null ? [] : v).map(String); this.given = this.given.map((o) => o && ({ ...o, checked: want.includes(String(o.value)) })); } return; }
      const want = [].concat(v == null ? [] : v).map(String);
      this.inputs().forEach((i) => { i.checked = want.includes(i.value); });
      this.summarise();
    }
    get name() { return this.dataset.msName || (this.sent && this.sent.name) || ""; }
    set name(v) { this.setAttribute("name", v); } // before it is built: cd("choice", { name })
    get text() { const s = this.querySelector(".ms-summary"); return s ? s.textContent.trim() : ""; }
    // A custom panel says what the button shows: text or a node.
    // It is kept, so a button built again (a row's editor made anew) says the same.
    set summary(what) { this.ownSummary = typeof what === "string" ? what : null; const s = this.querySelector(":scope > .multiselect-trigger .ms-summary"); if (s) s.replaceChildren(what); }

    changed(e) {
      if (this.mode !== "custom" && e.target.matches(".multiselect-option input")) this.summarise();
      // A row that grew with the answer: the open list moves down with it, never over the answers.
      if (this.float && this.isOpen) requestAnimationFrame(() => this.float.place());
      // The open panel lives at the end of the page: the element itself says that it changed, where a form or a row listens.
      if (!this.contains(e.target)) this.emit("change");
      if (this.single && e.target.type === "radio" && this.isOpen && !e.target.closest("[data-ms-stay]")) this.close(true);
    }

    // Several answers in a row: every one listed, wrapping, a count only past a dozen (István 2026-12-22, "don't hide
    // information": tags, reminders and the like).
    list(texts) {
      const shown = this.querySelector(":scope > .multiselect-trigger .ms-summary");
      if (!shown) return;
      const MOST = 12;
      const items = texts.slice(0, MOST).map((t, i, all) => h("span", { class: "ms-item" }, t + (i < all.length - 1 || texts.length > MOST ? "," : "")));
      if (texts.length > MOST) items.push(h("span", { class: "ms-more" }, "+" + (texts.length - MOST)));
      shown.replaceChildren(...items.flatMap((it, i) => (i ? [" ", it] : [it])));
      shown.classList.remove("vi-empty");
      this.classList.add("ms-wraps");
    }

    summarise() {
      if (this.mode === "custom") return;
      this.classList.remove("ms-wraps");
      if (this.sent) this.sent.value = [].concat(this.value).join(",");
      const shown = this.querySelector(":scope > .multiselect-trigger .ms-summary");
      if (!shown) return;
      const boxes = this.inputs().filter((i) => i.type === "radio" || !this.single);
      const on = boxes.filter((b) => b.checked);
      const rows = on.map((b) => b.closest(".multiselect-option"));
      const label = this.getAttribute("label") || "";
      // Nothing picked, or the answer that means nothing ("No tag"): in a row that is its quiet words, the same as before it was opened.
      const nothing = this.mode !== "filter" && !this.flag("count") && (this.single ? !on.length || on[0].value === "" : !on.length);
      this.classList.toggle("is-blank", nothing);
      if (nothing && this.quiet) { shown.textContent = this.quiet; return; }
      const none = this.getAttribute("empty") || tr("None");
      const several = () => tr("%(n)s selected", { n: on.length });
      if (this.classList.contains("ms-pill-summary")) {
        const pills = rows.map((row) => row.querySelector(".pill-static, .cell-tag, .ms-person")).filter(Boolean);
        // Every picked pill shows, wrapping onto more lines (István 2026-12-22, "don't hide information"); only past a dozen do
        // the rest become a count.
        const MOST = 12;
        if (pills.length) {
          const kept = pills.slice(0, MOST).map((pill) => pill.cloneNode(true));
          if (pills.length > MOST) { const more = document.createElement("span"); more.className = "ms-more"; more.textContent = "+" + (pills.length - MOST); kept.push(more); }
          shown.replaceChildren(...kept);
        }
        else shown.textContent = on.length ? textOf(rows[0]) : this.single ? this.getAttribute("empty") || tr("Select") : none;
      } else if (this.single) {
        const pill = on.length && rows[0].querySelector(".cell-tag, .pill-static"); // a coloured answer keeps its pill, as the row shows it
        if (pill) shown.replaceChildren(pill.cloneNode(true));
        else shown.textContent = on.length ? textOf(rows[0]) : this.getAttribute("empty") || tr("Select");
      shown.classList.toggle("vi-empty", !pill && (!on.length || on[0].value === "")); // "None" is muted, as in the row
      } else if (this.mode === "names") {
        if (on.length > 1) this.list(rows.map(textOf));
        else shown.textContent = on.length ? textOf(rows[0]) : none;
      } else if (this.flag("count")) {
        shown.textContent = on.length ? label + " (" + on.length + ")" : label;
      } else {
        const nothing = this.mode === "select" ? none : tr("All");
        // A filter in a toolbar keeps its count; a choice in a form lists what it holds.
        // In a window's row a filter too lists what it holds, every day included, as the row said before the click (M13).
        if ((this.mode === "select" || this.closest(".vf-inline")) && on.length > 1 && this.closest(".field, .vf-inline")) this.list(rows.map(textOf));
        else shown.textContent = !on.length || (this.mode === "filter" && on.length === boxes.length) ? nothing : on.length === 1 ? textOf(rows[0]) : several();
      }
    }

    // ---- open and close ----
    get isOpen() { return !!(this.float && this.float.isOpen()); }
    toggle() { if (this.isOpen) this.close(); else this.open(); }
    open() {
      if (this.isOpen || !this.panel) return;
      this.dispatchEvent(new CustomEvent("cd-open", { bubbles: true })); // a panel that is filled when it opens listens for this
      const box = this.panel.querySelector(SEARCH);
      if (box) { box.value = ""; this.filter("", true); }
      this.classList.add("is-open");
      this.panel.cdOwner = this;
      this.float = cd.popover({ panel: this.panel, anchor: this.trigger, matchWidth: true, gap: 6, home: true, scroll: "follow",
        onClose: () => { this.classList.remove("is-open"); this.dispatchEvent(new CustomEvent("cd-close", { bubbles: true })); } });
      if (box) box.focus({ preventScroll: true });
    }
    close(refocus) { if (this.float) this.float.close(refocus); }
    openFromKeyboard() {
      if (!this.isOpen) this.trigger.click(); // a click, so a picker that builds its panel as it opens does so for the keyboard too
      if (this.panel.querySelector(SEARCH)) return;
      const all = this.enabled();
      if (!all.length) { const first = this.panel.querySelector("input:checked:not([type=hidden]), button, input:not([type=hidden])"); if (first) first.focus(); return; }
      (all.find((i) => i.checked) || all[0]).focus();
    }
    enabled() { return [...this.panel.querySelectorAll(".multiselect-option:not([hidden]):not(.multiselect-new-option) > input:not([disabled])")]; }

    key(e) {
      const { panel } = this;
      const box = panel.querySelector(SEARCH);
      const all = this.enabled();
      const index = all.indexOf(e.target);
      const onSearch = e.target === box;
      if (e.key === "Tab") {
        // A composite panel (the look picker) is walked with Tab until its last stop; a list closes at once.
        if (!panel.querySelector(".multiselect-option")) {
          const stops = [...panel.querySelectorAll("button, input:not([type=hidden]), [tabindex='0']")].filter((el) => el.getClientRects().length && !el.disabled && el.tabIndex >= 0
            && !(el.type === "radio" && !el.checked && panel.querySelector('input[type="radio"][name="' + el.name + '"]:checked')));
          const after = (el) => e.target.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING;
          const next = e.shiftKey ? stops.filter((el) => el !== e.target && !after(el) && !el.contains(e.target)).pop() : stops.find((el) => after(el) && !e.target.contains(el));
          if (next) { e.preventDefault(); e.stopPropagation(); next.focus(); return; }
        }
        this.trigger.focus(); // first back to the button, so the browser's own Tab then moves on from it
        this.close();
        return;
      }
      if (e.key === "Enter" && e.target.matches(".multiselect-new-input")) { e.preventDefault(); e.stopPropagation(); this.add(e.target); return; }
      if (index === -1 && !(onSearch && all.length)) return; // the look picker's grid keeps its own keys
      const pick = (input) => { if (input.type === "radio") input.checked = true; else input.checked = !input.checked; input.dispatchEvent(new Event("change", { bubbles: true })); };
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        e.stopPropagation();
        if (onSearch) { if (e.key === "ArrowDown" && all[0]) all[0].focus(); return; }
        if (e.key === "ArrowUp" && index <= 0 && box) box.focus();
        else all[Math.max(0, Math.min(index + (e.key === "ArrowDown" ? 1 : -1), all.length - 1))].focus();
      } else if ((e.key === "Home" || e.key === "End") && !onSearch) {
        e.preventDefault();
        all[e.key === "Home" ? 0 : all.length - 1].focus();
      } else if (e.key === "Enter") {
        e.preventDefault(); // Enter in the search box picks the first match and never sends the form
        e.stopPropagation();
        const input = index !== -1 ? all[index] : all[0];
        if (input) pick(input);
        if (this.isOpen && input && input.type === "radio") this.close(true);
      } else if (index !== -1 && box && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && e.key !== " ") box.focus(); // typing goes on in the search box
    }

    // Enter in the "add new" box: picks the option of that name, or adds it ticked.
    add(box) {
      const value = box.value.trim();
      if (!value) return;
      const same = [...this.panel.querySelectorAll(".multiselect-option:not(.multiselect-new-option)")].find((row) => fold(textOf(row)) === fold(value));
      let input = same && same.querySelector("input");
      if (!same) {
        const row = this.row({ value, label: value });
        input = row.querySelector("input");
        const at = box.closest(".multiselect-new-option");
        if (at.classList.contains("ms-merged")) at.nextElementSibling.after(row); else at.before(row);
      }
      box.value = "";
      this.filter("");
      if (input && !input.disabled) { input.checked = true; input.dispatchEvent(new Event("change", { bubbles: true })); }
      if (this.single && this.isOpen) this.close(true);
    }

    filter(query, quiet) {
      const remote = this.getAttribute("remote");
      if (remote) { if (!quiet) this.ask(remote, query); return; }
      this.panel.querySelectorAll(".multiselect-option:not(.multiselect-new-option)").forEach((row) => {
        const input = row.querySelector("input");
        if (input && input.disabled) return;
        row.hidden = !!query && !fuzzy(query, textOf(row));
      });
      // A group's name (and the line above it) shows only while one of its options does.
      this.panel.querySelectorAll(".multiselect-group").forEach((head) => {
        let any = false;
        for (let el = head.nextElementSibling; el && !el.classList.contains("multiselect-group"); el = el.nextElementSibling) {
          if (el.classList.contains("multiselect-option") && !el.hidden) { any = true; break; }
        }
        head.hidden = !any;
        const line = head.previousElementSibling;
        if (line && line.classList.contains("multiselect-option-divider")) line.hidden = !any;
      });
      if (this.float && !quiet) { this.panel.scrollTop = 0; this.float.place(); }
    }
    // A library of thousands is never sent whole: the server gets the text and the chosen values and answers [{uid, name}].
    ask(url, q) {
      clearTimeout(this.asking);
      this.asking = setTimeout(() => {
        const params = new URLSearchParams({ q });
        this.inputs().filter((i) => i.checked).forEach((i) => params.append("selected", i.value));
        fetch(url + "?" + params, { headers: { "X-Requested-With": "fetch" } })
          .then((r) => (r.ok ? r.json() : Promise.reject(new Error("search failed"))))
          .then((items) => {
            this.inputs().forEach((i) => { if (!i.checked) i.closest(".multiselect-option").remove(); });
            const have = new Set(this.inputs().map((i) => i.value));
            items.forEach((it) => { if (!have.has(it.uid)) this.panel.append(this.row({ value: it.uid, label: it.name })); });
          })
          .catch(() => cd.toast({ message: tr("Search failed"), variant: "error" }));
      }, 150);
    }
  }

  function readOption(el) {
    if (el.nodeName === "HR") return { rule: true };
    const it = { value: el.getAttribute("value") || "", checked: el.hasAttribute("checked"), disabled: el.hasAttribute("disabled"), hidden: el.hasAttribute("hidden"),
      autosubmit: el.hasAttribute("autosubmit"), inputClass: el.getAttribute("input-class"), class: el.className, data: {} };
    ["field", "id", "form", "color", "icon", "group", "type", "note"].forEach((k) => { if (el.hasAttribute(k)) it[k] = el.getAttribute(k); });
    [...el.attributes].forEach((a) => { if (a.name.startsWith("data-")) it.data[a.name.slice(5)] = a.value; });
    const nodes = [...el.childNodes].filter((n) => n.nodeType === 1 || n.textContent.trim());
    if (nodes.some((n) => n.nodeType === 1)) it.nodes = nodes; else it.label = el.textContent.trim();
    return it;
  }

  cd.define("choice", CdChoice);
  cd.Choice = CdChoice; // the pickers with a panel of their own build on it (pickers.js)
  // <cd-tags>: the tags of something. Its pill shows on the button, and a name typed that is not there yet makes a new tag.
  cd.define("tags", class extends CdChoice {
    build() {
      const set = (k, v) => { if (!this.hasAttribute(k)) this.setAttribute(k, v); };
      set("mode", "select");
      set("label", tr("Tags"));
      set("pill-summary", "");
      set("allow-new", "");
      super.build();
    }
  });
  // The element an input belongs to, also while its panel is open at the end of the page.
  cd.choiceOf = (node) => { const panel = node.closest(".multiselect-panel"); return (panel && panel.cdOwner) || node.closest("cd-choice, cd-tags, cd-look, cd-reminders"); };

  // A setting that saves when it is changed sends its form; the page then says so once it is back.
  document.addEventListener("change", (e) => {
    if (!(e.target.matches && e.target.matches("[data-change-submit]") && e.target.form)) return;
    const form = e.target.form;
    if (form.method === "post" && !form.closest(".modal-overlay") && !form.matches("[data-cc-change], [data-smart-form]")) cd.toast.next({ message: tr("Saved") });
    form.requestSubmit();
  });
})();
