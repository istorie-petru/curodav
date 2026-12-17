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
    if (href.searchParams.has("view") || href.searchParams.has("sort")) return null;  // these are always fetched fresh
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

const EXPLORER_LAST = "cc-explorer-last";  // the last folder opened, for the Back of a page outside the explorer
const explorerFolderKey = (u) => ["folder", "space", "tag", "kind"].map((k) => u.searchParams.get(k) || "").join("\u0001");
const explorerSameFolder = (target) => explorerFolderKey(target) === explorerFolderKey(new URL(window.location.href));
function explorerRemember() {
    const here = new URL(window.location.href);
    here.searchParams.delete("q");
    try { sessionStorage.setItem(EXPLORER_LAST, here.pathname + here.search); } catch (e) { /* private mode */ }
}

function explorerNavigate(url, push = true, walking = false) {
    const target = new URL(url, window.location.href);
    if (target.origin !== window.location.origin || target.pathname !== "/explorer" || !document.getElementById("explorer")) { window.location.href = url; return; }
    const main = document.querySelector("main");
    // A reload in place after a change, Back and Forward, and a change of view or sort (which the folder remembers) never use a
    // page fetched ahead, and drop the others.
    const fresh = !push || target.searchParams.has("view") || target.searchParams.has("sort");
    if (fresh) explorerAhead.clear();
    const changed = fresh && !walking;  // a reload in place after a change: the tree fetches its open branches again
    const loading = setTimeout(() => main.classList.add("is-loading"), 120);
    const menuOpen = document.getElementById("explorer-view-panel")?.hidden === false;
    // The clicked folder shows as current in the tree at once.
    const folderOf = (u) => { const f = u.searchParams.get("folder") || ""; return f.startsWith("files:") ? f.slice(6) : f === "files" ? "" : null; };
    if (window.CCTree && folderOf(target) !== null) window.CCTree.current(folderOf(target));
    explorerFetch(target.href, fresh).then((html) => {
        clearTimeout(loading);
        const doc = new DOMParser().parseFromString(html.replace(/<style[^>]*>[\s\S]*?<\/style>/gi, ""), "text/html");  // the fetched page's own nonce does not hold here
        const next = doc.querySelector("main");
        if (!next) throw new Error("swap");
        // An application's view has its own sidebar entry: moving between it and the files loads the page whole.
        // Folders of the file tree swap among themselves even when another entry is lit (Collections/Notes lights Notebook).
        const tabOf = (d) => d.querySelector(".tabbar .tab-btn.active")?.dataset.tab || "";
        const treeIn = (d) => !!d.querySelector(".sidebar-explorer-tree");
        if (tabOf(doc) !== tabOf(document) && !(treeIn(doc) && treeIn(document))) throw new Error("swap");
        // The folder tree sits in main's right column: the one on the page is kept (its open branches, what it fetched, where it
        // is scrolled) and put in place of the new page's copy, which is only data for a first draw.
        const keptTree = main.querySelector(".explorer-side-tree");
        const treeScroll = keptTree ? keptTree.scrollTop : 0;
        if (keptTree) keptTree.remove();
        main.className = next.className;
        main.innerHTML = next.innerHTML;
        const slot = main.querySelector(".explorer-side-tree");
        if (slot && keptTree && keptTree.querySelector("[data-tree-mounted]")) { slot.replaceWith(keptTree); keptTree.scrollTop = treeScroll; }
        else if (slot && window.CCTree) window.CCTree.mount(slot.querySelector("[data-tree]"));
        document.querySelectorAll(".tabbar .tab-btn[data-tab]").forEach((a) => a.classList.toggle("active", !!doc.querySelector('.tabbar .tab-btn.active[data-tab="' + a.dataset.tab + '"]')));
        document.title = doc.title;
        // Back goes to the folder opened before: a change of view, sort, filter or search in the same folder takes its place.
        if (push) history[explorerSameFolder(target) ? "replaceState" : "pushState"]({ explorer: true }, "", target.href);
        // The tree is in the sidebar, outside what was swapped: it keeps its open branches and lights the new folder.
        const freshTree = doc.querySelector("[data-tree]");
        if (window.CCTree && freshTree) {
            window.CCTree.current(freshTree.dataset.current || "");
            if (changed) window.CCTree.refresh();
        }
        explorerBoot();
        if (window.ccPageHeader) window.ccPageHeader.init();
        if (window.CCActionMenu) window.CCActionMenu.init();
        // A filter ticked in the view menu leaves the menu open for the next one.
        if (menuOpen) document.querySelector("[data-explorer-view]")?.click();
        document.dispatchEvent(new CustomEvent("cc-explorer-swapped"));
    }).catch(() => { window.location.href = target.href; });
}

