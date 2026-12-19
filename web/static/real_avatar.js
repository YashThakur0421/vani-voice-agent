/* Real-face avatar: a still frame of her, plus real patches of her mouth and eyes cut from a video,
   blended in by how loud the voice is (mouth) and by a natural blink timer (eyes).
   Same interface as the other avatars: setState, attachAnalyser, detachAnalyser, talkLikeSpeech, pulse, mouth, manual. */
(() => {
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const load = (src) => new Promise((ok, bad) => { const i = new Image(); i.onload = () => (i.decode ? i.decode().catch(() => {}) : Promise.resolve()).then(() => ok(i)); i.onerror = () => bad(new Error("cannot load " + src)); i.src = src; });

  // 'hidden' pictures stay at a hair above zero so the browser keeps them ready; at exactly zero it throws them away and
  // has to rebuild one the first time it is shown, which is a visible stutter
  const HIDDEN = 0.004;
  const MAX_SHAPE = 4;                                   // index of the widest mouth she uses (0 is closed)

  class RealAvatar {
    static async load(url) {
      const man = await (await fetch(url)).json();
      const all = [man.base, ...man.mouth.map(p => p.file), ...man.eyeL.map(p => p.file), ...man.eyeR.map(p => p.file)];
      const imgs = {}; await Promise.all(all.map(async f => { imgs[f] = await load(f); }));
      return { man, imgs };
    }
    constructor(host, assets) {
      this.host = host; this.m = assets.man; this.imgs = assets.imgs;
      // Pictures are laid on top of each other as ordinary page images; the browser's graphics card does the mixing,
      // so nothing is redrawn by script on every frame. That is what keeps it smooth.
      const stage = document.createElement("div");
      stage.style.cssText = "position:absolute;left:50%;top:50%;width:100%;height:100%;transform:translate(-50%,-50%);overflow:hidden;pointer-events:none;user-select:none";
      host.textContent = ""; host.appendChild(stage); this.stage = stage;
      // her picture is square: never let the box around it stretch her, whatever shape the page gives us
      const fit = () => { const r = host.getBoundingClientRect(), side = Math.max(1, Math.min(r.width, r.height)); stage.style.width = side + "px"; stage.style.height = side + "px"; };
      fit(); new ResizeObserver(fit).observe(host);
      const full = this.m.size * this.m.scale;
      const place = (img, q, z) => {
        img.draggable = false; img.alt = "";
        img.style.cssText = `position:absolute;left:${q.x / full * 100}%;top:${q.y / full * 100}%;width:${q.w / full * 100}%;height:${q.h / full * 100}%;z-index:${z};opacity:${HIDDEN}`;
        stage.appendChild(img); return img;
      };
      const base = this.imgs[this.m.base]; base.draggable = false; base.alt = "";
      base.style.cssText = "position:absolute;inset:0;width:100%;height:100%;z-index:0";
      stage.appendChild(base);
      this.mouthEls = this.m.mouth.map((q, i) => place(this.imgs[q.file], q, 10 + i));
      this.eyeLEls = this.m.eyeL.map((q, i) => place(this.imgs[q.file], q, 30 + i));
      this.eyeREls = this.m.eyeR.map((q, i) => place(this.imgs[q.file], q, 30 + i));
      this.mouthEls[0].style.opacity = 1;                    // closed mouth is always underneath
      this.shown = 0; this.changedAt = 0; this.layer = 100; this.eyeKey = "";
      this.state = "idle"; this.analyser = null; this.fake = false; this.manual = null;
      this.mouth = { open: 0 }; this.pulseLevel = 0;
      this.blinkAt = performance.now() + 1500; this.blinkStart = -1e9;
      this.last = performance.now(); this.fps = 0; this.frames = 0; this.fpsAt = performance.now();
      this.loop = this.loop.bind(this);
      this.raf = requestAnimationFrame(this.loop);
    }
    setState(s) { this.state = s; this.host.dataset.state = s; }
    attachAnalyser(a) { this.analyser = a; this.timeData = new Uint8Array(a.fftSize); }
    detachAnalyser() { this.analyser = null; }
    talkLikeSpeech(on) { this.fake = on; }
    pulse(x = 0.8) { this.pulseLevel = Math.max(this.pulseLevel, x); }

    level(now) {
      if (this.manual && this.manual.open !== undefined) return this.manual.open;
      let level = 0;
      if (this.analyser) {
        this.analyser.getByteTimeDomainData(this.timeData);
        let sum = 0; for (const v of this.timeData) { const x = (v - 128) / 128; sum += x * x; }
        level = 1 - Math.exp(-Math.max(0, Math.sqrt(sum / this.timeData.length) - 0.008) * 18);
      }
      if (this.fake) { const t = now / 1000; level = Math.max(level, clamp(Math.abs(Math.sin(t * 8.5)) * (0.55 + 0.45 * Math.abs(Math.sin(t * 2.3 + 1))) * (Math.sin(t * 1.1) > -0.7 ? 1 : 0.1) * 0.9, 0, 1)); }
      if (this.pulseLevel > 0) level = Math.max(level, this.pulseLevel);
      return level;
    }

    showMouth(i) {
      if (i === this.shown) return;
      const el = this.mouthEls[i], old = this.mouthEls[this.shown];
      el.style.transition = "none"; el.style.opacity = HIDDEN; el.style.zIndex = ++this.layer; void el.offsetWidth;
      el.style.transition = "opacity 70ms linear"; el.style.opacity = 1;        // the new shape fades in over the old one (never two half-see-through)
      const gone = this.shown; this.shown = i;
      setTimeout(() => { if (this.shown !== gone && gone !== 0) { this.mouthEls[gone].style.transition = "none"; this.mouthEls[gone].style.opacity = HIDDEN; } }, 90);
    }

    loop(now) {
      this.raf = requestAnimationFrame(this.loop);
      if (document.hidden) { this.last = now; return; }
      const dt = Math.min(0.1, (now - this.last) / 1000); this.last = now;
      this.frames++; if (now - this.fpsAt > 1000) { this.fps = this.frames; this.frames = 0; this.fpsAt = now; }   // __avatar.impl.fps shows frames per second
      if (this.pulseLevel > 0) { this.pulseLevel *= Math.exp(-dt * 9); if (this.pulseLevel < 0.02) this.pulseLevel = 0; }
      let target = this.level(now); if (target < 0.04) target = 0;
      this.mouth.open = lerp(this.mouth.open, target, 1 - Math.exp(-dt * (target > this.mouth.open ? 16 : 10)));
      // one real mouth shape at a time, one step up or down whenever the voice asks for it
      const top = Math.min(MAX_SHAPE, this.m.mouth.length - 1);
      const f = this.mouth.open < 0.03 ? 0 : clamp(this.mouth.open * 6, 0, top);
      let want = this.shown;
      if (f > this.shown + 0.6) want = this.shown + 1;
      else if (f < this.shown - 0.6 || f === 0) want = this.shown - 1;
      // a speaking mouth is never frozen: if the loudness holds steady, she still opens and closes a little, like real talking
      if (want === this.shown && f > 0.8 && now - this.changedAt > 330) want = this.shown >= 2 ? this.shown - 1 : this.shown + 1;
      want = clamp(want, 0, top);
      if (want !== this.shown && want !== 0 && now - this.changedAt < 170) want = this.shown;   // lips cannot flick faster than about 6 times a second
      if (want !== this.shown) this.changedAt = now;
      this.showMouth(want);

      if (now > this.blinkAt) { this.blinkStart = now; this.blinkAt = now + (Math.random() < 0.12 ? 420 : 3200 + Math.random() * 3800); }
      const ph = (now - this.blinkStart) / 260;
      let blink = 0; if (ph >= 0 && ph < 1) blink = ph < 0.4 ? Math.sin((ph / 0.4) * Math.PI / 2) : Math.cos(((ph - 0.4) / 0.6) * Math.PI / 2);
      if (this.manual && this.manual.blink !== undefined) blink = this.manual.blink;
      const key = Math.round(blink * 60);
      if (key !== this.eyeKey) {
        this.eyeKey = key;
        const n = this.eyeLEls.length, e = blink * n, el = Math.floor(e), ef = e - el;
        for (let i = 0; i < n; i++) { const o = Math.max(HIDDEN, i < el ? 1 : (i === el ? ef : 0)); this.eyeLEls[i].style.opacity = o; this.eyeREls[i].style.opacity = o; }
      }
    }
    destroy() { cancelAnimationFrame(this.raf); }
  }
  window.RealAvatar = RealAvatar;
})();
