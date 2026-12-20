// Shared floating menu for every web app: opens at an anchor or a point, same look as the action menu.
// Entries: {label, icon, checked, danger, key, dot, hidden, href, iconOnly, stay, onSelect}, or null to start a new group.
// Consecutive iconOnly entries share one row. `render(panel)` fills a panel that is not a list (a swatch grid, a checkbox list).
// Rule F15 (rules/frontend-conventions.md): every floating menu in every web app is placed by CCUI.place and registers
// with CCUI.floating, so it stays on screen beside its button and only one is ever visible.
// Feature document: curodav-notes/documentation/plan-shared-web-tools-2026-12-06.md
(function () {
  let current = null; // {panel, anchor, close}
  const open_ = new Map(); // close function -> {panel, anchor}

  // Anything floating registers its close function here; opening one closes the rest. A floating element opened from
  // inside another (a dropdown in the Filters panel, a submenu) keeps that one and its own parents open.
  // where: {panel, anchor}. Returns the function that takes it off the list again.
  function openFloating(close, where) {
    const info = where || {};
    const keep = new Set([close]);
    for (let at = info.anchor; at;) {
      const parent = [...open_].find(([fn, e]) => !keep.has(fn) && e.panel && e.panel.contains(at));
      if (!parent) break;
      keep.add(parent[0]);
      at = parent[1].anchor;
    }
    [...open_.keys()].forEach((fn) => {
      if (keep.has(fn)) return;
      open_.delete(fn);
      try { fn(); } catch (err) { console.error(err); }
    });
    open_.set(close, info);
    return () => open_.delete(close);
  }
  function closeAll() {
    [...open_.keys()].forEach((fn) => {
      open_.delete(fn);
      try { fn(); } catch (err) { console.error(err); }
    });
  }

  // Where left/top are measured from: the viewport, unless an ancestor makes itself the containing block
  // (a transform, filter or backdrop filter does that for a fixed panel; any positioned parent for an absolute one).
  function origin(panel) {
    let box = null;
    if (getComputedStyle(panel).position === "fixed") {
      for (let el = panel.parentElement; el && el !== document.documentElement && el !== document.body; el = el.parentElement) {
        const c = getComputedStyle(el);
        if (c.transform !== "none" || c.filter !== "none" || c.perspective !== "none" || (c.backdropFilter && c.backdropFilter !== "none")
            || /transform|filter|perspective/.test(c.willChange) || /paint|layout|strict|content/.test(c.contain)) { box = el; break; }
      }
    } else box = panel.offsetParent;
    if (!box) return { x: 0, y: 0 };
    const b = box.getBoundingClientRect();
    return { x: b.left + box.clientLeft - box.scrollLeft, y: b.top + box.clientTop - box.scrollTop };
  }

  // Places a shown panel next to its button (or a point) and keeps it on screen. side: "below" (default) or "above"
  // flip to the other one when it has more room; "right" or "left" (submenus) flip sideways the same way.
  // align: "start" (default), "end" or "center" along the button. A panel taller than the room scrolls inside.
  // options: {anchor, point:{x,y}, rect, side, align, gap, margin, minLeft, matchWidth, keepPosition}. Returns the side used.
  const placed = new Set();
  // The foot of the room: the window's, or the top of a bar fixed along the bottom (the phone's tab bar), so a menu never
  // hides under it.
  function floor() {
    let foot = window.innerHeight;
    document.querySelectorAll(".mobile-tabbar, [data-floating-floor]").forEach((bar) => {
      if (!bar.getClientRects().length) return;
      const top = bar.getBoundingClientRect().top;
      if (top > foot / 2 && top < foot) foot = top;
    });
    return foot;
  }
  function place(panel, options) {
    const o = options || {};
    const s = panel.style;
    if (!panel.__ccPlace) panel.__ccPlace = { maxHeight: s.maxHeight, maxWidth: s.maxWidth, overflowY: s.overflowY };
    panel.__ccPlace.options = o;
    s.maxHeight = panel.__ccPlace.maxHeight;
    s.maxWidth = panel.__ccPlace.maxWidth;
    s.overflowY = panel.__ccPlace.overflowY;
    const m = o.margin == null ? 8 : o.margin;
    const gap = o.gap == null ? (o.point ? 0 : 4) : o.gap;
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const vh = floor();
    const box = o.point ? { left: o.point.x, right: o.point.x, top: o.point.y, bottom: o.point.y }
      : o.rect || o.anchor.getBoundingClientRect();
    const r = { left: box.left, right: box.right, top: box.top, bottom: box.bottom, width: box.right - box.left };
    if (!o.keepPosition) s.position = "fixed";
    s.right = s.bottom = "auto";
    s.left = s.top = "0px";
    if (o.matchWidth) s.minWidth = r.width + "px";
    // Never wider than the screen.
    if (panel.offsetWidth > vw - 2 * m) s.maxWidth = vw - 2 * m + "px";
    const pw = panel.offsetWidth;
    let ph = panel.offsetHeight;
    const sideways = o.side === "right" || o.side === "left";
    const room = sideways
      ? { right: vw - m - r.right - gap, left: r.left - gap - m }
      : { below: vh - m - r.bottom - gap, above: r.top - gap - m };
    const need = sideways ? pw : ph;
    let side = o.side || "below";
    const other = { below: "above", above: "below", right: "left", left: "right" }[side];
    if (room[side] < need && room[other] > room[side]) side = other;
    let left, top;
    const fitHeight = (space) => {
      if (ph <= space) return;
      ph = Math.max(80, space);
      s.maxHeight = ph + "px";
      s.overflowY = "auto";
    };
    if (sideways) {
      left = side === "right" ? r.right + gap : r.left - gap - pw;
      left = Math.max(m, Math.min(left, vw - pw - m));
      fitHeight(vh - 2 * m);
      top = Math.max(m, Math.min(r.top, vh - ph - m));
    } else {
      fitHeight(room[side]);
      top = side === "below" ? r.bottom + gap : r.top - gap - ph;
      top = Math.max(m, Math.min(top, vh - ph - m));
      const align = o.align || "start";
      left = align === "end" ? r.right - pw : align === "center" ? r.left + r.width / 2 - pw / 2 : r.left;
      // A start-aligned panel that runs off the right edge lines up with the button's right edge instead, and the reverse.
      if (align === "start" && left + pw > vw - m) left = r.right - pw;
      if (align === "end" && left < m) left = r.left;
      left = Math.max(Math.max(m, o.minLeft || 0), Math.min(left, vw - pw - m));
    }
    const at = origin(panel);
    s.left = Math.round(left - at.x) + "px";
    s.top = Math.round(top - at.y) + "px";
    panel.dataset.side = side;
    const x = sideways ? (side === "right" ? "left" : "right") : { end: "right", center: "center" }[o.align] || "left";
    s.transformOrigin = sideways ? x + " top" : x + " " + (side === "below" ? "top" : "bottom");
    placed.add(panel);
    return side;
  }
  // Hands a panel back to its stylesheet: for one that the CSS places itself in some layouts (a phone drawer).
  function unplace(panel) {
    placed.delete(panel);
    ["position", "left", "top", "right", "bottom", "maxHeight", "maxWidth", "overflowY", "transformOrigin", "minWidth"].forEach((k) => { panel.style[k] = ""; });
    delete panel.__ccPlace;
    delete panel.dataset.side;
  }
  // A window that changes size (a phone turned, its keyboard shown) places every open panel again.
  function replace() {
    placed.forEach((panel) => {
      const o = panel.__ccPlace && panel.__ccPlace.options;
      if (!panel.isConnected || !panel.getClientRects().length || !o || (o.anchor && !o.anchor.isConnected)) { placed.delete(panel); return; }
      place(panel, o);
    });
  }
  window.addEventListener("resize", replace);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", replace);

  // Submenus (a row holding .ctx-sub-panel) open on the side of their parent that has room.
  function placeSub(event) {
    const sub = event.target.closest && event.target.closest(".ctx-sub");
    const panel = sub && sub.querySelector(":scope > .ctx-sub-panel");
    if (panel && panel.getClientRects().length) place(panel, { anchor: sub, side: "right", gap: 2, keepPosition: true });
  }
  document.addEventListener("mouseover", placeSub);
  document.addEventListener("focusin", placeSub);

  function svgIcon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    svg.setAttribute("class", "icon icon-sm");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  }
  const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();

  function buildItem(entry, close) {
    const checkable = entry.checked !== undefined;
    const button = document.createElement(entry.href ? "a" : "button");
    if (entry.href) button.href = entry.href;
    else button.type = "button";
    button.className = "action-menu-item" + (entry.danger ? " danger" : "");
    button.setAttribute("role", checkable ? (entry.stay ? "menuitemcheckbox" : "menuitemradio") : "menuitem");
    if (checkable) button.setAttribute("aria-checked", String(!!entry.checked));
    if (entry.hidden) button.hidden = true;
    let lead;
    if (entry.dot !== undefined) {
      lead = document.createElement("span");
      lead.className = "snd-swatch";
      if (entry.dot) lead.style.background = entry.dot;
    } else if (entry.icon) lead = svgIcon(entry.icon);
    else {
      lead = document.createElement("span");
      lead.className = "icon icon-sm";
    }
    if (entry.iconOnly) {
      button.title = entry.label;
      button.setAttribute("aria-label", entry.label);
      button.append(lead);
    } else {
      const text = document.createElement("span");
      text.textContent = entry.label;
      button.append(lead, text);
    }
    if (entry.key) {
      const hint = document.createElement("kbd");
      hint.className = "ctx-key";
      hint.textContent = entry.key;
      button.append(hint);
    }
    button.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!entry.href) e.preventDefault();
      // `stay`: a tick in a list of several choices keeps the menu open; onSelect answers whether it is now ticked.
      if (entry.stay) {
        Promise.resolve(entry.onSelect && entry.onSelect()).then((on) => { if (on !== undefined) button.setAttribute("aria-checked", String(!!on)); });
        return;
      }
      close();
      if (entry.onSelect) entry.onSelect();
    });
    return button;
  }

  // options: {anchor, point:{x,y}, rect, side, entries, render, host, find, className, align, matchWidth, ariaLabel, maxHeight, onClose}.
  // Returns {close, panel}.
  function open(options) {
    const { anchor, point, rect, entries = [], host, find, className, onClose, render, align, matchWidth, ariaLabel, maxHeight = "min(420px, calc(100vh - 16px))" } = options;
    const again = current && anchor && current.anchor === anchor;
    close();
    if (again) return { close() {}, panel: null }; // a second press on the same button closes it

    const panel = document.createElement("div");
    panel.className = "action-menu-panel is-open" + (className ? " " + className : "");
    panel.setAttribute("role", "menu");
    // A long list scrolls inside the panel instead of being clipped.
    Object.assign(panel.style, { maxHeight, overflowY: "auto", overscrollBehavior: "contain" });
    if (ariaLabel) panel.setAttribute("aria-label", ariaLabel);
    if (render) render(panel);
    else {
      const groups = [[]];
      for (const entry of entries) {
        if (entry) groups[groups.length - 1].push(entry);
        else groups.push([]);
      }
      for (const group of groups.filter((g) => g.length)) {
        const section = document.createElement("div");
        section.className = "action-menu-section";
        let row = null;
        for (const entry of group) {
          const item = buildItem(entry, closeThis);
          if (entry.iconOnly) {
            if (!row) {
              row = document.createElement("div");
              row.className = "action-menu-icon-row";
              section.append(row);
            }
            row.append(item);
          } else {
            row = null;
            section.append(item);
          }
        }
        panel.append(section);
      }
    }
    let field = null;
    if (find) {
      field = document.createElement("input");
      field.type = "text";
      field.autocomplete = "off";
      field.spellcheck = false;
      field.setAttribute("aria-label", find);
      const wrap = document.createElement("span");
      wrap.className = "search-field";
      wrap.append(svgIcon("search"), field);
      panel.classList.add("snd-menu-find");
      panel.prepend(wrap);
      const rows = () => [...panel.querySelectorAll(".action-menu-item")];
      field.addEventListener("input", () => {
        const words = fold(field.value);
        rows().forEach((row) => { row.hidden = !fold(row.textContent).includes(words); });
        // A list opened above its button shrinks toward it, not away from it.
        if (panel.dataset.side === "above") place(panel, panel.__ccPlace.options);
      });
      field.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const first = rows().find((row) => !row.hidden);
        if (first) first.click();
      });
    }
    panel.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const all = [...panel.querySelectorAll("button:not([hidden]), a[href]")];
      if (!all.length) return;
      all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
    });

    // Inside the film's full-screen element when there is one, or the menu would not show.
    const home = host || (anchor && anchor.closest && anchor.closest("#full")) || document.body;
    home.append(panel);
    place(panel, { anchor, point, rect, matchWidth, side: options.side, align: point ? "start" : align === "left" ? "start" : "end" });

    const self = { panel, anchor, close: closeThis };
    const release = openFloating(closeThis, { panel, anchor });
    current = self;
    if (anchor) anchor.setAttribute("aria-expanded", "true");
    (field || panel.querySelector("button:not([hidden]), a[href]"))?.focus({ preventScroll: true });
    function closeThis(refocus) {
      if (current !== self) return;
      current = null;
      release();
      panel.remove();
      if (anchor) anchor.setAttribute("aria-expanded", "false");
      if (refocus === true && anchor && anchor.isConnected) anchor.focus({ preventScroll: true });
      if (onClose) onClose();
    }
    return { close: closeThis, panel };
  }

  function close() { if (current) current.close(); }

  document.addEventListener("pointerdown", (e) => {
    if (current && !current.panel.contains(e.target) && !(current.anchor && current.anchor.contains(e.target))) close();
  });
  // Escape closes the menu alone: a modal or viewer under it stays open.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !current) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    current.close(true);
  }, true);
  // Tab leaves the menu: focus goes back to its button first, so Tab moves on from there.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || !current) return;
    if (current.anchor && current.panel.contains(document.activeElement)) current.anchor.focus({ preventScroll: true });
    close();
  }, true);
  // A page change (the apps route by the address after #) leaves the menu behind.
  window.addEventListener("hashchange", close);
  // A fixed panel does not follow the page, so any scroll outside it closes it.
  document.addEventListener("scroll", (e) => {
    if (current && !(e.target instanceof Node && current.panel.contains(e.target))) close();
  }, true);

  window.CCUI = Object.assign(window.CCUI || {}, {
    menu: { open, close, isOpen: () => !!current, isOpenFor: (anchor) => !!current && current.anchor === anchor },
    floating: { open: openFloating, closeAll },
    place,
    unplace,
  });
})();
