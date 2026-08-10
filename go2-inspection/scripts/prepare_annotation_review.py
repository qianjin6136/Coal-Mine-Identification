"""Generate a non-destructive first-pass annotation review pack from sample/."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.image_io import read_bgr_image
from manual_box_annotations import (
    expected_manual_classes,
    is_marked_copy,
)
from prepare_field_v3_samples import _annotate_source


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
HISTORICAL_DIRECTORY = "之前的样本与数据"
CLASS_COLORS = {
    "station_marker": (24, 116, 205),
    "foreign_object": (255, 140, 0),
    "digital_meter": (132, 52, 190),
    "analog_meter": (0, 150, 136),
    "indicator_red": (220, 45, 55),
    "indicator_green": (28, 160, 75),
}


def _category(relative_path: Path) -> tuple[str, str, str] | None:
    parts = relative_path.parts
    if not parts or parts[0] == HISTORICAL_DIRECTORY:
        return None
    parent_parts = parts[:-1]
    if not parent_parts:
        return None
    if parent_parts[0] == "编号":
        if len(parent_parts) == 1:
            return "编号", "待分类", "number"
        if parent_parts[1] == "有布条":
            return "编号", "有布条", "cloth"
        if parent_parts[1] == "无布条":
            return "编号", "无布条", "number_without_cloth"
    if parent_parts[0] == "灯与数字表" and len(parent_parts) >= 2:
        return {
            "只有红灯": ("灯与数字表", "只有红灯", "light_red"),
            "只有绿灯": ("灯与数字表", "只有绿灯", "light_green"),
            "都有": ("灯与数字表", "都有", "light_both"),
            "都没有": ("灯与数字表", "红绿灯都没有", "light_none"),
        }.get(parent_parts[1])
    if parent_parts[0] == "指针表" and len(parent_parts) >= 2:
        return {
            "有": ("指针表", "有指针表", "pointertable"),
            "无": ("指针表", "无指针表", "pointertable_none"),
        }.get(parent_parts[1])
    return None


def _images(sample_root: Path) -> list[tuple[Path, Path, tuple[str, str, str]]]:
    rows: list[tuple[Path, Path, tuple[str, str, str]]] = []
    for path in sample_root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        if is_marked_copy(path):
            continue
        relative = path.relative_to(sample_root)
        category = _category(relative)
        if category is not None:
            rows.append((path, relative, category))
    return sorted(rows, key=lambda row: row[1].as_posix().lower())


def _issues(kind: str, annotations: list[dict[str, Any]]) -> list[str]:
    classes = [str(item["class"]) for item in annotations]
    issues: list[str] = []
    if kind == "number" and "station_marker" not in classes:
        issues.append("编号牌框缺失")
    if kind == "number":
        issues.append("布条状态待分类")
    if kind in {"cloth", "number_without_cloth"} and "station_marker" not in classes:
        issues.append("编号牌框缺失")
    if kind == "cloth" and "foreign_object" not in classes:
        issues.append("有布条样本未找到布条框")
    if kind.startswith("light_") and "digital_meter" not in classes:
        issues.append("数字表框缺失")
    expected_lights = {
        "light_red": {"indicator_red"},
        "light_green": {"indicator_green"},
        "light_both": {"indicator_red", "indicator_green"},
        "light_none": set(),
    }
    if kind in expected_lights:
        missing = expected_lights[kind] - set(classes)
        for name in sorted(missing):
            issues.append(f"{name}框缺失")
    if kind == "pointertable" and "analog_meter" not in classes:
        issues.append("指针表框缺失")
    return issues


def _font(size: int) -> ImageFont.ImageFont:
    candidates = (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


def _preview(
    source: Path,
    destination: Path,
    annotations: list[dict[str, Any]],
    title: str,
) -> None:
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    draw = ImageDraw.Draw(image)
    line_width = max(3, round(min(image.size) / 300))
    label_font = _font(max(18, round(min(image.size) / 45)))
    for item in annotations:
        class_name = str(item["class"])
        bbox = tuple(int(value) for value in item["bbox_xyxy"])
        color = CLASS_COLORS[class_name]
        draw.rectangle(bbox, outline=color, width=line_width)
        draw.text(
            (bbox[0] + line_width, bbox[1] + line_width),
            class_name,
            fill=color,
            font=label_font,
            stroke_width=1,
            stroke_fill="white",
        )
    title_font = _font(max(20, round(min(image.size) / 38)))
    title_box = draw.textbbox((0, 0), title, font=title_font)
    title_height = title_box[3] - title_box[1] + 16
    draw.rectangle((0, 0, image.width, title_height), fill=(255, 255, 255))
    draw.text((8, 6), title, fill=(15, 36, 62), font=title_font)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.thumbnail((1600, 1200), Image.Resampling.LANCZOS)
    image.save(destination, format="JPEG", quality=90, optimize=True)


def _contact_sheets(
    previews: list[tuple[int, Path, str]],
    output_dir: Path,
) -> list[Path]:
    columns, rows = 3, 3
    cell_width, cell_height = 480, 360
    page_size = columns * rows
    label_font = _font(18)
    pages: list[Path] = []
    for start in range(0, len(previews), page_size):
        canvas = Image.new(
            "RGB",
            (columns * cell_width, rows * cell_height),
            "white",
        )
        draw = ImageDraw.Draw(canvas)
        for offset, (index, preview_path, label) in enumerate(
            previews[start : start + page_size]
        ):
            column = offset % columns
            row = offset // columns
            left = column * cell_width
            top = row * cell_height
            with Image.open(preview_path) as opened:
                thumb = opened.convert("RGB")
                thumb.thumbnail((cell_width - 16, cell_height - 54), Image.Resampling.LANCZOS)
            image_left = left + (cell_width - thumb.width) // 2
            canvas.paste(thumb, (image_left, top + 8))
            draw.text(
                (left + 8, top + cell_height - 40),
                f"#{index:03d} {label}",
                fill=(15, 36, 62),
                font=label_font,
            )
            draw.rectangle(
                (left, top, left + cell_width - 1, top + cell_height - 1),
                outline=(207, 218, 229),
                width=1,
            )
        page_path = output_dir / f"contact-sheet-{len(pages) + 1:02d}.jpg"
        canvas.save(page_path, format="JPEG", quality=88, optimize=True)
        pages.append(page_path)
    return pages


def build_review_pack(sample_root: Path, output_root: Path) -> dict[str, Any]:
    sample_root = sample_root.resolve()
    output_root = output_root.resolve()
    if output_root.exists() and any(output_root.iterdir()):
        raise RuntimeError(f"output directory must be empty: {output_root}")
    labels_root = output_root / "labels"
    previews_root = output_root / "previews"
    sheets_root = output_root / "contact_sheets"
    corrected_sheets_root = output_root / "corrected_contact_sheets"
    sheets_root.mkdir(parents=True, exist_ok=True)
    corrected_sheets_root.mkdir(parents=True, exist_ok=True)

    review_rows: list[dict[str, Any]] = []
    preview_rows: list[tuple[int, Path, str]] = []
    corrected_preview_rows: list[tuple[int, Path, str]] = []
    manual_box_counts = {
        "foreign_object": 0,
        "digital_meter": 0,
        "indicator_red": 0,
        "indicator_green": 0,
    }
    for index, (source, relative, category) in enumerate(
        _images(sample_root), start=1
    ):
        scene_group, state, kind = category
        image = read_bgr_image(source)
        if image is None:
            raw_annotations: list[tuple[str, tuple[int, int, int, int]]] = []
            annotation_issues: list[str] = []
            marked_path: Path | None = None
            unreadable = True
        else:
            raw_annotations, annotation_issues, marked_path = _annotate_source(
                source,
                image,
                kind,
            )
            unreadable = False
        annotations = [
            {
                "class": class_name,
                "bbox_xyxy": [int(value) for value in bbox],
                "attributes": {"difficult": False, "occluded": False},
            }
            for class_name, bbox in raw_annotations
        ]
        issues = _issues(kind, annotations)
        issues.extend(annotation_issues)
        if unreadable:
            issues.append("图片无法读取")
        manual_classes = set(expected_manual_classes(kind)) if marked_path else set()
        for class_name, _ in raw_annotations:
            if class_name in manual_classes:
                manual_box_counts[class_name] += 1
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        payload = {
            "image": str(source),
            "relative_path": relative.as_posix(),
            "sha256": digest,
            "scene_group": scene_group,
            "state": state,
            "station_number": None,
            "digital_reading": None,
            "review_status": "pending",
            "annotation_source": (
                "marked_companion" if marked_path is not None else "automatic"
            ),
            "marked_companion": str(marked_path) if marked_path else None,
            "annotations": annotations,
            "issues": issues,
        }
        label_path = labels_root / relative.parent / f"{relative.name}.labels.json"
        label_path.parent.mkdir(parents=True, exist_ok=True)
        label_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        preview_path = previews_root / relative.with_suffix(".jpg")
        _preview(source, preview_path, annotations, f"#{index:03d} {scene_group} / {state}")
        preview_rows.append((index, preview_path, relative.name))
        if marked_path is not None:
            corrected_preview_rows.append((index, preview_path, relative.name))
        review_rows.append(
            {
                "index": index,
                "relative_path": relative.as_posix(),
                "scene_group": scene_group,
                "state": state,
                "station_number": "",
                "digital_reading": "",
                "classes": "|".join(item["class"] for item in annotations),
                "issues": "|".join(issues),
                "review_status": "pending",
                "annotation_source": (
                    "marked_companion" if marked_path is not None else "automatic"
                ),
                "label_path": str(label_path),
                "preview_path": str(preview_path),
            }
        )

    review_csv = output_root / "review.csv"
    with review_csv.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(review_rows[0]) if review_rows else ["index"])
        writer.writeheader()
        writer.writerows(review_rows)
    contact_sheets = _contact_sheets(preview_rows, sheets_root)
    corrected_contact_sheets = _contact_sheets(
        corrected_preview_rows,
        corrected_sheets_root,
    )
    summary = {
        "sample_root": str(sample_root),
        "output_root": str(output_root),
        "images": len(review_rows),
        "issues": sum(bool(row["issues"]) for row in review_rows),
        "marked_pairs": len(corrected_preview_rows),
        "manual_box_counts": manual_box_counts,
        "review_csv": str(review_csv),
        "contact_sheets": [str(path) for path in contact_sheets],
        "corrected_contact_sheets": [
            str(path) for path in corrected_contact_sheets
        ],
        "historical_directory_excluded": HISTORICAL_DIRECTORY,
    }
    (output_root / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sample-root",
        type=Path,
        default=PROJECT_ROOT / "sample",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "runtime_data" / "annotation_review" / "field_v4_corrected",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            build_review_pack(args.sample_root, args.output),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
