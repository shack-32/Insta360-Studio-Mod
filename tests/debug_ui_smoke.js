const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const html = fs.readFileSync(path.join(__dirname, "..", "debug_window.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

class ClassList {
  constructor() { this.set = new Set(); }
  add(...values) { values.forEach((value) => this.set.add(value)); }
  remove(...values) { values.forEach((value) => this.set.delete(value)); }
  toggle(value, force) {
    if (force === undefined) this.set.has(value) ? this.set.delete(value) : this.set.add(value);
    else if (force) this.set.add(value); else this.set.delete(value);
  }
}

class FakeElement {
  constructor(id) {
    this.id = id;
    this.innerHTML = "";
    this.textContent = "";
    this.className = "";
    this.hidden = false;
    this.value = "";
    this.checked = id === "autoscroll";
    this.scrollTop = 0;
    this.scrollHeight = 500;
    this.clientHeight = 500;
    this.style = {};
    this.classList = new ClassList();
    this.listeners = {};
    this.attributes = {};
  }
  addEventListener(type, fn) { this.listeners[type] = fn; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] || null; }
  querySelectorAll(selector) {
    if (selector !== "[data-task-id]") return [];
    return Array.from(this.innerHTML.matchAll(/data-task-id="([^"]+)"/g), (match) => {
      const button = new FakeElement("task-button");
      button.attributes["data-task-id"] = match[1];
      return button;
    });
  }
  querySelector() { return null; }
  scrollIntoView() {}
}

const elements = new Map();
const document = {
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, new FakeElement(id));
    return elements.get(id);
  }
};

function task(id, overrides = {}) {
  return {
    id,
    short_id: id.split("-")[0],
    pid: 4242,
    title: "PRO_VID_20261228_180044_00_001.mp4",
    started: "12-28 22:38:05.179",
    started_iso: "2026-12-28T22:38:05",
    status: "completed",
    duration_s: 88.2,
    resolution: [3840, 2160],
    progress: 100,
    denoise: {
      state: "pass",
      verdict: "Verified ON",
      label: "ON · Rendered",
      requested: true,
      observed: true,
      engine: "block_denoise_filter ran · 36,614 frames · 35.9 ms/frame avg",
      evidence: [{ key: "perf", text: "block_denoise_filter ran on 36,614 frames" }]
    },
    lut: {
      state: "pass",
      verdict: "Verified ON",
      label: "ON · Rendered",
      look_name: "Cinema G2 Look",
      look_file: "LUT-G2.cube",
      attached: true,
      executed: true,
      pass: 0,
      engine: "Post filters: ExternLutFilter, ColorAdjustFilter",
      evidence: [{ key: "executed", text: "LutFilter executed in pass 0" }]
    },
    stabilization: {
      state: "pass",
      verdict: "ON",
      label: "ON · FlowState",
      attached: true,
      mode: "FlowState gyro · single stabilizer · VULKAN",
      engine_type: "INS_ABSOLUTE_HORIZON_LINE_REFINE",
      engine_type_label: "Absolute Horizon + Line Refine",
      footage_filter: "Auto Fov",
      project_type: 2,
      evidence: [{ key: "stab_type", text: "Engine mode: INS_ABSOLUTE_HORIZON_LINE_REFINE" }]
    },
    bitrate_bps: 50000000,
    post_filters: ["ExternLutFilter", "ColorAdjustFilter"],
    performance_filters: ["block_denoise_filter", "MediaRenderNode"],
    other_evidence: [],
    alerts: [],
    raw_tail: [
      "[12-28 22:38:05.179]  37988 25432 I project_exporter2.cpp:0272:  Export2: exporting started, task_id: {" + id + "}",
      "[12-28 22:38:06.679]  37988 19184 I RenderModelImpl.cc:0465:  render model: 1 set post filters: ExternLutFilter, ColorAdjustFilter",
      "[12-28 22:38:32.773]  37988 33572 I project_exporter2.cpp:1780:  Clip perfromanceDataList: [{\"name\":\"block_denoise_filter\"}]"
    ],
    raw_count: 3,
    ...overrides
  };
}

const firstId = "11111111-1111-4111-8111-111111111111";
const secondId = "22222222-2222-4222-8222-222222222222";
const first = task(firstId);
let payload = {
  latest_task_id: firstId,
  task_count: 1,
  tasks: [first],
  selected_task: first,
  capturing: true,
  denoise_flag: true,
  nothumb_flag: false,
  active_look: "Cinema G2 Look",
  active_look_file: "LUT-G2.cube",
  service_uptime_s: 12,
  auto_open: true,
  binary_state: { exe_patched: true, worker_patched: true, state: "patched" }
};

let intervalCallback = null;
const storage = new Map();
const sandbox = {
  console,
  document,
  URLSearchParams,
  encodeURIComponent,
  decodeURIComponent,
  window: { confirm: () => true, CSS: { escape: (value) => value } },
  location: { search: "", pathname: "/debug" },
  history: { replaceState() {} },
  sessionStorage: {
    getItem: (key) => storage.get(key) || null,
    setItem: (key, value) => storage.set(key, value)
  },
  crypto: { randomUUID: () => "ui-smoke-client" },
  fetch: async (url) => ({
    ok: true,
    status: 200,
    json: async () => {
      const match = String(url).match(/[?&]task=([^&]+)/);
      const requested = match ? decodeURIComponent(match[1]) : null;
      const chosen = requested === secondId ? payload.tasks.find((item) => item.id === secondId) : payload.selected_task;
      return { ...payload, selected_task: chosen || null };
    }
  }),
  setInterval: (callback) => { intervalCallback = callback; return 1; },
  setTimeout,
  clearTimeout
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(script, sandbox, { filename: "debug_window.inline.js" });

(async () => {
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.strictEqual(document.getElementById("taskView").hidden, false);
  assert.ok(document.getElementById("taskTitle").textContent.includes("PRO_VID"));
  const cards = document.getElementById("verificationGrid").innerHTML;
  assert.ok(cards.includes("Noise Reduction"));
  assert.ok(cards.includes("Verified ON"));
  assert.ok(cards.includes("INS_ABSOLUTE_HORIZON_LINE_REFINE"));
  assert.ok(document.getElementById("pipelineBody").innerHTML.includes("ExternLutFilter"));
  assert.ok(document.getElementById("console").innerHTML.includes("block_denoise_filter"));
  assert.ok(document.getElementById("buildBadge").innerHTML.includes("PATCHED"));

  // A newly arriving export switches the already-open window to the new task.
  const second = task(secondId, {
    title: "PRO_VID_NEXT.mp4",
    denoise: { ...first.denoise, verdict: "Verified OFF", label: "OFF · Skipped", requested: false, observed: false, evidence: [] }
  });
  payload = {
    ...payload,
    latest_task_id: secondId,
    task_count: 2,
    tasks: [second, first],
    selected_task: second
  };
  await intervalCallback();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.ok(document.getElementById("taskTitle").textContent.includes("PRO_VID_NEXT"));
  assert.ok(document.getElementById("verificationGrid").innerHTML.includes("Verified OFF"));

  console.log("PASS - debug UI renders evidence cards and follows a new export task");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
