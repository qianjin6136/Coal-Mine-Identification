"""整批巡检结果判定、聚合与自包含 HTML/气体 CSV 报告生成。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import base64
import csv
from html import escape
from io import StringIO
import mimetypes
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Sequence

from .errors import ReportNotReadyError
from .gas_analysis import classify_gas_channel, format_gas_sample_data
from .modules.detection import DETECTION_ONLY_IDS
from .station_numbers import is_allowed_station_number
from .storage import CaptureRepository
from .thermal_analysis import (
    THERMAL_THRESHOLD_C,
    ThermalAnalysis,
    analyze_thermal_samples,
)

OFFICIAL_ITEMS = {
    1: "全巷道自主巡检行进",
    2: "泥泞区通过",
    3: "浅水区通过",
    4: "热源识别",
    7: "编号牌",
    8: "LED数字表",
    9: "指针表",
    10: "夜视与红外感知",
    11: "自动返航与报告生成",
    12: "斜坡通过（含涉水区坡道）",
    13: "托辊破损检测【备选】",
    15: "气体探测【备选】",
    16: "粉尘/喷淋环境持续工作【备选】",
    17: "支持人员跟随【备选】",
    18: "支持车辆跟随【备选】",
}

OFFICIAL_RESULT_ITEMS = {
    4: ("heat_source",),
    7: ("station_number",),
    8: ("substation_led_meter",),
    9: ("pump_analog_meters",),
    15: ("gas_ch4", "gas_o2", "gas_co", "gas_h2s"),
}

GAS_CSV_FIELDS = (
    "时间", "编号", "CH4(%LEL)", "O2(%VOL)", "CO(ppm)", "H2S(ppm)", "状态"
)

STATUS_NORMAL = "normal"
STATUS_ABNORMAL = "abnormal"
STATUS_REVIEW = "review"
STATUS_NOT_APPLICABLE = "not_applicable"

STATUS_LABELS = {
    STATUS_NORMAL: "正常",
    STATUS_ABNORMAL: "异常",
    STATUS_REVIEW: "需复核",
    STATUS_NOT_APPLICABLE: "不适用",
}

STATUS_PRECEDENCE = {
    STATUS_NOT_APPLICABLE: 0,
    STATUS_NORMAL: 1,
    STATUS_REVIEW: 2,
    STATUS_ABNORMAL: 3,
}

SUPPLEMENTAL_ITEMS = dict(zip(DETECTION_ONLY_IDS, (
    "限速标识", "温度标识", "障碍物", "当心安全（裂缝）",
)))

ITEM_DEFINITIONS = (
    *SUPPLEMENTAL_ITEMS.items(),
    ("heat_source", "温度（数字标牌旁）"),
    ("station_number", "数字标牌"),
    ("substation_led_meter", "数字表"),
    ("pump_analog_meters", "指针表"),
    ("gas_ch4", "CH4"),
    ("gas_o2", "O2"),
    ("gas_co", "CO"),
    ("gas_h2s", "H2S"),
)

VISUAL_ITEM_IDS = {
    "station_number",
    "substation_led_meter",
    "pump_analog_meters",
}

CAPTURE_ITEM_IDS = {
    "station_number",
    "substation_led_meter",
    "pump_analog_meters",
}

GAS_CHANNELS = {
    "ch4": "CH4",
    "o2": "O2",
    "co": "CO",
    "h2s": "H2S",
}

REASON_LABELS = {
    "digital_meter_model_not_trained": "数字表模型尚未训练",
    "station_image_classifier_not_trained": "编号牌模型尚未训练",
    "station_marker_not_detected": "未检测到编号牌",
    "no_confirmed_station_number_readings": "没有可信的编号牌读数",
    "multi_frame_station_numbers_do_not_agree": "多帧编号牌不一致",
    "no_confirmed_frame_readings": "没有可信的数字表读数",
    "multi_frame_readings_do_not_agree": "多帧数字表读数不一致",
    "analog_reference_missing": "缺少指针表正常参考",
    "pointer_not_reliably_detected": "指针未被可靠检测",
    "normal and abnormal reference images are not available": "缺少正常与异常参考图",
}

@dataclass(frozen=True)
class Assessment:
    """报告中的一条检查结论。"""

    item_id: str
    label: str
    status: str
    result: str
    basis: str
    capture_id: str | None = None
    capture_time: str | None = None
    location: str | None = None
    confidence: float | None = None
    evidence_path: str | None = None
    manually_corrected: bool = False
    station_number: int | None = None
    evidence_paths: tuple[str, ...] = ()

@dataclass(frozen=True)
class GasSummary:
    channel: str
    label: str
    unit: str
    minimum: float | None
    maximum: float | None
    normal_count: int
    abnormal_count: int
    review_count: int
    first_abnormal_time: str | None
    status: str
    basis: str
    first_abnormal_data: str | None = None

@dataclass
class BatchReport:
    batch_id: str
    batch_status: str
    generated_at: str
    capture_time_start: str | None
    capture_time_end: str | None
    capture_total: int
    capture_succeeded: int
    capture_failed: int
    gas_row_count: int
    thermal_frame_count: int
    overall_status: str
    overview: list[Assessment]
    details: list[Assessment]
    gas_summaries: list[GasSummary]
    thermal_summary: Assessment
    sensor_samples: list[dict[str, Any]] = field(default_factory=list)
    quality_issues: list[str] = field(default_factory=list)

    @property
    def status_counts(self) -> dict[str, int]:
        counts = {status: 0 for status in STATUS_LABELS}
        for item in self.overview:
            counts[item.status] += 1
        return counts

def build_batch_report(
    repository: CaptureRepository,
    batch_id: str,
) -> BatchReport:
    """从已持久化批次构造可重复生成的报告数据。"""

    batch = repository.get_offline_batch(batch_id)
    if batch["status"] in {"queued", "running"}:
        raise ReportNotReadyError("offline batch is still processing")

    details: list[Assessment] = []
    quality_issues: list[str] = []
    capture_times: list[str] = []
    captures: list[dict[str, Any]] = []

    for item in batch.get("items") or []:
        capture_id = item.get("capture_id")
        if item.get("status") == "succeeded" and capture_id:
            try:
                capture = repository.get_capture(str(capture_id))
            except Exception as exc:  # 报告应尽量产出，并把数据问题留在报告中。
                quality_issues.append(f"抓拍 {capture_id} 无法读取：{exc}")
                continue
            captures.append(capture)
            capture_time = str(capture.get("capture_time") or "")
            if capture_time:
                capture_times.append(capture_time)
            details.extend(_assess_capture(capture))
            if capture.get("error"):
                quality_issues.append(
                    f"抓拍 {capture_id} 处理失败：{capture['error']}"
                )
            result = capture.get("result") or {}
            for warning in result.get("warnings") or []:
                quality_issues.append(f"抓拍 {capture_id}：{warning}")
        elif item.get("status") == "failed":
            quality_issues.append(
                f"批次文件 {item.get('relative_path') or '未知'} 处理失败："
                f"{item.get('error') or '未提供原因'}"
            )

    if not captures:
        details.extend(_empty_capture_assessments())
    details = _apply_meter_readings(batch, captures, details)

    sensor_samples = repository.sensor_samples_for_batch(batch_id)
    gas_summaries = summarize_gas_samples(sensor_samples)
    details.extend(_gas_assessments(gas_summaries))
    thermal_analysis = analyze_thermal_samples(
        sensor_samples, trigger_times=repository.thermal_trigger_times(batch_id)
    )
    thermal_summary = _thermal_assessment(batch, thermal_analysis)
    details.append(thermal_summary)
    details.extend(_thermal_event_assessments(thermal_analysis))

    for diagnostic in batch.get("diagnostics") or []:
        if not isinstance(diagnostic, Mapping):
            continue
        location = diagnostic.get("path") or diagnostic.get("sample_key")
        prefix = f"{location}：" if location else ""
        quality_issues.append(f"{prefix}{diagnostic.get('message') or '数据校验警告'}")
    if batch.get("error"):
        quality_issues.append(f"批次错误：{batch['error']}")

    manually_corrected = sum(
        1 for capture in captures if capture.get("manually_corrected")
    )
    if manually_corrected:
        quality_issues.append(f"本报告采用 {manually_corrected} 条人工修正后的有效结果")
    if thermal_analysis.unreadable_count:
        quality_issues.append(
            f"有 {thermal_analysis.unreadable_count} 帧热像温度元数据不可读，需人工复核"
        )

    overview = _aggregate_overview(details)
    overall_status = max(
        (item.status for item in overview),
        key=lambda value: STATUS_PRECEDENCE[value],
        default=STATUS_REVIEW,
    )
    ordered_times = sorted(capture_times)
    return BatchReport(
        batch_id=batch_id,
        batch_status=str(batch.get("status") or "unknown"),
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        capture_time_start=ordered_times[0] if ordered_times else None,
        capture_time_end=ordered_times[-1] if ordered_times else None,
        capture_total=int(batch.get("capture_total") or 0),
        capture_succeeded=int(batch.get("capture_succeeded") or 0),
        capture_failed=int(batch.get("capture_failed") or 0),
        gas_row_count=int(batch.get("gas_row_count") or 0),
        thermal_frame_count=int(batch.get("thermal_frame_count") or 0),
        overall_status=overall_status,
        overview=overview,
        details=details,
        gas_summaries=gas_summaries,
        thermal_summary=thermal_summary,
        sensor_samples=[dict(sample) for sample in sensor_samples],
        quality_issues=_deduplicate(quality_issues),
    )

def summarize_gas_samples(samples: Sequence[Mapping[str, Any]]) -> list[GasSummary]:
    gas_samples = [
        sample for sample in samples if str(sample.get("sample_type") or "") == "gas"
    ]
    summaries: list[GasSummary] = []
    for channel, label in GAS_CHANNELS.items():
        values: list[float] = []
        units: list[str] = []
        statuses: list[tuple[str | None, str, Mapping[str, Any]]] = []
        for sample in gas_samples:
            sample_status = classify_gas_channel(sample, channel)
            value = _as_float(sample.get(f"{channel}_value"))
            if sample_status is not None and value is not None:
                values.append(value)
            unit = str(sample.get(f"{channel}_unit") or "").strip()
            if unit:
                units.append(unit)
            statuses.append(
                (
                    sample_status,
                    str(sample.get("captured_at") or ""),
                    sample,
                )
            )
        counts = {
            status: sum(1 for current, _, _ in statuses if current == status)
            for status in (STATUS_NORMAL, STATUS_ABNORMAL)
        }
        counts[STATUS_REVIEW] = sum(
            1 for current, _, _ in statuses if current is None
        )
        first_abnormal = next(
            (
                (time, sample)
                for status, time, sample in statuses
                if status == STATUS_ABNORMAL
            ),
            None,
        )
        status = (
            STATUS_ABNORMAL
            if counts[STATUS_ABNORMAL]
            else STATUS_NORMAL
            if counts[STATUS_NORMAL]
            else STATUS_REVIEW
        )
        basis = (
            (
                f"检测到明确气体报警；首次异常 {first_abnormal[0]}；"
                f"{format_gas_sample_data(first_abnormal[1])}"
            )
            if status == STATUS_ABNORMAL
            else "本批次该通道无任何可用数据"
            if status == STATUS_REVIEW
            else "本批次存在有效读数，且未检测到明确报警"
        )
        summaries.append(
            GasSummary(
                channel=channel,
                label=label,
                unit=units[0] if units else "-",
                minimum=min(values) if values else None,
                maximum=max(values) if values else None,
                normal_count=counts[STATUS_NORMAL],
                abnormal_count=counts[STATUS_ABNORMAL],
                review_count=counts[STATUS_REVIEW],
                first_abnormal_time=(first_abnormal[0] if first_abnormal else None),
                status=status,
                basis=basis,
                first_abnormal_data=(
                    format_gas_sample_data(first_abnormal[1])
                    if first_abnormal
                    else None
                ),
            )
        )
    return summaries

def render_report_html(
    report: BatchReport, team_name: str, track_name: str, *, preview: bool = False,
) -> bytes:
    """生成 UTF-8、自包含且保留现用项目原赛项序号的正式报告。"""

    rows: list[str] = []
    report_items = [
        (str(number), title, OFFICIAL_RESULT_ITEMS.get(number, ()))
        for number, title in OFFICIAL_ITEMS.items()
    ] + [("—", label, (item_id,)) for item_id, label in SUPPLEMENTAL_ITEMS.items()]
    for number, title, item_ids in report_items:
        assessments = [item for item in report.overview if item.item_id in item_ids]
        text = "；".join(
            f"{item.label}：{STATUS_LABELS[item.status]}，{item.result}"
            + (f"（{item.basis}）" if item.status == STATUS_REVIEW and item.basis else "")
            for item in assessments
        )
        timestamp = next(
            (item.capture_time for item in report.details if item.item_id in item_ids and item.capture_time),
            "",
        )
        if number == 15 and not timestamp:
            timestamp = next(
                (
                    str(sample.get("captured_at") or "")
                    for sample in report.sensor_samples
                    if sample.get("sample_type") == "gas"
                ),
                "",
            )
        evidence_paths: list[str] = []
        for item in (*assessments, *report.details):
            if item.item_id not in item_ids:
                continue
            for candidate in (item.evidence_path, *item.evidence_paths):
                if candidate and candidate not in evidence_paths:
                    evidence_paths.append(candidate)
        if "heat_source" not in item_ids:
            evidence_paths = evidence_paths[:3]
        images = "".join(_evidence_data_uri(path) for path in evidence_paths)
        if preview and assessments and not images:
            images = "<span class='note'>示意占位</span>"
        rows.append(
            "<tr>"
            f"<td>{number}</td><td>{escape(title)}</td>"
            f"<td>{images}</td><td>{escape(text)}</td><td>{escape(timestamp)}</td>"
            "</tr>"
        )
    css = """
