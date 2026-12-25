/* Pineart's reading pages (5.9.1, István 2026-12-23): Articles from the feeds you follow and your Bookmarks, in Curodav's look.
   They keep no data of their own: articles, feeds and links are Feeds' (/api/v1/feeds, /api/v1/links), so the hub's Feeds page,
   the phone's Feeds and these pages show one and the same thing. Feeds' links already leave NSFW ones out.
   pineart.js routes #/articles[/all|/saved] and #/bookmarks here through window.paReader.render(root, route).
   canon: 9. Pineart, 11. Feeds */
(function () {
  "use strict";
  const { h } = cd;
  const icon = (name) => cd.icon(name);
  const t = (text, vars) => window.t(text, vars);
  const api = CurodavApi.open("pineart", { media: true });

  const TABS = [["unread", "Unread"], ["all", "All"], ["saved", "Saved"]];
  const IMPORTANCE = [["high", "High"], ["medium", "Medium"], ["low", "Low"]];
  const host = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch (e) { return url || ""; } };
  const day = (iso) => (iso ? cd.dates.fmtShort(iso, true) : "");
  const fail = (e) => cd.toast(e && e.message ? e.message : t("Something went wrong"), { variant: "error" });
  const openPage = (url) => { if (url) window.open(url, "_blank", "noopener,noreferrer"); };
  const debounce = (fn, ms) => { let timer = 0; return (...a) => { clearTimeout(timer); timer = setTimeout(() => fn(...a), ms); }; };

  // ---------------------------------------------------------------- the header
  // The view tabs sit in the header bar (canon 2.2), only while Articles is shown; two quiet tools sit beside them.
  let tabsNav = null, toolsBox = null;
  function headerParts() {
    const bar = document.querySelector(".pa-hdr .page-header-narrow");
    if (!bar) return null;
    if (!tabsNav) {
      tabsNav = h("nav", { class: "header-views pa-read-tabs", "aria-label": t("Views"), hidden: "" },
        TABS.map(([key, label]) => h("a", { class: "header-view", href: key === "unread" ? "#/articles" : "#/articles/" + key, "data-tab": key }, t(label))));
      toolsBox = h("span", { class: "pa-read-tools", hidden: "" });
      const add = bar.querySelector(".header-add");
      bar.insertBefore(tabsNav, add);
      bar.insertBefore(toolsBox, tabsNav);
    }
    return { tabsNav, toolsBox };
  }
  const toolButton = (label, name, onclick) => h("button", { type: "button", class: "icon-btn", title: t(label), "aria-label": t(label), onclick }, icon(name));
  function showHeader(route, tools) {
    const parts = headerParts();
    if (!parts) return;
    parts.tabsNav.hidden = route.view !== "articles";
    parts.tabsNav.querySelectorAll("[data-tab]").forEach((a) => {
      const on = a.dataset.tab === route.tab;
      a.classList.toggle("active", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    parts.toolsBox.hidden = !tools.length;
    parts.toolsBox.replaceChildren(...tools);
    const add = document.querySelector(".pa-hdr [data-pineart-import]");
    if (add) { const word = t(route.view === "articles" ? "Follow a feed" : "Save a link"); add.title = word; add.setAttribute("aria-label", word); }
  }
  function hideHeader() {
    if (tabsNav) tabsNav.hidden = true;
    if (toolsBox) { toolsBox.hidden = true; toolsBox.replaceChildren(); }
    const add = document.querySelector(".pa-hdr [data-pineart-import]");
    if (add) { add.title = t("Add"); add.setAttribute("aria-label", t("Add")); }
  }

  // The page: a centred column, and a hidden field the header's search writes into (header_bar's `mirror`).
  function page(root, onWords) {
    const field = h("input", { type: "search", "aria-label": t("Search"), tabindex: "-1" });
    field.addEventListener("input", debounce(() => onWords(field.value.trim()), 200));
    const list = h("div", { class: "pa-read-list" });
    root.replaceChildren(h("section", { class: "view active pa-read" }, h("div", { class: "search-row", hidden: "" }, field), list));
    const words = document.querySelector(".pa-hdr [data-header-search]");
    if (words) words.value = "";
    return list;
  }

  // ---------------------------------------------------------------- articles
  function articleMenu(item, redraw) {
    return [
      { label: t("Open page"), icon: "external-link", onSelect: () => { openPage(item.link); mark(item, { read: true }, redraw); } },
      { label: t(item.starred ? "Remove from Saved" : "Save"), icon: "star", onSelect: () => mark(item, { starred: !item.starred }, redraw) },
      { label: t(item.read ? "Mark as unread" : "Mark as read"), icon: "check", onSelect: () => mark(item, { read: !item.read }, redraw) },
    ];
  }
  async function mark(item, change, redraw) {
    try { Object.assign(item, await api.markFeedItem({ uid: item.uid }, change)); redraw(item); } catch (e) { fail(e); }
  }
  // An article opens as a reading window (canon 2.1, a writing or reading page): its first lines, and the page itself one press away.
  function openArticle(item, redraw) {
    if (!item.read) mark(item, { read: true }, redraw);
    const facts = [item.source_title, item.author, day(item.published)].filter(Boolean).join(" · ");
    const w = cd.window({ kind: "reader", title: item.title || host(item.link), menu: articleMenu(item, redraw).slice(1), cancel: false,
      body: [h("div", { class: "pa-read-article" }, h("div", { class: "pa-read-facts" }, facts), item.summary ? h("p", {}, item.summary) : null)],
      done: t("Open page"), doneIcon: "external-link", submit: () => { openPage(item.link); return true; } });
    return w;
  }
  function articleRow(item, redraw) {
    const row = h("div", { class: "pa-read-row" + (item.read ? " is-read" : ""), "data-uid": item.uid });
    const paint = () => {
      row.classList.toggle("is-read", !!item.read);
      row.replaceChildren(
        h("button", { type: "button", class: "pa-read-main", onclick: () => openArticle(item, (x) => { redraw(x); paint(); }) },
          h("span", { class: "pa-read-meta" }, item.starred ? icon("star") : null, [item.source_title, day(item.published)].filter(Boolean).join(" · ")),
          h("span", { class: "pa-read-title" }, item.title || host(item.link)),
          item.summary ? h("span", { class: "pa-read-sub" }, item.summary) : null),
        h("button", { type: "button", class: "icon-btn pa-read-more", title: t("More"), "aria-label": t("More"), "aria-haspopup": "true",
          onclick: (e) => cd.menu(e.currentTarget, articleMenu(item, (x) => { redraw(x); paint(); })) }, icon("more")));
    };
    paint();
    cd.contextMenu(row, () => articleMenu(item, (x) => { redraw(x); paint(); }));
    return row;
  }
  function renderArticles(root, route) {
    let words = "", next = "", turn = 0, loading = false;
    const list = page(root, (w) => { words = w; load(true); });
    const end = h("div", { class: "pa-read-end" });
    const watch = new IntersectionObserver((seen) => { if (seen[0].isIntersecting && next && !loading) load(false); }, { rootMargin: "600px" });
    // A row that leaves its tab (read in Unread, unsaved in Saved) stays until the page is drawn again, so nothing jumps under the pointer.
    const redraw = () => {};
    async function load(fresh) {
      const mine = ++turn;
      loading = true;
      try {
        const got = await api.listFeedItems({ state: route.tab === "saved" ? "starred" : route.tab, q: words, before: fresh ? "" : next, limit: 50 });
        if (mine !== turn) return;
        next = got.next || "";
        if (fresh) list.replaceChildren();
        if (fresh && !got.items.length) {
          list.append(cd("empty", { icon: route.tab === "saved" ? "star" : "rss",
            title: t(words ? "Nothing found" : route.tab === "unread" ? "All read" : route.tab === "saved" ? "Nothing saved yet" : "No articles yet") }));
          return;
        }
        list.append(...got.items.map((item) => articleRow(item, redraw)));
        list.append(end);
        if (next) watch.observe(end); else watch.unobserve(end);
      } catch (e) {
        if (mine === turn) list.replaceChildren(cd("empty", { icon: "rss", title: e.message || t("Something went wrong") }));
      } finally { if (mine === turn) loading = false; }
    }
    const defs = [["Your feeds", "list", () => feedsWindow(() => load(true))]];
    if (route.tab === "unread") defs.push(["Mark all as read", "check", async () => {
      try { const got = await api.markFeedsRead({}); cd.toast(t("%(n)s marked as read", { n: got.marked })); load(true); } catch (e) { fail(e); }
    }]);
    const tools = defs.map((d) => toolButton(...d));
    showHeader(route, tools);
    // On a phone the header is one row (canon 2.2), so the tabs and the two tools sit at the top of the page instead.
    list.before(h("div", { class: "pa-read-phone-bar" },
      h("nav", { class: "pa-read-phone-tabs", "aria-label": t("Views") }, TABS.map(([key, label]) => h("a", { href: key === "unread" ? "#/articles" : "#/articles/" + key,
        class: key === route.tab ? "active" : "", "aria-current": key === route.tab ? "page" : null }, t(label)))),
      defs.map((d) => toolButton(...d))));
    load(true);
    return () => { turn++; watch.disconnect(); };
  }

  // ---------------------------------------------------------------- feeds
  const input = (name, label, value, type = "text") => h("input", { type, name, value: value || "", "aria-label": t(label), autocomplete: "off" });
  const importanceChoice = (value) => cd("choice", { mode: "single", name: "importance", label: t("Importance"), value: value || "medium",
    options: IMPORTANCE.map(([v, label]) => ({ value: v, label: t(label) })) });
  async function followWindow(done) {
    const url = input("url", "Address", "", "url"), keyword = input("keyword", "Keyword", ""), importance = importanceChoice("medium");
    const w = cd.window({ kind: "new", title: t("Follow a feed"), done: t("Follow"),
      body: [cd.rows(null, cd.openRow("rss", t("Address"), url), cd.openRow("tag", t("Keyword"), keyword), cd.openRow("flag", t("Importance"), importance))],
      submit: async () => {
        if (!url.value.trim()) { cd.toast(t("The address is missing"), { variant: "error" }); return false; }
        try {
          const made = await api.addFeed({ url: url.value.trim(), keyword: keyword.value.trim(), importance: importance.value || "medium" });
          cd.toast(t("Following %(name)s", { name: made.title || host(made.url) }));
          return made;
        } catch (e) { fail(e); return false; }
      } });
    if (await w.result) done();
  }
  // One window lists the feeds; a feed's ⋯ refreshes, changes or stops following it.
  async function feedsWindow(changed) {
    const box = h("div", { class: "vi-rows pa-read-feeds" });
    const w = cd.window({ kind: "view", title: t("Your feeds"), body: [box], done: t("Done"), cancel: false });
    const draw = async () => {
      let feeds = [];
      try { feeds = (await api.listFeeds()).items; } catch (e) { fail(e); }
      if (!feeds.length) { box.replaceChildren(cd("empty", { icon: "rss", title: t("No feeds yet") })); return; }
      box.replaceChildren(...feeds.map((f) => {
        const menu = [
          { label: t("Refresh"), icon: "rss", onSelect: async () => { try { const got = await api.refreshFeed({ uid: f.uid }); cd.toast(t("%(n)s new", { n: got.added })); draw(); changed(); } catch (e) { fail(e); } } },
          { label: t("Edit"), icon: "pencil", onSelect: () => feedWindow(f, () => { draw(); changed(); }) },
          null,
          { label: t("Stop following"), icon: "trash-2", danger: true, onSelect: async () => {
            if (!(await cd.confirm(t("Stop following %(name)s?", { name: f.title || host(f.url) }), { confirmLabel: t("Stop following") }))) return;
            try { await api.deleteFeed({ uid: f.uid }); draw(); changed(); } catch (e) { fail(e); }
          } },
        ];
        const more = h("button", { type: "button", class: "icon-btn", title: t("More"), "aria-label": t("More"), "aria-haspopup": "true", onclick: (e) => cd.menu(e.currentTarget, menu) }, icon("more"));
        const row = h("div", { class: "vi-row pa-read-feed" },
          h("span", { class: "vi-k" }, icon("rss"), h("span", { class: "pa-read-feed-name" }, f.title || host(f.url))),
          h("span", { class: "pa-read-feed-facts" }, [f.keyword, f.unread ? t("%(n)s unread", { n: f.unread }) : "", f.last_error ? t("Not reached") : ""].filter(Boolean).join(" · ")), more);
        cd.contextMenu(row, menu);
        return row;
      }));
    };
    draw();
    await w.result;
  }
  // A feed's own details save one by one, as every View window's rows (canon 2.4).
  function feedWindow(f, changed) {
    const save = (key) => async (value) => { const got = await api.changeFeed({ uid: f.uid }, { [key]: value }); Object.assign(f, got); changed(); return got[key]; };
    const rows = cd("inspector");
    rows.add({ key: "title", icon: "type", label: t("Name"), value: f.title, edit: "text", save: save("title") });
    rows.add({ key: "keyword", icon: "tag", label: t("Keyword"), value: f.keyword, empty: t("Add a keyword"), edit: "text", save: save("keyword") });
    rows.add({ key: "importance", icon: "flag", label: t("Importance"), value: f.importance, show: (v) => t((IMPORTANCE.find(([k]) => k === v) || [v, v])[1]), edit: "choice", choices: IMPORTANCE.map(([v, label]) => [v, t(label)]), save: save("importance") });
    rows.add({ key: "keep_limit", icon: "list", label: t("Articles kept"), value: f.keep_limit, edit: "number", save: save("keep_limit") });
    cd.window({ kind: "view", title: f.title || host(f.url), body: [h("div", { class: "vi-group" }, rows)], done: t("Done"), cancel: false });
  }

  // ---------------------------------------------------------------- bookmarks
  const keywordsOf = (text) => String(text || "").split(",").map((k) => k.trim()).filter(Boolean);
  function linkMenu(link, changed) {
    return [
      { label: t("Open page"), icon: "external-link", onSelect: () => openPage(link.url) },
      { label: t("Edit"), icon: "pencil", onSelect: () => linkWindow(link, changed) },
      null,
      { label: t("Delete"), icon: "trash-2", danger: true, onSelect: async () => {
        if (!(await cd.confirm(t("Delete this bookmark?"), { confirmLabel: t("Delete") }))) return;
        try { await api.deleteLink({ uid: link.uid }); changed(); } catch (e) { fail(e); }
      } },
    ];
  }
  function linkWindow(link, changed) {
    const save = (key, out = (v) => v) => async (value) => { const got = await api.changeLink({ uid: link.uid }, { [key]: out(value) }); Object.assign(link, got); changed(); return key === "keywords" ? got.keywords.join(", ") : got[key]; };
    const rows = cd("inspector");
    rows.add({ key: "title", icon: "type", label: t("Title"), value: link.title, edit: "text", save: save("title") });
    rows.add({ key: "url", icon: "link", label: t("Address"), value: link.url, edit: "text", save: save("url") });
    rows.add({ key: "keywords", icon: "tag", label: t("Keywords"), value: link.keywords.join(", "), empty: t("Add a keyword"), edit: "text", save: save("keywords", keywordsOf) });
    rows.add({ key: "note", icon: "align-left", label: t("Note"), value: link.note, empty: t("Add a note"), edit: "long", save: save("note") });
    cd.window({ kind: "view", title: link.title || host(link.url), body: [h("div", { class: "vi-group" }, rows)], done: t("Done"), cancel: false,
      menu: linkMenu(link, changed).filter((x) => !x || x.label !== t("Edit")) });
  }
  async function saveLinkWindow(done) {
    const url = input("url", "Address", "", "url"), title = input("title", "Title", ""), keywords = input("keywords", "Keywords", "");
    const w = cd.window({ kind: "new", title: t("Save a link"), done: t("Save"),
      body: [cd.rows(null, cd.openRow("link", t("Address"), url), cd.openRow("type", t("Title"), title), cd.openRow("tag", t("Keywords"), keywords))],
      submit: async () => {
        if (!url.value.trim()) { cd.toast(t("The address is missing"), { variant: "error" }); return false; }
        try { return await api.createLink({ url: url.value.trim(), title: title.value.trim(), keywords: keywordsOf(keywords.value) }); } catch (e) { fail(e); return false; }
      } });
    if (await w.result) done();
  }
  // Bookmarks are a plain table, as Curodav's other lists (István 2026-12-23: "a table, drop covers"): the title opens the page,
  // then the site, the keywords as pills and the day it was saved; newest first. A click elsewhere on a row opens its window.
  // Several at once (István 2026-12-24): tick the box, Ctrl- or Shift-click a row, or Ctrl+A; a bar at the foot then adds or
  // removes a keyword, or deletes them, as Sound's song lists do.
  function linkRow(link, i, sel, changed) {
    const menu = () => (sel.size() ? sel.menu() : linkMenu(link, changed));
    const row = h("tr", { class: "pa-bm-row", "data-i": i },
      h("td", { class: "col-select" }, h("input", { type: "checkbox", class: "pa-bm-pick", "aria-label": t("Select") })),
      h("td", { class: "pa-bm-title" },
        h("a", { href: link.url, target: "_blank", rel: "noopener noreferrer" }, link.title || host(link.url)),
        link.note ? h("span", { class: "pa-bm-note" }, link.note) : null),
      h("td", { class: "pa-bm-site col-opt-2" }, host(link.url)),
      h("td", { class: "pa-bm-keys col-opt-1" }, link.keywords.map((k) => cd.pill(k, { icon: "tag" }))),
      h("td", { class: "pa-bm-day col-opt-2" }, day(link.created_at)),
      h("td", { class: "pa-bm-act" },
        h("button", { type: "button", class: "icon-btn pa-bm-more cd-table-more", title: t("More"), "aria-label": t("More"), "aria-haspopup": "true", onclick: (e) => cd.menu(e.currentTarget, menu()) }, icon("more"))));
    cd.contextMenu(row, menu);
    return row;
  }
  // One keyword asked in a small window; resolves to the word, or "" when left.
  async function askKeyword(title) {
    const word = input("keyword", "Keyword", "");
    const w = cd.window({ kind: "new", title, done: t("Apply"), body: [cd.rows(null, cd.openRow("tag", t("Keyword"), word))],
      submit: () => word.value.trim() || false });
    return (await w.result) || "";
  }
  function selection(table, bar, links, changed) {
    const chosen = new Set();
    let last = -1;
    const picked = () => [...chosen].sort((a, b) => a - b).map((i) => links()[i]).filter(Boolean);
    async function each(list, work, done) {
      let failed = 0;
      for (const link of list) { try { await work(link); } catch (e) { failed++; } }
      clear();
      changed();
      if (failed) cd.toast(t("%(n)s could not be changed", { n: failed }), { variant: "error" }); else cd.toast(done);
    }
    const setKeywords = (link, words) => api.changeLink({ uid: link.uid }, { keywords: words });
    async function addKeyword() {
      const word = await askKeyword(t("Add a keyword"));
      if (!word) return;
      const list = picked();
      await each(list.filter((l) => !l.keywords.some((k) => k.toLowerCase() === word.toLowerCase())), (l) => setKeywords(l, l.keywords.concat(word)), t("Added %(name)s", { name: word }));
    }
    function removeKeyword(anchor) {
      const words = [...new Set(picked().flatMap((l) => l.keywords))].sort((a, b) => a.localeCompare(b));
      if (!words.length) { cd.toast(t("These have no keywords")); return; }
      cd.menu(anchor, words.map((word) => ({ label: word, icon: "tag", onSelect: () => each(picked().filter((l) => l.keywords.includes(word)),
        (l) => setKeywords(l, l.keywords.filter((k) => k !== word)), t("Removed %(name)s", { name: word })) })));
    }
    async function remove() {
      const list = picked();
      if (!(await cd.confirm(t("Delete %(n)s bookmarks?", { n: list.length }), { confirmLabel: t("Delete") }))) return;
      await each(list, (l) => api.deleteLink({ uid: l.uid }), t("%(n)s deleted", { n: list.length }));
    }
    const actions = () => [
      ["Add a keyword", "tag", addKeyword],
      ["Remove a keyword", "x", (b) => removeKeyword(b)],
      ["Delete", "trash-2", remove],
    ];
    const act = (label, name, work) => h("button", { type: "button", class: "btn ghost btn-sm", title: t(label), "aria-label": t(label), onclick: (e) => work(e.currentTarget) }, icon(name), h("span", null, t(label)));
    function paint() {
      table.classList.toggle("choosing", chosen.size > 0);
      table.querySelectorAll("tr[data-i]").forEach((row) => {
        const on = chosen.has(Number(row.dataset.i));
        row.classList.toggle("is-selected", on);
        row.querySelector(".pa-bm-pick").checked = on;
      });
      const all = table.querySelector(".pa-bm-pick-all");
      if (all) { all.checked = chosen.size > 0 && chosen.size === links().length; all.indeterminate = chosen.size > 0 && !all.checked; }
      bar.hidden = !chosen.size;
      if (!chosen.size) { bar.replaceChildren(); last = -1; return; }
      bar.replaceChildren(h("span", { class: "pa-sel-count" }, t("%(n)s selected", { n: chosen.size })),
        ...actions().map(([label, name, work]) => act(label, name, work)),
        act("Select all", "check-square", selectAll), act("Done", "x", clear));
    }
    const clear = () => { chosen.clear(); paint(); };
    const selectAll = () => { links().forEach((_, i) => chosen.add(i)); paint(); };
    function toggle(i, range) {
      if (range && last >= 0) { for (let k = Math.min(last, i); k <= Math.max(last, i); k++) chosen.add(k); }
      else if (chosen.has(i)) chosen.delete(i);
      else chosen.add(i);
      last = i;
      paint();
    }
    // Before the row's link and buttons see the click: a tick, a modified click or any click while choosing picks the row;
    // a plain click off the title opens the bookmark's window.
    table.addEventListener("click", (e) => {
      if (e.target.closest(".pa-bm-pick-all")) { if (chosen.size === links().length) clear(); else selectAll(); return; }
      const row = e.target.closest("tr[data-i]");
      if (!row) return;
      const i = Number(row.dataset.i), box = e.target.closest(".pa-bm-pick");
      if (box || e.ctrlKey || e.metaKey || e.shiftKey || (chosen.size && !e.target.closest(".icon-btn"))) {
        // A box ticks itself (a prevented click would undo the tick after paint() set it); a link must not open.
        if (!box) e.preventDefault();
        e.stopPropagation();
        toggle(i, e.shiftKey);
        return;
      }
      if (!e.target.closest("a, button")) linkWindow(links()[i], changed);
    }, true);
    table.addEventListener("mousedown", (e) => { if (e.shiftKey && e.target.closest("tr[data-i]")) e.preventDefault(); });
    const keys = (e) => {
      if (!table.isConnected) { document.removeEventListener("keydown", keys); return; }
      if ((e.target.closest && e.target.closest("input:not([type=checkbox]), textarea, [contenteditable]")) || document.querySelector("cd-window.is-open, dialog[open]")) return;
      if (e.key === "Escape" && chosen.size) clear();
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && links().length) { e.preventDefault(); selectAll(); }
    };
    document.addEventListener("keydown", keys);
    return {
      size: () => chosen.size,
      menu: () => actions().map(([label, name, work]) => ({ label: t(label), icon: name, danger: name === "trash-2", onSelect: () => work(bar) })),
      stop: () => { chosen.clear(); bar.hidden = true; bar.replaceChildren(); document.removeEventListener("keydown", keys); },
    };
  }
  // In NSFW mode the links Feeds leaves out come from the collection, shaped as Feeds' links.
  async function hiddenLinks(shown, words) {
    if (!window.paArt || !window.paArt.nsfw()) return [];
    const have = new Set(shown.map((l) => l.uid)), w = words.toLowerCase();
    return (await window.paArt.hiddenLinks()).filter((l) => !have.has(l.uid))
      .map((l) => ({ uid: l.uid, url: l.url, title: l.title, keywords: l.group_name ? [l.group_name] : [], note: l.description || "", created_at: l.created_at || "" }))
      .filter((l) => !w || (l.title + " " + l.url + " " + l.keywords.join(" ")).toLowerCase().includes(w));
  }
  function renderBookmarks(root, route) {
    let words = "", turn = 0, shown = [], sel = null;
    const list = page(root, (w) => { words = w; draw(); });
    list.closest(".pa-read").classList.add("is-wide");
    const bar = h("div", { class: "pa-selection", role: "toolbar", "aria-label": t("Selected bookmarks"), hidden: "" });
    list.after(bar);
    async function draw() {
      const mine = ++turn;
      let links;
      try {
        links = (await api.listLinks({ q: words })).items;
        links = links.concat(await hiddenLinks(links, words));
      } catch (e) { if (mine === turn) list.replaceChildren(cd("empty", { icon: "bookmark", title: e.message })); return; }
      if (mine !== turn) return;
      if (window.paArt) window.paArt.changed();
      if (sel) sel.stop();
      shown = links;
      if (!links.length) { list.replaceChildren(cd("empty", { icon: "bookmark", title: t(words ? "Nothing found" : "No bookmarks yet") })); return; }
      const table = h("table", { class: "cd-table pa-bm-table" },
        h("thead", null, h("tr", null,
          h("th", { class: "col-select" }, h("input", { type: "checkbox", class: "pa-bm-pick-all", "aria-label": t("Select all") })),
          h("th", null, t("Title")), h("th", { class: "col-opt-2" }, t("Site")), h("th", { class: "col-opt-1" }, t("Keywords")),
          h("th", { class: "col-opt-2" }, t("Saved")), h("th", { "aria-label": t("Actions") }))));
      sel = selection(table, bar, () => shown, draw);
      table.append(h("tbody", null, links.map((link, i) => linkRow(link, i, sel, draw))));
      list.replaceChildren(h("div", { class: "table-responsive" }, table));
    }
    showHeader(route, []);
    draw();
    adding = () => saveLinkWindow(draw);
    return () => { turn++; if (sel) sel.stop(); bar.remove(); };
  }


  // ---------------------------------------------------------------- wiring
  // The header's one + follows a feed on Articles and saves a link on Bookmarks; elsewhere it adds pictures, as before.
  let adding = null;
  document.addEventListener("click", (e) => {
    const add = e.target.closest && e.target.closest(".pa-hdr [data-pineart-import]");
    if (!add || !adding) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    adding();
  }, true);

  window.paReader = {
    render(root, route) {
      const stop = route.view === "articles" ? renderArticles(root, route) : renderBookmarks(root, route);
      if (route.view === "articles") adding = () => followWindow(() => { location.hash = location.hash; window.dispatchEvent(new HashChangeEvent("hashchange")); });
      return () => { stop(); adding = null; hideHeader(); };
    },
  };
})();
