"""Train the tunnel display reader from the annotated control-cabinet image."""
from pathlib import Path
import argparse
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.image_io import read_bgr_image
from app.meters.tunnel_display import train_display_model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", type=Path, help="Original 1536x1024 control cabinet image")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "runtime_data/models/tunnel_digits.npz")
    args = parser.parse_args()
    image = read_bgr_image(args.panel)
    if image is None or image.shape[:2] != (1024, 1536):
        parser.error("Expected the original 1536x1024 control cabinet photo")
    boxes = [(188, 244, 460, 415), (490, 244, 765, 415), (795, 244, 1066, 415)]
    print(train_display_model(image, boxes, ["26.3", "220.0", "5.2"], args.output))


if __name__ == "__main__":
    main()
