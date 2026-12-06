// Shared floating menu for every web app: opens at an anchor or a point, same look as the action menu.
// Entries: {label, icon, checked, danger, key, dot, hidden, href, iconOnly, onSelect}, or null to start a new group.
// Consecutive iconOnly entries share one row. `render(panel)` fills a panel that is not a list (a swatch grid, a checkbox list).
// Only one floating menu is open at a time (the action menu and this one close each other).
// Feature document: curodav-notes/documentation/plan-shared-web-tools-2026-12-06.md
(function () {
  let current = null; // {panel, anchor, close}
  const closers = new Set();

  // Anything floating registers its close function here; opening one closes the rest.
  function openFloating(close) {
    closers.forEach((fn) => { if (fn !== close) fn(); });
    closers.add(close);
    return () => closers.delete(close);
  }
  function closeAll() { [...closers].forEach((fn) => fn()); }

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
    button.setAttribute("role", checkable ? "menuitemradio" : "menuitem");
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
      close();
      if (entry.onSelect) entry.onSelect();
    });
    return button;
  }

  // options: {anchor, point:{x,y}, entries, render, host, find, className, align, matchWidth, ariaLabel, maxHeight, onClose}. Returns {close, panel}.
  function open(options) {
    const { anchor, point, entries = [], host, find, className, onClose, render, align, matchWidth, ariaLabel, maxHeight = "min(420px, calc(100vh - 16px))" } = options;
    const again = current && anchor && current.anchor === anchor;
    close();
    if (again) return { close() {}, panel: null }; // a second press on the same button closes it
    if (window.CCActionMenu) window.CCActionMenu.close();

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
    const at = point ? null : anchor.getBoundingClientRect();
    if (matchWidth && at) panel.style.minWidth = at.width + "px";
    const startLeft = point ? point.x : align === "left" ? at.left : at.right - panel.offsetWidth;
    panel.style.left = Math.max(8, Math.min(startLeft, window.innerWidth - panel.offsetWidth - 8)) + "px";
    panel.style.top = Math.max(8, Math.min(point ? point.y : at.bottom + 4, window.innerHeight - panel.offsetHeight - 8)) + "px";
    if (point) panel.style.transformOrigin = "top left";
    // With no room below it opens above its button; a list that shrinks while searched then stays against it.
    if (at && at.bottom + 4 + panel.offsetHeight > window.innerHeight - 8 && at.top > panel.offsetHeight) {
      panel.style.top = "auto";
      panel.style.bottom = window.innerHeight - at.top + 4 + "px";
    }

    const self = { panel, anchor, close: closeThis };
    const release = openFloating(closeThis);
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
  });
})();
