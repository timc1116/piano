# 0.2-C 后端统一对比

运行状态：complete

合成夹具使用加法谐波音色，不是真实钢琴。起音容差 50 ms、音高容差 50 cents；一对一匹配。
音符结束和踏板没有可比较的真实标注，指标留空。真实录音没有参考 MIDI，不报告准确率。

耗时为每项独立 CLI 进程的墙钟时间，包括加载模型、解码、推理、分析和导出。不是纯模型计时；未控制系统后台负载。

| 样本 | 后端 | 状态 | 音符数 | 起音精确率 | 起音召回率 | 起音 F1 | 秒 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| single_melody | basic-pitch | passed | 12 | 1.000 | 1.000 | 1.000 | 9.789 |
| single_melody | transkun | passed | 11 | 1.000 | 0.917 | 0.957 | 36.619 |
| block_chords | basic-pitch | passed | 30 | 0.533 | 1.000 | 0.696 | 9.059 |
| block_chords | transkun | passed | 15 | 1.000 | 0.938 | 0.968 | 38.714 |
| arpeggios | basic-pitch | passed | 37 | 0.432 | 1.000 | 0.604 | 8.836 |
| arpeggios | transkun | passed | 16 | 1.000 | 1.000 | 1.000 | 36.664 |
| melody_accompaniment | basic-pitch | passed | 20 | 0.800 | 1.000 | 0.889 | 8.409 |
| melody_accompaniment | transkun | passed | 15 | 1.000 | 0.938 | 0.968 | 37.292 |
| pedal_like_decay | basic-pitch | passed | 33 | 0.485 | 1.000 | 0.653 | 9.271 |
| pedal_like_decay | transkun | passed | 12 | 1.000 | 0.750 | 0.857 | 38.673 |
| rubato | basic-pitch | passed | 15 | 0.800 | 1.000 | 0.889 | 8.72 |
| rubato | transkun | passed | 12 | 1.000 | 1.000 | 1.000 | 36.477 |
| extended_chords | basic-pitch | passed | 25 | 0.760 | 0.950 | 0.844 | 9.565 |
| extended_chords | transkun | passed | 19 | 1.000 | 0.950 | 0.974 | 37.557 |
| noise_added | basic-pitch | passed | 17 | 0.941 | 1.000 | 0.970 | 8.784 |
| noise_added | transkun | passed | 16 | 1.000 | 1.000 | 1.000 | 35.962 |
| intentional_altered_note | basic-pitch | passed | 12 | 1.000 | 1.000 | 1.000 | 8.427 |
| intentional_altered_note | transkun | passed | 12 | 1.000 | 1.000 | 1.000 | 36.64 |
| incomplete_idea | basic-pitch | passed | 6 | 1.000 | 1.000 | 1.000 | 9.036 |
| incomplete_idea | transkun | passed | 5 | 1.000 | 0.833 | 0.909 | 36.35 |
| real_pistachio_15s | basic-pitch | passed | 115 | — | — | — | 10.649 |
| real_pistachio_15s | transkun | passed | 100 | — | — | — | 38.921 |

以下均值是十类夹具等权宏平均，不能外推到真实钢琴或手机录音。

- basic-pitch：10/10 合成任务成功，宏平均 onset F1 0.8544。
- transkun：10/10 合成任务成功，宏平均 onset F1 0.9633。

| 真实样本后端 | 音符数 | CC64 事件数 | 准确率 |
| --- | ---: | ---: | --- |
| basic-pitch | 115 | 0 | 无参考，未评估 |
| transkun | 100 | 2 | 无参考，未评估 |

真实样本的音符数、踏板事件数属于模型输出观察，并非正确率。Basic Pitch 不支持踏板，不能把其空输出当成漏检统计。
真实音频来自此前留存的 Pistachio 前 15 秒，仅本地非商业测试；许可记录见 docs/VALIDATION.md，不分发音频或派生作品。
默认后端尚未调整；选型与质量提示属于 0.2-D。原始证据、来源 hash、引擎版本/参数和失败原因见 comparison.json。
