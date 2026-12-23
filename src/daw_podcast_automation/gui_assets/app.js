const state = {
  defaultOutputPath: "",
  processRunning: false,
  generalLogPath: "",
  errorLogPath: "",
};

const els = {
  audioFolderPath: document.getElementById("audio-folder-path"),
  audioConfigPath: document.getElementById("audio-config-path"),
  audioOutputPath: document.getElementById("audio-output-path"),
  audioProjectName: document.getElementById("audio-project-name"),
  audioMaxTracks: document.getElementById("audio-max-tracks"),
  reviewProjectPath: document.getElementById("review-project-path"),
  projectPath: document.getElementById("project-path"),
  outputPath: document.getElementById("output-path"),
  profileSelect: document.getElementById("profile-select"),
  modeSelect: document.getElementById("mode-select"),
  openInLogic: document.getElementById("open-in-logic"),
  trackPath: document.getElementById("track-path"),
  trackReport: document.getElementById("track-report"),
  windowSeconds: document.getElementById("window-seconds"),
  deltaDb: document.getElementById("delta-db"),
  silenceTopDb: document.getElementById("silence-top-db"),
  runtimePill: document.getElementById("runtime-pill"),
  pythonPill: document.getElementById("python-pill"),
  logSurface: document.getElementById("log-surface"),
  pickAudioFolder: document.getElementById("pick-audio-folder"),
  pickAudioConfig: document.getElementById("pick-audio-config"),
  pickAudioOutput: document.getElementById("pick-audio-output"),
  pickReviewProject: document.getElementById("pick-review-project"),
  initAudioConfig: document.getElementById("init-audio-config"),
  buildAudioProject: document.getElementById("build-audio-project"),
  renderAudioMaster: document.getElementById("render-audio-master"),
  pickProject: document.getElementById("pick-project"),
  pickOutput: document.getElementById("pick-output"),
  pickTrack: document.getElementById("pick-track"),
  runSession: document.getElementById("run-session"),
  openOutput: document.getElementById("open-output"),
  requestPermissions: document.getElementById("request-permissions"),
  analyzeTrack: document.getElementById("analyze-track"),
  clearLog: document.getElementById("clear-log"),
  tabs: Array.from(document.querySelectorAll(".tab")),
  panels: Array.from(document.querySelectorAll(".tab-panel")),
};

document.addEventListener("DOMContentLoaded", () => {
  bindEvents();
  bindReview();
  bindSessions();
  if (window.pywebview?.api) hydrateInitialState();
  else window.addEventListener("pywebviewready", hydrateInitialState, { once: true });
});

function logicMode() {
  const midi = els.modeSelect.value === "midi";
  byId("midi-options").hidden = !midi;
  for (const id of ["open-in-logic", "logic-delivery"]) byId(id).closest("label").hidden = midi;
  els.runSession.textContent = midi ? "Crear copia con MIDI en mute" : "Ejecutar en Logic";
  byId("logic-help").textContent = midi
    ? "Se copiarán los dos proyectos. Solo la canción nueva recibirá las notas."
    : "Siempre se crea una copia con el nombre original + improved. El proyecto original queda intacto.";
}

async function loadMidiTimes() {
  const song = byId("midi-song").value.trim();
  const hint = byId("midi-range");
  byId("midi-start").value = byId("midi-end").value = "";
  byId("midi-offset").value = "0";
  hint.textContent = "Usa los tiempos de la sesión larga. El desfase se suma a ambos límites.";
  if (!song) return;
  try {
    const data = await window.pywebview.api.midi_interval(song);
    if (byId("midi-song").value.trim() !== song || data.start == null) return;
    byId("midi-start").value = data.start;
    byId("midi-end").value = data.end;
    hint.textContent = "Intervalo de export.json. Confirma los tiempos. El desfase se suma a ambos límites.";
  } catch (error) {
    hint.textContent = "Introduce los tiempos manualmente. " + (error.message || String(error));
  }
}

