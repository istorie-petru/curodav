/* Settings, Appearance, Sidebar: drag a row by its handle (or move it with the arrow keys on the handle) to reorder the sidebar's app
   links, flip its switch to show or hide one. Every change is saved at once and the sidebar on this page follows. */
(function () {
  function init() {
    const card = document.querySelector("[data-sidebar-apps]");
    if (!card || card.dataset.bound) return;
    card.dataset.bound = "1";
    const rows = () => [...card.querySelectorAll(".sidebar-app-row")];
    let dragged = null;

    async function save() {
      const apps = rows().map((r) => ({ key: r.dataset.key, shown: r.querySelector("input[role=switch]").checked }));
      try {
        const response = await fetch(card.dataset.saveUrl, { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
                                                             body: JSON.stringify({ apps }) });
        if (!response.ok) throw new Error();
        await refreshSidebar();
        if (window.ccToast) window.ccToast({ message: "Sidebar saved" });
      } catch (e) {
        if (window.ccToast) window.ccToast({ message: "The sidebar could not be saved", variant: "error" });
      }
    }

    async function refreshSidebar() {
      const html = await (await fetch(location.pathname, { headers: { "X-Requested-With": "navigate" } })).text();
      const fresh = new DOMParser().parseFromString(html, "text/html").querySelector("#mobile-nav-drawer");
      const nav = document.querySelector("#mobile-nav-drawer");
      if (fresh && nav) {
        nav.innerHTML = fresh.innerHTML;
        document.dispatchEvent(new Event("pagereveal"));  // sidebar_tree.js binds its toggles again
      }
    }

    card.addEventListener("change", (event) => { if (event.target.matches("input[role=switch]")) save(); });
    card.addEventListener("dragstart", (event) => {
      const row = event.target.closest(".sidebar-app-row");
      if (!row) return;
      dragged = row;
      row.classList.add("is-dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", row.dataset.key);
    });
    card.addEventListener("dragover", (event) => {
      const over = event.target.closest(".sidebar-app-row");
      if (!dragged || !over || over === dragged) return;
      event.preventDefault();
      const box = over.getBoundingClientRect();
      over.parentNode.insertBefore(dragged, event.clientY < box.top + box.height / 2 ? over : over.nextSibling);
    });
    card.addEventListener("dragend", () => {
      if (!dragged) return;
      dragged.classList.remove("is-dragging");
      dragged = null;
      save();
    });
    card.addEventListener("keydown", (event) => {
      const grip = event.target.closest(".sidebar-app-grip");
      if (!grip || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      const row = grip.closest(".sidebar-app-row");
      const list = rows();
      const at = list.indexOf(row);
      const to = event.key === "ArrowUp" ? at - 1 : at + 1;
      if (to < 0 || to >= list.length) return;
      if (event.key === "ArrowUp") row.parentNode.insertBefore(row, list[to]);
      else row.parentNode.insertBefore(row, list[to].nextSibling);
      grip.focus();
      save();
    });
  }
  document.addEventListener("DOMContentLoaded", init);
  document.addEventListener("pagereveal", init);
  document.addEventListener("cc-modal-content", init);
})();
