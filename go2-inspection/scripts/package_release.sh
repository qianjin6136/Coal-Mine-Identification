#!/usr/bin/env bash
# 从仓库根目录运行 bash go2-inspection/scripts/package_release.sh v2026.12.20 [训练轮次目录]
set -euo pipefail

tag=${1:-}
run=${2:-}
if [[ ! $tag =~ ^v[0-9][0-9A-Za-z._-]*$ || $# -gt 2 ]]; then
    echo "用法：bash $0 v版本号 [包含 weights/best.pt 的训练轮次目录]" >&2
    exit 2
fi
if [[ -n $run ]]; then run=$(realpath -e "$run"); fi
cd "$(dirname "$0")/../.."
if [[ -n $(git status --porcelain) ]]; then
    echo "请先检查并提交工作区改动。源码包取自 HEAD。" >&2
    exit 1
fi

models=go2-inspection/runtime_data/models
weight="$models/tunnel_three_classes.pt"
[[ -s $weight ]] || { echo "缺少模型文件 $weight" >&2; exit 1; }
if [[ -n $run ]] && ! cmp -s "$run/weights/best.pt" "$weight"; then
    echo "该轮次的 best.pt 与当前部署权重不一致，请核对训练目录。" >&2
    exit 1
fi

output="$PWD/dist/$tag"
[[ ! -e $output ]] || { echo "目录已存在，请检查 $output 或换用新版本号。" >&2; exit 1; }
mkdir -p dist
tmp=$(mktemp -d "$PWD/dist/.release-XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/assets"
name="Coal-Mine-Identification-$tag"
git archive --format=zip --prefix="$name/" -o "$tmp/assets/$name-full.zip" HEAD
# 保留 git archive 写入的中文文件名编码和脚本权限。
python3 - "$tmp/assets" "$name" "$weight" <<'PYTHON'
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

directory, name, weight = sys.argv[1:]
with ZipFile(Path(directory) / f"{name}-full.zip", "a", ZIP_DEFLATED) as archive:
    archive.write(weight, f"{name}/{weight}")
with ZipFile(Path(directory) / f"{name}-models.zip", "w", ZIP_DEFLATED) as archive:
    archive.write(weight)
PYTHON
if [[ -n $run ]]; then
    mkdir -p "$tmp/training/weights"
    cp "$run"/weights/{best,last}.pt "$tmp/training/weights/"
    cp "$run/results.csv" "$tmp/training/"
    # 只保留可移植的训练参数，省去本机模型、数据和输出路径。
    sed -E '/^(model|data|project|save_dir):/d' "$run/args.yaml" > "$tmp/training/args.yaml"
    (cd "$tmp" && zip -qr "assets/$name-training.zip" training)
fi
(
    cd "$tmp/assets"
    for file in *.zip; do zip -T "$file"; done
    sha256sum *.zip > SHA256SUMS.txt
)
mv -T "$tmp/assets" "$output"
printf '提交 %s\n发布附件目录 %s\n' "$(git rev-parse HEAD)" "$output"