async function runMidi() {
  const help = byId("logic-help");
  const times = ["start", "end", "offset"].map(key => byId("midi-" + key).valueAsNumber);
  const source = els.projectPath.value.trim(), song = byId("midi-song").value.trim();
  if (!source || !song || !times.every(Number.isFinite) || times[1] - times[0] < 3 || times[1] - times[0] > 900) {
    help.textContent = "Elige ambos proyectos, un tramo de 3 a 900 segundos y un desfase.";
    return;
  }
  setProcessRunning(true);
  beginTransport("Preparando MIDI en Logic", false);
  try {
    const api = window.pywebview.api;
    const result = await api.create_midi_song(source, song, els.outputPath.value || state.defaultOutputPath, ...times);
    const summary = result.count + " pistas MIDI en mute, " + result.notes + " notas. Proyecto reabierto y verificado.";
    help.textContent = summary + " " + result.project;
    addLogLine(help.textContent, "result");
    endTransport(summary);
  } catch (error) {
    help.textContent = error.message || String(error);
    addLogLine(help.textContent, "error");
    endTransport("No se pudo verificar el proyecto MIDI");
  } finally {
    setProcessRunning(false);
  }
}

function bindEvents() {
  const options = byId("options-button");
  const menu = byId("app-menu");
  const setMenu = open => {
    menu.hidden = !open;
    options.setAttribute("aria-expanded", String(open));
  };
  options.onclick = () => setMenu(menu.hidden);
  byId("sessions-button").addEventListener("click", () => setMenu(false));
  byId("save-session").addEventListener("click", () => setMenu(false));
  options.onkeydown = event => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setMenu(true);
      els.openOutput.focus();
    }
  };
  document.addEventListener("keydown", event => {
    if (!menu.hidden && event.key === "Escape") {
      setMenu(false);
      options.focus();
    }
  });
  for (const event of ["pointerdown", "focusin"]) {
    document.addEventListener(event, e => {
      if (!menu.hidden && !e.target.closest("#app-menu, #options-button")) setMenu(false);
    });
  }
  menu.onclick = event => {
    if (event.target.closest("button")) {
      setMenu(false);
      options.focus();
    }
  };
  byId("open-logs").onclick = async () => {
    const path = state.generalLogPath;
    if (path) await window.pywebview.api.open_path(path.slice(0, path.lastIndexOf("/")));
  };
  for (const tab of els.tabs) {
    tab.addEventListener("click", () => {
      activateTab(tab.dataset.tab);
    });
  }


  els.pickProject.addEventListener("click", async () => {
    const selected = await window.pywebview.api.pick_logic_project();
    if (selected) {
      els.projectPath.value = selected;
      mutePanel("logic-mutes", els.projectPath);
      if (!els.outputPath.value) {
        els.outputPath.value = state.defaultOutputPath;
      }
    }
  });

  els.pickOutput.addEventListener("click", async () => {
    const selected = await window.pywebview.api.pick_output_folder();
    if (selected) {
      els.outputPath.value = selected;
      state.defaultOutputPath = selected;
    }
  });

  els.pickTrack.addEventListener("click", async () => {
    const selected = await window.pywebview.api.pick_audio_track();
    if (selected) {
      els.trackPath.value = selected;
      els.trackReport.value = "";
    }
  });

  els.modeSelect.onchange = logicMode;
  byId("midi-song").onchange = loadMidiTimes;
  byId("pick-midi-song").onclick = async () => {
    const selected = await window.pywebview.api.pick_logic_project();
    if (selected) {
      byId("midi-song").value = selected;
      await loadMidiTimes();
    }
  };
  els.runSession.addEventListener("click", async () => {
    if (els.modeSelect.value === "midi") return runMidi();
    try {
      addLogLine("Lanzando Logic flow...", "stage");
      activateTab("activity");
      await window.pywebview.api.run_session({
        source: els.projectPath.value,
        output_root: els.outputPath.value || state.defaultOutputPath,
        profile: els.profileSelect.value || "podcast-stereo",
        mode: els.modeSelect.value,
        project_bounce: byId("logic-delivery").checked,
        open_in_logic: els.openInLogic.checked,
      });
    } catch (error) {
      addLogLine(String(error), "error");
    }
  });

  els.openOutput.addEventListener("click", async () => {
    const path = activeOutput();
    try {
      await window.pywebview.api.open_path(path);
    } catch (error) {
      addLogLine(String(error), "error");
    }
  });

  els.requestPermissions.addEventListener("click", async () => {
    try {
      const output = activeOutput();
      addLogLine("Solicitando permisos de archivos...", "stage");
      activateTab("activity");
      const result = await window.pywebview.api.request_permissions({
        audio_source: els.audioFolderPath.value,
        logic_source: els.projectPath.value,
        output_root: output,
      });
      if (result.selected_path && !els.audioFolderPath.value && !result.selected_path.endsWith(".logicx")) {
        applyAudioFolderPath(result.selected_path);
      }
      if (result.selected_path && !els.projectPath.value && result.selected_path.endsWith(".logicx")) {
        els.projectPath.value = result.selected_path;
        mutePanel("logic-mutes", els.projectPath);
      }
      for (const check of result.checks || []) {
        const status = check.ok ? "OK" : "ERROR";
        addLogLine(`${status} ${check.kind}: ${check.path} - ${check.message}`, check.ok ? "artifact" : "error");
      }
      if (result.opened_privacy_settings) {
        addLogLine("Se abrio Privacy & Security. Activa Full Disk Access si macOS sigue bloqueando lectura.", "stage");
      }
    } catch (error) {
      addLogLine(String(error), "error");
    }
  });

  els.analyzeTrack.addEventListener("click", async () => {
    try {
      addLogLine("Lanzando analyze-track...", "stage");
      activateTab("activity");
      await window.pywebview.api.analyze_audio_track({
        source: els.trackPath.value,
        report: els.trackReport.value,
        profile: els.profileSelect.value || "podcast-stereo",
        window_seconds: els.windowSeconds.value,
        delta_db: els.deltaDb.value,
        silence_top_db: els.silenceTopDb.value,
      });
    } catch (error) {
      addLogLine(String(error), "error");
    }
  });

  els.clearLog.addEventListener("click", () => {
    els.logSurface.innerHTML = "";
  });
}

