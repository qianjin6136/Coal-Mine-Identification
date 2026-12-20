#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
VENV_PYTHON="${PROJECT_ROOT}/.venv/bin/python"
INSTALL_USER="$(id -un)"
GIMBAL=0
LIVE=0
STATION_ID=""

usage() {
  echo "用法: bash scripts/install_service.sh [--gimbal] [--live] [STATION_ID]"
  echo "--gimbal 启用树莓派 5 云台和 GPIO 17 蜂鸣器，异常时自动鸣响，1 秒后扫描。"
  echo "--live 启用本机 127.0.0.1:8765 实时预览，点击启动巡检后才开始存档。"
}

for arg in "$@"; do
  case "$arg" in
    --gimbal) GIMBAL=1 ;;
    --live) LIVE=1 ;;
    -h|--help) usage; exit 0 ;;
    -*) usage >&2; exit 2 ;;
    *)
      if [[ -n "$STATION_ID" || ! "$arg" =~ ^[A-Za-z0-9._-]{1,64}$ ]]; then
        usage >&2
        exit 2
      fi
      STATION_ID="$arg"
      ;;
  esac
done
if ((EUID == 0)); then
  echo "请使用普通登录用户运行本脚本，不要执行 sudo $0。" >&2
  exit 2
fi
if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "缺少虚拟环境 $VENV_PYTHON，请先运行 bash scripts/setup_raspberry_pi.sh。" >&2
  exit 1
fi

escape_sed_replacement() {
  printf '%s' "$1" | sed 's/[\\&|]/\\&/g'
}

ESCAPED_USER="$(escape_sed_replacement "$INSTALL_USER")"
ESCAPED_ROOT="$(escape_sed_replacement "$PROJECT_ROOT")"
ESCAPED_PYTHON="$(escape_sed_replacement "$VENV_PYTHON")"
TEMP_DIR="$(mktemp -d)"
trap 'rm -rf -- "$TEMP_DIR"' EXIT

render_unit() {
  local name="$1"
  sed \
    -e "s|@@SENSOR_LOGGER_USER@@|${ESCAPED_USER}|g" \
    -e "s|@@PROJECT_ROOT@@|${ESCAPED_ROOT}|g" \
    -e "s|@@VENV_PYTHON@@|${ESCAPED_PYTHON}|g" \
    "$PROJECT_ROOT/deploy/$name" >"$TEMP_DIR/$name"
  if grep -q '@@' "$TEMP_DIR/$name"; then
    echo "$name 仍有未替换的占位符。" >&2
    exit 1
  fi
}

render_unit sensor-logger.service
if ((GIMBAL)); then
  render_unit servo-scanner.service
  [[ -r "$PROJECT_ROOT/src/sensor_logger/PWM.py" ]] || { echo "缺少 PWM.py" >&2; exit 1; }
  [[ -r "$PROJECT_ROOT/src/sensor_logger/actuators.py" ]] || { echo "缺少 actuators.py" >&2; exit 1; }
  if ! "$VENV_PYTHON" -c 'from gpiod import Chip, LineSettings; from gpiod.line import Direction, Value' 2>/dev/null; then
    "$VENV_PYTHON" -m pip install 'gpiod>=2.2,<3'
  fi
  if getent group gpio >/dev/null; then
    sed -i '/^\[Service\]$/a SupplementaryGroups=gpio' "$TEMP_DIR/servo-scanner.service" "$TEMP_DIR/sensor-logger.service"
  else
    echo "未找到 gpio 组，请确认服务用户有权打开 RP1 的 /dev/gpiochip 设备。" >&2
  fi
  sudo install -d -m 0755 /usr/local/lib/sensor-logger
  sudo install -m 0644 "$PROJECT_ROOT/deploy/"{prepare_pwm.sh,rp1-pwm0-12-13.dtbo} /usr/local/lib/sensor-logger/
  sudo install -m 0644 "$TEMP_DIR/servo-scanner.service" /etc/systemd/system/
fi
sudo install -m 0644 "$TEMP_DIR/sensor-logger.service" /etc/systemd/system/
# 不覆盖树莓派上已有的 /etc/default/sensor-logger 和用户自定义的服务配置。
if ((LIVE)) || [[ -n "$STATION_ID" ]]; then
  dropins=/etc/systemd/system/sensor-logger.service.d
  sudo install -d -m 0755 "$dropins"
  if ((LIVE)); then
    printf '[Service]\nEnvironment=SENSOR_LIVE=1\n' >"$TEMP_DIR/live.conf"
    sudo install -m 0644 "$TEMP_DIR/live.conf" "$dropins/"
  fi
  if [[ -n "$STATION_ID" ]]; then
    printf 'SENSOR_LOGGER_STATION_ID=%s\n' "$STATION_ID" >"$TEMP_DIR/station.env"
    printf '[Service]\nEnvironmentFile=%s/station.env\n' "$dropins" >"$TEMP_DIR/station.conf"
    sudo install -m 0644 "$TEMP_DIR/station."{env,conf} "$dropins/"
  fi
fi

sudo systemctl daemon-reload
sudo systemctl enable sensor-logger.service
if ((GIMBAL)); then
  # 旧版可能只挂在 multi-user.target，更新为由采集服务拉起。
  sudo systemctl reenable servo-scanner.service
fi
sudo systemctl restart sensor-logger.service
echo "采集服务已重启，运行用户 $INSTALL_USER，项目目录 $PROJECT_ROOT"
if ((LIVE)); then
  echo "默认仅预览，点击启动巡检后才开始保存和同步数据。"
fi
if ((GIMBAL)); then
  echo "巡检期间异常时蜂鸣器自动鸣响，1 秒后云台扫描。可在上位机实时画面下方操作。"
fi
echo "查看日志请运行 journalctl -u sensor-logger.service -u servo-scanner.service -f"
