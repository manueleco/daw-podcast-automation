const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

function player(api = {}) {
  const context = vm.createContext({
    window: { pywebview: { api } },
    setTimeout: fn => setTimeout(fn, 10),
    clearTimeout,
    structuredClone,
  });
  for (const name of ["compare", "levels"]) {
    const file = join(__dirname, "../src/daw_podcast_automation/gui_assets", name + ".js");
    vm.runInContext(readFileSync(file, "utf8"), context);
  }
  return context;
}

test("reintentar durante la espera no abre otra lectura ni comparte estado de la interfaz", async () => {
  let release, calls = 0;
  const api = { read_review() {
    calls++;
    return new Promise(resolve => { release = resolve; });
  } };
  const { readReview } = player(api);
  await assert.rejects(readReview("one"), /pendiente/);
  const a = readReview("one"), b = readReview("one");
  assert.equal(calls, 1);
  release({ qc: {} });
  const [x, y] = await Promise.all([a, b]);
  assert.notEqual(x.qc, y.qc);
  api.read_review = async () => { throw Error("[Errno 1] Operation not permitted"); };
  await assert.rejects(readReview("one"), /Acceso denegado/);
  api.read_review = async () => ({ report: "ok" });
  assert.equal((await readReview("one")).report, "ok");
});

test("la diferencia de LU evita silencios, cortes y ventanas que mezclan dos tramos", () => {
  const { comparableLevel } = player();
  const data = {
    cuts: [{ start: 5, end: 9, at: 5 }],
    duration: 16,
    levels: { step: 0.5, master: Array(33).fill(-16) },
  };
  data.levels.master[17] = -75;
  assert.equal(comparableLevel(data, 4), -16);
  for (const t of [5, 6, 9, 11.99, 12.5]) assert.equal(comparableLevel(data, t), null);
  assert.equal(comparableLevel(data, 12), -16);
  assert.equal(comparableLevel({ ...data, cuts: [] }, 6), -16);
});
