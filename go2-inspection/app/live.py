"""通过本机 SSH 隧道读取树莓派快照、设置蜂鸣器和云台状态。"""

import json
import os
from http.client import HTTPConnection, HTTPException as ProtocolError
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import Response

router = APIRouter()
_MAX_SNAPSHOT = 30 * 1024 * 1024  # 允许 20 MiB 图像编码为 Base64 后的大小。


@router.get("/api/v1/live")
def live_snapshot(channel: Literal["snapshot", "visible", "rgb1", "rgb2", "thermal"] = "snapshot") -> Response:
    return _forward("GET", f"/{channel}")


@router.post("/api/v1/live/{device}/{state}")
def live_control(
    request: Request,
    device: Literal["buzzer", "gimbal", "inspection"],
    state: Literal["on", "off"],
    x_inspection_control: str = Header(default=""),
) -> Response:
    # 不接受跨站表单触发硬件，也不让客户端指定转发地址或任意路径。
    if x_inspection_control != "1":
        raise HTTPException(403, "缺少设备控制请求头")
    response = _forward("POST", f"/{device}/{state}")
    if device == "inspection" and response.status_code == 200:
        recording = json.loads(response.body).get("recording")
        if isinstance(recording, bool):
            request.app.state.patrol.command(recording)
    return response


def _forward(method: str, path: str) -> Response:
    port = os.environ.get("GO2_LIVE_PORT", "")
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise HTTPException(503, "请在上位机配置 GO2_LIVE_PORT 并启动 SSH 隧道")
    conn = HTTPConnection("127.0.0.1", int(port), timeout=3)
    try:
        headers = {"X-Inspection-Control": "1"} if method == "POST" else {}
        conn.request(method, path, headers=headers)
        result = conn.getresponse()
        allowed = (200, 503) if method == "POST" else (200,)
        if result.status not in allowed or result.headers.get_content_type() != "application/json":
            raise HTTPException(502, "树莓派返回了无效响应")
        data = result.read(_MAX_SNAPSHOT + 1)
        if len(data) > _MAX_SNAPSHOT:
            raise HTTPException(502, "树莓派快照过大")
        return Response(data, status_code=result.status, media_type="application/json", headers={"Cache-Control": "no-store"})
    except (OSError, ProtocolError) as exc:
        raise HTTPException(503, "树莓派预览不可用，请检查采集服务和 SSH 隧道") from exc
    finally:
        conn.close()
