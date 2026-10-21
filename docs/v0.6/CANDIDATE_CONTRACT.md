# 三候选协议与保存（4-B，工程验证完成）

2026-10-18反馈整改：prompt_revision更新为arrangement_judgment_2。在用户要求加花时比较短琶音、经过/邻音、动机回应、句尾连接，要求实际事件形成有目的的形状和落点，不以统一延迟伴奏代替发展；不沿用已撤销的实验音数/音高限制。加花不是固定配额，须保留旋律身份、适配踏板/音区/权限。数据结构、硬校验、context/evidence形状保持不变；不自动放宽范围/声部锁。当前新版音乐效果待试听。

2026-10-18编配改进进行中：新请求prompt_revision=arrangement_judgment_1，composition为arrangement_summary_1，新增arrangement_evidence_1。单调用内比较保留/简化/织体/节奏/音区/和声，明确和声不变的织体改写是有效方向，不按改音数量或复杂度判优。原context形状及响应/保护/保存协议不变，旧请求仍按原证据重放。全unavailable仍为工程failed，可由reason说明建议保留；该状态不是音乐价值裁决。

编配证据复用现有分析：局部密度/音区最多32窗口、全局24窗口、局部音符空隙32、全局段落候选16、与局部有关的动机关系24条（携带两端片段），各自披露total/omitted，关系按两端起点排序后均匀抽样。保留上游搜索覆盖/截断；来源力度和未知置信度计数不代表情绪。密度统计所有音符起音、不是已分离伴奏；微时序不同起音不是节奏复杂度，空隙不是可听静音，片段关系不确认动机身份。无确认网格时不编造拍位，用户意图覆盖已存风格偏好。仅evidence增加字段，避免破坏旧context精确比较。真实效果与A–E评价待阶段记录。

2026-10-18音乐质量整改：新生成请求以evidence.composition的range_summary_1替代旧preview，覆盖允许区间及前后各2秒只读上下文。两尺度和声各最多48窗口、起音组96、连续性线条48、乐句候选32；超限均匀覆盖时间区间，报告total/omitted，保留竞争解释且不确认调性/声部。完整音符及全部保护仍保留。提示phrase_harmony_1按连贯段落考虑和声、落点与时值，允许补充和弦音；ii–V–I按需使用，不以改音数验收。协议/权限/独立校验不变，旧请求及归档仍可重放；内置Provider证据目录增加instructions.txt。真实音乐效果待验证，详见docs/iterations/v0.6-music-quality.md。下文first8为旧请求历史格式。

2026-10-17。两份已有真实录音归档副本均由真实Provider生成三个候选，通过独立校验、MIDI重读及本机GS播放接口验证。用户音乐验收未完成，详细证据见阶段记录。

## 请求与 Provider

`candidates.py` 从同一工作头快照建立请求：完整 source 指纹、项目 revision、随机 request_id、创作意图、所有音符、明确 protection、constraints、annotations、核对状态、问题标记、全局速度/拍号/踏板及绑定该基准的分析预览。无 protection 时拒绝，不默认放开全曲。

只发送白名单音乐数据，不发送 source.path、原始录音、原始资产字节或凭据。分析预览明确限制为每列表前8项、字符串400字符、深度7，不是完整结论。当前最多2000音符、请求/响应各1 MB；超限明确拒绝。指纹覆盖整个请求；响应必须回显 source 与请求指纹。

`candidate_provider.ChatGPTProvider` 使用既有官方套餐授权与账户已验证模型 gpt-6.1-sol，必要时由既有认证模块正常刷新。不重复登录/探测，不读取 Codex 凭据，不自动切换另行计费 API。请求 api.openai.com/v1/responses，store=false、stream=true，仅成功完成事件后解析文本。单次调用，无自动重试；流大小2 MB、总流时间上限300秒，网络读取超时60秒。取消在流事件和事务提交前检查，静默网络等待最多受读取超时限制，不承诺瞬时取消。

官方依据：[套餐推理](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)、[预览限制](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)。本阶段未改账户或授权范围。

## 响应与独立检查

固定按 Conservative、Balanced、Experimental 返回三个槽。每槽包含 strategy/status/reason/groups；status为proposed或unavailable，后者必须无修改组并说明原因。

