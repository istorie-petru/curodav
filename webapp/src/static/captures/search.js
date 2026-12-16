/* Curodav Captures search: the one box in the header, its suggestions grouped by kind (dates, places, albums, folders, file names,
   cameras), and the timeline's filters in the header's Filters panel, each one set shown as a chip in the field. The filters live
   in the address (#/?place=…&from=…), so Back works. captures.js hands over its helpers as `C`
   ({h, get, many, filters, setFilters}). Suggestions come from /captures/data/suggest, chip choices from /captures/data/choices. */
(function () {
  "use strict";
  const KIND_ICONS = { date: "calendar", place: "map-pin", album: "images", folder: "folder", file: "file-image", camera: "camera", kind: "film" };
  const SHAPES = [["landscape", "Landscape"], ["portrait", "Portrait"], ["square", "Square"], ["wide", "Wide"], ["skyscraper", "Skyscraper"]];
  const shortDay = (day) => new Date(day + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const lastOfMonth = (y, m) => new Date(Date.UTC(y, m, 0)).getUTCDate();

  // "March 2025" for a whole month, "2025" for a whole year, otherwise the two days.
  function dateLabel(from, to) {
    if (from && to && from.slice(0, 4) === to.slice(0, 4)) {
      const y = Number(from.slice(0, 4)), m = Number(from.slice(5, 7));
      if (from.endsWith("-01-01") && to.endsWith("-12-31")) return String(y);
      if (from.slice(0, 7) === to.slice(0, 7) && from.endsWith("-01") && Number(to.slice(8)) === lastOfMonth(y, m))
        return new Date(from + "T12:00:00").toLocaleDateString(undefined, { month: "long", year: "numeric" });
    }
    if (from && to) return shortDay(from) + " – " + shortDay(to);
    return from ? "From " + shortDay(from) : "Until " + shortDay(to);
  }

  function setup(C) {
    const box = document.getElementById("capQuery"), list = document.getElementById("capSuggest");
    const filterButton = document.querySelector("[data-filters]");
    let choices = null, asked = 0, active = -1, entries = [], waiting = 0;

    // ---------------------------------------------------------------- suggestions
    let sugRelease = null;
    function close() {
      if (sugRelease) { sugRelease(); sugRelease = null; }
      list.hidden = true;
      box.setAttribute("aria-expanded", "false");
      box.removeAttribute("aria-activedescendant");
      active = -1;
    }
    function choose(filter) {
      const now = C.filters();
      if (filter.from || filter.to) { delete now.from; delete now.to; }
      C.setFilters({ ...now, ...filter });
      box.value = "";
      close();
      box.blur();
    }
    function mark(i) {
      const buttons = list.querySelectorAll(".cap-sug");
      buttons.forEach((b, j) => b.classList.toggle("is-active", j === i));
      active = i;
      if (buttons[i]) { box.setAttribute("aria-activedescendant", buttons[i].id); buttons[i].scrollIntoView({ block: "nearest" }); }
    }
    async function ask() {
      const text = box.value.trim(), mine = ++asked;
      if (!text) { close(); return; }
      let groups = [];
      try { groups = (await C.get("/captures/data/suggest?q=" + encodeURIComponent(text))).groups; } catch (e) { return; }
      if (mine !== asked) return;
      entries = [];
      const kids = [];
      for (const g of groups) {
        kids.push(C.h("h3", {}, g.title));
        for (const e of g.entries) {
          const id = "cap-sug-" + entries.length;
          const lead = e.cover || e.uid ? C.h("img", { src: "/captures/image/" + (e.cover || e.uid) + "?w=160", alt: "", loading: "lazy" }) : CCUI.icon(KIND_ICONS[g.kind] || "search");
          kids.push(C.h("button", { type: "button", class: "cap-sug", id, role: "option", tabindex: "-1", onmousedown: (ev) => ev.preventDefault(), onclick: () => choose(e.filter) },
            lead, C.h("span", { class: "cap-sug-label" }, e.label), e.auto ? C.h("span", { class: "cap-auto", title: t("Auto album"), "aria-label": "Auto album" }, CCUI.icon("wand-sparkles")) : null,
            e.count != null ? C.h("small", {}, C.many(e.count, "item")) : null));
          entries.push(e);
        }
      }
      kids.push(C.h("button", { type: "button", class: "cap-sug", id: "cap-sug-" + entries.length, role: "option", tabindex: "-1", onmousedown: (ev) => ev.preventDefault(), onclick: () => choose({ q: text }) },
        CCUI.icon("search"), C.h("span", { class: "cap-sug-label" }, "Search for “" + text + "”")));
      entries.push({ filter: { q: text } });
      list.replaceChildren(...kids);
      list.hidden = false;
      // The suggestions sit under the top bar's search field; like every floating list, opening them closes the rest (rule F15).
      if (!sugRelease) sugRelease = CCUI.floating.open(close, { panel: list, anchor: box });
      box.setAttribute("aria-expanded", "true");
      mark(-1);
    }
    box.addEventListener("input", () => { clearTimeout(waiting); waiting = setTimeout(ask, 140); });
    box.addEventListener("focus", () => { if (box.value.trim()) ask(); });
    box.addEventListener("blur", () => setTimeout(close, 120));
    box.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (list.hidden) return;
        e.preventDefault();
        const n = entries.length;
        mark(e.key === "ArrowDown" ? (active + 1) % n : (active - 1 + n) % n);
      } else if (e.key === "Enter") {
        e.preventDefault();
        const text = box.value.trim();
        if (active >= 0 && entries[active]) choose(entries[active].filter);
        else if (text) choose({ q: text });
      } else if (e.key === "Escape") {
        e.stopPropagation();
        if (!list.hidden) close(); else { box.value = ""; box.blur(); }
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName) && !document.body.classList.contains("cap-viewing")) {
        e.preventDefault();
        box.focus();
      }
    });

    // ---------------------------------------------------------------- the filters: the header's Filters panel, and a chip in the field for each one set
    const form = box.closest("[data-header-form]"), bar = box.closest(".header-bar");
    const panel = bar.querySelector("[data-header-filters-panel]");
    let shown = null;
    const change = (fields) => {
      const now = C.filters();
      for (const [k, v] of Object.entries(fields)) { if (v === "" || v == null) delete now[k]; else now[k] = v; }
      closePanel();
      C.setFilters(now);
    };
    const pickFrom = (anchor, label, options, current, key) => CCUI.menu.open({ anchor, align: "left", ariaLabel: label, find: options.length > 7 ? t("Search") : undefined,
      entries: [{ label: t("Any"), checked: !current, onSelect: () => change({ [key]: "" }) }, null,
        ...options.map(([v, text]) => ({ label: text, checked: String(v) === String(current), onSelect: () => change({ [key]: v }) }))] });

    function chooseDates() {
      closePanel();
      const f = C.filters(), modal = CCUI.modal.open({ title: t("Dates"), maxWidth: "420px" });
      const field = (label, value) => {
        const hidden = C.h("input", { type: "hidden", class: "dtf-value" });
        const el = C.h("div", { class: "field" }, C.h("label", {}, label), C.h("div", { class: "dtf dtf-date", "data-dtf": "date", "data-dtf-short": true, "data-dtf-week-start": "1" },
          C.h("input", { type: "text", class: "dtf-input", autocomplete: "off", spellcheck: "false", "aria-label": label }),
          C.h("button", { type: "button", class: "dtf-btn", tabindex: "-1", "aria-label": label, "aria-haspopup": "dialog" }, CCUI.icon("chevron-down")), hidden));
        modal.body.append(el);
        if (value && window.CCDateField) window.CCDateField.set(hidden, value);
        return hidden;
      };
      const from = field(t("From"), f.from), to = field(t("To"), f.to);
      const apply = () => {
        if (from.value && to.value && from.value > to.value) { CCUI.toast(t("The first date comes after the last one"), { variant: "error" }); return; }
        modal.close();
        change({ from: from.value, to: to.value });
      };
      modal.footer.append(C.h("button", { type: "button", class: "btn outlined", onclick: () => modal.close() }, t("Cancel")), C.h("div", { class: "spacer" }),
        C.h("button", { type: "button", class: "btn primary", onclick: apply }, t("Show")));
      modal.body.querySelector(".dtf-input").focus();
    }

    let release = null;
    function closePanel() {
      if (panel.hidden) return;
      if (release) { release(); release = null; }
      panel.hidden = true;
      filterButton.setAttribute("aria-expanded", "false");
    }
    function openPanel() {
      if (!shown) return;
      drawPanel();
      panel.style.width = Math.min(460, window.innerWidth - 16) + "px";
      panel.hidden = false;
      // Below the search field, or above it when there is more room (rule F15).
      CCUI.place(panel, { anchor: form, gap: 6 });
      release = CCUI.floating.open(closePanel, { panel, anchor: filterButton });
      filterButton.setAttribute("aria-expanded", "true");
    }
    const opt = (label, on, onClick) => {
      const b = C.h("button", { type: "button", class: "header-filter-opt", "aria-pressed": on ? "true" : "false" }, label);
      b.addEventListener("click", (e) => { e.stopPropagation(); onClick(b); });
      return b;
    };
    const group = (label, ...options) => C.h("div", { class: "header-filters-group" }, C.h("div", { class: "header-filters-label" }, label),
      C.h("div", { class: "header-filters-options" }, ...options));
    // A short list shows every choice; a long one (places, cameras, albums) a button that opens a searchable menu.
    const longOrShort = (label, list, current, key) => !list.length && !current ? null : list.length <= 8
      ? group(label, opt(t("Any"), !current, () => change({ [key]: "" })), ...list.map(([v, text]) => opt(text, String(v) === String(current), () => change({ [key]: v }))))
      : group(label, opt(current ? (list.find(([v]) => String(v) === String(current)) || [, current])[1] : t("Any"), !!current, (b) => pickFrom(b, label, list, current, key)));

    function drawPanel() {
      const f = shown.filters, year = (y) => ({ from: y + "-01-01", to: y + "-12-31" });
      const datesOn = !!(f.from || f.to), isYear = (y) => f.from === year(y).from && f.to === year(y).to;
      const groups = [
        group(t("Look in"), opt(t("Captures"), true, closePanel), opt(t("Everything"), false, () => { closePanel(); const scope = form.querySelector("[data-header-scope]"); if (scope) scope.click(); })),
        group(t("Kind"), opt(t("Any"), !f.kind, () => change({ kind: "" })), opt(t("Photos"), f.kind === "photo", () => change({ kind: "photo" })), opt(t("Videos"), f.kind === "video", () => change({ kind: "video" }))),
        group(t("Date"), opt(t("Any time"), !datesOn, () => change({ from: "", to: "" })),
          ...choices.years.slice(0, 8).map((y) => opt(String(y), isYear(y), () => change(year(y)))),
          opt(datesOn && !choices.years.some(isYear) ? dateLabel(f.from, f.to) : t("Choose dates…"), datesOn && !choices.years.some(isYear), chooseDates)),
        longOrShort(t("Place"), choices.places.map((p) => [p, p]), f.place, "place"),
        longOrShort(t("Camera"), choices.cameras.map((p) => [p, p]), f.camera, "camera"),
        longOrShort(t("Album"), choices.albums.map((x) => [x.uid, x.name]), f.album, "album"),
        group(t("Favourites"), opt(t("All"), !f.favourites, () => change({ favourites: "" })), opt(t("Favourites only"), !!f.favourites, () => change({ favourites: "1" }))),
        group(t("Shape"), opt(t("Any"), !f.shape, () => change({ shape: "" })), ...SHAPES.map(([v, text]) => opt(t(text), f.shape === v, () => change({ shape: v })))),
      ];
      const on = Object.keys(f).length > 0;
      const foot = C.h("div", { class: "header-filters-foot cap-filters-foot" },
        C.h("span", { class: "cap-filters-count", role: "status" }, on ? window.tn("%(num)s match", "%(num)s matches", shown.count || 0) : C.many(shown.total || 0, "item")));
      if (on) foot.append(C.h("button", { type: "button", class: "btn btn-ghost btn-sm", onclick: (e) => { e.stopPropagation(); closePanel(); C.setFilters({}); } }, t("Clear all")));
      panel.replaceChildren(...groups.filter(Boolean), foot);
    }

    // Each filter set shows as a chip in the search field, like the other apps' filters; its cross takes it away.
    function drawChips() {
      form.querySelectorAll(".cap-field-chip").forEach((el) => el.remove());
      const f = shown ? shown.filters : {};
      const albumName = (uid) => (choices.albums.find((a) => a.uid === uid) || {}).name || t("Album");
      const list = [];
      if (f.q) list.push(["“" + f.q + "”", { q: "" }]);
      if (f.kind) list.push([f.kind === "video" ? t("Videos") : t("Photos"), { kind: "" }]);
      if (f.from || f.to) list.push([dateLabel(f.from, f.to), { from: "", to: "" }]);
      if (f.place) list.push([f.place, { place: "" }]);
      if (f.camera) list.push([f.camera, { camera: "" }]);
      if (f.album) list.push([albumName(f.album), { album: "" }]);
      if (f.favourites) list.push([t("Favourites"), { favourites: "" }]);
      if (f.shape) list.push([t((SHAPES.find(([v]) => v === f.shape) || [, f.shape])[1]), { shape: "" }]);
      if (f.folder) list.push([f.folder, { folder: "" }]);
      if (f.name) list.push([f.name, { name: "" }]);
      for (const [label, clear] of list) {
        const chip = C.h("button", { type: "button", class: "header-filter-chip cap-field-chip", title: t("Remove this filter") }, C.h("span", { class: "cap-field-chip-text" }, label), CCUI.icon("x"));
        chip.addEventListener("click", (e) => { e.stopPropagation(); change(clear); });
        box.closest(".search-field, .cc-search-field") ? box.closest(".search-field, .cc-search-field").before(chip) : box.before(chip);
      }
      filterButton.classList.toggle("is-on", list.length > 0);
      let badge = filterButton.querySelector("span");
      if (list.length) { if (!badge) { badge = C.h("span"); filterButton.append(badge); } badge.textContent = String(list.length); }
      else if (badge) badge.remove();
    }

    // `filters` is null off the timeline (the Filters button hides); `count` is the number of matches when filters are set.
    async function chips(filters, count, total) {
      if (!filters) { shown = null; closePanel(); drawChips(); filterButton.hidden = true; return; }
      filterButton.hidden = false;
      if (!choices) {
        try { choices = await C.get("/captures/data/choices"); } catch (e) { choices = { years: [], places: [], cameras: [], albums: [] }; }
      }
      shown = { filters, count, total };
      drawChips();
      if (!panel.hidden) drawPanel();
    }
    filterButton.setAttribute("aria-haspopup", "dialog");
    filterButton.setAttribute("aria-expanded", "false");
    filterButton.removeAttribute("aria-pressed");
    filterButton.addEventListener("click", (e) => { e.stopPropagation(); if (panel.hidden) openPanel(); else closePanel(); });
    document.addEventListener("click", (e) => { if (!panel.hidden && !panel.contains(e.target) && !e.target.closest(".cc-menu, .menu, [role=menu]")) closePanel(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) { closePanel(); filterButton.focus(); } });
    window.addEventListener("resize", closePanel);
    return { chips, dropChoices: () => { choices = null; } };
  }

  window.ccCapturesSearch = { setup, dateLabel };
})();
