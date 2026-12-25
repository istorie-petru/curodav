/* Curodav Captures search: the one box in the header, its suggestions grouped by kind (dates, places, albums, folders, file names,
   cameras), and the timeline's filters in the header's Filters panel, each one set shown as a chip in the field. The filters live
   in the address (#/?place=…&from=…), so Back works. captures.js hands over its helpers as `C`
   ({h, many, filters, setFilters}). Suggestions and the choices come through the API (captures/api.js). */
(function () {
  "use strict";
  const { api, read } = window.ccCapturesApi;
  const KIND_ICONS = { look: "sparkles", person: "user", date: "calendar", place: "map-pin", album: "images", folder: "folder", file: "file-image", camera: "camera", kind: "film" };
  const SHAPES = [["landscape", "Landscape"], ["portrait", "Portrait"], ["square", "Square"], ["wide", "Wide"], ["skyscraper", "Skyscraper"]];
  const shortDay = (day) => window.cd.dates.fmtShort(day, true);
  const lastOfMonth = (y, m) => new Date(Date.UTC(y, m, 0)).getUTCDate();

  // "March 2025" for a whole month, "2025" for a whole year, otherwise the two days.
  function dateLabel(from, to) {
    if (from && to && from.slice(0, 4) === to.slice(0, 4)) {
      const y = Number(from.slice(0, 4)), m = Number(from.slice(5, 7));
      if (from.endsWith("-01-01") && to.endsWith("-12-31")) return String(y);
      if (from.slice(0, 7) === to.slice(0, 7) && from.endsWith("-01") && Number(to.slice(8)) === lastOfMonth(y, m))
        return window.cd.dates.fmtMonth(from);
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
      try { groups = (await read(api.capturesSuggest({ q: text }))).groups; } catch (e) { return; }
      if (mine !== asked) return;
      entries = [];
      const kids = [];
      for (const g of groups) {
        kids.push(C.h("h3", {}, g.title));
        for (const e of g.entries) {
          const id = "cap-sug-" + entries.length;
          const lead = e.face_uid ? C.h("img", { class: "is-face", src: "/api/v1/captures/faces/" + e.face_uid, alt: "", loading: "lazy" })
            : e.cover || e.uid ? C.h("img", { src: "/api/v1/captures/" + (e.cover || e.uid) + "/rendition?w=160", alt: "", loading: "lazy" }) : cd.icon(KIND_ICONS[g.kind] || "search");
          kids.push(C.h("button", { type: "button", class: "cap-sug", id, role: "option", tabindex: "-1", onmousedown: (ev) => ev.preventDefault(), onclick: () => choose(e.filter) },
            lead, C.h("span", { class: "cap-sug-label" }, e.label), e.auto ? C.h("span", { class: "cap-auto", title: t("Auto album"), "aria-label": "Auto album" }, cd.icon("wand-sparkles")) : null,
            e.count != null ? C.h("small", {}, C.many(e.count, "item")) : null));
          entries.push(e);
        }
      }
      kids.push(C.h("button", { type: "button", class: "cap-sug", id: "cap-sug-" + entries.length, role: "option", tabindex: "-1", onmousedown: (ev) => ev.preventDefault(), onclick: () => choose({ q: text }) },
        cd.icon("search"), C.h("span", { class: "cap-sug-label" }, "Search for “" + text + "”")));
      entries.push({ filter: { q: text } });
      list.replaceChildren(...kids);
      list.hidden = false;
      // The suggestions sit under the top bar's search field; like every floating list, opening them closes the rest (rule F15).
      if (!sugRelease) sugRelease = cd.floating.open(close, { panel: list, anchor: box });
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
    const pickFrom = (anchor, label, options, current, key) => cd.menu(anchor, [{ label: t("Any"), checked: !current, onSelect: () => change({ [key]: "" }) }, null,
        ...options.map(([v, text]) => ({ label: text, checked: String(v) === String(current), onSelect: () => change({ [key]: v }) }))], { align: "left", label: label, find: options.length > 7 ? t("Search") : undefined });

    function chooseDates() {
      closePanel();
      const f = C.filters();
      const from = cd("date-field", { label: t("From"), value: f.from || "" }), to = cd("date-field", { label: t("To"), value: f.to || "" });
      cd.window({ title: t("Dates"), kind: "action", body: [cd.field(t("From"), from), cd.field(t("To"), to)], done: t("Show"), submit: () => {
        if (from.value && to.value && from.value > to.value) { cd.toast(t("The first date comes after the last one"), { variant: "error" }); return false; }
        change({ from: from.value, to: to.value });
        return true;
      } });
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
      cd.place(panel, { anchor: form, gap: 6 });
      release = cd.floating.open(closePanel, { panel, anchor: filterButton });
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
      // Every way of narrowing the one timeline (István 2026-12-23): what were Videos, Favourites, People, Places and Folders.
      const groups = [
        group(t("Kind"), opt(t("Any"), !f.kind, () => change({ kind: "" })), opt(t("Photos"), f.kind === "photo", () => change({ kind: "photo" })), opt(t("Videos"), f.kind === "video", () => change({ kind: "video" }))),
        group(t("Favourites"), opt(t("All"), !f.favourites, () => change({ favourites: "" })), opt(t("Favourites only"), !!f.favourites, () => change({ favourites: "1" }))),
        group(t("Date"), opt(t("Any time"), !datesOn, () => change({ from: "", to: "" })),
          ...choices.years.slice(0, 8).map((y) => opt(String(y), isYear(y), () => change(year(y)))),
          opt(datesOn && !choices.years.some(isYear) ? dateLabel(f.from, f.to) : t("Choose dates…"), datesOn && !choices.years.some(isYear), chooseDates)),
        longOrShort(t("Person"), (choices.people || []).map((x) => [x.uid, x.name]), f.person, "person"),
        longOrShort(t("Place"), choices.places.map((p) => [p, p]), f.place, "place"),
        longOrShort(t("Folder"), (choices.folders || []).map((p) => [p, p]), f.folder, "folder"),
        longOrShort(t("Album"), choices.albums.map((x) => [x.uid, x.name]), f.album, "album"),
        longOrShort(t("Camera"), choices.cameras.map((p) => [p, p]), f.camera, "camera"),
        group(t("Shape"), opt(t("Any"), !f.shape, () => change({ shape: "" })), ...SHAPES.map(([v, text]) => opt(t(text), f.shape === v, () => change({ shape: v })))),
      ];
      const on = Object.keys(f).length > 0;
      const foot = C.h("div", { class: "header-filters-foot cap-filters-foot" },
        C.h("span", { class: "cap-filters-count", role: "status" }, on ? window.tn("%(num)s match", "%(num)s matches", shown.count || 0) : C.many(shown.total || 0, "item")));
      if (on) foot.append(C.h("button", { type: "button", class: "btn btn-ghost btn-sm", onclick: (e) => { e.stopPropagation(); closePanel(); C.setFilters({}); } }, t("Clear all")));
      // People and Places are pages for looking after them (naming and merging faces, the list of places), not ways of browsing.
      const manage = [choices.faces ? [t("People"), "#/people", "users"] : null, choices.places.length ? [t("Places"), "#/places", "map-pin"] : null].filter(Boolean);
      const manageRow = manage.length ? group(t("Manage"), ...manage.map(([label, href, iconName]) => {
        const a = C.h("a", { class: "header-filter-opt cap-manage", href }, cd.icon(iconName, "icon-sm"), label);
        a.addEventListener("click", () => closePanel());
        return a;
      })) : null;
      panel.replaceChildren(...groups.filter(Boolean), ...(manageRow ? [manageRow] : []), foot);
    }

    // Each filter set shows as a chip in the search field, like the other apps' filters; its cross takes it away.
    function drawChips() {
      form.querySelectorAll(".cap-field-chip").forEach((el) => el.remove());
      const f = shown ? shown.filters : {};
      const albumName = (uid) => (choices.albums.find((a) => a.uid === uid) || {}).name || t("Album");
      const list = [];
      if (f.q) list.push(["“" + f.q + "”", { q: "" }]);
      if (f.look) list.push([window.t("Looks like “%(text)s”", { text: f.look }), { look: "" }]);
      if (f.kind) list.push([f.kind === "video" ? t("Videos") : t("Photos"), { kind: "" }]);
      if (f.from || f.to) list.push([dateLabel(f.from, f.to), { from: "", to: "" }]);
      if (f.person) list.push([((choices.people || []).find((x) => x.uid === f.person) || {}).name || t("Person"), { person: "" }]);
      if (f.place) list.push([f.place, { place: "" }]);
      if (f.camera) list.push([f.camera, { camera: "" }]);
      if (f.album) list.push([albumName(f.album), { album: "" }]);
      if (f.favourites) list.push([t("Favourites"), { favourites: "" }]);
      if (f.shape) list.push([t((SHAPES.find(([v]) => v === f.shape) || [, f.shape])[1]), { shape: "" }]);
      if (f.folder) list.push([f.folder, { folder: "" }]);
      if (f.name) list.push([f.name, { name: "" }]);
      for (const [label, clear] of list) {
        const chip = C.h("button", { type: "button", class: "header-filter-chip cap-field-chip", title: t("Remove this filter") }, C.h("span", { class: "cap-field-chip-text" }, label), cd.icon("x"));
        chip.addEventListener("click", (e) => { e.stopPropagation(); change(clear); });
        box.closest(".search-field, .cc-search-field") ? box.closest(".search-field, .cc-search-field").before(chip) : box.before(chip);
      }
      filterButton.classList.toggle("is-on", list.length > 0);
      let badge = filterButton.querySelector("span");
      if (list.length) { if (!badge) { badge = C.h("span"); filterButton.append(badge); } badge.textContent = String(list.length); }
      else if (badge) badge.remove();
    }

    // `filters` is null off the timeline (the Filters button hides); `count` is the number of matches when filters are set.
    async function chips(filters, count, total, faces) {
      if (!filters) { shown = null; closePanel(); drawChips(); filterButton.hidden = true; return; }
      filterButton.hidden = false;
      if (!choices) {
        try { choices = await read(api.capturesChoices()); } catch (e) { choices = { years: [], places: [], cameras: [], albums: [], folders: [], people: [] }; }
      }
      choices.faces = !!faces;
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
