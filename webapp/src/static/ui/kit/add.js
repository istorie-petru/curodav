// The Add window (Library, Plack, Sound): files first, in the Upload window's own list; once they are sent, one page an entry
// (1 file = 1 entry): the details on the left, a search on the right whose pick fills them. Nothing is added before Add.
//
//   cd.window.add(o)      opens the window: cd.window.upload's options (title, label, formats, accept, folders, wanted, files...) and
//     receive(file, { signal, onprogress })   sends one file aside; before(files) runs once ahead of a round of them
//     plan(files)         the pages for the files that arrived (or a promise of them)
//     page(p)             draws one: { el, add(), and maybe title, word() (the button's, "Add"), focus(), shut(), made() (added so far, when one page adds several) }. add() adds the entry and
//                         answers what `done` needs to know of it; an error's message is shown and the page stays
//     drop(p)             a page that was skipped, or left when the window closed: forget its files on the server
//     bare                the word of the button that adds without a file; page(null) draws that page. startBare opens on it
//     onGone()            the window is closed
//     done(added)         after the last page, or when the window is closed half way through (then only with something added)
//   cd.add(picker, o)     the same for a server window of kind "upload" holding <cd-uploads>
//   cd.add.page({ title, rows, find })   details left, search right. rows: cd.openRow rows, or { el, name, icon, on } for one that waits
//                         under "Add a detail" until it has a value; find: cd.add.find(...)
//   cd.add.find({ label, ask(q), pick(item), typed(q) })   ask answers { items: [{ title, sub, cover, badge, open }], note }; a hit with
//                         open() opens something instead of being picked; typed runs as the words are typed
//   cd.add.pick(label, text, entries)    a value picked from a menu; paint() writes text() again
(function () {
  "use strict";
  const { h, icon, tr } = cd;

  function add(picker, o) {
    const frame = picker.closest(".modal, cd-window"), form = picker.closest("form"), footer = frame.querySelector(".modal-footer"), heading = frame.querySelector(".modal-header h1");
    const name = heading.textContent;
    picker.join();
    let pages = [], at = -1, view = null, busy = false, over = false;
    const added = [];
    const halfway = () => (view && view.made ? view.made() : []); // what a page of several files added before one of them failed
    const spacer = footer.querySelector(".spacer");
    const bare = o.bare ? h("button", { type: "button", class: "btn ghost add-bare", onclick: () => begin([null]) }, icon("plus"), " ", o.bare) : null;
    const skip = h("button", { type: "button", class: "btn ghost", hidden: true, onclick: () => { if (busy) return; o.drop(pages[at]); added.push(...halfway()); next(); } }, tr("Skip"));
    const go = h("button", { type: "submit", class: "btn primary", hidden: true });
    const room = h("form", { class: "add-pages", hidden: true, autocomplete: "off", onsubmit: (e) => { e.preventDefault(); e.stopPropagation(); put(); } });
    room.id = cd.id("add");
    go.setAttribute("form", room.id);
    form.after(room);
    if (bare) form.append(bare);
    spacer.before(skip);
    footer.append(go);
    Object.assign(picker, { send: o.receive, onStart: o.before || null, onFinish: async () => begin(await o.plan(picker.arrived)), adding: () => !over && at >= 0 && pages.slice(at).some(Boolean) });
    picker.onGone = () => { if (o.onGone) o.onGone(); if (!over) { over = true; pages.slice(Math.max(at, 0)).forEach((p) => p && o.drop(p)); if (at < 0 && o.forget) o.forget(); if (view && view.shut) view.shut(); added.push(...halfway()); if (added.length) o.done(added); } };

    function begin(list) {
      if (!list.length) { cd.toast(tr("There was nothing to add in those files"), { variant: "error" }); over = true; o.close(); return; }
      pages = list;
      form.hidden = true;
      room.hidden = false;
      picker.go.hidden = true; // gone for good; the window's Cancel stays
      picker.leave.hidden = false;
      go.hidden = false;
      frame.setAttribute("data-modal-kind", "add");
      next();
    }
    function next() {
      at += 1;
      if (view && view.shut) view.shut();
      if (at >= pages.length) { over = true; if (added.length) o.done(added); else o.close(); return; }
      view = o.page(pages[at]);
      room.replaceChildren(view.el);
      frame.querySelector(".modal-body").scrollTop = 0;
      paint();
      if (view.focus) view.focus();
    }
    function paint() {
      const last = at >= pages.length - 1;
      heading.textContent = [view.title || name, pages.length > 1 ? tr("%(n)s of %(total)s", { n: at + 1, total: pages.length }) : ""].filter(Boolean).join(" · ");
      skip.hidden = pages.length < 2;
      go.disabled = busy;
      go.classList.toggle("is-loading", busy);
      const word = (view.word && view.word()) || tr("Add");
      go.replaceChildren(icon("plus"), " ", last ? word : tr("%(add)s, next", { add: word }));
    }
    async function put() {
      if (busy) return;
      busy = true;
      paint();
      try {
        added.push(...[await view.add()].flat());
        busy = false;
        next();
      } catch (e) {
        busy = false;
        paint();
        cd.toast((e && e.message) || tr("That did not work. Please try again."), { variant: "error" });
      }
    }
    // A page that changes its button (songs left out of an album) asks for it again.
    room.addEventListener("cd-add-paint", () => { if (view) paint(); });
    if (o.startBare) begin([null]);
    // For a drop on the page while the window is open: only the list takes more files.
    return { listing: () => at < 0 && !picker.sending, take: (files, skipped) => picker.add(files, skipped) };
  }

  cd.window.add = (o) => {
    const w = cd.window.upload({ ...o, word: tr("Upload"), once: true });
    return { ...w, ...add(w.picker, { ...o, close: () => w.close(true), done: (added) => { w.close(true); o.done(added); } }) };
  };

  add.page = ({ title, rows, find }) => {
    const waiting = rows.filter((r) => r && r.el), more = h("button", { type: "button", class: "btn ghost btn-sm add-more", "aria-haspopup": "true" }, icon("plus"), " ", tr("Add a detail"));
    const paint = () => { more.hidden = waiting.every((r) => !r.el.hidden); };
    waiting.forEach((r) => { r.el.hidden = !r.on; });
    more.addEventListener("click", () => cd.menu(more, waiting.filter((r) => r.el.hidden).map((r) => ({ label: r.name, icon: r.icon, onSelect: () => {
      r.el.hidden = false;
      paint();
      const to = r.el.querySelector("input, textarea, button");
      if (to) to.focus();
    } })), { label: tr("Add a detail"), align: "left" }));
    paint();
    return h("div", { class: "add-cols" }, h("div", { class: "add-details" }, cd.rows(title || tr("Details"), ...rows.filter(Boolean).map((r) => r.el || r)), waiting.length ? more : null), find.el);
  };

  add.find = ({ label, ask, pick, typed }) => {
    const box = cd("search-field", { label }).make(), results = h("div", { class: "add-hits", role: "list", "aria-live": "polite" });
    const note = (text) => results.replaceChildren(h("p", { class: "add-note" }, text));
    let turn = 0, timer = 0;
    async function look() {
      clearTimeout(timer);
      const q = box.value.trim(), mine = ++turn;
      if (!q) { results.replaceChildren(); return; }
      note(tr("Searching…"));
      let got;
      try { got = await ask(q); } catch (e) { if (mine === turn) note((e && e.message) || tr("The search could not be made. Try again in a moment.")); return; }
      if (mine !== turn) return;
      if (!got.items.length) { note(got.note || tr("Nothing found")); return; }
      results.replaceChildren(...got.items.map((item) => {
        const row = h("button", { type: "button", class: "add-hit", role: "listitem", onclick: () => {
          if (item.open) { item.open(); return; }
          results.querySelectorAll(".is-picked").forEach((x) => x.classList.remove("is-picked"));
          row.classList.add("is-picked");
          pick(item);
        } }, item.cover || null, h("span", { class: "add-hit-text" }, h("span", { class: "add-hit-title" }, item.title), h("span", { class: "add-hit-sub" }, item.sub || ""),
          item.badge ? h("span", { class: "cell-tag" }, item.badge) : null), icon("check"));
        return row;
      }), ...(got.note ? [h("p", { class: "add-note" }, got.note)] : []));
    }
    box.addEventListener("input", () => { if (typed) typed(box.value.trim()); clearTimeout(timer); timer = setTimeout(look, 450); });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); look(); } });
    return { el: h("div", { class: "add-find" }, h("div", { class: "settings-window-title", role: "heading", "aria-level": "2" }, label), box, results), box, look,
      focus: () => box.querySelector("input").focus(), start: (q) => { box.value = q; look(); } };
  };
  // A cover for a hit: the picture, or an icon while there is none.
  add.cover = (src, name) => {
    const box = h("span", { class: "add-hit-cover" }, icon(name || "book-open"));
    if (src) box.append(h("img", { src, alt: "", loading: "lazy", decoding: "async", onerror: (e) => e.currentTarget.remove() }));
    return box;
  };
  add.pick = (label, text, entries) => {
    const value = h("span", {}), b = h("button", { type: "button", class: "btn ghost add-pick", "aria-haspopup": "true", "aria-label": label, onclick: () => cd.menu(b, entries(), { label, align: "left" }) }, value, icon("chevron-down"));
    b.paint = () => { value.textContent = text(); };
    b.paint();
    return b;
  };
  add.text = (name, value, numeric) => {
    const input = h("input", { type: "text", name, autocomplete: "off", spellcheck: "false", inputmode: numeric ? "numeric" : false });
    input.value = value || "";
    return input;
  };
  cd.add = add;
})();
