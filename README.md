# Theta AI Play

在 Windows 上让 Codex 在后台玩 Steam《茜塔与世界线悖论》。你和管理 agent 聊天，由它派一个独立的玩家子 agent 解谜。玩家通过游戏内置 API 读取棋盘、提交正常输入；HUD 把游戏画面、你的指令、双方的公开消息和游戏回执放在同一窗口。

## 给新 agent 的一行提示词

把下面整行发给支持子 agent 和本机终端的 Codex。最后一句可以换成你想玩的章节和停点。

> 请在本机克隆或复用 https://github.com/k-irona/Theta_AI_Play ，阅读仓库的 AI协助指南.md，按指南搭建环境并打开 HUD；你当管理 agent，另开一个玩家子 agent 后台玩《茜塔与世界线悖论》，把指令、双方公开交互和游戏信息同步到 HUD。使用我已选好的测试存档，从当前位置尽量多解本章谜题，到本章出口前停下。

**需要准备** Windows、Steam 正版游戏、Git、带 tkinter 和 venv 的 Python 3.10+，以及能启动子 agent 的 Codex。本项目在游戏 1.1.4 和本机 Game Agent API v1 上实测。使用已有 Codex 登录；仓库不保存账号凭据。游戏在标题画面时，需要先选对测试存档并进入。游戏会按正常规则保存进度。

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

**TAS 与复盘**：`theta.py --help` 列出读状态、逐步操作、历史、脚本执行、回放和导出命令。录制按实际动作存入 `runs/`；`export` 可将连续日志转为带棋盘摘要校验的 movie。手动输入或换存档可能使回放起点不匹配。探究方法与选关原则见 [玩家手册](player_guide.md)。

**外观**：干净克隆自带浅色主题和按类型区分的符号地图。可将自己的背景、字体和选关预览图块放入本机 `local/assets/`，分别命名为 `arcaea3.png`、`Lolita.ttf` 和 `map/preview_atlas_0.png` 至 `preview_atlas_15.png`。使用自己有权使用的素材。本机目录和游玩日志由 Git 忽略。

## 项目参考

本项目参考了 [fluency753/Celeste_AI_Play](https://github.com/fluency753/Celeste_AI_Play) 的 AI 协助指南、管理端与玩家分工，以及用 HUD 展示游玩状态的做法。茜塔的输入、观测和回执由游戏内置的 Game Agent API 提供。运行环境使用本机 Python、Steam 和一个只连接回环地址的客户端，不依赖 Celeste Mod 或 Docker。

如果希望使用已购买游戏的原版选关图标，在 .venv 中安装 UnityPy 后执行以下命令。把示例路径替换为 Steam 的实际游戏目录，重新打开 HUD 即可生效。

```powershell
.\.venv\Scripts\python.exe -m pip install "UnityPy>=1.20,<2"
.\.venv\Scripts\python.exe import_map.py "D:\SteamLibrary\steamapps\common\Theta and Paralldoxs on Worldlines"
```
