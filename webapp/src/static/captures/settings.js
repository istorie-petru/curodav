/* Captures' Settings page (src/apps/captures/templates/captures_settings.html), in Captures' frame like Plack's Settings view:
   - a form with data-save sends itself as one of its switches, choices or boxes changes, in place and quietly (canon 18): the row
     dims with the kit's saving sign, a refusal puts nothing new on screen but a toast that names the reason;
   - a switch with data-confirm-off asks once before it is turned off, because turning it off deletes what was found;
   - a row or menu item with data-open="w-…" opens the window in that <template>; its Done posts the form inside as before, and
     the page that comes back shows the result (a setup code, a recovery password or a QR code opens in a window by itself);
   - a form with data-confirm asks first; an error the server sent back is a toast (data-error);
   - the header's search goes to the timeline with the words.
   The forms are the same ones the page always posted (settings_web.py), so nothing about signing in changes. */
(function () {
  "use strict";
  const t = window.t || ((s) => s);

  // The sidebar, as on the timeline: the header's sidebar button folds it to the icon rail (kept on this browser), a drawer on a phone.
  const FOLDED = "captures-side-folded", drawerButton = document.querySelector("[data-drawer]"), scrim = document.querySelector("[data-scrim]");
  try { if (localStorage.getItem(FOLDED)) document.body.classList.add("app-rail"); } catch (e) { /* storage blocked */ }
  const drawer = (open) => { document.body.classList.toggle("cap-drawer-open", open); if (scrim) scrim.hidden = !open; drawerButton.setAttribute("aria-expanded", String(open)); };
  if (drawerButton) {
    drawerButton.addEventListener("click", () => {
      if (!window.matchMedia("(min-width:721px)").matches) { drawer(!document.body.classList.contains("cap-drawer-open")); return; }
      const fold = document.body.classList.toggle("app-rail");
      try { localStorage.setItem(FOLDED, fold ? "1" : ""); } catch (e) { /* storage blocked */ }
    });
    if (scrim) scrim.addEventListener("click", () => drawer(false));
  }

  // The reason a refused save gives: the page that came back carries it in data-error.
  async function reasonOf(answer) {
    try {
      const doc = new DOMParser().parseFromString(await answer.text(), "text/html");
      const said = doc.querySelector("[data-error]");
      return said ? said.dataset.error : "";
    } catch (e) { return ""; }
  }

  async function save(form, row) {
    const sign = cd.saving(row || form);
    try {
      const answer = await fetch(form.action, { method: "POST", body: new URLSearchParams(new FormData(form)), credentials: "same-origin" });
      if (!answer.ok) throw new Error((await reasonOf(answer)) || "That did not work. Please try again.");
      sign.done();
      return true;
    } catch (e) {
      sign.failed();
      cd.toast(t(e.message), { variant: "error" });
      return false;
    }
  }

  document.querySelectorAll("form[data-save]").forEach((form) => {
    form.addEventListener("submit", (e) => e.preventDefault());  // Enter in the name box saves through its change
    form.addEventListener("change", async (e) => {
      const input = e.target, row = input.closest(".settings-field-row");
      if (input.dataset && input.dataset.confirmOff && input.checked === false) {
        if (!(await cd.confirm(input.dataset.confirmOff, { confirmLabel: t("Turn off") }))) { input.checked = true; return; }
      }
      const was = input.type === "checkbox" ? !input.checked : null;
      if (!(await save(form, row)) && was !== null) input.checked = was;
    });
  });

  // ---- windows from templates
  function openWindow(id) {
    const tpl = document.getElementById(id);
    if (!tpl) return;
    const body = Array.from(tpl.content.cloneNode(true).childNodes);
    const form = body.find((n) => n.nodeType === 1 && n.matches("form"));
    const after = tpl.dataset.after;
    cd.window({ kind: tpl.dataset.kind || "new", title: tpl.dataset.title, body, done: tpl.dataset.done, cancel: form ? undefined : false,
      submit: () => {
        if (!form) { if (after) location.replace(after); return true; }
        if (!form.reportValidity()) return false;
        form.submit();
        return false;
      },
      onClose: after ? () => location.replace(after) : undefined });
  }
  document.addEventListener("click", (e) => {
    const opener = e.target.closest("[data-open]");
    if (!opener) return;
    e.preventDefault();
    openWindow(opener.dataset.open);
  });

  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (!form.matches || !form.matches("form[data-confirm]") || form.dataset.sure) return;
    e.preventDefault();
    if (await cd.confirm(form.dataset.confirm, { confirmLabel: t("Continue") })) { form.dataset.sure = "1"; form.submit(); }
  }, true);

  // ---- what the last page said
  const error = document.querySelector("[data-error]");
  if (error) cd.toast(error.dataset.error, { variant: "error" });
  const first = document.querySelector("template[data-autoopen]");
  if (first) requestAnimationFrame(() => openWindow(first.id));

  // ---- the header's search: the timeline with these words
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !e.target.matches || !e.target.matches("#capQuery")) return;
    const words = e.target.value.trim();
    if (!words) return;
    e.preventDefault();
    location.href = "/captures#/?q=" + encodeURIComponent(words);
  });
})();
