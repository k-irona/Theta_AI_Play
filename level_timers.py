"""Persist observed time spent inside each puzzle on this HUD port."""
import json
import time


class LevelTimers:
    def __init__(self, path):
        self.path = path
        try:
            self.seconds = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.seconds = {}
        self.active = None
        self.last = time.monotonic()

    def observe(self, level, now=None):
        now = time.monotonic() if now is None else now
        elapsed = now - self.last
        # Do not bridge sleep, disconnection, or unobserved long polling gaps.
        if self.active is not None and 0 < elapsed < 5:
            self.seconds[self.active] = self.seconds.get(self.active, 0) + elapsed
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(self.seconds), encoding="utf-8")
            temp.replace(self.path)
        self.active, self.last = level, now
        return int(self.seconds.get(level, 0))
