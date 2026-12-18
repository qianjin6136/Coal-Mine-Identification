"use strict";

function recordQuery() {
  const params = new URLSearchParams({
    limit: String(state.pageSize),
    offset: String(state.page * state.pageSize),
  });
  const status = byId("status-filter").value;
  const station = byId("station-filter").value.trim();
  const captureId = byId("capture-search").value.trim();
  const batchId = byId("batch-filter").value;
  if (status) params.set("status", status);
  if (station) params.set("station_id", station);
  if (captureId) params.set("capture_id", captureId);
  if (batchId) params.set("batch_id", batchId);
  return params;
}

async function loadRecords() {
  try {
    const data = await apiFetch(`/api/v1/captures?${recordQuery()}`);
    state.records = data.items;
    state.total = data.total;
    if (state.page > 0 && state.records.length === 0) {
      state.page -= 1;
      return loadRecords();
    }
    renderRecords();
  } catch (error) {
    const body = byId("record-rows");
    body.replaceChildren();
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.className = "empty-cell";
    cell.colSpan = 9;
    cell.textContent = error.message;
    row.appendChild(cell);
    body.appendChild(row);
  }
}

function renderRecords() {
  const shown = state.records;
  const body = byId("record-rows");
  body.replaceChildren();
  if (shown.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.className = "empty-cell";
    cell.colSpan = 9;
    cell.textContent = "暂无匹配的任务记录";
    row.appendChild(cell);
    body.appendChild(row);
  }
  shown.forEach((item) => body.appendChild(recordRow(item)));
  const pageCount = Math.max(1, Math.ceil(state.total / state.pageSize));
  byId("record-summary").textContent = `共 ${state.total} 条，本页显示 ${shown.length} 条`;
  byId("page-label").textContent = `第 ${state.page + 1} / ${pageCount} 页`;
  byId("previous-page").disabled = state.page === 0;
  byId("next-page").disabled = state.page + 1 >= pageCount;
  updateRecordSelection();
}

function recordRow(item) {
  const row = document.createElement("tr");
  row.tabIndex = 0;
  row.addEventListener("click", () => openDetail(item.capture_id));
  row.addEventListener("keydown", (event) => {
    if (event.target === row && (event.key === "Enter" || event.key === " ")) {
      openDetail(item.capture_id);
    }
  });

  const selectionCell = document.createElement("td");
  selectionCell.className = "selection-column";
  const selectionLabel = document.createElement("label");
  selectionLabel.className = "record-select";
  const selection = document.createElement("input");
  selection.type = "checkbox";
  selection.checked = state.selectedRecordIds.has(item.capture_id);
  selection.setAttribute("aria-label", `选择任务 ${item.capture_id}`);
  selection.addEventListener("click", (event) => event.stopPropagation());
  selection.addEventListener("change", () => {
    if (selection.checked) {
      state.selectedRecordIds.add(item.capture_id);
    } else {
      state.selectedRecordIds.delete(item.capture_id);
    }
    updateRecordSelection();
  });
  selectionLabel.addEventListener("click", (event) => event.stopPropagation());
  selectionLabel.appendChild(selection);
  selectionCell.appendChild(selectionLabel);
  row.appendChild(selectionCell);

  appendTextCell(row, formatDate(item.capture_time));

  const idCell = document.createElement("td");
  idCell.className = "capture-cell";
  const id = document.createElement("strong");
  id.textContent = item.capture_id;
  const received = document.createElement("small");
  received.textContent = `接收 ${formatDate(item.received_at)}`;
  idCell.append(id, received);
  row.appendChild(idCell);

  const source = document.createElement("td");
  source.className = "source-cell";
  const station = document.createElement("strong");
  station.textContent = item.station_id || "—";
  const camera = document.createElement("small");
  camera.textContent = item.source_batch_id
    ? `${item.camera_id} · ${item.source_batch_id}`
    : item.camera_id;
  camera.title = item.source_batch_id || "";
  source.append(station, camera);
  row.appendChild(source);
  appendTextCell(row, String(item.image_count));
  appendTextCell(row, String(item.object_count));
  row.appendChild(buildRecognitionTableCell(item.recognition_summary));

  const statusCell = document.createElement("td");
  const status = document.createElement("span");
  status.className = `status-chip ${item.status}`;
  status.textContent = STATUS_LABELS[item.status] || item.status;
  statusCell.appendChild(status);
  if (item.manually_corrected) {
    const corrected = document.createElement("span");
    corrected.className = "status-chip corrected";
    corrected.textContent = "已修正";
    corrected.style.marginLeft = "5px";
    statusCell.appendChild(corrected);
  }
  row.appendChild(statusCell);

  const actionCell = document.createElement("td");
  const actions = document.createElement("div");
  actions.className = "row-actions";
  const viewAction = document.createElement("button");
  viewAction.className = "row-action";
  viewAction.type = "button";
  viewAction.textContent = "查看";
  viewAction.addEventListener("click", (event) => {
    event.stopPropagation();
    openDetail(item.capture_id);
  });
  const deleteAction = document.createElement("button");
  deleteAction.className = "row-action danger";
  deleteAction.type = "button";
  deleteAction.textContent = "删除";
  deleteAction.disabled = state.deletingRecords;
  deleteAction.addEventListener("click", (event) => {
    event.stopPropagation();
    deleteRecords([item.capture_id]);
  });
  actions.append(viewAction, deleteAction);
  actionCell.appendChild(actions);
  row.appendChild(actionCell);
  return row;
}

