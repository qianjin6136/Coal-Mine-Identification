#!/usr/bin/env bash
# Ubuntu 上位机。只操作本项目创建的 SSH 控制套接字和用户级网页服务。
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
target="${GO2_PI:-aabb942218@pi.local}"
port="${GO2_LIVE_PORT:-8765}"
web="${GO2_PORT:-8000}"
action="${1:-menu}"
if [[ ${2:-} == --desktop ]]; then
  trap 'result=$?; if [[ $result != 0 || $action == status || $action == sync ]]; then read -r -p "按回车关闭窗口…" || true; fi' EXIT
fi
fail() { echo "错误：$*" >&2; exit 1; }
for n in "$port" "$web"; do
  [[ $n =~ ^[1-9][0-9]{0,4}$ ]] && ((n <= 65535)) || fail "端口无效"
done
[[ $target != -* && $target != *[[:space:]]* && $web != "$port" ]] || fail "SSH 目标或端口无效"
state="${XDG_RUNTIME_DIR:-$HOME/.cache}/go2-inspection"
mkdir -p -m 700 "$state"
identity="$(printf '%s' "$target:$port" | sha256sum | cut -c1-12)"
socket="$state/$identity.sock"
unit="go2-inspection-$web.service"
url="http://127.0.0.1:$web"
ssh_opts=(-S "$socket" -o ConnectTimeout=6 -o ServerAliveInterval=10 -o ServerAliveCountMax=3)
tunnel_up() { ssh "${ssh_opts[@]}" -O check "$target" >/dev/null 2>&1; }
remote() { ssh "${ssh_opts[@]}" -tt "$target" "$@"; }

open_tunnel() {
  if ! tunnel_up; then
    ssh "${ssh_opts[@]}" -M -fN -o ExitOnForwardFailure=yes \
      -L "127.0.0.1:$port:127.0.0.1:8765" "$target" ||
      fail "无法建立隧道。检查 SSH 登录和本机 $port 端口，旧的手动隧道请先按 Ctrl+C。"
    tunnel_up || fail "SSH 控制连接未建立"
  fi
}
close_tunnel() {
  if tunnel_up; then
    ssh "${ssh_opts[@]}" -O exit "$target" || fail "无法关闭 SSH 隧道"
  fi
}
web_ready() {
  curl --noproxy '*' -fsS --max-time 2 "$url/health" 2>/dev/null | grep -q '"offline_batches_running"'
}
start_web() {
  if web_ready; then
    echo "复用已运行的上位机 $url"
    return
  fi
  local py="$root/.venv/bin/python"
  [[ -x $py ]] || py="$root/.venv-workbench/bin/python"
  [[ -x $py ]] || fail "请先安装上位机 Python 环境"
  local settings=()
  if [[ -n ${GO2_INSPECTION_SETTINGS:-} ]]; then
    settings+=(--setenv="GO2_INSPECTION_SETTINGS=$(realpath "$GO2_INSPECTION_SETTINGS")")
  fi
  if [[ -n ${GO2_RGB_SYNC_DIR:-} ]]; then
    settings+=(--setenv="GO2_RGB_SYNC_DIR=$(realpath -m "$GO2_RGB_SYNC_DIR")")
  fi
  systemd-run --user --quiet --collect --unit="$unit" --working-directory="$root" \
    --setenv="GO2_LIVE_PORT=$port" --setenv=PYTHONPATH= "${settings[@]}" \
    "$py" -m uvicorn app.api:app --host 127.0.0.1 --port "$web" --log-level warning ||
    fail "网页服务未启动，请检查 systemctl --user status $unit"
  for ((i=0; i<60; i++)); do
    if web_ready; then return; fi
    sleep 0.25
  done
  fail "网页服务尚未就绪，请查看 journalctl --user -u $unit -n 30"
}
stop_web() {
  if systemctl --user is-active --quiet "$unit"; then
    local health
    health="$(curl --noproxy '*' -fsS --max-time 3 "$url/health" 2>/dev/null || true)"
    if ! python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(bool(d["offline_batches_running"] or d["offline_batches_queued"]))' <<<"$health" 2>/dev/null; then
      echo "离线任务未结束或无法核实任务状态，保留网页服务。"
      return
    fi
    systemctl --user stop "$unit"
    echo "本脚本启动的网页服务已停止。"
  elif web_ready; then
    echo "网页服务由其他进程启动，已保留。"
  fi
}
set_recording() {
  local mode="$1" reply
  if tunnel_up; then
    reply="$(curl --noproxy '*' -fsS --max-time 6 -X POST -H 'X-Inspection-Control: 1' \
      "http://127.0.0.1:$port/inspection/$mode")" || return 1
  else
    # 即使上位机网页或隧道已退出，也能经 SSH 停止巡检。
    reply="$(ssh "${ssh_opts[@]}" -T "$target" \
      "curl --noproxy '*' -fsS --max-time 6 -X POST -H 'X-Inspection-Control: 1' http://127.0.0.1:8765/inspection/$mode")" || return 1
  fi
  python3 -c 'import json,sys; sys.exit(json.load(sys.stdin).get("recording") is not (sys.argv[1]=="on"))' "$mode" <<<"$reply"
}

