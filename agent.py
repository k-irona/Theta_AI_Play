"""Launch interactive Codex with the Theta MCP server configured for this invocation."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from player_info import bind_player

from theta import Client, GameError, ROOT

PROMPT = ("使用 theta 的 observe、board、step 和 history 在当前测试存档解谜。"
          "先观察；每次 step 传入最新 board_hash，按 ui.accepts 选择合法动作。"
          "按章节推进，具体选关与回访原则见玩家手册。"
          "用 narrate 给观众详细的中文现场解说。进入新关、试验前、结果与预期不同、改变目标或通关时主动更新。以两到四句说明可见现象、这次要验证的目标、预期的可见变化，拿到回执再说明实际结果及下一步；明确区分推测与已验证的事实，普通重复移动可合并。"
          "默认以当前章节通关为停点。")


def codex_command():
    exe = shutil.which("codex.exe")
    if exe:
        return [exe]
    shim = shutil.which("codex.cmd")
    node = shutil.which("node")
    if shim and node:
        js = Path(shim).parent / "node_modules/@openai/codex/bin/codex.js"
        if js.is_file():
            return [node, str(js)]
    raise GameError("Install Codex CLI and complete its normal account sign-in first.")


def configured_command(port):
    command = codex_command()
    settings = {"command": sys.executable, "args": [str(ROOT / "theta_mcp.py")],
                "enabled_tools": ["observe", "board", "step", "history", "action_result", "narrate"],
                "default_tools_approval_mode": "approve", "env.THETA_TAS_PORT": str(port)}
    for key, value in settings.items():
        command += ["-c", "mcp_servers.theta." + key + "=" + json.dumps(value, ensure_ascii=False)]
    return command


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--prompt", default=PROMPT)
    args = ap.parse_args()
    try:
        from mcp.server.mcpserver import MCPServer  # noqa: F401
    except ImportError:
        raise GameError("Start with Play-With-Codex.cmd to prepare the MCP runtime.")
    command = configured_command(args.port)
    if args.check:
        command += ["mcp", "get", "theta"]
    else:
        game = Client(args.port)
        session = game.api("health")["session_id"]
        bind_player(game.log_dir / session, started=time.time(), cwd=str(ROOT))
        subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")),
                          str(ROOT / "hud.py"), "--port", str(args.port)])
        command += ["-C", str(ROOT), args.prompt + "\n\n" + (ROOT / "player_guide.md").read_text(encoding="utf-8-sig")]
    return subprocess.call(command, env={**os.environ, "PYTHONUTF8": "1"})


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (GameError, OSError) as exc:
        sys.exit(str(exc))
