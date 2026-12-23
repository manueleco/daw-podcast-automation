let currentSession = null;
let sessionCuts = [];
const sessionFields = [
  "audio-folder-path", "audio-config-path", "audio-project-name", "audio-output-path", "audio-max-tracks",
  "review-project-path", "profile-select", "process-voice", "intensity", "export-stems", "shorten",
  "video-master", "auto-claps", "project-bounce", "instrument-start", "instrument-gain", "sync-start", "sync-end",
  "sync-apply", "confirm-placement", "project-path", "output-path", "mode-select", "logic-delivery",
  "midi-song", "midi-start", "midi-end", "midi-offset",
  "open-in-logic", "track-path", "track-report", "window-seconds", "delta-db", "silence-top-db"
];

function setSessionCuts(cuts) {
  sessionCuts = cuts;
  byId("cuts-option").hidden = !cuts.length;
  byId("use-cuts").checked = !!cuts.length;
  byId("cuts-description").textContent = "Repetir " + cuts.length +
    (cuts.length === 1 ? " corte guardado" : " cortes guardados") + " al generar el máster";
}

function setCurrentSession(item) {
  currentSession = item;
  byId("session-current").textContent = item?.title || "Estudio de posproducción";
  byId("session-current").title = item?.title || "";
}

function captureWorkspace() {
  const fields = {};
  for (const id of sessionFields) {
    const field = byId(id);
    fields[id] = field.type === "checkbox" ? field.checked : field.value;
  }
  const visible = [...versions.values()];
  const comparison = visible.map(v => v.report.slice(0, v.report.lastIndexOf("/")));
  const summary = visible.map(v => v.letter + ": " + clock(v.duration) + ", " + v.level + " LUFS, " +
    v.cuts.length + (v.cuts.length === 1 ? " corte" : " cortes")).join(". ");
  return {
    schema: 1, fields, arrangement, instrument: instrumentPath, queue: [...queue],
    cuts: sessionCuts, useCuts: byId("use-cuts").checked,
    limits: byId("sync-range").hidden ? null : byId("sync-start").max,
    tab: els.tabs.find(tab => tab.classList.contains("active")).dataset.tab,
    comparison, selected: visible.indexOf(review), cursor: Number(byId("seek").value), source,
    reference: visible.findIndex(v => v.reference),
    viewport: review ? {zoom: viewport.zoom, start: viewport.start} : null,
    difference: byId("difference").getAttribute("aria-pressed") === "true",
    summary: summary || (arrangement ? arrangement.tracks.length + " pistas en montaje" :
      els.reviewProjectPath.value ? "Análisis de pistas" : "Configuración del proyecto")
  };
}

function clearComparison() {
  ++openRequest;
  ++meterRequest;
  ++generation;
  clearTimeout(pollTimer);
  if (review) {
    stopSample();
    showPlay(false);
    command("pause").catch(transportError);
  }
  versions.clear();
  review = null;
  byId("review-info").hidden = true;
  byId("replace-version").hidden = true;
  byId("pick-reference").hidden = true;
  byId("pick-versions").textContent = "Abrir revisiones";
  byId("review-title").textContent = "Comparar másteres";
  byId("review-level").textContent = "Abre hasta dos másteres y una referencia sin cortes del mismo montaje.";
  byId("compare-status").textContent = "";
  byId("recent-items").replaceChildren();
}

