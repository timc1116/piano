# v0.6 阶段3检查点（未验收）

2026-10-15：3-C核对声明、quality来源修复和本地Tk/Windows钢琴试听已接入，工程记录见docs/iterations/v0.6-stage3C.md、契约LISTENING_REVIEW_CONTRACT.md。3-A/B/C工程基础已具备；用户听辨、准确率和阶段3整体验收仍待完成。下文“仍待核对/播放器”属于历史。下一实现阶段4真实Provider，需用户选择并本地配置；阶段5仍需完整循环比较与反馈采用。

最新2026-10-14：3-B统一保护与安全导出已工程验证，446项通过40.87秒、两份已有真实归档18项保护检查通过，详见docs/iterations/v0.6-stage3B.md。下文为阶段3早期历史；3-A/3-B已补原件保存、范围与锁、旧入口source及全局MIDI预检。下一3-C独立核对状态和最小统一钢琴试听仍未完成，阶段3整体未验收。

2026-10-14。本轮五小时额度33%开始，收尾21%；忽略周额度，不重置。阶段3未完成，不创建下一接手任务，继续在当前任务恢复。

## 已实现及验证

新增piano_assistant/correction.py及CLI correct：严格version/kind/source/operations字段，完整source_reference绑定，新增/删除/音高起止力度修改，重复ID/无效数值/空理由/无变化拒绝。原件深拷贝，纠错身份和父版本独立，保留踏板及速度；继承普通音锁/既有声部保护和秒选区，删除时清理标注，音高时间变化使标签待重核。操作字段次数可计算，耗时null，人工参考状态not_verified；这些不是人工真实工作量或已审核参考。

correct <piece.json> <plan.json> --out <新目录> 保存新piece、MIDI、比较和重分析，拒绝覆盖目录；失败记录status。计划格式：version="1", kind="transcription_correction", source由constraints.source_reference(piece)生成，operations每项为op(add/update/delete)、note_id、reason；add须set含pitch/start/end/velocity全部，update的set为这些字段的非空子集，delete无set。

midi_io.validate_midi_export预检同轨同音重叠和小于编码tick的音符，correct_file写目录前调用，拒绝不可安全表示内容。此检查尚未统一接入旧export_midi/其他入口，不得称全局同音重叠问题已修复。

测试：第一批纠错/约束/标注96项通过3.72秒。随后完整381项测试378通过、3失败（31.46秒）：新样本缺meter；全局导出拒绝改变了quality/rhythm既有分析契约。补完整样本，并将预检暂限新纠错入口，未删除旧断言；最终纠错/quality/rhythm相关53项通过2.78秒。最终状态没有重跑完整381项，不能写全部通过。测试输出在任务工具记录，未保存独立日志文件。未运行新真实推理/安装/Provider/真实录音修改；保存入口测试为合成数据，不是人工听辨验证。

## 后续必做

1. 托管原音/初始MIDI/不可覆盖版本注册与原子工作头恢复。
2. 新保护契约：Strict/Adjacent/Free、显式跨界授权、片段锁和新增/删除/声部/速度踏板保护，独立校验并统一旧入口。当前annotate仍可改变锁定音角色，旧revise仍不绑定source；不得用于宣称v0.6安全完成。
3. 全局MIDI安全导出迁移：分析应保留可读JSON及明确不可导出原因，不能静默截断，也不能为通过旧测试删除保护。必要时区分分析成功和可试听候选成功。
4. 核对状态独立持久化（当前质量标记仍依赖版本身份），统一钢琴音源试听及可用最小核对界面。
5. 增补声部保护删除、短tick、错源文件级零落盘等负测，实际CLI及真实保存产物核验；全部集成后跑适当回归。
6. 人工真值/第三独立录音/本人来源仍待用户；准确率及纠错工作量门槛正式验收前冻结；阶段4才选择Provider。

不将本次核心开发检查点视为可独立验收的小阶段，不触发新任务交接。包仍0.5.0。

后续更新（2026-10-14）：3-A托管原件/版本恢复已工程验证，最终全套407项通过；见docs/iterations/v0.6-stage3A.md及PROJECT_STORE_CONTRACT.md。本文件上文为前批历史，其余保护/试听事项仍待完成。
