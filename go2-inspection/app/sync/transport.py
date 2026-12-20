"""经现有 SSH 隧道拉取原件。每个请求独立，不占用预览连接。"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, fields
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
import re
from urllib.parse import urlencode


@dataclass(frozen=True)
class Config:
    root: Path
    port: int
    interval: float = 10
    activity: float = 45
    timeout: float = 8
    connect_timeout: float = 3
    block: int = 131072
    reserve_mb: int = 512
    max_backoff: float = 120
    bytes_per_second: int = 0

    @classmethod
    def load(cls, raw: dict, project: Path) -> Config | None:
        if not isinstance(raw, dict):
            raise ValueError("sync 配置必须为对象")
        if raw.get("enabled") is not True:
            return None
        values = {k: raw[k] for k in {f.name for f in fields(cls)} if k in raw}
        if not isinstance(values.get("root"), str) or not values["root"].strip():
            raise ValueError("请设置独立的同步目录 root")
        values["root"] = (project / values["root"]).resolve()
        values["port"] = int(values.get("port") or os.environ.get("GO2_LIVE_PORT") or 0)
        return cls(**values)

    def __post_init__(self):
        if not 1 <= self.port <= 65535:
            raise ValueError("请配置 GO2_LIVE_PORT 或 sync.port")
        for value in (self.interval, self.activity, self.timeout, self.connect_timeout, self.max_backoff):
            if not math.isfinite(value) or value <= 0:
                raise ValueError("时间参数必须为正数")
        if min(self.interval, self.max_backoff) < 1 or max(self.interval, self.activity, self.max_backoff) > 86400 or self.timeout > 60 or self.connect_timeout > 60:
            raise ValueError("检查间隔至少 1 秒，连接与读取超时最多 60 秒")
        if not isinstance(self.block, int) or not 4096 <= self.block <= 1048576:
            raise ValueError("block 超出范围")
        if not all(isinstance(x, int) and x >= 0 for x in (self.reserve_mb, self.bytes_per_second)):
            raise ValueError("磁盘保留量及速率应为非负整数")


_VALID = re.compile(
    r"(?:visible/(?:rgb[12]/)?color_\d{8}_\d{6}_\d{6}(?:_\d{2,})?\.jpg"
    r"|thermal/thermal_\d{8}_\d{6}_\d{6}_\d{6}\.png"
    r"|gas/gas_\d{4}-\d{2}-\d{2}\.csv)", re.ASCII
)


@dataclass(frozen=True)
class Entry:
    name: str
    version: str
    size: int

    def __post_init__(self):
        if not _VALID.fullmatch(self.name) or not re.fullmatch(r"[0-9a-f-]{1,128}", self.version):
            raise ValueError("不支持的采集文件路径或版本")
        if type(self.size) is not int or self.size <= 0:
            raise ValueError("无效文件长度")

    @property
    def day(self) -> str:
        return self.name.split("_")[1].split(".")[0].replace("-", "")


class InspectionPaused(InterruptedError):
    """已退出巡检，本轮传输到此为止。"""


class Transport:
    def __init__(self, config: Config):
        self.config = config

    @contextmanager
    def _request(self, path):
        conn = HTTPConnection("127.0.0.1", self.config.port, timeout=self.config.connect_timeout)
        try:
            conn.connect()
            conn.sock.settimeout(self.config.timeout)
            conn.request("GET", path, headers={"X-Inspection-Archive": "1"})
            with conn.getresponse() as response:
                if response.status == 423:
                    raise InspectionPaused()
                if response.status != 200:
                    raise OSError(f"树莓派归档服务 HTTP {response.status}")
                yield response
        finally:
            conn.close()

    def require_recording(self) -> None:
        # 未升级的采集端可能始终开放归档，必须先确认巡检已启动。
        with self._request("/inspection") as response:
            if json.loads(response.read(1024)).get("recording") is not True:
                raise InspectionPaused()

    def manifest(self) -> list[Entry]:
        self.require_recording()
        with self._request("/archive") as response:
            limit = 64 * 1024 * 1024
            if response.length is None or not 0 < response.length <= limit:
                raise ValueError("清单缺少长度或超过 64 MiB")
            entries = [Entry(**row) for row in json.loads(response.read())]
        if len({e.name for e in entries}) != len(entries):
            raise ValueError("清单存在重复路径")
        return entries

    @contextmanager
    def open(self, entry: Entry, offset: int):
        query = urlencode(dict(name=entry.name, version=entry.version, size=entry.size, offset=offset))
        with self._request("/archive/file?" + query) as response:
            digest = response.getheader("X-Archive-SHA256", "")
            if not re.fullmatch("[0-9a-f]{64}", digest) or response.length != entry.size - offset:
                raise ValueError("文件校验头或长度不匹配")
            yield response, digest
