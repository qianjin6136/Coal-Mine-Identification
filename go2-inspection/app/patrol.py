"""单个后台采样器。预览窗口只读状态，不调度推理或读取补传目录。"""

import base64
import hashlib
import json
import logging
import os
import threading
import time
from queue import SimpleQueue
from typing import Literal

from fastapi import Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .domain import CaptureMetadata
from .errors import CaptureNotFoundError, InspectionError
from .live import _forward
from .patrol_store import STATIONS

LOG = logging.getLogger(__name__)
CAMERAS = ("rgb1", "rgb2")


def read_sample(channel):
    return json.loads(_forward("GET", "/" + channel).body)


class Patrol:
    def __init__(self, service):
        self.service = service
        self.store = service.patrol_store
        self.active = None
        self.connected = False
        self.channels = {}
        self.errors = {}
        self.busy = None
        self.last_contact = 0
        self.seen = {}
        self.due = {}
        self.last_change = {}
        self.commands = SimpleQueue()
        self.pending = set()
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.done = threading.Event()
        self.worker = threading.Thread(target=self.run, daemon=True, name="live-patrol")

    def start(self):
        self.store.finish(interrupted=True)
        if os.getenv("GO2_LIVE_PORT"):
            self.worker.start()

    def stop(self):
        self.done.set()
        self.wake.set()
        if self.worker.is_alive():
            self.worker.join()

    def command(self, recording):
        self.commands.put(recording)
        self.wake.set()

    def request_frame(self, channel):
        with self.lock:
            if not self.active or not self.connected or channel not in self.channels:
                raise HTTPException(409, "请先启动巡检并确认相机已连接")
            if self.busy != channel:
                self.pending.add(channel)
            self.wake.set()

    def transition(self, recording, interrupted=False):
        if recording and not self.active:
            self.active = self.store.begin(self.service.report_team_name)
            self.due.clear()
            self.errors.clear()
        elif not recording and self.active:
            self.store.finish(self.active, interrupted)
            self.service.pipeline.reset_visual_sequence(self.active)
            self.active = None
            with self.lock:
                self.pending.clear()

    def run(self):
        try:
            while not self.done.is_set():
                self.wake.clear()
                try:
                    self.tick()
                except Exception as exc:
                    self.connected = False
                    self.errors["connection"] = getattr(exc, "detail", str(exc))
                    if not isinstance(exc, HTTPException):
                        LOG.exception("实时巡检采样异常")
                    if self.active and time.monotonic() - self.last_contact > 15:
                        self.transition(False, interrupted=True)
                self.wake.wait(0.45 if self.connected else 1)
        finally:
            self.transition(False, interrupted=True)

    def tick(self):
        while not self.commands.empty():
            self.transition(self.commands.get())
        sample = read_sample("snapshot")
        if not self.commands.empty():
            return
        self.last_contact = time.monotonic()
        self.connected = True
        self.errors.pop("connection", None)
        if not isinstance(sample.get("recording"), bool):
            raise ValueError("采集端未返回巡检状态，请检查服务版本")
        self.transition(sample["recording"])
        times = (sample.get("images") or {}).get("times") or {}
        for channel, stamp in times.items():
            if channel not in self.last_change or self.last_change[channel][0] != stamp:
                self.last_change[channel] = (stamp, self.last_contact)
        self.channels = {
            c: t
            for c, t in times.items()
            if c not in CAMERAS or self.last_contact - self.last_change[c][1] < 6
        }
        gas = sample.get("gas") or {}
        if not self.active:
            # 排除已在预览中见过的旧帧，包括停止后相机仍然保留的最后一帧。
            self.seen.update(self.channels)
            if gas.get("time"):
                self.seen["gas"] = gas["time"]
            return
        if gas.get("time") and self.seen.get("gas") != gas["time"]:
            self.store.sensor(self.active, "gas", gas["time"], gas["readings"])
            self.seen["gas"] = gas["time"]
        for channel in (*CAMERAS, "thermal"):
            if self.done.is_set() or not self.commands.empty():
                return
            with self.lock:
                manual = channel in self.pending
                self.pending.discard(channel)
            if not manual and time.monotonic() < self.due.get(channel, 0):
                continue
            if not self.channels.get(channel):
                continue
            if not manual and self.channels[channel] == self.seen.get(channel):
                continue
            self.busy = channel
            try:
                self.collect(channel)
                self.errors.pop(channel, None)
            except Exception as exc:
                self.errors[channel] = getattr(exc, "detail", str(exc))
                LOG.warning("采样 %s 失败: %s", channel, exc)
            finally:
                self.due[channel] = time.monotonic() + 1.8
                self.busy = None

    def collect(self, channel):
        key = self.active
        station = self.store.route(key)["station"]
        sample = read_sample(channel)
        if not sample.get("recording") or not self.commands.empty():
            return
        images = sample.get("images") or {}
        stamp = (images.get("times") or {}).get(channel)
        if not stamp or not images.get("image"):
            raise ValueError("相机暂无可用图像")
        if stamp <= self.seen.get(channel, ""):
            return
        data = base64.b64decode(images["image"], validate=True)
        if channel == "thermal":
            self.store.sensor(key, channel, stamp, images.get("maximum_c"), data)
        else:
            digest = hashlib.sha256(stamp.encode()).hexdigest()[:20]
            uid = f"{key}-{channel}-{digest}"
            meta = CaptureMetadata.from_mapping(
                dict(
                    capture_id=uid,
                    capture_time=stamp,
                    camera_id=channel,
                    station_id=f"route-{station}",
                    batch_id=key,
                    images=["frame.jpg"],
                )
            )
            try:
                result = self.service.ingest_capture(meta, [("frame.jpg", data)])
            except Exception as exc:
                if self.service.repository.capture_exists(uid):
                    self.store.attach(key, uid, str(exc))
                    self.seen[channel] = stamp
                raise
            self.store.attach(key, uid, result.get("error"))
        self.seen[channel] = stamp

    def status(self):
        route = self.store.route()
        latest = {}
        if route:
            for channel in CAMERAS:
                frames = self.store.frames(route["batch_id"], camera=channel, limit=1)
                if frames:
                    latest[channel] = frames[0]
        fresh = self.connected and time.monotonic() - self.last_contact < 7
        return dict(
            connected=fresh,
            # 状态与证据必须来自同一轮快照，避免查询途中启动下一轮造成串轮。
            recording=bool(route and route["status"] == "collecting"),
            channels=self.channels if fresh else {},
            errors=self.errors.copy(),
            busy=self.busy,
            route=route,
            latest=latest,
            stations=STATIONS,
            candidates=self.store.candidates(route) if route else {},
        )


