/* Library care's table, one for Sound and Plack: columns on a wide screen, name over the rest on a phone; ticks with the
   bulk bar under it (o.bulk), a ⋯ menu and right click (o.menu), Enter or double click to open (o.open), F2 to rename
   (o.rename), "Show more" past o.page rows. use: { openMenu(anchor, entries), menuItems(entries), failed(error) }. */
(function () {
  "use strict";
  const h = (...a) => cd.h(...a), icon = (n) => cd.icon(n);
  const btn = (label, name, work, cls, failed) => h("button", { type: "button", class: cls || "btn", onclick: async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    try { await work(b); } catch (error) { if (failed) failed(error); else cd.toast(error.message, { variant: "error" }); } finally { b.disabled = false; }
  } }, name ? icon(name) : null, " " + label);
function careTable(o, use = {}) {
  const chosen = new Set(), page = o.page || 300, selectable = !!(o.bulk && o.bulk.length);
  const can = (r) => !o.off || !o.off(r);
  const tracks = [selectable ? "22px" : null, ...o.cols.map((c) => c[1] || "minmax(0,1fr)"), o.menu ? "32px" : null].filter(Boolean).join(" ");
  // Set through the style object: the page allows no inline style attributes.
  const grid = (el) => { el.style.setProperty("--cols", tracks); return el; };
  const lines = new Map();
  let query = "", drawn = 0, current = null;
  const count = h("span", { class: "book-bar-count", role: "status" });
  const bar = selectable ? h("div", { class: "book-bar care-bulk", role: "toolbar", "aria-label": window.t("Selected"), hidden: true }, count,
    ...o.bulk.map(([label, name, work]) => btn(label, name, () => work(rows().filter((r) => chosen.has(r))), "btn ghost btn-sm" + (name === "trash" ? " danger" : ""), use.failed)),
    h("span", { class: "book-bar-sep" }),
    h("button", { type: "button", class: "icon-btn", title: window.t("Clear the selection"), "aria-label": window.t("Clear the selection"), onclick: () => { chosen.clear(); paint(); } }, icon("x"))) : null;
  const rows = () => o.rows;
  const shown = () => o.rows.filter((r) => !query || (o.text ? o.text(r) : "").toLowerCase().includes(query));
  const all = selectable ? h("button", { type: "button", class: "explorer-check", title: window.t("Select all"), "aria-label": window.t("Select all"), onclick: () => {
    const visible = shown().filter(can), every = visible.length && visible.every((r) => chosen.has(r));
    visible.forEach((r) => (every ? chosen.delete(r) : chosen.add(r)));
    paint();
  } }, icon("check")) : null;
  const list = h("div", { class: "cd-table explorer-table care-list" + (selectable ? " is-selectable" : ""), role: "listbox", "aria-multiselectable": selectable ? "true" : false },
    grid(h("div", { class: "explorer-thead cd-table-head" }, all, o.cols.map((c) => h("span", {}, c[0])), o.menu ? h("span", {}) : null)));
  const more = h("button", { type: "button", class: "btn ghost btn-sm care-more", onclick: () => draw() }, window.t("Show more"));
  list.append(more);

  function focus(el, r) {
    list.querySelectorAll(".is-current").forEach((x) => x.classList.remove("is-current"));
    el.classList.add("is-current");
    current = r;
  }
  function menuAt(el, r, anchor) {
    const entries = o.menu(r);
    if (!entries.length) return;
    focus(el, r);
    use.openMenu(anchor, entries);
  }
  function rename(el, r) {
    const cell = el.querySelector(".explorer-name");
    const old = cell.textContent, field = h("input", { type: "text", class: "care-rename", "aria-label": window.t("New name") });
    field.value = old;
    cell.replaceChildren(field);
    field.focus();
    field.select();
    let finished = false;
    const finish = (save) => {
      if (finished) return;
      finished = true;
      const value = field.value.trim();
      cell.replaceChildren(h("span", { class: "explorer-item-title" }, old));
      el.focus();
      if (save && value && value !== old) o.rename(r, value);
    };
    field.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); });
    field.addEventListener("blur", () => finish(true));
    field.addEventListener("dblclick", (e) => e.stopPropagation());
  }
  function line(r) {
    const cells = o.cells(r).map((c, i) => (i === 0 ? h("span", { class: "explorer-name" }, c instanceof Node ? c : h("span", { class: "explorer-item-title", title: String(c) }, String(c)))
      : h("span", { class: "explorer-cell", title: c instanceof Node ? false : String(c),
      // On a phone the headings are gone, so a bare figure or the new file name says what it is.
      "data-label": o.cols[i][0] === "Will be" || /^(\d+( ♥)?|Yes|No)$/.test(String(c)) ? o.cols[i][0] : false }, c instanceof Node ? c : String(c))));
    const hasMenu = o.menu && o.menu(r).length;
    const el = grid(h("div", { class: "explorer-item explorer-tr cd-table-row" + (can(r) ? "" : " is-off"), tabindex: 0, role: "option", "aria-selected": "false" },
      selectable ? (can(r) ? h("button", { type: "button", class: "explorer-check", "aria-label": window.t("Select"), onclick: (e) => { e.stopPropagation(); toggle(r); } }, icon("check")) : h("span", { class: "explorer-check-gap" })) : null,
      cells[0], h("span", { class: "care-rest" }, ...cells.slice(1)),
      o.menu ? (hasMenu ? h("button", { type: "button", class: "icon-btn", title: window.t("Actions"), "aria-label": window.t("Actions"), "aria-haspopup": "true",
        onclick: (e) => { e.stopPropagation(); menuAt(el, r, e.currentTarget); } }, icon("more")) : h("span", {})) : null));
    el.addEventListener("click", (e) => {
      if (e.target.closest("button, input")) return;
      if ((e.ctrlKey || e.metaKey) && selectable && can(r)) toggle(r); else focus(el, r);
    });
    el.addEventListener("dblclick", (e) => {
      if (e.target.closest("button, input")) return;
      if (o.rename && e.target.closest(".explorer-name")) rename(el, r);
      else if (o.open && can(r)) o.open(r);
    });
    if (o.menu) cd.contextMenu(el, () => { focus(el, r); return use.menuItems(o.menu(r)); });
    el.addEventListener("keydown", (e) => {
      if (e.target !== el) return;
      if (e.key === "Enter" && o.open && can(r)) { e.preventDefault(); o.open(r); }
      else if (e.key === "F2" && o.rename) { e.preventDefault(); rename(el, r); }
      else if (e.key === " " && selectable && can(r)) { e.preventDefault(); toggle(r); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const next = e.key === "ArrowDown" ? el.nextElementSibling : el.previousElementSibling;
        if (next && next.classList.contains("explorer-tr")) { next.focus(); focus(next, [...lines].find(([, x]) => x === next)[0]); }
      }
    });
    lines.set(r, el);
    return el;
  }
  function draw(reset) {
    if (reset) { list.querySelectorAll(".explorer-tr, .care-none").forEach((x) => x.remove()); drawn = 0; }
    const items = shown();
    items.slice(drawn, drawn + page).forEach((r) => list.insertBefore(lines.get(r) || line(r), more));
    drawn = Math.min(items.length, drawn + page);
    more.hidden = drawn >= items.length;
    if (!items.length) list.insertBefore(h("div", { class: "care-none" }, query ? window.t("Nothing matches") : o.none || window.t("Nothing here")), more);
    paint();
  }
  function toggle(r) { if (chosen.has(r)) chosen.delete(r); else chosen.add(r); paint(); }
  function paint() {
    lines.forEach((el, r) => { const on = chosen.has(r); el.classList.toggle("selected", on); el.setAttribute("aria-selected", String(on)); });
    if (all) { const visible = shown().filter(can); all.classList.toggle("is-on", visible.length > 0 && visible.every((r) => chosen.has(r))); }
    if (bar) { bar.hidden = !chosen.size; count.textContent = window.t("%(n)s selected", { n: chosen.size }); }
  }
  draw();
  return { el: h("div", { class: "care-table" }, list, bar), filter: (text) => { query = text.trim().toLowerCase(); draw(true); },
    rename: (r) => { const el = lines.get(r); if (el) rename(el, r); }, current: () => current };
}
  window.cdCareTable = careTable;
})();
