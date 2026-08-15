# Windows 11：从 GitHub 源码到项目可用

本文适用于 Windows 11、Python 3.12 和受支持的 NVIDIA CUDA GPU。目标是从 GitHub
获取完整源码，自动选择与显卡、计算能力和驱动兼容的 CUDA wheel，完成验证并启动工作台。

## 1. 当前报错的原因和直接修复

仓库根目录和上位机源码目录不是同一个目录：

```text
Coal-Mine-Identification-main\
└── go2-inspection\
    ├── .venv\
    ├── app\
    ├── scripts\
    └── requirements.txt
```

如果 PowerShell 提示无法识别 `.\.venv\Scripts\python.exe`，先检查当前位置：

```powershell
Get-Location
Test-Path .\.venv\Scripts\python.exe
Test-Path .\go2-inspection\.venv\Scripts\python.exe
```

在本项目当前保存位置，直接执行：

```powershell
Set-Location "C:\Users\qianjin\PycharmProjects\Coal-Mine-Identification-main\go2-inspection"
py -3.12 scripts\install.py
```

## 2. 安装基础软件

### 2.1 Python 3.12 64 位

项目在 `pyproject.toml` 中要求 Python `>=3.12,<3.13`。安装 Python 3.12 64 位时，建议同时勾选 **Add python.exe to PATH** 和 Python Launcher。

安装后关闭并重新打开 PowerShell，再验证：

```powershell
py -3.12 --version
```

应显示 `Python 3.12.x`。如果 `py` 命令不存在，但 `python --version` 确实显示 3.12，可在后续创建虚拟环境时使用 `python -m venv .venv`。

### 2.2 Git

```powershell
git --version
```

如果命令不存在，先安装 Git for Windows，安装完成后重新打开 PowerShell。

### 2.3 NVIDIA 驱动

```powershell
nvidia-smi
```

命令必须能识别 GPU 0，并显示驱动版本。安装器会结合计算能力和驱动自动选择
CUDA 11.8、12.6 或 13.0 wheel；通过 pip 安装时不需要另外安装完整 CUDA Toolkit
或 cuDNN。找不到 `nvidia-smi` 时不会创建 CPU 环境。

## 3. 从 GitHub 获取源码

选择一个用于保存项目的目录，然后克隆仓库：

```powershell
Set-Location "$env:USERPROFILE\PycharmProjects"
git clone https://github.com/qianjin6136/Coal-Mine-Identification.git
Set-Location ".\Coal-Mine-Identification\go2-inspection"
```

如果仓库已经存在，只需进入实际源码目录。例如当前电脑是：

```powershell
Set-Location "C:\Users\qianjin\PycharmProjects\Coal-Mine-Identification-main\go2-inspection"
```

目录名是 `go2-inspection`（连字符），不是 `go2_inspection`（下划线）。进入后检查源码完整性：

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

全部应显示 `True`。只要有一项是 `False`，就不要继续安装；先确认是否进入了 `go2-inspection`。

## 4. 自动创建 GPU 虚拟环境并安装

新克隆的源码不会包含 `.venv`。在 `go2-inspection` 目录执行统一安装器：

```powershell
py -3.12 scripts\install.py
```

安装器先检测 GPU 0，再创建 `.venv`，从 PyTorch 官方 CUDA 索引安装选定的
`torch/torchvision`，随后安装完整项目依赖并执行真实 GPU 张量运算。不会安装 CPU
版 PyTorch。只查看检测结果可执行：

```powershell
py -3.12 scripts\install.py --detect-only
```

需要测试依赖时使用 `--dev`。现有 `.venv` 无法运行、不是 Python 3.12 或来自其他
机器时使用 `--recreate-venv`；安装器会先把旧目录改名备份，不会删除。

## 5. 自动选档规则

- 兼容旧驱动的 NVIDIA GPU 使用 PyTorch 2.7.1 / CUDA 11.8。
- CUDA 12 驱动使用 PyTorch 2.12.1 / CUDA 12.6。
- 驱动 580+ 且计算能力不低于 7.5 时使用 PyTorch 2.12.1 / CUDA 13.0。
- 较老计算能力显卡即使驱动很新也保留 CUDA 12.6；Blackwell 等新架构驱动不足时
  明确要求升级，不会错误降档。

## 6. 验证安装

统一安装器已经验证 Python 导入、CUDA 版本、GPU 0 名称和一次张量运算。需要复查时：

```powershell
.\.venv\Scripts\python.exe scripts\install.py --verify
```

## 7. 启动并验收

确认 `models/station_marker_best.pt` 存在：

```powershell
Test-Path .\models\station_marker_best.pt
```

启动服务：

```powershell
.\scripts\start_server.ps1
```

启动脚本会先只读验证 GPU 环境，不会同步 CPU 依赖。看到 Uvicorn 启动信息后不要关闭该窗口，另开一个 PowerShell 验证：

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/health
$health | ConvertTo-Json -Depth 8
```

页面入口：

- 工作台：<http://127.0.0.1:8000/ui>
- 健康检查：<http://127.0.0.1:8000/health>
- API 文档：<http://127.0.0.1:8000/docs>

默认检测模式是 `noop`，用于先保证服务和工作台可启动。CUDA 检查通过且模型文件存在后，可在工作台的运行设置中切换到 GPU 模式；健康检查中的 `inference_mode` 随后应显示 `gpu`。

## 8. 常见问题与注意事项

### 找不到 `.venv\Scripts\python.exe`

最常见原因是 PowerShell 仍停在仓库根目录。执行：

```powershell
Set-Location .\go2-inspection
Test-Path .\.venv\Scripts\python.exe
```

新克隆的仓库没有 `.venv` 时，按第 4 节运行统一安装器。

### `py -3.12` 不存在

重新安装 Python 3.12 并选择 Python Launcher；或者先确认 `python --version` 是 3.12，再用：

```powershell
python scripts\install.py
```

### `CUDA unavailable`

依次检查：

```powershell
nvidia-smi
.\.venv\Scripts\python.exe -m pip show torch
.\.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
```

应确认 NVIDIA 驱动能识别显卡。若误装了 CPU 版或其他 CUDA 版，执行
`py -3.12 scripts\install.py --recreate-venv` 让安装器重新选档并验证。

### PowerShell 禁止运行 `Activate.ps1`

本文所有 Python 命令均直接调用 `.\.venv\Scripts\python.exe`，不需要运行 `Activate.ps1`，也无需为本项目修改系统执行策略。

### 路径包含空格

对 `Set-Location` 使用双引号包住完整路径。进入项目目录后尽量使用本文中的相对路径命令。

## 9. 最终检查清单

- [ ] 当前目录是 `go2-inspection`；
- [ ] Python 版本是 3.12.x；
- [ ] `.venv\Scripts\python.exe` 存在且可执行；
- [ ] `scripts\install.py --verify` 通过；
- [ ] PyTorch CUDA 版本与安装器选档一致；
- [ ] `torch.cuda.is_available()` 为 `True`；
- [ ] `models\station_marker_best.pt` 存在；
- [ ] `/health` 可以访问；
- [ ] 浏览器可以打开 `/ui`；
- [ ] 需要正式识别时，工作台已切换到 GPU 模式。
