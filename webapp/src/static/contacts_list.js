// Contacts page listener (async-CRUD design, features/async-crud.md) --
// every contact mutation surface (modal create/edit, detail delete)
// dispatches cc-entity-changed; this refreshes the #contacts-body region
// from the server instead of a full page reload. Claims the event only
// when the region is actually on this page -- otherwise the mutation's
// dispatcher falls back to a reload (the claim protocol in ccApi).
(function () {
  if (!document.getElementById("contacts-body")) return;
  // A long list comes a part at a time: its last row is an empty marker that fetches the next part when it nears the screen.
  var more = null;
  function loadMore(marker) {
    if (more) more.unobserve(marker);
    fetch(marker.dataset.contactsMore, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
      .then(function (resp) {
        if (!resp.ok || resp.redirected) throw new Error("not the list");
        return resp.text();
      })
      .then(function (html) {
        if (!marker.isConnected) return;
        var holder = document.createElement("template");
        holder.innerHTML = html;
        marker.replaceWith(holder.content);
        watchMore();
      })
      .catch(function () { if (marker.isConnected) marker.remove(); });
  }
  function watchMore() {
    var marker = document.querySelector("#contacts-list .contact-next");
    if (!marker) return;
    if (!("IntersectionObserver" in window)) { loadMore(marker); return; }
    if (!more) more = new IntersectionObserver(function (seen) {
      seen.forEach(function (e) { if (e.isIntersecting) loadMore(e.target); });
    }, { rootMargin: "1200px 0px" });
    more.observe(marker);
  }
  watchMore();
  document.addEventListener("cc-region-swapped", watchMore);
  window.ccPageRefresh = function () {
    return window.ccApi.refreshRegion("/contacts/regions?region=list" + (window.location.search || ""), "contacts-body");
  };
  document.addEventListener("cc-entity-changed", function (e) {
    var detail = e.detail || {};
    if (detail.type !== "contact") return;
    detail.claimed = true;
    var url =
      "/contacts/regions?region=list" + (window.location.search || "");
    window.ccApi.refreshRegion(url, "contacts-body").catch(function () {
      window.location.reload();
    });
  });
})();