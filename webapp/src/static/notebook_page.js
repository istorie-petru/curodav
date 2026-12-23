// The Notebook page (templates/notebook_page.html) changes its list in place (István 2026-12-13): a pick in the folder tree, a
// Notes/Entries tab, a search or a filter fetches the page and swaps only the list, the tree, the tabs and the header bar's chips,
// so the page around them never reloads. A saved note refreshes the list the same way (ccPageRefresh). Any failure goes there
// with a normal navigation instead.
(function () {
  "use strict";
  if (!document.getElementById("nbp-body")) return;
  let controller = null;

  function onNotebook(url) {
    return url.origin === window.location.origin && url.pathname === "/notebook";
  }

  // The parts of the page a change can touch, matched old to new.
  function parts(doc) {
    return {
      body: doc.getElementById("nbp-body"),
      tree: doc.getElementById("nbp-tree"),
      header: doc.querySelector("cd-header-bar"),
    };
  }

  // The header comes as the server wrote it (a fetched page's <cd-header-bar> has not built itself), so the whole element is
  // put in and builds itself: its lit tab, its chips and the search's kept view, space and tag all follow the list. Swapping
  // only the built parts found nothing to swap, so the tab of the last page stayed lit (István 2026-12-22).
  function swapHeader(header, fresh) {
    const field = header.querySelector("[data-header-search]");
    const typing = field && document.activeElement === field;
    const typed = field ? field.value : "";
    const next = document.importNode(fresh, true);
    header.replaceWith(next);
    if (window.ccPageHeader) window.ccPageHeader.init();
    if (!typing) return;
    const now = next.querySelector("[data-header-search]");
    if (!now) return;
    now.value = typed;
    now.focus();
    now.setSelectionRange(typed.length, typed.length);
  }

  async function show(href, how) {
    const url = new URL(href, window.location.href);
    if (controller) controller.abort();
    controller = new AbortController();
    const endBusy = window.ccBusy ? window.ccBusy.begin() : null;
    const body = document.getElementById("nbp-body");
    body.setAttribute("aria-busy", "true");
    try {
      const resp = await fetch(url, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin", signal: controller.signal });
      if (!resp.ok || resp.redirected) throw new Error("not the notebook");
      const next = parts(new DOMParser().parseFromString(await resp.text(), "text/html"));
      const here = parts(document);
      if (!next.body || !here.body) throw new Error("no list");
      here.body.innerHTML = next.body.innerHTML;
      here.body.setAttribute("aria-label", next.body.getAttribute("aria-label") || "");
      if (here.tree && next.tree) here.tree.innerHTML = next.tree.innerHTML;
      if (here.header && next.header) swapHeader(here.header, next.header);
      const path = url.pathname + url.search;
      if (how === "push") history.pushState({ nbp: true }, "", path);
      else if (how === "replace") history.replaceState({ nbp: true }, "", path);
      if (how === "push") window.scrollTo(window.scrollX, 0);
      document.dispatchEvent(new CustomEvent("cc-region-refreshed"));
    } catch (err) {
      if (err.name === "AbortError") return;
      if (how === "push") window.location.href = url.href; else window.location.reload();
    } finally {
      body.removeAttribute("aria-busy");
      if (endBusy) endBusy();
    }
  }

  // The tree's rows and the header's Notes and Entries tabs (Documents is another page and loads as before).
  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = e.target.closest && e.target.closest("#nbp-tree a[href], .page-header-region .header-views a[href]");
    if (!link) return;
    const url = new URL(link.href, window.location.href);
    if (!onNotebook(url)) return;
    e.preventDefault();
    show(url.href, "push");
  });

  // The header's search field, its filter chips and the Filters panel all submit its form.
  document.addEventListener("submit", function (e) {
    const form = e.target;
    if (e.defaultPrevented || !(form instanceof HTMLFormElement) || !form.matches("[data-header-form]")) return;
    const url = new URL(form.getAttribute("action") || window.location.pathname, window.location.href);
    if (!onNotebook(url)) return;  // "search everything" leaves for /search as before
    e.preventDefault();
    const params = new URLSearchParams();
    new FormData(form).forEach((value, key) => { if (String(value).trim()) params.append(key, value); });
    url.search = params.toString();
    show(url.href, "push");
  });

  window.addEventListener("popstate", function () {
    if (onNotebook(new URL(window.location.href))) show(window.location.href, "none");
  });

  // A long list comes a part at a time: its last row is an empty marker that fetches the next part when it nears the screen.
  let more = null;
  async function loadMore(marker) {
    if (more) more.unobserve(marker);
    try {
      const resp = await fetch(marker.dataset.nbpMore, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
      if (!resp.ok || resp.redirected || !marker.isConnected) return;
      const holder = document.createElement("template");
      holder.innerHTML = await resp.text();
      marker.replaceWith(holder.content);
      watchMore();
      document.dispatchEvent(new CustomEvent("cc-region-refreshed"));
    } catch (err) {
      if (marker.isConnected) marker.remove();
    }
  }
  function watchMore() {
    const marker = document.querySelector("#nbp-body .nbp-next");
    if (!marker) return;
    if (!("IntersectionObserver" in window)) { loadMore(marker); return; }
    if (!more) more = new IntersectionObserver(function (seen) {
      seen.forEach(function (e) { if (e.isIntersecting) loadMore(e.target); });
    }, { rootMargin: "1200px 0px" });
    more.observe(marker);
  }
  watchMore();
  document.addEventListener("cc-region-refreshed", watchMore);

  // A new note made here opens in the note window over this page (István 2026-12-22), not on its own page: the New note form
  // asks for the window (open_in) and follows the answer into it (ui/kit/window.js data-modal-follow); the list behind it then
  // shows the note. "Create without opening" answers without a redirect, so it only closes and refreshes as before.
  let made = false;
  document.addEventListener("submit", function (e) {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || form.id !== "notebook-new-form") return;
    let field = form.querySelector('input[name="open_in"]');
    if (!field) form.append((field = Object.assign(document.createElement("input"), { type: "hidden", name: "open_in" })));
    field.value = "window";
    form.setAttribute("data-modal-follow", "");
    made = true;
  }, true);
  // The header's + (and the empty list's New note) makes a blank note at once and opens it in the note window, its title
  // ready to type into (notebook_page.html #nb-quick-form); no form to fill first.
  let making = false;
  async function quickNote(form) {
    if (making) return;
    making = true;
    try {
      const resp = await fetch(form.getAttribute("action"), { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form), credentials: "same-origin" });
      if (!resp.ok || !resp.redirected) throw new Error("not made");
      made = true;
      const at = new URL(resp.url);
      await cd.window.open(at.pathname + at.search);
    } catch (err) {
      cd.toast({ message: "Could not make the note", variant: "error" });
    } finally {
      making = false;
    }
  }
  document.addEventListener("click", function (e) {
    const link = e.target.closest && e.target.closest('[data-nb-quick], .page-header-region a.header-add[href="/notebook/new"]');
    const form = link && document.getElementById("nb-quick-form");
    if (!form || e.button || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    quickNote(form);
  }, true);

  document.addEventListener("cc-modal-content", function (e) {
    if (!made || !e.detail || !e.detail.root || !e.detail.root.querySelector("[data-md-note]")) return;
    made = false;
    show(window.location.href, "none");
  });

  // A note saved, pinned or deleted in its window refreshes the list only (ui/kit/window.js asks smart_region.js, which asks this).
  window.ccPageRefresh = function () { return show(window.location.href, "replace"); };
})();
