/* Curodav Captures people: the grid of faces the AI worker gathered into people, a person's header over their pictures, and the
   person's menu (name, merge with others, the faces to take away, hide). Everything is the signed-in account's own.
   captures.js hands over its helpers as `C` ({h, failed, many, refresh}). Data and changes go through the API (captures/api.js). */
(function () {
  "use strict";
  const { api, read, change: save } = window.ccCapturesApi;
  const face = (id, C) => id ? C.h("img", { src: "/api/v1/captures/faces/" + id, alt: "", loading: "lazy" }) : cd.icon("user");
  const empty = (text) => cd("empty", { title: text, size: "compact" });
  const title = (p) => p.name || t("Add a name");

  // ---------------------------------------------------------------- the grid of people
  async function grid(view, C, hidden) {
    const got = await read(api.capturesPeople({ hidden }));
    const more = C.h("button", { type: "button", class: "icon-btn", title: t("People"), "aria-label": "People actions", "aria-haspopup": "menu" }, cd.icon("ellipsis"));
    more.addEventListener("click", () => cd.menu(more, [
      hidden ? { label: t("Show people"), icon: "eye", onSelect: () => { location.hash = "#/people"; } }
        : { label: window.t("Hidden people (%(n)s)", { n: got.hidden }), icon: "eye-off", disabled: !got.hidden, onSelect: () => { location.hash = "#/people/hidden"; } },
    ], { label: t("People") }));
    view.append(C.h("div", { class: "cap-head" }, hidden ? C.h("a", { class: "icon-btn", href: "#/people", title: t("People"), "aria-label": "Back to people" }, cd.icon("chevron-left")) : null,
      C.h("h1", { class: "cap-title" }, hidden ? "Hidden people" : "People"), got.hidden || hidden ? more : null));
    if (!got.people.length) {
      view.append(empty(hidden ? "No hidden people" : "No people yet"));
      return;
    }
    const people = C.h("div", { class: "card-grid cap-people" }, got.people.map((p) => C.h("a", { class: "cap-person", href: "#/person/" + p.uid, "data-person": p.uid },
      C.h("span", { class: "cap-person-face" }, face(p.face_uid, C)),
      C.h("span", { class: "cap-person-name" + (p.name ? "" : " is-empty") }, title(p)),
      C.h("span", { class: "cap-album-meta" }, C.many(p.count, "item")))));
    cd.contextMenu(people, (target) => { const el = target.closest("[data-person]"); return el && entries(got.people.find((p) => p.uid === el.dataset.person), C); });
    view.append(people);
  }

  // ---------------------------------------------------------------- a person's header and menu
  const entries = (person, C) => [
    { label: person.name ? t("Rename") : t("Add a name"), icon: "pencil", onSelect: () => rename(person, C) },
    { label: t("Merge with…"), icon: "merge", onSelect: () => merge(person, C) },
    { label: t("Faces"), icon: "scan-face", onSelect: () => faces(person, C) },
    null,
    person.hidden ? { label: t("Show again"), icon: "eye", onSelect: () => change(person, { hidden: false }, C) }
      : { label: t("Hide"), icon: "eye-off", onSelect: () => change(person, { hidden: true }, C).then(() => { location.hash = "#/people"; }) },
  ];
  function header(person, C) {
    const more = C.h("button", { type: "button", class: "icon-btn", title: t("Person"), "aria-label": "Person actions", "aria-haspopup": "menu" }, cd.icon("ellipsis"));
    more.addEventListener("click", () => cd.menu(more, entries(person, C), { label: t("Person") }));
    const name = C.h("button", { type: "button", class: "cap-title cap-person-title" + (person.name ? "" : " is-empty"), title: t("Rename") }, title(person));
    name.addEventListener("click", () => rename(person, C));
    return C.h("div", { class: "cap-album-head" },
      C.h("div", { class: "cap-head" }, C.h("a", { class: "icon-btn", href: "#/people", title: t("People"), "aria-label": "Back to people" }, cd.icon("chevron-left")),
        C.h("span", { class: "cap-person-face is-small" }, face(person.face_uid, C)), name, more));
  }

  async function change(person, fields, C) {
    try { await save(api.capturesChangePerson({ person: person.uid }, fields)); C.refresh(); } catch (e) { /* the toast said why */ }
  }

  function rename(person, C) {
    const name = C.h("input", { type: "text", id: "cap-person-name", autocomplete: "off", spellcheck: "false", value: person.name || "" });
    const modal = cd.window({ title: person.name ? t("Rename") : t("Add a name"), kind: "action",
      body: [C.h("div", { class: "field" }, C.h("label", { for: "cap-person-name" }, "Name"), name)], done: "Save", submit: () => change(person, { name: name.value.trim() }, C) });
    name.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); modal.finish(); } });
    name.select();
  }

  // Choose the people who are this person too; their faces become this person's.
  async function merge(person, C) {
    const { people } = await read(api.capturesPeople());
    const others = people.filter((p) => p.uid !== person.uid), chosen = new Set();
    const modal = cd.window({ title: window.t("Merge with %(name)s", { name: title(person) }), kind: "find" });
    const go = C.h("button", { type: "button", class: "btn primary", disabled: true }, cd.icon("merge"), " Merge");
    modal.body.append(C.h("p", { class: "cap-folder-line" }, "Choose the people who are the same person."),
      others.length ? C.h("div", { class: "card-grid cap-people is-picking" }, others.map((p) => {
        const tile = C.h("button", { type: "button", class: "cap-person", "aria-pressed": "false" },
          C.h("span", { class: "cap-person-face" }, face(p.face_uid, C)), C.h("span", { class: "cap-person-name" + (p.name ? "" : " is-empty") }, title(p)),
          C.h("span", { class: "cap-album-meta" }, C.many(p.count, "item")));
        tile.addEventListener("click", () => {
          if (chosen.has(p.uid)) chosen.delete(p.uid); else chosen.add(p.uid);
          tile.classList.toggle("is-selected", chosen.has(p.uid));
          tile.setAttribute("aria-pressed", String(chosen.has(p.uid)));
          go.disabled = !chosen.size;
        });
        return tile;
      })) : empty("No one else yet"));
    go.addEventListener("click", async () => {
      try { await save(api.capturesMergePeople({ person: person.uid }, { others: Array.from(chosen) })); modal.close(); cd.toast("Merged"); C.refresh(); } catch (e) { /* the toast said why */ }
    });
    modal.footer.append(C.h("button", { type: "button", class: "btn ghost", onclick: () => modal.close() }, "Cancel"), C.h("div", { class: "spacer" }), go);
  }

  // Every face put with this person; a wrong one is taken away and not put back by itself.
  async function faces(person, C) {
    const got = await read(api.capturesPerson({ person: person.uid }));
    const modal = cd.window({ title: window.t("Faces of %(name)s", { name: title(person) }), kind: "view", onClose: () => { if (changed) C.refresh(); } });
    let changed = false;
    modal.body.append(C.h("p", { class: "cap-folder-line" }, "Take away a face that is not this person."),
      C.h("div", { class: "cap-faces" }, got.faces.map((f) => {
        const away = C.h("button", { type: "button", class: "icon-btn cap-face-away", title: t("Not this person"), "aria-label": "Not this person" }, cd.icon("x"));
        const tile = C.h("div", { class: "cap-face" }, C.h("img", { src: "/api/v1/captures/faces/" + f.face_uid, alt: "", loading: "lazy" }), away);
        away.addEventListener("click", async () => {
          try { await save(api.capturesFaceApart({ face: f.face_uid })); tile.remove(); changed = true; } catch (e) { /* the toast said why */ }
        });
        return tile;
      })));
    modal.footer.append(C.h("div", { class: "spacer" }), C.h("button", { type: "button", class: "btn primary modal-done", onclick: () => modal.close() }, "Done"));
  }

  window.ccCapturesPeople = { grid, header };
})();