// A file opened in a viewer window over its folder has its own address (/explorer/open/<path>); closing the window goes back.
let explorerViewerBack = false;
const explorerViewUrl = (path) => "/explorer/files/view?path=" + encodeURIComponent(path);
window.addEventListener("popstate", (event) => {
    if (!document.getElementById("explorer")) return;
    if (explorerViewerBack) { explorerViewerBack = false; return; }
    if (document.getElementById("modal-overlay")?.classList.contains("is-open")) { if (window.CCModal) window.CCModal.close(); return; }
    if (event.state && event.state.viewer && window.CCModal) { window.CCModal.open(explorerViewUrl(event.state.viewer)); return; }
    explorerNavigate(window.location.href, false, true);
});
document.addEventListener("cc-modal-closed", () => {
    const state = history.state;
    if (!state || !state.viewer || !document.getElementById("explorer")) return;
    if (state.pushed) { explorerViewerBack = true; history.back(); }
    else history.replaceState({ explorer: true }, "", state.folder);
});
const explorerFrameUrl = (path) => "/explorer/open/" + path.split("/").map(encodeURIComponent).join("/");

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
    const params = new URLSearchParams();
    for (const [k, v] of new FormData(form)) if (!(k === "q" && !String(v).trim())) params.append(k, v);  // an empty search is no search
    explorerNavigate("/explorer?" + params.toString());
});

document.addEventListener("DOMContentLoaded", () => explorerBoot());

const EXPLORER_KEEP = "cc-explorer-kept";
window.addEventListener("pagehide", () => {
    if (!document.getElementById("explorer") || !window.ccExplorerKept) return;
    try { sessionStorage.setItem(EXPLORER_KEEP, JSON.stringify(window.ccExplorerKept())); } catch (e) { /* private mode */ }
});

// A file opened in the frame (a note, the reader): Back and Forward; the rest is the page's own. The main sidebar stays as the person
// left it: the folder tree is the explorer's own right column, never the sidebar (István 2026-12-12).
function explorerFrameBoot(on) {
    // Back returns to the folder this was opened from; opened another way (a link, a new tab), to the last folder opened, else its own.
    const bar = document.querySelector("[data-explorer-frame]");
    document.querySelector("[data-explorer-back]")?.addEventListener("click", () => {
        let from = null;
        try { from = document.referrer ? new URL(document.referrer) : null; } catch (e) { from = null; }
        if (from && from.origin === window.location.origin && from.pathname === "/explorer" && history.length > 1) { history.back(); return; }
        let last = "";
        try { last = sessionStorage.getItem(EXPLORER_LAST) || ""; } catch (e) { last = ""; }
        window.location.href = last || bar?.dataset.folderHref || "/explorer";
    });
    document.querySelector("[data-explorer-forward]")?.addEventListener("click", () => history.forward());
}

