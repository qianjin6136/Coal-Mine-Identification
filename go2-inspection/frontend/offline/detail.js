"use strict";

function openDrawer() {
  byId("drawer-overlay").hidden = false;
  byId("result-drawer").classList.add("open");
  byId("result-drawer").setAttribute("aria-hidden", "false");
  document.body.style.overflow = "hidden";
}

function closeDrawer() {
  byId("result-drawer").classList.remove("open");
  byId("result-drawer").setAttribute("aria-hidden", "true");
  byId("drawer-overlay").hidden = true;
  document.body.style.overflow = "";
}

async function openDetail(captureId) {
  state.selectedCaptureId = captureId;
  byId("detail-title").textContent = captureId;
  byId("detail-content").innerHTML = '<div class="drawer-empty">正在读取任务结果…</div>';
  openDrawer();
  try {
    const capture = await apiFetch(`/api/v1/results/${encodeURIComponent(captureId)}`);
    if (state.selectedCaptureId !== captureId) return;
    state.selectedCapture = capture;
    state.correctedObjects = structuredClone(
      (capture.result && capture.result.objects) || []
    );
    renderDetail();
  } catch (error) {
    byId("detail-content").replaceChildren();
    const empty = document.createElement("div");
    empty.className = "drawer-empty";
    empty.textContent = error.message;
    byId("detail-content").appendChild(empty);
  }
}

function renderDetail() {
  const capture = state.selectedCapture;
  byId("detail-title").textContent = capture.capture_id;
  const content = byId("detail-content");
  content.replaceChildren();

  const statusLine = document.createElement("div");
  statusLine.className = "detail-status-line";
  statusLine.appendChild(makeStatusChip(capture.status));
  if (capture.manually_corrected) {
    const corrected = document.createElement("span");
    corrected.className = "status-chip corrected";
    corrected.textContent = "已人工修正";
    statusLine.appendChild(corrected);
  }
  content.appendChild(statusLine);

  const sources = [];
  if (capture.result && capture.result.annotated_image) {
    sources.push({
      label: "标注结果",
      url: `/api/v1/captures/${encodeURIComponent(capture.capture_id)}/annotated?t=${Date.now()}`,
    });
  }
  capture.images.forEach((image, index) => {
    sources.push({
      label: image.original_name || `原图 ${index + 1}`,
      url: `/api/v1/captures/${encodeURIComponent(capture.capture_id)}/images/${image.position}`,
    });
  });
  if (sources.length) {
    const preview = document.createElement("img");
    preview.className = "detail-preview";
    preview.id = "detail-preview";
    preview.src = sources[0].url;
    preview.alt = sources[0].label;
    content.appendChild(preview);

    const thumbnails = document.createElement("div");
    thumbnails.className = "detail-thumbnails";
    sources.forEach((source, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `detail-thumbnail${index === 0 ? " active" : ""}`;
      const image = document.createElement("img");
      image.src = source.url;
      image.alt = "";
      const label = document.createElement("span");
      label.textContent = source.label;
      button.append(image, label);
      button.addEventListener("click", () => {
        preview.src = source.url;
        preview.alt = source.label;
        thumbnails.querySelectorAll(".detail-thumbnail").forEach((item) =>
          item.classList.toggle("active", item === button)
        );
      });
      thumbnails.appendChild(button);
    });
    content.appendChild(thumbnails);
  }

  content.appendChild(buildRecognitionSummarySection(capture));
  content.appendChild(buildMetadataSection(capture));
  if (capture.error) {
    const error = document.createElement("div");
    error.className = "error-box";
    error.textContent = capture.error;
    content.appendChild(error);
  }
  content.appendChild(buildModuleSection(capture));
  if (!capture.source_batch_id?.startsWith("live-")) content.appendChild(buildStationOverrideSection(capture));
  content.appendChild(buildCorrectionSection(capture));
  content.appendChild(buildAuditSection(capture));
}

function makeStatusChip(statusValue) {
  const status = document.createElement("span");
  status.className = `status-chip ${statusValue}`;
  status.textContent = STATUS_LABELS[statusValue] || statusValue;
  return status;
}

