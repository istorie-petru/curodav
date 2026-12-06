// Teaching pages refresh in place (no page reload, no window rebuild):
// - A list or class page marks its content `data-smart-region`; a window closing after a change swaps it (modal.js + smart_region.js).
// - A form marked `data-teach-local` posts in the background: on a page the regions are swapped from the answer, inside a window
//   the window's `data-teach-region` parts are. A confirm sheet still asks first (app.js runs before this).
// - In the worksheet window a link marked `data-teach-nav` (a block, the settings) swaps the window's regions only, and a row that
//   saves refreshes them from the window's own address (`data-teach-url`), so the list of blocks, their counts and shortages follow.
(function () {
  const FETCH = { "X-Requested-With": "fetch" };

  function toastFrom(url) {
    const q = new URL(url, location.href).searchParams;
    const message = q.get("error") || q.get("note");
    if (message && window.ccToast) window.ccToast({ message, variant: q.get("error") ? "error" : undefined });
  }

  function modalRoot() { return document.getElementById("modal-overlay"); }

  function swap(selector, root, fresh) {
    let swapped = 0;
    root.querySelectorAll(selector).forEach((el) => {
      const next = el.id && fresh.getElementById(el.id);
      if (next) { el.innerHTML = next.innerHTML; swapped += 1; }
    });
    return swapped;
  }

  async function refreshWindow(url) {
    const root = modalRoot();
    if (!root || !root.querySelector("[data-teach-region]")) { if (window.CCModal) await window.CCModal.refresh(); return; }
    const resp = await fetch(url, { headers: FETCH });
    if (!resp.ok) return;
    const fresh = new DOMParser().parseFromString(await resp.text(), "text/html");
    if (!swap("[data-teach-region]", root, fresh) && window.CCModal) { await window.CCModal.refresh(); return; }
    const title = fresh.querySelector(".modal-header h1");
    const here = root.querySelector(".modal-header h1");
    if (title && here) here.textContent = title.textContent;
    const pane = root.querySelector("[data-teach-title]");
    const head = document.getElementById("teach-pane-title");
    if (pane && head) head.textContent = pane.getAttribute("data-teach-title");
    if (window.CCModal) { window.CCModal.setUrl(url); window.CCModal.markChanged(); }
  }

  function currentWindowUrl() {
    const holder = document.querySelector("#modal-overlay [data-teach-url]");
    return holder ? holder.getAttribute("data-teach-url") : "";
  }

  // A row of a Teaching window saved: its window follows.
  document.addEventListener("cc-vi-saved", (event) => {
    if (!event.detail || String(event.detail.url).indexOf("/teaching/") !== 0) return;
    const url = currentWindowUrl();
    if (url) refreshWindow(url);
    else if (document.querySelector("#modal-overlay [data-teach-refresh]") && window.CCModal) { window.CCModal.markChanged(); window.CCModal.refresh(); }
  });

  // Moving between the blocks and the settings of a worksheet stays in the same window.
  document.addEventListener("click", (e) => {
    const link = e.target.closest && e.target.closest("#modal-overlay a[data-teach-nav]");
    if (!link || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    e.stopPropagation();
    refreshWindow(link.getAttribute("href"));
  }, true);

  // A form that changes something and comes back to the same place.
  // Caught before the window's own form handling; a form that asks first waits for its yes (app.js submits it again, confirmed).
  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-teach-local")) return;
    if ((form.hasAttribute("data-confirm-sheet") || form.action.includes("/delete")) && !form.dataset.confirmed) return;
    e.preventDefault();
    e.stopPropagation();
    const inWindow = !!form.closest("#modal-overlay");
    try {
      const resp = await fetch(form.action, { method: "POST", headers: FETCH, body: new FormData(form) });
      if (!resp.ok) throw new Error("failed");
      toastFrom(resp.url);
      if (inWindow) {
        const url = new URL(resp.url, location.href);
        url.searchParams.delete("note");
        await refreshWindow(url.pathname + url.search);
        return;
      }
      const fresh = new DOMParser().parseFromString(await resp.text(), "text/html");
      const samePage = new URL(resp.url, location.href).pathname === location.pathname;
      if (!samePage || !swap("[data-smart-region]", document, fresh)) { location.href = resp.url; return; }
    } catch (err) {
      form.removeAttribute("data-teach-local");
      form.submit();
    } finally {
      delete form.dataset.confirmed;
    }
  }, true);

  const open = new URLSearchParams(location.search).get("open");
  if (open && window.CCModal) window.addEventListener("load", () => window.CCModal.open("/teaching/exams/" + encodeURIComponent(open)));
})();
