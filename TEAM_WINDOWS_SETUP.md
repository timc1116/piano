# Piano Windows 团队版

请下载 `Piano-Windows-Team-20261126-r2.zip`。旧 ZIP 的首次安装检查有误。

这是 2026-11-26 的 Qt／DuET 工作区，源自本机版本 `82186e1` 并包含当时本机的 Cover 结果取回修复。不要用旧版 Muse 或旧启动器。请下载发布 ZIP，而不是 GitHub 的整仓库 Download ZIP。

1. 在 Windows x64 安装官方 64 位 CPython 3.9。
2. 完整解压发布 ZIP。双击「安装或修复钢琴创作助手.vbs」。首次安装需要联网下载锁定依赖。
3. 双击「Piano 钢琴工作区.vbs」。打开你自己的 .piano 工程或导入录音。
4. 如需重新生成 DuET 乐谱，按 [Windows 工作区配置](docs/WINDOWS_WORKSPACE.md#配置离线-duet) 单独安装推理环境和模型。已有 MusicXML 可直接用 MuseScore 打开。
5. 在线编配和分轨需要单独配置获准使用的 API 凭据。不将密钥写入本文件、GitHub 或 ZIP；也不把收到的密钥转发给其他人。
