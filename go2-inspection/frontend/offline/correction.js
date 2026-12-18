"use strict";

function buildStationOverrideSection(capture) {
  const section = detailSection("编号人工确认");
  const station = capture.result?.modules?.station_number || {};
  const modelStation = capture.original_result?.modules?.station_number || station;
  const model = document.createElement("p");
  const modelConfidence = Number(modelStation.confidence);
  model.textContent = modelStation.number == null
    ? "模型结果：未获得可信编号；原始证据图见上方任务图片。"
    : `模型结果：${modelStation.number} 号${Number.isFinite(modelConfidence)
      ? `，置信度 ${(modelConfidence * 100).toFixed(1)}%` : ""}；原始证据图见上方任务图片。`;
  const current = document.createElement("p");
  current.textContent = station.number == null
    ? "模型未获得可信编号，请人工输入 1–5。"
    : `当前有效编号：${station.number} 号${station.source === "manual" ? "（人工）" : "（模型）"}`;
  const form = document.createElement("div");
  form.className = "form-grid";
  form.append(
    formField("编号 1–5", "station-number-override", "number", false),
    formField("操作人", "station-operator", "text", true),
    formField("确认原因", "station-reason", "text", false),
  );
  const number = form.querySelector("#station-number-override");
  number.min = "1";
  number.max = "5";
  number.step = "1";
  if (station.number != null) number.value = station.number;
  const actions = document.createElement("div");
  actions.className = "detail-actions";
  const restore = document.createElement("button");
  restore.className = "button button-quiet";
  restore.type = "button";
  restore.textContent = "恢复模型结果";
  restore.addEventListener("click", () => saveStationOverride(null));
  const save = document.createElement("button");
  save.className = "button button-primary";
  save.type = "button";
  save.textContent = "保存人工编号";
  save.addEventListener("click", () => {
    const value = Number(byId("station-number-override").value);
    if (!Number.isInteger(value) || value < 1 || value > 5) {
      showToast("编号必须是 1–5 的整数", true);
      return;
    }
    saveStationOverride(value);
  });
  actions.append(restore, save);
  section.append(model, current, form, actions);
  return section;
}

async function saveStationOverride(number) {
  const operator = byId("station-operator").value.trim();
  if (!operator) {
    showToast("请填写编号确认操作人", true);
    return;
  }
  try {
    await apiFetch(
      `/api/v1/results/${encodeURIComponent(state.selectedCaptureId)}/station-number`,
      {
        method: "PATCH",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          number,
          operator,
          reason: byId("station-reason").value.trim() || null,
        }),
      },
    );
    showToast(number == null ? "已恢复模型编号" : `已确认编号 ${number}`);
    await Promise.all([loadRecords(), openDetail(state.selectedCaptureId)]);
  } catch (error) {
    showToast(error.message, true);
  }
}

function buildCorrectionSection(capture) {
  const section = detailSection("人工复核");
  const heading = section.querySelector(".detail-section-heading");
  const add = document.createElement("button");
  add.className = "button button-quiet compact";
  add.type = "button";
  add.textContent = "新增对象";
  add.disabled = !capture.result;
  add.addEventListener("click", () => {
    state.correctedObjects.push({
      type: "unknown",
      class: "unknown",
      class_cn: "",
      confidence: null,
      bbox_xyxy: null,
    });
    renderObjectEditors();
  });
  heading.appendChild(add);

  const list = document.createElement("div");
  list.id = "object-editor-list";
  list.className = "object-list";
  section.appendChild(list);

  const advanced = document.createElement("details");
  advanced.className = "advanced-json";
  const summary = document.createElement("summary");
  summary.textContent = "高级 JSON 编辑";
  const textarea = document.createElement("textarea");
  textarea.id = "objects-json";
  textarea.spellcheck = false;
  const apply = document.createElement("button");
  apply.className = "button button-quiet compact";
  apply.type = "button";
  apply.textContent = "应用 JSON";
  apply.addEventListener("click", applyObjectsJson);
  advanced.append(summary, textarea, apply);
  section.appendChild(advanced);

  const form = document.createElement("div");
  form.className = "form-grid";
  form.append(
    formField("操作人", "correction-operator", "text", true),
    formField("修正原因", "correction-reason", "text", false),
  );
  section.appendChild(form);

  const actions = document.createElement("div");
  actions.className = "detail-actions";
  const reprocess = document.createElement("button");
  reprocess.className = "button button-warning";
  reprocess.type = "button";
  reprocess.textContent = "按当前参数重新处理";
  reprocess.addEventListener("click", reprocessSelected);
  const save = document.createElement("button");
  save.className = "button button-primary";
  save.type = "button";
  save.textContent = "保存人工修正";
  save.disabled = !capture.result;
  save.addEventListener("click", saveCorrection);
  actions.append(reprocess, save);
  section.appendChild(actions);

  window.setTimeout(renderObjectEditors, 0);
  return section;
}

