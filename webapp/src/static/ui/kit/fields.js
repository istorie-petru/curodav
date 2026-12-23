// The small inputs: <cd-switch>, <cd-search-field>, <cd-stepper>, <cd-upload>, <cd-page-drop>, and cd.field(label, control).
// They behave like inputs (.value or .checked, `change`), and the attributes meant for the real input (name, form, id,
// data-*...) end up on it, so a form sends what it always did.
(function () {
  "use strict";
  const { h, icon, tr } = cd;

  // <cd-switch name checked label>: a yes or no that takes effect at once. .checked, and `change`.
  cd.define("switch", class extends cd.Element {
    build() {
      this.classList.add("switch");
      const input = this.passTo(h("input", { type: "checkbox", role: "switch" }));
      if (this.on != null) input.checked = this.on;
      this.replaceChildren(input, h("span", { class: "slider" }));
    }
    wire() {
      // A click beside the invisible box counts too (a page's own rules may leave the drawing on top of it).
      this.addEventListener("click", (e) => { if (e.target === this.input) return; e.preventDefault(); this.input.click(); });
    }
    get input() { return this.querySelector("input"); }
    get checked() { return this.cdReady ? this.input.checked : this.on != null ? this.on : this.hasAttribute("checked"); }
    set checked(v) { this.on = !!v; if (this.cdReady) this.input.checked = this.on; }
    get value() { return this.checked; }
    set value(v) { this.checked = v; }
    get disabled() { return this.cdReady ? this.input.disabled : this.hasAttribute("disabled"); }
    set disabled(v) { if (this.cdReady) this.input.disabled = !!v; else this.toggleAttribute("disabled", !!v); }
    focus() { this.input.focus(); }
  });

  // <cd-search-field label="Search tasks" icon="search">: the one search box (and "add new" box, icon="plus").
  cd.define("search-field", class extends cd.Element {
    build() {
      this.classList.add("search-field");
      const glyph = this.getAttribute("icon") || "search";
      this.removeAttribute("icon");
      const input = this.passTo(h("input", { type: this.getAttribute("type") || "text", autocomplete: "off" }), ["title"]);
      if (this.given != null) input.value = this.given;
      this.replaceChildren(icon(glyph), input, ...this.querySelectorAll(":scope > [slot=after]"));
    }
    get input() { return this.querySelector("input"); }
    get value() { return this.cdReady ? this.input.value : this.given || this.getAttribute("value") || ""; }
    set value(v) { this.given = v == null ? "" : String(v); if (this.cdReady) this.input.value = this.given; }
    focus(options) { this.input.focus(options); }
    select() { this.input.select(); }
  });

  // <cd-stepper name value min max step label>: a number between a minus and a plus.
  cd.define("stepper", class extends cd.Element {
    build() {
      this.classList.add("stepper");
      const input = this.passTo(h("input", { type: "number", inputmode: "decimal" }));
      if (this.given != null) input.value = this.given;
      const button = (cls, name, label) => h("button", { type: "button", class: "stepper-btn " + cls, "aria-label": label }, icon(name));
      this.replaceChildren(button("stepper-dec", "minus", tr("Less")), input, button("stepper-inc", "plus", tr("More")));
    }
    wire() {
      this.querySelector(".stepper-dec").addEventListener("click", () => this.move(-1));
      this.querySelector(".stepper-inc").addEventListener("click", () => this.move(1));
    }
    move(way) {
      const input = this.input;
      const min = input.min !== "" ? parseFloat(input.min) : -Infinity;
      const max = input.max !== "" ? parseFloat(input.max) : Infinity;
      const by = input.step && input.step !== "any" ? parseFloat(input.step) : 1;
      let value = parseFloat(input.value);
      if (Number.isNaN(value)) value = way > 0 ? Math.max(min, 0) : min !== -Infinity ? min : 0;
      value = Math.min(max, Math.max(min, value + way * by));
      input.value = String(Number(value.toFixed(6)));
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    get input() { return this.querySelector("input"); }
    get value() { return this.cdReady ? this.input.value : this.given || this.getAttribute("value") || ""; }
    set value(v) { this.given = v == null ? "" : String(v); if (this.cdReady) this.input.value = this.given; }
  });

  // ---- files -------------------------------------------------------------
  // What was dropped: loose files and the files inside dropped folders, however deep, split into the wanted and the rest.
  // A big folder is read in turns, so the page stays usable, with a toast that counts.
  async function dropped(transfer, options) {
    const { wanted = () => true, folders } = options || {};
    const result = { files: [], skipped: 0 };
    const take = (file) => { if (file && wanted(file)) result.files.push(file); else result.skipped += 1; };
    // Entries must be taken before the first await: the browser empties the drop's item list afterwards.
    const entries = !folders ? [] : [...(transfer.items || [])].map((item) => (item.kind === "file" && item.webkitGetAsEntry ? item.webkitGetAsEntry() : null)).filter(Boolean);
    if (!entries.length) {
      [...(transfer.files || [])].forEach(take);
      return result;
    }
    const progress = entries.some((entry) => entry.isDirectory)
      ? cd.toast({ title: tr("Reading the folder"), message: tr("Looking for files…"), persistent: true, icon: "folder", progress: null }) : null;
    let seen = 0;
    const walk = async (entry) => {
      if (entry.isFile) {
        const file = await new Promise((resolve) => entry.file(resolve, () => resolve(null)));
        // Where it sat in the drop ("/Frieren/Volume 1/c001.cbz"), for pages that group the files of one folder.
        if (file) file.ccPath = entry.fullPath || "";
        take(file);
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        // A directory reader hands back its entries in batches until it returns an empty one.
        for (;;) {
          const batch = await new Promise((resolve) => reader.readEntries(resolve, () => resolve([])));
          if (!batch.length) break;
          for (const child of batch) await walk(child);
        }
      }
      seen += 1;
      if (seen % 50 === 0) {
        if (progress) progress.set({ title: tr("Reading the folder"), message: tr("%(n)s found so far", { n: result.files.length }), progress: null });
        await new Promise((resolve) => setTimeout(resolve)); // let the page breathe
      }
    };
    try {
      for (const entry of entries) await walk(entry);
    } finally {
      if (progress) progress.dismiss();
    }
    return result;
  }

  // <cd-upload name label accept multiple large formats folders current current-url remove-name crop="square">: a picked or dropped
  // file, its name and a clear button; `large` is the drop zone that fills an upload window. .files, and `change`.
  // From a script also: wanted(file) -> bool, onFiles(files, skipped), clear(), choose().
  cd.define("upload", class extends cd.Element {
    wanted = null;
    onFiles = null;
    build() {
      const get = (k) => this.getAttribute(k);
      const label = get("label") || tr("Choose");
      const large = this.flag("large");
      const current = get("current");
      const url = get("current-url");
      const remove = get("remove-name");
      const formats = get("formats");
      const folders = this.flag("folders");
      const form = get("form");
      this.classList.add("upload-input");
      if (large) this.classList.add("upload-input-large");
      this.dataset.uploadInput = "";
      if (current) this.dataset.uploadStored = "";
      const kids = [...this.children];
      ["large", "current", "current-url", "remove-name", "formats", "folders"].forEach((k) => this.removeAttribute(k));
      if (get("crop")) { this.dataset.crop = get("crop"); this.removeAttribute("crop"); }
      const input = this.passTo(h("input", { type: "file" }), ["data-upload-input", "data-upload-stored", "data-listed", "pineart"]);
      input.setAttribute("aria-label", label);
      const open = url ? tr("Open %(a)s", { a: current }) : "";
      const clear = tr("Clear the file");
      this.replaceChildren(...[
        h("label", { class: large ? "upload-zone" : "upload-input-box", "data-upload-zone": "", "data-upload-folders": folders },
          icon("upload", large ? "" : "icon-sm"), h("span", { class: "upload-input-value" + (large ? " upload-zone-label" : ""), "data-upload-value": "", "data-empty": label }, current || label),
          large && formats ? h("span", { class: "upload-zone-formats" }, formats) : null, input),
        url ? h("a", { class: "icon-btn", href: url, target: "_blank", rel: "noopener", "aria-label": open, title: open }, icon("external-link")) : null,
        h("button", { type: "button", class: "icon-btn upload-input-clear", "data-upload-clear": "", "aria-label": clear, title: clear, hidden: !current }, icon("x")),
        remove ? h("input", { type: "hidden", name: remove, value: "", "data-upload-remove": "", form }) : null, ...kids].filter(Boolean));
    }
    wire() {
      const input = this.input;
      const shown = this.querySelector("[data-upload-value]"), clear = this.querySelector("[data-upload-clear]"), remove = this.querySelector("[data-upload-remove]");
      input.addEventListener("change", () => {
        const all = [...(input.files || [])];
        const listed = this.hasAttribute("data-listed"); // the Upload window lists them itself
        if (!listed) shown.textContent = all.length ? all.map((f) => f.name).join(", ") : shown.dataset.empty;
        clear.hidden = listed || (!all.length && !this.hasAttribute("data-upload-stored"));
        if (listed) input.value = ""; // the same file can be chosen again
        if (remove && all.length) remove.value = "";
        if (!this.onFiles || !all.length || (input.dataset.crop && !input.dataset.ccCropped)) return;
        const files = this.wanted ? all.filter(this.wanted) : all;
        this.onFiles(files, all.length - files.length);
      });
      clear.addEventListener("click", () => {
        input.value = "";
        if (remove) remove.value = "1"; // Save then drops the stored file
        this.removeAttribute("data-upload-stored");
        input.dispatchEvent(new Event("change", { bubbles: true }));
        input.focus();
      });
      const zone = this.querySelector("[data-upload-zone]");
      zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("is-dragover"); });
      zone.addEventListener("dragleave", (e) => { if (!zone.contains(e.relatedTarget)) zone.classList.remove("is-dragover"); });
      zone.addEventListener("drop", async (e) => {
        e.preventDefault();
        zone.classList.remove("is-dragover");
        const got = await dropped(e.dataTransfer, { folders: zone.hasAttribute("data-upload-folders"), wanted: this.wanted || undefined });
        if (!got.files.length) { if (got.skipped && this.onFiles) this.onFiles([], got.skipped); return; }
        const dt = new DataTransfer();
        (input.multiple ? got.files : got.files.slice(0, 1)).forEach((f) => dt.items.add(f));
        input.files = dt.files;
        input.ccFiles = got.files; // the dropped files themselves, with where each sat (ccPath)
        input.dispatchEvent(new Event("change", { bubbles: true }));
      });
    }
    get input() { return this.querySelector('input[type="file"]'); }
    get files() { return this.input ? [...this.input.files] : []; }
    get value() { return this.files[0] || null; }
    clear() { this.querySelector("[data-upload-clear]").click(); }
    choose() { this.input.click(); }
  });

  // <cd-page-drop title note folders>: while files are dragged over the page, a card says what a drop does. Properties:
  // wanted(file) -> bool, when() -> bool (false: let the drop be), onFiles(files, skipped). A drop on an upload box is the box's.
  cd.define("page-drop", class extends cd.Element {
    wanted = null;
    when = null;
    onFiles = null;
    build() {
      this.className = "page-drop";
      this.hidden = true;
      this.setAttribute("aria-hidden", "true");
      this.replaceChildren(h("div", { class: "page-drop-card" }, icon("upload"), h("strong", {}, this.getAttribute("title") || tr("Drop to add")),
        this.getAttribute("note") ? h("span", {}, this.getAttribute("note")) : null));
      this.removeAttribute("title");
    }
    wire() {
      let depth = 0;
      const here = (e) => this.isConnected && e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
      const wants = () => !this.when || this.when();
      document.addEventListener("dragenter", (e) => { if (!here(e) || !wants()) return; depth += 1; this.hidden = false; });
      document.addEventListener("dragleave", () => { if (depth && --depth === 0) this.hidden = true; });
      // Files are never opened by the browser itself, also when dropped beside an open window (it would leave the app).
      document.addEventListener("dragover", (e) => { if (here(e)) e.preventDefault(); });
      document.addEventListener("drop", async (e) => {
        depth = 0;
        this.hidden = true;
        if (!here(e)) return;
        e.preventDefault();
        if (!wants() || (e.target.closest && e.target.closest("[data-upload-zone], cd-crop"))) return;
        const got = await dropped(e.dataTransfer, { folders: this.flag("folders"), wanted: this.wanted || undefined });
        if ((got.files.length || got.skipped) && this.onFiles) this.onFiles(got.files, got.skipped);
      });
    }
  });

  // A shelf (its name) above one control, as every window's fields have.
  cd.field = (label, ...control) => h("div", { class: "field" }, h("label", {}, label), control);
  cd.dropped = dropped;
})();
