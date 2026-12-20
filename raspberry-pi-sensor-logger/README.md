# 树莓派传感器采集端部署与使用手册

## 蜂鸣器接线和云台控制

断电接线。使用**带驱动、支持 3.3 V 高电平触发的有源蜂鸣器模块**。GPIO 只接信号输入，不直接给蜂鸣器供电。请按模块额定电压接 VCC，确保信号端不会向树莓派回送 5 V。引脚编号可核对[树莓派官方 GPIO 图](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#gpio)。

| 设备端 | 树莓派 5 接线 | 用途 |
| --- | --- | --- |
| 蜂鸣器 IN / S | BCM GPIO 17，物理第 11 针 | 高电平响，低电平静音 |
| 蜂鸣器 GND / − | GND，例如物理第 6 针 | 与供电电源共地 |
| 蜂鸣器 VCC / + | 按模块规格供电 | 需要 5 V 逻辑的模块应另加电平转换 |
| 底座信号 | GPIO 13，第 33 针 | 初始 12° |
| 俯仰信号 | GPIO 12，第 32 针 | 初始 90° |

服务启动时蜂鸣器输出低电平，云台回到初始角度并保持。上电和服务释放 GPIO 期间若模块输入会悬空，可在 IN 与 GND 间接 10 kΩ 下拉电阻。这里的高电平由树莓派输出并回读，**不要向 GPIO 17 外接高电平信号源**。网页显示控制状态，无法判断模块是否实际发声或舵机是否卡住。

在上位机[实时监控](http://127.0.0.1:8000/ui?live=1)的树莓派画面下方，截图旁有两个小按钮。

- **蜂鸣 → 静音**。点击后立即响，树莓派回读高电平后计时 1 秒再开始扫描。再点立即静音并停止扫描，云台平滑回到 12° / 90° 并持续保持。1 秒内静音会取消待启动的扫描。若云台原本已转动，开蜂鸣器时继续扫描，静音时也会归中。
- **云台 → 停转**。可独立开始扫描，再点停止并归中保持，不改变蜂鸣器。显示“待转”时点击可取消本次联动，蜂鸣器仍响。归中时显示“归中”，待定位后可再次启动。

手动、蜂鸣联动、自动报警和命令行 `--scan` 共用同一条轨迹。每次开始先启用两路 PWM，保持中位 0.4 秒，底座左右扫描约 4 秒并回中，再由俯仰轴上下扫描并回中。两轴交替循环，首轮约 12 秒。定位等待和扫描过程中均可手动停转。

**从旧版升级需要重新安装一次服务。** 在上位机用“巡检控制”选 9 完全停机，再选 8 同步整个采集端，或上传下面的更新包。同步源码后，在树莓派执行 `cd ~/raspberry-pi-sensor-logger && bash scripts/install_service.sh --gimbal --live`，然后在上位机选 5 接通预览。安装脚本会在虚拟环境中按需安装 `gpiod` 2.x，并在系统有 `gpio` 组时为云台服务加入该组。首次下载依赖需联网。保留原有的虚拟环境、数据和日志。

## 三类异常自动联动

安装并运行采集和云台两个服务后，树莓派在巡检期间独立判定，无需浏览器、SSH 或上位机。单次检查 `--once` 和离线导入不驱动设备。启动前请确保云台周围没有障碍物，线缆留有余量。

| 来源 | 触发条件 |
| --- | --- |
| 气体 | CH4 > 25 %LEL、O2 < 19.0 %VOL 或 > 23.5 %VOL、CO > 24 ppm、H2S > 10 ppm，任一项成立 |
| 热像 | 整帧最高温 > 45 ℃，等于 45 ℃ 不触发 |
| 烟雾 | 已启用的数字输入读到配置的报警电平，每 0.1 秒读取一次 |

**19.0% 仅用于比赛项目的低氧联动，不能作为人员进入或作业的安全标准。** 实时页面和 CSV 分开显示浓度判定和模组状态，硬件报点保持不变。

| 有效 O₂ 读数 | 显示示例 | 巡检时因低氧联动 |
| --- | --- | --- |
| 19.7%，模组上报 `low_alarm` | O2传感器低报状态，当前浓度 19.7%VOL | 否 |
| 19.0% ≤ O₂ < 19.5% | O2低氧预警 | 否 |
| O₂ < 19.0% | O2低氧报警 | 是 |

预警或报警时若模组也上报低报，页面同时显示「传感器低报状态」。原始状态码保留在实时接口的 `gas.readings.o2.status` 和 CSV 状态栏。仅预览时不联动。可在采集端目录运行 `PYTHONPATH=src .venv/bin/python scripts/check_oxygen.py`，用模拟读数检查两处边界和联动，不操作硬件。

预热、通信错误、单位不匹配或无效温度不触发新报警，也不解除上一次有效异常。请核实现场模组报点与项目设定是否一致。

- 首次检测到异常立即鸣响，1 秒后开始扫描。新增异常或重复采样不会推迟已安排的扫描。蜂鸣器 GPIO 未能初始化时仍会延时扫描。
- 所有异常通道都恢复后，若自动扫描尚未完成首轮，会先走完左右和上下再停，已完成首轮则直接归中。短时异常的自动蜂鸣仍保持到扫描启动后 1 秒，无需等到首轮结束。原先手动开启的设备保持手动状态。
- “静音”可立即停止鸣响和扫描，“待转”或“停转”只取消扫描。持续的同一异常不会立即撤销人工操作，出现新的异常来源或同一通道恢复后再次异常会重新联动。
- 实时页面的环境感知和状态接口 `controls.alarms` 显示当前异常来源。停止云台服务会暂停实物联动，恢复服务时仍然存在的异常会重新触发。

### 选配烟雾传感器

默认不申请烟雾 GPIO。以下示例仅适用于 **BCM 22 且低电平有效** 的数字输出模块。接入前核对实际引脚和报警极性，信号需兼容树莓派 3.3 V 输入并共地。请勿直接接入 5 V 信号或模拟输出。首次接入时在树莓派上用新版安装脚本安装带 `--gimbal` 的服务，以配置 GPIO 访问权限。

在树莓派的 `/etc/default/sensor-logger` 中保留原有设置，按实际接线添加以下两行。高电平有效时将第二行改为 `SENSOR_SMOKE_ACTIVE_LEVEL=1`。

```ini
SENSOR_SMOKE_GPIO=22
SENSOR_SMOKE_ACTIVE_LEVEL=0
```

在两轮巡检之间执行 `sudo systemctl restart sensor-logger.service`，查看 `journalctl -u sensor-logger.service -n 50` 确认烟雾输入已启用。删除这两行并重启可停用烟雾输入。传感器型号和接线未确定前保持默认关闭。

## 日常停启

已安装服务后，直接在树莓派终端执行下面的命令，当前目录不限。通过 VS Code 远程连接时，先确认终端提示符中的主机是树莓派。日常启停无需重新解压或安装。

### 结束本轮巡检并保留预览

使用 `--live` 安装的服务在开机或重启后进入「仅预览」。点击实时页面顶部的「启动巡检」才开始存档、同步和自动联动。「停止巡检」会停止存档与同步、静音并让云台归中，预览持续更新。断网重连沿用当前状态。也可在树莓派本机执行以下命令。

```bash
curl -fsS http://127.0.0.1:8765/inspection
curl -fsS -X POST -H 'X-Inspection-Control: 1' http://127.0.0.1:8765/inspection/off
```

### 完全停止服务（包括预览）

```bash
sudo systemctl stop sensor-logger.service
systemctl is-active sensor-logger.service servo-scanner.service
```

安装了云台联动时，两个服务应依次显示 `inactive`。正常停止服务会先静音，让云台归中、关闭 PWM，并停止气体和图像采集及 8765 端口的实时预览。确认停止后再复制本轮的 `data/gas/`、`data/thermal/` 和 `data/visible/`。已保存的文件会保留。

在上位机运行 `ssh -N` 的终端按 `Ctrl+C` 关闭隧道。若还要停止网页服务，在启动 Uvicorn 的终端另按一次 `Ctrl+C`。断开 SSH 或关闭网页不会停止树莓派上的 systemd 服务。

### 单独控制云台或恢复采集

| 操作 | 在树莓派上执行 |
| --- | --- |
| 停用云台和蜂鸣器，继续采集和传输 | `sudo systemctl stop servo-scanner.service` |
| 采集仍在运行时恢复控制服务 | `sudo systemctl start servo-scanner.service` |
| 恢复整套服务 | `sudo systemctl start sensor-logger.service` |
| 查看两个服务的状态 | `systemctl status sensor-logger.service servo-scanner.service --no-pager -l` |
| 排查启动失败 | `journalctl -u sensor-logger.service -u servo-scanner.service -n 50 --no-pager` |

网页停转后仍由 PWM 保持初始角度。停止整个云台服务则会静音、归中并关闭 PWM，两个按钮都会禁用。巡检期间重启云台服务后若检测到异常会自动鸣响并延时扫描。若需保持云台停用，见[开机自动运行](#7-开机自动运行)。

重新连接时，在上位机重新建立 SSH 隧道。树莓派端可用 `curl -fsS http://127.0.0.1:8765/snapshot` 检查采样时间是否更新。若以命令行直接运行了采集器或 `PWM.py`，请在各自的前台终端按 `Ctrl+C` 停止。

## 树莓派 5 快速更新（云台扫描和实时传输）

已有树莓派环境时，请在两轮采集之间更新。将 `raspberry-pi-sensor-logger-merged.tar.gz` 上传到树莓派用户主目录。下面假定原项目就在 `~/raspberry-pi-sensor-logger`，且已安装采集服务。其他安装位置请把解压目标改为原项目的父目录。压缩包只更新程序、服务模板和文档，保留原有的 `.venv/`、`data/`、`logs/`。如在树莓派上另外改过源码，请先备份。

```bash
cd ~
sudo systemctl stop sensor-logger.service
tar -xzf raspberry-pi-sensor-logger-merged.tar.gz
cd ~/raspberry-pi-sensor-logger
bash scripts/install_service.sh --gimbal --live
sudo systemctl status sensor-logger.service servo-scanner.service --no-pager
curl -fsS http://127.0.0.1:8765/snapshot
```

**安装后会重启服务并将云台定位到初始角度，启动巡检后才响应异常。** 请提前确认云台活动范围内无障碍物，线缆有余量。手动运行的旧采集程序或 PWM 脚本请先用 Ctrl+C 停止。不要同时运行两个云台程序。

- 云台沿用树莓派 5 RP1 硬件 PWM 和原设备树。底座为 GPIO 13（第 33 针，通道 1），俯仰为 GPIO 12（第 32 针，通道 0）。底座从 12° 转到 2°、22° 再回 12°，随后俯仰从 90° 转到 110°、30° 再回 90°，两轴交替循环。
- 采集服务会拉起云台服务。正常停止采集时云台先归中并关闭 PWM。单独停止云台或云台启动失败时，采集和预览可以继续。命令行单独运行采集器不会启动云台。
- `--live` 和 `--gimbal` 是持久化启用选项。首次只装采集服务可以省略两者。再次安装时省略参数会保留已启用的配置。安装命令兼容末尾的工位编号，原有 `/etc/default/sensor-logger` 会保留。
- 采集器保留 `--interval`、`--camera-id`、`--station-id` 兼容参数。七列 CSV 增加软件阈值提示，保留硬件报警。实时接口同时提供原始 `status` 和判定信息 `message`。可见光文件名发生冲突时增加 `_01` 等后缀，不覆盖旧图。
- 首次部署请先按下文安装依赖、重启和诊断，再执行带两个选项的安装命令。云台和蜂鸣器共用树莓派 5 控制服务，启动该服务需要 RP1 PWM0。如果系统没有预先加载这个设备，需要有 `dtoverlay` 命令。

在上位机终端运行下面的命令，把用户名和地址换成树莓派的实际值。保持该终端打开。上位机后端需带 `GO2_LIVE_PORT=8765` 启动，浏览器打开 [实时监控](http://127.0.0.1:8000/ui?live=1)。使用画面下方的“蜂鸣”和“云台”控制实物。模拟运动按钮不控制云台。

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 pi@192.168.1.50
```

### 检查控制服务

`curl -fsS http://127.0.0.1:8765/snapshot` 的 `controls` 中，正常待机时 `buzzer`、`gimbal`、`pending` 和 `centering` 均为 `false`。关闭浏览器或断开 SSH 不会静音或停止扫描。失去网页控制时，可在树莓派执行 `sudo systemctl stop servo-scanner.service` 停用两者。

- `controls: null` 表示控制服务不可用。检查 `systemctl status servo-scanner.service` 和 `journalctl -u servo-scanner.service -n 50 --no-pager`。旧版服务仍直接运行 `PWM.py` 时要重新执行安装命令。
- 仅 `buzzer: null` 时，手动云台仍可用。检查 `.venv/bin/python -c 'from gpiod import LineSettings'`、`ls -l /dev/gpiochip*`、服务用户对 RP1 的访问权限以及 GPIO 17 是否被其他进程占用。修复后重启 `servo-scanner.service`。
- 手动台架测试请先停止云台服务。运行 `.venv/bin/python src/sensor_logger/PWM.py --scan` 可单独测试 30 秒扫描，省略 `--scan` 时只定位和保持。
- 只有上下转动时，运行 `journalctl -u servo-scanner.service -n 50 --no-pager` 查看最近一次启动的首轮记录。应依次出现底座 GPIO 13 的 2°、22°、12° 和俯仰 GPIO 12 的 110°、30°、90°。日志只确认 PWM 目标已写入，舵机没有位置反馈。若底座记录缺失，先核对服务版本、停转指令及报错。若记录齐全，检查 GPIO 13 是否配置为 PWM0 通道 1，断电后核对物理第 33 针信号线、舵机供电、共地和底座是否卡住。

## 采集设备与数据

本目录是运行在树莓派上的采集程序，负责读取：

- MLX90640-D55 32×24 红外热像仪（I2C，默认地址 `0x33`）；
- 4MZ-HH4 四合一气体模组（UART/Modbus RTU，9600 8N1）；
- 两台 USB UVC 彩色相机（V4L2，按 USB 接口自动分配）。

程序把数据写入本机 `data/`，巡检完成后再通过 U 盘交给 `go2-inspection` 上位机处理。树莓派端不运行 YOLO 训练、CUDA 推理或上位机 Web 服务。

如需边采集边查看，可以使用上面的安装选项或在启动前设置 `SENSOR_LIVE=1` 并通过 SSH 隧道读取本机 8765 端口。启用预览后默认不存档。未启用预览的独立离线模式和显式 `--once` 仍在运行时直接存档。

## 1. 推荐环境

推荐组合：树莓派 4B/5、64 位 Raspberry Pi OS Bookworm 或 Ubuntu 22.04/24.04、Python 3.9 及以上、至少 4 GiB 可用磁盘空间。

| 项目 | 支持情况 |
| --- | --- |
| Raspberry Pi OS Bookworm 64 位 | 推荐，系统 Python 通常为 3.11 |
| Ubuntu Server 22.04/24.04 ARM64 | 支持 |
| 32 位 Raspberry Pi OS | 代码支持，但 OpenCV 和图像处理速度较慢 |
| Python 3.8 及以下 | 不支持 |
| Windows 虚拟环境 `.venv` | 不能在 Linux 复用；安装脚本会创建 Linux 环境 |

ARM 树莓派通过 `apt` 安装 `python3-opencv`，避免 `pip` 在设备上长时间编译 OpenCV。其余传感器驱动装入项目虚拟环境。

## 2. 硬件接线

接线前关闭树莓派电源。不要带电插拔传感器；下表的“引脚”均为树莓派 40 针排针物理编号。

### 2.1 MLX90640

| 树莓派物理引脚 | BCM/功能 | MLX90640 |
| --- | --- | --- |
| 2 或 4 | 5V | VCC |
| 6 | GND | GND |
| 3 | BCM2 / SDA | SDA |
| 5 | BCM3 / SCL | SCL |

正常情况下，`i2cdetect -y 1` 应显示地址 `33`。

### 2.2 4MZ-HH4

| 树莓派物理引脚 | BCM/功能 | 4MZ-HH4 |
| --- | --- | --- |
| 2 或 4 | 5V | `+` |
| 6 | GND | `-` |
| 8 | BCM14 / TXD | `R`（模块接收） |
| 10 | BCM15 / RXD | `T`（模块发送） |

树莓派 TX 接模块 RX，树莓派 RX 接模块 TX，二者必须共地。默认串口为 `/dev/serial0`；默认 Modbus 地址为 CH4=`0x01`、O2=`0x02`、CO=`0x03`、H2S=`0x04`。

### 2.3 USB 相机

将两台 UVC 相机接到不同 USB 口，保证供电稳定。启动时程序优先按 `/dev/v4l/by-path/*usb*-video-index0` 排序并去除重复节点，缺少链接时从 sysfs 枚举 USB 视频节点。不要直接假设 `/dev/video1` 是第二台相机，它可能是第一台的元数据节点。安装依赖后在项目目录执行以下命令查看分配结果，不会打开设备。

```bash
PYTHONPATH=src .venv/bin/python -m sensor_logger --list-cameras
ls -l /dev/v4l/by-path/*video-index0
```

如需保持镜头编号固定，可用 `sudoedit /etc/default/sensor-logger` 设置两条实际的 USB 端口路径，保留文件内其他配置。下列编号仅为示例，长期使用建议换成上面列出的完整 by-path 路径。需要互换画面时对调两行的值。在下次启动采集服务时生效。

```ini
SENSOR_RGB1=/dev/video0
SENSOR_RGB2=/dev/video2
SENSOR_RGB_FPS=10
SENSOR_RGB_SAVE_INTERVAL=2
```

上述文件由 systemd 读取。手动运行检查命令时可在命令前设置同名环境变量。自动分配只在启动时执行，若启动时少接了一台，补接后请先停机再启动。已经分配的通道读取失败时会单独重试。深度相机保留为上位机占位，不分配第三个设备。

## 3. 复制代码

在 Windows PowerShell 中，只复制树莓派采集端即可：

```powershell
scp -r ".\raspberry-pi-sensor-logger" pi@raspberrypi.local:~/raspberry-pi-sensor-logger
```

也可以使用树莓派 IP：

```powershell
scp -r ".\raspberry-pi-sensor-logger" pi@192.168.1.50:~/raspberry-pi-sensor-logger
```

不要把 `go2-inspection` 当作树莓派采集程序。它面向带 NVIDIA GPU 的上位机。也不应复制 Windows 的 `.venv` 作为树莓派运行环境；不同操作系统和 CPU 架构的虚拟环境不能通用。

## 4. 一键安装

SSH 登录树莓派后执行：

```bash
cd ~/raspberry-pi-sensor-logger
chmod +x scripts/*.sh
./scripts/setup_raspberry_pi.sh
sudo reboot
```

安装程序会完成以下工作：

1. 确认当前设备和 Linux 发行版；
2. 安装 Python、I2C、V4L2、Pillow 和 ARM 版 OpenCV；
3. 在树莓派启动配置中启用 I2C 400 kHz 与 UART；
4. 删除内核命令行中对 GPIO 串口的登录控制台占用；
5. 把当前用户加入 `dialout`、`video` 和存在时的 `i2c` 组；
6. 在项目内创建 `.venv` 并安装采集程序；
7. 验证所有 Python 模块能够导入。

脚本不会自动重启。必须手动重启一次，用户组和启动配置才会生效。

## 5. 重启后的诊断

先运行无写入的诊断脚本：

```bash
cd ~/raspberry-pi-sensor-logger
./scripts/diagnose_hardware.sh
```

它会检查系统与 CPU 架构、Python 模块、用户组、`/dev/i2c-1`、I2C 地址 `0x33`、`/dev/serial0`、两路 RGB 设备和剩余磁盘空间。全部显示“通过”后，再做一次真实采集：

```bash
.venv/bin/python -m sensor_logger --once --require-all-hardware
```

命令应在 `data/gas`、`data/thermal`、`data/visible` 各生成数据，并以状态码 0 退出。若任一设备失败，它会以状态码 1 退出，终端和 `logs/sensor_logger.log` 会给出原因。

如需手动指定两路设备，请按实际节点替换下面的编号。

```bash
v4l2-ctl --list-devices
SENSOR_RGB1=/dev/video0 SENSOR_RGB2=/dev/video2 bash scripts/diagnose_hardware.sh
.venv/bin/python -m sensor_logger --once --camera-device-1 /dev/video0 --camera-device-2 /dev/video2 --require-all-hardware
```

## 6. 连续采集

前台运行（Ctrl+C 安全停止）：

```bash
cd ~/raspberry-pi-sensor-logger
.venv/bin/python -m sensor_logger --gas-interval 5 --camera-interval 1
```

气体或热像初始化失败时，默认只把对应通道记为错误，其他可用设备会继续采集；USB 相机断开后也会在后续周期重试。现场验收时可加 `--require-all-hardware`，要求三类硬件在启动时全部可用。

常用参数：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--gas-interval` | `5` 秒 | 气体采样周期 |
| `--camera-interval` | `1` 秒 | 热像采集周期，保留原服务参数名 |
| `--serial-port` | `/dev/serial0` | 气体模组串口 |
| `--camera-device-1` 或 `--camera-device` | `auto` | RGB 相机 1 的 OpenCV 编号或设备路径 |
| `--camera-device-2` | `auto` | RGB 相机 2 的编号或设备路径 |
| `--list-cameras` | 关闭 | 打印两路映射后退出 |
| `--camera-width` | `1920` | 请求宽度 |
| `--camera-height` | `1080` | 请求高度 |
| `--camera-fps` | `10` | 每路 RGB 采集和实时预览的目标帧率 |
| `--rgb-save-interval` | `2` 秒 | 每路 RGB 存档间隔，环境变量为 `SENSOR_RGB_SAVE_INTERVAL` |
| `--camera-quality` | `95` | JPEG 质量，1～100 |
| `--data-dir` | `data` | 数据目录，可使用绝对路径 |
| `--data-limit-mb` | `512` MiB | 数据目录大小上限，环境变量为 `SENSOR_DATA_LIMIT_MB`，超限清理最旧文件 |
| `--once` | 关闭 | 采集一次后退出 |
| `--require-all-hardware` | 关闭 | 串口、I2C 或任一 RGB 初始化失败即退出 |
| `--log-level` | `INFO` | `DEBUG`、`INFO`、`WARNING` 或 `ERROR` |

查看完整帮助：

```bash
.venv/bin/python -m sensor_logger --help
```

## 7. 开机自动运行

`stop` 只停止当前运行。要同时调整下次开机行为，请按需选择以下一项。恢复自动启动会立即启动对应服务，操作前先确认云台周围安全。

| 目的 | 树莓派命令 |
| --- | --- |
| 停止采集及联动云台，并取消采集自启 | `sudo systemctl disable --now sensor-logger.service` |
| 恢复采集自启和已启用的云台联动 | `sudo systemctl enable --now sensor-logger.service` |
| 停用云台和蜂鸣器，保留采集自启 | `sudo systemctl disable --now servo-scanner.service` |
| 采集运行时恢复控制服务，保持初始角度 | `sudo systemctl enable --now servo-scanner.service` |
| 查看自启设置 | `systemctl is-enabled sensor-logger.service servo-scanner.service` |

`is-enabled` 显示自启或联动设置，`is-active` 显示当前运行状态。例如，临时停止后显示 `enabled` 和 `inactive` 是正常的。

首次只安装采集服务可在项目目录执行 `bash scripts/install_service.sh`。移动项目后，请在新目录按原选项重新安装。使用云台和实时预览时执行 `bash scripts/install_service.sh --gimbal --live`。

## 8. 数据与日志

```text
raspberry-pi-sensor-logger/
├── data/
│   ├── gas/
│   │   └── gas_2026-08-06.csv
│   ├── thermal/
│   │   └── thermal_20260806_153005_123456_000001.png
│   └── visible/
│       ├── rgb1/color_20260806_153005_123456.jpg
│       └── rgb2/color_20260806_153005_123987.jpg
└── logs/
    ├── sensor_logger.log
    ├── sensor_logger.log.1
    └── ...
```

气体 CSV 固定为 `时间、编号、CH4(%LEL)、O2(%VOL)、CO(ppm)、H2S(ppm)、状态` 七列，并保存气体线程独立生成的微秒级时间戳。热像 PNG 的伪彩热图会顺时针旋转 90° 保存，顶部时间和温度统计文字保持水平可读；PNG 同时含 `thermal_stats_v1` 文本元数据（时间、编号、传感器原始尺寸和最低/最高/平均温度）。两路 RGB 与热像分别使用采集时刻的微秒时间戳，各自独立采集。照片和热像都先写临时文件，再原子发布，避免上位机读取半个文件。

实时预览每路只在内存里保留最新 JPEG，新帧自动替换旧帧。启动巡检后，树莓派将每路第一张照片写入存档，此后每 2 秒保存一张。上位机使用 SSH 隧道自动同步这些已存档的 JPEG 原图，保持文件名和微秒时间戳。巡检中断开 SSH 后仍然存档，恢复连接后继续同步。仅预览时不会补传旧图。更改预览帧率不会更改存档间隔。

按默认设置，20 分钟每路约采存 600 张，两路合计约 1,200 张 JPEG。每张若为 500 KB，RGB 数据量约 600 MB，另有约 1,200 张热像和 240 行气体记录。`data/` 默认限制为 512 MiB（536870912 字节），包括可见光、热像和气体 CSV。巡检期间每秒检查一次，超限按文件最后写入时间自动删除最旧文件。可在 `/etc/default/sensor-logger` 中设置 `SENSOR_DATA_LIMIT_MB=512`，下次启动生效。首次使用新版前请备份需要保留的历史数据；上位机已同步的照片独立保存，不参与树莓派清理。

## 9. 导出到 U 盘

插入 U 盘并确认挂载点：

```bash
lsblk -f
findmnt
```

桌面系统常见挂载点为 `/media/$USER/USB_NAME`，执行：

```bash
./scripts/export_to_usb.sh "/media/$USER/USB_NAME"
```

脚本只替换 U 盘根目录下的 `gas`、`thermal`、`visible` 三个目录，不删除 U 盘其他文件，也不删除树莓派原始数据。出现“导出完成”后再安全卸载，设备名以 `lsblk` 为准：

```bash
udisksctl unmount -b /dev/sda1
```

## 10. 常见故障

### `unknown encoding: utf‑8`

旧版本入口把编码名称中的减号误写成 Unicode 字符。本版本已改为标准 `utf-8`。确认复制的是更新后的 `src/sensor_logger/cli.py`，再运行安装命令更新可编辑安装。

### `externally-managed-environment`

说明命令错误地调用了系统 `pip`。不要执行 `sudo pip install`，使用安装脚本，或明确运行 `.venv/bin/python -m pip ...`。

### `No matching distribution found` 或 OpenCV 编译很久

确认使用了 `./scripts/setup_raspberry_pi.sh`。它在 ARM 上安装系统 `python3-opencv`，不会从 pip 编译 OpenCV。用 `uname -m` 检查架构，并用 `.venv/bin/python -c "import cv2; print(cv2.__version__)"` 验证。

### 找不到 I2C 地址 `0x33`

执行 `i2cdetect -y 1`。若没有 `33`，关机后检查 VCC、GND、SDA、SCL，确认没有把 SDA/SCL 接反。若 `/dev/i2c-1` 不存在，确认安装后已重启。

### `/dev/serial0` 不存在或权限不足

执行：

```bash
ls -l /dev/serial0
groups
grep -E 'enable_uart|i2c_arm' /boot/firmware/config.txt /boot/config.txt 2>/dev/null
```

应能看到 `dialout` 用户组。若刚运行安装脚本，重启或重新登录。确认模块 TX/RX 交叉连接并共地。

### 气体全部显示 `read_error` 或超时

先确认串口为 9600、8N1；再确认四个 Modbus 地址与程序一致。关闭占用串口的其他程序，可用 `sudo lsof /dev/serial0` 检查。树莓派 TX 必须接模块 `R`，RX 必须接模块 `T`。

### 一路或两路 RGB 没有画面

执行 `v4l2-ctl --list-devices` 查真实编号，并检查 `groups` 是否包含 `video`。用 `sudo lsof /dev/video0` 排查占用。供电不足时 USB 相机也可能反复掉线，可运行 `dmesg -T | tail -n 100` 查看 USB 错误。

### 服务反复重启

执行：

```bash
sudo systemctl status sensor-logger.service --no-pager -l
journalctl -u sensor-logger.service -n 100 --no-pager
cat /etc/systemd/system/sensor-logger.service
```

若移动过项目或更换过登录用户，在新目录下重新运行 `./scripts/install_service.sh`。

### 磁盘写满

执行 `df -h` 和 `du -sh data/*`。确认是否有其他目录占用磁盘空间，并检查 `SENSOR_DATA_LIMIT_MB` 的配置和采集日志中的自动清理记录。

## 11. 更新代码后的操作

覆盖代码后不必重新配置 I2C/UART，但应同步 Python 依赖并重启服务：

```bash
cd ~/raspberry-pi-sensor-logger
.venv/bin/python -m pip install --editable .
sudo systemctl restart sensor-logger.service
```

## 12. 安全说明

本程序用于实验和比赛采集，不是经过认证的瓦斯报警、生命安全或工业联锁装置。进入爆炸性或煤矿作业环境时，树莓派、相机、U 盘、传感器、电源和外壳必须满足现场防爆、本安、供电与作业规范；不得用本程序替代法定检测和保护设备。
