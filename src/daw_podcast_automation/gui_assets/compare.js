const versions = new Map();
let review;
let openRequest = 0;

function limited(promise, seconds, message) {
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), seconds * 1000);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

const pendingReviews = new Map();

async function readReview(path, latest = false) {
  const key = JSON.stringify([path, latest]);
  // El diálogo de macOS puede seguir abierto después del límite de la interfaz.
  if (!pendingReviews.has(key)) {
    pendingReviews.set(key, window.pywebview.api.read_review(path, latest)
      .finally(() => pendingReviews.delete(key)));
  }
  try {
    const data = await limited(pendingReviews.get(key), 20,
      "La lectura sigue pendiente. Comprueba el disco y si macOS pide acceso a la carpeta o al volumen extraíble. Después vuelve a intentarlo.");
    return structuredClone(data);
  } catch (error) {
    if (/PermissionError|Operation not permitted|Permission denied|Errno (1|13)\]/i.test(String(error))) {
      throw new Error("Acceso denegado. Revisa Opciones > Permisos y el acceso al volumen en Archivos y carpetas.");
    }
    throw error;
  }
}

function toMaster(data, original) {
  let time = original;
  for (const cut of data.cuts) {
    time -= Math.max(0, Math.min(original, cut.end) - cut.start);
  }
  return Math.max(0, Math.min(time, data.duration));
}

function toOriginal(data, edited) {
  let time = edited;
  for (const cut of data.cuts) {
    if (edited >= cut.at) time += cut.end - cut.start;
  }
  return Math.min(time, data.original);
}

function stamp(time) {
  const centiseconds = Math.round(time * 100);
  return clock(centiseconds / 100).replace(/^00:/, "") + "." + String(centiseconds % 100).padStart(2, "0");
}

function markerText(time, label, track) {
  const title = label === "Dialogo" ? "Diálogo" : label === "Musica" ? "Música" : label;
  return stamp(time) + "  " + title + (track ? " (" + track + ")" : "");
}

function referenceLane() {
  return [...versions.values()].find(item => item.reference);
}

async function openVersions(paths, replace = false, pin = false) {
  activateTab("compare");
  const status = byId("compare-status");
  const request = ++openRequest;
  status.textContent = "Leyendo revisiones…";
  try {
    if (paths.length > 3 || ((replace || pin) && paths.length !== 1)) {
      throw new Error("Abre hasta dos versiones y una referencia sin cortes. Para sustituir, elige solo una.");
    }
    const items = await Promise.all(paths.map(path => readReview(path)));
    if (request !== openRequest) return;
    if (items.some(item => !item.report)) throw new Error("Falta un máster. Genéralo primero desde Montaje.");
    if (pin) {
      items[0].reference = true;
      const current = [...versions.values()].filter(v => !v.reference);
      if (current[1] === review) current.reverse();
      showVersions([...current, items[0]]);
    } else showVersions(items, replace);
  } catch (error) {
    if (request !== openRequest) return;
    status.textContent = error.message || String(error);
    addLogLine(status.textContent, "error");
  }
}

