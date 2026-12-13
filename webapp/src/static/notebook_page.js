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
      tabs: doc.querySelector(".page-header-region .header-views"),
      bar: doc.querySelector(".page-header-region .header-bar"),
    };
  }

  function swapBar(bar, fresh) {
    const field = bar.querySelector("[data-header-search]");
    const typing = field && document.activeElement === field;
    const typed = field ? field.value : "";
    bar.innerHTML = fresh.innerHTML;
    if (!typing) return;
    const now = bar.querySelector("[data-header-search]");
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
      if (here.tabs && next.tabs) here.tabs.innerHTML = next.tabs.innerHTML;
      if (here.bar && next.bar) swapBar(here.bar, next.bar);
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

  // The tree's rows and the header's Notes and Entries tabs (Documents and Atlas are other pages and load as before).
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

  // A note saved, pinned or deleted in its window refreshes the list only (modal.js asks smart_region.js, which asks this).
  window.ccPageRefresh = function () { return show(window.location.href, "replace"); };
})();
