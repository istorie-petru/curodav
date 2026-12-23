// The pickers built from the dropdown and the fields:
//   <cd-look id name-color name-icon form color icon colors="blue,green" icons="tag,star" none-color="Default" none-icon="No icon"
//     default-icon dot-prefix no-icons autosubmit>        a colour and an icon in one panel
//   <cd-recurrence name="recurrence" value="FREQ=WEEKLY">  Repeats, and Ends beside it (or in [data-recurrence-ends-slot])
//   <cd-reminders name="reminders" value="10, 60">         minutes before, ticked or typed
//   <cd-segmented label value><button value="day">Day</button>…</cd-segmented>   one of a few, side by side
//   <cd-picture ratio="1"><cd-upload></cd-upload></cd-picture>   a picture from this computer or from Pineart
//   cd.picture(input, anchor, { after | ownWindow })        the same question for any file input
// Each fires a native change event and has .value.
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const nice = (v) => v.charAt(0).toUpperCase() + v.slice(1).replace(/-/g, " ");
  const changed = (input) => input.dispatchEvent(new Event("change", { bubbles: true }));

  // ---- colour and icon ----
  let library = null;
  function icons() {
    if (!library) {
      const src = document.querySelector("script[data-categories-src]");
      library = fetch((src && src.dataset.categoriesSrc) || "/static/icons/lucide-categories.json").then((r) => (r.ok ? r.json() : { categories: [] })).catch(() => ({ categories: [] }));
    }
    return library;
  }
  const words = (text) => (text || "").split(",").map((x) => x.trim()).filter(Boolean);

  cd.define("look", class extends cd.Choice {
    build() {
      const get = (name, other) => this.getAttribute(name) ?? other;
      const form = get("form", null), color = get("color", ""), glyph = get("icon", ""), submit = this.flag("autosubmit") ? "" : null;
      const withIcons = !this.flag("no-icons");
      this.dataset.dotPrefix = get("dot-prefix", "cal-accent-");
      this.dataset.defaultIcon = get("default-icon", "tag");
      this.dataset.noIcon = get("none-icon", tr("No icon"));
      const noColor = get("none-color", "");
      this.dataset.noColor = noColor || tr("Default colour");
      const group = get("name-color", "color");
      const swatch = (value, title) => {
        const input = h("input", { type: "radio", name: group, value, form, "data-look-part": "color", "data-change-submit": submit });
        input.toggleAttribute("checked", value === color);
        const dot = h("span", { class: "look-dot" + (value ? "" : " is-default") });
        if (value) dot.style.setProperty("--habit-accent", "var(--" + this.dataset.dotPrefix + value + ")");
        return h("label", { class: "look-swatch", title }, input, dot);
      };
      const colors = h("div", { class: "look-group look-colors", role: "radiogroup", "aria-label": tr("Colour") },
        noColor || this.flag("allow-none") ? swatch("", this.dataset.noColor) : null, words(get("colors", "")).map((c) => swatch(c, tr(nice(c)))));
      const pane = withIcons ? [
        h("input", { type: "hidden", name: get("name-icon", "icon"), value: glyph, form, "data-look-part": "icon", "data-change-submit": submit }),
        h("div", { class: "look-icons-pane", "data-curated": get("icons", "") }, h("nav", { class: "look-cats", "aria-label": tr("Icon categories") }),
          h("div", { class: "look-icon-side" }, h("span", { class: "search-field" }, icon("search"), h("input", { type: "text", class: "look-icon-search", autocomplete: "off", "aria-label": tr("Search icons") })),
            h("div", { class: "look-icon-grid", role: "listbox", "aria-label": tr("Icon") })))] : null;
      const id = this.id;
      this.removeAttribute("id"); // the label's `for` and the scripts mean the button
      this.replaceChildren(
        h("button", { type: "button", slot: "trigger", id: id || null, class: "ms-trigger look-trigger", "aria-label": get("label", tr("Look")) },
          h("span", { class: "look-preview" }, withIcons ? icon(glyph || this.dataset.defaultIcon) : null), h("span", { class: "look-name" }), h("span", { class: "filter-caret" }, icon("chevron-down"))),
        h("div", { slot: "panel", class: "look-panel" }, h("div", { class: "look-panel-inner" }, colors, pane)));
      this.setAttribute("mode", "custom");
      this.classList.add("look-select");
      super.build();
      ["color", "icon", "colors", "icons", "form", "name-color", "name-icon"].forEach((k) => this.removeAttribute(k));
    }
    wire() {
      super.wire();
      this.panel.addEventListener("change", () => this.show());
      this.addEventListener("cd-open", () => this.fillIcons());
      this.panel.addEventListener("click", (e) => this.press(e));
      this.panel.addEventListener("input", (e) => { if (e.target.matches(".look-icon-search") && this.sets) { this.paintCats(); this.paintGrid(); } });
      this.panel.addEventListener("keydown", (e) => this.keysIn(e), true);
      this.show();
    }
    get color() { const on = this.panel.querySelector('[data-look-part="color"]:checked'); return on ? on.value : ""; }
    get iconInput() { return this.panel.querySelector('[data-look-part="icon"]'); }
    get value() { return this.panel ? { color: this.color, icon: this.iconInput ? this.iconInput.value : "" } : this.wantedLook; }
    set value(v) {
      if (!this.panel) { this.wantedLook = v; if (v) { this.setAttribute("color", v.color || ""); this.setAttribute("icon", v.icon || ""); } return; }
      this.panel.querySelectorAll('[data-look-part="color"]').forEach((i) => { i.checked = i.value === ((v && v.color) || ""); });
      if (this.iconInput) this.iconInput.value = (v && v.icon) || "";
      this.show();
    }
    show() {
      const { color } = this, preview = this.trigger.querySelector(".look-preview");
      if (color) preview.style.setProperty("--habit-accent", "var(--" + this.dataset.dotPrefix + color + ")"); else preview.style.removeProperty("--habit-accent");
      const name = color ? tr(nice(color)) : this.dataset.noColor;
      const text = this.trigger.querySelector(".look-name");
      if (!this.iconInput) { text.textContent = name; return; }
      const glyph = this.iconInput.value;
      // In a window row the button shows the pill the row shows when closed, so a click changes nothing in its look.
      const pill = this.closest(".vf-row") && this.closest(".vf-row").querySelector(":scope > .vf-v .cell-tag");
      preview.hidden = !!pill;
      if (pill) {
        const kind = (pill.className.match(/\b(cal|tag)-/) || [0, "cal"])[1], mark = glyph ? icon(glyph) : pill.querySelector("svg") && pill.querySelector("svg").cloneNode(true);
        if (mark && mark.classList) mark.classList.add("icon-sm");
        text.replaceChildren(h("span", { class: "cell-tag " + kind + "-" + (color || "gray") }, mark, mark ? " " : null, color ? name : this.dataset.noColor || tr("Default colour")));
        return;
      }
      preview.replaceChildren(icon(glyph || this.dataset.defaultIcon));
      // Short: what was not chosen is not spelled out ("Blue", never "Blue · No icon").
      text.textContent = glyph ? (color ? name + " · " : "") + nice(glyph) : color ? name : tr("Default look");
    }
    async fillIcons() {
      const pane = this.panel.querySelector(".look-icons-pane");
      if (!pane || this.sets) return;
      const data = await icons();
      if (this.sets) return;
      const curated = [...new Set(words(pane.dataset.curated))];
      this.sets = { suggested: curated };
      this.titles = curated.length ? [["suggested", tr("Suggested")]] : [];
      const all = new Set(curated);
      data.categories.forEach((c) => { this.sets[c.key] = c.icons; this.titles.push([c.key, c.title]); c.icons.forEach((n) => all.add(n)); });
      this.all = [...all];
      const picked = this.iconInput.value;
      const home = data.categories.find((c) => c.icons.includes(picked));
      this.active = curated.length && (!picked || curated.includes(picked) || !home) ? "suggested" : (home || data.categories[0] || {}).key;
      this.paintCats();
      this.paintGrid();
      const on = pane.querySelector(".look-icon.is-selected");
      if (on) on.scrollIntoView({ block: "nearest" });
      if (this.float) this.float.place(); // the grid made the panel taller
    }
    get query() { return this.panel.querySelector(".look-icon-search").value.trim().toLowerCase(); }
    paintCats() {
      this.panel.querySelector(".look-cats").replaceChildren(...this.titles.map(([key, title]) =>
        h("button", { type: "button", class: "look-cat" + (key === this.active && !this.query ? " is-active" : ""), "data-cat": key, tabindex: key === this.active ? "0" : "-1" }, title)));
    }
    paintGrid() {
      const picked = this.iconInput.value, q = this.query.replace(/\s+/g, "-");
      const names = q ? this.all.filter((n) => n.includes(q)) : this.sets[this.active] || [];
      const cell = (name, glyph, title) => h("button", { type: "button", class: "look-icon" + (name === picked ? " is-selected" : ""), "data-icon": name, tabindex: "-1", title, "aria-label": title }, icon(glyph, ""));
      const cells = names.map((n) => cell(n, n, nice(n)));
      if (!q && this.active === "suggested") cells.unshift(cell("", this.dataset.defaultIcon, this.dataset.noIcon));
      this.panel.querySelector(".look-icon-grid").replaceChildren(...cells);
      const stop = cells.find((c) => c.classList.contains("is-selected")) || cells[0]; // one Tab stop for the whole grid
      if (stop) stop.tabIndex = 0;
    }
    press(e) {
      const cat = e.target.closest(".look-cat"), cell = e.target.closest(".look-icon");
      if (cat) {
        this.active = cat.dataset.cat;
        this.panel.querySelector(".look-icon-search").value = "";
        this.paintCats();
        this.paintGrid();
        this.panel.querySelector(".look-icon-grid").scrollTop = 0;
        if (e.detail === 0) this.panel.querySelector('.look-cat[tabindex="0"]').focus();
      } else if (cell) {
        this.panel.querySelectorAll(".look-icon.is-selected").forEach((b) => b.classList.remove("is-selected"));
        cell.classList.add("is-selected");
        this.iconInput.value = cell.dataset.icon;
        changed(this.iconInput);
      }
    }
    keysIn(e) {
      const move = (from, to) => { e.preventDefault(); e.stopPropagation(); if (!to) return; from.tabIndex = -1; to.tabIndex = 0; to.focus(); };
      const cat = e.target.closest(".look-cat"), cell = e.target.closest(".look-icon");
      if (e.target.matches(".look-icon-search") && e.key === "Enter") { e.preventDefault(); e.stopPropagation(); return; } // never sends the form behind
      if (cat && (e.key === "ArrowUp" || e.key === "ArrowDown")) move(cat, e.key === "ArrowDown" ? cat.nextElementSibling : cat.previousElementSibling);
      const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: "-", ArrowDown: "+" }[e.key];
      if (!cell || !step) return;
      const cells = [...cell.parentElement.children];
      const row = Math.max(1, cells.filter((c) => c.offsetTop === cells[0].offsetTop).length);
      move(cell, cells[cells.indexOf(cell) + (step === "+" ? row : step === "-" ? -row : step)]);
    }
  });

  // ---- repeats ----
  // The rule is one text (FREQ=WEEKLY;UNTIL=2026-12-31). A rule that no choice here makes is shown as it is and kept until
  // another one is picked.
  const RULES = () => [["", tr("Does not repeat")], ["FREQ=DAILY", tr("Daily")], ["FREQ=WEEKLY", tr("Weekly")], ["FREQ=WEEKLY;INTERVAL=2", tr("Every 2 weeks")], ["FREQ=MONTHLY", tr("Monthly")], ["FREQ=YEARLY", tr("Yearly")]];
  function readRule(value) {
    const rule = { base: [], until: "", count: "" };
    (value || "").split(";").filter(Boolean).forEach((part) => {
      // UNTIL=20270301 (an imported rule) is read as 2027-03-01.
      if (/^UNTIL=/i.test(part)) rule.until = part.slice(6).replace(/^(\d{4})(\d{2})(\d{2}).*$/, "$1-$2-$3"); else if (/^COUNT=/i.test(part)) rule.count = part.slice(6); else rule.base.push(part);
    });
    return { ...rule, base: rule.base.join(";") };
  }
  cd.define("recurrence", class extends cd.Element {
    build() {
      const given = this.getAttribute("value") || "";
      this.removeAttribute("value");
      const value = ["None", "Nothing"].includes(given) ? "" : given; // a task that does not repeat stores "None"
      const rule = readRule(value);
      const known = RULES().some(([v]) => v === rule.base);
      // A rule no choice here makes (on Monday and Wednesday, the first Friday) is named in the server's words (recurrence_text.py
      // describe), the same words the row shows before the click, and stays one of the choices.
      const text = this.getAttribute("text") || rule.base;
      const own = !known && rule.base ? [{ value: rule.base, label: text, checked: true }] : [];
      this.append(cd("choice", { class: "recurrence-preset-select", mode: "single", label: tr("Repeats"), empty: value, options: own.concat(RULES().map(([v, label]) => ({ value: v, label, checked: known && v === rule.base }))) }),
        this.passTo(h("input", { type: "hidden", class: "recurrence-input", value })));
      this.classList.add("recurrence-preset-row");
    }
    wire() {
      this.input = this.querySelector(":scope > .recurrence-input");
      this.preset = this.querySelector(":scope > .recurrence-preset-select");
      const { input, preset } = this;
      preset.make();
      preset.querySelectorAll("input").forEach((i) => i.setAttribute("form", "cd-none")); // only the hidden input is sent
      const scope = input.form || this.closest("form") || this.closest(".field-grid") || this.parentNode;
      const slot = scope && scope.querySelector && scope.querySelector("[data-recurrence-ends-slot]");
      const rows = scope && scope.querySelectorAll ? scope.querySelectorAll("[data-recurrence-rule], [data-recurrence-rules], .holiday-field") : [];
      const projects = () => (input.form && input.form.elements.project ? [...input.form.elements.project].filter((r) => r.type === "radio") : []);
      const deadline = () => { const on = projects().find((r) => r.checked); return (on && on.dataset.deadline) || ""; };

      const start = readRule(input.value), group = cd.id("ends");
      const until = cd("date-field", { class: "recurrence-ends-until", compact: "", label: tr("Ends on"), value: start.until });
      const count = h("input", { type: "number", min: "1", step: "1", class: "multiselect-new-input recurrence-ends-count", "aria-label": tr("Occurrences"), form: "cd-none", value: start.count });
      const option = (value, label, ...more) => h("label", { class: "multiselect-option recurrence-ends-option" }, h("input", { type: "radio", name: group, value, form: "cd-none" }), h("span", {}, label), more);
      const lines = { never: option("never", tr("Never")), deadline: option("deadline", tr("At the project’s deadline")), until: option("until", tr("On date"), until), count: option("count", tr("After"), count, h("span", {}, tr("occurrences"))) };
      const radio = (name) => lines[name].firstElementChild;
      const ends = cd("choice", { class: "recurrence-ends-select", mode: "custom", label: tr("Ends") }, h("div", { slot: "panel" }, Object.values(lines)));
      ends.hidden = true;
      if (slot) slot.replaceChildren(ends); else this.insertBefore(ends, input);
      ends.make();
      radio(start.until ? (start.until === deadline() ? "deadline" : "until") : start.count ? "count" : "never").checked = true;

      const picked = () => { const on = preset.options.find((i) => i.checked); return on ? on.value : null; };
      const sync = () => {
        lines.deadline.hidden = !deadline(); // only while the chosen project has one
        if (radio("deadline").checked && !deadline()) radio("never").checked = true;
        const base = picked();
        const day = radio("deadline").checked ? deadline() : radio("until").checked ? until.value : "";
        const n = radio("count").checked ? count.value : "";
        if (base !== null) input.value = base ? base + (day ? ";UNTIL=" + day : n ? ";COUNT=" + n : "") : "";
        ends.hidden = !slot && !base;
        rows.forEach((el) => { el.hidden = !(base === null ? input.value : base); });
        ends.summary = radio("deadline").checked ? tr("Ends at the project’s deadline") : day ? tr("Ends %(a)s", { a: (cd.dates.fmtDay || cd.dates.fmtDate)(day) }) /* the row's words for a day (deps._day) */
          : n ? (n === "1" ? tr("Ends after 1 occurrence") : tr("Ends after %(n)s occurrences", { n })) : tr("Never ends");
      };
      const touch = (name) => { if (name) radio(name).checked = true; const was = input.value; sync(); if (input.value !== was) changed(input); };
      preset.addEventListener("change", (e) => { e.stopPropagation(); touch(); });
      projects().forEach((r) => r.addEventListener("change", sync));
      Object.keys(lines).forEach((name) => radio(name).addEventListener("change", (e) => { e.stopPropagation(); touch(); if (name === "never" || name === "deadline") ends.close(true); }));
      until.addEventListener("focusin", () => touch("until"));
      until.addEventListener("change", (e) => { e.stopPropagation(); touch("until"); });
      count.addEventListener("focus", () => touch("count"));
      ["input", "change"].forEach((type) => count.addEventListener(type, (e) => { e.stopPropagation(); touch("count"); }));
      sync();
    }
    get value() { return this.input ? this.input.value : this.getAttribute("value") || ""; }
  });

  // ---- reminders ----
  // One reminder in words, the short way, the same in the menu, on the button and in the row before a click (deps.py reminder_text).
  const reminderText = (m) => {
    m = Number(m);
    if (m === 0) return tr("At start time");
    if (m % 10080 === 0) return m === 10080 ? tr("1 week before") : tr("%(n)s weeks before", { n: m / 10080 }); // the largest whole unit
    if (m % 1440 === 0) return m === 1440 ? tr("1 day before") : tr("%(n)s days before", { n: m / 1440 });
    if (m % 60 === 0) return tr("%(n)s h before", { n: m / 60 });
    return tr("%(n)s min before", { n: m });
  };
  cd.reminderText = reminderText;
  const BEFORE = () => [0, 5, 10, 30, 60, 1440].map((m) => [m, reminderText(m)]);
  const minutes = (text) => (text || "").split(",").map((s) => s.trim()).filter((s) => /^-?\d+$/.test(s));
  cd.define("reminders", class extends cd.Choice {
    build() {
      const at = minutes(this.getAttribute("value"));
      const sent = h("input", { type: "hidden", class: "reminders-input", name: this.getAttribute("name"), form: this.getAttribute("form") });
      const known = BEFORE();
      this.setAttribute("mode", "select");
      if (!this.hasAttribute("label")) this.setAttribute("label", tr("Reminders"));
      this.setAttribute("icon", "bell");
      this.setAttribute("empty", tr("No reminders"));
      ["value", "name", "form"].forEach((k) => this.removeAttribute(k));
      this.given = known.map(([m, label]) => ({ value: String(m), label, checked: at.includes(String(m)), form: "cd-none" }));
      super.build();
      this.classList.add("reminders-picker");
      const other = h("input", { type: "text", class: "multiselect-new-input reminders-custom-input", form: "cd-none", "aria-label": tr("Other minutes before, comma-separated"), title: tr("Other minutes before, comma-separated"),
        value: at.filter((m) => !known.some(([k]) => String(k) === m)).join(", ") });
      this.panel.append(h("label", { class: "multiselect-option multiselect-new-option cd-panel-foot" }, h("span", { class: "search-field" }, icon("plus"), other)));
      this.append(sent);
    }
    wire() {
      this.kept = this.querySelector(":scope > .reminders-input");
      super.wire();
      const other = this.panel.querySelector(".reminders-custom-input");
      other.addEventListener("input", () => this.summarise());
      other.addEventListener("change", (e) => { e.stopPropagation(); this.emit("change"); });
      this.summarise();
    }
    add() { this.close(true); } // Enter in the box: the minutes typed are taken as they are
    get value() { return this.kept ? this.kept.value : this.getAttribute("value") || ""; }
    set value(v) {
      if (!this.kept) { this.setAttribute("value", v || ""); return; }
      const at = minutes(v), own = this.inputs().map((i) => i.value);
      this.inputs().forEach((i) => { i.checked = at.includes(i.value); });
      this.panel.querySelector(".reminders-custom-input").value = at.filter((m) => !own.includes(m)).join(", ");
      this.summarise();
    }
    summarise() {
      super.summarise();
      const other = this.panel && this.panel.querySelector(".reminders-custom-input");
      if (!other || !this.kept) return;
      const all = this.inputs().filter((i) => i.checked).map((i) => i.value).concat(minutes(other.value));
      this.kept.value = all.join(", ");
      const named = (m) => { const row = this.inputs().find((i) => i.value === m); return row ? row.closest(".multiselect-option").textContent.trim() : reminderText(m); };
      if (all.length > 1) this.list(all.map(named)); // every reminder shows, wrapping (István 2026-12-22)
      else if (all.length && !this.inputs().some((i) => i.checked)) this.summary = named(all[0]);
    }
  });

  // ---- one of a few, side by side ----
  cd.define("segmented", class extends cd.Element {
    constructor() { super(); this.choices = undefined; }
    build() {
      if (this.choices) this.replaceChildren(...this.choices.map(([value, label, glyph]) => h("button", { type: "button", value }, glyph ? icon(glyph) : null, label)));
      this.classList.add("segmented");
      this.setAttribute("role", "group");
      if (this.getAttribute("label")) this.setAttribute("aria-label", this.getAttribute("label"));
      [...this.children].forEach((b) => { b.classList.add("seg-btn"); if (b.nodeName === "BUTTON") b.type = "button"; });
    }
    wire() {
      if (this.now === undefined) this.now = this.getAttribute("value") || "";
      this.paint();
      this.addEventListener("click", (e) => {
        const b = e.target.closest("button.seg-btn");
        if (!b || b.value === this.now) return;
        this.now = b.value;
        this.paint();
        this.emit("change");
      });
    }
    paint() { this.querySelectorAll("button.seg-btn").forEach((b) => { const on = b.value === String(this.now); b.classList.toggle("active", on); b.setAttribute("aria-pressed", String(on)); }); }
    get value() { return this.now; }
    set value(v) { this.now = v == null ? "" : String(v); if (this.cdReady) this.paint(); }
  });
})();
