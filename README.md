# Coal Mine Identification

本项目用于煤矿巡检比赛的实时预览、数据采集、视觉识别、人工复核和正式报告生成。树莓派在巡检过程中独立保存气体、热像和可见光；比赛结束后把完整数据复制到上位机，由上位机统一导入处理。

- 树莓派只运行 `raspberry-pi-sensor-logger`。
- 上位机只运行 `go2-inspection`，支持 64 位 Windows 11 和 Ubuntu 22.04、24.04。

## Ubuntu 上位机一键启停和更新

已安装云台和实时预览服务时，首次更新蜂鸣器和云台功能按下表顺序操作。可在应用菜单搜索“巡检”，也可以在本机项目根目录运行脚本。

| 顺序 | 脚本 | 操作 |
| --- | --- | --- |
| 1 | `./停止巡检.sh` | 停止采集和云台，核实远端状态后断开脚本建立的隧道，关闭脚本启动的空闲网页服务。 |
| 2 | `./巡检控制.sh` | 选 8，备份并同步采集端。也可按[PyCharm 远程主机步骤](go2-inspection/docs/树莓派实时传输.md)上传。平时没有代码更新可跳过。 |
| 3 | 树莓派终端 | 首次升级在树莓派运行 `cd ~/raspberry-pi-sensor-logger && bash scripts/install_service.sh --gimbal --live`，安装控制服务及 GPIO 依赖。 |
| 4 | `./启动巡检.sh` | 启动采集、云台、SSH 转发和网页，打开[实时监控](http://127.0.0.1:8000/ui?live=1)。无异常时云台定位后保持，蜂鸣器静音。 |

**自动报警**　树莓派连续采集时，气体浓度越过项目阈值、热像最高温超过 45 ℃ 或收到烟雾信号，均会立即鸣响并在 1 秒后启动云台。短时异常恢复后，自动扫描仍会完成首轮左右和上下运动，期间可手动停转。烟雾输入默认关闭，详见[自动联动和烟雾配置](raspberry-pi-sensor-logger/README.md#三类异常自动联动)。

**实时控制**　在树莓派画面下方点“蜂鸣”，响满 1 秒开始扫描，再点“静音”同时停止扫描。也可单独点“云台”启动，再点“停转”。每次启动先在中位保持 0.4 秒，随后底座左右转动并回中，再上下转动并回中，交替循环。两种停止操作都会让云台平滑恢复到底座 12°、俯仰 90° 并保持。

目标默认为 `aabb942218@pi.local`。按提示输入登录或 sudo 密码。旧的手动 SSH 隧道请先按 Ctrl+C 关闭。停用云台和蜂鸣器服务选 3，恢复服务选 4，只接通或断开预览选 5 或 6，查看状态选 7。关闭浏览器不会停机，停止本轮也不会取消开机自启。新电脑上可用 `bash go2-inspection/scripts/install_shortcuts.sh` 创建三个应用菜单入口。

## 蜂鸣器接线（可选）

**不接蜂鸣器也能单独控制云台。** 断电后接线，选用带驱动、支持 3.3 V 高电平触发的有源蜂鸣器模块。

| 模块端子 | 树莓派 5 接法 |
| --- | --- |
| IN / S | BCM GPIO 17，物理第 11 针。高电平响，低电平静音 |
| GND / − | GND，例如物理第 6 针。外部供电时也要共地 |
| VCC / + | 按模块额定电压供电。GPIO 只接信号端，不能接入 5 V |

云台原接线保持不变，底座接 GPIO 13（第 33 针），俯仰接 GPIO 12（第 32 针）。详见[采集端接线说明](raspberry-pi-sensor-logger/README.md#蜂鸣器接线和云台控制)。

## 云台按钮不可用时

网页读取树莓派控制服务的状态。舵机没有向网页返回接线状态，蜂鸣器未接也不会使云台掉线。巡检运行时打开[实时状态](http://127.0.0.1:8000/api/v1/live)，按下表排查。

| 看到的结果 | 下一步 |
| --- | --- |
| 页面打不开，或返回 503 | 在“巡检控制”选 7 查看网页、SSH 隧道和采集服务状态。仅接通预览不会启动已停止的树莓派服务 |
| 能看图，但没有 `controls` 字段 | 采集端尚未提供控制接口，核对树莓派上的代码版本并重启采集服务 |
| `controls: null` | 采集端无法联系云台服务。检查下方的启动命令和日志，即使服务显示 active 也可能仍使用旧版入口 |
| `controls.gimbal` 为 `false` 或 `true` | 云台控制服务已连接，分别表示未扫描或扫描中。只有 `buzzer` 为 `null` 时，云台仍可使用 |

在树莓派终端执行以下只读检查。

```bash
systemctl show servo-scanner.service -p ActiveState -p ExecStart
journalctl -u servo-scanner.service -n 30 --no-pager
```

新版启动命令包含 `-m sensor_logger.actuators`。如果仍是 `PWM.py --duration 0`，请先同步新版采集端，再按上表第 3 步重新安装服务。该操作会重启采集并使云台归中，请在两轮巡检之间执行。

## 手动停机和排查

以下步骤适用于已用 `--gimbal --live` 安装的树莓派。树莓派的 `systemctl` 命令和上位机的 SSH 命令都可以在任意目录执行。

1. **树莓派终端**（例如 VS Code 的远程终端）执行下面两行。第一行停止采集和实时预览，蜂鸣器静音，云台归中并关闭 PWM。第二行按顺序显示采集和云台的状态，两行都应为 `inactive`。

   ```bash
   sudo systemctl stop sensor-logger.service
   systemctl is-active sensor-logger.service servo-scanner.service
   ```

2. **上位机本地终端**中，在运行 `ssh -N -L …` 的窗口按 `Ctrl+C` 断开隧道。如果用同一个 SSH 会话登录树莓派并转发端口，完成第 1 步后输入 `exit`。
3. **上位机网页服务**可以留着做离线复核。要关闭它，先等识别任务结束，再到启动 Uvicorn 的终端按 `Ctrl+C`。关闭浏览器不会停止后台服务。

如果上位机在 Ubuntu 后台运行，找不到启动窗口，先执行 `ss -ltnp 'sport = :8000'` 查看监听进程。用 `ps -p <PID> -o args=` 核对命令行，确认是本项目的 `uvicorn app.api:app` 后，再执行 `kill -INT <PID>`。把两处 `<PID>` 换成刚查到的数字。再次检查 8000 端口，应不再有该进程监听。

如果只想暂停其中一项，按下表操作。

| 目的 | 在哪里操作 | 操作 | 仍在运行的功能 |
| --- | --- | --- | --- |
| 停用云台和蜂鸣器 | 树莓派 | `sudo systemctl stop servo-scanner.service` | 本地采集和实时预览 |
| 只断开实时传输 | 上位机 | 在 SSH 隧道终端按 `Ctrl+C` | 树莓派采集、落盘和当前蜂鸣器及云台状态 |
| 只关闭网页服务 | 上位机 | 在 Uvicorn 终端按 `Ctrl+C` | SSH 隧道和树莓派各项服务 |

**下次使用**时，在树莓派执行 `sudo systemctl start sensor-logger.service`。云台会定位到初始角度并保持。如果采集一直开着、只停过云台，用 `sudo systemctl start servo-scanner.service` 单独恢复。临时停止不会取消开机自启。

查看[树莓派停启和自启设置](raspberry-pi-sensor-logger/README.md#日常停启)或[重新建立 SSH 隧道并启动上位机](go2-inspection/docs/树莓派实时传输.md)。

## 当前技术路线

1. 热源识别：读取热像 `thermal_stats_v1` 的整幅图最高温；最高温严格大于 45.0℃ 才记为异常，45.0℃本身正常。
2. 编号牌：编号合法范围统一为 1～5。先检测编号牌，再识别其中数字。
3. LED数字表：检测表框，支持人工录入读数。
4. 指针表：定位表盘，支持人工录入三块表的读数。
5. 气体探测：保存 CH4、O2、CO、H2S 中文七列日志，并在报告数据中汇总。

机器人自主行走、泥泞/浅水/斜坡通过、夜视遥控、自动返航和人员/车辆跟随属于运动控制项目，不在本仓库实现范围。

## 项目结构

```text
Coal-Mine-Identification/
├── README.md
├── 2026煤矿机器人创新大赛_赛道执行方案.docx
├── raspberry-pi-sensor-logger/
│   ├── src/sensor_logger/        # 气体、MLX90640 和 USB 相机采集
│   ├── scripts/                  # 安装、服务、诊断、导出
│   └── README.md
└── go2-inspection/
    ├── app/                      # FastAPI、离线导入、识别、复核、报告
    ├── app/meters/               # 仪表识别研发基础
    ├── frontend/                 # 控制中心、点云建模、AI 中台和离线工作台
    ├── configs/                  # 当前 v2 数据与运行配置
    ├── dataset_inbox/            # 每轮巡检数据收件区
    ├── docs/
    │   ├── 部署与使用.md
    │   └── 数据标注与模型训练.md
    ├── scripts/                  # 安装、训练、评估、标注与健康检查
    └── runtime_data/             # 本机数据库、归档、模型、日志和证据
```

## 树莓派采集端

推荐 Raspberry Pi OS Bookworm 64 位；树莓派 Ubuntu 按采集端安装脚本支持范围执行。硬件包括 4MZ-HH4 四合一气体模组、MLX90640 和两台 UVC USB 摄像头。

```bash
cd raspberry-pi-sensor-logger
bash scripts/setup_raspberry_pi.sh
# 按提示重启，回到本目录并完成硬件诊断后再安装服务
bash scripts/install_service.sh
```

树莓派 5 如需同时启用双舵机扫描和实时预览，请按照[采集端更新说明](raspberry-pi-sensor-logger/README.md)执行 `bash scripts/install_service.sh --gimbal --live`。首次升级也需执行该命令。

默认气体每 5 秒采样一次，热像约每秒一次。两路 RGB 各自以 10 帧/秒为目标采集，实时预览在内存中用新帧替换上一帧，上位机不自动保存。树莓派每路首帧存一张，之后每 2 秒存一张，保留历史照片。深度相机只保留页面占位。

```text
data/
├── gas/*.csv
├── thermal/thermal_YYYYMMDD_HHMMSS_ffffff_NNNNNN.png
└── visible/
    ├── rgb1/color_YYYYMMDD_HHMMSS_ffffff.jpg
    └── rgb2/color_YYYYMMDD_HHMMSS_ffffff.jpg
```

气体 CSV 固定七列：`时间、编号、CH4(%LEL)、O2(%VOL)、CO(ppm)、H2S(ppm)、状态`。热像 PNG 必须携带 `thermal_stats_v1` 文本元数据。详细接线、安装、参数和排错见 [树莓派采集端说明](raspberry-pi-sensor-logger/README.md)。

## 上位机安装

GPU 模式需要 NVIDIA GPU。安装器读取 GPU 0 的驱动和计算能力，自动选择 cu118、cu126 或 cu130，不回退到 CPU。

Windows 11：

```powershell
cd go2-inspection
py -3.12 scripts/install.py
.\scripts\start_server.ps1
```

Ubuntu 22.04 / 24.04（GPU）：

```bash
cd go2-inspection
bash scripts/install_ubuntu.sh
bash scripts/start_server.sh
```

Ubuntu 24.04 本地工作台可使用项目默认的 `noop` 检测器，支持离线导入和人工复核。此模式跳过 YOLO 目标检测。请在 `go2-inspection` 目录运行以下命令（需要系统包 `python3.12-venv`）。

```bash
bash scripts/local_workbench.sh install
bash scripts/local_workbench.sh start
```

启动后打开[机器人控制中心](http://127.0.0.1:8000/ui)。默认保留 V4 模拟演示。查看树莓派实时数据请先按[两端联调指南](go2-inspection/docs/树莓派实时传输.md)配置 SSH 隧道，再打开[实时预览](http://127.0.0.1:8000/ui?live=1)。原有的批次识别、复核和报告入口在[离线工作台](http://127.0.0.1:8000/offline)。完整说明见 [上位机部署与使用](go2-inspection/docs/%E9%83%A8%E7%BD%B2%E4%B8%8E%E4%BD%BF%E7%94%A8.md)。

控制中心的「点云建模」可查看随项目提供的实测点云，也可在浏览器本地导入 XYZ 文本。两种模式下都可使用，详见[点云建模与前端目录](go2-inspection/docs/部署与使用.md#点云建模与前端目录)。

## 离线导入与报告

把树莓派一轮巡检的三个目录复制到：

```text
go2-inspection/dataset_inbox/
├── gas/
├── thermal/
└── visible/
```

上位机只接受当前格式：

- 可见光保留 `visible/rgb1/` 和 `visible/rgb2/` 两级目录。仍兼容旧版直接放在 `visible/` 下的 `color_YYYYMMDD_HHMMSS_ffffff.jpg`。
- 热像：`thermal_YYYYMMDD_HHMMSS_ffffff_NNNNNN.png`，且包含 `thermal_stats_v1`
- 气体：当前中文七列 CSV
- 热源识别：每张整帧最高温超过 45℃ 的热像直接作为证据输出

工作台流程为预检、确认识别、结果复核/人工修正、重跑、确认报告。视觉批次先进入编号阶段；确认编号 5 后，从下一次抓拍开始识别 LED数字表和指针表。

生成报告前必须在 `go2-inspection/configs/app.json` 填写：

```json
{
  "report": {
    "team_name": "填写参赛队名",
    "track_name": "巡检类——运输巷道、硐室设备智能巡检赛（I1）"
  }
}
```

正式接口：

- `GET /api/v1/offline-batches/{batch_id}/report.html`
- `GET /api/v1/offline-batches/{batch_id}/gas-log.csv`

HTML 为 UTF-8、自包含内联样式，证据图使用 data URI，保留现用赛项的原序号，结果填入第 4、7～9、15 项。队名为空时报告接口返回 409。

当前数据库和运行设置都有 schema 版本。遇到本届旧文件时，应先归档，再让程序初始化新文件；程序不会自动删除、改写或迁移旧数据。

## 数据安全

`dataset_inbox/` 中原始文件不会被修改或删除。运行归档、数据库、模型和证据保存在 `runtime_data/`，现场样本通常位于 `go2-inspection/sample/` 或外部数据盘。

外部资产位置：

- 模型权重：`go2-inspection/runtime_data/models/`
- 现场样本：`go2-inspection/sample/` 或交接外部数据盘
- 每轮导入原始数据：`go2-inspection/dataset_inbox/`
- 导入归档、数据库、证据与日志：`go2-inspection/runtime_data/`
- 数据配置和训练方法：[数据标注与模型训练](go2-inspection/docs/%E6%95%B0%E6%8D%AE%E6%A0%87%E6%B3%A8%E4%B8%8E%E6%A8%A1%E5%9E%8B%E8%AE%AD%E7%BB%83.md)

模型权重、现场样本、运行数据和本地验收资产均不随 Git 上传。交接时必须另行复制这些外部资产，并记录权重、配置、类别表和数据版本。
