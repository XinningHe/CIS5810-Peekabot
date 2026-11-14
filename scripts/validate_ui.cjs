/** Logic-level UI test: mocked DOM/canvas, real live REST and service clock.
 * Input BASE_URL. Output assertions. This does not verify visual rendering. */
const vm = require("node:vm"),
  fs = require("node:fs"),
  assert = require("node:assert/strict");
const base = process.env.BASE_URL || "http://127.0.0.1:8000";
const ctx = new Proxy({}, { get: () => () => {}, set: () => true });
const elements = new Map();
function element(id) {
  if (!elements.has(id))
    elements.set(id, {
      textContent: "",
      value: "",
      width: 640,
      height: 480,
      disabled: false,
      getContext: () => ctx,
      getBoundingClientRect: () => ({
        left: 0,
        top: 0,
        width: 640,
        height: 480,
      }),
    });
  return elements.get(id);
}
const sandbox = {
  console,
  Math,
  JSON,
  Promise,
  document: { getElementById: element },
  setTimeout: () => {},
  fetch: (path, options) => fetch(base + path, options),
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync("peekabot/web/static/map.js", "utf8"), sandbox);
const run = (code) => vm.runInContext(code, sandbox);
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
(async () => {
  await run("poll()");
  await element("reset").onclick();
  assert.equal(element("state").textContent, "IDLE");
  await element("select").onclick();
  await delay(400);
  await run("poll()");
  assert.equal(element("state").textContent, "TRACK");
  await element("occlude").onclick();
  await delay(800);
  await run("poll()");
  assert.equal(element("state").textContent, "MOVE");
  for (let i = 0; i < 35; i++) {
    if (!element("ack").disabled) await element("ack").onclick();
    await delay(160);
    await run("poll()");
    if (element("state").textContent === "TRACK") break;
  }
  assert.equal(element("state").textContent, "TRACK");
  assert.equal(element("error").textContent, "");
  element("config").value = '{"resolution":0}';
  await element("apply").onclick();
  assert.match(element("error").textContent, /resolution/);
  element("config").value = '{"mode":"external"}';
  await element("apply").onclick();
  await element("select").onclick();
  for (let i = 0; i < 3; i++) {
    await delay(50);
    await run(
      `command(()=>request('/api/v1/observations',{epoch:current.epoch,sequence:${i},source_id:'ui-test',target_confirmed:true}))`,
    );
  }
  assert.equal(element("state").textContent, "TRACK");
  console.log(
    "PASS: UI logic + real REST simulation recovery, config errors and external evidence",
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
