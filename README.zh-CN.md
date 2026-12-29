# PCB Assist

![适用于 KiCad 的 PCB Assist](assets/pcb-assist-banner.jpg)

[English](README.md) · [Русский](README.ru.md) · [Deutsch](README.de.md) · **简体中文** · **[在线互动演示](https://icelord75.github.io/pcb_assist/?lang=zh)**

[![Windows 安装版](https://img.shields.io/badge/Windows%20%E5%AE%89%E8%A3%85%E7%89%88-1261a0?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Setup.exe) [![便携 ZIP](https://img.shields.io/badge/%E4%BE%BF%E6%90%BA%20ZIP-325577?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Portable.zip) [![Linux](https://img.shields.io/badge/Linux-087e68?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Linux.tar.gz) [![预告片 1:30](https://img.shields.io/badge/%E9%A2%84%E5%91%8A%E7%89%87%201%3A30-b73736?style=for-the-badge)](video-guide/trailers/zh-Hans.mp4)

0.2.0 安装包支持俄语、英语、德语和简体中文 · [SHA-256](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/SHA256SUMS.txt)

[![v0.2.0](https://img.shields.io/badge/release-v0.2.0-16836f)](https://github.com/icelord75/pcb_assist/releases/tag/v0.2.0) [![Downloads](https://img.shields.io/github/downloads/icelord75/pcb_assist/total)](https://github.com/icelord75/pcb_assist/releases)

[![GPL-3.0-only](https://img.shields.io/badge/Code-GPLv3-blue)](LICENSE)
[![CC BY 4.0](https://img.shields.io/badge/Docs-CC_BY_4.0-00897b)](LICENSE-CC-BY-4.0.txt)
![Python 3](https://img.shields.io/badge/Python-3-3776AB)
![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C)
![KiCad 10](https://img.shields.io/badge/KiCad-10-314CB0)
![Linux](https://img.shields.io/badge/Platform-Linux-555555)
![Windows x64](https://img.shields.io/badge/Platform-Windows_x64-0078D4)
![RU / EN / DE / ZH](https://img.shields.io/badge/Language-RU%20%2F%20EN%20%2F%20DE%20%2F%20ZH-6758A5)

[桌面版指南](docs/GUI.md#english) · [对比测试](docs/BENCHMARKS.md) · [实验性布线](docs/DETOUR.md) · [开发计划](ROADMAP.md) · [九块板的测试结果](docs/REGRESSION.md#девять-плат--nine-boards)

**[YouTube 视频教程](https://www.youtube.com/playlist?list=PLPI3tn-B4AdE)** · 18 章，41 分钟 · [Русский](https://youtu.be/7cOzL9xGvRI) · [English](https://youtu.be/qaHU3awlMLg) · [Deutsch](https://youtu.be/5PxOMhJqsL0) · [简体中文](https://youtu.be/lwwNzAFbDik)

**PCB Assist** 可在 Linux 和 Windows x64 上为 KiCad 10 的 **2、4、6、8 层板**布局布线。可以直接打开已保存的电路板，也可从 KiCad 插件启动。每次运行都在副本上操作，并生成可离线查看的 HTML 报告。

- **从向导开始。** 固定连接器，允许移动和旋转合适的贴片元件，用热力图定位拥堵区域。
- **比较布线方案。** 实时观察走线或[并行测试多个随机种子](docs/GUI.md#parallel-seed-race)。先检查连通性、DRC 和原理图一致性，再比较过孔数、线长和拐点数。
- **准备生产和装配。** 在 3D 视图中检查装配间隙，[核对工厂规则并导出 Gerber X2 和 Excellon 文件](docs/FAB_PROFILES.md#english)，再按[离线焊接助手](soldering/README.md)的提示逐个焊接元件。

![Pro v0.6 元件布局与布线前后对比](docs/screenshots/pro-tour.gif)

*Pro v0.6 局部演示。元件按保存的位置显示，滑块对比锁定的铜箔和最终布线。[查看静态图](docs/screenshots/pro-en.png)。*

## 快速上手

**v0.2.0** · [Windows 安装程序](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Setup.exe) · [便携版 ZIP](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Portable.zip) · [Linux](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Linux.tar.gz) · [SHA-256](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/SHA256SUMS.txt)

### Windows 10/11 x64

请先安装 KiCad 10 x64，再任选一个软件包。两个版本均未进行数字签名。

- **便携版 ZIP** 完整解压后运行 `PCB Assist.exe`。
- **安装版** 可选装 KiCad 插件。重启 PCB 编辑器并保存电路板。选择 **工具 → 外部插件 → PCB Assist** 打开上次保存的版本。

[Windows 安装与故障排查](docs/WINDOWS.md#english) · [Windows 11 测试](https://github.com/icelord75/pcb_assist/actions/runs/50626003590)

### Linux

解压 Linux 压缩包，在 `PCB-Assist-0.2.0` 中运行 `python3 -B tools/install.py`，无需 sudo。用 `~/.local/bin/pcb-assist` 启动。[依赖与插件设置](docs/GUI.md#english)。从源码运行请参考下方命令。

Python 必须能导入 KiCad 的 `pcbnew` 模块。桌面界面需要支持 `QProcess.UnixProcessFlag.CreateNewSession` 的 PyQt6（已在 6.10 上测试）。内置布线器需要支持 C++17 的 g++。只有选用 Freerouting 时才需要 Java。

```bash
git clone https://github.com/icelord75/pcb_assist.git
cd pcb_assist
kicad-cli version
python3 -c 'import pcbnew, PyQt6.QtWidgets'
g++ --version
python3 -B gui.py
```

界面支持四种语言。启动后会显示一块带圆角和开槽的分压器示例板。选择语言，保留布局和旋转，启用焊盘出线检查与布线，点击运行。滚轮缩放，拖动平移，双击显示全板。KiCad 消息和部分报告保留原语言。

在仓库根目录运行以下命令即可对双层板布线，无需图形界面。每次使用新的输出目录。

```bash
python3 -B grid2.py examples/divider/divider.kicad_pcb runs/divider --seed 7
```

用浏览器打开 `runs/divider/report/index.html`。使用自己的项目时，将已保存的电路板、原理图、项目设置、规则和库放在一起。单独检查外部库路径和层次原理图。

### 适用于 Codex 和 Claude Code 的 MCP

Linux 下可通过本地 stdio 检查保存的电路板，运行 DRC 和 DFM，并用 Grid 2 为双层板副本布线。从 PyPI 安装 `pcb-assist-mcp`，直接连接或使用 PCB Assist 插件。[设置指南](docs/MCP.md) · [PyPI](https://pypi.org/project/pcb-assist-mcp/) · [MCP 注册表](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.icelord75%2Fpcb-assist/versions/0.1.0)

## 从启动到电源检查

![已完成布线的四层 P13Live Pro v0.6](docs/screenshots/pro-en.png)

*Pro v0.6 局部放大图。当前检查的是已保存的结果，种子值用于下次搜索。*

**布线向导。** 打开电路板并启动向导。示例选用汽车电子预设，在两个副本上比较布线，保留 Pro v0.6 上锁定的 222 个铜箔对象。

启用功能模块视图，区分电源、USB、模拟和数字电路。在 **比较 → A/B 滑块** 中拖动分隔线对比两种布局。

![新手模式下的汽车电子预设和两个方案](docs/screenshots/wizard-en.png)

<details>
<summary>查看按颜色区分的功能模块</summary>

![功能模块分色图](docs/screenshots/blocks-en.png)

</details>

**哪里容易拥堵？** 在向导中打开地图。J3 附近的预计布线需求达到可用面积的 147%。选中表格行可定位相关网络和元件。布线器仍有可能找到绕行路径。

![J3 附近的拥堵区域](docs/screenshots/channels-en.png)

**哪些网络需要宽走线？** 在向导中点击 **重要网络…**。程序列出可能承载较大电流的网络并询问电流，按 IPC-2221 计算宽度，在报告中指出最薄弱的走线。Grid 2 布线时为该宽度预留空间。四层板请在布线后用 **电源…** 窗口加宽。

![P13Live Pro v0.6 的重要网络、电流与计算宽度](docs/screenshots/important-en.png)

**换个位置会更好吗？** **重新排列元件…** 为已完成的双层板元件寻找新位置，重新布线并对比结果。绿色数字优于原板。此功能为实验性。

![原板与两个新方案的对比](docs/screenshots/rearrange-en.png)

**电流集中在哪里？** 布线后打开 **电源 → DC**。测试负载为 100 mA 时，L2.2 到 U2.8 的估算压降为 9.42 mV。颜色表示 In2.Cu 上 +3V3 铺铜的电流密度。铜温由用户指定。

启用 **电流流向 ▶**。白点沿计算出的电流方向移动，速度仅作示意。

![+3V3 铺铜内的电流方向](docs/screenshots/flow.gif)

![35 µm 厚铜箔中的电流密度](docs/screenshots/current-en.png)

[直流分析](docs/GUI.md#dc)计入已填充的铺铜区域，使用 NumPy，大型网络还会使用 SciPy 或 SuiteSparse UMFPACK。

## 3D 装配检查

旋转组件，检查与外壳支柱的间隙，在叠层剖面中查看过孔。缺少模型的元件会用带标记的替代体显示，其碰撞检查结果仅供参考。

[![外壳检查](docs/screenshots/3d-enclosure-en.png)](docs/GUI.md#3d-assembly-and-stack-section)

## 功能

- [实时布线](docs/GUI.md#live-routing)显示走线生成过程。[iCESIO 录像](docs/screenshots/live-icesio.gif)
- **布局。** 固定连接器等元件，通过 JSON 配置指定可移动元件、旋转角度、允许区域和目标距离。确定位置前先检查焊盘能否出线。
- [试布线与重新布局](docs/GUI.md#adaptive-placement)检测路径冲突，尝试移动或旋转允许调整的贴片元件，再重复单次布线或多种子竞赛。
- **[贴片与通孔元件布局](docs/THT.md#zh)。** 将可移动元件放在板框外，预览建议位置，对比 Compact、Grid 和 Balanced 三种布局，再确认本次运行采用的方案。通孔元件（THT）保留原安装面，并在电路板两面预留空间。
- **[经布线验证的 DIP 布局](docs/ROUTE-PLACEMENT.md#local-improvement-of-a-routed-board)（实验功能，说明为英文）。** 在已布线的双层或四层板副本上移动、互换 DIP 元件或整组平移。只有过孔数、长度或拐角减少且 KiCad 未报告新问题时才保留改动。可在向导中回放各次尝试。
- **[重新排列元件](docs/GUI.md#rearrange)（实验功能）。** 程序为已完成的双层板元件寻找新位置，最多布线四个方案，并与原板对比。只有走线不变长、过孔和错误不增加时才会推荐新方案。为宽走线载流而增加的过孔单独计算。
- **[重要网络](docs/GUI.md#important-nets)。** 布线前填写电源和负载的电流，程序会计算走线宽度，在双层板上预留空间，并在报告中指出每个网络最薄弱的走线。
- [区域重新布线](docs/GUI.md#area-routing)适用于双层和四层板。框选区域后，跨边界线段整段保留，保存后检查框外铺铜。
- [差分对布线](docs/GUI.md#diff-pair)在同层连接两个未布通的网络，限制间距、长度差和耦合比例。
- [回流路径与缝合过孔](docs/GUI.md#ground)检查换层处的接地过孔，在经过检查的副本上连接重叠的地平面。
- [布线优先级与串扰](docs/GUI.md#priority)让指定网络最先或最后布线，按长度和间距检查相邻平行线段。
- [拉直走线](docs/GUI.md#straighten)可处理整板副本、矩形区域或单个网络，保持过孔位置不变。
- [布局对比](docs/GUI.md#layout-comparison)同步显示两块板并突出显示变化。点击走线、焊盘或过孔选择网络。
- [信号检查](docs/GUI.md#signals)定位靠近敏感网络的数字走线，检查相邻地平面的缺口。
- [电源走线](docs/GUI.md#power-widths)按网络查找窄段，在双层或四层板副本上加宽符合条件的线段。
- [电源去耦](docs/GUI.md#decoupling)检查原理图中的电源引脚，放置可移动电容，对比焊盘间距、实际线长和过孔数。
- [机械约束](docs/GUI.md#mechanics)可绘制禁布区、预留插接空间，并将可移动的贴片连接器朝向便于插拔的板边。
- [焊接助手](docs/GUI.md#solder-export)将已保存的原板或结果导出为独立焊接指南和电路板配置。[离线示例](soldering/README.md)
- **布线。** 六层和八层板需先选择内部信号层并核对平面层分配，仅支持通孔。Grid 2 在两个铜层布线，包括地线。Grid 4 将 In1.Cu 用作地平面，在 F.Cu、In2.Cu 和 B.Cu 布线。两者均采用 0.05 mm 网格，按 Edge.Cuts 解析板框、圆弧和内部挖空。
- **复核。** 中间结果可能仍有冲突。请对比布线前后结果，检查未连接项、DRC 和原理图一致性。生产前还要核对供电、回流、长度匹配、间距和机械结构。
- **Grid 2 实验功能。** [单次运行和种子竞赛](docs/GUI.md#contact-windows)支持保护共享接触窗口，并在过孔数量限制内尝试修复局部间距问题。[命令和限制](docs/DETOUR.md)

## 与其他布线器对比

每块板固定布局，以下为各布线器单次运行的结果。重新铺铜后统计 **未连接数 / DRC 错误总数**。原理图差异单独统计。两块板起初分别有 111 和 320 条未连接项。

| 布线器 | iCESIO V2 · 2 层 | P13Live Pro v0.6 · 4 层 |
|---|---:|---:|
| PCB Assist | **0 / 224** | **0 / 0** |
| Freerouting 2.6.0 | 30 / 233 | 68 / 18 |
| FastRoute 0.2.0 | 33 / 231 | 28 / 199 |
| KiCadRoutingTools 0.24.18 · 中间结果 | 19 / 339 | 300 / 0 |

iCESIO 原有 226 个 DRC 错误和 236 项原理图差异，Pro 的初始 DRC 错误为零。PCB Assist 使用了项目专用布线提示。各程序的时间限制不同，Freerouting 在 Pro 上只有一轮生成了可用结果。**全部布通仍需进行生产前检查。** [测试条件与布局对比](docs/BENCHMARKS.md) · [布线数据](docs/routing.csv)

## iCESIO 补充实验

后续测试修正了项目并保护 LCD 和键盘的接触窗口。种子 7 布线并平滑后，安装孔附近新增一处间距错误。实验性命令行工具将 SCL 绕到另一面，增加一个过孔。最终有 **98 个过孔、0 条未连接项、0 项原理图差异**。原有两处板边错误和一个封装库警告仍然存在。

仓库提供[教学示例板](examples/)，两块对比板仅提供截图。另有俄语版 [JSON 参数参考](docs/REFERENCE.md)和 [KiCad 项目入门指南](docs/GETTING_STARTED.md)。

## 测试

```bash
python3 -B -m pytest -q -rs -p no:cacheprovider
```

部分测试需要 KiCad 标准封装库。缺少外部测试板文件时，相关测试会跳过。

## 许可证

Copyright © 2026 icelord75.

- **源代码**（含指南中的代码示例）采用 [GNU GPL 第 3 版](LICENSE)（`GPL-3.0-only`）。
- **文档和截图**采用 [CC BY 4.0](LICENSE-CC-BY-4.0.txt)。分享时请注明 [PCB Assist 作者 icelord75](https://github.com/icelord75/pcb_assist)，附上[许可证链接](https://creativecommons.org/licenses/by/4.0/)并标明改动。

## 项目结构

从仓库根目录运行 `gui.py`、`assist.py`、`grid2.py`（双层）或 `grid.py`（四、六、八层）。其他命令需加 `src/` 前缀，如 `python3 -B src/compare.py --help`。相对路径以当前工作目录为准。

- [src](src/) 包含 Python 模块和辅助命令，[native](native/) 包含 C++ 源文件和头文件。
- [assets](assets/) 包含图标、报告模板和工厂配置。
- [tests](tests/)、[examples](examples/) 和 [docs](docs/) 分别存放测试、示例项目和文档。Git 忽略本地运行结果和备份。
