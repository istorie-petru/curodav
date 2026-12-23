/* The explorer's book editing: a second click on a cell of the row being shown edits it (Enter saves and moves down, Tab moves
   along; a double click opens the entry instead), the bulk bar
   changes the selected books, the review window looks them up online one by one, and every change can be undone. */
(function () {
    "use strict";
    const undoStack = [];  // each entry is the server's answer to a change: applying it puts the old values back

    const toast = (message, variant, extra) => { cd.toast({ message, variant, ...(extra || {}) }); };
    const books = (n) => window.tn("%(num)s item", "%(num)s items", n);

    async function send(url, body) {
        const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" }, body: JSON.stringify(body) });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "That did not work");
        return data;
    }

    function paintUndo() {
        const button = document.querySelector('[data-explorer-cmd="book-undo"]');
        if (button) button.disabled = !undoStack.length;
    }

    function paintCell(cell, value) {
        cell.textContent = value || "Add";
        cell.title = value || "";
        cell.classList.toggle("is-empty", !value);
    }

    function paintRows(rows, fromPane) {
        Object.entries(rows || {}).forEach(([uid, row]) => {
            document.querySelectorAll('.explorer-item[data-type="entry"][data-uid="' + CSS.escape(uid) + '"]').forEach((el) => {
                if (!row) return;
                el.dataset.title = row.title;
                el.querySelectorAll("[data-cell]").forEach((cell) => { if (!cell.querySelector("input")) paintCell(cell, row[cell.dataset.cell]); });
                if (!el.querySelector("[data-cell]")) { const title = el.querySelector(".explorer-item-title"); if (title) title.textContent = row.title; }
                const art = el.querySelector(".explorer-book-cover, .explorer-tile-art, .explorer-name");
                const img = art && art.querySelector("img");
                if (art && row.cover && !img) { const added = document.createElement("img"); added.src = row.cover; added.alt = ""; art.querySelector("svg")?.replaceWith(added); }
                else if (img && row.cover) img.src = row.cover;
                else if (img) img.remove();
            });
        });
        document.dispatchEvent(new CustomEvent("cc-books-changed", { detail: { uids: Object.keys(rows || {}), fromPane: !!fromPane } }));
    }

    function remember(undo) {
        if (undo && Object.keys(undo).length) undoStack.push(undo);
        if (undoStack.length > 50) undoStack.shift();
        paintUndo();
    }

    // One change to many books: do it, show the rows as they are now, and offer to take it back.
    async function change(url, body, nothing) {
        try {
            const data = await send(url, body);
            const n = Object.keys(data.undo).length;
            remember(data.undo);
            paintRows(data.rows);
            if (n) toast(t("%(what)s changed", { what: books(n) }), "", { actionLabel: "Undo", duration: 10000, onAction: undo });
            else if (nothing) toast(nothing);
            return data;
        } catch (err) { toast(err.message, "error"); return null; }
    }

    async function undo() {
        const changes = undoStack.pop();
        paintUndo();
        if (!changes) return;
        try {
            const data = await send("/explorer/books/apply", { changes });
            paintRows(data.rows);
            toast("Undone");
        } catch (err) { undoStack.push(changes); paintUndo(); toast(err.message, "error"); }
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

    // Set details and Find details online left with the Library (5.9.0): Plack's library care does both.
    window.ccBooks = {
        command(cmd, uids) {
            if (cmd === "book-undo") return undo();
            if (!uids.length) return;
            if (cmd === "book-tidy") change("/explorer/books/tidy", { uids }, "No title among these is a file name");
            else if (cmd === "book-swap") change("/explorer/books/swap", { uids }, "Swapping needs a book with a title and an author");
        },
    };

    // Editing a cell.
    function edit(cell) {
        if (!cell || cell.querySelector("input")) return;
        const row = cell.closest(".explorer-item");
        const before = cell.classList.contains("is-empty") ? "" : cell.textContent;
        const input = document.createElement("input");
        input.type = "text";
        input.className = "explorer-cell-input";
        input.value = before;
        input.setAttribute("aria-label", cell.dataset.label);
        cell.textContent = "";
        cell.appendChild(input);
        input.focus();
        input.select();
        let done = false;
        const finish = async (save) => {
            if (done) return;
            done = true;
            const value = input.value.trim();
            if (!save || value === before) { paintCell(cell, before); return; }
            paintCell(cell, value);
            try {
                const data = await send("/explorer/books/apply", { changes: { [row.dataset.uid]: { [cell.dataset.cell]: value } } });
                remember(data.undo);
                paintRows(data.rows);
            } catch (err) { paintCell(cell, before); toast(err.message, "error"); }
        };
        input.addEventListener("blur", () => finish(true));
        input.addEventListener("keydown", (event) => {
            event.stopPropagation();
            const rows = Array.from(document.querySelectorAll(".explorer-books .explorer-item"));
            const shown = (el) => Array.from(el.querySelectorAll("[data-cell]")).filter((c) => c.offsetParent);
            const cells = shown(row);
            let next = null;
            if (event.key === "Escape") { event.preventDefault(); finish(false); row.focus(); return; }
            if (event.key === "Enter") {
                const below = rows[rows.indexOf(row) + (event.shiftKey ? -1 : 1)];
                next = below && below.querySelector('[data-cell="' + cell.dataset.cell + '"]');
            } else if (event.key === "Tab") {
                const at = cells.indexOf(cell) + (event.shiftKey ? -1 : 1);
                const other = rows[rows.indexOf(row) + (at < 0 ? -1 : 1)];
                next = cells[at] || (other && shown(other).at(at < 0 ? -1 : 0));
                if (!next) return;
            } else return;
            event.preventDefault();
            finish(true);
            if (next) { next.scrollIntoView({ block: "nearest" }); edit(next); } else row.focus();
        });
    }

    // A cell is edited from F2 or the menu only: a slow second click no longer starts it (audit 2026-12-16, M5),
    // since one click on a row opens it.
    document.addEventListener("keydown", (event) => {
        if (event.key !== "F2" || event.ctrlKey || event.metaKey || event.altKey) return;
        const row = event.target.closest && event.target.closest(".explorer-books .explorer-item");
        const cell = row && (event.target.closest("[data-cell]") || row.querySelector("[data-cell]"));
        if (!cell || event.target.matches("input")) return;
        event.preventDefault();
        event.stopPropagation();
        edit(cell);
    }, true);

    document.addEventListener("keydown", (event) => {
        if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.key.toLowerCase() !== "z") return;
        if (!document.querySelector(".explorer-books") || event.target.closest("input, textarea, [contenteditable]") || !undoStack.length) return;
        if (document.querySelector("#modal-overlay.is-open")) return;
        event.preventDefault();
        undo();
    });

    // A field saved in the information pane joins the same undo, and its row follows.
    document.addEventListener("cc-vi-saved", async (event) => {
        const match = /^\/explorer\/entry\/([^/]+)\/update-field$/.exec(event.detail.url || "");
        if (!match) return;
        remember(event.detail.body.before);
        const response = await fetch("/explorer/books/row?uid=" + match[1]);
        if (response.ok) paintRows({ [decodeURIComponent(match[1])]: await response.json() }, true);
    });

    document.addEventListener("cc-explorer-swapped", paintUndo);
    paintUndo();
    // Pictures added in their window show in the wall at once.
    document.addEventListener("cc-entity-changed", (event) => {
        if (event.detail && event.detail.type === "picture" && window.explorerNavigate) { event.detail.claimed = true; window.explorerNavigate(window.location.href, false); }
    });
})();
