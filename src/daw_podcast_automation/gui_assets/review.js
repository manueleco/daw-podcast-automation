const byId = id => document.getElementById(id);
const queue = new Set();
let arrangement;
let inspection = 0;

function feedback(message = "") {
  byId("feedback").hidden = !message;
  byId("feedback").textContent = message;
}

function displayError(error) {
  feedback(error.message || String(error));
  addLogLine(String(error), "error");
}

function clock(seconds) {
  return [seconds / 3600, seconds / 60 % 60, seconds % 60]
    .map(n => String(Math.floor(n)).padStart(2, "0")).join(":");
}

let instrumentPath = "";

function chooseInstrument(path) {
  instrumentPath = path;
  byId("instrument-name").textContent = path.split("/").pop();
  byId("instrument-settings").hidden = byId("clear-instrument").hidden = !path;
  byId("pick-instrument").textContent = path ? "Cambiar audio" : "Añadir audio";
  byId("instrument-start").value = byId("instrument-gain").value = "0";
}

function clearReview() {
  chooseInstrument("");
  setSessionCuts([]);
  byId("analysis-ready").textContent = "";
  byId("analysis-points").hidden = true;
  byId("analysis-markers").replaceChildren();
}

function invalidateTracks() {
  clearComparison();
  inspection++;
  arrangement = null;
  resetSync();
  byId("sync-panel").hidden = true;
  byId("track-list").replaceChildren();
  byId("logic-evidence").hidden = true;
  byId("logic-evidence").open = false;
  byId("mount-mutes").replaceChildren();
  byId("snapshot").hidden = true;
  byId("snapshot").replaceChildren();
  byId("track-summary").textContent = "Archivos e inicios";
  byId("track-hint").textContent = "Lee las tomas para revisar las posiciones antes de analizar.";
  byId("confirm-wrap").hidden = true;
  byId("confirm-placement").checked = false;
  els.reviewProjectPath.value = "";
  clearReview();
  feedback();
}

function applyAudioFolderPath(selected) {
  setCurrentSession(null);
  els.audioFolderPath.value = selected;
  els.audioConfigPath.value = "";
  els.audioProjectName.value = "";
  invalidateTracks();
  if (selected) inspectAudio();
}

function trackRow(track) {
  const row = document.createElement("div");
  row.className = "take";
  row.innerHTML = `
    <label class="take-name"><input type="checkbox" checked /><span><b></b><small></small></span></label>
    <label>Contenido<select>
      <option value="auto">Auto</option><option value="speech">Voz</option>
      <option value="music">Música</option><option value="sfx">Efectos</option>
      <option value="noise">Ruido</option><option value="other">Otro</option>
    </select></label>
    <label>Inicio (s)<input type="number" step="any" min="0" required /></label>
    <label>Nivel (dB)<input type="number" step="any" min="-96" max="24" required /></label>`;
  row.querySelector("b").textContent = track.name;
  row.title = track.path;
  row.querySelector("small").textContent = clock(track.duration_seconds) + " (" + track.position_source + ")";
  const [enabled, role, start, gain] = row.querySelectorAll("input, select");
  enabled.checked = track.enabled !== false;
  row.classList.toggle("excluded", !enabled.checked);
  role.value = track.role;
  start.value = track.offset_seconds;
  gain.value = track.gain_db;
  row.oninput = () => {
    clearComparison();
    resetSync();
    track.enabled = enabled.checked;
    track.role = role.value;
    track.offset_seconds = start.valueAsNumber;
    track.gain_db = gain.valueAsNumber;
    arrangement.edited = true;
    byId("confirm-placement").checked = false;
    row.classList.toggle("excluded", !enabled.checked);
    els.reviewProjectPath.value = "";
    clearReview();
    feedback("Vuelve a analizar el montaje para incluir tus cambios.");
  };
  return row;
}

async function inspectAudio() {
  invalidateTracks();
  const token = inspection;
  byId("track-hint").textContent = "Leyendo duración y tiempos de grabación…";
  try {
    const data = await window.pywebview.api.inspect_audio(els.audioFolderPath.value.trim(), els.audioConfigPath.value.trim());
    if (token !== inspection) return;
    displayArrangement(data);
    if (state.processRunning) setProcessRunning(true);
  } catch (error) {
    if (token !== inspection) return;
    byId("track-hint").textContent = "No se pudieron leer las tomas.";
    displayError(error);
  }
}

