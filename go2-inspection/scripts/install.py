#!/usr/bin/env python3
"""Detect the host NVIDIA GPU and install the matching CUDA environment."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
VENV_ROOT = PROJECT_ROOT / ".venv"
SUPPORTED_SYSTEMS = {"Windows", "Linux"}
SUPPORTED_MACHINES = {"AMD64", "x86_64"}
SUPPORTED_UBUNTU_RELEASES = {"20.04", "22.04", "24.04"}
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _configure_windows_stdio() -> None:
    if platform.system() != "Windows":
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


class InstallError(RuntimeError):
    """An actionable environment or installation failure."""


@dataclass(frozen=True)
class GpuInfo:
    name: str
    driver: tuple[int, ...]
    driver_text: str
    compute_capability: tuple[int, int]

    @property
    def compute_text(self) -> str:
        return f"{self.compute_capability[0]}.{self.compute_capability[1]}"


@dataclass(frozen=True)
class CudaProfile:
    tag: str
    cuda: str
    torch: str
    torchvision: str

    @property
    def index_url(self) -> str:
        return f"https://download.pytorch.org/whl/{self.tag}"


CUDA_PROFILES = {
    "cu118": CudaProfile("cu118", "11.8", "2.7.1", "0.22.1"),
    "cu126": CudaProfile("cu126", "12.6", "2.12.1", "0.27.1"),
    "cu130": CudaProfile("cu130", "13.0", "2.12.1", "0.27.1"),
}


def parse_version(value: str, *, label: str) -> tuple[int, ...]:
    try:
        result = tuple(int(part) for part in value.strip().split("."))
    except ValueError as exc:
        raise InstallError(f"无法解析{label}版本：{value!r}") from exc
    if not result:
        raise InstallError(f"无法解析{label}版本：{value!r}")
    return result


def parse_gpu_line(line: str) -> GpuInfo:
    fields = [field.strip() for field in line.split(",")]
    if len(fields) != 3 or not all(fields):
        raise InstallError(
            "nvidia-smi 返回格式异常；期望“显卡名称, 驱动版本, 计算能力”，"
            f"实际为：{line!r}"
        )
    name, driver_text, compute_text = fields
    compute = parse_version(compute_text, label="GPU 计算能力")
    if len(compute) != 2:
        raise InstallError(f"GPU 计算能力格式异常：{compute_text!r}")
    return GpuInfo(
        name=name,
        driver=parse_version(driver_text, label="NVIDIA 驱动"),
        driver_text=driver_text,
        compute_capability=(compute[0], compute[1]),
    )


def query_gpu0(nvidia_smi: str | None = None) -> GpuInfo:
    executable = nvidia_smi if nvidia_smi is not None else shutil.which("nvidia-smi")
    if not executable:
        raise InstallError(
            "未找到 nvidia-smi。上位机必须安装 NVIDIA GPU 和官方驱动；"
            "本项目不会安装 CPU 版 PyTorch。"
        )
    command = [
        executable,
        "--query-gpu=name,driver_version,compute_cap",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        raise InstallError(f"无法执行 nvidia-smi：{exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or "无错误详情"
        raise InstallError(f"nvidia-smi 执行失败：{detail}")
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise InstallError("nvidia-smi 未返回任何 NVIDIA GPU。")
    return parse_gpu_line(lines[0])


def _at_least(actual: tuple[int, ...], required: tuple[int, ...]) -> bool:
    width = max(len(actual), len(required))
    return actual + (0,) * (width - len(actual)) >= required + (0,) * (
        width - len(required)
    )


def select_cuda_profile(system: str, gpu: GpuInfo) -> CudaProfile:
    if system not in SUPPORTED_SYSTEMS:
        raise InstallError(f"不支持的操作系统：{system}；仅支持 Windows 和 Ubuntu Linux。")
    if gpu.compute_capability < (5, 0):
        raise InstallError(
            f"GPU {gpu.name} 的计算能力为 {gpu.compute_text}，低于当前 PyTorch wheel "
            "支持下限 5.0。"
        )

    if system == "Windows":
        minimum_cu118 = (452, 39)
        minimum_cu126 = (528, 33)
        minimum_cu130 = (580, 88)
    else:
        minimum_cu118 = (450, 80, 2)
        minimum_cu126 = (525, 60, 13)
        minimum_cu130 = (580, 65, 6)

    if gpu.compute_capability >= (10, 0) and not _at_least(
        gpu.driver, minimum_cu130
    ):
        raise InstallError(
            f"GPU {gpu.name}（计算能力 {gpu.compute_text}）需要 CUDA 13 wheel，"
            f"当前驱动 {gpu.driver_text} 过旧；请先将 NVIDIA 驱动升级到 "
            f"{'.'.join(map(str, minimum_cu130))} 或更高版本。"
        )
    if gpu.compute_capability >= (7, 5) and _at_least(
        gpu.driver, minimum_cu130
    ):
        return CUDA_PROFILES["cu130"]
    if _at_least(gpu.driver, minimum_cu126):
        return CUDA_PROFILES["cu126"]
    if _at_least(gpu.driver, minimum_cu118):
        return CUDA_PROFILES["cu118"]
    raise InstallError(
        f"NVIDIA 驱动 {gpu.driver_text} 低于 CUDA 11.8 最低要求 "
        f"{'.'.join(map(str, minimum_cu118))}；请先升级驱动。"
    )


def detect_environment(
    *,
    system: str | None = None,
    machine: str | None = None,
    nvidia_smi: str | None = None,
    os_release: dict[str, str] | None = None,
) -> tuple[str, GpuInfo, CudaProfile]:
    detected_system = system or platform.system()
    detected_machine = machine or platform.machine()
    validate_host(detected_system, detected_machine, os_release=os_release)
    gpu = query_gpu0(nvidia_smi)
    return detected_system, gpu, select_cuda_profile(detected_system, gpu)


def validate_host(
    system: str,
    machine: str,
    *,
    os_release: dict[str, str] | None = None,
) -> None:
    if system not in SUPPORTED_SYSTEMS:
        raise InstallError(
            f"不支持的操作系统：{system}；仅支持 Windows 和 Ubuntu Linux。"
        )
    if machine not in SUPPORTED_MACHINES:
        raise InstallError(
            f"不支持的系统架构：{machine}；GPU 上位机必须使用 x86_64。"
        )
    if system == "Linux":
        if os_release is None:
            try:
                os_release = platform.freedesktop_os_release()
            except OSError as exc:
                raise InstallError("无法读取 /etc/os-release，不能确认 Ubuntu 版本。") from exc
        distribution = os_release.get("ID", "unknown")
        release = os_release.get("VERSION_ID", "unknown")
        if distribution != "ubuntu" or release not in SUPPORTED_UBUNTU_RELEASES:
            raise InstallError(
                f"不支持的 Linux：{distribution} {release}；仅支持 Ubuntu "
                "20.04、22.04 和 24.04。"
            )


def print_detection(system: str, gpu: GpuInfo, profile: CudaProfile) -> None:
    print("GPU 环境检测结果：")
    print(f"  操作系统：{system} {platform.machine()}")
    print(f"  GPU 0：{gpu.name}")
    print(f"  驱动：{gpu.driver_text}")
    print(f"  计算能力：{gpu.compute_text}")
    print(f"  自动选择：PyTorch {profile.torch} / CUDA {profile.cuda} ({profile.tag})")


def venv_python_path(venv_root: Path) -> Path:
    if platform.system() == "Windows":
        return venv_root / "Scripts" / "python.exe"
    return venv_root / "bin" / "python"


def _run(command: Sequence[str], *, cwd: Path = PROJECT_ROOT) -> None:
    display = subprocess.list2cmdline([str(part) for part in command])
    print(f"> {display}", flush=True)
    result = subprocess.run([str(part) for part in command], cwd=cwd, check=False)
    if result.returncode != 0:
        raise InstallError(f"命令执行失败（退出码 {result.returncode}）：{display}")


def build_pip_commands(
    python_exe: Path,
    profile: CudaProfile,
    *,
    dev: bool,
    pypi_index: str | None,
) -> list[list[str]]:
    prefix = [str(python_exe), "-m", "pip", "install"]
    upgrade = prefix + ["--upgrade", "pip", "setuptools", "wheel"]
    torch_install = prefix + [
        "--upgrade",
        f"torch=={profile.torch}",
        f"torchvision=={profile.torchvision}",
        "--index-url",
        profile.index_url,
    ]
    requirements = prefix + ["--requirement", str(PROJECT_ROOT / "requirements.txt")]
    commands = [upgrade, torch_install, requirements]
    if dev:
        commands.append(
            prefix
            + ["--requirement", str(PROJECT_ROOT / "requirements-dev.txt")]
        )
    if pypi_index:
        upgrade.extend(["--index-url", pypi_index])
        requirements.extend(["--index-url", pypi_index])
        if dev:
            commands[-1].extend(["--index-url", pypi_index])
    return commands


def _is_python_312(executable: Path) -> bool:
    try:
        result = subprocess.run(
            [str(executable), "-c", "import sys; raise SystemExit(sys.version_info[:2] != (3, 12))"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    return result.returncode == 0


def prepare_venv(*, recreate: bool) -> Path:
    if sys.version_info[:2] != (3, 12):
        raise InstallError(
            f"安装器必须由 Python 3.12 运行，当前为 {platform.python_version()}。"
        )
    target_python = venv_python_path(VENV_ROOT)
    if recreate and VENV_ROOT.exists():
        try:
            Path(sys.executable).resolve().relative_to(VENV_ROOT.resolve())
        except ValueError:
            pass
        else:
            raise InstallError(
                "不能使用待重建的 .venv 解释器执行 --recreate-venv；"
                "请改用系统 Python 3.12。"
            )
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = VENV_ROOT.with_name(f".venv.backup.{timestamp}")
        suffix = 1
        while backup.exists():
            backup = VENV_ROOT.with_name(f".venv.backup.{timestamp}.{suffix}")
            suffix += 1
        print(f"备份现有虚拟环境：{backup}")
        VENV_ROOT.rename(backup)
    if VENV_ROOT.exists() and not _is_python_312(target_python):
        raise InstallError(
            f"现有虚拟环境不可用或不是 Python 3.12：{VENV_ROOT}；"
            "请重新执行并添加 --recreate-venv。"
        )
    if not VENV_ROOT.exists():
        print(f"创建虚拟环境：{VENV_ROOT}")
        _run([sys.executable, "-m", "venv", str(VENV_ROOT)])
    return target_python


def verify_environment(profile: CudaProfile) -> None:
    try:
        import cv2  # noqa: F401
        import docx  # noqa: F401
        import fastapi  # noqa: F401
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        import torch
        import torchvision  # noqa: F401
        import ultralytics  # noqa: F401
        import uvicorn  # noqa: F401
        from app.api import app
    except ImportError as exc:
        raise InstallError(f"依赖导入失败：{exc}") from exc
    if not torch.cuda.is_available():
        raise InstallError("PyTorch 未检测到 CUDA；不会回退到 CPU，请检查驱动和安装日志。")
    cuda_version = str(torch.version.cuda or "")
    torch_version = str(torch.__version__).split("+", 1)[0]
    if torch_version != profile.torch:
        raise InstallError(
            f"PyTorch 版本不匹配：期望 {profile.torch}，实际 {torch.__version__}。"
        )
    if not cuda_version.startswith(profile.cuda):
        raise InstallError(
            f"PyTorch CUDA 版本不匹配：期望 {profile.cuda}，实际 {cuda_version or 'CPU'}。"
        )
    device_name = str(torch.cuda.get_device_name(0))
    if not app.title:
        raise InstallError("FastAPI 应用初始化失败。")
    tensor = torch.tensor([1.0, 2.0], device="cuda:0")
    if float(tensor.sum().item()) != 3.0:
        raise InstallError("GPU 张量验算失败。")
    print(
        f"GPU 验证通过：{device_name}；torch={torch.__version__}；"
        f"CUDA={torch.version.cuda}"
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="自动检测 NVIDIA GPU，并安装匹配的 GO2 上位机 CUDA 环境。"
    )
    parser.add_argument("--dev", action="store_true", help="追加开发和测试依赖")
    parser.add_argument(
        "--detect-only",
        action="store_true",
        help="只显示检测与选档结果，不创建虚拟环境或安装依赖",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--recreate-venv",
        action="store_true",
        help="备份现有 .venv 后创建全新的 Python 3.12 环境",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    _configure_windows_stdio()
    args = parse_args(argv)
    try:
        system, gpu, profile = detect_environment()
        print_detection(system, gpu, profile)
        if args.detect_only:
            return 0
        if args.verify:
            verify_environment(profile)
            return 0
        python_exe = prepare_venv(recreate=args.recreate_venv)
        pypi_index = os.environ.get("GO2_PIP_INDEX_URL") or None
        for command in build_pip_commands(
            python_exe, profile, dev=args.dev, pypi_index=pypi_index
        ):
            _run(command)
        _run([str(python_exe), str(Path(__file__).resolve()), "--verify"])
        if args.dev:
            _run(
                [str(python_exe), "-m", "unittest", "discover", "-s", "tests", "-v"]
            )
        print("安装完成。启动服务：")
        print(
            "  .\\scripts\\start_server.ps1"
            if system == "Windows"
            else "  bash scripts/start_server.sh"
        )
        return 0
    except InstallError as exc:
        print(f"安装失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
