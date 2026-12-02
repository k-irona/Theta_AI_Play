"""Archive the earliest observed board for offline lookup, preferring turn zero."""
import json
from pathlib import Path
from urllib.parse import quote


class MapArchive:
    def __init__(self, folder, renderer):
        self.folder = folder
        self.renderer = renderer
        self.seen = set()

    def observe(self, state):
        obs = state.get("observation") or {}
        level = obs.get("level_id")
        if not level or state.get("stale") or state.get("busy") or not obs.get("initialized"):
            return
        hint = (obs.get("world") or {}).get("inside_hint") or 0
        folder = self.folder / quote(str(level), safe="-+")
        if hint:
            folder = folder / f"hint-{int(hint)}"
        for board in obs.get("timelines", []):
            turn = board.get("local_time")
            name = quote(board["id"], safe="-") + ("-start" if turn == 0 else "-observed")
            path = folder / name
            if path in self.seen:
                continue
            folder.mkdir(parents=True, exist_ok=True)
            png = path.with_suffix(".png")
            data = path.with_suffix(".json")
            if not (png.exists() and data.exists()):
                bounds = board["bounds"]
                scale = min(32, 2048 / max(1, bounds["width"], bounds["height"]))
                size = [max(1, round(bounds[key] * scale)) for key in ("width", "height")]
                image = self.renderer.render(board, *size)
                picture = png.with_suffix(".png.tmp")
                picture_data = data.with_suffix(".json.tmp")
                image.save(picture, format="PNG")
                picture_data.write_text(json.dumps({"level": level, "name": obs.get("level_name"),
                    "session_id": state["session_id"], "captured_at": obs.get("captured_at"),
                    "timeline": board}, ensure_ascii=False), encoding="utf-8")
                picture.replace(png)
                picture_data.replace(data)
            self.seen.add(path)
