# Ampero Mini 固件 / Firmware

[简体中文](#简体中文) · [English](#english)

## 简体中文

### 项目简介与源码开放范围

本仓库以源码开放（Source Available）形式提供 Ampero Mini V2.2 的两个 Keil 应用工程和 USB 固件打包工具。MainDSP 负责音频效果处理，MainMCU 负责设备控制和用户界面。[MainDSP 工程](MainDSP/Project/MainDSP.uvprojx) · [MainMCU 工程](MainMCU/Project/MainMCU.uvprojx)

### 工程目录

```text
./
├── MainDSP/        DSP 音频应用，Keil 工程位于 Project/
├── MainMCU/        MCU 控制应用，界面位于 GUI/，Keil 工程位于 Project/
├── Components/     效果算法、鼓机、MIDI、调音器和 USB 组件
├── Drivers/        编解码器、显示、存储及总线驱动
├── SDK/            芯片支持包、CMSIS 和中间件
├── Tools/          算法转换与 USB 固件打包工具
│   ├── Bin/        MCU、DSP 应用镜像及出厂资源
│   └── Output/     生成的 USB 固件包
└── Docs/           MCU 依赖的 SHA-256 校验清单
```

### 依赖说明

两个工程使用 Keil µVision 5 和 Arm Compiler 5.06 update 7。MainMCU 使用 emWin V5.38 和调音器库 `Components/Tuner/tunerlib3.lib`。可用清单中的 `tuner/tunerlib3.lib` 条目核对该库的 SHA-256。[依赖校验清单](Docs/mcu-local-dependencies.sha256)

### 一键生成 USB 固件包

两个工程的 `Firmware` 目标构建成功后，在装有 Python 3.8 或更高版本的 Windows 上双击 `Tools/pack_usb.cmd`。脚本会自动使用本次构建的 MCU 和 DSP 镜像以及随附的出厂资源，将 USB 固件包写入 `Tools/Output/`。[打包脚本](Tools/pack_usb.cmd)

### 固件升级

前往 [Hotone 官网](https://www.hotone.com/)，在页面底部的 **Software** 下载适用于 Ampero Mini 的 PC 编辑器。安装后，用 USB 连接设备与电脑，在编辑器的固件升级功能中选择 `Tools/Output/` 中刚生成的 `.bin` 固件包，按提示完成升级。

### 研究里程碑 / Research milestone

`dsp-lab/` 是独立的非商业研究环境，用于验证 Ampero Mini 的 AMP/CAB 算法在
STM32H743 上的原生执行。M1.6.1 的结论、测试、时钟/内存审计和硬件鉴定流程见
[dsp-lab/README.md](dsp-lab/README.md) 与
[dsp-lab/docs/M161_FINAL_REPORT.md](dsp-lab/docs/M161_FINAL_REPORT.md)。该里程碑
尚未在物理硬件上执行，不改变上文的固件构建与打包流程。

`dsp-lab/` is an independent, non-commercial research environment that
validates the Ampero Mini AMP/CAB algorithms for native execution on the
STM32H743. M1.6.1 results, tests, clock/memory audits and the hardware
qualification procedure are in [dsp-lab/README.md](dsp-lab/README.md) and
[dsp-lab/docs/M161_FINAL_REPORT.md](dsp-lab/docs/M161_FINAL_REPORT.md). Physical
hardware execution is still pending; the firmware build and packaging workflow
above is unchanged.

### 许可证与项目声明

源码的使用、修改及分发条件以项目许可证为准。请一并阅读项目声明。[许可证](LICENSE) · [中文声明](DISCLAIMER_CN.md) · [英文声明](DISCLAIMER_EN.md)

## English

### Project overview and source availability

This repository makes the two Keil application projects and the USB firmware packaging tool for Ampero Mini V2.2 available under a source-available license. MainDSP processes audio effects. MainMCU handles device control and the user interface. [MainDSP project](MainDSP/Project/MainDSP.uvprojx) · [MainMCU project](MainMCU/Project/MainMCU.uvprojx)

### Repository layout

```text
./
├── MainDSP/        DSP audio application, with its Keil project in Project/
├── MainMCU/        MCU control application, with the UI in GUI/ and the Keil project in Project/
├── Components/     Effects, drum machine, MIDI, tuner, and USB components
├── Drivers/        Codec, display, storage, and bus drivers
├── SDK/            Device support files, CMSIS, and middleware
├── Tools/          Algorithm conversion and USB firmware packaging tools
│   ├── Bin/        MCU and DSP application images and factory resources
│   └── Output/     Generated USB firmware packages
└── Docs/           SHA-256 checksums for MCU dependencies
```

### Dependencies

Both projects use Keil µVision 5 and Arm Compiler 5.06 update 7. MainMCU uses emWin V5.38 and the tuner library at `Components/Tuner/tunerlib3.lib`. To verify the library, compare its SHA-256 with the `tuner/tunerlib3.lib` entry in the checksum list. [Dependency checksums](Docs/mcu-local-dependencies.sha256)

### One-click USB firmware packaging

After building the `Firmware` target in both projects, double-click `Tools/pack_usb.cmd` on a Windows system with Python 3.8 or later. The script uses the newly built MCU and DSP images and the bundled factory resources to create a USB firmware package in `Tools/Output/`. [Packaging script](Tools/pack_usb.cmd)

### Firmware update

Visit the [Hotone website](https://www.hotone.com/) and select **Software** at the bottom of the page to download the PC editor for Ampero Mini. Install the editor and connect your Ampero Mini to the computer via USB. In the editor, start the firmware update, select the `.bin` package you just generated in `Tools/Output/`, and follow the prompts.

### License and project disclaimer

The project license governs use, modification, and distribution of the source code. Please read it together with the project disclaimer. [License](LICENSE) · [Disclaimer in English](DISCLAIMER_EN.md) · [Disclaimer in Chinese](DISCLAIMER_CN.md)