check_preview() {
  local result
  for ((i=0; i<24; i++)); do
    if result="$(curl --noproxy '*' -fsS --max-time 4 "$url/api/v1/live" 2>/dev/null)" &&
        python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(not ("images" in d and "gas" in d))' <<<"$result" 2>/dev/null; then
      python3 -c 'import json,sys; sys.exit(type(json.load(sys.stdin).get("recording")) is not bool)' <<<"$result" ||
        fail "树莓派未提供巡检开关，旧版可能仍在存档。请选 9 完全停机，再选 8 更新采集端。"
      if [[ $action == start ]]; then
        set_recording on || fail "未能确认巡检启动，请在实时页面核对巡检状态。"
        echo "巡检已启动，开始保存数据。"
      else
        python3 -c 'import json,sys; print("已重连正在进行的巡检" if json.load(sys.stdin)["recording"] else "仅预览，未启动巡检")' <<<"$result"
      fi
      if ! python3 -c 'import json,sys; images=json.load(sys.stdin)["images"]; sys.exit(bool(images and "rgb2" not in images))' <<<"$result"; then
        echo "提示：树莓派仍在返回旧版单相机数据。请停止巡检并同步双相机程序。" >&2
      fi
      python3 -c '
import json, sys
sample = json.load(sys.stdin)
if "controls" not in sample:
    print("提示：树莓派尚未更新蜂鸣器和云台控制接口。", file=sys.stderr)
elif sample["controls"] is None:
    print("提示：预览已接通，云台控制服务暂未响应。若持续如此，请在巡检控制中选 7 检查服务版本。", file=sys.stderr)
' <<<"$result"
      echo "实时接口已连通。$url/ui?live=1"
      if sync_status=$(curl --noproxy '*' -fsS --max-time 2 "$url/api/v1/live/rgb-sync" 2>/dev/null); then
        python3 -c 'import json,sys; d=json.load(sys.stdin); print("RGB 原图同步目录：" + d["directory"]); print("同步状态：" + (d["last_error"] or ("同步中" if d.get("running") else "等待巡检或下一次检查")))' <<<"$sync_status"
      fi
      if [[ ${GO2_OPEN_BROWSER:-1} == 1 ]]; then
        xdg-open "$url/ui?live=1" >/dev/null 2>&1 || echo "请在浏览器打开上面的地址。"
      fi
      return
    fi
    sleep 0.5
  done
  fail "预览不可用。请检查树莓派的 live.conf 和本机 GO2_LIVE_PORT。采集和云台可能仍在运行，可选 9 完全停机。"
}

if [[ $action == menu ]]; then
  printf '%s\n' "目标 $target" "1 启动巡检（异常时自动鸣响并延时扫描）" "2 停止巡检（保留预览）" "3 停用云台和蜂鸣器" "4 恢复云台和蜂鸣器服务" "5 接通预览" "6 断开预览" "7 查看状态" "8 同步采集端（需先停机）" "9 完全停机（关闭树莓派服务、隧道和空闲网页）" "0 退出"
  read -r -p '请选择：' answer
  actions=(quit start stop gimbal-stop gimbal-start connect disconnect status sync shutdown)
  [[ $answer =~ ^[0-9]$ ]] || fail "无效选项"
  action="${actions[answer]}"
fi

