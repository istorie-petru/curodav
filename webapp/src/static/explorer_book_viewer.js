/* The explorer's reader for book and PDF files (templates/explorer_reader.html, framed in a viewer window): the vendored
   foliate-js reader with pages, progress and text size, without the Library reader's highlights, which belong to an entry. */
import { makeBook } from "./foliate/view.js";

const root = document.querySelector("[data-file-reader]");
if (root) {
  const view = document.getElementById("file-reader-view");
  const fixed = root.dataset.kind !== "book";
  const where = root.querySelector("[data-fr-where]"), fill = root.querySelector("[data-fr-fill]"), seek = root.querySelector("[data-fr-seek]");
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  let size = 100, fraction = 0;
  const fail = (text) => { const e = root.querySelector("[data-fr-error]"); e.textContent = text; e.hidden = false; };

  function styles() {
    return `html { color-scheme: ${dark ? "dark" : "light"}; } body { font-size: ${size}% !important; line-height: 1.6; }
      ${dark ? "html, body { background: #2b2b2b !important; color: #e8e8e8 !important; } a { color: #93c5fd !important; }" : ""}`;
  }
  function apply() {
    const r = view.renderer;
    if (!r) return;
    if (fixed) { r.setAttribute("zoom", root.dataset.zoom || "fit-page"); return; }
    r.setAttribute("flow", "paginated");
    r.setAttribute("max-column-count", "2");
    r.setAttribute("gap", "6%");
    if (r.setStyles) r.setStyles(styles());
  }
  view.addEventListener("relocate", (e) => {
    fraction = e.detail.fraction || 0;
    fill.style.width = fraction * 100 + "%";
    seek.setAttribute("aria-valuenow", String(Math.round(fraction * 100)));
    const page = e.detail.location;
    where.textContent = fixed && page ? (page.current + 1) + " / " + page.total : Math.round(fraction * 100) + "%";
  });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-fr]");
    if (!b) return;
    const what = b.dataset.fr;
    if (what === "prev") view.prev();
    else if (what === "next") view.next();
    else if (what === "smaller") { size = Math.max(70, size - 10); apply(); }
    else if (what === "larger") { size = Math.min(200, size + 10); apply(); }
    else if (what === "zoom") { root.dataset.zoom = root.dataset.zoom === "fit-width" ? "fit-page" : "fit-width"; b.setAttribute("aria-pressed", String(root.dataset.zoom === "fit-width")); apply(); }
  });
  const goTo = (x) => { const r = seek.getBoundingClientRect(); view.goToFraction(Math.min(1, Math.max(0, (x - r.left) / r.width))); };
  seek.addEventListener("pointerup", (e) => goTo(e.clientX));
  document.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft" || e.key === "PageUp") view.prev();
    else if (e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ") { e.preventDefault(); view.next(); }
  });
  (async () => {
    try {
      const resp = await fetch(root.dataset.src);
      if (!resp.ok) throw new Error("The file could not be loaded");
      const blob = await resp.blob();
      const file = new File([blob], root.dataset.name, { type: blob.type });
      if (fixed) {
        const book = await makeBook(file);
        book.rendition = Object.assign({}, book.rendition, { spread: "none" });
        await view.open(book);
      } else {
        await view.open(file);
      }
      apply();
      await view.init({});
    } catch (err) {
      console.error(err);
      fail("This file could not be opened here. " + (err && err.message ? err.message : ""));
    }
  })();
}