function formField(labelText, id, type, required) {
  const label = document.createElement("label");
  const span = document.createElement("span");
  span.textContent = `${labelText}${required ? " *" : ""}`;
  const input = document.createElement("input");
  input.id = id;
  input.type = type;
  input.required = required;
  label.append(span, input);
  return label;
}

function renderObjectEditors() {
  const list = byId("object-editor-list");
  if (!list) return;
  list.replaceChildren();
  if (!state.correctedObjects.length) {
    const empty = document.createElement("div");
    empty.className = "drawer-empty";
    empty.textContent = "当前结果没有识别对象，可点击“新增对象”人工补充。";
    list.appendChild(empty);
  }
  state.correctedObjects.forEach((object, index) => {
    const editor = document.createElement("article");
    editor.className = "object-editor";
    const header = document.createElement("div");
    header.className = "object-editor-header";
    const title = document.createElement("strong");
    title.textContent = `对象 ${index + 1}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "删除对象";
    remove.addEventListener("click", () => {
      state.correctedObjects.splice(index, 1);
      renderObjectEditors();
    });
    header.append(title, remove);

    const fields = document.createElement("div");
    fields.className = "object-fields";
    fields.append(
      objectField(index, "类型", "type", object.type ?? ""),
      objectField(index, "类别 ID", "class", object.class ?? ""),
      objectField(index, "中文名称", "class_cn", object.class_cn ?? ""),
      objectField(index, "置信度", "confidence", object.confidence ?? "", "number"),
      bboxField(index, object.bbox_xyxy),
    );
    editor.append(header, fields);
    list.appendChild(editor);
  });
  syncObjectsJson();
}

function objectField(index, labelText, key, value, type = "text") {
  const label = document.createElement("label");
  const span = document.createElement("span");
  span.textContent = labelText;
  const input = document.createElement("input");
  input.type = type;
  input.value = value;
  if (type === "number") {
    input.min = "0";
    input.max = "1";
    input.step = "0.01";
  }
  input.addEventListener("input", () => {
    const next = type === "number"
      ? (input.value === "" ? null : Number(input.value))
      : input.value;
    state.correctedObjects[index][key] = next;
    syncObjectsJson();
  });
  label.append(span, input);
  return label;
}

function bboxField(index, bbox) {
  const label = document.createElement("label");
  label.className = "bbox-field";
  const span = document.createElement("span");
  span.textContent = "边框 xyxy（留空表示无框）";
  const inputs = document.createElement("div");
  inputs.className = "bbox-inputs";
  const values = Array.isArray(bbox) ? bbox : ["", "", "", ""];
  ["x1", "y1", "x2", "y2"].forEach((name, position) => {
    const input = document.createElement("input");
    input.type = "number";
    input.step = "0.1";
    input.placeholder = name;
    input.value = values[position] ?? "";
    input.addEventListener("input", () => {
      const all = Array.from(inputs.querySelectorAll("input")).map((item) =>
        item.value === "" ? null : Number(item.value)
      );
      state.correctedObjects[index].bbox_xyxy = all.every((item) => item === null)
        ? null
        : all;
      syncObjectsJson();
    });
    inputs.appendChild(input);
  });
  label.append(span, inputs);
  return label;
}

function syncObjectsJson() {
  const textarea = byId("objects-json");
  if (textarea) textarea.value = JSON.stringify(state.correctedObjects, null, 2);
}

function applyObjectsJson() {
  const previous = state.correctedObjects;
  try {
    const parsed = JSON.parse(byId("objects-json").value);
    if (!Array.isArray(parsed)) throw new Error("对象 JSON 必须是数组");
    state.correctedObjects = parsed;
    validateCorrectedObjects();
    renderObjectEditors();
    showToast("已应用 JSON 内容");
  } catch (error) {
    state.correctedObjects = previous;
    showToast(`JSON 格式错误：${error.message}`, true);
  }
}

async function saveCorrection() {
  const operator = byId("correction-operator").value.trim();
  if (!operator) {
    showToast("请填写操作人", true);
    byId("correction-operator").focus();
    return;
  }
  try {
    validateCorrectedObjects();
  } catch (error) {
    showToast(error.message, true);
    return;
  }
  try {
    await apiFetch(
      `/api/v1/results/${encodeURIComponent(state.selectedCaptureId)}/correction`,
      {
        method: "PATCH",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          objects: state.correctedObjects,
          operator,
          reason: byId("correction-reason").value.trim() || null,
        }),
      },
    );
    showToast("人工修正已保存，原模型结果仍保留");
    await Promise.all([loadRecords(), openDetail(state.selectedCaptureId)]);
  } catch (error) {
    showToast(error.message, true);
  }
}

function validateCorrectedObjects() {
  state.correctedObjects.forEach((object, index) => {
    if (!object || typeof object !== "object" || Array.isArray(object)) {
      throw new Error(`对象 ${index + 1} 必须是有效对象`);
    }
    if (!String(object.type || "").trim() || !String(object.class || "").trim()) {
      throw new Error(`对象 ${index + 1} 必须填写类型和类别 ID`);
    }
    if (object.confidence !== null && object.confidence !== undefined) {
      const confidence = Number(object.confidence);
      if (!Number.isFinite(confidence) || confidence < 0 || confidence > 1) {
        throw new Error(`对象 ${index + 1} 的置信度必须在 0–1 之间`);
      }
    }
    if (object.bbox_xyxy !== null && object.bbox_xyxy !== undefined) {
      if (!Array.isArray(object.bbox_xyxy)
          || object.bbox_xyxy.length !== 4
          || object.bbox_xyxy.some((value) => !Number.isFinite(value))) {
        throw new Error(`对象 ${index + 1} 的边框必须完整填写四个数字`);
      }
      const [x1, y1, x2, y2] = object.bbox_xyxy;
      if (x2 <= x1 || y2 <= y1) {
        throw new Error(`对象 ${index + 1} 的边框右下角必须大于左上角`);
      }
    }
  });
}

async function reprocessSelected() {
  if (!state.selectedCaptureId) return;
  if (!window.confirm("使用当前全局参数重新处理此任务？旧人工修正会停用但不会删除。")) return;
  try {
    await apiFetch(
      `/api/v1/results/${encodeURIComponent(state.selectedCaptureId)}/reprocess`,
      {method: "POST"},
    );
    showToast("重新处理完成");
    await Promise.all([loadMonitoring(), openDetail(state.selectedCaptureId)]);
  } catch (error) {
    showToast(error.message, true);
  }
}

function buildAuditSection(capture) {
  const section = detailSection("修正审计记录");
  const list = document.createElement("div");
  list.className = "audit-list";
  if (!capture.corrections.length) {
    const empty = document.createElement("div");
    empty.className = "drawer-empty";
    empty.textContent = "暂无人工修正记录";
    list.appendChild(empty);
  }
  capture.corrections.forEach((entry) => {
    const item = document.createElement("div");
    item.className = "audit-item";
    const main = document.createElement("span");
    const operator = document.createElement("strong");
    operator.textContent = entry.operator;
    main.append(operator, document.createTextNode(` · ${entry.reason || "未填写原因"}`));
    const time = document.createElement("span");
    time.textContent = `${formatDate(entry.created_at)} · ${entry.active ? "当前有效" : "历史"}`;
    item.append(main, time);
    list.appendChild(item);
  });
  section.appendChild(list);
  return section;
}

function detailSection(titleText) {
  const section = document.createElement("section");
  section.className = "detail-section";
  const heading = document.createElement("div");
  heading.className = "detail-section-heading";
  const title = document.createElement("h3");
  title.textContent = titleText;
  heading.appendChild(title);
  section.appendChild(heading);
  return section;
}