function buildRecognitionTableCell(summary) {
  const cell = document.createElement("td");
  cell.className = "recognition-cell";
  const headline = document.createElement("strong");
  headline.textContent = recognitionHeadline(summary);
  const status = document.createElement("span");
  const summaryStatus = summary?.status || "unrecognized";
  status.className = `recognition-inline-status ${summaryStatus}`;
  status.textContent = RECOGNITION_STATUS_LABELS[summaryStatus] || summaryStatus;
  const note = document.createElement("small");
  note.textContent = recognitionNote(summary);
  cell.append(headline, status, note);
  return cell;
}

function recognitionHeadline(summary) {
  if (!summary || summary.status === "unrecognized") return "未识别成功";
  if (summary.status === "processing") return "正在识别";
  if (summary.status === "failed") return "识别任务失败";
  const primary = summary.primary;
  if (!primary) return "未识别成功";
  if (primary.source_kind === "module" || primary.source_kind === "manual") {
    return `${primary.source_name}：${primary.display_value || primary.label}`;
  }
  return `${primary.source_name}：检测到${primary.label}`;
}

function recognitionNote(summary) {
  if (!summary) return "没有最终识别摘要";
  if (summary.status === "processing") return "等待模型返回结果";
  if (summary.status === "failed") return summary.error || "处理过程发生错误";
  const notes = [];
  if (summary.primary?.confidence > 0) {
    notes.push(`置信度 ${formatConfidence(summary.primary.confidence)}`);
  }
  const failures = (summary.items || [])
    .filter((item) => item.status === "unrecognized")
    .map((item) => item.source_name);
  if (failures.length) notes.push(`${failures.join("、")}未识别成功`);
  if (!notes.length && !summary.primary) notes.push("没有检测到可确认的目标或读数");
  return notes.join(" · ") || "已获得可信结果";
}

function formatConfidence(value) {
  const confidence = Number(value);
  return Number.isFinite(confidence) ? `${(confidence * 100).toFixed(1)}%` : "—";
}

function updateRecordSelection() {
  const currentIds = state.records.map((item) => item.capture_id);
  const selectedOnPage = currentIds.filter((captureId) =>
    state.selectedRecordIds.has(captureId));
  const selectAll = byId("select-all-records");
  selectAll.disabled = currentIds.length === 0 || state.deletingRecords;
  selectAll.checked = currentIds.length > 0 && selectedOnPage.length === currentIds.length;
  selectAll.indeterminate = selectedOnPage.length > 0
    && selectedOnPage.length < currentIds.length;

  const deleteButton = byId("delete-selected-records");
  const selectedCount = state.selectedRecordIds.size;
  deleteButton.disabled = selectedCount === 0 || state.deletingRecords;
  deleteButton.textContent = selectedCount > 0
    ? `删除所选（${selectedCount}）`
    : "删除所选";
}

async function deleteRecords(captureIds) {
  const uniqueIds = [...new Set(captureIds)];
  if (uniqueIds.length === 0 || state.deletingRecords) return;
  const prompt = uniqueIds.length === 1
    ? `确定删除任务 ${uniqueIds[0]}？其原图、处理图和修正记录也会被永久删除。`
    : `确定删除所选的 ${uniqueIds.length} 条任务？相关图片和修正记录也会被永久删除。`;
  if (!window.confirm(prompt)) return;

  state.deletingRecords = true;
  renderRecords();
  const results = await Promise.allSettled(uniqueIds.map((captureId) =>
    apiFetch(`/api/v1/captures/${encodeURIComponent(captureId)}`, {
      method: "DELETE",
    }).then((payload) => ({captureId, payload}))));
  const successful = results
    .filter((result) => result.status === "fulfilled")
    .map((result) => result.value);
  const deletedIds = successful.map((result) => result.captureId);
  const cleanupWarnings = successful.flatMap(
    (result) => result.payload.cleanup_warnings || [],
  );
  const deletedBatchCount = new Set(successful.flatMap(
    (result) => result.payload.deleted_batch_ids || [],
  )).size;
  const failures = results.filter((result) => result.status === "rejected");
  deletedIds.forEach((captureId) => state.selectedRecordIds.delete(captureId));
  if (state.selectedCaptureId && deletedIds.includes(state.selectedCaptureId)) {
    closeDrawer();
  }
  state.deletingRecords = false;
  await loadMonitoring();
  if (deletedIds.length > 0) {
    const batchMessage = deletedBatchCount > 0
      ? `，并清理 ${deletedBatchCount} 个已空批次` : "";
    showToast(
      cleanupWarnings.length > 0
        ? `已删除 ${deletedIds.length} 条巡检任务${batchMessage}，但有 ${cleanupWarnings.length} 个内部文件未清理`
        : `已删除 ${deletedIds.length} 条巡检任务${batchMessage}`,
      cleanupWarnings.length > 0,
    );
  }
  if (failures.length > 0) {
    const message = failures[0].reason instanceof Error
      ? failures[0].reason.message
      : "部分任务删除失败";
    showToast(`${failures.length} 条任务删除失败：${message}`, true);
  }
}

function appendTextCell(row, text) {
  const cell = document.createElement("td");
  cell.textContent = text;
  row.appendChild(cell);
}

async function loadMonitoring() {
  await Promise.all([loadHealth(), loadRecords(), loadOfflineBatches()]);
}
