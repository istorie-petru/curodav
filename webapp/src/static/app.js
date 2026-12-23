// The parts of the hub that every page may need: the theme control in Settings, the phone's tab bar, the Home grid with its
// widgets, the right click on an event or a task, and [data-copy] buttons. Windows, menus, dropdowns and toasts are the kit
// (static/ui/kit/, rules/components.md).

(function () {
  const mql = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const themeControl = document.querySelector(".theme-select");

  function osPrefersDark() {
    return !!(mql && mql.matches);
  }

  function storedChoice() {
    // "system" | "light" | "dark": the account's choice, written on <html> by the server (static/ui/theme.js applies it).
    const mode = document.documentElement.getAttribute("data-mode");
    return mode === "dark" || mode === "light" ? mode : "system";
  }

  function effectiveTheme(choice) {
    return choice === "system" ? (osPrefersDark() ? "dark" : "light") : choice;
  }

  function render() {
    const choice = storedChoice();
    if (window.CCThemeLoader) window.CCThemeLoader.apply();
    if (themeControl && themeControl.value !== choice) themeControl.value = choice;
  }

  render();

  function setChoice(choice) {
    if (window.CCThemeLoader) window.CCThemeLoader.setMode(choice);
    render();
  }

  // The open panel lives at the end of the page, so the control is known by its name and not by where it is.
  document.addEventListener("change", (e) => {
    if (e.target.matches && e.target.matches('input[name="mode"]')) {
      setChoice(e.target.value);
    }
  });
  if (mql && mql.addEventListener) {
    mql.addEventListener("change", () => {
      if (storedChoice() === "system") render();
    });
  }

  window.CCTheme = { apply: (t) => setChoice(t), current: () => effectiveTheme(storedChoice()), choice: storedChoice };
})();

// Tabbar now scrolls horizontally on narrow viewports (style.css) -- if
// the active tab (e.g. Contacts, last in the list) starts scrolled out of
// view, the user would land on a page with no visible indication of
// where they are. `block` stays "nearest" (vertical no-op, .tabbar
// doesn't scroll vertically) and `inline: "center"` centers the active
// tab horizontally instead of just nudging it to the edge.
document.addEventListener("DOMContentLoaded", () => {
  if (!window.matchMedia("(max-width: 720px)").matches) return; // the desktop rail never scrolls sideways: no layout to force
  const activeTab = document.querySelector(".tabbar .tab-btn.active");
  if (activeTab) activeTab.scrollIntoView({ block: "nearest", inline: "center" });
});

