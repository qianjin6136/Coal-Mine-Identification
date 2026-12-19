"""巡检文件命名规则、预检和抓拍元数据构建。"""
from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from typing import Any, Iterable

from PIL import Image

from .domain import CaptureMetadata, RobotPose
from .errors import ValidationError
from .storage import validate_image_bytes
from .thermal_analysis import THERMAL_STATS_METADATA_KEY

_BATCH_ID_RE = re.compile(r"^direct-[0-9a-f]{16}$")
_INPUT_DIRECTORIES = ("gas", "thermal", "visible")
_VISIBLE_MANIFEST_SUFFIXES = {".jpg"}
_THERMAL_NAME_RE = re.compile(
    r"^thermal_(?P<date>\d{8})_(?P<time>\d{6})_"
    r"(?P<microsecond>\d{6})_(?P<sample>\d{6})\.png$",
    re.IGNORECASE,
)
_FLAT_VISIBLE_NAME_RE = re.compile(
    r"^color_(?P<date>\d{8})_(?P<time>\d{6})_(?P<microsecond>\d{6})(?:_\d{2,})?\.jpg$",
    re.IGNORECASE,
)
_CHINA_TIMEZONE = timezone(timedelta(hours=8))
_FLAT_CAMERA_ID = "raspberry_pi_usb"
_CHINESE_GAS_FIELDS = [
    "时间",
    "编号",
    "CH4(%LEL)",
    "O2(%VOL)",
    "CO(ppm)",
    "H2S(ppm)",
    "状态",
]


@dataclass(frozen=True)
class PackageData:
    relative_path: str
    metadata: CaptureMetadata
    image_paths: tuple[Path, ...]


def batch_identifier(names: Iterable[str]) -> str:
    canonical = "\n".join(sorted(names)).encode("utf-8")
    return f"direct-{hashlib.sha256(canonical).hexdigest()[:16]}"


