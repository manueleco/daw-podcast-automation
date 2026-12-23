const viewport = {zoom: 1, start: 0};
let claps = [];
let redraw;

function viewSpan() { return review.original / viewport.zoom; }
function viewTime(fraction) { return viewport.start + fraction * viewSpan(); }
function viewFraction(time) { return (time - viewport.start) / viewSpan(); }

function pointerTime(event, area) {
  const box = area.getBoundingClientRect();
  return viewTime(Math.max(0, Math.min(1, (event.clientX - box.left) / box.width)));
}

function resetTimeline(first) {
  cancelAnimationFrame(redraw);
  viewport.zoom = 1;
  viewport.start = 0;
  byId("edit-panel").hidden = true;
  byId("edit-toggle").setAttribute("aria-expanded", "false");
  byId("cut-in").value = byId("cut-out").value = "";
  byId("cut-mode").value = "remove";
  byId("protect-pauses").checked = true;
  claps = [];
  function mark(time) {
    if (Number.isFinite(time) && time >= 0 && time <= first.original &&
        !claps.some(at => Math.abs(at - time) < .04)) claps.push(time);
  }
  for (const item of versions.values()) {
    for (const cut of item.cuts) mark(cut.clap_seconds);
    for (const [t, label] of item.markers) {
      if (/^palmada/i.test(label)) mark(toOriginal(item, t));
    }
  }
  byId("clap-list").replaceChildren(...claps.sort((a,b) => a-b).map(time => {
    const button = document.createElement("button");
    button.textContent = stamp(time);
    button.title = "Ir a la palmada en " + stamp(time);
    button.setAttribute("aria-label", button.title);
    button.onclick = () => {
      const audible = referenceLane() || [...versions.values()].find(item => !inCut(item, time));
      selectVersion(audible || review, audible ? Math.max(0, time - 1) : time);
    };
    return button;
  }));
}

function drawCursor(pos) {
  const area = document.querySelector(".arrange");
  const x = viewFraction(pos);
  area.classList.toggle("offscreen", x < 0 || x > 1);
  area.style.setProperty("--cursor", x * 100 + "%");
}

function paintWave(data, wave) {
  const canvas = wave.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const middle = canvas.height / 2;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = data.color;
  const scale = data.peaks.length / data.duration;
  for (let x = 0; x < canvas.width; x++) {
    const t = viewTime((x + .5) / canvas.width);
    if (inCut(data, t)) continue;
    const seconds = toMaster(data, t);
    const half = viewSpan() / canvas.width / 2;
    const start = Math.max(0, Math.floor((seconds - half) * scale));
    const end = Math.min(data.peaks.length, Math.ceil((seconds + half) * scale));
    let peak = 0;
    for (let i = start; i < end; i++) peak = Math.max(peak, data.peaks[i]);
    const height = Math.max(1, peak / 1000 * middle);
    ctx.fillRect(x, middle - height, 1, height * 2);
  }
}

