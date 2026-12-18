"""Red and green seven-segment displays with decimal point detection."""

from __future__ import annotations

from pathlib import Path

from .digital import SEGMENT_TO_DIGIT
from .digital_model import TemplateDigitModel, normalize_digit_mask


def split_digits(image):
    import cv2
    import numpy as np

    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    colored = (h < 20) | (h > 165) | ((h > 33) & (h < 100))
    mask = (colored & (s > 100) & (v > 130)).astype(np.uint8) * 255
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    components = [row for row in stats[1:] if row[4] >= 5]
    if not components:
        return [], [], False
    top = min(row[1] for row in components)
    bottom = max(row[1] + row[3] for row in components)
    height = bottom - top
    if height < 8:
        return [], [], False
    dots = []
    negative = False
    for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if area < 5 or h < height * 0.22:
            mask[labels == index] = 0
            if area >= 5 and y > top + height * 0.65 and w < height * 0.25:
                dots.append(x + w / 2)
            elif area >= 5 and w > height * 0.25 and top + height * .3 < y < top + height * .65:
                negative = True
    active = np.flatnonzero(mask.any(axis=0))
    groups = np.split(active, np.where(np.diff(active) > max(2, height * .045))[0] + 1)
    digits = []
    decimal_after = []
    for group in groups:
        if not len(group):
            continue
        x1, x2 = int(group[0]), int(group[-1]) + 1
        digit = mask[top:bottom, x1:x2]
        if np.count_nonzero(digit) < height * 1.0:
            continue
        digits.append(digit)
        decimal_after.append(any(x2 - height * .1 <= dot < x2 + height * .35 for dot in dots))
    return digits, decimal_after, negative


class TunnelDisplayReader:
    def __init__(self, model_path: Path):
        self.model = TemplateDigitModel.load(model_path)

    def read_image(self, image) -> str | None:
        digits, decimals, negative = split_digits(image)
        if not digits or len(digits) > 8 or sum(decimals) > 1 or decimals[-1]:
            return None
        result = []
        for mask, decimal in zip(digits, decimals):
            digit, confidence = self.model.predict(mask)
            if confidence < .38:
                return None
            result.append(digit + ("." if decimal else ""))
        return ("-" if negative else "") + "".join(result)


def train_display_model(panel, boxes, readings, destination: Path):
    """Fit digit templates from the human-labelled panel and seven-segment glyphs."""
    import cv2
    import numpy as np

    templates, labels, sources = [], [], []
    for box, text in zip(boxes, readings):
        x1, y1, x2, y2 = box
        masks, _, _ = split_digits(panel[y1:y2, x1:x2])
        truth = text.replace(".", "")
        if len(masks) != len(truth):
            raise ValueError(f"Cannot segment labelled reading {text}")
        for mask, label in zip(masks, truth):
            templates.append(normalize_digit_mask(mask))
            labels.append(label)
            sources.append("panel")
    segments = {
        "a": ((17, 8), (46, 8)), "b": ((48, 12), (48, 42)),
        "c": ((48, 53), (48, 83)), "d": ((17, 87), (46, 87)),
        "e": ((13, 53), (13, 83)), "f": ((13, 12), (13, 42)),
        "g": ((17, 48), (46, 48)),
    }
    for enabled, digit in SEGMENT_TO_DIGIT.items():
        for thickness in (7, 10, 13):
            glyph = np.zeros((96, 64), np.uint8)
            for segment in enabled:
                start, end = segments[segment]
                cv2.line(glyph, start, end, 255, thickness)
            for shear in (0.0, -0.12):
                transformed = cv2.warpAffine(glyph, np.float32([[1, shear, 10], [0, 1, 0]]), (80, 96))
                templates.append(normalize_digit_mask(transformed))
                labels.append(digit)
                sources.append("seven_segment_geometry")
    return TemplateDigitModel(np.asarray(templates), labels, sources).save(destination)
