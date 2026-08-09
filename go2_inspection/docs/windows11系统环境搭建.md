# Windows 11 系统环境搭建（RTX 2050 4 GB）

本文用于在一台**没有安装 Python、没有创建虚拟环境、没有安装项目依赖**的 Windows 11 电脑上，从零搭建 GO2 上位机视觉识别项目。本文只保留 GPU 方案：训练和 YOLO 识别均使用 NVIDIA GPU，CUDA 不可用时视为环境未搭建完成。

本文已按 2026-08-09 对当前电脑和 U 盘的实际检查结果编写：

| 项目 | 当前情况 | 结论 |
| --- | --- | --- |
| 操作系统 | Windows 11 64 位 | 支持 |
| 显卡 | NVIDIA GeForce RTX 2050 Laptop GPU | 支持 CUDA，显存 4096 MiB |
| NVIDIA 驱动 | 517.00 | 可使用 CUDA 11.x 的兼容机制；建议后续升级驱动 |
| `nvidia-smi` 显示 CUDA | 11.7 | 不代表已安装 CUDA Toolkit，只表示驱动最高兼容能力 |
| Python | 当前未安装或未加入 PATH | 必须安装 Python 3.12 64 位 |
| Git | 已安装 Git 2.45.1 | 可以克隆项目 |
| U 盘 | `D:\coal` | 可复用模型、样本和运行数据，不能复用 Ubuntu 虚拟环境 |

> 旧文档中的 RTX 5060 Ti 8 GB、PyTorch 2.12.1、CUDA 13.0 配置不适用于本机。不要在本机执行 `requirements-gpu-windows.txt`，否则 517.00 驱动无法运行 CUDA 13.0 版本的 PyTorch。

## 1. 先理解哪些内容能复用

U 盘中的 `D:\coal\go2_inspection` 是 Ubuntu 上使用过的目录，其中存在 Linux 版本的 `.venv` 和 `.python`。Linux 和 Windows 的 Python 可执行文件、动态库及虚拟环境目录结构不同，因此：

- 可以复用：`models/`、`runtime_data/models/`、`sample/`、`dataset_inbox/`，以及确实需要保留的历史结果；
- 不能复用：`.venv/`、`.python/`、`__pycache__/`；
- 不建议直接覆盖：`app/`、`configs/`、`scripts/`、`tests/`，应以当前 Git 仓库中的 Windows 源码为准；
- 当前检查发现 U 盘的 `D:\coal\go2_inspection` **没有 `app/`、`pyproject.toml` 和 requirements 文件**，所以它不能单独作为完整的 Windows 构建源。

正确做法是：先取得完整源码，再把 U 盘中的模型、样本和数据复制进去，最后在 Windows 上重新创建 `.venv`。

## 2. 下载并安装基础软件

### 2.1 Python 3.12 64 位

项目在 `pyproject.toml` 中限定 Python `>=3.12,<3.13`，因此不要安装 3.11 或 3.13 作为本项目解释器。

