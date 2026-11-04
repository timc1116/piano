# BR1 交接快照：拍点候选等待人工听审

项目 `C:/Users/29227/Desktop/piano`。先读 MEMORY.md、本文件、`docs/BEAT_REVIEW_MVP.md`、`docs/beat-review/STATUS.json`。这次只更新文件交接，不创建新对话；用户最新指示要求完成后停下等待验收。

交付目录 `C:/Users/29227/Desktop/piano/work/beat-review-unnamed-20261103-01`。LISTEN.html含录音/录音加点击/MIDI/MIDI加点击。review.sqlite 是真实版本档案，初始仅revision1/candidate；candidate.json/CSV/静态HTML为生成快照。用户编辑后的状态以SQLite为准。不得擅自将其设成 user_confirmed。

启动：`.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive work/beat-review-unnamed-20261103-01/review.sqlite`。也可现有主界面选区后在节拍/拍号页进入逐拍试验窗口，主界面的工程绑定档案另存work/beat-reviews，使用live editor probe拒绝草稿与过期。

用户此前授权“未名”原转录22.2697916667–40.0802083333秒。本轮仅MIDI起音候选（70点、全部low），没有认定真实拍速/首拍/拍号；原编码120BPM不是演奏拍子。磁盘unnamed-demo.piano head=original/revision0与该MIDI一致；录音登记offset0，但声学对齐未知。候选不融合音频，试听分别标来源。

实现：beat_review.py提供源快照、分段候选、验证、SQLite历史、内存撤销与可选模型上下文；beat_review_ui.py提供拖动/添加/删除/首拍/拍号/未知/断点/脉冲层级替代、试听、明确确认和取消；review_ui.py仅新增入口。新网格不自动进入旧time_grid/MusicXML/T1请求，不改原音乐。

验证：前置140通过、相关203通过、新流程27通过；端到端合成结果见work/beat-review-synthetic-midi-20261103/results.json。渐快/渐慢理想每拍起音样例最大0.25ms，切分失败边界250ms/覆盖5/16；真实准确率未知。原MIDI及录音前后hash相同；旧409项中仅本轮授权修改的review_ui.py变化，其余408一致。Tk为真实控件/mock声卡和确认，未人工听验。一次测试命令文件名错误的no tests ran结果保留；修正后回归通过。

关键限制：不可靠自动节拍/拍号识别；没有声学对齐或融合；单个首拍不意味着所有小节边界已知；源变化须重新候选，不能静默继承旧网格；命令行不能知道另一编辑器未保存草稿；静态网页不随编辑更新。更多契约见主文档。

下一步仅接收用户听审或用户在本机编辑后的确认。不要继续生成小提琴/新旋律，不启动正式T2，不以工程通过冒充音乐通过，不覆盖任何旧T1/T2交接与听审，不创建后续任务。
