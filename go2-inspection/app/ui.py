"""上位机控制中心与离线工作台。"""

from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"


def inspection_ui_html() -> str:
    return (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")


def offline_ui_html() -> str:
    return (FRONTEND_DIR / "offline.html").read_text(encoding="utf-8")
