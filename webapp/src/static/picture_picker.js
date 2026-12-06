// The Pineart tab of an upload window: the chosen picture is fetched from Art and handed to the zone's file input as if it had been
// picked from disk, so the crop editor and the form run exactly as they do for an upload.
(function () {
  const get = (url) => fetch(url, { credentials: "same-origin" }).then((r) => { if (!r.ok) throw new Error(r.status); return r; });

  function wire(host) {
    const upload = host.querySelector("[data-picker-upload]"), box = host.querySelector("[data-picker]");
    const grid = box.querySelector("[data-picker-grid]"), empty = box.querySelector("[data-picker-empty]"), more = box.querySelector("[data-picker-more]");
    const search = box.querySelector("[data-picker-search]"), fit = box.querySelector("[data-picker-fit]");
    const ratio = parseFloat(host.dataset.pickerRatio) || 0;
    let cursor = "", timer = 0, turn = 0;

    function tile(p) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "picker-tile"; b.setAttribute("role", "option"); b.title = p.title; b.setAttribute("aria-label", p.title || "Picture");
      const img = document.createElement("img");
      img.src = "/picker/" + p.uid + "?w=480"; img.alt = ""; img.loading = "lazy";
      b.append(img);
      b.addEventListener("click", () => pick(p));
      return b;
    }
    async function pick(p) {
      try {
        const blob = await (await get("/picker/" + encodeURIComponent(p.uid) + "?w=2400")).blob();
        const input = upload.querySelector('input[type="file"]');
        const data = new DataTransfer();
        data.items.add(new File([blob], (p.title || "picture") + ".webp", { type: "image/webp" }));
        input.files = data.files;
        show("upload");
        input.dispatchEvent(new Event("change", { bubbles: true }));
      } catch (e) {
        if (window.ccToast) window.ccToast({ message: "That picture could not be loaded", variant: "error" });
      }
    }
    async function load(append) {
      const mine = ++turn;
      if (!append) { grid.replaceChildren(); cursor = ""; }
      const q = new URLSearchParams({ q: search.value.trim(), cursor, limit: "48" });
      if (ratio && fit.getAttribute("aria-pressed") === "true") q.set("fit", String(ratio));
      try {
        const got = await (await get("/picker/list?" + q)).json();
        if (mine !== turn) return;
        got.items.forEach((p) => grid.append(tile(p)));
        cursor = got.next; more.hidden = !got.next;
        empty.hidden = grid.children.length > 0;
      } catch (e) {
        if (window.ccToast) window.ccToast({ message: "Your pictures could not be loaded", variant: "error" });
      }
    }
    function show(name) {
      host.querySelectorAll("[data-picker-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.pickerTab === name)));
      upload.hidden = name !== "upload"; box.hidden = name === "upload";
      if (name === "pineart") { load(false); search.focus(); }
    }
    host.querySelectorAll("[data-picker-tab]").forEach((b) => b.addEventListener("click", () => show(b.dataset.pickerTab)));
    fit.addEventListener("click", () => { fit.setAttribute("aria-pressed", String(fit.getAttribute("aria-pressed") !== "true")); load(false); });
    more.addEventListener("click", () => load(true));
    search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => load(false), 250); });
    search.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
  }

  function init(root) {
    (root || document).querySelectorAll("[data-picker-host]").forEach((host) => {
      if (host.dataset.pickerWired) return;
      host.dataset.pickerWired = "1";
      wire(host);
    });
  }
  document.addEventListener("DOMContentLoaded", () => init(document));
  document.addEventListener("cc-modal-content", () => init(document));
})();