class OfflinePreflight:
    def _preflight(self, source: Path) -> dict[str, Any]:
        missing = [
            name for name in ("gas", "thermal", "visible")
            if not (source / name).is_dir()
        ]
        if missing:
            raise ValidationError(
                f"offline batch is missing required directories: {', '.join(missing)}"
            )
        self._validate_current_input_contract(source)
        visible_root = source / "visible"
        visible_items = self._visible_items(visible_root)
        if not visible_items and not any((source / "thermal").rglob("*.png")):
            raise ValidationError("offline batch contains no visible captures or thermal images")

        items: list[dict[str, Any]] = []
        diagnostics: list[dict[str, Any]] = []
        capture_paths: dict[str, str] = {}
        fatal_errors: list[str] = []
        for visible_item in visible_items:
            relative_path = visible_item.relative_to(source).as_posix()
            capture_id: str | None = None
            error: str | None = None
            try:
                package = self._load_package(source, relative_path)
                capture_id = package.metadata.capture_id
            except Exception as exc:
                error = str(exc)
                if "escapes" in error or "relative" in error:
                    fatal_errors.append(f"{relative_path}: {error}")
                capture_id = visible_item.stem
            if capture_id:
                previous = capture_paths.get(capture_id)
                if previous is not None:
                    fatal_errors.append(
                        f"duplicate capture_id {capture_id}: {previous}, {relative_path}"
                    )
                else:
                    capture_paths[capture_id] = relative_path
            items.append(
                {
                    "relative_path": relative_path,
                    "capture_id": capture_id,
                    "error": error,
                }
            )
        if fatal_errors:
            raise ValidationError("; ".join(fatal_errors))
        return {
            "items": items,
            "gas_row_count": self._count_gas_rows(source / "gas"),
            "thermal_frame_count": sum(
                1 for _ in (source / "thermal").rglob("*.png")
            ),
            "diagnostics": diagnostics,
        }

    def _validate_current_input_contract(self, source: Path) -> None:
        """在入库前拒绝任何旧命名、旧 CSV 或缺少热像统计的数据。"""

        invalid_visible = [
            path.relative_to(source).as_posix()
            for path in (source / "visible").rglob("*")
            if path.is_file()
            and not self._has_hidden_part(path.relative_to(source / "visible"))
            and _FLAT_VISIBLE_NAME_RE.fullmatch(path.name) is None
        ]
        if invalid_visible:
            raise ValidationError(
                "unsupported visible input; expected color_YYYYMMDD_HHMMSS_ffffff.jpg: "
                + ", ".join(invalid_visible[:5])
            )
        for path in sorted((source / "thermal").rglob("*")):
            if not path.is_file() or self._has_hidden_part(
                path.relative_to(source / "thermal")
            ):
                continue
            if path.suffix.lower() != ".png" or _THERMAL_NAME_RE.fullmatch(path.name) is None:
                raise ValidationError(
                    "unsupported thermal input; expected a full microsecond filename: "
                    + path.relative_to(source).as_posix()
                )
            try:
                with Image.open(path) as image:
                    if not image.info.get(THERMAL_STATS_METADATA_KEY):
                        raise ValidationError(
                            "thermal PNG is missing thermal_stats_v1: "
                            + path.relative_to(source).as_posix()
                        )
            except OSError as exc:
                raise ValidationError(f"invalid thermal PNG: {path.name}") from exc
        for path in sorted((source / "gas").rglob("*.csv")):
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as stream:
                    header = next(csv.reader(stream), [])
            except OSError as exc:
                raise ValidationError(f"cannot read gas CSV: {path.name}") from exc
            if header != _CHINESE_GAS_FIELDS:
                raise ValidationError(
                    "gas CSV must use the current Chinese seven-column schema: "
                    + path.relative_to(source).as_posix()
                )

    def _load_package(self, source: Path, relative_path: str) -> PackageData:
        normalized = str(relative_path).replace("\\", "/")
        if normalized.startswith("/") or ":" in normalized.split("/", 1)[0]:
            raise ValidationError("capture package path must be relative")
        package_root = (source / normalized).resolve()
        self._assert_within(package_root, source, "capture path escapes batch")
        self._assert_within(
            package_root,
            (source / "visible").resolve(),
            "capture path escapes visible directory",
        )
        if not package_root.is_file():
            raise ValidationError("visible input must be a current color_*.jpg file")
        return self._load_flat_visible(source, relative_path, package_root)

    def _load_flat_visible(
        self, source: Path, relative_path: str, image_path: Path
    ) -> PackageData:
        match = _FLAT_VISIBLE_NAME_RE.fullmatch(image_path.name)
        if match is None:
            raise ValidationError("invalid flat visible image name")
        payload = image_path.read_bytes()
        validate_image_bytes(payload, self.inspection_service.max_image_bytes)
        captured_at = datetime.strptime(
            match.group("date") + match.group("time") + match.group("microsecond"),
            "%Y%m%d%H%M%S%f",
        ).replace(tzinfo=_CHINA_TIMEZONE)
        # 两路相机可能在同一微秒保存图片。旧版扁平目录保持原有 ID。
        channel = image_path.parent.name if image_path.parent.name in ("rgb1", "rgb2") else None
        metadata = CaptureMetadata(
            capture_id=f"{channel}_{image_path.stem}" if channel else image_path.stem,
            capture_time=captured_at.isoformat(),
            station_id="",
            robot_pose=RobotPose.from_mapping({}),
            camera_id=channel or _FLAT_CAMERA_ID,
            image_names=(image_path.name,),
        )
        return PackageData(relative_path, metadata, (image_path,))

    @classmethod
    def _visible_items(cls, visible_root: Path) -> list[Path]:
        if not visible_root.is_dir():
            return []
        items: list[Path] = []
        for image_path in sorted(visible_root.rglob("color_*")):
            relative = image_path.relative_to(visible_root)
            if (
                image_path.is_file()
                and not cls._has_hidden_part(relative)
                and _FLAT_VISIBLE_NAME_RE.fullmatch(image_path.name)
            ):
                items.append(image_path)
        return sorted(set(items), key=lambda path: (path.name, path.as_posix()))

    @staticmethod
    def _assert_within(path: Path, root: Path, message: str) -> None:
        try:
            path.relative_to(root.resolve())
        except ValueError as exc:
            raise ValidationError(message) from exc

    @staticmethod
    def _has_hidden_part(path: Path) -> bool:
        return any(part.startswith(".") for part in path.parts)

    @staticmethod
    def _count_gas_rows(root: Path) -> int:
        if not root.is_dir():
            return 0
        count = 0
        for path in root.rglob("*.csv"):
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as stream:
                    reader = csv.reader(stream)
                    next(reader, None)
                    count += sum(1 for _ in reader)
            except OSError:
                continue
        return count
