// <cd-slider label="Volume" value="0.8" step="0.05"><span class="..."><span data-fill></span></span></cd-slider>
// A bar that is dragged or moved with the arrow keys: a song's place, volume, a size. Its value runs from 0 to 1; `input`
// fires while it moves, `change` when it is let go. The child marked data-fill is drawn as wide as the value.
// `moving` is true while a finger or the mouse holds it, so a player does not repaint over the drag.
(function () {
  "use strict";
  const clamp = (v) => Math.min(1, Math.max(0, Number(v) || 0));
  cd.define("slider", class extends cd.Element {
    build() {
      this.setAttribute("role", "slider");
      this.tabIndex = 0;
      if (this.hasAttribute("label")) { this.setAttribute("aria-label", this.getAttribute("label")); this.removeAttribute("label"); }
      this.setAttribute("aria-valuemin", "0");
      this.setAttribute("aria-valuemax", "100");
      if (!this.firstElementChild) this.append(cd.h("span", { class: "cd-slider-track" }, cd.h("span", { "data-fill": "" })));
    }
    wire() {
      this.at = this.at == null ? clamp(this.getAttribute("value")) : this.at;
      this.paint();
      const to = (x) => { const box = this.getBoundingClientRect(); this.put((x - box.left) / (box.width || 1)); };
      this.addEventListener("pointerdown", (e) => {
        if (e.button) return;
        this.moving = true;
        to(e.clientX);
        this.setPointerCapture(e.pointerId);
        const move = (ev) => to(ev.clientX);
        this.addEventListener("pointermove", move);
        this.addEventListener("lostpointercapture", () => { this.removeEventListener("pointermove", move); this.moving = false; this.emit("change"); }, { once: true });
      });
      this.addEventListener("keydown", (e) => {
        const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
        if (!way) return;
        e.preventDefault();
        this.put(this.at + way * this.step);
        this.emit("change");
      });
    }
    put(v) { this.value = v; this.emit("input"); }
    paint() {
      const pct = this.at * 100;
      this.setAttribute("aria-valuenow", String(Math.round(pct)));
      this.querySelectorAll("[data-fill]").forEach((n) => { n.style.width = pct + "%"; });
    }
    get value() { return this.at || 0; }
    set value(v) { this.at = clamp(v); if (this.cdReady) this.paint(); }
    get step() { return Number(this.stepBy || this.getAttribute("step")) || 0.05; } // one key press
    set step(v) { this.stepBy = v; }
  });
})();
// cd.player(options): one music player for every page that plays songs. It owns the audio element, the queue, shuffle and
// repeat, what happens between songs, the phone's media keys and the saved place; each page paints its own bar from the events.
//   const p = cd.player({ key, storage: "local" | "session", keep: (p) => object, stream, metadata, stopAfter });
//   p.on("track" | "change" | "state" | "time" | "broken", fn)
// <cd-player label="Song"><audio src="..." preload="none"></audio></cd-player>: play, a bar and the time around one sound file.
(function () {
  "use strict";

  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };

  function mix(list, from) {
    for (let i = list.length - 1; i > from; i--) { const j = from + Math.floor(Math.random() * (i - from + 1)); [list[i], list[j]] = [list[j], list[i]]; }
  }

  function player(options) {
    const o = Object.assign({
      key: "", storage: "local", keep: null, stopAfter: null,
      stream: (t) => t.src || "/music/track/" + t.id + "/stream",
      metadata: (t) => ({ title: t.title || "", artist: t.artist || t.sub || "", album: t.album || "", artwork: t.art ? [{ src: t.art }] : [] }),
    }, options);
    const audio = new Audio();
    audio.preload = "metadata";
    // Kept in the page (hidden): Firefox hands the page's song details to the desktop's media controls (GNOME, KDE) only for
    // sound that plays from the document, and otherwise shows the tab's title alone.
    audio.hidden = true;
    if (document.body) document.body.appendChild(audio);
    else document.addEventListener("DOMContentLoaded", () => document.body.appendChild(audio), { once: true });
    const events = new EventTarget();
    const emit = (name, detail) => events.dispatchEvent(new CustomEvent(name, { detail }));
    const store = () => { try { return o.storage === "session" ? window.sessionStorage : window.localStorage; } catch (e) { return null; } };
    let jumps = 0, broken = 0, savedAt = 0, wanted = false; // wanted: the listener asked for sound

    // The song's title, artist, album and cover for the system's media controls. Cover addresses are made whole (desktop
    // players fetch them outside the page) and carry their size and type; a song without one shows the page's own icon.
    function describe(t) {
      if (!t || !navigator.mediaSession || !window.MediaMetadata) return;
      const m = o.metadata(t);
      const whole = (src) => { try { return new URL(src, location.href).href; } catch (e) { return ""; } };
      let art = (m.artwork || []).map((a) => Object.assign({ type: "image/jpeg" }, a, { src: whole(a.src) })).filter((a) => a.src);
      if (!art.length) {
        const icon = document.querySelector('link[rel="apple-touch-icon"]') || document.querySelector('link[rel="icon"]');
        if (icon && icon.href) art = [{ src: icon.href }];
      }
      try { navigator.mediaSession.metadata = new MediaMetadata(Object.assign({}, m, { artwork: art })); }
      catch (e) { try { navigator.mediaSession.metadata = new MediaMetadata(Object.assign({}, m, { artwork: [] })); } catch (e2) { /* not offered */ } }
    }

    const p = { audio, queue: [], index: 0, shuffle: false, repeat: "off", clock };
    p.on = (name, work) => events.addEventListener(name, (e) => work(e.detail));
    p.current = () => p.queue[p.index];
    p.save = () => {
      if (!o.key || !o.keep) return;
      try { store().setItem(o.key, JSON.stringify(o.keep(p))); } catch (e) { /* storage blocked: the place is lost on the next page */ }
    };
    p.kept = () => { try { return JSON.parse(store().getItem(o.key) || "null"); } catch (e) { return null; } };
    // The queue or its flags changed: the page repaints, and the place is kept.
    p.changed = () => { emit("change"); p.save(); };

    p.jump = (i, at, autoplay) => {
      if (i < 0 || i >= p.queue.length) return;
      p.index = i;
      const turn = ++jumps, t = p.queue[i];
      audio.src = o.stream(t);
      if (at) audio.addEventListener("loadedmetadata", () => { if (turn === jumps) audio.currentTime = at; }, { once: true });
      wanted = !!autoplay;
      emit("track", t);
      if (autoplay) audio.play().catch(() => emit("state"));
      describe(t);
      p.changed();
    };
    p.play = (list, start, shuffled) => {
      if (!list || !list.length) return;
      p.queue = list.slice();
      start = Math.min(Math.max(0, start || 0), p.queue.length - 1);
      if (shuffled !== undefined) p.shuffle = shuffled;
      if (p.shuffle) {
        const first = p.queue.splice(start, 1)[0];
        mix(p.queue, 0);
        p.queue.unshift(first);
        start = 0;
      }
      p.jump(start, 0, true);
    };
    // `ended`: the song ran out by itself (repeat one and "stop after this song" apply), not a press of Next.
    p.next = (ended) => {
      if (ended && o.stopAfter && o.stopAfter()) return emit("state");
      if (ended && p.repeat === "one") return p.jump(p.index, 0, true);
      if (p.index + 1 < p.queue.length) p.jump(p.index + 1, 0, true);
      else if (p.repeat === "all" && p.queue.length) p.jump(0, 0, true);
      else emit("state");
    };
    p.previous = () => { if (audio.currentTime > 3 || p.index === 0) audio.currentTime = 0; else p.jump(p.index - 1, 0, true); };
    p.toggle = () => { if (!p.queue.length) return; if (audio.paused) audio.play().catch(() => emit("state")); else audio.pause(); };
    p.seek = (fraction) => { if (audio.duration) audio.currentTime = Math.min(1, Math.max(0, fraction)) * audio.duration; };
    p.skip = (seconds) => { if (audio.duration) audio.currentTime = Math.min(audio.duration, Math.max(0, audio.currentTime + seconds)); };
    p.setShuffle = (on) => { p.shuffle = !!on; if (p.shuffle) mix(p.queue, p.index + 1); p.changed(); };
    p.cycleRepeat = () => { p.repeat = { off: "all", all: "one", one: "off" }[p.repeat] || "off"; p.changed(); };
    // Songs after the one playing (`next`) or at the end; an empty queue starts playing them.
    p.enqueue = (list, next) => {
      if (!list || !list.length) return;
      if (!p.queue.length) { p.play(list, 0); return; }
      p.queue.splice(next ? p.index + 1 : p.queue.length, 0, ...list);
      p.changed();
    };
    p.remove = (i) => {
      if (i === p.index || i < 0 || i >= p.queue.length) return;
      p.queue.splice(i, 1);
      if (i < p.index) p.index--;
      p.changed();
    };
    p.move = (from, to) => {
      const playing = p.queue[p.index];
      p.queue.splice(to, 0, ...p.queue.splice(from, 1));
      p.index = Math.max(0, p.queue.indexOf(playing));
      p.changed();
    };
    p.clear = () => {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      p.queue = [];
      p.index = 0;
      if (navigator.mediaSession) navigator.mediaSession.metadata = null;
      p.changed();
    };
    // Picks up a kept queue: `tracks` already turned into songs, `place` from p.kept().
    p.resume = (tracks, i, at, playing) => {
      p.queue = tracks || [];
      if (p.queue.length) p.jump(Math.min(Math.max(0, i || 0), p.queue.length - 1), at || 0, !!playing);
    };

    audio.addEventListener("play", () => { wanted = true; emit("state"); p.save(); });
    audio.addEventListener("pause", () => { wanted = false; emit("state"); p.save(); });
    audio.addEventListener("timeupdate", () => {
      emit("time");
      if (Date.now() - savedAt > 5000) { savedAt = Date.now(); p.save(); }
    });
    audio.addEventListener("ended", () => p.next(true));
    // A song that cannot be played says so, and the next one starts instead of the queue falling silent; two broken in a row stop it.
    // Told again once the sound really starts: a browser that picks its media session only then (Firefox) takes the details too.
    audio.addEventListener("playing", () => { broken = 0; describe(p.current()); });
    audio.addEventListener("error", () => {
      if (!audio.getAttribute("src")) return;
      emit("broken", p.current());
      if (++broken < 2 && wanted && p.index + 1 < p.queue.length) p.next(false);
      else emit("state");
    });
    window.addEventListener("pagehide", p.save);
    if (navigator.mediaSession) {
      const handlers = {
        play: () => { if (p.queue.length) audio.play().catch(() => emit("state")); },
        pause: () => audio.pause(),
        previoustrack: p.previous,
        nexttrack: () => p.next(false),
        seekto: (d) => { audio.currentTime = d.seekTime; },
      };
      for (const [name, work] of Object.entries(handlers)) {
        try { navigator.mediaSession.setActionHandler(name, work); } catch (e) { /* not offered by this browser */ }
      }
    }
    return p;
  }

  cd.player = player;
})();
// cd.video(videoElement, options): one set of video controls for every page that plays a film or a clip. The page keeps its own
// layout; the buttons carry the same data attributes and behave the same:
//   data-video="toggle | back | forward | mute | speed | full"   (other values go to `action`)
//   data-video-show="paused | playing | sound | muted", data-video-time, data-video-length, <cd-slider data-video-seek>
//   const v = cd.video(video, { controls, stage, keys, active, idleClass, fullClass, idleOnlyFull, action }); v.close()
// <cd-video src poster label>: a clip with these controls under it, for a page that has no layout of its own.
(function () {
  "use strict";
  const t = cd.tr;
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
      all("[data-video-seek]").forEach((bar) => { if (!bar.moving) bar.value = pct / 100; bar.step = 5 / (el.duration || 100); });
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
    all("[data-video-seek]").forEach((bar) => listen(bar, "input", () => { if (el.duration) el.currentTime = bar.value * el.duration; }));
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

  cd.video = video;
})();
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  const button = (what, name, label) => h("button", { type: "button", class: "icon-btn", "data-video": what, title: label, "aria-label": label }, name);

  cd.define("player", class extends cd.Element {
    build() {
      this.classList.add("cd-player");
      const audio = this.querySelector("audio") || h("audio", { src: this.getAttribute("src"), preload: "none" });
      audio.controls = false;
      this.replaceChildren(audio, h("button", { type: "button", class: "icon-btn", "data-play": "" }), h("cd-slider", { label: this.getAttribute("label") || tr("Position") }), h("span", { class: "cd-player-time" }, "0:00"));
    }
    wire() {
      const audio = this.querySelector("audio"), play = this.querySelector("[data-play]"), bar = this.querySelector("cd-slider"), time = this.querySelector(".cd-player-time");
      this.audio = audio;
      const paint = () => {
        const label = audio.paused ? tr("Play") : tr("Pause");
        play.replaceChildren(icon(audio.paused ? "play" : "pause"));
        play.title = label;
        play.setAttribute("aria-label", label);
        if (!bar.moving) bar.value = audio.duration ? audio.currentTime / audio.duration : 0;
        bar.step = 5 / (audio.duration || 100);
        time.textContent = clock(audio.currentTime) + (audio.duration && isFinite(audio.duration) ? " / " + clock(audio.duration) : "");
      };
      play.addEventListener("click", () => (audio.paused ? audio.play().catch(paint) : audio.pause()));
      bar.addEventListener("input", () => { if (audio.duration) audio.currentTime = bar.value * audio.duration; });
      ["play", "pause", "timeupdate", "loadedmetadata", "ended"].forEach((name) => audio.addEventListener(name, paint));
      paint();
    }
    disconnectedCallback() { if (this.audio && !this.isConnected) this.audio.pause(); }
  });

  cd.define("video", class extends cd.Element {
    build() {
      this.classList.add("cd-video");
      const video = this.querySelector("video") || h("video", { src: this.getAttribute("src"), poster: this.getAttribute("poster"), playsinline: true, preload: "metadata", "aria-label": this.getAttribute("label") });
      video.controls = false;
      const show = (name, node) => h("span", { "data-video-show": name }, node);
      this.replaceChildren(video, h("div", { class: "cd-video-bar" },
        button("toggle", [show("paused", icon("play")), show("playing", icon("pause"))], tr("Play")), h("span", { "data-video-time": "" }, "0:00"),
        h("cd-slider", { label: tr("Position"), "data-video-seek": "" }), h("span", { "data-video-length": "" }, "0:00"),
        button("mute", [show("sound", icon("volume-2")), show("muted", icon("volume-x"))], tr("Mute")), button("full", icon("maximize"), tr("Full screen"))));
    }
    wire() {
      const video = this.querySelector("video");
      this.video = cd.video(video, { controls: this, stage: this, keys: this });
    }
    disconnectedCallback() { if (this.video && !this.isConnected) this.querySelector("video").pause(); }
  });
})();