(function () {
  const grid = document.getElementById("dashboard-grid");
  if (!grid) return;

  const MOBILE_BREAKPOINT = 720; // matches every other collapsing layout in this app
  const MEDIUM_BREAKPOINT = 1000;
  const GAP = 16; // var(--space-4) -- see style.css's design tokens

  function effectiveSpan(card, maxCols) {
    const raw = Math.max(1, parseInt(card.dataset.span, 10) || maxCols);
    if (raw === 3 && window.innerWidth > MOBILE_BREAKPOINT && window.innerWidth <= MEDIUM_BREAKPOINT) {
      return Math.min(maxCols, 6);
    }
    return Math.min(maxCols, raw);
  }

  function cardIsVisible(card) {
    // data-delete-undo (app.js's generic delete handler, used on every
    // widget delete form) hides a row by setting display:none directly,
    // no page reload -- an already-hidden card shouldn't still claim
    // column space it no longer occupies on screen.
    return card.style.display !== "none";
  }

  // Strict row wrapping (shared by the dry-run and the real pass below) --
  // walks cards in DOM order, starting a new row whenever the next card's
  // span would overflow the current row's remaining columns out of
  // `cols` (same wrapping a normal CSS grid/flex-wrap would do). Pure
  // index math, no pixel sizes or DOM involved, so it's cheap to run
  // twice: once just to find out how many of the `cols` virtual columns
  // this particular set of cards actually ends up touching (see
  // effectiveCols below), and again for real once that number is known.
  function packRows(cards, cols, spanOf) {
    const rows = [];
    let row = [];
    let rowWidth = 0;
    cards.forEach((card) => {
      const span = spanOf(card, cols);
      if (row.length && rowWidth + span > cols) {
        rows.push(row);
        row = [];
        rowWidth = 0;
      }
      row.push({ card, span });
      rowWidth += span;
    });
    if (row.length) rows.push(row);
    return rows;
  }

  function layout() {
    const cards = Array.from(grid.children).filter((el) => el.classList.contains("widget-card") && cardIsVisible(el));
    if (!cards.length) {
      grid.style.height = "";
      return;
    }
    const containerWidth = grid.clientWidth;
    const maxCols = window.innerWidth <= MOBILE_BREAKPOINT ? 1 : 12;
    const dryRows = packRows(cards, maxCols, effectiveSpan);
    let cols = 1;
    dryRows.forEach((row) => {
      cols = Math.max(cols, row.reduce((sum, entry) => sum + entry.span, 0));
    });
    const colWidth = (containerWidth - GAP * (cols - 1)) / cols;

    // Re-pack against the real `cols` (not `maxCols`) -- effectiveSpan
    // clamps to whichever column count it's given, so a span could clamp
    // differently here than it did in the dry run above.
    const rows = packRows(cards, cols, effectiveSpan);

    const colBottom = new Array(cols).fill(0);
    rows.forEach((row) => {
      let colStart = 0;
      const entries = row.map(({ card, span }) => {
        const width = span * colWidth + (span - 1) * GAP;
        card.style.width = `${width}px`;
        card.style.height = "";
        const entry = { card, span, width, colStart };
        colStart += span;
        return entry;
      });
      entries.forEach((entry) => {
        entry.height = entry.card.offsetHeight;
      });
      entries.forEach((entry) => {
        const spanned = colBottom.slice(entry.colStart, entry.colStart + entry.span);
        const top = Math.max(0, ...spanned);
        entry.card.style.left = `${entry.colStart * (colWidth + GAP)}px`;
        entry.card.style.top = `${top}px`;
        const bottom = top + entry.height + GAP;
        for (let c = entry.colStart; c < entry.colStart + entry.span; c += 1) colBottom[c] = bottom;
      });
    });

    // Every column's bottom carries one trailing GAP past its last card --
    // strip it back off so the grid doesn't reserve an extra gap.
    grid.style.height = `${Math.max(0, Math.max(...colBottom) - GAP)}px`;
  }

  let rafId = null;
  function scheduleLayout() {
    if (rafId) return;
    rafId = requestAnimationFrame(() => {
      rafId = null;
      layout();
    });
  }

  new MutationObserver(scheduleLayout).observe(grid, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["style", "class", "data-span"],
  });

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(layout, 150);
  });

  layout();
})();

