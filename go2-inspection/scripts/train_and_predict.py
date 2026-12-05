"""从已标注检测数据自动划分验证集、训练并预测独立测试图片。"""

import argparse
from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
WEIGHTS_URL = "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt"


def images(directory):
    files = sorted(p.relative_to(directory) for p in directory.rglob("*")
                   if p.is_file() and p.suffix.lower() in IMAGE_TYPES)
    if not files:
        raise ValueError(f"未找到图片：{directory}")
    if len({p.with_suffix("") for p in files}) != len(files):
        raise ValueError(f"同目录下有同名但扩展名不同的图片：{directory}")
    return files


def check_label(path, class_count):
    if not path.is_file():
        raise ValueError(f"缺少标签：{path}（已确认的负样本可用空文件）")
    count = 0
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            category, *box = line.split()
            x, y, w, h = map(float, box)
            valid = (0 <= int(category) < class_count and 0 <= x <= 1 and 0 <= y <= 1
                     and 0 < w <= 1 and 0 < h <= 1)
            if not valid:
                raise ValueError
        except ValueError:
            raise ValueError(f"YOLO 类别编号或坐标有误：{path} 第 {line_number} 行") from None
        count += 1
    return count


def split_images(files, fraction, seed):
    groups = defaultdict(list)
    for path in files:
        groups[path.parts[0]].append(path)
    if len(groups) < 2:
        raise ValueError("至少需要两个独立样本或采集批次，才能留出验证集。")
    keys = list(groups)
    random.Random(seed).shuffle(keys)
    target = len(files) * fraction
    sizes = 0
    candidates = []
    for index, key in enumerate(keys[:-1], 1):
        sizes += len(groups[key])
        candidates.append((abs(sizes - target), index))
    cut = min(candidates)[1]
    return {name: [p for key in subset for p in groups[key]]
            for name, subset in (("val", keys[:cut]), ("train", keys[cut:]))}


def get_weights(path, model_loader):
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"下载 YOLO26n 权重到 {path}", flush=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".pt", delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        with urlopen(WEIGHTS_URL, timeout=60) as response, partial.open("wb") as dest:
            shutil.copyfileobj(response, dest)
        model_loader(str(partial))
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "training_input")
    parser.add_argument("--output", type=Path, default=ROOT / "runtime_data/runs/field")
    parser.add_argument("--val-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", help="例如 cpu 或 0，默认自动选择")
    args = parser.parse_args()
    if not 0 < args.val_fraction < 1 or min(args.epochs, args.batch, args.imgsz) < 1:
        parser.error("验证比例应在 0 和 1 之间，epochs、batch、imgsz 应为正数")
    os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / "data"))
    try:
        from ultralytics import YOLO
        import yaml
    except ImportError:
        parser.exit(1, "请使用已安装项目 vision 依赖的 Python 环境。\n")

    source = args.input.resolve()
    labeled = source / "train/images"
    labels = source / "train/labels"
    test = source / "test"
    classes = source / "classes.txt"
    if classes.is_file():
        names = classes.read_text(encoding="utf-8-sig").splitlines()
    else:
        config = json.loads((ROOT / "configs/classes_field_detect.json").read_text(encoding="utf-8"))
        names = [name for name, info in config.items() if info["train"]]
    if not names or any(not name.strip() for name in names) or len(set(names)) != len(names):
        parser.error("classes.txt 需要按编号每行填写一个唯一的类别名")
    tests = images(test)
    splits = split_images(images(labeled), args.val_fraction, args.seed)
    for split, files in splits.items():
        if not sum(check_label(labels / p.with_suffix(".txt"), len(names)) for p in files):
            parser.error(f"{split} 划分没有目标框，请检查标签或调整 --seed")
    print("类别：", dict(enumerate(names)), flush=True)
    weights = get_weights(ROOT / "models/base/yolo26n.pt", YOLO)
    args.output.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d_%H%M%S_"),
                                dir=args.output.resolve()))
    dataset = run / "dataset"
    for split, files in splits.items():
        for image in files:
            for kind, src, rel in (("images", labeled, image), ("labels", labels, image.with_suffix(".txt"))):
                dst = dataset / kind / split / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src / rel, dst)
    config_path = dataset / "dataset.yaml"
    config_path.write_text(yaml.safe_dump(dict(path=str(dataset), train="images/train",
                                               val="images/val", names=names), allow_unicode=True),
                           encoding="utf-8")
    print(f"训练 {len(splits['train'])} 张，验证 {len(splits['val'])} 张，测试 {len(tests)} 张。输出：{run}", flush=True)
    device_args = ["--device", args.device] if args.device else []
    subprocess.run([sys.executable, str(ROOT / "scripts/train_detector.py"), str(config_path),
                    "--weights", str(weights), "--epochs", str(args.epochs), "--batch", str(args.batch),
                    "--imgsz", str(args.imgsz), "--project", str(run), "--name", "train", *device_args],
                   check=True)
    best = run / "train/weights/best.pt"
    model = YOLO(str(best))
    predictions = run / "test_predictions"
    for path in tests:
        result, = model.predict(str(test / path), imgsz=args.imgsz, device=args.device, verbose=False)
        dest = predictions / "images" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        result.save(filename=str(dest))
        if len(result.boxes):
            txt = predictions / "labels" / path.with_suffix(".txt")
            txt.parent.mkdir(parents=True, exist_ok=True)
            result.save_txt(str(txt), save_conf=True)
    print(f"最佳权重：{best}\n验证指标：{run / 'train/results.csv'}\n测试预测图片：{predictions / 'images'}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
