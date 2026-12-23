// Forms that archive, delete or ask first, marked by an attribute (rules/components.md, "Forms"):
//   data-archive-undo="Name" data-unarchive-url="/x/1/unarchive"   archives at once and offers Undo in a toast
//   data-delete-undo="Name"            hides the row and deletes once the toast's Undo has run out
//     with data-delete-undo-redirect="/tasks"   deletes at once: the form belongs to a window or a page of its own
//   data-confirm-sheet="Question?"     asks first (data-confirm-typed="word" wants the word typed, data-confirm-label names the button)
//   any form posting to an address with /delete and none of these asks "Delete this item?"
// This file comes before window.js, so a form that still has to be asked about never reaches the window's own sending.
(function () {
  "use strict";
  const { tr } = cd;
  const ROW = "tr, .kanban-card, .card, .calendar-row, .contact-row, .checklist-row, .widget-card";
  const post = (form) => fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) });
  const inWindow = (form) => !!form.closest("#modal-overlay.is-open");
  const show = (row, on) => { if (row) row.style.display = on ? "" : "none"; };
  const changeOf = (form) => { const type = form.getAttribute("data-cc-change"); return type ? { type, action: "delete" } : null; };

  async function archive(form) {
    const label = form.getAttribute("data-archive-undo") || tr("Item"), back = form.getAttribute("data-unarchive-url");
    const row = form.closest("[data-undo-row]") || form.closest(ROW), windowed = inWindow(form);
    try {
      const resp = await post(form);
      if (!resp.ok) throw new Error();
    } catch (err) {
      cd.toast(tr("Could not archive “%(a)s”. Try again.", { a: label }), { variant: "error" });
      return;
    }
    show(row, false);
    const undo = back ? { actionLabel: tr("Undo"), onAction: () => fetch(back, { method: "POST" }).then(() => {
      if (row && row.isConnected) show(row, true);
      else if (window.ccSmartRefresh) window.ccSmartRefresh().then((done) => { if (!done) location.reload(); });
      else location.reload();
    }) } : {};
    const said = { title: tr("Archived"), message: "“" + label + "”", ...undo };
    cd.toast(said);
    if (!windowed) return;
    const type = form.getAttribute("data-cc-change");
    if (type) cd.window.markChangedWith({ type, action: "edit" }); else cd.window.markChanged();
    cd.window.close();
  }

  function remove(form) {
    const label = form.getAttribute("data-delete-undo") || tr("Item");
    const redirect = form.getAttribute("data-delete-undo-redirect");
    const change = changeOf(form);
    if (redirect) {
      const windowed = inWindow(form), sent = post(form);
      if (windowed) cd.window.close();
      sent.then((resp) => {
        if (!resp.ok) throw new Error();
        if (!windowed) location.href = redirect;
        else if (!(change && window.ccApi && window.ccApi.dispatchChange && window.ccApi.dispatchChange(change))) location.reload();
      }).catch(() => cd.toast(tr("Could not delete “%(a)s”. Try again.", { a: label }), { variant: "error" }));
      return;
    }
    // Nothing is sent until the toast has gone, so Undo only has to stop the clock. A page closed before that deletes nothing.
    const row = form.closest("[data-undo-row]") || form.closest(ROW);
    const data = new FormData(form), { action } = form;
    show(row, false);
    const timer = setTimeout(() => {
      fetch(action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: data }).then((resp) => {
        if (!resp.ok) throw new Error();
        if (change) document.dispatchEvent(new CustomEvent("cc-entity-changed", { detail: change }));
      }).catch(() => { show(row, true); cd.toast(tr("Could not delete “%(a)s”. Try again.", { a: label }), { variant: "error" }); });
    }, 4500);
    cd.toast({ title: tr("Deleted"), message: "“" + label + "”", duration: 4500, actionLabel: tr("Undo"), onAction: () => { clearTimeout(timer); show(row, true); } });
  }

  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || e.defaultPrevented) return;
    if (form.hasAttribute("data-archive-undo")) { e.preventDefault(); archive(form); return; }
    if (form.hasAttribute("data-delete-undo")) { e.preventDefault(); remove(form); return; }
    if (form.dataset.confirmed) return;
    const question = form.getAttribute("data-confirm-sheet") || (form.getAttribute("action") || "").includes("/delete") && tr("Delete this item? This cannot be undone.");
    if (!question) return;
    e.preventDefault();
    const typed = form.getAttribute("data-confirm-typed"), label = form.getAttribute("data-confirm-label");
    const by = e.submitter;
    cd.confirm(question, { ...(label ? { confirmLabel: label } : {}), ...(typed ? { typedConfirm: { matchValue: typed } } : {}) }).then((yes) => {
      if (!yes || !form.isConnected) return;
      form.dataset.confirmed = "1";
      form.requestSubmit(by && by.isConnected ? by : undefined);
      setTimeout(() => { delete form.dataset.confirmed; }, 0); // a refused save asks again
    });
  });
})();
