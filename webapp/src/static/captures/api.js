/* Captures' calls of the API: `Captures.api` is the generated client (static/api) with this page's own token; `read` and `change` wait
   for one of its calls. Someone signed out is taken to the sign-in page; a change that failed says why in a toast, and its error is
   `shown`. canon: 10. Captures (photos), 23. Spheres and the ecosystem */
(function () {
  "use strict";
  const api = window.CurodavApi.open("captures", { tokenUrl: "/captures/web-token", problems: "/captures/problems", media: true });
  async function read(call) {
    try {
      return await call;
    } catch (e) {
      if (e.signedOut) window.location.reload();
      throw e;
    }
  }
  async function change(call) {
    try {
      return await read(call);
    } catch (e) {
      e.shown = true;
      if (!e.signedOut) cd.toast(e.message || t("That did not work. Please try again."), { variant: "error" });
      throw e;
    }
  }
  window.ccCapturesApi = { api, read, change };
})();
