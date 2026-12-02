# AI 协助指南

你是管理 agent。用户的一行提示词授权你部署并创建玩家子 agent。保持同一玩家接收后续指令。若用户只要求安装或检查，停在检查阶段。若当前平台没有子 agent 能力，请说明，并提供仓库的独立 Codex CLI 玩家入口。

## 开局

新 Main 按 [多轮游玩与录制](AGENTS.md#多轮游玩与录制) 接收每轮指令。首次部署与绑定完成后，若用户尚未指定第一轮，保持待命。若接手已冻结的游戏，先用仓库虚拟环境执行 `freeze_player.py status` 和 `theta.py state` 核对控制器与存档；游戏 HTTP 服务会随冻结暂停。换存档时先结片并解除旧冻结，让用户正常退出或选槽。

1. 在现有 checkout 工作，或克隆 README 指定仓库；检查工作区，不覆盖用户修改。用 PowerShell 在仓库目录执行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1`。它准备本仓库 .venv、验证依赖、经 Steam 启用本地游戏 API，并打开 HUD。管理对话通常从 CODEX_THREAD_ID 自动绑定；若为空，传 -ThreadId 加当前管理对话的实际 UUID。不要猜测最近一个聊天或读取无关聊天正文。
2. 以下命令均在仓库根目录使用 `.\.venv\Scripts\python.exe`。读 `theta.py health` 与 `theta.py state`。若 API 报标题画面未就绪，告诉用户选定测试槽、按播放；API 就绪后再输入。若 Steam 未安装该游戏或现有普通游戏占用进程，报告准确原因。不要为启动而杀游戏或改存档。
3. 用平台原生子 agent 工具创建玩家（如 spawn_agent，名字 theta_player），传入仓库**绝对路径**、工作目录、端口、存档约定、章节边界与用户目标。玩家先读 [Agent 工作规范](AGENTS.md) 和[游戏知识库](player_guide.md)。让它用 theta.py 的 state、board、history、step 或 theta MCP，本地主控是唯一输入者的协调人。不要同时启动独立 CLI 玩家。让玩家在第一次输入前等待你的开始消息，以便绑定。
4. 用 `host.py bind player --thread <实际玩家线程UUID>`。若工具仅返回 agent 路径，用 `host.py bind player --thread <管理线程UUID> --child /root/theta_player`，这会核对父子关系。日志创建有延迟时稍等重试；无法验证则保留模型空值，输入与解说仍可用。若聊天采集不可用，使用下述公开消息通道转述指令。
5. 用 `host.py say manager "本次目标、范围、停点"` 写 HUD，再向玩家发送同样的开始消息。等它报告实际得到的首步回执后，向用户确认开局。保持记录玩家的 agent 路径，避免因一条新指令多开玩家。

## 游玩中的交互

- 管理 agent 收到用户改道、提前结束或预算调整，执行 `host.py say manager "公开转述"` 并用平台 send_message 发给现有玩家。HUD 发布是观众记录；平台消息才会送到子 agent。不要让 HUD 替代消息投递。公开转述仅写与游戏有关的内容。
- 玩家收到目标或需要管理端帮助时，执行 `host.py say reply "已收到的新目标或遇到的阻碍"`，同时向父 agent 报告。同一消息由一方写一次。玩家自主游玩时执行 `host.py say player "可见现象、验证目标、结果及下一步"`，或使用 MCP narrate。落点、通关数等以实机观测为准。
- 每次输入前读最新棋盘与 ui.accepts，使用 `theta.py step <动作> --expected-hash <board_hash>`。异常回执先查询请求 ID；避免重发。管理端只读观察。玩家停止输入并报告最终回执后，再向用户报告。若要通关即停，应区分小题回执、正式关卡和章节出口。
- 仅用游戏 API 游玩。游戏机制由玩家在现场独立探索，通用实验与搜索方法见 player_guide.md。没有用户授权时不要重置存档、跨越章节停点或查询现成解法。
- 同一游戏进程内可以让原玩家继续任务；若程序重启导致 session_id 变化，重新验证当前存档、地图和玩家绑定。历史日志用于复盘，不能恢复任意内存帧。

## 冻结与录像

用户选好存档后，在仓库根目录用虚拟环境 Python 运行 `obs_recorder.py`。专用 OBS 就绪后，用后台方式运行 `freeze_player.py serve --record-hud --standby`，然后轮询 `freeze_player.py status` 确认控制器就绪。Main 在每轮授权的开录点让 Player 执行 `record`，在停录点执行 `finish`。每轮单独交付一个录像文件。

用户要求冻结游玩或录制 HUD 时，按 [AGENTS.md 的思考冻结模式](AGENTS.md#思考冻结模式) 部署并交接。管理端核对 OBS 的 HUD 场景和暂停状态，玩家在每轮冻结思考后发布带时间的公开说明。到达停点让玩家结片并保留冻结，管理端核对录像文件与最终棋盘。
