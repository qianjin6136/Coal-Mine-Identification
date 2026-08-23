# Coal Mine Identification

本项目用于煤矿巡检比赛的离线数据采集、视觉识别、人工复核和正式报告生成。树莓派在巡检过程中独立保存气体、热像和可见光；比赛结束后把完整数据复制到上位机，由上位机统一导入处理。

- 树莓派只运行 `raspberry-pi-sensor-logger`。
- 上位机只运行 `go2-inspection`，支持 64 位 Windows 11 和 Ubuntu 22.04。
- 官方赛项原文见 [2026煤矿机器人创新大赛_赛道执行方案.docx](2026%E7%85%A4%E7%9F%BF%E6%9C%BA%E5%99%A8%E4%BA%BA%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B_%E8%B5%9B%E9%81%93%E6%89%A7%E8%A1%8C%E6%96%B9%E6%A1%88.docx)。

## 当前技术路线

1. 托辊卡死：读取热像 `thermal_stats_v1` 的整幅图最高温；最高温严格大于 45.0℃ 才记为异常，45.0℃本身正常。
2. 沿线标牌：编号合法范围统一为 1～20。先检测编号牌，再识别其中数字。
3. 煤堆与皮带布条：当前按已确认编号是否命中配置列表判定，是现场规则捷径，不是图像内容识别。
4. 变电硐室：识别 LED 数字仪表位置/读数和红绿指示灯。
5. 水泵硐室：当前可定位指针表，具体读数仍需下一届重点研发。
6. 气体探测：保存 CH4、O2、CO、H2S 中文七列日志，并在报告数据中汇总。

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

上位机需要 NVIDIA GPU。安装器读取 GPU 0 的驱动和计算能力，自动选择 cu118、cu126 或 cu130，不回退到 CPU。

Windows 11：

```powershell
cd go2-inspection
py -3.12 scripts/install.py
.\scripts\start_server.ps1
```

Ubuntu 22.04：

```bash
cd go2-inspection
bash scripts/install_ubuntu.sh
bash scripts/start_server.sh
```

浏览器打开 `http://127.0.0.1:8000/ui`。完整说明见 [上位机部署与使用](go2-inspection/docs/%E9%83%A8%E7%BD%B2%E4%B8%8E%E4%BD%BF%E7%94%A8.md)。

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
- 热像与可见光：完整微秒时间戳必须完全相同才关联

工作台流程为预检、确认识别、结果复核/人工修正、重跑、确认报告。视觉批次先进入编号阶段；高置信度识别到编号 1 可提前进入硐室阶段，否则达到 60 秒时切换，原因记录为 `station_timeout_60s`。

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

HTML 为 UTF-8、自包含内联样式，证据图使用 data URI，固定列出官方 1～18 项；仓库结果填入第 4～9、14、15 项，其余留空。队名为空时报告接口返回 409。

当前数据库和运行设置都有 schema 版本。遇到本届旧文件时，应先归档，再让程序初始化新文件；程序不会自动删除、改写或迁移旧数据。

## 数据安全

`dataset_inbox/` 中原始文件不会被修改或删除。运行归档、数据库、模型和证据保存在 `runtime_data/`，现场样本通常位于 `go2-inspection/sample/` 或外部数据盘。

本项目用于比赛与实验，不是经过认证的生命安全或工业联锁系统。在爆炸性环境使用传感器和计算设备时，必须遵守现场规范并使用合格的本安设备与防护措施。

## 下一届维护与赛项对照

| 序号 | 官方项目 | 仓库状态 | 交接说明 |
|---:|---|---|---|
| 1 | 全巷道自主巡检行进 | 未实现 | 由运动控制项目负责 |
| 2 | 泥泞区通过 | 未实现 | 由底盘与运动控制负责 |
| 3 | 浅水区通过 | 未实现 | 由底盘防护与运动控制负责 |
| 4 | 托辊卡死检测（3处） | 已实现 | 热像最高温严格 >45.0℃，按相同微秒编号帧定位 |
| 5 | 皮带机异物检测 | 部分实现 | 当前布条按编号列表判定，需补真实视觉识别 |
| 6 | 堆煤检测 | 部分实现 | 当前煤堆按编号列表判定，需补真实视觉识别与清理 |
| 7 | 沿线标牌点位识别 | 部分实现 | 流程已具备，现有样本未完整覆盖 17～20 |
| 8 | 变电硐室仪LED识别 | 部分实现 | 红绿灯已具备；数字表需继续扩充模型与实测 |
| 9 | 水泵硐室仪表读数识别 | 部分实现 | 可定位表盘，可靠读数尚未完成 |
| 10 | 夜视与红外感知 | 未实现 | 热像采集不等同于夜视行走和位姿回传 |
| 11 | 自动返航与报告生成 | 部分实现 | HTML 报告已实现，自动返航在运动控制项目 |
| 12 | 斜坡通过 | 未实现 | 由底盘与运动控制负责 |
| 13 | 托辊破损检测【备选】 | 未实现 | 需独立样本、类别和定位评估 |
| 14 | 设备表面温度检测【备选】 | 已实现 | 使用热像元数据汇总设备表面温度 |
| 15 | 气体探测【备选】 | 已实现 | 中文七列采集、结构化汇总和独立气体日志 |
| 16 | 粉尘/喷淋环境持续工作【备选】 | 未实现 | 属于整机防护与稳定性验证 |
| 17 | 支持人员跟随【备选】 | 未实现 | 由运动控制/跟随项目负责 |
| 18 | 支持车辆跟随【备选】 | 未实现 | 由运动控制/跟随项目负责 |

煤堆与布条的配置入口和报告结果必须继续保留，但文档和界面都应明确标注为“编号列表现场规则”，不能宣传为视觉识别。

外部资产位置：

- 模型权重：`go2-inspection/runtime_data/models/`
- 现场样本：`go2-inspection/sample/` 或交接外部数据盘
- 每轮导入原始数据：`go2-inspection/dataset_inbox/`
- 导入归档、数据库、证据与日志：`go2-inspection/runtime_data/`
- 数据配置和训练方法：[数据标注与模型训练](go2-inspection/docs/%E6%95%B0%E6%8D%AE%E6%A0%87%E6%B3%A8%E4%B8%8E%E6%A8%A1%E5%9E%8B%E8%AE%AD%E7%BB%83.md)

下一届优先顺序建议：先补齐编号 17～20 和复杂光照样本；再把煤堆/布条编号规则替换为真实视觉识别；随后提升变电硐室数字表和水泵指针表读数；最后补托辊破损及运动控制项目的接口联调。

模型权重、现场样本、运行数据和本地验收资产均不随 Git 上传。交接时必须另行复制这些外部资产，并记录权重、配置、类别表和数据版本。
