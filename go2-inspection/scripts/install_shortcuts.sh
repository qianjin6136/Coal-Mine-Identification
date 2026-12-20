#!/usr/bin/env bash
# 当前 Ubuntu 用户的应用菜单，不需要 sudo。
set -euo pipefail
script="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/inspection.sh"
folder="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$folder"
# Exec 对 % 有占位符语义。拒绝需要额外转义的路径。
if [[ "$script" == *['"$`\']* || "$script" == *$'\n'* ]]; then
  echo "项目路径含特殊字符，请用项目根目录的启动脚本。" >&2
  exit 1
fi
shortcut() {
  local file="$folder/go2-inspection-$1.desktop"
  cat > "$file" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Exec=/bin/bash "${script//%/%%}" $1 --desktop
Icon=$3
Terminal=true
Categories=Utility;
EOF
  echo "已创建 $file"
}
shortcut connect 连接巡检预览 camera-video
shortcut start 启动巡检 media-playback-start
shortcut stop 停止巡检 media-playback-stop
shortcut menu 巡检控制 preferences-system
