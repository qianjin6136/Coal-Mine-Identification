#!/usr/bin/env bash
# systemd 在启动云台前以 root 身份运行。只有 PWM 的三个控制属性交给采集用户。
set -Eeuo pipefail
user="${1:?缺少云台运行用户}"
overlay="$(dirname -- "$0")/rp1-pwm0-12-13.dtbo"

find_chip() {
  local path
  for path in /sys/class/pwm/pwmchip*; do
    if [[ -d "$path" && "$(readlink -f -- "$path")" == */1f00098000.pwm/* ]]; then
      printf '%s\n' "$path"
      return 0
    fi
  done
  return 1
}

if ! chip="$(find_chip)"; then
  if ! command -v dtoverlay >/dev/null; then
    echo "未找到 RP1 PWM0 和 dtoverlay，请检查树莓派 5 硬件及设备树工具。" >&2
    exit 1
  fi
  dtoverlay "$overlay"
  for ((i=0; i<40; i++)); do
    if chip="$(find_chip)"; then break; fi
    sleep 0.05
  done
fi
if [[ -z "$chip" ]]; then
  echo "未检测到 RP1 PWM0 (1f00098000.pwm)，停止云台初始化。" >&2
  exit 1
fi

for channel in 0 1; do
  dir="$chip/pwm$channel"
  if [[ ! -d "$dir" ]]; then
    echo "$channel" > "$chip/export"
  fi
  for ((i=0; i<40; i++)); do
    [[ -e "$dir/period" && -e "$dir/duty_cycle" && -e "$dir/enable" ]] && break
    sleep 0.05
  done
  chown -- "$user" "$dir/period" "$dir/duty_cycle" "$dir/enable"
done
