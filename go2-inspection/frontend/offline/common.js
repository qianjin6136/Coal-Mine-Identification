"use strict";

const MODULE_LABELS = {
  station_number: "编号牌",
  digital_meter: "LED数字表",
  analog_meter: "指针表",
  crack: "裂缝",
  indicator_lights: "指示灯",
};

const MODULE_DESCRIPTIONS = {
  station_number: "自动识别编号牌。",
  digital_meter: "检测LED数字表并读取数值。",
  analog_meter: "自动检出三块指针表。",
  crack: "检测混凝土及隧道衬砌裂缝。",
  indicator_lights: "识别指示灯颜色及亮灭状态。",
};

const STATUS_LABELS = {
  received: "识别中",
  processed: "已完成",
  failed: "失败",
};

const BATCH_STATUS_LABELS = {
  discovered: "待导入",
  awaiting_detection_confirmation: "等待检测确认",
  collecting: "实时采集中",
  queued: "等待处理",
  running: "正在处理",
  completed: "处理完成",
  completed_with_errors: "部分完成",
  failed: "处理失败",
};

const RECOGNITION_STATUS_LABELS = {
  processing: "识别中",
  recognized: "识别成功",
  partial: "部分识别",
  unrecognized: "未识别成功",
  failed: "任务失败",
  detected: "检测成功",
};

const REASON_LABELS = {
  no_confirmed_station_number_readings: "没有获得可信的编号牌读数",
  station_number_confidence_below_threshold: "编号候选置信度低于阈值",
  multi_frame_station_numbers_do_not_agree: "多帧编号牌结果不一致",
  multi_frame_majority_confirmed: "多帧多数结果已确认",
  station_number_template_confirmed: "编号模板匹配已确认",
  station_image_classifier_not_trained: "编号牌模型尚未训练",
  station_id_is_not_numeric: "任务工位不是数字编号",
  station_number_outside_allowed_range: "编号牌不在当前模型支持范围内",
  station_marker_not_detected: "YOLO 未检测到编号牌，未执行编号读取",
  invalid_station_marker_bbox: "YOLO 编号牌目标框无效",
  no_confirmed_frame_readings: "没有获得可信的数字表读数",
  normal_and_abnormal_reference_images_are_not_available: "缺少正常与异常参考图",
  "normal and abnormal reference images are not available": "缺少正常与异常参考图",
  disabled_by_configuration: "已在配置中停用",
};

const state = {
  runtime: null,
  offlineBatches: [],
  inboxPath: "dataset_inbox",
  batchActions: new Set(),
  records: [],
  selectedRecordIds: new Set(),
  deletingRecords: false,
  page: 0,
  pageSize: 50,
  total: 0,
  selectedCaptureId: null,
  selectedCapture: null,
  correctedObjects: [],
  switchingMode: false,
  pollTimer: null,
  searchTimer: null,
};

const byId = (id) => document.getElementById(id);

function showToast(message, error = false) {
  const toast = document.createElement("div");
  toast.className = `toast${error ? " error" : ""}`;
  toast.textContent = message;
  byId("toast-region").appendChild(toast);
  window.setTimeout(() => toast.remove(), 4200);
}

async function apiFetch(url, options = {}) {
  const response = await fetch(url, options);
  let data = null;
  try {
    data = await response.json();
  } catch (_error) {
    data = null;
  }
  if (!response.ok) {
    const detail = data && data.detail ? data.detail : `请求失败（HTTP ${response.status}）`;
    throw new Error(detail);
  }
  return data;
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString("zh-CN", {
    hour12: false,
  });
}