function paintTimeline() {
  if (!review) return;
  const {zoom, start} = viewport;
  byId("zoom-value").textContent = zoom + "×";
  byId("zoom-out").disabled = byId("zoom-reset").disabled = state.processRunning || zoom === 1;
  byId("zoom-in").disabled = state.processRunning || zoom >= 128;
  byId("pan-row").hidden = zoom === 1;
  const pan = byId("timeline-pan");
  pan.max = review.original - viewSpan();
  pan.value = start;
  pan.setAttribute("aria-valuetext", stamp(start) + " a " + stamp(viewTime(1)));
  byId("ruler").replaceChildren(...Array.from({length: 5}, (_, i) => {
    const mark = document.createElement("time");
    const t = viewTime(i / 4);
    mark.textContent = viewSpan() < 60 ? stamp(t) : clock(t).replace(/^00:/, "");
    return mark;
  }));
  placeFlags();
  for (const data of versions.values()) {
    const wave = data.button.querySelector(".wave");
    if (data.peaks) paintWave(data, wave);
    wave.querySelectorAll("i").forEach(i => i.remove());
    for (const item of data.reference ? [] : versions.values()) {
      for (const cut of item.cuts) {
        const a = Math.max(0, viewFraction(cut.start)), b = Math.min(1, viewFraction(cut.end));
        if (b <= a) continue;
        const flag = document.createElement("i");
        flag.title = item.letter + ": " + stamp(cut.start) + " a " + stamp(cut.end);
        if (item !== data) flag.className = "reference";
        flag.style.left = 100 * a + "%";
        flag.style.width = 100 * (b-a) + "%";
        wave.append(flag);
      }
    }
    for (const time of claps) {
      const line = document.createElement("i");
      line.className = "clap";
      line.title = "Palmada " + stamp(time);
      line.style.left = 100 * viewFraction(time) + "%";
      wave.append(line);
    }
  }
  drawCursor(Number(byId("seek").value));
  refreshLevels();
  paintSelection();
}

function placeFlags() {
  const flags = byId("change-flags");
  if (!review || !flags.clientWidth) return;
  const rightEdges = [];
  for (const button of flags.children) {
    const fraction = viewFraction(Number(button.dataset.at));
    button.hidden = fraction < 0 || fraction > 1;
    if (button.hidden) continue;
    const x = Math.max(14, Math.min(flags.clientWidth - 14, flags.clientWidth * fraction));
    let row = rightEdges.findIndex(right => right <= x - 16);
    if (row === -1) row = rightEdges.length;
    rightEdges[row] = x + 16;
    button.style.left = x + "px";
    button.style.top = (5 + row * 30) + "px";
  }
  flags.style.height = (34 + 30 * Math.max(0, rightEdges.length - 1)) + "px";
}

function setView(zoom, start) {
  if (!review || !Number.isFinite(zoom) || !Number.isFinite(start)) return;
  viewport.zoom = Math.max(1, Math.min(128, zoom));
  viewport.start = Math.max(0, Math.min(review.original - viewSpan(), start));
  cancelAnimationFrame(redraw);
  if (document.hidden) paintTimeline();
  else redraw = requestAnimationFrame(paintTimeline);
}

function revealTime(pos) {
  if (viewFraction(pos) < 0 || viewFraction(pos) > 1) setView(viewport.zoom, pos - viewSpan() / 2);
}

function readTime(id) {
  const value = byId(id).value.trim().replace(",", ".");
  if (!/^(?:\d+:){0,2}\d+(?:\.\d+)?$/.test(value)) return NaN;
  const units = value.split(":").map(Number);
  if (units.slice(1).some(x => x >= 60)) return NaN;
  const seconds = units.reduce((a,b) => 60*a + b, 0);
  return Math.abs(seconds - review.original) <= .005 ? review.original : seconds;
}

function selection() {
  const start = readTime("cut-in"), end = readTime("cut-out");
  const mode = byId("cut-mode").value;
  const keep = mode === "keep";
  if (mode === "sync" && !byId("cut-out").value.trim()) {
    return start > 0 && start < review.original ? {start, end: null} : null;
  }
  if (!(start >= 0 && end <= review.original && end > start)) return null;
  const selected = toMaster(review, end) - toMaster(review, start);
  const duration = keep ? selected : review.duration - selected;
  return {start, end, keep, duration};
}

