// Menus. One drawing and one behaviour for every list of actions: a ⋯ menu, a dropdown a script makes, a right click.
//   cd.menu(button, [{ label, icon, onSelect }, null, { label, danger: true, onSelect }], options)
//     entries: {label, icon, checked, danger, key, dot, hidden, disabled, href, iconOnly, stay, items (a submenu), onSelect};
//     null starts a new group; iconOnly entries in a row share one line; `stay` keeps the menu open (ticks).
//     options: {point, rect, side, align ("end" by default), find (a search box with this name), render(panel), className,
//     label, matchWidth, maxHeight, host, onClose}. A second call for the same open button closes it.
//   <cd-menu label="More actions"> <a href icon="edit">Edit</a> <hr> <form method="post" action><button icon="trash" danger>Delete</button></form> </cd-menu>
//     the same menu written by a template: its children are the items, the ⋯ button and the panel are made here.
//     A child with slot="trigger" replaces the ⋯ button. <div submenu="View" icon="grid">items</div> is a submenu, key="Ctrl+X" names an
//     item's key, and a group whose items are all hidden goes away. With `hidden` it has no button: cd.contextMenu opens it.
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const fold = (s) => (s || "").normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();
  let current = null;

  const itemsOf = (panel) => [...panel.querySelectorAll(".action-menu-item, button, a[href]")]
    .filter((el, i, all) => all.indexOf(el) === i && !el.hidden && !el.disabled && el.getClientRects().length);

  // Up, Down, Home and End walk the items; Right opens a submenu and Left leaves it.
  function keys(e, panel) {
    const at = document.activeElement;
    const typing = at && at.matches("input, textarea");
    const all = itemsOf(panel).filter((el) => !el.closest(".ctx-sub-panel") || el.closest(".ctx-sub-panel").contains(at));
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      if (all.length) all[(all.indexOf(at) + step + all.length) % all.length].focus();
    } else if ((e.key === "Home" || e.key === "End") && !typing) {
      e.preventDefault();
      if (all.length) all[e.key === "Home" ? 0 : all.length - 1].focus();
    } else if (e.key === "ArrowRight" && at && at.parentElement && at.parentElement.matches(".ctx-sub")) {
      const first = at.parentElement.querySelector(".ctx-sub-panel .action-menu-item");
      if (first) { e.preventDefault(); first.focus(); }
    } else if (e.key === "ArrowLeft" && at && at.closest(".ctx-sub-panel")) {
      e.preventDefault();
      at.closest(".ctx-sub").querySelector(".action-menu-item").focus();
    }
  }

  function buildItem(entry, close) {
    const checkable = entry.checked !== undefined;
    let lead;
    if (entry.dot !== undefined) {
      lead = h("span", { class: "snd-swatch" });
      if (entry.dot) lead.style.background = entry.dot;
    } else if (entry.icon && entry.icon.nodeType) lead = entry.icon;
    else lead = entry.icon ? icon(entry.icon) : h("span", { class: "icon icon-sm" });
    const button = h(entry.href ? "a" : "button", {
      class: "action-menu-item" + (entry.danger ? " danger" : ""),
      role: checkable ? (entry.stay ? "menuitemcheckbox" : "menuitemradio") : "menuitem",
      href: entry.href, type: entry.href ? null : "button", disabled: !!entry.disabled, hidden: !!entry.hidden,
      "aria-checked": checkable ? String(!!entry.checked) : null, target: entry.target, download: entry.download,
      title: entry.iconOnly ? entry.label : entry.title, "aria-label": entry.iconOnly ? entry.label : null,
      ...(entry.attrs || {}),
    }, lead, entry.iconOnly ? null : h("span", {}, entry.label), entry.note ? h("span", { class: "ms-option-sub" }, entry.note) : null,
      entry.key ? h("kbd", { class: "ctx-key" }, entry.key) : null);
    if (entry.items) {
      button.setAttribute("aria-haspopup", "true");
      button.append(icon("chevron-right"));
      const sub = h("div", { class: "action-menu-panel ctx-sub-panel", role: "menu", "aria-label": entry.label });
      fillGroups(sub, entry.items, close);
      button.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); const first = sub.querySelector(".action-menu-item"); if (first) first.focus(); });
      return h("div", { class: "ctx-sub" }, button, sub);
    }
    button.addEventListener("click", (e) => {
      if (!entry.href) { e.preventDefault(); e.stopPropagation(); } // a link goes on: the page opens a data-modal one as a window
      // `stay`: a tick in a list of several choices keeps the menu open; onSelect answers whether it is now ticked.
      if (entry.stay) {
        Promise.resolve(entry.onSelect && entry.onSelect(e)).then((on) => { if (on !== undefined) button.setAttribute("aria-checked", String(!!on)); });
        return;
      }
      close();
      if (entry.onSelect) entry.onSelect(e);
    });
    return button;
  }
  function fillGroups(panel, entries, close) {
    const groups = [[]];
    for (const entry of entries) { if (entry) groups[groups.length - 1].push(entry); else groups.push([]); }
    for (const group of groups.filter((g) => g.length)) {
      const section = h("div", { class: "action-menu-section" });
      let row = null;
      for (const entry of group) {
        const item = buildItem(entry, close);
        if (entry.iconOnly) {
          if (!row) section.append(row = h("div", { class: "action-menu-icon-row" }));
          row.append(item);
        } else { row = null; section.append(item); }
      }
      panel.append(section);
    }
  }

  cd.menu = function menu(anchor, entries, options) {
    const o = options || {};
    if (current && anchor && current.anchor === anchor && !o.point) { current.close(); return { close() {}, panel: null }; }
    if (current) current.close();
    const list = (typeof entries === "function" ? entries() : entries) || [];
    if (!o.render && !list.some(Boolean)) return { close() {}, panel: null };
    const panel = h("div", { class: "action-menu-panel" + (o.className ? " " + o.className : ""), role: "menu", "aria-label": o.label || (anchor && anchor.getAttribute && anchor.getAttribute("aria-label")) || null });
    // A long list scrolls inside the panel instead of being clipped.
    Object.assign(panel.style, { maxHeight: o.maxHeight || "min(420px, calc(100vh - 16px))", overflowY: list.some((e) => e && e.items) ? "visible" : "auto", overscrollBehavior: "contain" });
    const shut = () => self.close();
    if (o.render) o.render(panel, shut); else fillGroups(panel, list, shut);
    let field = null;
    if (o.find) {
      field = h("input", { type: "text", autocomplete: "off", spellcheck: "false", "aria-label": o.find });
      panel.classList.add("has-find");
      panel.prepend(h("div", { class: "cd-panel-head" }, h("span", { class: "search-field" }, icon("search"), field)));
      const rows = () => [...panel.querySelectorAll(".action-menu-item")];
      field.addEventListener("input", () => {
        const words = fold(field.value);
        rows().forEach((row) => { row.hidden = !fold(row.textContent).includes(words); });
        panel.scrollTop = 0;
        self.place();
      });
      field.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const first = rows().find((row) => !row.hidden);
        if (first) first.click();
      });
    }
    panel.addEventListener("keydown", (e) => keys(e, panel));
    const self = cd.popover({
      panel, anchor, scroll: o.find ? "follow" : "close", point: o.point, rect: o.rect, side: o.side, matchWidth: o.matchWidth, host: o.host, minLeft: o.minLeft,
      align: o.point ? "start" : o.align === "left" ? "start" : o.align || "end",
      onClose: () => { if (current === self) current = null; if (o.onClose) o.onClose(); },
    });
    current = self;
    const first = field || panel.querySelector("button:not([hidden]), a[href], input");
    if (first) first.focus({ preventScroll: true });
    return self;
  };
  cd.menu.close = () => { if (current) current.close(); };
  cd.menu.isOpen = () => !!current;
  cd.menu.isOpenFor = (anchor) => !!current && current.anchor === anchor;

  // Tab leaves a menu: focus goes back to its button first, so Tab moves on from there.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || !current) return;
    if (current.anchor && current.panel.contains(document.activeElement)) current.anchor.focus({ preventScroll: true });
    current.close();
  }, true);

  // ---- <cd-menu> -------------------------------------------------------
  // Attributes: label, icon ("more"), trigger-class, compact. A row that holds one gives a right click the same menu (context.js).
  class CdMenu extends cd.Element {
    build() {
      const label = this.getAttribute("label") || cd.tr("More actions");
      this.classList.add("action-menu");
      this.setAttribute("aria-label", label);
      const kids = [...this.childNodes];
      const own = kids.find((k) => k.nodeType === 1 && k.getAttribute("slot") === "trigger");
      const trigger = own || h("button", { type: "button", class: this.getAttribute("trigger-class") || "icon-btn", "aria-label": label, title: this.flag("titled") ? label : null },
        icon(this.getAttribute("icon") || "more"), this.getAttribute("text") ? h("span", {}, this.getAttribute("text")) : null);
      trigger.removeAttribute("slot");
      trigger.classList.add("action-menu-trigger");
      trigger.setAttribute("aria-haspopup", "true");
      trigger.setAttribute("aria-expanded", "false");
      const panel = h("div", { class: ("action-menu-panel " + (this.getAttribute("panel-class") || "")).trim(), role: "menu" });
      fill(panel, kids.filter((k) => k !== own));
      this.replaceChildren(trigger, panel);
    }
    wire() {
      this.trigger = this.querySelector(":scope > .action-menu-trigger");
      this.panel = this.querySelector(":scope > .action-menu-panel");
      if (!this.trigger || !this.panel) return;
      this.trigger.addEventListener("click", (e) => {
        e.preventDefault(); // a card's own link around the button does not open
        e.stopPropagation();
        this.toggle();
        if (e.detail === 0) this.focusFirst(); // pressed with the keyboard: the arrows work at once
      }, true);
      this.trigger.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowDown" || this.isOpen) return;
        e.preventDefault();
        this.open();
        this.focusFirst();
      });
      this.panel.addEventListener("keydown", (e) => {
        if (e.key === "Tab") { if (this.panel.contains(document.activeElement)) this.trigger.focus(); this.close(); } else keys(e, this.panel);
      });
      // Any action closes the menu; the item pressed still does its work, since closing only puts the panel back.
      this.panel.addEventListener("click", (e) => { if (e.target.closest(".action-menu-item, a[href]") && !e.target.closest("[aria-haspopup], [data-menu-stay]")) this.close(); });
      this.panel.addEventListener("submit", () => this.close());
    }
    get isOpen() { return !!(this.float && this.float.isOpen()); }
    focusFirst() { const first = this.panel.querySelector(".action-menu-item:not([hidden])"); if (first) first.focus(); }
    toggle() { if (this.isOpen) this.close(); else this.open(); }
    open(point) {
      this.make();
      if (this.isOpen) this.close();
      this.emit("cd-open"); // a page that fills its menu as it opens listens for this
      this.findBox();
      this.panel.querySelectorAll(":scope > .action-menu-section").forEach((s) => { s.hidden = ![...s.children].some((c) => !c.hidden); });
      this.float = cd.popover({ panel: this.panel, anchor: this.trigger, point, align: point ? "start" : this.getAttribute("align") || "end", side: this.getAttribute("side") || undefined, home: true,
        onClose: () => { this.panel.querySelectorAll("[data-cd-temp]").forEach((el) => el.remove()); this.emit("cd-close"); } });
      return this.float;
    }
    close(refocus) { if (this.float) this.float.close(refocus); }
    // `find="Search"`: a list longer than seven items has a search box on top, as a dropdown does.
    findBox() {
      const old = this.panel.querySelector(":scope > .cd-panel-head");
      if (old) old.remove();
      const all = [...this.panel.querySelectorAll(".action-menu-item")];
      all.forEach((row) => { if (row.dataset.found) { row.hidden = false; delete row.dataset.found; } });
      const rows = all.filter((row) => !row.hidden); // one hidden by its page (a detail already there) is never searched
      const long = this.hasAttribute("find") && rows.length > 7;
      this.panel.classList.toggle("has-find", long);
      if (!long) return;
      const field = h("input", { type: "text", autocomplete: "off", spellcheck: "false", "aria-label": this.getAttribute("find") });
      const none = h("p", { class: "cd-panel-none", role: "status", hidden: "" }, tr("Nothing found"));
      this.panel.prepend(h("div", { class: "cd-panel-head" }, h("span", { class: "search-field" }, icon("search"), field), none));
      field.addEventListener("input", (e) => {
        e.stopPropagation();
        rows.forEach((row) => { row.hidden = !fold(row.textContent).includes(fold(field.value)); if (row.hidden) row.dataset.found = "1"; });
        none.hidden = rows.some((row) => !row.hidden);
        this.panel.scrollTop = 0;
        this.float.place();
      });
      field.addEventListener("change", (e) => e.stopPropagation());
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); const first = rows.find((row) => !row.hidden); if (first) first.click(); } });
      if (matchMedia("(pointer: fine)").matches) setTimeout(() => field.focus({ preventScroll: true }), 0);
    }
    // Adds one entry at the top for this opening only (a phone's "Select").
    addOnce(entry) {
      const section = h("div", { class: "action-menu-section", "data-cd-temp": "" }, buildItem(entry, () => this.close()));
      this.panel.prepend(section);
    }
    // Puts new items in (nodes or entries), keeping the button.
    setItems(items) {
      this.make();
      this.panel.replaceChildren();
      if (items.some((i) => i && i.nodeType)) fill(this.panel, items); else fillGroups(this.panel, items, () => this.close());
    }
  }
  // Server written items become menu rows: <hr> starts a group, icon="..." draws the icon, danger reddens it.
  function fill(panel, nodes) {
    let section = null;
    const dress = (el) => {
      el.classList.add("action-menu-item");
      if (el.hasAttribute("danger")) { el.classList.add("danger"); el.removeAttribute("danger"); }
      if (!el.hasAttribute("role")) el.setAttribute("role", "menuitem");
      if (el.nodeName === "BUTTON" && !el.hasAttribute("type")) el.type = el.closest("form") ? "submit" : "button";
      const name = el.getAttribute("icon");
      if (name) { el.prepend(icon(name), " "); el.removeAttribute("icon"); }
      if (el.hasAttribute("key")) { el.append(h("kbd", { class: "ctx-key" }, el.getAttribute("key"))); el.removeAttribute("key"); }
    };
    const submenu = (node) => {
      const label = node.getAttribute("submenu");
      const sub = h("div", { class: "action-menu-panel ctx-sub-panel", role: "menu", "aria-label": label });
      fill(sub, [...node.childNodes]);
      const button = h("button", { type: "button", class: "action-menu-item", role: "menuitem", "aria-haspopup": "true" }, icon(node.getAttribute("icon")), h("span", {}, label), icon("chevron-right"));
      button.addEventListener("click", (e) => { e.stopPropagation(); const first = sub.querySelector(".action-menu-item"); if (first) first.focus(); });
      return h("div", { class: "ctx-sub", hidden: node.hidden }, button, sub);
    };
    nodes.forEach((node) => {
      if (node.nodeType !== 1) return;
      if (node.nodeName === "HR") { section = null; return; }
      if (node.matches(".action-menu-section, .ctx-sub, [data-menu-raw]")) { panel.append(node); node.querySelectorAll("a, button").forEach((el) => { if (!el.classList.contains("action-menu-item") && el.hasAttribute("icon")) dress(el); }); section = null; return; }
      if (!section) panel.append(section = h("div", { class: "action-menu-section" }));
      if (node.hasAttribute("submenu")) node = submenu(node);
      else if (node.nodeName === "FORM") { node.classList.add("form-inline"); node.querySelectorAll("button").forEach(dress); } else if (/^(A|BUTTON)$/.test(node.nodeName)) dress(node);
      section.append(node);
    });
  }
  cd.define("menu", CdMenu);
})();
