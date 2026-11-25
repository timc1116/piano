# UI-U4B Windows 启动、诊断与发布契约

日期：2026-10-29。

- `启动钢琴创作助手.vbs`先运行纯本机诊断，再以隐藏窗口启动桌面应用；启动和诊断不得联网、刷新账号、加载模型或检查在线更新。
- 诊断检查Python版本、必需模块、关键发布文件、应用/发布清单版本及可选后端，生成UTF-8文本报告；Transkun或账号可选组件缺失不冒充主程序损坏。
- `安装或修复钢琴创作助手.vbs`是显式用户动作，必须先说明将下载Python依赖并取得确认；只修改项目`.venv`，不读取作品、不登录账号、不更新程序代码。
- `卸载或清理钢琴创作助手.vbs`是纯本机维护入口。它可显示可移植的卸载说明，并把清缓存与清除DPAPI加密凭据分成两个需明确确认的动作；永不删除项目或导入素材，也不提供“删除全部用户数据”。
- 更新仅通过人工取得并替换完整发布包；没有后台更新器、静默下载或启动时在线版本查询。
- Windows发布包是源码引导包，不包含`.venv`、模型、凭据、`work/`用户素材/项目、缓存或Git历史。发布构建必须从白名单复制，目标已存在时拒绝覆盖。
- 当前验证平台为Windows x64、CPython 3.9。发布包中的manifest版本必须与`piano_assistant.__version__`一致，否则诊断失败。
- 运行时依赖与开发测试工具分离；普通安装只使用不含`pytest`的锁文件。诊断不仅检查模块可发现性，还必须在隔离子进程中真实导入必需模块，二进制wheel损坏、架构错误、导入崩溃或超时均视为需要修复。
- v0.6功能收尾后的候选身份为`0.6.0rc1/release_candidate`；在C1清洁机矩阵完成前不得改称稳定发布。

## Current Piano Workspace source bundle (2026-11-24)

The current default launch entry is the one declared in `release/windows/manifest.json`; the former launcher above remains a legacy fallback. Run the packaged Install/Repair entry to prepare the existing CPython 3.9 environment and install the pinned UI dependencies in the package-local `.ui-runtime/site-packages`. A fresh source ZIP includes the dependency lock and installer, not the wheels or an installed environment. Normal startup never installs dependencies. A completed installer marks this as an installed release so the launcher uses the release data layout; an existing development checkout is unaffected unless installation is explicitly run there.

`cscript //nologo <current-launcher> --check-runtime` checks the installed workspace imports and Qt Quick assets without opening the UI or registering `.piano` file associations. The archive integrity audit and this runtime probe do not replace a clean-machine Install/Repair and normal visible-launch acceptance pass.
