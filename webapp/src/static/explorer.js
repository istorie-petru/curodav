/* Explorer: the folder tree opens and closes and remembers it, Back and Forward walk the history, one click selects an item and fills
   the information pane (its rows edit in place through view_inline.js), a double click or Enter opens it, and arrow keys move the selection. */
// Moving between folders swaps the page's main part in place (fetch, then the new main replaces the old) instead of loading a new
// page; the address and history still follow, so Back, Forward and reload behave as before. Each swap starts the page script
// again on the new content and drops the listeners of the last one.
let explorerRun = null;
// Folder pages fetched ahead of a click: a pointer resting on a folder link or row starts the fetch, so the click finds it ready.
// Kept a few seconds only, and dropped whenever the page itself reloads in place after a change.
const explorerAhead = new Map();
const AHEAD_MS = 8000;

function explorerFetch(href, fresh) {
    const hit = explorerAhead.get(href);
    if (!fresh && hit && Date.now() - hit.at < AHEAD_MS) return hit.promise;
    const promise = fetch(href, { headers: { "X-Explorer-Swap": "1" } }).then((r) => {
        if (!r.ok || r.redirected && new URL(r.url).pathname !== "/explorer") throw new Error("swap");
        return r.text();
    });
    explorerAhead.set(href, { at: Date.now(), promise });
    promise.catch(() => explorerAhead.delete(href));
    return promise;
}

function explorerTargetOf(el) {
    const link = el.closest && el.closest("a[href], .explorer-item[data-type='folder'][data-open]");
    if (!link || !link.closest("#explorer, .explorer-bar, .explorer-view-panel, .sidebar-explorer-tree")) return null;
    if (link.matches("a") && (link.target || link.hasAttribute("data-modal") || link.hasAttribute("download"))) return null;
    const href = new URL(link.getAttribute("href") || link.dataset.open, window.location.href);
    return href.origin === window.location.origin && href.pathname === "/explorer" ? href.href : null;
}

let aheadTimer = 0;
document.addEventListener("pointerover", (event) => {
    const href = explorerTargetOf(event.target);
    clearTimeout(aheadTimer);
    if (href && href !== window.location.href) aheadTimer = setTimeout(() => explorerFetch(href, false).catch(() => {}), 60);
});
document.addEventListener("touchstart", (event) => {
    const href = explorerTargetOf(event.target);
    if (href) explorerFetch(href, false).catch(() => {});
}, { passive: true });

function explorerNavigate(url, push = true) {
    const target = new URL(url, window.location.href);
    if (target.origin !== window.location.origin || target.pathname !== "/explorer") { window.location.href = url; return; }
    const main = document.querySelector("main");
    // A reload in place after a change, Back and Forward, and a change of view or sort (which the folder remembers) never use a
    // page fetched ahead, and drop the others.
    const fresh = !push || target.searchParams.has("view") || target.searchParams.has("sort");
    if (fresh) explorerAhead.clear();
    const loading = setTimeout(() => main.classList.add("is-loading"), 120);
    const menuOpen = document.getElementById("explorer-view-panel")?.hidden === false;
    // The clicked folder shows as current in the tree at once.
    document.querySelectorAll(".xt-row.active").forEach((row) => row.classList.remove("active"));
    document.querySelectorAll(".xt-label").forEach((a) => { if (a.href === target.href) a.closest(".xt-row").classList.add("active"); });
    explorerFetch(target.href, fresh).then((html) => {
        clearTimeout(loading);
        const doc = new DOMParser().parseFromString(html, "text/html");
        const next = doc.querySelector("main");
        if (!next) throw new Error("swap");
        const scrollTree = document.querySelector(".explorer-tree")?.scrollTop || 0;
        // The tree keeps every branch the user had open; the server opens only the branch of the new folder.
        const opened = Array.from(document.querySelectorAll('.xt li[data-xt-key][aria-expanded="true"]')).map((li) => li.dataset.xtKey);
        main.className = next.className;
        main.innerHTML = next.innerHTML;
        document.title = doc.title;
        if (push) history.pushState({ explorer: true }, "", target.href);
        const tree = document.querySelector(".explorer-tree");
        const freshTree = doc.querySelector(".explorer-tree");
        if (tree && freshTree) tree.innerHTML = freshTree.innerHTML;  // the tree is in the sidebar, outside what was swapped
        if (tree) {
            opened.forEach((key) => { const li = tree.querySelector('li[data-xt-key="' + CSS.escape(key) + '"]'); if (li) li.setAttribute("aria-expanded", "true"); });
            tree.scrollTop = scrollTree;
        }
        explorerBoot();
        if (window.ccPageHeader) window.ccPageHeader.init();
        if (window.CCActionMenu) window.CCActionMenu.init();
        // A filter ticked in the view menu leaves the menu open for the next one.
        if (menuOpen) document.querySelector("[data-explorer-view]")?.click();
        document.dispatchEvent(new CustomEvent("cc-explorer-swapped"));
    }).catch(() => { window.location.href = target.href; });
}

