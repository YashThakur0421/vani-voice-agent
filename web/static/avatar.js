/* A drawn assistant whose mouth follows the sound that is playing.
 *
 *   const avatar = new Avatar(document.getElementById("avatar"));
 *   avatar.setState("listening");          // idle | listening | thinking | speaking
 *   avatar.attachAnalyser(analyserNode);   // mouth now follows that sound
 *   avatar.talkLikeSpeech(true);           // no sound to read (browser voice): move the mouth in a speech-like rhythm
 */
(function () {
  "use strict";
  let counter = 0;

  const C = {
    skin: "#C98B63", skinLight: "#DDA680", skinDark: "#AD6F48",
    hair: "#1E1930", hairLight: "#3A3257",
    lip: "#B23A52", lipLight: "#C9506A", mouthDark: "#4A1A26", tongue: "#D4677B",
    kurta: "#2D3A9B", kurtaDark: "#232E80", trim: "#F6B81A", gold: "#E8B64A", bindi: "#D6334A",
  };

  function markup(p) {
    return `
<svg viewBox="0 0 400 500" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Vani, the admission assistant">
  <defs>
    <clipPath id="${p}eyeL"><path d="M147 208 C156 195 172 195 181 208 C172 219 156 219 147 208Z"/></clipPath>
    <clipPath id="${p}eyeR"><path d="M219 208 C228 195 244 195 253 208 C244 219 228 219 219 208Z"/></clipPath>
    <clipPath id="${p}mouth"><path id="${p}mouthClip" d=""/></clipPath>
    <linearGradient id="${p}face" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="${C.skinLight}"/><stop offset="0.55" stop-color="${C.skin}"/><stop offset="1" stop-color="${C.skinDark}"/>
    </linearGradient>
    <radialGradient id="${p}blush" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="#E0566B" stop-opacity="0.38"/><stop offset="1" stop-color="#E0566B" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <g id="${p}hairBack">
    <path d="M200 46 C118 46 76 110 76 204 C76 300 70 402 56 500 L344 500 C330 402 324 300 324 204 C324 110 282 46 200 46Z" fill="${C.hair}"/>
    <path d="M110 150 C100 220 98 300 92 420" stroke="${C.hairLight}" stroke-width="3" fill="none" opacity="0.5" stroke-linecap="round"/>
    <path d="M296 160 C304 230 304 310 312 420" stroke="${C.hairLight}" stroke-width="3" fill="none" opacity="0.4" stroke-linecap="round"/>
  </g>

  <g id="${p}body">
    <path d="M26 540 C26 432 84 396 148 382 L252 382 C316 396 374 432 374 540Z" fill="${C.kurta}"/>
    <path d="M148 382 C150 392 152 400 156 408" stroke="${C.kurtaDark}" stroke-width="6" fill="none" opacity="0.6"/>
    <path d="M46 540 C66 446 112 414 160 406 L204 540Z" fill="${C.trim}"/>
    <path d="M70 500 C86 458 118 430 158 420" stroke="#E09E00" stroke-width="3" fill="none" opacity="0.55"/>
    <path d="M92 500 C104 468 128 446 160 436" stroke="#E09E00" stroke-width="2" fill="none" opacity="0.45"/>
    <path d="M150 382 C168 430 232 430 250 382Z" fill="${C.skinDark}"/>
    <path d="M150 382 C168 430 232 430 250 382" stroke="${C.trim}" stroke-width="5" fill="none" stroke-linecap="round"/>
    <path d="M176 290 C178 330 174 372 160 396 C184 414 216 414 240 396 C226 372 222 330 224 290Z" fill="${C.skin}"/>
    <path d="M176 300 C190 330 210 330 224 300 L224 340 C210 362 190 362 176 340Z" fill="${C.skinDark}" opacity="0.5"/>
  </g>

  <g id="${p}head">
    <ellipse cx="127" cy="212" rx="9" ry="17" fill="${C.skinDark}"/>
    <ellipse cx="273" cy="212" rx="9" ry="17" fill="${C.skinDark}"/>
    <path d="M127 226 L127 236" stroke="${C.gold}" stroke-width="2.5" stroke-linecap="round"/>
    <path d="M121 236 C121 246 133 246 133 236Z" fill="${C.gold}"/><circle cx="127" cy="249" r="2.6" fill="${C.gold}"/>
    <path d="M273 226 L273 236" stroke="${C.gold}" stroke-width="2.5" stroke-linecap="round"/>
    <path d="M267 236 C267 246 279 246 279 236Z" fill="${C.gold}"/><circle cx="273" cy="249" r="2.6" fill="${C.gold}"/>

    <path d="M200 96 C148 96 127 140 127 196 C127 256 158 306 200 314 C242 306 273 256 273 196 C273 140 252 96 200 96Z" fill="url(#${p}face)"/>
    <ellipse cx="152" cy="252" rx="26" ry="19" fill="url(#${p}blush)"/>
    <ellipse cx="248" cy="252" rx="26" ry="19" fill="url(#${p}blush)"/>

    <g id="${p}browL"><path d="M142 188 C153 177 171 176 184 184" stroke="${C.hair}" stroke-width="5.5" fill="none" stroke-linecap="round"/></g>
    <g id="${p}browR"><path d="M216 184 C229 176 247 177 258 188" stroke="${C.hair}" stroke-width="5.5" fill="none" stroke-linecap="round"/></g>

    <g clip-path="url(#${p}eyeL)">
      <rect x="140" y="190" width="48" height="34" fill="#FBF7F2"/>
      <g id="${p}irisL"><circle cx="164" cy="207" r="9.5" fill="#3B2216"/><circle cx="164" cy="207" r="5" fill="#120904"/><circle cx="160.5" cy="203.5" r="2.4" fill="#fff"/></g>
      <path id="${p}lidL" d="M147 208 C156 195 172 195 181 208 C172 219 156 219 147 208Z" fill="${C.skinLight}"/>
    </g>
    <g clip-path="url(#${p}eyeR)">
      <rect x="212" y="190" width="48" height="34" fill="#FBF7F2"/>
      <g id="${p}irisR"><circle cx="236" cy="207" r="9.5" fill="#3B2216"/><circle cx="236" cy="207" r="5" fill="#120904"/><circle cx="232.5" cy="203.5" r="2.4" fill="#fff"/></g>
      <path id="${p}lidR" d="M219 208 C228 195 244 195 253 208 C244 219 228 219 219 208Z" fill="${C.skinLight}"/>
    </g>
    <path id="${p}lashL" d="M146 209 C155 194 173 194 182 209" stroke="${C.hair}" stroke-width="3.4" fill="none" stroke-linecap="round"/>
    <path id="${p}lashR" d="M218 209 C227 194 245 194 254 209" stroke="${C.hair}" stroke-width="3.4" fill="none" stroke-linecap="round"/>
    <path d="M146 209 L140 204" stroke="${C.hair}" stroke-width="2.8" stroke-linecap="round"/>
    <path d="M254 209 L260 204" stroke="${C.hair}" stroke-width="2.8" stroke-linecap="round"/>

    <path d="M200 214 C197 236 191 246 197 253 C202 258 210 256 214 251" stroke="${C.skinDark}" stroke-width="3" fill="none" stroke-linecap="round" opacity="0.7"/>
    <circle cx="213" cy="252" r="2.1" fill="${C.gold}"/>
    <circle cx="200" cy="168" r="4.2" fill="${C.bindi}"/>

    <g id="${p}mouth">
      <path id="${p}mouthInner" d="" fill="${C.mouthDark}"/>
      <g clip-path="url(#${p}mouth)">
        <rect id="${p}teeth" x="0" y="0" width="0" height="0" rx="3" fill="#FFFDFA"/>
        <ellipse id="${p}tongue" cx="200" cy="290" rx="10" ry="4" fill="${C.tongue}"/>
      </g>
      <path id="${p}lipUp" d="" fill="${C.lip}"/>
      <path id="${p}lipDown" d="" fill="${C.lipLight}"/>
      <path id="${p}seam" d="" stroke="#7A2236" stroke-width="1.6" fill="none" stroke-linecap="round"/>
    </g>

    <path d="M200 76 C130 78 106 140 116 218 C120 172 138 130 190 112 C178 140 150 170 122 222 C112 150 138 80 200 76Z" fill="${C.hair}" opacity="0"/>
    <path d="M124 226 C108 150 138 82 200 80 C264 82 292 150 276 226 C272 174 252 128 214 110 C194 150 154 170 124 226Z" fill="${C.hair}"/>
    <path d="M150 112 C166 98 186 92 206 96" stroke="${C.hairLight}" stroke-width="3" fill="none" opacity="0.6" stroke-linecap="round"/>
    <path d="M218 98 C246 104 262 124 268 150" stroke="${C.hairLight}" stroke-width="3" fill="none" opacity="0.45" stroke-linecap="round"/>
    <g id="${p}dots" opacity="0"><circle cx="336" cy="128" r="7" fill="#1B1F4B"/><circle cx="354" cy="108" r="7" fill="#1B1F4B"/><circle cx="372" cy="88" r="7" fill="#1B1F4B"/></g>
  </g>
</svg>`;
  }

  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const lerp = (a, b, t) => a + (b - a) * t;

  class Avatar {
    constructor(host, options = {}) {
      this.p = `av${++counter}-`;
      host.innerHTML = markup(this.p);
      this.host = host;
      this.reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const $ = id => host.querySelector("#" + this.p + id);
      this.el = {};
      for (const id of ["hairBack", "body", "head", "browL", "browR", "irisL", "irisR", "lidL", "lidR", "lashL", "lashR",
                        "mouthClip", "mouthInner", "teeth", "tongue", "lipUp", "lipDown", "seam", "dots"]) this.el[id] = $(id);

      this.state = "idle";
      this.analyser = null;
      this.fake = false;
      this.manual = null;                          // {open, wide}: used by tests and demos
      this.mouth = { open: 0, wide: 0.5, smile: 1 };
      this.pulseLevel = 0;
      this.blinkAt = performance.now() + 1500;
      this.blinkStart = -1e9;
      this.gaze = { x: 0, y: 0 };
      this.brow = { l: 0, r: 0 };
      this.last = performance.now();
      this.raf = 0;
      this.level = 0;
      this.loop = this.loop.bind(this);
      this.raf = requestAnimationFrame(this.loop);
      document.addEventListener("visibilitychange", () => {
        if (document.hidden) cancelAnimationFrame(this.raf);
        else { this.last = performance.now(); this.raf = requestAnimationFrame(this.loop); }
      });
    }

    setState(state) { this.state = state; this.host.dataset.state = state; }
    attachAnalyser(analyser) {
      this.analyser = analyser;
      this.timeData = new Uint8Array(analyser.fftSize);
      this.freqData = new Uint8Array(analyser.frequencyBinCount);
    }
    detachAnalyser() { this.analyser = null; }
    talkLikeSpeech(on) { this.fake = on; }
    pulse(strength = 0.8) { this.pulseLevel = Math.max(this.pulseLevel, strength); }   // e.g. a word boundary from the browser voice

    // ---- reading the sound ----
    sample(now) {
      if (this.manual) return { level: this.manual.open, tone: this.manual.wide };
      let heard = { level: 0, tone: 0.5 };
      if (this.analyser) {
        this.analyser.getByteTimeDomainData(this.timeData);
        let sum = 0;
        for (const v of this.timeData) { const x = (v - 128) / 128; sum += x * x; }
        const rms = Math.sqrt(sum / this.timeData.length);
        this.analyser.getByteFrequencyData(this.freqData);
        const hz = (this.analyser.context.sampleRate / 2) / this.freqData.length;
        let low = 0, high = 0;
        for (let i = 0; i < this.freqData.length; i++) {
          const f = i * hz;
          if (f < 900) low += this.freqData[i]; else if (f > 1800 && f < 5000) high += this.freqData[i];
        }
        const tone = high / (low + high + 1);                       // 0 = "oo" (dark sound), 1 = "ee" (bright sound)
        heard = { level: 1 - Math.exp(-Math.max(0, rms - 0.008) * 18), tone: clamp(0.25 + tone * 1.6, 0, 1) };
      }
      if (this.fake) {
        const t = now / 1000;
        const syllable = Math.abs(Math.sin(t * 8.5)) * (0.55 + 0.45 * Math.abs(Math.sin(t * 2.3 + 1)));
        const phrase = Math.sin(t * 1.1) > -0.7 ? 1 : 0.1;
        const level = clamp(syllable * phrase * 0.9, 0, 1);
        if (level > heard.level) heard = { level, tone: 0.5 + 0.4 * Math.sin(t * 5.1) };
      }
      return heard;
    }

    // ---- drawing ----
    drawMouth(open, wide, smile) {
      const cx = 200, cy = 278;
      const w = 21 + wide * 8 + open * 3;                          // half width
      const h = open * 26;                                         // how far the jaw drops
      const lift = (1 - open) * smile * 3.2;                       // corners of a closed smile go up
      const L = [cx - w, cy - lift], R = [cx + w, cy - lift];
      const up = open * 2.5;                                       // upper lip rises a little
      const topY = cy - 1 - up;
      const botY = cy + h;
      const inner = `M${L[0]} ${L[1]} Q${cx} ${topY - 2} ${R[0]} ${R[1]} Q${cx} ${botY * 1 + h} ${L[0]} ${L[1]}Z`;
      const upper =
        `M${L[0]} ${L[1]} C${L[0] + 8} ${cy - 10 - up},${cx - 8} ${cy - 14 - up},${cx} ${cy - 9 - up} ` +
        `C${cx + 8} ${cy - 14 - up},${R[0] - 8} ${cy - 10 - up},${R[0]} ${R[1]} Q${cx} ${topY - 2} ${L[0]} ${L[1]}Z`;
      const lower =
        `M${L[0]} ${L[1]} Q${cx} ${botY + h} ${R[0]} ${R[1]} ` +
        `C${R[0] - 7} ${cy + h + 12},${L[0] + 7} ${cy + h + 12},${L[0]} ${L[1]}Z`;
      const e = this.el;
      e.mouthClip.setAttribute("d", inner);
      e.mouthInner.setAttribute("d", inner);
      e.lipUp.setAttribute("d", upper);
      e.lipDown.setAttribute("d", lower);
      const closed = open < 0.06;
      e.seam.setAttribute("d", closed ? `M${L[0] + 1} ${L[1]} Q${cx} ${topY + 1.5} ${R[0] - 1} ${R[1]}` : "");
      const teethH = clamp(h * 0.55, 0, 9);
      e.teeth.setAttribute("x", cx - w + 4); e.teeth.setAttribute("width", Math.max(0, 2 * w - 8));
      e.teeth.setAttribute("y", topY - 1); e.teeth.setAttribute("height", teethH);
      e.tongue.setAttribute("cx", cx); e.tongue.setAttribute("cy", cy + h * 0.78);
      e.tongue.setAttribute("rx", w * 0.5); e.tongue.setAttribute("ry", Math.max(0.1, h * 0.28));
    }

    loop(now) {
      this.raf = requestAnimationFrame(this.loop);
      const dt = Math.min(0.05, (now - this.last) / 1000);
      this.last = now;
      const t = now / 1000;
      const s = this.state, calm = this.reduceMotion ? 0.25 : 1;
      const e = this.el;

      // mouth
      const heard = this.sample(now);
      let target = heard.level;
      if (this.pulseLevel > 0) { target = Math.max(target, this.pulseLevel); this.pulseLevel *= Math.exp(-dt * 9); if (this.pulseLevel < 0.02) this.pulseLevel = 0; }
      if (target < 0.04) target = 0;
      const k = target > this.mouth.open ? 1 - Math.exp(-dt * 38) : 1 - Math.exp(-dt * 16);
      this.mouth.open = lerp(this.mouth.open, target, k);
      this.mouth.wide = lerp(this.mouth.wide, heard.tone, 1 - Math.exp(-dt * 14));
      const speaking = this.mouth.open > 0.05;
      const smileTarget = s === "thinking" ? 0.2 : (speaking ? 0.5 : 1);
      this.mouth.smile = lerp(this.mouth.smile, smileTarget, 1 - Math.exp(-dt * 6));
      this.drawMouth(this.mouth.open, this.mouth.wide, this.mouth.smile);

      // blinking (sometimes twice in a row)
      if (now > this.blinkAt) {
        this.blinkStart = now;
        this.blinkAt = now + (Math.random() < 0.2 ? 260 : 2400 + Math.random() * 3600);
      }
      const phase = (now - this.blinkStart) / 170;
      let closed = phase >= 0 && phase < 1 ? Math.sin(Math.PI * phase) : 0;
      if (s === "thinking") closed = Math.max(closed, 0.08);
      for (const side of ["L", "R"]) {
        e["lid" + side].setAttribute("transform", `translate(0 195) scale(1 ${closed.toFixed(3)}) translate(0 -195)`);
        e["lash" + side].setAttribute("transform", `translate(0 209) scale(1 ${(1 - closed * 0.95).toFixed(3)}) translate(0 -209)`);
      }

      // where she looks
      let gx = 0, gy = 0;
      if (s === "thinking") { gx = -4 + Math.sin(t * 0.9) * 0.8; gy = -4; }
      else if (s === "speaking") { gx = Math.sin(t * 0.7) * 1.4; gy = Math.sin(t * 1.3 + 1) * 0.8; }
      else if (s === "idle") { gx = Math.sin(t * 0.45) * 2.2; gy = Math.sin(t * 0.6) * 1; }
      this.gaze.x = lerp(this.gaze.x, gx, 1 - Math.exp(-dt * 6));
      this.gaze.y = lerp(this.gaze.y, gy, 1 - Math.exp(-dt * 6));
      for (const side of ["L", "R"]) e["iris" + side].setAttribute("transform", `translate(${this.gaze.x.toFixed(2)} ${this.gaze.y.toFixed(2)})`);

      // eyebrows
      let bl = 0, br = 0;
      if (s === "thinking") { bl = -6; br = -2.5; }
      else if (s === "listening") { bl = br = -2; }
      else if (s === "speaking") { bl = br = -this.mouth.open * 3.5; }
      this.brow.l = lerp(this.brow.l, bl, 1 - Math.exp(-dt * 9));
      this.brow.r = lerp(this.brow.r, br, 1 - Math.exp(-dt * 9));
      e.browL.setAttribute("transform", `translate(0 ${this.brow.l.toFixed(2)})`);
      e.browR.setAttribute("transform", `translate(0 ${this.brow.r.toFixed(2)})`);

      // head and body
      const tilt = (s === "listening" ? 3.2 : s === "thinking" ? -2.5 : 0) + Math.sin(t * 0.8) * 1.1 * calm;
      const nod = (s === "speaking" ? this.mouth.open * 2.4 : 0) + Math.sin(t * 1.4) * 0.8 * calm;
      const sway = Math.sin(t * 0.55) * 1.6 * calm;
      this.headTilt = lerp(this.headTilt ?? 0, tilt, 1 - Math.exp(-dt * 4));
      const headTransform = `translate(${sway.toFixed(2)} ${nod.toFixed(2)}) rotate(${this.headTilt.toFixed(2)} 200 350)`;
      e.head.setAttribute("transform", headTransform);
      e.hairBack.setAttribute("transform", headTransform);
      const breathe = 1 + Math.sin(t * 1.7) * 0.004 * calm;
      e.body.setAttribute("transform", `translate(0 -30) translate(0 530) scale(1 ${breathe.toFixed(4)}) translate(0 -530)`);

      // "thinking" dots
      const dotsOn = s === "thinking";
      const dots = e.dots;
      dots.setAttribute("opacity", lerp(parseFloat(dots.getAttribute("opacity")), dotsOn ? 1 : 0, 1 - Math.exp(-dt * 10)).toFixed(3));
      if (dotsOn) [...dots.children].forEach((c, i) => c.setAttribute("opacity", (0.35 + 0.65 * Math.max(0, Math.sin(t * 5 - i * 0.9))).toFixed(2)));
    }
  }

  window.Avatar = Avatar;
})();
