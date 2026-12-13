/* Sound's Filters (István, 2026-12-13: every page has filters and search). The header's Filters button opens one panel
   whose groups fit the page: the songs every page draws from (genre, decade, country, language, liked) and the page's
   own order. Each filter set shows as a chip in the search field; its cross takes it away. The search field searches
   the list of the page it is on (sound.js). */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon } = S;
  const t = (s) => window.t(s);
  const button = document.querySelector("[data-snd-filters]"), form = button && button.closest("[data-header-form]");
  const bar = button && button.closest(".header-bar"), panel = bar && bar.querySelector("[data-header-filters-panel]");
  if (!button || !panel) return;
  const KEY = "cc-sound-filters";
  let f = {};
  try { f = JSON.parse(sessionStorage.getItem(KEY) || "{}") || {}; } catch (e) { f = {}; }
  const decade = (song) => { const y = parseInt((song.date || "").slice(0, 4), 10); return y ? String(Math.floor(y / 10) * 10) : ""; };
  S.keep = (song) => (!f.genre || S.genreList(song).includes(f.genre)) && (!f.decade || decade(song) === f.decade)
    && (!f.country || song.country === f.country) && (!f.language || song.language === f.language) && (!f.liked || !!song.favourite);
  S.filtersOn = () => Object.keys(f).length > 0;
  // Pages without a list of their own have nothing to filter; Library care keeps its own views.
  const BARE = ["settings", "stats", "lyrics", "care"];
  const ORDER_OF = { songs: "songs", liked: "songs", genre: "songs", search: "songs", albums: "albums", artists: "artists", genres: "genres", artist: "disco" };
  const ORDER_NAMES = {
    songs: [["title", "Title"], ["artist", "Artist"], ["added", "Newest added"], ["plays", "Most played"]],
    albums: [["artist", "Artist"], ["name", "Name"], ["year", "Year"], ["added", "Newest added"]],
    artists: [["name", "Name"], ["plays", "Most played"]],
    genres: [["name", "Name"], ["songs", "Most songs"]],
    disco: [["all", "Everything"], ["albums", "Albums"], ["singles", "Singles and EPs"]],
  };

  function change(fields) {
    for (const [k, v] of Object.entries(fields)) { if (v === "" || v == null || v === false) delete f[k]; else f[k] = v; }
    try { sessionStorage.setItem(KEY, JSON.stringify(f)); } catch (e) { /* storage blocked */ }
    S.chosen.clear();
    S.render();
    paint();
  }
  const opt = (label, on, onClick) => {
    const b = h("button", { type: "button", class: "header-filter-opt", "aria-pressed": on ? "true" : "false" }, label);
    b.addEventListener("click", (e) => { e.stopPropagation(); onClick(b); });
    return b;
  };
  const group = (label, ...options) => h("div", { class: "header-filters-group" }, h("div", { class: "header-filters-label" }, label), h("div", { class: "header-filters-options" }, ...options));
  const pickFrom = (anchor, label, list, current, key) => S.openMenu(anchor, [[t("Any"), () => change({ [key]: "" }), { checked: !current }], null,
    ...list.map(([v, text]) => [text, () => change({ [key]: v }), { checked: v === current }])], undefined, undefined, list.length > 7 ? t("Search") : undefined);
  // A short list shows every choice; a long one a button that opens a searchable menu.
  const choice = (label, list, current, key) => (!list.length && !current ? null : list.length <= 6
    ? group(label, opt(t("Any"), !current, () => change({ [key]: "" })), ...list.map(([v, text]) => opt(text, v === current, () => change({ [key]: v }))))
    : group(label, opt(current ? (list.find(([v]) => v === current) || [, current])[1] : t("Any"), !!current, (b) => pickFrom(b, label, list, current, key))));
  const distinct = (get, name) => [...new Set(S.library().tracks.map(get).filter(Boolean))].map((v) => [v, name ? name(v) : v]).sort((a, b) => a[1].localeCompare(b[1]));

  function drawPanel() {
    const page = S.route().name, kind = ORDER_OF[page];
    const groups = [
      choice(t("Genre"), [...new Set(S.library().tracks.flatMap(S.genreList))].map((g) => [g, g]).sort((a, b) => a[1].localeCompare(b[1])), f.genre, "genre"),
      choice(t("Decade"), distinct(decade, (d) => d + "s").sort((a, b) => b[0].localeCompare(a[0])), f.decade, "decade"),
      choice(t("Country"), distinct((s) => s.country, (c) => S.codeName("country", c)), f.country, "country"),
      choice(t("Language"), distinct((s) => s.language, (c) => S.codeName("language", c)), f.language, "language"),
      group(t("Liked"), opt(t("All"), !f.liked, () => change({ liked: "" })), opt(t("Liked only"), !!f.liked, () => change({ liked: "1" }))),
      kind ? group(kind === "disco" ? t("Discography") : t("Order"), ...ORDER_NAMES[kind].map(([v, text]) => opt(t(text), S.sorts[kind] === v, () => { S.sorts[kind] = v; S.render(); drawPanel(); }))) : null,
    ];
    const foot = h("div", { class: "header-filters-foot" });
    if (S.filtersOn()) foot.append(h("button", { type: "button", class: "btn btn-ghost btn-sm btn-keep-label", onclick: (e) => { e.stopPropagation(); f = {}; change({}); drawPanel(); } }, t("Clear all")));
    foot.append(h("span", { class: "spacer" }), h("button", { type: "button", class: "btn btn-sm primary btn-keep-label", onclick: (e) => { e.stopPropagation(); close(); } }, t("Done")));
    panel.replaceChildren(...groups.filter(Boolean), foot);
  }
  function close() {
    if (panel.hidden) return;
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }
  function open() {
    S.closeMenu();
    document.dispatchEvent(new CustomEvent("cc-floating-open", { detail: panel }));
    drawPanel();
    const r = form.getBoundingClientRect(), width = Math.min(460, window.innerWidth - 16);
    panel.style.width = width + "px";
    panel.style.top = Math.round(r.bottom + 6) + "px";
    panel.style.left = Math.round(Math.max(8, Math.min(r.left, window.innerWidth - width - 8))) + "px";
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
  }
  // The chips in the field, the badge on the button, and the button only where the page has a list.
  function paint() {
    form.querySelectorAll(".snd-field-chip").forEach((el) => el.remove());
    const field = form.querySelector("[data-search]"), at = field.closest(".search-field, .cc-search-field") || field;
    const chips = [];
    if (f.genre) chips.push([f.genre, "genre"]);
    if (f.decade) chips.push([f.decade + "s", "decade"]);
    if (f.country) chips.push([S.codeName("country", f.country), "country"]);
    if (f.language) chips.push([S.codeName("language", f.language), "language"]);
    if (f.liked) chips.push([t("Liked only"), "liked"]);
    const bare = BARE.includes(S.route().name);
    for (const [label, key] of bare ? [] : chips) {
      const chip = h("button", { type: "button", class: "header-filter-chip snd-field-chip", title: t("Remove this filter") }, label, icon("x"));
      chip.addEventListener("click", (e) => { e.stopPropagation(); change({ [key]: "" }); });
      at.before(chip);
    }
    button.hidden = bare;
    if (bare) close();
    button.classList.toggle("is-on", chips.length > 0);
    let badge = button.querySelector("span");
    if (chips.length) { if (!badge) { badge = h("span", {}); button.append(badge); } badge.textContent = String(chips.length); } else if (badge) badge.remove();
    if (!panel.hidden) drawPanel();
  }
  button.setAttribute("aria-haspopup", "dialog");
  button.setAttribute("aria-expanded", "false");
  button.addEventListener("click", (e) => { e.stopPropagation(); if (panel.hidden) open(); else close(); });
  document.addEventListener("click", (e) => { if (!panel.hidden && !panel.contains(e.target) && !e.target.closest(".snd-menu, .action-menu-panel, [role=menu]")) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) { close(); button.focus(); } });
  window.addEventListener("resize", close);
  window.addEventListener("hashchange", () => { close(); paint(); });
  paint();
  if (S.filtersOn() && S.library().tracks.length) S.render();
})();