// Dashboard widget drag-to-reorder (dashboard.html, edit mode only) --
// replaces the old move-up/move-down buttons, which cost one full page
// reload per single-step move. Pointer Events (mouse + touch in one
// listener), same optimistic-drag-then-background-POST shape as Kanban's
// drag-and-drop (tasks_board.js) -- the widget grid is 2D (spans of 1-6
// out of 6 columns, more than one widget per row), so instead of Kanban's
// simpler "which column" hit-test, this finds whichever widget card is
// actually under the pointer and inserts before/after it depending on
// which half of that card's box the pointer is in.
(function () {
  const grid = document.getElementById("dashboard-grid");
  if (!grid || !grid.classList.contains("is-editing")) return;

  const DRAG_THRESHOLD = 6;
  const EDGE_ZONE = 0.2;
  let dragCard = null;
  let dragOrigin = null;
  let dragPointerId = null;
  let startX = 0;
  let startY = 0;
  let dragging = false;
  let stackTargetEl = null;

  function cardAtPoint(x, y) {
    dragCard.style.visibility = "hidden";
    const el = document.elementFromPoint(x, y);
    dragCard.style.visibility = "";
    return el ? el.closest(".widget-card") : null;
  }

  function setStackTarget(el) {
    if (stackTargetEl === el) return;
    if (stackTargetEl) stackTargetEl.classList.remove("is-stack-target");
    stackTargetEl = el;
    if (stackTargetEl) stackTargetEl.classList.add("is-stack-target");
  }

  function reorderPreview(x, y) {
    const target = cardAtPoint(x, y);
    if (!target || target === dragCard) {
      setStackTarget(null);
      return;
    }
    const r = target.getBoundingClientRect();
    // The grid has more than one card per row (widths vary: third/half/
    // two_thirds/full), so this can't just compare y against the
    // target's vertical midpoint -- that only ever answers "above or
    // below", which is why dragging rightward within the same row used
    // to silently do nothing (the target "below" test was never true
    // for a card beside you) while dragging leftward happened to work
    // (you were dropping into the row above). If the pointer is within
    // the target's own row band, decide left/right off its horizontal
    // position instead; only fall back to above/below once the pointer
    // has actually left that row.
    const sameRow = y >= r.top && y <= r.bottom;
    const frac = sameRow ? (x - r.left) / r.width : (y - r.top) / r.height;

    // A drop-onto-stack target can't itself be the card currently being
    // dragged, and dragging a stack container itself is reorder-only
    // (stacks can't be stacked -- see stack_widget's own 400 for that,
    // matched here so the highlight never promises something the drop
    // would then reject).
    const canStackOnto = !dragCard.classList.contains("widget-stack");
    if (canStackOnto && frac > EDGE_ZONE && frac < 1 - EDGE_ZONE) {
      setStackTarget(target);
      return;
    }
    setStackTarget(null);
    const before = frac < 0.5;
    target.parentElement.insertBefore(dragCard, before ? target : target.nextSibling);
  }

  // Takes the dropped card element itself, not just its uid -- endDrag
  // below nulls out the `dragCard` closure variable *before* calling
  // this (so a stray pointer event arriving during the await can't
  // still see a stale in-progress drag), which used to mean this
  // function's own `dragCard.previousElementSibling` read `null`'s
  // sibling and threw on every single drop, silently, inside the
  // pointerup handler -- the reorder never actually reached the server,
  // no error surfaced anywhere, it just looked like dragging did
  // nothing. Passing the already-captured element sidesteps that
  // entirely.
  async function persistOrder(card, origin) {
    const afterEl = card.previousElementSibling;
    const afterUid = afterEl && afterEl.classList.contains("widget-card") ? afterEl.dataset.uid : "";
    try {
      const resp = await fetch(`/dashboard/widgets/${card.dataset.uid}/reorder`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: `after_uid=${encodeURIComponent(afterUid)}`,
      });
      if (!resp.ok) throw new Error("reorder failed");
    } catch (err) {
      cd.toast({ message: "Could not save the new order", variant: "error" });
      if (origin && origin.parent) origin.parent.insertBefore(card, origin.next && origin.next.parentElement === origin.parent ? origin.next : null);
    }
  }

  async function persistStack(uid, targetUid) {
    // Unlike reorder/resize, stacking changes the actual card structure
    // (a brand-new stack container wrapping two nested widgets, or an
    // existing one gaining a member) -- rebuilding that in JS would mean
    // duplicating the whole widget_inner macro's HTML client-side. A
    // reload is the honest option here rather than a half-right DOM
    // patch that doesn't actually look like what the Filters panel/
    // resize handle/delete button expect the page to look like next.
    try {
      const resp = await fetch(`/dashboard/widgets/${uid}/stack-onto`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: `target_uid=${encodeURIComponent(targetUid)}`,
      });
      if (!resp.ok) throw new Error("stack failed");
      window.location.reload();
    } catch (err) {
      cd.toast({ message: "Could not stack that widget. Try again.", variant: "error", duration: 2200 });
    }
  }

  function endDrag(e) {
    if (!dragCard || e.pointerId !== dragPointerId) return;
    const card = dragCard;
    const wasDragging = dragging;
    const targetEl = stackTargetEl;
    card.classList.remove("is-dragging");
    setStackTarget(null);
    dragCard = null;
    dragging = false;
    dragPointerId = null;
    if (!wasDragging) return;
    if (targetEl) {
      persistStack(card.dataset.uid, targetEl.dataset.uid);
    } else {
      persistOrder(card, dragOrigin);
    }
  }

  grid.querySelectorAll(".widget-drag-handle").forEach((handle) => {
    handle.addEventListener("pointerdown", (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      dragCard = handle.closest(".widget-card");
      if (!dragCard) return;
      dragOrigin = { parent: dragCard.parentElement, next: dragCard.nextElementSibling };
      dragPointerId = e.pointerId;
      startX = e.clientX;
      startY = e.clientY;
      dragging = false;
      // Capture on the grid itself, not the handle. reorderPreview()
      // relocates dragCard (and the handle inside it) elsewhere in the
      // DOM every time the pointer crosses into another card -- browsers
      // treat that detach+reattach as the captured element having left
      // the document and silently drop capture, which fired
      // "lostpointercapture" mid-drag and made the card deselect itself
      // the instant you moved it. The grid element is never itself
      // moved, so capturing there survives every reorder.
      grid.setPointerCapture(e.pointerId);
    });
  });

  grid.addEventListener("pointermove", (e) => {
    if (!dragCard || e.pointerId !== dragPointerId) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (!dragging) {
      if (Math.abs(dx) < DRAG_THRESHOLD && Math.abs(dy) < DRAG_THRESHOLD) return;
      dragging = true;
      dragCard.classList.add("is-dragging");
    }
    reorderPreview(e.clientX, e.clientY);
  });

  grid.addEventListener("pointerup", endDrag);
  grid.addEventListener("pointercancel", endDrag);
  // Belt-and-suspenders: if capture is ever lost for a reason other than
  // pointerup/pointercancel, this still guarantees the card doesn't get
  // stuck at 50% opacity forever. endDrag() is idempotent (guarded on
  // dragCard being non-null), so this can't double-fire persistOrder
  // alongside a normal pointerup.
  grid.addEventListener("lostpointercapture", endDrag);
})();


