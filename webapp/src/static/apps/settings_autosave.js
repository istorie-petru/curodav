/* App Settings rows that save as they change (a form with data-autosave): the chosen value is sent at once. A select with
   data-confirm-off asks once before it is turned off, because turning it off deletes something; Cancel puts it back. */
(function () {
  "use strict";
  document.querySelectorAll("form[data-autosave]").forEach((form) => {
    form.querySelectorAll("select").forEach((select) => {
      let was = select.value;
      select.addEventListener("change", async () => {
        const message = select.dataset.confirmOff;
        if (message && select.value === "0" && was !== "0") {
          const sure = await cd.confirm(message, { confirmLabel: window.t("Turn off") });
          if (!sure) { select.value = was; return; }
        }
        was = select.value;
        form.requestSubmit();
      });
    });
  });
})();
