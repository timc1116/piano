# 高潮编配质量修复 R1

2026-11-01。实现与对照已完成；音乐验收未完成。本轮不创建新任务，不发布/部署。

## 已核实的问题与授权

用户评价旧版“音色假、旋律不搭像乱加、没有把高潮推起来”。旧生成器/26音/93CC11/原录音+GeneralUser的审计事实仍成立。未把问题归咎于未经验证的模型/音源瓶颈。

用户进一步明确不确认和声骨架，只授权原曲约33秒顶点的短段候选试听，要求只做弦乐和声支撑，不确定少写/留白，保持原钢琴，试听后再决定是否延后35.2秒。该原话保存在实际计划review.evidence；状态`provisional_audition` / `candidate`，不是`user_confirmed`。

## 实施

新`climax_phrase.py`读取真实的先验乐句计划；整句动态规划选择有限音域内的和声配置，保持共同音，减少无目的移动与钢琴持续音碰撞；在候选和声及实测主要释音时段内校验，不把起音符合和弦视为全部质量。新结果只有1条弦乐5音，构思为单音铺垫→E4跨C#m/F#7长线→32.96秒D#4+B4展开→D#4轻收。不做副旋律，不增加其他乐器，不根据密度认定情绪。5音不是音乐质量指标。

旧生成器不改写或删除；新版本再生成会走文档内计划，保留旧编辑版本。UI复用既有后台、卷帘、撤销、试听和导出；新增载入计划入口，来源/选区不匹配明确拒绝。渲染器支持冻结旧版RMS校准结果，B/C共用同一SoundFont、同一干声设置与固定轨道增益，再用LUFS匹配成品响度。无新增依赖、模型、音源下载，无外传/付费调用。

文件清单和详细算法、候选和声/乐句/顶点、测量方法见`docs/CLIMAX_REPAIR_R1.md`。

## 实测

- 原交付整目录复制到`work/climax-repair-R1/baseline`，旧JSON hash仍为`3e43804e5aebe2ee3916faa04d1dd6bb0cbc9a1492fe3e398cc98f7ca4d3fad8`，原文件和工程不覆盖。
- 预置实验：velocity80比40的持续RMS高10.48dB，CC11 100比40高15.90dB；pitch64/velocity60释音到−20dB约0.35秒、−60dB约1.69秒。CC72变化PCM相同，故不用；CC1改变波形但没有证明真实动态层，不用；100ms重叠提高峰值，不能视为legato，故不盲目重叠。无更换音源建议。
- 生成计划先保存，输出包含相同计划/hash。原钢琴287音与tempo/CC/踏板/弯音消息保留；新轨MIDI回读误差小于2ms。按同计划再生成音符/表情相同（随机版本身份除外）。
- 四个WAV均44.1kHz双声道、1,124,550帧，25.5秒；起点为原曲22秒。A/B/C的最终integrated LUFS均−20.00，true peak−7.09/−7.01/−7.10dBTP。D不另归一化，保留在C中的实际混音音量。无满幅削波，未做主观听验。
- 新专项加旧UI回归：47 passed，结果`work/climax-repair-R1/final-focused-tests-fixed.xml`。曾因新增按钮同排导致英文窗口宽度压缩：46通过/1失败；分成独立一行后复验通过。
- 全项目`python -m pytest -q tests -k "not dpapi_and_vault"`：936 passed、1 deselected，67.86秒，`work/climax-repair-R1/all-tests.xml`。未接触真实凭据。compileall和git diff --check通过（仅既有换行警告）。

## 当前交付及停止线

`work/climax-repair-R1/audition/`：A-original-piano.wav、B-old-strings.wav、C-phrase-strings.wav、D-new-strings-solo.wav、new-strings.mid、new-strings.climax.json、phrase-plan.json、comparison.json、verification.json。

仍未解决/验证：候选和声是否合适、旋律身份、真实节拍/小节与乐句边界、顶点是否有效、声部是否太保守、SoundFont是否主导“假”的听感。当前没有证据证明换音源就能修复这些问题。先等待本段B/C/D听验反馈，不自动再生成、不扩展乐器、不换模型；如仍无改善，按具体反馈区分和声/乐句时机、支撑强度与音源表达问题，再决定下一步。不要把技术测试通过记为音乐通过。
