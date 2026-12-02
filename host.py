"""Public coordination events and explicit, local-only Codex session bindings."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid

from player_info import bind_player
from theta import Client, GameError, ROOT


def session_file(thread_id):
    ident = str(uuid.UUID(thread_id))
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    matches = list((home / "sessions").glob(f"*/*/*/rollout-*-{ident}.jsonl"))
    if len(matches) != 1:
        raise ValueError(f"Cannot uniquely locate the local session file for {ident}.")
    return matches[0]


def child_session(parent_id, agent_path):
    parent = session_file(parent_id)
    root = parent.parents[3]
    hits = []
    for path in root.glob("*/*/*/rollout-*.jsonl"):
        if path.stat().st_mtime < parent.stat().st_ctime - 2:
            continue
        try:
            with path.open("rb") as stream:
                meta = json.loads(stream.readline())["payload"]
            source = meta.get("source")
            spawn = source.get("subagent", {}).get("thread_spawn", {}) if isinstance(source, dict) else {}
            if spawn.get("parent_thread_id") == parent_id and spawn.get("agent_path") == agent_path:
                hits.append(path)
        except (OSError, ValueError, KeyError, AttributeError):
            continue
    if len(hits) != 1:
        raise ValueError("Expected one matching child session. Retry after startup or use its explicit --thread UUID.")
    return hits[0]


def publish(client, role, message):
    message = message.strip()
    if not message or len(message) > 4000:
        raise ValueError("Public message must contain 1–4000 characters.")
    directory = client.log_dir / client.api("health")["session_id"] / "captions"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{time.time_ns()}-{uuid.uuid4().hex}.json"
    temp = path.with_suffix(".tmp")
    label = {"manager": "管理 → 玩家", "reply": "玩家 → 管理", "player": "玩家解说"}[role]
    temp.write_text(json.dumps({"role": role, "text": f"〔{label}〕{message}"}, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    subs = parser.add_subparsers(dest="command", required=True)
    bind = subs.add_parser("bind")
    bind.add_argument("role", choices=("manager", "player"))
    bind.add_argument("--thread", default=os.environ.get("CODEX_THREAD_ID"))
    bind.add_argument("--child", help="For player only: exact agent path under the supplied parent thread.")
    say = subs.add_parser("say")
    say.add_argument("role", choices=("manager", "player", "reply"))
    say.add_argument("message")
    args = parser.parse_args()
    client = Client(args.port)
    if args.command == "say":
        publish(client, args.role, args.message)
        return
    if not args.thread:
        parser.error("Supply --thread with the actual Codex conversation UUID.")
    if args.child and args.role != "player":
        parser.error("--child is only valid for a player binding")
    path = child_session(args.thread, args.child) if args.child else session_file(args.thread)
    if args.role == "player":
        bind_player(client.log_dir / client.api("health")["session_id"], rollout=str(path))
    else:
        dest = ROOT / "runs" / f"hud-chat-{args.port}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps(str(path)), encoding="utf-8")
        tmp.replace(dest)
    print(f"Bound {args.role} to {path.stem}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, GameError) as exc:
        raise SystemExit(str(exc))
