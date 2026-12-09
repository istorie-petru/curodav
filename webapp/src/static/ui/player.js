/* One music player for every page that plays songs: the main app's bar (music_player.js) and Curodav Sound
   (sound/sound.js), on top of ui/slider.js. It owns the audio element, the queue, shuffle and repeat, what happens between songs, the
   phone's media keys and the saved place; each page paints its own bar from the events below. A fix made here
   reaches both.

   const p = CCUI.player({ key, storage: "local" | "session", keep: (p) => object, stream, metadata, stopAfter });
   p.on("track" | "change" | "state" | "time" | "broken", fn) */
(function () {
  "use strict";
  const CCUI = (window.CCUI = window.CCUI || {});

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
    const events = new EventTarget();
    const emit = (name, detail) => events.dispatchEvent(new CustomEvent(name, { detail }));
    const store = () => { try { return o.storage === "session" ? window.sessionStorage : window.localStorage; } catch (e) { return null; } };
    let jumps = 0, broken = 0, savedAt = 0, wanted = false; // wanted: the listener asked for sound

    const p = { audio, queue: [], index: 0, shuffle: false, repeat: "off", clock, slider: CCUI.slider };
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
      if (navigator.mediaSession && window.MediaMetadata) {
        try { navigator.mediaSession.metadata = new MediaMetadata(o.metadata(t)); } catch (e) { /* no artwork for this one */ }
      }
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
    audio.addEventListener("playing", () => { broken = 0; });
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

  CCUI.player = player;
})();