(function () {
  const stacks = document.querySelectorAll(".dashboard-grid.is-editing .widget-stack");
  if (!stacks.length) return;

  const DRAG_THRESHOLD = 6;

  stacks.forEach((stack) => {
    let dragItem = null;
    let dragOrigin = null;
    let dragPointerId = null;
    let startX = 0;
    let startY = 0;
    let dragging = false;

    function itemAtPoint(y) {
      dragItem.style.visibility = "hidden";
      const el = document.elementFromPoint(stack.getBoundingClientRect().left + 1, y);
      dragItem.style.visibility = "";
      return el ? el.closest(".widget-stack-item") : null;
    }

    function reorderPreview(y) {
      const target = itemAtPoint(y);
      if (!target || target === dragItem || !stack.contains(target)) return;
      const r = target.getBoundingClientRect();
      const before = y < r.top + r.height / 2;
      target.parentElement.insertBefore(dragItem, before ? target : target.nextSibling);
    }

    // Takes the dropped item element itself, not just its uid -- same
    // bug as the top-level grid drag had (see its own persistOrder's
    // comment): endDrag nulls the `dragItem` closure variable *before*
    // calling this, so reading `dragItem.previousElementSibling` in here
    // was reading null's sibling and throwing on every single drop,
    // silently, inside the pointerup handler -- the reorder never
    // actually reached the server. Passing the already-captured element
    // sidesteps that.
    async function persistOrder(item, origin) {
      const afterEl = item.previousElementSibling;
      const afterUid = afterEl && afterEl.classList.contains("widget-stack-item") ? afterEl.dataset.uid : "";
      try {
        const resp = await fetch(`/dashboard/widgets/${item.dataset.uid}/reorder`, {
          method: "POST",
          headers: { "Content-Type": "application/x-www-form-urlencoded" },
          body: `after_uid=${encodeURIComponent(afterUid)}`,
        });
        if (!resp.ok) throw new Error("reorder failed");
      } catch (err) {
        cd.toast({ message: "Could not save the new order", variant: "error" });
        if (origin && origin.parent) origin.parent.insertBefore(item, origin.next && origin.next.parentElement === origin.parent ? origin.next : null);
      }
    }

    function endDrag(e) {
      if (!dragItem || e.pointerId !== dragPointerId) return;
      const item = dragItem;
      const wasDragging = dragging;
      item.classList.remove("is-dragging");
      dragItem = null;
      dragging = false;
      dragPointerId = null;
      if (wasDragging) persistOrder(item, dragOrigin);
    }

    stack.querySelectorAll(".widget-stack-drag-handle").forEach((handle) => {
      handle.addEventListener("pointerdown", (e) => {
        if (e.button !== undefined && e.button !== 0) return;
        dragItem = handle.closest(".widget-stack-item");
        if (!dragItem) return;
        dragOrigin = { parent: dragItem.parentElement, next: dragItem.nextElementSibling };
        dragPointerId = e.pointerId;
        startX = e.clientX;
        startY = e.clientY;
        dragging = false;
        // Same lesson as the top-level grid drag above: capture on
        // `stack` (never itself relocated) rather than the handle
        // (relocated by reorderPreview's insertBefore on every crossing),
        // so capture survives every reorder instead of silently
        // releasing mid-drag.
        stack.setPointerCapture(e.pointerId);
      });
    });

    stack.addEventListener("pointermove", (e) => {
      if (!dragItem || e.pointerId !== dragPointerId) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      if (!dragging) {
        if (Math.abs(dx) < DRAG_THRESHOLD && Math.abs(dy) < DRAG_THRESHOLD) return;
        dragging = true;
        dragItem.classList.add("is-dragging");
      }
      reorderPreview(e.clientY);
    });

    stack.addEventListener("pointerup", endDrag);
    stack.addEventListener("pointercancel", endDrag);
    stack.addEventListener("lostpointercapture", endDrag);
  });
})();