function showVersions(items, replace = false, cursor = null) {
  const first = items[0];
  const previous = [...versions.values()].filter(item => !item.reference);
  const pinned = referenceLane();
  if (items.length === 1 && previous.length && !first.reference) {
    const current = review.reference ? previous[0] : review;
    if (replace) items = previous.map(v => v === current ? first : v);
    else if (current.timeline === first.timeline && first.report !== current.report) items = [current, first];
  }
  if (items.length === 3 && !items.some(item => item.reference)) {
    const continuous = items.filter(item => !item.qc.cuts?.length);
    const ref = continuous.find(item => item.version === "V") || (continuous.length === 1 && continuous[0]);
    if (!ref) throw new Error("La tercera pista debe ser una referencia sin cortes. Usa Añadir referencia.");
    ref.reference = true;
  }
  if (pinned && pinned.timeline === first.timeline && items.length <= 2 &&
      !items.some(item => item.reference || item.report === pinned.report)) items = [...items, pinned];
  if (items.some(item => item.timeline !== first.timeline)) {
    throw new Error("El montaje de origen no coincide. Elige revisiones con el mismo reloj original.");
  }
  if (new Set(items.map(item => item.report)).size !== items.length) throw new Error("Elige másteres distintos.");
  const ref = items.find(item => item.reference);
  if (ref && (ref.qc.cuts?.length || Math.abs(ref.original - ref.duration) > .05)) {
    throw new Error("Elige como referencia una revisión continua sin cortes.");
  }
  const main = items.filter(item => !item.reference);
  if (!main.length && ref) {
    ref.reference = false;
    return showVersions([ref], false, cursor);
  }
  if (main.length > 2 || items.length - main.length > 1) throw new Error("Usa dos versiones y una sola referencia.");
  ++openRequest;
  const anchor = cursor ?? (review?.timeline === first.timeline ? Number(byId("seek").value) : 0);
  versions.clear();
  items.forEach(item => {
    item.cuts = item.qc.cuts || [];
    item.tag = item.version || item.delivery?.split("/").pop().match(/ - ([A-Z]) - /)?.[1];
  });
  const named = main.every(item => /^[A-Z]$/.test(item.tag) && (!ref || item.tag !== "V")) &&
    new Set(main.map(item => item.tag)).size === main.length;
  if (named) main.sort((a, b) => a.tag.localeCompare(b.tag));
  else if (!replace) main.sort((a, b) => a.cuts.length - b.cuts.length);
  items = ref ? [...main, ref] : main;
  items.forEach((item, i) => {
    item.letter = item.reference ? "V" : named ? item.tag : i ? "B" : "A";
    item.color = item.reference ? "#f3bb84" : i ? "#64e5bd" : "#80bcff";
    versions.set(item.report, item);
  });
  activateTab("compare");
  feedback();
  byId("review-info").hidden = false;
  byId("compare-status").textContent = "";
  byId("pick-reference").hidden = !main.length;
  byId("pick-reference").textContent = ref ? "Quitar referencia" : "Añadir referencia";
  byId("pick-versions").textContent = main.length === 1 ? "Añadir versión" : "Abrir revisiones";
  byId("review-title").textContent = first.name;
  byId("seek").max = first.original;
  byId("seek").value = anchor;
  if (playing) pausePlayback();
  resetTimeline(first);
  byId("recent-items").replaceChildren(...items.map(lane));
  loadLevels(items);
  selectVersion(first);
}

function lane(data) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "lane";
  button.classList.toggle("reference-lane", !!data.reference);
  button.innerHTML = '<div class="lane-label"><b></b><div><strong></strong><span></span></div></div>' +
    '<div class="wave"><canvas width="2400" height="156" aria-hidden="true"></canvas><span role="status">Leyendo onda…</span></div>';
  button.querySelector("b").textContent = data.letter;
  button.style.setProperty("--trace", data.color);
  const summary = data.cuts.length ? data.cuts.length + (data.cuts.length === 1 ? " corte" : " cortes") : "Sin cortes";
  const claps = data.cuts.filter(c => c.reason === "clap");
  const fixed = claps.length && claps.every(c =>
    Math.abs(Math.abs((c.start === 0 ? c.end : c.start) - c.clap_seconds) - .18) < .001);
  const title = data.reference ? "Video sin cortes" :
    data.caption || (fixed ? "Margen fijo: 180 ms" : "");
  button.querySelector("strong").textContent = title || clock(data.duration) + " (" + summary + ")";
  if (title) {
    const time = document.createElement("small");
    time.textContent = clock(data.duration) + (data.reference ? " / Referencia" : " / " + summary);
    button.querySelector("strong").after(time);
  }
  button.querySelector(".lane-label span").textContent = data.level + " LUFS / " + data.peak + " dBTP";
  button.title = data.delivery || data.report;
  const wave = button.querySelector(".wave");
  bindSelection(wave, data);
  button.onclick = event => {
    if (event.detail && wave.dataset.dragged) return;
    const rect = wave.getBoundingClientRect();
    const position = event.detail && event.clientX >= rect.left
      ? pointerTime(event, wave) : null;
    selectVersion(data, position);
  };
  data.button = button;
  drawWaveform(data, wave);
  return button;
}

