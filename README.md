# 湖北交通信息学院机器人巡检项目

本项目用于巡检比赛的实时预览、数据采集、硬件联动、视觉识别、人工复核与正式报告生成。仓库包含两端独立程序：

- **树莓派采集端（`raspberry-pi-sensor-logger/`）**：采集四合一气体（4MZ-HH4）、红外热像（MLX90640）和双路 USB RGB 相机数据并本地落盘；可选提供本机 8765 端口实时预览、只读原件增量同步、双轴舵机云台扫描与蜂鸣器报警联动。
- **上位机端（`go2-inspection/`）**：支持 64 位 Windows 11 与 Ubuntu 22.04 / 24.04，提供机器人控制中心（实时监控、硬件控制、三维点云建模、AI 中台 V4 演示）与离线工作台（批量导入预检、GPU 视觉识别、人工复核修正、HTML 报告及气体日志导出）。

**实时模式**下，开机或接通预览只更新内存中的画面和读数。在实时页面顶部点击「启动巡检」才开始保存气体 CSV、热像 PNG 和双路 RGB 照片，并启用自动报警联动。「停止巡检」会停止存档、自动同步和联动，保留预览。刷新页面或重连沿用树莓派当前状态。

巡检期间两路 RGB 每路默认每 2 秒保存一张 JPEG，后台自动同步原图到 `go2-inspection/training_input/captured/rgb1/` 和 `rgb2/`，保留原始文件名和微秒时间戳。树莓派 `data/` 默认上限为 512 MiB，超限按最后写入时间清理最旧文件。同步目录、容量配置与状态查询参见[实时联调指南](go2-inspection/docs/树莓派实时传输.md)。

> 机器人底盘自主行走、泥泞/浅水/斜坡通过、夜视遥控、自动返航以及人员/车辆跟随属于运动控制项目，不在本仓库实现范围内。

## 目录结构

```text
Coal-Mine-Identification/
├── README.md
├── 启动巡检.sh / 停止巡检.sh / 巡检控制.sh    # Ubuntu 上位机一键联调快捷脚本
├── raspberry-pi-sensor-logger/               # 树莓派采集端
│   ├── src/sensor_logger/                    # 气体、热像、双相机、实时流、归档、云台与报警联动
│   ├── deploy/                               # systemd 服务模板与树莓派 5 RP1 PWM 设备树
│   ├── scripts/                              # 树莓派环境安装、服务安装、硬件诊断与 U 盘导出
│   └── README.md
└── go2-inspection/                           # 上位机端
    ├── app/                                  # FastAPI 服务、视觉识别流水线、自动同步、离线复核与报告
    ├── configs/                              # app.json、modules.json、classes.json、stations.json 等
    ├── frontend/                             # 控制中心（console/）、点云（pointcloud/）、V4（v4/）、离线工作台（offline/）
    ├── dataset_inbox/                        # 手动导入每轮巡检数据的收件箱
    ├── runtime_data/                         # 本机 SQLite 数据库、归档、模型权重、证据图与日志（不入 Git）
    ├── docs/                                 # 部署与使用、实时传输、自动同步、数据标注与模型训练文档
    ├── scripts/                              # 上位机安装、启停、菜单快捷方式、就绪检查与模型训练脚本
    └── 启动服务器.bat                         # Windows 11 一键启动脚本
```

---

## 一、部署指南

### 1.1 硬件准备与树莓派接线

接线前**必须关闭树莓派电源**，严禁带电插拔。下表物理引脚均指树莓派 40 针排针编号。

| 外设模块 | 接口/信号 | 树莓派物理引脚 | BCM / 功能 | 说明 |
| --- | --- | --- | --- | --- |
| **MLX90640-D55**（红外热像） | VCC / GND / SDA / SCL | 2 或 4 / 6 / 3 / 5 | 5V / GND / BCM2 / BCM3 | I2C 默认地址 `0x33` |
| **4MZ-HH4**（四合一气体） | `+` / `-` / `R`(RX) / `T`(TX) | 2 或 4 / 6 / 8 / 10 | 5V / GND / BCM14(TXD) / BCM15(RXD) | UART `/dev/serial0`，9600 8N1，TX/RX 交叉且共地 |
| **双路 USB UVC 相机** | USB | 任意两个 USB 口 | V4L2 | 优先按 `/dev/v4l/by-path/*usb*-video-index0` 自动分配 |
| **双轴舵机云台**（树莓派 5） | 底座信号 / 俯仰信号 | 33 / 32 | BCM13（PWM0 Ch1）/ BCM12（PWM0 Ch0） | 底座初始 12°，俯仰初始 90°，需与电源共地 |
| **有源蜂鸣器模块**（可选） | IN(S) / GND / VCC | 11 / 6 / 按规格供电 | BCM17 / GND / — | 需带驱动且支持 3.3 V 高电平触发；**严禁向 GPIO 回送 5 V** |
| **数字量烟雾传感器**（选配） | DO / GND / VCC | 按实际引脚 | 默认关闭（示例 BCM22） | 需兼容 3.3 V 输入并共地，严禁直接接入 5 V 或模拟输出 |

> 不接蜂鸣器也能单独控制云台。详细接线说明见 [树莓派采集端手册](raspberry-pi-sensor-logger/README.md)。

---

### 1.2 树莓派采集端部署

推荐 **Raspberry Pi OS Bookworm 64 位**（亦支持 Ubuntu Server 22.04 / 24.04 ARM64），要求 Python ≥ 3.9、至少 4 GiB 可用磁盘空间。

