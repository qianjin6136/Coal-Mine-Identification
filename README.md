# Coal Mine Identification

本项目用于煤矿巡检比赛的离线数据采集、视觉识别、人工复核和正式报告生成。树莓派在巡检过程中独立保存气体、热像和可见光；比赛结束后把完整数据复制到上位机，由上位机统一导入处理。

- 树莓派只运行 `raspberry-pi-sensor-logger`。
- 上位机只运行 `go2-inspection`，支持 64 位 Windows 11 和 Ubuntu 22.04、24.04。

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
    ├── configs/                  # 当前 v2 数据与运行配置
    ├── dataset_inbox/            # 每轮巡检数据收件区
    ├── docs/
    │   ├── 部署与使用.md
    │   └── 数据标注与模型训练.md
    ├── scripts/                  # 安装、训练、评估、标注与健康检查
    └── runtime_data/             # 本机数据库、归档、模型、日志和证据
```

## 树莓派采集端

推荐 Raspberry Pi OS Bookworm 64 位；树莓派 Ubuntu 按采集端安装脚本支持范围执行。硬件包括 4MZ-HH4 四合一气体模组、MLX90640 和 UVC USB 摄像头。

```bash
cd raspberry-pi-sensor-logger
./scripts/setup_raspberry_pi.sh
./scripts/install_service.sh
```

默认气体每 5 秒采样一次，热像与可见光每 1 秒使用同一个微秒时间戳采集。输出格式：

```text
data/
├── gas/*.csv
├── thermal/thermal_YYYYMMDD_HHMMSS_ffffff_NNNNNN.png
└── visible/color_YYYYMMDD_HHMMSS_ffffff.jpg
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

浏览器打开 `http://127.0.0.1:8000/ui` 。完整说明见 [上位机部署与使用](go2-inspection/docs/%E9%83%A8%E7%BD%B2%E4%B8%8E%E4%BD%BF%E7%94%A8.md)。

## 离线导入与报告

把树莓派一轮巡检的三个目录复制到：

```text
go2-inspection/dataset_inbox/
├── gas/
├── thermal/
└── visible/
```

上位机只接受当前格式：

- 可见光：`color_YYYYMMDD_HHMMSS_ffffff.jpg`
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
