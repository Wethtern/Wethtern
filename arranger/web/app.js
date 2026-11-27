"use strict";

const state = {
  config: null,
  style: "swing",
  lineup: [],
  chords: [],
  arrangement: null,
  muted: new Set(),
  playing: null, // {label, total}
};

const $ = (sel) => document.querySelector(sel);
const pretty = (s) => s.replace(/([A-G])b/g, "$1♭").replace(/#/g, "♯");

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  return r;
}

function payload() {
  return { style: state.style, lineup: state.lineup, chords: state.chords };
}

function showWarnings(list, isError) {
  const box = $("#warnings");
  box.hidden = !list.length;
  box.classList.toggle("error", !!isError);
  box.innerHTML = list.map((w) => `<div>${isError ? "⚠ " : "ℹ "}${w}</div>`).join("");
}

async function rearrange() {
  stopAll();
  const r = await api("/api/arrange", payload());
  const data = await r.json();
  document.querySelectorAll(".bar").forEach((b) => b.classList.remove("bad"));
  if (!data.ok) {
    state.arrangement = null;
    showWarnings([data.error], true);
    const m = [...data.error.matchAll(/Такт (\d+)/g)];
    m.forEach((x) => document.querySelector(`.bar[data-bar="${x[1] - 1}"]`)?.classList.add("bad"));
    renderLineup();
    return;
  }
  state.arrangement = data;
  showWarnings(data.warnings, false);
  renderLineup();
}

function roleOf(id) {
  return state.arrangement?.roles.find((r) => r.id === id);
}

function renderLineup() {
  const tb = $("#lineup");
  tb.innerHTML = "";
  for (const inst of state.config.instruments) {
    const on = state.lineup.includes(inst.id);
    const role = on ? roleOf(inst.id) : null;
    const tr = document.createElement("tr");
    tr.className = on ? "" : "off";
    tr.innerHTML = `
      <td><input type="checkbox" ${on ? "checked" : ""} aria-label="${inst.name}"></td>
      <td>${inst.name.replace(" in ", " <span class='trans'>in ").replace(/(B♭|E♭)$/, "$1</span>")}</td>
      <td>${role ? `<span class="role ${role.role}">${role.roleName}</span>` : "<span class='muted'>—</span>"}</td>
      <td><div class="actions">
        <button class="icon solo" ${role ? "" : "disabled"} title="Слушать только эту партию">▶ соло</button>
        <button class="icon mute" ${role ? "" : "disabled"} aria-pressed="${state.muted.has(inst.id)}" title="Заглушить в общем звучании">${state.muted.has(inst.id) ? "🔇" : "🔊"}</button>
      </div></td>
      <td><div class="actions">
        <button class="icon pdf" ${role ? "" : "disabled"}>PDF</button>
        <button class="icon xml" ${role ? "" : "disabled"}>MusicXML</button>
      </div></td>`;
    tr.querySelector("input").addEventListener("change", (e) => {
      if (e.target.checked) state.lineup.push(inst.id);
      else state.lineup = state.lineup.filter((x) => x !== inst.id);
      state.lineup = state.config.instruments.map((i) => i.id).filter((x) => state.lineup.includes(x));
      markPreset();
      rearrange();
    });
    tr.querySelector(".solo").addEventListener("click", () => playParts([inst.id], `соло: ${inst.name}`));
    tr.querySelector(".mute").addEventListener("click", () => {
      state.muted.has(inst.id) ? state.muted.delete(inst.id) : state.muted.add(inst.id);
      renderLineup();
    });
    tr.querySelector(".pdf").addEventListener("click", () => download("part-pdf", inst.id));
    tr.querySelector(".xml").addEventListener("click", () => download("part-xml", inst.id));
    tb.appendChild(tr);
  }
}

function renderPresets() {
  const box = $("#presets");
  box.innerHTML = "";
  for (const [key, p] of Object.entries(state.config.presets)) {
    const b = document.createElement("button");
    b.className = "small";
    b.dataset.preset = key;
    b.textContent = p.name;
    b.addEventListener("click", () => {
      state.lineup = [...p.lineup];
      markPreset();
      rearrange();
    });
    box.appendChild(b);
  }
  markPreset();
}

function markPreset() {
  document.querySelectorAll("[data-preset]").forEach((b) => {
    const p = state.config.presets[b.dataset.preset].lineup;
    b.setAttribute("aria-pressed", String(p.length === state.lineup.length && p.every((x) => state.lineup.includes(x))));
  });
}

