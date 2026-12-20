"""传感器与 USB 可见光相机采集器命令行入口。"""
from __future__ import annotations
import argparse
import logging
import math
import os
import signal
import sys
import threading
from datetime import datetime
from functools import partial
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Sequence

from sensor_logger.archive import Archive
from sensor_logger.alarms import AlarmMonitor, SmokeInput
from sensor_logger.cameras import device_path, run_camera, select_devices
from sensor_logger.gas import FourGasReader
from sensor_logger.inspection import Inspection
from sensor_logger.live import LatestSamples, start_preview
from sensor_logger.retention import DataRetention
from sensor_logger.service import GasLogger, ImagePairLogger, run_periodic
from sensor_logger.storage import GasCsvWriter
from sensor_logger.thermal import Mlx90640Camera, ThermalImageWriter
from sensor_logger.usbcamera import UsbCamera, VisibleCameraLogger, VisiblePackageWriter

LOGGER = logging.getLogger("sensor_logger")


def positive_interval(value: str) -> float:
    interval = float(value)
    if not math.isfinite(interval) or interval <= 0:
        raise argparse.ArgumentTypeError("采样间隔必须大于 0 秒")
    return interval


def positive_integer(value: str) -> int:
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("数值必须为正整数")
    return result


def jpeg_quality(value: str) -> int:
    result = int(value)
    if not 1 <= result <= 100:
        raise argparse.ArgumentTypeError("JPEG 质量必须在 1 到 100 之间")
    return result


def camera_device(value: str) -> int | str:
    """数字使用 OpenCV 设备编号，其余值按 /dev/video* 路径处理。"""
    stripped = value.strip()
    if stripped.isdecimal():
        return int(stripped)
    if not stripped:
        raise argparse.ArgumentTypeError("相机设备不能为空")
    return stripped


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="树莓派气体、红外热像与 USB 可见光采集器"
    )
    parser.add_argument(
        "--gas-interval",
        "--interval",
        dest="gas_interval",
        type=positive_interval,
        default=5.0,
        help="气体采样间隔秒数（默认：5；--interval 为兼容别名）",
    )
    parser.add_argument(
        "--camera-interval",
        type=positive_interval,
        default=1.0,
        help="热像采样间隔秒数（默认：1）",
    )
    parser.add_argument(
        "--serial-port",
        default="/dev/serial0",
        help="4MZ-HH4 串口设备（默认：/dev/serial0）",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="数据根目录（默认：data）",
    )
    parser.add_argument(
        "--data-limit-mb", type=positive_integer,
        default=os.environ.get("SENSOR_DATA_LIMIT_MB", "512"),
        help="数据目录大小上限（MiB，默认 512），超限按最旧文件清理",
    )
    parser.add_argument(
        "--camera-device", "--camera-device-1",
        type=camera_device,
        default=os.environ.get("SENSOR_RGB1", "auto"),
        help="RGB 相机 1 的编号或设备路径，默认按 USB 接口自动分配",
    )
    parser.add_argument(
        "--camera-device-2", type=camera_device, default=os.environ.get("SENSOR_RGB2", "auto"),
        help="RGB 相机 2 的编号或设备路径，默认选择另一台 USB 相机",
    )
    parser.add_argument(
        "--list-cameras", action="store_true", help="列出两路设备映射并退出，不打开相机",
    )
    parser.add_argument("--camera-width", type=positive_integer, default=1920)
    parser.add_argument("--camera-height", type=positive_integer, default=1080)
    parser.add_argument(
        "--camera-fps", type=positive_interval, default=os.environ.get("SENSOR_RGB_FPS", "10"),
        help="每路 RGB 采集和预览的目标帧率（默认 10 帧/秒）"
    )
    parser.add_argument(
        "--rgb-save-interval", type=positive_interval,
        default=os.environ.get("SENSOR_RGB_SAVE_INTERVAL", "2"),
        help="每路 RGB 本地照片保存间隔秒数（默认 2），独立于预览帧率",
    )
    parser.add_argument(
        "--camera-quality",
        type=jpeg_quality,
        default=95,
        help="JPEG 质量 1-100（默认：95）",
    )
    parser.add_argument(
        "--camera-id",
        default="raspberry_pi_usb",
        help="兼容旧启动命令保留；单图模式不写入元数据",
    )
    parser.add_argument(
        "--station-id",
        default=os.environ.get("SENSOR_LOGGER_STATION_ID"),
        help="兼容旧启动命令保留；单图模式可省略且不写入数据",
    )
    parser.add_argument(
        "--once", action="store_true", help="气体、热像和两路 RGB 各采集一次后退出"
    )
    parser.add_argument(
        "--require-all-hardware",
        action="store_true",
        help="任一硬件初始化失败时立即退出；默认会继续采集仍可用的设备",
    )
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
        help="日志级别（默认：INFO）",
    )
    return parser