window.addEventListener("popstate", () => { if (document.getElementById("explorer")) explorerNavigate(window.location.href, false); });

document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[href]");
    if (!link || link.target || link.hasAttribute("data-modal") || link.hasAttribute("download")) return;
    if (!link.closest("#explorer, .explorer-bar, .explorer-view-panel, .sidebar-explorer-tree")) return;
    const href = new URL(link.href, window.location.href);
    if (href.origin !== window.location.origin || href.pathname !== "/explorer") return;
    event.preventDefault();
    explorerNavigate(href.href);
});

document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!form.matches || !form.matches('form[action="/explorer"]') || (form.method || "get").toLowerCase() !== "get") return;
    event.preventDefault();
    explorerNavigate("/explorer?" + new URLSearchParams(new FormData(form)).toString());
});

document.addEventListener("DOMContentLoaded", () => explorerBoot());

function explorerBoot() {
    if (explorerRun) explorerRun.abort();
    explorerRun = new AbortController();
    const signal = explorerRun.signal;
    const on = (target, type, fn, options) => target.addEventListener(type, fn, { ...(options || {}), signal });
    const root = document.getElementById("explorer");
    if (!root) return;

    // Item size from the View menu, kept per browser.
    const SIZE_KEY = "cc-explorer-size";
    const applySize = (size) => {
        if (size === "m") document.documentElement.removeAttribute("data-explorer-size"); else document.documentElement.setAttribute("data-explorer-size", size);
        document.querySelectorAll("[data-explorer-size]").forEach((b) => { if (b.matches("button")) b.classList.toggle("active", b.dataset.explorerSize === size); });
    };
    let size = "m";
    try { size = localStorage.getItem(SIZE_KEY) || "m"; } catch (e) { /* the default size */ }
    applySize(size);
    document.querySelectorAll("button[data-explorer-size]").forEach((b) => on(b, "click", () => {
        applySize(b.dataset.explorerSize);
        try { localStorage.setItem(SIZE_KEY, b.dataset.explorerSize); } catch (e) { /* this page only */ }
    }));
    const pane = document.getElementById("explorer-info");
    let list = document.getElementById("explorer-items");
    const host = root.querySelector(".explorer-list");
    if (!list && host) { list = host.appendChild(document.createElement("div")); list.hidden = true; }  // an empty folder still takes drops
    const STORE = "cc-explorer-open";

    let remembered = {};
    try { remembered = JSON.parse(localStorage.getItem(STORE) || "{}"); } catch (e) { remembered = {}; }
    document.querySelectorAll(".xt li[data-xt-key]").forEach((li) => {
        const key = li.dataset.xtKey;
        if (key in remembered && li.getAttribute("aria-expanded") !== "true") li.setAttribute("aria-expanded", remembered[key] ? "true" : "false");
        if (li.querySelector(":scope > .xt-row.active, .xt-row.active")) li.setAttribute("aria-expanded", "true");
    });
    on(document, "click", (event) => {
        const twisty = event.target.closest("[data-xt-toggle]");
        if (!twisty) return;
        const li = twisty.closest("li");
        const open = li.getAttribute("aria-expanded") !== "true";
        li.setAttribute("aria-expanded", open ? "true" : "false");
        if (li.dataset.xtKey) {
            remembered[li.dataset.xtKey] = open;
            try { localStorage.setItem(STORE, JSON.stringify(remembered)); } catch (e) { /* storage may be off */ }
        }
    });
    // The header buttons hide the folder tree and the information pane; the choice is kept for the next visit.
    const html = document.documentElement;
    // The folder tree is in the sidebar, so the sidebar is wide here; the choice made with its own toggle is not touched.
    if (window.innerWidth > 720) html.setAttribute("data-sidebar-expanded", "1");
    function paintPane(button) {
        const which = button.dataset.explorerPane;
        const hidden = html.hasAttribute("data-explorer-" + which + "-hidden");
        const label = (hidden ? "Show " : "Hide ") + (which === "tree" ? "folders" : "information");
        button.setAttribute("aria-pressed", hidden ? "false" : "true");
        button.title = label;
        button.setAttribute("aria-label", label);
    }
    document.querySelectorAll("[data-explorer-pane]").forEach((button) => {
        const which = button.dataset.explorerPane;
        try { if (localStorage.getItem("cc-explorer-" + which + "-hidden") === "1") html.setAttribute("data-explorer-" + which + "-hidden", ""); } catch (e) { /* storage may be off */ }
        paintPane(button);
        button.addEventListener("click", () => {
            const attr = "data-explorer-" + which + "-hidden";
            const hide = !html.hasAttribute(attr);
            if (hide) html.setAttribute(attr, ""); else html.removeAttribute(attr);
            try { localStorage.setItem("cc-explorer-" + which + "-hidden", hide ? "1" : "0"); } catch (e) { /* storage may be off */ }
            paintPane(button);
        });
    });
    // The View menu in the header: view, sort, grouping and filters. It closes on a click elsewhere or Escape.
    const viewButton = document.querySelector("[data-explorer-view]");
    const viewPanel = document.getElementById("explorer-view-panel");
    if (viewButton && viewPanel) {
        viewButton.addEventListener("click", (e) => {
            e.stopPropagation();
            viewPanel.hidden = !viewPanel.hidden;
            viewButton.setAttribute("aria-expanded", viewPanel.hidden ? "false" : "true");
            // Fixed to the screen under the button: the header clips anything that hangs below it.
            const r = viewButton.getBoundingClientRect();
            if (window.innerWidth > 760) {
                viewPanel.style.top = Math.round(r.bottom + 6) + "px";
                viewPanel.style.left = Math.round(Math.max(8, Math.min(r.right - viewPanel.offsetWidth, window.innerWidth - viewPanel.offsetWidth - 8))) + "px";
            }
        });
        on(document, "mousedown", (e) => {
            if (viewPanel.hidden || viewPanel.contains(e.target) || viewButton.contains(e.target) || (e.target.closest && e.target.closest(".multiselect-panel"))) return;
            viewPanel.hidden = true;
            viewButton.setAttribute("aria-expanded", "false");
        });
        on(document, "keydown", (e) => { if (e.key === "Escape" && !viewPanel.hidden) { viewPanel.hidden = true; viewButton.focus(); } });
    }
    // One box for the path and the search: double click (or the magnifier; a single tap on a phone) switches it to searching.
    const address = document.querySelector("[data-explorer-address]");
    if (address) {
        const field = address.querySelector("[data-explorer-search]");
        const startSearch = () => {
            address.classList.add("is-searching");
            if (field) { field.focus(); field.select(); }
        };
        const stopSearch = () => { if (field && !field.value.trim()) address.classList.remove("is-searching"); };
        address.addEventListener("dblclick", (e) => { if (!e.target.closest("a")) { e.preventDefault(); startSearch(); } });
        address.addEventListener("click", (e) => {
            if (e.target.closest("[data-explorer-search-open]") || (window.matchMedia("(max-width: 760px)").matches && !e.target.closest("a, input"))) startSearch();
        });
        if (field) {
            field.addEventListener("keydown", (e) => {
                if (e.key === "Escape") {
                    e.preventDefault();
                    if (field.value) { field.value = ""; field.form.requestSubmit ? field.form.requestSubmit() : field.form.submit(); }
                    else { address.classList.remove("is-searching"); }
                }
            });
            field.addEventListener("blur", () => setTimeout(stopSearch, 150));
        }
        on(document, "keydown", (e) => {
            if (e.key === "/" && !e.target.closest("input, textarea, [contenteditable]")) { e.preventDefault(); startSearch(); }
        });
    }
    const back = document.querySelector("[data-explorer-back]");
    const forward = document.querySelector("[data-explorer-forward]");
    if (back) back.addEventListener("click", () => history.back());
    if (forward) forward.addEventListener("click", () => history.forward());

    if (!list || !pane) return;
    const items = () => Array.from(list.querySelectorAll(".explorer-item"));
    const picked = new Set();
    let anchor = null;
    let focused = null;
    const bar = document.getElementById("explorer-selection");
    const barCount = document.getElementById("explorer-selection-count");
    const menu = document.getElementById("explorer-context");
    // The book table selects by its boxes: a plain click on a row only shows it, so editing a cell keeps the selection.
    const boxes = list.classList.contains("explorer-books");
    const bookBar = document.getElementById("book-bar");

    function paintSelection() {
        items().forEach((el) => {
            const on = picked.has(el);
            el.classList.toggle("selected", on);
            el.setAttribute("aria-selected", on ? "true" : "false");
        });
        if (bar) {
            bar.hidden = picked.size < 2;
            if (barCount) barCount.textContent = picked.size + " selected";
        }
        if (bookBar) {
            bookBar.querySelector("#book-bar-count").textContent = picked.size + " selected";
            bookBar.querySelectorAll("[data-book-needs]").forEach((b) => { b.disabled = !picked.size; });
            const all = list.querySelector('[data-explorer-cmd="select-all"]');
            if (all) all.classList.toggle("is-on", picked.size > 0 && picked.size === items().length);
        }
    }

    async function showInfo(item) {
        if (item.dataset.type === "folder") return;
        focused = item;
        const url = "/explorer/info?" + new URLSearchParams({ type: item.dataset.type, uid: item.dataset.uid });
        const response = await fetch(url, { headers: { "X-Requested-With": "fetch" } });
        if (response.ok && focused === item) pane.innerHTML = await response.text();
    }

    function select(item, how) {
        const all = items();
        if (how === "toggle") {
            if (picked.has(item)) picked.delete(item); else picked.add(item);
            anchor = item;
        } else if (how === "range" && anchor) {
            const [a, b] = [all.indexOf(anchor), all.indexOf(item)].sort((x, y) => x - y);
            picked.clear();
            all.slice(a, b + 1).forEach((el) => picked.add(el));
        } else {
            picked.clear();
            picked.add(item);
            anchor = item;
        }
        paintSelection();
        if (picked.has(item)) showInfo(item);
    }

    function view(item) {
        items().forEach((el) => el.classList.toggle("is-current", el === item));
        showInfo(item);
    }

    function open(item) {
        if (item.dataset.type === "folder") { explorerNavigate(item.dataset.open); return; }
        if (item.dataset.read) { window.location.href = item.dataset.read; return; }
        if (item.dataset.viewer === "audio" && window.ccMusic) {
            const rows = Array.from(list.querySelectorAll('.explorer-item[data-viewer="audio"]'));
            window.ccMusic.play(rows.map((el) => ({ src: el.dataset.src, title: el.dataset.title, sub: "", art: "" })), rows.indexOf(item));
            return;
        }
        if (["text", "image", "video", "book"].includes(item.dataset.viewer)) { openModal("/explorer/files/view?path=" + encodeURIComponent(item.dataset.uid)); return; }
        if (item.dataset.type === "file" && item.dataset.open.startsWith("/explorer/files/open")) { window.open(item.dataset.open, "_blank", "noopener"); return; }
        if (item.dataset.type === "file" && /^\/(notebook\/|library\/[^/]+\/read)/.test(item.dataset.open)) { window.location.href = item.dataset.open; return; }
        if (item.dataset.type === "track" && window.ccMusic) {
            const rows = Array.from(list.querySelectorAll('.explorer-item[data-type="track"]'));
            window.ccMusic.play(rows.map((el) => ({ id: el.dataset.uid, title: el.dataset.title, sub: el.dataset.sub || "", art: el.dataset.art || "" })), rows.indexOf(item));
            return;
        }
        const link = document.createElement("a");
        link.href = item.dataset.open;
        if (item.dataset.type !== "note") link.dataset.modal = "";
        link.hidden = true;
        document.body.appendChild(link);
        link.click();
        link.remove();
    }

    pane.addEventListener("click", (event) => {
        const play = event.target.closest("[data-explorer-play]");
        if (!play) return;
        const row = list.querySelector('.explorer-item[data-type="track"][data-uid="' + play.dataset.explorerPlay + '"]');
        if (row) open(row);
    });

    const summaryHtml = pane.innerHTML;
    function restoreSummary() { focused = null; pane.innerHTML = summaryHtml; }
    // A click on empty space in the list clears the selection and shows the folder again.
    list.parentElement.addEventListener("click", (event) => {
        if (event.target.closest(".explorer-item, a, button") || boxes) return;
        picked.clear();
        paintSelection();
        restoreSummary();
    });

    const chosen = () => Array.from(picked).filter((el) => el.dataset.type !== "folder").map((el) => ({ type: el.dataset.type, uid: el.dataset.uid }));

    async function post(url, body) {
        const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" }, body: JSON.stringify(body) });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "That did not work");
        return data;
    }

    function openModal(url) {
        const link = document.createElement("a");
        link.href = url;
        link.dataset.modal = "";
        link.hidden = true;
        document.body.appendChild(link);
        link.click();
        link.remove();
    }

    function toast(message, variant) { if (window.ccToast) window.ccToast({ message, variant }); }

    function confirmDelete(anchorEl) {
        if (!picked.size) return;
        const n = picked.size;
        const run = async () => {
            try {
                const done = await post("/explorer/delete", { items: chosen() });
                if (done.reason) toast(done.reason, "error");
                if (done.deleted || !done.reason) toast(done.deleted + (done.deleted === 1 ? " item deleted" : " items deleted"));
                explorerNavigate(window.location.href, false);
            } catch (err) { toast(err.message, "error"); }
        };
        const pictures = chosen().every((c) => c.type === "picture");
        const message = pictures ? (n === 1 ? "Move this picture to the bin?" : "Move " + n + " pictures to the bin?")
            : n === 1 ? "Delete this item? This cannot be undone." : "Delete " + n + " items? This cannot be undone.";
        if (window.ccConfirmSheet) window.ccConfirmSheet({ anchor: anchorEl, message, onConfirm: run });
    }

    function neighbour(item, key) {
        const all = items();
        const index = all.indexOf(item);
        let step = key === "ArrowDown" || key === "ArrowRight" ? 1 : -1;
        if (list.classList.contains("explorer-grid") && (key === "ArrowDown" || key === "ArrowUp")) {
            step *= getComputedStyle(list).gridTemplateColumns.split(" ").length || 1;
        }
        return all[index + step];
    }

    const phone = window.matchMedia("(max-width: 760px)");
    list.addEventListener("click", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item) return;
        // On a phone a tap opens the item, as file managers there do; a long press still brings up the item menu.
        if (phone.matches && !event.ctrlKey && !event.shiftKey && !picked.size) { open(item); return; }
        if (boxes) {
            if (event.target.closest("[data-explorer-check]")) select(item, event.shiftKey ? "range" : "toggle");
            else if (event.shiftKey) select(item, "range");
            else if (event.ctrlKey || event.metaKey) select(item, "toggle");
            else view(item);
            return;
        }
        select(item, event.shiftKey ? "range" : (event.ctrlKey || event.metaKey) ? "toggle" : "one");
    });
    list.addEventListener("dblclick", (event) => {
        const item = event.target.closest(".explorer-item");
        if (item && !event.target.closest("[data-cell], [data-explorer-check]")) open(item);
    });
    list.addEventListener("keydown", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item || event.target.matches("input")) return;
        if (event.key === "Enter") { event.preventDefault(); open(item); }
        else if (event.key === " ") { event.preventDefault(); select(item, "toggle"); }
        else if (event.key === "Delete") { event.preventDefault(); if (!picked.size) select(item, "one"); confirmDelete(item); }
        else if (event.key === "F2") { event.preventDefault(); select(item, "one"); rename(); }
        else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a") { event.preventDefault(); items().forEach((el) => picked.add(el)); paintSelection(); }
        else if (["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(event.key)) {
            if (!list.classList.contains("explorer-grid") && (event.key === "ArrowLeft" || event.key === "ArrowRight")) return;
            const next = neighbour(item, event.key);
            if (next) { event.preventDefault(); next.focus(); if (boxes && !event.shiftKey) view(next); else select(next, event.shiftKey ? "range" : "one"); }
        }
    });

    // Right-click menu.
    let menuItem = null;
    function closeMenu() { if (menu) menu.classList.remove("is-open"); }
    list.addEventListener("contextmenu", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item || !menu) return;
        event.preventDefault();
        if (!picked.has(item)) select(item, "one");
        menuItem = item;
        const single = picked.size === 1;
        menu.querySelectorAll("[data-explorer-cmd]").forEach((b) => {
            const only = b.dataset.only;
            const cmd = b.dataset.explorerCmd;
            b.hidden = (only && (!only.split(",").includes(item.dataset.type) || !single)) || (!single && (cmd === "open" || cmd === "rename"));
        });
        menu.classList.add("is-open");
        const width = menu.offsetWidth, height = menu.offsetHeight;
        menu.style.left = Math.min(event.clientX, window.innerWidth - width - 8) + "px";
        menu.style.top = Math.min(event.clientY, window.innerHeight - height - 8) + "px";
    });
    // A right click on the folder's empty space offers what can be made there.
    const newMenu = document.getElementById("explorer-new-menu");
    const listArea = root.querySelector(".explorer-list");
    if (newMenu && listArea) on(listArea, "contextmenu", (event) => {
        if (event.target.closest(".explorer-item, a, button, input")) return;
        event.preventDefault();
        closeMenu();
        newMenu.classList.add("is-open");
        const width = newMenu.offsetWidth, height = newMenu.offsetHeight;
        newMenu.style.left = Math.min(event.clientX, window.innerWidth - width - 8) + "px";
        newMenu.style.top = Math.min(event.clientY, window.innerHeight - height - 8) + "px";
    });
    const closeNew = () => { if (newMenu) newMenu.classList.remove("is-open"); };
    on(document, "mousedown", (event) => { if (newMenu && !newMenu.contains(event.target)) closeNew(); });
    on(document, "keydown", (event) => { if (event.key === "Escape") closeNew(); });
    if (newMenu) on(newMenu, "click", () => setTimeout(closeNew, 0));
    on(document, "mousedown", (event) => { if (menu && !menu.contains(event.target)) closeMenu(); });
    on(document, "keydown", (event) => { if (event.key === "Escape") closeMenu(); });

    function rename() {
        const item = menuItem || Array.from(picked)[0];
        if (item && item.dataset.type === "file") { openModal("/explorer/files/rename?path=" + encodeURIComponent(item.dataset.uid)); return; }
        const title = pane.querySelector(".explorer-info-title.vi-editable");
        if (title) title.click();
        else setTimeout(() => { const later = pane.querySelector(".explorer-info-title.vi-editable"); if (later) later.click(); }, 300);
    }

    on(document, "click", async (event) => {
        const button = event.target.closest("[data-explorer-cmd]");
        if (!button) return;
        const cmd = button.dataset.explorerCmd;
        const item = menuItem || Array.from(picked)[0];
        closeMenu();
        if (cmd === "clear") { picked.clear(); paintSelection(); restoreSummary(); }
        else if (cmd === "select-all") {
            const every = items();
            if (picked.size === every.length) picked.clear(); else every.forEach((el) => picked.add(el));
            paintSelection();
        }
        else if (cmd.startsWith("book-")) {
            if (window.ccBooks) window.ccBooks.command(cmd, Array.from(picked).filter((el) => el.dataset.type === "entry").map((el) => el.dataset.uid));
        }
        else if (cmd === "export" || cmd === "export-folder") {
            const from = cmd === "export-folder" ? items() : Array.from(picked);
            const uids = from.filter((el) => el.dataset.type === "note").map((el) => el.dataset.uid);
            if (!uids.length) { toast(cmd === "export-folder" ? "This folder has no notes" : "Select one or more notes to export", "error"); return; }
            if (window.ccExportNotes) window.ccExportNotes(uids, button);
        }
        else if (cmd === "bulk-edit") {
            // One edit window per kind of item: the selection's most common kind decides which.
            const by = (type) => Array.from(picked).filter((el) => el.dataset.type === type).map((el) => el.dataset.uid);
            const windows = [["note", "/notebook/bulk-edit-modal?uids="], ["contact", "/contacts/bulk-edit-modal?uids="], ["vault", "/accounts/bulk?uuids="]];
            const best = windows.map(([type, url]) => [by(type), url]).sort((a, b) => b[0].length - a[0].length)[0];
            if (!best[0].length) { toast("These items are edited one at a time, in their own window", "error"); return; }
            openModal(best[1] + encodeURIComponent(best[0].join(",")));
        }
        else if (cmd === "restore") {
            const body = new FormData();
            body.set("uuids", Array.from(picked).filter((el) => el.dataset.type === "vault").map((el) => el.dataset.uid).join(","));
            const response = await fetch("/accounts/bulk/restore", { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
            if (response.ok) explorerNavigate(window.location.href, false); else toast("Could not restore", "error");
        }
        else if (cmd === "delete") confirmDelete(button);
        else if (!item) return;
        else if (cmd === "open") open(item);
        else if (cmd === "rename") rename();
        else if (cmd === "pdf") window.open("/notebook/" + item.dataset.uid + "/print", "_blank", "noopener");
        else if (cmd === "pin") {
            const body = new FormData();
            body.append("pinned", item.dataset.pinned === "1" ? "0" : "1");
            const response = await fetch("/notebook/" + item.dataset.uid + "/pin", { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
            if (response.ok) { item.dataset.pinned = item.dataset.pinned === "1" ? "0" : "1"; toast(item.dataset.pinned === "1" ? "Pinned" : "Unpinned"); }
            else toast("Could not change the pin", "error");
        }
    });

    // Drag items onto a folder in the tree: a tag folder retags notes, a space folder moves notes and entries into it.
    list.addEventListener("dragstart", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item) return;
        if (!picked.has(item)) select(item, "one");
        picked.forEach((el) => el.classList.add("is-dragging"));
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("application/x-curodav-items", JSON.stringify(chosen()));
    });
    list.addEventListener("dragend", () => items().forEach((el) => el.classList.remove("is-dragging")));
    document.querySelectorAll(".xt-row[data-drop-space], .explorer-folder[data-drop-space]").forEach((row) => {
        row.addEventListener("dragover", (event) => {
            if (!event.dataTransfer.types.includes("application/x-curodav-items")) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = event.ctrlKey || event.metaKey ? "copy" : "move";
            row.classList.add("is-drop");
        });
        row.addEventListener("dragleave", () => row.classList.remove("is-drop"));
        row.addEventListener("drop", async (event) => {
            event.preventDefault();
            row.classList.remove("is-drop");
            let moving = [];
            try { moving = JSON.parse(event.dataTransfer.getData("application/x-curodav-items") || "[]"); } catch (e) { moving = []; }
            moving = moving.filter((m) => m.type !== "file");  // real files move through the files drop below
            if (!moving.length) return;
            try {
                const done = await post("/explorer/move", { items: moving, space: row.dataset.dropSpace, tag: row.dataset.dropTag || "", keep: event.ctrlKey || event.metaKey });
                toast(done.moved + (done.moved === 1 ? " item moved" : " items moved"));
                explorerNavigate(window.location.href, false);
            } catch (err) { toast(err.message, "error"); }
        });
    });
    // Real files: drop files from the desktop onto the list (the folder shown), onto one of its own folders, or onto a space in
    // the tree to upload them; drag your own files onto one of your folders to move them.
    const section = list.closest(".explorer-list");
    const dropzone = document.getElementById("explorer-dropzone");
    const fromDesktop = (event) => Array.from(event.dataTransfer.types || []).includes("Files");
    let lit = null;
    function light(target) {
        if (lit && lit !== target) lit.classList.remove("is-drop");
        lit = target;
        if (target && target !== section) target.classList.add("is-drop");
        if (dropzone) {
            dropzone.hidden = !(target === section);
            const name = dropzone.querySelector("[data-dropzone-target]");
            if (name && section) name.textContent = section.dataset.uploadPath;
        }
    }
    function dropTarget(event) {
        const row = event.target.closest("[data-upload]");
        if (row) return row;
        return section && section.dataset.uploadPath && section.contains(event.target) ? section : null;
    }
    async function upload(files, path) {
        toast("Uploading " + files.length + (files.length === 1 ? " file" : " files") + "…");
        const saved = [];
        for (const file of files) {  // one request each: a long list stays within the server's limits, and what arrived stays
            const form = new FormData();
            form.append("path", path);
            form.append("files", file, file.name);
            const response = await fetch("/explorer/files/upload", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: form });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(file.name + ": " + (data.error || data.detail || "the upload did not work"));
            saved.push(...(data.saved || []));
        }
        return saved;
    }
    root.addEventListener("dragover", (event) => {
        const target = dropTarget(event);
        const ownFiles = event.dataTransfer.types.includes("application/x-curodav-items") && target && target !== section;
        if (!target || !(fromDesktop(event) || ownFiles)) { light(null); return; }
        event.preventDefault();
        event.dataTransfer.dropEffect = fromDesktop(event) ? "copy" : "move";
        light(target);
    });
    root.addEventListener("dragleave", (event) => { if (!event.relatedTarget || !root.contains(event.relatedTarget)) light(null); });
    root.addEventListener("drop", async (event) => {
        const target = dropTarget(event);
        light(null);
        if (!target) return;
        const path = target === section ? section.dataset.uploadPath : target.dataset.upload;
        if (fromDesktop(event)) {
            event.preventDefault();
            const files = Array.from(event.dataTransfer.files || []);
            if (!files.length) return;
            try {
                const saved = await upload(files, path);
                toast(saved.length + (saved.length === 1 ? " file uploaded" : " files uploaded"));
                explorerNavigate(window.location.href, false);
            } catch (err) { toast(err.message, "error"); }
            return;
        }
        let moving = [];
        try { moving = JSON.parse(event.dataTransfer.getData("application/x-curodav-items") || "[]"); } catch (e) { moving = []; }
        const paths = moving.filter((m) => m.type === "file").map((m) => m.uid);
        if (!paths.length || target === section) return;
        event.preventDefault();
        event.stopPropagation();
        try {
            const done = await post("/explorer/files/move", { paths, to: path });
            toast(done.moved + (done.moved === 1 ? " file moved" : " files moved"));
            explorerNavigate(window.location.href, false);
        } catch (err) { toast(err.message, "error"); }
    });

    // A bulk edit saved in its window changes the notes in this list: show them as they are now.
    on(document, "cc-entity-changed", (event) => {
        if (event.detail && ["notebook", "contact"].includes(event.detail.type)) { event.detail.claimed = true; explorerNavigate(window.location.href, false); }
    });

    // The rows as the page shows them after an edit: the pane of the one being viewed is drawn again.
    on(document, "cc-books-changed", (event) => { if (focused && event.detail.uids.includes(focused.dataset.uid) && !event.detail.fromPane) showInfo(focused); });
    paintSelection();

    // A title changed in the pane shows in the list at once.
    on(document, "focusout", (event) => {
        if (!focused || !event.target.matches || !event.target.matches(".explorer-info-title input.vi-input")) return;
        const value = event.target.value.trim();
        if (value && !boxes) focused.querySelector(".explorer-item-title").textContent = value;
    });
}
