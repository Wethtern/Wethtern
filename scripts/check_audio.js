// Проверка слышимости мелодии на реальном звуке синтезатора интерфейса.
// Запуск: python -m arranger serve --no-browser --port 8765 &  затем  node scripts/check_audio.js
// Рендерит офлайн отдельно «мелодию» и «весь аккомпанемент» и сравнивает уровни (RMS)
// (после фильтра 150 Гц, приближённо к восприятию) в окнах по 50 мс, пока звучат ноты мелодии. Мелодия должна быть громче аккомпанемента.
const { chromium } = require("playwright");
const URL = process.env.ARRANGER_URL || "http://127.0.0.1:8765/";
const CASES = [
  ["«Сирена», полный состав", ["tpt", "asx", "tsx", "tb1", "tb2", "tba", "drs"]],
  ["«Сирена» без трубы", ["asx", "tsx", "tb1", "tb2", "tba", "drs"]],
];

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto(URL);
  await page.waitForSelector(".role.melody");
  let failed = false;
  for (const style of ["swing", "funk"]) {
    for (const [label, lineup] of CASES) {
      const r = await page.evaluate(async ({ style, lineup }) => {
        const res = await fetch("/api/arrange", { method: "POST", body: JSON.stringify({ style, lineup }) });
        const a = await res.json();
        const perf = a.performance;
        const mel = perf.parts.filter((p) => p.role === "melody");
        const acc = perf.parts.filter((p) => p.role !== "melody");
        const sr = 22050;
        const m = await Synth.render(mel, perf.totalSeconds, sr, 150);
        const x = await Synth.render(acc, perf.totalSeconds, sr, 150);
        const win = Math.round(0.05 * sr);
        const rms = (buf, i) => { let s = 0; for (let k = i; k < i + win && k < buf.length; k++) s += buf[k] * buf[k]; return Math.sqrt(s / win) + 1e-9; };
        const snr = [];
        for (const [t, d] of mel[0].events) {
          for (let tt = t; tt + 0.05 <= t + d; tt += 0.05) {
            const i = Math.round(tt * sr);
            snr.push(20 * Math.log10(rms(m, i) / rms(x, i)));
          }
        }
        snr.sort((p, q) => p - q);
        const pct = (q) => snr[Math.floor(q * (snr.length - 1))];
        return { melody: a.melodyPart, median: pct(0.5), p10: pct(0.1), min: snr[0], windows: snr.length };
      }, { style, lineup });
      const ok = r.median > 3 && r.p10 > 0;
      failed ||= !ok;
      console.log(`${ok ? "OK  " : "FAIL"} ${style.padEnd(5)} ${label.padEnd(26)} мелодия=${r.melody}  ` +
        `запас над аккомпанементом: медиана ${r.median.toFixed(1)} дБ, 10-й перцентиль ${r.p10.toFixed(1)} дБ, минимум ${r.min.toFixed(1)} дБ`);
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
