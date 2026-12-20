"""实时巡检与离线工作台共享批次、证据、修正记录和确认状态。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from uuid import uuid4

from .errors import CaptureNotFoundError, ValidationError
from .reporting import GAS_CSV_FIELDS

STATIONS = ("路障识别与绕行", "气体检测", "隧道裂缝识别", "台阶与坡道通行", "高温检测", "机电设备检测")


def now():
    return datetime.now().astimezone().isoformat()


class PatrolStore:
    def __init__(self, repository):
        self.repo = repository
        self.connect = repository._connection
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS live_routes (
                    batch_id TEXT PRIMARY KEY REFERENCES offline_batches(batch_id) ON DELETE CASCADE,
                    station INTEGER NOT NULL DEFAULT 1,
                    team TEXT NOT NULL DEFAULT '',
                    receipts TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS live_reviews ON corrections(capture_id,active);
                CREATE INDEX IF NOT EXISTS live_samples ON sensor_samples(batch_id,sample_type,captured_at);
            """)

    def begin(self, default_team):
        stamp = now()
        key = "live-" + datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute(
                "SELECT team FROM live_routes WHERE team<>'' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            db.execute(
                """INSERT INTO offline_batches
                (batch_id, source_path, discovered_at, queued_at, started_at, detection_confirmed_at,
                status, sensor_status) VALUES (?, ?, ?, ?, ?, ?, 'collecting', 'completed')""",
                (key, str(self.repo.imported_batches_root / key), stamp, stamp, stamp, stamp),
            )
            db.execute(
                "INSERT INTO live_routes(batch_id,team) VALUES (?,?)",
                (key, default_team or (last[0] if last else "")),
            )
        return key

    def finish(self, key=None, interrupted=False):
        # 上位机异常退出时，尚未完成的轮次也要可复核，不能被当作离线队列任务。
        with self.connect() as db:
            db.execute(
                """UPDATE offline_batches SET finished_at=?,
                       status=CASE WHEN capture_failed>0 OR ? THEN 'completed_with_errors' ELSE 'completed' END,
                       error=CASE WHEN ? THEN '上位机采集中断，请核对缺失样本' ELSE error END
                       WHERE status='collecting' AND batch_id IN (SELECT batch_id FROM live_routes)
                       AND (? IS NULL OR batch_id=?)""",
                (now(), interrupted, interrupted, key, key),
            )

    def attach(self, key, capture, error=None):
        with self.connect() as db:
            added = db.execute(
                """INSERT OR IGNORE INTO batch_capture_items
                  (batch_id,relative_path,capture_id,status,error) VALUES (?,?,?,?,?)""",
                (key, capture + ".jpg", capture, "failed" if error else "succeeded", error),
            )
            if added.rowcount:
                db.execute(
                    """UPDATE offline_batches SET capture_total=capture_total+1,
                       capture_succeeded=capture_succeeded+?, capture_failed=capture_failed+?
                       WHERE batch_id=?""",
                    (not error, bool(error), key),
                )

    def sensor(self, key, kind, stamp, values, image=None):
        sample = kind + "-" + hashlib.sha256(stamp.encode()).hexdigest()[:20]
        fields = dict(
            batch_id=key, sample_key=sample, captured_at=stamp, sample_type=kind, sample_id=sample
        )
        if kind == "gas":
            cells, warnings = [], []
            for ch in ("ch4", "o2", "co", "h2s"):
                item = values.get(ch) or {}
                status = item.get("status") or "missing"
                fields.update(
                    {
                        ch + "_value": item.get("value"),
                        ch + "_unit": item.get("unit"),
                        ch + "_status": status,
                    }
                )
                cells.append(item.get("value"))
                if status != "normal":
                    warnings.append(item.get("message") or ch.upper() + " " + status)
            state = "、".join(warnings) or "正常"
            row = dict(zip(GAS_CSV_FIELDS, [stamp, sample, *cells, state]))
            fields.update(raw_row_json=json.dumps(row, ensure_ascii=False), gas_overall_status=state)
            counter = "gas_row_count"
        else:
            path = self.repo.imported_batches_root / key / "thermal" / (sample + ".png")
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(image)
            fields.update(
                thermal_stored_path=str(path),
                thermal_maximum_c=values,
                thermal_metadata_status="valid" if values is not None else "missing",
                thermal_sha256=hashlib.sha256(image).hexdigest(),
            )
            counter = "thermal_frame_count"
        with self.connect() as db:
            inserted = db.execute(
                f"INSERT OR IGNORE INTO sensor_samples ({','.join(fields)}) "
                f"VALUES ({','.join('?' for _ in fields)})",
                tuple(fields.values()),
            )
            if inserted.rowcount:
                db.execute(f"UPDATE offline_batches SET {counter}={counter}+1 WHERE batch_id=?", (key,))

    def route(self, key=None):
        with self.connect() as db:
            row = db.execute(
                """SELECT r.*, b.started_at,b.finished_at,b.status,b.capture_total,
                      b.capture_failed,b.gas_row_count,b.thermal_frame_count,b.report_confirmed_at,b.error
                      FROM live_routes r JOIN offline_batches b USING(batch_id)
                      WHERE (? IS NULL OR r.batch_id=?) ORDER BY r.rowid DESC LIMIT 1""",
                (key, key),
            ).fetchone()
            if row is None:
                if key:
                    raise CaptureNotFoundError(key)
                return None
            result = dict(row)
            result["receipts"] = json.loads(row["receipts"])
            for kind, order in [("gas", "captured_at DESC"), ("thermal", "thermal_maximum_c DESC")]:
                sample = db.execute(
                    f"""SELECT sample_key,captured_at,thermal_maximum_c,raw_row_json
                         FROM sensor_samples WHERE batch_id=? AND sample_type=? ORDER BY {order} LIMIT 1""",
                    (row["batch_id"], kind),
                ).fetchone()
                result[kind] = dict(sample) if sample else None
                if kind == "gas" and sample:
                    result[kind]["readings"] = json.loads(sample["raw_row_json"])
            if result["gas"]:
                result["gas"]["summary"] = gas_text(result["gas"])
            return result

    def update(self, key, action, station, note="", evidence="", team="", sample=""):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM live_routes WHERE batch_id=?", (key,)).fetchone()
            if not row:
                raise CaptureNotFoundError(key)
            if action == "select":
                db.execute("UPDATE live_routes SET station=? WHERE batch_id=?", (station, key))
                return
            if action == "team":
                if not team.strip():
                    raise ValidationError("请填写队名")
                db.execute("UPDATE live_routes SET team=? WHERE batch_id=?", (team.strip(), key))
            else:
                receipts = json.loads(row["receipts"])
                if not note.strip():
                    raise ValidationError("请填写本站的核实结果")
                if (
                    evidence
                    and not db.execute(
                        """SELECT 1 FROM batch_capture_items WHERE batch_id=?
                    AND capture_id=? AND status='succeeded'""",
                        (key, evidence),
                    ).fetchone()
                ):
                    raise ValidationError("证据不属于本轮巡检")
                receipts[str(station)] = dict(note=note.strip(), evidence=evidence, time=now())
                if station in (2, 5):
                    kind = "gas" if station == 2 else "thermal"
                    data = None
                    if sample:
                        saved = db.execute(
                            """SELECT sample_key,captured_at,thermal_maximum_c,raw_row_json
                            FROM sensor_samples WHERE batch_id=? AND sample_type=? AND sample_key=?""",
                            (key, kind, sample),
                        ).fetchone()
                        if not saved:
                            raise ValidationError("传感器样本不属于本轮巡检")
                        data = dict(saved)
                        if kind == "gas":
                            data["readings"] = json.loads(data["raw_row_json"])
                            data["summary"] = gas_text(data)
                    receipts[str(station)]["sample"] = data
                db.execute(
                    "UPDATE live_routes SET receipts=? WHERE batch_id=?",
                    (json.dumps(receipts, ensure_ascii=False), key),
                )
            db.execute("UPDATE offline_batches SET report_confirmed_at=NULL WHERE batch_id=?", (key,))

    def history(self):
        with self.connect() as db:
            return [
                dict(x)
                for x in db.execute("""SELECT batch_id,started_at,status,capture_total
                FROM live_routes r JOIN offline_batches b USING(batch_id) ORDER BY r.rowid DESC""")
            ]

    def frames(self, key, camera=None, station=None, offset=0, limit=40, uid=None):
        with self.connect() as db:
            rows = db.execute(
                """SELECT c.capture_id,c.camera_id,c.station_id,c.capture_time,c.status,c.error
                FROM batch_capture_items i JOIN captures c USING(capture_id)
                WHERE i.batch_id=? AND (? IS NULL OR c.camera_id=?) AND (? IS NULL OR c.station_id=?)
                AND (? IS NULL OR c.capture_id=?) ORDER BY c.received_at DESC LIMIT ? OFFSET ?""",
                (key, camera, camera, station, station, uid, uid, limit, offset),
            ).fetchall()
        effective = self.repo.effective_results([r["capture_id"] for r in rows])
        result = []
        for row in rows:
            item = effective.get(row["capture_id"]) or {}
            result.append(
                dict(
                    row,
                    objects=item.get("objects", []),
                    corrected="manually_corrected" in item.get("warnings", []),
                    mode=item.get("processing_parameters", {}).get("detector", {}).get("mode"),
                    annotated=bool(item.get("annotated_image")),
                )
            )
        for frame in result:
            frame["summary"] = describe(frame)
        return result

    def thermal_path(self, key, sample):
        with self.connect() as db:
            row = db.execute(
                """SELECT thermal_stored_path FROM sensor_samples JOIN live_routes USING(batch_id)
                               WHERE batch_id=? AND sample_key=? AND sample_type='thermal'""",
                (key, sample),
            ).fetchone()
            return row[0] if row else None

    def has(self, key):
        with self.connect() as db:
            return bool(db.execute("SELECT 1 FROM live_routes WHERE batch_id=?", (key,)).fetchone())

    def candidates(self, route):
        """每站保留一组最佳证据。人工修改优先于原始检测，重复帧不增加事件数。"""
        key = route["batch_id"]
        with self.connect() as db:
            rows = db.execute(
                """
                WITH effective AS (
                    SELECT o.capture_id, o.object_type kind, o.confidence score,
                           json_extract(o.data_json,'$.value') reading FROM objects o
                    JOIN batch_capture_items i USING(capture_id)
                    WHERE i.batch_id=? AND i.status='succeeded' AND NOT EXISTS (
                        SELECT 1 FROM corrections x WHERE x.capture_id=o.capture_id AND x.active=1)
                    UNION ALL
                    SELECT x.capture_id, json_extract(j.value,'$.type'), json_extract(j.value,'$.confidence'), json_extract(j.value,'$.value')
                    FROM corrections x JOIN batch_capture_items i USING(capture_id),
                         json_each(x.corrected_result_json, '$.objects') j WHERE x.active=1 AND i.status='succeeded' AND i.batch_id=?
                )
                SELECT capture_id, CASE WHEN kind='crack' THEN 3 ELSE 6 END target,
                       count(*) n, max(score) confidence FROM effective
                WHERE kind IN ('crack','digital_meter','indicator_lights')
                GROUP BY target, capture_id ORDER BY count(reading) DESC, CASE WHEN target=6 THEN min(count(*),6) END DESC,
                    confidence DESC, capture_id DESC
                """,
                (key, key),
            ).fetchall()
        out = {}
        for row in rows:
            target = str(row["target"])
            if target not in out:
                frames = self.frames(key, uid=row["capture_id"])
                if frames:
                    out[target] = frames[0]
            if len(out) == 2:
                break
        return out

    def reprocessed(self, key, uid, error=None):
        """重识别成功或失败都反映到批次统计，不产生第二条抓拍。"""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                """UPDATE batch_capture_items SET status=?, error=?
                WHERE batch_id=? AND capture_id=? AND batch_id IN (SELECT batch_id FROM live_routes)""",
                ("failed" if error else "succeeded", error, key, uid),
            )
            if changed.rowcount:
                _, failed = self.repo._refresh_offline_batch_counts(db, key)
                db.execute(
                    """UPDATE offline_batches SET report_confirmed_at=NULL, status=CASE
                    WHEN status='collecting' THEN status WHEN ? OR error IS NOT NULL THEN 'completed_with_errors'
                    ELSE 'completed' END WHERE batch_id=?""",
                    (failed, key),
                )

    def validate_report(self, key):
        route = self.route(key)
        if not route["team"]:
            raise ValidationError("请先在巡检任务中保存队名")
        missing = [str(i) for i in range(1, 7) if str(i) not in route["receipts"]]
        if missing:
            raise ValidationError("请先核实第 " + "、".join(missing) + " 站并提交回执")
        for receipt in route["receipts"].values():
            if receipt["evidence"] and not self.frames(key, uid=receipt["evidence"]):
                raise ValidationError("回执引用的图片已删除，请重新核实")

    def report(self, key):
        from html import escape
        from .reporting import _evidence_data_uri

        self.validate_report(key)
        route = self.route(key)
        parts = [
            """<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
        <title>隧道六站巡检报告</title><style>
        body{font:16px/1.65 system-ui,sans-serif;max-width:920px;margin:auto;padding:3%;color:#123052}
        section{border-top:1px solid #bed1e4;break-inside:avoid;margin:1.4em 0}
        h2{font-size:19px;color:#1259b6}img{display:block;max-width:100%;max-height:380px;margin:12px 0}
        small{color:#506a84}p{white-space:pre-wrap;overflow-wrap:anywhere}</style><body>
        <h1>隧道六站巡检报告</h1>""",
            f"<b>{escape(route['team'])}</b> · {escape(key)}<p>开始 {escape(route['started_at'])}　结束 {escape(route['finished_at'])}</p>",
            f"抓拍 {route['capture_total']} 张，失败 {route['capture_failed']} 张，气体 {route['gas_row_count']} 条，热像 {route['thermal_frame_count']} 张",
            f"<p>{escape(route['error'] or '')}</p>",
        ]
        for index, title in enumerate(STATIONS, 1):
            receipt = route["receipts"][str(index)]
            parts.append(f"<section><h2>0{index}　{title}</h2><p>现场回执　{escape(receipt['note'])}</p>")
            if index in (2, 5):
                sample = receipt.get("sample")
                if not sample:
                    parts.append("<p>确认时无可用传感器样本</p>")
                elif index == 2:
                    parts.append("<p>" + escape(gas_text(sample)) + "</p>")
                else:
                    peak = sample["thermal_maximum_c"]
                    parts.append(
                        f"<p>{escape(sample['captured_at'])}　最高温 {str(peak) + ' °C' if peak is not None else '待核实'}</p>"
                    )
                    parts.append(
                        _evidence_data_uri(self.thermal_path(key, sample["sample_key"])) or "热像文件缺失"
                    )
            uid = receipt["evidence"]
            if uid:
                frame = self.frames(key, uid=uid)[0]
                parts.append(
                    f"<small>{escape(frame['capture_time'])}　{escape(frame['camera_id'])}　{escape(uid)}</small>"
                )
                parts.append("<p>" + escape(frame["summary"]) + "</p>")
                path = (
                    self.repo.annotated_image_path(uid)
                    if frame["annotated"]
                    else self.repo.registered_image_path(uid, 0)
                )
                parts.append(_evidence_data_uri(str(path)) or "图像文件缺失")
            elif index in (3, 6):
                parts.append("<p>未附视觉证据，以现场回执为准</p>")
            parts.append(f"<small>回执时间　{escape(receipt['time'])}</small></section>")
        parts.append(f"<footer>报告确认时间　{escape(route['report_confirmed_at'])}</footer></body></html>")
        return "".join(parts).encode()