async function drawWaveform(data, wave) {
  const label = wave.querySelector("span");
  try {
    data.peaks ||= await limited(window.pywebview.api.review_waveform(data.report), 180,
      "La onda tardó demasiado. Vuelve a abrir la revisión.");
    paintWave(data, wave);
    const canvas = wave.querySelector("canvas");
    label.hidden = true;
    canvas.dataset.ready = "true";
  } catch (error) {
    label.textContent = error.message || "Onda no disponible";
    addLogLine(label.textContent, "error");
  }
}

let playing = false;
let source = "master";
let playbackQueue = Promise.resolve();
let generation = 0;
let pollTimer;
let changes = [];
let focusedChange = -1;
let sampleRequest = 0;

function updatePosition(original) {
  const pos = Math.max(0, Math.min(review.original, original));
  const edited = toMaster(review, pos);
  byId("seek").value = pos;
  drawCursor(pos);
  byId("cursor").textContent = clock(edited);
  byId("original-clock").textContent = stamp(pos);
  meterPosition(pos);
  byId("seek").setAttribute("aria-valuetext", "Original " + stamp(pos) + ", " + review.letter + " " + stamp(edited));
  const index = changes.findIndex(change => pos >= change.start - 3.01 && pos <= change.end + 1);
  if (focusedChange !== index) {
    focusedChange = index;
    for (const [i, row] of [...byId("cut-list").children].entries()) {
      row.setAttribute("aria-current", String(index === i));
      byId("change-flags").children[i].setAttribute("aria-current", String(index === i));
    }
  }
}

function showPlay(active) {
  playing = active;
  const label = active ? "Pausar" : "Reproducir";
  const button = byId("play");
  button.title = label + " (espacio)";
  button.setAttribute("aria-label", label);
  button.classList.toggle("on", active);
  button.querySelector("path").setAttribute("d", active ? "M6 4h4v16H6zM14 4h4v16h-4z" : "M6 4v16l14-8z");
}

function command(action, args = {}) {
  const pending = playbackQueue.then(() => window.pywebview.api.playback({action, ...args}));
  playbackQueue = pending.catch(() => {});
  return pending;
}

function statusText(text) {
  byId("listen-label").textContent = text;
}

function transportError(error) {
  clearTimeout(pollTimer);
  showPlay(false);
  statusText(error.message || String(error));
  addLogLine(byId("listen-label").textContent, "error");
}

async function follow(token) {
  if (token !== generation || !playing) return;
  try {
    const info = await command("status");
    if (token !== generation) return;
    const pos = toOriginal(review, info.position);
    if (viewFraction(pos) > 1 && viewFraction(Number(byId("seek").value)) <= 1) revealTime(pos);
    updatePosition(pos);
    if (info.playing) pollTimer = setTimeout(() => follow(token), 120);
    else showPlay(false);
  } catch (error) {
    if (token === generation) transportError(error);
  }
}

function stopSample() {
  ++sampleRequest;
  const audio = byId("player");
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
}

function pausePlayback() {
  clearTimeout(pollTimer);
  const token = ++generation;
  showPlay(false);
  stopSample();
  return command("pause").then(info => {
    if (review && token === generation && info.duration) updatePosition(toOriginal(review, info.position));
  }).catch(error => {
    if (token === generation) transportError(error);
  });
}

async function cue(position, start = playing) {
  clearTimeout(pollTimer);
  const token = ++generation;
  stopSample();
  revealTime(position);
  updatePosition(position);
  showPlay(start);
  const seconds = toMaster(review, Number(byId("seek").value));
  statusText("Cargando audio…");
  try {
    const info = await command("load", {report: review.report, source, seconds, autoplay: start});
    if (token !== generation) return;
    const keys = [...versions.values()].map(item => item.letter).join(", ");
    statusText((source === "master" ? "Máster completo" : "Mezcla sin procesar") +
      (versions.size > 1 ? ". Pulsa " + keys + " para cambiar de versión." : ""));
    if (!start) return;
    if (byId("panel-compare").hidden) return pausePlayback();
    showPlay(info.playing);
    if (info.playing) follow(token);
  } catch (error) {
    if (token === generation) transportError(error);
  }
}

function togglePlayback() {
  if (playing) return pausePlayback();
  const t = Number(byId("seek").value);
  return cue(toMaster(review, t) >= review.duration - 0.02 ? 0 : t, true);
}