async function restoreWorkspace(item) {
  const w = item.workspace;
  const reports = await Promise.allSettled(w.comparison.map(path => readReview(path)));
  if (reports[w.reference]?.value) reports[w.reference].value.reference = true;
  const available = reports.map(result => result.value).filter(data => data?.report);
  const selected = reports[w.selected]?.value;
  const first = selected?.report ? selected : available[0];
  const compatible = available.filter(data => data.timeline === first?.timeline);
  invalidateTracks();
  byId("transport").hidden = true;
  chooseInstrument(w.instrument || "");
  for (const id of sessionFields) {
    const field = byId(id);
    if (field.type === "checkbox") field.checked = w.fields[id] ?? field.defaultChecked;
    else if (id in w.fields) field.value = w.fields[id];
    else if (field.tagName === "SELECT") field.selectedIndex = 0;
    else field.value = field.defaultValue;
  }
  logicMode();
  if (w.arrangement) displayArrangement(w.arrangement);
  setSessionCuts(w.cuts || []);
  byId("use-cuts").checked = sessionCuts.length && w.useCuts !== false;
  byId("intensity-field").hidden = !byId("process-voice").checked;
  byId("segments-note").hidden = byId("intensity").value !== "segments";
  if (w.limits) {
    byId("sync-start").max = byId("sync-end").max = w.limits;
    byId("sync-range").hidden = false;
    byId("sync-panel").open = true;
  }
  queue.clear();
  for (const path of w.queue || []) queue.add(path);
  showQueue();
  mutePanel("logic-mutes", els.projectPath);
  source = w.source === "before" ? "before" : "master";
  for (const key of ["master", "before"]) byId("listen-" + key).setAttribute("aria-pressed", String(key === source));
  byId("difference").setAttribute("aria-pressed", String(!!w.difference));
  if (first) {
    showVersions([first, ...compatible.filter(data => data !== first)], false, w.cursor);
    if (w.viewport) setView(w.viewport.zoom, w.viewport.start);
  }
  if (els.reviewProjectPath.value) {
    byId("analysis-ready").textContent = w.summary;
    if (!w.comparison.length) await loadReview(true);
  }
  activateTab(w.tab === "compare" && !first ? "audio-folder" : w.tab);
  if (compatible.length !== reports.length) {
    const failure = reports.find(result => result.status === "rejected");
    const detail = failure ? failure.reason?.message || String(failure.reason) :
      available.length !== compatible.length ? "Las versiones no comparten el mismo montaje." :
      "No se encontró el informe del máster. Comprueba la carpeta de revisión.";
    feedback("Ajustes recuperados. " + detail + " Para recargar usa Sesiones > Retomar.");
    addLogLine(detail, "error");
  } else if (reports.length) feedback();
  setCurrentSession({...item, incomplete: compatible.length !== reports.length});
}

async function resumeSession(id) {
  const controls = [byId("save-session"), byId("sessions-button")];
  controls.forEach(button => button.disabled = true);
  try {
    const [entry] = await window.pywebview.api.list_sessions(id);
    if (!entry) throw new Error("No se encontró la sesión en este Mac.");
    await restoreWorkspace(await window.pywebview.api.read_session(id, entry.revision));
  } catch (error) { displayError(error); }
  finally { controls.forEach(button => button.disabled = state.processRunning); }
}

