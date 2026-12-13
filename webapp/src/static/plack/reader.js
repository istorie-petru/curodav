/* Plack's full-screen reader: Back returns to Plack where you were, the bar shows the percent, the list button opens the
   reader's panel (over the right edge on a computer, a sheet on a phone). The reading itself is library_book_reader.js. */
(function () {
  "use strict";
  const html = document.documentElement;
  const phone = window.matchMedia("(max-width: 860px)");
  const btn = document.querySelector("[data-plk-reader-panel]");
  const back = document.querySelector("[data-plk-reader-back]");
  // The panel starts closed: the book comes first.
  html.setAttribute("data-notebook-sidebar-collapsed", "1");
  function open() { return phone.matches ? html.hasAttribute("data-plk-sheet") : !html.hasAttribute("data-notebook-sidebar-collapsed"); }
  function sync() { if (btn) btn.setAttribute("aria-pressed", String(open())); }
  btn && btn.addEventListener("click", () => {
    if (phone.matches) html.toggleAttribute("data-plk-sheet");
    else html.toggleAttribute("data-notebook-sidebar-collapsed");
    sync();
  });
  // A chapter picked on a phone closes the sheet so the page shows.
  document.addEventListener("click", (e) => {
    if (phone.matches && html.hasAttribute("data-plk-sheet") && e.target.closest(".reader-toc a, .reader-marks a, .reader-results a")) {
      html.removeAttribute("data-plk-sheet"); sync();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && html.hasAttribute("data-plk-sheet")) { html.removeAttribute("data-plk-sheet"); sync(); }
  });
  new MutationObserver(sync).observe(html, { attributes: true, attributeFilter: ["data-notebook-sidebar-collapsed", "data-plk-sheet"] });
  // On a phone the search button swaps the title for the search field.
  const find = document.querySelector("[data-plk-reader-find]");
  find && find.addEventListener("click", () => {
    const on = !html.hasAttribute("data-plk-find");
    html.toggleAttribute("data-plk-find", on);
    find.setAttribute("aria-pressed", String(on));
    if (on) document.querySelector("[data-reader-search-input]")?.focus();
  });
  // Back goes back to the Plack page you came from (its place and panel), else to Plack's home.
  back && back.addEventListener("click", (e) => {
    let from = "";
    try { from = new URL(document.referrer).origin === location.origin ? new URL(document.referrer).pathname : ""; } catch (_) { from = ""; }
    if (from.startsWith("/plack") && history.length > 1) { e.preventDefault(); history.back(); }
  });
  // The bar's percent follows the reader's own.
  const src = document.querySelector("[data-reader-percent]");
  const dst = document.querySelector("[data-plk-reader-percent]");
  if (src && dst) {
    const copy = () => { dst.textContent = window.t("%(n)s% read", { n: parseInt(src.textContent, 10) || 0 }); };
    copy();
    new MutationObserver(copy).observe(src, { childList: true, characterData: true, subtree: true });
  }
})();
