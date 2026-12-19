/* A photo-based assistant: four real photos of her, a WebGL shader that moves the lips and eyelids,
 * and a small director that picks gestures (poses) while she talks.
 *
 *   const avatar = new AvatarHost(document.getElementById("avatar"));   // same methods as the drawn Avatar
 *   avatar.setState("speaking");  avatar.attachAnalyser(node);  avatar.talkLikeSpeech(true);  avatar.pulse();
 *
 * If WebGL or the photos are not available, AvatarHost quietly uses the drawn Avatar (avatar.js) instead.
 */
(function () {
  "use strict";
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const lerp = (a, b, t) => a + (b - a) * t;
  const ease = t => t * t * (3 - 2 * t);

  const VERT = `
attribute vec2 aPos;
varying vec2 vUv;
void main() { vUv = vec2(aPos.x * 0.5 + 0.5, 0.5 - aPos.y * 0.5); gl_Position = vec4(aPos, 0.0, 1.0); }`;

  // Squeezes (k < 1) or stretches (k > 1) the band between two lip lines (or two eyelids) in one photo.
  // Everything is worked out in the photo's own pixels, in a frame tilted to follow the mouth or eye.
  const FRAG = `
precision highp float;
varying vec2 vUv;
uniform sampler2D uTexA;
uniform sampler2D uTexB;
uniform vec2 uSize;
uniform vec4 uView;
uniform vec4 uCam;
uniform float uMix, uMouthK, uEyeK, uWiden;
uniform vec3 aM0, aM1, bM0, bM1;
uniform vec4 aMA, aLA, aRA, bMA, bLA, bRA;
uniform vec4 aMB, aLB, aRB, bMB, bLB, bRB;

vec2 squeeze(vec2 p, vec4 A, vec4 B, float k, float widen) {
  vec2 c = A.xy;
  vec2 u = vec2(A.z, A.w);
  vec2 v = vec2(-A.w, A.z);
  vec2 d = p - c;
  float lx = dot(d, u);
  float hw = B.x;
  float q = clamp(lx / hw, -1.0, 1.0);
  float bendY = B.w * q * q;                                     // the lip line (or eyelid) is curved: straighten it first
  float ly = dot(d, v) - bendY;
  float H = B.z - B.y;
  float w = 1.0 - smoothstep(hw * 0.55, hw * 1.05, abs(lx));          // strongest in the middle, fades toward the corners
  float ke = 1.0 - (1.0 - k) * w;
  float yc = 0.5 * (B.y + B.z);
  float dy = ly - yc;
  float h = ke * H * 0.5;
  float F = max(2.2 * H, 36.0);                                  // how far the movement is felt above and below
  float ad = abs(dy);
  float so;
  if (ad <= h) {
    so = dy / max(ke, 0.001);
  } else {
    float f = 1.0 - smoothstep(0.0, F, ad - h);
    so = sign(dy) * (ad + (H * 0.5 - h) * f);
  }
  float vert = 1.0 - smoothstep(0.0, F, abs(dy));
  float nlx = lx / (1.0 + widen * w * vert);
  return c + u * nlx + v * (yc + so + bendY);
}

vec3 pose(sampler2D tex, vec3 m0, vec3 m1, vec4 mA, vec4 mB, vec4 lA, vec4 lB, vec4 rA, vec4 rB, vec2 pr) {
  vec2 p = vec2(dot(m0.xy, pr) + m0.z, dot(m1.xy, pr) + m1.z);
  p = squeeze(p, mA, mB, uMouthK, uWiden);
  p = squeeze(p, lA, lB, uEyeK, 0.0);
  p = squeeze(p, rA, rB, uEyeK, 0.0);
  vec2 uv = p / uSize;
  if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) return vec3(1.0);
  return texture2D(tex, uv).rgb;
}

void main() {
  vec2 iuv = uView.xy + vUv * uView.zw;
  vec2 c0 = vec2(0.5, 0.3);
  vec2 d = iuv - c0 - uCam.yz;
  float cs = cos(uCam.w);
  float sn = sin(uCam.w);
  d = vec2(cs * d.x + sn * d.y, -sn * d.x + cs * d.y) / uCam.x;
  vec2 pr = (c0 + d) * uSize;
  vec3 col = pose(uTexA, aM0, aM1, aMA, aMB, aLA, aLB, aRA, aRB, pr);
  if (uMix > 0.001) {
    vec3 other = pose(uTexB, bM0, bM1, bMA, bMB, bLA, bLB, bRA, bRB, pr);
    col = mix(col, other, uMix);
  }
  gl_FragColor = vec4(col, 1.0);
}`;

  function loadImage(url) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("could not load " + url));
      img.src = url;
    });
  }

  class PhotoAvatar {
    static supported() {
      try { const c = document.createElement("canvas"); return !!(c.getContext("webgl") || c.getContext("experimental-webgl")); }
      catch (e) { return false; }
    }

    static async load(manifestUrl) {
      const response = await fetch(manifestUrl);
      if (!response.ok) throw new Error("manifest " + response.status);
      const manifest = await response.json();
      const ids = Object.keys(manifest.poses);
      const images = await Promise.all(ids.map(id => loadImage(manifest.poses[id].file)));
      return { manifest, images: Object.fromEntries(ids.map((id, i) => [id, images[i]])) };
    }

    constructor(host, assets, options = {}) {
      this.host = host;
      this.m = assets.manifest;
      this.reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      this.canvas = document.createElement("canvas");
      this.canvas.style.cssText = "width:100%;height:100%;display:block;mix-blend-mode:multiply";
      host.textContent = "";
      host.appendChild(this.canvas);
      this.gl = this.canvas.getContext("webgl", { antialias: false, alpha: false, preserveDrawingBuffer: true });
      if (!this.gl) throw new Error("no webgl");
      this.view = options.view || "full";
      this.buildProgram();
      this.textures = {};
      for (const id of Object.keys(assets.images)) this.textures[id] = this.makeTexture(assets.images[id]);

      this.state = "idle";
      this.analyser = null; this.fake = false; this.manual = null;
      this.mouth = { open: 0 };
      this.pulseLevel = 0;
      this.blinkAt = performance.now() + 1500; this.blinkStart = -1e9;
      this.cur = this.m.roles.idle; this.next = null; this.pending = null; this.t = 0; this.fadeSeconds = 0.09;
      this.lastSwitch = 0; this.quietFor = 1; this.wide = 0.5; this.nod = 0;
      this.last = performance.now();
      this.loop = this.loop.bind(this);
      this.resize();
      new ResizeObserver(() => this.resize()).observe(host);
      this.raf = requestAnimationFrame(this.loop);
      this.onVisibility = () => {
        if (document.hidden) cancelAnimationFrame(this.raf);
        else { this.last = performance.now(); this.raf = requestAnimationFrame(this.loop); }
      };
      document.addEventListener("visibilitychange", this.onVisibility);
    }

    // ---- WebGL set-up ----
    buildProgram() {
      const gl = this.gl;
      const compile = (type, src) => {
        const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
      };
      const p = gl.createProgram();
      gl.attachShader(p, compile(gl.VERTEX_SHADER, VERT));
      gl.attachShader(p, compile(gl.FRAGMENT_SHADER, FRAG));
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
      gl.useProgram(p);
      this.prog = p;
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(p, "aPos");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      this.u = {};
      const names = ["uTexA", "uTexB", "uSize", "uView", "uCam", "uMix", "uMouthK", "uEyeK", "uWiden"];
      for (const s of ["a", "b"]) names.push(s + "M0", s + "M1", s + "MA", s + "MB", s + "LA", s + "LB", s + "RA", s + "RB");
      for (const n of names) this.u[n] = gl.getUniformLocation(p, n);
      gl.uniform1i(this.u.uTexA, 0);
      gl.uniform1i(this.u.uTexB, 1);
      gl.uniform2f(this.u.uSize, this.m.width, this.m.height);
    }

    makeTexture(image) {
      const gl = this.gl, tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return tex;
    }

    resize() {
      const r = this.host.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(2, Math.round(r.width * dpr)), h = Math.max(2, Math.round(r.height * dpr));
      if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; this.gl.viewport(0, 0, w, h); }
      const W = this.m.width, H = this.m.height, aspect = w / h;
      {                                            // head and shoulders, like a passport photo (always)
        const f = this.m.face, pw = 0.78 * W, ph = pw / aspect;
        this.viewRect = [(f.center[0] - pw / 2) / W, (f.center[1] + 0.05 * H - ph / 2) / H, pw / W, ph / H];
      }
    }

    // ---- control ----
    setState(state) { this.state = state; this.host.dataset.state = state; }
    attachAnalyser(analyser) { this.analyser = analyser; this.timeData = new Uint8Array(analyser.fftSize); this.freqData = new Uint8Array(analyser.frequencyBinCount); }
    detachAnalyser() { this.analyser = null; }
    talkLikeSpeech(on) { this.fake = on; }
    pulse(strength = 0.8) { this.pulseLevel = Math.max(this.pulseLevel, strength); }

    sample(now) {
      if (this.manual) return { level: this.manual.open, tone: this.manual.wide ?? 0.5 };
      let heard = { level: 0, tone: 0.5 };
      if (this.analyser) {
        this.analyser.getByteTimeDomainData(this.timeData);
        let sum = 0;
        for (const v of this.timeData) { const x = (v - 128) / 128; sum += x * x; }
        const rms = Math.sqrt(sum / this.timeData.length);
        this.analyser.getByteFrequencyData(this.freqData);
        const hz = (this.analyser.context.sampleRate / 2) / this.freqData.length;
        let low = 0, high = 0;
        for (let i = 0; i < this.freqData.length; i++) { const f = i * hz; if (f < 900) low += this.freqData[i]; else if (f > 1800 && f < 5000) high += this.freqData[i]; }
        heard = { level: 1 - Math.exp(-Math.max(0, rms - 0.008) * 18), tone: clamp(0.25 + (high / (low + high + 1)) * 1.6, 0, 1) };
      }
      if (this.fake) {
        const t = now / 1000;
        const level = clamp(Math.abs(Math.sin(t * 8.5)) * (0.55 + 0.45 * Math.abs(Math.sin(t * 2.3 + 1))) * (Math.sin(t * 1.1) > -0.7 ? 1 : 0.1) * 0.9, 0, 1);
        if (level > heard.level) heard = { level, tone: 0.5 + 0.4 * Math.sin(t * 5.1) };
      }
      return heard;
    }

    // ---- the director: which pose, and when to change it ----
    wantedPose(now) {
      const roles = this.m.roles;
      if (this.manual && this.manual.pose) return this.manual.pose;        // tests can hold a pose
      if (this.state === "thinking") return roles.think;
      if (this.state !== "speaking") return roles.idle;
      const dueSwitch = now - this.lastSwitch > 4200;
      const newPhrase = this.quietFor > 0.35 && this.mouth.open > 0.15 && now - this.lastSwitch > 1600;
      if (dueSwitch || newPhrase || !roles.talk.includes(this.cur)) {
        const options = roles.talk.filter(id => id !== this.cur);
        return options[Math.floor(Math.random() * options.length)] || roles.talk[0];
      }
      return this.cur;
    }

    // A pose change happens while she blinks, with a very short blend: a slow cross-fade of two photos would show two bodies.
    stepPose(now, dt) {
      if (this.next) {
        this.t += dt / this.fadeSeconds;
        if (this.t >= 1) { this.cur = this.next; this.next = null; this.t = 0; this.lastSwitch = now; }
        return;
      }
      if (this.pending) {
        if (now - this.blinkStart >= 85) {                       // eyes are closed now: swap
          this.next = this.pending; this.pending = null; this.t = 0;
          this.fadeSeconds = this.reduceMotion ? 0.03 : 0.09;
        }
        return;
      }
      const wanted = this.wantedPose(now);
      if (wanted !== this.cur) {
        this.pending = wanted;
        this.blinkStart = now;                                   // start a blink to cover the change
        this.blinkAt = now + 2500 + Math.random() * 2500;
      }
    }

    // ---- drawing ----
    setPose(slot, id) {
      const gl = this.gl, p = this.m.poses[id], u = this.u;
      gl.uniform3f(u[slot + "M0"], p.M[0], p.M[1], p.M[2]);
      gl.uniform3f(u[slot + "M1"], p.M[3], p.M[4], p.M[5]);
      const put = (name, r) => { gl.uniform4f(u[slot + name + "A"], r.c[0], r.c[1], r.cos, r.sin); gl.uniform4f(u[slot + name + "B"], r.hw, r.yt, r.yb, r.bend || 0); };
      put("M", p.mouth); put("L", p.eyeL); put("R", p.eyeR);
    }

    draw(mouthK, eyeK, widen, cam) {
      const gl = this.gl, u = this.u;
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.textures[this.cur]);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.textures[this.next || this.cur]);
      this.setPose("a", this.cur);
      this.setPose("b", this.next || this.cur);
      gl.uniform1f(u.uMix, this.next ? ease(clamp(this.t, 0, 1)) : 0);
      gl.uniform1f(u.uMouthK, mouthK); gl.uniform1f(u.uEyeK, eyeK); gl.uniform1f(u.uWiden, widen);
      gl.uniform4f(u.uView, this.viewRect[0], this.viewRect[1], this.viewRect[2], this.viewRect[3]);
      gl.uniform4f(u.uCam, cam[0], cam[1], cam[2], cam[3]);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }

    loop(now) {
      this.raf = requestAnimationFrame(this.loop);
      const dt = Math.min(0.05, (now - this.last) / 1000);
      this.last = now;
      const t = now / 1000, calm = this.reduceMotion ? 0.2 : 1;

      const heard = this.sample(now);
      let target = heard.level;
      if (this.pulseLevel > 0) { target = Math.max(target, this.pulseLevel); this.pulseLevel *= Math.exp(-dt * 9); if (this.pulseLevel < 0.02) this.pulseLevel = 0; }
      if (target < 0.04) target = 0;
      const k = target > this.mouth.open ? 1 - Math.exp(-dt * 20) : 1 - Math.exp(-dt * 11);   // lips are soft: not too snappy
      this.mouth.open = lerp(this.mouth.open, target, k);
      this.wide = lerp(this.wide, heard.tone, 1 - Math.exp(-dt * 12));
      this.quietFor = this.mouth.open < 0.05 ? this.quietFor + dt : 0;
      if (this.mouth.open > 0.15 && this.quietFor === 0 && this.prevQuiet === undefined) this.prevQuiet = 0;

      this.stepPose(now, dt);

      // the photo shows her mid-sentence, so "open = 0.6" is how she looks as shot; below that the lips close
      const o = this.mouth.open;
      const mouthK = o < 0.02 ? 0.03 : clamp(0.1 + 0.55 * Math.sqrt(o), 0.03, 0.68);   // small, never past how the photo was shot, so teeth stay little
      const widen = (this.wide - 0.5) * 0.05 * clamp(this.mouth.open * 2, 0, 1);

      if (now > this.blinkAt) { this.blinkStart = now; this.blinkAt = now + (Math.random() < 0.12 ? 420 : 3200 + Math.random() * 3800); }
      const phase = (now - this.blinkStart) / 250;     // a real blink: quick close, slightly slower open
      let blink = 0;
      if (phase >= 0 && phase < 1) blink = phase < 0.4 ? Math.sin((phase / 0.4) * Math.PI / 2) : Math.cos(((phase - 0.4) / 0.6) * Math.PI / 2);
      const forced = this.manual && this.manual.blink !== undefined ? this.manual.blink : blink;      // tests can hold a blink
      const eyeK = 1 - Math.min(0.97, Math.max(forced, 0));

      this.nod = lerp(this.nod, this.state === "speaking" ? this.mouth.open : 0, 1 - Math.exp(-dt * 10));
      const cam = [
        1 + Math.sin(t * 1.5) * 0.0035 * calm + this.nod * 0.004,
        Math.sin(t * 0.5) * 0.002 * calm,
        Math.sin(t * 1.5) * 0.0015 * calm + this.nod * 0.003,
        Math.sin(t * 0.7) * 0.004 * calm,
      ];
      this.draw(mouthK, eyeK, widen, cam);
    }

    destroy() {
      cancelAnimationFrame(this.raf);
      document.removeEventListener("visibilitychange", this.onVisibility);
    }
  }

  // ---- the one the pages use: photo avatar when possible, the drawn one otherwise ----
  class AvatarHost {
    constructor(host, options = {}) {
      this.host = host;
      this.options = options;
      this.impl = null;
      this.want = { state: "idle", analyser: null, fake: false };
      host.style.visibility = "hidden";          // (not opacity: that would stop the photo blending into the frame behind it)
      this.start();
    }
    async start() {
      try {
        if (window.RealAvatar) {                                   // best: her real mouth and eyes cut from a video
          try {
            const real = await window.RealAvatar.load("/static/avatar3/manifest.json");
            this.impl = new window.RealAvatar(this.host, real); this.kind = "real";
          } catch (e) { console.warn("Real avatar not used:", e.message); }
        }
        if (this.impl) throw null;
        if (!PhotoAvatar.supported()) throw new Error("no webgl");
        const assets = await PhotoAvatar.load(this.options.manifest || "/static/avatar/manifest.json");
        this.impl = new PhotoAvatar(this.host, assets, { view: this.options.view });
        this.kind = "photo";
      } catch (error) {
        if (error === null) { /* the real avatar is in place */ }
        else {
        console.warn("Photo avatar not used:", error.message);
        if (!window.Avatar) { this.host.style.visibility = "visible"; return; }
        this.impl = new window.Avatar(this.host);
        this.kind = "drawn";
        }
      }
      this.impl.setState(this.want.state);
      if (this.want.analyser) this.impl.attachAnalyser(this.want.analyser);
      this.impl.talkLikeSpeech(this.want.fake);
      this.host.style.visibility = "visible";
    }
    setState(s) { this.want.state = s; if (this.impl) this.impl.setState(s); }
    attachAnalyser(a) { this.want.analyser = a; if (this.impl) this.impl.attachAnalyser(a); }
    detachAnalyser() { this.want.analyser = null; if (this.impl) this.impl.detachAnalyser(); }
    talkLikeSpeech(on) { this.want.fake = on; if (this.impl) this.impl.talkLikeSpeech(on); }
    pulse(x) { if (this.impl) this.impl.pulse(x); }
    get state() { return this.want.state; }
    get mouth() { return this.impl ? this.impl.mouth : { open: 0 }; }
    get manual() { return this.impl ? this.impl.manual : null; }
    set manual(v) { if (this.impl) this.impl.manual = v; }
  }

  window.PhotoAvatar = PhotoAvatar;
  window.AvatarHost = AvatarHost;
})();
