"use strict";

async function loadOfflineBatches() {
  try {
    const payload = await apiFetch("/api/v1/offline-batches");
    state.offlineBatches = payload.items || [];
    state.inboxPath = payload.inbox_path || "dataset_inbox";
    byId("inbox-path").textContent = state.inboxPath;
    renderOfflineBatches();
    renderBatchFilter();
  } catch (error) {
    const list = byId("offline-batch-list");
    list.replaceChildren();
    const empty = document.createElement("div");
    empty.className = "batch-empty";
    empty.textContent = `收件箱扫描失败：${error.message}`;
    list.appendChild(empty);
  }
}

function renderBatchFilter() {
  const select = byId("batch-filter");
  const selected = select.value;
  select.replaceChildren();
  const all = document.createElement("option");
  all.value = "";
  all.textContent = "全部批次";
  select.appendChild(all);
  state.offlineBatches.forEach((batch) => {
    if (batch.status === "discovered" && !batch.capture_succeeded) return;
    const option = document.createElement("option");
    option.value = batch.batch_id;
    option.textContent = batch.batch_id;
    select.appendChild(option);
  });
  if ([...select.options].some((option) => option.value === selected)) {
    select.value = selected;
  }
  updateExportLinks();
}

function updateExportLinks() {
  const filters = new URLSearchParams();
  const status = byId("status-filter").value;
  const station = byId("station-filter").value.trim();
  const batch = byId("batch-filter").value;
  if (status) filters.set("status", status);
  if (station) filters.set("station_id", station);
  if (batch) filters.set("batch_id", batch);
  const suffix = filters.toString();
  byId("export-csv").href = `/api/v1/export?format=csv${suffix ? `&${suffix}` : ""}`;
  byId("export-json").href = `/api/v1/export?format=json${suffix ? `&${suffix}` : ""}`;
}

function renderOfflineBatches() {
  const list = byId("offline-batch-list");
  list.replaceChildren();
  if (!state.offlineBatches.length) {
    const empty = document.createElement("div");
    empty.className = "batch-empty";
    empty.textContent = "未发现离线数据，请把 U 盘根目录的 gas、thermal、visible 复制到收件箱。";
    list.appendChild(empty);
    return;
  }
  state.offlineBatches.forEach((batch) => list.appendChild(offlineBatchCard(batch)));
}