function displayArrangement(data) {
  arrangement = data;
  byId("sync-panel").hidden = false;
  if (data.logic) {
    mutePanel("mount-mutes", els.audioFolderPath);
    byId("logic-evidence").hidden = false;
    byId("variant").textContent = "Revisar muteos de Logic: " + (data.logic.name || data.logic.project);
  }
  byId("track-summary").textContent = data.tracks.length + " archivos (" + clock(data.duration_seconds) + ")";
  if (data.warning) byId("track-summary").textContent = data.tracks.length + " archivos por revisar";
  byId("track-hint").textContent = data.warning || "Verifica los inicios. Usa Voz solo si el micrófono se dedicó al diálogo. Auto es más conservador.";
  byId("confirm-wrap").hidden = !data.warning;
  byId("track-list").replaceChildren(...data.tracks.map(trackRow));
}

async function loadReview(preserveMix = false) {
  const path = els.reviewProjectPath.value.trim();
  if (preserveMix !== true) clearReview();
  if (!path) return;
  try {
    const data = await readReview(path, true);
    if (path !== els.reviewProjectPath.value.trim()) return;
    els.profileSelect.value = data.profile;
    els.reviewProjectPath.value = data.folder;
    byId("analysis-ready").textContent = data.tracks + " pistas (" + clock(data.duration) + "). " +
      (data.report ? "Máster disponible en Comparar." : "Listo para generar el máster.");
    if (data.report) {
      if (preserveMix !== true) {
        setSessionCuts((data.qc.cuts || []).filter(c => c.reason === "manual")
          .map(c => [c.start, c.end]));
      }
      showVersions([data]);
    } else {
      byId("analysis-points").hidden = !data.markers.length;
      byId("analysis-markers").replaceChildren(...data.markers.map(([time, label, track]) =>
        new Option(markerText(time, label, track))));
    }
  } catch (error) {
    displayError(error);
  }
}

function renderOptions() {
  return {profile: els.profileSelect.value, process: byId("process-voice").checked, stems: byId("export-stems").checked,
    intensity: byId("intensity").value, video: byId("video-master").checked,
    project_bounce: byId("project-bounce").checked, shorten: byId("shorten").checked};
}

async function runAudio(action, payload) {
  feedback();
  setProcessRunning(true);
  beginTransport("Preparando audio", false);
  addLogLine("Iniciando " + action + "…", "stage");
  try {
    await window.pywebview.api[action](payload);
  } catch (error) {
    setProcessRunning(false);
    endTransport("No se pudo iniciar");
    activateTab("audio-folder");
    displayError(error);
  }
}

function showQueue() {
  byId("queue").replaceChildren(...Array.from(queue, path => {
    const li = document.createElement("li");
    li.textContent = path + " ";
    const remove = document.createElement("button");
    remove.textContent = "Quitar";
    remove.onclick = () => { queue.delete(path); showQueue(); };
    li.append(remove);
    return li;
  }));
}

function mutePanel(id, path) {
  const panel = byId(id);
  const heading = document.createElement("div");
  heading.className = "card-head";
  heading.innerHTML = '<h3>Mute y solo</h3><button type="button" class="soft-button">Leer pistas de Logic</button>';
  const button = heading.querySelector("button");
  const hint = document.createElement("p");
  hint.className = "helper-copy";
  hint.setAttribute("role", "status");
  hint.textContent = "Abre el proyecto en Logic y muestra los botones M y S. La consulta no modifica la sesión.";
  const list = document.createElement("ul");
  list.className = "logic-rows";
  const counts = document.createElement("p");
  counts.className = "logic-counts";
  panel.replaceChildren(heading, hint, counts, list);
  button.onclick = async () => {
    const source = path.value.trim();
    list.replaceChildren();
    counts.textContent = "";
    button.disabled = true;
    hint.textContent = "Consultando las cabeceras visibles de Logic…";
    try {
      const result = await limited(window.pywebview.api.logic_tracks(source), 20, "Logic no respondió a tiempo.");
      if (source !== path.value.trim()) return;
      const tracks = result.tracks;
      if (tracks.length) {
        const totals = key => tracks.filter(t => t[key] === true).length;
        const unknown = tracks.filter(t => t.mute === null || t.solo === null).length;
        counts.textContent = tracks.length + " cabeceras. M activo: " + totals("mute") + ", S activo: " +
          totals("solo") + (unknown ? ". Lecturas incompletas: " + unknown : "");
      }
      hint.textContent = result.window + ". " +
        (result.matched ? "Proyecto coincidente." : "Ruta sin verificar. Confirma la ventana.") +
        (result.partial ? " Lectura parcial." : "") +
        (tracks.length ? " Confirma la alternativa y los muteos por región. Ninguna toma se excluye automáticamente."
          : " No hay controles legibles. Muestra las cabeceras M y S o verifica las pistas manualmente.");
      for (const track of tracks) {
        const row = document.createElement("li");
        const name = document.createElement("strong");
        name.textContent = track.name;
        row.append(name);
        for (const [label, value] of [["Mute", track.mute], ["Solo", track.solo]]) {
          const tag = document.createElement("span");
          tag.textContent = label + ": " + (value === null ? "sin dato" : value ? "sí" : "no");
          if (value) tag.className = "engaged";
          row.append(tag);
        }
        list.append(row);
      }
    } catch (error) {
      hint.textContent = error.message || String(error);
      addLogLine(hint.textContent, "error");
    } finally {
      button.disabled = state.processRunning;
    }
  };
}