function explorerBoot() {
    if (explorerRun) explorerRun.abort();
    explorerRun = new AbortController();
    const signal = explorerRun.signal;
    const on = (target, type, fn, options) => target.addEventListener(type, fn, { ...(options || {}), signal });
    const root = document.getElementById("explorer");
    if (!root) { if (document.querySelector("[data-explorer-frame]")) explorerFrameBoot(on); return; }
    explorerRemember();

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
    // The Library's extra columns, chosen in the View menu and kept per browser.
    const COLS_KEY = "cc-explorer-book-cols";
    const applyCols = (cols) => {
        if (list && list.classList.contains("explorer-books")) list.dataset.cols = cols.join(" ");
        document.querySelectorAll("button[data-explorer-col]").forEach((b) => {
            const on = cols.includes(b.dataset.explorerCol);
            b.classList.toggle("active", on);
            b.setAttribute("aria-pressed", on ? "true" : "false");
        });
    };
    let cols = [];
    try { cols = (localStorage.getItem(COLS_KEY) || "").split(" ").filter(Boolean); } catch (e) { /* none */ }
    applyCols(cols);
    document.querySelectorAll("button[data-explorer-col]").forEach((b) => on(b, "click", () => {
        cols = cols.includes(b.dataset.explorerCol) ? cols.filter((c) => c !== b.dataset.explorerCol) : cols.concat(b.dataset.explorerCol);
        applyCols(cols);
        try { localStorage.setItem(COLS_KEY, cols.join(" ")); } catch (e) { /* this page only */ }
    }));
    const host = root.querySelector(".explorer-list");
    if (!list && host) { list = host.appendChild(document.createElement("div")); list.hidden = true; }  // an empty folder still takes drops
    // The header buttons hide the folder tree and the information pane; the choice is kept for the next visit.
    const html = document.documentElement;
    // The folder tree is in the right column (István 2026-12-12), so the main sidebar keeps the width its own toggle chose.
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
        let viewRelease = null;
        const closeView = () => {
            if (viewRelease) { const r = viewRelease; viewRelease = null; r(); }
            viewPanel.hidden = true;
            viewButton.setAttribute("aria-expanded", "false");
        };
        viewButton.addEventListener("click", (e) => {
            e.stopPropagation();
            if (!viewPanel.hidden) { closeView(); return; }
            viewPanel.hidden = false;
            viewButton.setAttribute("aria-expanded", "true");
            // Fixed to the screen under the button (the header clips anything that hangs below it), or above it when there is
            // more room (rule F15). On a phone the stylesheet lays it out.
            if (window.innerWidth > 760) window.CCUI.place(viewPanel, { anchor: viewButton, align: "end", gap: 6 });
            else window.CCUI.unplace(viewPanel);
            viewRelease = window.CCUI.floating.open(closeView, { panel: viewPanel, anchor: viewButton });
        });
        on(document, "mousedown", (e) => {
            if (viewPanel.hidden || viewPanel.contains(e.target) || viewButton.contains(e.target) || (e.target.closest && e.target.closest(".multiselect-panel"))) return;
            closeView();
        });
        on(document, "keydown", (e) => { if (e.key === "Escape" && !viewPanel.hidden) { closeView(); viewButton.focus(); } });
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
                    if (field.value || new URL(window.location.href).searchParams.has("q")) {
                        field.value = "";  // the folder without the search, not a search for nothing (?q=)
                        const url = new URL(window.location.href);
                        url.searchParams.delete("q");
                        explorerNavigate(url.pathname + url.search, true);
                    }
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
    // Only the boxes (and Ctrl or Shift) select; a plain click just shows the item. What an action works on is the
    // selection, or the item shown when nothing is selected.
    const books = list.classList.contains("explorer-books");
    let current = null;
    const targets = () => (picked.size ? Array.from(picked) : current && current.isConnected ? [current] : []);

    function paintSelection() {
        items().forEach((el) => {
            const on = picked.has(el);
            el.classList.toggle("selected", on);
            el.setAttribute("aria-selected", on ? "true" : "false");
        });
        // Ticking a box, or choosing several, brings up the bar; a plain click on one item does not.
        if (bar) {
            bar.hidden = !picked.size;
            if (barCount) barCount.textContent = picked.size + " selected";
            const every = Array.from(picked), all = (type) => every.some((el) => el.dataset.type === type), some = paths().length > 0, binned = all("binned");
            const shows = { "select-all": true, cut: some, copy: some, "download-all": every.some((el) => el.dataset.type === "file" || el.dataset.type === "picture"),
                export: all("note"), "bulk-edit": all("note") || all("contact") || all("vault"), restore: all("vault") && bar.dataset.vaultTrash === "1",
                "bin-restore": binned, delete: !binned && chosen().length > 0, "bin-purge": binned, clear: true };
            ["book-find", "book-set", "book-tidy", "book-swap", "book-undo"].forEach((cmd) => { shows[cmd] = all("entry"); });
            bar.querySelectorAll("[data-explorer-cmd]").forEach((b) => { b.hidden = !shows[b.dataset.explorerCmd]; });
            root.classList.toggle("is-choosing", !bar.hidden);
        }
        const head = list.querySelector('.explorer-thead [data-explorer-cmd="select-all"]');
        if (head) head.classList.toggle("is-on", picked.size > 0 && picked.size === items().length);
    }

    // A folder of the file tree has a pane of its own; the other folders (views) show the folder's summary. The pane of the
    // item already shown is not fetched again (a double click), and moving with the arrow keys fetches once the keys rest.
    let infoTimer = 0;
    async function showInfo(item, later) {
        clearTimeout(infoTimer);
        if (item.dataset.type === "folder" && !item.dataset.path) { restoreSummary(); return; }
        if (focused === item) return;
        focused = item;
        if (later) { infoTimer = setTimeout(() => { focused = null; showInfo(item); }, 150); return; }
        const folder = item.dataset.type === "folder";
        const url = "/explorer/info?" + new URLSearchParams({ type: folder ? "file" : item.dataset.type, uid: folder ? item.dataset.path : item.dataset.uid });
        const response = await fetch(url, { headers: { "X-Requested-With": "fetch" } });
        if (response.ok && focused === item) pane.innerHTML = await response.text();
    }

    function select(item, how) {
        const all = items();
        if (how === "range" && (anchor || current)) {
            const [a, b] = [all.indexOf(anchor || current), all.indexOf(item)].sort((x, y) => x - y);
            all.slice(Math.max(a, 0), b + 1).forEach((el) => picked.add(el));
        } else {
            if (picked.has(item)) picked.delete(item); else picked.add(item);
            anchor = item;
        }
        paintSelection();
        view(item);
    }

    function view(item, later) {
        current = item;
        items().forEach((el) => el.classList.toggle("is-current", el === item));
        showInfo(item, later);
    }

    // A file opens inside the explorer: a note in its editor and a book in the reader (pages of their own in the frame),
    // pictures, video and text in their viewer over the folder; anything else is downloaded, never opened in a new tab.
    function openViewer(path, push) {
        openModal(explorerViewUrl(path));
        history[push ? "pushState" : "replaceState"]({ explorer: true, viewer: path, pushed: push, folder: push ? window.location.href : root.dataset.folderHref },
            "", explorerFrameUrl(path));
    }
    function download(url) {
        const link = document.createElement("a");
        link.href = url + (url.includes("?") ? "&" : "?") + "download=1";
        link.download = "";
        link.hidden = true;
        document.body.appendChild(link);
        link.click();
        link.remove();
    }
    function open(item) {
        if (item.dataset.type === "binned") return;  // restore it first
        if (item.dataset.type === "folder") { explorerNavigate(item.dataset.open); return; }
        const viewer = item.dataset.viewer || "";
        if (viewer === "audio" && window.ccMusic) {
            const rows = Array.from(list.querySelectorAll('.explorer-item[data-viewer="audio"]'));
            window.ccMusic.play(rows.map((el) => ({ src: el.dataset.src, title: el.dataset.title, sub: "", art: "" })), rows.indexOf(item));
            return;
        }
        if (item.dataset.type === "file") {
            if (["text", "image", "video"].includes(viewer)) { openViewer(item.dataset.uid, true); return; }
            if (viewer === "book" || /^\/(notebook\/|library\/[^/]+\/read)/.test(item.dataset.open)) { window.location.href = explorerFrameUrl(item.dataset.uid); return; }
            if (item.dataset.open.startsWith("/explorer/files/open")) { download(item.dataset.open); return; }
        }
        if (item.dataset.type === "note") { window.location.href = "/explorer/note/" + encodeURIComponent(item.dataset.uid); return; }
        if (item.dataset.read) { window.location.href = item.dataset.read.replace(/^\/library\/([^/?]+)\/read.*$/, "/explorer/book/$1"); return; }
        if (item.dataset.type === "track" && window.ccMusic) {
            const rows = Array.from(list.querySelectorAll('.explorer-item[data-type="track"]'));
            window.ccMusic.play(rows.map((el) => ({ id: el.dataset.uid, title: el.dataset.title, sub: el.dataset.sub || "", art: el.dataset.art || "" })), rows.indexOf(item));
            return;
        }
        const link = document.createElement("a");
        link.href = item.dataset.open;
        link.dataset.modal = "";
        link.hidden = true;
        document.body.appendChild(link);
        link.click();
        link.remove();
    }
    if (root.dataset.opened) {
        const item = items().find((el) => el.dataset.uid === root.dataset.opened);
        if (item) { view(item); item.scrollIntoView({ block: "nearest" }); }
        if (item && ["text", "image", "video"].includes(item.dataset.viewer)) openViewer(root.dataset.opened, false);
        else if (item) open(item);
    }

    on(document, "click", (event) => {
        const play = event.target.closest("[data-explorer-play]");
        if (!play) return;
        const row = list.querySelector('.explorer-item[data-type="track"][data-uid="' + play.dataset.explorerPlay + '"]');
        if (row) open(row);
    });

    const summaryHtml = pane.innerHTML;
    function restoreSummary() { focused = null; pane.innerHTML = summaryHtml; }
    // A click on empty space in the list clears the selection and shows the folder again.
    list.parentElement.addEventListener("click", (event) => {
        if (event.target.closest(".explorer-item, a, button") || books) return;
        picked.clear();
        current = null;
        items().forEach((el) => el.classList.remove("is-current"));
        paintSelection();
        restoreSummary();
    });

    // A folder of the file tree counts as what it is on disk; the other folders are views and cannot be moved or deleted.
    const chosen = () => targets().map((el) => (el.dataset.type !== "folder" ? { type: el.dataset.type, uid: el.dataset.uid }
        : el.dataset.path ? { type: "file", uid: el.dataset.path } : null)).filter(Boolean);

    // Cut, copy and paste of files and folders, remembered across folders for this tab.
    const CLIP = "cc-explorer-clip";
    const here = root.querySelector(".explorer-list")?.dataset.uploadPath || "";
    const clipboard = () => { try { return JSON.parse(sessionStorage.getItem(CLIP) || "null"); } catch (e) { return null; } };
    const pathOf = (el) => (el.dataset.type === "file" ? el.dataset.uid : el.dataset.type === "folder" ? el.dataset.path || "" : "");
    const paths = () => targets().map(pathOf).filter(Boolean);
    function paintClipboard() {
        const clip = clipboard();
        items().forEach((el) => el.classList.toggle("is-cut", !!clip && clip.op === "cut" && clip.paths.includes(pathOf(el))));
    }
    function take(op) {
        const taken = paths();
        if (!taken.length) { toast(op === "cut" ? t("Only files and folders can be cut") : t("Only files and folders can be copied"), "error"); return; }
        try { sessionStorage.setItem(CLIP, JSON.stringify({ op, paths: taken })); } catch (e) { return; }
        paintClipboard();
        toast(taken.length + (taken.length === 1 ? " item " : " items ") + (op === "cut" ? "cut" : "copied"));
    }
    async function paste(to) {
        const clip = clipboard();
        if (!clip || !to) { toast(clip ? "Nothing can be pasted here" : "Nothing to paste", "error"); return; }
        try {
            await post(clip.op === "cut" ? "/explorer/files/move" : "/explorer/files/copy", { paths: clip.paths, to });
            if (clip.op === "cut") sessionStorage.removeItem(CLIP);
        } catch (err) { toast(err.message, "error"); }
        explorerNavigate(window.location.href, false);
    }
    async function binChange(action) {
        const ids = targets().filter((el) => el.dataset.type === "binned").map((el) => el.dataset.uid);
        try { for (const id of ids) await post("/explorer/files/bin/" + encodeURIComponent(id) + "/" + action, {}); }
        catch (err) { toast(err.message, "error"); }
        explorerNavigate(window.location.href, false);
    }
    function purge(anchorEl) {
        const n = targets().length;
        if (n && window.ccConfirmSheet) window.ccConfirmSheet({ anchor: anchorEl, message: "Delete " + (n === 1 ? "this item" : n + " items") + " permanently? This cannot be undone.", onConfirm: () => binChange("purge") });
    }
    function properties(item) {
        document.documentElement.removeAttribute("data-explorer-info-hidden");
        document.documentElement.removeAttribute("data-rsb-hidden");
        if (item) { focused = null; showInfo(item); } else restoreSummary();
    }
    on(document, "keydown", (event) => {
        if (!(event.ctrlKey || event.metaKey) || event.altKey || event.target.closest("input, textarea, select, [contenteditable]")) return;
        if (document.querySelector("#modal-overlay.is-open") || String(window.getSelection())) return;
        const key = event.key.toLowerCase();
        if ((key === "x" || key === "c") && targets().length) { event.preventDefault(); take(key === "x" ? "cut" : "copy"); }
        else if (key === "v" && here) { event.preventDefault(); paste(here); }
    });
    paintClipboard();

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
        const n = targets().length;
        if (!n) return;
        if (targets().every((el) => el.dataset.type === "binned")) { purge(anchorEl); return; }
        const pictures = chosen().every((c) => c.type === "picture");
        const files = chosen().length && chosen().every((c) => c.type === "file");
        const binning = files || pictures;  // these go to the bin and can come back: say so, not "delete"
        const run = async () => {
            try {
                const done = await post("/explorer/delete", { items: chosen() });
                if (done.reason) toast(done.reason, "error");
                if (done.deleted || !done.reason) toast(done.deleted + (done.deleted === 1 ? " item " : " items ") + (binning ? "moved to the bin" : "deleted"));
                explorerNavigate(window.location.href, false);
            } catch (err) { toast(err.message, "error"); }
        };
        const message = files ? (n === 1 ? "Move this to the bin?" : "Move " + n + " items to the bin?")
            : pictures ? (n === 1 ? "Move this picture to the bin?" : "Move " + n + " pictures to the bin?")
            : n === 1 ? "Delete this item? This cannot be undone." : "Delete " + n + " items? This cannot be undone.";
        if (window.ccConfirmSheet) window.ccConfirmSheet({ anchor: anchorEl, message, confirmLabel: binning ? "Move to bin" : "Delete", onConfirm: run });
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

    // One click (or tap) opens the item, like a link anywhere else in the app (István 2026-12-16: a single click "had no
    // function" and only the ⋯ menu worked; it filled the details pane, which sits under the tree or is hidden). The box,
    // Shift and Ctrl select; while something is picked, a click adds to the selection; the details stay in ⋯ > Properties.
    list.addEventListener("click", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item) return;
        const own = event.target.closest("a[href], button, input, [data-explorer-play]");
        if (own && item.contains(own)) return;  // a control inside the row does its own thing
        if (event.target.closest("[data-explorer-check]")) select(item, event.shiftKey ? "range" : "toggle");
        else if (event.shiftKey) select(item, "range");
        else if (event.ctrlKey || event.metaKey || picked.size) select(item, "toggle");
        else { view(item); open(item); }
    });
    // What was open, picked and scrolled here is kept when the page is left, so the way back (a note's Back) finds it as it was.
    const keyOf = (el) => el.dataset.path || el.dataset.uid || el.dataset.open || "";
    window.ccExplorerKept = () => ({ url: window.location.href, picked: Array.from(picked).map(keyOf), current: current ? keyOf(current) : "",
                                     scroll: list.scrollTop, title: document.title.split(" - ")[0] });
    let kept = null;
    try { kept = JSON.parse(sessionStorage.getItem(EXPLORER_KEEP) || "null"); } catch (e) { kept = null; }
    if (kept && kept.url === window.location.href) {
        sessionStorage.removeItem(EXPLORER_KEEP);
        const byKey = new Map(items().map((el) => [keyOf(el), el]));
        kept.picked.forEach((k) => { if (byKey.has(k)) picked.add(byKey.get(k)); });
        if (picked.size) paintSelection();
        if (byKey.has(kept.current)) view(byKey.get(kept.current));
        requestAnimationFrame(() => { list.scrollTop = kept.scroll || 0; });
    }
    list.addEventListener("keydown", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item || event.target.matches("input")) return;
        if (event.key === "Enter") { event.preventDefault(); open(item); }
        else if (event.key === " ") { event.preventDefault(); select(item, "toggle"); }
        else if (event.key === "Delete") { event.preventDefault(); if (!picked.size) view(item); confirmDelete(item); }
        else if (event.key === "F2") { event.preventDefault(); menuItem = item; view(item); rename(); }
        else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a") { event.preventDefault(); items().forEach((el) => picked.add(el)); paintSelection(); }
        else if (["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(event.key)) {
            if (!list.classList.contains("explorer-grid") && (event.key === "ArrowLeft" || event.key === "ArrowRight")) return;
            const next = neighbour(item, event.key);
            if (next) { event.preventDefault(); next.focus(); if (event.shiftKey) select(next, "range"); else view(next, true); }
        }
    });

    function download(el) {
        const href = el.dataset.type === "file" && el.dataset.src ? el.dataset.src + "&download=1"
            : el.dataset.type === "picture" ? "/explorer/pictures/" + encodeURIComponent(el.dataset.uid) + "/image" : "";
        if (!href) return;
        const a = document.createElement("a");
        a.href = href;
        a.download = el.dataset.type === "picture" ? el.dataset.title : "";
        document.body.appendChild(a);
        a.click();
        a.remove();
    }
    // Right-click menu.
    let menuItem = null;
    // At the pointer, flipped up or left to stay on screen; submenus open to the side that has room (ui/menu.js, rule F15).
    const releases = new Map();
    function hideMenu(el) {
        if (!el) return;
        el.classList.remove("is-open");
        const release = releases.get(el);
        if (release) { releases.delete(el); release(); }
    }
    function placeMenu(el, event) {
        el.classList.add("is-open");
        window.CCUI.place(el, { point: { x: event.clientX, y: event.clientY } });
        if (!releases.has(el)) releases.set(el, window.CCUI.floating.open(() => hideMenu(el), { panel: el }));
    }
    function closeMenu() { hideMenu(menu); }
    // A folder in the list offers to make what it holds, as a right click inside it does; the entries come with the row.
    function fillNew(item, wanted) {
        const section = menu.querySelector("[data-explorer-new]"), box = section && section.querySelector("[data-explorer-new-items]");
        if (!section || !box) return;
        let offers = [];
        try { offers = wanted && item.dataset.new ? JSON.parse(item.dataset.new) : []; } catch (e) { offers = []; }
        box.replaceChildren(...offers.map((offer) => {
            const link = document.createElement("a");
            link.className = "action-menu-item";
            link.setAttribute("role", "menuitem");
            link.href = offer.href;
            link.dataset.modal = "";
            link.addEventListener("click", closeMenu);
            const mark = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS("http://www.w3.org/2000/svg", "use");
            mark.setAttribute("class", "icon icon-sm");
            mark.setAttribute("aria-hidden", "true");
            use.setAttribute("href", "#icon-" + offer.icon);
            mark.append(use);
            const label = document.createElement("span");
            label.textContent = offer.label;
            link.append(mark, " ", label);
            return link;
        }));
        section.hidden = !offers.length;
    }
    list.addEventListener("contextmenu", (event) => {
        const item = event.target.closest(".explorer-item");
        if (!item || !menu) return;
        event.preventDefault();
        if (!picked.has(item)) { picked.clear(); paintSelection(); view(item); }
        menuItem = item;
        const single = targets().length === 1;
        // Only what applies to this kind of item is shown, and a group with nothing in it goes.
        const type = item.dataset.type, path = pathOf(item), binned = type === "binned", clip = clipboard();
        const shows = {
            open: single && !binned && type !== "track", read: single && !!item.dataset.read, play: single && type === "track", "find-online": single && type === "entry",
            "open-tab": single && !binned && !!item.dataset.open, download: single && ((type === "file" && !!item.dataset.src) || type === "picture"),
            cut: !!path, copy: !!path, "paste-into": single && type === "folder" && !!item.dataset.upload && !!path && !!clip,
            pin: single && type === "note", export: type === "note", "bin-restore": binned,
            rename: single && !binned && (["note", "entry"].includes(type) || !!path), delete: !binned && (type !== "folder" || !!path),
            "bin-purge": binned, properties: single,
        };
        // A book, song or photo in α goes to its app from here (explorer_files.send_to_app).
        const sends = single && item.dataset.send ? item.dataset.send.split(",") : [];
        ["Plack", "Sound", "Photos"].forEach((app) => { shows["send-" + app] = sends.includes(app); });
        menu.querySelectorAll("[data-explorer-cmd]").forEach((b) => { b.hidden = !shows[b.dataset.explorerCmd]; });
        fillNew(item, single && type === "folder");
        menu.querySelectorAll(".action-menu-section:not([data-explorer-new])").forEach((s) => { s.hidden = !Array.from(s.children).some((c) => !c.hidden); });
        const gone = menu.querySelector('[data-explorer-cmd="delete"] span');
        if (gone) gone.textContent = path ? t("Move to bin") : t("Delete");
        placeMenu(menu, event);
    });
    // A right click anywhere else on the page offers what can be made in the folder, and what can be done with it.
    // Text fields, links, chosen text and Shift keep the browser's own menu.
    const newMenu = document.getElementById("explorer-new-menu");
    if (newMenu) on(document, "contextmenu", (event) => {
        const target = event.target;
        if (event.defaultPrevented || event.shiftKey || String(window.getSelection())) return;
        if (target !== document.body && target !== document.documentElement && !target.closest("main")) return;
        if (target.closest(".explorer-item, .action-menu-panel, a, button, input, textarea, select, video, [contenteditable]")) return;
        event.preventDefault();
        closeMenu();
        const pasting = newMenu.querySelector('[data-explorer-cmd="paste"]');
        if (pasting) pasting.disabled = !clipboard();
        placeMenu(newMenu, event);
    });
    const closeNew = () => hideMenu(newMenu);
    on(document, "mousedown", (event) => { if (newMenu && !newMenu.contains(event.target)) closeNew(); });
    on(document, "keydown", (event) => { if (event.key === "Escape") closeNew(); });
    if (newMenu) on(newMenu, "click", (event) => { if (!event.target.closest(".ctx-sub > button")) setTimeout(closeNew, 0); });
    on(document, "mousedown", (event) => { if (menu && !menu.contains(event.target)) closeMenu(); });
    on(document, "keydown", (event) => { if (event.key === "Escape") closeMenu(); });

    function rename() {
        const item = menuItem || targets()[0];
        if (item && pathOf(item)) { openModal("/explorer/files/rename?path=" + encodeURIComponent(pathOf(item))); return; }
        const title = pane.querySelector(".explorer-info-title.vi-editable");
        if (title) title.click();
        else setTimeout(() => { const later = pane.querySelector(".explorer-info-title.vi-editable"); if (later) later.click(); }, 300);
    }

    on(document, "click", async (event) => {
        const button = event.target.closest("[data-explorer-cmd]");
        if (!button) return;
        const cmd = button.dataset.explorerCmd;
        const item = menuItem || targets()[0];
        closeMenu();
        if (cmd === "refresh") explorerNavigate(window.location.href, false);
        else if (cmd === "clear") { picked.clear(); paintSelection(); restoreSummary(); }
        else if (cmd === "select-all") {
            const every = items();
            if (picked.size === every.length) picked.clear(); else every.forEach((el) => picked.add(el));
            paintSelection();
        }
        else if (cmd.startsWith("book-")) {
            if (window.ccBooks) window.ccBooks.command(cmd, targets().filter((el) => el.dataset.type === "entry").map((el) => el.dataset.uid));
        }
        else if (cmd === "export" || cmd === "export-folder") {
            const from = cmd === "export-folder" ? items() : targets();
            const uids = from.filter((el) => el.dataset.type === "note").map((el) => el.dataset.uid);
            if (!uids.length) { toast(cmd === "export-folder" ? "This folder has no notes" : "Select one or more notes to export", "error"); return; }
            if (window.ccExportNotes) window.ccExportNotes(uids, button);
        }
        else if (cmd === "bulk-edit") {
            // One edit window per kind of item: the selection's most common kind decides which.
            const by = (type) => targets().filter((el) => el.dataset.type === type).map((el) => el.dataset.uid);
            const windows = [["note", "/notebook/bulk-edit-modal?uids="], ["contact", "/contacts/bulk-edit-modal?uids="], ["vault", "/accounts/bulk?uuids="]];
            const best = windows.map(([type, url]) => [by(type), url]).sort((a, b) => b[0].length - a[0].length)[0];
            if (!best[0].length) { toast("These items are edited one at a time, in their own window", "error"); return; }
            openModal(best[1] + encodeURIComponent(best[0].join(",")));
        }
        else if (cmd === "restore") {
            const body = new FormData();
            body.set("uuids", targets().filter((el) => el.dataset.type === "vault").map((el) => el.dataset.uid).join(","));
            const response = await fetch("/accounts/bulk/restore", { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
            if (response.ok) explorerNavigate(window.location.href, false); else toast("Could not restore", "error");
        }
        else if (cmd === "delete") confirmDelete(button);
        else if (cmd === "paste") paste(here);
        else if (cmd === "download-all") targets().forEach((el, n) => setTimeout(() => download(el), n * 250));
        else if (cmd === "cut" || cmd === "copy") take(cmd);
        else if (cmd === "bin-restore") binChange("restore");
        else if (cmd === "bin-purge") purge(button);
        else if (cmd === "folder-properties") { picked.clear(); paintSelection(); properties(null); }
        else if (!item) return;
        else if (cmd === "paste-into") paste(item.dataset.path);
        else if (cmd === "properties") properties(item);
        else if (cmd === "open-tab") window.open(item.dataset.open, "_blank", "noopener");
        else if (cmd === "download") download(item);
        else if (cmd === "read") window.location.href = item.dataset.read;
        else if (cmd === "play") open(item);
        else if (cmd.startsWith("send-") && item) {
            try {
                const done = await post("/explorer/files/send", { path: pathOf(item), app: cmd.slice(5) });
                toast(done.message || "Added");
                explorerNavigate(window.location.href, false);
            } catch (err) { toast(err.message, "error"); }
        }
        else if (cmd === "find-online") openModal("/explorer/books/find?uids=" + encodeURIComponent(item.dataset.uid));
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
        if (!picked.has(item)) { picked.clear(); paintSelection(); view(item); }
        targets().forEach((el) => el.classList.add("is-dragging"));
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("application/x-curodav-items", JSON.stringify(chosen()));
    });
    list.addEventListener("dragend", () => items().forEach((el) => el.classList.remove("is-dragging")));
    // Delegated from the document: the tree sits in the sidebar, outside the explorer, and its branches load later.
    const inExplorer = (el) => !!el && (root.contains(el) || !!el.closest(".sidebar-explorer-tree"));
    let spaceLit = null;
    const lightSpace = (row) => {
        if (spaceLit && spaceLit !== row) spaceLit.classList.remove("is-drop");
        spaceLit = row;
        if (row) row.classList.add("is-drop");
    };
    const spaceRow = (event) => {
        const row = event.target.closest ? event.target.closest(".xt-row[data-drop-space], .explorer-folder[data-drop-space]") : null;
        return row && inExplorer(row) ? row : null;
    };
    on(document, "dragover", (event) => {
        const row = spaceRow(event);
        if (!row || !event.dataTransfer.types.includes("application/x-curodav-items")) { lightSpace(null); return; }
        event.preventDefault();
        event.dataTransfer.dropEffect = event.ctrlKey || event.metaKey ? "copy" : "move";
        lightSpace(row);
    });
    on(document, "dragleave", (event) => { if (!event.relatedTarget) lightSpace(null); });
    on(document, "dragend", () => lightSpace(null));
    on(document, "drop", async (event) => {
        const row = spaceRow(event);
        lightSpace(null);
        if (!row) return;
        let moving = [];
        try { moving = JSON.parse(event.dataTransfer.getData("application/x-curodav-items") || "[]"); } catch (e) { moving = []; }
        moving = moving.filter((m) => m.type !== "file");  // real files move through the files drop below
        if (!moving.length) return;
        event.preventDefault();
        try {
            const done = await post("/explorer/move", { items: moving, space: row.dataset.dropSpace, tag: row.dataset.dropTag || "", keep: event.ctrlKey || event.metaKey });
            toast(done.moved + (done.moved === 1 ? " item moved" : " items moved"));
            explorerNavigate(window.location.href, false);
        } catch (err) { toast(err.message, "error"); }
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
        const row = event.target.closest ? event.target.closest("[data-upload]") : null;
        if (row && inExplorer(row)) return row;
        return section && section.dataset.uploadPath && section.contains(event.target) ? section : null;
    }
    async function upload(files, path) {
        toast(tn("Uploading %(num)s file…", "Uploading %(num)s files…", files.length));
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
    on(document, "dragover", (event) => {
        const target = dropTarget(event);
        const ownFiles = event.dataTransfer.types.includes("application/x-curodav-items") && target && target !== section;
        if (!target || !(fromDesktop(event) || ownFiles)) { light(null); return; }
        event.preventDefault();
        event.dataTransfer.dropEffect = fromDesktop(event) ? "copy" : "move";
        light(target);
    });
    on(document, "dragleave", (event) => { if (!event.relatedTarget || !inExplorer(event.relatedTarget)) light(null); });
    on(document, "drop", async (event) => {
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
    on(document, "cc-books-changed", (event) => {
        if (!focused || !event.detail.uids.includes(focused.dataset.uid) || event.detail.fromPane) return;
        const shown = focused;
        focused = null;
        showInfo(shown);
    });
    paintSelection();

    // A long list comes in pages while it scrolls, as Pineart's feed does: when the end of the list nears, the next rows are fetched
    // and added below the others. Load more stays as the way in without scrolling (and when a page comes back with nothing new).
    let more = root.querySelector(".explorer-more a");
    let paging = false;
    const scroller = (() => {
        for (let el = list.parentElement; el && el !== document.body; el = el.parentElement) {
            const y = getComputedStyle(el).overflowY;
            if (y === "auto" || y === "scroll") return el;
        }
        return null;
    })();
    const rowCount = () => list.querySelectorAll(":scope > .explorer-item").length;
    async function nextPage() {
        if (paging || !more || !more.isConnected) return;
        paging = true;
        const url = new URL(more.getAttribute("href"), window.location.href);
        url.searchParams.set("offset", String(rowCount()));
        try {
            const r = await fetch(url.href, { headers: { "X-Explorer-Swap": "1" }, signal });
            if (!r.ok) throw new Error("page");
            const doc = new DOMParser().parseFromString((await r.text()).replace(/<style[^>]*>[\s\S]*?<\/style>/gi, ""), "text/html");
            if (signal.aborted) return;
            const rows = Array.from(doc.querySelectorAll("#explorer-items > .explorer-item, #explorer-items > .explorer-group-head"));
            // A group carried on from the last page keeps its one heading.
            const lastHead = Array.from(list.querySelectorAll(":scope > .explorer-group-head")).pop();
            if (rows[0] && rows[0].matches(".explorer-group-head") && lastHead && rows[0].firstElementChild?.textContent === lastHead.firstElementChild?.textContent) rows.shift();
            const added = rows.filter((el) => el.matches(".explorer-item")).length;
            list.append(...rows.map((el) => document.importNode(el, true)));
            const holder = more.closest(".explorer-more");
            const next = doc.querySelector(".explorer-more");
            if (next && added) { holder.replaceWith(document.importNode(next, true)); more = root.querySelector(".explorer-more a"); watch(); }
            else { holder.remove(); more = null; }
            paintSelection();
        } catch (err) {
            /* the button stays for a try by hand */
        } finally { paging = false; }
    }
    let watcher = null;
    function watch() {
        if (!more) return;
        on(more, "click", (event) => { event.preventDefault(); nextPage(); });
        if (!("IntersectionObserver" in window)) return;
        if (!watcher) {
            watcher = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) nextPage(); }, { root: scroller, rootMargin: "0px 0px 800px 0px" });
            signal.addEventListener("abort", () => watcher.disconnect());
        }
        watcher.disconnect();
        watcher.observe(more);
    }
    watch();

    // A title changed in the pane shows in the list at once.
    on(document, "focusout", (event) => {
        if (!focused || !event.target.matches || !event.target.matches(".explorer-info-title input.vi-input")) return;
        const value = event.target.value.trim();
        const shown = focused.querySelector(".explorer-item-title");
        if (value && !books && shown) shown.textContent = value;
    });
}