function offlineBatchCard(batch) {
  const card = document.createElement("article");
  card.className = `offline-batch-card ${batch.status}`;

  const heading = document.createElement("div");
  heading.className = "batch-card-heading";
  const name = document.createElement("strong");
  name.textContent = batch.batch_id;
  name.title = batch.batch_id;
  const stateChip = document.createElement("span");
  stateChip.className = `batch-state ${batch.status}`;
  stateChip.textContent = BATCH_STATUS_LABELS[batch.status] || batch.status;
  heading.append(name, stateChip);
  card.appendChild(heading);

  const metrics = document.createElement("div");
  metrics.className = "batch-metrics";
  const finished = Number(batch.capture_succeeded || 0) + Number(batch.capture_failed || 0);
  const gasAnalysis = batch.gas_analysis || null;
  metrics.append(
    batchMetric("可见光抓拍", `${finished} / ${batch.capture_total || 0}`,
      `${batch.capture_failed || 0} 个失败`),
    batchMetric(
      "气体记录",
      gasAnalysis ? gasStatusLabel(gasAnalysis.status) : String(batch.gas_row_count || 0),
      gasAnalysis
        ? `按通道汇总：有效记录 ${gasAnalysis.normal_count || 0}，报警记录 ${gasAnalysis.abnormal_count || 0}`
        : "导入后按气体通道独立汇总有效读数与报警状态",
    ),
    batchMetric("红外热像", String(batch.thermal_frame_count || 0), "最高温 > 45℃ 时输出热源图片"),
  );
  card.appendChild(metrics);

  for (const event of batch.heat_sources || []) {
    const link = document.createElement("a");
    link.href = `/api/v1/offline-batches/${encodeURIComponent(batch.batch_id)}/heat-sources/${encodeURIComponent(event.sample_key)}`;
    link.target = "_blank";
    link.rel = "noopener";
    const image = document.createElement("img");
    image.loading = "lazy";
    image.width = 120;
    image.alt = `热源识别 · ${formatDate(event.captured_at)} · ${event.maximum_c}℃`;
    image.title = image.alt;
    image.src = link.href;
    link.appendChild(image);
    card.appendChild(link);
  }

  if (gasAnalysis && (gasAnalysis.abnormal_events || []).length) {
    const events = document.createElement("ul");
    events.className = "batch-gas-events";
    gasAnalysis.abnormal_events.slice(0, 3).forEach((event) => {
      const item = document.createElement("li");
      item.textContent = `气体异常 ${formatDate(event.timestamp)}：${event.data}`;
      events.appendChild(item);
    });
    if (gasAnalysis.abnormal_events.length > 3) {
      const remainder = document.createElement("li");
      remainder.textContent = `另有 ${gasAnalysis.abnormal_events.length - 3} 条气体异常记录`;
      events.appendChild(remainder);
    }
    card.appendChild(events);
  }

  const progressCopy = document.createElement("div");
  progressCopy.className = "batch-progress-copy";
  const stage = document.createElement("span");
  stage.textContent = batchProgressText(batch);
  const percent = document.createElement("strong");
  percent.textContent = `${Math.round(Number(batch.progress_percent || 0))}%`;
  progressCopy.append(stage, percent);
  const track = document.createElement("div");
  track.className = "batch-progress-track";
  const value = document.createElement("div");
  value.className = "batch-progress-value";
  value.style.width = `${Math.max(0, Math.min(100, Number(batch.progress_percent || 0)))}%`;
  track.appendChild(value);
  card.append(progressCopy, track);

  const diagnostics = [...(batch.diagnostics || [])];
  if (batch.first_item_error) diagnostics.unshift({message: batch.first_item_error});
  if (batch.error) diagnostics.unshift({message: batch.error});
  if (diagnostics.length) {
    const warnings = document.createElement("ul");
    warnings.className = "batch-diagnostics";
    diagnostics.slice(0, 3).forEach((entry) => {
      const item = document.createElement("li");
      const location = entry.path ? `${entry.path}：` : "";
      item.textContent = `${location}${entry.message || "数据校验警告"}`;
      warnings.appendChild(item);
    });
    if (diagnostics.length > 3) {
      const remainder = document.createElement("li");
      remainder.textContent = `另有 ${diagnostics.length - 3} 条诊断信息`;
      warnings.appendChild(remainder);
    }
    card.appendChild(warnings);
  }
  const liveRoute = batch.batch_id.startsWith("live-");
  if (!liveRoute && batch.source_available === false) {
    const missing = document.createElement("p");
    missing.className = "batch-source-missing";
    missing.textContent = "收件箱中的原批次目录已不存在，无法继续或重试。";
    card.appendChild(missing);
  }

  const actions = document.createElement("div");
  actions.className = "batch-card-actions";
  if (Number(batch.capture_succeeded || 0) > 0) {
    const results = document.createElement("button");
    results.className = "button button-quiet compact";
    results.type = "button";
    results.textContent = "查看结果";
    results.addEventListener("click", () => showBatchResults(batch.batch_id));
    actions.appendChild(results);
  }
  if (batch.report_available) {
    const report = document.createElement("a");
    report.className = "button button-quiet compact";
    report.href = `/api/v1/offline-batches/${encodeURIComponent(batch.batch_id)}/report.html`;
    report.download = "";
    report.textContent = "下载 HTML 报告";
    actions.appendChild(report);
    const gasLog = document.createElement("a");
    gasLog.className = "button button-quiet compact";
    gasLog.href = `/api/v1/offline-batches/${encodeURIComponent(batch.batch_id)}/gas-log.csv`;
    gasLog.download = "";
    gasLog.textContent = "下载气体日志";
    actions.appendChild(gasLog);
  }
  const acting = state.batchActions.has(batch.batch_id);
  if (batch.status === "discovered") {
    actions.appendChild(batchActionButton(batch, "import", "导入并预检", acting));
  } else if (batch.can_start_detection) {
    actions.appendChild(batchActionButton(
      batch, "confirm-detection", "确认并开始检测", acting,
    ));
  }
  if (batch.can_confirm_report && !liveRoute) {
    actions.appendChild(batchActionButton(
      batch, "confirm-report", "确认结果并开放报告", acting,
    ));
  }
  if (
    !liveRoute && ["completed", "completed_with_errors", "failed"].includes(batch.status)
    && (
      batch.status === "failed"
      || Number(batch.capture_failed || 0) > 0
      || batch.sensor_status === "failed"
    )
  ) {
    actions.appendChild(batchActionButton(batch, "retry", "重试失败项", acting));
  }
  if (batch.status !== "discovered") {
    const remove = document.createElement("button");
    remove.className = "button button-danger compact";
    remove.type = "button";
    remove.textContent = acting ? "正在删除…" : "删除批次";
    remove.disabled = acting || ["queued", "running", "collecting"].includes(batch.status);
    remove.title = remove.disabled && ["queued", "running", "collecting"].includes(batch.status)
      ? "等待批次处理结束后再删除" : "删除系统记录和内部归档，保留收件箱源文件";
    remove.addEventListener("click", () => deleteOfflineBatch(batch));
    actions.appendChild(remove);
  }
  if (actions.childElementCount) card.appendChild(actions);
  return card;
}

