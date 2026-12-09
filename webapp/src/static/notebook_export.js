// Exporting notes: ccExportNotes(uids) opens the Export window; its form, and "Export every note" in Settings > Notebook, post the
// choices and download the file. A Texign build takes some seconds.
(function () {
  const FORM = "notebook-export-form";

  function toast(message, variant) { if (window.ccToast) window.ccToast({ message, variant }); }

  // A build queued on the server (the Texign module): wait for it, then download the file it kept in Files.
  // What the checks found before the build (Documents > Builds lists them all); the build goes on regardless.
  function warn(checks) {
    const found = (checks && checks.problems) || [];
    if (!found.length) return;
    const more = found.length > 1 ? " (and " + (found.length - 1) + " more in Documents)" : "";
    toast(found[0].message + more, "warning");
  }

  async function built(job) {
    let warned = false;
    for (let i = 0; i < 900; i++) {
      await new Promise((r) => setTimeout(r, 1500));
      const resp = await fetch("/documents/jobs/" + job, { headers: { "X-Requested-With": "fetch" } });
      if (!resp.ok) throw new Error("The build was lost");
      const data = await resp.json();
      if (!warned) { warned = true; warn(data.checks); }
      if (data.state === "failed") throw new Error(data.error || "The build did not work");
      if (data.state === "done") {
        const link = document.createElement("a");
        link.href = "/documents/jobs/" + job + "/file";
        link.download = "";
        document.body.appendChild(link);
        link.click();
        link.remove();
        toast(t("Saved to Files: %(file)s", { file: data.file }));
        return;
      }
    }
    throw new Error("The build is taking long; the PDF will appear in Files, Exports");
  }

  async function run(body, button, done) {
    if (button) { button.disabled = true; button.classList.add("is-loading"); }
    toast("Exporting; a Texign build takes a few seconds a document");
    try {
      const resp = await fetch("/notebook/export", { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
      const kind = resp.headers.get("content-type") || "";
      if (kind.includes("application/json")) {
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || "The export did not work");
        if (data.print_url) window.open(data.print_url, "_blank", "noopener");
        if (data.job) await built(data.job);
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
        toast(t("Exported %(file)s", { file: link.download }));
      }
      if (done) done();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      if (button) { button.disabled = false; button.classList.remove("is-loading"); }
    }
  }

  // Opens the Export window for these notes (the explorer's Export, a note's Export button).
  window.ccExportNotes = function (uids, button) {
    let url = "/notebook/export?uids=" + encodeURIComponent(uids.join(","));
    if (window.CCModal) window.CCModal.open(url, button);
    else window.location.href = url;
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
    const inWindow = form.closest("#modal-dialog");
    run(new FormData(form), e.submitter, inWindow && window.CCModal ? () => window.CCModal.close() : null);
  }, true);
})();