def gas_text(sample):
    return "　".join(
        f"{k} {v if v is not None else '缺失'}" for k, v in sample["readings"].items() if k != "编号"
    )


def describe(frame):
    if frame["status"] == "failed":
        return "识别失败，请重新识别"
    if not frame["objects"]:
        return "仅记录，未运行识别" if frame["mode"] == "noop" and not frame["corrected"] else "未检出目标"
    meters = [x for x in frame["objects"] if x["type"] == "digital_meter"]
    meters.sort(key=lambda x: (x.get("bbox_xyxy") or [0])[0])
    labels = [("温度", "°C"), ("电压", "V"), ("电流", "A")]
    texts = []
    for i, obj in enumerate(meters):
        name, unit = (
            labels[i]
            if len(meters) == 3 and all(x.get("bbox_xyxy") for x in meters)
            else (f"数字表 {i + 1}", "")
        )
        reading = obj.get("raw_text") or obj.get("value")
        texts.append(name + " " + (str(reading) + " " + unit if reading is not None else "待复核"))
    for obj in frame["objects"]:
        if obj["type"] == "indicator_lights":
            color = {"green": "绿", "yellow": "黄", "red": "红"}.get(obj.get("color"), "未知色")
            state = {"on": "亮", "off": "灭"}.get(obj.get("status"), "待复核")
            texts.append(color + "灯" + state)
        if obj["type"] == "crack":
            score = obj.get("confidence")
            texts.append("疑似裂缝" + (f" {score:.1%}" if score is not None else ""))
    return " · ".join(texts) or "请查看目标详情"