1. **上传采集端代码**（仅需上传 `raspberry-pi-sensor-logger`，切勿复制 Windows 的 `.venv`）：
   ```powershell
   # 示例：在 Windows PowerShell 中上传到树莓派用户主目录
   scp -r ".\raspberry-pi-sensor-logger" <用户名>@<树莓派IP>:~/raspberry-pi-sensor-logger
   ```
2. **一键安装依赖并启用 I2C / UART**：
   ```bash
   cd ~/raspberry-pi-sensor-logger
   chmod +x scripts/*.sh
   ./scripts/setup_raspberry_pi.sh
   sudo reboot
   ```
   安装完成后**必须重启一次**，用户组（`dialout`、`video`、`i2c`）和串口/I2C 启动配置才会生效。
3. **重启后进行硬件诊断与单次实采验收**：
   ```bash
   cd ~/raspberry-pi-sensor-logger
   ./scripts/diagnose_hardware.sh
   .venv/bin/python -m sensor_logger --once --require-all-hardware
   ```
   确认 `data/gas`、`data/thermal`、`data/visible` 均有输出且命令以状态码 0 退出。可用下述只读命令核对双路相机分配（不打开设备、不启动云台）：
   ```bash
   PYTHONPATH=src .venv/bin/python -m sensor_logger --list-cameras
   ```
4. **安装开机自启服务**（普通用户执行，**不要在脚本前加 `sudo`**）：
   ```bash
   # 仅安装离线采集服务（不提供实时开关，启动即存档）
   bash scripts/install_service.sh

   # 树莓派 5 启用双轴云台、蜂鸣器联动与 8765 实时预览（推荐，首次升级也需执行此命令）
   bash scripts/install_service.sh --gimbal --live
   ```
   > 确认启用 SSH 服务以便上位机隧道连接：`sudo systemctl enable --now ssh`。

---

### 1.3 上位机端部署

上位机支持 **64 位 Windows 11** 和 **Ubuntu 22.04 / 24.04（x86_64）**，需要 Python 3.12。

#### 方案 A：GPU 完整模式（支持 YOLO 识别 + 全部功能，推荐）

要求配备 NVIDIA GPU 与官方驱动。安装脚本会自动检测 GPU 0 的驱动版本与计算能力，匹配 `cu118` / `cu126` / `cu130` 对应的 PyTorch，不回退 CPU。

- **Windows 11（PowerShell）**：
  ```powershell
  cd go2-inspection
  py -3.12 scripts/install.py
  ```
- **Ubuntu 22.04 / 24.04（普通用户执行，不要加 `sudo`）**：
  ```bash
  cd go2-inspection
  bash scripts/install_ubuntu.sh
  ```
  > Ubuntu 22.04 下若系统无 Python 3.12，脚本会自动下载并编译项目内 CPython 3.12.13（支持清华 PyPI 与国内源码镜像回退）。

#### 方案 B：Ubuntu 24.04 轻量本地工作台模式（无 GPU / 仅预览与人工复核）

跳过 YOLO GPU 依赖，仅支持实时预览、离线导入和人工复核（使用 `noop` 仅记录模式，需提前具备系统包 `python3.12-venv`）：

```bash
cd go2-inspection
bash scripts/local_workbench.sh install
```

#### 可选：安装 Ubuntu 应用菜单快捷方式

在 Ubuntu 桌面环境运行一次后，即可在应用菜单搜索“巡检”直接点击**连接巡检预览 / 启动巡检 / 停止巡检 / 巡检控制**：

```bash
bash go2-inspection/scripts/install_shortcuts.sh
```

---

### 1.4 启动前必做配置与外部资产准备

1. **填写参赛队名与赛道名称**  
   编辑 `go2-inspection/configs/app.json`，填写 `report.team_name`（**为空时正式报告下载接口会返回 HTTP 409**）：
   ```json
   {
     "report": {
       "team_name": "填写参赛队名",
       "track_name": "巡检类——运输巷道、硐室设备智能巡检赛（I1）"
     }
   }
   ```
