// The note export window (templates/notebook_export_modal.html): shows the Texign options only for the Texign formats, and sends the
// form itself so the built file downloads (a modal form would otherwise be posted for a page refresh). A Texign build takes some seconds.
(function () {
  const FORM = "notebook-export-form";

  function value(form, name) {
    const picked = document.querySelector('input[form="' + FORM + '"][name="' + name + '"]:checked, #' + FORM + ' input[name="' + name + '"]:checked');
    return picked ? picked.value : "";
  }

  function sync() {
    const form = document.getElementById(FORM);
    if (!form) return;
    const fmt = value(form, "format");
    const texign = fmt === "texign" || fmt === "tex";
    form.querySelectorAll(".export-texign").forEach((el) => { el.hidden = !texign || (el.classList.contains("export-book") && value(form, "doc_class") !== "book"); });
    form.querySelectorAll(".export-together").forEach((el) => { el.hidden = value(form, "together") === "0" || fmt === "print"; });
  }

  document.addEventListener("change", (e) => {
    if (e.target && (e.target.getAttribute("form") === FORM || (e.target.closest && e.target.closest("#" + FORM)))) sync();
  });
  document.addEventListener("cc-modal-loaded", sync);
  new MutationObserver(() => { if (document.getElementById(FORM) && !document.getElementById(FORM).dataset.synced) { document.getElementById(FORM).dataset.synced = "1"; sync(); } })
    .observe(document.documentElement, { childList: true, subtree: true });

  function toast(message, variant) { if (window.ccToast) window.ccToast({ message, variant }); }

  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (!form || form.id !== FORM) return;
    e.preventDefault();
    e.stopPropagation();
    const button = document.querySelector('button[type="submit"][form="' + FORM + '"]') || form.querySelector('button[type="submit"]');
    if (button) { button.disabled = true; button.classList.add("is-loading"); }
    const fmt = value(form, "format");
    if (fmt === "texign") toast("Building with Texign, this takes a few seconds a document");
    try {
      const resp = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" } });
      const kind = resp.headers.get("content-type") || "";
      if (kind.includes("application/json")) {
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || "The export did not work");
        if (data.print_url) window.open(data.print_url, "_blank", "noopener");
      } else if (!resp.ok) {
        throw new Error("The export did not work");
      } else {
        const blob = await resp.blob();
        const header = resp.headers.get("content-disposition") || "";
        const match = header.match(/filename\*=UTF-8''([^;]+)/);
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = match ? decodeURIComponent(match[1]) : "export";
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 4000);
        toast("Exported " + link.download);
      }
      if (window.CCModal) window.CCModal.close();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      if (button) { button.disabled = false; button.classList.remove("is-loading"); }
    }
  }, true);
})();