let syncRequest = 0;
function resetSync() {
  ++syncRequest;
  byId("sync-status").textContent = "";
  byId("sync-range").hidden = true;
  byId("sync-apply").checked = false;
  byId("sync-search").disabled = state.processRunning;
}

async function findMarks() {
  resetSync();
  const request = syncRequest;
  const active = arrangement.tracks.filter(t => t.enabled !== false);
  const status = byId("sync-status");
  if (!active.length || active.some(t => t.offset_seconds !== 0)) {
    status.textContent = "Selecciona tomas alineadas desde el segundo cero.";
    return;
  }
  byId("sync-search").disabled = true;
  status.textContent = "Buscando posibles palmadas…";
  try {
    const marks = await window.pywebview.api.find_sync_marks(els.audioFolderPath.value.trim(),
      els.audioConfigPath.value.trim(), active.map(t => t.id));
    if (request !== syncRequest) return;
    const describe = t => t == null ? "sin detectar" : stamp(t);
    status.textContent = "Inicio: " + describe(marks.start) + ". Final: " + describe(marks.end) +
      ". Revisa la propuesta antes de aplicarla. Un golpe puede ser música.";
    const first = byId("sync-start"), last = byId("sync-end");
    first.max = last.max = marks.duration_seconds;
    first.value = Math.max(active[0].trim_start_seconds, marks.cut_start ?? 0);
    last.value = Math.min(active[0].trim_end_seconds, marks.cut_end ?? marks.duration_seconds);
    if ((marks.start != null && marks.cut_start == null) || (marks.end != null && marks.cut_end == null)) {
      status.textContent += " Sin pausa segura, se conserva ese extremo.";
    }
    byId("sync-range").hidden = false;
  } catch (error) {
    if (request === syncRequest) status.textContent = error.message || String(error);
  } finally {
    if (request === syncRequest) byId("sync-search").disabled = state.processRunning;
  }
}

