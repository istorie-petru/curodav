// The header bar of every page (templates/_header_bar.html): Back and Forward walk the browser's history (Back greyed on a first
// page); the app chip's cross turns the field into a search of everything; Filters opens a panel of the page's own choices,
// each of which searches again at once; the / key puts the cursor in the field when no field has it. Listeners sit on the
// document, so a header swapped in place (smart_region.js) keeps working.
(function () {
  "use strict";
  if (window.ccHeaderBar) return;
  window.ccHeaderBar = true;

  function sync() {
    document.querySelectorAll("[data-history-back]").forEach((b) => { b.disabled = window.history.length <= 1; });
  }

  function formOf(el) { return el.closest(".header-bar").querySelector("[data-header-form]"); }

  function submit(form) {
    if (form.requestSubmit) form.requestSubmit(); else form.submit();
  }

  // The field searches everything from now on: the app's own keep values and filters no longer apply.
  function everything(form, go) {
    form.action = "/search";
    form.querySelectorAll("[data-header-keep], [data-header-filter-input], .header-scope, .header-filter-chip").forEach((el) => el.remove());
    const field = form.querySelector("[data-header-search]");
    if (field.dataset.everythingLabel) { field.setAttribute("aria-label", field.dataset.everythingLabel); field.title = field.dataset.everythingLabel + " (/)"; }
    if (go && field.value.trim()) submit(form); else field.focus();
  }

  function setFilter(form, name, value) {
    form.querySelectorAll(`[data-header-filter-input][name="${CSS.escape(name)}"], [data-header-keep][name="${CSS.escape(name)}"]`).forEach((el) => el.remove());
    if (value) {
      const input = document.createElement("input");
      input.type = "hidden"; input.name = name; input.value = value; input.dataset.headerFilterInput = "";
      form.prepend(input);
    }
  }

  // An app's page (_app_header.html): while the chip names the app, the field searches as you type and never leaves the page;
  // `data-header-mirror` copies the typing into the app's own field.
  function mirrorTarget(form) {
    const sel = form && form.dataset.headerMirror;
    return sel ? document.querySelector(sel) : null;
  }
  document.addEventListener("submit", (e) => {
    const form = e.target.closest && e.target.closest("[data-header-live]");
    if (form && form.querySelector("[data-header-scope]")) e.preventDefault();
  }, true);
  document.addEventListener("input", (e) => {
    const form = e.target.closest && e.target.closest("[data-header-mirror]");
    if (!form || !form.querySelector("[data-header-scope]") || !e.target.matches("[data-header-search]")) return;
    const to = mirrorTarget(form);
    if (!to || to === e.target) return;
    to.value = e.target.value;
    to.dispatchEvent(new Event("input", { bubbles: true }));
  });

  let openPanel = null;
  function close() {
    if (!openPanel) return;
    openPanel.hidden = true;
    const btn = openPanel.closest(".header-bar").querySelector("[data-header-filters]");
    if (btn) btn.setAttribute("aria-expanded", "false");
    openPanel = null;
  }
  function open(btn) {
    const bar = btn.closest(".header-bar");
    const panel = bar.querySelector("[data-header-filters-panel]");
    if (!panel) return;
    if (window.CCActionMenu) window.CCActionMenu.close();
    document.dispatchEvent(new CustomEvent("cc-floating-open", { detail: panel }));
    const r = btn.closest("[data-header-form]").getBoundingClientRect();
    const width = Math.min(460, window.innerWidth - 16);
    panel.style.width = width + "px";
    panel.style.top = Math.round(r.bottom + 6) + "px";
    // Never under the wide sidebar: start right of it when the field begins further left.
    const rail = document.querySelector(".tabbar");
    const railRight = rail && window.innerWidth > 720 ? rail.getBoundingClientRect().right + 8 : 8;
    panel.style.left = Math.round(Math.max(railRight, Math.min(r.left, window.innerWidth - width - 8))) + "px";
    panel.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    openPanel = panel;
  }

  const REOPEN = "cc-filters-reopen";
  function keepOpen() { try { sessionStorage.setItem(REOPEN, String(Date.now())); } catch (e) { /* closes as before */ } }
  function reopen() {
    let at = 0;
    try { at = parseInt(sessionStorage.getItem(REOPEN) || "0", 10); sessionStorage.removeItem(REOPEN); } catch (e) { return; }
    if (!at || Date.now() - at > 8000) return;  // only the page the choice brought back
    const btn = document.querySelector("[data-header-filters]");
    if (btn) open(btn);
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest ? e.target : null;
    if (!t) return;
    if (t.closest("[data-history-back]")) { window.history.back(); return; }
    const side = t.closest("[data-header-side]");
    if (side) { const own = document.querySelector(side.dataset.headerSide); if (own) own.click(); return; }
    const mirrorFilters = t.closest("[data-header-mirror-filters]");
    if (mirrorFilters) { const to = mirrorTarget(formOf(mirrorFilters)); if (to) setTimeout(() => to.focus(), 0); return; }
    if (t.closest("[data-history-forward]")) { window.history.forward(); return; }
    const scope = t.closest("[data-header-scope]");
    if (scope) { everything(formOf(scope), true); return; }
    const filtersBtn = t.closest("[data-header-filters]");
    if (filtersBtn) {
      const panel = filtersBtn.closest(".header-bar").querySelector("[data-header-filters-panel]");
      if (openPanel === panel) close(); else open(filtersBtn);
      return;
    }
    const chip = t.closest("[data-filter-clear]");
    if (chip) { const form = formOf(chip); setFilter(form, chip.dataset.filterClear, ""); submit(form); return; }
    if (openPanel && !openPanel.contains(t)) { close(); return; }
    if (!openPanel) return;
    const look = t.closest("[data-look-in]");
    if (look) {
      if (look.dataset.lookIn === "everything") { const form = formOf(look); close(); everything(form, true); }
      else close();
      return;
    }
    if (t.closest("[data-filters-done]")) { close(); return; }
    // A choice applies at once; the panel opens again on the page that comes back, so several can be picked in a row.
    const opt = t.closest("[data-filter-name]");
    if (opt) { const form = formOf(opt); setFilter(form, opt.dataset.filterName, opt.dataset.filterValue); keepOpen(); close(); submit(form); return; }
    if (t.closest("[data-filter-clear-all]")) {
      const form = formOf(t);
      form.querySelectorAll("[data-header-filter-input]").forEach((el) => el.remove());
      keepOpen(); close(); submit(form);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && openPanel) {
      const btn = openPanel.closest(".header-bar").querySelector("[data-header-filters]");
      close();
      if (btn) btn.focus();
      return;
    }
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const at = document.activeElement;
    if (at && (at.matches("input, textarea, select, [contenteditable]") || at.isContentEditable)) return;
    const field = document.querySelector("[data-header-search]");
    if (!field) return;
    e.preventDefault();
    field.focus();
    field.select();
  });
  // A phone's More button: the page's own buttons show as a row under the bar, and hide again on a second press.
  document.addEventListener("click", (e) => {
    const more = e.target.closest("[data-header-more]");
    if (!more) return;
    const head = more.closest(".page-header-narrow");
    const on = head.classList.toggle("is-more-open");
    more.setAttribute("aria-expanded", on ? "true" : "false");
  });
  document.addEventListener("cc-floating-open", (e) => { if (openPanel && e.detail !== openPanel) close(); });
  // A real change of width closes the panel; the small resizes while a page settles (a scrollbar appearing) do not.
  let lastWidth = window.innerWidth;
  window.addEventListener("resize", () => { if (Math.abs(window.innerWidth - lastWidth) > 24) close(); lastWidth = window.innerWidth; });
  document.addEventListener("cc-region-refreshed", () => { openPanel = null; sync(); reopen(); });
  const ready = () => { sync(); reopen(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();
