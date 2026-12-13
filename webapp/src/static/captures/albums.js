/* Curodav Captures albums: the grid of covers, an album's header and its three-dots menu, the album window (one field per row, saved
   as each one changes, with the rules of an auto album and a live count), and the Add to album list.
   captures.js hands over its helpers as `C` ({h, get, failed, many, refresh}). Data comes from /captures/data/albums… and
   changes go to /captures/albums…. */
(function () {
  "use strict";
  const MONTHS = Array.from({ length: 12 }, (_, i) => [i + 1, new Date(2026, i, 15).toLocaleDateString(undefined, { month: "long" })]);
  const SEASONS = [["spring", "Spring"], ["summer", "Summer"], ["autumn", "Autumn"], ["winter", "Winter"]];

  async function send(url, body) {
    const resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body || {}) });
    if (resp.redirected || resp.status === 401) { window.location.reload(); throw new Error("signed out"); }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "That did not work. Please try again.");
      error.shown = true;
      CCUI.toast(error.message, { variant: "error" });
      throw error;
    }
    return data;
  }
  const clock = (s) => Math.floor(s / 60) + ":" + String(Math.round(s % 60)).padStart(2, "0");
  const shortDay = (day) => new Date(day + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  const span = (a) => (a.first ? (a.first === a.last ? shortDay(a.first) : shortDay(a.first) + " – " + shortDay(a.last)) : "");

  // ---------------------------------------------------------------- the grid of albums
  async function grid(view, C) {
    const { albums } = await C.get("/captures/data/albums");
    const add = C.h("button", { type: "button", class: "icon-btn", title: t("New album"), "aria-label": "New album", "aria-haspopup": "menu" }, CCUI.icon("plus"));
    add.addEventListener("click", () => CCUI.menu.open({ anchor: add, ariaLabel: t("New album"), entries: [
      { label: t("New album"), icon: "folder-plus", onSelect: () => openWindow(null, "manual", C) },
      { label: t("New auto album"), icon: "wand-sparkles", onSelect: () => openWindow(null, "auto", C) },
    ] }));
    view.append(C.h("div", { class: "cap-head" }, C.h("h1", { class: "cap-title" }, "Albums"), add));
    if (!albums.length) { view.append(CCUI.emptyState("No albums yet")); return; }
    view.append(C.h("div", { class: "card-grid cap-albums" }, albums.map((a) => C.h("a", { class: "cap-album", href: "#/album/" + encodeURIComponent(a.uid) },
      C.h("span", { class: "cap-album-cover" }, a.cover ? C.h("img", { src: "/captures/image/" + a.cover + "?w=480", loading: "lazy", alt: "" }) : CCUI.icon(a.kind === "auto" ? "wand-sparkles" : "images")),
      C.h("span", { class: "cap-album-name" }, a.kind === "auto" ? C.h("span", { class: "cap-auto", title: t("Auto album"), "aria-label": "Auto album" }, CCUI.icon("wand-sparkles")) : null, C.h("span", { class: "cap-album-label" }, a.name)),
      C.h("span", { class: "cap-album-meta" }, C.many(a.count, "item"))))));
  }

  // ---------------------------------------------------------------- an album's header
  function header(album, C) {
    const more = C.h("button", { type: "button", class: "icon-btn", title: t("Album"), "aria-label": "Album actions", "aria-haspopup": "menu" }, CCUI.icon("ellipsis"));
    more.addEventListener("click", () => CCUI.menu.open({ anchor: more, ariaLabel: t("Album"), entries: [
      { label: t("Rename"), icon: "pencil", onSelect: () => openWindow(album, album.kind, C, "name") },
      album.kind === "auto" ? { label: t("Edit rules"), icon: "wand-sparkles", onSelect: () => openWindow(album, "auto", C) } : { label: t("Edit album"), icon: "align-left", onSelect: () => openWindow(album, "manual", C) },
      { label: t("Set cover"), icon: "image", hidden: !album.count, onSelect: () => C.pickCover(album) },
      { label: album.pinned ? "Unpin from the sidebar" : "Pin to the sidebar", icon: album.pinned ? "pin-off" : "pin",
        onSelect: () => send("/captures/albums/" + album.uid + "/pin", { pinned: !album.pinned }).then(() => C.refresh()).catch(() => {}) },
      { label: t("Put back taken-out items"), icon: "rotate-ccw", hidden: !album.excluded, onSelect: () => send("/captures/albums/" + album.uid + "/restore").then(C.refresh).catch(() => {}) },
      null,
      { label: t("Delete album"), icon: "trash", danger: true, onSelect: () => remove(album) },
    ].filter((e) => e === null || !e.hidden) }));
    const meta = [C.many(album.count, "item"), span(album), album.kind === "auto" ? "Auto album" : ""].filter(Boolean).join(" · ");
    return C.h("div", { class: "cap-album-head" },
      C.h("div", { class: "cap-head" }, C.h("a", { class: "icon-btn", href: "#/albums", title: t("Albums"), "aria-label": "Back to albums" }, CCUI.icon("arrow-left")),
        C.h("h1", { class: "cap-title" }, album.name), more),
      C.h("p", { class: "cap-album-line" }, meta),
      album.description ? C.h("p", { class: "cap-album-text" }, album.description) : null);
  }

  async function remove(album) {
    if (!(await CCUI.confirm("Delete the album “" + album.name + "”? Its pictures and videos stay.", { confirmLabel: t("Delete album") }))) return;
    try {
      await send("/captures/albums/" + album.uid + "/delete");
      CCUI.toast("Album deleted");
      location.hash = "#/albums";
    } catch (e) { /* the toast said why */ }
  }

  // ---------------------------------------------------------------- the album window
  // One field per row (rules/modals-and-inputs.md, Organisation windows): a row shows its value and edits in place; each change is
  // saved at once. A new album is made by the first name given to it; until then the rules only count what they would gather.
  async function openWindow(album, kind, C, focus) {
    const choices = kind === "auto" ? await C.get("/captures/data/albums/choices") : { years: [], places: [], countries: [], cameras: [] };
    const state = album ? { uid: album.uid, name: album.name, description: album.description, sort: album.sort, rules: { match: "all", ...album.rules } }
      : { uid: "", name: "", description: "", sort: "newest", rules: { match: "all" } };
    const modal = CCUI.modal.open({ title: album ? album.name : kind === "auto" ? "New auto album" : "New album", maxWidth: "560px", onClose: () => { if (state.uid && changed) C.refresh(state.uid, !album); } });
    let changed = false, counting = 0;
    const status = C.h("p", { class: "cap-match", role: "status" });

    async function count(fromSave) {
      if (kind !== "auto") return;
      const mine = ++counting;
      try {
        const got = fromSave || (await send("/captures/albums/preview", { rules: state.rules }));
        if (mine === counting) status.textContent = C.many(got.count, "item") + " match";
      } catch (e) { /* the toast said why */ }
    }
    async function save(fields) {
      changed = true;
      if (!state.uid) {
        if (!state.name) { count(); return; }
        const made = await send("/captures/albums", { name: state.name, kind, description: state.description, sort: state.sort });
        state.uid = made.uid;
        modal.dialog.querySelector(".modal-header h1").textContent = made.name;
        fields = kind === "auto" ? { rules: state.rules } : {};
        if (!Object.keys(fields).length) return;
      }
      const got = await send("/captures/albums/" + state.uid, fields);
      if ("name" in fields) modal.dialog.querySelector(".modal-header h1").textContent = got.name;
      count(got);
    }

    const rows = [];
    function row(icon, label, show, edit, empty = "Any") {
      const value = C.h("div", { class: "vi-v vf-v vi-editable", tabindex: "0", role: "button", "aria-label": label });
      const el = C.h("div", { class: "vi-row vf-row" }, C.h("span", { class: "vi-k" }, CCUI.icon(icon), label), value);
      const paint = () => {
        const text = show();
        value.replaceChildren(text ? C.h("span", { class: "vi-text" }, text) : C.h("span", { class: "vi-empty" }, empty));
      };
      const start = () => { if (!el.classList.contains("is-open")) edit(el, value, paint); };
      value.addEventListener("click", start);
      value.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); start(); } });
      paint();
      rows.push({ label, el, start });
      return el;
    }
    // A text box in place of the value: Enter or leaving it saves, Escape puts it back. `fields` names what is sent.
    const typed = (get, set, { long = false, number = false, required = false, fields }) => (el, value, paint) => {
      const label = el.querySelector(".vi-k").textContent;
      const box = long ? C.h("textarea", { rows: "2", "aria-label": label })
        : C.h("input", { type: number ? "number" : "text", min: number ? "0" : null, step: number ? "1" : null, autocomplete: "off", spellcheck: "false", class: "vi-input", "aria-label": label });
      box.value = get() ?? "";
      const editor = C.h("div", { class: "vf-editor vi-edit vf-inline" }, C.h("div", { class: "field field-wide" }, box));
      el.classList.add("is-open");
      el.append(editor);
      let done = false;
      const finish = (keep) => {
        if (done) return;
        done = true;
        editor.remove();
        el.classList.remove("is-open");
        const next = box.value.trim();
        if (keep && next !== String(get() ?? "")) {
          if (!next && required) CCUI.toast("An album needs a name", { variant: "error" });
          else {
            set(number ? (next === "" ? null : Number(next)) : next);
            save(fields()).catch(() => {});
          }
        }
        paint();
        value.focus({ preventScroll: true });
      };
      box.addEventListener("keydown", (e) => {
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); }
        else if (e.key === "Enter" && (!long || e.ctrlKey || e.metaKey)) { e.preventDefault(); finish(true); }
      });
      box.addEventListener("blur", () => finish(true));
      box.focus();
    };
    const textRow = (icon, label, key, opts = {}) => row(icon, label, () => state[key],
      typed(() => state[key], (v) => { state[key] = v; }, { ...opts, fields: () => ({ [key]: state[key] }) }), "None");
    const ruleText = (icon, label, key, opts = {}, format) => row(icon, label, () => (state.rules[key] == null || state.rules[key] === "" ? "" : format ? format(state.rules[key]) : state.rules[key]),
      typed(() => state.rules[key], (v) => { if (v === "" || v == null) delete state.rules[key]; else state.rules[key] = v; }, { ...opts, fields: () => ({ rules: state.rules }) }));
    // A choice opens the shared menu at the value; a long list gets its search box.
    const choiceRow = (icon, label, options, get, set, fields, anyLabel = "Any") => row(icon, label, () => (options.find(([v]) => String(v) === String(get())) || [])[1] || "", (el, value, paint) => {
      const pick = (v) => { if (String(v) === String(get() ?? "")) return; set(v); paint(); save(fields()).catch(() => {}); };
      const entries = options.map(([v, text]) => ({ label: text, checked: String(v) === String(get()), onSelect: () => pick(v) }));
      if (anyLabel) entries.unshift({ label: anyLabel, checked: get() == null || get() === "", onSelect: () => pick("") }, null);
      CCUI.menu.open({ anchor: value, align: "left", ariaLabel: label, find: options.length > 7 ? "Search " + label.toLowerCase() : undefined, entries });
    });
    const ruleChoice = (icon, label, key, options, anyLabel = "Any") => choiceRow(icon, label, options, () => state.rules[key],
      (v) => { if (v === "") delete state.rules[key]; else state.rules[key] = v; }, () => ({ rules: state.rules }), anyLabel);
    // The app's own date field (date_time_fields.js), built in place of the value.
    const dateRow = (icon, label, key) => row(icon, label, () => (state.rules[key] ? shortDay(state.rules[key]) : ""), (el, value, paint) => {
      const hidden = C.h("input", { type: "hidden", class: "dtf-value" });
      const field = C.h("div", { class: "dtf dtf-date", "data-dtf": "date", "data-dtf-short": true, "data-dtf-week-start": "1" },
        C.h("input", { type: "text", class: "dtf-input", autocomplete: "off", spellcheck: "false", "aria-label": label }),
        C.h("button", { type: "button", class: "dtf-btn", tabindex: "-1", "aria-label": "Choose " + label.toLowerCase(), "aria-haspopup": "dialog" }, CCUI.icon("chevron-down")), hidden);
      const editor = C.h("div", { class: "vf-editor vi-edit vf-inline" }, C.h("div", { class: "field" }, field));
      el.classList.add("is-open");
      el.append(editor);
      if (state.rules[key] && window.CCDateField) window.CCDateField.set(hidden, state.rules[key]);
      hidden.addEventListener("change", () => {
        if ((hidden.value || "") === (state.rules[key] || "")) return;
        if (hidden.value) state.rules[key] = hidden.value; else delete state.rules[key];
        save({ rules: state.rules }).catch(() => {});
      });
      const close = () => { editor.remove(); el.classList.remove("is-open"); paint(); };
      editor.addEventListener("focusout", () => setTimeout(() => {
        const panel = document.querySelector(".dtf-panel:not([hidden]), .dtf-popover:not([hidden])");
        if (!editor.contains(document.activeElement) && !(panel && panel.contains(document.activeElement))) close();
      }, 150));
      field.querySelector(".dtf-input").focus();
    });
    const switchRow = (icon, label, key) => {
      const box = C.h("input", { type: "checkbox", role: "switch", "aria-label": label });
      box.checked = !!state.rules[key];
      box.addEventListener("change", () => {
        if (box.checked) state.rules[key] = true; else delete state.rules[key];
        save({ rules: state.rules }).catch(() => {});
      });
      return C.h("div", { class: "vi-row vf-row" }, C.h("span", { class: "vi-k" }, CCUI.icon(icon), label),
        C.h("div", { class: "vi-v" }, C.h("span", { class: "switch" }, box, C.h("span", { class: "slider" }))));
    };
    const group = (title, ...children) => [C.h("div", { class: "settings-window-title", role: "heading", "aria-level": "2" }, title), C.h("div", { class: "settings-window-card vi-rows" }, children)];
    const seconds = (s) => (s >= 60 ? clock(s) : s + " s");

    modal.body.append(...group("Album",
      textRow("text-cursor-input", "Name", "name", { required: true }),
      textRow("align-left", "Description", "description", { long: true }),
      choiceRow("arrow-up-down", "Order", [["newest", "Newest first"], ["oldest", "Oldest first"]], () => state.sort, (v) => { state.sort = v; }, () => ({ sort: state.sort }), "")));
    if (kind === "auto") {
      modal.body.append(status, ...group("Rules",
        ruleChoice("list-checks", "Match", "match", [["all", "All rules"], ["any", "Any rule"]], ""),
        dateRow("calendar", "From", "date_from"),
        dateRow("calendar", "To", "date_to"),
        ruleChoice("calendar-range", "Year", "year", choices.years.map((y) => [y, String(y)])),
        ruleChoice("calendar-days", "Month", "month", MONTHS),
        ruleChoice("sun", "Season", "season", SEASONS),
        ruleChoice("map-pin", "Place", "place", choices.places.map((p) => [p, p])),
        ruleChoice("globe", "Country", "country", choices.countries.map((p) => [p, p])),
        ruleChoice("camera", "Camera", "camera", choices.cameras.map((p) => [p, p])),
        ruleChoice("film", "Type", "kind", [["photo", "Photos"], ["video", "Videos"]]),
        switchRow("heart", "Favourites", "favourite"),
        ruleChoice("crop", "Shape", "orientation", [["landscape", "Landscape"], ["portrait", "Portrait"], ["square", "Square"], ["wide", "Wide"], ["skyscraper", "Skyscraper"]]),
        ruleChoice("locate", "Position", "gps", [["yes", "Has a position"], ["no", "No position"]]),
        ruleText("folder-search", "Path", "path"),
        ruleText("timer", "Shortest", "duration_min", { number: true }, seconds),
        ruleText("timer", "Longest", "duration_max", { number: true }, seconds)));
      count();
    }
    modal.footer.append(C.h("div", { class: "spacer" }), C.h("button", { type: "button", class: "btn primary", onclick: () => {
      if (!state.uid && (kind === "auto" ? Object.keys(state.rules).length > 1 : state.description)) {
        CCUI.toast("An album needs a name", { variant: "error" });
        rows[0].start();
        return;
      }
      modal.close();
    } }, "Done"));
    const first = rows.find((r) => r.label === (focus === "name" || !album ? "Name" : ""));
    if (first) first.start();
  }

  // ---------------------------------------------------------------- Add to album
  async function addTo(uids, anchor, C, done) {
    let list, inAlbums = [];
    try {
      [list, inAlbums] = await Promise.all([C.get("/captures/data/albums"),
        uids.length === 1 ? C.get("/captures/data/item/" + uids[0] + "/albums").then((d) => d.albums) : Promise.resolve([])]);
    } catch (e) { C.failed(); return; }
    const manual = list.albums.filter((a) => a.kind === "manual");
    const what = uids.length === 1 ? "" : C.many(uids.length, "item") + " ";
    const toggle = async (album, has) => {
      try {
        await send("/captures/albums/" + album.uid + "/items", has ? { remove: uids } : { add: uids });
        CCUI.toast((has ? "Taken out of " : what ? what + "added to " : "Added to ") + album.name, has ? {} : { actionLabel: "Open", onAction: () => { location.hash = "#/album/" + album.uid; } });
        if (done) done(album, !has);
      } catch (e) { /* the toast said why */ }
    };
    CCUI.menu.open({ anchor, ariaLabel: t("Add to album"), find: manual.length > 7 ? "Search albums" : undefined, entries: [
      { label: t("New album"), icon: "folder-plus", onSelect: () => newFor(uids, C, done) },
      manual.length ? null : undefined,
      ...manual.map((a) => ({ label: a.name, checked: inAlbums.includes(a.uid), onSelect: () => toggle(a, inAlbums.includes(a.uid)) })),
    ].filter((e) => e !== undefined) });
  }

  function newFor(uids, C, done) {
    const modal = CCUI.modal.open({ title: t("New album"), maxWidth: "420px" });
    const name = C.h("input", { type: "text", id: "cap-new-album", autocomplete: "off", spellcheck: "false" });
    const create = async () => {
      if (!name.value.trim()) { CCUI.toast("An album needs a name", { variant: "error" }); name.focus(); return; }
      try {
        const album = await send("/captures/albums", { name: name.value.trim(), kind: "manual" });
        await send("/captures/albums/" + album.uid + "/items", { add: uids });
        modal.close();
        CCUI.toast(window.t("%(what)s added to %(album)s", { what: C.many(uids.length, "item"), album: album.name }), { actionLabel: "Open", onAction: () => { location.hash = "#/album/" + album.uid; } });
        if (done) done(album, true);
      } catch (e) { /* the toast said why */ }
    };
    name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); create(); } });
    modal.body.append(C.h("div", { class: "field" }, C.h("label", { for: "cap-new-album" }, "Name"), name));
    modal.footer.append(C.h("button", { type: "button", class: "btn outlined", onclick: () => modal.close() }, "Cancel"), C.h("div", { class: "spacer" }),
      C.h("button", { type: "button", class: "btn primary", onclick: create }, "Create"));
    name.focus();
  }

  window.ccCapturesAlbums = { grid, header, openWindow, addTo, send };
})();
