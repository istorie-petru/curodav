/* Curodav Captures albums: the grid of covers, an album's header and its three-dots menu, the album window (one field per row, saved
   as each one changes, with the rules of an auto album and a live count), and the Add to album list.
   captures.js hands over its helpers as `C` ({h, failed, many, refresh}). Data and changes go through the API (captures/api.js). */
(function () {
  "use strict";
  const MONTHS = Array.from({ length: 12 }, (_, i) => [i + 1, window.cd.dates.monthName(i)]);
  const SEASONS = [["spring", "Spring"], ["summer", "Summer"], ["autumn", "Autumn"], ["winter", "Winter"]];

  const { api, read, change } = window.ccCapturesApi;
  const empty = (text) => cd("empty", { title: text, size: "compact" });
  const clock = (s) => Math.floor(s / 60) + ":" + String(Math.round(s % 60)).padStart(2, "0");
  const shortDay = (day) => window.cd.dates.fmtShort(day, true);
  const span = (a) => (a.first ? (a.first === a.last ? shortDay(a.first) : shortDay(a.first) + " – " + shortDay(a.last)) : "");

  // ---------------------------------------------------------------- the grid of albums
  // `shared`: the Shared page (István 2026-12-24), the albums shared with this account, then those it shares, each under its heading.
  async function grid(view, C, shared) {
    const { albums } = await read(api.capturesAlbums());
    if (shared) {
      view.append(C.h("div", { class: "cap-head" }, C.h("h1", { class: "cap-title" }, "Shared")));
      const withMe = albums.filter((a) => a.role && a.role !== "owner"), byMe = albums.filter((a) => (!a.role || a.role === "owner") && a.shared);
      if (!withMe.length && !byMe.length) { view.append(cd("empty", { title: t("Nothing shared yet"), icon: "users" })); return; }
      for (const [title, list] of [["Shared with you", withMe], ["Shared by you", byMe]]) {
        if (list.length) view.append(C.h("h2", { class: "cap-section" }, title), cards(list, C, true));
      }
      return;
    }
    // New albums come from the header's + (captures.js), so the page has no + of its own; an empty list offers the one action.
    view.append(C.h("div", { class: "cap-head" }, C.h("h1", { class: "cap-title" }, "Albums")));
    if (!albums.length) {
      view.append(cd("empty", { title: t("No albums yet"), icon: "library" },
        C.h("button", { type: "button", class: "btn primary", onclick: () => openWindow(null, "manual", C) }, cd.icon("folder-plus"), t("New album"))));
      return;
    }
    view.append(cards(albums, C));
  }

  // The covers; on the Shared page the headings already say it, so no shared dot.
  function cards(albums, C, plain) {
    return C.h("div", { class: "card-grid cap-albums" }, albums.map((a) => C.h("a", { class: "cap-album", href: "#/album/" + encodeURIComponent(a.uid) },
      C.h("span", { class: "cap-album-cover" }, a.cover ? C.h("img", { src: "/api/v1/captures/" + a.cover + "/rendition?w=480", loading: "lazy", alt: "" }) : cd.icon(a.kind === "auto" ? "wand-sparkles" : "images")),
      C.h("span", { class: "cap-album-name" }, a.kind === "auto" ? C.h("span", { class: "cap-auto", title: t("Auto album"), "aria-label": "Auto album" }, cd.icon("wand-sparkles")) : null, C.h("span", { class: "cap-album-label" }, a.name),
        !plain && (a.shared || a.role !== "owner") ? C.h("span", { class: "cap-shared-dot", title: t("Shared"), "aria-label": "Shared" }) : null),
      C.h("span", { class: "cap-album-meta" }, [C.many(a.count, "item"), a.owner_name ? t("from %(name)s", { name: a.owner_name }) : ""].filter(Boolean).join(" · ")))));
  }

  // ---------------------------------------------------------------- an album's header
  const isMember = (album) => album.role && album.role !== "owner";  // shared with this account: only leaving is theirs
  // The rows of an album's ⋯ menu, and of a right click on it anywhere.
  const entries = (album, C) => (isMember(album) ? [
      { label: t("Leave album"), icon: "log-out", danger: true, onSelect: () => leave(album) },
    ] : [
      { label: t("Share with…"), icon: "user-plus", onSelect: () => shareWindow(album, C) },
      { label: t("Rename"), icon: "pencil", onSelect: () => openWindow(album, album.kind, C, "name") },
      album.kind === "auto" ? { label: t("Edit rules"), icon: "wand-sparkles", onSelect: () => openWindow(album, "auto", C) } : { label: t("Edit album"), icon: "align-left", onSelect: () => openWindow(album, "manual", C) },
      { label: t("Set cover"), icon: "image", hidden: !album.count, onSelect: () => C.pickCover(album) },
      { label: album.pinned ? "Unpin from the sidebar" : "Pin to the sidebar", icon: album.pinned ? "pin-off" : "pin",
        onSelect: () => change(api.capturesPinAlbum({ uid: album.uid }, { pinned: !album.pinned })).then(() => C.refresh()).catch(() => {}) },
      { label: t("Put back taken-out items"), icon: "rotate-ccw", hidden: !album.excluded, onSelect: () => change(api.capturesRestoreAlbumItems({ uid: album.uid })).then(C.refresh).catch(() => {}) },
      null,
      { label: t("Delete album"), icon: "trash", danger: true, onSelect: () => remove(album) },
    ].filter((e) => e === null || !e.hidden));
  function header(album, C) {
    const more = C.h("button", { type: "button", class: "icon-btn", title: t("Album"), "aria-label": "Album actions", "aria-haspopup": "menu" }, cd.icon("ellipsis"));
    const member = isMember(album);
    more.addEventListener("click", () => cd.menu(more, entries(album, C), { label: t("Album") }));
    const meta = [C.many(album.count, "item"), span(album), album.kind === "auto" ? "Auto album" : "",
      member ? t("Shared by %(name)s", { name: album.owner_name }) + (album.role === "contributor" ? " · " + t("you can add yours") : "") : album.shared ? "Shared" : ""].filter(Boolean).join(" · ");
    return C.h("div", { class: "cap-album-head" },
      C.h("div", { class: "cap-head" }, C.h("h1", { class: "cap-title" }, album.name), more),
      C.h("p", { class: "cap-album-line" }, meta),
      album.description ? C.h("p", { class: "cap-album-text" }, album.description) : null);
  }

  async function leave(album) {
    const yours = album.role === "contributor" ? " The photos you added leave with you; they stay yours." : "";
    if (!(await cd.confirm("Leave the album “" + album.name + "”?" + yours, { confirmLabel: t("Leave") }))) return;
    try {
      await change(api.capturesLeaveAlbum({ uid: album.uid }));
      cd.toast("You left the album");
      location.hash = "#/albums";
    } catch (e) { /* the toast said why */ }
  }

  // ---------------------------------------------------------------- Share with…: the album's people, one row each
  // Only accounts on this Captures. A row's role opens a menu (Viewer, Contributor, Take off); "Add someone" picks an account,
  // who joins as a viewer. Every change is saved at once.
  async function shareWindow(album, C) {
    let got;
    try { got = await read(api.capturesAlbumMembers({ uid: album.uid })); } catch (e) { C.failed(); return; }
    const modal = cd.window({ title: t("Share “%(name)s”", { name: album.name }), kind: "view", onClose: () => C.refresh() });
    const card = cd("inspector", { class: "settings-window-card" }).make();
    const ROLE = { viewer: "Viewer: sees and downloads", contributor: "Contributor: also adds their own photos" };
    const save = async (call) => { got.members = (await change(call)).members; paint(); };
    const share = (account, role) => save(api.capturesShareAlbum({ uid: album.uid }, { account, role })).catch(() => {});
    function paint() {
      const rows = got.members.map((m) => {
        const value = C.h("button", { type: "button", class: "vi-v vi-editable cap-role", "aria-haspopup": "menu" }, t(ROLE[m.role]));
        value.addEventListener("click", () => cd.menu(value, [
          { label: t(ROLE.viewer), checked: m.role === "viewer", onSelect: () => share(m.id, "viewer") },
          { label: t(ROLE.contributor), checked: m.role === "contributor", disabled: album.kind === "auto", onSelect: () => share(m.id, "contributor") },
          null,
          { label: t("Take off this album"), icon: "user-minus", danger: true, onSelect: () => save(api.capturesUnshareAlbum({ uid: album.uid }, { account: m.id })).catch(() => {}) },
        ], { align: "left", label: m.name }));
        return C.h("div", { class: "vi-row vf-row" }, C.h("span", { class: "vi-k" }, cd.icon("user"), m.name), value);
      });
      const left = got.accounts.filter((a) => !got.members.some((m) => m.id === a.id));
      const add = C.h("button", { type: "button", class: "vi-v vi-editable", "aria-haspopup": "menu", disabled: !left.length }, C.h("span", { class: "vi-empty" }, left.length ? t("Choose an account") : t("Everyone has it")));
      add.addEventListener("click", () => cd.menu(add, left.map((a) => ({ label: a.name, onSelect: () => share(a.id, "viewer") })), { align: "left", label: t("Add someone"), find: left.length > 7 ? "Search accounts" : undefined }));
      card.replaceChildren(...rows, C.h("div", { class: "vi-row vf-row" }, C.h("span", { class: "vi-k" }, cd.icon("user-plus"), "Add someone"), add));
    }
    paint();
    modal.body.append(C.h("p", { class: "cap-share-note" }, album.kind === "auto"
      ? "Only accounts on this Captures. An auto album is shared with viewers: it fills itself from your photos."
      : "Only accounts on this Captures. Photos a contributor adds stay theirs; you can take them out of the album."), card);
    modal.footer.append(C.h("div", { class: "spacer" }), C.h("button", { type: "button", class: "btn primary modal-done", onclick: () => modal.close() }, "Done"));
  }

  async function remove(album) {
    if (!(await cd.confirm("Delete the album “" + album.name + "”? Its pictures and videos stay.", { confirmLabel: t("Delete album") }))) return;
    try {
      await change(api.capturesDeleteAlbum({ uid: album.uid }));
      cd.toast("Album deleted");
      location.hash = "#/albums";
    } catch (e) { /* the toast said why */ }
  }

  function enterCreates(box, modal) {
    box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); modal.finish(); } });
    box.focus();
  }

  // ---------------------------------------------------------------- the album window
  // One field per row (rules/modals-and-inputs.md, Organisation windows): a row shows its value and edits in place; each change is
  // saved at once. A new album is a New window: its rules only count what they would gather until Create makes it, and Cancel leaves nothing.
  async function openWindow(album, kind, C, focus) {
    const choices = kind === "auto" ? await read(api.capturesAlbumChoices()) : { years: [], places: [], countries: [], cameras: [] };
    const state = album ? { uid: album.uid, name: album.name, description: album.description, sort: album.sort, rules: { match: "all", ...album.rules } }
      : { uid: "", name: "", description: "", sort: "newest", rules: { match: "all" } };
    let changed = false, counting = 0, made = false;
    const nameBox = C.h("input", { type: "text", autocomplete: "off", spellcheck: "false", "aria-label": t("Name") }), aboutBox = C.h("textarea", { rows: "2", "aria-label": t("Description") });
    const create = async () => {
      if (!nameBox.value.trim()) { cd.toast("An album needs a name", { variant: "error" }); nameBox.focus(); return false; }
      try {
        const got = await read(api.capturesNewAlbum({ name: nameBox.value.trim(), kind, description: aboutBox.value.trim(), sort: state.sort }));
        if (kind === "auto") await read(api.capturesChangeAlbum({ uid: got.uid }, { rules: state.rules }));
        state.uid = got.uid;
        changed = made = true;
        return true;
      } catch (e) { cd.toast(e.message || "Something went wrong", { variant: "error" }); return false; }
    };
    const typed = () => nameBox.value.trim() || aboutBox.value.trim() || state.sort !== "newest" || Object.keys(state.rules).length > 1 || state.rules.match !== "all";
    const modal = cd.window({ title: album ? album.name : kind === "auto" ? "New auto album" : "New album", ...(album ? { maxWidth: "560px", cancel: false, done: "Done" }
      : { kind: "new", done: "Create", submit: create, canClose: () => made || !typed() || cd.confirm("Discard your changes?", { confirmLabel: t("Discard") }) }),
      onClose: () => { if (state.uid && changed) C.refresh(state.uid, !album); } });
    const status = C.h("p", { class: "cap-match", role: "status" });

    async function count(fromSave) {
      if (kind !== "auto") return;
      const mine = ++counting;
      try {
        const got = fromSave || (await change(api.capturesAlbumPreview({ rules: state.rules })));
        if (mine === counting) status.textContent = C.many(got.count, "item") + " match";
      } catch (e) { /* the toast said why */ }
    }
    async function save(fields) {
      if (!album) { count(); return; }
      changed = true;
      const got = await read(api.capturesChangeAlbum({ uid: state.uid }, fields));
      if ("name" in fields) modal.dialog.querySelector(".modal-header h1").textContent = got.name;
      count(got);
    }

    // Each row saves as it changes (cd-inspector). `rule` reads and writes one rule; the others are the album's own fields.
    const quiet = !album; // nothing is saved before Create, so a row has nothing to say about saving
    const own = (icon, label, key, more) => ({ key, icon, label, value: state[key], quiet, save: async (v) => {
      if (key === "name" && !v) throw new Error("An album needs a name");
      const was = state[key];
      state[key] = v || "";
      try { await save({ [key]: state[key] }); } catch (e) { state[key] = was; throw e; }
      return state[key];
    }, ...more });
    const rule = (icon, label, key, more) => ({ key, icon, label, value: state.rules[key], empty: "Any", quiet, save: async (v) => {
      const was = { ...state.rules };
      if (v === "" || v == null || v === false) delete state.rules[key]; else state.rules[key] = v;
      try { await save({ rules: state.rules }); } catch (e) { state.rules = was; throw e; }
      return state.rules[key];
    }, ...more });
    const picks = (options, any = "Any") => ({ edit: "choice", show: (v) => (options.find(([o]) => o === v) || ["", String(v)])[1], choices: any ? [["", any], ...options] : options });
    const rulePick = (icon, label, key, options, any) => rule(icon, label, key, picks(options, any));
    const switchRow = (icon, label, key) => {
      const box = cd("switch", { checked: !!state.rules[key], label, onchange: () => rule(icon, label, key).save(box.checked).catch((e) => { box.checked = !!state.rules[key]; cd.toast(e.message, { variant: "error" }); }) });
      return rule(icon, label, key, { value: true, show: () => box, save: undefined });
    };
    const group = (title, rows) => {
      const card = cd("inspector", { class: "settings-window-card" }).make();
      rows.forEach((r) => card.add(r));
      modal.body.append(C.h("div", { class: "settings-window-title", role: "heading", "aria-level": "2" }, title), card);
      return card;
    };
    const seconds = (s) => (s >= 60 ? clock(s) : s + " s");
    const asNumber = { edit: "number", show: seconds };

    const about = group("Album", [
      ...(album ? [own("text-cursor-input", "Name", "name", { edit: "text", empty: "None" }), own("align-left", "Description", "description", { edit: "long", empty: "None" })] : []),
      own("arrow-up-down", "Order", "sort", picks([["newest", "Newest first"], ["oldest", "Oldest first"]], ""))]);
    if (!album) about.prepend(cd.openRow("text-cursor-input", "Name", nameBox), cd.openRow("align-left", "Description", aboutBox));
    if (kind === "auto") {
      modal.body.append(status);
      const rules = [
        rulePick("list-checks", "Match", "match", [["all", "All rules"], ["any", "Any rule"]], ""),
        rule("calendar", "From", "date_from", { edit: "date", show: shortDay }),
        rule("calendar", "To", "date_to", { edit: "date", show: shortDay }),
        rulePick("calendar-range", "Year", "year", choices.years.map((y) => [y, String(y)])),
        rulePick("calendar-days", "Month", "month", MONTHS),
        rulePick("sun", "Season", "season", SEASONS),
        rulePick("map-pin", "Place", "place", choices.places.map((p) => [p, p])),
        rulePick("globe", "Country", "country", choices.countries.map((p) => [p, p])),
        rulePick("camera", "Camera", "camera", choices.cameras.map((p) => [p, p])),
        rulePick("film", "Type", "kind", [["photo", "Photos"], ["video", "Videos"]]),
        switchRow("heart", "Favourites", "favourite"),
        rulePick("crop", "Shape", "orientation", [["landscape", "Landscape"], ["portrait", "Portrait"], ["square", "Square"], ["wide", "Wide"], ["skyscraper", "Skyscraper"]]),
        rulePick("locate", "Position", "gps", [["yes", "Has a position"], ["no", "No position"]]),
        rule("folder-search", "Path", "path", { edit: "text" }),
        rule("timer", "Shortest", "duration_min", asNumber),
        rule("timer", "Longest", "duration_max", asNumber)];
      // A new album starts with the usual rules; the others wait under "Add a detail".
      const usual = album ? rules : rules.filter((r) => ["match", "date_from", "date_to", "year", "place", "favourite"].includes(r.key));
      const card = group("Rules", usual);
      if (!album) card.addDetail(rules.filter((r) => !usual.includes(r)).map((r) => ({ key: r.key, label: r.label, icon: r.icon, add: () => r })));
      count();
    }
    if (!album) enterCreates(nameBox, modal);
    else if (focus === "name") about.row("name").start();
  }

  // ---------------------------------------------------------------- Add to album
  async function addTo(uids, anchor, C, done) {
    let list, inAlbums = [];
    try {
      [list, inAlbums] = await Promise.all([read(api.capturesAlbums()),
        uids.length === 1 ? read(api.capturesAlbumsWith({ uid: uids[0] })).then((d) => d.albums) : Promise.resolve([])]);
    } catch (e) { C.failed(); return; }
    const manual = list.albums.filter((a) => a.kind === "manual" && a.role !== "viewer");  // own ones, and those it contributes to
    const what = uids.length === 1 ? "" : C.many(uids.length, "item") + " ";
    const toggle = async (album, has) => {
      try {
        await change(api.capturesAlbumItems({ uid: album.uid }, has ? { remove: uids } : { add: uids }));
        cd.toast((has ? "Taken out of " : what ? what + "added to " : "Added to ") + album.name, has ? {} : { actionLabel: "Open", onAction: () => { location.hash = "#/album/" + album.uid; } });
        if (done) done(album, !has);
      } catch (e) { /* the toast said why */ }
    };
    cd.menu(anchor, [
      { label: t("New album"), icon: "folder-plus", onSelect: () => newFor(uids, C, done) },
      manual.length ? null : undefined,
      ...manual.map((a) => ({ label: a.name, checked: inAlbums.includes(a.uid), onSelect: () => toggle(a, inAlbums.includes(a.uid)) })),
    ].filter((e) => e !== undefined), { label: t("Add to album"), find: manual.length > 7 ? "Search albums" : undefined });
  }

  function newFor(uids, C, done) {
    const name = C.h("input", { type: "text", "aria-label": t("Name"), autocomplete: "off", spellcheck: "false" });
    const create = async () => {
      if (!name.value.trim()) { cd.toast("An album needs a name", { variant: "error" }); name.focus(); return false; }
      try {
        const album = await change(api.capturesNewAlbum({ name: name.value.trim(), kind: "manual" }));
        await change(api.capturesAlbumItems({ uid: album.uid }, { add: uids }));
        cd.toast(window.t("%(what)s added to %(album)s", { what: C.many(uids.length, "item"), album: album.name }), { actionLabel: "Open", onAction: () => { location.hash = "#/album/" + album.uid; } });
        if (done) done(album, true);
        return true;
      } catch (e) { return false; /* the toast said why */ }
    };
    const modal = cd.window({ title: t("New album"), kind: "new", body: [cd.rows("Album", cd.openRow("text-cursor-input", "Name", name))], done: "Create", submit: create });
    enterCreates(name, modal);
  }

  // A right click on an album's card or its line in the sidebar: the whole album is asked for, since a list holds only part of it.
  const menuFor = (uid, C) => read(api.capturesAlbum({ uid })).then((album) => entries(album, C)).catch(() => null);

  window.ccCapturesAlbums = { grid, header, openWindow, addTo, menuFor };
})();