function activeOutput() {
  const field = byId("panel-logic-project").hidden ? els.audioOutputPath : els.outputPath;
  return field.value.trim() || state.defaultOutputPath;
}

function activateTab(tabName) {
  if (tabName !== "compare" && review) pausePlayback();
  for (const tab of els.tabs) {
    const isActive = tab.dataset.tab === tabName;
    tab.classList.toggle("active", isActive);
    tab.setAttribute("aria-selected", String(isActive));
  }

  for (const panel of els.panels) {
    const isActive = panel.id === `panel-${tabName}`;
    panel.classList.toggle("active", isActive);
    panel.hidden = !isActive;
  }
}


async function hydrateInitialState() {
  const initial = await window.pywebview.api.get_initial_state();
  state.defaultOutputPath = initial.default_output_root;
  state.generalLogPath = initial.general_log_path;
  state.errorLogPath = initial.error_log_path;
  els.outputPath.value = initial.default_output_root;
  els.audioOutputPath.value = initial.default_output_root;
  els.pythonPill.textContent = initial.python_label;
  addLogLine("Listo. Logs: " + state.generalLogPath, "stage");
  els.profileSelect.value = initial.default_profile;
  if (initial.review_folders?.length) await openVersions(initial.review_folders);
  if (initial.session_id) await resumeSession(initial.session_id);
}

function setProcessRunning(isRunning) {
  state.processRunning = isRunning;
  const controls = document.querySelectorAll(".tab-panel:not(#panel-activity) :is(input, button, select), #request-permissions, #sessions-button, #save-session");
  for (const element of controls) {
    element.disabled = isRunning;
  }
}

function addLogLine(text, kind = "") {
  const line = document.createElement("div");
  line.className = `log-line ${kind}`.trim();
  line.textContent = text;
  els.logSurface.appendChild(line);
  els.logSurface.scrollTop = els.logSurface.scrollHeight;
}

let transportTimer;
let canCancel = false;

