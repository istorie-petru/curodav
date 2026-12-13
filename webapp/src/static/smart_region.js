// Smart refresh for sorted and filtered lists: a click on a `[data-smart-link]` or the submit of a
// `[data-smart-form]` (GET) fetches the same URL and swaps only the `[data-smart-region]` elements (matched by id),
// so scroll, open menus and the rest of the page stay put. `[data-smart-attrs="href"]` elements get just those
// attributes copied. Any failure falls back to a normal navigation.
(function () {
  let controller = null;

  async function refresh(url, fallback) {
    if (controller) controller.abort();
    controller = new AbortController();
    const endBusy = window.ccBusy ? window.ccBusy.begin() : null;
    try {
      const resp = await fetch(url, { headers: { "X-Requested-With": "fetch" }, signal: controller.signal });
      if (!resp.ok) throw new Error("refresh failed");
      const next = new DOMParser().parseFromString(await resp.text(), "text/html");
      if (!(await swapRegions(next))) throw new Error("no region");
      document.querySelectorAll("[data-smart-attrs]").forEach((el) => {
        const fresh = el.id && next.getElementById(el.id);
        if (!fresh) return;
        el.dataset.smartAttrs.split(",").forEach((attr) => el.setAttribute(attr, fresh.getAttribute(attr) || ""));
      });
      history.replaceState(null, "", url);
      document.dispatchEvent(new CustomEvent("cc-region-refreshed"));
    } catch (err) {
      if (err.name === "AbortError") return;
      fallback();
    } finally {
      if (endBusy) endBusy();
    }
  }

  // The regions to swap: the page's own [data-smart-region]s, else its whole main when the page allows it (base.html
  // marks main data-smart-main on pages whose scripts survive a swap).
  function regionsHere() {
    const own = document.querySelectorAll("[data-smart-region]");
    if (own.length) return Array.from(own);
    const main = document.querySelector("main[data-smart-main]");
    return main ? [main] : [];
  }

  // What a script does on new content, as modal.js does for a modal's body.
  function rewire(root) {
    ["CCAvatarCropper", "CCContactPhoneEmailRows", "CCLabelRolePicker", "CCLabelFormPicker", "CCEventFormatToggle", "CCHolidayDateSync",
      "CCNotebookPropertyRows", "CCNotebookFieldOptionRows", "CCQuickAdd", "CCWidgetPreview"].forEach((name) => {
      if (window[name] && window[name].init) window[name].init(root);
    });
    if (window.CCActionMenu) window.CCActionMenu.init();
    document.dispatchEvent(new CustomEvent("cc-modal-content"));
  }

  // A message the server put on the page (?note= / ?error=) becomes a toast; resolves whether there was one.
  function flashes(root) {
    const found = root.querySelectorAll("[data-dm-flash]");
    found.forEach((el) => {
      if (window.ccToast) window.ccToast({ message: el.textContent.trim(), variant: el.getAttribute("data-dm-flash") === "error" ? "error" : "default" });
      el.remove();
    });
    return found.length > 0;
  }

  async function swapRegions(next) {
    const regions = regionsHere();
    const y = window.scrollY;
    const jobs = [];
    regions.forEach((region) => {
      const fresh = region.id && next.getElementById(region.id);
      if (!fresh) return;
      jobs.push(window.ccApi && window.ccApi.swap ? window.ccApi.swap(region, fresh, true) : Promise.resolve((region.innerHTML = fresh.innerHTML, region)));
    });
    if (!jobs.length) return false;
    const swapped = await Promise.all(jobs);
    window.scrollTo(window.scrollX, y);
    if (swapped.some((el) => el.matches("main"))) {
      if (next.title) document.title = next.title;
      Array.from(next.body.attributes).forEach((at) => { if (at.name.startsWith("data-")) document.body.setAttribute(at.name, at.value); });
      swapped.forEach(rewire);
    }
    swapped.forEach(flashes);
    return true;
  }

  // Refreshes the regions of the current page after a change; resolves false when the page has none.
  window.ccSmartRefresh = function () {
    if (!regionsHere().length && typeof window.ccPageRefresh === "function") {
      return window.ccPageRefresh().then(() => true, () => false);  // a page that refreshes its own regions
    }
    if (!regionsHere().length) return Promise.resolve(false);
    return new Promise((resolve) => {
      refresh(window.location.href, () => resolve(false)).then(() => resolve(true));
    });
  };

  // A change to a note (pin, delete, bulk edit) refreshes the regions of a page that has them.
  document.addEventListener("cc-entity-changed", function (e) {
    if (!e.detail || e.detail.type !== "notebook" || !document.querySelector("[data-smart-region]")) return;
    e.detail.claimed = true;
    window.ccSmartRefresh();
  });

  document.addEventListener("click", function (e) {
    const link = e.target.closest("a[data-smart-link]");
    if (!link || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    e.preventDefault();
    refresh(link.href, () => { window.location.href = link.href; });
  });

  // A plain POST form on a page with data-smart-post saves without leaving the page: the answer to the post (the page the
  // server redirects to) replaces main in place, and its note, or "Saved", shows as a toast. A redirect elsewhere, or a
  // save that changes the sidebar, the language or the accent, goes on to that page as before. Sign-in, export, import
  // and anything that downloads keep the browser's own submit. Listens on window, so every page script and the confirm
  // sheet see the submit first.
  const OWN_SUBMIT = /\/(login|logout|setup|oauth|passkey|webauthn|password|unlock|lock|token|pair|export|download|import|restore|reset)(\/|$|-)/i;

  function chrome(doc) {
    const style = Array.from(doc.querySelectorAll("head style")).map((el) => el.textContent).join("|");
    const nav = doc.getElementById("mobile-nav-drawer");
    return [doc.documentElement.getAttribute("lang") || "", style, nav ? nav.textContent.replace(/\s+/g, " ") : ""].join("#");
  }

  window.addEventListener("submit", async function (e) {
    const form = e.target;
    if (e.defaultPrevented || !(form instanceof HTMLFormElement)) return;
    const main = document.querySelector("main[data-smart-post]");
    if (!main || !main.contains(form) || (form.getAttribute("method") || "get").toLowerCase() !== "post") return;
    if (form.hasAttribute("data-no-smart") || form.target || form.enctype === "text/plain") return;
    const action = new URL(form.getAttribute("action") || window.location.href, window.location.href);
    if (action.origin !== window.location.origin || OWN_SUBMIT.test(action.pathname)) return;
    e.preventDefault();
    const submitter = e.submitter;
    const body = new FormData(form);
    if (submitter && submitter.name) body.append(submitter.name, submitter.value);
    if (submitter) submitter.disabled = true;
    const endBusy = window.ccBusy ? window.ccBusy.begin() : null;
    try {
      const resp = await fetch(action, { method: "POST", body, credentials: "same-origin" });
      const landed = new URL(resp.url);
      if (resp.redirected && /^\/(login|setup)/.test(landed.pathname)) { window.location.reload(); return; }
      const type = resp.headers.get("content-type") || "";
      if (!type.includes("text/html")) {
        if (!resp.ok) throw new Error("not saved");
        const name = (/filename="?([^";]+)/.exec(resp.headers.get("content-disposition") || "") || [])[1];
        if (name) {
          const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(await resp.blob()), download: name });
          document.body.appendChild(link); link.click(); link.remove();
        } else {
          window.location.replace(window.location.href);
        }
        return;
      }
      const next = new DOMParser().parseFromString(await resp.text(), "text/html");
      if (!resp.ok && !next.querySelector("[data-dm-flash]")) throw new Error("not saved");
      if (landed.pathname !== window.location.pathname || chrome(next) !== chrome(document)) {
        if (window.ccToastNext) window.ccToastNext({ message: window.t ? window.t("Saved") : "Saved" });
        window.location.href = landed.href;
        return;
      }
      const hadNote = !!next.querySelector("main [data-dm-flash]");
      if (!(await swapRegions(next))) { window.location.href = landed.href; return; }
      landed.searchParams.delete("note");
      landed.searchParams.delete("error");
      history.replaceState(null, "", landed.pathname + landed.search + window.location.hash);
      if (!hadNote && window.ccToast) window.ccToast({ message: window.t ? window.t("Saved") : "Saved" });
      document.dispatchEvent(new CustomEvent("cc-region-refreshed"));
    } catch (err) {
      if (window.ccToast) window.ccToast({ message: window.t ? window.t("Not saved. Try again.") : "Not saved. Try again.", variant: "error" });
    } finally {
      if (endBusy) endBusy();
      if (submitter && submitter.isConnected) submitter.disabled = false;
    }
  });

  document.addEventListener("submit", function (e) {
    const form = e.target;
    if (!form.matches || !form.matches("form[data-smart-form]")) return;
    e.preventDefault();
    const params = new URLSearchParams(new FormData(form));
    const url = new URL(form.getAttribute("action") || window.location.pathname, window.location.href);
    url.search = params.toString();
    refresh(url.toString(), () => { window.location.href = url.toString(); });
  });
})();
