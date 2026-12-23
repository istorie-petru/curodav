// Captures Settings: while an import from Immich runs, its section is fetched again every few seconds, so the counts move
// without reloading the page. It stops once the import is no longer running.
(function () {
  "use strict";
  async function refresh() {
    const here = document.querySelector("#immich [data-immich-running]");
    if (!here) return;
    try {
      const page = await fetch("/captures/settings", { credentials: "same-origin" });
      if (page.ok) {
        const fresh = new DOMParser().parseFromString(await page.text(), "text/html").getElementById("immich");
        if (fresh) document.getElementById("immich").replaceWith(fresh);
      }
    } catch (e) { /* tried again in a moment */ }
    setTimeout(refresh, 5000);
  }
  setTimeout(refresh, 5000);
})();
