/* Curodav Captures search: the one box in the header, its suggestions grouped by kind (dates, places, albums, folders, file names,
   cameras), and the row of filter chips under the header. A chosen suggestion becomes a chip; the chips are the timeline's filters
   and live in the address (#/?place=…&from=…), so Back works. captures.js hands over its helpers as `C`
   ({h, get, many, filters, setFilters}). Suggestions come from /captures/data/suggest, chip choices from /captures/data/choices. */
(function () {
  "use strict";
  const KIND_ICONS = { date: "calendar", place: "map-pin", album: "images", folder: "folder", file: "file-image", camera: "camera", kind: "film" };
  const SHAPES = [["landscape", "Landscape"], ["portrait", "Portrait"], ["square", "Square"]];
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
    const box = document.getElementById("capQuery"), list = document.getElementById("capSuggest"), row = document.getElementById("capChips");
    const filterButton = document.querySelector("[data-filters]");
    let choices = null, asked = 0, active = -1, entries = [], waiting = 0;

    // ---------------------------------------------------------------- suggestions
    function close() {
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

    // ---------------------------------------------------------------- the chips
    const change = (fields) => {
      const now = C.filters();
      for (const [k, v] of Object.entries(fields)) { if (v === "" || v == null) delete now[k]; else now[k] = v; }
      C.setFilters(now);
    };
    function chip(label, icon, on, open, clear, title) {
      const el = C.h("button", { type: "button", class: "cap-chip" + (on ? " is-on" : ""), "aria-pressed": on ? "true" : "false", title: title || null },
        icon ? CCUI.icon(icon) : null, label);
      el.addEventListener("click", (e) => {
        if (on && clear && (e.target.closest(".cap-chip-x") || !open)) { clear(); return; }
        if (open) open(el); else if (clear) clear();
      });
      if (on && clear) el.append(C.h("span", { class: "cap-chip-x", "aria-label": "Clear", title: t("Clear") }, CCUI.icon("x")));
      return el;
    }
    const pickFrom = (anchor, label, options, current, key) => CCUI.menu.open({ anchor, align: "left", ariaLabel: label, find: options.length > 7 ? "Search " + label.toLowerCase() : undefined,
      entries: [{ label: t("Any"), checked: !current, onSelect: () => change({ [key]: "" }) }, null,
        ...options.map(([v, text]) => ({ label: text, checked: String(v) === String(current), onSelect: () => change({ [key]: v }) }))] });

    function chooseDates() {
      const f = C.filters(), modal = CCUI.modal.open({ title: t("Dates"), maxWidth: "420px" });
      const field = (label, value) => {
        const hidden = C.h("input", { type: "hidden", class: "dtf-value" });
        const el = C.h("div", { class: "field" }, C.h("label", {}, label), C.h("div", { class: "dtf dtf-date", "data-dtf": "date", "data-dtf-short": true, "data-dtf-week-start": "1" },
          C.h("input", { type: "text", class: "dtf-input", autocomplete: "off", spellcheck: "false", "aria-label": label }),
          C.h("button", { type: "button", class: "dtf-btn", tabindex: "-1", "aria-label": "Choose " + label.toLowerCase(), "aria-haspopup": "dialog" }, CCUI.icon("chevron-down")), hidden));
        modal.body.append(el);
        if (value && window.CCDateField) window.CCDateField.set(hidden, value);
        return hidden;
      };
      const from = field("From", f.from), to = field("To", f.to);
      const apply = () => {
        if (from.value && to.value && from.value > to.value) { CCUI.toast("The first date comes after the last one", { variant: "error" }); return; }
        modal.close();
        change({ from: from.value, to: to.value });
      };
      modal.footer.append(C.h("button", { type: "button", class: "btn outlined", onclick: () => modal.close() }, "Cancel"), C.h("div", { class: "spacer" }),
        C.h("button", { type: "button", class: "btn primary", onclick: apply }, "Show"));
      modal.body.querySelector(".dtf-input").focus();
    }
    function pickDates(anchor) {
      const f = C.filters(), year = (y) => ({ from: y + "-01-01", to: y + "-12-31" });
      CCUI.menu.open({ anchor, align: "left", ariaLabel: t("Dates"), find: choices.years.length > 5 ? "Search years" : undefined, entries: [
        { label: t("Any time"), checked: !f.from && !f.to, onSelect: () => change({ from: "", to: "" }) },
        { label: t("Choose dates…"), icon: "calendar", onSelect: chooseDates },
        null,
        ...choices.years.map((y) => ({ label: String(y), checked: f.from === year(y).from && f.to === year(y).to, onSelect: () => change(year(y)) })),
      ] });
    }

    // `filters` is null off the timeline (the row hides); `count` is the number of matches when filters are set.
    async function chips(filters, count, total) {
      if (!filters) { row.hidden = true; filterButton.hidden = true; return; }
      filterButton.hidden = false;
      if (!choices) {
        try { choices = await C.get("/captures/data/choices"); } catch (e) { choices = { years: [], places: [], cameras: [], albums: [] }; }
      }
      const f = filters, kids = [];
      const albumName = (uid) => (choices.albums.find((a) => a.uid === uid) || {}).name || "Album";
      if (f.q) kids.push(chip("“" + f.q + "”", "search", true, null, () => change({ q: "" })));
      if (f.folder) kids.push(chip(f.folder, "folder", true, null, () => change({ folder: "" }), "Folder"));
      if (f.name) kids.push(chip(f.name, "file-image", true, null, () => change({ name: "" }), "File name"));
      if (kids.length) kids.push(C.h("span", { class: "cap-chips-sep" }));
      kids.push(
        chip("Photos", "image", f.kind === "photo", null, () => change({ kind: f.kind === "photo" ? "" : "photo" })),
        chip("Videos", "film", f.kind === "video", null, () => change({ kind: f.kind === "video" ? "" : "video" })),
        chip(f.from || f.to ? dateLabel(f.from, f.to) : "Date", "calendar", !!(f.from || f.to), pickDates, () => change({ from: "", to: "" })),
        chip(f.place || "Place", "map-pin", !!f.place, (a) => pickFrom(a, "Place", choices.places.map((p) => [p, p]), f.place, "place"), () => change({ place: "" })),
        chip(f.camera || "Camera", "camera", !!f.camera, (a) => pickFrom(a, "Camera", choices.cameras.map((p) => [p, p]), f.camera, "camera"), () => change({ camera: "" })),
        chip(f.album ? albumName(f.album) : "Album", "images", !!f.album, (a) => pickFrom(a, "Album", choices.albums.map((x) => [x.uid, x.name]), f.album, "album"), () => change({ album: "" })),
        chip("Favourites", "heart", !!f.favourites, null, () => change({ favourites: f.favourites ? "" : "1" })),
        chip(f.shape ? SHAPES.find(([v]) => v === f.shape)[1] : "Shape", "crop", !!f.shape, (a) => pickFrom(a, "Shape", SHAPES, f.shape, "shape"), () => change({ shape: "" })));
      const on = Object.keys(f).length > 0;
      kids.push(C.h("span", { class: "cap-chips-count", role: "status" }, on ? (count || 0) + ((count || 0) === 1 ? " match" : " matches") : C.many(total || 0, "item")));
      row.replaceChildren(...kids);
      row.classList.toggle("has-active", on);
      row.hidden = false;
    }
    filterButton.addEventListener("click", () => {
      const open = !row.classList.contains("is-open");
      row.classList.toggle("is-open", open);
      filterButton.setAttribute("aria-pressed", String(open));
    });
    return { chips, dropChoices: () => { choices = null; } };
  }

  window.ccCapturesSearch = { setup, dateLabel };
})();
