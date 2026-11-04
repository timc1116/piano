# T1 独立链路试听预演：准备交接

## 后续确认与分析（覆盖下方初始待确认状态）

用户随后确认采用上述transcription.mid，要求先分析再定片段；模型路线要求“123各给一个例子，3未准备好则排除”。因此按路线1当前对话、路线2项目既有云服务各一个真实候选准备，路线3因缺生成权重排除，不下载恢复。路线2尚未联网鉴权或调用；是否实际可用不能用历史调用代替。不会用同一模型结果或规则谱冒充第二路线。

授权选源后已运行T1 capture，校验通过；保存`source-analysis.json`，本对话已读取音符观察进行候选片段分析，但未生成新旋律。源码只报告编码tempo=500000微秒，不将其视作确认节拍；无拍号。约21.93–22.276与39.601–40.082秒出现按键释放间隔（不含踏板余音）；建议22.27–40.08秒，或较短11.29–22.27秒。高音线条有明显展开，提出模式B建议，未视为用户确认。已再次询问片段、A/B及“克制忧伤／温暖希望／紧张悬念”三种方向；等待答案，未继承旧情绪。下一步仍须先收齐这些创作条件，不先行生成。

状态：awaiting_user。用户只确认曲名“未名”，尚未确认具体版本、选段、A/B角色、情感／高潮和模型路线。本轮预演尚未生成音符或试听产物，不代表T2完成，不修改既有T1验收结论或测试记录。

已读取当前T1修复交接、T1_CONTRACT、CURRENT_STATE、T2_NEXT_CHAT，并核对symbolic_source/symbolic_m1、climax_render及旧candidate_provider的实际接口。用户的新指示允许独立探索，正式T2与原验收状态不自动改变。

## 输入候选

`work/cross-work-value-F3-B/transcription/unnamed/transcription.mid`：287个音符，48.8421875秒，PPQ960，无拍号事件。SHA256 `900d7136fc3a117fcfb9fc2bebf3b1787c88e696f3115d4a7d907116cd9a2922`。

`work/climax-v1/unnamed-demo.piano`：保存head=original、revision=0，其MIDI与上面完全相同；meter unknown，无确认time_grid。以上只是当前磁盘候选，不等于已确认它是用户最新编辑意图。多个旧arrangement.mid含旧新增轨，未选用。已询问是否采用原转录20–40秒、先分析片段或提供更新版本。按秒数选段，不假造8–16小节。

## 生成与试听环境

- 当前对话可提出符号音符候选，精确部署快照未知；不是已验证的专用小提琴模型。已询问是否允许把所选片段符号上下文放入当前云端对话，并由模型写一个候选；尚未获答复，未读取选段详细音符作为模型创作输入。
- 旧ChatGPTProvider代码配置gpt-6.1-sol，但原契约用于旧钢琴修改，不是M1新轨提案；当前登录、模型可用性、费用与调用成功未验证。未读凭据、刷新登录、调用接口或借用历史授权。
- 主环境无torch/transformers；独立symbolic-env可找到torch/transformers/aria/anticipation包，但在work/external、项目.cache、配置／默认Hugging Face缓存中未找到对应生成权重。代码目录和包存在不算可运行模型。ACE-Step的.venv和checkpoints均不存在。Transkun是转录用途，不作为创作模型。没有穷举整机所有位置或加载模型。
- 已有FluidSynth2.6.1，`--version`退出0；GeneralUser GS文件存在，解析SoundFont确认bank0 program0 Grand Piano和program40 Violin。许可文件为`work/emotion-feasibility/render-tools/GeneralUser-LICENSE.txt`，本地自用试听可按已有工具执行，无需新安装／下载／服务费。尚未实际渲染，不保证小提琴真实感。
- 已按OpenAI Docs技能查公开计费文档（https://learn.chatgpt.com/docs/pricing 与 https://developers.openai.com/api/docs/pricing），当前对话会用当前服务额度；单独API另按所选模型用量计费，未确认账户额度／价格或批准支出，不承诺免费。公开查询未发送曲谱。

机器记录：`work/T1-listening-rehearsal-preflight-20261103/preflight.json`。只读核对、版本命令与本地记录，不安装、下载、生成、上传、播放或改业务代码。

## 接续条件与预算

等待用户明确：当前输入／范围、A或B、情绪和高潮（不确定则分析列候选）、模型及符号上下文处理许可。不要把历史“史诗、克制悲伤”作为本轮已确认情绪。

确认后在新的独立run目录冻结输入hash、有效版本、配置及模型标识；由选定模型实际提出音高、力度和节奏，保存输入、原始响应、转换及校验反馈。通过T1加一独立小提琴轨，逐事件保护原钢琴，提供同音源A/B及独奏／可编辑MIDI；区分旋律问题和音源问题。默认只一个候选，失败保留原因，不无限重试。听审必须由用户提供，不代填通过。

完成一次预演后保存独立结果与交接，停止等待用户决定是否继续正式T2。既有1103／1044等T1验收记录不改写。
