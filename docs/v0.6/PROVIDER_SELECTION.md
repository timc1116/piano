# 阶段4 Provider 选型备忘

2026-10-17当前决定与实测：用户已选择官方ChatGPT套餐授权使用Plus额度；标准API不启用。真实登录、账户模型列表及gpt-6.1-sol短推理已验证，最后一次15输入+8输出=23 token。详情见../iterations/v0.6-stage4A.md；三候选与音乐质量尚未实现/验证。下述未选定、尚未登录和建议均为决策前历史。

2026-10-16。用户尚未选定 Provider，要求先解释推荐、操作方法及能否使用 ChatGPT。本文件是方案，不是接入或验证完成记录。

## 建议

优先考虑 OpenAI；标准 API 首轮候选模型建议 GPT-6.1 Sol，先用同一受保护片段验证三个候选的实际差异、合法性、成本与音乐价值。推荐依据是官方提供结构化输出及成本/能力定位，尚无本项目音乐实测，不能称其优于其他厂商。模型应可配置，不能硬编码为不可替换。

官方模型说明：<https://developers.openai.com/api/docs/models/gpt-6.1-sol>。
官方定价：<https://developers.openai.com/api/docs/pricing>。
查询时 Standard 短上下文每百万输入/输出 token 为 $2/$10；假设一次总计 10,000 输入及 5,000 计费输出 token，计算为 $0.07。仅算术示例，非项目实测；重试、推理输出、上下文长度及其他计费项目会影响实际金额。

## 两条 OpenAI 路线

1. 标准 API：用户在 OpenAI Platform 建立项目、配置 API 计费并创建项目密钥；本地通过 OPENAI_API_KEY 等受控配置读取。按 API token 计费。程序接入 Responses API，接收结构化修改，不允许模型直接写项目。API key 不入聊天、Git、项目归档或日志。说明：<https://developers.openai.com/api/docs/quickstart>。
2. ChatGPT 套餐授权：当前官方有 Sign in with ChatGPT / ChatGPT plan usage，面向开源及本地运行应用的文档。需要本应用实现 OAuth/PKCE、身份与权限验证、凭据续期和账户模型查询；不能直接复用或提取 Codex 登录凭据。资格、账户权限及项目适用条件尚未实测，不保证私有本地应用必然获准。收费或远程托管应用需走官方另行申请流程。<https://developers.openai.com/siwc/token-sharing-open-source>、<https://developers.openai.com/siwc/token-sharing-open-source/sign-in>。

套餐授权仍是预览：store=false、stream=true；HTTP 不支持 max_output_tokens 等部分字段；不支持音频输入/转录 API。<https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations>。模型必须来自该账户实时列表：<https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference>。

本项目继续本地钢琴转录，只向 Provider 发送必要的符号音符、分析、用户意图和权限，故不依赖云端音频输入。授权套餐路线会使用用户套餐额度，需与现有开发用量协调；额度不足不得偷偷回退到付费 API。

## 用户操作边界

若选择标准 API，用户负责账户/支付/本地密钥设置，助手负责适配、错误处理和三候选验证。若选择套餐路线，先核验适用条件并实现官方登录流程，用户在官方页面授权，之后按账户可用模型选择。未决定前不充值、不申请 OAuth 客户端、不调用付费模型。

普通网页对话可用于讨论创作，但尚不能代替程序内可追溯的 Provider 调用、独立校验和保存恢复。ChatGPT 登录身份授权与获准使用套餐推理额度也必须区分。

## 当前检查点

### 免费方案补充（2026-10-16）

用户进一步询问免费模型及套餐授权含义，尚未选定。零新增API费用的首选测试建议为Gemini API免费层：查询时官方Gemini 3.8 Flash输入/输出标免费，受账户/地区及额度限制；在Google AI Studio创建密钥，确认项目保持免费层。本项目音乐质量未实测。免费层内容可能用于改进Google产品，上传原创音符前应理解该数据条款。
来源：<https://ai.google.dev/gemini-api/docs/pricing>、<https://ai.google.dev/gemini-api/docs/api-key>。

OpenRouter也提供免费API模型；查询时免费方案50请求/日，模型可用性变化，作为备选。测试时固定具体免费模型，不使用随机路由来宣称同模型可复现。来源：<https://openrouter.ai/pricing/>、<https://openrouter.ai/openrouter/free>。

套餐授权不是免费模型或无限额度：应用经官方OAuth取得用户允许使用套餐推理的权限，消费既有套餐额度。拟用户流程为应用登录按钮→官方浏览器登录/授权→回到应用读取账户可用模型→生成；当前程序未实现此入口，账户资格也未验证。授权本身不授予读取ChatGPT历史对话的权限，不能把普通登录与套餐使用授权混为一谈。现阶段无注册、密钥创建或模型调用。

已完整补读3-C交接和四份契约，核对未提交工作区。启动五小时剩余97%，忽略周额度，低于20%停止。阶段4仅做代码阅读、选型和协议草案；未改生产代码、未运行测试、未实施网络适配、未生成真实候选。4-A未完成，不触发小阶段交接。