function switchSource(key) {
  source = key;
  byId("listen-master").setAttribute("aria-pressed", String(key === "master"));
  byId("listen-before").setAttribute("aria-pressed", String(key === "before"));
  return cue(Number(byId("seek").value));
}

function goToChange(index) {
  if (!changes.length) return;
  const change = changes[(index + changes.length) % changes.length];
  const t = change.start;
  const context = Math.max(0, toMaster(review, t) - (change.context || 3));
  cue(toOriginal(review, context));
}

function showChanges() {
  focusedChange = -1;
  changes = [];
  for (const item of versions.values()) {
    for (const c of item.cuts) {
      const match = changes.find(x => x.start === c.start && x.end === c.end);
      if (match) match.version += " y " + item.letter;
      else changes.push({...c, version: item.letter});
    }
  }
  changes.sort((a, b) => a.start - b.start);
  const hasCuts = changes.length > 0;
  if (!hasCuts) {
    changes = (review.qc.quiet_ranges || []).map(([start, end]) => ({start, end, reason: "pause", version: review.letter}));
  }
  for (const gap of review.qc.pause_review || []) {
    const change = changes.find(c => ["silence", "pause"].includes(c.reason) &&
      c.start >= gap.start && c.end <= gap.end);
    if (change) change.context = change.start - gap.listen_from;
    else changes.push({...gap, context: gap.start - gap.listen_from, reason: "pause", version: review.letter});
  }
  changes.sort((a, b) => a.start - b.start);
  const total = review.cuts.reduce((sum, c) => sum + c.end - c.start, 0);
  byId("delta").textContent = review.letter + (total ? ": " + total.toFixed(2) + " s menos" : ": sin cortes");
  byId("cut-title").textContent = hasCuts ? "Cortes en el montaje original"
    : changes.length ? "Pausas sin recortar" : "Sin cortes ni pausas largas";
  for (const id of ["next-cut", "previous-cut"]) byId(id).disabled = !changes.length;
  const flags = byId("change-flags");
  flags.replaceChildren();
  byId("cut-list").replaceChildren(...changes.map((c, i) => {
    const row = document.createElement("button");
    const kind = {clap: "Palmada", manual: "Manual", silence: "Silencio", pause: "Pausa", technical: "Pausa técnica"}[c.reason] || "Corte";
    row.innerHTML = "<b></b><time></time><span></span><strong></strong>";
    row.querySelector("b").textContent = i + 1;
    row.querySelector("time").textContent = stamp(c.start) + " a " + stamp(c.end);
    row.querySelector("span").textContent = kind + " (" + c.version + ")";
    row.querySelector("strong").textContent = (c.end - c.start).toFixed(2) + " s";
    row.title = Number.isFinite(c.clap_seconds) ? "Palmada " + stamp(c.clap_seconds)
      : c.context ? "Revisar el contexto desde " + stamp(c.start - c.context) : "Ir tres segundos antes de " + stamp(c.start);
    row.onclick = () => goToChange(i);
    const flag = document.createElement("button");
    flag.textContent = i + 1;
    flag.title = row.title;
    flag.setAttribute("aria-label", "Cambio " + (i + 1) + ". " + row.title);
    flag.dataset.at = c.start === 0 ? c.end : c.start;
    flag.onclick = row.onclick;
    flags.append(flag);
    return row;
  }));
}