2. **获取模型权重**
   在 [GitHub Releases](https://github.com/qianjin6136/Coal-Mine-Identification/releases) 的 Assets 中下载 `*-full.zip`，解压后权重已就位，仍需安装依赖。已有对应版本源码时，只需将 `*-models.zip` 解压到仓库根目录，先备份同名模型。Git 克隆和 GitHub 自动生成的 Source code 压缩包不含权重。

   当前模型目录为 `go2-inspection/runtime_data/models/`，包含以下文件或可选扩展：
   - 目标检测权重：`tunnel_three_classes.pt`（对应 `configs/app.json` 中 `detector.weights`）
   - LED 数字表使用内置七段读数规则。旧版电脑图片模板 `tunnel_digits.npz` 已停用。仅在具备经验证的打印件实拍模板时，才将其放到 `configs/modules.json` 指定的 `tunnel_digits_printed.npz`。
   - 编号牌分类模板（如启用编号牌识别）：`station_number_templates_v2.npz`
3. **运行就绪自检**（可选）：
   ```bash
   # Ubuntu
   cd go2-inspection && .venv/bin/python scripts/check_readiness.py
   # Windows PowerShell
   cd go2-inspection; .\.venv\Scripts\python.exe scripts/check_readiness.py
   ```

---

## 二、快速上手与日常启停

### 2.1 页面与接口入口总览

| 地址 | 用途 |
| --- | --- |
| [http://127.0.0.1:8000/ui](http://127.0.0.1:8000/ui)（或 `/`） | **机器人运维与控制中心**（默认呈现 V4 模拟回放与演示数据） |
| [http://127.0.0.1:8000/ui?live=1](http://127.0.0.1:8000/ui?live=1) | **树莓派实时监控模式**（实时双路 RGB、热像、四路气体、蜂鸣器与云台实物控制） |
| [http://127.0.0.1:8000/offline](http://127.0.0.1:8000/offline) | **离线工作台**（离线批次导入、参数调试、GPU 检测、人工复核、正式报告与气体日志下载） |
| [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health) | 上位机服务健康状态与队列任务计数 |
| [http://127.0.0.1:8000/api/v1/live](http://127.0.0.1:8000/api/v1/live) | 树莓派实时状态快照 JSON（用于核对采集时间、帧率、`controls` 与告警状态） |
| [http://127.0.0.1:8000/api/v1/sync/status](http://127.0.0.1:8000/api/v1/sync/status) | 巡检原件自动同步状态（启用自动同步时查看） |

---

### 2.2 Ubuntu 上位机一键启停与控制（推荐联调方式）

在仓库根目录执行以下脚本（或直接在应用菜单搜索“巡检”）：

| 脚本 | 作用 |
| --- | --- |
| 连接巡检预览（控制菜单选 `5`） | 接通 SSH 隧道和网页，进入 `/ui?live=1`。可在顶部查看「仅预览」或「巡检中」并切换。 |
| `./启动巡检.sh` | 接通预览并直接启动巡检。首次定位前请确认云台周围无障碍物。 |
| `./停止巡检.sh` | 停止存档和同步，退出自动联动，保留实时画面、读数、隧道和网页。 |
| `./巡检控制.sh` | 交互菜单：`1` 启动巡检、`2` 停止巡检、`3` 仅停用云台和蜂鸣器、`4` 恢复云台和蜂鸣器、`5` 只接通预览、`6` 只断开隧道、`7` 查看两端与服务版本状态、`8` 备份并同步采集端源码到树莓派、`9` 完全停机（包括脚本管理的隧道和空闲网页）、`0` 退出。 |

**常用环境变量**（同一终端内设置，启动与停止须使用相同配置）：

```bash
export GO2_PI=aabb942218@192.168.137.30   # 默认 aabb942218@pi.local；mDNS 无法解析时改树莓派 IP
export GO2_PORT=8000                      # 上位机网页端口（默认 8000）
export GO2_LIVE_PORT=8765                 # 本机 SSH 转发端口（默认 8765）
export GO2_OPEN_BROWSER=0                 # 设为 0 时启动不自动弹出浏览器
```

---

### 2.3 Windows 11 及手动启停方式

#### 1）仅使用上位机离线工作台 / 控制中心演示

- **Windows 11**：直接双击 `go2-inspection/启动服务器.bat`，或在 PowerShell 运行：
  ```powershell
  cd go2-inspection
  .\scripts\start_server.ps1
  ```
- **Ubuntu（GPU 模式）**：
  ```bash
  cd go2-inspection
  bash scripts/start_server.sh
  ```
- **Ubuntu 24.04（轻量工作台）**：
  ```bash
  cd go2-inspection
  bash scripts/local_workbench.sh start
  ```

#### 2）手动实时联调（Windows 11 或排错场景）

1. **树莓派端**：确保已通过 `--live` 安装服务，或在停掉后台服务后前台运行 `SENSOR_LIVE=1 .venv/bin/python -m sensor_logger`。可在树莓派本机执行 `curl -fsS http://127.0.0.1:8765/snapshot` 确认返回 JSON。
2. **上位机终端 A（建立 SSH 隧道，保持窗口开启）**：
   ```bash
   ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -L 127.0.0.1:8765:127.0.0.1:8765 <用户名>@<树莓派IP>
   ```
3. **上位机终端 B（带 `GO2_LIVE_PORT` 启动网页服务）**：
   - Windows PowerShell：
     ```powershell
     cd go2-inspection
     $env:GO2_LIVE_PORT = "8765"
     .\.venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000
     ```
   - Ubuntu：
     ```bash
     cd go2-inspection
     GO2_LIVE_PORT=8765 .venv/bin/python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
     ```
4. 浏览器打开 [http://127.0.0.1:8000/ui?live=1](http://127.0.0.1:8000/ui?live=1) 进行监控与控制。

---

### 2.4 局部停启与更新树莓派代码

| 目的 | 操作位置 | 命令 / 操作 | 仍保持运行的功能 |
| --- | --- | --- | --- |
| 完全停止树莓派服务（含预览） | 树莓派 | `sudo systemctl stop sensor-logger.service` 后核对 `systemctl is-active sensor-logger.service servo-scanner.service` 均为 `inactive` | 无（蜂鸣静音、云台归中并关闭 PWM） |
| 只停用云台和蜂鸣器 | 树莓派 / 菜单 | `sudo systemctl stop servo-scanner.service`（或 `./巡检控制.sh` 选 `3`） | 本地采集、落盘与实时预览 |
| 单独恢复云台和蜂鸣器 | 树莓派 / 菜单 | `sudo systemctl start servo-scanner.service`（或 `./巡检控制.sh` 选 `4`） | 全部恢复 |
| 只断开实时传输 | 上位机 | 在 SSH 隧道终端按 `Ctrl+C`（或 `./巡检控制.sh` 选 `6`） | 树莓派采集、落盘与当前硬件状态 |
| 只关闭网页服务 | 上位机 | 等待离线任务完成后，在 Uvicorn 终端按 `Ctrl+C` | SSH 隧道与树莓派服务 |
| 取消/恢复开机自启 | 树莓派 | `sudo systemctl disable --now sensor-logger.service` / `enable --now` | 按命令启停自启 |

**同步本机代码修改到已部署的树莓派**：

1. 先运行 `./巡检控制.sh` 选 **9** 完全停机（若存在手动 `ssh -N -L` 窗口请按 `Ctrl+C` 关闭）。
2. 运行 `./巡检控制.sh` 选 **8**（会自动检查相机映射、备份旧版至 `~/pi-source-XXXXXXXX.tar.gz` 并覆盖源码，保留 `.venv`、`data`、`logs` 与系统配置）；也可按 [树莓派实时传输指南](go2-inspection/docs/树莓派实时传输.md) 使用 PyCharm SFTP 上传。
3. 如涉及新增/升级云台、蜂鸣器或 systemd 模板，首次升级须在树莓派终端执行 `cd ~/raspberry-pi-sensor-logger && bash scripts/install_service.sh --gimbal --live`。
4. 选 **5** 接通预览，确认页面显示「仅预览」。如有手动启动的旧版上位机服务，先重启该进程。

---

## 三、各项功能操作指南

### 3.1 实时监控与环境感知（`/ui?live=1`）

- **运行总览**：顶部显示树莓派连接状态；「环境感知」卡片实时展示 CH4、O2、CO、H2S 浓度、单位、热像最高温及当前异常来源；右侧显示默认主画面（RGB 相机 1）。
- **实时监控**：
  - 点击画面上方分段按钮可在 **RGB 相机 1**、**RGB 相机 2**、**热像**、**深度相机**（预留占位）和 **本地视频**（支持切换本机摄像头、本地视频文件或 V4 回放）之间切换。
  - 画面左下角展示最新帧时间戳、采集帧率（每路目标 10 帧/秒）及热像整帧最高温。
  - 点击「截图 / 保存截图」仅在当前浏览器中保存截图（可在「数据管理」中查看与下载），**不会自动保存整轮巡检原件**。
- **巡检期间的树莓派本地存档策略**：默认气体每 5 秒采样 1 次、热像约每秒 1 帧、双路 RGB 首帧即存随后每 2 秒存 1 张，断网或关闭页面均不影响本地落盘。可在树莓派 `/etc/default/sensor-logger` 中修改 `SENSOR_RGB_SAVE_INTERVAL`、`SENSOR_RGB_FPS`、`SENSOR_RGB1`、`SENSOR_RGB2` 并在下次重启采集服务生效。

---

### 3.2 蜂鸣器、云台手动控制与三类异常自动联动

#### 手动控制（`/ui?live=1` 选中树莓派 RGB 或热像画面时可用）

两个控制按钮位于画面下方「截图」按钮左侧（普通演示页、本地视频和深度占位页不显示实物开关）：

- **蜂鸣 ↔ 静音**：
  - 点击「蜂鸣」后立即输出高电平鸣响，树莓派回读确认后计时 **1 秒** 自动开始云台扫描（期间云台按钮显示“待转”）。
  - 再次点击「静音」立即停止鸣响，同时终止扫描并让云台平滑归中（底座 12°、俯仰 90°）并保持。1 秒内点击「静音」会取消尚未开始的扫描。
- **云台 ↔ 停转**：
  - 点击「云台」可独立启动扫描（不改变蜂鸣器）：先在中位保持 0.4 秒 → 底座左右扫描（12° → 2° → 22° → 12°）→ 俯仰上下扫描（90° → 110° → 30° → 90°）交替循环，首轮约 12 秒。
  - 点击「停转」结束扫描并平滑归中保持（归中期间显示“归中”）；若在蜂鸣联动等待期间显示“待转”，点击可仅取消本次扫描而不关蜂鸣器。

#### 三类异常自动联动（树莓派本机独立执行，不依赖浏览器或 SSH）

已启动巡检且云台服务运行时，树莓派自动监测以下条件，任一项触发即**立即鸣响并在 1 秒后启动云台扫描**：

| 异常类别 | 联动触发条件 | 说明 |
| --- | --- | --- |
| **气体超限** | `CH4 > 25 %LEL`、`O2 < 19.0 %VOL` 或 `> 23.5 %VOL`、`CO > 24 ppm`、`H2S > 10 ppm` | O₂ 在 19.0% 至不足 19.5% 时显示「低氧预警」，低于 19.0% 才显示「低氧报警」并触发项目联动。模组单独上报的「传感器低报状态」不触发联动 |
| **热像超温** | 整帧最高温严格 `> 45.0 ℃` | 等于 `45.0 ℃` 本身视为正常，不触发 |
| **烟雾输入**（选配） | 已启用的数字量烟雾 GPIO 读到配置的有效报警电平（每 0.1 秒检测一次） | 默认关闭；启用时在 `/etc/default/sensor-logger` 添加 `SENSOR_SMOKE_GPIO=<BCM引脚>` 和 `SENSOR_SMOKE_ACTIVE_LEVEL=<0或1>` 后重启 `sensor-logger.service` |

- **恢复与人工干预**：所有异常恢复后，自动蜂鸣会在扫描启动满 1 秒后自动静音，自动扫描若未完成首轮则走完左右和上下动作后归中，已完成首轮则立即归中。异常持续期间可手动点「静音」或「停转」，同一持续异常不会立刻撤销人工操作；出现新异常来源或恢复后再次异常会重新联动。

---

### 3.3 控制中心其他页面功能（`/ui`）

- **点云建模**：
  - 导航栏点击「点云建模」，自动加载随项目内置的实测点云（150,646 个点）。
  - 点击画面内 **立体 / 全貌 / 端视 / 俯视** 切换预设视角；鼠标左键拖动旋转、`Shift` + 拖动平移、滚轮或 `＋`/`−` 按钮缩放、点击「复位」恢复当前视角。
  - 点击右上角「导入 XYZ」可在浏览器本地加载 `.xyz` / `.txt` 文本点云（每行前三列为空白或逗号分隔的 `X Y Z`，单位米，支持 `#` 注释，单文件上限 16 MB 且不超过 30 万点）；点击「原始点云」或刷新页面可恢复内置数据。
- **AI 中台（V4）**：点击左侧边栏底部「AI 中台」打开 V4 三维数字场景与事件处置视图。
- **运动与导航 / 巡检任务 / 设备运维 / 数据管理**：提供模拟方向键控制（长按移动、松手即停）、SLAM 地图图片导入预览、6 站巡检回执演练、心跳与设备日志展示、浏览器本地截图库及断网补传演练。**注：这些页面仅作控制中心演示与本地记录，不向实体机器人底盘或实体云台下发指令。**

---

### 3.4 巡检原件回传与导入（两种方式）

#### 方式一：U 盘 / 手动拷贝到收件箱（默认方式）

1. 本轮采集停止后，在树莓派端将数据导出到 U 盘（或直接通过 SFTP/SCP 拷贝）：
   ```bash
   # 查看 U 盘挂载点（如 /media/$USER/USB_NAME）
   lsblk -f
   cd ~/raspberry-pi-sensor-logger
   ./scripts/export_to_usb.sh "/media/$USER/USB_NAME"
   udisksctl unmount -b /dev/sda1   # 按 lsblk 实际设备名安全卸载
   ```
2. 清空或移走上位机 `go2-inspection/dataset_inbox/` 中的上一轮内容，将本轮完整的三个目录复制到收件箱：
   ```text
   go2-inspection/dataset_inbox/
   ├── visible/
   │   ├── rgb1/color_YYYYMMDD_HHMMSS_ffffff.jpg
   │   └── rgb2/color_YYYYMMDD_HHMMSS_ffffff.jpg   # 亦兼容直接平铺在 visible/ 下的 color_*.jpg
   ├── thermal/
   │   └── thermal_YYYYMMDD_HHMMSS_ffffff_NNNNNN.png  # 必须携带 thermal_stats_v1 文本元数据
   └── gas/
       └── *.csv                                   # 固定中文七列：时间、编号、CH4(%LEL)、O2(%VOL)、CO(ppm)、H2S(ppm)、状态
   ```
   > 旧版三图加 `metadata.json` 抓拍包、秒级热像文件名及英文多列气体 CSV 均会在预检阶段被拒绝。

#### 方式二：巡检原件自动增量同步（可选，默认关闭）

适合希望边看面板边自动拉取原件（而非预览截图）的场景：

1. 树莓派端确认已部署 `src/sensor_logger/archive.py`，在 `/etc/default/sensor-logger` 中添加 `SENSOR_ARCHIVE=1` 并重启采集服务（沿用 `--live` 的 8765 端口与 SSH 隧道）。
2. 上位机 `go2-inspection/configs/app.json` 顶层增加 `sync` 配置块（`root` 必须为独立、空白、可写目录，**不得与 `dataset_inbox` 或 `runtime_data` 嵌套重叠**）：
   ```json
   {
     "sync": {
       "enabled": true,
       "root": "D:/InspectionArchive",
       "interval": 10,
       "activity": 45,
       "reserve_mb": 512
     }
   }
   ```
3. 重启上位机服务并打开 `/ui?live=1` 或 `/offline`，启动巡检且面板活跃期间系统会自动校验并增量同步原件；待选批次会直接出现在离线工作台中。完整参数与恢复机制见 [上位机自动接收巡检原件](go2-inspection/docs/巡检原件自动同步.md)。

---

### 3.5 离线识别、人工复核与正式报告生成（`/offline`）

打开 [http://127.0.0.1:8000/offline](http://127.0.0.1:8000/offline)，按以下五步完成整轮处理：

1. **配置识别参数（02 · 识别参数）**：
   - **推理模式**：按需切换 `GPU`（NVIDIA GPU 模型识别）或 `NOOP`（仅记录、跳过 YOLO）。
   - **阈值调节**：拖动设置「检测置信度」（默认 `0.25`）和「跨帧目标合并阈值 IoU」（默认 `0.45`）。
   - **识别模块开关**：
     - `编号牌`（默认关，范围 1～5）
     - `LED数字表`（默认开，支持检框并自动读取红/绿七段数码管数值）
     - `指针表`（默认关，定位表盘并支持人工补录三块表读数）
     - `裂缝`（默认开，检测衬砌与混凝土裂缝）
     - `指示灯`（默认开，检出后自动识别红/黄/绿颜色与亮灭状态）
   - 若开启「编号牌」模块，批次会先进入编号识别阶段，确认编号 `5` 后才从下一次抓拍起识别仪表、裂缝与指示灯；关闭编号牌模块则直接进入设备识别阶段。调整后点击「保存参数」。
2. **扫描并执行预检（01 · U 盘离线数据）**：
   - 点击「扫描收件箱」发现待导入批次，点击「导入并预检」。
   - 预检会立即完成文件格式校验、气体通道汇总（展示异常明细）和热像分析（整帧最高温 `> 45.0 ℃` 的热像直接作为热源证据缩略图输出）。
3. **确认并开始视觉检测**：
   - 核对抓拍数量、气体记录、热像数量与诊断提示后，点击「确认并开始检测」，后台队列自动执行检测并生成带框标注图。
   - 若部分抓拍或传感器处理失败，可点击「重试失败项」。
4. **浏览、人工复核与补录读数（04 · 传输监控）**：
   - 支持按抓拍 ID、工位、状态、批次筛选任务；顶部「导出 CSV / 导出 JSON」可按当前筛选条件导出结构化识别记录；支持勾选记录后「删除所选」。
   - 点击任意一条记录的详情，打开右侧复核抽屉：
     - 对比查看原图与标注图；
     - **编号人工确认**：填写 1～5 整数、操作人与原因后点「保存人工编号」（可随时「恢复模型结果」）；
     - **目标人工复核**：支持新增/修改/删除目标框或展开「高级 JSON 编辑」，填写操作人后「保存人工修正」；
     - 修改全局阈值或模型后，可点击「按当前参数重新处理」单条重跑。
   - 如需在报告中补充仪表人工读数，可录入本批次的 **LED 数字表读数**、**指针表 1/2/3 读数**并指定证据图（修改后需重新确认报告）。
5. **确认结果并导出正式报告**：
   - 复核完成后点击批次卡片上的「确认结果并开放报告」，随后可点击下载：
     - **下载 HTML 报告**（`GET /api/v1/offline-batches/{batch_id}/report.html`）：UTF-8 自包含单文件（内联样式 + data URI 证据图），保留现用赛项原序号，自动填入第 **4（热源识别）、7（编号牌）、8（LED数字表）、9（指针表）、15（气体探测）** 项，其余非本仓库项留空。
     - **下载气体日志**（`GET /api/v1/offline-batches/{batch_id}/gas-log.csv`）：树莓派原始中文七列 CSV。

---

### 3.6 数据标注与模型训练（进阶）

如需基于新现场图片重新训练 YOLO 检测模型：

1. 使用 X-AnyLabeling 标注并导出 YOLO 检测标签（TXT），按如下结构放入 `go2-inspection/training_input/`：
   ```text
   go2-inspection/training_input/
   ├── classes.txt            # 可选；自定义类别编号顺序时每行写一个类别名
   ├── train/images/ & labels/
   └── test/                  # 未标注测试原图
   ```
2. 在 `go2-inspection` 目录运行一键训练与测试集可视化预测脚本：
   ```bash
   .venv/bin/python scripts/train_and_predict.py
   ```
3. 结果输出在 `go2-inspection/runtime_data/runs/field/<本次运行>/`（含最佳权重 `train/weights/best.pt` 与测试预测可视化图 `test_predictions/images/`）。

完整标注规范、分步训练、编号牌与数字表模型训练说明见 [数据标注与模型训练](go2-inspection/docs/数据标注与模型训练.md)。

---

## 四、注意事项与数据安全

1. **安全合规声明**：本系统仅用于实验与比赛采集，**不是经过防爆/本安认证的工业瓦斯报警或生命安全联锁装置**。不能根据蜂鸣器是否鸣响或软件提示作为人员进入作业区的安全依据。
2. **电气与机械安全**：
   - 接线与改动传感器前务必先断电；树莓派 GPIO 为 3.3 V 电平，严禁接入 5 V 信号；外接电源必须共地。
   - 启动采集/云台服务或触发归中前，确认云台旋转范围内无障碍物且线缆留有足够余量。
3. **关闭页面 ≠ 停止硬件**：关闭浏览器或断开 SSH 隧道**不会停止**树莓派的采集、存盘、蜂鸣器鸣响或云台扫描；离开现场前请先静音、停转或执行停机操作。
4. **服务自启与巡检状态**：启用 `--live` 时，重启服务总是回到仅预览。选 9 完全停机仍保留下次开机自启设置；如需彻底取消自启，请执行 `sudo systemctl disable --now sensor-logger.service`。
5. **禁止多进程抢占设备与目录**：
   - 后台 `sensor-logger.service` 或 `servo-scanner.service` 运行期间，切勿手动再起一个 `sensor_logger` 或 `PWM.py` 进程。
   - 不要用 `sudo` 直接运行 `go2-inspection/scripts/install_ubuntu.sh` 或 `raspberry-pi-sensor-logger/scripts/install_service.sh`。
   - 启用自动同步时，上位机保持单服务进程，且同步根目录不能与 `dataset_inbox/` 或 `runtime_data/` 重叠。
6. **磁盘容量与原始数据保护**：
   - 树莓派巡检期间默认按 512 MiB 上限清理最旧文件。按默认配置运行 20 分钟约产生 1,200 张 RGB（约 600 MB）、1,200 张热像及 240 行气体记录，每次巡检前请检查磁盘剩余空间（`df -h`）。
   - 上位机不会修改或删除 `dataset_inbox/` 中的原始文件；在离线工作台删除批次仅删除系统数据库记录与内部归档，不会删除收件箱或树莓派原件。
7. **版本兼容与资产交接**：
   - 上位机数据库和 `runtime_data/runtime_settings.json` 均带 `schema_version` 校验，遇到旧版本不兼容文件时程序不会自动覆盖迁移，需先手动归档旧文件再重启初始化。
   - 模型通过 Release 附件交接。现场样本、数据库、日志和虚拟环境不打入发布包。
   - 在 Ubuntu 上提交并推送代码后，在仓库根目录运行 `bash go2-inspection/scripts/package_release.sh v2026.12.21`（换成新版本号，需安装 `zip`）。如需同时保留训练参数、指标和检查点，在命令末尾追加含 `weights/best.pt` 的训练轮次目录。脚本会核对该文件与部署权重是否一致，只打包当前检测权重和指定轮次的训练结果，排除旧版初始权重及数字模板。
   - 打开 [新建 Release](https://github.com/qianjin6136/Coal-Mine-Identification/releases/new)，创建同名标签，Target 选择刚推送的分支并核对提交。填写标题和更新说明，将 `dist/版本号/` 下全部 ZIP 和 `SHA256SUMS.txt` 拖入附件区，上传完成后点击 **Publish release**。
8. **网络安全**：实时控制接口（`POST /api/v1/live/{device}/{state}`）及树莓派 8765 归档接口可操作硬件或读取原件，两端服务请保持监听 `127.0.0.1`，仅通过 SSH 隧道转发，不要直接暴露至局域网或公网。

---

## 五、常见问题与排查指南

### 5.1 实时预览与 SSH 隧道问题

| 现象 | 可能原因 | 排查与解决方法 |
| --- | --- | --- |
| `/ui?live=1` 提示未连接，或 `/api/v1/live` 返回 `503` | SSH 隧道未建立、上位机未带 `GO2_LIVE_PORT` 启动，或树莓派采集服务未运行 | 1. Ubuntu 运行 `./巡检控制.sh` 选 `7` 查看隧道、网页和服务状态；<br>2. 手动方式检查上位机是否设置了 `GO2_LIVE_PORT=8765` 且 `ssh -N -L` 仍在运行；<br>3. 在树莓派执行 `curl -fsS http://127.0.0.1:8765/snapshot` 确认本机预览正常。 |
| SSH 超时或拒绝连接 | 主机名 `pi.local` 无法解析、IP 变化、树莓派未开 SSH，或 Wi-Fi 启用了客户端隔离 | 1. 在树莓派用 `hostname -I` 查实际 IP，上位机设置 `export GO2_PI=<用户>@<IP>`；<br>2. 树莓派执行 `sudo systemctl enable --now ssh`；<br>3. 避免使用带隔离的访客 Wi-Fi，优先同路由器局域网或网线直连。 |
| 隧道建立失败（本机 8765 端口被占用） | 存在残留的手动 SSH 隧道或其他进程占用 8765 | 关闭旧的 `ssh -N -L` 窗口，或将上位机本地转发端口和 `GO2_LIVE_PORT` 同时改为 `18765`（树莓派端仍保持 `8765`）。 |
| 页面显示“已连接”但无画面/无读数 | 预览服务在线，但具体传感器采集失败或数据已过期（RGB > 2s、热像 > 5s、气体 > 15s 未更新会清旧值） | 查看 `journalctl -u sensor-logger.service -n 60 --no-pager` 与 `/api/v1/live`，逐通道排查对应硬件；空值不可当 0 处理。 |
| 提示“仍在返回旧版单相机数据”或画面卡顿 | 树莓派未更新双相机代码，或无线网络带宽不足 | 先停机并同步最新采集端代码；卡顿优先换有线网络，或前台调试时降低分辨率/画质（如 `--camera-width 1280 --camera-height 720 --camera-quality 80`，注意会同步影响本地存档画质）。 |

---

### 5.2 蜂鸣器与云台控制问题

巡检运行时访问 [http://127.0.0.1:8000/api/v1/live](http://127.0.0.1:8000/api/v1/live)，核对返回的 `controls` 字段：

| 现象 / `controls` 返回值 | 原因与排查方法 |
| --- | --- |
| 能看图，但 JSON 中**没有 `controls` 字段** | 树莓派采集端代码版本过旧，未提供控制接口。先停机同步最新采集端源码并重启服务。 |
| `controls: null` | 采集端无法联系 `servo-scanner.service`（或服务仍在使用旧版 `PWM.py --duration 0` 入口）。<br>在树莓派运行：<br>`systemctl show servo-scanner.service -p ActiveState -p ExecStart`<br>`journalctl -u servo-scanner.service -n 30 --no-pager`<br>新版 `ExecStart` 必须包含 `-m sensor_logger.actuators`；若仍是 `PWM.py`，请同步源码后在树莓派重跑 `bash scripts/install_service.sh --gimbal --live`。 |
| `controls.gimbal` 为布尔值，仅 `buzzer: null` | 云台可手动使用，但蜂鸣器 GPIO 17 初始化失败。<br>检查：`.venv/bin/python -c 'from gpiod import LineSettings'`、`ls -l /dev/gpiochip*`、服务用户是否加入 `gpio` 组，以及 GPIO 17 是否被其他进程占用；修复后重启 `servo-scanner.service`。 |
| 扫描时云台**只上下转动、底座不转** | 运行 `journalctl -u servo-scanner.service -n 50 --no-pager` 核对首轮日志，应依次出现底座 GPIO 13（2°→22°→12°）与俯仰 GPIO 12（110°→30°→90°）。若日志齐全但底座不动，断电检查 GPIO 13（物理第 33 针）信号线、舵机供电、共地与机械卡阻。 |

---

### 5.3 树莓派采集与硬件问题

| 现象 | 排查与解决方法 |
| --- | --- |
| 找不到 MLX90640（I2C 地址 `0x33`） | 运行 `i2cdetect -y 1`；若无 `33` 或缺少 `/dev/i2c-1`，确认执行安装脚本后已重启，断电检查 VCC/GND/SDA/SCL 是否接反或松动。 |
| `/dev/serial0` 不存在或权限不足 | 运行 `ls -l /dev/serial0`、`groups`（需含 `dialout`）和 `grep -E 'enable_uart\|i2c_arm' /boot/firmware/config.txt /boot/config.txt 2>/dev/null`。刚装完需重启；确认 4MZ-HH4 与树莓派 TX/RX 交叉连接并共地。 |
| 气体四通道全显示 `read_error` 或超时 | 核对模组串口参数（9600 8N1）及 Modbus 地址（CH4 `0x01`、O2 `0x02`、CO `0x03`、H2S `0x04`）；用 `sudo lsof /dev/serial0` 检查串口是否被其他进程占用。 |
| 一路或两路 RGB 无画面 / 画面编号相反 | 运行 `v4l2-ctl --list-devices` 与 `PYTHONPATH=src .venv/bin/python -m sensor_logger --list-cameras`，检查 `groups` 含 `video`、`sudo lsof /dev/video0` 无占用、USB 供电充足（`dmesg -T \| tail -n 100` 查掉线）。需固定或互换镜头时，在 `/etc/default/sensor-logger` 设置 `SENSOR_RGB1` 和 `SENSOR_RGB2` 的完整 `by-path` 路径并重启服务。 |
| pip 报 `externally-managed-environment` 或编译 OpenCV 极慢 | 勿直接用系统 `pip` 或 `sudo pip install`；使用 `./scripts/setup_raspberry_pi.sh`（ARM 上通过 `apt` 安装 `python3-opencv`）或显式调用 `.venv/bin/python -m pip ...`。 |
| 采集服务反复重启 | 运行 `sudo systemctl status sensor-logger.service --no-pager -l` 与 `journalctl -u sensor-logger.service -n 100 --no-pager`。若移动过目录或换过用户，在新目录重跑 `bash scripts/install_service.sh`（带原选项）。 |
| 磁盘写满 | 运行 `df -h` 与 `du -sh ~/raspberry-pi-sensor-logger/data/*`，停机并导出核验数据后手动清理旧批次。 |

---

### 5.4 上位机部署、识别与报告问题

| 现象 | 排查与解决方法 |
| --- | --- |
| 安装器提示未找到 `nvidia-smi` 或 GPU 不可用 | 完整安装模式必须具备 NVIDIA GPU 和官方驱动；若无 GPU 且仅需离线导入/复核/实时预览，在 Ubuntu 24.04 可改用 `bash scripts/local_workbench.sh install`。 |
| 启动后自动退回 `NOOP` 仅记录模式 | 检查 `go2-inspection/configs/app.json` 指向的权重文件（默认 `runtime_data/models/tunnel_three_classes.pt`）是否存在，以及 CUDA / PyTorch 环境是否正常（运行 `.venv/bin/python scripts/install.py --verify` 或 Windows `.\.venv\Scripts\python.exe scripts/install.py --verify` 检查，异常时重跑安装脚本修复）。 |
| 离线工作台预检报错/拒绝导入 | 核对 `dataset_inbox/` 下是否同时存在 `gas/`、`thermal/`、`visible/`；确认没有混入旧版 `metadata.json`、秒级热像或英文 CSV；热像 PNG 必须包含有效的 `thermal_stats_v1` 元数据。 |
| 下载正式报告返回 `HTTP 409` | 常见原因有三：① `configs/app.json` 中 `report.team_name` 为空；② 离线批次仍在队列/运行中或传感器归档未完成；③ 修改了人工复核或仪表读数后尚未重新点击「确认结果并开放报告」。 |
| 启动报数据库或 `runtime_settings.json` schema 版本不受支持 | 程序检测到旧版本数据文件且不会自动覆盖。先将 `go2-inspection/runtime_data/database/inspection.db` 或 `runtime_settings.json` 备份归档到其他目录，再重启服务重新初始化。 |
| 找不到 Ubuntu 后台运行的网页服务窗口 | 执行 `ss -ltnp 'sport = :8000'` 查出监听 PID，用 `ps -p <PID> -o args=` 核实为 `uvicorn app.api:app` 后，执行 `kill -INT <PID>` 安全停止。 |

---

### 5.5 巡检原件自动同步问题

| 现象 | 排查与解决方法 |
| --- | --- |
| 访问 `/api/v1/sync/status` 显示 `enabled: false` 或不拉取文件 | 检查 `configs/app.json` 中 `sync.enabled` 是否为 `true`、`sync.root` 是否与 `dataset_inbox` / `runtime_data` 重叠（查看启动日志）；确认浏览器已打开 `/ui?live=1` 或 `/offline` 以激活面板活跃期（查询 `/api/v1/sync/status` 本身不触发传输）。 |
| 实时预览正常，但归档清单报 `404` | 树莓派未启用归档接口或未部署 `archive.py`。确认已更新采集端并在 `/etc/default/sensor-logger` 设置 `SENSOR_ARCHIVE=1` 后重启采集服务。 |
| 同步报冲突、校验失败或空间不足 | 系统拒绝覆盖同名不同内容的图片和历史前缀被改写的 CSV，请先备份两端数据再核对来源；空间低于 `reserve_mb` 时需手动释放上位机磁盘空间。 |

---

### 5.6 常用排查命令速查

**树莓派端**：

```bash
# 1. 检查采集与云台服务状态、启动入口及最近日志
systemctl is-active sensor-logger.service servo-scanner.service
systemctl show servo-scanner.service -p ActiveState -p ExecStart
journalctl -u sensor-logger.service -u servo-scanner.service -n 50 --no-pager

# 2. 检查树莓派本机实时预览快照
curl -fsS http://127.0.0.1:8765/snapshot

# 3. 检查双路相机映射、I2C 与磁盘空间
cd ~/raspberry-pi-sensor-logger && PYTHONPATH=src .venv/bin/python -m sensor_logger --list-cameras
i2cdetect -y 1
df -h
```

**上位机端**：

```bash
# 1. 检查健康状态、实时接口与自动同步状态
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/v1/live
curl -fsS http://127.0.0.1:8000/api/v1/sync/status

# 2. Ubuntu 一键检查两端联调状态（或运行 ./巡检控制.sh 选 7）
bash go2-inspection/scripts/inspection.sh status

# 3. 检查依赖、模型与配置就绪情况
cd go2-inspection && .venv/bin/python scripts/check_readiness.py
```

---

## 六、延伸文档

- [上位机部署与使用（go2-inspection）](go2-inspection/docs/部署与使用.md)
- [树莓派与上位机实时联调指南](go2-inspection/docs/树莓派实时传输.md)
- [上位机自动接收巡检原件（增量同步）](go2-inspection/docs/巡检原件自动同步.md)
- [树莓派传感器采集端部署与使用手册](raspberry-pi-sensor-logger/README.md)
- [数据标注与模型训练指南](go2-inspection/docs/数据标注与模型训练.md)
