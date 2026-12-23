// Right click, long press and Shift+F10: one way for all of them (rules/components.md, "Right click").
//   cd.contextMenu(target, items)
//     target: a row, or a list whose rows come and go; items: entries as for cd.menu, a <cd-menu> to open, or a function
//     (element under the pointer, event) that returns either, nothing at all (the browser keeps its own menu), or "none"
//     (no menu here at all). The same items as the row's ⋯ menu. Returns the function that takes it off again.
// A row that holds a <cd-menu> needs nothing: its own menu opens, on every page.
(function () {
  "use strict";
  const HOLD = 450, SLOP = 8;
  const owners = new WeakMap(); // element -> [items or function]
  const KEEPS = "input, textarea, select, [contenteditable]:not([contenteditable=false]), video, audio, [data-native-menu]";

  cd.contextMenu = function contextMenu(target, items) {
    const list = owners.get(target) || [];
    list.unshift(items);
    owners.set(target, list);
    return () => { const at = list.indexOf(items); if (at !== -1) list.splice(at, 1); };
  };

  // A row is the nearest thing around the pointer that holds exactly one <cd-menu>; a list of rows holds more.
  // Right click is for the thing under the pointer only (István 2026-12-22): the search stops at anything that holds things
  // rather than being one: a list, a page, a window and its body, a side bar, a header, a form, a card of rows. There the
  // browser's own menu comes. A page-wide menu (the profile, a window's "Add a detail") is never a row's menu.
  const LISTS = "main, body, .card, .contact-list, ul, ol, table, tbody, section, [data-region], [data-cd-list], " +
    ".modal, .modal-body, .modal-content, #modal-overlay, cd-window, [role=dialog], nav, aside, [class*=sidebar], cd-header-bar, " +
    "header, form, .vi-rows, .vi-group, fieldset";
  const PAGE_MENUS = "[data-no-context], .header-profile, .vf-add-detail, [data-vf-add-detail], cd-header-bar cd-menu";
  function rowMenu(target) {
    if (target.closest(".modal-overlay:not(.is-docked) .modal-footer, .modal-header, .header-bar, header, cd-header-bar, .action-menu-panel, nav, aside, [class*=sidebar], .settings-field-row")) return null; // the header bar, the side bars and a setting have no row menu (a setting's ⋯ is its button)
    for (let el = target; el && el !== document.body; el = el.parentElement) {
      const inRow = el.matches("ul, ol") && el.parentElement.closest("li"); // a small list inside a row, a habit's week
      if (el.matches(LISTS) && !inRow && !el.matches("[data-cd-row]")) return null;
      const menus = [...el.querySelectorAll("cd-menu")].filter((m) => !m.matches(PAGE_MENUS));
      if (menus.length > 1) return null;
      if (menus.length === 1) return { row: el, menu: menus[0] };
    }
    return null;
  }

  function find(target, event) {
    for (let el = target; el; el = el.parentElement) {
      for (const items of owners.get(el) || []) {
        const got = typeof items === "function" ? items(target, event) : items;
        if (got) return { from: el, items: got };
      }
    }
    return null;
  }
  function fromPage(target, event) { // cd.contextMenu(document, fn): asked last, after the row's own menu
    for (const items of owners.get(document) || []) {
      const got = items(target, event);
      if (got) return { from: target, items: got };
    }
    return null;
  }

  // Opens the menu for `target` at `point`; false when there is none, and the browser's own menu may come.
  function show(target, point, event, touch) {
    const own = find(target, event), near = own ? null : rowMenu(target);
    const found = own || (near ? null : fromPage(target, event));
    if (found && found.items === "none") return true;
    if (found && !(found.items instanceof cd.Element)) {
      if (found.items.then) { found.items.then((items) => { if (items) openItems(items, found.from, point); }); return true; }
      openItems(found.items, found.from, point);
      return true;
    }
    const row = found ? { menu: found.items, row: found.from } : near;
    if (!row) return false;
    const box = touch ? row.row.querySelector(".row-select") : null;
    if (box && !box.checked && window.ccTouchSelect) row.menu.addOnce({ label: cd.tr("Select"), icon: "check-square", onSelect: () => window.ccTouchSelect.toggle(box) });
    row.menu.open(point);
    return true;
  }
  function openItems(items, from, point) {
    if (items instanceof cd.Element) { items.open(point); return; }
    const o = Array.isArray(items) ? {} : items; // {entries, ...options of cd.menu}
    cd.menu(from.nodeType === 1 ? from : null, Array.isArray(items) ? items : items.entries, { ...o, point });
  }

  let held = null; // a long press under way or just done: {x, y, timer, done}
  document.addEventListener("contextmenu", (e) => {
    const target = e.target.closest ? e.target : e.target.parentElement;
    if (!target || e.defaultPrevented) return;
    if (held && (held.done || held.since)) { e.preventDefault(); return; } // the browser's own event for a press that opened it, or that may still drag
    if (e.shiftKey && e.button === 2) return; // Shift and a right click: the browser's menu
    if (target.closest(KEEPS) || (e.button === 2 && String(window.getSelection() || "").trim())) return;
    const box = target.getBoundingClientRect();
    // Shift+F10 and the menu key: at the row itself, wherever the pointer is.
    const keyboard = e.button !== 2 && !(e.pointerType === "touch") && !e.clientX && !e.clientY;
    const inside = e.clientX >= box.left - 1 && e.clientX <= box.right + 1 && e.clientY >= box.top - 1 && e.clientY <= box.bottom + 1;
    const point = keyboard || !inside ? { x: box.left + 12, y: Math.min(box.bottom, box.top + 32) } : { x: e.clientX, y: e.clientY };
    const touch = e.pointerType ? e.pointerType === "touch" : !!held;
    if (held) clearTimeout(held.timer);
    if (show(target, point, e, touch)) e.preventDefault();
  });
  // A finger held still: the same menu (iPhones send no event of their own for it). A drag that starts with a hold
  // (touch_hold.js) marks its item data-cd-hold: there the menu comes when the finger is lifted without having dragged.
  document.addEventListener("pointerdown", (e) => {
    if (held) clearTimeout(held.timer);
    held = null;
    if (e.pointerType !== "touch" || !e.isPrimary || !e.target.closest || e.target.closest(KEEPS + ", .action-menu-panel")) return;
    const press = held = { x: e.clientX, y: e.clientY, done: false, timer: 0, since: 0 };
    if (e.target.closest("[data-cd-hold]")) { press.since = Date.now(); return; }
    press.timer = setTimeout(() => {
      if (held !== press || !e.target.isConnected || String(window.getSelection() || "").trim()) return;
      if (!show(e.target, { x: press.x, y: press.y }, e, true)) return;
      press.done = true;
      if (navigator.vibrate) navigator.vibrate(10);
    }, HOLD);
  }, true);
  document.addEventListener("pointermove", (e) => {
    if (held && !held.done && (Math.abs(e.clientX - held.x) > SLOP || Math.abs(e.clientY - held.y) > SLOP)) { clearTimeout(held.timer); held = null; }
  }, true);
  const lift = () => { if (held) { clearTimeout(held.timer); if (!held.done) held = null; else setTimeout(() => { held = null; }, 350); } };
  document.addEventListener("pointerup", (e) => {
    if (held && held.since && Date.now() - held.since >= HOLD) held.done = show(e.target, { x: held.x, y: held.y }, e, true);
    lift();
  }, true);
  document.addEventListener("pointercancel", () => { if (held && !held.done) { clearTimeout(held.timer); held = null; } else lift(); }, true);
  // Lifting the finger after a long press is not a tap on the row, nor on the menu that came up under it.
  document.addEventListener("click", (e) => { if (held && held.done) { e.preventDefault(); e.stopPropagation(); held = null; } }, true);
})();
