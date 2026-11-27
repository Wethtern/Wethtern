// Простой синтезатор на Web Audio: духовые (субтрактивный синтез) и ударные (шум/синус).
"use strict";

const Synth = (() => {
  let ctx = null;
  let noise = null;
  let session = null; // {master, nodes}

  const VOICES = {
    tpt: { level: 1.35, waves: ["sawtooth", "sawtooth"], detune: 6, cut: 1100, peak: 5200, q: 2.5, attack: 0.025, vib: 5.5 },
    asx: { waves: ["square", "sawtooth"], detune: 4, cut: 1200, peak: 3400, q: 3, attack: 0.03, vib: 5 },
    tsx: { waves: ["sawtooth", "square"], detune: 5, cut: 900, peak: 2600, q: 3, attack: 0.035, vib: 4.8 },
    tb1: { waves: ["sawtooth", "sawtooth"], detune: 5, cut: 600, peak: 2200, q: 1.8, attack: 0.04, vib: 0 },
    tb2: { waves: ["sawtooth", "sawtooth"], detune: 5, cut: 550, peak: 1900, q: 1.8, attack: 0.045, vib: 0 },
    tba: { waves: ["triangle", "sawtooth"], detune: 3, cut: 380, peak: 900, q: 1.2, attack: 0.03, vib: 0 },
  };

  function makeNoise(ac) {
    const len = ac.sampleRate * 1.5;
    const buf = ac.createBuffer(1, len, ac.sampleRate);
    const d = buf.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
    return buf;
  }

  function ensure() {
    if (!ctx) {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      noise = makeNoise(ctx);
    }
    if (ctx.state === "suspended") ctx.resume();
    return ctx;
  }

  const hz = (m) => 440 * Math.pow(2, (m - 69) / 12);

  function wind(dest, id, t, dur, midi, vel, gain) {
    const v = VOICES[id] || VOICES.tpt;
    const amp = (vel / 127) * gain * 0.16 * (v.level || 1);
    const out = ctx.createGain();
    out.gain.setValueAtTime(0, t);
    out.gain.linearRampToValueAtTime(amp, t + v.attack);
    out.gain.setTargetAtTime(amp * 0.8, t + v.attack, 0.12);
    const end = t + Math.max(dur, 0.06);
    out.gain.setTargetAtTime(0, end, 0.04);
    const f = ctx.createBiquadFilter();
    f.type = "lowpass";
    f.Q.value = v.q;
    const bright = 0.5 + vel / 254;
    f.frequency.setValueAtTime(v.cut, t);
    f.frequency.linearRampToValueAtTime(v.peak * bright, t + v.attack * 1.6);
    f.frequency.setTargetAtTime(v.cut + (v.peak - v.cut) * 0.45, t + v.attack * 2, 0.15);
    f.connect(out);
    out.connect(dest);
    const stopAt = end + 0.3;
    v.waves.forEach((w, i) => {
      const o = ctx.createOscillator();
      o.type = w;
      o.frequency.value = hz(midi);
      o.detune.value = i ? v.detune : -v.detune;
      if (v.vib && dur > 0.35) {
        const lfo = ctx.createOscillator();
        const lg = ctx.createGain();
        lfo.frequency.value = v.vib;
        lg.gain.setValueAtTime(0, t);
        lg.gain.linearRampToValueAtTime(9, t + Math.min(dur, 0.6));
        lfo.connect(lg).connect(o.detune);
        lfo.start(t);
        lfo.stop(stopAt);
      }
      const g = ctx.createGain();
      g.gain.value = i ? 0.55 : 0.8;
      o.connect(g).connect(f);
      o.start(t);
      o.stop(stopAt);
    });
  }

  function noiseHit(dest, t, amp, type, freq, decay, q = 0.8) {
    const s = ctx.createBufferSource();
    s.buffer = noise;
    const f = ctx.createBiquadFilter();
    f.type = type;
    f.frequency.value = freq;
    f.Q.value = q;
    const g = ctx.createGain();
    g.gain.setValueAtTime(amp, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + decay);
    s.connect(f).connect(g).connect(dest);
    s.start(t, Math.random() * 0.5);
    s.stop(t + decay + 0.05);
  }

  function tone(dest, t, amp, f0, f1, decay, type = "sine") {
    const o = ctx.createOscillator();
    o.type = type;
    o.frequency.setValueAtTime(f0, t);
    o.frequency.exponentialRampToValueAtTime(f1, t + decay * 0.8);
    const g = ctx.createGain();
    g.gain.setValueAtTime(amp, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + decay);
    o.connect(g).connect(dest);
    o.start(t);
    o.stop(t + decay + 0.05);
  }

  function drum(dest, t, note, vel, gain) {
    const a = (vel / 127) * gain * 0.7;
    switch (note) {
      case 36: tone(dest, t, a * 1.2, 140, 42, 0.32); break;                       // бочка
      case 38: noiseHit(dest, t, a * 0.55, "highpass", 1200, 0.17); tone(dest, t, a * 0.4, 220, 160, 0.1, "triangle"); break;
      case 42: noiseHit(dest, t, a * 0.25, "highpass", 7500, 0.05); break;        // хай-хэт
      case 44: noiseHit(dest, t, a * 0.25, "highpass", 6500, 0.04); break;        // педаль
      case 46: noiseHit(dest, t, a * 0.35, "highpass", 7000, 0.3); break;
      case 51: noiseHit(dest, t, a * 0.22, "bandpass", 6500, 0.45, 1.2); tone(dest, t, a * 0.05, 3200, 3100, 0.4); break; // райд
      case 49: noiseHit(dest, t, a * 0.4, "highpass", 4500, 1.4); break;          // крэш
      case 48: tone(dest, t, a * 0.8, 190, 130, 0.25); break;
      case 43: tone(dest, t, a * 0.8, 120, 80, 0.3); break;
      default: noiseHit(dest, t, a * 0.3, "highpass", 3000, 0.1);
    }
  }

  // parts: [{id, role, gain, events:[[t,d,midi,vel]]}]
  function schedule(master, parts, t0) {
    for (const p of parts) {
      for (const [t, d, m, v] of p.events) {
        if (p.role === "drums") drum(master, t0 + t, m, v, p.gain);
        else wind(master, p.id, t0 + t, d, m, v, p.gain);
      }
    }
  }

  // Офлайн-рендер (без компрессора) — для проверки баланса и слышимости мелодии.
  // highpass > 0 — грубая «слуховая» коррекция: убираем суббас, который в RMS весит больше, чем слышен.
  async function render(parts, seconds, sampleRate = 22050, highpass = 0) {
    const saved = [ctx, noise];
    const off = new OfflineAudioContext(1, Math.ceil(seconds * sampleRate), sampleRate);
    ctx = off;
    noise = makeNoise(off);
    const master = off.createGain();
    if (highpass) {
      const hp = off.createBiquadFilter();
      hp.type = "highpass";
      hp.frequency.value = highpass;
      master.connect(hp).connect(off.destination);
    } else {
      master.connect(off.destination);
    }
    try {
      schedule(master, parts, 0);
    } finally {
      [ctx, noise] = saved;
    }
    const buf = await off.startRendering();
    return buf.getChannelData(0);
  }

  function play(parts, onEnd, totalSeconds) {
    stop();
    ensure();
    const master = ctx.createGain();
    master.gain.value = 0.9;
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -14;
    comp.ratio.value = 3;
    master.connect(comp).connect(ctx.destination);
    const t0 = ctx.currentTime + 0.12;
    schedule(master, parts, t0);
    const timer = setTimeout(() => { if (onEnd) onEnd(); }, (totalSeconds + 0.3) * 1000);
    session = { master, comp, t0, timer };
    return session;
  }

  function stop() {
    if (!session) return;
    clearTimeout(session.timer);
    const { master, comp } = session;
    try {
      master.gain.setTargetAtTime(0, ctx.currentTime, 0.02);
      setTimeout(() => { master.disconnect(); comp.disconnect(); }, 120);
    } catch (e) { /* ignore */ }
    session = null;
  }

  function position() {
    return session ? ctx.currentTime - session.t0 : null;
  }

  return { play, stop, position, render };
})();