function showSourcePeaks(data) {
  const audit = data.audit;
  const events = [...(data.qc.source_peaks || []), ...(audit?.events || [])].sort((a,b) => a.seconds-b.seconds);
  const list = byId("source-events");
  const detail = byId("source-detail");
  const status = byId("source-result");
  const missing = byId("source-missing");
  missing.hidden = !audit?.unresolved?.length;
  missing.replaceChildren(new Option("Sin ubicar en la mezcla", ""),
    ...(audit?.unresolved || []).map(p => new Option(markerText(p.source_seconds, p.track, "tiempo en la toma"), "")));
  detail.textContent = "";
  byId("source-title").textContent = "Picos en las tomas" + (events.length ? " (" + events.length + ")" : "");
  list.hidden = !events.length;
  list.replaceChildren(new Option("Ir a un pico de " + data.letter + "…", ""),
    ...events.map((p, i) => new Option(markerText(p.seconds, p.track, "canal " + p.channel), i)));
  list.onchange = () => {
    if (!list.value) return;
    const p = events[Number(list.value)];
    const longest = (1000 * p.longest_run / p.rate).toFixed(3);
    const local = p.master_peak_dbfs == null ? "silencio" : p.master_peak_dbfs.toFixed(2) + " dBFS";
    detail.textContent = p.samples + (p.samples === 1 ? " muestra" : " muestras") +
      " al límite en origen. Máximo consecutivo: " + longest + " ms. Pico del máster en 1 s: " + local +
      (p.correlation == null ? "." : ". Coincidencia estimada por audio.");
    cue(toOriginal(data, Math.max(0, p.seconds - 2)));
  };
  if (byId("check-sources").disabled) return;
  status.textContent = audit ? "Proyecto de Logic: " + audit.files + " archivos, " + audit.events.length +
    " coincidencias en " + data.letter + ". En cortes: " + (audit.removed || 0) +
    ". Sin ubicar: " + audit.unmatched + ". Sin leer: " + audit.unreadable +
    (audit.partial ? ". Análisis parcial por exceso de picos." : ".") :
    "Para comprobar un bounce estéreo, añade la referencia sin cortes y elige su proyecto de Logic. No se modificará el audio.";
}

async function checkSources() {
  const button = byId("check-sources");
  const items = [...versions.values()];
  if (!items.some(item => !item.cuts.length)) {
    byId("source-result").textContent = "Añade una referencia sin cortes y vuelve a intentarlo.";
    return;
  }
  button.disabled = true;
  let error;
  try {
    const project = await window.pywebview.api.pick_logic_project();
    if (!project) return;
    byId("source-result").textContent = "Buscando coincidencias en la referencia continua…";
    const results = await window.pywebview.api.audit_sources(project, items.map(item => item.report));
    items.forEach((item, i) => { item.audit = results[i]; });
  } catch (e) {
    error = e;
  } finally {
    button.disabled = false;
    if (review) showSourcePeaks(review);
    if (error && items.includes(review)) byId("source-result").textContent = error.message || String(error);
  }
}

function selectVersion(data, position = null) {
  review = data;
  showSourcePeaks(data);
  byId("replace-version").hidden = !!data.reference || versions.size - Number(!!referenceLane()) < 2;
  byId("edit-toggle").hidden = !!data.reference;
  if (data.reference) {
    byId("edit-panel").hidden = true;
    byId("edit-toggle").setAttribute("aria-expanded", "false");
  }
  const peaks = (data.qc.pre_limiter_peaks || []).filter(p => !inCut(data,p.seconds))
    .sort((a,b) => b.dbfs - a.dbfs);
  const maximum = data.qc.max_retained_block_peak;
  if (!peaks.length && maximum && !inCut(data, maximum.seconds)) peaks.push(maximum);
  const list = byId("peak-list");
  list.hidden = !peaks.length;
  const label = peaks.length ? "Antes del limitador: " + peaks[0].dbfs.toFixed(2) + " dBFS" : "";
  list.replaceChildren(new Option(label, ""),
    ...peaks.map(p => new Option(stamp(toMaster(data, p.seconds)) + " / " + p.dbfs.toFixed(1) + " dBFS", p.seconds)));
  list.onchange = () => {
    if (list.value) cue(Math.max(0, Number(list.value) - 2));
    list.selectedIndex = 0;
  };
  const preset = {natural: "natural", balanced: "equilibrada", intensive: "intensiva",
    segments: "por segmentos", off: "desactivada"};
  byId("review-level").textContent = "Versión " + data.letter + ": " + data.tracks + " pistas" +
    (data.instruments.length ? " con " + data.instruments.join(", ") : "") +
    (preset[data.intensity] ? ". Nivelación " + preset[data.intensity] + "." : ".") +
    (data.qc.bus_trim_mode === "auto" ? " Ajuste de suma automático: " + data.qc.bus_trim_db + " dB." :
      data.qc.bus_trim_db ? " Ajuste de suma: " + data.qc.bus_trim_db + " dB." : "");
  for (const item of versions.values()) item.button.setAttribute("aria-pressed", String(data === item));
  byId("replace-version").textContent = "Sustituir " + data.letter;
  byId("edition").textContent = data.letter;
  byId("full-time").textContent = "/ " + clock(data.duration);
  byId("review-name").textContent = (data.delivery || data.folder).split("/").pop();
  byId("review-warning").textContent = (data.qc.warnings || []).join(" ");
  byId("open-delivery").hidden = !data.delivery;
  const markers = byId("markers");
  markers.replaceChildren(new Option("Ir a un marcador…", ""), ...data.markers.map(([t, label, track]) =>
    new Option(markerText(t, label, track), t)));
  byId("marker-title").textContent = data.markers.length + " marcadores de " + data.letter;
  showChanges();
  paintTimeline();
  return cue(position ?? Number(byId("seek").value));
}

