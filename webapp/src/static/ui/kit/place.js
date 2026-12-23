// The one place that puts anything floating on the screen (rules/components.md, "Floating things").
//   cd.place(panel, { anchor | point | rect, side, align })  beside its button, or above it when there is more room there
//   cd.floating.open(close, { panel, anchor })               one floating thing at a time; its parents stay open
//   cd.popover({ panel, anchor, ... })                       both, plus closing on an outside press, Esc, Tab and scrolling
// Nothing is ever put under the header, the phone's bottom bar, the notch or the on-screen keyboard (cd.area).
(function () {
  "use strict";
  const open_ = new Map(); // close function -> {panel, anchor, auto, scroll}, in the order they opened

  function run(fn, arg) { try { fn(arg); } catch (err) { console.error(err); } }

  // Opening one closes the rest, except the ones it was opened from (a dropdown inside the Filters panel, a submenu).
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
      run(fn);
    });
    info.since = performance.now();
    open_.set(close, info);
    return () => open_.delete(close);
  }
  function closeAll() {
    [...open_.keys()].forEach((fn) => { open_.delete(fn); run(fn); });
  }

  // ---- the usable area -------------------------------------------------
  let probe = null;
  function safe() { // the notch and the home bar, read from the browser's safe-area values
    if (!probe) {
      probe = document.createElement("div");
      probe.className = "cd-safe-probe";
      probe.setAttribute("aria-hidden", "true");
      document.body.append(probe);
    }
    const c = getComputedStyle(probe);
    const n = (v) => parseFloat(v) || 0;
    return { top: n(c.paddingTop), right: n(c.paddingRight), bottom: n(c.paddingBottom), left: n(c.paddingLeft) };
  }
  const HEADERS = ".page-header-region, [data-cd-ceiling]";
  const FLOORS = ".mobile-tabbar, [data-floating-floor]";
  function area(anchor) {
    const vv = window.visualViewport;
    const pad = safe();
    const wide = document.documentElement.clientWidth || window.innerWidth;
    // The keyboard makes the visual viewport shorter; a pinch zoom does too, and then the layout's own size counts.
    const shrunk = vv && vv.scale < 1.01;
    let top = Math.max(pad.top, shrunk ? vv.offsetTop : 0);
    let bottom = Math.min(window.innerHeight - pad.bottom, shrunk ? vv.offsetTop + vv.height : window.innerHeight);
    // A window or a full-screen viewer covers the page's header and its bottom bar: its menus have the whole screen.
    const inWindow = anchor && anchor.closest && anchor.closest(".modal-overlay:not(.is-docked), [data-cd-covers]");
    if (!inWindow) {
      document.querySelectorAll(HEADERS).forEach((bar) => {
        if (!bar.getClientRects().length || (anchor && bar.contains(anchor))) return;
        const b = bar.getBoundingClientRect();
        if (b.top <= top + 1 && b.bottom > top && b.bottom < bottom / 2) top = b.bottom;
      });
      document.querySelectorAll(FLOORS).forEach((bar) => {
        if (!bar.getClientRects().length || (anchor && bar.contains(anchor)) || getComputedStyle(bar).visibility === "hidden") return;
        const b = bar.getBoundingClientRect();
        if (b.top > window.innerHeight / 2 && b.top < bottom && b.bottom >= bottom - 40) bottom = b.top;
      });
    }
    return { left: pad.left, top, right: wide - pad.right, bottom };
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

  // side: "below" (default) or "above" flip to the other one when it has more room; "right" or "left" (submenus, side
  // panels) flip sideways the same way. align: "start" (default), "end" or "center" along the button. A panel taller than
  // the room scrolls inside. options: {anchor, point:{x,y}, rect, side, align, gap, margin, minLeft, matchWidth,
  // keepPosition}. Returns the side used. An open popover keeps its side (options.keep) and, above its button, its height
  // (options.hold), so nothing jumps while a list is typed in or the page scrolls.
  const placed = new Set();
  const LEAST = 140; // px: a search box and a few rows; with less than this an open panel may change its side
  function place(panel, options) {
    const o = options || {};
    const s = panel.style;
    if (!panel.cdPlace) panel.cdPlace = { maxHeight: s.maxHeight, maxWidth: s.maxWidth, overflowY: s.overflowY };
    panel.cdPlace.options = o;
    const at_ = panel.scrollTop; // measuring lets the panel grow for a moment, which would lose the place in its list
    s.maxHeight = panel.cdPlace.maxHeight;
    s.minHeight = "";
    s.maxWidth = panel.cdPlace.maxWidth;
    s.overflowY = panel.cdPlace.overflowY;
    const m = o.margin == null ? 8 : o.margin;
    const gap = o.gap == null ? (o.point ? 0 : 4) : o.gap;
    const room_ = area(o.anchor);
    const min = { x: room_.left + m, y: room_.top + m };
    const max = { x: room_.right - m, y: room_.bottom - m };
    const box = o.point ? { left: o.point.x, right: o.point.x, top: o.point.y, bottom: o.point.y }
      : o.rect || o.anchor.getBoundingClientRect();
    const r = { left: box.left, right: box.right, top: box.top, bottom: box.bottom, width: box.right - box.left };
    if (!o.keepPosition) s.position = "fixed";
    s.right = s.bottom = "auto";
    s.left = s.top = "0px";
    if (o.matchWidth) s.minWidth = Math.min(r.width, max.x - min.x) + "px";
    if (panel.offsetWidth > max.x - min.x) s.maxWidth = max.x - min.x + "px"; // never wider than the screen
    const pw = panel.offsetWidth;
    let ph = panel.offsetHeight;
    const sideways = o.side === "right" || o.side === "left";
    const room = sideways
      ? { right: max.x - r.right - gap, left: r.left - gap - min.x }
      : { below: max.y - Math.max(min.y, r.bottom + gap), above: Math.min(max.y, r.top - gap) - min.y };
    const need = sideways ? pw : ph;
    let side = o.keep || o.side || "below";
    const other = { below: "above", above: "below", right: "left", left: "right" }[side];
    if (room[side] < (o.keep ? Math.min(need, LEAST) : need) && room[other] > room[side]) side = other;
    if (o.keep) o.keep = side;
    let left, top;
    const fitHeight = (space) => {
      if (ph <= space) return;
      ph = Math.max(80, space);
      s.maxHeight = ph + "px";
      s.overflowY = "auto";
    };
    if (sideways) {
      left = side === "right" ? r.right + gap : r.left - gap - pw;
      left = Math.max(min.x, Math.min(left, max.x - pw));
      fitHeight(max.y - min.y);
      top = Math.max(min.y, Math.min(r.top, max.y - ph));
    } else {
      // At a point neither side may be tall enough: the menu then takes the whole height and slides over the point.
      const space = o.point ? max.y - min.y : room[side];
      if (o.hold && side === "above" && ph < o.hold) { ph = Math.min(o.hold, space); s.minHeight = ph + "px"; }
      fitHeight(space);
      top = side === "below" ? r.bottom + gap : r.top - gap - ph;
      top = Math.max(min.y, Math.min(top, max.y - ph));
      const align = o.align || "start";
      left = align === "end" ? r.right - pw : align === "center" ? r.left + r.width / 2 - pw / 2 : r.left;
      // A start-aligned panel that runs off the right edge lines up with the button's right edge instead, and the reverse.
      if (align === "start" && left + pw > max.x) left = r.right - pw;
      if (align === "end" && left < min.x) left = r.left;
      left = Math.max(Math.max(min.x, o.minLeft || 0), Math.min(left, max.x - pw));
    }
    if (panel.scrollTop !== at_) panel.scrollTop = at_;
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
    ["position", "left", "top", "right", "bottom", "maxHeight", "maxWidth", "overflowY", "transformOrigin", "minWidth", "minHeight"].forEach((k) => { panel.style[k] = ""; });
    delete panel.cdPlace;
    delete panel.dataset.side;
  }
  function again(panel) { if (panel.cdPlace && panel.cdPlace.options) place(panel, panel.cdPlace.options); }
  // A window that changes size (a phone turned, its keyboard shown) places every open panel again.
  function replace() {
    placed.forEach((panel) => {
      const o = panel.cdPlace && panel.cdPlace.options;
      if (!panel.isConnected || !panel.getClientRects().length || !o || (o.anchor && !o.point && !o.anchor.isConnected)) { placed.delete(panel); return; }
      place(panel, o);
    });
  }
  window.addEventListener("resize", replace);
  if (window.visualViewport) ["resize", "scroll"].forEach((what) => window.visualViewport.addEventListener(what, replace)); // the keyboard

  // Whether a panel's button can still be seen: not scrolled out of the screen, under the header or out of its own list.
  function seen(anchor) {
    if (!anchor || !anchor.isConnected || !anchor.getClientRects().length) return false;
    const a = anchor.getBoundingClientRect(), room = area(anchor);
    if (a.bottom <= room.top || a.top >= room.bottom) return false;
    for (let el = anchor.parentElement; el && el !== document.body; el = el.parentElement) {
      if (getComputedStyle(el).overflowY === "visible") continue;
      const b = el.getBoundingClientRect();
      if (a.bottom <= b.top || a.top >= b.bottom) return false;
    }
    return true;
  }

  // Submenus (a row holding .ctx-sub-panel) open on the side of their parent that has room.
  function placeSub(event) {
    const sub = event.target.closest && event.target.closest(".ctx-sub");
    const panel = sub && sub.querySelector(":scope > .ctx-sub-panel");
    if (panel && panel.getClientRects().length) place(panel, { anchor: sub, side: "right", gap: 2 });
  }
  document.addEventListener("mouseover", placeSub);
  document.addEventListener("focusin", placeSub);

  // ---- a popover: a panel that floats until something else is wanted ------
  // options: {panel, anchor, point, rect, side, align, gap, minLeft, matchWidth, host (where the panel lives while open),
  // focusTo (what Escape gives the focus back to, the anchor by default), home (put it back where it was on close), scroll ("close" by default, "follow" to stay beside its button), modal
  // (no outside press closes it), inside(target) (more places that count as inside), onClose}.
  // Opening: the panel, already placed, grows from its button's side in one short ease (a phone sheet rises from the bottom).
  // Closing: a quicker fade of a picture of it, so the panel itself is free at once. Reduced motion: a plain fade.
  const still = () => !Element.prototype.animate || matchMedia("(prefers-reduced-motion: reduce)").matches;
  function grow(panel, side) {
    if (!Element.prototype.animate) return;
    const sheet = !placed.has(panel), d = side === "above" ? 1 : -1;
    const from = still() ? "none" : sheet ? "translateY(24px)" : side === "left" || side === "right" ? `translateX(${side === "left" ? 6 : -6}px) scale(.97)` : `translateY(${4 * d}px) scale(.97)`;
    panel.animate([{ opacity: 0, transform: from }, { opacity: 1, transform: "none" }], { duration: still() ? 90 : sheet ? 200 : 140, easing: "cubic-bezier(.2, 0, 0, 1)" });
  }
  function fade(panel) {
    if (!Element.prototype.animate || !panel.isConnected || !panel.getClientRects().length) return;
    const r = panel.getBoundingClientRect(), ghost = panel.cloneNode(true);
    ghost.querySelectorAll("[name], [id], [form]").forEach((el) => { el.removeAttribute("name"); el.removeAttribute("id"); el.removeAttribute("form"); });
    ghost.removeAttribute("id");
    ghost.inert = true;
    ghost.classList.add("cd-floats", "cd-ghost");
    Object.assign(ghost.style, { position: "fixed", left: r.left + "px", top: r.top + "px", width: r.width + "px", height: r.height + "px", margin: "0", pointerEvents: "none" });
    (panel.parentNode || document.body).append(ghost);
    ghost.scrollTop = panel.scrollTop;
    ghost.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 80, easing: "ease-in" }).onfinish = () => ghost.remove();
  }
  function popover(options) {
    const { panel, anchor, onClose, home, inside } = options;
    const back = home && panel.parentNode ? { parent: panel.parentNode, next: panel.nextSibling } : null;
    const full = document.fullscreenElement;
    const host = options.host || (full && full.contains(anchor || document.body) ? full : null) || (anchor && anchor.closest && anchor.closest("[data-cd-covers]")) || document.body;
    if (panel.parentNode !== host) host.append(panel);
    panel.classList.add("is-open", "cd-floats");
    const o = { ...options };
    const side = place(panel, o);
    if (!o.point && (side === "below" || side === "above")) {
      o.keep = side;
      if (panel.querySelector("input:not([type=hidden]):not([type=radio]):not([type=checkbox])")) o.hold = panel.offsetHeight;
    }
    // A list that grows or shrinks (an answer of the server, a search) is placed again at its new height.
    const sized = window.ResizeObserver ? new ResizeObserver(() => { if (!shut && panel.offsetHeight !== was) { again(panel); was = panel.offsetHeight; } }) : null;
    let was = panel.offsetHeight;
    if (sized) sized.observe(panel);
    grow(panel, side);
    const button = options.point ? null : anchor; // a menu opened at a point only belongs to its row, it is not the row's button
    if (button) button.setAttribute("aria-expanded", "true");
    let shut = false;
    function close(refocus) {
      if (shut) return;
      shut = true;
      if (sized) sized.disconnect();
      release();
      placed.delete(panel);
      fade(panel);
      panel.classList.remove("is-open", "cd-floats");
      if (button) button.setAttribute("aria-expanded", "false");
      if (back && back.parent) back.parent.insertBefore(panel, back.next && back.next.parentNode === back.parent ? back.next : null);
      else if (!options.stay) panel.remove();
      const to = options.focusTo || anchor;
      if (refocus === true && to && to.isConnected && to.focus) to.focus({ preventScroll: true });
      if (onClose) onClose();
    }
    const release = openFloating(close, { panel, anchor, auto: true, pointed: !button, inside, scroll: options.scroll || "close" });
    return { panel, anchor, close, place: () => again(panel), isOpen: () => !shut };
  }
  const autos = () => [...open_].filter(([, e]) => e.auto);
  // The open ones that hold `target`, or whose button does, or that something holding it was opened from.
  function holding(target) {
    const kept = new Set();
    const add = (node) => {
      for (const [fn, e] of open_) {
        if (kept.has(fn)) continue;
        if ((e.panel && e.panel.contains(node)) || (!e.pointed && e.anchor && e.anchor.contains && e.anchor.contains(node)) || (e.inside && e.inside(node))) {
          kept.add(fn);
          if (e.anchor && e.anchor.nodeType) add(e.anchor);
        }
      }
    };
    add(target);
    return kept;
  }
  document.addEventListener("pointerdown", (e) => {
    if (!open_.size) return;
    const kept = holding(e.target);
    autos().reverse().forEach(([fn]) => { if (!kept.has(fn)) { open_.delete(fn); run(fn); } });
  }, true);
  // Escape closes the innermost floating thing alone: the window or viewer under it stays open.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || (cd.confirm && cd.confirm.isOpen())) return;
    const top = autos().pop();
    if (!top) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    open_.delete(top[0]);
    run(top[0], true);
  }, true);
  // A fixed panel does not follow the page: a scroll outside it closes it, or moves it along when it asked for that.
  document.addEventListener("scroll", (e) => {
    if (!open_.size) return;
    autos().reverse().forEach(([fn, info]) => {
      const early = performance.now() - info.since < 150;
      if (early && info.scroll !== "follow") return; // the tail of a scroll that was already under way when it opened
      const at = e.target;
      if (at instanceof Element && (info.panel.contains(at) || [...open_].some(([, o]) => o !== info && o.panel && o.panel.contains(at) && o.anchor && info.panel.contains(o.anchor)))) return;
      if (info.anchor && at instanceof Element && !at.contains(info.anchor)) return; // another part of the page scrolled
      // A field that takes the focus on a phone scrolls the page itself while the keyboard comes up: that never closes it.
      if (info.scroll === "follow" && (seen(info.anchor) || performance.now() - info.since < 600)) again(info.panel);
      else if (info.scroll !== "stay") { open_.delete(fn); run(fn); }
    });
  }, true);
  window.addEventListener("hashchange", () => autos().forEach(([fn]) => { open_.delete(fn); run(fn); }));

  Object.assign(cd, { place, unplace, area, popover, floating: { open: openFloating, closeAll, isOpen: () => open_.size > 0, anyIn: (node) => holding(node).size > 0 } });
})();