每候选最多8组、128操作，每组id/reason/operations。操作只允许 add/update/delete、note_id、reason 和 add/update 的 set；set仅pitch/start/end/velocity。单个ID只能操作一次，新增ID不得重复。组内不可拆分；枚举所有非空组组合，独立检查保护及MIDI安全。音乐上的依赖仍由模型声明，程序不能证明拆分后更好听。

复用经过保护检查的音符修改核心，创作 origin=creative_modification，力度来源ai_proposal，并保存独立creative_edit和candidate计划，不能记成人工转录纠错。初始原件不变；范围前后边界、跨界快照、三模式全部锁、全局tempo/pedal、核对声明、问题标记由 validate_transition 再次检查。内容变化使旧核对声明/问题标记失效，不能伪造新的确认。

按固定120BPM/960PPQ编码后的实际事件检查无变化和重复音乐；仅换ID/说明，或不足一个tick的变化不能凑数。音符合法性、同音重叠、短tick均拒绝。导出后独立重读音符/CC64。重读成功不等于设备播放或用户音乐认可。

完整信封无效直接失败；槽内错误或无空间单独记录rejected/unavailable，其他有效候选可保存。全部三个有效且相互不同才status=complete；不足三个为partial/failed，不能报告三候选成功。说明由模型生成，实际before/after和超出原选区标记由本地compare计算。

## 项目事务、重放与恢复

`candidate_store.py` 在旧SQLite项目中按需事务创建candidate_batches表。请求/响应/白名单调用信息（实际模型、请求模型、用量、耗时）/校验结果一起保存；成功候选为kind=candidate版本，均以同一基准为父，不串行叠加。

登记生成会递增revision，并记录generate历史，但previous/current均为原工作头。提交前再次检查revision和source，拒绝网络等待期间编辑以及A→B→A。失败回滚整个事务；原始四资产不变。取消/超时的请求和完成的响应证据可留在独立输出目录，不伪装成已登记成功候选。

打开项目时验证批次哈希、请求/响应绑定、全部组组合、候选计划重放、MIDI字节重建、批次与generate历史一一对应；禁止未登记候选及候选进入工作头。旧项目没有新表时仍可离线打开。普通历史恢复保留候选分支；候选不能借“恢复历史”采用，显式采用留阶段5。

调用记录是本地审计信息，不是远程签名证明；外部恶意改写SQLite不属防篡改安全边界。离线导入强制标manual_offline，不能冒充真实调用。

## 使用

先在核对窗口保存范围，再用project-open读取revision。日常首次生成当前仍是CLI，图形化生成、完整A/B循环、采用/反馈再生成留阶段5。`review-ui`版本列表可查看candidate-版本、音符图、实际修改说明，沿用同一GS钢琴试听并导出。

```powershell
.venv/Scripts/python.exe -m piano_assistant project-generate <项目.piano> --expected-revision <最新整数> --intent "保留动机，优化伴奏连接" --out <新的证据目录>
.venv/Scripts/python.exe -m piano_assistant project-candidates <项目.piano>
.venv/Scripts/python.exe -m piano_assistant review-ui <项目.piano>
```

本机需要代理时显式传--proxy，不改系统代理、不硬编码代理。生成会把上述音乐数据发送至OpenAI，并使用已授权ChatGPT套餐额度；原始录音不会上传。

离线协议入口：project-candidate-request输出请求文件；project-candidate-import接收项目/request/response及expected-revision，强制manual_offline。两个入口均不会联网。project-export --version可导出候选到新目录。

阶段记录见docs/iterations/v0.6-stage4B.md；真实作品试验仅使用归档副本，不能当用户人工校正或音乐验收。

2026-10-21 R2：新请求只读composition证据为arrangement_summary_2。各harmony view的candidate_refs引用reference_tables.chord_candidates零基索引；motif_relationships的from_ref/to_ref引用motif_fragments。仅共享完整内容相同的对象，不删除任何原候选/顺序/不确定性，不新增采样；表内semantics随请求发送。context与协议版本1不变，旧档按其原证据和指纹重放，不自动迁移。详见docs/iterations/v0.6-arrangement-R2.md。