function renderChords() {
  const box = $("#chords");
  box.innerHTML = "";
  state.chords.forEach((c, i) => {
    const reh = state.config.rehearsal[i + 1];
    const d = document.createElement("div");
    d.className = "bar";
    d.dataset.bar = i;
    d.innerHTML = `<div class="num"><span>${i + 1}</span>${reh ? `<span class="reh">${reh}</span>` : ""}</div>
      <input value="${pretty(c)}" list="chordList" spellcheck="false" aria-label="Аккорд такта ${i + 1}">
      <div class="mel" title="мелодия (концертный строй)">♪ ${state.config.melodyBars[i]}</div>`;
    const inp = d.querySelector("input");
    const commit = () => {
      // Пустое поле тоже фиксируем: сервер вернёт ошибку по такту, и экспорт не уйдёт со старым аккордом.
      const v = inp.value.trim().replace(/♭/g, "b").replace(/♯/g, "#");
      if (v !== state.chords[i]) {
        state.chords[i] = v;
        rearrange();
      }
    };
    inp.addEventListener("change", commit);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); });
    box.appendChild(d);
  });
  const roots = ["Bb", "Eb", "F", "C", "G", "D", "Ab", "A", "E", "Db"];
  const kinds = ["6", "maj7", "7", "m7", "m6", "9", "13", "7b9", "m7b5", "dim7", "7sus4"];
  $("#chordList").innerHTML = roots.flatMap((r) => kinds.map((k) => `<option value="${r}${k}">`)).join("");
}

function playParts(ids, label) {
  if (!state.arrangement) return;
  const perf = state.arrangement.performance;
  const parts = perf.parts.filter((p) => ids.includes(p.id));
  if (!parts.length) return;
  Synth.play(parts, stopAll, perf.totalSeconds);
  state.playing = { label, total: perf.totalSeconds };
  $("#status").textContent = `играет: ${label}`;
  requestAnimationFrame(tick);
}

function stopAll() {
  Synth.stop();
  state.playing = null;
  $("#status").textContent = "готово";
  $("#progressBar").style.width = "0";
  document.querySelectorAll(".bar.now").forEach((b) => b.classList.remove("now"));
}

function tick() {
  if (!state.playing || !state.arrangement) return;
  const pos = Synth.position();
  if (pos == null) return;
  const perf = state.arrangement.performance;
  const bars = perf.barSeconds;
  let bar = -1;
  for (let i = 0; i < bars.length - 1; i++) if (pos >= bars[i] && pos < bars[i + 1]) bar = i;
  document.querySelectorAll(".bar").forEach((b) => b.classList.toggle("now", Number(b.dataset.bar) === bar));
  $("#progressBar").style.width = `${Math.min(100, Math.max(0, (pos / bars[bars.length - 1]) * 100))}%`;
  requestAnimationFrame(tick);
}

async function download(kind, part) {
  if (!state.arrangement) {
    $("#status").textContent = "исправьте гармонию перед экспортом";
    return;
  }
  const q = new URLSearchParams({ kind });
  if (part) q.set("part", part);
  $("#status").textContent = "готовлю файл…";
  const r = await api(`/api/export?${q}`, payload());
  if (!r.ok) {
    const e = await r.json().catch(() => ({ error: r.statusText }));
    showWarnings([e.error], true);
    $("#status").textContent = "ошибка экспорта";
    return;
  }
  const blob = await r.blob();
  const cd = r.headers.get("Content-Disposition") || "";
  const name = (cd.match(/filename="([^"]+)"/) || [])[1] || "export";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  $("#status").textContent = `сохранено: ${name}`;
}

async function init() {
  state.config = await (await api("/api/config")).json();
  state.lineup = [...state.config.presets.sirena.lineup];
  state.chords = [...state.config.defaultChords];
  $("#title").textContent = state.config.title;
  $("#subtitle").textContent = `${state.config.subtitle} · B♭ мажор · 4/4`;
  document.querySelectorAll(".seg").forEach((b) => b.addEventListener("click", () => {
    state.style = b.dataset.style;
    document.querySelectorAll(".seg").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    rearrange();
  }));
  $("#playAll").addEventListener("click", () => {
    const ids = state.lineup.filter((id) => !state.muted.has(id));
    playParts(ids, state.muted.size ? "состав (с заглушёнными)" : "весь состав");
  });
  $("#stop").addEventListener("click", stopAll);
  $("#resetChords").addEventListener("click", () => {
    state.chords = [...state.config.defaultChords];
    renderChords();
    rearrange();
  });
  document.querySelectorAll("[data-export]").forEach((b) => b.addEventListener("click", () => download(b.dataset.export)));
  renderPresets();
  renderChords();
  await rearrange();
}

init();
