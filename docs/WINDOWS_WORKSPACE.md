# Windows 钢琴工作区

## 首次启动

使用 64 位 CPython 3.9，在克隆目录双击 `安装或修复钢琴创作助手.vbs`，安装基础环境与 Qt Quick。安装阶段需要取得锁定版本的依赖。也可在已有基础环境中运行：

```powershell
.\scripts\install-workspace-runtime.ps1 -Python .\.venv\Scripts\python.exe
.\.venv\Scripts\python.exe .\scripts\run_workspace.py --check-runtime
```

打开根目录的 `Piano 钢琴工作区.vbs`。旧 Qt 工作区可用 `scripts/run_workspace.py --legacy`，旧 Tk 入口为 `启动钢琴创作助手.vbs`。

## 原曲和修改版的谱件

在「成品与乐谱」生成原曲钢琴全曲草稿，程序优先把当前演奏 MIDI 交给本地 DuET。有效谱的逐音高起音计数与输入不同，状态会列出差异并保留该谱。人工拍号、已确认手别、声部和局部审核沿用已编辑的结果。制谱期间保留原录音和演奏 MIDI。

修改版需要先关联当前候选自己的独立 Keyboard 音频与转录数据。候选乐谱台保留总谱、独立钢琴谱、对齐钢琴分谱和其他乐器分谱，谱件不回退到旧版。独立钢琴谱保留 DuET 自己的节拍；对齐谱使用共同拍点。DuET 处理的是已转录的音符，不负责分轨或识别乐器。状态会注明无法生成或对齐的谱件。原曲草稿的基础制谱回退不变。

乐谱台默认以整页模式显示单张谱页，底部可翻页、适应宽度或缩放。左栏用于选择版本、谱件、记谱方式及导出，亦可收起。

通过 API 取回的新候选按项目续编「修改版 1」「修改版 2」等。重复取回按后台歌曲 ID 识别，保留工程中已有的名称和自定义名称。

## 配置离线 DuET

在单独的 Python 3.11+ 环境安装 [DuET 官方推理程序](https://github.com/wei-zeng98/DuET) 及其依赖。将 [官方模型](https://huggingface.co/Wayne42/DuET) 的 `config.json` 和 `model.safetensors` 放入同一目录。适配器核验的权重 SHA-256 为 `89e07104358ca55ed3c8048c3d83b224c28e4ee0aa59e76a0ab0a9189ad114e0`。模型文件与推理环境由使用者在本机管理。

在启动工作区的 PowerShell 中指定实际路径，以下盘符和目录仅作示例：

```powershell
$env:PIANO_DUET_PYTHON = 'D:\DuET-env\Scripts\python.exe'
$env:PIANO_DUET_MODEL = 'D:\models\DuET'
.\.venv\Scripts\python.exe .\scripts\run_workspace.py
```

双击启动器的用户也可以将这两项设为 Windows 用户环境变量，或在克隆根目录创建 `.piano-local/duet.json`，以 `python`、`model` 两个字段填写绝对路径。推理使用 CPU 和离线模式。DuET 专用预览支持在该环境安装 `verovio==6.4.1` 和 `resvg-py==0.5.0`，可用 `PIANO_DUET_FONT` 指向本地 Leipzig 字体。Windows 安装或修复会同时安装备用的 Verovio 排版组件；不装 MuseScore 也可在软件中预览五线谱和导出 MusicXML。MuseScore 3 可选，用于谱面音频试听及对齐谱 MIDI 转换；非默认安装位置用 `PIANO_MUSESCORE` 指向可执行文件。

## 其他外部依赖与本地数据

- 录音转写使用 Basic Pitch，Transkun 需要独立运行环境。FluidSynth 音色试听需要本地可执行文件及已获许可的 SoundFont，可分别用 `PIANO_FLUIDSYNTH`、`PIANO_SOUNDFONT` 配置。
- 在线 Cover 和分轨需要服务商账号、凭据及界面中的费用确认。已有本地候选、谱件和工程可离线使用。
- 作品专用审核可用 `PIANO_PHRASE_REVIEW` 指向本地 JSON。只有来源与当前版本匹配才使用该作品的记录。全新克隆直接进入通用手动审核。旧订单映射可以通过 `PIANO_COVER_PROFILES` 指向私有 JSON；普通工程使用自身录音和订单回执。