function bindReview() {
  byId("sync-search").onclick = findMarks;
  byId("sync-range").oninput = () => {
    clearComparison();
    els.reviewProjectPath.value = "";
    clearReview();
  };
  mutePanel("logic-mutes", els.projectPath);
  els.projectPath.oninput = () => mutePanel("logic-mutes", els.projectPath);
  byId("stop").onclick = async () => {
    byId("stop").disabled = true;
    if (await window.pywebview.api.cancel_process() && state.processRunning) {
      byId("stage-name").textContent = "Cancelando…";
    }
  };
  byId("logic-evidence").ontoggle = async event => {
    const preview = byId("snapshot");
    const source = els.audioFolderPath.value.trim();
    if (event.target.open && preview.hidden) {
      const jpg = await window.pywebview.api.logic_snapshot(source);
      if (jpg && source === els.audioFolderPath.value.trim()) {
        const img = new Image();
        img.alt = "Vista guardada de las pistas en Logic";
        img.src = "data:image/jpeg;base64," + jpg;
        preview.replaceChildren(img);
        preview.hidden = false;
      } else if (source === els.audioFolderPath.value.trim()) {
        preview.textContent = "No hay captura guardada. Comprueba los canales en Logic.";
        preview.hidden = false;
      }
    }
  };
  byId("open-delivery").onclick = () => window.pywebview.api.open_path(review.delivery.slice(0, review.delivery.lastIndexOf("/")));
  window.addEventListener("unhandledrejection", event => displayError(event.reason));
  els.audioFolderPath.oninput = invalidateTracks;
  els.audioFolderPath.onchange = () => applyAudioFolderPath(els.audioFolderPath.value.trim());
  els.audioConfigPath.oninput = invalidateTracks;
  els.reviewProjectPath.oninput = () => { clearComparison(); clearReview(); };
  els.reviewProjectPath.onchange = loadReview;
  els.audioMaxTracks.oninput = () => {
    clearComparison();
    els.reviewProjectPath.value = "";
    clearReview();
  };
  els.pickAudioFolder.onclick = async () => {
    const path = await window.pywebview.api.pick_audio_folder();
    if (path) applyAudioFolderPath(path);
  };
  els.pickAudioConfig.onclick = async () => {
    const path = await window.pywebview.api.pick_json_file();
    if (path) {
      els.audioConfigPath.value = path;
      await inspectAudio();
    }
  };
  els.pickAudioOutput.onclick = async () => {
    const path = await window.pywebview.api.pick_output_folder();
    if (path) els.audioOutputPath.value = path;
  };
  els.pickReviewProject.onclick = async () => {
    const path = await window.pywebview.api.pick_review_project();
    if (path) {
      els.reviewProjectPath.value = path;
      await loadReview();
    }
  };
  byId("inspect").onclick = inspectAudio;
  const inputs = () => ({
    source: els.audioFolderPath.value.trim(), output_root: els.audioOutputPath.value.trim() || state.defaultOutputPath,
    project_name: els.audioProjectName.value.trim()
  });
  els.initAudioConfig.onclick = () => runAudio("init_audio_folder_config", inputs());
  els.buildAudioProject.onclick = async () => {
    if (!arrangement) {
      await inspectAudio();
      return;
    }
    if (arrangement.warning && !byId("confirm-placement").checked) return feedback("Confirma los inicios antes de continuar.");
    let active = arrangement.tracks.filter(t => t.enabled !== false);
    if (!active.length) return feedback("Activa al menos una toma.");
    if (!els.audioMaxTracks.reportValidity()) return;
    for (const field of document.querySelectorAll(".take:not(.excluded) input")) {
      if (!field.reportValidity()) return;
    }
    const trim = byId("sync-apply").checked;
    if (trim) {
      const start = byId("sync-start"), end = byId("sync-end");
      if (!start.reportValidity() || !end.reportValidity()) return;
      if (end.valueAsNumber <= start.valueAsNumber) return feedback("El fin debe ser posterior al inicio.");
      active = active.map(track => ({...track, trim_start_seconds: start.valueAsNumber,
        trim_end_seconds: end.valueAsNumber, fade_in_seconds: .02, fade_out_seconds: .02}));
    }
    await runAudio("build_audio_folder_project", {
      ...inputs(), profile: els.profileSelect.value, config: els.audioConfigPath.value.trim(),
      max_tracks: els.audioMaxTracks.value,
      tracks: trim || arrangement.edited || arrangement.warning ? active : null,
      bus_trim_db: arrangement.bus_trim_db ?? "auto",
      logic: arrangement.logic, confirmed: byId("confirm-placement").checked
    });
  };
  byId("process-voice").onchange = e => { byId("intensity-field").hidden = !e.target.checked; };
  byId("intensity").onchange = e => { byId("segments-note").hidden = e.target.value !== "segments"; };
  byId("pick-instrument").onclick = async () => {
    if (!els.reviewProjectPath.value.trim()) return feedback("Elige o analiza primero el montaje del episodio.");
    const path = await window.pywebview.api.pick_audio_track();
    if (path) chooseInstrument(path);
  };
  byId("clear-instrument").onclick = () => chooseInstrument("");
  els.renderAudioMaster.onclick = () => {
    const project = els.reviewProjectPath.value.trim();
    if (!project) return feedback("Analiza el episodio o elige una carpeta de revisión.");
    const options = renderOptions();
    options.auto_claps = byId("auto-claps").checked;
    if (byId("use-cuts").checked) options.cuts = sessionCuts;
    if (instrumentPath) {
      for (const field of document.querySelectorAll("#instrument-settings input")) {
        if (!field.reportValidity()) return;
      }
      options.instrument = instrumentPath;
      options.instrument_start = byId("instrument-start").valueAsNumber;
      options.instrument_gain = byId("instrument-gain").valueAsNumber;
    }
    pausePlayback();
    return runAudio("render_audio_folder_master", {project, ...options});
  };
  bindCompare();
  byId("add-episode").onclick = async () => {
    const paths = await window.pywebview.api.pick_episodes();
    paths.forEach(path => queue.add(path));
    showQueue();
  };
  byId("run-batch").onclick = () => {
    if (!queue.size) return feedback("Agrega una carpeta por episodio.");
    if (instrumentPath) return feedback("El lote no incluye instrumentos individuales. Genera este episodio por separado o quita el instrumento.");
    return runAudio("batch_audio", {sources: [...queue], output: inputs().output_root, ...renderOptions()});
  };
}