body{font-family:'Microsoft YaHei',sans-serif;color:#17212b;margin:28px;line-height:1.5}
h1{margin:0 0 10px;font-size:26px} .meta{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:16px 0}
.meta div{background:#f1f5f7;padding:9px 12px;border-radius:5px} table{width:100%;border-collapse:collapse;font-size:13px}
th,td{border:1px solid #9aa7b2;padding:7px;vertical-align:top} th{background:#173f5f;color:white} td:first-child{text-align:center;width:38px}
td:nth-child(2){width:190px} td:nth-child(3){width:220px}.evidence{max-width:210px;max-height:150px;display:block;margin:0 0 5px}
 .note{margin-top:18px;color:#52616b;font-size:12px}@media print{body{margin:10mm}.evidence{max-width:180px}}
 .preview-banner{background:#fff2d6;color:#783f00;padding:10px 12px;margin:12px 0;border-left:4px solid #bc750d}
"""
    table_header = (
        "<table><thead><tr><th>序号</th><th>项目名称</th><th>图像</th>"
        "<th>文本数值/结果</th><th>时间戳</th></tr></thead><tbody>"
    )
    preview_banner = (
        "<p class='preview-banner'><b>模拟报告 · 版式草案</b>　"
        "示例数值和结论均为模拟，未使用真实巡检数据。</p>"
        if preview else ""
    )
    document = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{escape(team_name)} 巡检报告</title><style>{css}</style></head><body>"
        "<h1>煤矿机器人巡检报告</h1>"
        f"{preview_banner}<div class='meta'>"
        f"<div><b>团队名称</b><br>{escape(team_name)}</div>"
        f"<div><b>所属赛道</b><br>{escape(track_name)}</div>"
        f"<div><b>报告时间</b><br>{escape(report.generated_at)}</div>"
        "</div>"
        + table_header + "".join(rows[:len(OFFICIAL_ITEMS)]) + "</tbody></table>"
        + "<h2>补充视觉识别结果</h2>"
        + table_header + "".join(rows[len(OFFICIAL_ITEMS):]) + "</tbody></table>"
        + "<p class='note'>主表保留现用赛项原序号；补充视觉项目单独列出。"
        "限速及温度标识的检出仅表示目标定位；数字标牌旁温度取配对热像的整帧最高温，"
        f"超过 {THERMAL_THRESHOLD_C:g}℃ 记为异常。"
        "</p></body></html>"
    )
    return document.encode("utf-8")


def render_report_preview() -> bytes:
    """用固定样例生成与正式报告同版式的独立预览。"""
    captured_at = "2026-12-10 10:21:08"
    examples = (
        ("speed_limit_sign", STATUS_NORMAL, "检出 1 块限速标识"),
        ("temperature_sign", STATUS_NORMAL, "检出 1 块温度标识"),
        ("obstacle", STATUS_ABNORMAL, "检出 1 处障碍物"),
        ("crack_warning", STATUS_REVIEW, "检出裂缝相关目标，待人工核实"),
        ("station_number", STATUS_NORMAL, "识别为 3 号"),
        ("heat_source", STATUS_ABNORMAL, "标牌触发 2 次；匹配 2 帧；最高 48.60℃；超阈值 1 帧"),
        ("substation_led_meter", STATUS_NORMAL, "读数 220.4 V"),
        ("pump_analog_meters", STATUS_NORMAL, "0.32 / 0.34 / 0.31 MPa"),
        ("gas_ch4", STATUS_NORMAL, "范围 0–2 %LEL"),
        ("gas_o2", STATUS_NORMAL, "范围 20.8–21 %VOL"),
        ("gas_co", STATUS_NORMAL, "范围 0–3 ppm"),
        ("gas_h2s", STATUS_NORMAL, "范围 0–1 ppm"),
    )
    labels = dict(ITEM_DEFINITIONS)
    assessments = [
        Assessment(item_id, labels[item_id], status, result, "模拟数据", capture_time=captured_at)
        for item_id, status, result in examples
    ]
    report = BatchReport(
        batch_id="preview", batch_status="completed", generated_at="2026-12-10 10:24:00",
        capture_time_start=captured_at, capture_time_end=captured_at,
        capture_total=12, capture_succeeded=12, capture_failed=0, gas_row_count=24,
        thermal_frame_count=12, overall_status=STATUS_ABNORMAL,
        overview=assessments, details=assessments, gas_summaries=[],
        thermal_summary=next(item for item in assessments if item.item_id == "heat_source"),
    )
    return render_report_html(report, "示例参赛队", "运输巷道、硐室设备智能巡检赛", preview=True)


def render_gas_log_csv(report: BatchReport) -> bytes:
    """按树莓派当前中文七列格式导出独立气体日志。"""

    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=GAS_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for sample in report.sensor_samples:
        if sample.get("sample_type") != "gas":
            continue
        row = sample.get("raw_gas_row")
        if isinstance(row, Mapping) and list(row) == list(GAS_CSV_FIELDS):
            writer.writerow(row)
    return ("\ufeff" + stream.getvalue()).encode("utf-8")

def _evidence_data_uri(path_value: str) -> str:
    path = Path(path_value)
    try:
        payload = path.read_bytes()
    except OSError:
        return ""
    mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(payload).decode("ascii")
    return f"<img class='evidence' src='data:{mime_type};base64,{encoded}' alt='证据图'>"

def _assess_capture(capture: Mapping[str, Any]) -> list[Assessment]:
    result = capture.get("result") if isinstance(capture.get("result"), Mapping) else {}
    objects = [item for item in result.get("objects") or [] if isinstance(item, Mapping)]
    modules = result.get("modules") if isinstance(result.get("modules"), Mapping) else {}
    capture_id = str(capture.get("capture_id") or "")
    capture_time = str(capture.get("capture_time") or "")
    location = _capture_location(capture, objects, modules)
    evidence = _capture_evidence_path(capture, result)
    manual = bool(capture.get("manually_corrected"))
    station_confirmed = _station_confirmed(modules)
    sequence = modules.get("visual_sequence") if isinstance(modules, Mapping) else None
    sequence_phase = (
        str(sequence.get("phase")) if isinstance(sequence, Mapping) else None
    )
    station_phase = sequence_phase in {None, "station_number"}
    facility_phase = sequence_phase in {None, "facility"}

    capture_assessments: list[Assessment] = []
    for item_id, label in SUPPLEMENTAL_ITEMS.items():
        matches = [item for item in objects if item.get("type") == item_id]
        if matches:
            status = STATUS_ABNORMAL if item_id in {"obstacle", "crack_warning"} else STATUS_NORMAL
            capture_assessments.append(Assessment(
                item_id, label, status, f"同帧检出 {len(matches)} 处", "可见光目标检测",
                capture_id, capture_time, location, evidence_path=evidence,
                manually_corrected=manual,
            ))
    station_module = (
        modules.get("station_number") if isinstance(modules, Mapping) else None
    )
    if station_phase and station_confirmed and isinstance(station_module, Mapping):
        station_number = int(station_module["number"])
        capture_assessments.append(
            Assessment(
                "station_number",
                "数字标牌",
                STATUS_NORMAL,
                f"识别为 {station_number} 号",
                (
                    "人工确认的编号结果"
                    if station_module.get("source") == "manual"
                    else "编号识别结果已确认"
                ),
                capture_id,
                capture_time,
                location,
                _as_float(station_module.get("confidence")),
                evidence_path=evidence,
                manually_corrected=manual,
                station_number=station_number,
            )
        )
    elif station_phase:
        capture_assessments.append(
            Assessment(
                "station_number",
                "数字标牌",
                STATUS_REVIEW,
                ("已定位标牌，编号待复核" if any(
                    item.get("type") == "station_marker" for item in objects
                ) else "编号未识别成功"),
                _module_reason(station_module, "没有可信的编号识别结果"),
                capture_id,
                capture_time,
                "编号未知（需复核）",
                manually_corrected=manual,
            )
        )
    facility_assessments: list[Assessment] = []
    if facility_phase:
        facility_assessments.append(
            _digital_assessment(
                None,
                objects,
                capture_id,
                capture_time,
                location,
                evidence,
                manual,
            )
        )
        analog_module = (
            modules.get("analog_meter") if isinstance(modules, Mapping) else None
        )
        facility_assessments.append(
            _analog_assessment(
                analog_module,
                objects,
                capture_id,
                capture_time,
                location,
                evidence,
                manual,
            )
        )
    return [
        *capture_assessments,
        *facility_assessments,
    ]

def _apply_meter_readings(
    batch: Mapping[str, Any],
    captures: Sequence[Mapping[str, Any]],
    details: list[Assessment],
) -> list[Assessment]:
    """批次人工读数优先，否则保留本次模型已确认的读数。"""

    manual = batch.get("manual_readings")
    manual = manual if isinstance(manual, Mapping) else {}
    substation = manual.get("substation")
    substation = substation if isinstance(substation, Mapping) else {}
    pump = manual.get("pump_room")
    pump = pump if isinstance(pump, Mapping) else {}
    digital_value = _clean_text(substation.get("digital_reading"))
    analog_values = pump.get("analog_readings")
    analog_values = (
        [_clean_text(value) for value in analog_values]
        if isinstance(analog_values, list) and len(analog_values) == 3
        else [None, None, None]
    )
    digital_capture = _capture_by_id(
        captures, _clean_text(substation.get("evidence_capture_id"))
    ) or _best_evidence_capture(
        captures, {"digital_meter"}
    )
    pump_capture = _capture_by_id(
        captures, _clean_text(pump.get("evidence_capture_id"))
    ) or _best_evidence_capture(captures, {"analog_meter"})
    detected_digital = next(
        (
            item for item in details
            if item.item_id == "substation_led_meter" and item.status == STATUS_NORMAL
        ),
        None,
    )
    detected_analog = next(
        (
            item for item in details
            if item.item_id == "pump_analog_meters" and item.status == STATUS_NORMAL
        ),
        None,
    )
    kept = [
        item for item in details
        if item.item_id not in {"substation_led_meter", "pump_analog_meters"}
    ]
    if digital_value is None and detected_digital is not None:
        kept.append(detected_digital)
    else:
        has_evidence = digital_capture is not None
        kept.append(
            Assessment(
                "substation_led_meter",
                "LED数字表",
                STATUS_NORMAL if digital_value is not None and has_evidence else STATUS_REVIEW,
                f"表的读数为{digital_value}" if digital_value is not None else "待人工录入数字表读数",
                (
                    ""
                    if digital_value is not None and has_evidence
                    else "需填写本批次数字表读数，并确保本批次检出LED数字表证据图"
                ),
                **_assessment_capture_fields(digital_capture),
                manually_corrected=digital_value is not None,
            )
        )
    if not any(analog_values) and detected_analog is not None:
        kept.append(detected_analog)
    else:
        completed = sum(value is not None for value in analog_values)
        has_evidence = pump_capture is not None
        display = "、".join(
            f"{index + 1}号表：{value or '待录入'}"
            for index, value in enumerate(analog_values)
        )
        kept.append(
            Assessment(
                "pump_analog_meters",
                "指针表",
                STATUS_NORMAL if completed == 3 and has_evidence else STATUS_REVIEW,
                display,
                (
                    ""
                    if completed == 3 and has_evidence
                    else f"已录入 {completed}/3 项；需补齐本批次读数并确保本批次检出指针表证据图"
                ),
                **_assessment_capture_fields(pump_capture),
                manually_corrected=completed > 0,
            )
        )
    return kept

def _best_evidence_capture(
    captures: Sequence[Mapping[str, Any]], object_types: set[str]
) -> Mapping[str, Any] | None:
    """从本批成功抓拍中选择目标置信度最高的证据图。"""

    best: tuple[float, Mapping[str, Any]] | None = None
    for capture in captures:
        result = capture.get("result")
        result = result if isinstance(result, Mapping) else {}
        objects = result.get("objects")
        objects = objects if isinstance(objects, list) else []
        score = max(
            (
                _as_float(item.get("confidence")) or 0.0
                for item in objects
                if isinstance(item, Mapping) and item.get("type") in object_types
            ),
            default=0.0,
        )
        if score > 0 and (best is None or score > best[0]):
            best = (score, capture)
    return best[1] if best is not None else None

def _capture_by_id(
    captures: Sequence[Mapping[str, Any]], capture_id: str | None
) -> Mapping[str, Any] | None:
    if not capture_id:
        return None
    return next(
        (item for item in captures if str(item.get("capture_id") or "") == capture_id),
        None,
    )

def _assessment_capture_fields(capture: Mapping[str, Any] | None) -> dict[str, Any]:
    if capture is None:
        return {
            "capture_id": None,
            "capture_time": None,
            "location": None,
            "evidence_path": None,
        }
    result = capture.get("result") if isinstance(capture.get("result"), Mapping) else {}
    objects = [item for item in result.get("objects") or [] if isinstance(item, Mapping)]
    modules = result.get("modules") if isinstance(result.get("modules"), Mapping) else {}
    return {
        "capture_id": str(capture.get("capture_id") or ""),
        "capture_time": str(capture.get("capture_time") or ""),
        "location": _capture_location(capture, objects, modules),
        "evidence_path": _capture_evidence_path(capture, result),
    }

def _clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None

def _digital_assessment(
    module: object,
    objects: Sequence[Mapping[str, Any]],
    capture_id: str,
    capture_time: str,
    location: str,
    evidence: str | None,
    manual: bool,
) -> Assessment:
    value: object | None = None
    confidence: float | None = None
    if isinstance(module, Mapping) and module.get("status") == "confirmed":
        value = module.get("raw_text")
        if value is None:
            value = module.get("value")
        confidence = _as_float(module.get("confidence"))
    if value is None:
        meters = [item for item in objects if item.get("type") == "digital_meter"]
        for meter in meters:
            value = meter.get("raw_text")
            if value is None:
                value = meter.get("value")
            if value is not None:
                confidence = _as_float(
                    meter.get("reading_confidence") or meter.get("confidence")
                )
                break
    result = f"读数 {value}" if value is not None else "未获得可信数字表读数"
    basis = (
        "LED数字表读数已确认"
        if value is not None
        else _module_reason(module, "数字表不可读、未检测到或模型未运行")
    )
    return Assessment(
        "substation_led_meter", "LED数字表",
        STATUS_NORMAL if value is not None else STATUS_REVIEW, result, basis,
        capture_id, capture_time, location, confidence,
        evidence if value is not None else None, manual,
    )

def _analog_assessment(
    module: object,
    objects: Sequence[Mapping[str, Any]],
    capture_id: str,
    capture_time: str,
    location: str,
    evidence: str | None,
    manual: bool,
) -> Assessment:
    meters = [item for item in objects if item.get("type") == "analog_meter"]
    if not meters and isinstance(module, Mapping):
        meters = [
            item for item in module.get("meters") or [] if isinstance(item, Mapping)
        ]
    readings = [
        value
        for item in meters
        for value in (_meter_display_value(item),)
        if value is not None
    ]
    if readings and len(readings) == 3:
        return Assessment(
            "pump_analog_meters", "指针表", STATUS_NORMAL,
            f"已读取 3/3 个：{'、'.join(readings)}",
            "3 个指针表读数均已确认",
            capture_id, capture_time, location, _max_meter_confidence(meters),
            evidence, manual,
        )
    if meters or (
        isinstance(module, Mapping) and module.get("status") == "confirmed"
    ):
        count = len(meters)
        return Assessment(
            "pump_analog_meters", "指针表", STATUS_REVIEW,
            f"已检出 {count} 个指针表并附证据",
            "本阶段仅检出并插入证据图，读数待人工确认",
            capture_id, capture_time, location, _max_meter_confidence(meters),
            evidence if meters or evidence else None, manual,
        )
    return Assessment(
        "pump_analog_meters", "指针表", STATUS_REVIEW,
        "未检出指针表",
        _module_reason(module, "指针表未检测到或模块未启用"),
        capture_id, capture_time, location, None, None, manual,
    )

def _station_confirmed(modules: Mapping[str, Any] | None) -> bool:
    if not isinstance(modules, Mapping):
        return False
    station = modules.get("station_number")
    if not isinstance(station, Mapping):
        return False
    if station.get("status") != "confirmed":
        return False
    number = station.get("number")
    try:
        value = int(number)
    except (TypeError, ValueError):
        return False
    return is_allowed_station_number(value)

def _empty_capture_assessments() -> list[Assessment]:
    return [
        Assessment(item_id, label, STATUS_REVIEW, "无可用抓拍结果", "批次没有成功处理的可见光抓拍")
        for item_id, label in ITEM_DEFINITIONS
        if item_id in CAPTURE_ITEM_IDS
    ]

def _gas_assessments(summaries: Sequence[GasSummary]) -> list[Assessment]:
    result: list[Assessment] = []
    for item in summaries:
        value_range = (
            f"{_format_number(item.minimum)}–{_format_number(item.maximum)} {item.unit}"
            if item.minimum is not None and item.maximum is not None
            else "无有效读数"
        )
        counts = f"正常 {item.normal_count}，异常 {item.abnormal_count}"
        abnormal_detail = (
            f"；首次异常 {item.first_abnormal_time}；{item.first_abnormal_data}"
            if item.status == STATUS_ABNORMAL
            and item.first_abnormal_time
            and item.first_abnormal_data
            else ""
        )
        result.append(
            Assessment(
                f"gas_{item.channel}", item.label, item.status,
                f"范围 {value_range}；{counts}{abnormal_detail}", item.basis,
                capture_time=item.first_abnormal_time,
            )
        )
    return result

def _thermal_assessment(
    batch: Mapping[str, Any],
    analysis: ThermalAnalysis,
) -> Assessment:
    recorded = int(batch.get("thermal_frame_count") or 0)
    result = (
        f"归档 {recorded} 帧；标牌触发 {analysis.trigger_count} 次；"
        f"同时间匹配 {analysis.frame_count} 帧，温度可读 {analysis.readable_count} 帧"
    )
    if analysis.maximum_c is not None:
        result += f"；匹配热像最高温 {analysis.maximum_c:.2f}℃"
    result += f"；热源图片 {len(analysis.events)} 张"
    if analysis.missing_match_count:
        result += f"；{analysis.missing_match_count} 次触发无同时间热像"
    if analysis.events:
        status = STATUS_ABNORMAL
        basis = f"整帧最高温超过 {THERMAL_THRESHOLD_C:g}℃"
    elif (
        not analysis.readable_count
        or analysis.unreadable_count
        or analysis.missing_match_count
    ):
        status = STATUS_REVIEW
        basis = (
            "未检测到数字标牌触发记录"
            if not analysis.trigger_count
            else "存在热像未匹配、文件不可用或温度不可读"
        )
    else:
        status = STATUS_NORMAL
        basis = f"全部可读热像最高温均未高于 {THERMAL_THRESHOLD_C:.2f}℃"
    return Assessment("heat_source", "温度（数字标牌旁）", status, result, basis)

def _thermal_event_assessments(
    analysis: ThermalAnalysis,
) -> list[Assessment]:
    return [
        Assessment(
            "heat_source", "温度（数字标牌旁）", STATUS_ABNORMAL,
            f"最高温 {event.maximum_c:.2f}℃", f"整帧最高温超过 {THERMAL_THRESHOLD_C:g}℃",
            capture_time=event.captured_at, evidence_path=event.image_path,
        )
        for event in analysis.events
    ]


def _aggregate_overview(details: Sequence[Assessment]) -> list[Assessment]:
    overview: list[Assessment] = []
    for item_id, label in ITEM_DEFINITIONS:
        candidates = [item for item in details if item.item_id == item_id]
        if not candidates:
            overview.append(
                Assessment(item_id, label, STATUS_REVIEW, "无可用结果", "该检查项没有可用数据")
            )
            continue
        if item_id == "station_number":
            overview.append(_aggregate_station_overview(label, candidates))
            continue
        status = max(
            (item.status for item in candidates),
            key=lambda value: STATUS_PRECEDENCE[value],
        )
        representative = next(
            (item for item in candidates if item.status == status), candidates[0]
        )
        evidence_paths = _overview_evidence_paths(item_id, candidates, status)
        basis = representative.basis
        if status == STATUS_NORMAL or (
            status == STATUS_ABNORMAL
            and (item_id in VISUAL_ITEM_IDS or item_id == "heat_source")
            and evidence_paths
        ):
            basis = ""
        overview.append(
            Assessment(
                item_id,
                label,
                status,
                representative.result,
                basis,
                evidence_path=evidence_paths[0] if evidence_paths else None,
                evidence_paths=evidence_paths,
            )
        )
    return overview

def _aggregate_station_overview(
    label: str,
    candidates: Sequence[Assessment],
) -> Assessment:
    confirmed = [item for item in candidates if item.status == STATUS_NORMAL]
    if confirmed:
        numbers = sorted(
            {
                number
                for item in confirmed
                for number in (_assessment_station_number(item),)
                if number is not None
            }
        )
        if numbers:
            result = (
                f"识别为 {numbers[0]} 号"
                if len(numbers) == 1
                else f"识别到 {len(numbers)} 个编号："
                + "、".join(f"{number} 号" for number in numbers)
            )
        else:
            result = confirmed[0].result
        evidence_paths = _overview_evidence_paths(
            "station_number", confirmed, STATUS_NORMAL
        )
        return Assessment(
            "station_number",
            label,
            STATUS_NORMAL,
            result,
            "",
            evidence_path=evidence_paths[0] if evidence_paths else None,
            evidence_paths=evidence_paths,
        )
    representative = max(
        candidates, key=lambda item: STATUS_PRECEDENCE[item.status]
    )
    return Assessment(
        "station_number",
        label,
        representative.status,
        representative.result,
        representative.basis,
    )

def _assessment_station_number(item: Assessment) -> int | None:
    if is_allowed_station_number(item.station_number):
        return int(item.station_number)
    match = re.search(r"(?:识别为|编号)\s*(\d{1,2})\s*号?", item.result)
    if match and is_allowed_station_number(match.group(1)):
        return int(match.group(1))
    return None

def _overview_evidence_paths(
    item_id: str,
    candidates: Sequence[Assessment],
    status: str,
) -> tuple[str, ...]:
    if status == STATUS_NORMAL and item_id not in {
        "station_number",
        "substation_led_meter",
        "pump_analog_meters",
    }:
        return ()
    eligible = [item for item in candidates if item.status == status and item.evidence_path]
    eligible.sort(
        key=lambda item: (
            _temperature_from_result(item.result),
            item.confidence or 0.0,
            item.capture_time or "",
        ),
        reverse=True,
    )
    return _deduplicate_paths(item.evidence_path for item in eligible[:3])

def _temperature_from_result(value: str) -> float:
    match = re.search(r"最高温\s*(-?\d+(?:\.\d+)?)\s*℃", value)
    return float(match.group(1)) if match else float("-inf")

def _deduplicate_paths(values: Iterable[str | None]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(value) for value in values if value))

def _capture_location(
    capture: Mapping[str, Any],
    objects: Sequence[Mapping[str, Any]],
    modules: Mapping[str, Any],
) -> str:
    station_id = str(capture.get("station_id") or "").strip()
    station_module = modules.get("station_number")
    recognized_number = (
        station_module.get("number")
        if isinstance(station_module, Mapping)
        and station_module.get("status") == "confirmed"
        else None
    )
    location = next(
        (str(item.get("location_text")) for item in objects if item.get("location_text")),
        (
            f"{recognized_number} 号牌位置"
            if recognized_number is not None
            else f"{station_id}号区段" if station_id else "未提供区段"
        ),
    )
    pose = capture.get("robot_pose") if isinstance(capture.get("robot_pose"), Mapping) else {}
    coordinates = [pose.get("x_m"), pose.get("y_m"), pose.get("yaw_deg")]
    if any(value is not None for value in coordinates):
        location += (
            f"；{pose.get('frame') or 'map'} "
            f"({_display_optional(coordinates[0])}, {_display_optional(coordinates[1])}, "
            f"{_display_optional(coordinates[2])}°)"
        )
    return location

def _capture_evidence_path(
    capture: Mapping[str, Any], result: Mapping[str, Any]
) -> str | None:
    annotated = result.get("annotated_image")
    if annotated and Path(str(annotated)).is_file():
        return str(annotated)
    for image in capture.get("images") or []:
        if not isinstance(image, Mapping):
            continue
        stored = image.get("stored_path")
        if stored and Path(str(stored)).is_file():
            return str(stored)
    return None

def _module_reason(module: object, fallback: str) -> str:
    if not isinstance(module, Mapping):
        return fallback
    reason = str(module.get("reason") or "").strip()
    return REASON_LABELS.get(reason, reason or fallback)

def _object_label(item: Mapping[str, Any]) -> str:
    return str(item.get("class_cn") or item.get("class") or item.get("type") or "未知目标")

def _max_confidence(items: Sequence[Mapping[str, Any]]) -> float | None:
    values = [_as_float(item.get("confidence")) for item in items]
    finite = [value for value in values if value is not None]
    return max(finite) if finite else None

def _max_meter_confidence(items: Sequence[Mapping[str, Any]]) -> float | None:
    values = [
        _as_float(item.get("meter_confidence") or item.get("confidence"))
        for item in items
    ]
    finite = [value for value in values if value is not None]
    return max(finite) if finite else None

def _meter_display_value(item: Mapping[str, Any]) -> str | None:
    for field in ("raw_text", "value", "reading"):
        value = item.get(field)
        if value is not None and str(value).strip():
            return str(value)
    return None

def _as_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

def _display_optional(value: object) -> str:
    number = _as_float(value)
    return "-" if number is None else f"{number:.2f}"

def _format_number(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.3f}".rstrip("0").rstrip(".")

def _deduplicate(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