function beginTransport(message, cancellable) {
  const start = Date.now();
  clearInterval(transportTimer);
  canCancel = cancellable;
  byId("transport").hidden = false;
  byId("transport").classList.remove("finished");
  byId("stage-name").textContent = message;
  byId("stage-count").textContent = "";
  byId("stage-progress").removeAttribute("value");
  byId("stop").hidden = !cancellable;
  byId("stop").disabled = false;
  byId("elapsed").textContent = clock(0);
  transportTimer = setInterval(() => {
    byId("elapsed").textContent = clock((Date.now() - start) / 1000);
  }, 1000);
}

function endTransport(message) {
  clearInterval(transportTimer);
  byId("transport").classList.add("finished");
  byId("stage-name").textContent = message;
  byId("stage-count").textContent = "";
  byId("stop").hidden = true;
}

function showStage(line) {
  const match = line.match(/^\[stage:([^\]]+)\] (.*)$/);
  if (!match) return;
  const [, stage, message] = match;
  const bar = byId("stage-progress");
  byId("stage-name").textContent = message;
  byId("stop").hidden = !canCancel || stage === "delivery";
  bar.removeAttribute("value");
  if (stage === "batch") byId("stage-count").textContent = message.split(":")[0];
  const file = message.match(/^Archivo (\d+)\/(\d+)/);
  if (file) {
    byId("stage-name").textContent = "Analizando pista " + file[1] + " de " + file[2];
    bar.value = (Number(file[1]) - 1) / Number(file[2]);
  }
  const mix = message.match(/(\d+)%/);
  if (stage === "mix" && mix) bar.value = Number(mix[1]) / 100;
}

window.onProcessLine = (payload) => {
  const text = payload.line || "";
  let kind = "";
  if (text.startsWith("[stage:")) {
    kind = "stage";
    showStage(text);
  } else if (text.startsWith("error:") || text.includes("error:")) {
    kind = "error";
  } else if (text.includes("_path:") || text.includes("_folder:")) {
    kind = "artifact";
  }
  if (payload.process_kind === "audio-folder-init" && text.startsWith("config_path:")) {
    els.audioConfigPath.value = text.slice(12).trim();
  } else if (payload.process_kind === "audio-folder-project" && text.startsWith("project_folder:")) {
    els.reviewProjectPath.value = text.slice(15).trim();
  }
  addLogLine(text, kind);
};


window.onProcessState = (payload) => {
  if (payload.status === "running") {
    beginTransport("Iniciando proceso", payload.cancellable);
    setProcessRunning(true);
    els.runtimePill.textContent = "Procesando";
    els.runtimePill.className = "status-pill running";
    if (payload.session_log_path) {
      addLogLine(`Session log: ${payload.session_log_path}`, "stage");
    }
  } else if (payload.status === "success") {
    endTransport("Proceso terminado");
    setProcessRunning(false);
    els.runtimePill.textContent = "Listo";
    if (["audio-folder-project", "audio-folder-render"].includes(payload.process_kind)) {
      activateTab("audio-folder");
      loadReview(payload.process_kind === "audio-folder-render");
    } else if (payload.process_kind === "audio-folder-init") {
      activateTab("audio-folder");
      inspectAudio();
    }
    els.runtimePill.className = "status-pill ready";
    addLogLine(payload.message || "Proceso terminado.", "stage");
    if (payload.session_log_path) {
      addLogLine(`Session log: ${payload.session_log_path}`, "stage");
    }
  } else if (payload.status === "cancelled") {
    endTransport("Proceso cancelado");
    setProcessRunning(false);
    els.runtimePill.textContent = "Cancelado";
    els.runtimePill.className = "status-pill warning";
    addLogLine("Cancelado. Se conservaron los resultados anteriores.", "stage");
  } else if (payload.status === "error") {
    endTransport("Proceso con errores. Ver Actividad");
    activateTab("activity");
    setProcessRunning(false);
    els.runtimePill.textContent = "Revisar";
    els.runtimePill.className = "status-pill warning";
    addLogLine(payload.message || "Proceso terminado con error.", "error");
    if (payload.session_log_path) {
      addLogLine(`Session log: ${payload.session_log_path}`, "error");
    }
    if (state.errorLogPath) {
      addLogLine(`Error log: ${state.errorLogPath}`, "error");
    }
  } else {
    setProcessRunning(false);
    els.runtimePill.textContent = "Listo";
    els.runtimePill.className = "status-pill ready";
  }
};
