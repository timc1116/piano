# 指法 F1-A 数据审计

## 现有数据

- `annotations.py` 已有独立 role/hand 与 unknown/candidate/user_confirmed；只有逐音 user_confirmed hand 可作为指法前提。
- `notation_voices.py` 提供完整、用户确认的音乐声部与手别一致性；技术 MusicXML voice 号只由它派生。
- 音符具有稳定 ID、pitch/start/end/velocity，可确定攻击组、时间重叠和描述性半音跨度。
- `voicing_search.py` 的 range/span/spacing/motion/leap 是和弦排列工程代价；`revision.playability=not_verified` 明确不是指法或可奏性证据。
- 项目此前没有独立 fingering 字段、确认事务、候选协议或失效规则；搜索未发现可被安全复用为指法确认的数据。

## 决策

新增独立 `fingerings` 用户确认模型和 `fingering_candidates` 只读候选，不扩展 hand、role、notation voice 或排列 voice_ids 的语义。候选只消除 F1-A 简化表示中的明确冲突，所有跨度均保持描述性。任何真实演奏适用性仍需后续演奏者资料、人工确认和真实曲目验证。
