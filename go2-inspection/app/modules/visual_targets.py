"""Crack detection and indicator lamp appearance summaries."""

from __future__ import annotations

from typing import Any, Mapping

from .base import ModuleContext


def classify_indicator(image):
    """Classify the colored lens and estimate illumination from its center."""
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    if min(height, width) < 8:
        return None
    yy, xx = np.ogrid[:height, :width]
    center = ((xx - width / 2) / (width * .28)) ** 2 + ((yy - height / 2) / (height * .28)) ** 2 < 1
    hue, saturation, brightness = cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
    valid = saturation > 65
    masks = {
        "red": (hue < 13) | (hue > 165),
        "yellow": (hue >= 13) & (hue < 38),
        "green": (hue >= 38) & (hue < 100),
    }
    scores = {color: float((mask & center & valid).sum() / center.sum()) for color, mask in masks.items()}
    color = max(scores, key=scores.get)
    if scores[color] < .45:
        return None
    values = brightness[center & valid & masks[color]]
    level = float(np.median(values))
    state = "on" if level >= 175 else "off" if level < 95 else "uncertain"
    return {
        "color": color,
        "indicator_role": {"green": "run", "yellow": "warning", "red": "fault"}[color],
        "status": state,
        "color_confidence": round(scores[color], 4),
        "brightness": round(level, 1),
    }


class VisualTargetModule:
    def __init__(self, module_id: str, config: Mapping[str, Any]):
        self.module_id = module_id
        self.config = dict(config)

    def run(self, context: ModuleContext) -> dict[str, Any]:
        if not self.config.get("enabled", True):
            return {"enabled": False, "status": "disabled"}
        objects = [item for item in context.objects if item.get("type") == self.module_id]
        return {
            "enabled": True,
            "status": "confirmed" if objects else "unavailable",
            "count": len(objects),
            "objects": objects,
            "confidence": max((item["confidence"] for item in objects), default=0.0),
        }
