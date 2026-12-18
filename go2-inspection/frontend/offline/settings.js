"use strict";

function renderRuntimeSettings(payload) {
  state.runtime = payload;
  const current = payload.current;
  renderInferenceMode(payload);
  setRangeValue("detector-confidence", current.detector.confidence);
  setRangeValue("fusion-iou", current.pipeline.fusion_iou);
  renderModules(current, payload.module_status);
  markSettingsSaved();
}

function renderInferenceMode(payload) {
  const inference = payload.inference || {};
  const activeMode = inference.active_mode || payload.current.detector.mode || "noop";
  const gpu = inference.gpu || {available: false, reason: "GPU 状态未知"};
  const noopButton = byId("mode-noop");
  const gpuButton = byId("mode-gpu");
  const status = byId("inference-mode-status");

  noopButton.classList.toggle("active", activeMode === "noop");
  gpuButton.classList.toggle("active", activeMode === "gpu");
  noopButton.setAttribute("aria-pressed", String(activeMode === "noop"));
  gpuButton.setAttribute("aria-pressed", String(activeMode === "gpu"));
  noopButton.disabled = state.switchingMode;
  gpuButton.disabled = state.switchingMode || (!gpu.available && activeMode !== "gpu");
  gpuButton.title = gpu.available ? "切换到 NVIDIA GPU 模型识别" : (gpu.reason || "GPU 不可用");

  status.className = "";
  if (state.switchingMode) {
    status.textContent = "正在切换推理模式，请稍候…";
  } else if (activeMode === "gpu") {
    status.textContent = `GPU 模型识别已启用 · ${gpu.device_name || "CUDA 设备 0"}`;
  } else if (gpu.available) {
    status.textContent = `当前仅记录 · GPU 已就绪：${gpu.device_name || "CUDA 设备 0"}`;
  } else {
    status.textContent = `当前仅记录 · GPU 不可用：${gpu.reason || "环境未就绪"}`;
    status.className = "error";
  }
}

async function switchInferenceMode(mode) {
  if (!state.runtime || state.switchingMode) return;
  const activeMode = state.runtime.inference?.active_mode
    || state.runtime.current.detector.mode;
  if (activeMode === mode) return;

  state.switchingMode = true;
  renderInferenceMode(state.runtime);
  try {
    const payload = await apiFetch("/api/v1/runtime-settings", {
      method: "PATCH",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({detector: {mode}}),
    });
    state.switchingMode = false;
    renderRuntimeSettings(payload);
    showToast(mode === "gpu" ? "GPU 模型识别已启用" : "已切换到 NOOP 仅记录模式");
    await loadHealth();
  } catch (error) {
    state.switchingMode = false;
    showToast(error.message, true);
    await loadRuntimeSettings();
  }
}

function setRangeValue(id, value) {
  byId(id).value = String(value);
  byId(`${id}-output`).textContent = Number(value).toFixed(2);
}

function renderModules(current, statuses) {
  const values = current.modules;
  const list = byId("module-list");
  list.replaceChildren();
  Object.entries(MODULE_LABELS).forEach(([moduleId, label]) => {
    const status = statuses[moduleId] || {status: "unknown"};
    const row = document.createElement("div");
    row.className = "module-row";

    const name = document.createElement("div");
    name.className = "module-name";
    const strong = document.createElement("strong");
    strong.textContent = label;
    const reason = document.createElement("small");
    reason.textContent = MODULE_DESCRIPTIONS[moduleId];
    reason.title = reason.textContent;
    name.append(strong, reason);

    const stateLabel = document.createElement("span");
    stateLabel.className = `module-state ${status.status}`;
    stateLabel.textContent = statusText(status.status);

    const toggle = document.createElement("label");
    toggle.className = "switch";
    toggle.title = `${label}开关`;
    const input = document.createElement("input");
    input.type = "checkbox";
    input.dataset.moduleId = moduleId;
    input.checked = Boolean(values[moduleId]);
    input.setAttribute("aria-label", `${label}开关`);
    input.addEventListener("change", markSettingsDirty);
    const track = document.createElement("span");
    toggle.append(input, track);
    row.append(name, stateLabel, toggle);
    list.appendChild(row);
  });
}

function statusText(status) {
  return {
    ready: "就绪",
    disabled: "已停用",
    unavailable: "不可用",
    unreadable: "未识别成功",
    confirmed: "识别成功",
    detected: "检测成功",
    metadata_only: "仅元数据",
    unknown: "未知",
  }[status] || status;
}

function reasonText(reason) {
  if (!reason) return "";
  if (REASON_LABELS[reason]) return REASON_LABELS[reason];
  if (String(reason).startsWith("expected_4_digits_but_found_")) {
    return "检测到的数字位数与预期 4 位不一致";
  }
  return String(reason).replaceAll("_", " ");
}

function markSettingsDirty() {
  const label = byId("settings-state");
  label.textContent = "未保存";
  label.className = "save-state dirty";
}

function markSettingsSaved() {
  const label = byId("settings-state");
  label.textContent = "已同步";
  label.className = "save-state saved";
}

function currentSettingsPatch() {
  const modules = {};
  document.querySelectorAll("[data-module-id]").forEach((input) => {
    modules[input.dataset.moduleId] = input.checked;
  });
  return {
    detector: {confidence: Number(byId("detector-confidence").value)},
    pipeline: {fusion_iou: Number(byId("fusion-iou").value)},
    modules,
  };
}

async function loadRuntimeSettings() {
  try {
    renderRuntimeSettings(await apiFetch("/api/v1/runtime-settings"));
  } catch (error) {
    byId("settings-state").textContent = "读取失败";
    showToast(error.message, true);
  }
}

async function saveRuntimeSettings() {
  const button = byId("save-settings");
  button.disabled = true;
  try {
    const payload = await apiFetch("/api/v1/runtime-settings", {
      method: "PATCH",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(currentSettingsPatch()),
    });
    renderRuntimeSettings(payload);
    showToast("参数已保存");
    await loadHealth();
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function resetRuntimeSettings() {
  if (!window.confirm("恢复项目默认参数？历史识别结果不会自动重跑。")) return;
  const button = byId("reset-settings");
  button.disabled = true;
  try {
    renderRuntimeSettings(await apiFetch("/api/v1/runtime-settings/reset", {method: "POST"}));
    showToast("已恢复默认参数");
    await loadHealth();
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function loadHealth() {
  const badge = byId("health-badge");
  try {
    const health = await apiFetch("/health");
    badge.className = "health-badge online";
    const modeLabel = health.inference_mode === "gpu"
      ? "GPU"
      : String(health.inference_mode || health.detector).toUpperCase();
    badge.lastElementChild.textContent = `${modeLabel} · 上位机在线`;
    byId("stat-total").textContent = health.captures_total;
    byId("stat-processed").textContent = health.captures_processed;
    byId("stat-failed").textContent = health.captures_failed;
    byId("stat-received").textContent = Math.max(
      0,
      health.captures_total - health.captures_processed - health.captures_failed,
    );
  } catch (_error) {
    badge.className = "health-badge offline";
    badge.lastElementChild.textContent = "上位机连接失败";
  }
}