case "$action" in
  start|connect)
    open_tunnel
    start_web
    if [[ $action == start ]]; then
      echo "准备启动树莓派采集和双轴云台，请确保转动范围安全。"
      remote 'sudo systemctl start sensor-logger.service servo-scanner.service && systemctl is-active --quiet sensor-logger.service && systemctl is-active --quiet servo-scanner.service' ||
        fail "未确认两个服务均已启动。可能已部分启动，请检查 status 或执行 shutdown。"
    else
      remote 'systemctl is-active --quiet sensor-logger.service || {
        test -f "$HOME/raspberry-pi-sensor-logger/src/sensor_logger/inspection.py" &&
        systemctl show sensor-logger.service -p Environment --value | grep -qw SENSOR_LIVE=1 &&
        sudo systemctl start sensor-logger.service
      }' || fail "无法启动预览，请检查树莓派是否已升级并安装 --live 服务。"
    fi
    check_preview
    ;;
  stop)
    set_recording off || fail "未确认停止。请核对页面状态，必要时选 9 完全停机。"
    echo "已停止巡检存档和自动联动，保留预览。"
    ;;
  shutdown)
    remote 'sudo systemctl stop servo-scanner.service sensor-logger.service && for unit in servo-scanner.service sensor-logger.service; do state=$(systemctl show -p ActiveState --value "$unit") || exit 1; echo "$unit $state"; [ "$state" = inactive ] || exit 1; done' ||
      fail "未能确认远端停止，保留本地预览。请在树莓派执行 sudo systemctl stop sensor-logger.service 并检查云台。"
    close_tunnel
    stop_web
    echo "树莓派采集和云台已停止，脚本管理的隧道已关闭。"
    ;;
  gimbal-stop)
    remote 'sudo systemctl stop servo-scanner.service && test "$(systemctl show -p ActiveState --value servo-scanner.service)" = inactive' ||
      fail "未能确认云台停止"
    echo "云台和蜂鸣器服务已停止。"
    ;;
  gimbal-start)
    remote 'systemctl is-active --quiet sensor-logger.service && sudo systemctl start servo-scanner.service && systemctl is-active --quiet servo-scanner.service' ||
      fail "恢复云台失败，请先确认采集服务正在运行"
    echo "云台和蜂鸣器服务已启动。检测到异常时将自动鸣响并延时扫描。"
    ;;
  disconnect) close_tunnel; echo "脚本管理的隧道已断开，未停止树莓派。" ;;
  status)
    if tunnel_up; then echo "SSH 隧道已建立"; else echo "脚本管理的隧道未建立"; fi
    if web_ready; then echo "网页服务运行中 $url"; else echo "网页服务未就绪"; fi
    remote 'systemctl show -p Id -p ActiveState -p SubState sensor-logger.service servo-scanner.service
      entry=$(systemctl show -p ExecStart --value servo-scanner.service)
      case "$entry" in
        *sensor_logger.actuators*)
          echo "已安装新版云台控制服务"
          [ -S /run/servo-scanner/control.sock ] || echo "云台控制接口尚未就绪，请检查 journalctl -u servo-scanner.service -n 30"
          ;;
        *PWM.py*) echo "当前为旧版 PWM.py 服务，不支持网页控制。请在树莓派项目目录重新运行 bash scripts/install_service.sh --gimbal --live" ;;
        *) echo "未识别云台服务入口，请检查 systemctl cat servo-scanner.service" ;;
      esac
      curl -fsS --max-time 3 http://127.0.0.1:8765/snapshot || echo "预览未连接"'
    ;;
  sync)
    cd "$root/../raspberry-pi-sensor-logger"
    # 源码白名单，避开本机虚拟环境、现场记录和用户私有配置。先解到临时目录再更新。
    tar -czf - README.md pyproject.toml requirements.txt scripts/*.sh scripts/check_oxygen.py deploy/*.service deploy/*.sh deploy/*.dts deploy/*.dtbo src/sensor_logger/*.py |
      ssh "${ssh_opts[@]}" -T "$target" 'set -eu
        cd "$HOME/raspberry-pi-sensor-logger"
        tmp=$(mktemp -d)
        trap "rm -rf -- \"$tmp\"" EXIT
        tar -xzf - -C "$tmp"
        test -s "$tmp/src/sensor_logger/cameras.py"
        PYTHONPATH="$tmp/src" .venv/bin/python -B -m sensor_logger --list-cameras
        for service in sensor-logger.service servo-scanner.service; do
          state=$(systemctl show -p ActiveState --value "$service")
          case "$state" in inactive|failed) ;; *) echo "请先在巡检控制选 9 完全停机再同步" >&2; exit 1;; esac
        done
        backup=$(mktemp "$HOME/pi-source-XXXXXXXX.tar.gz")
        set -- src/sensor_logger/*.py scripts/*.sh deploy README.md pyproject.toml requirements.txt
        if [ -f scripts/check_oxygen.py ]; then set -- "$@" scripts/check_oxygen.py; fi
        tar -czf "$backup" "$@"
        echo "原程序备份 $backup"
        cp -R "$tmp/." .
        echo "已更新程序，采集和云台保持停止。已安装 --live 的可选 5 接通预览。首次安装请在树莓派项目目录执行 bash scripts/install_service.sh --gimbal --live。"'
    ;;
  quit) exit 0 ;;
  *) fail "可用参数：start | stop | shutdown | gimbal-start | gimbal-stop | connect | disconnect | status | sync" ;;
esac