class Edit(BaseModel):
    action: Literal["select", "team", "receipt"]
    station: int = Field(default=1, ge=1, le=6)
    note: str = Field(default="", max_length=1000)
    evidence: str = Field(default="", max_length=128)
    sample: str = Field(default="", max_length=128)
    team: str = Field(default="", max_length=100)


def control(x_inspection_control: str = Header(default="")):
    if x_inspection_control != "1":
        raise HTTPException(403, "缺少巡检操作请求头")


def install_patrol(app, service):
    patrol = app.state.patrol = Patrol(service)
    store = patrol.store
    app.router.add_event_handler("startup", patrol.start)
    app.router.add_event_handler("shutdown", patrol.stop)

    @app.get("/api/v1/patrol")
    def status():
        return patrol.status()

    @app.post("/api/v1/patrol/capture/{camera}", dependencies=[Depends(control)])
    def capture(camera: Literal["rgb1", "rgb2"]):
        patrol.request_frame(camera)
        return {"accepted": True}

    @app.get("/api/v1/patrol/history")
    def history():
        return store.history()

    @app.get("/api/v1/patrol/routes/{key}")
    def route(
        key: str,
        camera: Literal["rgb1", "rgb2"] | None = None,
        station: int | None = Query(None, ge=1, le=6),
        offset: int = Query(0, ge=0),
    ):
        try:
            record = store.route(key)
        except CaptureNotFoundError as exc:
            raise HTTPException(404, "没有找到巡检轮次") from exc
        frames = store.frames(key, camera, f"route-{station}" if station else None, offset, 13)
        return dict(
            route=record, frames=frames[:12], more=len(frames) > 12, candidates=store.candidates(record)
        )

    @app.post("/api/v1/patrol/routes/{key}", dependencies=[Depends(control)])
    def edit(key: str, change: Edit):
        try:
            store.update(
                key, change.action, change.station, change.note, change.evidence, change.team, change.sample
            )
            return store.route(key)
        except InspectionError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/v1/patrol/routes/{key}/thermal/{sample}")
    def thermal(key: str, sample: str):
        path = store.thermal_path(key, sample)
        if not path or not os.path.isfile(path):
            raise HTTPException(404, "热像文件不可用")
        return FileResponse(path, media_type="image/png")
