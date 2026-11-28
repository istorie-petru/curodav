/* The explorer's file viewers, wired when their window opens (templates/viewer_*_modal.html): a text editor with
   highlighting and line numbers, a picture editor (rotate, flip, crop, resize) and a video player with its controls in
   the footer. Editor settings are kept per browser. */
(function () {
    const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0"); };
    const toast = (message, variant) => { if (window.ccToast) window.ccToast({ message, variant }); };
    const footerOf = () => document.getElementById("modal-footer") || document;
    const dialogOf = () => document.getElementById("modal-dialog") || document;

    /* Text editor ----------------------------------------------------------------------------------------------- */
    const SETTINGS_KEY = "cc-code-editor";
    const defaults = { numbers: true, wrap: false, highlight: true, size: 14, tabs: 4 };
    function loadSettings() { try { return { ...defaults, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") }; } catch (e) { return { ...defaults }; } }
    function saveSettings(s) { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(s)); } catch (e) { /* kept for this window only */ } }
    const esc = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const span = (cls, t) => '<span class="tok-' + cls + '">' + t + "</span>";

    // Each language is a list of [pattern, class] tried left to right over an escaped line; the first match at a place wins.
    const RULES = {
        markdown: [[/^#{1,6}\s.*$/, "head"], [/^\s*&gt;.*$/, "quote"], [/^\s*([-*+]|\d+[.)])\s/, "list"], [/`[^`]+`/, "code"], [/\*\*[^*]+\*\*|__[^_]+__/, "strong"],
                   [/\*[^*\s][^*]*\*|_[^_\s][^_]*_/, "em"], [/!?\[[^\]]*\]\([^)]*\)/, "link"], [/^```.*$/, "code"], [/^(-{3,}|\*{3,})\s*$/, "rule"]],
        latex: [[/%.*$/, "comment"], [/\\(begin|end)\{[^}]*\}/, "head"], [/\\[a-zA-Z@]+\*?/, "keyword"], [/\$\$?[^$]*\$\$?/, "math"], [/[{}[\]]/, "brace"]],
        json: [[/"(?:[^"\\]|\\.)*"(?=\s*:)/, "keyword"], [/"(?:[^"\\]|\\.)*"/, "string"], [/\b(true|false|null)\b/, "math"], [/-?\b\d+(\.\d+)?\b/, "number"]],
        yaml: [[/#.*$/, "comment"], [/^\s*[\w.-]+(?=\s*[:=])/, "keyword"], [/^\s*\[.*\]\s*$/, "head"], [/"[^"]*"|'[^']*'/, "string"], [/\b\d+(\.\d+)?\b/, "number"]],
        code: [[/(#|\/\/).*$/, "comment"], [/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/, "string"],
               [/\b(def|class|return|if|else|elif|for|while|import|from|function|const|let|var|true|false|null|None|True|False|in|of|new|async|await)\b/, "keyword"], [/\b\d+(\.\d+)?\b/, "number"]],
        markup: [[/&lt;!--.*?--&gt;/, "comment"], [/&lt;\/?[\w:-]+/, "keyword"], [/"[^"]*"/, "string"], [/\/?&gt;/, "keyword"]],
        plain: [],
    };
    function highlightLine(line, rules) {
        let text = esc(line), out = "";
        while (text) {
            let best = null;
            for (const [re, cls] of rules) {
                const m = re.exec(text);
                if (m && m[0] && (best === null || m.index < best.index)) best = { index: m.index, text: m[0], cls };
                if (best && best.index === 0) break;
            }
            if (!best) { out += text; break; }
            out += text.slice(0, best.index) + span(best.cls, best.text);
            text = text.slice(best.index + best.text.length);
            if (rules === RULES.markdown && best.cls === "head") { out += text; break; }
        }
        return out;
    }

    function wireEditor(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const input = box.querySelector(".ce-input"), shade = box.querySelector(".ce-highlight"), gutter = box.querySelector(".ce-gutter");
        const footer = footerOf(box), status = footer.querySelector("[data-ce-status]"), saveBtn = footer.querySelector("[data-ce-save]");
        const rules = RULES[box.dataset.lang] || [];
        const lang = status ? status.dataset.ceLabel : "";
        let settings = loadSettings(), saved = input.value, frame = 0;

        function apply() {
            box.classList.toggle("ce-no-numbers", !settings.numbers);
            box.classList.toggle("ce-wrap", settings.wrap);
            input.wrap = settings.wrap ? "soft" : "off";
            box.style.setProperty("--ce-size", settings.size + "px");
            box.style.setProperty("--ce-tabs", settings.tabs);
            footer.querySelectorAll("[data-ce-setting]").forEach((b) => {
                const k = b.dataset.ceSetting;
                if (k in settings && typeof settings[k] === "boolean") b.setAttribute("aria-checked", String(settings[k]));
            });
            const tabs = footer.querySelector("[data-ce-tabs]");
            if (tabs) tabs.textContent = settings.tabs;
            render();
        }
        function render() {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() => {
                const lines = input.value.split("\n");
                shade.innerHTML = (settings.highlight && rules.length ? lines.map((l) => highlightLine(l, rules)) : lines.map(esc)).join("\n") + "\n";
                gutter.textContent = lines.map((_, i) => i + 1).join("\n");
                sync();
                where();
            });
        }
        function sync() { shade.scrollTop = input.scrollTop; shade.scrollLeft = input.scrollLeft; gutter.scrollTop = input.scrollTop; }
        function where() {
            if (!status) return;
            const before = input.value.slice(0, input.selectionStart).split("\n");
            status.textContent = lang + " · Ln " + before.length + ", Col " + (before[before.length - 1].length + 1) + (input.value !== saved ? " · not saved" : "");
        }
        async function save() {
            if (!saveBtn || box.hasAttribute("data-readonly")) return;
            saveBtn.disabled = true;
            try {
                const response = await fetch("/explorer/files/save-text", { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
                    body: JSON.stringify({ path: box.dataset.path, text: input.value }) });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(data.error || "Not saved");
                saved = input.value;
                toast("Saved");
                where();
            } catch (err) { toast(err.message, "error"); }
            saveBtn.disabled = false;
        }
        input.addEventListener("input", render);
        input.addEventListener("scroll", sync);
        input.addEventListener("click", where);
        input.addEventListener("keyup", where);
        input.addEventListener("keydown", (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); return; }
            if (e.key === "Tab" && !input.readOnly) {
                e.preventDefault();
                const at = input.selectionStart;
                input.setRangeText(" ".repeat(settings.tabs), at, input.selectionEnd, "end");
                render();
            }
        });
        if (saveBtn) saveBtn.addEventListener("click", save);
        footer.querySelectorAll("[data-ce-setting]").forEach((b) => b.addEventListener("click", () => {
            const k = b.dataset.ceSetting;
            if (k === "smaller") settings.size = Math.max(10, settings.size - 1);
            else if (k === "larger") settings.size = Math.min(24, settings.size + 1);
            else if (k === "tabs") settings.tabs = settings.tabs === 4 ? 2 : settings.tabs === 2 ? 8 : 4;
            else settings[k] = !settings[k];
            saveSettings(settings);
            apply();
        }));
        apply();
        input.focus({ preventScroll: true });
    }

    /* Picture editor -------------------------------------------------------------------------------------------- */
    // Edits are kept as a recipe (crop in source pixels, rotation, flip, output size) and drawn from the original each time,
    // so nothing loses quality until the picture is saved.
    function wireImage(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const canvas = box.querySelector(".iv-canvas"), cropEl = box.querySelector("[data-iv-cropbox]");
        const tools = box.querySelector("[data-iv-tools]"), cropBar = box.querySelector("[data-iv-cropbar]"), cropSize = box.querySelector("[data-iv-cropsize]");
        const footer = footerOf(), hint = footer.querySelector("[data-iv-hint]"), ctx = canvas.getContext("2d");
        const wIn = box.querySelector('[data-iv-size="w"]'), hIn = box.querySelector('[data-iv-size="h"]'), pIn = box.querySelector('[data-iv-size="pct"]');
        const original = new Image();
        let state = null, lock = true, changed = false, rect = null, aspect = 0;

        const fresh = () => ({ rotate: 0, flip: false, crop: null, width: 0, height: 0 });
        function baseSize() {
            const c = state.crop || { x: 0, y: 0, w: original.naturalWidth, h: original.naturalHeight };
            const turned = state.rotate % 180 !== 0;
            return { c, w: turned ? c.h : c.w, h: turned ? c.w : c.h };
        }
        function draw() {
            const { c, w, h } = baseSize();
            const outW = state.width || w, outH = state.height || h;
            canvas.width = outW;
            canvas.height = outH;
            ctx.save();
            ctx.imageSmoothingQuality = "high";
            ctx.translate(outW / 2, outH / 2);
            ctx.rotate((state.rotate * Math.PI) / 180);
            if (state.flip) ctx.scale(-1, 1);
            const turned = state.rotate % 180 !== 0;
            const dw = turned ? outH : outW, dh = turned ? outW : outH;
            ctx.drawImage(original, c.x, c.y, c.w, c.h, -dw / 2, -dh / 2, dw, dh);
            ctx.restore();
            if (document.activeElement !== wIn) wIn.value = outW;
            if (document.activeElement !== hIn) hIn.value = outH;
            if (document.activeElement !== pIn) pIn.value = Math.round((outW / w) * 100);
            footer.querySelectorAll('[data-iv="save-copy"], [data-iv="save-replace"]').forEach((b) => { b.disabled = !changed; });
            box.querySelector('[data-iv="reset"]').disabled = !changed;
            box.querySelector('[data-iv="flip"]').setAttribute("aria-pressed", String(state.flip));
            hint.textContent = original.naturalWidth + " × " + original.naturalHeight + (changed ? " → " + outW + " × " + outH : "");
        }
        function change(fn) { fn(); changed = true; draw(); }

        // The crop box lives in the picture's on-screen pixels; Apply maps it back to the source pixels.
        function shown() {
            const r = canvas.getBoundingClientRect();
            return { w: r.width, h: r.height, scale: canvas.width / r.width };
        }
        function placeCrop() {
            const v = shown();
            Object.assign(cropEl.style, { left: rect.x + "px", top: rect.y + "px", width: rect.w + "px", height: rect.h + "px" });
            cropSize.textContent = Math.round(rect.w * v.scale) + " × " + Math.round(rect.h * v.scale);
        }
        function fitAspect(anchor) {
            if (!aspect) return;
            const v = shown();
            let w = rect.w, h = w / aspect;
            if (h > v.h) { h = v.h; w = h * aspect; }
            if (rect.x + w > v.w) { w = v.w - rect.x; h = w / aspect; }
            if (rect.y + h > v.h) { h = v.h - rect.y; w = h * aspect; }
            if (anchor === "center") { rect.x = (v.w - w) / 2; rect.y = (v.h - h) / 2; }
            rect.w = w; rect.h = h;
        }
        function startCrop() {
            const v = shown();
            rect = { x: v.w * 0.08, y: v.h * 0.08, w: v.w * 0.84, h: v.h * 0.84 };
            fitAspect("center");
            cropEl.hidden = false; cropBar.hidden = false; tools.hidden = true;
            placeCrop();
        }
        function endCrop(keep) {
            if (keep && rect && rect.w > 2 && rect.h > 2) {
                const area = toSource(rect);
                change(() => { state.crop = area; state.width = state.height = 0; });
            }
            rect = null; cropEl.hidden = true; cropBar.hidden = true; tools.hidden = false;
        }
        function toSource(r) {
            const v = shown();
            const { c } = baseSize();
            const W = state.rotate % 180 ? c.h : c.w, H = state.rotate % 180 ? c.w : c.h;
            const kx = W / canvas.width, ky = H / canvas.height;
            let x = r.x * v.scale * kx, y = r.y * v.scale * ky, cw = r.w * v.scale * kx, ch = r.h * v.scale * ky;
            if (state.flip) x = W - x - cw;
            let out;
            if (state.rotate === 0) out = { x, y, w: cw, h: ch };
            else if (state.rotate === 90) out = { x: y, y: W - x - cw, w: ch, h: cw };
            else if (state.rotate === 180) out = { x: W - x - cw, y: H - y - ch, w: cw, h: ch };
            else out = { x: H - y - ch, y: x, w: ch, h: cw };
            return { x: Math.round(c.x + out.x), y: Math.round(c.y + out.y), w: Math.max(1, Math.round(out.w)), h: Math.max(1, Math.round(out.h)) };
        }
        cropEl.addEventListener("pointerdown", (e) => {
            e.preventDefault();
            const handle = e.target.dataset.handle || "move", v = shown(), start = { ...rect }, x0 = e.clientX, y0 = e.clientY;
            cropEl.setPointerCapture(e.pointerId);
            const min = 16;
            const move = (ev) => {
                const dx = ev.clientX - x0, dy = ev.clientY - y0;
                let { x, y, w, h } = start;
                if (handle === "move") { x = Math.min(Math.max(0, x + dx), v.w - w); y = Math.min(Math.max(0, y + dy), v.h - h); }
                else {
                    if (handle.includes("e")) w = Math.min(Math.max(min, w + dx), v.w - x);
                    if (handle.includes("s")) h = Math.min(Math.max(min, h + dy), v.h - y);
                    if (handle.includes("w")) { const nx = Math.min(Math.max(0, x + dx), x + w - min); w += x - nx; x = nx; }
                    if (handle.includes("n")) { const ny = Math.min(Math.max(0, y + dy), y + h - min); h += y - ny; y = ny; }
                    if (aspect) {
                        if (handle === "n" || handle === "s") w = h * aspect; else h = w / aspect;
                        if (handle.includes("n")) y = start.y + start.h - h;
                        if (handle.includes("w")) x = start.x + start.w - w;
                        if (x < 0 || y < 0 || x + w > v.w || y + h > v.h) return;
                    }
                }
                rect = { x, y, w, h };
                placeCrop();
            };
            cropEl.addEventListener("pointermove", move);
            cropEl.addEventListener("pointerup", () => cropEl.removeEventListener("pointermove", move), { once: true });
        });
        box.querySelectorAll("[data-iv-aspect]").forEach((chip) => chip.addEventListener("click", () => {
            const key = chip.dataset.ivAspect;
            box.querySelectorAll("[data-iv-aspect]").forEach((c) => { c.classList.toggle("is-on", c === chip); c.setAttribute("aria-checked", String(c === chip)); });
            if (key === "free") aspect = 0;
            else if (key === "original") aspect = canvas.width / canvas.height;
            else { const [a, b] = key.split(":").map(Number); aspect = a / b; }
            if (rect) { fitAspect("center"); placeCrop(); }
        }));
        dialogOf().addEventListener("keydown", (e) => {
            if (!box.isConnected || !rect) return;
            if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); endCrop(false); }
            else if (e.key === "Enter") { e.preventDefault(); endCrop(true); }
        }, true);
        // When the picture's size on screen changes (window resized, bars swapped), the crop box scales with it.
        let lastW = 0;
        new ResizeObserver(() => {
            const w = canvas.getBoundingClientRect().width;
            if (rect && lastW && w && w !== lastW) { const k = w / lastW; rect = { x: rect.x * k, y: rect.y * k, w: rect.w * k, h: rect.h * k }; placeCrop(); }
            lastW = w;
        }).observe(canvas);

        function sized(which) {
            const { w, h } = baseSize();
            const cur = { w: state.width || w, h: state.height || h };
            let nw = cur.w, nh = cur.h;
            if (which === "pct") { const p = Math.min(400, Math.max(1, parseFloat(pIn.value) || 100)) / 100; nw = Math.round(w * p); nh = Math.round(h * p); }
            else {
                nw = parseInt(wIn.value, 10) || cur.w; nh = parseInt(hIn.value, 10) || cur.h;
                if (lock) { if (which === "w") nh = Math.round((nw * h) / w); else nw = Math.round((nh * w) / h); }
            }
            change(() => { state.width = Math.min(20000, Math.max(1, nw)); state.height = Math.min(20000, Math.max(1, nh)); });
        }
        [[wIn, "w"], [hIn, "h"], [pIn, "pct"]].forEach(([input, which]) => {
            input.addEventListener("change", () => sized(which));
            input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } });
        });

        async function save(replace) {
            const blob = await new Promise((r) => canvas.toBlob(r, box.dataset.type, 0.92));
            if (!blob) { toast("The picture could not be prepared", "error"); return; }
            const form = new FormData();
            form.append("path", box.dataset.path);
            form.append("mode", replace ? "replace" : "copy");
            form.append("file", blob, "picture");
            const response = await fetch("/explorer/files/save-image", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: form });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) { toast(data.error || "Not saved", "error"); return; }
            toast(replace ? "Picture saved" : "Saved as " + data.path.split("/").pop());
            window.location.reload();
        }
        const act = (what, b) => {
            if (!state) return;
            if (what === "rotate-left") change(() => { state.rotate = (state.rotate + 270) % 360; [state.width, state.height] = [state.height, state.width]; });
            else if (what === "rotate-right") change(() => { state.rotate = (state.rotate + 90) % 360; [state.width, state.height] = [state.height, state.width]; });
            else if (what === "flip") change(() => { state.flip = !state.flip; });
            else if (what === "reset") { state = fresh(); changed = false; endCrop(false); draw(); }
            else if (what === "lock") { lock = !lock; b.setAttribute("aria-pressed", String(lock)); }
            else if (what === "crop") startCrop();
            else if (what === "crop-apply") endCrop(true);
            else if (what === "crop-cancel") endCrop(false);
            else if (what === "save-copy") save(false);
            else if (what === "save-replace") save(true);
        };
        box.querySelectorAll("[data-iv]").forEach((b) => b.addEventListener("click", () => act(b.dataset.iv, b)));
        footer.querySelectorAll("[data-iv]").forEach((b) => b.addEventListener("click", () => act(b.dataset.iv, b)));
        original.addEventListener("load", () => { state = fresh(); draw(); });
        original.addEventListener("error", () => { hint.textContent = "This picture could not be opened"; });
        original.src = box.dataset.src;
    }

    /* Video player ---------------------------------------------------------------------------------------------- */
    function wireVideo(box) {
        if (box.dataset.wired) return;
        box.dataset.wired = "1";
        const video = box.querySelector("video"), footer = footerOf(box);
        const $ = (s) => footer.querySelector(s);
        const speeds = [1, 1.25, 1.5, 2, 0.75];
        if (window.ccMusic && window.ccMusic.pause) window.ccMusic.pause();
        function paint() {
            $('[data-vp-show="paused"]').hidden = !video.paused;
            $('[data-vp-show="playing"]').hidden = video.paused;
            $('[data-vp-show="sound"]').hidden = video.muted;
            $('[data-vp-show="muted"]').hidden = !video.muted;
            $("[data-vp-time]").textContent = clock(video.currentTime);
            $("[data-vp-length]").textContent = clock(video.duration);
            const pct = video.duration ? (video.currentTime / video.duration) * 100 : 0;
            $("[data-vp-fill]").style.width = pct + "%";
            $("[data-vp-seek]").setAttribute("aria-valuenow", String(Math.round(pct)));
        }
        const toggle = () => (video.paused ? video.play().catch(() => {}) : video.pause());
        ["play", "pause", "timeupdate", "loadedmetadata", "volumechange"].forEach((ev) => video.addEventListener(ev, paint));
        video.addEventListener("click", toggle);
        footer.querySelectorAll("[data-vp]").forEach((b) => b.addEventListener("click", () => {
            const what = b.dataset.vp;
            if (what === "toggle") toggle();
            else if (what === "back") video.currentTime = Math.max(0, video.currentTime - 10);
            else if (what === "forward") video.currentTime = Math.min(video.duration || 0, video.currentTime + 10);
            else if (what === "mute") video.muted = !video.muted;
            else if (what === "speed") { const next = speeds[(speeds.indexOf(video.playbackRate) + 1) % speeds.length]; video.playbackRate = next; b.textContent = next + "×"; }
            else if (what === "full") {
                const dialog = dialogOf();
                if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
                else if (dialog.requestFullscreen) dialog.requestFullscreen().catch(() => {});
            }
        }));
        const seek = $("[data-vp-seek]");
        const seekTo = (x) => { const r = seek.getBoundingClientRect(); if (video.duration) video.currentTime = Math.min(1, Math.max(0, (x - r.left) / r.width)) * video.duration; };
        seek.addEventListener("pointerdown", (e) => {
            seekTo(e.clientX);
            seek.setPointerCapture(e.pointerId);
            const move = (ev) => seekTo(ev.clientX);
            seek.addEventListener("pointermove", move);
            seek.addEventListener("pointerup", () => seek.removeEventListener("pointermove", move), { once: true });
        });
        dialogOf().addEventListener("keydown", (e) => {
            if (!box.isConnected || e.target.closest("input, textarea")) return;
            if (e.key === " " || e.key === "k") { e.preventDefault(); toggle(); }
            else if (e.key === "ArrowLeft") video.currentTime = Math.max(0, video.currentTime - 5);
            else if (e.key === "ArrowRight") video.currentTime += 5;
            else if (e.key === "f") $('[data-vp="full"]').click();
            else if (e.key === "m") video.muted = !video.muted;
        });
        const observer = new MutationObserver(() => {
            if (document.body.contains(video)) return;
            video.pause();
            observer.disconnect();
            const dialog = dialogOf();
            dialog.classList.remove("is-video-full", "is-idle");
            if (document.fullscreenElement === dialog) document.exitFullscreen().catch(() => {});
        });
        observer.observe(document.body, { childList: true, subtree: true });
        // Full screen shows the whole window: the video fills it and the controls float over it, fading out while idle.
        let idle = 0;
        const wake = () => {
            const dialog = dialogOf();
            dialog.classList.remove("is-idle");
            clearTimeout(idle);
            if (document.fullscreenElement === dialog && !video.paused) idle = setTimeout(() => dialog.classList.add("is-idle"), 2500);
        };
        const onFull = () => {
            if (!box.isConnected) { document.removeEventListener("fullscreenchange", onFull); return; }
            const on = document.fullscreenElement === dialogOf();
            dialogOf().classList.toggle("is-video-full", on);
            const full = $('[data-vp="full"]');
            full.title = full.ariaLabel = on ? "Leave full screen" : "Full screen";
            wake();
        };
        document.addEventListener("fullscreenchange", onFull);
        ["mousemove", "pointerdown", "keydown"].forEach((ev) => dialogOf().addEventListener(ev, () => { if (box.isConnected) wake(); }));
        video.addEventListener("pause", wake);
        video.addEventListener("play", wake);
        video.addEventListener("dblclick", () => $('[data-vp="full"]').click());
        paint();
        video.play().catch(() => paint());
    }

    function wireAll() {
        document.querySelectorAll("[data-code-editor]").forEach(wireEditor);
        document.querySelectorAll("[data-image-viewer]").forEach(wireImage);
        document.querySelectorAll("[data-video-viewer]").forEach(wireVideo);
    }
    document.addEventListener("cc-modal-content", wireAll);
    wireAll();
})();