// An event or a task that has no ⋯ of its own (the calendar's events, Home's rows) shows its window's ⋯ menu on a right click,
// with Open first. Its forms are sent in the background; the page then refreshes the part that changed, or reloads.
(function () {
  const ITEM = 'a[data-modal][href^="/events/"], a[data-modal][href^="/tasks/"]';
  cd.contextMenu(document, (target) => {
    const row = target.closest("[data-cd-row]");
    const link = target.closest(ITEM) || (row && row.querySelector(ITEM));
    if (!link || !link.closest("main") || link.closest(".modal-overlay, .header-bar, header, cd-menu")) return null;
    const url = link.getAttribute("href");
    return (window.ccPrefetch ? window.ccPrefetch.text(url) : fetch(url).then((resp) => resp.text())).then((html) => menuOf(html, url), () => null);
  });
  function menuOf(html, url) {
    const source = cd.parse(html).querySelector('#modal-target > cd-menu[slot="more"]');
    const menu = cd("menu", { hidden: true, label: window.t("More actions") }, cd.h("a", { href: url, "data-modal": "", icon: "external-link" }, window.t("Open")), cd.h("hr"));
    if (source) {
      const items = document.importNode(source, true);
      items.querySelectorAll('button:not([type="submit"])').forEach((b) => { if (!b.closest("form")) b.remove(); }); // only the window's own script knows these
      menu.append(...items.childNodes);
    }
    menu.addEventListener("cd-close", () => setTimeout(() => menu.remove(), 0));
    document.body.append(menu);
    menu.make();
    menu.panel.addEventListener("submit", (e) => {
      const form = e.target;
      if (form.hasAttribute("data-modal-follow") || form.hasAttribute("data-confirm-sheet")) return; // the page's own handlers
      e.preventDefault();
      e.stopPropagation();
      fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) })
        .then((resp) => {
          if (!resp.ok) throw new Error("not ok");
          const type = form.getAttribute("data-cc-change");
          const action = /\/delete/.test(form.action) ? "delete" : "edit";
          if (!(type && window.ccApi && window.ccApi.dispatchChange({ type, action }))) window.location.reload();
        })
        .catch(() => cd.toast(window.t("Not saved. Try again."), { variant: "error" }));
    }, true);
    return menu;
  }
})();

// A button with data-copy puts its value on the clipboard. The fallback covers a plain-HTTP address, where the
// clipboard API is not available.
document.addEventListener("click", (e) => {
  const btn = e.target.closest && e.target.closest("[data-copy]");
  if (!btn) return;
  const text = btn.getAttribute("data-copy") || "";
  const done = () => cd.toast({ message: "Copied" });
  const fallback = () => {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    if (ok) done();
    else cd.toast({ message: "Could not copy; select the text and copy it by hand.", variant: "error" });
  };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback);
  else fallback();
});
