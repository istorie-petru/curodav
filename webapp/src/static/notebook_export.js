// Exporting notes (Settings > Notebook, Export): Export every note there, or ccExportNotes(uids) from the explorer and a note's window;
// the file downloads with the choices kept in Settings. A Texign build takes some seconds.
(function () {
  const FORM = "notebook-export-form";

  function toast(message, variant) { if (window.ccToast) window.ccToast({ message, variant }); }

  async function run(body, button) {
    if (button) { button.disabled = true; button.classList.add("is-loading"); }
    toast("Exporting; a Texign build takes a few seconds a document");
    try {
      const resp = await fetch("/notebook/export", { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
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
    } catch (err) {
      toast(err.message, "error");
    } finally {
      if (button) { button.disabled = false; button.classList.remove("is-loading"); }
    }
  }

  // Exports these notes with the choices kept in Settings > Notebook (the explorer's Export, a note's Export button).
  window.ccExportNotes = function (uids, button) {
    const body = new FormData();
    uids.forEach((u) => body.append("uids", u));
    return run(body, button);
  };

  document.addEventListener("click", (e) => {
    const button = e.target.closest && e.target.closest("[data-export-uids]");
    if (!button) return;
    e.preventDefault();
    window.ccExportNotes(button.dataset.exportUids.split(",").filter(Boolean), button);
  });

  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!form || form.id !== FORM) return;
    e.preventDefault();
    e.stopPropagation();
    run(new FormData(form), form.querySelector('button[type="submit"]'));
  }, true);
})();
