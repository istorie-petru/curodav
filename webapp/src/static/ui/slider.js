/* The bars that are dragged or moved with the arrow keys: song and video position, volume. Used by ui/player.js,
   ui/video.js and the pages built on them. */
(function () {
  "use strict";
  const CCUI = (window.CCUI = window.CCUI || {});

  // A bar that is dragged or moved with the arrow keys; `read` and `write` work from 0 to 1, `step` is one key press.
  CCUI.slider = function slider(el, read, write, step) {
    const to = (x) => { const box = el.getBoundingClientRect(); write(Math.min(1, Math.max(0, (x - box.left) / (box.width || 1)))); };
    el.addEventListener("pointerdown", (e) => {
      to(e.clientX);
      el.setPointerCapture(e.pointerId);
      const move = (ev) => to(ev.clientX);
      el.addEventListener("pointermove", move);
      el.addEventListener("lostpointercapture", () => el.removeEventListener("pointermove", move), { once: true });
    });
    el.addEventListener("keydown", (e) => {
      const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
      if (way) { e.preventDefault(); write(Math.min(1, Math.max(0, read() + way * step()))); }
    });
  };
})();
