# Windows 11：从 GitHub 源码到项目可用

本文适用于 Windows 11、Python 3.12 和 NVIDIA RTX 2050。目标是从 GitHub 获取完整源码，在本机创建独立虚拟环境，安装项目与 CUDA 依赖，完成验证并启动工作台。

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

.\.venv\Scripts\python.exe -m compileall -q app scripts
.\.venv\Scripts\python.exe -c "import cv2, fastapi, numpy, PIL, uvicorn; print('runtime imports: OK')"
.\.venv\Scripts\python.exe -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'; print('torch=', torch.__version__); print('cuda runtime=', torch.version.cuda); print('gpu=', torch.cuda.get_device_name(0))"
```

注意版本属性必须写成 `torch.__version__`，前后各有两个下划线。不要写成富文本中的 `torch.**version**`。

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

命令必须能识别 RTX 2050。本文使用 PyTorch 2.7.1 的 CUDA 11.8 wheel；通过 pip 安装时不需要另外安装完整 CUDA Toolkit 或 cuDNN。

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

## 4. 创建 Windows 虚拟环境

新克隆的源码不会包含 `.venv`。在 `go2-inspection` 目录执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
```

后续命令直接调用 `.venv\Scripts\python.exe`，不要求激活虚拟环境，也不受 PowerShell 脚本执行策略影响。

如果 `.venv` 已存在但无法运行，或其中不是 Python 3.12，不要在原目录上混装。先保留备份再重建：

```powershell
$backup = ".venv.backup.$(Get-Date -Format 'yyyyMMdd-HHmmss')"
Rename-Item -LiteralPath .venv -NewName $backup
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
```

虚拟环境与操作系统、Python 安装路径绑定，不应从另一台电脑或另一个项目复制 `.venv`。

## 5. 安装项目和 RTX 2050 GPU 依赖

先安装 CUDA 11.8 版 PyTorch，再安装完整视觉依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install `
  torch==2.7.1 torchvision==0.22.1 `
  --index-url https://download.pytorch.org/whl/cu118

.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
```

`requirements-gpu-windows.txt` 当前面向另一套 CUDA 版本。本机 RTX 2050 和现有驱动应使用上面的 cu118 命令，不要再执行该文件，以免覆盖已安装的 PyTorch。

开发和测试依赖不是启动项目所必需；需要运行项目测试时再安装：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements-dev.txt
```

## 6. 验证安装

先确认当前目录和解释器：

```powershell
Get-Location
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip --version
```

再执行语法、运行依赖和 CUDA 检查：

```powershell
.\.venv\Scripts\python.exe -m compileall -q app scripts
.\.venv\Scripts\python.exe -c "import cv2, fastapi, numpy, PIL, uvicorn; print('runtime imports: OK')"
.\.venv\Scripts\python.exe -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'; print('torch=', torch.__version__); print('cuda runtime=', torch.version.cuda); print('gpu=', torch.cuda.get_device_name(0))"
```

本机预期结果为：

```text
runtime imports: OK
torch= 2.7.1+cu118
cuda runtime= 11.8
gpu= NVIDIA GeForce RTX 2050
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

第一次启动可能会同步基础运行依赖。看到 Uvicorn 启动信息后不要关闭该窗口，另开一个 PowerShell 验证：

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

新克隆的仓库没有 `.venv` 时，按第 4 节创建，不要直接跳到安装或验证命令。

### `py -3.12` 不存在

重新安装 Python 3.12 并选择 Python Launcher；或者先确认 `python --version` 是 3.12，再用：

```powershell
python -m venv .venv
```

### `CUDA unavailable`

依次检查：

```powershell
nvidia-smi
.\.venv\Scripts\python.exe -m pip show torch
.\.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
```

应确认命令使用项目虚拟环境、PyTorch 版本带 `+cu118`、NVIDIA 驱动能识别显卡。若误装了 CPU 版或其他 CUDA 版，重新执行第 5 节的 PyTorch 安装命令。

### PowerShell 禁止运行 `Activate.ps1`

本文所有 Python 命令均直接调用 `.\.venv\Scripts\python.exe`，不需要运行 `Activate.ps1`，也无需为本项目修改系统执行策略。

### 路径包含空格

对 `Set-Location` 使用双引号包住完整路径。进入项目目录后尽量使用本文中的相对路径命令。

## 9. 最终检查清单

- [ ] 当前目录是 `go2-inspection`；
- [ ] Python 版本是 3.12.x；
- [ ] `.venv\Scripts\python.exe` 存在且可执行；
- [ ] `runtime imports: OK`；
- [ ] PyTorch 显示 `2.7.1+cu118`；
- [ ] `torch.cuda.is_available()` 为 `True`；
- [ ] `models\station_marker_best.pt` 存在；
- [ ] `/health` 可以访问；
- [ ] 浏览器可以打开 `/ui`；
- [ ] 需要正式识别时，工作台已切换到 GPU 模式。
