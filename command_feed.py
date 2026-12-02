"""Incrementally read only submitted user messages from one bound Codex chat."""
from collections import deque
from datetime import datetime
import json
from pathlib import Path


class CommandFeed:
    def __init__(self, path):
        self.path = Path(path) if path else None
        self.offset = 0
        self.rows = deque(maxlen=40)

    def read(self):
        if not self.path:
            return "尚未绑定 Codex 对话"
        try:
            with self.path.open("rb") as stream:
                if stream.seek(0, 2) < self.offset:
                    self.offset = 0
                    self.rows.clear()
                stream.seek(self.offset)
                for line in stream:
                    if not line.endswith(b"\n"):
                        break
                    self.offset += len(line)
                    if b'"UserMessage"' not in line or b'"event_msg"' not in line[:200]:
                        continue
                    try:
                        record = json.loads(line)
                        event = record["payload"]
                        item = event.get("item") or {}
                        if (event.get("type") != "item_completed" or item.get("type") != "UserMessage"
                                or not isinstance(item.get("content"), list)):
                            continue
                        content = item["content"]
                        text = "\n".join(c.get("text", "") for c in content if c.get("type") == "text").strip()
                        if text.startswith("# Files mentioned by the user:") and "## My request:" in text:
                            text = text.split("## My request:", 1)[1].strip()
                        if not text and any(c.get("type") in ("image", "local_image") for c in content):
                            text = "［图片］"
                        if not text or any(key == item["id"] for key, _ in self.rows):
                            continue
                        when = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).astimezone()
                        self.rows.appendleft((item["id"], f"{when:%H:%M:%S}  {text}"))
                    except (KeyError, ValueError, TypeError):
                        continue
        except OSError:
            return "等待对应的 Codex 对话日志"
        return "\n\n".join(msg for _, msg in self.rows) or "等待你的第一条指令…"