async function deleteOfflineBatch(batch) {
  const batchId = batch.batch_id;
  if (state.batchActions.has(batchId)) return;
  const confirmed = window.confirm(
    `确定删除批次 ${batchId}？系统数据库记录、巡检图片和内部传感器归档将被永久删除；dataset_inbox 源文件会保留。`,
  );
  if (!confirmed) return;
  state.batchActions.add(batchId);
  renderOfflineBatches();
  try {
    const payload = await apiFetch(
      `/api/v1/offline-batches/${encodeURIComponent(batchId)}`,
      {method: "DELETE"},
    );
    const warningCount = (payload.cleanup_warnings || []).length;
    showToast(
      warningCount
        ? `批次已删除，但有 ${warningCount} 个内部文件未能清理`
        : "批次及内部归档已删除；收件箱源文件已保留",
      warningCount > 0,
    );
  } catch (error) {
    showToast(error.message, true);
  } finally {
    state.batchActions.delete(batchId);
    await loadMonitoring();
  }
}

async function toggleBatchReadings(card, batchId) {
  const existing = card.querySelector(".batch-readings-editor");
  if (existing) {
    existing.remove();
    return;
  }
  const editor = document.createElement("div");
  editor.className = "batch-readings-editor";
  editor.textContent = "正在读取批次图片…";
  card.appendChild(editor);
  try {
    const batch = await apiFetch(`/api/v1/offline-batches/${encodeURIComponent(batchId)}`);
    renderBatchReadingsEditor(editor, batch);
  } catch (error) {
    editor.textContent = error.message;
  }
}

function renderBatchReadingsEditor(editor, batch) {
  const readings = batch.manual_readings || {};
  const substation = readings.substation || {};
  const pump = readings.pump_room || {};
  const analog = Array.isArray(pump.analog_readings)
    ? pump.analog_readings : [null, null, null];
  editor.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = "批次人工仪表读数";
  const note = document.createElement("small");
  note.textContent = "读数按原样写入报告；修改后需重新确认报告。";
  editor.append(title, note);
  const grid = document.createElement("div");
  grid.className = "batch-readings-grid";
  grid.append(
    readingInput("LED数字表读数", "digital-reading", substation.digital_reading),
    readingInput("指针表 1", "analog-1", analog[0]),
    readingInput("指针表 2", "analog-2", analog[1]),
    readingInput("指针表 3", "analog-3", analog[2]),
    evidenceSelect(
      "LED数字表证据图", "substation-evidence", batch.evidence_candidates || [],
      substation.evidence_capture_id || batch.recommended_evidence?.substation,
    ),
    evidenceSelect(
      "指针表证据图", "pump-evidence", batch.evidence_candidates || [],
      pump.evidence_capture_id || batch.recommended_evidence?.pump_room,
    ),
  );
  editor.appendChild(grid);
  const save = document.createElement("button");
  save.className = "button button-primary compact";
  save.type = "button";
  save.textContent = "保存批次读数";
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      await apiFetch(
        `/api/v1/offline-batches/${encodeURIComponent(batch.batch_id)}/manual-readings`,
        {
          method: "PATCH",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            substation: {
              digital_reading: editor.querySelector('[data-reading="digital-reading"]').value,
              evidence_capture_id: editor.querySelector('[data-reading="substation-evidence"]').value || null,
            },
            pump_room: {
              analog_readings: [1, 2, 3].map((index) =>
                editor.querySelector(`[data-reading="analog-${index}"]`).value
              ),
              evidence_capture_id: editor.querySelector('[data-reading="pump-evidence"]').value || null,
            },
          }),
        },
      );
      showToast("批次仪表读数已保存，请重新确认报告");
      await loadOfflineBatches();
    } catch (error) {
      save.disabled = false;
      showToast(error.message, true);
    }
  });
  editor.appendChild(save);
}

