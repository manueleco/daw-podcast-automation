let meterRequest = 0;
let meterSeries = [];

function loadLevels(items) {
  const request = ++meterRequest;
  for (const item of items) {
    if (item.levels) continue;
    item.meterError = false;
    item.pending ||= limited(window.pywebview.api.review_levels(item.report), 240,
      "Tiempo agotado al medir LUFS. Vuelve a abrir la revisión.");
    item.pending.then(data => { item.levels = data; }).catch(error => {
      item.meterError = true;
      addLogLine("LUFS: " + error.message, "error");
    }).finally(() => {
      item.pending = null;
      if (request === meterRequest) refreshLevels();
    });
  }
}

function inCut(item, pos) {
  return item.cuts.some(c => c.start <= pos && pos < c.end);
}

function loudness(item, pos, key) {
  if (!item.levels || inCut(item, pos)) return null;
  const index = Math.floor(toMaster(item, pos) / item.levels.step);
  return item.levels[key][index] ?? null;
}

function comparableLevel(item, pos) {
  const level = loudness(item, pos, "master");
  if (level == null || level <= -70) return null;
  // La ventana EBU de tres segundos no debe mezclar ambos lados de un empalme.
  const end = Math.floor(toMaster(item, pos) / item.levels.step) * item.levels.step;
  return item.cuts.some(c => end - 3 < c.at && c.at <= end) ? null : level;
}

function rideAt(pos) {
  if (!review.levels || inCut(review, pos)) return null;
  const points = review.levels.lanes[byId("gain-track").selectedIndex]?.points;
  if (!points?.length || pos < points[0][0] || pos > points.at(-1)[0]) return 0;
  let left = 0, right = points.length - 1;
  while (left + 1 < right) {
    const mid = (left + right) >> 1;
    if (points[mid][0] <= pos) left = mid;
    else right = mid;
  }
  const [a, u] = points[left], [b, v] = points[right];
  return a === b ? v : u + (v-u) * (pos-a) / (b-a);
}

function meterPosition(pos) {
  for (const line of meterSeries) {
    const value = line.read(pos);
    line.label.textContent = value == null ? "–" : value <= -70 ? "< −70" :
      (line.delta && value > 0 ? "+" : "") + value.toFixed(1);
  }
  const gain = rideAt(pos);
  byId("gain-label").textContent = "Ganancia " + review.letter + ": " +
    (gain == null ? "–" : (gain > 0 ? "+" : "") + gain.toFixed(1) + " dB");
}

function plot(id, lines, bottom, top, target) {
  const area = byId(id);
  const canvas = area.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const {width, height} = canvas;
  const y = v => 4 + (height - 8) * (1 - (Math.min(top, Math.max(bottom, v)) - bottom) / (top - bottom));
  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 2;
  for (const c of review.cuts) {
    ctx.fillStyle = "#ffcc5540";
    ctx.fillRect(width*viewFraction(c.start), 0, Math.max(3, width*(c.end-c.start)/viewSpan()), height);
  }
  const step = top === 4 ? 2 : 6;
  for (const mark of [target-step, target, target+step]) {
    ctx.strokeStyle = mark === target ? "#ffcf69" : "#ffffff42";
    ctx.setLineDash(mark === target ? [14, 9] : []);
    ctx.beginPath();
    ctx.moveTo(0, y(mark));
    ctx.lineTo(width, y(mark));
    ctx.stroke();
  }
  ctx.setLineDash([]);
  for (const line of lines) {
    ctx.beginPath();
    ctx.strokeStyle = line.color;
    ctx.lineWidth = 3;
    ctx.lineJoin = "round";
    let move = true;
    const steps = Math.max(width, Math.ceil(viewSpan() * (id === "gain-chart" ? 8 : 2)));
    for (let i = 0; i <= steps; i++) {
      const v = line.read(viewTime(i / steps));
      if (v == null) { move = true; continue; }
      if (move) ctx.moveTo(i / steps * width, y(v));
      else ctx.lineTo(i / steps * width, y(v));
      move = false;
    }
    ctx.stroke();
  }
  area.onclick = e => {
    if (state.processRunning) return;
    cue(pointerTime(e, area));
  };
}

function refreshLevels() {
  const items = [...versions.values()];
  if (!review) return;
  const main = items.filter(item => !item.reference);
  const pcm = review.levels?.pcm;
  const qc = byId("pcm-status");
  const issue = pcm && (pcm.full_scale_samples || review.peak > review.ceiling);
  qc.classList.toggle("risk", !!issue);
  qc.textContent = pcm ? "Máster " + review.letter + (issue ? " / Revisar nivel" : " / Dentro del límite") +
    " / " + pcm.full_scale_samples + " muestras a escala máxima / " + review.peak + " dBTP" :
    (review.meterError ? "No se pudo comprobar el clipping" : "Comprobando clipping…");
  const status = byId("meter-status");
  status.textContent = items.some(item => item.pending && !item.levels) ? "Midiendo LUFS…" :
    items.some(item => item.meterError) ? "Medición incompleta. Ver Actividad" : "";
  status.hidden = !status.textContent;
  const pair = items.length === 2 ? items : main;
  const plotted = review.reference && items.length === 3 ? [review] : pair;
  meterSeries = plotted.map(item => ({
    color: item.color, title: "Máster " + item.letter, read: t => loudness(item, t, "master")
  }));
  const toggle = byId("difference");
  toggle.hidden = pair.length !== 2;
  const diff = !toggle.hidden && toggle.getAttribute("aria-pressed") === "true";
  toggle.onclick = () => {
    toggle.setAttribute("aria-pressed", String(!diff));
    refreshLevels();
  };
  if (diff) {
    meterSeries.push({delta: true, color: "#ffda85", title: pair[1].letter + " − " + pair[0].letter + " (LU)",
      read: t => {
        const a = comparableLevel(pair[0], t), b = comparableLevel(pair[1], t);
        return a == null || b == null ? null : b - a;
      }});
  } else {
    meterSeries.push({color: "#bdc7d7", title: "Sin procesar " + review.letter,
      read: t => loudness(review, t, "before")});
  }
  byId("level-values").replaceChildren(...meterSeries.map(line => {
    const row = document.createElement("div");
    row.style.color = line.color;
    row.textContent = line.title;
    line.label = document.createElement("b");
    row.append(line.label);
    return row;
  }));
  const target = review.levels?.target ?? (review.profile === "podcast-mono" ? -19 : -16);
  byId("level-target").textContent = diff ? "Escala: −4 a +4 LU" : "Objetivo integrado: " + target;
  if (diff) plot("level-chart", [meterSeries.at(-1)], -4, 4, 0);
  else plot("level-chart", [...meterSeries].sort((a, b) =>
    Number(a.color === review.color) - Number(b.color === review.color)), -54, -4, target);
  const select = byId("gain-track");
  const previous = select.value;
  const tracks = review.levels?.lanes ?? [];
  byId("gain-line").hidden = !tracks.length;
  select.replaceChildren(...tracks.map((t, i) => new Option((i+1) + ". " + t.name, i)));
  if (previous && tracks[previous]) select.value = previous;
  select.onchange = () => {
    plot("gain-chart", [{color: review.color, read: rideAt}], -8, 8, 0);
    meterPosition(Number(byId("seek").value));
  };
  select.onchange();
}
