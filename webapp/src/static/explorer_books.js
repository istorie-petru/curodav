/* The explorer's book editing: a second click on a cell of the row being shown edits it (Enter saves and moves down, Tab moves
   along; a double click opens the entry instead), the bulk bar
   changes the selected books, the review window looks them up online one by one, and every change can be undone. */
(function () {
    "use strict";
    const undoStack = [];  // each entry is the server's answer to a change: applying it puts the old values back

    const toast = (message, variant, extra) => { if (window.ccToast) window.ccToast({ message, variant, ...(extra || {}) }); };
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

    let setting = [];  // the books the "Set details" window was opened for
    window.ccBooks = {
        command(cmd, uids) {
            if (cmd === "book-undo") return undo();
            if (!uids.length) return;
            if (uids.length > 500 && cmd === "book-find") { toast("Look up at most 500 items at a time", "error"); return; }
            if (cmd === "book-find") openModal("/explorer/books/find?uids=" + encodeURIComponent(uids.join(",")));
            else if (cmd === "book-set") { setting = uids; openModal("/explorer/books/set?uids=" + encodeURIComponent(uids.join(","))); }
            else if (cmd === "book-tidy") change("/explorer/books/tidy", { uids }, "No title among these is a file name");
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

    const phone = window.matchMedia("(max-width: 760px)");
    let armed = null, pending = 0;
    document.addEventListener("pointerdown", (event) => {
        const cell = event.target.closest && event.target.closest(".explorer-books [data-cell]");
        armed = cell && cell.closest(".explorer-item").classList.contains("is-current") ? cell : null;
    }, true);
    document.addEventListener("click", (event) => {
        clearTimeout(pending);
        if (event.shiftKey || event.ctrlKey || event.metaKey || phone.matches || event.detail !== 1) return;
        const cell = event.target.closest && event.target.closest(".explorer-books [data-cell]");
        if (cell && cell === armed) pending = setTimeout(() => edit(cell), 450);
    });
    document.addEventListener("dblclick", () => clearTimeout(pending));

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

    // The "Set details" window: only what was filled in is written.
    window.addEventListener("submit", async (event) => {
        const form = event.target;
        if (!form.matches || !form.matches("form[data-book-set]")) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        const fields = {};
        for (const [name, raw] of new FormData(form)) {
            const value = String(raw).trim();
            if (!value || name.endsWith("_new")) continue;
            if (name === "keywords") fields.keywords = { add: value.split(",") };
            else fields[name] = name === "status" && value === "none" ? "" : value;
        }
        if (!Object.keys(fields).length) { toast("Fill in at least one field", "error"); return; }
        const data = await change("/explorer/books/apply", { changes: Object.fromEntries(setting.map((uid) => [uid, fields])) }, "Nothing was different");
        if (data) closeModal();
    }, true);

    function closeModal() {
        if (window.CCModal) window.CCModal.close();
    }

    // The review window: one book after another, each answer added as it arrives; closing the window stops the lookups.
    function ticked(list) {
        const picks = {};
        list.querySelectorAll("[data-book-found]").forEach((section) => {
            const answer = section.querySelector("[data-book-answer]:not([hidden])");
            if (!answer) return;
            answer.querySelectorAll("input[data-book-field]:checked").forEach((box) => {
                (picks[section.dataset.bookFound] ||= {})[box.dataset.bookField] = box.dataset.value;
            });
        });
        return picks;
    }

    function paintApply() {
        const list = document.querySelector("[data-book-find-list]");
        const button = document.querySelector("[data-book-find-apply]");
        if (!list || !button) return;
        const n = Object.keys(ticked(list)).length;
        button.disabled = !n;
        button.querySelector("[data-book-find-label]").textContent = n ? "Apply to " + books(n) : "Apply";
    }

    async function lookUp(host) {
        host.dataset.started = "1";
        const uids = host.dataset.uids.split(",").filter(Boolean);
        const state = host.querySelector("[data-book-find-state]");
        const list = host.querySelector("[data-book-find-list]");
        let found = 0;
        for (let i = 0; i < uids.length; i += 1) {
            if (!host.isConnected) return;
            state.textContent = "Looking up " + (i + 1) + " of " + uids.length;
            const response = await fetch("/explorer/books/find/one?uid=" + encodeURIComponent(uids[i]), { headers: { "X-Requested-With": "fetch" } }).catch(() => null);
            if (!response || !response.ok || !host.isConnected) continue;
            list.insertAdjacentHTML("beforeend", await response.text());
            if (list.lastElementChild && !list.lastElementChild.classList.contains("is-empty")) found += 1;
            paintApply();
            if (i + 1 < uids.length) await new Promise((resolve) => setTimeout(resolve, 600));  // the sources ask for about a request a second
        }
        state.textContent = found + " of " + books(uids.length) + " found. Sure matches are ticked; a value you already have changes only if you tick it.";
    }

    new MutationObserver(() => {
        const host = document.querySelector("[data-book-find]:not([data-started])");
        if (host) lookUp(host);
        const stored = document.querySelector("[data-book-find][data-stored]:not([data-painted])");
        if (stored) { stored.dataset.painted = "1"; paintApply(); }
    }).observe(document.body, { childList: true, subtree: true });

    document.addEventListener("change", (event) => { if (event.target.matches && event.target.matches("input[data-book-field]")) paintApply(); });
    document.addEventListener("click", async (event) => {
        const pick = event.target.closest && event.target.closest("[data-book-pick]");
        if (pick) {
            const section = pick.closest("[data-book-found]");
            section.querySelectorAll("[data-book-pick]").forEach((b) => b.classList.toggle("active", b === pick));
            section.querySelectorAll("[data-book-answer]").forEach((a) => { a.hidden = a.dataset.bookAnswer !== pick.dataset.bookPick; });
            paintApply();
            return;
        }
        const dismiss = event.target.closest && event.target.closest("[data-book-dismiss]");
        if (dismiss) {
            const section = dismiss.closest("[data-book-found]");
            try { await send("/explorer/books/found/dismiss", { uids: [section.dataset.bookFound] }); } catch (err) { toast(err.message, "error"); return; }
            section.remove();
            if (window.CCModal) window.CCModal.markChanged();
            paintApply();
            return;
        }
        const apply = event.target.closest && event.target.closest("[data-book-find-apply]");
        if (!apply) return;
        apply.disabled = true;
        const data = await change("/explorer/books/find/apply", { picks: ticked(document.querySelector("[data-book-find-list]")) }, "Nothing was different");
        if (!data) { apply.disabled = false; return; }
        // Reviewed from Settings: the page behind shows how many still wait.
        if (document.querySelector("[data-book-find][data-stored]") && window.CCModal) window.CCModal.markChanged();
        closeModal();
    });

    document.addEventListener("cc-explorer-swapped", paintUndo);
    paintUndo();
    // Pictures added in their window show in the wall at once.
    document.addEventListener("cc-entity-changed", (event) => {
        if (event.detail && event.detail.type === "picture" && window.explorerNavigate) { event.detail.claimed = true; window.explorerNavigate(window.location.href, false); }
    });
})();