function bindSessions() {
  const modal = byId("sessions");
  const title = byId("session-title"), notes = byId("session-notes");
  const filter = byId("session-search"), list = byId("session-list");
  const revisions = byId("session-revisions"), message = byId("session-message");
  const action = byId("session-action"), copy = byId("session-copy");
  const save = byId("save-session");
  const api = () => window.pywebview.api;
  const when = date => new Date(date).toLocaleString("es", {dateStyle:"medium", timeStyle:"short"});
  let entries, history, draft, chosen, request = 0;
  let busy = false;

  function display(saved) {
    chosen = saved;
    const data = saved || draft;
    byId("session-heading").textContent = saved ? "Sesión guardada" : "Trabajo actual";
    title.readOnly = notes.readOnly = !!saved;
    title.value = data.title;
    notes.value = data.notes;
    notes.placeholder = saved ? "Sin notas" : "Qué cambiaste y qué falta escuchar";
    byId("session-summary").textContent = data.summary;
    byId("session-history").hidden = !saved || history.length < 2;
    action.textContent = saved ? "Retomar" : currentSession?.incomplete ? "Guardar copia" :
      currentSession ? "Guardar cambios" : "Guardar sesión";
    copy.hidden = !!saved || !currentSession || currentSession.incomplete;
    message.textContent = saved ? "Al retomar se reemplaza el trabajo en pantalla. Guarda antes cualquier cambio." :
      currentSession?.incomplete ? "No se cargaron todas las revisiones. Guarda una copia o vuelve a retomar la sesión original." : "";
    for (const row of list.children) row.setAttribute("aria-current", String(row.dataset.key === (saved?.session || "")));
  }

  async function select(item) {
    const token = ++request;
    if (!item) return display(null);
    try {
      const rows = await api().list_sessions(item.session);
      if (token !== request) return;
      history = rows;
      revisions.replaceChildren(...history.map(row => new Option(when(row.saved) + " (v" + row.revision + ")", row.revision)));
      display(history[0]);
    } catch (error) { message.textContent = error.message || String(error); }
  }

  function renderList() {
    const query = filter.value.trim().toLowerCase();
    const rows = [null, ...entries.filter(row => (row.title + " " + row.notes).toLowerCase().includes(query))];
    list.replaceChildren(...rows.map(item => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.key = item?.session || "";
      button.setAttribute("aria-current", String(button.dataset.key === (chosen?.session || "")));
      const label = document.createElement("strong"), detail = document.createElement("small");
      label.textContent = item?.title || "Trabajo actual";
      detail.textContent = item ? when(item.saved) : "Guardar sesión (⌘S)";
      button.append(label, detail);
      button.onclick = () => select(item);
      return button;
    }));
  }

  async function openLibrary() {
    if (busy || state.processRunning || modal.open) return;
    if (review) await pausePlayback();
    draft = {title: currentSession?.title || els.audioProjectName.value.trim() || review?.name ||
      els.audioFolderPath.value.split("/").pop() || els.projectPath.value.split("/").pop() || "",
      notes: currentSession?.notes || "", summary: captureWorkspace().summary};
    entries = [];
    filter.value = "";
    display(null);
    renderList();
    modal.showModal();
    title.focus();
    try {
      entries = await api().list_sessions();
      renderList();
    } catch (error) { message.textContent = error.message || String(error); }
  }

  async function persist(name, text, previous) {
    const saved = await api().save_session(name.trim(), text, captureWorkspace(),
      previous?.session || "", previous?.revision || 0);
    setCurrentSession({...saved, notes: text.trim()});
    feedback("Sesión guardada en este Mac: " + saved.title + " (v" + saved.revision + ").");
  }

  async function saveCurrent() {
    if (busy || save.disabled || state.processRunning || modal.open) return;
    if (!currentSession || currentSession.incomplete) return openLibrary();
    busy = true;
    save.disabled = true;
    const label = save.querySelector("span");
    label.textContent = "Guardando…";
    try {
      await persist(currentSession.title, currentSession.notes, currentSession);
    } catch (error) { displayError(error); }
    finally {
      label.textContent = "Guardar";
      save.disabled = state.processRunning;
      busy = false;
    }
  }

  async function apply(asCopy) {
    if (busy || state.processRunning) return;
    busy = true;
    ++request;
    const controls = modal.querySelectorAll("button, input, textarea, select");
    controls.forEach(el => el.disabled = true);
    message.textContent = chosen ? "Abriendo sesión… Si macOS pide acceso al disco, revisa el aviso." : "Guardando…";
    try {
      if (chosen) {
        const item = await api().read_session(chosen.session, chosen.revision);
        item.revision = history[0].revision;
        await restoreWorkspace(item);
      } else {
        await persist(title.value, notes.value, asCopy || currentSession?.incomplete ? null : currentSession);
      }
      modal.close();
    } catch (error) { message.textContent = error.message || String(error); }
    finally {
      controls.forEach(el => el.disabled = false);
      busy = false;
    }
  }

  title.oninput = () => { draft.title = title.value; };
  notes.oninput = () => { draft.notes = notes.value; };
  filter.oninput = renderList;
  revisions.onchange = () => display(history[revisions.selectedIndex]);
  byId("sessions-button").onclick = openLibrary;
  save.onclick = saveCurrent;
  byId("sessions-close").onclick = () => modal.close();
  modal.oncancel = event => { if (busy) event.preventDefault(); };
  modal.onclose = () => { ++request; };
  copy.onclick = () => apply(true);
  byId("session-form").onsubmit = event => { event.preventDefault(); apply(false); };
  document.addEventListener("keydown", event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      if (!modal.open) save.click();
      else if (!chosen) byId("session-form").requestSubmit();
    }
  });
}