1. 打开 [Python 3.12.10 官方下载页](https://www.python.org/downloads/release/python-31210/)；
2. 下载 **Windows installer (64-bit)**；
3. 安装界面勾选 **Add python.exe to PATH**；
4. 保留 **Python Launcher** 和 `pip`；
5. 安装完成后关闭并重新打开 PowerShell。

验证：

```powershell
py -3.12 --version
py -3.12 -m pip --version
```

应显示 `Python 3.12.x`。如果 `py` 不存在但 `python --version` 显示 3.12，可把后续命令中的 `py -3.12` 换成 `python`。

### 2.2 Git（仅在需要重新下载源码时安装）

从 [Git for Windows](https://git-scm.com/download/win) 下载并使用默认选项安装。验证：

```powershell
git --version
```

当前电脑已经存在 Git，可以跳过本节。

### 2.3 NVIDIA 驱动

当前驱动 517.00 属于 CUDA 11.x 驱动范围。NVIDIA 的 CUDA 11.x 次版本兼容要求 Windows 驱动不低于 452.39，因此本文选择 PyTorch CUDA 11.8 wheel，而不是旧文档中的 CUDA 13.0 wheel。

建议从 [NVIDIA 驱动下载页](https://www.nvidia.com/Download/index.aspx) 选择：

- Product Type：GeForce；
- Product Series：GeForce RTX 20 Series (Notebooks)；
- Product：GeForce RTX 2050；
- Operating System：Windows 11 64-bit。

更新驱动后重启电脑并检查：

```powershell
nvidia-smi
```

只通过 pip 安装 PyTorch/Ultralytics 时，**不需要单独安装完整 CUDA Toolkit 或 cuDNN**；PyTorch wheel 自带运行时组件。

## 3. 获取完整项目源码

以下两种方式选择一种。

### 方式 A：直接使用当前电脑已有源码

如果以下目录存在，并且内部有 `go2_inspection\app`、`pyproject.toml` 和 requirements 文件，则无需再次下载：

```powershell
cd "C:\Users\qianjin\PycharmProjects\Coal-Mine-Identification-main\go2_inspection"
Get-ChildItem app, pyproject.toml, requirements*.txt
```

### 方式 B：从 GitHub 全新下载

```powershell
cd "$env:USERPROFILE\Documents"
git clone https://github.com/qianjin6136/Coal-Mine-Identification.git
cd ".\Coal-Mine-Identification\go2_inspection"
```

如果不使用 Git，也可在项目的 [GitHub 页面](https://github.com/qianjin6136/Coal-Mine-Identification) 选择 **Code → Download ZIP**，解压后进入 `go2_inspection`。

进入目录后检查完整性：

```powershell
$required = @(
  "app\api.py",
  "configs\app.json",
  "scripts\start_server.ps1",
  "requirements.txt",
  "pyproject.toml"
)
$required | ForEach-Object { "$_ : $(Test-Path -LiteralPath $_)" }
```

所有项目都应显示 `True`。

## 4. 从 U 盘恢复可复用内容

先进入刚取得的 Windows 项目目录，再执行：

```powershell
cd "C:\Users\qianjin\PycharmProjects\Coal-Mine-Identification-main\go2_inspection"

robocopy "D:\coal\go2_inspection\models" ".\models" /E
robocopy "D:\coal\go2_inspection\runtime_data\models" ".\runtime_data\models" /E
robocopy "D:\coal\go2_inspection\sample" ".\sample" /E
robocopy "D:\coal\go2_inspection\dataset_inbox" ".\dataset_inbox" /E
```

`robocopy` 返回码 0～7 通常都表示复制完成或存在可接受的差异；大于等于 8 才表示复制失败。

当前 U 盘的 `runtime_data/models/` 实际只有 `digital_meter_templates_v3.npz` 和
`field_detect_v1_best.pt`，它们的文件名与当前配置引用不完全一致。复制后不要为了“对上名字”而直接重命名模型；当前仓库已经带有编号牌/数字表基线模型，U 盘模型只有在确认版本和同步修改配置后再启用。

如果需要保留 Ubuntu 上的训练输出，可另外复制：

```powershell
robocopy "D:\coal\go2_inspection\runtime_data\runs" ".\runtime_data\runs" /E
```

不要执行下面这种整体复制：

```powershell
# 错误示例：会把 Linux 虚拟环境和旧文件一起带入 Windows
Copy-Item "D:\coal\go2_inspection\*" "." -Recurse -Force
```

## 5. 创建全新的 Windows 虚拟环境

在 `go2_inspection` 目录执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\python.exe --version
```

本文后续都直接调用 `.venv\Scripts\python.exe`，因此不需要修改 PowerShell 执行策略，也不强制激活环境。

## 6. 下载并安装 RTX 2050 GPU 环境

本机使用官方提供的 PyTorch 2.7.1 + CUDA 11.8 wheel。先安装 PyTorch，再安装项目完整视觉依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install `
  torch==2.7.1 torchvision==0.22.1 `
  --index-url https://download.pytorch.org/whl/cu118

.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

项目不使用音频功能，因此无需安装 `torchaudio`。PyTorch 官方对应版本命令见 [Previous PyTorch Versions](https://pytorch.org/get-started/previous-versions/)。

安装后检查：

```powershell
.\.venv\Scripts\python.exe -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'; print('torch=', torch.__version__); print('cuda runtime=', torch.version.cuda); print('gpu=', torch.cuda.get_device_name(0))"
```

期望看到：

```text
torch= 2.7.1+cu118
cuda runtime= 11.8
gpu= NVIDIA GeForce RTX 2050
```

如果命令报 `CUDA unavailable`，不要继续训练或识别，依次排查：

1. 重新运行 `nvidia-smi`，确认显卡和驱动正常；
2. 确认命令使用的是项目 `.venv\Scripts\python.exe`；
3. 执行 `pip show torch`，确认版本尾部是 `+cu118`，不是 CPU 版；
4. 升级 NVIDIA 笔记本驱动并重启；
5. 重新安装本节指定的 PyTorch CUDA wheel，直至断言通过。

### 安装测试依赖

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## 7. 无网络目标机的离线下载方案

如果最终运行电脑不能联网，可在另一台同为 Windows 64 位、装有 Python 3.12 的联网电脑上，在项目目录准备 wheel 包：

```powershell
New-Item -ItemType Directory -Force .\offline_wheels

py -3.12 -m pip download `
  torch==2.7.1 torchvision==0.22.1 `
  --index-url https://download.pytorch.org/whl/cu118 `
  --dest .\offline_wheels

py -3.12 -m pip download `
  -r requirements.txt `
  --dest .\offline_wheels
```

把整个项目和 `offline_wheels` 复制到目标电脑。在目标电脑创建新的 `.venv` 后执行：

```powershell
.\.venv\Scripts\python.exe -m pip install `
  --no-index --find-links .\offline_wheels `
  torch==2.7.1 torchvision==0.22.1

.\.venv\Scripts\python.exe -m pip install `
  --no-index --find-links .\offline_wheels `
  -r requirements.txt
```

离线包必须由 Windows 64 位、Python 3.12 环境下载；不要使用 Ubuntu `.whl` 或直接复制 Ubuntu 的 `site-packages`。

## 8. 构建检查、测试和启动

先进行导入和语法检查：

```powershell
.\.venv\Scripts\python.exe -m compileall -q app scripts
.\.venv\Scripts\python.exe -c "import cv2, fastapi, numpy, PIL, uvicorn; print('runtime imports: OK')"
```

安装了开发依赖后运行测试：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 8.1 准备 GPU 识别权重

当前仓库已有编号牌 YOLO v2 的训练结果。首次部署可复制为配置所需的正式权重名：

```powershell
Copy-Item `
  ".\runtime_data\runs\detect\station_marker_v2_yolo26n\weights\best.pt" `
  ".\models\station_marker_best.pt" `
  -Force
```

检查权重：

```powershell
Get-Item ".\models\station_marker_best.pt"
```

如果准备使用自己重新训练的模型，应把上面源路径替换为本次训练输出的 `weights\best.pt`。不要把 U 盘中的 `field_detect_v1_best.pt` 直接改名冒充编号牌模型；两者的训练任务和类别可能不同。

### 8.2 强制默认使用 GPU 识别

将 `configs/app.json` 的 `detector` 修改为：

```json
{
  "detector": {
    "backend": "ultralytics",
    "weights": "models/station_marker_best.pt",
    "confidence": 0.35
  }
}
```

程序的 GPU 后端固定使用 CUDA 设备 `0`，并启用了 `require_cuda=True`；CUDA 不可用时不会静默退回 CPU。

随后启动服务：

```powershell
.\scripts\start_server.ps1
```

另开一个 PowerShell 窗口检查：

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/health
$health | ConvertTo-Json -Depth 8

$runtime = Invoke-RestMethod http://127.0.0.1:8000/api/v1/runtime-settings
$runtime.inference.gpu | ConvertTo-Json -Depth 5
```

必须确认 `/health` 中的 `inference_mode` 是 `gpu`、`detector` 是 `ultralytics`，并确认运行时设置接口中的 `available` 为 `true`、`device_name` 为 `NVIDIA GeForce RTX 2050`。如果仍显示 `noop`，说明配置未保存、运行时设置覆盖了默认值，或服务没有重启；此时不能算 GPU 识别部署完成。

页面入口：

- 工作台：<http://127.0.0.1:8000/ui>
- API 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/health>

编号牌和数字表的辅助模板模型应位于：

```text
runtime_data/models/station_number_templates_v2.npz
runtime_data/models/digital_meter_templates.npz
```

## 9. RTX 2050 4 GB 的训练参数

RTX 2050 只有 4 GB 显存，不能沿用 RTX 5060 Ti 8 GB 的训练批量。第一次训练建议从 `batch=2` 开始：

```powershell
.\.venv\Scripts\python.exe .\scripts\train_detector.py `
  .\runtime_data\datasets\station_marker_v2\dataset.yaml `
  --weights .\models\base\yolo26n.pt `
  --epochs 50 `
  --imgsz 640 `
  --batch 2 `
  --device 0 `
  --project .\runtime_data\runs\detect `
  --name station_marker_rtx2050
```

如果出现 `CUDA out of memory`：

1. 把 `--batch 2` 改为 `--batch 1`；
2. 关闭浏览器、视频软件和其他占用独立显卡的程序；
3. 仍不足时把 `--imgsz 640` 改为 `--imgsz 512`；
4. 使用 `nvidia-smi` 查看是否有其他进程占用显存；
5. 保持使用 nano 级基础模型，不要直接换成大型权重。

训练期间不要同时启动使用 GPU 的推理服务。

## 10. 最终验收清单

- [ ] `py -3.12 --version` 显示 Python 3.12.x；
- [ ] 项目 `.venv\Scripts\python.exe` 存在；
- [ ] 没有复制 U 盘中的 `.venv` 和 `.python`；
- [ ] `runtime_data/models/` 中存在编号牌和数字表模型；
- [ ] CUDA 强制检查通过，`torch.cuda.is_available()` 为 `True`；
- [ ] `models/station_marker_best.pt` 存在；
- [ ] `configs/app.json` 的检测后端为 `ultralytics`；
- [ ] `/health` 显示 GPU 推理模式和 RTX 2050；
- [ ] 单元测试通过；
- [ ] `/health` 返回 `status: ok`；
- [ ] 浏览器能打开 `/ui`；
- [ ] RTX 2050 训练从 `batch=2` 或更小批量开始。

## 11. 依据与版本说明

- Python 3.12.10 是 Python 3.12 最后一个提供传统 Windows 安装器的完整维护版本：[Python 3.12.10](https://www.python.org/downloads/release/python-31210/)；
- PyTorch 官方提供 Windows/Linux 的 2.7.1 + CUDA 11.8 wheel：[PyTorch Previous Versions](https://pytorch.org/get-started/previous-versions/)；
- NVIDIA 说明 CUDA 11.x 在 Windows 上的次版本兼容最低驱动为 452.39：[CUDA Minor Version Compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html)；
- Ampere 8.6 架构从 CUDA 11.0 起受支持：[CUDA Toolkit, Driver, and Architecture Matrix](https://docs.nvidia.com/datacenter/tesla/drivers/latest/cuda-toolkit-driver-and-architecture-matrix.html)。

本文针对当前检测到的 RTX 2050 4 GB 和驱动 517.00 编写。显卡或驱动再次更换后，应重新选择 PyTorch wheel，不能机械沿用本文或旧文档中的 CUDA 版本。
