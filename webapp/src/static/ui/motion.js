/* Sidebar motion, one for every app (2026-12-12): when a sidebar opens or closes, the page beside it glides to its new place
   instead of jumping. The layout changes once; the glide is a transform, so even a long list never stutters. The sidebars
   themselves move in CSS (style.css "Sidebar motion"), with the same time and curve (tokens.css --dur-panel, --ease-panel).

   ccMotion.glide(elements, change): runs change(), then slides each element from where it was to where it now is.
   A click on a button in TOGGLES does the same on its own: the place is measured before the page's own handler runs, and
   the glide starts in the next frame, before anything is painted. Reduced motion: nothing moves. */
(function () {
  if (window.ccMotion) return;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  var DURATION = 200, EASING = "cubic-bezier(.2, 0, 0, 1)";

  // A sidebar button, and what moves beside the sidebar it opens or closes. Only the desktop layouts: on a phone these
  // sidebars are drawers over the page, and nothing beside them moves.
  var TOGGLES = [
    { button: "[data-sidebar-toggle]", wide: 721, follow: "main > :not(.page-header-region):not(script), .page-header-region > .page-header-rows" },
    { button: "body.cap [data-drawer]", wide: 721, follow: ".cap-main" },
    { button: "[data-pa-side]", wide: 721, follow: "body > main#app" },
  ];

  function still() { return reduced.matches || !Element.prototype.animate; }

  function visible(nodes) {
    return Array.prototype.filter.call(nodes, function (n) { return n.getClientRects().length > 0; });
  }

  function from(nodes) {
    return nodes.map(function (n) { var r = n.getBoundingClientRect(); return { node: n, left: r.left, top: r.top }; });
  }

  // Slides each element from its old place (measured before the change) to its new one.
  function to(before) {
    var moves = before.map(function (b) {
      (b.node.__ccGlide || { cancel: function () {} }).cancel();
      var r = b.node.getBoundingClientRect();
      return { node: b.node, dx: b.left - r.left, dy: b.top - r.top };
    });
    moves.forEach(function (m) {
      if (Math.abs(m.dx) < 1 && Math.abs(m.dy) < 1) return;
      m.node.__ccGlide = m.node.animate(
        [{ transform: "translate(" + m.dx + "px, " + m.dy + "px)" }, { transform: "none" }],
        { duration: DURATION, easing: EASING }
      );
    });
  }

  function glide(nodes, change) {
    if (still()) { change(); return; }
    var before = from(visible(nodes));
    change();
    to(before);
  }

  document.addEventListener("click", function (e) {
    if (still() || !e.target.closest) return;
    for (var i = 0; i < TOGGLES.length; i++) {
      var t = TOGGLES[i];
      if (!e.target.closest(t.button) || window.innerWidth < t.wide) continue;
      var before = from(visible(document.querySelectorAll(t.follow)));
      if (before.length) requestAnimationFrame(function () { to(before); });
      return;
    }
  }, true);

  // A side panel's column has finished opening or closing: what draws to the size of its box (a map, a page preview)
  // takes its final size now, as on a window resize.
  document.addEventListener("transitionend", function (e) {
    if (e.propertyName === "grid-template-columns" && e.target.matches && e.target.matches(".dd, .mk, .pl, .nbp, .explorer, body.snd")) {
      window.dispatchEvent(new Event("resize"));
    }
  });

  window.ccMotion = { glide: glide, still: still, duration: DURATION, easing: EASING };
})();