function buildRecognitionSummarySection(capture) {
  const section = detailSection("最终识别结果");
  const summary = capture.recognition_summary || {
    status: capture.status === "failed" ? "failed" : "unrecognized",
    primary: null,
    items: [],
    error: capture.error,
  };
  const hero = document.createElement("div");
  hero.className = `recognition-summary ${summary.status}`;
  const status = document.createElement("span");
  status.className = `recognition-summary-status ${summary.status}`;
  status.textContent = RECOGNITION_STATUS_LABELS[summary.status] || summary.status;
  const headline = document.createElement("strong");
  headline.textContent = recognitionHeadline(summary);
  const description = document.createElement("p");
  description.textContent = {
    recognized: "本次任务已获得可确认的最终结果。",
    partial: "已检测到目标，但部分启用模块没有获得可信结果。",
    unrecognized: "本次任务没有获得可确认的目标或读数。",
    processing: "模型正在处理本次任务。",
    failed: summary.error || "本次任务处理失败。",
  }[summary.status] || recognitionNote(summary);
  hero.append(status, headline, description);
  section.appendChild(hero);

  const items = summary.items || [];
  if (!items.length) return section;
  const list = document.createElement("div");
  list.className = "recognition-result-list";
  items.forEach((item) => {
    const card = document.createElement("article");
    card.className = `recognition-result-item ${item.status}`;
    const header = document.createElement("div");
    const source = document.createElement("strong");
    source.textContent = item.source_name;
    const itemStatus = document.createElement("span");
    itemStatus.textContent = RECOGNITION_STATUS_LABELS[item.status]
      || statusText(item.raw_status);
    header.append(source, itemStatus);
    const value = document.createElement("p");
    if (item.status === "unrecognized") {
      value.textContent = "未识别成功";
    } else if (item.source_kind === "detector") {
      value.textContent = `检测到：${item.label}`;
    } else {
      value.textContent = `最终结果：${item.display_value || item.label}`;
    }
    const metadata = document.createElement("small");
    const details = [];
    if (item.source_kind === "detector" && item.value) {
      details.push(`类别 ${item.value}`);
    }
    if (item.confidence > 0) details.push(`置信度 ${formatConfidence(item.confidence)}`);
    if (item.reason) details.push(reasonText(item.reason));
    metadata.textContent = details.join(" · ") || "—";
    card.append(header, value, metadata);
    list.appendChild(card);
  });
  section.appendChild(list);
  return section;
}

function buildMetadataSection(capture) {
  const section = detailSection("任务与只读元数据");
  const grid = document.createElement("div");
  grid.className = "meta-grid";
  [
    ["抓拍时间", formatDate(capture.capture_time)],
    ["接收时间", formatDate(capture.received_at)],
    ["离线批次", capture.source_batch_id || "未关联批次"],
    ["工位", capture.station_id || "—"],
    ["相机", capture.camera_id],
    ["坐标系", capture.robot_pose.frame || "—"],
    ["位姿 X / Y / Yaw", poseText(capture.robot_pose)],
  ].forEach(([label, value]) => grid.appendChild(metaItem(label, value)));
  section.appendChild(grid);

  const parameters = document.createElement("details");
  parameters.className = "metadata-details";
  const summary = document.createElement("summary");
  summary.textContent = "查看本次处理参数快照";
  const pre = document.createElement("pre");
  pre.textContent = JSON.stringify(
    (capture.result && capture.result.processing_parameters) || {},
    null,
    2,
  );
  parameters.append(summary, pre);
  section.appendChild(parameters);
  return section;
}

function poseText(pose) {
  const value = (item) => item === null || item === undefined ? "—" : item;
  return `${value(pose.x_m)} / ${value(pose.y_m)} / ${value(pose.yaw_deg)}`;
}

function metaItem(label, value) {
  const item = document.createElement("div");
  item.className = "meta-item";
  const title = document.createElement("span");
  title.textContent = label;
  const content = document.createElement("strong");
  content.textContent = String(value ?? "—");
  item.append(title, content);
  return item;
}

function buildModuleSection(capture) {
  const section = detailSection("模块识别结果");
  const list = document.createElement("div");
  list.className = "module-result-list";
  const modules = (capture.result && capture.result.modules) || {};
  if (!Object.keys(modules).length) {
    const empty = document.createElement("p");
    empty.className = "drawer-empty";
    empty.textContent = "没有模块结果";
    section.appendChild(empty);
    return section;
  }
  Object.entries(modules).forEach(([moduleId, result]) => {
    if (!Object.hasOwn(MODULE_LABELS, moduleId)) return;
    const card = document.createElement("article");
    card.className = "module-result";
    const title = document.createElement("strong");
    title.textContent = MODULE_LABELS[moduleId];
    const status = document.createElement("span");
    status.textContent = statusText(result.status || "unknown");
    const summary = document.createElement("p");
    summary.textContent = moduleResultText(moduleId, result);
    card.append(title, status, summary);
    list.appendChild(card);
  });
  section.appendChild(list);
  return section;
}

function moduleResultText(moduleId, result) {
  if (result.status === "disabled" || result.enabled === false) {
    return `未启用${result.reason ? `：${reasonText(result.reason)}` : ""}`;
  }
  if (["unreadable", "unavailable"].includes(result.status)) {
    return `未识别成功${result.reason ? `：${reasonText(result.reason)}` : ""}`;
  }
  if (moduleId === "station_number" && result.number !== null && result.number !== undefined) {
    return `最终结果：${result.number} 号`;
  }
  if (moduleId === "digital_meter" && Number.isInteger(result.count)) return `检出 ${result.count} 个LED数字表，读数：${(result.readings || []).join("、") || "未确认"}`;
  if (moduleId === "indicator_lights" && Array.isArray(result.objects)) {
    const colors = { green: "运行灯", yellow: "预警灯", red: "故障灯" };
    const states = { on: "亮", off: "灭", uncertain: "不确定" };
    return result.objects.map(item => `${colors[item.color] || "指示灯"}：${states[item.status] || "未知"}`).join("、");
  }
  const objects = result.objects ?? result.meters;
  if (Array.isArray(objects)) return `识别目标：${objects.length} 个`;
  const preferred = result.raw_text ?? result.number ?? result.value ?? result.present;
  return preferred === null || preferred === undefined ? "识别完成" : `最终结果：${preferred}`;
}
