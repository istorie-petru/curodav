// What was dropped: loose files and the files inside dropped folders, however deep, split into the wanted and the rest.
// CCUI.dropped(dataTransfer, wanted(file) -> bool) resolves {files, skipped}. A big folder is read in turns, so the page stays
// usable, with a toast that counts. Feature document: curodav-notes/documentation/plan-unified-web-ui-2026-12-06.md
(function () {
  async function dropped(transfer, wanted) {
    const result = { files: [], skipped: 0 };
    const take = (file) => { if (file && wanted(file)) result.files.push(file); else result.skipped += 1; };
    // Entries must be taken before the first await: the browser empties the drop's item list afterwards.
    const entries = Array.from(transfer.items || []).map((item) => (item.kind === "file" && item.webkitGetAsEntry ? item.webkitGetAsEntry() : null)).filter(Boolean);
    if (!entries.length) {
      Array.from(transfer.files || []).forEach(take);
      return result;
    }
    const folder = entries.some((entry) => entry.isDirectory);
    const progress = folder ? window.CCUI.toast("", { title: "Reading the folder", message: "Looking for files…", persistent: true, icon: "folder", progress: null }) : null;
    let seen = 0;
    const walk = async (entry) => {
      if (entry.isFile) {
        const file = await new Promise((resolve) => entry.file(resolve, () => resolve(null)));
        // Where it sat in the drop ("/Frieren/Volume 1/c001.cbz"), for pages that group the files of one folder.
        if (file) file.ccPath = entry.fullPath || "";
        take(file);
      }
      else if (entry.isDirectory) {
        const reader = entry.createReader();
        // A directory reader hands back its entries in batches until it returns an empty one.
        for (;;) {
          const batch = await new Promise((resolve) => reader.readEntries(resolve, () => resolve([])));
          if (!batch.length) break;
          for (const child of batch) await walk(child);
        }
      }
      seen += 1;
      if (seen % 50 === 0) {
        if (progress) progress.set({ title: t("Reading the folder"), message: result.files.length + " found so far", progress: null });
        await new Promise((resolve) => setTimeout(resolve)); // let the page breathe
      }
    };
    try {
      for (const entry of entries) await walk(entry);
    } finally {
      if (progress) progress.dismiss();
    }
    return result;
  }
  window.CCUI = Object.assign(window.CCUI || {}, { dropped });
})();
