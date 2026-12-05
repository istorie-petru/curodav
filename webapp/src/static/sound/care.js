/* Library care, built from Curodav's own parts: tabs, tables with tick boxes and a bulk bar, right-click and ⋮ menus,
   rename in place, windows for longer work, and an Undo on every change. "To review" collects what is proposed. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, views, toast, empty, many, clock } = S;
  const SECTIONS = [["", "To review"], ["duplicates", "Duplicates"], ["genres", "Genres"], ["artists", "Artists"], ["lyrics", "Lyrics"],
    ["albums", "Albums"], ["names", "File names"], ["changes", "History and bin"]];
  const q = (s) => "“" + s + "”";

  async function ask(url, body) {
    const resp = await fetch("/sound/care" + url, body === undefined ? { headers: { Accept: "application/json" } }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const found = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(found.detail || "The server answered " + resp.status);
    return found;
  }
  const failed = (e) => toast(e.message, { variant: "error" });
  const confirm = (message, label, work) => window.ccConfirmSheet({ message, confirmLabel: label, onConfirm: () => work().catch(failed) });
  const btn = (label, name, work, cls) => h("button", { type: "button", class: cls || "btn", onclick: async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    try { await work(b); } catch (error) { failed(error); } finally { b.disabled = false; }
  } }, name ? icon(name) : null, " " + label);
  const menuButton = (label, name, entries) => h("button", { type: "button", class: "btn", "aria-haspopup": "true", onclick: (e) => S.openMenu(e.currentTarget, entries()) },
    icon(name), " " + label + " ", icon("chevron-down"));
  const toolbar = (...kids) => h("div", { class: "snd-care-toolbar" }, ...kids.filter(Boolean));
  const spacer = () => h("span", { class: "spacer" });
  const hint = (text) => h("p", { class: "snd-care-hint" }, text);
  const pill = (label, color) => h("span", { class: "cell-tag tag-" + color }, label);
  const search = (label, t) => {
    const field = h("input", { type: "text", "aria-label": label, autocomplete: "off", spellcheck: "false" });
    field.addEventListener("input", () => t.filter(field.value));
    return h("span", { class: "search-field snd-care-search" }, icon("search"), field);
  };

  // After the files changed: read the music again, draw the page anew, and offer to put it back.
  async function applied(message) {
    await S.load();
    S.render();
    const last = (await ask("/changes").catch(() => ({ changes: [] }))).changes[0];
    toast(message, last && last.undo ? { actionLabel: "Undo", onAction: () => undo(last.batch) } : {});
  }
  async function undo(batch) {
    try {
      const got = await ask("/changes/" + batch + "/undo", {});
      await S.load();
      S.render();
      toast(many(got.undone, "file") + " put back" + (got.failed ? ", " + got.failed + " could not be" : ""));
    } catch (e) { failed(e); }
  }

  // ---------------------------------------------------------------- a window, as Curodav's
  function win({ title, body, primary, secondary = [], wide, onClose }) {
    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      overlay.remove();
      document.removeEventListener("keydown", keys, true);
      if (onClose) onClose();
    };
    const keys = (e) => { if (e.key === "Escape" && !document.querySelector(".snd-menu")) { e.stopPropagation(); close(); } };
    const go = primary ? h("button", { type: "button", class: "btn primary", onclick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      try { if ((await primary.work()) !== false) close(); } catch (error) { failed(error); } finally { b.disabled = false; }
    } }, icon(primary.icon || "check"), " " + primary.label) : null;
    const box = h("div", { class: "modal-body" }, ...body.filter(Boolean));
    const overlay = h("div", { class: "modal-overlay is-open snd-care-window", onclick: (e) => { if (e.target === overlay) close(); } },
      h("div", { class: "modal" + (wide ? " is-wide" : ""), role: "dialog", "aria-modal": "true", "aria-label": title },
        h("div", { class: "modal-header" }, h("h1", {}, title)),
        h("button", { type: "button", class: "icon-btn snd-care-close", title: "Close", "aria-label": "Close", onclick: close }, icon("x")),
        box,
        h("div", { class: "modal-footer" }, ...secondary, spacer(), h("button", { type: "button", class: "btn ghost", onclick: close }, primary ? "Cancel" : "Close"), go)));
    document.addEventListener("keydown", keys, true);
    window.addEventListener("hashchange", close, { once: true });
    document.body.append(overlay);
    return { close, body: box, go };
  }
  function prompt(title, label, value, ok, options) {
    return new Promise((resolve) => {
      const id = "snd-care-names-" + Math.random().toString(36).slice(2);
      const field = h("input", { type: "text", "aria-label": label, autocomplete: "off", list: options ? id : false });
      field.value = value || "";
      let answer = null;
      const w = win({ title, body: [h("label", { class: "field" }, h("span", {}, label), field), options ? h("datalist", { id }, options.map((o) => h("option", { value: o }))) : null],
        primary: { label: ok, work: () => { answer = field.value.trim(); if (!answer) { toast("Type a name"); return false; } } },
        onClose: () => resolve(answer) });
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") w.go.click(); });
      field.focus();
      field.select();
    });
  }

  // ---------------------------------------------------------------- a table, as the explorer's
  function table(o) {
    const chosen = new Set(), page = o.page || 300, selectable = !!(o.bulk && o.bulk.length);
    const can = (r) => !o.off || !o.off(r);
    const tracks = [selectable ? "22px" : null, ...o.cols.map((c) => c[1] || "minmax(0,1fr)"), o.menu ? "32px" : null].filter(Boolean).join(" ");
    // Set through the style object: the page allows no inline style attributes.
    const grid = (el) => { el.style.gridTemplateColumns = tracks; return el; };
    const lines = new Map();
    let query = "", drawn = 0, current = null;
    const count = h("span", { class: "book-bar-count", role: "status" });
    const bar = selectable ? h("div", { class: "book-bar snd-care-bulk", role: "toolbar", "aria-label": "Selected", hidden: true }, count,
      ...o.bulk.map(([label, name, work]) => btn(label, name, () => work(rows().filter((r) => chosen.has(r))), "btn ghost btn-sm" + (name === "trash" ? " danger" : ""))),
      h("span", { class: "book-bar-sep" }),
      h("button", { type: "button", class: "icon-btn", title: "Clear the selection", "aria-label": "Clear the selection", onclick: () => { chosen.clear(); paint(); } }, icon("x"))) : null;
    const rows = () => o.rows;
    const shown = () => o.rows.filter((r) => !query || (o.text ? o.text(r) : "").toLowerCase().includes(query));
    const all = selectable ? h("button", { type: "button", class: "explorer-check", title: "Select all", "aria-label": "Select all", onclick: () => {
      const visible = shown().filter(can), every = visible.length && visible.every((r) => chosen.has(r));
      visible.forEach((r) => (every ? chosen.delete(r) : chosen.add(r)));
      paint();
    } }, icon("check")) : null;
    const list = h("div", { class: "explorer-table snd-care-list", role: "listbox", "aria-multiselectable": selectable ? "true" : false },
      grid(h("div", { class: "explorer-thead" }, all, o.cols.map((c) => h("span", {}, c[0])), o.menu ? h("span", {}) : null)));
    const more = h("button", { type: "button", class: "btn ghost btn-sm snd-care-more", onclick: () => draw() }, "Show more");
    list.append(more);

    function focus(el, r) {
      list.querySelectorAll(".is-current").forEach((x) => x.classList.remove("is-current"));
      el.classList.add("is-current");
      current = r;
    }
    function menuAt(el, r, anchor, point) {
      const entries = o.menu(r);
      if (!entries.length) return;
      focus(el, r);
      S.openMenu(anchor, entries, undefined, point);
    }
    function rename(el, r) {
      const cell = el.querySelector(".explorer-name");
      const old = cell.textContent, field = h("input", { type: "text", class: "snd-care-rename", "aria-label": "New name" });
      field.value = old;
      cell.replaceChildren(field);
      field.focus();
      field.select();
      let finished = false;
      const finish = (save) => {
        if (finished) return;
        finished = true;
        const value = field.value.trim();
        cell.replaceChildren(h("span", { class: "explorer-item-title" }, old));
        el.focus();
        if (save && value && value !== old) o.rename(r, value);
      };
      field.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); });
      field.addEventListener("blur", () => finish(true));
      field.addEventListener("dblclick", (e) => e.stopPropagation());
    }
    function line(r) {
      const cells = o.cells(r).map((c, i) => (i === 0 ? h("span", { class: "explorer-name" }, c instanceof Node ? c : h("span", { class: "explorer-item-title", title: String(c) }, String(c)))
        : h("span", { class: "explorer-cell", title: c instanceof Node ? false : String(c) }, c instanceof Node ? c : String(c))));
      const hasMenu = o.menu && o.menu(r).length;
      const el = grid(h("div", { class: "explorer-item explorer-tr" + (can(r) ? "" : " is-off"), tabindex: 0, role: "option", "aria-selected": "false" },
        selectable ? (can(r) ? h("button", { type: "button", class: "explorer-check", "aria-label": "Select", onclick: (e) => { e.stopPropagation(); toggle(r); } }, icon("check")) : h("span", {})) : null,
        ...cells,
        o.menu ? (hasMenu ? h("button", { type: "button", class: "icon-btn", title: "Actions", "aria-label": "Actions", "aria-haspopup": "true",
          onclick: (e) => { e.stopPropagation(); menuAt(el, r, e.currentTarget); } }, icon("more")) : h("span", {})) : null));
      el.addEventListener("click", (e) => {
        if (e.target.closest("button, input")) return;
        if ((e.ctrlKey || e.metaKey) && selectable && can(r)) toggle(r); else focus(el, r);
      });
      el.addEventListener("dblclick", (e) => {
        if (e.target.closest("button, input")) return;
        if (o.rename && e.target.closest(".explorer-name")) rename(el, r);
        else if (o.open && can(r)) o.open(r);
      });
      el.addEventListener("contextmenu", (e) => {
        if (!o.menu || e.shiftKey) return;
        e.preventDefault();
        e.stopPropagation();
        menuAt(el, r, el, { x: e.clientX, y: e.clientY });
      });
      el.addEventListener("keydown", (e) => {
        if (e.target !== el) return;
        if (e.key === "Enter" && o.open && can(r)) { e.preventDefault(); o.open(r); }
        else if (e.key === "F2" && o.rename) { e.preventDefault(); rename(el, r); }
        else if (e.key === " " && selectable && can(r)) { e.preventDefault(); toggle(r); }
        else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const next = e.key === "ArrowDown" ? el.nextElementSibling : el.previousElementSibling;
          if (next && next.classList.contains("explorer-tr")) { next.focus(); focus(next, [...lines].find(([, x]) => x === next)[0]); }
        }
      });
      lines.set(r, el);
      return el;
    }
    function draw(reset) {
      if (reset) { list.querySelectorAll(".explorer-tr, .snd-care-none").forEach((x) => x.remove()); drawn = 0; }
      const items = shown();
      items.slice(drawn, drawn + page).forEach((r) => list.insertBefore(lines.get(r) || line(r), more));
      drawn = Math.min(items.length, drawn + page);
      more.hidden = drawn >= items.length;
      if (!items.length) list.insertBefore(h("div", { class: "snd-care-none" }, query ? "Nothing matches" : o.none || "Nothing here"), more);
      paint();
    }
    function toggle(r) { if (chosen.has(r)) chosen.delete(r); else chosen.add(r); paint(); }
    function paint() {
      lines.forEach((el, r) => { const on = chosen.has(r); el.classList.toggle("selected", on); el.setAttribute("aria-selected", String(on)); });
      if (all) { const visible = shown().filter(can); all.classList.toggle("is-on", visible.length > 0 && visible.every((r) => chosen.has(r))); }
      if (bar) { bar.hidden = !chosen.size; count.textContent = chosen.size + " selected"; }
    }
    draw();
    return { el: h("div", { class: "snd-care-table" }, list, bar), filter: (text) => { query = text.trim().toLowerCase(); draw(true); },
      rename: (r) => { const el = lines.get(r); if (el) rename(el, r); }, current: () => current };
  }

  // ---------------------------------------------------------------- what is proposed, and skipping it
  const SKIP = "cc-sound-care-skipped";
  const skipped = () => { try { return new Set(JSON.parse(localStorage.getItem(SKIP) || "[]")); } catch (e) { return new Set(); } };
  const skip = (key, on) => {
    const kept = skipped();
    if (on) kept.add(key); else kept.delete(key);
    try { localStorage.setItem(SKIP, JSON.stringify([...kept])); } catch (e) { /* storage blocked */ }
  };
  const setGenre = async (from, to) => {
    const got = await ask("/genres", { from, to });
    await applied(to ? many(got.changed, "song") + " now " + q(to) : "Genre removed from " + many(got.changed, "song"));
  };
  const setArtist = async (s, to) => {
    const got = await ask("/artists", { kind: s.kind, from: s.from, to });
    await applied(many(got.changed, "song") + " changed");
  };
  const proposals = {
    genre: (s) => ({ key: "genre:" + s.from.join("|") + ">" + s.to, icon: "tags", title: "Merge " + s.from.map(q).join(", ") + " into " + q(s.to),
      hint: "The same genre, spelled differently · " + many(s.songs, "song") + " change", label: "Merge", work: () => setGenre(s.from, s.to) }),
    artist: (s) => ({ key: "artist:" + s.kind + ":" + s.from.join("|") + ">" + s.to, icon: s.kind === "guests" ? "users" : "user",
      title: s.kind === "guests" ? "Keep " + q(s.to) + " as the artist of " + q(s.from[0]) : "Write " + s.from.map(q).join(", ") + " as " + q(s.to),
      hint: (s.kind === "guests" ? "The guests move to the ARTISTS tag" : "One artist, spelled differently") + " · " + many(s.ids.length, "song"),
      label: "Apply", work: () => setArtist(s, s.to) }),
    duplicate: (g) => ({ key: "dup:" + g.map((s) => s.id).sort().join(","), icon: "copy", title: g[0].title + " · " + g[0].artist,
      hint: many(g.length, "copy") + ": " + g.map((s) => s.format).join(", ") + " · keep one, the others go to the bin", label: "Review", work: () => duplicateWindow(g) }),
  };
  function proposalCard(items, title) {
    const open = items.filter((p) => !skipped().has(p.key));
    if (!open.length) return [];
    const { badge, label } = S.look;
    const card = h("div", { class: "card snd-care-proposals" }, open.map((p) => {
      const row = h("div", { class: "settings-field-row" }, badge(p.icon), label(p.title, p.hint), h("span", { class: "spacer" }),
        h("button", { type: "button", class: "btn ghost", onclick: () => { skip(p.key, true); row.remove(); if (!card.children.length) S.render(); } }, "Skip"),
        btn(p.label, p.label === "Review" ? "eye" : "check", p.work, "btn primary"));
      return row;
    }));
    return [h("div", { class: "section-row", role: "heading", "aria-level": "2" }, h("span", { class: "section-row-title" }, title), h("span", { class: "section-row-count" }, String(open.length))), card];
  }

  // ---------------------------------------------------------------- to review
  async function review(body) {
    const [dup, gen, art, lyr, alb] = await Promise.all([ask("/duplicates"), ask("/genres"), ask("/artists"), ask("/lyrics"), ask("/albums")]);
    const items = [...dup.groups.map(proposals.duplicate), ...gen.suggestions.map(proposals.genre), ...art.suggestions.map(proposals.artist)];
    const hidden = items.filter((p) => skipped().has(p.key)).length;
    const total = lyr.songs.length || 1, share = (n) => Math.round((n / total) * 100) + "%", matched = alb.albums.filter((a) => a.matched).length;
    const tile = (label, figure, sub, href) => h("a", { class: "snd-figure", href: "#/care/" + href }, h("span", { class: "snd-sub" }, label), h("strong", {}, String(figure)), h("span", { class: "snd-sub" }, sub));
    const { linkRow, group } = S.look;
    const later = [lyr.counts.none ? linkRow("mic", many(lyr.counts.none, "song") + " without lyrics", "Find them online or write them by hand", "#/care/lyrics") : null,
      alb.albums.length - matched ? linkRow("disc-3", many(alb.albums.length - matched, "album") + " not matched", "Match them on MusicBrainz for full tags and covers", "#/care/albums") : null].filter(Boolean);
    const cards = proposalCard(items, "To review");
    body.replaceChildren(...[
      h("div", { class: "snd-figures" }, tile("Duplicates", dup.groups.length, dup.groups.length === 1 ? "song with copies" : "songs with copies", "duplicates"),
        tile("Genres", gen.genres.length, gen.without ? many(gen.without, "song") + " without" : "every song has one", "genres"),
        tile("With lyrics", share(lyr.counts.synced + lyr.counts.plain), share(lyr.counts.synced) + " timed", "lyrics"),
        tile("Albums matched", matched + " of " + alb.albums.length, "on MusicBrainz", "albums")),
      ...(cards.length ? cards : [h("div", { class: "card snd-care-done" }, icon("check-circle"), h("span", {}, "Nothing to review. Proposals show here as they come up."))]),
      hidden ? h("button", { type: "button", class: "btn ghost btn-sm", onclick: () => { items.forEach((p) => skip(p.key, false)); S.render(); } }, icon("rotate-ccw"), " Show " + many(hidden, "skipped proposal")) : null,
      ...(later.length ? group("Also worth a look", ...later) : [])].filter(Boolean));
  }

  // ---------------------------------------------------------------- duplicates
  let match = { artist: true, title: true, duration: true };
  const binOthers = async (groups) => {
    let moved = 0;
    for (const g of groups) moved += (await ask("/trash", { ids: g.ids, keep: g.keep })).removed;
    await applied(many(moved, "file") + " moved to the bin");
  };
  function duplicateWindow(group) {
    let keep = group[0].id;
    const name = "keep-" + Math.random().toString(36).slice(2);
    const t = table({ rows: group, cols: [["File"], ["Format", "70px"], ["Size", "80px"], ["Length", "64px"], ["Plays", "60px"], ["Keep", "52px"]],
      cells: (s) => {
        const radio = h("input", { type: "radio", name, "aria-label": "Keep " + s.path });
        radio.checked = s.id === keep;
        radio.addEventListener("change", () => { keep = s.id; });
        return [s.path, s.format, (s.size / 1048576).toFixed(1) + " MB", clock(s.duration), String(s.plays) + (s.favourite ? " ♥" : ""), radio];
      } });
    win({ title: group[0].title + " · " + group[0].artist, wide: true,
      body: [hint("Choose the copy to keep. It takes over the playlists, plays and like of the others, which go to the bin and can be put back."), t.el],
      primary: { label: "Keep it, bin the others", icon: "check", work: () => binOthers([{ keep, ids: group.map((s) => s.id).filter((id) => id !== keep) }]) } });
  }
  async function duplicates(body) {
    const found = await ask("/duplicates?" + new URLSearchParams(match));
    const rows = found.groups.map((g) => ({ g, title: g[0].title, artist: g[0].artist }));
    const best = (rs) => rs.map(({ g }) => ({ keep: g[0].id, ids: g.slice(1).map((s) => s.id) }));
    const t = table({ rows, text: (r) => r.title + " " + r.artist, none: "No duplicates found",
      cols: [["Song"], ["Artist"], ["Copies", "70px"], ["Formats", "140px"]],
      cells: (r) => [r.title, r.artist, String(r.g.length), r.g.map((s) => s.format).join(", ")],
      open: (r) => duplicateWindow(r.g),
      menu: (r) => [["Review…", () => duplicateWindow(r.g), { icon: "eye" }], null, ["Keep the best copy", () => binOthers(best([r])).catch(failed), { icon: "check" }]],
      bulk: [["Keep the best copy", "check", (rs) => confirm("Keep the best copy of " + many(rs.length, "song") + " and move the others to the bin?", "Keep", () => binOthers(best(rs)))]] });
    body.replaceChildren(
      toolbar(search("Search duplicates", t), menuButton("Match by", "sliders-horizontal", () => [["Same artist", "artist"], ["Same title", "title"], ["Same length", "duration"]].map(([label, key]) =>
        [label, () => { match = { ...match, [key]: !match[key] }; if (!match.artist && !match.title) match.title = true; S.render(); }, { checked: match[key] }])), spacer(),
        rows.length ? btn("Keep the best of each", "check", () => confirm("Keep the best copy of all " + many(rows.length, "song") + " and move the others to the bin?", "Keep", () => binOthers(best(rows))), "btn primary") : null),
      hint("The best copy is lossless first, then the larger file. Double click a song to choose yourself."), t.el);
  }

  // ---------------------------------------------------------------- genres
  async function genres(body) {
    const found = await ask("/genres"), names = found.genres.map((g) => g.name);
    const mergeInto = async (from) => {
      const to = await prompt(from.length === 1 ? "Merge " + q(from[0]) : "Merge " + many(from.length, "genre"), "Genre to keep", from[0], "Merge", names);
      if (to) await setGenre(from, to).catch(failed);
    };
    const t = table({ rows: found.genres, text: (g) => g.name, none: "No song has a genre", cols: [["Genre"], ["Songs", "100px"]],
      cells: (g) => [g.name, many(g.songs, "song")],
      open: (g) => { location.hash = S.link("genre", g.name); },
      rename: (g, name) => setGenre([g.name], name).catch(failed),
      menu: (g) => [["Open songs", () => { location.hash = S.link("genre", g.name); }], null, ["Rename", () => t.rename(g), { key: "F2" }],
        ["Merge into…", () => mergeInto([g.name]), { icon: "git-merge" }], null, ["Delete genre", () => setGenre([g.name], "").catch(failed)]],
      bulk: [["Merge into…", "git-merge", (rs) => mergeInto(rs.map((g) => g.name))], ["Delete", "trash", (rs) => setGenre(rs.map((g) => g.name), "")]] });
    body.replaceChildren(...proposalCard(found.suggestions.map(proposals.genre), "Proposed"),
      toolbar(search("Search genres", t), h("span", { class: "snd-sub" }, many(found.genres.length, "genre") + (found.without ? " · " + many(found.without, "song") + " without" : ""))),
      t.el, hint("Double click a name to rename it. Tick several to merge them into one."));
  }

  // ---------------------------------------------------------------- artists
  async function artists(body) {
    const found = await ask("/artists");
    const t = table({ rows: found.suggestions, text: (s) => s.from.join(" ") + " " + s.to, none: "Artist names look consistent",
      cols: [["Change"], ["Kind", "120px"], ["Songs", "90px"]],
      cells: (s) => [s.from.join(", ") + " → " + s.to, pill(s.kind === "guests" ? "Guests" : "Spelling", s.kind === "guests" ? "purple" : "blue"), many(s.ids.length, "song")],
      open: (s) => setArtist(s, s.to).catch(failed),
      menu: (s) => [["Apply", () => setArtist(s, s.to).catch(failed), { icon: "check" }],
        ["Apply with another name…", async () => { const to = await prompt("Write the artist as", "Artist", s.to, "Apply"); if (to) setArtist(s, to).catch(failed); }, { icon: "pencil" }]],
      bulk: [["Apply", "check", async (rs) => {
        for (const s of rs) await ask("/artists", { kind: s.kind, from: s.from, to: s.to });
        await applied(many(rs.length, "change") + " applied; History has each one");
      }]] });
    body.replaceChildren(toolbar(search("Search artists", t)),
      hint("Spelling: one artist written several ways. Guests: songs whose artist also names guests; the guests move to the ARTISTS tag."), t.el);
  }

  // ---------------------------------------------------------------- lyrics
  let state = "none", polling = 0;
  const STATES = { synced: ["Timed", "green"], plain: ["Words only", "blue"], none: ["None", "gray"] };
  async function watch(status) {
    clearTimeout(polling);
    const job = await ask("/job");
    if (!status.isConnected) return;
    status.textContent = job.running ? job.name + ": " + job.done + " of " + job.total : "";
    if (job.running) polling = setTimeout(async () => {
      await watch(status).catch(failed);
      const now = await ask("/job");
      if (!now.running && location.hash.startsWith("#/care/lyrics")) applied(now.message);
    }, 1000);
  }
  function lyricsWindow(song, searchNow) {
    const text = h("textarea", { class: "snd-care-text", rows: 16, "aria-label": "Lyrics" });
    const results = h("div", {});
    const find = async () => {
      results.replaceChildren(empty("Asking LRCLIB…"));
      const found = await ask("/lyrics/" + song.id + "/search");
      const use = (r) => { text.value = r.synced || r.plain; text.scrollTop = 0; toast("Put in the editor; Save to keep it"); };
      const t = table({ rows: found.results, none: "LRCLIB has nothing for this song", cols: [["Title"], ["Artist"], ["Length", "64px"], ["Kind", "100px"]],
        cells: (r) => [r.title, r.artist, clock(r.duration), pill(r.synced ? "Timed" : "Words only", r.synced ? "green" : "blue")],
        open: use, menu: (r) => [["Use these lyrics", () => use(r), { icon: "check" }]] });
      results.replaceChildren(h("div", { class: "section-row" }, h("span", { class: "section-row-title" }, "Found online")), t.el, hint("Double click a result to use it."));
    };
    const w = win({ title: song.title + " · " + song.artist, wide: true,
      body: [hint("Lines starting with a time, such as [00:12.00], make timed lyrics that follow the song."), text, results],
      secondary: [btn("Search online", "search", find, "btn ghost"),
        song.state !== "none" ? btn("Delete lyrics", "trash", async () => { await ask("/lyrics/" + song.id, { text: "" }); w.close(); await applied("Lyrics deleted"); }, "btn ghost danger") : null].filter(Boolean),
      primary: { label: "Save", work: async () => { await ask("/lyrics/" + song.id, { text: text.value }); await applied("Lyrics saved into the file"); } } });
    ask("/lyrics/" + song.id).then((have) => { text.value = have.synced || have.plain; text.focus(); }).catch(failed);
    if (searchNow) find().catch(failed);
  }
  async function lyrics(body) {
    const found = await ask("/lyrics"), counts = found.counts;
    const rows = found.songs.filter((s) => state === "all" || s.state === state).sort((a, b) => a.artist.localeCompare(b.artist) || a.title.localeCompare(b.title));
    const status = h("span", { class: "snd-sub", role: "status" });
    const lookUp = (ids) => {
      if (!ids.length) { toast("No such songs"); return; }
      if (!found.online) { toast("Turn on online lyrics first", { variant: "error" }); return; }
      confirm("Look up " + many(ids.length, "song") + " on LRCLIB and write what it finds into the files? It receives artist, title, album and length.", "Look up", async () => {
        await ask("/fetch-lyrics", { ids });
        await watch(status);
      });
    };
    const removeAll = (rs) => confirm("Delete the lyrics of " + many(rs.length, "song") + "?", "Delete", async () => {
      for (const s of rs) await ask("/lyrics/" + s.id, { text: "" });
      await applied("Lyrics deleted from " + many(rs.length, "song"));
    });
    const t = table({ rows, text: (s) => s.title + " " + s.artist + " " + s.album, none: "No songs here",
      cols: [["Title"], ["Artist"], ["Album"], ["Lyrics", "110px"]],
      cells: (s) => [s.title, s.artist, s.album, pill(...STATES[s.state])],
      open: (s) => lyricsWindow(s),
      menu: (s) => [["Edit lyrics", () => lyricsWindow(s), { key: "Enter" }], ["Find online…", () => lyricsWindow(s, true), { icon: "search" }],
        ...(s.state !== "none" ? [null, ["Delete lyrics", () => removeAll([s])]] : [])],
      bulk: [["Look up online", "search", (rs) => lookUp(rs.map((s) => s.id))], ["Delete lyrics", "trash", removeAll]] });
    const tile = (key, label) => h("button", { type: "button", class: "snd-figure" + (state === key ? " is-on" : ""), "aria-pressed": String(state === key),
      onclick: () => { state = state === key ? "all" : key; S.render(); } }, h("span", { class: "snd-sub" }, label), h("strong", {}, String(counts[key])));
    const { badge, label } = S.look;
    body.replaceChildren(...[
      h("div", { class: "snd-figures" }, tile("synced", "Timed lyrics"), tile("plain", "Words only"), tile("none", "No lyrics")),
      found.online ? null : h("div", { class: "card" }, h("div", { class: "settings-field-row" }, badge("cloud-off"),
        label("Online lyrics are off", "Looking lyrics up sends a song's artist, title, album and length to LRCLIB."), h("span", { class: "spacer" }),
        btn("Turn on", "check", async () => { await fetch("/sound/data/lyrics-online", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: true }) }); S.render(); }, "btn primary"))),
      toolbar(search("Search songs", t), status, spacer(), menuButton("Look up online", "search", () => [
        ["Songs without lyrics (" + counts.none + ")", () => lookUp(found.songs.filter((s) => s.state === "none").map((s) => s.id))],
        ["Timed lyrics for words-only songs (" + counts.plain + ")", () => lookUp(found.songs.filter((s) => s.state === "plain").map((s) => s.id))]])),
      t.el, hint("Found lyrics are written into the song files. Double click a song to edit its lyrics.")].filter(Boolean));
    watch(status).catch(failed);
  }

  // ---------------------------------------------------------------- albums on MusicBrainz
  let unmatched = true;
  async function releaseWindow(a) {
    const w = win({ title: a.album + " · " + a.artist, wide: true, body: [empty("Asking MusicBrainz…")],
      primary: { label: "Use this release", work: async () => {
        const r = t && t.current();
        if (!r) { toast("Choose a release first"); return false; }
        if (r.tracks !== a.ids.length) { toast("That release has another number of tracks"); return false; }
        const got = await ask("/match", { ids: a.ids, release: r.id });
        await applied(many(got.changed, "song") + " written");
      } } });
    let t = null;
    try {
      const got = await ask("/match?" + new URLSearchParams({ artist: a.artist, album: a.album, tracks: a.ids.length }));
      t = table({ rows: got.releases, off: (r) => r.tracks !== a.ids.length, none: "MusicBrainz knows no such album",
        cols: [["Release"], ["Date", "100px"], ["Country", "70px"], ["Tracks", "70px"]],
        cells: (r) => [r.title + " · " + r.artist, r.date, r.country, String(r.tracks)],
        open: () => w.go.click() });
      w.body.replaceChildren(hint("Titles, numbers, date, ids and the cover are written in track order. This album has " + many(a.ids.length, "song") +
        "; releases with another number are greyed out. Pick one, or double click it."), t.el);
    } catch (e) { w.body.replaceChildren(empty(e.message)); }
  }
  async function albums(body) {
    const found = await ask("/albums");
    const rows = found.albums.filter((a) => !unmatched || !a.matched);
    const t = table({ rows, text: (a) => a.album + " " + a.artist, none: unmatched ? "Every album is matched" : "No albums",
      cols: [["Album"], ["Artist"], ["Songs", "70px"], ["Cover", "70px"], ["MusicBrainz", "120px"]],
      cells: (a) => [a.album, a.artist, String(a.ids.length), a.cover ? "Yes" : "No", pill(a.matched ? "Matched" : "Not matched", a.matched ? "green" : "gray")],
      open: releaseWindow,
      menu: (a) => [["Find on MusicBrainz…", () => releaseWindow(a), { icon: "search" }], ["Open album", () => { location.hash = S.link("album", a.artist, a.album); }]] });
    body.replaceChildren(toolbar(search("Search albums", t), h("div", { class: "segmented", role: "group", "aria-label": "Show" },
      [[true, "Not matched"], [false, "All albums"]].map(([v, label]) => h("button", { type: "button", class: "seg-btn" + (unmatched === v ? " active" : ""), onclick: () => { unmatched = v; S.render(); } }, label)))),
      t.el, hint("Double click an album to match it."));
  }

  // ---------------------------------------------------------------- file names
  let patterns = { folder: "", file: "" };
  async function names(body) {
    const found = await ask("/names?" + new URLSearchParams(patterns));
    const ready = found.moves.filter((m) => !m.clash);
    const go = (ids) => confirm("Rename and move " + many(ids.length, "file") + "? Lyrics and covers go along, and a synced folder does the same on your computer.", "Rename", async () => {
      const got = await ask("/names", { folder: found.folder, file: found.file, ids });
      patterns = { folder: "", file: "" };
      await applied(many(got.moved, "file") + " renamed");
    });
    const patternWindow = () => {
      const folder = h("input", { type: "text", "aria-label": "Folders", autocomplete: "off", spellcheck: "false" }), file = h("input", { type: "text", "aria-label": "File name", autocomplete: "off", spellcheck: "false" });
      folder.value = found.folder;
      file.value = found.file;
      win({ title: "File name pattern", body: [h("label", { class: "field" }, h("span", {}, "Folders"), folder), h("label", { class: "field" }, h("span", {}, "File name"), file),
        hint("Use {albumartist} {artist} {album} {title} {tracknumber:02d} {discnumber} {year} {genre}. A / makes a folder.")],
        primary: { label: "Preview", icon: "eye", work: async () => {
          const next = { folder: folder.value, file: file.value };
          await ask("/names?" + new URLSearchParams(next));
          patterns = next;
          S.render();
        } } });
    };
    const t = table({ rows: found.moves, off: (m) => m.clash, text: (m) => m.from + " " + m.to, none: "Every file is already where the pattern puts it",
      cols: [["Now"], ["Will be"], ["", "100px"]],
      cells: (m) => [m.from, m.to, m.clash ? pill("Name taken", "red") : pill("Ready", "green")],
      bulk: [["Rename", "check", (rs) => go(rs.map((m) => m.id))]] });
    body.replaceChildren(
      toolbar(h("span", { class: "snd-care-pattern" }, icon("folder-tree"), h("code", {}, found.folder + "/" + found.file)), btn("Change pattern…", "pencil", patternWindow, "btn ghost"), spacer(),
        ready.length ? btn("Rename all " + ready.length, "check", () => go(ready.map((m) => m.id)), "btn primary") : null),
      t.el);
  }

  // ---------------------------------------------------------------- history and bin
  async function changes(body) {
    const found = await ask("/changes");
    const t = table({ rows: found.changes, text: (c) => c.summary, none: "No changes yet",
      cols: [["Change"], ["When", "170px"], ["Files", "70px"], ["", "100px"]],
      cells: (c) => [c.summary, new Date(c.at).toLocaleString(), String(c.files), c.undo ? pill("Done", "green") : pill("Undone", "gray")],
      menu: (c) => (c.undo ? [["Undo", () => undo(c.batch)]] : []) });
    body.replaceChildren(toolbar(search("Search changes", t), spacer(), h("span", { class: "snd-sub" }, "Bin: " + (found.bin / 1048576).toFixed(1) + " MB"),
      found.bin ? btn("Empty the bin", "trash", async () => confirm("Delete everything in the bin for good? This cannot be undone.", "Delete", async () => {
        await ask("/bin/empty", {});
        await applied("The bin is empty");
      }), "btn ghost danger") : null),
      t.el, hint("Every change is written into the music files. Undo puts the files back as they were; removed songs wait in the bin until it is emptied."));
  }

  const DRAW = { "": review, duplicates, genres, artists, lyrics, albums, names, changes };
  views.care = (section = "") => {
    const body = h("div", { class: "snd-care" }, empty("Reading your music…"));
    (DRAW[section] || review)(body).catch((e) => body.replaceChildren(empty(e.message)));
    return [h("div", { class: "snd-care-head" }, h("a", { class: "icon-btn snd-round", href: "#/settings", title: "Back to Settings", "aria-label": "Back to Settings" }, icon("chevron-left")),
      h("h1", {}, "Library care")),
      h("nav", { class: "segmented snd-care-tabs", "aria-label": "Library care" }, SECTIONS.map(([key, name]) =>
        h("a", { class: "seg-btn" + ((DRAW[section] ? section : "") === key ? " active" : ""), href: key ? "#/care/" + key : "#/care", "aria-current": section === key ? "page" : false }, name))),
      body];
  };
  if (/^#\/care/.test(location.hash) && S.library().tracks.length) S.render();
})();
