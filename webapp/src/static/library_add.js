// The "Add to the library" window (templates/library_add_modal.html): the search asks /library/new/search as the text or the
// Kind changes; a result row is picked and the footer's Add makes the entry. The one chosen or dropped file (one entry = one
// file, never more) is attached to it.
(function () {
  var timer = null;
  var asked = 0;
  var files = new WeakMap(); // root -> the one dropped file waiting for Add
  var picks = new WeakMap(); // result radio -> what Add sends for it

  function rootOf(el) { return el && el.closest ? el.closest("[data-library-add]") : null; }
  function root() { return document.querySelector("[data-library-add]"); }
  function kindOf(r) { return new FormData(r).get("kind") || ""; }
  function goButton() { return document.querySelector("[data-library-add-go]"); }
  function text(r) { return r.querySelector("[data-library-add-q]").value.trim(); }
  function toast(message, variant) { if (window.ccToast) window.ccToast({ message: message, variant: variant || "default" }); }
  function inModal(r) { return !!r.closest("#modal-overlay"); }

  function el(tag, cls, content) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (content) e.textContent = content;
    return e;
  }

  function cover(src, iconName) {
    var box = el("span", "library-add-cover");
    if (src) { var img = el("img"); img.loading = "lazy"; img.alt = ""; img.src = src; box.appendChild(img); }
    else box.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#icon-' + (iconName || "book-open") + '"></use></svg>';
    return box;
  }

  function names(authors) { return (authors || []).map(function (a) { return [a.given, a.family].filter(Boolean).join(" "); }).filter(Boolean).join(", "); }

  function line(main, sub, badge) {
    var t = el("span", "library-add-text");
    t.appendChild(el("span", "library-add-title", main));
    t.appendChild(el("span", "library-add-sub", sub));
    if (badge) t.appendChild(el("span", "library-add-badge", badge));
    return t;
  }

  function render(r, data, q) {
    var box = r.querySelector("[data-library-add-results]");
    box.innerHTML = "";
    (data.own || []).forEach(function (m) {
      var row = el("a", "library-add-row is-own");
      row.href = m.url;
      row.setAttribute("role", "listitem");
      row.appendChild(cover(m.cover, m.icon));
      row.appendChild(line(m.title, [names(m.authors), m.year, m.kind].filter(Boolean).join(" · "), "Already in your library"));
      box.appendChild(row);
    });
    (data.results || []).forEach(function (c) {
      box.appendChild(pickRow(c, cover(c.cover_url ? "/library/lookup/cover?u=" + encodeURIComponent(c.cover_url) : "", ""),
        line(c.title + (c.subtitle ? ": " + c.subtitle : ""), [names(c.authors) || c.publisher || c.container_title, c.year, c.kind, c.source].filter(Boolean).join(" · "))));
    });
    var down = data.errors || [];
    if (down.length) {
      var which = down.length > 1 ? down.slice(0, -1).join(", ") + " and " + down[down.length - 1] : down[0];
      box.appendChild(el("p", "muted library-add-note", which + " could not be reached. Try again in a moment."));
    }
    if (!(data.own || []).length && !(data.results || []).length && !(data.errors || []).length) {
      box.appendChild(el("p", "muted library-add-note", data.hint || (kindOf(r) === "game" ? "Games have no online source: add it as typed." : "Nothing found online.")));
    }
    var plus = el("span", "library-add-cover");
    plus.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#icon-plus"></use></svg>';
    var typed = pickRow({ title: q }, plus, line("“" + q + "” as typed", oneFile(r) ? "With the file " + oneFile(r).name : "Fill in the rest on its page"));
    typed.classList.add("library-add-typed");
    box.appendChild(typed);
    syncGo();
  }

  // A row that can be added: picking it (the whole row is the radio's label) arms the footer's Add.
  function pickRow(chosen, coverBox, text) {
    var row = el("label", "library-add-row library-add-pick");
    var radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "library-add-pick";
    radio.className = "sr-only";
    picks.set(radio, chosen);
    row.appendChild(radio);
    row.appendChild(coverBox);
    row.appendChild(text);
    var mark = el("span", "library-add-check");
    mark.innerHTML = '<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-check"></use></svg>';
    row.appendChild(mark);
    return row;
  }

  function picked(r) {
    var on = r && r.querySelector('input[name="library-add-pick"]:checked');
    return on ? picks.get(on) : null;
  }

  function oneFile(r) { return (r && files.get(r)) || null; }

  function syncGo() {
    var go = goButton();
    if (go) go.disabled = !picked(root());
  }

  function search(r) {
    var q = text(r);
    var box = r.querySelector("[data-library-add-results]");
    if (!q) { box.innerHTML = ""; syncGo(); return; }
    var mine = ++asked;
    box.setAttribute("aria-busy", "true");
    if (!box.querySelector(".library-add-row")) box.innerHTML = '<p class="muted library-add-note">Searching…</p>';
    fetch("/library/new/search?" + new URLSearchParams({ q: q, kind: kindOf(r) }), { headers: { "X-Requested-With": "fetch" } })
      .then(function (resp) { return resp.json(); })
      .then(function (data) { if (mine === asked) render(r, data, q); })
      .catch(function () { if (mine === asked) box.innerHTML = '<p class="muted library-add-note">The search could not be made. Try again in a moment.</p>'; })
      .finally(function () { if (mine === asked) box.removeAttribute("aria-busy"); });
  }

  // The new entry's page opens, except over a page with work in it (a note): there the window closes and the toast offers the page.
  function opened(r, uid, title) {
    var back = r.getAttribute("data-return-to");
    var page = "/library/" + uid;
    if (back && window.CCModal) { toast(window.t("“%(title)s” added", { title })); window.CCModal.markChanged(); window.CCModal.open(back); return; }
    if (inModal(r) && !/^\/(explorer|library)(\/|$|\?)/.test(location.pathname)) {
      window.CCModal.close();
      if (window.ccToast) window.ccToast({ message: window.t("“%(title)s” added", { title }), actions: [{ label: window.t("Open"), onAction: function () { location.href = page; } }] });
      return;
    }
    toast(window.t("“%(title)s” added", { title }));
    location.href = page;
  }

  function create(r, chosen, button) {
    var body = new FormData();
    body.append("chosen", JSON.stringify(chosen));
    body.append("kind", kindOf(r));
    body.append("space", new FormData(r).get("space") || "");
    var file = oneFile(r);
    if (file) body.append("file", file, file.name);
    button.disabled = true;
    fetch("/library/new", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: body })
      .then(function (resp) { return resp.json().then(function (data) { return { ok: resp.ok, data: data }; }); })
      .then(function (res) {
        if (!res.ok || !res.data.uid) { button.disabled = false; toast((res.data.detail && res.data.detail[0] && res.data.detail[0].msg) || res.data.error || "That could not be added", "error"); return; }
        opened(r, res.data.uid, chosen.title || "");
      })
      .catch(function () { button.disabled = false; toast("That could not be added", "error"); });
  }

  // "Author - Title (2001).epub" reads as "Author Title"; underscores and dots are spaces.
  function guess(name) {
    return name.replace(/\.[^.]+$/, "").replace(/[_.]+/g, " ").replace(/\s*[-–]\s*/g, " ").replace(/\s*[([].*?[)\]]\s*/g, " ").replace(/\s+/g, " ").trim();
  }

  function setFile(r, file) {
    if (file) files.set(r, file); else files.delete(r);
  }

  // Empties the Files input (and its shown name) through its own clear button.
  function clearFiles(r) {
    var clear = r.querySelector("[data-upload-clear]");
    if (clear && !clear.hidden) clear.click();
    files.delete(r);
  }

  function take(r, list) {
    list = Array.prototype.slice.call(list || []);
    if (!list.length) return;
    if (list.length > 1) { // one entry is one file, never more
      clearFiles(r);
      toast("One entry takes one file. Choose a single file.", "error");
      return;
    }
    setFile(r, list[0]);
    var q = r.querySelector("[data-library-add-q]");
    q.value = guess(list[0].name);
    var books = r.querySelector('input[name="kind"][value="book"]');
    if (books && !books.checked) { books.checked = true; books.dispatchEvent(new Event("change", { bubbles: true })); }
    else search(r);
    q.focus();
  }

  document.addEventListener("input", function (e) {
    if (!(e.target.matches && e.target.matches("[data-library-add-q]"))) return;
    var r = rootOf(e.target);
    clearTimeout(timer);
    timer = setTimeout(function () { search(r); }, 350);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.matches && e.target.matches("[data-library-add-q]")) {
      e.preventDefault();
      clearTimeout(timer);
      search(rootOf(e.target));
    }
  });
  document.addEventListener("click", function (e) {
    var go = e.target.closest && e.target.closest("[data-library-add-go]");
    if (go) {
      var r = root();
      var chosen = picked(r);
      if (chosen) create(r, chosen, go);
      return;
    }
    var clear = e.target.closest && e.target.closest("[data-library-add] [data-upload-clear]");
    if (clear) { var cr = rootOf(clear); files.delete(cr); syncGo(); if (text(cr)) search(cr); return; }
    var own = e.target.closest && e.target.closest(".library-add-row.is-own");
    if (own && inModal(own) && window.CCModal) { e.preventDefault(); window.CCModal.open(own.getAttribute("href")); }
  });
  document.addEventListener("change", function (e) {
    if (!e.target.matches) return;
    if (e.target.matches("[data-library-add-files]")) { take(rootOf(e.target) || root(), e.target.files); return; }
    if (e.target.matches('[data-library-add] input[name="kind"]')) { search(rootOf(e.target)); return; }
    if (e.target.matches('input[name="library-add-pick"]')) syncGo();
  });
  document.addEventListener("dragover", function (e) {
    var r = rootOf(e.target);
    if (!r || !e.dataTransfer || Array.prototype.indexOf.call(e.dataTransfer.types, "Files") < 0) return;
    e.preventDefault();
    r.classList.add("is-dropping");
  });
  document.addEventListener("dragleave", function (e) { var r = rootOf(e.target); if (r && !r.contains(e.relatedTarget)) r.classList.remove("is-dropping"); });
  document.addEventListener("drop", function (e) {
    var r = rootOf(e.target);
    if (!r || !e.dataTransfer || !e.dataTransfer.files.length) return;
    r.classList.remove("is-dropping");
    if (e.target.closest("[data-upload-zone]")) return; // the Files input takes it itself (upload_zone.js)
    e.preventDefault();
    // Dropped anywhere in the window, the files go into the Files input, which shows their names and fires change.
    var input = r.querySelector("[data-library-add-files]");
    if (!input) { take(r, e.dataTransfer.files); return; }
    input.files = e.dataTransfer.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  // A window opened with text already in the box (from a picker's "add") searches for it at once.
  document.addEventListener("cc-modal-content", function () { var r = root(); if (r && text(r)) search(r); });
  document.addEventListener("DOMContentLoaded", function () { var r = root(); if (r && text(r)) search(r); });
})();