function paintSelection() {
  const area = document.querySelector(".arrange");
  const editing = !byId("edit-panel").hidden;
  area.classList.toggle("editing", editing);
  const range = editing && selection();
  area.classList.toggle("selected", !!range);
  if (range) {
    area.style.setProperty("--in", 100 * viewFraction(range.start) + "%");
    area.style.setProperty("--out", 100 * viewFraction(range.end ?? review.original) + "%");
  }
  const mode = byId("cut-mode").value;
  const music = mode === "music", sync = mode === "sync";
  const valid = range && (music ? range.end - range.start >= 3 && range.end - range.start <= 900
    : sync ? range.start > 0 && (range.end === null || range.end < review.original)
    : range.duration >= 1 && range.duration < review.duration - .0001);
  byId("protect-label").hidden = !sync || !review.cuts.some(c => c.reason === "silence");
  byId("save-cut").textContent = music || sync ? "Exportar…" : "Crear versión";
  byId("mark-in").textContent = sync ? "Palmada inicial" : "Inicio aquí";
  byId("mark-out").textContent = sync ? "Palmada final" : "Fin aquí";
  byId("cut-out").placeholder = sync ? "Opcional" : "00:00.00";
  byId("save-cut").disabled = state.processRunning || !valid;
  const hint = byId("cut-hint");
  hint.classList.remove("error");
  if (music) hint.textContent = "Marca de 3 segundos a 15 minutos del original. Incluye la mezcla, la referencia, las pistas disponibles a 48 kHz y un XML para importar en Logic.";
  else if (sync) hint.textContent = "Confirma las palmadas en el original. Si no hay una al final, deja el segundo campo vacío. Se mantienen los cortes interiores manuales y técnicos.";
  else if (valid) hint.textContent = "Máster " + review.letter + " para plataformas: " + stamp(range.duration) +
    ". Se guarda aparte y se vuelven a medir los LUFS.";
  else if (range) hint.textContent = "La selección debe cambiar el audio y dejar al menos un segundo.";
  else hint.textContent = "Arrastra en la onda o marca dos tiempos del original (mm:ss.ss). El video y el máster anterior no cambian.";
}

function bindSelection(wave, data) {
  let drag;
  wave.onpointerdown = event => {
    delete wave.dataset.dragged;
    if (data.reference || state.processRunning || byId("edit-panel").hidden || event.button !== 0) return;
    if (review !== data) selectVersion(data);
    if (playing) pausePlayback();
    drag = {x: event.clientX, time: pointerTime(event, wave)};
    wave.setPointerCapture(event.pointerId);
  };
  wave.onpointermove = event => {
    if (!drag || (!wave.dataset.dragged && Math.abs(event.clientX - drag.x) < 3)) return;
    wave.dataset.dragged = "true";
    const time = pointerTime(event, wave);
    byId("cut-in").value = stamp(Math.min(drag.time, time));
    byId("cut-out").value = stamp(Math.max(drag.time, time));
    paintSelection();
  };
  wave.onpointerup = wave.onpointercancel = wave.onlostpointercapture = () => { drag = null; };
}

async function commitSelection() {
  const range = selection();
  if (review.reference || !range || state.processRunning || byId("save-cut").disabled) return;
  const base = review;
  const mode = byId("cut-mode").value;
  const exporting = mode === "music" || mode === "sync";
  const priorView = {...viewport};
  setProcessRunning(true);
  beginTransport(exporting ? "Preparando exportación local" : "Guardando recorte y midiendo LUFS", false);
  try {
    await pausePlayback();
    if (exporting) {
      const api = window.pywebview.api;
      const dest = await api.pick_output_folder();
      if (!dest) return endTransport("Exportación cancelada");
      beginTransport(mode === "sync" ? "Verificando palmadas, LUFS y picos" : "Alineando pistas y midiendo la mezcla", false);
      const result = await api.export_selection(base.report, referenceLane()?.report || "", dest,
        mode, range.start, range.end, byId("protect-pauses").checked);
      const hint = byId("cut-hint");
      hint.classList.remove("error");
      hint.textContent = result.summary + " Carpeta: " + result.folder;
      addLogLine(hint.textContent, "result");
      endTransport("Exportación guardada. " + result.summary);
      return;
    }
    const folder = await window.pywebview.api.cut_review(base.report, range.start, range.end, range.keep);
    addLogLine("Recorte guardado: " + folder, "result");
    const edited = await readReview(folder);
    source = "master";
    byId("listen-master").setAttribute("aria-pressed", "true");
    byId("listen-before").setAttribute("aria-pressed", "false");
    const at = range.keep ? range.start : Math.max(0, range.start - 2);
    showVersions([edited, base], false, at);
    setView(priorView.zoom, at - edited.original / priorView.zoom / 2);
    endTransport("Recorte guardado. Compara " + edited.letter + " con " + base.letter + ".");
  } catch (error) {
    const hint = byId("cut-hint");
    hint.classList.add("error");
    hint.textContent = error.message || String(error);
    addLogLine(hint.textContent, "error");
    endTransport("No se pudo completar la edición");
  } finally {
    setProcessRunning(false);
    if (base === review) {
      byId("save-cut").disabled = false;
      showChanges();
    } else {
      paintTimeline();
    }
  }
}