async function sample(key) {
  const t = Number(byId("seek").value);
  await pausePlayback();
  const request = ++sampleRequest;
  const player = byId("player");
  const seconds = Math.max(0, Math.min(review.duration - 0.1, toMaster(review, t)));
  try {
    const pair = await limited(window.pywebview.api.audition(review.report, seconds), 40,
      "No se pudo preparar el fragmento a tiempo.");
    if (request !== sampleRequest || byId("panel-compare").hidden || !byId("excerpt").open) return;
    player.src = "data:audio/wav;base64," + pair[key];
    await player.play();
  } catch (error) {
    if (request === sampleRequest) transportError(error);
  }
}

function bindCompare() {
  byId("check-sources").onclick = checkSources;
  byId("pick-reference").onclick = async () => {
    if (referenceLane()) {
      const keep = [...versions.values()].filter(v => !v.reference);
      if (keep.length === 2 && keep[1] === review) keep.reverse();
      const anchor = Number(byId("seek").value);
      versions.delete(referenceLane().report);
      review = keep[0];
      showVersions(keep, false, anchor);
      return;
    }
    const path = await window.pywebview.api.pick_review_project(false);
    if (path) await openVersions([path], false, true);
  };
  for (const id of ["pick-versions", "replace-version"]) {
    byId(id).onclick = async () => {
      const paths = await window.pywebview.api.pick_review_project(true);
      if (paths.length) await openVersions(paths, id === "replace-version");
    };
  }
  bindTimeline();
  byId("markers").onchange = event => {
    if (event.target.value) cue(toOriginal(review, Math.max(0, Number(event.target.value) - 3)));
  };
  byId("play").onclick = togglePlayback;
  byId("restart").onclick = () => cue(0);
  byId("previous-cut").onclick = () => {
    const t = Number(byId("seek").value);
    const i = changes.findLastIndex(c => c.start < t - 0.1);
    goToChange(focusedChange >= 0 ? focusedChange - 1 : i);
  };
  byId("next-cut").onclick = () => {
    const i = changes.findIndex(c => c.start > Number(byId("seek").value) + 0.1);
    goToChange(focusedChange >= 0 ? focusedChange + 1 : Math.max(0, i));
  };
  byId("volume").oninput = e => command("volume", {volume: Number(e.target.value)}).catch(transportError);
  byId("listen-before").onclick = () => switchSource("before");
  byId("listen-master").onclick = () => switchSource("master");
  byId("sample-master").onclick = () => sample("master");
  byId("sample-before").onclick = () => sample("before");
  byId("excerpt").ontoggle = event => { if (!event.target.open) stopSample(); };
  window.addEventListener("keydown", event => {
    if (!review || byId("sessions").open || byId("panel-compare").hidden || event.metaKey || event.ctrlKey || event.altKey ||
        !byId("app-menu").hidden || state.processRunning) return;
    const timeline = event.target.matches("#seek, #timeline-pan");
    if (event.target.closest("select,input,audio,summary,.app-options") &&
        !(timeline && event.code === "Space")) return;
    if (event.code === "Space" && !event.target.matches("button:focus-visible")) {
      event.preventDefault();
      if (!event.repeat) togglePlayback();
    } else if (!event.repeat) {
      const item = [...versions.values()].find(v => v.letter === event.key.toUpperCase());
      if (item) selectVersion(item);
    }
  });
  byId("show-render").onclick = () => window.pywebview.api.open_path(review.report.slice(0, review.report.lastIndexOf("/")));
}