function readingInput(labelText, field, value) {
  const label = document.createElement("label");
  const span = document.createElement("span");
  span.textContent = labelText;
  const input = document.createElement("input");
  input.type = "text";
  input.dataset.reading = field;
  input.maxLength = 64;
  input.value = value || "";
  input.placeholder = "例如：12.36 V";
  label.append(span, input);
  return label;
}

function evidenceSelect(labelText, field, candidates, selected) {
  const label = document.createElement("label");
  const span = document.createElement("span");
  span.textContent = labelText;
  const select = document.createElement("select");
  select.dataset.reading = field;
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = "未选择";
  select.appendChild(empty);
  candidates.forEach((candidate) => {
    const option = document.createElement("option");
    option.value = candidate.capture_id;
    option.textContent = `${candidate.capture_id} · ${formatDate(candidate.capture_time)}`;
    option.selected = candidate.capture_id === selected;
    select.appendChild(option);
  });
  label.append(span, select);
  return label;
}

function batchMetric(labelText, valueText, noteText) {
  const item = document.createElement("div");
  item.className = "batch-metric";
  const label = document.createElement("span");
  label.textContent = labelText;
  const value = document.createElement("strong");
  value.textContent = valueText;
  const note = document.createElement("small");
  note.textContent = noteText;
  item.append(label, value, note);
  return item;
}

function gasStatusLabel(status) {
  if (status === "normal") return "正常";
  if (status === "abnormal") return "异常";
  return "需复核";
}

function batchProgressText(batch) {
  if (batch.status === "discovered") return "等待导入并执行预检";
  if (batch.status === "awaiting_detection_confirmation") return "预检完成，等待人工确认检测";
  if (batch.status === "collecting") return "控制中心正在采集双路相机和传感器数据";
  if (batch.status === "queued") return "已进入后台队列";
  if (batch.status === "running") return "后台逐包识别中";
  if (batch.status === "completed") return "所有有效抓拍处理完成";
  if (batch.status === "completed_with_errors") return "有效数据已处理，存在警告或失败项";
  return "批次处理失败";
}

function batchActionButton(batch, action, text, acting) {
  const button = document.createElement("button");
  button.className = ["import", "confirm-detection", "confirm-report"].includes(action)
    ? "button button-primary compact"
    : "button button-warning compact";
  button.type = "button";
  button.textContent = acting ? "正在提交…" : text;
  button.disabled = acting || batch.source_available === false;
  button.addEventListener("click", () => performBatchAction(batch.batch_id, action));
  return button;
}

async function performBatchAction(batchId, action) {
  if (state.batchActions.has(batchId)) return;
  const confirmationMessages = {
    "confirm-detection": "确认开始检测这个批次吗？确认后后台才会执行视觉识别。",
    "confirm-report": "确认当前结果可以用于生成报告吗？后续修正或重跑会重新锁定报告。",
    retry: "确认重新预检失败项吗？重试后仍需再次确认才会开始检测。",
  };
  if (confirmationMessages[action] && !window.confirm(confirmationMessages[action])) return;
  state.batchActions.add(batchId);
  renderOfflineBatches();
  try {
    await apiFetch(
      `/api/v1/offline-batches/${encodeURIComponent(batchId)}/${action}`,
      {method: "POST"},
    );
    const successMessages = {
      import: "批次预检完成，请确认后开始检测",
      "confirm-detection": "已确认，批次进入检测队列",
      "confirm-report": "结果已确认，现在可以下载报告",
      retry: "失败项已准备完成，请再次确认后开始检测",
    };
    showToast(successMessages[action] || "批次状态已更新");
  } catch (error) {
    showToast(error.message, true);
  } finally {
    state.batchActions.delete(batchId);
    await loadMonitoring();
  }
}

function showBatchResults(batchId) {
  byId("batch-filter").value = batchId;
  state.page = 0;
  updateExportLinks();
  loadRecords();
  byId("batch-filter").scrollIntoView({behavior: "smooth", block: "center"});
}
