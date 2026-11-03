# S0 检查命令与范围

工作目录统一为 `C:/Users/29227/Desktop/piano`。2026-11-02，现有 `.venv/Scripts/python.exe`，未安装任何包。

## 阅读／清单

实际执行 `Get-Content` 读取 MEMORY、AGENTS、HANDOFF、附件 START_HERE/UPGRADE_PLAN、计划必读文件和报告列出的源文件、测试文件、实验 JSON、阶段记录；使用 `rg --files` 枚举项目与附件，`rg -n` 定位函数与分派。

```powershell
git status --short
git log -1 --format='%H %s'
git -C work/external/ACE-Step-1.5 rev-parse HEAD
git -C work/external/ACE-Step-1.5 status --porcelain
rg -n -i 'lego|acestep-v15-base' piano_assistant scripts tests
rg -n '^(class |def |    def )' piano_assistant/climax_midi.py piano_assistant/climax.py piano_assistant/time_grid.py piano_assistant/playback.py piano_assistant/musicxml_io.py
rg -n 'Base|lego|acestep-v15|torch|device|task_type' scripts -g 'run_acestep*.py'
```

早期将 glob 直接写为 `scripts/run_acestep* tests/test*`，Windows rg 返回路径语法错误；改用目录＋`-g` 后检查完成。尝试读取 `tests/conftest.py` 时发现不存在，后检查测试文件自己的 fixture。这两项是检查命令问题，不是产品测试失败。首次 MEMORY 长输出被截断，后续读取了记忆规则、最新状态、相关历史段和源证据；不声称完整精读所有历史文字。

## 复制与静态验证

通过 PowerShell here-string 管道给既有 Python 执行一次性审计（未写应用脚本）：确认真实源码存在、目标目录不存在；`shutil.copytree` 复制计划子树，`copy2` 保存包根两个 txt。逐文件 SHA256 相等才写 `import-manifest.json`。保存 242 个源码/脚本/测试/requirements/AGENTS/pytest.ini 文件初始 hash、git status、旧 HANDOFF。

另一段一次性 Python 对 `piano_assistant/ scripts/ tests/` 的所有 225 个 .py 使用 `ast.parse`，并解析指定实验 JSON 与历史 testsuite XML 属性；使用 `importlib.util.find_spec` 查询主环境包是否可发现，不 import torch。结果 `static-audit.json`。

## 实际本轮测试命令

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
.\.venv\Scripts\python.exe -m pytest tests/test_time_grid.py tests/test_midi_output.py -q -p no:cacheprovider --basetemp=docs/ai-arrangement-plan/evidence/s0-pytest-temp --junitxml=docs/ai-arrangement-plan/evidence/s0-interface-tests.xml *> docs/ai-arrangement-plan/evidence/s0-interface-tests.txt
```

退出码 0，38 passed in 3.56s。`s0-pytest-temp/` 是此轮合成 fixture/CLI 输出，不是模型音乐；保留供检查。这里是已执行命令记录，复跑应换新的 basetemp 和报告文件，避免覆盖证据。未运行 RuleClimaxGenerator、旧模型 runner 或 Provider。

## 已有 MIDI 读回检查

一次性 Python 读取 `work/TM1-audition/B-old-RP1.1.climax.json` 与同名 `.mid`：

1. `validate_document(doc)`；`read_midi(source_bytes(doc))`；内存 `export_bytes(doc)`。
2. 比较源/输出 PPQ，以及原轨每个 `msg.dict()` 与输出前 N 轨逐项一致。
3. `import_arranged_midi(existing_path)` 验证原 bytes 和新增音符数。
4. 对 0、end_tick、tempo tick 及相邻 tick 做 `clock.to_tick(clock.to_seconds(t)) == t`。
5. 深复制旧 document，用 `edit_document` 在内存修改一个既有新增音力度；验证原 doc 和 source bytes 不变；非法 pitch=128 必须 ValueError。
6. 写检查报告，不写新音乐/MIDI，不保存项目修订，不渲染或试听。

记录 `existing-midi-check.json`；输入文件 SHA256 附于报告。

## 最终审计

逐项重算 protected-files-before 中的 242 个文件 hash 并复核路径集合；验证所有 22 份导入文件仍在，除明确更新的 CURRENT_STATE/DECISIONS 外 hash 与原包一致；解析当前 JSON、核对 S0=passed/T1=pending/顶层 awaiting_user、交接及提示存在，核对两份交接快照一致。结果 `s0-final-verification.json`。

系统共享额度读取仅得到周窗口使用 34%，五小时窗口不可用，未使用重置券；不将缺失值写成额度充足或为零。
