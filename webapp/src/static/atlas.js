// The Atlas page's map maker (templates/atlas_page.html): the header bar's buttons press the matching button inside the
// framed map maker (same origin), and follow its state: Undo and Redo greyed when it greys them, Data library marked while open.
// A button whose twin is not on the framed page (the database editor is another page) is greyed.
(function () {
  "use strict";
  const frame = document.getElementById("atlas-maker");
  const buttons = Array.from(document.querySelectorAll("[data-maker]"));
  if (!frame || !buttons.length) return;
  let watcher = null;

  const twin = (b) => {
    try { return frame.contentDocument && frame.contentDocument.getElementById(b.dataset.maker); } catch (e) { return null; }
  };
  const follow = () => {
    for (const b of buttons) {
      const t = twin(b);
      b.disabled = !t || t.disabled;
      b.classList.toggle("is-on", !!t && t.classList.contains("active"));
      b.setAttribute("aria-pressed", t && t.classList.contains("active") ? "true" : "false");
    }
  };
  buttons.forEach((b) => b.addEventListener("click", () => {
    const t = twin(b);
    if (t && !t.disabled) t.click();
    follow();
  }));
  frame.addEventListener("load", () => {
    if (watcher) watcher.disconnect();
    follow();
    try {
      watcher = new MutationObserver(follow);
      const bar = frame.contentDocument.querySelector(".appbar");
      if (bar) watcher.observe(bar, { attributes: true, subtree: true, attributeFilter: ["disabled", "class"] });
    } catch (e) { /* not readable: the buttons stay as they are */ }
  });
  follow();
})();
