"""Resolve HUD model metadata from the bound player's Codex turn records."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import uuid


def bind_player(folder, **identity):
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / f".player-{uuid.uuid4().hex}.tmp"
    temp.write_text(json.dumps(identity), encoding="utf-8")
    temp.replace(folder / "player.json")


class PlayerInfo:
    def __init__(self):
        self.identity = None
        self.path = None
        self.offset = 0
        self.model = self.effort = "—"

    def read(self, folder):
        try:
            identity = json.loads((folder / "player.json").read_bytes())
            if (folder, identity) != self.identity:
                self.__init__()
                self.identity = (folder, identity)
            if not self.path:
                self.path = self.locate(identity)
            if self.path:
                with self.path.open("rb") as stream:
                    stream.seek(self.offset)
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break
                        self.offset += len(line)
                        if b'"turn_context"' in line[:140]:
                            record = json.loads(line)
                            if record.get("type") == "turn_context":
                                turn = record["payload"]
                                self.model = turn.get("model") or "—"
                                self.effort = turn.get("effort") or "—"
        except (OSError, ValueError, KeyError):
            return "—", "—"
        return self.model, self.effort

    @staticmethod
    def locate(identity):
        if identity.get("rollout"):
            return Path(identity["rollout"])
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        start = identity["started"]
        day = datetime.fromtimestamp(start)
        candidates = []
        for delta in (-1, 0, 1):
            directory = home / "sessions" / (day + timedelta(days=delta)).strftime("%Y/%m/%d")
            for path in directory.glob("rollout-*.jsonl"):
                if path.stat().st_mtime < start - 1:
                    continue
                with path.open("rb") as f:
                    meta = json.loads(f.readline())["payload"]
                ts = datetime.fromisoformat(meta["timestamp"].replace("Z", "+00:00")).timestamp()
                if (start - 1 <= ts <= start + 180 and Path(meta["cwd"]) == Path(identity["cwd"])
                        and not meta.get("agent_path") and meta.get("source") in ("cli", "exec")):
                    candidates.append(path)
        return candidates[0] if len(candidates) == 1 else None