function bindTimeline() {
  new ResizeObserver(placeFlags).observe(byId("change-flags"));
  const cursor = () => Number(byId("seek").value);
  const zoomBy = factor => {
    const zoom = Math.max(1, Math.min(128, viewport.zoom * factor));
    const center = viewFraction(cursor()) < 0 || viewFraction(cursor()) > 1 ? viewTime(.5) : cursor();
    setView(zoom, center - review.original / zoom / 2);
  };
  byId("zoom-in").onclick = () => zoomBy(2);
  byId("zoom-out").onclick = () => zoomBy(.5);
  byId("zoom-reset").onclick = () => setView(1, 0);
  byId("timeline-pan").oninput = e => setView(viewport.zoom, Number(e.target.value));
  document.querySelector(".arrange").addEventListener("wheel", event => {
    if (state.processRunning || viewport.zoom <= 1) return;
    const dx = event.shiftKey && !event.deltaX ? event.deltaY : event.deltaX;
    if (!dx || (!event.shiftKey && Math.abs(dx) < Math.abs(event.deltaY))) return;
    event.preventDefault();
    setView(viewport.zoom, viewport.start + dx * viewSpan() / byId("ruler").clientWidth);
  }, {passive: false});

  const seek = byId("seek");
  seek.oninput = () => updatePosition(cursor());
  seek.onchange = () => cue(cursor());
  seek.onpointerdown = event => {
    if (event.button !== 0) return;
    event.preventDefault();
    const token = ++generation;
    clearTimeout(pollTimer);
    seek.setPointerCapture(event.pointerId);
    seek.onpointermove = e => updatePosition(pointerTime(e, seek));
    seek.onpointermove(event);
    const finish = e => {
      if (e.pointerId !== event.pointerId) return;
      if (e.type === "pointerup") seek.onpointermove(e);
      seek.onpointermove = null;
      seek.onpointerup = seek.onpointercancel = seek.onlostpointercapture = null;
      if (token === generation) cue(cursor());
    };
    seek.onpointerup = seek.onpointercancel = seek.onlostpointercapture = finish;
  };
  byId("edit-toggle").onclick = () => {
    const panel = byId("edit-panel");
    panel.hidden = !panel.hidden;
    byId("edit-toggle").setAttribute("aria-expanded", String(!panel.hidden));
    paintSelection();
  };
  for (const side of ["in", "out"]) {
    byId("mark-" + side).onclick = () => {
      byId("cut-" + side).value = stamp(cursor());
      paintSelection();
    };
    byId("cut-" + side).oninput = paintSelection;
  }
  byId("cut-mode").onchange = () => {
    const sync = byId("cut-mode").value === "sync";
    if (sync || byId("cut-out").placeholder === "Opcional") {
      const first = claps.filter(t => t < review.original / 2);
      const last = claps.filter(t => t > review.original / 2);
      byId("cut-in").value = sync && first.length === 1 ? stamp(first[0]) : "";
      byId("cut-out").value = sync && last.length === 1 ? stamp(last[0]) : "";
    }
    paintSelection();
  };
  byId("save-cut").onclick = commitSelection;
}
