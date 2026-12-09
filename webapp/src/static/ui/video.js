/* One set of video controls for every page that plays a film or a clip: the explorer's video viewer and the cinema in
   Curodav Sound. Each page keeps its own layout; the buttons carry the same data attributes and behave the same:
     data-video="toggle | back | forward | mute | speed | full"   (other values go to `action`)
     data-video-show="paused | playing | sound | muted", data-video-time, data-video-length, data-video-seek, data-video-fill
   const v = CCUI.video(videoElement, { controls, stage, keys, active, idleClass, fullClass, idleOnlyFull, action }) */
(function () {
  "use strict";
  const CCUI = (window.CCUI = window.CCUI || {});
  const SPEEDS = [1, 1.25, 1.5, 2, 0.75];
  // Films run past the hour: 1:02:03.
  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0"); };

  function video(el, options) {
    const o = Object.assign({
      controls: el.parentElement, // where the buttons and the bar are
      stage: el.parentElement, // what fills the screen, and wears the idle class
      keys: document, // where the keys are heard
      active: () => el.isConnected, // whether the keys belong to this video now
      idleClass: "is-idle", fullClass: "", idleOnlyFull: false, idleMs: 2500,
      action: null, // (what, button) for buttons this file does not know
    }, options);
    const all = (sel) => o.controls.querySelectorAll(sel);
    const show = (name, on) => all('[data-video-show="' + name + '"]').forEach((n) => { n.hidden = !on; });
    let idle = 0;
    const listeners = [];
    const listen = (target, name, work, opts) => { target.addEventListener(name, work, opts); listeners.push([target, name, work, opts]); };

    function paint() {
      show("paused", el.paused); show("playing", !el.paused);
      show("sound", !el.muted); show("muted", el.muted);
      const pct = el.duration ? (el.currentTime / el.duration) * 100 : 0;
      all("[data-video-time]").forEach((n) => { n.textContent = clock(el.currentTime); });
      all("[data-video-length]").forEach((n) => { n.textContent = clock(el.duration); });
      all("[data-video-fill]").forEach((n) => { n.style.width = pct + "%"; });
      all("[data-video-seek]").forEach((n) => n.setAttribute("aria-valuenow", String(Math.round(pct))));
      all('[data-video="toggle"]').forEach((b) => { b.title = el.paused ? t("Play") : t("Pause"); b.setAttribute("aria-label", b.title); });
      all('[data-video="mute"]').forEach((b) => { b.title = el.muted ? t("Sound on") : t("Mute"); b.setAttribute("aria-label", b.title); });
    }
    const toggle = () => (el.paused ? el.play().catch(paint) : el.pause());
    const jump = (by) => { el.currentTime = Math.max(0, Math.min(el.duration || 0, el.currentTime + by)); };
    const full = () => {
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      else if (o.stage.requestFullscreen) o.stage.requestFullscreen().catch(() => {});
    };
    const speed = (b) => {
      el.playbackRate = SPEEDS[(SPEEDS.indexOf(el.playbackRate) + 1) % SPEEDS.length];
      all('[data-video="speed"]').forEach((n) => { n.textContent = el.playbackRate + "×"; });
      return b;
    };
    // The controls leave after a moment of watching and come back with any movement.
    function wake() {
      o.stage.classList.remove(o.idleClass);
      clearTimeout(idle);
      if (el.paused || (o.idleOnlyFull && document.fullscreenElement !== o.stage)) return;
      idle = setTimeout(() => o.stage.classList.add(o.idleClass), o.idleMs);
    }

    ["play", "pause", "timeupdate", "loadedmetadata", "volumechange", "durationchange"].forEach((name) => el.addEventListener(name, paint));
    el.addEventListener("play", wake);
    el.addEventListener("pause", wake);
    el.addEventListener("click", toggle);
    el.addEventListener("dblclick", full);
    // The page may keep its window and footer for the next file, so what is heard there goes again with close().
    ["pointermove", "pointerdown", "keydown"].forEach((name) => listen(o.stage, name, wake));
    listen(o.controls, "click", (e) => {
      const b = e.target.closest("[data-video]");
      if (!b || !o.controls.contains(b)) return;
      const what = b.dataset.video;
      if (what === "toggle") toggle();
      else if (what === "back") jump(-10);
      else if (what === "forward") jump(10);
      else if (what === "mute") el.muted = !el.muted;
      else if (what === "speed") speed(b);
      else if (what === "full") full();
      else if (o.action) o.action(what, b);
    });
    all("[data-video-seek]").forEach((bar) => CCUI.slider(bar, () => el.currentTime / (el.duration || 1),
      (v) => { if (el.duration) el.currentTime = v * el.duration; }, () => 5 / (el.duration || 100)));
    listen(o.keys, "keydown", (e) => {
      if (!o.active() || e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable], [role=slider]")) return;
      if ((e.key === " " && !e.target.closest("button, a")) || e.key === "k") { e.preventDefault(); toggle(); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); jump(-5); }
      else if (e.key === "ArrowRight") { e.preventDefault(); jump(5); }
      else if (e.key === "f") full();
      else if (e.key === "m") el.muted = !el.muted;
    });
    listen(document, "fullscreenchange", () => {
      const on = document.fullscreenElement === o.stage;
      if (o.fullClass) o.stage.classList.toggle(o.fullClass, on);
      all('[data-video="full"]').forEach((b) => { b.title = on ? t("Leave full screen") : t("Full screen"); b.setAttribute("aria-label", b.title); });
      wake();
    });
    paint();

    return {
      paint, toggle, jump, full, wake,
      // The video left the page: it stops, leaves the full screen and stops listening.
      close() {
        el.pause();
        clearTimeout(idle);
        o.stage.classList.remove(o.idleClass);
        if (o.fullClass) o.stage.classList.remove(o.fullClass);
        if (document.fullscreenElement === o.stage) document.exitFullscreen().catch(() => {});
        listeners.splice(0).forEach(([target, name, work, opts]) => target.removeEventListener(name, work, opts));
      },
    };
  }

  CCUI.video = video;
})();
