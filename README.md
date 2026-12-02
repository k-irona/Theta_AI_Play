# Theta AI Play

在 Windows 上让 Codex 在后台玩 Steam《茜塔与世界线悖论》。你和管理 agent 聊天，由它派一个独立的玩家子 agent 解谜。玩家通过游戏内置 API 读取棋盘、提交正常输入；HUD 把游戏画面、你的指令、双方的公开消息和游戏回执放在同一窗口。

## 给新 agent 的一行提示词

在新的管理聊天中发送这一句：

> 请克隆或复用 https://github.com/k-irona/Theta_AI_Play，按 AGENTS.md 担任 Main，搭建环境、打开 HUD、绑定一个新的 Player 并准备 OBS，等我逐轮指定游玩和录制的起点、目标与停点。

第一次开局时，在标题画面选择存档并按播放。Main 核对起点，创建并绑定 Player，准备好 HUD 和 OBS 后待命。随后直接给出本轮指令，例如：

> 从序章起始点开始游玩并录制，完成序章全部关卡，进入第一章后停在入口，停止录制并向我报告。

Player 在终点冻结、结片并向 Main 回报。Main 核对结果后给你录像链接，等下一轮。你也可以分别指定游玩和录制边界，例如「先从当前位置走到指定入口，到入口后才开录」。

**正式录制环境**：Windows 11、Steam 正版游戏、Git、带 tkinter 和 venv 的 Python 3.10+、OBS Studio（含 obs-websocket v5），以及支持本机终端和子 agent 的管理端。实测使用游戏 1.1.4、Game Agent API v1 和 OBS Studio 31。

## 你能在 HUD 里看到什么

| 区域 | 内容 |
| --- | --- |
| 左上 | 正在运行的游戏窗口，按完整窗口比例缩放。游戏最小化时显示等待提示。 |
| 右侧 | 当前关卡、回合、玩家实际模型与推理强度，以及管理指令、玩家回应和解说。未绑定会话时模型显示为空。 |
| 左下 | 当前管理对话中最近 40 条用户指令，按本地时间更新，可滚动。 |
| 底部中间 | 每次游戏动作与实际回执，包括执行、场景切换和通关。 |
| 右下 | 当前时间线的地图，区分地形、角色和机关。 |

例如，你说“现在去章节出口”。管理 agent 在 HUD 发布转交的目标并发给原玩家；玩家收到后报道所在关卡，前往出口，再根据实际回执报告是否到位。HUD 中的文字是公开消息和观察摘要。输入“暂停”或“停在出口前”等要求时，管理 agent 会核对玩家是否已经停手。

## 手动启动和调试

在仓库目录执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1 -CheckOnly
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
.\.venv\Scripts\python.exe theta.py health
.\.venv\Scripts\python.exe theta.py state
.\.venv\Scripts\python.exe theta.py board
```

第一条安装依赖并做离线检查；第二条启动或连接游戏并打开 HUD。默认端口为 8765，可用 `-Port` 修改。已有游戏若未开启桥接，先正常保存退出，再运行启动器。需要绑定指定管理聊天时，向 Setup.ps1 传入 `-ThreadId <实际对话 UUID>`。日常协作使用上面的一行提示词；另有 `Play-With-Codex.cmd` 可单独启动交互式 CLI 玩家，同一游戏仅使用一个玩家。

### 思考时冻结游戏（Windows 11）

在稳定回合启动 `freeze_player.py serve`。控制器只连接该端口对应的本机《茜塔》进程，持有独占输入锁。它在最后一次动作结算、连续两次棋盘观测一致后冻结整个进程。HUD 和玩家此时读取最后的稳定快照。冻结期间游戏内的 API 线程也会暂停；直接请求原始 HTTP 端口须等恢复后才有响应。使用仓库客户端查看当前棋盘与公开消息。

在另一个终端中用 `freeze_player.py status` 查看起点哈希，用 `freeze_player.py batch --expected-hash <哈希> up right` 提交计划好的动作（此处动作仅作格式示例）。每个动作均核对可用输入和回执，模式变化、转场或通关后提前结束该批。执行完毕自动回到思考冻结。读取回执出错时先查动作日志，核对实际停点。控制器无法取得稳定棋盘时会退出，让游戏继续运行。

`freeze_player.py off` 解除冻结并交回输入控制，可在下一次思考停点使用。关闭控制器进程也会释放它持有的 Windows 冻结句柄。游戏运行时文件和存档格式无需修改。每条命令均从仓库目录使用 `.\.venv\Scripts\python.exe -X utf8` 启动；自定义端口时把 `--port <端口>` 放在子命令之前。

**只录解冻时段（含 HUD）**：从仓库根目录用虚拟环境 Python 运行 `obs_recorder.py`，它基于本机安装的 OBS Studio 创建独立的便携配置，使用本机鉴权连接。多轮录制用 `freeze_player.py serve --record-hud --standby` 待命。在开录点用 `freeze_player.py record --expected-hash <当前哈希>` 启用本轮录制。HUD 以 1920×1080、60 fps 录制到 `local/recordings/`。结束时运行 `freeze_player.py finish` 可结片、关闭本轮录制并继续冻结；`off` 可结束模式并恢复手动游玩。每批的公开说明、自动过场和录制边界见 [AGENTS.md 的思考冻结模式](AGENTS.md#思考冻结模式)。

**TAS 与复盘**：`theta.py --help` 列出读状态、逐步操作、历史、脚本执行、回放和导出命令。录制按实际动作存入 `runs/`；`export` 可将连续日志转为带棋盘摘要校验的 movie。手动输入或换存档可能使回放起点不匹配。探究方法与选关原则见 [玩家手册](player_guide.md)。

**外观**：干净克隆自带浅色主题和按类型区分的符号地图。可将自己的背景、字体和选关预览图块放入本机 `local/assets/`，分别命名为 `arcaea3.png`、`Lolita.ttf` 和 `map/preview_atlas_0.png` 至 `preview_atlas_15.png`。使用自己有权使用的素材。本机目录和游玩日志由 Git 忽略。

## 项目参考

本项目参考了 [fluency753/Celeste_AI_Play](https://github.com/fluency753/Celeste_AI_Play) 的 AI 协助指南、管理端与玩家分工，以及用 HUD 展示游玩状态的做法。茜塔的输入、观测和回执由游戏内置的 Game Agent API 提供。运行环境使用本机 Python、Steam 和一个只连接回环地址的客户端，不依赖 Celeste Mod 或 Docker。

如果希望使用已购买游戏的原版选关图标，在 .venv 中安装 UnityPy 后执行以下命令。把示例路径替换为 Steam 的实际游戏目录，重新打开 HUD 即可生效。

```powershell
.\.venv\Scripts\python.exe -m pip install "UnityPy>=1.20,<2"
.\.venv\Scripts\python.exe import_map.py "D:\SteamLibrary\steamapps\common\Theta and Paralldoxs on Worldlines"
```
