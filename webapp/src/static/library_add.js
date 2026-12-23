// The "Add to the library" window (templates/library_add_modal.html): the shared Add window (static/ui/kit/add.js). A file waits on
// the server until its entry is added; the search asks the library itself and the online sources (/library/new/search).
(function () {
  const h = cd.h, tr = cd.tr;
  const KEEP = ["provider", "id", "cover_url", "summary", "publisher", "isbn", "doi", "total", "url", "subtitle", "container_title", "volume", "issue", "pages", "type"];
  const names = (authors) => (authors || []).map((a) => (typeof a === "string" ? a : [a.given, a.family].filter(Boolean).join(" "))).filter(Boolean).join(", ");

  async function post(url, fields, how) {
    const form = new FormData();
    Object.entries(fields).forEach(([k, v]) => (v instanceof File ? form.append(k, v, v.name) : form.append(k, v)));
    const response = await cd.send(url, form, how), got = await response.json().catch(() => ({}));
    if (response.ok) return got;
    throw new Error((got.detail && got.detail[0] && got.detail[0].msg) || got.error || tr("That could not be added"));
  }

  // The new entry's page opens, except over a page with work in it (a note): there the window closes and the toast offers the page.
  function opened(back, added) {
    const { uid, title } = added[added.length - 1], page = "/library/" + uid;
    const said = added.length > 1 ? tr("Added %(n)s entries", { n: added.length }) : tr("“%(title)s” added", { title });
    if (back) { cd.toast(said); cd.window.markChanged(); cd.window.open(back); return; }
    const inside = document.querySelector("#modal-overlay [data-library-add]");
    if (inside && !/^\/(explorer|library)(\/|$|\?)/.test(location.pathname)) {
      cd.window.close();
      cd.toast({ message: said, actions: added.length > 1 ? [] : [{ label: tr("Open"), onAction: () => { location.href = page; } }] });
      return;
    }
    cd.toast(said);
    location.href = added.length > 1 ? "/library" : page;
  }

  function wire(form) {
    if (form.ccAdd) return;
    form.ccAdd = true;
    const about = JSON.parse(form.dataset.libraryAdd), picker = form.querySelector("cd-uploads").make(), reads = new Map();
    const drop = (read) => { if (read && read.token) post("/library/new/drop", { token: read.token }).catch(() => {}); };

    // One entry: what its file says about itself, or what the search was opened with.
    function page(p) {
      const read = p || { title: "", authors: [], year: "" };
      let kind = p ? "book" : about.kind, space = about.space, hit = null, typed = !p;
      const title = cd.add.text("title", read.title), authors = cd.add.text("authors", names(read.authors)), year = cd.add.text("year", read.year, true);
      title.addEventListener("input", () => { typed = false; });
      const kindPick = cd.add.pick(tr("Kind"), () => about.kinds.find(([k]) => k === kind)[1], () => about.kinds.map(([k, label]) => ({ label, checked: k === kind, onSelect: () => { kind = k; kindPick.paint(); find.look(); } })));
      const spacePick = cd.add.pick(tr("Space"), () => (about.spaces.find((s) => s.uid === space) || about.spaces[0]).name, () => about.spaces.map((s) => ({ label: s.name, checked: s.uid === space, onSelect: () => { space = s.uid; spacePick.paint(); } })));
      const find = cd.add.find({ label: tr("Search"),
        ask: async (q) => {
          const got = await (await fetch("/library/new/search?" + new URLSearchParams({ q, kind }), { headers: { "X-Requested-With": "fetch" } })).json();
          const own = (got.own || []).map((m) => ({ title: m.title, sub: [names(m.authors), m.year, m.kind].filter(Boolean).join(" · "), badge: tr("Already in your library"), cover: cd.add.cover(m.cover, m.icon),
            open: () => { if (form.closest("#modal-overlay")) cd.window.open(m.url); else location.href = m.url; } }));
          const found = (got.results || []).map((c) => ({ title: c.title + (c.subtitle ? ": " + c.subtitle : ""), sub: [names(c.authors) || c.publisher || c.container_title, c.year, c.kind, c.source].filter(Boolean).join(" · "),
            cover: cd.add.cover(c.cover_url ? "/library/lookup/cover?u=" + encodeURIComponent(c.cover_url) : ""), found: c }));
          const down = got.errors || [];
          return { items: [...own, ...found], note: down.length ? tr("%(which)s could not be reached. Try again in a moment.", { which: down.join(", ") }) : got.hint || (kind === "game" ? tr("Games have no online source: fill in the details.") : "") };
        },
        pick: ({ found }) => { hit = found; typed = false; title.value = found.title; authors.value = names(found.authors); year.value = String(found.year || "").slice(0, 4); },
        typed: (q) => { if (typed) title.value = q; } }); // without a file, what is looked for is the title until one is picked or typed
      const row = cd.openRow;
      return { el: cd.add.page({ find, rows: [p ? row("file", tr("File"), h("span", { class: "vi-text" }, p.name)) : null, row("shapes", tr("Kind"), kindPick), row("type", tr("Title"), title),
          row("user", tr("Authors"), authors), row("calendar", tr("Year"), year), row("layers", tr("Space"), spacePick)] }),
        focus: () => { if (p) title.focus(); else find.focus(); const q = p ? [read.title, names(read.authors)].filter(Boolean).join(" ") : about.q; if (q) { if (!p) title.value = q; find.start(q); } },
        add: async () => {
          const chosen = {};
          if (hit) KEEP.forEach((k) => { if (hit[k]) chosen[k] = hit[k]; });
          Object.assign(chosen, { title: title.value.trim(), year: year.value.trim(), authors: hit && authors.value === names(hit.authors) ? hit.authors : authors.value.split(",").map((x) => x.trim()).filter(Boolean) });
          if (!chosen.title) throw new Error(tr("The entry needs a title"));
          const made = await post("/library/new", { chosen: JSON.stringify(chosen), kind, space, token: p ? p.token : "" });
          return { uid: made.uid, title: chosen.title };
        } };
    }
    setTimeout(() => cd.add(picker, { bare: tr("Add without a file"), startBare: !!about.q || ["film", "tv", "game"].includes(about.kind), // those have no file to give here
      page, drop,
      receive: async (file, how) => { reads.set(file, await post("/library/new/file", { file }, how)); },
      plan: (files) => files.map((f) => reads.get(f)), forget: () => reads.forEach(drop),
      close: () => cd.window.close(), done: (added) => opened(about.back, added) }));
  }
  const look = () => document.querySelectorAll("[data-library-add]").forEach(wire);
  document.addEventListener("cc-modal-content", look);
  document.addEventListener("DOMContentLoaded", look);
})();
