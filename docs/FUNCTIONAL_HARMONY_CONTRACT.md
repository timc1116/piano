# 功能和声候选 v1（0.5-B）

只读 analysis.functional_harmony，不修改piece schema或包版本。分析、报告与Agent上下文已接入；0.5-B于2026-10-10验收，包仍0.4.0，v0.5未整体发布。

## 调性门槛

不使用旧music21 key的相关系数，不把任何阈值当正确率。沿每个0.5-A尺度，为每个窗口取前后各最多4个窗口（共最多9个）的新起音证据。相邻起点间隔超过4秒即截断上下文，也不提出跨此间隔的解决关系。使用未来窗口，属于离线分析。窗口尺度与4秒限制未经真实录音校准，慢速演奏可能拒判。

全部24个大小调独立核对，全部记录evaluated_keys、门槛失败原因、音符ID和窗口ID。每个调性都须满足：至少4窗口、5种音级、3种完整匹配和弦根音；至少两次相邻完整V或V7→I/i音级模板关系；调内音级出现占比至少0.75。占比按每个窗口内去重音级累计，不按时值、重复音或音量加权。大调用自然大调；小调用自然与和声小调音级并集，仅作支持集合，不声称八声音阶或覆盖旋律小调。

两次关系是两个窗口边，不是确认的终止；转位、声部和实际听感不参与门槛。C→F重复也可支持F解释，不能为了测试唯一调性而删除该竞争。多个调同时通过时status=multiple_candidates；一个通过为supported_candidate；无通过unknown。selected_key始终null、confirmed=false、confidence=null。这里“可信”仅指允许提出有条件的候选，不等于用户确认或可靠识别。没有新增用户确认调性的写入接口。

不同局部上下文可支持不同调性；不强制全曲一个调，也不将多假设称为已确认转调或复调性。稀疏旋律、调式、缺音和声、单次属主关系可未知；高profile相关性不绕过门槛。

## 条件功能解释

每个通过门槛的调性分别解释该窗口的三个证据视图：新起音、持续音、踏板可能延续。各视图沿用同一新起音调性条件，但和弦证据不同，结果可冲突。不以持续音或踏板视图反过来确认调性。

- secondary_dominant：源为大三或属7/9/11/13候选，下一窗口同视图存在根音低纯五度的大/小三和弦家族候选，其根音/性质匹配该调非主和弦的自然音阶三和弦。排除减三和弦目标，小调另允许和声小调大V目标。target_degree给级数，保留源/目标和弦引用；目标含扩展或额外音时仍保留其条件。没有下一目标、延迟/阻碍解决及次属导七不覆盖。
- borrowed_chord：限定大小/减三与大七/小七/属七/半减七模板；模板音级不全在本调支持集合内，却全在同主音另一自然调式内。不因小调升七而把正常和声小调V误标为借用；其他调式、增六/那不勒斯等未建词汇。
- chromatic_connection：源模板非调内音级与下一模板调内音级相差半音，列from/to音级、方向和两侧音符ID。额外音仍保存但不用于该模板的连接推断。
- tension_resolution：属七家族到主和弦或上述副属目标，列三音向目标根音半音、七音向目标三音下行半音/全音的音级存在证据。

两种连接都只证明音级在窗口证据里出现，不证明同一声部、实际音程方向、实际移动、终止或听觉解决。尚未实现0.5-C的声部配对。尤其踏板视图可能只是旧音残留。

source_chord/target_chord保留symbol、root_pc、quality、fit、模板音级、额外音级、supporting_note_ids、unexplained_note_ids。没有匹配规则的和弦仍完整保留在analysis.harmony，不等于被拒绝或错音。报告每视图最多展示12条并提示其余数量；JSON与Agent上下文保存全部，无排名。父window记录秒级位置、沿用harmony的确认网格位置和next_window_id。

## 不变量与待验证

原事件、来源、网格、标签、锁、意图约束不写回。30项定向测试、完整265项回归与35项实际CLI检查通过；受保护保存参考的完整piece、MIDI字节与源hash不变，重读analysis一致。详见docs/iterations/0.5-B.md及docs/research/functional-harmony/verification.json。真实和声准确率、用户歌曲对应关系与踏板声学均未验证。

## 理论参考与工程选择

2026-10-09读取University of Puget Sound教材：

- [Analyzing Secondary Dominants](https://musictheory.pugetsound.edu/mt21c/AnalyzingSecondaryDominants.html)：以和弦性质、根音五度关系与目标调内和弦作为分析线索。
- [Secondary Dominants in Major and Minor](https://musictheory.pugetsound.edu/mt21c/SecondaryDominantsInMajorAndMinor.html)：大小调副属三和弦与属七和弦及其变化音。
- [Mode Mixture](https://musictheory.pugetsound.edu/mt21c/ModeMixtureSection.html)：同主音大小调借用，含小iv例。

上述参考不提供本项目识别算法或准确率保证。局部9窗口、4秒断开、两次属主、0.75覆盖均为本项目保守工程门槛，未由教材或真实数据验证。扩展属和弦按已有完整模板处理，规则词汇有限。
