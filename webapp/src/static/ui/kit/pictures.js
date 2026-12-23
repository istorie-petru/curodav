// Pictures from Pineart, for any field that takes a picture. The chosen one is fetched, put into the field's own file input and
// sent through `change`, so the crop editor and the form work exactly as for a file from the computer.
//   cd.picture(input, anchor, options)   asks "From this computer" or "From Pineart". options.after: the element to open the
//     pictures under (default: the field itself inside a window; elsewhere they get a window of their own)
//   <cd-picture ratio="1"><cd-upload ...></cd-upload></cd-picture>   an upload with a second tab holding the collection; it shows
//     the pictures that suit the shape of the crop that follows (ratio)
//   <cd-upload pineart>                  a press on the box asks where the picture comes from
// Pictures marked sensitive never show here.
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const STEP = 60;
  const fold = (text) => String(text || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  const failed = (text) => cd.toast(text, { variant: "error" });

  // Hands a downloaded picture to a file input as if it had been picked from the disk.
  async function take(input, url, title) {
    const resp = await fetch(url, { credentials: "same-origin" });
    if (!resp.ok) throw new Error(resp.status);
    const blob = await resp.blob(), type = blob.type || "image/jpeg";
    const name = (title || "picture").replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 80) || "picture";
    const data = new DataTransfer();
    data.items.add(new File([blob], name + "." + (type.split("/")[1] || "jpg").replace("jpeg", "jpg"), { type }));
    input.files = data.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // The collection, read once a page, newest first.
  let pictures = null;
  function collection() {
    if (!pictures) {
      pictures = window.CurodavApi.open("pineart").artCollection().then((raw) => {
        const sensitive = new Set((raw.keywords || []).filter((k) => k.sensitive).map((k) => k.name.toLowerCase()));
        return (raw.items || []).filter((i) => !(i.tags || []).some((tag) => sensitive.has(tag.toLowerCase())))
          .sort((a, b) => String(b.added_at || "").localeCompare(String(a.added_at || "")));
      });
      pictures.catch(() => { pictures = null; });
    }
    return pictures;
  }
  // One picture of the list: a plain scrolling grid in columns, each picture whole in its own shape (between 0.7 and 1.4),
  // one click or tap picks it (István 2026-12-22, "the deck doesn't work nice with mobile. Just make it scroll").
  function card(item, cls, src, pick, attrs) {
    const ratio = item.width && item.height ? Math.min(1.4, Math.max(0.7, item.width / item.height)) : 1;
    const b = h("button", { type: "button", class: cls + " pic-card", title: item.title || "", "aria-label": item.title || tr("Picture"), ...attrs,
      onclick: (e) => pick(e.currentTarget) }, h("img", { alt: "", loading: "lazy", decoding: "async", src }));
    b.style.setProperty("--ar", ratio.toFixed(3)); // through the style object: the page's rules allow no style attribute
    if (item.color) b.style.setProperty("--c", item.color);
    return b;
  }
  // The columns: the grid has 4px rows and each picture spans as many as its height needs, so the columns fill without holes.
  const ROW = 4, GAP = 10;
  function lay(grid) {
    const col = parseFloat(getComputedStyle(grid).gridTemplateColumns) || 0;
    if (!col) return;
    grid.querySelectorAll(".pic-card").forEach((b) => { b.style.gridRowEnd = "span " + Math.ceil((col / parseFloat(b.style.getPropertyValue("--ar") || 1) + GAP) / ROW); });
  }
  function columns(grid) {
    new ResizeObserver(() => lay(grid)).observe(grid);
    new MutationObserver(() => lay(grid)).observe(grid, { childList: true });
  }
  const imageUrl = (i, size) => "/pineart/image/" + encodeURIComponent(i.uid) + "?size=" + size + "&v=" + encodeURIComponent(i.version || "");

  // A search field and a grid that fills in as it scrolls; done() runs once a picture is in the input.
  function browser(input, done) {
    const search = cd("search-field", { label: tr("Search Pineart") }).make();
    const grid = h("div", { class: "pa-pick-grid pic-deck", role: "list" });
    const note = h("p", { class: "pa-pick-note" }, tr("Loading…"));
    const end = h("div", { class: "pa-pick-end" });
    columns(grid);
    let all = [], shown = [], drawn = 0, watch = null;
    const chosen = async (item, button) => {
      button.disabled = true;
      try { await take(input, imageUrl(item, 1600), item.title); done(); } catch (e) { failed(tr("The picture could not be read")); } finally { button.disabled = false; }
    };
    const more = () => {
      shown.slice(drawn, drawn + STEP).forEach((i) => end.before(card(i, "pa-pick-item", imageUrl(i, 480), (b) => chosen(i, b), { role: "listitem" })));
      drawn += STEP;
      if (drawn >= shown.length && watch) watch.disconnect();
    };
    const draw = () => {
      const words = fold(search.value).split(/\s+/).filter(Boolean);
      shown = words.length ? all.filter((i) => { const text = fold([i.title, ...(i.tags || [])].join(" ")); return words.every((w) => text.includes(w)); }) : all;
      grid.replaceChildren(end);
      drawn = 0;
      note.hidden = !!shown.length;
      note.textContent = all.length ? tr("No pictures fit this search") : tr("No pictures in Pineart yet");
      if (watch) watch.disconnect();
      watch = new IntersectionObserver((entries) => { if (entries[0].isIntersecting) more(); }, { root: grid, rootMargin: "300px" });
      more();
      if (drawn < shown.length) watch.observe(end);
    };
    search.addEventListener("input", draw);
    search.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
    collection().then((list) => { all = list; draw(); }).catch(() => { note.textContent = tr("Pineart could not be opened"); });
    requestAnimationFrame(() => { const box = search.querySelector("input"); if (box) box.focus(); });
    return h("div", { class: "pa-pick" }, search, note, grid);
  }

  let direct = null; // the input whose next click comes from "From this computer"
  cd.picture = function picture(input, anchor, options) {
    const o = options || {};
    const after = o.after || (anchor.closest(".modal-body") && (anchor.closest(".field") || anchor));
    cd.menu(anchor, [
      { label: tr("From this computer"), icon: "upload", onSelect: () => { direct = input; input.click(); direct = null; } },
      { label: tr("From Pineart"), icon: "image", onSelect: () => {
        if (!after) { const w = cd.window({ title: tr("From Pineart"), kind: "find", size: "large", cancel: tr("Cancel"), body: [browser(input, () => w.close(true))] }); return; }
        const shown = after.nextElementSibling;
        if (shown && shown.classList.contains("pa-pick-inline")) { shown.remove(); return; }
        const wrap = h("div", { class: "pa-pick-inline" });
        wrap.append(browser(input, () => wrap.remove()));
        after.after(wrap);
      } },
    ], { label: tr("Picture"), align: "left" });
  };
  document.addEventListener("click", (e) => {
    const zone = e.target.closest && e.target.closest("cd-upload[pineart] [data-upload-zone]");
    const input = zone && zone.querySelector('input[type="file"]');
    if (!input || direct === input) return;
    e.preventDefault();
    cd.picture(input, zone);
  }, true);

  cd.define("picture", class extends cd.Element {
    build() {
      const upload = h("div", { "data-picker-upload": "" }, [...this.childNodes]);
      const tab = (name, glyph, label, on) => h("button", { type: "button", class: "btn ghost btn-sm", role: "tab", "aria-selected": String(on), "data-picker-tab": name }, icon(glyph), " ", label);
      this.replaceChildren(
        h("div", { class: "picker-tabs", role: "tablist", "aria-label": tr("Where the picture comes from") }, tab("upload", "upload", tr("Upload"), true), tab("pineart", "image", tr("Pineart"), false)),
        upload,
        h("div", { class: "picker", "data-picker": "", hidden: true },
          h("div", { class: "picker-bar" }, cd("search-field", { label: tr("Search Pineart") }),
            h("button", { type: "button", class: "btn ghost btn-sm", "aria-pressed": "true", "data-picker-fit": "", title: tr("Only pictures that suit this shape") }, icon("crop"), " ", tr("Fits this shape"))),
          h("div", { class: "picker-grid pic-deck", role: "listbox", "aria-label": tr("Pictures in Pineart") }),
          h("div", { class: "picker-empty", hidden: true }, tr("No pictures here. Try another word, or turn off the shape filter.")),
          h("button", { type: "button", class: "btn ghost", "data-picker-more": "", hidden: true }, tr("Show more"))));
    }
    wire() {
      const at = (s) => this.querySelector(s);
      const upload = at("[data-picker-upload]"), box = at("[data-picker]"), grid = at(".picker-grid"), empty = at(".picker-empty"), more = at("[data-picker-more]"), fit = at("[data-picker-fit]"), search = at("cd-search-field");
      const ratio = parseFloat(this.getAttribute("ratio")) || 0;
      columns(grid);
      let cursor = "", timer = 0, turn = 0;
      const show = (name) => {
        this.querySelectorAll("[data-picker-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.pickerTab === name)));
        upload.hidden = name !== "upload";
        box.hidden = name === "upload";
        if (name === "pineart") { load(false); search.querySelector("input").focus(); }
      };
      const pick = async (p) => {
        try { await take(upload.querySelector('input[type="file"]'), "/picker/" + encodeURIComponent(p.uid) + "?w=2400", p.title); show("upload"); } catch (e) { failed(tr("That picture could not be loaded")); }
      };
      const load = async (append) => {
        const mine = ++turn;
        if (!append) { grid.replaceChildren(); cursor = ""; }
        const q = new URLSearchParams({ q: search.value.trim(), cursor, limit: "48" });
        if (ratio && fit.getAttribute("aria-pressed") === "true") q.set("fit", String(ratio));
        try {
          const resp = await fetch("/picker/list?" + q, { credentials: "same-origin" });
          if (!resp.ok) throw new Error(resp.status);
          const got = await resp.json();
          if (mine !== turn) return;
          grid.append(...got.items.map((p) => card(p, "picker-tile", "/picker/" + p.uid + "?w=480", () => pick(p), { role: "option" })));
          cursor = got.next;
          more.hidden = !got.next;
          grid.append(more); // at the end of the deck, so scrolling to it brings the next ones
          empty.hidden = grid.children.length > 0;
        } catch (e) { failed(tr("Your pictures could not be loaded")); }
      };
      this.querySelectorAll("[data-picker-tab]").forEach((b) => b.addEventListener("click", () => show(b.dataset.pickerTab)));
      fit.addEventListener("click", () => { fit.setAttribute("aria-pressed", String(fit.getAttribute("aria-pressed") !== "true")); load(false); });
      more.addEventListener("click", () => load(true));
      new IntersectionObserver((seen) => { if (seen[0].isIntersecting && !more.hidden) load(true); }, { root: grid, rootMargin: "200px" }).observe(more); // more come as the list scrolls
      search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => load(false), 250); });
      search.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
    }
  });
})();