def configure_logging(level: str, directory: Path = Path("logs")) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / "sensor_logger.log"
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    for handler in LOGGER.handlers:
        handler.close()
    LOGGER.handlers.clear()
    LOGGER.setLevel(getattr(logging, level))
    LOGGER.propagate = False

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    LOGGER.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    LOGGER.addHandler(console_handler)
    return log_path


def _open_serial(port: str):
    import serial
    return serial.Serial(
        port=port,
        baudrate=9600,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=0.6,
        write_timeout=0.6,
    )


def _close_resource(resource, name: str) -> None:
    if resource is None:
        return
    try:
        resource.close()
    except Exception:
        LOGGER.exception("关闭 %s 失败", name)


class _UnavailableGasReader:
    """让串口初始化失败只影响气体通道，不阻塞热像和可见光。"""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def read_all(self):
        raise OSError(self.reason)


class _UnavailableThermalCamera:
    """让 I2C 初始化失败只影响热像，不阻塞气体和可见光。"""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def read_frame(self):
        raise OSError(self.reason)


def _validated_identifiers(
    parser: argparse.ArgumentParser, station_id: str | None, camera_id: str
) -> tuple[str, str]:
    station = (station_id or "").strip()
    camera = camera_id.strip()
    if len(station) > 64:
        parser.error("--station-id 长度不能超过 64 个字符")
    if not camera or len(camera) > 64:
        parser.error("--camera-id 不能为空且长度不能超过 64 个字符")
    return station, camera


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    station_id, camera_id = _validated_identifiers(parser, args.station_id, args.camera_id)
    try:
        devices = select_devices(args.camera_device, args.camera_device_2)
    except ValueError as error:
        parser.error(str(error))
    if args.list_cameras:
        for channel in ("rgb1", "rgb2"):
            device = devices.get(channel)
            print(channel, "未检测到" if device is None else f"{device} -> {device_path(device)}")
        return 0
    configure_logging(args.log_level)

    serial_port = None
    thermal_camera = None
    smoke_input = None
    alarms = None if args.once else AlarmMonitor()
    live = os.environ.get("SENSOR_LIVE") == "1" and not args.once
    # 独立离线采集和显式 --once 保持原有行为。
    inspection = Inspection(recording=not live, on_stop=alarms.reset if alarms else None)
    cameras: dict[str, VisibleCameraLogger] = {}
    workers: list[threading.Thread] = []
    stop_event = threading.Event()
    worker_errors: list[BaseException] = []
    preview = None
    samples = LatestSamples(args.gas_interval, args.camera_interval, args.camera_fps)
    retention = DataRetention(args.data_dir, args.data_limit_mb * 1024**2)
    old_sigterm = None
    if threading.current_thread() is threading.main_thread():
        old_sigterm = signal.signal(signal.SIGTERM, lambda *_: stop_event.set())

    try:
        if not live:
            retention.prune(include_temporary=True)
        startup_errors: list[str] = []
        try:
            LOGGER.info("正在打开气体串口 %s", args.serial_port)
            serial_port = _open_serial(args.serial_port)
            gas_reader = FourGasReader(serial_port)
        except Exception as error:
            message = f"气体串口初始化失败（{args.serial_port}）：{error}"
            startup_errors.append(message)
            LOGGER.error("%s；气体列将留空，其他设备继续采集", message)
            gas_reader = _UnavailableGasReader(message)

        try:
            LOGGER.info("正在打开 MLX90640（I2C 地址 0x33）")
            thermal_camera = Mlx90640Camera()
            thermal_reader = thermal_camera
        except Exception as error:
            message = f"MLX90640 初始化失败：{error}"
            startup_errors.append(message)
            LOGGER.error("%s；其他设备继续采集", message)
            thermal_reader = _UnavailableThermalCamera(message)

        for channel in ("rgb1", "rgb2"):
            if channel not in devices:
                startup_errors.append(f"{channel} 未检测到 USB 视频节点")
                LOGGER.warning("%s，请检查连接并重启采集服务", startup_errors[-1])
                continue
            device = devices[channel]
            LOGGER.info("%s → %s (%s)，目标 %.1f 帧/秒", channel, device, device_path(device), args.camera_fps)
            camera = UsbCamera(device=device, width=args.camera_width, height=args.camera_height,
                               fps=args.camera_fps, quality=args.camera_quality)
            writer = VisiblePackageWriter(args.data_dir, station_id, camera_id, channel=channel)
            cameras[channel] = VisibleCameraLogger(
                camera, writer, save_interval=args.rgb_save_interval, inspection=inspection,
            )
            if args.require_all_hardware:
                try:
                    camera.open()
                except Exception as error:
                    startup_errors.append(f"{channel} 初始化失败（{device}）：{error}")
                    LOGGER.error("%s", startup_errors[-1])

        smoke_pin = os.environ.get("SENSOR_SMOKE_GPIO", "").strip()
        if alarms and smoke_pin:
            try:
                smoke_input = SmokeInput(int(smoke_pin), os.environ.get("SENSOR_SMOKE_ACTIVE_LEVEL", ""))
                LOGGER.info("烟雾数字输入已启用，GPIO %s", smoke_pin)
            except (ValueError, ImportError, RuntimeError, OSError) as error:
                startup_errors.append(f"烟雾输入初始化失败：{error}")
                LOGGER.error("%s", startup_errors[-1])

        if args.require_all_hardware and startup_errors:
            LOGGER.error("硬件完整性检查失败，因 --require-all-hardware 退出")
            return 1

        gas_logger = GasLogger(
            gas_reader=gas_reader,
            inspection=inspection,
            csv_writer=GasCsvWriter(args.data_dir, lock=retention.lock),
            on_readings=alarms.gas if alarms else None,
        )
        image_pair_logger = ImagePairLogger(
            camera=thermal_reader,
            inspection=inspection,
            image_writer=ThermalImageWriter(args.data_dir),
            on_temperature=alarms.thermal if alarms else None,
        )

        if live:
            try:
                archive = Archive(args.data_dir) if os.environ.get("SENSOR_ARCHIVE", "1") == "1" else None
                preview = start_preview(samples, archive, inspection)
                LOGGER.info("仅预览，等待启动巡检。监听 127.0.0.1:8765")
            except OSError:
                LOGGER.exception("实时预览无法启动，未开启存档")
                return 1

        def capture_gas(sample_id: int, timestamp: datetime):
            result = gas_logger.capture(sample_id, timestamp)
            if preview:
                samples.publish(result)
            if result.errors:
                LOGGER.warning(
                    "第 %06d 组气体读取异常：%s",
                    sample_id,
                    ";".join(result.errors),
                )
            elif result.csv_path:
                LOGGER.info("第 %06d 组气体数据完成：%s", sample_id, result.csv_path)
            return result

        def capture_thermal(sample_id: int, timestamp: datetime):
            result = image_pair_logger.capture(sample_id, timestamp)
            if preview:
                samples.publish(result)
            if result.errors:
                LOGGER.warning("热像采集失败：%s", "; ".join(result.errors))
            return result

        def capture_rgb(channel, timestamp):
            result = cameras[channel].capture(timestamp)
            if preview:
                samples.publish_rgb(channel, result)
            if result.errors:
                LOGGER.warning("%s：%s", channel, "; ".join(result.errors))
            return result

        def monitor_smoke():
            failed = False
            while not stop_event.is_set():
                try:
                    session = inspection.session
                    detected = smoke_input.read()
                except OSError:
                    if not failed:
                        LOGGER.exception("烟雾信号读取失败，保留上次判定并重试")
                    failed = True
                else:
                    if failed:
                        LOGGER.info("烟雾信号读取已恢复")
                    failed = False
                    with inspection.commit(session) as recording:
                        if recording:
                            alarms.smoke(detected)
                stop_event.wait(0.1)

        if args.once:
            timestamp = datetime.now().astimezone()
            results = [capture_gas(1, timestamp), capture_thermal(1, timestamp)]
            results.extend(capture_rgb(channel, timestamp) for channel in cameras)
            retention.prune()
            return int(len(cameras) != 2 or any(result.errors for result in results))

        def start_worker(name, target, *params):
            def work():
                try:
                    target(*params)
                except Exception as error:
                    LOGGER.exception("%s 采集线程异常退出", name)
                    worker_errors.append(error)
                    stop_event.set()
            worker = threading.Thread(target=work, name=name, daemon=True)
            workers.append(worker)
            worker.start()

        LOGGER.info("采样周期：气体 %.1f 秒，热像 %.1f 秒，每路 RGB %.1f 帧/秒，巡检期间每 %.1f 秒存一张",
                    args.gas_interval, args.camera_interval, args.camera_fps, args.rgb_save_interval)
        LOGGER.info("数据目录 %s 上限 %d MiB，超限自动清理最旧文件", args.data_dir, args.data_limit_mb)
        start_worker("retention", retention.run, stop_event, inspection)
        for channel in cameras:
            start_worker(channel, run_camera, partial(capture_rgb, channel), args.camera_fps, stop_event)
        if smoke_input is not None:
            start_worker("smoke", monitor_smoke)
        start_worker("gas", partial(run_periodic, capture_gas, interval=args.gas_interval, stop_event=stop_event))
        run_periodic(capture_thermal, interval=args.camera_interval, stop_event=stop_event)
        if worker_errors:
            raise RuntimeError("采集线程异常退出") from worker_errors[0]
        return 0

    except KeyboardInterrupt:
        LOGGER.info("收到停止命令，正在安全关闭")
        return 130
    except Exception:
        LOGGER.exception("采集器启动或运行失败")
        return 1
    finally:
        stop_event.set()
        for worker in workers:
            worker.join(timeout=2.0)
            if worker.is_alive():
                LOGGER.warning("%s 尚未退出，交由进程退出时释放设备", worker.name)
        busy = {worker.name for worker in workers if worker.is_alive()}
        if not busy and inspection.session is not None:
            retention.prune()
        if old_sigterm is not None:
            signal.signal(signal.SIGTERM, old_sigterm)
        if preview:
            preview.shutdown()
            preview.server_close()
        for channel, camera_logger in cameras.items():
            if channel not in busy:
                _close_resource(camera_logger, channel)
        _close_resource(thermal_camera, "MLX90640")
        if "smoke" not in busy:
            _close_resource(smoke_input, "烟雾输入")
        if "gas" not in busy:
            _close_resource(serial_port, "气体串口")


if __name__ == "__main__":
    raise SystemExit(main())
