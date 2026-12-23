// The header bar of every page and every web app (canon 2.2, rules/components.md "Header bar"). One shape everywhere:
//   sidebar · Back Forward (or the page's period arrows, or Undo Redo) · Up (only where the page has a parent) ·
//   the search field with Filters inside it · the page's few buttons · its view tabs · Add · the bell and the avatar.
//
//   <cd-header-bar side="main" up-href="/settings" up-label="Up to Settings" action="/tasks" placeholder="Search in Tasks"
//                  label="Search tasks" value="" filters='[...]' keep='[["space","x"]]'>
//     <button slot="tools">…</button> <a slot="views" class="header-view">List</a> <a slot="add" class="header-add">+</a>
//     <div slot="end">bell and avatar</div>
//   </cd-header-bar>
//
// Attributes (read once): side ("main" for the main sidebar, else a selector of the app's own side-panel button), plain (a
// note's page and Settings: a Back chevron, no search), back-href/back-label/back-history (that chevron), up-href/up-label/
// up-history, today (JSON {href, label, current}: a Today button in Up's place, the calendar's), nav (JSON, two {href, label, class} that replace Back and Forward), undo (the attribute name a page's Undo and
// Redo carry), banner (the header picture's address), app (a web app's key: its search never offers "everything").
// Search: action, placeholder, label, value, live (searches as you type and never leaves the page), mirror (a selector the
// typing is copied into), filters-attr (the Filters button opens the page's own filters), view-attr (a View, sort and filter
// button instead of Filters), everything (offers "Search everything instead"), field (JSON of extra attributes for the input),
// filters (JSON: [{name, label, value, default, options: [[value, label]]}]), keep (JSON pairs kept by a search), more (JSON
// {href, label, count}: a link at the foot of the Filters panel).
// Children by slot: tools, views, add, end, bar (a page's own navigation bar instead of Back/Forward/search: the explorer's
// address), search (a page's own field inside the search box), title (beside the bar, the bulk count).
(function () {
  "use strict";
  const { h, icon } = cd;
  const json = (text, fallback) => { try { return text ? JSON.parse(text) : fallback; } catch (e) { return fallback; } };
  // An attribute string a template hands over for a button ('data-filters aria-pressed="false"'): set each on the element.
  const attrs = (el, text) => { (text || "").replace(/([\w:-]+)(?:="([^"]*)")?/g, (all, name, value) => { el.setAttribute(name, value || ""); return ""; }); return el; };
  const iconBtn = (props, name) => h(props.href ? "a" : "button", { class: "icon-btn", type: props.href ? null : "button", title: props.label, "aria-label": props.label, ...props, label: null }, icon(name));

  class HeaderBar extends cd.Element {
    build() {
      // Computed styles a template wrote as data-style (the avatar's colour): pages without dynamic_styles.js, the web apps, need
      // them set here, through the CSSOM, which the CSP allows.
      this.querySelectorAll("[data-style]").forEach((el) => el.dataset.style.split(";").forEach((d) => {
        const at = d.indexOf(":");
        if (at > 0) el.style.setProperty(d.slice(0, at).trim(), d.slice(at + 1).trim());
      }));
      // A child without a slot is one of the page's buttons; the explorer's own address bar takes the search's place; the search
      // itself is described by the <template slot="search-spec"> header_bar() writes (its data-hb holds the attributes above).
      [...this.children].forEach((c) => {
        if (c.hasAttribute("slot")) return;
        const quiet = c.matches("script, .cal-nav-label") || (c.matches("form") && !c.querySelector(":not(input[type=hidden])"));
        c.setAttribute("slot", c.matches(".explorer-bar") ? "bar" : quiet ? "keep" : c.matches(".header-add, .header-add-menu") ? "add"
          : c.matches(".header-bell, .header-profile") ? "end"
          : c.matches(".filter-dropdown") ? "filters" : c.matches(".header-rsb-btn") ? "panel" : "tools");
      });
      const kids = (slot) => [...this.children].filter((c) => c.getAttribute("slot") === slot).map((c) => { c.removeAttribute("slot"); return c; });
      const spec = kids("search-spec")[0];
      const own = spec ? json(spec.getAttribute("data-hb"), {}) : {};
      const a = (n) => {
        if (!(n in own)) return this.getAttribute(n);
        const v = own[n];
        return v === true ? "" : v === false || v == null ? null : typeof v === "object" ? JSON.stringify(v) : String(v);
      };
      this.flag = (n) => { const v = a(n); return v != null && v !== "false"; };
      const plain = this.flag("plain");
      const bar = h("div", { class: "page-header-narrow" + (a("app") ? " app-header" : "") + (a("banner") ? " has-banner" : "") });
      if (plain) bar.setAttribute("data-plain", "");
      if (a("banner")) bar.append(h("img", { class: "page-header-narrow-bg", src: a("banner"), alt: "", referrerpolicy: "no-referrer" }));

      const side = a("side");
      if (side === "main") bar.append(iconBtn({ class: "icon-btn header-sidebar-btn", "data-sidebar-toggle": "", "aria-pressed": "false", label: cd.tr("Expand sidebar") }, "sidebar"));
      else if (side) bar.append(iconBtn({ class: "icon-btn header-sidebar-btn", "data-header-side": side, label: cd.tr("Show or hide the side panel") }, "sidebar"));

      const actions = h("div", { class: "page-header-narrow-actions" });
      const ownBar = kids("bar");
      if (plain) {
        if (a("back-href")) bar.append(iconBtn({ href: a("back-href"), class: "icon-btn page-header-narrow-back", "data-back-history": this.flag("back-history") ? "" : null, label: a("back-label") }, "chevron-left"));
      } else if (ownBar.length) actions.append(...ownBar);
      else if (spec || this.hasAttribute("action") || this.hasAttribute("placeholder")) actions.append(this.searchBar(a, kids("search"), kids("filters")));
      bar.append(...kids("title"), h("div", { class: "spacer" }));
      actions.append(...kids("tools"));
      if (actions.children.length) bar.append(actions);
      const views = kids("views");
      if (views.length) bar.append(h("nav", { class: "header-views", "aria-label": cd.tr("Views") }, views));
      // A phone shows the page's buttons from More, so More is there only when the page has a button to show.
      if (!plain && [...actions.children].some((c) => !c.matches(".header-bar, .explorer-bar, [hidden], input[type=hidden]") && (c.children.length || c.textContent.trim()))) {
        bar.append(iconBtn({ class: "icon-btn header-more-btn", "data-header-more": "", "aria-expanded": "false", label: cd.tr("More") }, "ellipsis"));
      }
      const end = kids("end").flatMap((c) => (c.classList.contains("header-end") ? [...c.children] : [c]));
      const quietEnd = end.filter((c) => c.matches("script"));
      bar.append(...kids("add"), ...kids("panel"), ...end.filter((c) => !quietEnd.includes(c)));
      this.replaceChildren(bar, h("div", { class: "page-header-rows" }), ...kids("keep"), ...quietEnd);
      this.classList.add("page-header-region");
    }

    searchBar(a, ownField, extra) {
      const flag = (n) => this.flag(n);
      const strip = h("div", { class: "explorer-bar header-bar", role: "toolbar", "aria-label": cd.tr("Navigation") });
      const nav = json(a("nav"), null);
      if (a("undo")) {
        strip.append(iconBtn({ [a("undo")]: "undo", disabled: "", label: cd.tr("Undo") , title: cd.tr("Undo (Ctrl+Z)") }, "undo-2"),
          iconBtn({ [a("undo")]: "redo", disabled: "", label: cd.tr("Redo"), title: cd.tr("Redo (Ctrl+Shift+Z)") }, "redo-2"));
      } else if (nav) {
        nav.forEach((n, i) => strip.append(iconBtn({ href: n.href, class: "icon-btn " + (n.class || ""), label: n.label }, i ? "chevron-right" : "chevron-left")));
      } else {
        strip.append(iconBtn({ "data-history-back": "", label: cd.tr("Back") }, "chevron-left"), iconBtn({ "data-history-forward": "", label: cd.tr("Forward") }, "chevron-right"));
      }
      // The calendar's Today in the Up slot (István 2026-12-22): back to the period holding now, dimmed when it is on screen.
      const today = json(a("today"), null);
      if (today) strip.append(iconBtn({ href: today.href, class: "icon-btn header-today" + (today.current ? " is-current" : ""), "data-header-today": "", "aria-current": today.current ? "date" : null, label: today.label, title: today.label + " (T)" }, "crosshair"));
      else if (a("up-href")) strip.append(iconBtn({ href: a("up-href"), class: "icon-btn page-header-narrow-back", "data-back-history": flag("up-history") ? "" : null, label: a("up-label") }, "arrow-up"));

      const filters = json(a("filters"), []);
      const active = filters.filter((f) => f.value && f.value !== (f.default || ""));
      const names = new Set(filters.map((f) => f.name));
      const form = h("form", { class: "explorer-address header-bar-search", method: "get", action: a("action") || "/search", role: "search", "data-header-form": "" });
      if (a("app") || a("action") !== "/search") form.setAttribute("data-header-scoped", "");
      if (flag("live")) form.setAttribute("data-header-live", "");
      if (a("mirror")) form.setAttribute("data-header-mirror", a("mirror"));
      json(a("keep"), []).forEach(([k, v]) => { if (v && !names.has(k)) form.append(h("input", { type: "hidden", name: k, value: v, "data-header-keep": "" })); });
      form.append(h("span", { class: "hb-lead", "aria-hidden": "true" }, icon("search")));
      active.forEach((f) => {
        const opt = (f.options || []).find((o) => String(o[0]) === String(f.value));
        form.append(h("input", { type: "hidden", name: f.name, value: f.value, "data-header-filter-input": "" }),
          h("button", { type: "button", class: "header-filter-chip", "data-filter-clear": f.name, title: cd.tr("Remove this filter") }, opt ? opt[1] : f.value, icon("x")));
      });
      if (ownField.length) form.append(...ownField);
      else {
        const label = a("label") || cd.tr("Search everything");
        const input = h("input", { type: "search", name: "q", value: a("value") || "", "aria-label": label, title: label + " (/)", autocomplete: "off",
          enterkeyhint: "search", spellcheck: "false", "data-header-search": "", placeholder: a("placeholder") || cd.tr("Search everything"), ...json(a("field"), {}) });
        form.append(input, iconBtn({ class: "icon-btn hb-clear", "data-header-clear": "", hidden: input.value ? null : "", label: cd.tr("Clear") }, "x"));
      }
      const more = json(a("more"), null);
      // A page's own dropdown (a tag to show, several tags) joins the Filters panel; a chosen single one counts as a filter.
      const picked = extra.filter((c) => c.getAttribute("mode") === "single" && c.querySelector("cd-option[checked]:not([value=''])")).length;
      const count = active.length + picked + ((more && more.count) || 0);
      if (a("view-attr")) {
        strip.append(form, attrs(h("button", { type: "button", class: "icon-btn explorer-view-trigger", title: cd.tr("View, sort and filter"), "aria-label": cd.tr("View, sort and filter") }, icon("sliders-horizontal")), a("view-attr")));
        return strip;
      }
      const fbtn = h("button", { type: "button", class: "header-filters-btn" + (count ? " is-on" : ""), title: cd.tr("Filters"), "aria-label": cd.tr("Filters") }, icon("filter"), count ? h("span", {}, String(count)) : null);
      if (a("filters-attr")) attrs(fbtn, a("filters-attr"));
      else { fbtn.setAttribute("data-header-filters", ""); fbtn.setAttribute("aria-haspopup", "dialog"); fbtn.setAttribute("aria-expanded", "false"); }
      form.append(fbtn);
      strip.append(form);
      // A page with filters of its own (Sound, Plack, Captures) fills an empty panel itself.
      strip.append(a("filters-attr") ? h("div", { class: "header-filters-panel", role: "dialog", "aria-label": cd.tr("Filters"), "data-header-filters-panel": "", hidden: "" })
        : this.filtersPanel(filters, more, flag("everything") && !a("app"), extra));
      return strip;
    }

    filtersPanel(filters, more, everything, extra) {
      const panel = h("div", { class: "header-filters-panel", role: "dialog", "aria-label": cd.tr("Filters"), "data-header-filters-panel": "", hidden: "" });
      filters.forEach((f) => {
        const on = String(f.value || f.default || "");
        panel.append(h("div", { class: "header-filters-group" }, h("div", { class: "header-filters-label" }, f.label),
          h("div", { class: "header-filters-options" }, (f.options || []).map(([v, l]) => h("button", { type: "button", class: "header-filter-opt", "data-filter-name": f.name, "data-filter-value": v, "aria-pressed": String(on === String(v)) }, l)))));
      });
      (extra || []).forEach((c) => panel.append(h("div", { class: "header-filters-group" }, h("div", { class: "header-filters-label" }, c.getAttribute("label") || ""), pillsFor(c) || c)));
      if (more) panel.append(h("div", { class: "header-filters-group" }, h("a", { class: "btn ghost btn-sm btn-keep-label", href: more.href, "data-modal": "" }, icon("sliders-horizontal"), " " + more.label + (more.count ? ` (${more.count})` : ""))));
      else if (!filters.length && !(extra || []).length) panel.append(h("p", { class: "header-filters-none" }, cd.tr("This page has no filters of its own.")));
      const anyOn = filters.some((f) => f.value && f.value !== (f.default || ""));
      panel.append(h("div", { class: "header-filters-foot" },
        anyOn ? h("button", { type: "button", class: "btn btn-ghost btn-sm btn-keep-label", "data-filter-clear-all": "" }, cd.tr("Clear all")) : null,
        everything ? h("button", { type: "button", class: "btn btn-ghost btn-sm btn-keep-label", "data-look-in": "everything" }, cd.tr("Search everything instead")) : null,
        h("span", { class: "spacer" }),
        h("button", { type: "button", class: "btn btn-sm primary btn-keep-label", "data-filters-done": "" }, cd.tr("Done"))));
      return panel;
    }

    wire() {
      this.strip = this.querySelector(".page-header-narrow");
      sync();
      if (window.ResizeObserver) new ResizeObserver(() => publish(this)).observe(this);
      publish(this);
    }
  }

  // ---- behaviour shared by every header bar (listeners on the document, so a header swapped in place keeps working) ----
  const DESKTOP = window.matchMedia("(min-width: 721px)");
  // The sidebar and the page sit under the header: its height is --hdr-h, and with its extra rows (the notes toolbar) --hdr-total.
  function publish(region) {
    if (!DESKTOP.matches || !region.isConnected || !region.strip) return;
    const root = document.documentElement.style;
    root.setProperty("--hdr-h", region.strip.getBoundingClientRect().height + "px");
    root.setProperty("--hdr-total", region.getBoundingClientRect().height + "px");
  }
  function sync() { document.querySelectorAll("[data-history-back]").forEach((b) => { b.disabled = window.history.length <= 1; }); }
  const formOf = (el) => el.closest(".header-bar, cd-header-bar, .header-filters-panel").querySelector("[data-header-form]") || (open && open.form);
  const submit = (form) => (form.requestSubmit ? form.requestSubmit() : form.submit());

  function everything(form) {
    form.action = "/search";
    form.querySelectorAll("[data-header-keep], [data-header-filter-input], .header-filter-chip").forEach((el) => el.remove());
    form.removeAttribute("data-header-scoped");
    const field = form.querySelector("[data-header-search]");
    if (field) { field.placeholder = cd.tr("Search everything"); field.setAttribute("aria-label", cd.tr("Search everything")); }
    if (field && field.value.trim()) submit(form); else if (field) field.focus();
  }
  function setFilter(form, name, value) {
    form.querySelectorAll(`[data-header-filter-input][name="${CSS.escape(name)}"], [data-header-keep][name="${CSS.escape(name)}"]`).forEach((el) => el.remove());
    if (value) form.prepend(h("input", { type: "hidden", name, value, "data-header-filter-input": "" }));
  }
  const mirrorOf = (form) => (form && form.dataset.headerMirror ? document.querySelector(form.dataset.headerMirror) : null);

  // The Filters panel floats under the search box (cd.popover); a choice applies at once and the panel opens again on the page
  // that comes back, so several can be picked in a row.
  let open = null;
  function openFilters(btn) {
    const header = btn.closest("cd-header-bar") || document;
    const panel = header.querySelector("[data-header-filters-panel]") || (open && open.panel);
    if (!panel) return;
    const form = btn.closest("[data-header-form]");
    panel.hidden = false;
    panel.style.width = Math.min(460, window.innerWidth - 16) + "px";
    const pop = cd.popover({ panel, anchor: form, focusTo: btn, gap: 6, home: true, onClose: () => { panel.hidden = true; btn.setAttribute("aria-expanded", "false"); open = null; } });
    btn.setAttribute("aria-expanded", "true");
    open = { ...pop, panel, form, btn };
  }
  const REOPEN = "cc-filters-reopen";
  // A page's dropdown whose choices fit on a line or two (István 2026-12-21: "the tags should show if they fit") shows them as the
  // same pills as the other filters; the dropdown stays, hidden, and a pill ticks its box, so the page sends the same form.
  function pillsFor(c) {
    if (!c.inputs || c.getAttribute("mode") === "custom" || c.hasAttribute("remote")) return null;
    const inputs = c.inputs().filter((i) => !i.disabled && !i.closest("[hidden]"));
    const label = (i) => (i.closest("label") || i).textContent.trim();
    if (!inputs.length || inputs.length > 8 || inputs.map(label).join("").length > 70) return null;
    return h("div", { class: "header-filters-options" }, h("span", { hidden: "" }, c), inputs.map((input) => {
      const pill = h("button", { type: "button", class: "header-filter-opt", "aria-pressed": String(input.checked) }, label(input));
      pill.addEventListener("click", () => {
        if (input.type === "radio") input.checked = true;
        else if (inputs.every((i) => i.checked)) inputs.forEach((i) => { i.checked = i === input; }); // all shown: a pick shows only that one
        else { input.checked = !input.checked; if (!inputs.some((i) => i.checked)) inputs.forEach((i) => { i.checked = true; }); } // none left: all again
        pill.parentElement.querySelectorAll(".header-filter-opt").forEach((b, n) => b.setAttribute("aria-pressed", String(inputs[n].checked)));
        keepOpen();
        input.dispatchEvent(new Event("change", { bubbles: true }));
      });
      return pill;
    }));
  }
  function keepOpen() { try { sessionStorage.setItem(REOPEN, String(Date.now())); } catch (e) { /* closes as before */ } }
  function reopen() {
    let at = 0;
    try { at = parseInt(sessionStorage.getItem(REOPEN) || "0", 10); sessionStorage.removeItem(REOPEN); } catch (e) { return; }
    const btn = document.querySelector("[data-header-filters]");
    if (at && Date.now() - at < 8000 && btn) openFilters(btn);
  }

  document.addEventListener("submit", (e) => {
    const form = e.target.closest && e.target.closest("[data-header-live]");
    if (form && form.hasAttribute("data-header-scoped")) e.preventDefault();
  }, true);
  document.addEventListener("input", (e) => {
    if (!e.target.matches || !e.target.matches("[data-header-search]")) return;
    const form = e.target.closest("[data-header-form]");
    const clear = form && form.querySelector("[data-header-clear]");
    if (clear) clear.hidden = !e.target.value;
    const to = form && form.hasAttribute("data-header-scoped") ? mirrorOf(form) : null;
    if (to && to !== e.target) { to.value = e.target.value; to.dispatchEvent(new Event("input", { bubbles: true })); }
  });

  document.addEventListener("click", (e) => {
    const t = e.target.closest ? e.target : null;
    if (!t) return;
    if (t.closest("[data-history-back]")) { window.history.back(); return; }
    if (t.closest("[data-history-forward]")) { window.history.forward(); return; }
    const side = t.closest("[data-header-side]");
    if (side) { const own = document.querySelector(side.dataset.headerSide); if (own) own.click(); return; }
    const clear = t.closest("[data-header-clear]");
    if (clear) {
      const form = clear.closest("[data-header-form]");
      const field = form.querySelector("[data-header-search]");
      field.value = "";
      clear.hidden = true;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      if (!form.hasAttribute("data-header-live") && new URL(location.href).searchParams.get("q")) submit(form); else field.focus();
      return;
    }
    const more = t.closest("[data-header-more]");
    if (more) {
      const on = more.closest(".page-header-narrow").classList.toggle("is-more-open");
      more.setAttribute("aria-expanded", String(on));
      return;
    }
    const fbtn = t.closest("[data-header-filters]");
    if (fbtn) { if (open && open.btn === fbtn) open.close(); else openFilters(fbtn); return; }
    const chip = t.closest("[data-filter-clear]");
    if (chip) { const form = chip.closest("[data-header-form]"); setFilter(form, chip.dataset.filterClear, ""); submit(form); return; }
    if (!open || !open.panel.contains(t)) return;
    const { form } = open;
    if (t.closest("[data-look-in]")) { open.close(); everything(form); return; }
    if (t.closest("[data-filters-done]")) { open.close(true); return; }
    const opt = t.closest("[data-filter-name]");
    if (opt) { setFilter(form, opt.dataset.filterName, opt.dataset.filterValue); keepOpen(); open.close(); submit(form); return; }
    if (t.closest("[data-filter-clear-all]")) { form.querySelectorAll("[data-header-filter-input]").forEach((el) => el.remove()); keepOpen(); open.close(); submit(form); }
  });

  // "/" puts the cursor in the search field when nothing else is being typed into.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const at = document.activeElement;
    if (at && (at.matches("input, textarea, select, [contenteditable]") || at.isContentEditable)) return;
    const field = document.querySelector("[data-header-search]");
    if (!field) return;
    e.preventDefault();
    field.focus();
    field.select();
  });

  // A page's back arrow that means "back where I came from" (a note's): when the last page was one of ours it walks the history
  // like the browser's Back; opened from outside (a bookmark, a new tab) it follows its own link.
  document.addEventListener("click", (e) => {
    const link = e.target.closest && e.target.closest("a[data-back-history]");
    if (!link || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    let from = null;
    try { from = document.referrer ? new URL(document.referrer) : null; } catch (err) { from = null; }
    if (!from || from.origin !== location.origin || from.href === location.href || history.length <= 1) return;
    e.preventDefault();
    history.back();
  });

  document.addEventListener("cc-region-refreshed", () => { open = null; sync(); reopen(); });
  DESKTOP.addEventListener("change", () => document.querySelectorAll("cd-header-bar").forEach(publish));
  // Old callers (a page that swaps its header in place) asked page_header_bar.js to set the new one up; the element does it itself.
  window.ccPageHeader = { init() { document.querySelectorAll("cd-header-bar").forEach(publish); } };
  cd.define("header-bar", HeaderBar);
  cd.onContent(() => reopen()); // after the bars are built: the Filters button it reopens is theirs
})();
