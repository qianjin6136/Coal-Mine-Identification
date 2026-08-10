"""Extract axis-aligned annotation boxes from user-marked image companions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image, ImageOps


MARKED_COPY_RE = re.compile(r"^(?P<stem>.+)\(1\)(?P<suffix>\.[^.]+)$")

CLASS_COLORS: dict[str, tuple[int, int, int]] = {
    "foreign_object": (255, 140, 0),
    "digital_meter": (132, 52, 190),
    "indicator_red": (220, 45, 55),
    "indicator_green": (28, 160, 75),
}

EXPECTED_MANUAL_CLASSES: dict[str, tuple[str, ...]] = {
    "cloth": ("foreign_object",),
    "light_red": ("digital_meter", "indicator_red"),
    "light_green": ("digital_meter", "indicator_green"),
    "light_both": ("digital_meter", "indicator_red", "indicator_green"),
    "light_none": ("digital_meter",),
}


class ManualAnnotationError(ValueError):
    """The marked companion cannot be converted into an unambiguous box."""


@dataclass(frozen=True)
class ManualAnnotationResult:
    marked_path: Path
    boxes: tuple[tuple[str, tuple[int, int, int, int]], ...]


def is_marked_copy(path: Path) -> bool:
    return MARKED_COPY_RE.match(path.name) is not None


def clean_source_for_marked(path: Path) -> Path | None:
    match = MARKED_COPY_RE.match(path.name)
    if match is None:
        return None
    return path.with_name(f"{match.group('stem')}{match.group('suffix')}")


def marked_copy_for_source(path: Path) -> Path:
    return path.with_name(f"{path.stem}(1){path.suffix}")


def expected_manual_classes(kind: str) -> tuple[str, ...]:
    return EXPECTED_MANUAL_CLASSES.get(kind, ())


def extract_manual_annotations(source: Path, kind: str) -> ManualAnnotationResult:
    expected = expected_manual_classes(kind)
    if not expected:
        raise ManualAnnotationError(f"{kind} does not use marked companions")
    marked_path = marked_copy_for_source(source)
    if not marked_path.is_file():
        raise ManualAnnotationError(f"marked companion is missing: {marked_path.name}")

    clean = _read_rgb(source)
    marked = _read_rgb(marked_path)
    if clean.shape != marked.shape:
        raise ManualAnnotationError(
            f"marked companion dimensions differ: {marked_path.name}"
        )

    height, width = clean.shape[:2]
    boxes: list[tuple[str, tuple[int, int, int, int]]] = []
    for class_name in expected:
        mask = _class_mask(clean, marked, class_name)
        if class_name == "foreign_object":
            bbox = _bbox_from_fragmented_frame(mask, width, height, class_name)
        else:
            bbox = _bbox_from_connected_frame(mask, width, height, class_name)
        boxes.append((class_name, bbox))
    return ManualAnnotationResult(marked_path=marked_path, boxes=tuple(boxes))


def _read_rgb(path: Path) -> np.ndarray:
    try:
        with Image.open(path) as opened:
            return np.asarray(ImageOps.exif_transpose(opened).convert("RGB"))
    except OSError as exc:
        raise ManualAnnotationError(f"image cannot be read: {path}") from exc


def _class_mask(
    clean: np.ndarray,
    marked: np.ndarray,
    class_name: str,
) -> np.ndarray:
    color = np.asarray(CLASS_COLORS[class_name], dtype=np.int16)
    clean_i16 = clean.astype(np.int16)
    marked_i16 = marked.astype(np.int16)
    marked_distance = np.linalg.norm(marked_i16 - color, axis=2)

    if class_name == "foreign_object":
        # Orange cloth can already be close to the frame color. Requiring the
        # marked copy to move materially closer to the palette removes the
        # cloth pixels while retaining the JPEG-compressed 3 px outline.
        clean_distance = np.linalg.norm(clean_i16 - color, axis=2)
        mask = (marked_distance < 85.0) & (
            clean_distance - marked_distance > 45.0
        )
    else:
        # Lamp glows may share the frame hue, so use pairwise image delta and
        # let connected-component geometry select the added rectangle.
        delta = np.linalg.norm(marked_i16 - clean_i16, axis=2)
        mask = (marked_distance < 75.0) & (delta > 30.0)
    return mask.astype(np.uint8)


def _bbox_from_fragmented_frame(
    mask: np.ndarray,
    width: int,
    height: int,
    class_name: str,
) -> tuple[int, int, int, int]:
    ys, xs = np.where(mask > 0)
    if xs.size < 40:
        raise ManualAnnotationError(f"{class_name} frame has too few pixels")
    bbox = (
        int(xs.min()),
        int(ys.min()),
        min(width, int(xs.max()) + 1),
        min(height, int(ys.max()) + 1),
    )
    _validate_bbox(mask, bbox, width, height, class_name)
    return bbox


def _bbox_from_connected_frame(
    mask: np.ndarray,
    width: int,
    height: int,
    class_name: str,
) -> tuple[int, int, int, int]:
    closed = cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        np.ones((3, 3), dtype=np.uint8),
    )
    component_count, _, stats, _ = cv2.connectedComponentsWithStats(
        closed,
        connectivity=8,
    )
    candidates: list[tuple[int, tuple[int, int, int, int]]] = []
    for component in range(1, component_count):
        x, y, box_width, box_height, area = (
            int(value) for value in stats[component]
        )
        if area < 40 or box_width < 20 or box_height < 20:
            continue
        candidates.append(
            (area, (x, y, min(width, x + box_width), min(height, y + box_height)))
        )
    if not candidates:
        raise ManualAnnotationError(f"{class_name} frame was not found")
    candidates.sort(reverse=True)
    largest_area, bbox = candidates[0]
    ambiguous = [
        candidate
        for candidate in candidates[1:]
        if candidate[0] >= largest_area * 0.35
    ]
    if ambiguous:
        raise ManualAnnotationError(f"multiple {class_name} frames were found")
    _validate_bbox(closed, bbox, width, height, class_name)
    return bbox


def _validate_bbox(
    mask: np.ndarray,
    bbox: tuple[int, int, int, int],
    width: int,
    height: int,
    class_name: str,
) -> None:
    x1, y1, x2, y2 = bbox
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ManualAnnotationError(f"{class_name} frame is outside the image")
    box_width = x2 - x1
    box_height = y2 - y1
    if box_width < 20 or box_height < 20:
        raise ManualAnnotationError(f"{class_name} frame is too small")

    band = 5
    border = np.zeros_like(mask, dtype=bool)
    border[max(0, y1 - band) : min(height, y1 + band + 1), x1:x2] = True
    border[max(0, y2 - band - 1) : min(height, y2 + band), x1:x2] = True
    border[y1:y2, max(0, x1 - band) : min(width, x1 + band + 1)] = True
    border[y1:y2, max(0, x2 - band - 1) : min(width, x2 + band)] = True
    support = int(np.count_nonzero((mask > 0) & border))
    perimeter = 2 * (box_width + box_height)
    if support < max(30, round(perimeter * 0.12)):
        raise ManualAnnotationError(f"{class_name} frame outline is incomplete")
